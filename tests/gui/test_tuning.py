"""The tab "Sound": the equaliser, and what else changes how music plays."""

import json

import pytest

from musify.api import exposed
from musify.sound import NEUTRAL, PRESETS, presets
from tests.gui.test_lists import open_mine, row

FLAT, BASS = ([*PRESETS[key]] for key in ("flat", "bass"))
OUTPUTS = [{"id": "alsa_output.usb", "name": "USB Headphones"}, {"id": "bluez_output.1", "name": "Kitchen"}]


@pytest.fixture
def tuning(app, songs):
    """A song plays and the tab is open. `app.used` is what the amplifier was told."""
    app.used = []
    app.window.amplifier.use = app.used.append
    app.api._methods["outputs"] = exposed("outputs")(lambda: OUTPUTS)
    open_mine(app, songs)
    app.wait(f"!!{row('Song 3')}")
    app.js(f"T.twice({row('Song 3')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 3' && FakeYouTube.player.getPlayerState() === 1")
    app.press("Sound", "#now")
    app.wait("!!T.one('#now .sound')")
    return app


def now(app):
    return app.api.settings()["sound"]


def saved(app, **wanted):
    app.until(lambda: {key: now(app)[key] for key in wanted} == wanted, what=f"{wanted} instead of {now(app)}")
    app.until(lambda: app.used and app.used[-1] == now(app), what="the amplifier")


def pull(app, band, *levels, where="#now"):
    """Takes a point of the curve and brings it to one level after the other."""
    app.js(f"""(() => {{
        const plot = T.one('{where} .plot'), box = plot.getBoundingClientRect(), clientX = box.x + box.width * {(band + 0.5) / 10};
        const at = (level) => ({{ clientX, clientY: box.y + box.height * (0.5 - level / 26) }});
        T.pointer(plot, 'pointerdown', at(0));
        for (const level of {list(levels)}) T.pointer(plot, 'pointermove', at(level));
        T.pointer(plot, 'pointerup', at({levels[-1]}));
    }})()""")


def choose(app, row, name, where="#now"):
    app.press(row, where)
    app.wait("!!T.one('[role=menu]')")
    app.press(name, "[role=menu]")


def value(app, name, where="#now"):
    """What stands next to a name."""
    return app.js(f"T.all('{where} .sound .tune').find((e) => e.firstChild.innerText === {json.dumps(name)}).lastElementChild.innerText")


def drawn(app, where="#now"):
    """The levels as the points show them."""
    return app.js(f"T.all('{where} .band').map((e) => Number(e.getAttribute('aria-valuenow')))")


def test_a_ready_made_curve(tuning):
    assert drawn(tuning) == FLAT
    choose(tuning, "Equalizer: Flat", "More bass")
    saved(tuning, preset="bass")
    tuning.wait("!!T.named('Equalizer: More bass', '#now')")
    assert drawn(tuning) == BASS
    spots = "T.all('#now .band').map((e) => { const a = e.getBoundingClientRect(), b = T.one('#now .plot').getBoundingClientRect(); return (a.y + a.height / 2 - b.y) / b.height; })"
    tuning.wait(f"Math.abs(({spots})[0] - (0.5 - 6 / 26)) < 0.02")  # it goes there softly
    assert tuning.js(spots)[9] == pytest.approx(0.5, abs=0.01)


def test_nothing_moves_when_the_way_back_appears(tuning):
    top = "T.one('#now .sound').getBoundingClientRect().top"
    before = tuning.js(top)
    pull(tuning, 5, 7)
    tuning.wait("!!T.named('Back to the original sound', '#now')")
    assert tuning.js(top) == before


def test_the_menu_shows_which_curve_it_is(tuning):
    choose(tuning, "Equalizer: Flat", "Rock")
    tuning.press("Equalizer: Rock", "#now")
    tuning.wait("!!T.one('[role=menu]')")
    names = tuning.texts("[role=menu] [role=menuitemradio]")
    assert names == [preset["name"] for preset in presets()], "and none of one's own, because there is none"
    assert tuning.texts("[role=menu] [aria-checked=true]") == ["Rock"]
    assert tuning.js("T.all('[role=menu] hr').map((e) => e.previousElementSibling.innerText)") == ["Flat", "Clear voices", "Headphones"], "in groups"


