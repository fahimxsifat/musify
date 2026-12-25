# SPDX-License-Identifier: MIT
"""Shows friends on Discord what is playing, if the listener wants that.

Discord's app listens on a socket on this computer. A message there is its kind, its length and JSON. All of it
happens on a thread of its own, because that app may be missing, busy or just starting.
"""

import contextlib
import itertools
import json
import os
import pathlib
import re
import select
import socket
import struct
import threading
import time

from .listens import SONG, AccountError
from .words import tr

ACCOUNT = "account.discord"
HELLO, MESSAGE, GOODBYE, ASK, ANSWER = range(5)
LISTENING = 2
SONG_TITLE = 2  # "Listening to One More Time" in the list of friends, instead of the application's name
NEEDED = ("type", "details", "state", "timestamps")
SHORTEST, LONGEST = 2, 128  # letters in a line
LONGEST_ADDRESS = 256
ON_TIME = 3  # seconds that a song may be from where friends think it is
PLACES = ("discord-ipc-*", "app/*/discord-ipc-*", ".flatpak/*/xdg-run/discord-ipc-*", "snap.*/discord-ipc-*")


class Unknown(ConnectionError):
    """Discord doesn't know the application."""


def line(text):
    return (text if len(text) <= LONGEST else text[:LONGEST - 1] + "…").ljust(SHORTEST, "\u2800")  # an empty letter that isn't cut off


def activity(state, now):
    """What friends see of a song that plays, or None."""
    track = state["track"]
    if not track or state["status"] not in ("playing", "loading"):
        return None
    speed, length = state.get("speed") or 1, track.get("duration")
    start = now - (state.get("pos") or 0) / speed
    seen = {"type": LISTENING, "status_display_type": SONG_TITLE, "details": line(track["title"]),
            "timestamps": {"start": round(start * 1000), **({"end": round((start + length / speed) * 1000)} if length else {})}}
    if artists := ", ".join(artist["name"] for artist in track.get("artists") or []):
        seen["state"] = line(artists)
    picture, album = track.get("thumb") or "", (track.get("album") or {}).get("name")
    if picture.startswith("https://") and len(picture) <= LONGEST_ADDRESS:
        seen["assets"] = {"large_image": picture, **({"large_text": line(album)} if album else {})}
    if not track["id"].startswith("local:"):
        seen["buttons"] = [{"label": tr("Listen on YouTube Music"), "url": SONG + track["id"]}]
    return seen


def is_news(wish, told):
    """Whether friends would see a difference."""
    if not wish or not told:
        return wish != told
    apart = abs(wish["timestamps"]["start"] - told["timestamps"]["start"]) / 1000
    return apart > ON_TIME or any(wish.get(key) != value for key, value in told.items() if key != "timestamps")


class Link:
    """A connection to Discord's app."""

    def __init__(self, path, application):
        self.application = application
        self._socket = socket.socket(socket.AF_UNIX)
        self._socket.settimeout(3)
        self._number = itertools.count(1)
        try:
            self._socket.connect(str(path))
            self._say(HELLO, {"v": 1, "client_id": application})
            self.listen()
        except BaseException:
            self.close()
            raise

    def fileno(self):
        return self._socket.fileno()

    def _say(self, kind, what):
        words = json.dumps(what).encode()
        self._socket.sendall(struct.pack("<II", kind, len(words)) + words)

    def _hear(self, length):
        heard = b""
        while len(heard) < length:
            more = self._socket.recv(length - len(heard))
            if not more:
                raise ConnectionError
            heard += more
        return heard

    def listen(self):
        """One message. Says whether it is a complaint."""
        kind, length = struct.unpack("<II", self._hear(8))
        words = self._hear(length)
        if kind == GOODBYE:
            raise Unknown(words.decode(errors="replace"))
        said = json.loads(words)
        if kind == ASK:
            self._say(ANSWER, said)
        return kind == MESSAGE and said.get("evt") == "ERROR"

    def tell(self, seen):
        self._say(MESSAGE, {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": seen}, "nonce": str(next(self._number))})

    def close(self):
        self._socket.close()


class Discord:
    """`pause` is the least time between two messages, and `again` the time until it looks for a missing Discord again, in seconds."""

    def __init__(self, library, folder=None, pause=4, again=15):
        self._library = library
        self._folder = pathlib.Path(folder or os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        self._pause, self._again = pause, again
        self._application, self._wish, self._closed = None, None, False
        self._thread = None
        self._ear, self._mouth = socket.socketpair()  # wakes the thread
        self._use(library.get(ACCOUNT))

    @property
    def connected(self):
        return bool(self._application)

    def connect(self, typed):
        """With an application ID that the listener got from Discord. This may take a moment."""
        application = typed.strip()
        if not re.fullmatch(r"\d{17,20}", application):
            raise AccountError(tr("An application ID has 17 to 20 digits"))
        try:
            self._knock(application).close()
        except Unknown as problem:
            raise AccountError(tr("Discord doesn't know this application ID")) from problem
        except OSError:
            pass  # it isn't running; it will hear about the music when it is
        self._library.put(ACCOUNT, application)
        self._use(application)

    def leave(self):
        self._library.put(ACCOUNT, None)
        self._use(None)

    def _knock(self, application):
        """A connection to the first Discord that answers."""
        problem = ConnectionError()  # there is none
        for path in itertools.chain.from_iterable(sorted(self._folder.glob(place)) for place in PLACES):
            try:
                return Link(path, application)
            except OSError as this:
                problem = this
        raise problem

    def _use(self, application):
        self._application = application
        self._wake()
        if application and not self._thread:
            self._thread = threading.Thread(target=self._run, name="discord", daemon=True)
            self._thread.start()

    def show(self, state):
        """What plays. This can be called for every little change."""
        self._wish = activity(state, time.time())
        self._wake()

    def _wake(self):
        if self._thread and not self._closed:
            with contextlib.suppress(BlockingIOError):
                self._mouth.send(b"!", socket.MSG_DONTWAIT)  # when it is full, the thread is awake anyway

    def close(self):
        self._closed = True
        if self._thread:
            self._mouth.shutdown(socket.SHUT_RDWR)
            self._thread.join(1)

    def _run(self):
        link = told = wait = None
        last = -self._pause
        while not self._closed:
            ready, _, _ = select.select([self._ear, *([link] if link else [])], [], [], wait)
            if self._ear in ready:
                self._ear.recv(4096)
            application, wish, wait = self._application, self._wish, None
            try:
                if link and link.application != application:
                    link.close()
                    link = told = None
                elif link in ready and link.listen() and told and not told.keys() <= set(NEEDED):
                    told = {key: value for key, value in told.items() if key in NEEDED}
                    link.tell(told)
                if application and wish and not link:
                    link = self._knock(application)
                if link and is_news(wish, told):
                    wait = last + self._pause - time.monotonic()
                    if wait <= 0:
                        link.tell(wish)
                        told, wait, last = wish, None, time.monotonic()
            except (OSError, ValueError):  # it isn't there, or no longer
                if link:
                    link.close()
                link = told = None
                wait = self._again
        if link:
            link.close()
