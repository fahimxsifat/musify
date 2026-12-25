"""Stands in for a song on another computer, which can be slow, stuck, broken or gone."""

import threading
import time


class FarFile:
    """The file at `path`, as `open()` gives it. Each reading takes `pause` seconds and brings at most `portion` bytes.

    From the byte `stuck_from` on nothing comes, but for the very end, until `go_on()`. `problems` are raised one after the other when
    it is opened, and `accidents` when it is read."""

    def __init__(self, path):
        self.path, self.size = path, path.stat().st_size
        self.pause, self.portion, self.stuck_from = 0, None, None
        self.problems, self.accidents = [], []
        self.read_at, self.opened, self.closed = [], 0, 0  # what has happened to it
        self._goes_on = threading.Event()

    def go_on(self):
        self.stuck_from = None
        self._goes_on.set()

    def open(self):
        self.opened += 1
        if self.problems:
            raise self.problems.pop(0)
        return _Opened(self)


class _Opened:
    def __init__(self, far):
        self._far, self._file = far, open(far.path, "rb", buffering=0)

    def seek(self, *place):
        return self._file.seek(*place)

    def read(self, size):
        far, at = self._far, self._file.tell()
        far.read_at.append(at)
        time.sleep(far.pause)
        if far.stuck_from is not None and at + size > far.stuck_from and (at == 0 or at + size < far.size):
            far._goes_on.wait()
        if far.accidents:
            raise far.accidents.pop(0)
        return self._file.read(min(size, far.portion or size))

    def close(self):
        self._far.closed += 1
        self._file.close()
