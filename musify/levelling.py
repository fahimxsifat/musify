# SPDX-License-Identifier: MIT
"""Every song equally loud.

How loud a song is, is measured once and remembered: a file in advance, a song from YouTube while it plays for the
first time. So the volume never moves up and down within a song, and quiet passages stay quiet.
"""

import collections
import math
import subprocess
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from .native import PATIENCE  # noqa: E402
from .sound import LEVELS, OUTPUT, nodes  # noqa: E402

TARGET = LEVELS["normal"]
MOST, LEAST = 8, -12  # dB
SPARE = 1  # dB that stay free above the loudest moment
ENOUGH = 30  # seconds of a song that have to be heard to know it
WELL = 90  # seconds after which it is known well
SURE = 60  # seconds after which a new song has got all that it needs
PART = 0.1  # seconds that are measured at a time
LATE = 3  # of them can still be on their way when the song or its volume has changed


class Loudness:
    """Measured like radio stations do it (EBU R 128): silence doesn't count, and quiet passages count less."""

    def __init__(self):
        self._last = collections.deque(maxlen=4)  # it is about blocks of 0.4 seconds
        self._blocks = collections.Counter()  # how many there were of each loudness, in tenths of a LUFS
        self.peak = 0

    def add(self, energy, peak):
        """A tenth of a second."""
        self._last.append(energy)
        self.peak = max(self.peak, peak)
        lufs = self._lufs(sum(self._last) / 4)
        if len(self._last) == 4 and lufs > -70:
            self._blocks[round(lufs * 10)] += 1

    @staticmethod
    def _lufs(energy):
        return 10 * math.log10(energy) - 0.691 if energy > 0 else -math.inf

    def _mean(self, above=-math.inf):
        blocks = [(10 ** ((tenths / 10 + 0.691) / 10), count) for tenths, count in self._blocks.items() if tenths / 10 > above]
        return self._lufs(sum(energy * count for energy, count in blocks) / sum(count for _energy, count in blocks))

    @property
    def seconds(self):
        return (self._blocks.total() + 3) * PART if self._blocks else 0

    @property
    def lufs(self):
        return self._mean(above=self._mean() - 10) if self._blocks else None


# The ear hears high notes louder and very low ones hardly at all: two filters, as the standard has them.
WEIGHTS = (((1.53512485958697, -2.69169618940638, 1.19839281085285), (1.0, -1.69065929318241, 0.73248077421585)),
           ((1.0, -2.0, 1.0), (1.0, -1.99004745483398, 0.99007225036621)))
MEASURE = ("audioconvert ! audioresample ! audio/x-raw,format=F64LE,rate=48000,channels=2 ! level name=peak interval=100000000 "
           "! audioiirfilter name=weight0 ! audioiirfilter name=weight1 ! level name=energy interval=100000000 ! fakesink sync=false")


class _Meter:
    """Adds what flows through it to a `Loudness`."""

    def __init__(self, source, add):
        self._add = add
        self._peak = 0
        self.pipeline = Gst.parse_launch(f"{source} ! {MEASURE}")
        for number, (b, a) in enumerate(WEIGHTS):
            weight = self.pipeline.get_by_name(f"weight{number}")
            weight.set_property("b", list(b))
            weight.set_property("a", list(a))

    def read(self, message):
        found = message.get_structure()
        if message.src.get_name() == "peak":
            self._peak = max(10 ** (level / 20) for level in found.get_value("peak"))
        elif message.src.get_name() == "energy":
            self._add(sum(10 ** (level / 10) for level in found.get_value("rms")), self._peak)


def measure(source):
    """How loud a song is, its loudest moment (1 is all there is), and its seconds. None if there is no music in it.
    `source` is one of those in reading.py."""
    Gst.init(None)
    source.begin(lambda _news: None)
    end = time.monotonic() + PATIENCE
    while not source.is_open and source.is_good and time.monotonic() < end:
        time.sleep(0.05)
    music = Loudness()
    # Not `decodebin3`, see native.py.
    meter = _Meter("uridecodebin name=file", music.add)
    file = meter.pipeline.get_by_name("file")
    file.connect("source-setup", lambda _file, element: source.feed(element))
    file.set_property("uri", source.uri)
    bus = meter.pipeline.get_bus()
    meter.pipeline.set_state(Gst.State.PLAYING)
    try:
        while True:
            message = bus.timed_pop_filtered(10 * Gst.SECOND, Gst.MessageType.ELEMENT | Gst.MessageType.ERROR | Gst.MessageType.EOS)
            if not message or message.type == Gst.MessageType.ERROR:
                return None
            if message.type == Gst.MessageType.EOS:
                return (music.lufs, music.peak, music.seconds) if music.seconds else None
            if message.get_structure().get_name() == "level":
                meter.read(message)
    finally:
        meter.pipeline.set_state(Gst.State.NULL)
        source.close()


