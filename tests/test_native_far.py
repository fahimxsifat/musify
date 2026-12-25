"""Playing songs from other computers, which can be slow, stuck or gone."""

import pathlib
import time

import pytest

gi = pytest.importorskip("gi")

from musify import native, reading  # noqa: E402
from musify.reading import File, Reading  # noqa: E402
from musify.shares import ShareError, Unreadable  # noqa: E402
from tests.far_file import FarFile  # noqa: E402
from tests.listener import Listener, make, moments  # noqa: E402

FLAC = ".flac"
BEEP = File((pathlib.Path(__file__).parent / "fixtures" / "beep.flac").as_uri())


@pytest.fixture
def listener():
    listener = Listener()
    yield listener
    listener.player.stop()


@pytest.fixture
def other(tmp_path):
    """Another song of a second. (Not a copy: see `test_a_song_does_not_follow_itself`.)"""
    return File(make(tmp_path / "other.flac", 1, "freq=660").as_uri())


@pytest.fixture
def small_blocks(monkeypatch):
    monkeypatch.setattr(reading, "BLOCK", 16 * 1024)
    monkeypatch.setattr(reading, "ENOUGH", 32 * 1024)
    monkeypatch.setattr(reading, "PAUSES", (0.1,))


@pytest.fixture
def far(tmp_path, small_blocks, listener):
    """Three seconds of noise. It has 85 KB for each of them."""
    far = FarFile(make(tmp_path / "far.flac", 3))
    yield far
    listener.player.stop()
    far.go_on()


@pytest.fixture
def short(small_blocks, listener):
    """One second."""
    short = FarFile(pathlib.Path(__file__).parent / "fixtures" / "beep.flac")
    yield short
    listener.player.stop()
    short.go_on()


def quickly(run, *values):
    """The window's thread does these, so they mustn't wait for anything."""
    begun = time.monotonic()
    run(*values)
    took = time.monotonic() - begun
    assert took < 0.15, f"{run.__name__} took {took:.1f} s"


def position(listener):
    return [data["pos"] for kind, data, _track in listener.events if kind == "time"][-1]


def runs_dry(listener):
    """Whether it has to wait in the middle of the song."""
    return "playing" in listener.kinds() and listener.kinds()[-1] == "buffering"


def test_a_song_from_another_computer_plays_like_any_other(listener, short):
    short.pause = 0.05
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert [kind for kind in listener.kinds() if kind != "time"] == ["buffering", "playing", "ended"], "it says so when it has to be fetched"
    assert len(listener.sound) == pytest.approx(100, abs=2), "hundredths of a second"
    assert next(data["dur"] for kind, data, _track in listener.events if kind == "time") == pytest.approx(1, abs=0.1)


class Quick(Reading):
    """The other computer is quicker than the window."""

    def begin(self, hear):
        super().begin(hear)
        wait_until_open(self)


def wait_until_open(reading):
    end = time.monotonic() + 5
    while not reading.is_open:
        assert time.monotonic() < end, "never open"
        time.sleep(0.001)


