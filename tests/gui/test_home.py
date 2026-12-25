"""The first page."""

import json
import threading

import pytest

from musify.ytmusic import chosen_mood
from tests import made_up

GREETINGS = ("Good morning", "Good afternoon", "Good evening")
WAYS = ["Charts", "New releases", "Moods & genres", "Podcasts"]


def tiles(app):
    app.wait("T.all('#main .quick').length > 2")
    return app.texts("#main .quick .title")


def test_it_greets_and_leads_into_the_catalogue(app):
    tiles(app)
    assert app.js("T.one('#main h1').innerText") in GREETINGS
    for name in WAYS:
        app.press(name, "#main .quicks")
        app.wait(f"T.one('#main h1')?.innerText === {name!r}")
        app.window.page.tell({"type": "back"})
        app.at("home")


def test_at_first_it_offers_to_bring_music_along(app):
    assert tiles(app)[:5] == [*WAYS, "Playlist from Spotify"]
    app.press("Playlist from Spotify", "#main")
    app.wait("!!T.named('Choose a file', '#main')")


def test_the_tiles_fill_whole_rows_in_every_window(driver, songs):
    for n in range(4):
        playlist = driver.library.playlist(driver.library.create_playlist(f"Mix {n}", songs))
        driver.library.record_play(songs[n], {k: playlist[k] for k in ("type", "id", "title", "mine")})
    driver.library.like(songs[0], True)
    app = driver.open(size=(1400, 860))

    def rows():
        tops = app.js("T.all('#main .quick').map((q) => Math.round(q.getBoundingClientRect().top))")
        return [tops.count(top) for top in sorted(set(tops))]
    tiles(app)
    seen = set()
    for width in (1400, 1240, 1100, 900, 700, 520, 420):
        app.window.set_default_size(width, 860)
        app.until(lambda: width - 40 < app.js("innerWidth") <= width, what="the new size")
        app.pump(0.1)
        assert len(set(rows())) == 1, (width, rows())
        assert set(WAYS) <= set(app.texts("#main .quick .title"))
        assert "Mix 3" in app.texts("#main .quick .title"), "what was played last has a place in every window"
        seen.add(rows()[0])
    assert len(seen) >= 4, "the number of columns follows the window"


@pytest.mark.parametrize("title", ["Lieblingssongs", "Weihnachtsliederklassiker"])
def test_all_of_a_title_is_on_its_tile_also_while_it_plays(driver, songs, title):
    """The button lies on the cover and takes no room from the title, and a word that is too long goes on in the next line."""
    playlist = driver.library.playlist(driver.library.create_playlist(title, songs))
    driver.library.record_play(songs[0], {k: playlist[k] for k in ("type", "id", "title", "mine")})
    app = driver.open(size=(1300, 800))
    assert tiles(app)[0] == title
    look = """(() => {
        const element = T.one('#main .quick .title'), words = document.createRange();
        words.selectNodeContents(element);
        const [room, ink] = [element, words].map((e) => { const { left, right, top, bottom } = e.getBoundingClientRect(); return [left, right, top, bottom].map(Math.round); });
        return { room, ink, tile: T.one('#main .quick').offsetWidth };
    })()"""
    app.press(f"Play {title}", "#main .quicks")
    app.wait(f"!!T.named('Pause {title}', '#main .quicks') && !!T.one('#now')")
    playing = app.js(look)
    assert playing["tile"] <= 192, "the smallest tiles there are"
    assert playing["ink"][0] >= playing["room"][0] and playing["ink"][1] <= playing["room"][1] + 1
    app.press(f"Pause {title}", "#main .quicks")
    app.wait(f"!!T.named('Play {title}', '#main .quicks')")
    assert app.js(look) == playing, "nothing moves"


def test_a_button_takes_the_place_of_a_sign(driver, songs):
    """It can lie on a picture, but the heart of the liked songs would shine through."""
    for song in songs[:3]:
        driver.library.like(song, True)
    app = driver.open()
    assert "Liked Songs" in tiles(app)
    shown = """(() => {
        const tile = T.all('#main .quick').find((one) => one.innerText.includes('Liked Songs'));
        return ['.cover .icon', '.play'].map((one) => Number(getComputedStyle(tile.querySelector(one)).opacity));
    })()"""
    assert app.js(shown) == [1, 0], "the heart"
    app.press("Play Liked Songs", "#main .quicks")
    app.wait(f"JSON.stringify({shown}) === '[0,1]'")


