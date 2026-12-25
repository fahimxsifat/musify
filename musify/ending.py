# SPDX-License-Identifier: MIT
"""The end of the program, whatever its threads are still waiting for."""

import contextlib
import os
import signal
import subprocess
import sys


def cut_off():
    """Ends all connections of this program. A thread that reads a file of a computer that hangs can't be stopped, and as long as
    it is there so is the program: the desktop would go on showing its window, and it couldn't be started again."""
    for number in os.listdir("/proc/self/fd"):
        with contextlib.suppress(OSError):
            if os.readlink(f"/proc/self/fd/{number}").startswith("socket:"):
                os.close(int(number))


def leave(status, again=None, surroundings=None):
    """Ends it now, without waiting for answers that nobody needs any more. `again` is what starts it anew, with these environment
    variables."""
    sys.stdout.flush()
    sys.stderr.flush()
    signal.signal(signal.SIGTERM, lambda *_: None)  # GLib sends it once the connection to the desktop is gone, before the new start
    cut_off()
    if again:
        subprocess.Popen(again, env=surroundings)
    os._exit(status)
