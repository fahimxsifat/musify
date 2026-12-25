"""A stand-in for the Discord app, on a socket like that of the real one."""

import json
import socket
import struct
import threading

ID = "123456789012345678"


class App:
    """Discord, as far as other programs can talk to it."""

    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.heard, self.hello, self.visits = [], None, 0
        self.known = {ID}
        self.refuses = None  # a part of an activity that it doesn't like
        self._door = socket.socket(socket.AF_UNIX)
        self._door.bind(str(path))
        self._door.listen()
        self._guest = None
        self.path = path
        threading.Thread(target=self._open, daemon=True).start()

    def _open(self):
        while True:
            try:
                self._guest, _ = self._door.accept()
            except OSError:
                return
            self.visits += 1
            try:
                self._talk()
            except (OSError, struct.error):
                pass
            self._guest.close()

    def _read(self):
        kind, length = struct.unpack("<II", self._guest.recv(8, socket.MSG_WAITALL))
        return kind, json.loads(self._guest.recv(length, socket.MSG_WAITALL))

    def _say(self, kind, what):
        words = json.dumps(what).encode()
        self._guest.sendall(struct.pack("<II", kind, len(words)) + words)

    def _talk(self):
        kind, self.hello = self._read()
        assert kind == 0
        if self.hello["client_id"] not in self.known:
            self._say(2, {"code": 4000, "message": "Invalid Client ID"})
            return
        self._say(1, {"cmd": "DISPATCH", "evt": "READY", "data": {"user": {"username": "ann"}}})
        self._say(3, {"how": "are you"})
        while True:
            kind, what = self._read()
            if kind != 1:
                continue
            if self.refuses in (what["args"].get("activity") or {}):
                self._say(1, {"cmd": what["cmd"], "evt": "ERROR", "nonce": what["nonce"], "data": {"code": 4000, "message": "no"}})
            else:
                self.heard.append(what)
                self._say(1, {"cmd": what["cmd"], "evt": None, "nonce": what["nonce"], "data": {}})

    def shows(self):
        """The song that friends see now, or None."""
        about = self.heard[-1]["args"].get("activity") if self.heard else None
        return about and about["details"]

    def leave(self):
        self._door.shutdown(socket.SHUT_RDWR)
        self._door.close()
        if self._guest:
            self._guest.shutdown(socket.SHUT_RDWR)
        self.path.unlink()
