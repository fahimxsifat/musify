"""Stands in for a TV that shows the YouTube app, and for the part of YouTube between it and its remote controls.

What it says was compared with YouTube's own servers, as far as that goes without a TV, and with YouTube's web player,
which is such a remote control too."""

import contextlib
import http.server
import itertools
import json
import queue
import threading
import time
import urllib.parse

REFUSED = "<HTML>\n<HEAD>\n<TITLE>{0}</TITLE>\n</HEAD>\n<BODY>\n<H1>{0}</H1>\n<H2>Error {1}</H2>\n</BODY>\n</HTML>\n"
PLAYING, PAUSED, LOADING, ENDED = 1, 2, 3, 0


class LivingRoom:
    def __init__(self):
        self.code, self.screen, self.name = "123456789012", "screen-1", "Living room TV"
        self.on = True  # whether the TV shows the app
        self.app = "TVHTML5"
        self.token = "token-1"  # the one that is good now
        self.reachable = True  # whether YouTube answers at all
        self.heard = []  # what the TV was told: (command, {values})
        self.binds = 0
        self.listens = 0
        self.playing = None  # {"videoId", "state", "currentTime", "duration"}
        self.volume = {"volume": 30, "muted": "false"}
        self.autoplay = "ENABLED"
        self.queue = []
        self.pieces = None  # bytes at a time, or everything at once
        self.takes = 0  # seconds until somebody is greeted
        self.lost = 0  # how many answers to wishes don't arrive, although the wishes did
        self._remotes = {}  # sid → what is known about this remote control
        self._numbers = itertools.count(1)
        room = self

        class Ask(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *_):
                pass

            def answer(self, status, body=b"", kind="application/json; charset=UTF-8"):
                body = body.encode() if isinstance(body, str) else body
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def refuse(self, status, why):
                self.answer(status, REFUSED.format(why, status), "text/html; charset=UTF-8")

            def do_POST(self):
                place, _, asked = self.path.partition("?")
                said = self.rfile.read(int(self.headers["Content-Length"] or 0)).decode()
                room.agent = self.headers["User-Agent"]
                with contextlib.suppress(OSError):
                    room.post(self, place.removeprefix("/api/lounge/"), dict(urllib.parse.parse_qsl(asked)), dict(urllib.parse.parse_qsl(said, keep_blank_values=True)))

            def do_GET(self):
                with contextlib.suppress(OSError):
                    room.listen(self, dict(urllib.parse.parse_qsl(self.path.partition("?")[2])))
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ask)
        self._server.daemon_threads = True
        self.address = f"http://127.0.0.1:{self._server.server_port}"
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        self.hang_up()
        self._server.shutdown()
        self._server.server_close()

    # ---- what happens in the living room

    def tell(self, name, **values):
        """The TV says something to all its remote controls."""
        for remote in list(self._remotes.values()):
            remote["news"].put([name, *([{key: str(value) for key, value in values.items()}] if values else [])])

    def switch(self, on):
        self.on = on
        if on:
            self.tell("loungeStatus", queueId="RQ1", devices=json.dumps(self._devices()))
        else:
            self.playing = None
            self.tell("loungeScreenDisconnected")

    def play(self, video, state=PLAYING, at=0):
        self.playing = {"videoId": video, "state": state, "currentTime": at, "duration": 200}
        self.tell("nowPlaying", **self._now())

    def become(self, state, at=None):
        """Somebody uses the TV's own remote control, or the song has ended."""
        self.playing.update({"state": state} | ({} if at is None else {"currentTime": at}))
        self.tell("onStateChange", **{key: value for key, value in self.playing.items() if key != "videoId"})

    def go_on(self):
        """The song ends, and the next one of the queue begins."""
        self.become(ENDED, 200)
        after = self.queue[self.queue.index(self.playing["videoId"]) + 1:]
        if after:
            self.play(after[0])

    def hang_up(self):
        """Every long answer ends, as it does after a while. Those who listened may do so again."""
        for remote in list(self._remotes.values()):
            remote["news"].put(None)

    def forget(self):
        """YouTube doesn't know its remote controls any more."""
        for sid in list(self._remotes):
            self._remotes.pop(sid)["news"].put(None)

    @property
    def remotes(self):
        return len(self._remotes)

    def commands(self, *names):
        return [(name, values) for name, values in self.heard if name in names]

    # ---- what the remote controls ask

    def post(self, ask, place, asked, said):
        if not self.reachable:
            return ask.refuse(503, "Service Unavailable")
        if place == "pairing/get_screen":
            if said.get("pairing_code") != self.code:
                return ask.refuse(404, "Not Found")
            return ask.answer(200, json.dumps({"screen": {"name": self.name, "screenId": self.screen, "loungeToken": self.token, "accessType": "permanent"}}))
        if place == "pairing/get_lounge_token_batch":  # everybody gets one, whether there is such a TV or not
            tokens = {screen: self.token if screen == self.screen else f"token of {screen}" for screen in said["screen_ids"].split(",")}
            return ask.answer(200, json.dumps({"screens": [{"screenId": screen, "loungeToken": token, "expiration": 1799248545093} for screen, token in tokens.items()]}))
        if place == "pairing/get_screen_availability":
            on = self.on and self.token in said["lounge_token"].split(",")
            return ask.answer(200, json.dumps({"screens": [{"loungeToken": self.token, "status": "online"}]} if on else {}))
        if place != "bc/bind":
            return ask.refuse(404, "Not Found")
        token = asked.get("loungeIdToken") or said.get("loungeIdToken")
        if token != self.token:
            return ask.refuse(401, f"Invalid lounge id token: {token}")
        if "SID" not in asked:
            return self._greet(ask, int(asked["RID"]), said)
        if not (remote := self._remotes.get(asked["SID"])):
            return ask.refuse(400, "Unknown SID")
        if int(asked["RID"]) not in (remote["request"], remote["request"] + 1):  # they count, and what is said again has its number again
            self._remotes.pop(asked["SID"])["news"].put(None)
            return ask.answer(401, "")
        remote["request"] = int(asked["RID"])
        if said.get("TYPE") == "terminate":
            self._remotes.pop(asked["SID"])["news"].put(None)
            self.heard.append(("goodbye", {}))
            return ask.answer(200, "")
        for i in range(int(said["count"])):
            start = f"req{i}_"
            values = {key.removeprefix(start): value for key, value in said.items() if key.startswith(start)}
            number = int(said["ofs"]) + i
            if number > remote["said"]:  # what came twice counts once
                remote["said"] = number
                self._do(values.pop("_sc"), values)
        if self.lost:
            self.lost -= 1
            return None
        return ask.answer(200, "7\n[1,5,0]\n", "text/plain; charset=utf-8")

    def _greet(self, ask, request, said):
        self.binds += 1
        time.sleep(self.takes)
        self.greeting = said
        sid = f"SID{next(self._numbers)}"
        remote = self._remotes[sid] = {"news": queue.Queue(), "number": 0, "said": 0, "sent": [], "request": request}
        first = [["c", sid, "", 8], ["S", f"session-{sid}"], ["loungeStatus", {"queueId": "RQ1", "devices": json.dumps(self._devices())}],
                 ["onAutoplayModeChanged", {"autoplayMode": self.autoplay}], ["onPlaylistModeChanged", {"shuffleEnabled": "false", "loopEnabled": "false"}],
                 *([["onVolumeChanged", {k: str(v) for k, v in self.volume.items()}], ["nowPlaying", self._now()]] if self.on else [])]
        return ask.answer(200, self._part(remote, first), "text/plain; charset=utf-8")

    def _devices(self):
        screen = {"type": "LOUNGE_SCREEN", "name": self.name, "id": "tv", "deviceInfo": json.dumps({"brand": "Test", "model": "Screen", "clientName": self.app})}
        return [{"type": "REMOTE_CONTROL", "name": "Musify", "id": "me"}] + ([screen] if self.on else [])

    def _now(self):
        if not self.playing:
            return {}
        return {key: str(value) for key, value in {**self.playing, "listId": "RQ1", "currentIndex": 0}.items()}

    @staticmethod
    def _part(remote, news):
        events = []
        for item in news:
            events.append([remote["number"], item])
            remote["number"] += 1
        remote["sent"] += events
        text = json.dumps(events, indent=0, ensure_ascii=False) + "\n"
        return f"{len(text)}\n{text}"

    # ---- the long answer that brings the news

    def listen(self, ask, asked):
        self.listens += 1
        remote = self._remotes.get(asked.get("SID"))
        if not self.reachable:
            return ask.refuse(503, "Service Unavailable")
        if asked.get("loungeIdToken") != self.token:
            return ask.refuse(401, "Expired")
        if not remote:
            return ask.refuse(400, "Unknown SID")
        ask.send_response(200)
        ask.send_header("Content-Type", "text/plain; charset=utf-8")
        ask.send_header("Transfer-Encoding", "chunked")
        ask.end_headers()

        def write(text):
            data = text.encode()
            for at in range(0, len(data), self.pieces or len(data)):
                piece = data[at:at + (self.pieces or len(data))]
                ask.wfile.write(f"{len(piece):x}\r\n".encode() + piece + b"\r\n")
                ask.wfile.flush()
        missed = [event for event in remote["sent"] if event[0] > int(asked["AID"])]
        if missed:
            text = json.dumps(missed) + "\n"
            write(f"{len(text)}\n{text}")
        write(self._part(remote, [["noop"]]))
        while (news := remote["news"].get()) is not None:
            write(self._part(remote, [news]))
        ask.wfile.write(b"0\r\n\r\n")
        return None

    # ---- what the TV does

    def _do(self, command, values):
        self.heard.append((command, values))
        if not self.on:
            return
        match command:
            case "setPlaylist":
                self.queue = values.get("videoIds", values["videoId"]).split(",")
                self._show_queue()
                self.play(values["videoId"], at=float(values.get("currentTime", 0)))
            case "addVideo":
                self.queue.append(values["videoId"])
                self._show_queue()
            case "removeVideo":
                self.queue = [video for video in self.queue if video != values["videoId"]]
                self._show_queue()
            case "stopVideo":
                self.playing = None
                self.tell("nowPlaying")
            case "play" | "pause" if self.playing:
                self.become(PLAYING if command == "play" else PAUSED)
            case "seekTo" if self.playing:
                self.become(self.playing["state"], float(values["newTime"]))
            case "setVolume":
                self.volume = {"volume": int(values["volume"]), "muted": values["muted"]}
                self.tell("onVolumeChanged", **self.volume)
            case "setAutoplayMode":
                if self.autoplay != "UNSUPPORTED":
                    self.autoplay = values["autoplayMode"]
                self.tell("onAutoplayModeChanged", autoplayMode=self.autoplay)
            case "getNowPlaying":
                self.tell("nowPlaying", **self._now())
            case "getVolume":
                self.tell("onVolumeChanged", **self.volume)

    def _show_queue(self):
        self.tell("playlistModified", listId="RQ1", **({"firstVideoId": self.queue[0], "videoId": self.queue[0], "currentIndex": 0} if self.queue else {}))
