# SPDX-License-Identifier: MIT
"""Up to version 1.0.0 the app was called Trilby. What it kept under that name moves over here, once."""

import contextlib
import json
import shutil
import sqlite3
import time

from gi.repository import Gio, GLib

from . import APP_ID
from .covers import OWN

NAME = "trilby"
MENU_ENTRY = "app.trilby.Trilby.desktop"
PLAYER = f"org.mpris.MediaPlayer2.{NAME}"
SHELL = "org.gnome.shell"
BACKUP_FORMAT = f"{NAME}-library"
OLD_COVER = OWN.replace("musify", NAME)
PATIENCE = 6  # seconds for a running one to save and quit

NEW_NAMES = {
    "library.db": [(f"UPDATE {table} SET {column}=replace({column}, ?, ?)", (OLD_COVER, OWN))
                   for table, column in (("tracks", "data"), ("saved", "data"), ("settings", "value"))]
    + [("UPDATE settings SET value=? WHERE key='setting.accent' AND value=?", ('"ember"', '"feather"'))],
    "files.db": [("UPDATE files SET data=replace(data, ?, ?)", (OLD_COVER, OWN))],
}


def gnome_shell():
    """The settings of GNOME's dash, where there is one."""
    known = Gio.SettingsSchemaSource.get_default()
    return Gio.Settings.new(SHELL) if known and known.lookup(SHELL, True) else None


def take_over(data, cache, bus, shell):
    """`data` and `cache` are the folders of today. A library that is there already stays as it is."""
    old, old_cache = data.with_name(NAME), cache.with_name(NAME)
    if (data / "library.db").exists() or not (old / "library.db").exists():
        return
    if bus:
        _end_a_running_one(bus)
    for name, changes in NEW_NAMES.items():
        _rename_inside(old / name, changes)
    data.mkdir(parents=True, exist_ok=True)
    # The library itself comes last: until it is here, all of this is tried again at the next start.
    for file in sorted(old.iterdir(), key=lambda file: file.name == "library.db"):
        shutil.move(file, data / file.name)
    with contextlib.suppress(OSError):  # something else may be in there
        old.rmdir()
        if old_cache.exists() and not cache.exists():
            old_cache.rename(cache)
    if shell:
        _keep_the_pin(shell)


def _end_a_running_one(bus):
    """It saves its last changes then, and the song goes on in here."""
    def ask(owner, path, interface, method, value=None, answer=None):
        return bus.call_sync(owner, path, interface, method, value, answer, Gio.DBusCallFlags.NO_AUTO_START, PATIENCE * 1000, None)

    def runs():
        return ask("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (PLAYER,))).unpack()[0]

    with contextlib.suppress(GLib.Error):
        if runs():
            ask(PLAYER, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2", "Quit")
            until = time.monotonic() + PATIENCE
            while runs() and time.monotonic() < until:
                time.sleep(0.05)


def _keep_the_pin(shell):
    """GNOME hides a pinned app that is gone. The new one takes its place in the dash."""
    pinned = shell.get_strv("favorite-apps")
    if MENU_ENTRY in pinned:
        renamed = [f"{APP_ID}.desktop" if entry == MENU_ENTRY else entry for entry in pinned]
        shell.set_strv("favorite-apps", list(dict.fromkeys(renamed)))
        Gio.Settings.sync()


def _rename_inside(path, changes):
    if not path.exists():
        return
    # A damaged file moves as it is: it is dealt with where it is opened.
    with contextlib.suppress(sqlite3.DatabaseError), contextlib.closing(sqlite3.connect(path)) as database, database:
        for statement, values in changes:
            database.execute(statement, values)


def renewed(backup):
    """A backup from that time, as it would be written today."""
    return json.loads(json.dumps(backup).replace(OLD_COVER, OWN))