def test_pulling_a_point(tuning):
    pull(tuning, 5, 2, 7)
    saved(tuning, preset="own", own=[0, 0, 0, 0, 0, 7, 0, 0, 0, 0])
    tuning.wait("!!T.named('Equalizer: Your own', '#now')")
    choose(tuning, "Equalizer: Your own", "Flat")
    saved(tuning, preset="flat")
    choose(tuning, "Equalizer: Flat", "Your own")
    saved(tuning, preset="own", own=[0, 0, 0, 0, 0, 7, 0, 0, 0, 0])


def test_the_point_under_the_mouse_says_what_it_is(tuning):
    tuning.js("""(() => { const plot = T.one('#now .plot'), box = plot.getBoundingClientRect();
        T.pointer(plot, 'pointermove', { clientX: box.x + box.width * 0.55, clientY: box.y + 20, buttons: 0 }); })()""")
    assert tuning.texts("#now .scale b") == ["1 kHz 0 dB"]
    assert drawn(tuning) == FLAT, "looking changes nothing"
    pull(tuning, 0, 3)
    assert tuning.texts("#now .scale b") == ["31 Hz +3 dB"]
    inside = tuning.js("(() => { const a = T.one('#now .scale b').getBoundingClientRect(), b = T.one('#now .plot').getBoundingClientRect(); return a.left >= b.left && a.right <= b.right; })()")
    assert inside
    tuning.js("T.pointer(T.one('#now .plot'), 'pointerleave')")
    assert tuning.js("T.one('#now .scale b')") is None


def test_twice_on_a_point_brings_it_back(tuning):
    pull(tuning, 2, 6)
    pull(tuning, 7, -5)
    tuning.js("""(() => { const plot = T.one('#now .plot'), box = plot.getBoundingClientRect();
        plot.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: box.x + box.width * 0.25, clientY: box.y + 30 })); })()""")
    saved(tuning, preset="own", own=[0, 0, 0, 0, 0, 0, 0, -5, 0, 0])


def test_the_equaliser_with_the_keyboard(tuning):
    tuning.js("T.named('31 Hz', '#now').focus()")
    assert tuning.js("T.all('#now .band').filter((e) => e.tabIndex === 0).length") == 1, "one stop for the Tab key"
    for key in ("ArrowUp", "ArrowUp", "ArrowRight", "ArrowDown", "PageDown", "End", "ArrowRight", "Home"):
        tuning.js(f"T.key('{key}')")
        assert tuning.js("document.activeElement.getAttribute('role')") == "slider"
    assert drawn(tuning) == [2, 12, -12, 0, 0, 0, 0, 0, 0, 0]
    assert tuning.js("document.activeElement.getAttribute('aria-valuetext')") == "−12 dB"
    tuning.js("T.key('Delete')")
    saved(tuning, own=[2, 12, 0, 0, 0, 0, 0, 0, 0, 0])
    assert tuning.js("FakeYouTube.player.getPlayerState()") == 1 and tuning.js("FakeYouTube.log.length") <= 1, "the arrows don't move in the song"


def test_while_a_point_is_pulled_only_some_steps_are_saved(tuning):
    steps = [n / 8 for n in range(1, 81)]
    tuning.used.clear()
    tuning.js(f"""(async () => {{
        const plot = T.one('#now .plot'), box = plot.getBoundingClientRect(), clientX = box.x + 5;
        T.pointer(plot, 'pointerdown', {{ clientX, clientY: box.y + box.height / 2 }});
        for (const level of {steps}) {{ T.pointer(plot, 'pointermove', {{ clientX, clientY: box.y + box.height * (0.5 - level / 26) }}); await new Promise((r) => setTimeout(r, 8)); }}
        T.pointer(plot, 'pointerup', {{ clientX, clientY: box.y + box.height * (0.5 - 10 / 26) }});
    }})()""")
    saved(tuning, own=[10, *[0] * 9])
    assert 3 <= len(tuning.used) <= 16


def test_mono_and_wide(tuning):
    assert value(tuning, "Stereo") == "Normal"
    tuning.js("T.type(T.named('Stereo', '#now'), '0')")
    saved(tuning, stereo=0)
    assert value(tuning, "Stereo") == "Mono"
    tuning.js("T.type(T.named('Stereo', '#now'), '105')")
    saved(tuning, stereo=100)
    assert value(tuning, "Stereo") == "Normal", "the middle is easy to find"
    tuning.js("T.type(T.named('Stereo', '#now'), '160')")
    saved(tuning, stereo=160)
    assert value(tuning, "Stereo") == "160%"


