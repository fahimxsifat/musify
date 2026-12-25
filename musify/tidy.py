# SPDX-License-Identifier: MIT
"""Python looks for what nobody needs any more on whichever thread is busy, and here that is nearly always one that works in
the background. But web views, windows and widgets may only be taken apart on the window's own thread: WebKit ends the
whole program otherwise. So that is where it is done, now and then."""

import gc

from gi.repository import GLib

EVERY = 10  # seconds


def begin():
    """To be called on the window's own thread, once most things are there. They stay until the end, so they needn't be looked
    at again. Gives the number of the timer."""
    gc.disable()
    gc.unfreeze()
    gc.collect()
    gc.freeze()
    return GLib.timeout_add_seconds(EVERY, _clear_up, priority=GLib.PRIORITY_LOW)


def _clear_up():
    gc.collect()
    return GLib.SOURCE_CONTINUE
