# SPDX-License-Identifier: MIT
"""Musify in other languages than English."""

import json

import pytest


@pytest.mark.parametrize("code, theirs", [("he", "iw"), ("pt", "pt"), ("en", "en")])
def test_youtube_speaks_the_language_of_the_listener(driver, dictionary, songs, code, theirs):
    """Its player names captions in it, and prefers those in it. YouTube has names of its own for some languages."""
    dictionary(code, {"Liked Songs": "Songs of mine"})
    driver.library.like(songs[0], True)
    app = driver.open()
    assert app.js("navigator.language") == code
    app.go("liked")
    app.wait("T.all('#main .rows > *').length === 1")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!window.FakeYouTube?.player")
    assert app.js("FakeYouTube.player.options.playerVars.hl") == theirs


@pytest.mark.parametrize("line, words", [("#now .now-from", " is what this comes from"), ("#now .queue-heading h3", " goes on")])
def test_words_after_a_long_name_can_be_read(driver, dictionary, songs, line, words):
    """Hindi has the name first. It gives way to the words around it, but only as far as it has to."""
    dictionary("hi", {"Playing from {place}": "{place} is what this comes from", "Next from {place}": "{place} goes on"})
    app = driver.open()
    app.go("playlist", app.library.create_playlist("Songs for a very long road trip through the rain and the night", songs))
    app.wait("T.one('#main h1')?.innerText.startsWith('Songs for')")
    app.press("Play", "#main .head")
    app.wait(f"T.one({line + ' .link'!r})?.innerText.startsWith('Songs for')")
    whole, name, rest = app.js(f"""(() => {{
        const line = T.one({line!r}), after = document.createRange();
        after.selectNodeContents(line.lastChild);
        return [line, T.one('.link', line), after].map((one) => one.getBoundingClientRect());
    }})()""")
    assert app.js(f"T.one({line!r}).lastChild.textContent") == words
    assert whole["left"] <= name["left"] and name["right"] <= rest["left"] + 1 and rest["right"] <= whole["right"] + 1
    assert whole["right"] - rest["right"] < 2, "there is no room left over"


@pytest.mark.parametrize("code, theirs", [
    ("en", {"夜に駆ける": "Noto Sans CJK JP", "봄날": "Noto Sans CJK JP", "ทางของฝุ่น": "Noto Sans Thai", "दिल": "Noto Sans Devanagari", "ירושלים": "Noto Sans Hebrew",
            "حبيبي": "Noto Sans Arabic", "மின்சார": "Noto Sans Tamil", "სულიკო": "Noto Sans Georgian", "Երևանի": "Noto Sans Armenian"}),
    ("ja", {"直骨角": "Noto Sans CJK JP"}), ("ko", {"直骨角": "Noto Sans CJK KR"}), ("zh", {"直骨角": "Noto Sans CJK SC"}),
    ("zh-TW", {"直骨角": "Noto Sans CJK TC"}), ("zh-HK", {"直骨角": "Noto Sans CJK HK"}), ("fa", {"پسندیده": "Vazirmatn"}),
])
def test_every_script_has_good_letters(driver, dictionary, code, theirs):
    """Fedora has them. Without their names some titles got those of an old font, whose bold letters are only smeared."""
    dictionary(code, {})
    app = driver.open()
    different = app.js("""((theirs) => {
        const drawn = (text, family) => {
            const canvas = Object.assign(document.createElement('canvas'), { width: 400, height: 80 }), pen = canvas.getContext('2d');
            pen.font = `800 40px ${family}`;
            pen.fillText(text, 10, 55);
            return canvas.toDataURL();
        };
        return Object.entries(theirs).filter(([text, font]) => drawn(text, getComputedStyle(document.body).fontFamily) !== drawn(text, `"${font}"`)).map(([, font]) => font);
    })(%s)""" % json.dumps(theirs))
    assert different == []


# ---- from right to left. A few words are enough for that; all the others stay in English


