"""Playing real files through GStreamer (into a silent sink that keeps real time)."""

import math
import pathlib

import pytest

gi = pytest.importorskip("gi")

from musify.reading import File  # noqa: E402
from tests.listener import Listener, make, moments  # noqa: E402

BEEP = File((pathlib.Path(__file__).parent / "fixtures" / "beep.flac").as_uri())


@pytest.fixture
def listener():
    listener = Listener()
    yield listener
    listener.player.stop()


def test_a_file_plays_to_its_end(listener):
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert listener.kinds().index("playing") < listener.kinds().index("ended")
    assert all(e[2] == "a" for e in listener.events)


def test_one_song_after_another_starts():
    """GStreamer's `playbin3` got stuck with one of the first twenty songs again and again."""
    for number in range(60):
        listener = Listener()
        listener.player.load(f"song {number}", BEEP, 0, True)
        listener.until(lambda l: "playing" in l.kinds(), seconds=2)
        listener.player.stop()


def test_time_is_reported_while_playing(listener):
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "time" in l.kinds())
    kind, data, _ = next(e for e in listener.events if e[0] == "time")
    assert 0.9 < data["dur"] < 1.1


def test_loading_paused_waits_for_play(listener):
    listener.player.load("a", BEEP, 0, False)
    with pytest.raises(AssertionError):
        listener.until(lambda l: "playing" in l.kinds(), seconds=0.5)
    listener.player.play()
    listener.until(lambda l: "playing" in l.kinds())


def test_starting_part_way_through(listener):
    listener.player.load("a", BEEP, 0.6, True)
    listener.until(lambda l: "time" in l.kinds() and l.events[-1][1] and l.events[-1][1].get("pos", 0) >= 0.6)


def test_pausing(listener):
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "playing" in l.kinds())
    listener.player.pause()
    listener.until(lambda l: "paused" in l.kinds())
    assert "ended" not in listener.kinds()


def test_a_missing_file_is_an_error(listener):
    listener.player.load("a", File("file:///nowhere/song.flac"), 0, True)
    listener.until(lambda l: "error" in l.kinds())
    assert listener.events[-1][1]["reason"] == "refused"


def test_a_file_that_is_not_music_is_an_error(listener):
    listener.player.load("a", File(pathlib.Path(__file__).as_uri()), 0, True)
    listener.until(lambda l: "error" in l.kinds())


def test_loading_another_song_forgets_the_first(listener):
    listener.player.load("a", BEEP, 0, True)
    listener.player.load("b", BEEP, 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert {e[2] for e in listener.events} == {"b"}


def test_nothing_is_said_after_stopping(listener):
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "playing" in l.kinds())
    listener.player.stop()
    listener.events.clear()
    with pytest.raises(AssertionError):
        listener.until(lambda l: l.events, seconds=1.3)


# ---- from one file to the next

@pytest.fixture
def other(tmp_path):
    """Another song of a second. (Not a copy: see `test_a_song_does_not_follow_itself`.)"""
    return File(make(tmp_path / "other.flac", 1, "freq=660").as_uri())


def test_the_next_file_follows_without_a_gap(listener, other):
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", other)
    listener.until(lambda l: "ended" in l.kinds())
    assert [event for event in listener.events if event[0] != "time"] == [("playing", None, "a"), ("next", {"after": "a"}, "b"), ("ended", None, "b")]
    assert when("ended", "b") == pytest.approx(2.0, abs=0.2), "two songs of a second each"


def test_a_song_does_not_follow_itself(listener):
    """GStreamer would swallow the last moments of the second time."""
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("a", BEEP)
    listener.until(lambda l: "ended" in l.kinds())
    assert "next" not in listener.kinds() and when("ended", "a") < 1.3


def test_who_follows_can_change(listener, other):
    listener.player.load("a", BEEP, 0, False)
    listener.player.follow("b", other)
    listener.player.follow(None)
    listener.player.play()
    listener.until(lambda l: "ended" in l.kinds())
    assert "next" not in listener.kinds()


