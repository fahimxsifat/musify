# SPDX-License-Identifier: MIT
"""Is there room for the words of every language? Their names for things are often longer than the English ones. Songs and
artists may be cut short, but not what Musify says itself."""

import ipaddress
import json
import re

import pytest

import musify.remote
from musify import words
from tests.gui.test_browse import DAFT
from tests.gui.test_song import SONG
from tests.made_up import artist_page
from tests.test_remote import free_port

MARKS = re.compile("[\u200e\u200f\u2066-\u2069]")
MENUS = "[aria-haspopup]:not([aria-disabled=true], :disabled)"


@pytest.fixture
def speak():
    """Gives all that Musify can say in that language, apart from what holds other names."""
    def begin(code):
        words.speak(code)
        known = words.spoken()["words"] or json.loads((words.FOLDER / "de.json").read_text())  # English has only the texts themselves
        said = [text for one in (known if code == "en" else known.values()) for text in (one.values() if isinstance(one, dict) else [one])]
        said += [words.plural(n, *forms) for n in range(1, 13) for forms in (("{n} play", "{n} plays"), ("{n} song", "{n} songs"))]
        return [" ".join(MARKS.sub("", text).split()) for text in said if "{" not in text]
    yield begin
    words.speak("en")


class Look:
    """Looks around for texts without room, and remembers where they were."""

    def __init__(self, app, said):
        self.app = app
        self.found = {}
        app.js(f"(window.said = {json.dumps(said)}, 1)")

    def here(self, place, pause=0.15):
        self.app.pump(pause)
        self.app.wait("!document.getAnimations().some((one) => one.effect.getComputedTiming().endTime < 5000)")  # everything stands still
        if cramped := self.app.js("T.cramped(said)"):
            self.found[place] = cramped

    def says(self):
        return "no room for: " + "; ".join(f"{' | '.join(texts)} ({place})" for place, texts in self.found.items())

    def shut(self):
        self.app.until(lambda: self.app.js("T.one('.menu, .sheet, dialog[open]') ? (T.key('Escape'), false) : true"), what="the end of what was open")

    def menus(self, place, around):
        """Opens every menu there, and the smaller ones in them."""
        for i in range(self.app.js(f"T.all('{MENUS}', {around!r}).length")):
            self.app.js(f"T.all('{MENUS}', {around!r})[{i}].click() || 1")
            self.app.wait("!!T.one('.menu, .sheet, dialog[open]')")
            self.here(f"{place}, menu {i + 1}")
            for j in range(self.app.js(f"T.all('.menu:not(.sub) > {MENUS}').length")):
                self.app.js(f"T.all('.menu:not(.sub) > {MENUS}')[{j}].click() || 1")
                self.here(f"{place}, menu {i + 1}, more of {j + 1}")
            self.shut()