@pytest.fixture
def hebrew(driver, dictionary):
    """Musify in Hebrew. The liked songs: one with a long name in English, one in Hebrew, and three more."""
    dictionary("he", {"Liked Songs": "שירים שאהבתי", "Album": "אלבום"})

    def open_with(songs, **more):
        titles = ["A song in English with a name that is much too long for the place that it has in the list, live at the end of the world (Remastered)", "שיר בעברית"]
        people = {1: [{"name": "The Orchestra of Everybody Who Ever Wanted to Play in One and Never Asked for It", "id": "UClong"}, {"name": "דנה", "id": "UCdana"}],
                  0: [{"name": "התזמורת של כל מי שרצה פעם לנגן בתזמורת ואף פעם לא העז לשאול אף אחד אם מותר לו להצטרף אליה", "id": "UCgadol"}, {"name": "Ann", "id": "UCann"}]}
        for i, song in enumerate(reversed(songs[:5])):
            driver.library.like({**song, "title": titles[4 - i] if i > 2 else song["title"], "artists": people.get(i, song["artists"])}, True, added=1_700_000_000 + i)
        app = driver.open(**more)
        app.go("liked")
        app.wait("T.all('#main .rows > *').length === 5")
        return app
    return open_with


def from_the_left(app, *places):
    """The order in which these stand next to each other."""
    boxes = app.js(f"{list(places)}.map((at) => {{ const box = T.one(at).getBoundingClientRect(); return [box.left, box.right]; }})")
    assert all(right > left for left, right in boxes)
    order = sorted(range(len(places)), key=lambda i: boxes[i][0])
    assert all(boxes[a][1] <= boxes[b][0] + 1 for a, b in zip(order, order[1:])), "none lies over another"
    return [places[i] for i in order]


def test_the_window_is_turned_around(hebrew, songs):
    app = hebrew(songs)
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!window.FakeYouTube?.player && !!T.one('#now')")
    assert from_the_left(app, "#library", "#main", "#now") == ["#now", "#main", "#library"]
    assert from_the_left(app, ".bar-song", ".bar-middle", ".bar-side") == [".bar-side", ".bar-middle", ".bar-song"]
    assert from_the_left(app, ".row .c-number", ".row .c-title", ".row .c-length") == [".row .c-length", ".row .c-title", ".row .c-number"]
    assert from_the_left(app, ".volume button", ".volume input") == [".volume input", ".volume button"]
    app.press("Sound", "#now")
    assert from_the_left(app, ".tunes span", ".tunes .slider", ".tunes output") == [".tunes output", ".tunes .slider", ".tunes span"]


def test_but_a_song_runs_from_left_to_right_as_everywhere(hebrew, songs):
    app = hebrew(songs)
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!window.FakeYouTube?.player && !!T.one('#now')")
    buttons = [f'#bar [aria-label="{name}"]' for name in ("Shuffle", "Previous", "Pause", "Next", "Repeat: off")]
    app.wait("!!T.named('Pause', '#bar')")
    assert from_the_left(app, *buttons) == buttons
    line = [".seek .elapsed", ".seek .along", ".seek .total"]
    assert from_the_left(app, *line) == line
    app.press("Sound", "#now")
    bands = app.js("T.all('.equaliser [role=slider]').map((band) => band.getBoundingClientRect().left)")
    assert len(bands) == 10 and bands == sorted(bands)
    assert app.js("[T.named('Balance', '#now'), T.named('Stereo', '#now')].map((line) => getComputedStyle(line).direction)") == ["ltr", "rtl"], "left is left"


def test_a_name_begins_where_its_own_language_does(hebrew, songs):
    """A long one is cut off at its end. All of them stand at the side where the interface begins."""
    app = hebrew(songs)
    app.wait("T.texts('#main .row .title')[1] === 'שיר בעברית'")
    found = app.js("""T.all('#main .row .title').slice(0, 3).map((title) => {
      const box = title.getBoundingClientRect(), range = document.createRange(), text = title.firstChild;
      range.setStart(text, 0); range.setEnd(text, 1);
      const first = range.getBoundingClientRect();
      range.setEnd(text, text.length);
      const all = range.getBoundingClientRect();
      return { direction: getComputedStyle(title).direction, begins: first.left >= box.left - 1 && first.right <= box.right + 1, ends: Math.round(box.right - all.right), long: all.width > box.width };
    })""")
    assert [(title["direction"], title["begins"], title["long"]) for title in found] == [("ltr", True, True), ("rtl", True, False), ("ltr", True, False)]
    assert [title["ends"] for title in found[1:]] == [0, 0]


def test_the_mark_before_the_artists_is_on_the_right(hebrew, songs):
    app = hebrew(songs)
    row = "T.all('#main .row')[2]"  # Song 3
    mark, name = app.js(f"['.explicit', '.artists'].map((part) => {row}.querySelector(part).getBoundingClientRect()).map((box) => [box.left, box.right])")
    title = app.js(f"{row}.querySelector('.title').getBoundingClientRect().right")
    assert mark[1] == pytest.approx(title, abs=1)
    assert name[1] < mark[0]


