"""The arithmetic behind the sound settings, and how the tool that carries them out is used.
How it really sounds is measured in tests/gui/test_sound.py."""

import math
import random
import re

import gi
import pytest

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

from musify.sound import BANDS, NEUTRAL, PRESETS, Sound, controls, gains_for, needed, outputs, presets, response, tidy  # noqa: E402

EVERYWHERE = [20 * 1.07 ** i for i in range(102)]  # 20 Hz to 19 kHz


def curve(*wanted):
    return [*wanted, *[0] * (10 - len(wanted))]


# ---- arithmetic

@pytest.mark.parametrize("wanted", [curve(), curve(6), [6] * 10, [-12] * 10, curve(0, 0, 0, 0, 0, 12), curve(5, 4, 2, 0, -2, -1, 0, 2, 4, 5),
                                    curve(8, -8, 8, -8, 8), *PRESETS.values()])
def test_the_sound_follows_the_drawn_curve(wanted):
    gains = gains_for(wanted)
    for band, level in zip(BANDS, wanted, strict=True):
        assert response(gains, band) == pytest.approx(level, abs=0.5)


def test_a_level_curve_is_level():
    gains = gains_for([6] * 10)
    assert all(abs(response(gains, f) - 6) < 0.8 for f in EVERYWHERE)


def test_no_curve_makes_the_music_too_loud():
    dice = random.Random(4)
    for _ in range(40):
        knobs = controls(tidy({"preset": "own", "own": [dice.uniform(-12, 12) for _ in BANDS]}))
        gains = [knobs[f"eqL{i}:Gain"] for i in range(10)]
        loudest = max(response(gains, f) for f in EVERYWHERE)
        assert loudest + 20 * math.log10(knobs["outL:Mult"]) < 0.05


def test_without_wishes_nothing_is_needed():
    assert not needed(NEUTRAL)
    assert not needed(tidy({"preset": "own"})), "a level curve changes nothing"
    assert not needed(tidy({"fade": 5})), "the players do that"
    assert not needed(tidy({"level": "loud"})), "songs are only brought to a level if that is wanted"
    for wish in ({"preset": "bass"}, {"stereo": 140}, {"voice": 0}, {"balance": -5}, {"levelling": True}, {"output": "alsa_output.usb"}):
        assert needed(tidy(wish)), wish


def test_an_untouched_chain_changes_nothing():
    knobs = controls(NEUTRAL)
    assert all(knobs[f"eq{side}{i}:Gain"] == 0 for side in "LR" for i in range(10))
    assert (knobs["outL:Mult"], knobs["mixL:Gain 1"], knobs["mixL:Gain 2"], knobs["mixL:Gain 3"]) == (1, 1, 0, 0)


def test_mono_and_wide():
    mono, wide = controls(tidy({"stereo": 0})), controls(tidy({"stereo": 200}))
    assert mono["mixL:Gain 1"] == mono["mixL:Gain 2"] == 0.5
    assert wide["mixL:Gain 1"] == 1.5 and wide["mixL:Gain 2"] == -0.5
    assert mono["outL:Mult"] == 1 and wide["outL:Mult"] < 1


def test_the_voice_goes_and_the_bass_stays():
    knobs = controls(tidy({"voice": 0}))
    assert knobs["mixL:Gain 1"] == 0.5 and knobs["mixL:Gain 2"] == -0.5, "what both sides share is gone"
    assert knobs["mixL:Gain 3"] == knobs["mixL:Gain 4"] == 1, "but for the lowest and the highest notes"


def test_more_on_one_side():
    left, right = controls(tidy({"balance": -100})), controls(tidy({"balance": 40}))
    assert (left["outL:Mult"], left["outR:Mult"]) == (1, 0)
    assert (right["outL:Mult"], right["outR:Mult"]) == (0.6, 1), "one side gets quieter, and none of them louder"


