"""Every song equally loud: how that is measured, and what is made of it."""

import math

import pytest

from musify.levelling import TARGET, Levelling, Loudness, measure
from musify.reading import File
from tests.test_native import BEEP


def part(lufs):
    """A tenth of a second that is as loud as that."""
    return 10 ** ((lufs + 0.691) / 10)


# ---- measuring

def loudness(parts):
    music = Loudness()
    for one in parts:
        music.add(one, 0.5)
    return music.lufs


def test_loudness_is_measured_like_broadcasters_do():
    assert loudness([part(-23)] * 100) == pytest.approx(-23, abs=0.06)
    assert loudness([0] * 100 + [part(-23)] * 100) == pytest.approx(-23, abs=0.1), "silence doesn't count"
    assert loudness([part(-50)] * 300 + [part(-14)] * 300) == pytest.approx(-14, abs=0.1), "nor does a quiet beginning"
    assert loudness([part(-20)] * 300 + [part(-14)] * 300) == pytest.approx(-16, abs=0.2), "but quieter verses do"
    assert loudness([0] * 100) is None and loudness([part(-14)] * 2) is None and loudness([]) is None


def test_only_sound_counts_as_heard():
    music = Loudness()
    for one in [0] * 100 + [part(-23)] * 100:
        music.add(one, 0.25)
    assert music.seconds == pytest.approx(10, abs=0.4) and music.peak == 0.25


def test_a_file_is_measured_in_a_moment(tmp_path):
    from gi.repository import Gst
    Gst.init(None)
    file = tmp_path / "tone.flac"
    making = Gst.parse_launch("audiotestsrc num-buffers=300 samplesperbuffer=4410 freq=1000 volume=0.0708 "  # 30 s at -23 dB
                              f"! audio/x-raw,rate=44100,channels=1 ! audioconvert ! audio/x-raw,channels=2 ! flacenc ! filesink location={file}")
    making.set_state(Gst.State.PLAYING)
    making.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS)
    making.set_state(Gst.State.NULL)
    lufs, peak, seconds = measure(File(file.as_uri()))
    assert lufs == pytest.approx(-23, abs=0.1) and peak == pytest.approx(0.0708, abs=0.001) and seconds == pytest.approx(30, abs=0.2)


def test_what_is_not_music_has_no_loudness():
    assert measure(File("file:///nowhere/song.flac")) is None
    assert measure(File("file:///etc/passwd")) is None
    assert measure(BEEP)[2] == pytest.approx(1, abs=0.2)


# ---- deciding

class Fake:
    """What `Levelling` works with. `gain` is how many dB louder the music is played now."""

    def __init__(self):
        self.gain, self.steps = 0.0, []
        self.found = {}  # what is known about songs
        self.files = {}  # what would be measured
        self.measured = []
        self.work = []
        self.listening = False

    def turn(self, factor):
        self.gain = 20 * math.log10(factor)
        self.steps.append(self.gain)

    def keep(self, track_id, *found):
        self.found[track_id] = found

    def measure(self, track_id):
        self.measured.append(track_id)
        return self.files.get(track_id)

    def later(self, work, done):
        self.work.append(lambda: done(work()))

    def do_the_work(self):
        work, self.work = self.work, []
        for one in work:
            one()

    def listen(self, on):
        self.listening = on


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def levelling(fake):
    levelling = Levelling(fake.turn, fake.found.get, fake.keep, fake.measure, fake.later, fake.listen)
    levelling.use(True)
    return levelling


def state(song, status="playing", loudness=0.25, album=None, local=False, **more):
    track = {"id": song, "title": song, "album": album and {"id": album, "name": album}, **({"source": "local"} if local else {})}
    return {"track": track, "status": status, "loudness": loudness, "advert": False, "fading": False, "overlap": 0, "following": None, **more}


def listen(levelling, lufs, seconds, loudness=0.25, peak=0.5, knob=1.0):
    """The song plays on for so long. What is heard has the volume that the player has, times what someone changes in GNOME's settings."""
    volume = loudness * knob
    for tenth in range(1, int(seconds * 10) + 1):
        levelling.heard(part(lufs) * volume ** 2, peak * volume)
        levelling.tick()
        if not tenth % 20:
            levelling.sure(volume)


def test_a_song_heard_before_is_right_from_the_first_note(levelling, fake):
    fake.found |= {"quiet": (TARGET - 5, 0.4, 200), "loud": (TARGET + 6, 1.0, 200)}
    levelling.show(state("quiet", "loading"))
    assert fake.gain == pytest.approx(5)
    levelling.show(state("loud", "loading"))
    assert fake.gain == pytest.approx(-6)


