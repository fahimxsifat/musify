"""Stands in for the TVs in a home network: those that are found and opened in the way of most makers (DIAL), and those with
Google Cast. Every TV has an address of its own, and what it shows is a LivingRoom."""

import contextlib
import http.server
import json
import pathlib
import socket
import ssl
import struct
import threading
import time

CERTIFICATE = pathlib.Path(__file__).parent / "fixtures" / "tv.pem"  # of nobody: its key is no secret
DEVICE = """<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>
<device><deviceType>urn:dial-multiscreen-org:device:dial:1</deviceType><friendlyName>{name}</friendlyName><manufacturer>Test</manufacturer>
<modelName>Screen</modelName><UDN>uuid:{number}</UDN>
<deviceList><device><friendlyName>Something inside</friendlyName><UDN>uuid:inside</UDN></device></deviceList></device></root>"""
APP = """<?xml version="1.0" encoding="UTF-8"?>
<service xmlns="urn:dial-multiscreen-org:schemas:dial" dialVer="1.7"><name>YouTube</name><options allowStop="false"/><state>{state}</state>{more}</service>"""


class HomeNetwork:
    """`dial` and `cast` are where to ask. In a real network, everybody would hear that."""

    def __init__(self):
        self.tvs = []
        self.asked = []  # everything that somebody wanted to know
        self.noise = []  # what others answer to everything
        self._ears = [self._listen(), self._listen()]
        self.dial, self.cast = (ear.getsockname() for ear in self._ears)

    def _listen(self):
        ear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        ear.bind(("127.0.0.1", 0))
        threading.Thread(target=self._hear, args=(ear,), daemon=True).start()
        return ear

    def _hear(self, ear):
        with contextlib.suppress(OSError):
            while True:
                question, whose = ear.recvfrom(9000)
                if not question:
                    return
                self.asked.append(question)
                answers = [(tv.host, tv.answer(question)) for tv in self.tvs if tv.there] + [("127.0.0.9", noise) for noise in self.noise]
                for host, answer in answers:
                    if answer:
                        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as mouth:
                            mouth.bind((host, 0))
                            mouth.sendto(answer, whose)

    def add(self, tv):
        self.tvs.append(tv)
        return tv

    def close(self):
        for ear in self._ears:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as mouth:
                mouth.sendto(b"", ear.getsockname())
        for tv in self.tvs:
            tv.close()


class DialTv:
    def __init__(self, room, name="Living room TV", number="0d1a1000-0000-4000-8000-000000000001", host="127.0.0.2"):
        self.room, self.name, self.number, self.host = room, name, number, host
        self.there = True
        self.state = "stopped"  # or "running", or None if it doesn't know YouTube
        self.says_id = False  # whether it tells which screen it is
        self.opens = 201  # its answer when it is to open YouTube
        self.takes = 0  # seconds until YouTube is open
        self.hangs = False  # whether it never answers
        self.elsewhere = None  # another place where it claims to be described
        self.asked = []  # (what, where, {headers}, body)
        tv = self

        class Ask(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, status, body="", **headers):
                self.send_response(status)
                for name, value in {**headers, "Content-Length": len(body.encode())}.items():
                    self.send_header(name.replace("_", "-"), str(value))
                self.end_headers()
                self.wfile.write(body.encode())

            def do_GET(self):
                self.note()
                if tv.hangs:
                    time.sleep(30)
                elif self.path == "/dd.xml":
                    self.answer(200, DEVICE.format(name=tv.name, number=tv.number), Application_URL=f"{tv.address}/apps")
                elif self.path == "/apps/YouTube" and tv.state:
                    self.answer(200, APP.format(state=tv.state, more=f"<additionalData><screenId>{tv.room.screen}</screenId></additionalData>" if tv.says_id else ""))
                else:
                    self.answer(404)

            def do_POST(self):
                self.note()
                if self.path != "/apps/YouTube" or tv.opens >= 400:
                    self.answer(tv.opens)
                    return
                self.answer(tv.opens, LOCATION=f"{tv.address}/apps/YouTube/run")
                time.sleep(tv.takes)
                tv.state, tv.room.code = "running", dict(pair.split("=") for pair in tv.asked[-1][3].split("&"))["pairingCode"]
                tv.room.switch(True)

            def note(self):
                tv.asked.append((self.command, self.path, dict(self.headers), self.rfile.read(int(self.headers["Content-Length"] or 0)).decode()))
        self._server = http.server.ThreadingHTTPServer((host, 0), Ask)
        self._server.daemon_threads = True
        self.address = f"http://{host}:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def answer(self, question):
        if not question.startswith(b"M-SEARCH * HTTP/1.1\r\n") or b"\r\nST: urn:dial-multiscreen-org:service:dial:1\r\n" not in question:
            return None
        return (f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLocation: {self.elsewhere or self.address}/dd.xml\r\nSERVER: Linux/4 UPnP/1.1 test/1\r\n"
                f"ST: urn:dial-multiscreen-org:service:dial:1\r\nUSN: uuid:{self.number}::urn:dial-multiscreen-org:service:dial:1\r\n\r\n").encode()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


