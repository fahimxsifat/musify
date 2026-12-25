"""Music over the session's real sound server: files, the web view, and what the sound settings do to both."""

import base64
import contextlib
import json
import math
import os
import pathlib
import re
import statistics
import subprocess
import sys
import time

import pytest
from gi.repository import GLib, Gst
from mutagen.flac import FLAC

from musify import levelling, webpage
from musify.native import NativePlayer
from musify.reading import File
from musify.sound import Sound, controls, outputs, response, tidy

BEEP = pathlib.Path(__file__).parents[1] / "fixtures" / "beep.flac"
PLAY = """
import sys
from gi.repository import GLib
from musify.native import NativePlayer
from musify.reading import File
loop, heard = GLib.MainLoop(), []
def hear(kind, data, track):
    heard.append((kind, data))
    if kind in ("playing", "error"):
        loop.quit()
player = NativePlayer(hear)
player.set_volume(0.25)
player.load("local:beep", File(sys.argv[1]))
GLib.timeout_add(4000, loop.quit)
loop.run()
if heard:
    print(heard[0], flush=True)
else:
    parts = player._pipeline.iterate_recurse()
    while (found := parts.next())[1]:
        print(found[1].get_name(), *(value.value_nick for value in found[1].get_state(0)), end=", ")
    print(flush=True)
sys.stdin.read()
"""


def start():
    return subprocess.Popen([sys.executable, "-c", PLAY, BEEP.as_uri()], cwd=BEEP.parents[2], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)


def test_a_file_starts_every_time():
    # A program's first song is the one that can go wrong, so each try is a program of its own.
    for _ in range(6):
        said = [player.communicate("")[0].strip() for player in [start() for _ in range(4)]]
        assert said == ["('playing', None)"] * 4


@contextlib.contextmanager
def playing():
    """A program that plays a file, until the end of the block."""
    player = start()
    try:
        assert "playing" in player.stdout.readline()
        yield
    finally:
        player.communicate("")


def volumes():
    """What GNOME shows as the volume of each stream of sound."""
    return [{side["value_percent"] for side in stream["volume"].values()} for stream in pactl("list", "sink-inputs")]


def test_the_sound_settings_name_the_app():
    with playing():
        streams = subprocess.run(["pactl", "list", "sink-inputs"], capture_output=True, text=True).stdout
        assert volumes() == [{"100%"}], "that is for the listener to choose; Musify has its own"
    assert 'application.name = "Musify"' in streams and 'media.role = "music"' in streams
    assert 'target.object = "musify-sound"' in streams, "the sound settings work for files"


def test_the_volume_that_the_desktop_remembers_is_not_added_to_ours():
    """What it remembers for Musify is where YouTube's player had it, and files have a volume of their own."""
    with playing():
        for stream in pactl("list", "sink-inputs"):
            subprocess.run(["pactl", "set-sink-input-volume", str(stream["index"]), "30%"])
        pump(0.5)  # until it is remembered
        assert volumes() == [{"30%"}]
    with playing():
        assert volumes() == [{"100%"}]


def a_video(file):
    """Ten seconds of a moving picture with a tone."""
    making = Gst.parse_launch(
        "videotestsrc num-buffers=50 ! video/x-raw,width=160,height=120,framerate=5/1 ! vp8enc deadline=1 ! queue ! webmmux name=both "
        f"! filesink location={file} audiotestsrc num-buffers=431 ! audio/x-raw,rate=44100 ! audioconvert ! vorbisenc ! queue ! both.")
    making.set_state(Gst.State.PLAYING)
    end = making.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    making.set_state(Gst.State.NULL)
    assert end.type == Gst.MessageType.EOS
    return "data:video/webm;base64," + base64.b64encode(file.read_bytes()).decode()


def test_the_web_view_cannot_keep_the_screen_on(app, tmp_path, monkeypatch):
    # By itself it does that for as long as it plays anything, even while its window is put away.
    # Whether the screen may go dark is for Musify to say; see desktop.py.
    asked = tmp_path / "asked.txt"
    monkeypatch.setattr(webpage, "build_page", lambda nonce, handed: f'<video autoplay src="{a_video(tmp_path / "clip.webm")}"></video>')
    listening = subprocess.Popen(["dbus-monitor", "--session", "type='method_call',member='Inhibit'"], stdout=asked.open("w"))
    try:
        app.until(lambda: "NameAcquired" in asked.read_text(), what="an ear on the bus")
        app.view.terminate_web_process()  # the next one shows the video
        app.wait("document.querySelector('video')?.currentTime > 1", 20)
    finally:
        listening.terminate()
        listening.wait()
    assert "HTMLMediaElement" not in asked.read_text()