def test_without_the_singer(tuning):
    assert value(tuning, "Vocals") == "Normal"
    tuning.js("T.type(T.named('Vocals', '#now'), '0')")
    saved(tuning, voice=0)
    assert value(tuning, "Vocals") == "Off"
    assert tuning.js("T.named('Vocals', '#now').getAttribute('aria-valuetext')") == "Off"


def test_more_on_one_side(tuning):
    assert value(tuning, "Balance") == "Center"
    for position, words in ((-35, "Left 35"), (100, "Right only"), (5, "Center")):
        tuning.js(f"T.type(T.named('Balance', '#now'), '{position}')")
        saved(tuning, balance=position if abs(position) > 8 else 0)
        assert value(tuning, "Balance") == words
    line = "getComputedStyle(T.named('Balance', '#now'))"
    tuning.js("T.type(T.named('Balance', '#now'), '-50')")
    assert tuning.js(f"[{line}.getPropertyValue('--from'), {line}.getPropertyValue('--fill')]") == ["25%", "50%"], "the line goes from the middle to where it is"


def test_every_song_equally_loud(tuning):
    name = "Same loudness for every song"
    choose(tuning, f"{name}: Off", "Normal")
    saved(tuning, levelling=True, level="normal")
    choose(tuning, f"{name}: Normal", "Quiet")
    saved(tuning, levelling=True, level="quiet")
    choose(tuning, f"{name}: Quiet", "Off")
    saved(tuning, levelling=False)
    tuning.wait(f"!!T.named('{name}: Off', '#now')")


def test_speed(tuning):
    choose(tuning, "Speed: Normal", "1.5×")
    tuning.wait("FakeYouTube.player.rate === 1.5 && !!T.named('Speed: 1.5×', '#now')")
    assert now(tuning) == NEUTRAL, "it is for now, and not for good"


def test_songs_that_fade_into_each_other(tuning):
    assert "album" not in tuning.js("T.one('#now .sound').innerText")
    choose(tuning, "Fade between songs: Off", "6 seconds")
    saved(tuning, fade=6)
    tuning.wait("!!T.named('Fade between songs: 6 seconds', '#now')")
    assert "album" in tuning.js("T.one('#now .sound').innerText"), "songs of an album belong together"
    states = []
    tuning.window.on_state = states.append
    tuning.js("(FakeYouTube.length = 100, true)")
    tuning.window.page.tell({"type": "command", "name": "seek", "value": 95})
    tuning.wait("T.one('#bar .title').innerText === 'Song 4'")


def test_another_output(tuning):
    tuning.press("Play on: Same as the computer", "#now")
    tuning.wait("!!T.one('[role=menu]')")
    assert tuning.texts("[role=menu] [role=menuitemradio]") == ["Same as the computer", "USB Headphones", "Kitchen"]
    tuning.press("Kitchen", "[role=menu]")
    saved(tuning, output="bluez_output.1")
    tuning.wait("!!T.named('Play on: Kitchen', '#now')")
    tuning.api._methods["outputs"] = exposed("outputs")(lambda: OUTPUTS[:1])
    tuning.press("Up next", "#now")
    tuning.press("Sound", "#now")
    tuning.wait("!!T.named('Play on: Not connected', '#now')")
    choose(tuning, "Play on: Not connected", "Same as the computer")
    saved(tuning, output="")


def test_back_to_the_original_sound(tuning):
    back = "Back to the original sound"
    assert tuning.js(f"T.named('{back}', '#now')") is None, "it is the original sound"
    choose(tuning, "Fade between songs: Off", "4 seconds")
    tuning.wait("!!T.named('Fade between songs: 4 seconds', '#now')")
    assert tuning.js(f"T.named('{back}', '#now')") is None, "fading changes nothing in a song"
    pull(tuning, 3, 5)
    tuning.js("T.type(T.named('Vocals', '#now'), '40')")
    tuning.js("T.type(T.named('Balance', '#now'), '20')")
    choose(tuning, "Speed: Normal", "0.75×")
    tuning.press(back, "#now")
    saved(tuning, preset="flat", voice=100, balance=0, fade=4)
    tuning.wait(f"FakeYouTube.player.rate === 1 && !T.named('{back}', '#now')")
    tuning.press("Undo", "#toasts")
    saved(tuning, preset="own", own=[0, 0, 0, 5, 0, 0, 0, 0, 0, 0], voice=40, balance=20)
    tuning.wait("FakeYouTube.player.rate === 0.75")