def test_the_button_on_the_cover_of_a_song_says_what_it_does(listened):
    app = listened.open()
    tiles(app)
    title = app.wait("T.one('#main .song-tile .title')?.innerText")
    offers = """(() => { const tile = T.one('#main .song-tile'), button = tile.querySelector('.tile-play');
        return [tile.getAttribute('aria-label'), button.getAttribute('aria-label'), button.querySelector('.icon').dataset.icon]; })()"""
    assert app.js(offers) == [f"Play {title}", f"Play {title}", "play"]
    app.js("T.one('#main .song-tile').click() || 1")
    app.wait(f"JSON.stringify({offers}) === {json.dumps(json.dumps([f'Pause {title}', f'Pause {title}', 'pause'], separators=(',', ':')))}")
    app.js("T.one('#main .song-tile').click() || 1")
    app.wait(f"JSON.stringify({offers}) === {json.dumps(json.dumps([f'Play {title}', f'Play {title}', 'play'], separators=(',', ':')))}")


def test_a_tile_plays_or_opens_what_it_stands_for(driver, songs):
    playlist = driver.library.playlist(driver.library.create_playlist("Road trip", songs))
    driver.library.record_play(songs[0], {k: playlist[k] for k in ("type", "id", "title", "mine")})
    app = driver.open()
    assert tiles(app)[0] == "Road trip"
    app.press("Play Road trip", "#main .quicks")
    app.wait("!!T.named('Pause', '#bar') && !!T.named('Pause Road trip', '#main .quicks')")
    app.at("home")
    app.press("Road trip", "#main .quicks")
    app.wait("T.one('#main h1')?.innerText === 'Road trip'")


def test_a_tile_can_be_used_without_a_mouse(app):
    tiles(app)
    app.js("(() => { const tile = T.named('Charts', '#main .quicks'); tile.focus(); T.key('Enter', {}, tile); })()")
    app.at("charts")


def test_shelves_from_the_catalogue_keep_coming(app):
    app.wait("T.texts('#main .shelf h2').includes('Throwbacks')")
    app.js("(() => { const page = T.one('#main .page'); page.scrollTop = page.scrollHeight; })()")
    app.wait("T.texts('#main .shelf h2').includes('Low key vibes')")
    app.wait("!T.one('#main .outlines')")
    assert app.texts("#main .shelf h2").count("Low key vibes") == 1


def test_a_song_on_a_shelf_plays_and_similar_songs_follow(app):
    app.wait("T.texts('#main .song-tile .title').includes('Animal')")
    app.js("T.all('#main .song-tile').find((s) => T.one('.title', s).innerText === 'Animal').click()")
    app.wait("T.one('#bar .title')?.innerText === 'Animal'")
    app.wait("T.all('#now .queue-row').length > 3")
    app.wait("T.all('#main .song-tile').find((s) => T.one('.title', s).innerText === 'Animal').classList.contains('playing')")


def test_the_button_on_a_card_plays_without_opening(app):
    app.wait("!!T.one('#main .card.playlist')")
    name = app.js("T.one('#main .card.playlist .title').innerText")
    app.press(f"Play {name}", "#main")
    app.wait("!!T.named('Pause', '#bar')")
    app.at("home")
    app.wait(f"!!T.named({name!r} && 'Pause ' + {name!r}, '#main')")


def test_a_station_of_an_artist_with_two_names(driver, songs):
    """As when Musify has another language now, in which YouTube Music writes the artist differently. What the station begins with was
    played most, and that was before."""
    for name, played, often in (("Artist 1", songs[1], 3), ("アーティスト", songs[4], 1)):
        for _ in range(often):
            driver.library.record_play({**played, "artists": [{"name": name, "id": "UCartist1"}]}, None)
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').includes('Stations for you')")
    assert app.js("T.all('#main .card.radio').map((card) => [card.title, card.dataset.id])") == [["アーティスト Radio", songs[1]["id"]]]


