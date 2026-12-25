# SPDX-License-Identifier: MIT
"""Backups that make themselves: once a day, into a folder that the listener has chosen."""

import datetime
import hashlib
import itertools
import json
import os
import pathlib
import threading
import time

from .local import Here
from .words import plural

KEPT = 10  # older ones are thrown away
TOO_LONG = 7  # days without one


def no_backup(days, folder):
    return plural(days, "No backup for {n} day: {folder} can't be reached", "No backup for {n} days: {folder} can't be reached", folder=folder)


def written(library):
    """What is in a backup."""
    return json.dumps(library.export(), ensure_ascii=False)


class Backups:
    """`shares` opens the folder if it is on another computer; see shares.py. When nobody waits for that computer any longer, the work
    there goes on alone. So whose turn it is counts for the work, and not for those who wait."""

    def __init__(self, library, clock=time.time):
        self._library, self._clock = library, clock
        self.shares = Here()
        self._turn = threading.Lock()

    def _state(self):
        """`at` is when all was well the last time, `made` the names of its own files, and `mark` tells the latest from others."""
        kept = self._library.get("backups")
        return {"folder": "", "on": False, "at": 0, "mark": "", "made": [], **(kept if isinstance(kept, dict) else {})}

    @property
    def folder(self):
        """Where they go, or nothing."""
        state = self._state()
        return state["folder"] if state["on"] else ""

    @property
    def behind(self):
        """For how many days there should have been one."""
        state = self._state()
        return (self._day(self._clock()) - self._day(state["at"])).days if state["on"] else 0

    @staticmethod
    def _day(at):
        return datetime.date.fromtimestamp(at)

    def use(self, folder):
        """From now on they go into this folder, and the first one right away. Raises OSError if that can't be."""
        def work():
            with self._turn:
                state = self._state()
                same = folder == state["folder"]
                self._make({**state, "folder": folder, "on": True, "made": state["made"] if same else [], "mark": state["mark"] if same else ""})
        self.shares.work_in(folder, work)

    def stop(self):
        with self._turn:
            self._library.put("backups", {**self._state(), "on": False})

    def keep_up(self):
        """Makes the one of today, if there is anything new. When that has failed for too long, it says for how many days."""
        def work():
            with self._turn:
                if self.behind:
                    self._make(self._state())
        if not self.behind:
            return None
        try:
            return self.shares.work_in(self.folder, work)
        except OSError:
            return self.behind if self.behind >= TOO_LONG else None

    def _make(self, state):
        folder, made, now = pathlib.Path(state["folder"]), state["made"], self._clock()
        text = written(self._library)
        mark = hashlib.sha256(text.encode()).hexdigest()
        if mark != state["mark"] or not (made and (folder / made[-1]).is_file()):
            name = self._name(folder, made, now)
            self._write(folder / name, text)
            made = [*(other for other in made if other != name), name]
            for old in made[:-KEPT]:
                (folder / old).unlink(missing_ok=True)
        self._library.put("backups", {**state, "at": now, "mark": mark, "made": made[-KEPT:]})

    @staticmethod
    def _name(folder, made, now):
        """The day, and a number if somebody else has a file with that name there."""
        day = time.strftime("Musify backup %Y-%m-%d", time.localtime(now))
        for n in itertools.count(1):
            name = f"{day}.json" if n == 1 else f"{day} ({n}).json"
            if name in made or not (folder / name).exists():
                return name

    @staticmethod
    def _write(path, text):
        """All of it or nothing, also if the disk is full or the power goes."""
        part = path.with_name(f".{path.name}.part")
        try:
            with part.open("w", encoding="utf-8") as file:
                file.write(text)
                file.flush()
                os.fsync(file)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)