def test_the_web_view_is_called_musify_too(app, tmp_path, monkeypatch):
    monkeypatch.setattr(webpage, "build_page", lambda nonce, handed: f'<video autoplay src="{a_video(tmp_path / "clip.webm")}"></video>')
    app.view.terminate_web_process()
    app.wait("document.querySelector('video')?.currentTime > 1", 20)
    about = [stream["properties"] for stream in pactl("list", "sink-inputs")]
    assert [found["application.name"] for found in about] == ["Musify"], "and not WebKit"
    assert about[0]["target.object"] == "musify-sound", "the sound settings work for YouTube"
    assert about[0]["application.icon_name"] == "app.musify.Musify"


# ---- what the sound settings do

def pactl(*words):
    return json.loads(subprocess.run(["pactl", "-f", "json", *words], capture_output=True, text=True).stdout)


def pump(seconds=0.0, until=lambda: False):
    late = []
    GLib.timeout_add(int(seconds * 1000), lambda: late.append(True))
    while not late and not until():
        GLib.MainContext.default().iteration(True)


@pytest.fixture
def no_choice():
    """Nobody has chosen an output in the settings. Whoever did gets theirs back."""
    def metadata(*words):
        return subprocess.run(["pw-metadata", *words], capture_output=True, text=True).stdout
    key = "default.configured.audio.sink"
    before = re.search(r"value:'(.+)' type:", metadata("0", key))
    metadata("-d", "0", key)
    yield
    if before:
        metadata("0", key, before.group(1), "Spa:String:JSON")
    else:
        metadata("-d", "0", key)


@pytest.fixture
def speakers(no_choice):
    """Two loudspeakers, the first of which the computer uses."""
    made = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={name}", f"sink_properties=priority.session={rank}"],
                           capture_output=True, text=True).stdout.strip() for name, rank in (("desk", 1000), ("usb", 900))]
    yield ("desk", "usb")
    for module in made:
        subprocess.run(["pactl", "unload-module", module])


@contextlib.contextmanager
def tones(*tones, level=0.02, to="musify-sound"):
    """The same tone on both sides, or one for each, played like Musify plays files. `play.tone(n)` changes it."""
    places = [(1, 1)] if len(tones) < 2 else [(1, 0), (0, 1)]
    pipeline = Gst.parse_launch(
        "audiomixer name=both ! audio/x-raw,format=F32LE,rate=48000,channels=2 ! pulsesink name=out client-name=Tones buffer-time=60000 latency-time=10000 " + " ".join(
            f"audiotestsrc name=tone{n} is-live=true wave=sine freq={tone} volume={level} ! audio/x-raw,format=F32LE,rate=48000,channels=1 "
            f'! audioconvert mix-matrix="<<(float){left}>,<(float){right}>>" ! audio/x-raw,channels=2 ! both.'
            for n, (tone, (left, right)) in enumerate(zip(tones or [1000], places, strict=True))))
    about = Gst.Structure.new_empty("props")
    about.set_value("target.object", to)
    about.set_value("state.restore-props", "false")
    pipeline.get_by_name("out").set_property("stream-properties", about)
    pipeline.tone = lambda tone: pipeline.get_by_name("tone0").set_property("freq", tone)
    pipeline.set_state(Gst.State.PLAYING)
    try:
        yield pipeline
    finally:
        pipeline.set_state(Gst.State.NULL)


class Ear:
    """Says how loud it is at a loudspeaker, in dB, on the left and on the right."""

    def __init__(self, speaker):
        self._pipeline = Gst.parse_launch(f"pulsesrc device={speaker}.monitor buffer-time=40000 latency-time=10000 ! audio/x-raw,format=F32LE,rate=48000,channels=2 "
                                          "! level interval=100000000 ! fakesink sync=false")
        self._bus = self._pipeline.get_bus()
        self._pipeline.set_state(Gst.State.PLAYING)

    def _parts(self):
        """What has been heard since the last look, by tenths of a second."""
        while message := self._bus.pop_filtered(Gst.MessageType.ELEMENT):
            yield message.get_structure().get_value("rms")

    def hear(self, wait=0.35, best=statistics.median):
        """The middle one of five measurements: on a busy computer, one of them may have a gap."""
        pump(wait)
        for _ in self._parts():
            pass
        found, until = [], time.monotonic() + 3
        while len(found) < 6 and time.monotonic() < until:
            pump(0.05)
            found += self._parts()
        return [round(best(side), 1) for side in zip(*found[1:], strict=True)]  # the first may have begun before the change

    def expect(self, wanted, within, wait=0.35, about=""):
        """A tone that is too loud or too quiet stays that way. Gaps on a busy computer don't, so it gets some time."""
        until, right = time.monotonic() + 6, pytest.approx(wanted, abs=within)
        while (heard := self.hear(wait)) != right and time.monotonic() < until:
            wait = 0
        assert heard == right, about

    def close(self):
        self._pipeline.set_state(Gst.State.NULL)