def test_what_was_played_shapes_the_page(driver, songs):
    mine = driver.library.create_playlist("Road trip", songs)
    playlist = driver.library.playlist(mine)
    for _ in range(2):
        for song in songs[:5]:
            driver.library.record_play(song, {k: playlist[k] for k in ("type", "id", "title", "mine")})
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').includes('Stations for you')")
    assert app.texts("#main .shelf h2")[:3] == ["Stations for you", "On repeat", "Played recently"]
    assert tiles(app)[0] == "Road trip"
    assert "Artist 1 Radio" in app.texts("#main .card .title")
    app.press("Play Artist 1 Radio", "#main")
    app.wait("!!T.named('Pause', '#bar')")


def test_your_own_lists_have_the_names_of_today(driver, songs):
    """What was played from them was written down when Musify spoke another language."""
    for song in songs[:3]:
        driver.library.like(song, True)
    driver.library.record_play(songs[0], {"type": "liked", "id": "liked", "title": "Lieblingssongs"})
    driver.library.record_play(songs[1], {"type": "local", "id": "local", "title": "Deine Dateien"})
    app = driver.open(size=(1200, 860))  # with room for four columns, and so for two rows
    assert tiles(app)[:2] == ["Your files", "Liked Songs"]
    app.press("Play Liked Songs", "#main")
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.until_kept()
    session = driver.library.get("session")
    assert session["context"]["title"] == "Liked Songs"
    session["context"]["title"] = "Lieblingssongs"
    app.window.destroy()
    app.pump(0.05)
    driver.library.put("session", session)
    app = driver.open()
    app.wait("T.texts('#now .queue-heading').join().includes('Liked Songs')")
    assert not app.js("document.body.innerText.includes('Lieblingssongs')")


def test_the_shelves_of_your_own_lead_to_all_of_it(driver, songs):
    for song in songs[:5] * 2:
        driver.library.record_play(song, None)
    app = driver.open()
    app.press("On repeat", "#main")
    app.wait("T.one('#main h1')?.innerText === 'Your listening' && !!T.one('#main .fact')")
    app.go("home")
    app.press("Played recently", "#main")
    app.wait("T.one('#main h1')?.innerText === 'Your listening' && !!T.named('Clear history', '#main')")


def test_a_shelf_is_only_as_high_as_its_songs(driver, songs):
    for song in songs[:2]:
        driver.library.record_play(song, None)
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').includes('Played recently')")
    shelf, songs = app.js("['.strip.tracks', '.strip.tracks .song-tile:last-child'].map((s) => T.one('#main ' + s).getBoundingClientRect().bottom)")
    assert 0 <= shelf - songs <= 8  # a little room for the outline of the last one


def test_a_few_songs_stand_next_to_each_other(driver, songs):
    for song in songs[:3]:
        driver.library.record_play(song, None)
    app = driver.open(size=(1420, 860))
    app.wait("T.texts('#main .shelf h2').includes('Played recently')")
    for width, rows in ((1420, 1), (1000, 2), (520, 3)):
        app.window.set_default_size(width, 860)
        app.until(lambda: width - 40 < app.js("innerWidth") <= width, what="the new size")
        app.pump(0.1)
        assert len(set(app.js("T.all('.song-tile', T.one('#main .strip.tracks')).map((tile) => Math.round(tile.getBoundingClientRect().top))"))) == rows, width


MOODS = ["Sleep", "Relax", "Energize", "Workout", "Romance", "Sad", "Commute", "Feel good", "Party", "Focus"]
CHOSEN = "T.all('#main .mood-chips .chip[aria-pressed=true]').map((one) => one.innerText)"
SHELVES = "T.texts('#main .shelf h2')"


def with_a_page_for(driver, **moods):
    """What the catalogue shows for each of these: Sleep="Rain" is a shelf with the title "Rain". The answers wait for the lock."""
    lock = threading.Lock()

    def answer(title):
        def give():
            with lock:
                return made_up.sections(**{title: [made_up.row(f"mood{i:07}", f"{title} {i}") for i in range(4)]}) if title else made_up.sections()
        return give
    for mood, title in moods.items():
        number = {"Sleep": 5, "Party": 14}[mood]
        driver.pages.answers.insert(0, (lambda endpoint, body, token, number=number: chosen_mood(body.get("params", "")) == number, answer(title)))
    return lock