def test_another_song_forgets_who_would_have_followed(listener, other):
    listener.player.load("a", BEEP, 0, False)
    listener.player.follow("b", other)
    listener.player.load("c", BEEP, 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert "next" not in listener.kinds() and listener.events[-1][2] == "c"


def test_jumping_back_in_the_last_moments_stays_in_the_song(listener, other):
    """By then the next song has begun behind the scenes, and GStreamer would jump into that one."""
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", other)
    listener.until(lambda l: "playing" in l.kinds())
    listener.wait(0.5)
    listener.player.seek(0.2)
    listener.until(lambda l: "ended" in l.kinds())
    assert when("next", "b") == pytest.approx(0.5 + 0.8, abs=0.2)
    assert when("ended", "b") == pytest.approx(0.5 + 1.8, abs=0.3)


def test_starting_shortly_before_the_end(listener, other):
    """GStreamer doesn't always offer the next song then. Without that, the song just ends."""
    when = moments(listener)
    listener.player.load("a", BEEP, 0.7, True)
    listener.player.follow("b", other)
    listener.until(lambda l: "ended" in l.kinds())
    last = listener.events[-1][2]
    assert when("ended", last) == pytest.approx({"a": 0.3, "b": 1.3}[last], abs=0.2)


def test_a_song_ends_well_when_the_next_cannot_be_played(listener):
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", File("file:///nowhere/song.flac"))
    listener.until(lambda l: "ended" in l.kinds() or "error" in l.kinds())
    assert listener.events[-1][0] == "ended" and listener.events[-1][2] == "a"
    assert when("ended", "a") > 0.8


# ---- speed and volume

@pytest.mark.parametrize("speed, seconds", [(2, 0.5), (0.5, 2)])
def test_a_song_can_play_faster_or_slower(listener, speed, seconds):
    when = moments(listener)
    listener.player.set_speed(speed)
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "ended" in l.kinds())
    assert when("ended", "a") == pytest.approx(seconds, abs=0.2)


def test_the_speed_changes_in_the_middle(listener):
    when = moments(listener)
    listener.player.load("a", BEEP, 0, True)
    listener.until(lambda l: "playing" in l.kinds())
    listener.player.set_speed(0.5)
    listener.until(lambda l: "ended" in l.kinds())
    assert when("ended", "a") > 1.4
    assert max(data["pos"] for kind, data, _track in listener.events if kind == "time") <= 1.05, "seconds of the song, not of the clock"


def test_at_another_speed_every_song_starts_for_itself(listener, other):
    """The next one would begin at the usual speed."""
    listener.player.set_speed(2)
    listener.player.load("a", BEEP, 0, True)
    listener.player.follow("b", other)
    listener.until(lambda l: "ended" in l.kinds())
    assert listener.events[-1] == ("ended", None, "a") and "next" not in listener.kinds()


# ---- fading

@pytest.fixture
def tone(tmp_path):
    """Four seconds of an even tone, at half of what fits."""
    return File(make(tmp_path / "tone.flac", 4, "freq=600 volume=0.5").as_uri())


@pytest.fixture
def sounding(listener, tone):
    listener.player.load("a", tone, 0, True)
    listener.until(lambda l: len(l.sound) > 5)
    assert listener.level() == pytest.approx(0.5, abs=0.02)
    return listener


def test_a_song_fades_so_that_two_of_them_together_stay_as_loud_as_one(sounding):
    sounding.player.fade(0, 1)
    sounding.wait(0.5)
    assert sounding.level() == pytest.approx(0.5 * math.sin(math.pi / 4), abs=0.04), "half way it is half the power"
    sounding.wait(0.6)
    assert sounding.level() == 0
    sounding.player.fade(1)
    sounding.wait(0.1)
    assert sounding.level() == pytest.approx(0.5, abs=0.02), "at once"


def test_a_fade_is_smooth(sounding):
    """The pieces that a FLAC file comes in are a tenth of a second long; as steps in the volume, they could be heard."""
    del sounding.sound[:]
    sounding.player.fade(0, 1)
    sounding.wait(1.1)
    steps = [before - after for before, after in zip(sounding.sound, sounding.sound[1:])]
    assert max(steps) < 0.03 and min(steps) > -0.01


def test_a_fade_can_be_held_and_goes_on_from_there(sounding):
    sounding.player.fade(0, 1)
    sounding.wait(0.5)
    sounding.player.hold()
    sounding.wait(0.4)
    assert sounding.level() == pytest.approx(0.35, abs=0.04)
    sounding.player.fade(1, 0.3)
    sounding.wait(0.5)
    assert sounding.level() == pytest.approx(0.5, abs=0.02)


def test_the_volume_changes_while_a_song_fades(sounding):
    sounding.player.fade(0, 1)
    sounding.wait(0.4)
    sounding.player.set_volume(0.5)
    sounding.wait(0.1)
    assert sounding.level() == pytest.approx(0.18, abs=0.03)


def test_a_song_can_begin_silently(listener, tone):
    listener.player.fade(0)
    listener.player.load("a", tone, 0, True)
    listener.until(lambda l: "playing" in l.kinds())
    listener.wait(0.1)
    assert max(listener.sound) == 0
    listener.player.fade(1, 0.2)
    listener.wait(0.4)
    assert listener.level() == pytest.approx(0.5, abs=0.02)