@pytest.mark.parametrize("code, row", [("he", 3), ("en", 4)])
def test_many_artists_are_cut_off_at_their_end(hebrew, dictionary, songs, code, row):
    dictionary(code, {"Liked Songs": "Mine"})
    app = hebrew(songs, size=(900, 800))
    artists = f"T.all('#main .row')[{row}].querySelector('.artists')"
    room, first, wide = app.js(f"""((artists) => {{
      const range = document.createRange(), text = artists.querySelector('.link').firstChild;
      const letter = text.data.search(/\\p{{L}}/u);
      range.setStart(text, letter); range.setEnd(text, letter + 1);
      const [room, first] = [artists.closest('.under').getBoundingClientRect(), range.getBoundingClientRect()];
      return [[room.left, room.right], [first.left, first.right], artists.scrollWidth > artists.clientWidth];
    }})({artists})""")
    assert wide, "this one is too long"
    assert room[0] - 1 <= first[0] and first[1] <= room[1] + 1, "but its beginning is there"


def test_letters_that_join_are_not_pushed_together(driver, songs):
    """Large headlines are a little tighter than normal, which looks good in English but would break those of Arabic and Persian."""
    lists = {name: driver.library.create_playlist(name, [{**song, "title": name}], "") for name, song in zip(("Road trip", "آهنگ‌های پسندیده"), songs)}
    app = driver.open()
    spaces = {}
    for name, playlist in lists.items():
        app.go("playlist", playlist)
        app.wait("T.all('#main .rows > *').length === 1")
        app.js("T.twice(T.one('#main .rows > *')) || 1")
        app.wait(f"T.one('#bar .title')?.innerText === {json.dumps(name)}")
        app.js("T.key('n', {}, document.body) || 1")
        app.wait("!!T.one('#large .title')")
        spaces[name] = app.js("['#main h1', '#large .title'].map((at) => parseFloat(getComputedStyle(document.querySelector(at)).letterSpacing) || 0)")
        app.js("T.key('n', {}, document.body) || 1")
        app.wait("!T.one('#large')")
    english, persian = spaces.values()
    assert max(english) < 0 and persian == [0, 0]


@pytest.mark.parametrize("code", ["he", "en"])
def test_a_name_without_enough_room_is_there_in_part(driver, dictionary, songs, code):
    """Nothing is left empty where some letters of it would fit."""
    dictionary(code, {})
    names = ["Ann", "Ben", "An Orchestra of Everybody Who Ever Wanted to Play in One and Never Asked for It"]
    driver.library.like({**songs[0], "artists": [{"name": name, "id": f"UC{n}"} for n, name in enumerate(names)]}, True)
    app = driver.open(size=(1230, 800))
    app.go("liked")
    app.wait("!!T.one('#main .row .artists')")
    room, last = app.js("((artists) => [artists, T.all('.link', artists).at(-1)].map((one) => one.getBoundingClientRect()))(T.one('#main .row .artists'))")
    begin, end = int(last["left"]) + 24, int(min(last["right"], room["right"])) - 24
    assert end - begin > 40 and last["right"] > room["right"] + 40, "a part of it fits"
    app.until(lambda: len(app.colours(app.view, begin, int(room["top"]), end - begin, int(room["height"]))) > 8, what="the letters of its beginning")


def test_the_keyboard_opens_an_artist(driver):
    app = driver.open()
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.wait("!!T.one('#main .head .artists .link')")
    app.js("(T.one('#main .head .artists .link').focus(), T.key('Enter'), 1)")
    app.at("artist")


def test_what_others_wrote_stands_at_its_own_side(hebrew, driver, songs):
    long = "This is a playlist for the evenings, when it has been raining all day and nobody wants to go out any more. " * 6
    playlists = [driver.library.create_playlist(name, songs[:1], text) for name, text in [("Rain", long), ("Sun", "Short.")]]
    app = hebrew(songs)
    where = {}
    for playlist in playlists:
        app.go("playlist", playlist)
        app.wait("!!T.one('#main .head .description')")
        where[playlist] = app.js("""((text) => {
          const range = document.createRange();
          range.selectNodeContents(text);
          const [words, box, words_of] = [range.getBoundingClientRect(), text.getBoundingClientRect(), T.one('#main .head-words').getBoundingClientRect()];
          return [getComputedStyle(text).direction, words.left - box.left, words_of.right - box.right, box.width / words_of.width];
        })(T.one('#main .head .description'))""")
    for way, inside, beside, share in where.values():
        assert way == "ltr"
        assert inside == pytest.approx(0, abs=1), "its lines begin on the left"
        assert beside == pytest.approx(0, abs=1), "but all of it stands where the title stands"
    assert where[playlists[0]][3] > 0.9 and where[playlists[1]][3] < 0.2