def test_a_mood_has_shelves_of_its_own(driver, songs):
    """They take the place of everything else, until the same button is pressed again."""
    with_a_page_for(driver, Sleep="Rain", Party="Disco")
    app = driver.open()
    tiles(app)
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    assert app.texts("#main .mood-chips .chip") == MOODS and app.js(CHOSEN) == []
    app.wait(f"{SHELVES}.length > 2")
    usual = app.js(f"{SHELVES}.slice(0, 2)")
    app.press("Sleep", "#main .mood-chips")
    app.wait(f"{SHELVES}.join() === 'Rain'")
    assert app.js(CHOSEN) == ["Sleep"] and not app.js("!!T.one('#main .quick')")
    app.press("Party", "#main .mood-chips")
    app.wait(f"{SHELVES}.join() === 'Disco'")
    assert app.js(CHOSEN) == ["Party"]
    app.press("Party", "#main .mood-chips")
    app.wait(f"!!T.one('#main .quick') && {SHELVES}.slice(0, 2).join() === {json.dumps(','.join(usual))}")
    assert app.js(CHOSEN) == []


def test_moods_that_have_no_room_are_reached_with_arrows(driver):
    """The wheel belongs to the page here: the row stands where the pointer often is when somebody scrolls down."""
    with_a_page_for(driver, Sleep="Rain")
    app = driver.open(size=(700, 700))
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    row = "T.one('#main .mood-chips')"
    whole = "((chip, row) => chip.left >= row.left - 1 && chip.right <= row.right + 1)(T.named('Focus', '#main .mood-chips').getBoundingClientRect(), {}.getBoundingClientRect())".format(row)
    assert not app.js(whole)
    assert app.js(f"{row}.dispatchEvent(new WheelEvent('wheel', {{ deltaY: 100, bubbles: true, cancelable: true }}))"), "nobody stops it"
    assert not app.js("!!T.named('Scroll back', '#main .with-arrows')")
    for _ in range(4):
        if app.js("!!T.named('Scroll on', '#main .with-arrows')"):
            app.press("Scroll on", "#main .with-arrows")
            app.pump(0.6)
    assert app.js(whole) and not app.js("!!T.named('Scroll on', '#main .with-arrows')")
    app.press("Scroll back", "#main .with-arrows")
    app.wait(f"{row}.scrollLeft < 200")


@pytest.mark.parametrize("width", [430, 1300])
def test_the_moods_stay_where_they_are_when_one_is_chosen(driver, width):
    with_a_page_for(driver, Sleep="Rain")
    app = driver.open(size=(width, 700))
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    where = "T.one('#main .mood-chips').getBoundingClientRect().top"
    before = app.js(where)
    app.press("Sleep", "#main .mood-chips")
    app.wait(f"{SHELVES}.includes('Rain')")
    assert app.js(where) == before
    assert not app.js("!!T.named('Arrange this page', '#main')"), "there is nothing to arrange on the page of a mood"
    app.press("Sleep", "#main .mood-chips")
    app.wait("!!T.named('Arrange this page', '#main')")


def test_a_mood_half_under_the_arrow_comes_out_when_it_is_chosen(driver):
    with_a_page_for(driver, Sleep="Rain")
    app = driver.open(size=(700, 700))
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    row = "T.one('#main .mood-chips')"
    first = app.js(f"T.all('#main .mood-chips .chip').findIndex((chip) => chip.getBoundingClientRect().right > {row}.getBoundingClientRect().right + 5)")
    chip = f"T.all('#main .mood-chips .chip')[{first}]"
    for reach in (f"T.tap({chip})", f"{chip}.focus()"):
        app.js(f"({row}.scrollLeft += {chip}.getBoundingClientRect().right - {row}.getBoundingClientRect().right - {chip}.offsetWidth / 2, 1)")
        app.wait("!!T.one('#main .mood-chips.more')")
        assert app.js(f"{chip}.getBoundingClientRect().right > {row}.getBoundingClientRect().right + 5"), "half of it is hidden"
        app.js(f"({reach}, 1)")
        app.wait(f"{chip}.getBoundingClientRect().right <= {row}.getBoundingClientRect().right - 27")
        app.js("(document.activeElement.blur(), 1)")


