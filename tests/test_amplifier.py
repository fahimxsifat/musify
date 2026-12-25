"""Everything that makes sound outside of the web page, with real files and silent loudspeakers."""

import math
import os
import pathlib
import shutil
import threading
import time

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from musify import reading  # noqa: E402
from musify.amplifier import Amplifier  # noqa: E402
from musify.library import Library  # noqa: E402
from musify.local import LocalMusic  # noqa: E402
from musify.shares import ShareError, Shares  # noqa: E402
from tests.fake_desktop import Desktop, hands_off  # noqa: E402
from tests.listener import make  # noqa: E402

BEEP = pathlib.Path(__file__).parent / "fixtures" / "beep.flac"
QUIET = -20.5  # LUFS: a mono tone at a tenth of full volume, from both loudspeakers


class Room:
    """The amplifier, two music files, and a page that notes down what it is told."""

    def __init__(self, folder):
        Gst.init(None)
        self.folder = folder / "Music"
        self.folder.mkdir()
        making = Gst.parse_launch(f"audiotestsrc num-buffers=50 samplesperbuffer=882 freq=660 volume=0.1 ! audio/x-raw,rate=44100 ! flacenc ! filesink location={self.folder}/2.flac")
        making.set_state(Gst.State.PLAYING)
        making.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS)
        making.set_state(Gst.State.NULL)
        shutil.copy(BEEP, self.folder / "1.flac")
        self.library, self.local = Library(folder / "library.db"), LocalMusic(folder / "files.db")
        self.local.scan([self.folder])
        self.one, self.two = (next(t["id"] for t in self.local.tracks() if self.local.path(t["id"]).endswith(name)) for name in ("1.flac", "2.flac"))
        self.told, self.said, self.sinks = [], [], []
        self.desktop = Desktop(folder)
        self.shares = Shares(self.library, self.later, self.desktop)
        self.amplifier = Amplifier(self.library, self.local, self.shares, self.told.append, self.later, self.said.append, self.sink)

    @staticmethod
    def later(work, done):
        done(work())

    def sink(self):
        self.sinks.append(Gst.parse_launch("fakesink sync=true"))
        return self.sinks[-1]

    def heard(self, player="files"):
        return [(m["kind"], m["id"]) for m in self.told if m["player"] == player and m["kind"] != "time"]

    def until(self, wanted, seconds=5):
        end = time.monotonic() + seconds
        while not wanted():
            assert time.monotonic() < end, f"never happened; the page was told {self.told}"
            GLib.MainContext.default().iteration(False) or time.sleep(0.002)


@pytest.fixture
def room(tmp_path):
    made = Room(tmp_path)
    yield made
    made.amplifier.close()


def test_a_file_plays_and_the_page_hears_of_it(room):
    room.amplifier.command("files", "load", room.one, 0, True)
    room.until(lambda: ("ended", room.one) in room.heard())
    assert room.heard() == [("playing", room.one), ("ended", room.one)]
    assert all(message["type"] == "native" for message in room.told)


def test_two_files_can_play_at_once(room):
    room.amplifier.command("files", "load", room.one, 0, True)
    room.amplifier.command("spare", "load", room.two, 0, True)
    room.until(lambda: ("playing", room.one) in room.heard() and ("playing", room.two) in room.heard("spare"))
    room.amplifier.command("files", "stop")
    room.until(lambda: ("ended", room.two) in room.heard("spare"))
    assert ("ended", room.one) not in room.heard()


def test_a_file_that_is_gone_is_refused(room):
    (room.folder / "1.flac").unlink()
    room.amplifier.command("spare", "load", room.one, 0, True)
    assert room.told == [{"type": "native", "player": "spare", "kind": "error", "id": room.one,
                          "data": {"reason": "refused", "message": "That file is no longer there"}}]


def test_a_file_that_is_gone_ends_the_song_before_it_too(room):
    room.amplifier.command("files", "load", room.two, 0, True)
    room.until(lambda: ("playing", room.two) in room.heard())
    (room.folder / "1.flac").unlink()
    room.amplifier.command("files", "load", room.one, 0, True)
    room.told.clear()
    end = time.monotonic() + 1.3
    room.until(lambda: time.monotonic() > end)
    assert room.told == []


