# SPDX-License-Identifier: MIT
"""The sound settings: equaliser, stereo width, a quieter singing voice, even loudness, another output.

They work like the equaliser of a whole computer, only for Musify: its music takes a detour through an output of its
own, `musify-sound`, that PipeWire's filter chain makes. Both players ask for that output by name, and WirePlumber takes
them there as soon as it exists, and back as soon as it is gone. So nothing is touched in the players themselves, and
without a wish there is no detour at all.

The chain lives in PipeWire's own command line tool, `pw-cli`, which ends when Musify does.
"""

import contextlib
import json
import math
import re
import socket
import subprocess

from gi.repository import GLib

from .words import tr

OUTPUT = "musify-sound"
NOWHERE = "auto_null"  # what a computer without any output has

BANDS = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
LIMIT = 12  # dB up or down that can be asked for in a band
PRESETS = {  # the levels of the bands
    "flat": (0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    "bass": (6, 5.5, 4, 2, 0, 0, 0, 0, 0, 0),
    "lessbass": (-7, -6, -4, -2, 0, 0, 0, 0, 0, 0),
    "treble": (0, 0, 0, 0, 0, 1, 2, 3.5, 5, 6),
    "lesstreble": (0, 0, 0, 0, 0, -1, -2, -3.5, -5, -6),
    "voices": (-4, -3, -1, 0, 2, 3, 3, 2, 0, -1),
    "laptop": (-12, -8, 1, 3, 1, 0, 1, 2.5, 3, 2),
    "headphones": (3, 3, 1.5, 0, -1, 0, 1, -1, 1.5, 3),
    "acoustic": (3, 3, 2, 1, 1, 1, 2, 2.5, 2, 1),
    "classical": (3, 2.5, 2, 1, 0, 0, 0, 1.5, 2.5, 3),
    "electronic": (5, 4.5, 2, 0, -1.5, 0, 0.5, 1.5, 3.5, 4.5),
    "hiphop": (5, 4.5, 2, 2.5, -0.5, -0.5, 1, 0, 1.5, 2.5),
    "jazz": (3, 2, 1, 1.5, -1, -1, 0, 1, 2, 3),
    "pop": (-1, 0, 1, 2.5, 3, 2.5, 1, 0, 0, -0.5),
    "rock": (4.5, 3.5, 2, 0.5, -1, -0.5, 1, 2.5, 3.5, 4),
}
# LUFS that every song can be brought to. YouTube turns loud ones down to the middle one, but doesn't turn quiet ones up.
LEVELS = {"quiet": -19, "normal": -14, "loud": -11}
NEUTRAL = {
    "preset": "flat",  # one of the above, or "own"
    "own": [0] * len(BANDS),
    "stereo": 100,  # percent: 0 is mono, 200 is very wide
    "voice": 100,  # percent of what is in the middle, where most singers are
    "balance": 0,  # percent that the other side gets quieter: below 0 there is more on the left, above on the right
    "levelling": False,  # every song equally loud
    "level": "normal",  # and how loud: one of the above
    "output": "",  # the name PipeWire has for it, or the one the computer uses
    "fade": 0,  # seconds between two songs; the players do that
}


def tidy(wish):
    """The same wish without anything that makes no sense."""
    wish = wish if isinstance(wish, dict) else {}

    def number(key, low, high, of=int):
        value = wish.get(key)
        good = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
        return of(max(low, min(high, value))) if good else NEUTRAL[key]
    own, output = wish.get("own"), wish.get("output")
    levels = isinstance(own, (list, tuple)) and len(own) == len(BANDS) and all(
        isinstance(level, (int, float)) and math.isfinite(level) for level in own)
    return {
        "preset": wish.get("preset") if wish.get("preset") in (*PRESETS, "own") else NEUTRAL["preset"],
        "own": [max(-LIMIT, min(LIMIT, level)) for level in own] if levels else list(NEUTRAL["own"]),
        "stereo": number("stereo", 0, 200), "voice": number("voice", 0, 100), "balance": number("balance", -100, 100), "fade": number("fade", 0, 12),
        "levelling": wish.get("levelling") is True, "level": wish.get("level") if wish.get("level") in (*LEVELS,) else NEUTRAL["level"],
        "output": output if isinstance(output, str) and re.fullmatch(r"[\w.:@+-]{1,300}", output) else "",
    }


def presets():
    """What the listener can choose from: {"key", "name", "levels"}."""
    names = {
        "flat": tr("Flat"), "bass": tr("More bass"), "lessbass": tr("Less bass"), "treble": tr("More treble"), "lesstreble": tr("Less treble"),
        "voices": tr("Clear voices"), "laptop": tr("Laptop speakers"), "headphones": tr("Headphones"), "acoustic": tr("Acoustic"),
        "classical": tr("Classical"), "electronic": tr("Electronic"), "hiphop": tr("Hip-hop"), "jazz": tr("Jazz"), "pop": tr("Pop"), "rock": tr("Rock"),
    }
    return [{"key": key, "name": names[key], "levels": levels} for key, levels in PRESETS.items()]


def curve(wish):
    return wish["own"] if wish["preset"] == "own" else PRESETS[wish["preset"]]


def needed(wish):
    return any(curve(wish)) or wish["levelling"] or bool(wish["output"]) or (wish["stereo"], wish["voice"], wish["balance"]) != (100, 100, 0)


# ---- what the filters do

RATE = 48000
WIDTH = 1.0  # the Q: wide enough that ten equal levels give a level sound without waves
SLOPE = 1 / math.sqrt(2)
FILTERS = [("bq_lowshelf", 44, SLOPE), *(("bq_peaking", band, WIDTH) for band in BANDS[1:-1]), ("bq_highshelf", 11300, SLOPE)]
MOST = 20  # dB; the filters allow no more


def _shape(kind, frequency, quality, gain):
    """The coefficients of one filter, by Robert Bristow-Johnson's formulas like in PipeWire."""
    turn = 2 * math.pi * frequency / RATE
    a, cos, alpha = 10 ** (gain / 40), math.cos(turn), math.sin(turn) / 2 / quality
    if kind == "bq_peaking":
        return 1 + alpha * a, -2 * cos, 1 - alpha * a, 1 + alpha / a, -2 * cos, 1 - alpha / a
    way, root = 1 if kind == "bq_lowshelf" else -1, 2 * math.sqrt(a) * alpha
    return (a * (a + 1 - way * (a - 1) * cos + root), way * 2 * a * (a - 1 - way * (a + 1) * cos), a * (a + 1 - way * (a - 1) * cos - root),
            a + 1 + way * (a - 1) * cos + root, -way * 2 * (a - 1 + way * (a + 1) * cos), a + 1 + way * (a - 1) * cos - root)


def _responses(gains, frequencies):
    """How many dB louder each of the frequencies gets."""
    shapes = [_shape(*one, gain) for one, gain in zip(FILTERS, gains, strict=True) if gain]
    found = []
    for frequency in frequencies:
        once = math.cos(2 * math.pi * frequency / RATE)
        twice, power = 2 * once * once - 1, 1
        for b0, b1, b2, a0, a1, a2 in shapes:
            power *= ((b0 * b0 + b1 * b1 + b2 * b2 + 2 * (b0 * b1 + b1 * b2) * once + 2 * b0 * b2 * twice)
                      / (a0 * a0 + a1 * a1 + a2 * a2 + 2 * (a0 * a1 + a1 * a2) * once + 2 * a0 * a2 * twice))
        found.append(10 * math.log10(power))
    return found


def response(gains, frequency):
    return _responses(gains, [frequency])[0]


def gains_for(wanted):
    """What each filter has to do so that all together give the wanted curve: neighbours help each other."""
    gains = list(wanted)
    if not any(gains):
        return gains
    for _ in range(25):
        missing = [want - have for want, have in zip(wanted, _responses(gains, BANDS), strict=True)]
        if max(map(abs, missing)) < 0.02:
            break
        gains = [max(-MOST * 2, min(MOST, gain + more * 0.8)) for gain, more in zip(gains, missing, strict=True)]
    return gains


EVERYWHERE = [15 * 2 ** (i / 24) for i in range(252)]  # 15 Hz to 21 kHz, 24 to the octave


def controls(wish, gain=1.0):
    """The position of every knob of the chain."""
    gains = gains_for(curve(wish))
    loudest = max(0, *_responses(gains, EVERYWHERE)) if any(gains) else 0
    side, less = wish["stereo"] / 100, 1 - wish["voice"] / 100
    # Room for what gets louder, so that nothing is cut off. Wide music rarely needs all it could need.
    out = gain * 10 ** (-loudest / 20) / (1 + max(0, side - 1) / 4)
    knobs = {}
    for one, there in (("L", -1), ("R", 1)):
        knobs |= {f"eq{one}{i}:Gain": gain for i, gain in enumerate(gains)}
        # A singer is mostly in the middle: the same on both sides. Taking that away also takes the bass
        # and the sparkle of the cymbals, so those are given back.
        knobs |= {f"mix{one}:Gain 1": (1 - less + side) / 2, f"mix{one}:Gain 2": (1 - less - side) / 2,
                  f"mix{one}:Gain 3": less, f"mix{one}:Gain 4": less, f"out{one}:Mult": out * min(1, 1 + there * wish["balance"] / 100)}
    return knobs


# ---- the chain, in PipeWire's words

def _chain(knobs, output):
    def node(name, label, **more):
        settings = {**more, **{knob.split(":")[1]: value for knob, value in knobs.items() if knob.startswith(name + ":")}}
        return f'{{ type = builtin name = {name} label = {label} control = {{ {" ".join(f"{_quote(key)} = {_number(value)}" for key, value in settings.items())} }} }}'

    nodes, links = [], []
    for one in "LR":
        for i, (kind, frequency, quality) in enumerate(FILTERS):
            nodes.append(node(f"eq{one}{i}", kind, Freq=frequency, Q=quality))
            if i:
                links.append((f"eq{one}{i - 1}:Out", f"eq{one}{i}:In"))
        nodes += [node("mix" + one, "mixer"), node("out" + one, "linear")]
        other = "R" if one == "L" else "L"
        last = len(FILTERS) - 1
        links += [(f"eq{one}{last}:Out", f"mix{one}:In 1"), (f"eq{other}{last}:Out", f"mix{one}:In 2"), ("low:Out", f"mix{one}:In 3"),
                  ("high:Out", f"mix{one}:In 4"), (f"mix{one}:Out", f"out{one}:In"), (f"eq{one}{last}:Out", f"middle:In {1 if one == 'L' else 2}")]
    nodes += [node("middle", "mixer", **{"Gain 1": 0.5, "Gain 2": 0.5}), node("low", "bq_lowpass", Freq=180, Q=SLOPE), node("high", "bq_highpass", Freq=8000, Q=SLOPE)]
    links += [("middle:Out", "low:In"), ("middle:Out", "high:In")]
    wires = " ".join(f'{{ output = "{start}" input = "{end}" }}' for start, end in links)
    target = f'target.object = "{output}"' if output else ""
    # The computer never picks this output by itself: every other one goes before it.
    return (f'node.description = "Musify sound effects" media.name = "Musify" audio.channels = 2 audio.position = [ FL FR ] '
            f'filter.graph = {{ nodes = [ {" ".join(nodes)} ] links = [ {wires} ] inputs = [ "eqL0:In" "eqR0:In" ] outputs = [ "outL:Out" "outR:Out" ] }} '
            f'capture.props = {{ node.name = "{OUTPUT}" media.class = "Audio/Sink" node.virtual = true priority.session = 1 }} '
            f'playback.props = {{ node.name = "{OUTPUT}.out" media.class = "Stream/Output/Audio/Internal" node.passive = true '
            f'application.name = "Musify" media.role = "Music" state.restore-props = false state.restore-target = false {target} }}')


def _quote(text):
    return f'"{text}"'


def _number(value):
    return f"{value:.6g}"


def nodes():
    """What PipeWire knows about everything that makes sound, changes it or plays it. Nothing if there is no PipeWire."""
    try:
        there = json.loads(subprocess.run(["pw-dump"], capture_output=True, timeout=5).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    return [thing.get("info") or {} for thing in there]


def outputs():
    """What music can play on: loudspeakers, headphones, screens."""
    found = []
    for about in (node.get("props") or {} for node in nodes()):
        name = about.get("node.name")
        if about.get("media.class") == "Audio/Sink" and name not in (OUTPUT, NOWHERE):
            found.append({"id": name, "name": about.get("node.description") or about.get("node.nick") or name})
    return sorted(found, key=lambda output: output["name"].casefold())


class Sound:
    """Keeps the chain as it is wished for. `failed` is called when that is impossible on this computer."""

    TRIES = 4
    LOOK, LOOKS = 50, 60  # milliseconds between two looks, and how many there are at most

    def __init__(self, failed, tool="pw-cli", again=1500):
        self._failed = failed
        self._tool = tool
        self._again = again  # milliseconds until the next try
        self._wish = NEUTRAL
        self._gain = 1.0
        self._helper = self._line = None  # the running tool, and our end of the line to it
        self._watch = self._timer = 0
        self._tries = 0
        self._hopeless = None  # the wish with which it was impossible
        self._ready = False
        self._knobs = {}  # as the tool has them

    @property
    def running(self):
        return self._helper is not None

    def use(self, wish):
        wish = tidy(wish)
        moved = wish["output"] != self._wish["output"]
        self._wish = wish
        if not needed(wish):
            self._end()
            self._hopeless = None
        elif self._hopeless != wish:
            self._hopeless, self._tries = None, 0
            if moved:
                self._end()
            self._go_on()

    def level(self, gain):
        """How much louder than it is the current song has to be."""
        self._gain = gain
        if self._ready:
            self._change()

    def close(self):
        self._wish = NEUTRAL
        self._end()

    def _go_on(self):
        if self._ready:
            self._change()
        elif not self.running and not self._timer:
            self._start()

    def _start(self):
        self._timer = 0
        self._tries += 1
        line, theirs = socket.socketpair()  # ends with Musify, whatever happens to it
        try:
            with theirs:
                self._helper = subprocess.Popen([self._tool], stdin=theirs, stdout=theirs, stderr=theirs)
        except OSError:
            line.close()
            self._give_up()
            return GLib.SOURCE_REMOVE
        line.settimeout(1)
        self._line, self._said = line, ""
        self._watch = GLib.io_add_watch(line, GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, self._heard)
        self._knobs = controls(self._wish, self._gain)
        self._tell(f'load-module libpipewire-module-filter-chain {{ {_chain(self._knobs, self._wish["output"])} }}')
        self._looks = 0
        self._timer = GLib.timeout_add(self.LOOK, self._look)
        return GLib.SOURCE_REMOVE

    def _look(self):
        """Is the output there? Before that, the tool refuses every change, and it doesn't always tell by itself."""
        self._looks += 1
        if self._looks > self.LOOKS:  # it answers in other words than today, but by now it must be there
            self._begin()
            return GLib.SOURCE_REMOVE
        self._tell(f"info {OUTPUT}")
        return GLib.SOURCE_CONTINUE

    def _begin(self):
        self._ready = True
        self._change()
        self._timer = GLib.timeout_add_seconds(10, self._lasts)

    def _change(self):
        knobs = controls(self._wish, self._gain)
        new = {knob: value for knob, value in knobs.items() if _number(value) != _number(self._knobs[knob])}
        self._knobs = knobs
        if new:
            self._tell(f'set-param {OUTPUT} Props {{ params = [ {" ".join(f"{_quote(knob)} {_number(value)}" for knob, value in new.items())} ] }}')

    def _tell(self, text):
        with contextlib.suppress(OSError):  # it is gone; `_heard` will notice
            self._line.sendall(text.encode() + b"\n")

    def _heard(self, line, _condition):
        try:
            said = line.recv(65536)
        except TimeoutError:
            return GLib.SOURCE_CONTINUE
        except OSError:
            said = b""
        if not said:  # PipeWire was restarted, or was never there
            self._watch = 0
            self._end()
            if self._tries < self.TRIES:
                self._timer = GLib.timeout_add(self._again, self._start)
            else:
                self._give_up()
            return GLib.SOURCE_REMOVE
        if not self._ready:
            self._said += said.decode(errors="replace")  # it also tells whatever else goes on in the sound system
            if "type: PipeWire:Interface:Node" in self._said:
                GLib.source_remove(self._timer)
                self._begin()
            self._said = self._said[-200:]  # the answer may come in two halves
        return GLib.SOURCE_CONTINUE

    def _lasts(self):
        self._timer = self._tries = 0
        return GLib.SOURCE_REMOVE

    def _give_up(self):
        self._hopeless = self._wish
        self._failed()

    def _end(self):
        for source in (self._watch, self._timer):
            if source:
                GLib.source_remove(source)
        self._watch = self._timer = 0
        self._ready = False
        if self._line:
            self._line.close()
        if self._helper:
            try:
                self._helper.wait(1)
            except subprocess.TimeoutExpired:
                self._helper.kill()
                self._helper.wait()
        self._line = self._helper = None
