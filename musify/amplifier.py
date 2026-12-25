# SPDX-License-Identifier: MIT
"""Everything that makes sound outside of the web page, and what the sound settings do to all of the music."""

import os
import pathlib
import threading
import time

from .levelling import Ear, Levelling, measure
from .native import NativePlayer
from .reading import File, Reading
from .sound import Sound, tidy
from .words import tr

READ_WITHIN = 60  # seconds that a song may take to be read before it is measured
LOOK_EVERY = 0.2


class Amplifier:
    """`local` knows the files, and `shares` those of them that are on other computers. `tell(message)` reaches the page and `say(text)`
    the listener; `later(work, done)` does slow work on the side. `sink` makes something that the sound of files goes into. Without it,
    that is the computer's own output."""

    def __init__(self, library, local, shares, tell, later, say, sink=lambda: None):
        self._library, self._local, self._shares, self._tell, self._sink = library, local, shares, tell, sink
        self._closing = threading.Event()
        self.players = {}  # for files: "files", and "spare" for when two songs overlap. They are made when they are needed
        self._common = {"volume": 1.0, "speed": 1.0}
        self._sound = Sound(lambda: say(tr("The sound settings have no effect, because PipeWire doesn't answer")))
        ear = Ear(lambda *heard: self._levelling.heard(*heard), lambda volume: self._levelling.sure(volume), later)
        self._levelling = Levelling(self._sound.level, self._known, library.keep_loudness, self._measure, later, ear.listen)

    def use(self, wish):
        """The sound settings, as in sound.py."""
        wish = tidy(wish)
        self._sound.use(wish)
        self._levelling.use(wish["levelling"], wish["level"])

    def show(self, state):
        """What plays now, as the page tells it."""
        self._levelling.show(state)

    def stop(self):
        for player in self.players.values():
            player.stop()

    def close(self):
        self._closing.set()
        self._levelling.close()
        self.stop()
        self._sound.close()

    # ---- files

    def command(self, name, command, *values):
        """What the page wants from one of the players."""
        if command in self._common:
            self._common[command] = values[0]
        player = self.players.get(name) or (self._make(name) if command in ("load", "fade") else None)
        if not player:
            return
        if command == "load":
            track_id, start, play = values
            if source := self._source(track_id):
                player.load(track_id, source, start, play)
            else:
                player.stop()
                self._heard(name, "error", {"reason": "refused", "message": tr("That file is no longer there")}, track_id)
        elif command == "follow":
            source = values[0] and self._source(values[0])
            player.follow(values[0] if source else None, source)
        else:
            {"play": player.play, "pause": player.pause, "stop": player.stop, "seek": player.seek, "fade": player.fade, "hold": player.hold,
             "volume": player.set_volume, "speed": player.set_speed}[command](*values)

    def _make(self, name):
        player = self.players[name] = NativePlayer(lambda *news: self._heard(name, *news), self._sink())
        player.set_volume(self._common["volume"])
        player.set_speed(self._common["speed"])
        return player

    def _heard(self, name, kind, data, track_id):
        self._tell({"type": "native", "player": name, "kind": kind, "data": data, "id": track_id})

    def _source(self, track_id):
        """What a player needs to play it. None if there is no such file; of those that are far away, that shows when they are read."""
        path = self._local.path(track_id)
        if path and self._shares.line_to(path):
            return Reading(lambda: self._shares.open(path), pathlib.Path(path).suffix, self._shares.silent(path))
        return File(pathlib.Path(path).as_uri()) if path and os.path.exists(path) else None

    # ---- how loud songs are

    def _known(self, track_id):
        changed = 0
        if track_id.startswith("local:"):
            path = self._local.path(track_id) or ""
            try:
                changed = self._local.changed(track_id) if self._shares.line_to(path) else os.stat(path).st_mtime
            except OSError:
                return None
        return self._library.loudness(track_id, since=changed)

    def _measure(self, track_id):
        """This is done on the side. A song from another computer comes first to those who listen, and is measured from what they have."""
        source = self._source(track_id)
        if isinstance(source, Reading):
            source, end = None, time.monotonic() + READ_WITHIN
            while not source and time.monotonic() < end and not self._closing.wait(LOOK_EVERY):
                source = next(filter(None, (player.once_more(track_id) for player in list(self.players.values()))), None)
        return source and measure(source)