def test_nothing_is_raised_so_far_that_it_would_be_cut_off(levelling, fake):
    fake.found |= {"quiet": (TARGET - 5, 0.9, 200)}
    levelling.show(state("quiet", loudness=1.0))
    assert fake.gain == pytest.approx(0, abs=0.1), "at full volume there is no room"
    levelling.show(state("quiet", loudness=0.7))
    assert 2 < fake.gain < 3.2
    levelling.show(state("quiet", loudness=0.25))
    assert fake.gain == pytest.approx(5)


def test_quieter_or_louder_altogether(levelling, fake):
    fake.found |= {"song": (TARGET - 1, 0.4, 200), "other": (TARGET + 1, 0.4, 200)}
    levelling.show(state("song"))
    for level, raised in (("quiet", -4), ("loud", 4), ("normal", 1)):
        levelling.use(True, level)
        assert fake.gain == pytest.approx(raised), level
    levelling.use(True, "quiet")
    levelling.show(state("other"))
    assert fake.gain == pytest.approx(-6)


def test_quieter_in_the_middle_of_an_album(levelling, fake):
    fake.found |= {"first": (TARGET - 2, 0.4, 200), "second": (TARGET - 5, 0.4, 200)}
    for song in ("first", "second"):
        levelling.show(state(song, album="Album"))
        assert fake.gain == pytest.approx(2)
    levelling.use(True, "quiet")
    assert fake.gain == pytest.approx(-3)


def test_very_quiet_songs_are_not_raised_without_limit(levelling, fake):
    fake.found |= {"whisper": (-45, 0.05, 200), "roar": (0, 1.0, 200)}
    levelling.show(state("whisper"))
    assert fake.gain == pytest.approx(8)
    levelling.show(state("roar"))
    assert fake.gain == pytest.approx(-12)


def test_a_new_song_is_listened_to_and_brought_there_slowly(levelling, fake):
    levelling.show(state("new"))
    assert fake.gain == 0 and fake.listening
    listen(levelling, TARGET - 6, 5)
    assert fake.gain < 1, "it may only be the beginning"
    listen(levelling, TARGET - 6, 75)
    assert fake.gain == pytest.approx(6, abs=0.3)
    steps = [abs(b - a) for a, b in zip(fake.steps, fake.steps[1:])]
    assert max(steps) < 0.06, "nobody hears it happen"
    levelling.show(state("other"))
    assert fake.found["new"] == (pytest.approx(TARGET - 6, abs=0.1), pytest.approx(0.5, abs=0.01), pytest.approx(80, abs=2))


def test_the_volume_makes_no_difference_to_what_is_measured(levelling, fake):
    levelling.show(state("new", loudness=0.81))
    listen(levelling, -18, 30, loudness=0.81)
    levelling.show(state("new", loudness=0.04))
    levelling.heard(part(-18) * 0.81 ** 2, 0.4)  # what was already on its way when the volume changed
    listen(levelling, -18, 30, loudness=0.04)
    levelling.show(state("other"))
    assert fake.found["new"][0] == pytest.approx(-18, abs=0.1)
    assert fake.found["new"][1] == pytest.approx(0.5, abs=0.02)


def test_nor_does_the_volume_in_the_settings_of_gnome(levelling, fake):
    """The player's own volume is the one that is listed there, so it can be moved behind Musify's back."""
    levelling.show(state("new"))
    listen(levelling, -18, 30)
    listen(levelling, -18, 1.5, knob=0.2)  # nobody knows yet
    listen(levelling, -18, 60, knob=0.2)
    levelling.show(state("other"))
    assert fake.found["new"] == (pytest.approx(-18, abs=0.1), pytest.approx(0.5, abs=0.02), pytest.approx(88, abs=3))


def test_what_youtube_itself_takes_off_belongs_to_the_song(levelling, fake):
    """Loud songs are turned down by its player. That is heard in every song that is played, and needs no second time."""
    levelling.show(state("new"))
    listen(levelling, -8, 60, knob=0.5)
    levelling.show(state("other"))
    assert fake.found["new"][0] == pytest.approx(-14, abs=0.1)


def test_nothing_is_measured_while_the_volume_moves(levelling, fake):
    levelling.show(state("new", fading=True, overlap=5))
    assert not fake.listening
    levelling.show(state("new"))
    assert fake.listening
    levelling.show(state("new", fading=True))
    assert not fake.listening


def test_too_little_of_a_song_is_not_kept(levelling, fake):
    levelling.show(state("skipped"))
    listen(levelling, -30, 10)
    levelling.show(state("other"))
    assert not fake.found


