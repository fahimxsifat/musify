# SPDX-License-Identifier: MIT
"""What the rest of the desktop sees and hears of the player."""

import functools
import operator

import gi
import pytest

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from musify.desktop import Desktop, announcement  # noqa: E402

SONG = {"id": "a", "title": "Get Lucky", "artists": [{"name": "Daft Punk"}, {"name": "Pharrell Williams"}],
        "album": {"name": "Random Access Memories"}, "duration": 370, "thumb": "https://x/a"}
OTHER = {**SONG, "id": "b", "title": "Instant Crush", "thumb": "https://x/b"}
NOTHING, COMPUTER, SCREEN = Gtk.ApplicationInhibitFlags(0), Gtk.ApplicationInhibitFlags.SUSPEND, Gtk.ApplicationInhibitFlags.IDLE


class Application:
    def __init__(self):
        self.sent, self.withdrawn, self.asked, self.cookies = [], [], {}, 0

    def send_notification(self, name, notification):
        self.sent.append(name)

    def withdraw_notification(self, name):
        self.withdrawn.append(name)

    def inhibit(self, window, what, why):
        self.cookies += 1
        self.asked[self.cookies] = what
        return self.cookies

    def uninhibit(self, cookie):
        del self.asked[cookie]

    @property
    def awake(self):
        """What may not go to sleep now."""
        return functools.reduce(operator.or_, self.asked.values(), NOTHING)


class Window:
    active = False
    watched = False
    on_state = on_view = None

    def is_active(self):
        return self.active

    def connect(self, signal, react):
        assert signal == "notify::is-active"
        self.changed = lambda: react(self, None)

    def watch(self, on):
        self.watched = on
        self.on_view()


class Controls:
    def __init__(self):
        self.told = []

    def update(self, state):
        self.told.append(state)


class Desk:
    """Does the slow work only when told to, so that tests decide what comes first."""

    def __init__(self, tmp_path):
        self.app, self.window, self.controls, self.waiting = Application(), Window(), Controls(), []
        self.settings = {"notifications": True}
        self.picture = tmp_path / "cover.jpg"
        self.desktop = Desktop(self.app, self.window, self.controls, lambda song: self.picture, self.later, lambda: self.settings)

    def later(self, work, done):
        self.waiting.append(lambda: done(work()))

    def catch_up(self):
        waiting, self.waiting = self.waiting, []
        for work in waiting:
            work()

    def state(self, song=SONG, status="playing", **more):
        self.window.on_state({"track": song, "status": status, "pos": 0, "canNext": True, **more})


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


def test_the_media_controls_get_the_song_at_once_and_its_cover_when_it_is_there(desk):
    desk.state()
    assert desk.controls.told[-1]["track"] == SONG and desk.controls.told[-1]["art"] is None
    desk.catch_up()
    assert desk.controls.told[-1]["art"] == desk.picture.as_uri()
    desk.state(pos=5)
    assert desk.controls.told[-1]["art"] == desk.picture.as_uri() and desk.waiting == []


def test_a_late_cover_does_not_end_up_with_the_next_song(desk):
    desk.state()
    late = desk.waiting.pop()
    desk.state(OTHER)
    late()
    assert desk.controls.told[-1]["track"] == OTHER and desk.controls.told[-1]["art"] is None


def test_a_new_song_is_announced_when_the_window_is_not_in_use(desk):
    desk.state()
    desk.catch_up()
    assert desk.app.sent == ["song"]
    desk.state(pos=9)
    desk.state(status="paused")
    desk.state()
    desk.catch_up()
    assert desk.app.sent == ["song"], "once for each song"
    desk.state(OTHER)
    desk.catch_up()
    assert desk.app.sent == ["song", "song"]


def test_no_announcement_while_the_window_is_in_use(desk):
    desk.window.active = True
    desk.state()
    desk.catch_up()
    assert desk.app.sent == []


def test_no_announcement_when_that_is_turned_off(desk):
    desk.settings["notifications"] = False
    desk.state()
    desk.catch_up()
    assert desk.app.sent == []


def test_a_song_that_only_waits_is_not_announced(desk):
    desk.state(status="paused")
    desk.catch_up()
    assert desk.app.sent == []
    desk.state()
    desk.catch_up()
    assert desk.app.sent == ["song"], "but it is when it starts"


def test_the_announcement_goes_away_with_a_look_at_the_window(desk):
    desk.state()
    desk.catch_up()
    desk.window.active = True
    desk.window.changed()
    assert desk.app.withdrawn == ["song"]


def test_the_computer_stays_awake_while_music_plays(desk):
    desk.state()
    desk.state(pos=4)
    assert desk.app.awake == COMPUTER and len(desk.app.asked) == 1
    desk.state(status="paused")
    assert desk.app.awake == NOTHING
    desk.state(status="loading")
    assert desk.app.awake == COMPUTER
    desk.state(None, status="idle")
    assert desk.app.awake == NOTHING


def test_the_screen_stays_on_only_while_someone_watches(desk):
    desk.window.watch(True)
    assert desk.app.awake == NOTHING, "nothing plays yet"
    desk.state()
    assert desk.app.awake == COMPUTER | SCREEN
    desk.window.watch(False)
    assert desk.app.awake == COMPUTER, "music alone lets the screen go dark"
    desk.window.watch(True)
    assert desk.app.awake == COMPUTER | SCREEN
    desk.state(status="paused")
    assert desk.app.awake == NOTHING


def test_what_an_announcement_says(tmp_path):
    assert announcement(SONG) == ("Get Lucky", "Daft Punk, Pharrell Williams • Random Access Memories")
    assert announcement({"title": "Beep", "artists": [], "album": None}) == ("Beep", "")
    assert announcement({**SONG, "artists": [{"name": "דנה"}, {"name": "Ann (live)"}]}) == (
        "Get Lucky", "\u200e\u2066\u2068דנה\u2069, Ann (live)\u2069 • Random Access Memories"), "names in another script keep their order"
