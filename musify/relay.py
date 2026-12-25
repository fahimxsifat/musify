# SPDX-License-Identifier: MIT
"""The way to those who listen along: a room of a message service like ntfy.sh.

The interface encrypts everything that is said there (see party.js), so neither the service nor this
file knows what it is about. Messages only reach those who listen right then; nothing is kept.
"""

import contextlib
import ipaddress
import json
import re

import gi
import requests

gi.require_version("Soup", "3.0")
from gi.repository import GLib, Soup  # noqa: E402

from . import web  # noqa: E402
from .listening import Listening  # noqa: E402
from .words import tr  # noqa: E402

SERVICE = "ntfy.sh"  # unless the listener has one of their own; the interface knows it too
QUIETLY = {"Cache": "no", "Firebase": "no"}  # not kept, and not passed on to phones
PAUSES = (1, 2, 4, 8, 15, 30)  # seconds before the next try
SETTLING = 0.3  # seconds; news about the network comes in bursts
SILENT_AT_MOST = 120  # seconds; the service gives a sign of life every 45
TAKES_AT_MOST = (5, 10)  # seconds, to reach the service and until it answers
LAST_WORDS_TAKE = (1, 1)
LONGEST = 1 << 16  # bytes of a message, with everything around it
SERVER = re.compile(r"(?!-)[a-z0-9-]+(\.[a-z0-9-]+)*(:\d{1,5})?", re.IGNORECASE)
ROOM = re.compile(r"[0-9a-f]{32}")
AT_HOME = (".local", ".lan", ".home", ".internal")


class RelayError(Exception):
    """Something the listener should be told, in words that make sense to them."""


def cut_off():
    return RelayError(tr("That didn't reach the others. Check your internet connection."))


def address(server):
    """Computers in a home network have no certificates. Everything is encrypted anyway."""
    name, _, port = server.partition(":")
    if len(server) > 253 or not SERVER.fullmatch(server) or int(port or 0) > 65535:
        raise RelayError(tr("“{address}” isn't the address of a message service", address=server[:40]))
    try:
        at_home = ipaddress.ip_address(name).is_private
    except ValueError:
        at_home = "." not in name or name.endswith(AT_HOME)
    return f"{'http' if at_home else 'https'}://{server}"


class Relay:
    """`tell` hears {"on": bool} when the connection comes or goes, and {"text": str} when somebody says something."""

    def __init__(self):
        self.tell = lambda news: None
        self._mouth = web.Session()
        self._place = self._will = None
        self._ear = None  # the connection that listens
        self._waiting = 0
        self._failures = 0
        self._on = False

    # ---- what the window and the interface use

    def open(self, server, room, will):
        """Listens in a room until `close`. `will` is said there if the app ends before that."""
        self._will = will
        if (server, room) == self._place:
            if self._on:
                self.tell({"on": True})
            return
        self._let_go()
        self._place, self._failures = (server, room), 0
        self._listen()

    def close(self):
        self._let_go()
        self._place = self._will = None

    def again(self):
        """The computer was asleep or is in another network, so the connection may be dead without knowing it."""
        if self._place:
            self._failures = 0
            self._lost(self._ear, pause=SETTLING)

    def leave(self):
        """The app ends."""
        place, will = self._place, self._will
        self.close()
        if will:
            with contextlib.suppress(RelayError):
                self.say(*place, will, LAST_WORDS_TAKE)

    def say(self, server, room, text, patience=TAKES_AT_MOST):
        """May be used on a worker thread. Gives the service's time, in seconds."""
        if not ROOM.fullmatch(room):
            raise RelayError(tr("That didn't reach the others"))
        try:
            with self._mouth.post(f"{address(server)}/{room}", text.encode(), headers=QUIETLY, timeout=patience, stream=True, allow_redirects=False) as answer:
                status, said = answer.status_code, answer.raw.read(LONGEST, decode_content=True)
            if status == 200:
                return int(json.loads(said)["time"])
        except (requests.RequestException, OSError, ValueError, KeyError, TypeError) as error:
            raise cut_off() from error
        if status == 429 and b"quota" in said:
            raise RelayError(tr("That didn't reach the others: {server} passes on no more messages from you today. The preferences have a place for another service.",
                                server=server))
        raise RelayError(tr("That didn't reach the others: {server} is busy. Try again in a moment.", server=server)) if status == 429 else cut_off()

    # ---- listening

    def _listen(self):
        self._waiting = 0
        server, room = self._place
        rest = b""

        def heard(data):
            nonlocal rest
            *lines, rest = (rest + data).split(b"\n")
            for line in lines:
                if ear is self._ear:
                    self._hear(line)
            if len(rest) > LONGEST:
                self._lost(ear)
        ear = self._ear = Listening(Soup.Message.new("GET", f"{address(server)}/{room}/json"), heard, lambda _status: self._lost(ear), SILENT_AT_MOST)

    def _hear(self, line):
        try:
            news = json.loads(line)
        except ValueError:
            return
        match news:
            case {"event": "open"}:
                self._on, self._failures = True, 0
                self.tell({"on": True})
            case {"event": "message", "message": str(text)}:
                self.tell({"text": text})

    def _lost(self, ear, pause=None):
        if ear is not self._ear:  # an older connection
            return
        was_on = self._on
        self._let_go()
        if was_on:
            self.tell({"on": False})
        if pause is None:
            pause = PAUSES[min(self._failures, len(PAUSES) - 1)]
            self._failures += 1
        self._waiting = GLib.timeout_add(round(pause * 1000), self._listen)

    def _let_go(self):
        if self._waiting:
            GLib.source_remove(self._waiting)
        self._waiting, self._on = 0, False
        ear, self._ear = self._ear, None
        if ear:
            ear.stop()