def test_the_next_file_follows_unless_it_is_gone(room):
    room.amplifier.command("files", "load", room.one, 0, True)
    room.amplifier.command("files", "follow", room.two)
    room.until(lambda: ("ended", room.two) in room.heard())
    assert room.heard() == [("playing", room.one), ("next", room.two), ("ended", room.two)]
    assert next(m["data"] for m in room.told if m["kind"] == "next") == {"after": room.one}
    (room.folder / "2.flac").unlink()
    room.told.clear()
    room.amplifier.command("files", "load", room.one, 0, True)
    room.amplifier.command("files", "follow", room.two)
    room.until(lambda: ("ended", room.one) in room.heard())


def volume(player):
    return player._volume.get_property("volume")


def test_volume_and_speed_are_for_every_player_also_one_that_is_yet_to_come(room):
    room.amplifier.command("files", "load", room.one, 0, False)
    for player in ("files", "spare"):
        room.amplifier.command(player, "volume", 0.3)
        room.amplifier.command(player, "speed", 2)
    assert len(room.sinks) == 1, "the second one is only made when two songs overlap"
    room.amplifier.command("spare", "fade", 1)
    begun = time.monotonic()
    room.amplifier.command("spare", "load", room.two, 0, True)
    assert volume(room.amplifier.players["files"]) == volume(room.amplifier.players["spare"]) == pytest.approx(0.3)
    room.until(lambda: ("ended", room.two) in room.heard("spare"))
    assert time.monotonic() - begun < 0.9


def test_a_song_can_begin_silently_with_a_player_that_is_yet_to_come(room):
    room.amplifier.command("spare", "fade", 0)
    room.amplifier.command("spare", "load", room.two, 0, True)
    assert volume(room.amplifier.players["spare"]) == 0


def test_what_nobody_plays_can_be_told_anything(room):
    for command in (("pause",), ("play",), ("seek", 5), ("stop",), ("hold",), ("follow", None)):
        room.amplifier.command("spare", *command)
    assert not room.sinks and not room.told


def test_a_new_page_finds_silence(room):
    room.amplifier.command("files", "load", room.one, 0, True)
    room.amplifier.command("spare", "load", room.two, 0, True)
    room.until(lambda: len(room.heard()) and len(room.heard("spare")))
    room.amplifier.stop()
    room.told.clear()
    end = time.monotonic() + 1.3
    room.until(lambda: time.monotonic() > end)
    assert room.told == []


# ---- every song equally loud

def state(room, track_id, **more):
    track = next(track for track in room.local.tracks() if track["id"] == track_id)
    return {"track": track, "status": "playing", "loudness": 1, "advert": False, "fading": False, "overlap": 0, "following": None, **more}


def test_files_are_measured_and_remembered(room):
    room.amplifier.use({"levelling": True})
    room.amplifier.show(state(room, room.one, following=room.two))
    (loud, _, _), (quiet, peak, _) = room.library.loudness(room.one), room.library.loudness(room.two)
    assert quiet == pytest.approx(QUIET, abs=0.2) and peak == pytest.approx(0.1, abs=0.01) and loud > quiet


def test_the_chosen_loudness_is_the_aim(room):
    room.library.keep_loudness(room.one, -20, 0.1, 200)
    room.amplifier.show(state(room, room.one))
    for level, raised in (("quiet", 1), ("normal", 6)):
        room.amplifier.use({"levelling": True, "level": level})
        assert 20 * math.log10(room.amplifier._sound._gain) == pytest.approx(raised), level


def test_without_the_wish_nothing_is_measured(room):
    room.amplifier.use({})
    room.amplifier.show(state(room, room.one, following=room.two))
    assert room.library.loudness(room.one) is None


def test_a_file_that_was_changed_is_measured_again(room):
    room.library.keep_loudness(room.two, -9, 1, 200)
    later = time.time() + 100
    os.utime(room.folder / "2.flac", (later, later))
    room.amplifier.use({"levelling": True})
    room.amplifier.show(state(room, room.two))
    assert room.library.loudness(room.two)[0] == pytest.approx(QUIET, abs=0.2)