def test_a_song_that_is_open_at_once_plays_once(listener, short):
    listener.player.load("a", Quick(short.open, FLAC), 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert [kind for kind in listener.kinds() if kind != "time"] == ["playing", "ended"]
    assert len(listener.sound) == pytest.approx(100, abs=2), "hundredths of a second"


def test_a_song_plays_once_if_the_news_that_it_is_open_comes_late(listener, short):
    """It is begun to be read while another one plays, and then the listener goes on to it."""
    coming = Reading(short.open, FLAC)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", coming)
    wait_until_open(coming)
    listener.player.load("b", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert short.opened == 1 and len(listener.sound) == pytest.approx(100, abs=2), "hundredths of a second"


def test_what_the_listener_does_before_it_is_open_counts(listener, short):
    short.stuck_from = 0
    listener.player.load("a", Reading(short.open, FLAC), 0, False)
    listener.player.seek(0.6)
    listener.player.play()
    listener.wait(0.1)
    short.go_on()
    listener.until(lambda l: "ended" in l.kinds())
    assert len(listener.sound) == pytest.approx(40, abs=3)


def test_a_song_that_was_paused_before_it_is_open_stays_so(listener, short):
    short.stuck_from = 0
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.player.pause()
    short.go_on()
    listener.wait(0.5)
    assert "playing" not in listener.kinds()
    listener.player.play()
    listener.until(lambda l: "ended" in l.kinds())


def test_playing_what_is_not_open_yet_says_that_it_is_fetched(listener, short):
    short.stuck_from = 0
    listener.player.load("a", Reading(short.open, FLAC), 0, False)
    listener.wait(0.1)
    assert listener.kinds() == [], "nobody wants to hear it yet"
    listener.player.play()
    assert listener.kinds() == ["buffering"]
    short.go_on()
    listener.until(lambda l: "ended" in l.kinds())


def test_the_music_waits_for_a_slow_network_and_nothing_of_it_is_lost(listener, far):
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, True)
    listener.until(runs_dry)
    listener.wait(0.3)
    stopped_at = position(listener)
    listener.wait(0.5)
    assert position(listener) == pytest.approx(stopped_at, abs=0.1)
    far.go_on()
    listener.until(lambda l: "ended" in l.kinds())
    assert [kind for kind in listener.kinds() if kind != "time"] == ["buffering", "playing", "buffering", "playing", "ended"]
    assert len(listener.sound) == pytest.approx(300, abs=4)


def test_pausing_and_playing_while_it_waits(listener, far):
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, True)
    listener.until(runs_dry)
    listener.player.pause()
    listener.until(lambda l: l.kinds()[-1:] == ["paused"])
    listener.player.play()
    listener.until(lambda l: l.kinds()[-1:] == ["buffering"])
    listener.player.pause()
    listener.until(lambda l: l.kinds()[-1:] == ["paused"])
    far.go_on()
    listener.wait(0.4)
    assert listener.kinds()[-1] == "paused"
    listener.player.play()
    listener.until(lambda l: "ended" in l.kinds())
    assert len(listener.sound) == pytest.approx(300, abs=4)


def test_after_a_while_it_gives_up(listener, far, monkeypatch):
    monkeypatch.setattr(native, "PATIENCE", 0.5)
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    assert listener.kinds().index("buffering") < listener.kinds().index("error")
    assert listener.events[-1][1]["reason"] == "away" and listener.events[-1][2] == "a"


def test_it_is_patient_while_the_listener_pauses(listener, far, monkeypatch):
    monkeypatch.setattr(native, "PATIENCE", 0.5)
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, True)
    listener.until(runs_dry)
    listener.player.pause()
    listener.wait(0.8)
    assert "error" not in listener.kinds()
    listener.player.play()
    listener.until(lambda l: "error" in l.kinds())


def test_the_reason_is_told_if_it_is_known(listener, far, monkeypatch):
    monkeypatch.setattr(native, "PATIENCE", 0.5)
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, True)
    listener.until(runs_dry)
    far.problems += [ShareError("“nas” doesn't answer", locked=True)] * 20
    far.accidents.append(OSError(5, "Input/output error"))
    far.go_on()
    listener.until(lambda l: "error" in l.kinds())
    assert listener.events[-1][1] == {"reason": "away", "message": "“nas” doesn't answer", "locked": True}


@pytest.mark.parametrize("problem, reason", [(ShareError("“nas” doesn't answer"), "away"), (Unreadable("That file is no longer there"), "refused")])
def test_a_song_that_cannot_be_opened(listener, short, problem, reason):
    short.problems.append(problem)
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    assert listener.events == [("buffering", None, "a"), ("error", {"reason": reason, "message": str(problem), "locked": False}, "a")]


def test_a_song_that_takes_too_long_to_open(listener, short, monkeypatch):
    monkeypatch.setattr(native, "PATIENCE", 0.3)
    short.stuck_from = 0
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    assert listener.events[-1][1]["reason"] == "away"
    short.go_on()
    listener.wait(0.3)
    assert listener.kinds() == ["buffering", "error"]


def test_the_window_never_waits_for_a_computer_that_is_stuck(listener, far, short):
    """GStreamer would, if it had the file."""
    far.stuck_from = 90 * 1024
    player = listener.player
    quickly(player.load, "a", Reading(far.open, FLAC), 0, True)
    listener.until(runs_dry)
    for call in ((player.seek, 2.5), (player.pause,), (player.play,), (player.set_speed, 1.5), (player.seek, 0.1), (player.follow, "b", Reading(short.open, FLAC)),
                 (player.set_volume, 0.5), (player.stop,), (player.load, "a", Reading(far.open, FLAC), 2, True), (player.load, "b", Reading(short.open, FLAC), 0, True)):
        quickly(*call)
        listener.wait(0.1)
    listener.until(lambda l: [event[::2] for event in l.events[-1:]] == [("ended", "b")])