def label(*names):
    return b"".join(bytes([len(name)]) + name for name in names)


def record(name, kind, data):
    return name + struct.pack("!HHIH", kind, 1, 10, len(data)) + data


class CastTv:
    YOUTUBE, MDX = "233637DE", "urn:x-cast:com.google.youtube.mdx"

    def __init__(self, room, name="Living room TV", number="0ca50000000000000000000000000001", host="127.0.0.3", can=4101, port=0):
        self.room, self.name, self.number, self.host, self.can = room, name, number, host, can
        self.there = True
        self.app = None  # the number of the one that is open
        self.refuses = None  # the reason why it doesn't open one
        self.shy = 0  # how often it doesn't answer when it is asked which screen it is
        self.heard = []  # (to whom, about what, {message})
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(CERTIFICATE)
        self._server = context.wrap_socket(socket.create_server((host, port)), server_side=True)
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def answer(self, question):
        """As a real one does it: everything about it in one packet, with names that point to where they stood before."""
        if not question.endswith(label(b"_googlecast", b"_tcp", b"local") + b"\0" + struct.pack("!HH", 12, 0x8001)):
            return None
        name = label(b"Chromecast-" + self.number.encode())
        head = question[:2] + struct.pack("!HHHHH", 0x8400, 1, 1, 0, 3) + question[12:]
        service, there = b"\xc0\x0c", struct.pack("!H", 0xC000 | len(head) + 12)
        about = [f"id={self.number}", "cd=1234", "rm=", "ve=05", "md=Chromecast", "ic=/setup/icon.png", f"fn={self.name}", *([f"ca={self.can}"] if self.can else []), "st=0", "rs="]
        host = label(self.number.encode(), b"local") + b"\0"
        return (head + record(service, 12, name + service) + record(there, 16, label(*[line.encode() for line in about]))
                + record(there, 33, struct.pack("!HHH", 0, 0, self.port) + host) + record(host, 1, socket.inet_aton(self.host)))

    def _serve(self):
        while True:
            try:
                line, _ = self._server.accept()
            except ssl.SSLError:
                continue
            except OSError:
                return
            threading.Thread(target=self._talk, args=(line,), daemon=True).start()

    def _talk(self, line):
        with contextlib.suppress(OSError, ValueError, struct.error), line:
            self._say(line, "receiver-0", "urn:x-cast:com.google.cast.tp.heartbeat", {"type": "PING"})
            while True:
                whom, about, said = self._read(line)
                self.heard.append((whom, about, said))
                kind = said["type"]
                if kind == "LAUNCH":
                    if self.refuses:
                        self._say(line, whom, about, {"type": "LAUNCH_ERROR", "reason": self.refuses, "requestId": said["requestId"]})
                        continue
                    self.app = said["appId"]
                    self.room.switch(True)
                if kind in ("LAUNCH", "GET_STATUS"):
                    apps = [{"appId": self.app, "displayName": "App", "transportId": f"pid-{self.app}", "sessionId": "1", "namespaces": [{"name": self.MDX}]}] if self.app else []
                    self._say(line, whom, about, {"type": "RECEIVER_STATUS", "requestId": said["requestId"], "status": {"applications": apps, "volume": {"level": 0.3}}})
                elif about == self.MDX and kind == "getMdxSessionStatus" and whom == f"pid-{self.YOUTUBE}":
                    if self.shy:
                        self.shy -= 1
                    else:
                        self._say(line, whom, about, {"type": "mdxSessionStatus", "data": {"screenId": self.room.screen, "deviceId": "x"}})

    @staticmethod
    def _read(line):
        def exactly(size):
            data = b""
            while len(data) < size:
                more = line.recv(size - len(data))
                if not more:
                    raise ValueError("it is over")
                data += more
            return data
        data, at, fields = exactly(struct.unpack("!I", exactly(4))[0]), 0, {}
        while at < len(data):
            what, at = data[at] >> 3, at + 1
            if data[at - 1] & 7 == 0:
                fields[what], at = data[at], at + 1
            else:
                size, shift = 0, 0
                while True:
                    size, shift, at = size | (data[at] & 127) << shift, shift + 7, at + 1
                    if data[at - 1] < 128:
                        break
                fields[what], at = data[at:at + size].decode(), at + size
        assert fields[1] == 0 and fields[5] == 0 and fields[2], fields
        return fields[3], fields[4], json.loads(fields[6])

    @staticmethod
    def _say(line, who, about, message):
        def text(number, value):
            value, size = value.encode(), b""
            left = len(value)
            while left > 127:
                size, left = size + bytes([left & 127 | 128]), left >> 7
            return bytes([number << 3 | 2]) + size + bytes([left]) + value
        body = b"\x08\x00" + text(2, who) + text(3, "*") + text(4, about) + b"\x28\x00" + text(6, json.dumps(message))
        line.sendall(struct.pack("!I", len(body)) + body)

    def close(self):
        self._server.close()