def is_in_order(app, element, name=""):
    """If the last sign of a text in English, or of a name in it, is the one on the right."""
    return app.js(f"""((text, name) => {{
      const at = (i) => {{ const range = document.createRange(); range.setStart(text, i); range.setEnd(text, i + 1); return range.getBoundingClientRect().left; }};
      const begin = text.data.indexOf(name);
      return at(begin + (name || text.data).length - 1) > at(begin);
    }})(document.createTreeWalker({element}, NodeFilter.SHOW_TEXT).nextNode(), {json.dumps(name)})""")


def test_the_name_of_a_station_keeps_its_order(driver, dictionary, songs):
    dictionary("he", {"{name} Radio": "הרדיו של {name}"})
    for song in songs:
        song.update(title="What now?", artists=[{"name": "Mark Example Jr.", "id": "UCmark"}])
        driver.library.like(song, True)
        driver.library.record_play(song, None)
    app = driver.open()
    app.wait("!!T.one('#main .card.radio .title')")
    assert app.js("T.one('#main .card.radio .title').innerText").startswith("הרדיו של")
    assert is_in_order(app, "T.one('#main .card.radio .title')", "Mark Example Jr.")
    app.go("liked")
    app.wait("T.all('#main .rows > *').length > 3")
    app.js("T.menu(T.all('#main .row')[2].querySelector('.c-title')) || 1")
    app.press("Start radio", ".menu")
    app.wait("T.one('#now .now-from b')?.innerText.includes('What now?')")
    assert is_in_order(app, "T.one('#now .now-from b')", "What now?")


def test_names_of_devices_and_addresses_keep_their_order(hebrew, driver, songs):
    from musify.api import exposed
    driver.library.put("tvs", [{"id": "screen-1", "name": "Party TV!", "devices": []}])
    driver.api.call("setSetting", ["sound", {**driver.api.settings()["sound"], "output": "usb"}])
    driver.api._methods["outputs"] = exposed("outputs")(lambda: [{"id": "usb", "name": "Ann loves music!"}])
    app = hebrew(songs)
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!T.one('#now')")
    app.press("Sound", "#now")
    app.wait("T.texts('#now .chosen').includes('Ann loves music!')")
    assert is_in_order(app, "T.all('#now .chosen').at(-1)")
    app.press("Play on a TV", "#bar")
    app.wait("T.texts('.outlet [role=radio]').some((name) => name.includes('Party TV!'))")
    assert is_in_order(app, "T.one('.outlet [role=radio]')")
    app.js("T.key('Escape') || 1")
    app.go("import")
    app.wait("!!T.one('#main .link-line input')")
    app.js("T.type(T.one('#main .link-line input'), 'https://open.spotify.com/playlist/') || 1")
    assert app.js("getComputedStyle(T.one('#main .link-line input')).direction") == "ltr"


def test_facts_about_music_go_from_right_to_left(hebrew, driver, songs):
    driver.library.save({"type": "album", "id": "MPREb_1", "title": "Discovery", "artists": [{"name": "Ann (live)", "id": "UCann"}], "year": 2001, "kind": "Album", "thumb": None}, True)
    app = hebrew(songs)
    app.wait("T.texts('#library .item .title').includes('Discovery')")
    under = "T.all('#library .item').find((one) => one.innerText.includes('Discovery')).querySelector('.under')"
    says = app.js(f"{under}.innerText")
    assert says[0] == "\u200f" and "\u2068Ann (live)\u2069" in says, "the marks for that"
    assert app.js(f"getComputedStyle({under}).direction") == "rtl"


