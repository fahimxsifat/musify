# SPDX-License-Identifier: MIT
"""Answers that take their time: a server that speaks whenever there is something to say."""

import gi

gi.require_version("Soup", "3.0")
from gi.repository import Gio, GLib, Soup  # noqa: E402

from . import web  # noqa: E402

MOST = 1 << 16  # bytes at once


class Listening:
    """Listens to the answer to `request`: `hear` gets every piece of it, and `over` once the status when it has ended.
    That is 0 if there was no answer. It has also ended when nothing came for `silent_at_most` seconds: the connection
    itself doesn't always notice that nobody is there any more. With a `session`, several can share their connections."""

    def __init__(self, request, hear, over, silent_at_most, session=None):
        self._request, self._hear, self._over = request, hear, over
        self._silent_at_most = silent_at_most
        self._watch = 0
        self._wait()
        self._stop = Gio.Cancellable()
        self._own = None if session else Soup.Session(user_agent=web.AGENT)
        (session or self._own).send_async(request, GLib.PRIORITY_DEFAULT, self._stop, self._opened)

    def stop(self):
        """Nothing is heard any more."""
        if not self._stop.is_cancelled():
            GLib.source_remove(self._watch)
            self._stop.cancel()
            if self._own:
                self._own.abort()

    def _wait(self):
        """For the next sign of life."""
        if self._watch:
            GLib.source_remove(self._watch)
        self._watch = GLib.timeout_add(int(self._silent_at_most * 1000), self._end)

    def _opened(self, session, result):
        try:
            stream = session.send_finish(result)
        except GLib.Error:
            stream = None
        if stream and self._request.get_status() == Soup.Status.OK:
            self._read(stream)
        else:
            self._end()

    def _read(self, stream):
        stream.read_bytes_async(MOST, GLib.PRIORITY_DEFAULT, self._stop, self._heard)

    def _heard(self, stream, result):
        try:
            data = stream.read_bytes_finish(result).get_data()
        except GLib.Error:
            data = None
        if self._stop.is_cancelled():
            return
        if not data:
            self._end()
            return
        self._wait()
        self._hear(data)
        if not self._stop.is_cancelled():
            self._read(stream)

    def _end(self):
        if not self._stop.is_cancelled():
            self.stop()
            self._over(int(self._request.get_status()))