@pytest.mark.parametrize("size", [(1330, 800), (370, 640)], ids=["usual", "smallest"])
@pytest.mark.parametrize("code", words.LANGUAGES)
def test_there_is_room_for_every_word(listened, songs, speak, monkeypatch, code, size):
    monkeypatch.setattr(musify.remote, "networks", lambda: [ipaddress.ip_interface("127.0.0.1/8")])
    said = speak(code)
    for song in songs:
        listened.library.like(song, True)
    mine = listened.library.create_playlist("Road trip", songs, "")
    app = listened.open(size=size)
    look = Look(app, said)
    app.wait("T.all('#main .quick').length > 3")
    if size[0] > 1000:
        assert app.js("T.one('#main .quick').offsetWidth") <= 192, "the smallest tiles there are"
        assert app.js("T.one('#library').offsetWidth") == 280
    else:
        assert app.js("innerWidth") == 360, "windows can't be smaller"
    look.here("start page")
    look.menus("start page", "#main")
    look.menus("library", "#library")
    for name, id in (("playlist", mine), ("library", None), ("local", None), ("history", "top"), ("history", None), ("import", None), ("podcasts", None),
                     ("artist", DAFT), ("album", "MPREb_K8qWMWVqXGi"), ("song", SONG), ("charts", None), ("new", None), ("moods", None)):
        app.go(name, id)
        app.at(name)
        look.here(name, 0.4)
        look.menus(name, "#main .head, #main .simple-head")
    app.go("liked")
    app.wait("T.all('#main .rows > *').length > 5")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!window.FakeYouTube?.player && !!T.one('#library .item.playing:not(.still)')")
    look.here("while it plays")
    app.window.page.tell({"type": "command", "name": "next"})  # then there is a button for what played before, too
    app.wait("!!T.one('#bar .title') && T.one('#bar .title').innerText !== 'Song 1'")
    app.go("home")
    app.wait("!!T.one('#main .quick .play.on')")
    look.here("start page while it plays")
    app.go("liked")
    app.wait("T.all('#main .rows > *').length > 5")
    app.js("T.menu(T.all('#main .row')[2].querySelector('.c-title')) || 1")
    look.here("menu of a song")
    look.shut()
    app.js("(T.tap(T.all('#main .row')[1]), T.tap(T.all('#main .row')[3], { ctrlKey: true }), 1)")
    look.here("some songs chosen")
    for i in range(app.js("T.all('#now [role=tab]').length")):  # the smallest window has no panel
        app.js(f"T.all('#now [role=tab]')[{i}].click() || 1")
        look.here(f"panel {i + 1}")
        if app.js("new Set(T.all('#now [role=tab]').map((tab) => tab.getBoundingClientRect().top)).size") > 1:
            look.found[f"tabs of panel {i + 1}"] = ["in two lines"]
        look.menus(f"panel {i + 1}", "#now")
    look.menus("bar", "#bar")
    app.js("T.key('n', {}, document.body) || 1")
    app.wait("!!T.one('#large header')")
    for i in range(app.js("T.all('#large [role=tab]').length")):
        app.js(f"T.all('#large [role=tab]')[{i}].click() || 1")
        look.here(f"large view {i + 1}")
        if size[0] > 1000:  # its side can be as wide as this, depending on the window
            if wraps := app.js("""((large, header) => {
                const wraps = [];
                for (let width = 348; width < 600; width += 4) {
                    large.style.gridTemplateColumns = `minmax(0, 1fr) ${width}px`;
                    if (header.offsetHeight > 58) wraps.push(width);
                }
                large.style.gridTemplateColumns = '';
                return wraps;
            })(T.one('#large'), T.one('#large header'))"""):
                look.found[f"buttons beside the tabs of large view {i + 1}, {wraps[0]} to {wraps[-1]} wide"] = ["in two lines"]
        look.menus(f"large view {i + 1}", "#large")
        for share in (1, 1.25, 1.5) if size[0] < 1000 else (1,):  # GNOME's large text is the second one
            app.window.page.view.set_zoom_level(share)
            app.until(lambda: abs(app.js("innerWidth") - (size[0] - 10) / share) < 2, what="the size of the text")
            if crowded := app.js("T.crowded('#large header')"):
                look.found[f"buttons of large view {i + 1}, text {share}"] = crowded
        app.window.page.view.set_zoom_level(1)
    app.js("T.key('n', {}, document.body) || 1")
    app.go("replay", "28")
    app.wait("!!T.one('.story-card')")
    for i in range(app.js("T.all('.story-marks button').length")):
        app.js(f"T.all('.story-marks button')[{i}].click() || 1")
        look.here(f"replay {i + 1}", 0.3)
    for name in ("listen-together", "phone-remote", "new-playlist"):
        app.window.activate_action(f"win.{name}", None)
        app.wait("!!T.one('dialog[open]')")
        look.here(name)
        look.shut()
    app.window.remote._first = free_port()  # many tests run side by side
    app.window.activate_action("win.phone-remote", None)
    app.press(words.tr("Turn on"), "dialog[open]")
    app.wait("!!T.one('dialog[open] .code')")
    look.here("phone remote that is on")
    assert not look.found, look.says()


@pytest.mark.parametrize("name", ["Édith Ångström", "Ấm Ộ", "ที่ปี่ญู", "چشم پُر", "क़िस्मत हूँ", "மின்சாரக் கூ"])
def test_the_marks_of_letters_stay_whole(driver, name):
    """Some languages have marks far above or below their letters."""
    songs = [{"type": "track", "id": f"song{n:07d}", "title": name, "artists": [{"name": name, "id": "UCsomebody"}], "album": {"name": name, "id": "MPREb_1"},
              "thumb": None, "duration": 200, "explicit": False, "kind": "song"} for n in range(6)]
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "UCsomebody", lambda: artist_page(name)))
    driver.library.save({"type": "album", "id": "MPREb_1", "title": name, "artists": songs[0]["artists"], "year": 2021, "kind": "Album", "thumb": None}, True)
    driver.library.save({"type": "artist", "id": "UCsomebody", "title": name, "thumb": None}, True)
    for song in songs[:3]:
        driver.library.like(song, True)
        for _ in range(3):
            driver.library.record_play(song, None)
    mine = driver.library.create_playlist(name, songs, name)
    driver.lyrics.answer = {"synced": [{"t": t, "text": name} for t in range(0, 180, 20)], "plain": "", "instrumental": False, "source": "LRCLIB"}
    app = driver.open(size=(1330, 800))
    look = Look(app, [name, f"{name} Radio", f"{name} and similar artists"])
    app.wait("T.all('#main .quick').length > 3")
    look.here("start page")
    app.go("library")
    app.wait("T.all('#main .card').length > 2")
    look.here("library")
    app.go("artist", "UCsomebody")
    app.wait("!!T.one('#main .headline')")
    look.here("artist")
    app.go("playlist", mine)
    app.wait("T.all('#main .rows > *').length === 6")
    look.here("playlist")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!window.FakeYouTube?.player && T.all('#now .rows > *').length > 3")
    look.here("while it plays")
    app.press("Lyrics", "#now [role=tablist]")
    app.wait("T.all('#now .lyric').length > 3")
    look.here("lyrics")
    app.js("T.key('n', {}, document.body) || 1")
    app.wait("!!T.one('#large')")
    look.here("large view", 0.5)
    assert not look.found, look.says()