def test_menus_open_towards_the_left(hebrew, songs):
    app = hebrew(songs)
    app.press("Add to your library", "#library")
    app.wait("!!T.one('[role=menu]')")
    assert app.js("Math.abs(T.one('[role=menu]').getBoundingClientRect().right - T.one('#library [aria-expanded=true]').getBoundingClientRect().right) < 2")
    app.js("T.menu(T.all('#main .row')[2].querySelector('.c-title')) || 1")
    app.js("T.named('Add to playlist', '[role=menu]').focus() || 1")
    app.js("T.key('ArrowLeft')")
    app.wait("!!document.activeElement.closest('.sub')")
    assert app.js("T.one('.menu.sub').getBoundingClientRect().right <= T.one('.menu').getBoundingClientRect().left + 8")
    app.js("T.key('ArrowRight')")
    app.wait("!T.one('.menu.sub') && document.activeElement.innerText.includes('Add to playlist')")


def test_a_menu_at_the_pointer_opens_towards_the_left(hebrew, songs):
    app = hebrew(songs)
    app.js("T.menu(T.all('#main .rows > *')[2].querySelector('.c-number')) || 1")
    app.wait("!!T.one('[role=menu]')")
    assert app.js("T.one('[role=menu]').getBoundingClientRect().right - T.all('#main .rows > *')[2].querySelector('.c-number').getBoundingClientRect().left - 20") == pytest.approx(0, abs=4)


def test_shelves_go_on_to_the_left(hebrew, songs):
    app = hebrew(songs, size=(1100, 800))
    app.go("home")
    app.wait("T.all('#main .shelf:not(.fits) .strip').length > 0")
    strip = "T.one('#main .shelf:not(.fits) .strip')"
    app.wait(f"{strip}.closest('.shelf').querySelector('[aria-label=\"Scroll back\"]').disabled")
    app.js(f"{strip}.closest('.shelf').querySelector('[aria-label=\"Scroll on\"]').click() || 1")
    app.wait(f"{strip}.scrollLeft < -100 && !{strip}.closest('.shelf').querySelector('[aria-label=\"Scroll back\"]').disabled")
    app.js(f"{strip}.closest('.shelf').querySelector('[aria-label=\"Scroll back\"]').click() || 1")
    app.wait(f"{strip}.scrollLeft > -4")


def test_the_arrows_follow_the_tabs(hebrew, songs):
    app = hebrew(songs)
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("!!T.one('#now [role=tab]')")
    app.js("T.one('#now [role=tab]').focus() || 1")
    app.js("T.key('ArrowLeft')")
    app.wait("document.activeElement.innerText === 'Lyrics' && document.activeElement.getAttribute('aria-selected') === 'true'")


# ---- the replay


def chart(app, share):
    """Points at a place in the chart with the hours, counted from the left."""
    app.js(f"((columns) => T.pointer(columns[Math.floor({share} * columns.length)], 'pointerenter'))(T.all('#main .hour').sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left)) || 1")
    return app.js("T.one('#main .day-chart .reading').innerText")


def test_the_replay_from_right_to_left(listened, dictionary):
    dictionary("he", {"Liked Songs": "שירים שאהבתי"})
    app = listened.open()
    app.go("history", "top")
    app.wait("!!T.one('#main .day-chart')")
    late, early = chart(app, 0.02), chart(app, 0.98)
    assert "23 to 0" in late and "0 to 1" in early
    app.js("T.one('#main .day-chart').focus() || 1")
    before = app.js("T.one('#main .day-chart .reading').innerText")
    app.js("T.key('ArrowLeft')")
    app.wait(f"T.one('#main .day-chart .reading').innerText !== {before!r}")
    app.go("replay", "28")
    app.wait("!!T.one('#main .story h1')")
    app.js("T.key('ArrowLeft', {}, document.body)")
    app.wait("T.one('#main .story .strap')?.innerText === 'The song you played most'")
    assert from_the_left(app, "#main .story-cover", "#main .story-words") == ["#main .story-words", "#main .story-cover"]
    app.js("T.key('ArrowRight', {}, document.body)")
    app.wait("T.one('#main .story .strap')?.innerText === 'Your replay'")
    app.press("Share your replay", "#main .story-marks")
    app.wait("!!T.one('#main .story canvas')")
    drawn = """((canvas) => {
      const { data } = canvas.getContext('2d').getImageData(0, 342, canvas.width, 1);
      const at = (x) => data.slice(4 * x, 4 * x + 3).join();
      return [at(5) !== at(96 + 42), at(5) !== at(1080 - 96 - 42)];
    })(T.one('#main .story canvas'))"""
    assert app.js(drawn) == [False, True], "the covers are on the right"
