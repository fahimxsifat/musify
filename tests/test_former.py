# SPDX-License-Identifier: MIT
"""Up to version 1.0.0 the app was called Trilby. Whoever used it then finds everything again under the new name."""

import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import textwrap

import pytest

gi = pytest.importorskip("gi")
from gi.repository import Gio  # noqa: E402

from musify.app import open_database  # noqa: E402
from musify.former import gnome_shell, take_over  # noqa: E402
from musify.library import Library  # noqa: E402
from musify.local import LocalMusic  # noqa: E402

OWN_SONG = {"type": "track", "id": "local:a1", "title": "Own song", "artists": [{"name": "Me", "id": None}], "album": None,
            "duration": 9, "source": "local", "thumb": "trilby-art://cover/a1"}
OWN_ALBUM = {"type": "album", "id": "local-album:b2", "title": "Own album", "artists": [], "thumb": "trilby-art://cover/a1", "source": "local"}


class Home:
    """The folders of someone who used version 1.0.0."""

    def __init__(self, folder):
        self.data, self.cache = folder / "share" / "musify", folder / "cache" / "musify"
        self.old, self.old_cache = folder / "share" / "trilby", folder / "cache" / "trilby"
        library = Library(self.old / "library.db")
        library.like(OWN_SONG, True)
        library.create_playlist("Road trip", [OWN_SONG])
        library.save(OWN_ALBUM, True)
        library.put("session", {"queue": {"entries": [{"track": OWN_SONG}]}})
        library.put("setting.theme", "dark")
        library.put("setting.accent", "feather")
        library.close()
        LocalMusic(self.old / "files.db")._rows("INSERT INTO files VALUES('a1', '/music/own.flac', '1:1', ?, NULL, '')", json.dumps(OWN_SONG))
        (self.old_cache / "covers").mkdir(parents=True)
        (self.old_cache / "covers" / "x.jpg").write_bytes(b"picture")

    def take_over(self, bus=None, shell=None):
        take_over(self.data, self.cache, bus, shell)

    def everything(self):
        """What both databases hold, as text."""
        text = ""
        for name in ("library.db", "files.db"):
            with contextlib.closing(sqlite3.connect(self.data / name)) as database:
                text += "\n".join(database.iterdump())
        return text


@pytest.fixture
def home(tmp_path):
    return Home(tmp_path)


def test_everything_is_there_under_the_new_name(home):
    home.take_over()
    library = Library(home.data / "library.db")
    assert [t["title"] for t in library.liked()] == ["Own song"]
    assert [p["title"] for p in library.playlists()] == ["Road trip"]
    assert library.saved("album")[0]["title"] == "Own album"
    assert library.get("setting.theme") == "dark"
    assert LocalMusic(home.data / "files.db").path("local:a1") == "/music/own.flac"
    assert (home.cache / "covers" / "x.jpg").read_bytes() == b"picture"
    assert not home.old.exists() and not home.old_cache.exists()


def test_covers_of_own_songs_and_the_chosen_colour_go_by_their_new_names(home):
    home.take_over()
    text = home.everything()
    assert text.count("musify-art://cover/a1") == 4  # the song, the album, the queue and the list of files
    assert "trilby" not in text and "feather" not in text
    assert Library(home.data / "library.db").get("setting.accent") == "ember"


def test_a_library_under_the_new_name_is_left_alone(home):
    Library(home.data / "library.db").create_playlist("Newer")
    home.take_over()
    assert [p["title"] for p in Library(home.data / "library.db").playlists()] == ["Newer"]
    assert (home.old / "library.db").exists()


def test_a_folder_of_that_name_from_another_program_is_no_obstacle(home):
    home.data.mkdir(parents=True)
    (home.data / "theirs.json").write_text("{}")
    home.take_over()
    assert Library(home.data / "library.db").liked_ids() == ["local:a1"]
    assert (home.data / "theirs.json").exists() and not home.old.exists()


def test_who_never_used_it_notices_nothing(tmp_path):
    take_over(tmp_path / "share" / "musify", tmp_path / "cache" / "musify", None, None)
    assert list(tmp_path.iterdir()) == []


def test_when_it_does_not_work_out_the_old_library_stays_whole(home):
    home.data.write_text("a file where the folder should be")
    with pytest.raises(OSError):
        home.take_over()
    assert Library(home.old / "library.db").liked_ids() == ["local:a1"]


def test_a_damaged_library_moves_too_and_is_dealt_with_there(home):
    (home.old / "library.db").write_bytes(b"not a database, " * 300)
    home.take_over()
    _library, kept = open_database(Library, home.data / "library.db")
    assert kept.read_bytes().startswith(b"not a database")


@pytest.mark.parametrize("before, after", [
    (["files.desktop", "app.trilby.Trilby.desktop", "web.desktop"], ["files.desktop", "app.musify.Musify.desktop", "web.desktop"]),
    (["app.trilby.Trilby.desktop", "app.musify.Musify.desktop"], ["app.musify.Musify.desktop"]),
    (["files.desktop"], ["files.desktop"]),
])
def test_who_pinned_it_to_the_dash_finds_it_there(home, before, after):
    if not gnome_shell():
        pytest.skip("needs the settings of GNOME Shell")
    shell = Gio.Settings.new_with_backend("org.gnome.shell", Gio.memory_settings_backend_new())
    shell.set_strv("favorite-apps", before)
    home.take_over(shell=shell)
    assert shell.get_strv("favorite-apps") == after


OLD_ONE = textwrap.dedent("""
    # Stands in for version 1.0.0: it saves its last change when it is asked to quit, and ends.
    import sys, time
    from gi.repository import Gio, GLib
    from musify.library import Library
    library, loop = Library(sys.argv[1]), GLib.MainLoop()
    about = Gio.DBusNodeInfo.new_for_xml('<node><interface name="org.mpris.MediaPlayer2"><method name="Quit"/></interface></node>')
    def quits(_bus, _who, _path, _interface, _method, _args, call):
        call.return_value(None)
        GLib.timeout_add(400, lambda: (library.put("volume", 0.3), library.close(), loop.quit()))
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    bus.register_object("/org/mpris/MediaPlayer2", about.interfaces[0], quits)
    Gio.bus_own_name_on_connection(bus, "org.mpris.MediaPlayer2.trilby", Gio.BusNameOwnerFlags.NONE, lambda *_: print("ready", flush=True), None)
    loop.run()
""")


@pytest.mark.skipif(not os.environ.get("DBUS_SESSION_BUS_ADDRESS"), reason="needs a session bus (run with dbus-run-session)")
def test_one_that_still_runs_is_asked_to_quit_and_keeps_its_last_change(home):
    with subprocess.Popen([sys.executable, "-W", "ignore", "-c", OLD_ONE, home.old / "library.db"], stdout=subprocess.PIPE, text=True) as old_one:
        assert old_one.stdout.readline() == "ready\n"
        home.take_over(Gio.bus_get_sync(Gio.BusType.SESSION))
        assert Library(home.data / "library.db").get("volume") == 0.3
        assert old_one.wait(5) == 0