# ---- songs on other computers

@pytest.fixture
def far(room, monkeypatch):
    """The quiet song once more, but on a NAS."""
    shared = []
    room.shares.add("nas/music", None, lambda folder, _problem: shared.append(folder))
    room.path = os.path.join(shared[0], "far.flac")
    shutil.copy(room.folder / "2.flac", room.path)
    room.local.scan([room.folder, shared[0]])
    room.opened = []

    def fetch(path, open=room.shares.open):
        room.opened.append(path)
        time.sleep(0.05)
        return open(path)
    monkeypatch.setattr(room.shares, "open", fetch)
    hands_off(monkeypatch, shared[0])
    return next(track["id"] for track in room.local.tracks() if room.local.path(track["id"]) == room.path)


def test_a_song_on_another_computer_plays(room, far):
    room.amplifier.command("files", "load", far, 0, True)
    room.until(lambda: ("ended", far) in room.heard())
    assert room.heard() == [("buffering", far), ("playing", far), ("ended", far)] and room.opened == [room.path]


def test_it_can_follow_and_be_followed(room, far):
    room.amplifier.command("files", "load", room.one, 0, True)
    room.amplifier.command("files", "follow", far)
    room.until(lambda: ("next", far) in room.heard())
    room.amplifier.command("files", "follow", room.two)
    room.until(lambda: ("ended", room.two) in room.heard())


def test_a_computer_that_is_off_is_a_reason(room, far):
    room.desktop.unreachable["nas"] = ShareError("“nas” doesn't answer. Is it switched on?")
    room.amplifier.command("files", "load", far, 0, True)
    room.until(lambda: len(room.told) > 1)
    assert room.told[1:] == [{"type": "native", "player": "files", "kind": "error", "id": far,
                              "data": {"reason": "away", "message": "“nas” doesn't answer. Is it switched on?", "locked": False}}]


def test_a_song_on_another_computer_is_measured_from_what_has_been_read(room, far):
    room.amplifier.use({"levelling": True})
    room.amplifier.command("files", "load", far, 0, False)
    room.amplifier.show(state(room, far))
    assert room.library.loudness(far)[0] == pytest.approx(QUIET, abs=0.2) and len(room.opened) == 1
    room.amplifier.command("files", "play")
    room.until(lambda: ("ended", far) in room.heard())


def test_one_that_is_too_long_to_be_kept_is_read_a_second_time(room, far, monkeypatch):
    monkeypatch.setattr(reading, "BLOCK", 1024)
    monkeypatch.setattr(reading, "ROOM", 4096)
    make(room.path, 10)  # more than there is room for, however much of it GStreamer wants in one go
    room.amplifier.use({"levelling": True})
    room.amplifier.command("files", "load", far, 0, False)
    room.amplifier.show(state(room, far))
    assert room.library.loudness(far) and len(room.opened) == 2


def test_nobody_waits_for_a_song_that_is_not_read(room, far, monkeypatch):
    """Not even when the program ends."""
    room.amplifier.use({"levelling": True})
    waiting = threading.Thread(target=room.amplifier.show, args=(state(room, far),))
    waiting.start()
    waiting.join(0.2)
    assert waiting.is_alive()
    room.amplifier.close()
    waiting.join(1)
    assert not waiting.is_alive() and room.library.loudness(far) is None


def test_a_song_on_another_computer_that_was_changed_is_measured_again(room, far):
    room.library.keep_loudness(far, -9, 1, 200)
    later = time.time() + 100
    os.utime(room.path, (later, later))
    room.amplifier.use({"levelling": True})
    room.amplifier.command("files", "load", far, 0, False)
    room.amplifier.show(state(room, far))
    assert room.library.loudness(far)[0] == -9, "nobody has noticed yet"
    scan = threading.Thread(target=room.local.scan, args=([os.path.dirname(room.path)],))
    scan.start()
    scan.join()
    room.amplifier.show(state(room, far))
    assert room.library.loudness(far)[0] == pytest.approx(QUIET, abs=0.2)
