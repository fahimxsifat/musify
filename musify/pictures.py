# SPDX-License-Identifier: MIT
"""Covers of songs that are on other computers. They are kept on this one, so that they show at once, and while the other is off."""

import hashlib
import pathlib
import sqlite3
import threading
import time

ROOM = 300 * 1024 * 1024  # bytes
A_DAY = 24 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS pictures (id TEXT PRIMARY KEY, kind TEXT NOT NULL, data BLOB NOT NULL, used REAL NOT NULL);
CREATE TABLE IF NOT EXISTS songs (id TEXT PRIMARY KEY, stamp TEXT NOT NULL, picture TEXT NOT NULL);
"""


class Pictures:
    """The songs of an album have the same picture, which is kept only once. A song's `stamp` changes whenever its file does.
    All of this is only for speed. So a damaged file is thrown away, and without any room for one there is just nothing kept."""

    def __init__(self, path, room=ROOM, clock=time.time):
        self._path, self._room, self._clock = pathlib.Path(path), room, clock
        self._lock = threading.Lock()
        self._db = None  # not before it is needed
        self._size = 0

    def get(self, song, stamp):
        """(bytes, mime type), or None."""
        def look():
            found = self._db.execute("SELECT data, kind, used, pictures.id FROM songs JOIN pictures ON pictures.id=picture WHERE songs.id=? AND stamp=?",
                                     (song, stamp)).fetchone()
            if not found:
                return None
            data, kind, used, picture = found
            if self._clock() - used > A_DAY:
                self._db.execute("UPDATE pictures SET used=? WHERE id=?", (self._clock(), picture))
            return data, kind
        return self._do(look) if self._path.exists() else None

    def keep(self, song, stamp, picture):
        data, kind = picture
        name = hashlib.sha256(data).hexdigest()[:24]

        def write():
            self._db.execute("INSERT OR REPLACE INTO songs VALUES(?,?,?)", (song, stamp, name))
            if self._db.execute("INSERT OR IGNORE INTO pictures VALUES(?,?,?,?)", (name, kind, data, self._clock())).rowcount:
                self._size += len(data)
            if self._size > self._room:
                self._make_room(name)
        if len(data) <= self._room:
            self._do(write)

    def forget(self, songs):
        """These songs are gone."""
        def write():
            self._db.executemany("DELETE FROM songs WHERE id=?", [(song,) for song in songs])
            self._db.execute("DELETE FROM pictures WHERE id NOT IN (SELECT picture FROM songs)")
            self._measure()
        if songs and self._path.exists():
            self._do(write)

    def _make_room(self, newest):
        """For some more than is needed right now. What wasn't shown for the longest time goes first."""
        for name, size in self._db.execute("SELECT id, LENGTH(data) FROM pictures WHERE id<>? ORDER BY used", (newest,)).fetchall():
            if self._size <= self._room * .8:
                break
            self._db.execute("DELETE FROM pictures WHERE id=?", (name,))
            self._size -= size
        self._db.execute("DELETE FROM songs WHERE picture NOT IN (SELECT id FROM pictures)")

    def _measure(self):
        self._size = self._db.execute("SELECT TOTAL(LENGTH(data)) FROM pictures").fetchone()[0]

    def _open(self):
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(self._path, check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA synchronous=OFF")
        self._db.executescript(SCHEMA)
        self._measure()

    def _do(self, work):
        with self._lock:
            for damaged in (False, True):
                try:
                    if damaged:
                        self._db = None
                        self._path.unlink(missing_ok=True)
                    if not self._db:
                        self._open()
                    return work()
                except (OSError, sqlite3.Error):
                    continue
            self._db = None
            return None
