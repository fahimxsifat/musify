"""A window for each test. What the driver can do is in driver.py."""

import pathlib
import shutil
import time

import pytest
from mutagen.flac import FLAC

from tests.gui.driver import Driver, GdkPixbuf, Gtk

BEEP = pathlib.Path(__file__).parents[1] / "fixtures" / "beep.flac"


@pytest.fixture
def driver(tmp_path):
    made = Driver(tmp_path)
    yield made
    made.close()


@pytest.fixture
def app(driver):
    return driver.open()


@pytest.fixture
def desktop_settings():
    """What GNOME tells every program about the desktop. It is as before after the test."""
    settings, changed = Gtk.Settings.get_default(), []

    def change(name, value):
        changed.append(name)
        settings.set_property(name, value)
    yield change
    for name in changed:
        settings.reset_property(name)


@pytest.fixture
def record(driver):
    """`record("Red", 0xc81e14)` puts a record with a cover of that colour on this computer, and gives its song."""
    def make(name, colour):
        folder = driver.music / name
        folder.mkdir()
        shutil.copy(BEEP, folder / "1.flac")
        song = FLAC(folder / "1.flac")
        song.update(title=f"{name} tune", artist="Band", album=name)
        song.save()
        picture = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 64, 64)
        picture.fill(colour << 8 | 0xff)
        picture.savev(str(folder / "cover.png"), "png", [], [])
        driver.local.scan([driver.music])
        return next(track for track in driver.local.tracks() if track["album"]["name"] == name)
    return make


@pytest.fixture
def red_record(record):
    return record("Red", 0xc81e14)


@pytest.fixture
def songs():
    """Ten made-up songs, for lists that need to be predictable."""
    return [{"type": "track", "id": f"song{n:07d}", "title": f"Song {n}", "artists": [{"name": f"Artist {n % 3}", "id": f"UCartist{n % 3}"}],
             "album": {"name": f"Album {n % 2}", "id": f"MPREb_album{n % 2}"}, "thumb": None, "duration": 100 + n, "explicit": n == 3, "kind": "song"}
            for n in range(1, 11)]


@pytest.fixture
def listened(driver, songs):
    """Twelve plays: most of them in the evening of the fourth of December, and most of all of the first song."""
    plays = [(1, 4, 21), (1, 4, 21), (1, 4, 21), (1, 4, 22), (1, 5, 21), (2, 4, 20), (2, 4, 20), (2, 5, 8), (3, 4, 21), (3, 6, 12), (4, 4, 19), (5, 6, 0)]
    for number, day, hour in plays:
        driver.library._clock = lambda: time.mktime((2026, 12, day, hour, 30, 0, 0, 0, -1))
        driver.library.record_play(songs[number - 1], None)
    driver.library._clock = lambda: time.mktime((2026, 12, 7, 12, 0, 0, 0, 0, -1))
    return driver


@pytest.fixture
def genres(driver):
    """What MusicBrainz knows about the artists of the made-up songs."""
    known = {"Artist 0": {"jazz": 9}, "Artist 1": {"pop": 3, "k-pop": 1}, "Artist 2": {"pop": 5, "contemporary r&b": 5}}
    for artist, tags in known.items():
        driver.library.keep_genres(artist, tags)
