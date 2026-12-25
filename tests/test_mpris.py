"""Media keys and desktop controls, driven by `playerctl` over a real session bus."""

import os
import shutil
import subprocess
import time

import pytest

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

from musify.mpris import Mpris  # noqa: E402

pytestmark = pytest.mark.skipif(
    not shutil.which("playerctl") or not os.environ.get("DBUS_SESSION_BUS_ADDRESS"),
    reason="needs playerctl and a session bus (run with dbus-run-session)")

TRACK = {"id": "local:ab-c_1", "title": "Get Lucky", "artists": [{"name": "Daft Punk"}, {"name": "Pharrell Williams"}],
         "album": {"name": "Random Access Memories"}, "duration": 370}


@pytest.fixture(scope="module")
def desk():
    class Desk:
        def __init__(self):
            self.commands = []
            self.mpris = Mpris(Gio.bus_get_sync(Gio.BusType.SESSION), "app.musify.Musify",
                               lambda name, value=None: self.commands.append((name, value)))

        def ask(self, *args):
            return self.run("playerctl", "-p", "musify", *args)

        def property(self, way, name, *values):
            """For what playerctl doesn't know."""
            return self.run("busctl", "--user", f"{way}-property", "org.mpris.MediaPlayer2.musify", "/org/mpris/MediaPlayer2",
                            "org.mpris.MediaPlayer2.Player", name, *values)

        def run(self, *words):
            """Runs a program while the player keeps answering."""
            process = subprocess.Popen(words, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            context = GLib.MainContext.default()
            keep_awake = GLib.timeout_add(10, lambda: True)
            while process.poll() is None:
                context.iteration(True)
            for _ in range(5):
                context.iteration(False)
            GLib.source_remove(keep_awake)
            return process.stdout.read().strip()
    return Desk()


@pytest.fixture(autouse=True)
def playing(desk):
    desk.commands.clear()
    desk.mpris.update({"status": "playing", "track": TRACK, "pos": 61, "canNext": True, "canPrevious": True,
                       "shuffle": False, "repeat": "off", "volume": 0.5, "speed": 1, "art": "file:///tmp/cover.jpg"})


def test_the_desktop_sees_the_song(desk):
    assert desk.ask("metadata", "--format", "{{artist}} / {{title}} / {{album}}") == \
        "Daft Punk, Pharrell Williams / Get Lucky / Random Access Memories"
    assert desk.ask("metadata", "mpris:length") == "370000000"
    assert desk.ask("metadata", "mpris:artUrl") == "file:///tmp/cover.jpg"


def test_status(desk):
    assert desk.ask("status") == "Playing"
    desk.mpris.update({"status": "paused", "track": TRACK, "pos": 61})
    assert desk.ask("status") == "Paused"
    desk.mpris.update({"status": "idle", "track": None, "pos": 0})
    assert desk.ask("status") == "Stopped"


def test_loading_counts_as_playing(desk):
    desk.mpris.update({"status": "loading", "track": TRACK, "pos": 0})
    assert desk.ask("status") == "Playing"


@pytest.mark.parametrize("key, command", [
    ("play-pause", "toggle"), ("next", "next"), ("previous", "previous"), ("pause", "pause"), ("stop", "pause"),
])
def test_media_keys(desk, key, command):
    desk.ask(key)
    assert desk.commands == [(command, None)]


def test_position_keeps_moving_while_playing(desk):
    assert 61 <= float(desk.ask("position")) < 63


def test_seeking_forward_and_to_a_place(desk):
    desk.ask("position", "10+")
    desk.ask("position", "90")
    assert [c[0] for c in desk.commands] == ["seek", "seek"]
    assert 71 <= desk.commands[0][1] < 73
    assert desk.commands[1][1] == 90


def test_volume_shuffle_and_repeat(desk):
    assert float(desk.ask("volume")) == 0.5
    desk.ask("volume", "0.3")
    desk.ask("shuffle", "On")
    desk.ask("loop", "Playlist")
    desk.ask("loop", "Track")
    assert desk.commands == [("volume", 0.3), ("shuffle", True), ("repeat", "all"), ("repeat", "one")]


def test_speed(desk):
    assert desk.property("get", "Rate") == "d 1"
    assert (desk.property("get", "MinimumRate"), desk.property("get", "MaximumRate")) == ("d 0.5", "d 2")
    desk.mpris.update({"pos": 61, "speed": 2})
    assert desk.property("get", "Rate") == "d 2"
    before = desk.mpris._position()
    time.sleep(0.2)
    assert desk.mpris._position() - before == pytest.approx(400_000, abs=60_000), "the song runs twice as fast"
    desk.property("set", "Rate", "d", "1.25")
    desk.property("set", "Rate", "d", "9")
    desk.property("set", "Rate", "d", "0")
    assert desk.commands == [("speed", 1.25), ("speed", 2.0), ("pause", None)]


def test_odd_song_ids_make_valid_object_paths(desk):
    assert desk.ask("metadata", "mpris:trackid").strip("'").startswith("/app/musify/Musify/track/")


def test_a_song_with_missing_details(desk):
    desk.mpris.update({"status": "playing", "track": {"id": "x", "title": "Only a title", "artists": [], "album": None}, "pos": 0})
    assert desk.ask("metadata", "title") == "Only a title"