def test_the_large_view_has_it_too(tuning):
    tuning.js("T.key('n', {}, document.body)")
    tuning.wait("!!T.one('#large')")
    tuning.press("Sound", "#large")
    tuning.wait("!!T.one('#large .sound')")
    pull(tuning, 9, -4, where="#large")
    choose(tuning, "Play on: Same as the computer", "USB Headphones", "#large")
    saved(tuning, own=[*[0] * 9, -4], output="alsa_output.usb")
    tuning.js("T.key('n', {}, document.body)")
    tuning.wait("!!T.one('#now .sound')")
    assert drawn(tuning) == [*[0] * 9, -4], "both show the same"
    tuning.wait("!!T.named('Play on: USB Headphones', '#now')")


def test_the_key_and_the_menus(tuning):
    tuning.js("T.key('e', {}, document.body)")
    tuning.wait("!T.one('#now')")
    tuning.js("T.key('e', {}, document.body)")
    tuning.wait("!!T.one('#now .sound')")
    tuning.press("Up next", "#now")
    tuning.window.activate_action("win.sound", None)
    tuning.wait("!!T.one('#now .sound')")
    tuning.window.activate_action("win.sound", None)
    tuning.pump(0.3)
    assert tuning.js("!!T.one('#now .sound')"), "the menu opens it and never closes it"


def test_the_way_there_from_the_preferences(tuning):
    tuning.press("Up next", "#now")
    tuning.window.activate_action("win.preferences", None)
    tuning.until(tuning.dialog)
    tuning.row("Equalizer and sound").activate()
    tuning.wait("!!T.one('#now .sound')")
    tuning.until(lambda: not tuning.dialog(), what="the end of the preferences")


def test_without_a_song_there_is_nothing_to_hear(app):
    assert not app.window.lookup_action("sound").get_enabled()
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog)
    assert not app.row("Equalizer and sound").get_sensitive()


@pytest.mark.parametrize("code, far_right", [("de", "Ganz rechts"), ("he", "רק ימין")])
def test_sliders_stand_below_each_other_in_every_language(driver, red_record, dictionary, code, far_right):
    dictionary(code, {"Stereo": "Stereobreite", "Vocals": "Singstimmen", "Balance": "Balance", "Right only": far_right})
    driver.library.like(red_record, True)
    app = driver.open()
    app.go("liked")
    app.wait("T.all('#main .rows > *').length === 1")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!T.one('#now')")
    app.press("Sound", "#now")
    app.wait("T.all('#now .tune .slider').length === 3")
    places = "T.all('#now .tune .slider').map((e) => e.getBoundingClientRect()).map((box) => [box.left, box.right])"
    before = app.js(places)
    assert before[0] == before[1] == before[2]
    assert before[0][1] - before[0][0] >= 90
    assert app.js("T.all('#now div.tune > *').filter((e) => e.scrollWidth > e.clientWidth || e.clientHeight > 24).map((e) => e.innerText)") == [], "every word has room"
    app.js("((e) => { e.value = 100; e.dispatchEvent(new Event('input')); })(T.named('Balance', '#now')) || 1")
    app.wait(f"T.all('#now div.tune output').at(-1).innerText === '{far_right}'")
    assert app.js(places) == before, "a slider that is held doesn't change its size"


def test_in_the_smallest_window(driver, songs):
    app = driver.open(size=(360, 480))
    app.window.page.tell({"type": "files", "tracks": songs[:2]})
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.press("More options", "#bar")
    app.press("Sound", "[role=menu]")
    app.wait("!!T.one('#large .sound')")
    wide = app.js("T.all('#large .large-right *').filter((e) => { const b = e.getBoundingClientRect(); return b.left < 0 || b.right > innerWidth + 0.5; }).map((e) => e.className || e.tagName)")
    assert wide == []
    assert app.js("(() => { const e = T.one('#large .sound'); return e.scrollHeight > e.clientHeight && e.clientHeight > 60; })()"), "it scrolls"
    choose(app, "Speed: Normal", "2×", "#large")
    app.wait("FakeYouTube.player.rate === 2")


def test_it_can_be_read_in_both_themes(tuning):
    for theme in ("light", "dark"):
        tuning.api.call("setSetting", ["theme", theme])
        tuning.wait(f"document.documentElement.dataset.theme === '{theme}'")
        pale = tuning.js("T.all('#now .sound :is(span, output, p)').filter((e) => e.innerText.trim() && T.contrast(e) < 4.5).map((e) => [e.innerText, T.contrast(e)])")
        assert pale == [], theme