def places():
    """Where each stream of sound comes out."""
    names = {sink["index"]: sink["name"] for sink in pactl("list", "sinks")}
    return [names.get(stream["sink"]) for stream in pactl("list", "sink-inputs")]


def tune(file, seconds=8, channels=1, volume=0.1, tone=1000):
    """A music file."""
    making = Gst.parse_launch(f"audiotestsrc num-buffers={seconds * 50} samplesperbuffer=882 freq={tone} volume={volume} "
                              f'! audio/x-raw,rate=44100,channels={channels} ! flacenc ! filesink location="{file}"')
    making.set_state(Gst.State.PLAYING)
    end = making.get_bus().timed_pop_filtered(10 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    making.set_state(Gst.State.NULL)
    assert end.type == Gst.MessageType.EOS
    return file


@pytest.fixture
def tunes(tmp_path):
    """The addresses of three music files. The second is in stereo, so the loudspeaker has to be opened anew for it."""
    return [tune(tmp_path / f"{n}.flac", channels=1 + n % 2).as_uri() for n in range(3)]


@pytest.fixture
def file_player():
    """What plays files; `.told` has its news."""
    told = []
    player = NativePlayer(lambda kind, data, track_id: told.append((kind, track_id)))
    player.told = told
    yield player
    player.stop()


@pytest.fixture
def ear(speakers):
    with contextlib.closing(Ear(speakers[0])) as ear:
        yield ear


@pytest.fixture
def effects():
    told = []
    with contextlib.closing(Sound(lambda: told.append(True))) as effects:
        yield effects
    assert not told


PLAIN = -37.0  # what a tone of `tones` arrives with when nothing is changed


def test_the_equaliser_does_what_its_curve_says(ear, effects):
    wish = tidy({"preset": "rock"})
    knobs = controls(wish)
    gains = [knobs[f"eqL{i}:Gain"] for i in range(10)]
    room = 20 * math.log10(knobs["outL:Mult"])
    with tones() as play:
        ear.expect([PLAIN, PLAIN], 0.2)
        effects.use(wish)
        for tone in (31, 62, 180, 700, 1000, 5000, 9000, 16000):
            play.tone(tone)
            ear.expect([PLAIN + room + response(gains, tone)] * 2, 0.4, about=tone)
        effects.use({})
        ear.expect([PLAIN, PLAIN], 0.2, about="everything is as before")
    assert [sink["name"] for sink in pactl("list", "sinks")] == ["desk", "usb"], "the detour is gone"


def test_mono(ear, effects):
    with tones(700, 1900):
        effects.use({"stereo": 0})
        ear.expect([PLAIN - 3, PLAIN - 3], 0.3, about="half of both on both sides")


def test_more_on_one_side(ear, effects):
    with tones(700, 1900):
        effects.use({"balance": 50})
        ear.expect([PLAIN - 6, PLAIN], 0.3, about="half as much on the left")


def test_without_the_singer(ear, effects):
    with tones(1000) as play:
        effects.use({"voice": 0})
        assert max(ear.hear()) < PLAIN - 25, "what is the same on both sides is the singer"
        play.tone(60)
        ear.expect([PLAIN, PLAIN], 1, about="the bass stays")
    with tones(700, 1900):
        assert min(ear.hear()) > PLAIN - 5, "and what is only on one side"


def test_a_song_starts_with_the_effects_in_place(ear, effects):
    effects.use({"preset": "bass"})
    effects.level(0.5)
    knobs = controls(tidy({"preset": "bass"}), 0.5)
    quieter = 20 * math.log10(knobs["outL:Mult"]) + response([knobs[f"eqL{i}:Gain"] for i in range(10)], 1000)
    assert quieter < -8
    pump(0.5)
    for _ in range(3):
        with tones() as play:
            ear.expect([PLAIN + quieter] * 2, 0.3, wait=0.6)
            play.set_state(Gst.State.PAUSED)
            pump(0.3)
            play.set_state(Gst.State.PLAYING)
            ear.expect([PLAIN + quieter] * 2, 0.3, wait=0.6)


def test_the_music_plays_on_another_output(ear, speakers, effects):
    with tones(), contextlib.closing(Ear("usb")) as other:
        effects.use({"output": "usb"})
        other.expect([PLAIN, PLAIN], 0.4, wait=0.6)
        assert ear.hear()[0] < -90
        effects.use({"output": "gone"})
        ear.expect([PLAIN, PLAIN], 0.4, wait=0.6, about="one that isn't there: where the computer plays")
        assert [stream["volume"]["front-left"]["value_percent"] for stream in pactl("list", "sink-inputs")] == ["100%"], "one entry in GNOME's settings"


def test_every_file_takes_the_detour(speakers, effects, file_player, tunes):
    """Left alone, GStreamer keeps to the loudspeaker that the first song came out of."""
    file_player.load(1, File(tunes[0]))
    pump(0.6)
    assert places() == ["desk"]
    effects.use({"preset": "bass"})
    pump(0.6)
    assert places() == ["musify-sound"], "switched on while a song plays"
    effects.use({})
    pump(0.6)
    assert places() == ["desk"]
    effects.use({"preset": "bass"})
    file_player.load(2, File(tunes[1]))
    pump(0.6)
    assert places() == ["musify-sound"], "the next song"
    [before] = pactl("list", "sink-inputs")
    file_player.follow(3, File(tunes[2]))
    file_player.seek(6.5)
    pump(6, until=lambda: ("next", 3) in file_player.told)
    pump(0.6)
    assert places() == ["musify-sound"], "one that follows without a gap"
    [after] = pactl("list", "sink-inputs")
    assert after["index"] == before["index"], "although it is in mono, the loudspeaker isn't closed and opened for it"


def test_files_go_where_the_computer_plays(speakers, file_player, tunes):
    """Somebody puts on headphones between two songs, or during one."""
    file_player.load(1, File(tunes[0]))
    pump(0.6)
    assert places() == ["desk"]
    file_player.pause()
    subprocess.run(["pactl", "set-default-sink", "usb"])
    pump(0.4)
    file_player.load(2, File(tunes[1]))
    pump(0.6)
    assert places() == ["usb"]
    subprocess.run(["pactl", "set-default-sink", "desk"])
    pump(0.6)
    assert places() == ["desk"]


def test_every_video_takes_the_detour(app, speakers, effects, tmp_path, monkeypatch):
    page = "<body>" + "".join(f'<script>const clip{n} = "{a_video(tmp_path / f"{n}.webm")}";</script>' for n in range(2)) + '<video autoplay></video>'
    monkeypatch.setattr(webpage, "build_page", lambda nonce, handed: page.replace("<script>", f'<script nonce="{nonce}">'))
    effects.use({"preset": "bass"})
    app.view.terminate_web_process()
    for n in range(2):
        app.wait(f"typeof clip{n} === 'string' && (document.querySelector('video').src = clip{n}, true)", 20)
        app.wait("document.querySelector('video').currentTime > 0.6", 20)
        assert places() == ["musify-sound"], n
    subprocess.run(["pactl", "set-default-sink", "usb"])
    effects.use({})
    pump(0.6)
    assert places() == ["usb"], "where the computer plays"


def test_the_outputs_that_there_are(speakers, effects):
    effects.use({"preset": "bass"})
    pump(0.6)
    made = subprocess.run(["pactl", "load-module", "module-null-sink", "sink_name=tv", "sink_properties=node.description=Television"], capture_output=True, text=True).stdout.strip()
    try:
        found = outputs()
    finally:
        subprocess.run(["pactl", "unload-module", made])
    assert [output["id"] for output in found] == ["desk", "tv", "usb"], "without the detour"
    assert next(output["name"] for output in found if output["id"] == "tv") == "Television"
    assert all(output["name"] for output in found)


def test_the_computer_never_picks_the_effects_by_itself(speakers, effects):
    effects.use({"preset": "bass"})
    pump(0.6)
    said = subprocess.run(["pactl", "get-default-sink"], capture_output=True, text=True).stdout.strip()
    assert said == "desk"


# ---- how loud a song from YouTube is

@pytest.fixture
def meter():
    """What the ear of the levelling tells: `.parts` and `.volumes`."""
    parts, volumes = [], []
    with contextlib.closing(levelling.Ear(lambda *part: parts.append(part), volumes.append, lambda work, done: done(work()))) as meter:
        meter.parts, meter.volumes = parts, volumes
        yield meter
    assert not subprocess.run(["pgrep", "-x", "pw-cat", "-P", str(os.getpid())], capture_output=True).stdout


def lufs(part):
    return 10 * math.log10(part[0]) - 0.691


def lately(meter):
    """How loud it was in the last second. One part of it may have a gap when the computer is busy."""
    return statistics.median(map(lufs, meter.parts[-10:]))


def test_the_loudness_of_what_plays_is_heard(speakers, effects, meter):
    effects.use({"levelling": True, "preset": "bass"})
    with tones() as play:
        pump(0.6)
        meter.listen(True)
        pump(1.5)
        assert lately(meter) == pytest.approx(-34, abs=0.1), "before anything is changed"
        assert statistics.median(peak for _power, peak in meter.parts[-10:]) == pytest.approx(0.02, abs=0.0005) and meter.volumes == [1]
        before = len(meter.parts)
        pump(1)
        assert len(meter.parts) - before == pytest.approx(10, abs=2), "tenths of a second"
        assert not pactl("list", "source-outputs"), "GNOME would show a microphone"
        for stream in pactl("list", "sink-inputs"):
            subprocess.run(["pactl", "set-sink-input-volume", str(stream["index"]), "50%"])
        pump(3)
        assert lately(meter) == pytest.approx(-34 - 18, abs=0.2) and meter.volumes[-1] == pytest.approx(0.125, abs=0.001)
        play.set_state(Gst.State.PAUSED)
        pump(0.5)
        before = len(meter.parts)
        pump(0.5)
        assert len(meter.parts) == before or lufs(meter.parts[-1]) < -90


def test_every_song_is_equally_loud_in_the_end(driver, ear):
    """The whole way, from two files through the window to the loudspeaker."""
    for title, volume in (("A quiet tune", 0.1), ("B loud tune", 0.5)):
        song = FLAC(tune(driver.music / f"{title}.flac", 20, volume=volume))
        song.update(title=title, artist="Band")
        song.save()
    app = driver.open(sink=lambda: None)
    app.go("local")
    app.wait("T.all('#main .row').length === 2")

    def loudness(title):
        app.js(f"T.twice(T.all('#main .row').find((row) => row.innerText.includes('{title}')))")
        app.wait(f"T.one('#bar .title').innerText === '{title}' && !!T.named('Pause', '#bar')")
        return ear.hear(1.5, max)[0]  # a gap can only make a tone quieter
    assert loudness("B loud tune") - loudness("A quiet tune") == pytest.approx(14, abs=0.5), "as they were made"
    app.api.call("setSetting", ["sound", {"levelling": True}])
    app.until(lambda: all(app.library.loudness(song["id"]) for song in app.local.tracks()), what="both to be measured")
    assert loudness("B loud tune") == pytest.approx(loudness("A quiet tune"), abs=0.3)


def test_nothing_but_musify_is_measured(speakers, effects, meter):
    effects.use({"levelling": True})
    pump(0.6)
    meter.listen(True)
    with tones(to="desk"):  # another program
        pump(1.2)
        assert all(part[0] < 1e-9 for part in meter.parts)
        effects.use({})
        pump(1.2)
        assert all(part[0] < 1e-9 for part in meter.parts), "also when the detour is gone"
    effects.use({"levelling": True})
    with tones():
        pump(1.5)
        assert lufs(meter.parts[-1]) == pytest.approx(-34, abs=0.1), "and when it is back"
    meter.listen(False)
    pump(0.3)
    before = len(meter.parts)
    pump(0.5)
    assert len(meter.parts) == before


def test_the_ear_goes_when_musify_is_killed(speakers, effects):
    effects.use({"levelling": True})
    pump(0.6)
    script = "import sys; from gi.repository import GLib, Gst; from musify.levelling import Ear; Gst.init(None); ear = Ear(*[lambda *what: None] * 3); ear.listen(True); print('on', flush=True); GLib.MainLoop().run()"
    program = subprocess.Popen([sys.executable, "-W", "ignore", "-c", script], cwd=BEEP.parents[2], stdout=subprocess.PIPE, text=True)
    try:
        assert program.stdout.readline() == "on\n"

        def helper():
            return subprocess.run(["pgrep", "-x", "pw-cat", "-P", str(program.pid)], capture_output=True, text=True).stdout.strip()
        pump(3, until=helper)
        ear = pathlib.Path("/proc", helper() or "none")
        assert ear.exists()
    finally:
        program.kill()
        program.communicate()
    pump(3, until=lambda: not ear.exists())
    assert not ear.exists()