def test_each_song_can_be_made_louder_or_quieter():
    assert controls(NEUTRAL, 0.5)["outL:Mult"] == controls(NEUTRAL, 0.5)["outR:Mult"] == 0.5
    assert controls(NEUTRAL, 2)["outL:Mult"] == 2


def test_strange_wishes_are_put_right():
    assert tidy(None) == tidy({}) == tidy("loud") == NEUTRAL
    wish = tidy({"preset": "nonsense", "own": [99, -99, "x"], "stereo": 900, "voice": -5, "balance": -300, "levelling": "yes", "level": "deafening", "output": 3, "fade": 2.5, "extra": 1})
    assert wish == {**NEUTRAL, "stereo": 200, "voice": 0, "balance": -100, "fade": 2}
    assert tidy({"preset": "own", "own": [20, -20, *[1.5] * 8]})["own"] == [12, -12, *[1.5] * 8]
    assert tidy({"own": [float("nan")] * 10, "stereo": float("inf"), "voice": True}) == NEUTRAL
    assert tidy({"output": 'x" } bad { "'})["output"] == "", "it goes into the tool's own language"
    assert tidy({"output": "alsa_output.pci-0000_00_1f.3.analog-stereo"})["output"] == "alsa_output.pci-0000_00_1f.3.analog-stereo"
    assert tidy({"preset": "bass"})["own"] is not NEUTRAL["own"]


def test_every_preset_has_a_name_and_ten_levels():
    assert [(preset["key"], preset["levels"]) for preset in presets()] == [*PRESETS.items()]
    for preset in presets():
        assert preset["name"] and len(preset["levels"]) == 10 and all(-12 <= level <= 12 for level in preset["levels"])


# ---- the tool