def _volume():
    """What the computer has as the volume of the player that is heard. 0 if that isn't clear."""
    found = []
    for info in nodes():
        about = info.get("props") or {}
        if (about.get("target.object"), about.get("media.class"), info.get("state")) == (OUTPUT, "Stream/Output/Audio", "running"):
            volume = {name: value for part in (info.get("params") or {}).get("Props") or () for name, value in part.items()}
            found.append(0 if volume.get("mute") else volume.get("volume", 1) * max(volume.get("channelVolumes") or [0]))
    return found[0] if len(found) == 1 else 0


class Ear:
    """Hears what the players send to the detour of sound.py, before anything is changed there.

    `heard(energy, peak)` is told every tenth of a second, `sure(volume)` every few seconds.
    """

    LOOK = 2000  # milliseconds
    # Not a recording for the rest of the computer, which would show a microphone; and never of anything but Musify.
    HOW = (f"--record --raw --target {OUTPUT} --rate 48000 --channels 2 --format f32 --latency 100ms -P").split()
    ABOUT = ('{ stream.capture.sink = true media.class = "Stream/Input/Audio/Internal" node.passive = true node.dont-fallback = true '
             'node.linger = true node.name = "musify-ear" application.name = "Musify" }')

    def __init__(self, heard, sure, later):
        self._heard, self._sure, self._later = heard, sure, later
        self._helper = self._meter = None
        self._timer = 0

    def listen(self, on):
        if on and not self._helper:
            self._start()
        elif not on:
            self.close()

    def _start(self):
        try:  # `setpriv` lets it end with Musify, whatever happens
            self._helper = subprocess.Popen(["setpriv", "--pdeathsig", "TERM", "pw-cat", *self.HOW, self.ABOUT, "-"],
                                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            return
        self._meter = _Meter(f"fdsrc fd={self._helper.stdout.fileno()} blocksize=38400 ! rawaudioparse use-sink-caps=false format=pcm pcm-format=f32le "
                             "sample-rate=48000 num-channels=2", self._heard)
        bus = self._meter.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message::element", lambda _bus, message: self._meter and self._meter.read(message))
        self._meter.pipeline.set_state(Gst.State.PLAYING)
        self._timer = GLib.timeout_add(self.LOOK, self._look)
        self._look()

    def _look(self):
        self._later(_volume, lambda volume: self._helper and self._sure(volume))
        return GLib.SOURCE_CONTINUE

    def close(self):
        if not self._helper:
            return
        GLib.source_remove(self._timer)
        helper, self._helper, meter, self._meter = self._helper, None, self._meter, None
        helper.terminate()  # first, or the pipeline would wait for its next words
        meter.pipeline.set_state(Gst.State.NULL)
        meter.pipeline.get_bus().remove_signal_watch()
        helper.stdout.close()
        helper.wait()


class Levelling:
    """Decides how much louder or quieter each song is played.

    `turn(factor)` does it. `known(id)` and `keep(id, lufs, peak, seconds)` remember songs. `measure(id)` measures a
    file, and `later(work, done)` lets it do that beside everything else. `listen(on)` switches the ear on and off,
    which tells `heard` and `sure`.
    """

    def __init__(self, turn, known, keep, measure, later, listen):
        self._turn, self._known, self._keep, self._measure, self._later, self._listen = turn, known, keep, measure, later, listen
        self._on, self._target = False, TARGET
        self._state = None  # the last one that was shown
        self._track = self._album = None
        self._gain = self._aim = 0.0  # dB
        self._step = 0.0
        self._timer = 0
        self._tried = set()  # files that are measured, or can't be
        self._forget()

    def _forget(self):
        self._music = Loudness()
        self._fresh, self._late = [], LATE  # what was heard since the last time that the volume was looked at
        self._own = self._ratio = None

    # ---- what the window tells

    def use(self, on, level="normal"):
        """`level`: how loud every song should be, as in sound.py."""
        before, self._target = self._target, LEVELS[level]
        if on == self._on:
            if on and self._state and before != self._target:
                self._aim += self._target - before
                self._decide()
            return
        self._on = on
        state, self._state = self._state, None
        if on and state:
            self.show(state)
        elif not on:
            self._finish()
            self._track = self._album = None
            self._state = state
            self._go(0)

    def close(self):
        self._finish()

    def show(self, state):
        """What plays now; `loudness` is the volume of the player as it is applied to the music."""
        before, self._state = self._state, state
        if not self._on:
            return
        track = state["track"]
        if (track and track["id"]) != self._track:
            self._finish()
            self._forget()
            album = track and track.get("album") and track["album"].get("id")
            self._kept = bool(album) and album == self._album  # on a record, the quiet song is meant to be quiet
            self._track, self._album = track and track["id"], album
        elif before and before["loudness"] != state["loudness"]:
            self._fresh, self._late = [], LATE
        self._listen(self._worth_listening())
        self._measure_files()
        self._decide(state["overlap"] if before and before["track"] else 0)

    def heard(self, energy, peak):
        """A tenth of a second of the music, as it comes out of the player."""
        if self._late:
            self._late -= 1
        elif self._on and self._worth_listening():
            volume = self._state["loudness"]
            self._fresh.append((energy / volume ** 2, peak / volume))

    def sure(self, volume):
        """What the computer has as the volume of the player at the moment. Usually it differs from Musify's by what
        YouTube takes off loud songs. When it moves in the middle of a song, somebody did that in GNOME's settings."""
        if not self._on or not self._worth_listening() or volume <= 0:
            self._fresh = []
            return
        ratio, before = volume / self._state["loudness"], self._ratio
        self._own = self._own or ratio
        self._ratio = ratio
        fresh, self._fresh = self._fresh, []
        if before is None or abs(ratio / before - 1) < 0.02:
            change = ratio / self._own
            for energy, peak in fresh:
                self._music.add(energy / change ** 2, peak / change)
        if self._found is None:
            self._decide()

    # ---- what is made of it

    @property
    def _found(self):
        return self._known(self._track) if self._track else None

    def _worth_listening(self):
        state = self._state
        return bool(self._track and state["status"] == "playing" and state["loudness"] and not state["advert"] and not state["fading"]
                    and state["track"].get("source") != "local" and (self._found or (0, 0, 0))[2] < WELL)

    def _finish(self):
        """The song is over."""
        self._listen(False)
        music, known = self._music, self._found
        if music.seconds >= ENOUGH and (not known or music.seconds > known[2]):
            self._keep(self._track, music.lufs, music.peak, music.seconds)

    def _measure_files(self):
        state = self._state
        for track_id in (self._track if state["track"] and state["track"].get("source") == "local" else None, state["following"]):
            if track_id and track_id not in self._tried and not self._known(track_id):
                self._tried.add(track_id)
                self._later(lambda: self._measure(track_id), lambda found: self._measured(track_id, found))
                return  # one after the other

    def _measured(self, track_id, found):
        if found:
            self._keep(track_id, *found)
        if self._on and self._state:
            self._measure_files()
            if found and track_id == self._track:
                self._decide(4)

    def _decide(self, seconds=0):
        """Brings the music to where it should be, within that time."""
        state, found = self._state, self._found
        if not self._track or state["advert"]:
            self._go(0, seconds)
        elif found:
            lufs, peak, _seconds = found
            wish = self._aim if self._kept else self._target - lufs
            self._go(self._possible(wish, peak), seconds)
        elif self._music.seconds:  # a new one: slowly, so that nobody hears it
            wish = self._possible(self._target - self._music.lufs, self._music.peak)
            self._go(wish * min(1, self._music.seconds / SURE), step=0.05)
        elif not self._kept:
            self._go(0, seconds)

    def _possible(self, gain, peak):
        room = -20 * math.log10(max(peak * self._state["loudness"], 1e-6)) - SPARE
        return max(LEAST, min(MOST, gain, max(0, room)))

    def _go(self, gain, seconds=0, step=None):
        self._aim = gain
        self._step = step or (abs(gain - self._gain) * PART / seconds if seconds else math.inf)
        if self._step == math.inf:
            self.tick()
        elif gain != self._gain and not self._timer:
            self._timer = GLib.timeout_add(int(PART * 1000), self._tick)

    def _tick(self):
        if not self.tick():
            self._timer = 0
        return bool(self._timer)

    def tick(self):
        """Goes a step. Tells whether there are more to go."""
        way = self._aim - self._gain
        if way:
            self._gain = self._aim if abs(way) <= self._step * 1.001 else self._gain + math.copysign(self._step, way)
            self._turn(10 ** (self._gain / 20))
        return self._gain != self._aim
