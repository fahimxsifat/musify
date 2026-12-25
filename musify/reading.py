# SPDX-License-Identifier: MIT
"""Songs on other computers. A thread reads them into memory, and GStreamer gets them from there. So neither the window nor the music
ever waits for the network. (While it opens or closes such a file by itself, or asks how long it is, everything would stand still if the
other computer doesn't answer.)"""

import errno
import itertools
import os
import threading

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from .shares import ShareError  # noqa: E402
from .words import tr  # noqa: E402

BLOCK = 256 * 1024  # bytes that are read in one go
ROOM = 64 * 1024 * 1024  # for one song
ENOUGH = 512 * 1024  # to go on with after a wait
NOTICED = 300  # milliseconds that GStreamer can wait for something without being heard
PAUSES = (1, 1, 2, 4, 8, 15)  # seconds before the next try

NUMBERS = itertools.count(1)


class File:
    """A song on this computer: GStreamer reads that by itself. This has what the player wants to know of a `Reading`."""

    is_open = is_full = is_good = True
    problem = None

    def __init__(self, uri):
        self.uri = uri

    def begin(self, hear):
        pass

    def feed(self, source):
        pass

    def close(self):
        pass


class Reading:
    """`open_file()` gives the file, and may take its time. `ending` is that of its name: GStreamer looks for this kind first, instead
    of for signs of every kind all over the song.

    After `begin(hear)`, `hear(news)` is told in the window's thread: "open", it can be played; "full", all of it is there, or as much
    as there is room for; "waiting", GStreamer wants something that isn't there yet; "flowing", there is enough again; "failed", it
    can't be opened. `problem` is what stands in the way at the moment, and `silent` what to say if there is just no answer."""

    def __init__(self, open_file, ending="", silent=None):
        self.uri = f"appsrc://{next(NUMBERS)}/song{ending}"
        self.silent = silent or ShareError(tr("The other computer doesn't answer"))
        self.problem = None
        self.is_open = self.is_full = False
        self._open_file, self._ending, self._hear = open_file, ending, None
        self._change = threading.Condition()  # whoever holds this can change what follows; for a moment only
        self._size, self._blocks = 0, {}
        self._closed = False
        self._source, self._handlers = None, ()  # the part of GStreamer that gets the song
        self._at = 0  # where it goes on
        self._wish = None  # how many bytes it wants from there and hasn't got yet
        self._wishes = 0  # that had to wait
        self._waiting = False  # and whether that has been told

    @property
    def is_good(self):
        """Whether it still can be played."""
        return not self._closed and (self.is_open or not self.problem)

    def begin(self, hear):
        """If it has been begun already, this is only about who hears of it from now on."""
        begun, self._hear = self._hear, hear
        if not begun:
            threading.Thread(target=self._work, name="reading", daemon=True).start()

    def once_more(self):
        """The same song for somebody else. If all of it is in memory, it isn't read again."""
        other = Reading(self._open_file, self._ending, self.silent)
        with self._change:
            if self.is_full and len(self._blocks) * BLOCK >= self._size:
                other._size, other._blocks, other.is_open, other.is_full = self._size, dict(self._blocks), True, True
        return other

    def close(self):
        """Nobody needs it any more. If it is stuck in the middle of something, this doesn't wait for that."""
        with self._change:
            self._closed, self._hear = True, None
            self._blocks.clear()
            self._change.notify_all()
        self._let_go()

    def _tell(self, news):
        def tell():
            if self._hear:
                self._hear(news)
        GLib.idle_add(tell, priority=GLib.PRIORITY_DEFAULT)

    # ---- reading. This is the thread

    def _work(self):
        file, tries = None, 0
        while (number := self._next()) is not None:
            try:
                file = file or self._open_file()
                if not self.is_open:
                    self._size = file.seek(0, os.SEEK_END)
                self._keep(number, self._read(file, number))
                tries = 0
            except Exception as problem:  # whatever it is, the listener has to hear of it
                self.problem = problem if isinstance(problem, ShareError) else self.silent
                file = self._put_down(file)
                if not self.is_open:
                    self._tell("failed")
                    return
                self._pause(PAUSES[min(tries, len(PAUSES) - 1)])
                tries += 1
        self._put_down(file)

    @staticmethod
    def _put_down(file):
        try:
            if file:
                file.close()
        except OSError:
            pass

    def _next(self):
        """Which block is to be read. This waits until there is one; None if that won't happen any more."""
        with self._change:
            while not self._closed:
                number = self._missing() if self.is_open else 0
                if number is not None:
                    return number
                if not self.is_full:
                    self.is_full = True
                    self._tell("full")
                if self._size <= ROOM:
                    return None
                self._change.wait()
            return None

    def _missing(self):
        """What comes after the place where GStreamer is, as far as there is room; and then what is before it."""
        here, count = self._at // BLOCK, -(-self._size // BLOCK)
        if len(self._blocks) == 1:  # many kinds of files have something at their end without which the music can't begin
            return count - 1 if count > 1 else None
        wanted = itertools.chain(range(here, count), range(here)) if self._size <= ROOM else range(here, min(count, here + self._room() * 3 // 4))
        return next((number for number in wanted if number not in self._blocks), None)

    def _room(self):
        """How many blocks are kept. If GStreamer wants a lot in one go, it gets that all the same."""
        return max(ROOM, 2 * (self._wish or 0)) // BLOCK + 1

    def _read(self, file, number):
        """The network can bring it in parts."""
        begin = file.seek(number * BLOCK)
        missing, parts = min(BLOCK, self._size - begin), []
        while missing:
            part = file.read(missing)
            if not part:  # that isn't the end: the other computer has gone
                raise OSError(errno.EIO, os.strerror(errno.EIO))
            parts.append(part)
            missing -= len(part)
        return b"".join(parts)

    def _keep(self, number, block):
        with self._change:
            if self._closed:
                return
            self._blocks[number] = block
            while len(self._blocks) > self._room():
                first = min(self._blocks)
                del self._blocks[first if first < self._at // BLOCK else max(self._blocks)]
            self.problem = None
            if not self.is_open:
                self.is_open = True
                self._tell("open")
            self._answer()

    def _pause(self, seconds):
        """Before the next try; not if something new is wanted."""
        with self._change:
            if not self._closed:
                self._change.wait(seconds)

    # ---- handing over. GStreamer asks in threads of its own, and these answer at once

    def feed(self, source):
        """GStreamer begins with the song, or once more, and this is the part of it that wants to have it."""
        self._let_go()
        with self._change:
            self._source, self._at, self._wish = source, 0, None
        source.set_property("stream-type", "random-access")
        source.set_property("size", self._size)
        self._handlers = (source.connect("seek-data", self._jump), source.connect("need-data", self._need))

    def _let_go(self):
        for handler in self._handlers:
            self._source.disconnect(handler)
        self._source, self._handlers = None, ()

    def _jump(self, _source, to):
        with self._change:
            self._at, self._wish = to, None
            self._change.notify_all()
        return True

    def _need(self, _source, size):
        with self._change:
            self._wish = size
            self._answer()
            if self._wish:
                self._wishes += 1
                GLib.timeout_add(NOTICED, self._notice, self._wishes)
                self._change.notify_all()

    def _notice(self, wish):
        """Whether GStreamer still waits for that."""
        with self._change:
            if self._wish and self._wishes == wish and not self._waiting:
                self._waiting = True
                self._tell("waiting")
        return False

    def _answer(self):
        if self._wish:
            end = min(self._at + self._wish, self._size)
            if self._at >= self._size:
                self._wish = None
                self._source.emit("end-of-stream")
            elif self._has(self._at, end):
                first = self._at // BLOCK
                data = b"".join(self._blocks[number] for number in range(first, -(-end // BLOCK)))[self._at - first * BLOCK:end - first * BLOCK]
                self._wish = None
                if self._source.emit("push-buffer", Gst.Buffer.new_wrapped(data)) == Gst.FlowReturn.OK:  # not if it is about to jump
                    self._at = end
        if self._waiting and not self._wish and self._has(self._at, min(self._at + ENOUGH, self._size)):
            self._waiting = False
            self._tell("flowing")

    def _has(self, begin, end):
        return all(number in self._blocks for number in range(begin // BLOCK, -(-end // BLOCK)))