def test_home_leads_back_from_a_mood(driver):
    with_a_page_for(driver, Sleep="Rain")
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    app.press("Sleep", "#main .mood-chips")
    app.wait(f"{SHELVES}.join() === 'Rain'")
    app.window.activate_action("win.home", None)
    app.wait(f"!!T.one('#main .quick') && !{CHOSEN}.length")


def test_only_the_mood_chosen_last_counts(driver):
    lock = with_a_page_for(driver, Sleep="Rain", Party="Disco")
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    with lock:
        app.press("Sleep", "#main .mood-chips")
        app.press("Party", "#main .mood-chips")
        app.pump(0.2)
    app.wait(f"{SHELVES}.length > 0")
    app.pump(0.3)
    assert app.js(SHELVES) == ["Disco"] and app.js(CHOSEN) == ["Party"]


def test_a_mood_goes_on_when_somebody_scrolls(driver):
    with_a_page_for(driver, Sleep="Rain")
    match, rain = driver.pages.answers[0]

    def with_more():
        page = rain()
        page["contents"]["sectionListRenderer"]["continuations"] = [{"nextContinuationData": {"continuation": "sleepier"}}]
        return page
    driver.pages.answers[0] = (match, with_more)
    driver.pages.answers.insert(0, (lambda endpoint, body, token: token == "sleepier", lambda: made_up.sections(Snow=[made_up.row("snow0000001", "Snow")])))
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    app.press("Sleep", "#main .mood-chips")
    app.wait(f"{SHELVES}.join() === 'Rain,Snow'")


def test_nothing_moves_when_the_moods_come_for_the_first_time(driver):
    slow = threading.Event()
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "FEmusic_home" and not slow.wait(20), "home"))
    app = driver.open()
    try:
        tiles(app)
        top = "Math.round(T.one('#main .quicks').getBoundingClientRect().top)"
        before = app.js(top)
        assert not app.js("T.all('#main .mood-chips button').length"), "nobody knows them yet"
        assert app.js("T.all('#main .mood-chips > *').length") > 4, "but there is room for them"
    finally:
        slow.set()
    app.wait("T.all('#main .mood-chips button').length > 0")
    assert app.texts("#main .mood-chips .chip") == MOODS and app.js(top) == before


@pytest.fixture
def cut_off(driver):
    """A computer that isn't on the internet. Gives how often somebody tried to get the start page of the catalogue."""
    from musify.ytmusic import CatalogueError
    tried = []

    def gone():
        tried.append(1)
        raise CatalogueError("Can't reach YouTube Music")
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "FEmusic_home", gone))
    return tried


def test_without_a_connection_the_catalogue_is_asked_once(driver, cut_off):
    app = driver.open()
    app.wait("T.one('#main').innerText.includes(\"Can't reach YouTube Music\")")
    app.pump(1)
    app.js("(T.one('#main .page').scrollTop = 9999, T.one('#main .page').scrollTop = 0, 1)")
    app.pump(0.5)
    assert cut_off == [1] and app.js("!!T.named('Try again', '#main')")


def test_the_start_page_goes_on_by_itself_when_the_connection_is_back(driver, cut_off, monkeypatch):
    from musify import window
    monkeypatch.setattr(window, "SETTLES", 0.1)
    app = driver.open()
    app.wait("T.one('#main').innerText.includes(\"Can't reach YouTube Music\")")
    app.window._network_changed(False)
    app.pump(0.4)
    assert cut_off == [1]
    del driver.pages.answers[0]
    app.window._network_changed(True)
    app.wait("T.all('#main .shelf').length > 1 && !T.named('Try again', '#main') && T.texts('#main .mood-chips .chip').length > 0")