def test_the_better_measurement_is_kept(levelling, fake):
    fake.found["song"] = (-15, 0.9, 100)
    levelling.show(state("song"))
    listen(levelling, -30, 40)
    assert fake.gain == pytest.approx(TARGET + 15), "a song that is known stays as it is"
    levelling.show(state("other"))
    assert fake.found["song"] == (-15, 0.9, 100)


def test_a_song_that_was_hardly_known_is_known_better_afterwards(levelling, fake):
    fake.found["song"] = (-15, 0.9, 40)
    levelling.show(state("song"))
    assert fake.gain == pytest.approx(1) and fake.listening
    listen(levelling, -17, 80)
    assert fake.gain == pytest.approx(1), "next time"
    levelling.show(state("other"))
    assert fake.found["song"] == (pytest.approx(-17, abs=0.1), pytest.approx(0.5, abs=0.01), pytest.approx(80, abs=2))


def test_what_was_heard_is_kept_when_the_app_closes(levelling, fake):
    levelling.show(state("new"))
    listen(levelling, -18, 60)
    levelling.close()
    assert "new" in fake.found and not fake.listening


def test_adverts_and_silence_are_left_alone(levelling, fake):
    fake.found["song"] = (TARGET - 5, 0.4, 200)
    levelling.show(state("song", advert=True))
    assert fake.gain == 0 and not fake.listening
    levelling.show(state("song"))
    assert fake.gain == pytest.approx(5)
    levelling.show(state("new", advert=True))
    listen(levelling, -5, 40)
    levelling.show(state("new", loudness=0))
    listen(levelling, -5, 40)
    levelling.show(state("new", "paused"))
    listen(levelling, -5, 40)
    levelling.show(state("other"))
    assert "new" not in fake.found


def test_the_songs_of_an_album_keep_their_differences(levelling, fake):
    """On a record that is played from song to song, the quiet song is meant to be quiet."""
    fake.found |= {"one": (TARGET + 4, 1.0, 200), "two": (TARGET + 1, 1.0, 200), "three": (TARGET - 5, 0.4, 200)}
    levelling.show(state("one", album="A"))
    levelling.show(state("two", album="A"))
    assert fake.gain == pytest.approx(-4)
    levelling.show(state("three", album="B"))
    assert fake.gain == pytest.approx(5)


def test_files_are_measured_before_they_play(levelling, fake):
    fake.files |= {"local:a": (TARGET - 4, 0.3, 180), "local:b": (TARGET + 3, 1.0, 180)}
    levelling.show(state("local:a", local=True, following="local:b"))
    assert not fake.listening, "there is a quicker way"
    fake.do_the_work()
    fake.do_the_work()
    for _ in range(40):
        levelling.tick()
    assert fake.gain == pytest.approx(4)
    assert fake.found.keys() == {"local:a", "local:b"}
    levelling.show(state("local:b", "loading", local=True))
    assert fake.gain == pytest.approx(-3)
    levelling.show(state("local:a", local=True, following="local:b"))
    assert fake.measured == ["local:a", "local:b"] and not fake.work, "once is enough"


def test_a_file_that_cannot_be_measured_is_not_tried_again_and_again(levelling, fake):
    for _ in range(3):
        levelling.show(state("local:x", local=True))
        fake.do_the_work()
        levelling.show(state("local:y", local=True))
        fake.do_the_work()
    assert fake.measured == ["local:x", "local:y"]


def test_songs_that_overlap_change_over_gradually(levelling, fake):
    fake.found |= {"one": (TARGET + 6, 1.0, 200), "two": (TARGET - 4, 0.4, 200)}
    levelling.show(state("one"))
    levelling.show(state("two", "loading", overlap=5))
    assert fake.gain == pytest.approx(-6)
    for _ in range(25):
        assert levelling.tick()
    assert fake.gain == pytest.approx(-1, abs=0.4)
    for _ in range(40):
        levelling.tick()
    assert fake.gain == pytest.approx(4) and not levelling.tick()


def test_switching_it_off_and_on(levelling, fake):
    fake.found["song"] = (TARGET - 5, 0.4, 200)
    levelling.show(state("song"))
    levelling.use(False)
    assert fake.gain == 0 and not fake.listening
    levelling.show(state("new"))
    assert fake.gain == 0 and not fake.listening
    levelling.show(state("song"))
    levelling.use(True)
    assert fake.gain == pytest.approx(5)


def test_nothing_plays(levelling, fake):
    levelling.show({"track": None, "status": "idle", "loudness": 0.5, "advert": False, "fading": False, "overlap": 0, "following": None})
    assert fake.gain == 0 and not fake.listening
