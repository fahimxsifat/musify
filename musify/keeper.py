# SPDX-License-Identifier: MIT
"""Looks after the listener's account at YouTube Music while the window is open: what is new there comes here by itself, what is
changed here goes there, and YouTube's player knows for whom it plays."""

import time

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

from .words import tr  # noqa: E402
from .ytmusic import CatalogueError, SignedOut  # noqa: E402

FIRST = 3  # seconds after the start; the first page comes first
SOON = 2  # seconds until a change is told to the account, because there are often several
AGAIN = 60  # seconds between two looks whether the listener is signed in again


def why(account):
    """Why an account can't be used now, in words. Empty if it can."""
    if not account or not account["out"]:
        return ""
    browser = account["browser"] or "Musify"
    return {
        "browser": tr("You're no longer signed in to YouTube in {browser}", browser=browser),
        "own": tr("YouTube Music no longer accepts your sign-in"),
        "other": tr("Somebody else is signed in to YouTube in {browser} now", browser=browser),
    }[account["out"]]


class Keeper:
    """`refresh` is called when there is something new to show about the account, and `lost` when it can't be used any more, with the
    reason. Both are called in the window's own thread."""

    def __init__(self, api, page, refresh, lost):
        self._api, self._account, self._sync, self._page = api, api.account, api.sync, page
        self._refresh, self._lost = refresh, lost
        self._waiting = 0  # the timer until the next look
        self._looked = 0  # when it was last tried whether the sign-in is back
        self._closed = False
        self.trouble = None  # why the last comparison came to nothing, in words
        self._reason = why(self._account.about())
        self._account.wake()
        api.on_account = lambda: self._soon(self._changed)
        self._sync.on_wish = lambda: self._soon(self.look, SOON)
        self._sync.on_change = lambda: self._soon(page.tell, {"type": "synced"})
        self._tell_loss()
        self.look(FIRST, glance=True)

    def _soon(self, run, *args):
        """In the window's own thread, as long as there is one."""
        def do():
            if not self._closed:
                run(*args)
            return GLib.SOURCE_REMOVE
        GLib.idle_add(do)

    # ---- what is new

    def look(self, after=0, **how):
        """Brings both together `after` some seconds. See `Sync.round` for `how`."""
        def do():
            self._waiting = 0
            self._bring_together(**how)
            return GLib.SOURCE_REMOVE
        if self._closed or not self._account.about():
            return
        self._stop_waiting()
        if after:
            self._waiting = GLib.timeout_add(int(after * 1000), do)
        else:
            do()

    def compare(self):
        self.look(compare=True)

    def each_hour(self):
        self.look()

    def returned(self):
        """The listener is back at this window, maybe from the phone, or from the browser."""
        if why(self._account.about()):
            if time.monotonic() - self._looked > AGAIN:
                self._looked = time.monotonic()
                self._page.run(lambda: self._quietly(self._account.look_again))
        else:
            self.look(glance=True)

    def _bring_together(self, **how):
        def work():
            self._quietly(lambda: self._sync.round(**how))
            self._soon(self._refresh)
        self._page.run(work)

    def _quietly(self, work):
        """What goes wrong is only told to those who look at the preferences: it is tried again anyway."""
        try:
            work()
            self.trouble = None
        except SignedOut:
            self.trouble = None  # that is told in other words
        except CatalogueError as problem:
            self.trouble = str(problem)

    def _stop_waiting(self):
        if self._waiting:
            GLib.source_remove(self._waiting)
            self._waiting = 0

    # ---- who it is

    def _changed(self):
        self._page.sign_in(self._account.cookies(), lambda: self._page.tell({"type": "account", "account": self._account.about()}))
        self._tell_loss()
        self._refresh()
        self.look()

    def _tell_loss(self):
        reason = why(self._account.about())
        if reason and reason != self._reason:
            self._lost(reason)
        self._reason = reason

    # ---- the end

    def close(self):
        """What was changed last still goes out, if that is quick."""
        self._stop_waiting()
        self._closed = True
        self._api.on_account = self._sync.on_wish = self._sync.on_change = lambda: None
        if self._sync.on and self._sync.waiting and self._account.signature():
            self._page.run(lambda: self._quietly(self._sync.round), "account")