def test_and_also_after_somebody_signed_in_to_the_network_of_a_hotel(driver, cut_off, monkeypatch):
    from gi.repository import Gio
    from musify import window
    monkeypatch.setattr(window, "SETTLES", 0.1)
    app = driver.open()
    app.wait("T.one('#main').innerText.includes(\"Can't reach YouTube Music\")")
    del driver.pages.answers[0]
    app.window._reach_changed(Gio.NetworkConnectivity.PORTAL)
    app.pump(0.4)
    assert app.js("!!T.named('Try again', '#main')")
    app.window._reach_changed(Gio.NetworkConnectivity.FULL)
    app.wait("T.all('#main .shelf').length > 1")


def test_without_a_connection_no_empty_moods_stay(driver, cut_off):
    app = driver.open()
    app.wait("T.one('#main').innerText.includes(\"Can't reach YouTube Music\")")
    assert not app.js("!!T.one('#main .mood-chips')")
    del driver.pages.answers[0]
    app.press("Try again", "#main")
    app.wait("T.texts('#main .mood-chips .chip').length > 0")


def test_a_mood_without_anything_says_so(driver):
    with_a_page_for(driver, Sleep=None)
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    app.press("Sleep", "#main .mood-chips")
    app.wait("""T.one('#main').innerText.includes("YouTube Music can't show this list right now")""")


def test_the_moods_are_there_right_away_the_next_time(driver):
    """Nothing below them moves down when the catalogue answers."""
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    app.window.destroy()
    app.pump(0.05)
    slow = threading.Event()
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "FEmusic_home", lambda: slow.wait(20) and made_up.sections(Late=[])))
    app = driver.open()
    app.api.catalogue.forget()
    try:
        tiles(app)
        assert app.texts("#main .mood-chips .chip") == MOODS
    finally:
        slow.set()


def test_moods_belong_to_the_catalogue(driver):
    """Without its shelves there are none."""
    app = driver.open()
    app.wait("T.all('#main .mood-chips .chip').length > 0")
    app.api.call("setSetting", ["home", ["-catalogue"]])
    app.window.destroy()
    app.pump(0.05)
    app = driver.open()
    tiles(app)
    assert not app.js("!!T.one('#main .mood-chips')")


def test_without_a_connection_your_own_things_are_still_there(driver, songs):
    from musify.ytmusic import CatalogueError
    driver.library.record_play(songs[0], None)
    driver.library.like(songs[0], True)

    def broken(*_):
        raise CatalogueError("Can't reach YouTube Music")
    working, driver.api.catalogue._call = driver.api.catalogue._call, broken
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').includes('Played recently') && !!T.named('Liked Songs', '#main .quicks')")
    app.wait("T.one('#main').innerText.includes(\"Can't reach YouTube Music\")")
    driver.api.catalogue._call = working
    app.press("Try again", "#main")
    app.wait("T.texts('#main .shelf h2').includes('Throwbacks')")


@pytest.mark.parametrize("dark", [True, False])
def test_every_picture_has_a_stand_in(driver, songs, dark):
    driver.api.call("setSetting", ["theme", "dark" if dark else "light"])
    app = driver.open()
    app.wait("T.all('#main .card').length > 3")
    app.pump(0.3)
    bare = app.js("T.all('#main .cover').filter((c) => !c.closest('.outlines') && !c.querySelector('img, svg')).length")
    assert bare == 0


def test_another_country_brings_other_pages(app):
    def asked():
        return [body.get("browseId") for _, body, _ in app.pages.calls].count("FEmusic_home")
    app.wait("T.texts('#main .shelf h2').includes('Throwbacks')")
    app.go("charts")
    app.wait("T.one('#main h1')?.innerText === 'Charts'")
    before = asked()
    app.pages.region = "US"
    app.api.call("setSetting", ["region", "GB"])
    app.until(lambda: app.pages.region == "GB", what="the new country")
    app.wait("T.one('#main h1')?.innerText === 'Charts'")
    app.window.page.tell({"type": "back"})
    app.until(lambda: asked() > before, what="the start page to be asked for again")


# ---- arranging the page

PARTS = ["Shortcuts", "Continue listening", "Stations for you", "On repeat", "Played recently", "New episodes", "From YouTube Music"]