def test_damaged_songs_are_refused(listener, tmp_path, small_blocks):
    (tmp_path / "song.flac").write_bytes(b"no music at all" * 5000)
    listener.player.load("a", Reading(FarFile(tmp_path / "song.flac").open, FLAC), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    assert listener.events[-1][1]["reason"] == "refused"


# ---- and from one of them to the next

def test_they_follow_without_a_gap(listener, short, other):
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", Reading(short.open, FLAC))
    listener.until(lambda l: ("next", {"after": "a"}, "b") in l.events)
    listener.player.follow("c", other)
    listener.until(lambda l: "ended" in l.kinds())
    assert [event for event in listener.events if event[0] != "time"] == [
        ("playing", None, "a"), ("next", {"after": "a"}, "b"), ("next", {"after": "b"}, "c"), ("ended", None, "c")]
    assert when("ended", "c") == pytest.approx(3.0, abs=0.2) and len(listener.sound) == pytest.approx(300, abs=4)


def test_the_next_song_is_read_when_this_one_is(listener, far, short):
    far.stuck_from = 90 * 1024
    listener.player.load("a", Reading(far.open, FLAC), 0, False)
    listener.player.follow("b", Reading(short.open, FLAC))
    listener.wait(0.3)
    assert short.opened == 0
    far.go_on()
    listener.until(lambda _l: short.opened == 1)


def test_it_does_not_begin_again_when_it_is_asked_for(listener, far, short):
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.player.follow("b", Reading(far.open, FLAC))
    listener.until(lambda _l: far.opened)
    listener.player.follow("b", Reading(far.open, FLAC))
    listener.player.load("b", Reading(far.open, FLAC), 0, True)
    listener.until(lambda l: ("playing", None, "b") in l.events)
    assert far.opened == 1


def test_the_same_song_once_more_is_still_there(listener, short):
    for _time in range(2):
        listener.player.load("a", Reading(short.open, FLAC), 0.5, True)
        listener.until(lambda l: l.kinds()[-1:] == ["ended"])
        listener.events.clear()
        listener.player.load("a", Reading(short.open, FLAC), 0.5, True)
    assert short.opened == 1


def test_but_not_after_it_could_not_be_opened(listener, short):
    short.problems.append(ShareError("“nas” doesn't answer"))
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.until(lambda l: "ended" in l.kinds())


def test_what_does_not_follow_any_more_is_let_go(listener, short, other):
    follower, late = Reading(short.open, FLAC), Reading(short.open, FLAC)
    listener.player.load("a", BEEP, 0, False)
    listener.player.follow("b", follower)
    listener.until(lambda _l: follower.is_full)
    listener.player.follow("c", late)
    assert not follower.is_good and late.is_good
    listener.player.load("d", other, 0, False)
    assert not late.is_good


def test_songs_that_have_been_played_are_let_go(listener, short, other):
    first = Reading(short.open, FLAC)
    listener.player.load("a", first, 0, True)
    listener.player.follow("b", other)
    listener.until(lambda l: "next" in l.kinds())
    assert not first.is_good


def test_a_next_song_that_cannot_be_opened_does_not_disturb(listener, short):
    short.problems.append(ShareError("“nas” doesn't answer"))
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", Reading(short.open, FLAC))
    listener.until(lambda l: "ended" in l.kinds())
    assert [kind for kind in listener.kinds() if kind != "time"] == ["playing", "ended"] and listener.events[-1][2] == "a"


def test_a_next_song_that_is_not_there_in_time_does_not_either(listener, short, far):
    far.stuck_from = 40 * 1024
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.player.follow("b", Reading(far.open, FLAC))
    listener.until(lambda l: "ended" in l.kinds())
    assert listener.events[-1][2] == "a" and len(listener.sound) == pytest.approx(100, abs=2)
    listener.player.load("b", Reading(far.open, FLAC), 0, True)
    far.go_on()
    listener.until(lambda l: [event[::2] for event in l.events[-1:]] == [("ended", "b")])
    assert far.opened == 1 and len(listener.sound) == pytest.approx(400, abs=5)


def test_jumping_back_in_the_last_moments_with_the_next_song_from_afar(listener, short, far):
    when = moments(listener)
    listener.player.load("a", Reading(short.open, FLAC), 0, True)
    listener.player.follow("b", Reading(far.open, FLAC))
    listener.until(lambda l: "playing" in l.kinds())
    listener.wait(0.6)
    listener.player.seek(0.3)
    listener.until(lambda l: "ended" in l.kinds(), seconds=8)
    assert when("next", "b") == pytest.approx(0.6 + 0.7, abs=0.2) and when("ended", "b") == pytest.approx(0.6 + 3.7, abs=0.3)
    assert short.opened == far.opened == 1