class Desk:
    """A stand-in for pw-cli that writes down what it is told, and answers like it.

    Like the real one, it doesn't always say by itself when the output is there. And what it says comes together
    with everything else that goes on in the sound system.
    """

    def __init__(self, folder):
        self.log = folder / "said"
        self.dies = folder / "dies"
        self.mumbles = folder / "mumbles"
        self.tool = folder / "tool"
        self.tool.write_text(f"""#!/usr/bin/python3 -I
import pathlib, sys, time
log = open({str(self.log)!r}, "a", buffering=1)
print("START", file=log)
if pathlib.Path({str(self.dies)!r}).exists():
    sys.exit()
there = float("inf")
for line in sys.stdin:
    what = line.split()[0]
    if what in ("set-param", "info") and time.monotonic() < there:
        print(f"Error: \\"{{what}}: unknown global 'musify-sound'\\"", flush=True)
    elif what == "info" and pathlib.Path({str(self.mumbles)!r}).exists():
        print("node 50, in other words", flush=True)
    elif what == "info":
        print("\\tid: 50\\n\\tpermissions: rwxm-\\n\\ttype: PipeWire:Interface:Node/3\\n\\n>> " + "remote 0 node 50 changed\\n" * 400, flush=True)
    else:
        print(line.strip(), file=log)
        if what == "load-module":
            there = time.monotonic() + 0.12
print("END", file=log)
""")
        self.tool.chmod(0o755)

    def said(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def wait(self, check):
        """Lets the main loop run until it was told what it should have been told."""
        late = []
        timer = GLib.timeout_add(4000, lambda: late.append(True))
        tick = GLib.timeout_add(10, lambda: True)
        while not late and not check(self.said()):
            GLib.MainContext.default().iteration(True)
        GLib.source_remove(tick)
        if not late:
            GLib.source_remove(timer)
        assert check(self.said()), self.said()


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.fixture
def told():
    return []


@pytest.fixture
def sound(desk, told):
    sound = Sound(lambda: told.append(True), tool=str(desk.tool), again=20)
    yield sound
    sound.close()


def value(line, knob):
    return float(re.search(rf'"{re.escape(knob)}" (\S+)', line)[1])


def test_the_tool_only_runs_while_there_is_something_to_do(desk, sound):
    sound.use(NEUTRAL)
    assert not desk.said() and not sound.running
    sound.use({"preset": "bass"})
    assert sound.running
    desk.wait(lambda said: len(said) == 2)
    assert desk.said()[1].startswith("load-module libpipewire-module-filter-chain {")
    sound.use(NEUTRAL)
    desk.wait(lambda said: said[-1] == "END")
    assert not sound.running


def test_changes_are_made_while_the_music_plays(desk, sound):
    sound.use({"preset": "bass"})
    desk.wait(lambda said: len(said) == 2)
    sound.use({"preset": "bass", "stereo": 0})
    desk.wait(lambda said: len(said) == 3)
    change = desk.said()[2]
    assert change.startswith("set-param musify-sound Props { params = [ ")
    assert value(change, "mixL:Gain 2") == 0.5
    assert "eqL" not in change, "only what is different"
    sound.level(0.5)
    desk.wait(lambda said: len(said) == 4)
    before = controls(tidy({"preset": "bass", "stereo": 0}))["outL:Mult"]
    assert "mix" not in desk.said()[3] and value(desk.said()[3], "outL:Mult") == pytest.approx(before / 2, rel=0.001)


def test_a_change_made_while_it_starts_is_not_lost(desk, sound):
    """Until its output is there, the tool refuses every change."""
    sound.use({"preset": "bass"})
    sound.use({"preset": "bass", "voice": 0})
    desk.wait(lambda said: any(line.startswith("set-param") and value(line, "mixL:Gain 3") == 1 for line in said if "mixL:Gain 3" in line))
    said = desk.said()
    sound.level(0.5)
    desk.wait(lambda _: desk.said() != said)
    assert [line.split()[0] for line in desk.said()] == ["START", "load-module", "set-param", "set-param"]


def test_changes_are_made_even_if_the_tool_answers_in_other_words_one_day(desk, sound):
    desk.mumbles.touch()
    sound.LOOKS = 4
    sound.use({"preset": "bass"})
    sound.level(0.5)
    desk.wait(lambda said: said and said[-1].startswith("set-param") and "outL:Mult" in said[-1])


def test_another_output_needs_a_new_start(desk, sound):
    sound.use({"output": "usb_headphones"})
    desk.wait(lambda said: len(said) == 2)
    assert 'target.object = "usb_headphones"' in desk.said()[1]
    sound.use({"output": "hdmi"})
    desk.wait(lambda said: sum(line.startswith("load-module") for line in said) == 2 and said.count("END") == 1)  # the old one may take longer to end than the new one to start
    assert 'target.object = "hdmi"' in [line for line in desk.said() if line.startswith("load-module")][1]


def test_it_comes_back_when_the_sound_system_was_restarted(desk, sound, told):
    sound.use({"preset": "bass"})
    desk.wait(lambda said: len(said) == 2)
    sound._helper.kill()
    desk.wait(lambda said: said.count("START") == 2 and said[-1].startswith("load-module"))
    assert sound.running and not told


def test_it_gives_up_when_there_is_no_sound_system(desk, sound, told):
    desk.dies.touch()
    sound.use({"preset": "bass"})
    desk.wait(lambda said: bool(told))
    assert told == [True] and not sound.running
    assert 2 <= desk.said().count("START") <= 6
    desk.dies.unlink()
    sound.use({"preset": "bass", "stereo": 0})
    desk.wait(lambda said: said[-1].startswith("load-module"))
    assert sound.running, "the next wish is a new try"


def test_outputs_without_a_sound_system(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert outputs() == []


def test_a_computer_without_the_tool():
    told = []
    sound = Sound(lambda: told.append(True), tool="no-such-tool")
    sound.use({"preset": "bass"})
    assert told == [True] and not sound.running
    sound.use({"preset": "bass"})
    sound.level(0.5)
    assert told == [True], "said once, not with every movement of a slider"
    sound.close()