@pytest.fixture
def arranging(driver, songs):
    """The page of somebody who listened to a few songs, and the sheet in which its parts are arranged."""
    for song in songs[:5] * 2:
        driver.library.record_play(song, None)
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').includes('Throwbacks')")
    app.press("Arrange this page", "#main")
    app.wait("!!T.one('.sheet')")
    return app


def shelves(app):
    return app.texts("#main .shelf h2")


def in_order(app):
    return app.texts(".sheet .arranged [role=switch]")


def test_parts_of_the_page_can_be_hidden(arranging):
    app = arranging
    assert in_order(app) == PARTS
    app.press("On repeat", ".sheet")
    app.wait("!T.texts('#main .shelf h2').includes('On repeat')")
    app.press("Shortcuts", ".sheet")
    app.press("From YouTube Music", ".sheet")
    app.wait("!T.one('#main .quicks') && !T.texts('#main .shelf h2').includes('Throwbacks')")
    assert shelves(app) == ["Stations for you", "Played recently"]
    assert app.js("T.all('.sheet [aria-checked=false]').length") == 3
    app.js("T.key('Escape')")
    app.wait("!T.one('.sheet')")
    assert app.api.settings()["home"] == ["-shortcuts", "begun", "stations", "-repeat", "recent", "episodes", "-catalogue"]
    app.go("charts")
    app.go("home")
    app.wait("T.texts('#main .shelf h2').join() === 'Stations for you,Played recently'")
    app.press("Arrange this page", "#main")
    for part in ("Shortcuts", "From YouTube Music"):
        app.press(part, ".sheet")
    app.wait("T.all('#main .quick').length > 3 && T.texts('#main .shelf h2').includes('Throwbacks')")


def test_parts_of_the_page_can_be_moved(arranging):
    app = arranging
    app.js("T.named('Move Played recently', '.sheet').focus()")
    app.js("[1, 2].map(() => T.key('ArrowUp'))")
    app.wait("T.texts('#main .shelf h2')[0] === 'Played recently'")
    assert shelves(app)[:3] == ["Played recently", "Stations for you", "On repeat"]
    assert app.js("document.activeElement.getAttribute('aria-label')") == "Move Played recently"
    app.js("T.drag(T.named('Move On repeat', '.sheet'), T.all('.sheet .arranged > *')[0])")
    app.wait("T.texts('#main .shelf h2')[0] === 'On repeat'")
    assert in_order(app) == ["On repeat", "Shortcuts", "Continue listening", "Played recently", "Stations for you", "New episodes", "From YouTube Music"]
    assert app.api.settings()["home"][0] == "repeat"
    app.press("Reset", ".sheet")
    app.wait("T.texts('#main .shelf h2')[0] === 'Stations for you'")
    assert (in_order(app), app.api.settings()["home"]) == (PARTS, [])


def test_the_catalogue_can_come_first(arranging):
    """It has no end, so only its first shelves stand above the other parts."""
    app = arranging
    app.js("T.named('Move From YouTube Music', '.sheet').focus()")
    app.js("[1, 2, 3, 4, 5, 6].map(() => T.key('ArrowUp'))")
    app.js("T.key('Escape')")
    app.js("T.one('#main .page').scrollTo(0, 1e6)")
    app.wait("T.texts('#main .shelf h2').includes('Low key vibes')")
    assert [name for name in shelves(app) if name in ("Throwbacks", "Stations for you", "Low key vibes")] == ["Throwbacks", "Stations for you", "Low key vibes"]


def test_a_start_page_without_music_videos(driver):
    songs, videos = [made_up.row("song0000001", "Night")], [made_up.row("video000001", "Night, the video", kind="OMV")]
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "FEmusic_home", lambda: made_up.sections(Clips=videos, Both=songs + videos)))
    app = driver.open()
    app.wait("T.texts('#main .shelf h2').join() === 'Clips,Both'")
    app.press("Arrange this page", "#main")
    app.press("Music videos", ".sheet")
    app.wait("T.texts('#main .shelf h2').join() === 'Both'")
    assert app.texts("#main .shelf .title") == ["Night"]
    assert app.api.settings()["homeVideos"] is False
    app.press("Music videos", ".sheet")
    app.wait("T.texts('#main .shelf h2').join() === 'Clips,Both'")
