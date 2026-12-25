"""Stands in for a message service like ntfy.sh, on this computer."""

import http.server
import json
import queue
import socket
import threading
import time


class FakeNtfy:
    """`passed` are the messages it got, as (room, text, headers), and `visits` the times at which somebody came to listen."""

    def __init__(self):
        self.passed, self.visits = [], []
        self.answer = None  # (status, text) instead of passing messages on
        self.open = True  # whether it takes listeners
        self._ears = {}  # queue of lines → room
        self._lock = threading.Lock()
        service = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                service._listen(self)

            def do_POST(self):
                service._pass_on(self)

            def log_message(self, *_args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.name = f"127.0.0.1:{self._server.server_port}"

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def __exit__(self, *_error):
        self.hang_up()
        self._server.shutdown()
        self._server.server_close()

    @property
    def listeners(self):
        return len(self._ears)

    def send(self, line):
        """Writes something to everybody who listens."""
        with self._lock:
            for ear in self._ears:
                ear.put(line)

    def hang_up(self):
        self.send(None)

    def _listen(self, handler):
        self.visits.append(time.monotonic())
        self.agent = handler.headers["User-Agent"]
        if not self.open:
            handler.send_error(503)
            return
        room, _, form = handler.path.strip("/").partition("/")
        assert form == "json"
        ear = queue.SimpleQueue()
        handler.send_response(200)
        handler.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
        handler.send_header("Connection", "close")
        handler.end_headers()
        ear.put(self._event(room, "open"))
        with self._lock:
            self._ears[ear] = room
        try:
            while True:
                try:
                    line = ear.get(timeout=0.1)
                except queue.Empty:
                    if self._is_gone(handler.connection):
                        break
                    continue
                if line is None:
                    break
                handler.wfile.write(line)
                handler.wfile.flush()
        except OSError:
            pass
        finally:
            with self._lock:
                del self._ears[ear]
            handler.close_connection = True

    @staticmethod
    def _is_gone(connection):
        try:
            return connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
        except BlockingIOError:  # still there, with nothing to say
            return False

    def _event(self, room, event, **more):
        return json.dumps({"id": "x", "time": int(time.time()), "event": event, "topic": room, **more}).encode() + b"\n"

    def _pass_on(self, handler):
        room = handler.path.strip("/")
        text = handler.rfile.read(int(handler.headers["Content-Length"])).decode()
        status, answer = self.answer or (200, None)
        if status == 200:
            self.passed.append((room, text, dict(handler.headers)))
            line = self._event(room, "message", message=text)
            with self._lock:
                for ear, place in self._ears.items():
                    if place == room:
                        ear.put(line)
        data = (answer or line.decode()).encode()
        handler.send_response(status)
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)
