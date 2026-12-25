"""Finding music."""

import json
import threading

import pytest

from musify.ytmusic import Unreachable
from tests import made_up


def test_typing_shows_ideas_and_then_results(app):
    app.search("daft punk")
    app.wait("T.texts('#main .ideas-row .chip').includes('daft punk one more time')")
    app.wait("!!T.one('#main .top-result')")
    assert app.js("T.one('#main .top-result .title').innerText").startswith("Get Lucky")
    assert app.js("T.all('#main .song-line, #main .song-tile').length") >= 4
    heads = app.texts("#main .shelf h2")
    for kind in ("Artists", "Albums", "Playlists", "Videos"):
        assert kind in heads


def test_a_first_search_that_takes_long_shows_that_it_is_looking(app):
    answer, working = threading.Event(), app.api.catalogue._call
    app.api.catalogue._call = lambda *asked: (answer.wait(10), working(*asked))[1]
    app.search("daft punk", enter=True)
    app.wait("T.one('#main .results .outlines')?.getAttribute('aria-label') === 'Searching'")
    answer.set()
    app.wait("!!T.one('#main .top-result') && !T.one('#main .outlines')")


@pytest.mark.parametrize("width", [380, 620, 1000, 1250, 1420])
def test_the_best_match_has_room_for_its_title(driver, width):
    app = driver.open(size=(width, 700))
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    app.js("T.one('#main .top-result .play').click()")
    app.wait("T.one('#main .top-result .title').innerText.length > 40")
    app.pump(0.3)
    boxes = app.js("['.cover', '.title', '.under', '.play', ''].map((part) => T.one(`#main .top-result ${part}`).getBoundingClientRect())")
    *parts, card = boxes
    for i, one in enumerate(parts):
        assert card["left"] + 20 <= one["left"] and one["right"] <= card["right"] - 20 and card["top"] + 20 <= one["top"] and one["bottom"] <= card["bottom"] - 19
        for other in parts[i + 1:]:
            assert one["right"] <= other["left"] or other["right"] <= one["left"] or one["bottom"] <= other["top"] or other["bottom"] <= one["top"]
    title = parts[1]
    assert title["width"] >= min(card["width"] - 40, 280) - 1 and title["height"] > 45, "two lines, and as wide as there is room"


def test_an_idea_is_searched_with_one_click(app):
    app.search("daft")
    app.press("daft punk get lucky", "#main")
    app.until(lambda: app.window.search_box.get_text() == "daft punk get lucky", what="the text in the box")
    app.wait("!!T.one('#main .top-result')")


def test_the_ideas_do_not_repeat_what_was_typed(app):
    app.search("Daft Punk ")
    app.wait("T.texts('#main .ideas-row .chip').includes('daft punk one more time')")
    assert "daft punk" not in app.texts("#main .ideas-row .chip")


def test_the_top_result_can_be_played(app):
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    app.js("T.one('#main .top-result .play').click()")
    app.wait("T.one('#bar .title')?.innerText.startsWith('Get Lucky')")


def test_songs_on_their_own_keep_coming(app):
    app.search("daft punk", enter=True)
    app.press("Songs", "#main .tabs")
    app.wait("T.all('#main .row').length === 12")
    app.pump(0.3)
    assert app.js("T.all('#main .row').length") == 12


def test_the_other_kinds_have_their_own_tab(app):
    app.search("daft punk", enter=True)
    app.press("Albums", "#main .tabs")
    app.wait("T.all('#main .grid .card').length === 6 && T.texts('#main .grid .title').includes('Discovery')")
    app.press("Artists", "#main .tabs")
    app.wait("T.texts('#main .grid .title').join() === 'Daft Punk,The Weeknd'")


def test_the_kinds_stay_on_one_line(driver):
    app = driver.open(size=(620, 700))
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    assert app.js("new Set(T.all('#main [role=tab]').map((tab) => tab.getBoundingClientRect().top)).size") == 1
    whole = "((tab, row) => tab.left >= row.left && tab.right <= row.right)(T.named('Episodes', '#main .tabs').getBoundingClientRect(), T.one('#main .tabs').getBoundingClientRect())"
    assert not app.js(whole)
    app.press("Scroll on", "#main .page-tabs")
    app.wait(whole)
    app.press("Episodes", "#main .tabs")
    app.wait("T.named('Episodes', '#main .tabs').ariaSelected === 'true' && !T.one('#main .top-result')")
    app.pump(0.3)
    assert app.js(whole), "it stays where it was pressed"


def test_the_keyboard_goes_from_kind_to_kind(app):
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    app.js("(T.one('#main [role=tab][aria-selected=true]').focus(), 1)")
    for kind, found in (("Songs", ".row"), ("Videos", ".card.wide"), ("Albums", ".card.album")):
        app.js("(T.key('ArrowRight'), 1)")
        app.wait(f"T.all('#main {found}').length > 3")
        assert app.js("[document.activeElement.innerText, document.activeElement.ariaSelected]") == [kind, "true"]


def test_the_chosen_kind_is_marked_at_once(app):
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    answer, working = threading.Event(), app.api.catalogue._call
    app.api.catalogue._call = lambda *asked: (answer.wait(8), working(*asked))[1]
    app.api.catalogue.forget()  # a search asks for some of every kind
    app.press("Albums", "#main .tabs")
    app.wait("T.texts('#main [role=tab][aria-selected=true]').join() === 'Albums'", 0.5)
    assert app.js("!!T.one('#main .top-result')"), "what was there stays until there is something new"
    answer.set()
    app.wait("T.texts('#main .grid .title').includes('Discovery')")


def test_enter_asks_again_when_nothing_was_reached(app):
    asked = []

    def away(query):
        asked.append(query)
        raise Unreachable("Can't reach YouTube Music")
    working, app.api.catalogue.search = app.api.catalogue.search, away
    app.search("daft punk", enter=True)
    app.wait("!!T.named('Try again', '#main')")
    app.window.search_box.emit("activate")
    app.until(lambda: len(asked) == 2, 1.5, what="a second try")
    app.pump(0.3)
    app.api.catalogue.search = working
    app.press("Try again", "#main")
    app.wait("!!T.one('#main .top-result')")


@pytest.fixture
def slow(app):
    """An app in which searching takes as long as the test wants."""
    answer, asked, working = threading.Event(), [], app.api.catalogue.search

    def search(query):
        asked.append(query)
        answer.wait(8)
        return {**working(query), "top": {"type": "album", "id": "MPREb_x", "title": f"Found {query}", "artists": [], "thumb": None, "year": None, "kind": "Album"}}
    app.api.catalogue.search = search
    app.answer, app.asked = answer.set, asked
    yield app
    answer.set()


def test_enter_while_it_is_on_its_way(slow):
    slow.search("daft")
    slow.until(lambda: slow.asked == ["daft"], what="the question")
    slow.window.search_box.emit("activate")
    slow.pump(0.2)
    slow.answer()
    slow.wait("T.one('#main .top-result .title')?.innerText === 'Found daft'")
    assert slow.asked == ["daft"], "once is enough"
    slow.search("daft punk")
    slow.until(lambda: slow.asked == ["daft", "daft punk"], what="the next question")
    slow.window.search_box.emit("activate")
    slow.wait("T.one('#main .top-result .title')?.innerText === 'Found daft punk'")


def test_a_letter_that_is_taken_back_changes_nothing(slow):
    slow.answer()
    slow.search("daft")
    slow.wait("T.one('#main .top-result .title')?.innerText === 'Found daft'")
    slow.window.page.tell({"type": "search", "text": "daftx", "now": False})
    slow.pump(0.2)
    slow.window.page.tell({"type": "search", "text": "daft", "now": False})
    slow.pump(0.8)
    assert slow.asked == ["daft"]
    assert slow.js("T.one('#main .top-result .title').innerText") == "Found daft"
    assert "daft punk get lucky" in slow.texts("#main .ideas-row .chip")


def test_a_new_search_does_not_begin_with_the_last_one(slow):
    slow.answer()
    slow.search("daft")
    slow.wait("T.one('#main .top-result .title')?.innerText === 'Found daft'")
    slow.search("")
    slow.wait("!!T.one('#main .mood')")
    slow.api.catalogue.search = lambda query: threading.Event().wait(3)
    slow.search("queen", enter=True)
    slow.wait("T.one('#main .outlines')?.getAttribute('aria-label') === 'Searching'")
    assert not slow.js("!!T.one('#main .top-result')")


def test_enter_does_not_ask_again_for_what_is_there(app):
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    asked, app.api.catalogue.search = [], lambda query: asked.append(query)
    app.window.search_box.emit("activate")
    app.pump(0.3)
    assert asked == [] and app.js("!!T.one('#main .top-result')")


def test_coming_back_finds_the_results_as_they_were(app):
    app.search("daft punk", enter=True)
    app.press("Albums", "#main .tabs")
    app.wait("T.texts('#main .grid .title').includes('Discovery')")
    app.js("T.all('#main .grid .card').find((c) => T.one('.title', c).innerText === 'Discovery').click()")
    app.wait("!!T.one('#main .head')")
    app.until(lambda: app.window.search_box.get_text() == "", what="an empty box")
    app.window.page.tell({"type": "back"})
    app.wait("T.texts('#main .grid .title').includes('Discovery')")
    app.until(lambda: app.window.search_box.get_text() == "daft punk", what="the search to be back")


def test_searches_are_remembered_and_can_be_forgotten(app):
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    app.search("")
    app.wait("T.texts('#main .recent-searches .chip').some((t) => t.includes('daft punk'))")
    app.press("Forget daft punk", "#main")
    app.wait("!T.one('#main .recent-searches')")
    app.until(lambda: app.library.get("searches") == [], what="it to be forgotten")


def test_an_empty_search_offers_moods(app):
    app.go("search")
    app.wait("T.texts('#main .mood').includes('Chill')")


def test_a_pasted_playlist_link_opens_the_playlist(app):
    app.search("https://music.youtube.com/playlist?list=PLabc")
    app.wait("T.one('#main h1')?.innerText.startsWith('Daft punk /Moby')")


def test_a_pasted_song_link_shows_the_song(app):
    app.search("https://youtu.be/4D7u5KF7SP8")
    app.wait("T.one('#main .top-result .title')?.innerText === 'Night Drive'")


@pytest.mark.parametrize("kind, noun", [("PODCAST_EPISODE", "episode"), ("OMV", "video"), ("ATV", "song")])
def test_a_link_says_what_is_behind_it(driver, kind, noun):
    answer = {"queue": [made_up.panel_row("linked00001", "Owls", kind=f"MUSIC_VIDEO_TYPE_{kind}")]}
    driver.pages.answers.insert(0, (lambda endpoint, body, token: endpoint == "next" and body.get("videoId") == "linked00001", lambda: answer))
    app = driver.open()
    app.search("https://youtu.be/linked00001")
    app.wait(f"T.one('#main h2')?.innerText === 'The {noun} behind that link'")
    assert app.js("T.one('#main .top-result .under').innerText").startswith(noun.capitalize())


def test_a_link_to_a_song_that_is_gone(driver):
    driver.pages.answers.insert(0, (lambda endpoint, body, token: endpoint == "next" and body.get("videoId") == "gone0000001", lambda: {"queue": []}))
    app = driver.open()
    app.search("https://youtu.be/gone0000001")
    app.wait("T.one('#main .empty h2')?.innerText === \"That song isn't available\"")


def test_the_song_behind_a_link_has_room_beside_the_player(app):
    app.search("https://youtu.be/4D7u5KF7SP8")
    app.wait("!!T.one('#main .top-result')")
    app.js("T.one('#main .top-result .play').click()")
    app.wait("!!T.one('#now')")
    heading, card = app.js("['h2', '.top-result'].map((s) => T.one('#main ' + s).getBoundingClientRect())")
    assert heading["height"] < 40, "on one line"
    assert card["width"] == 460


def test_a_link_to_spotify_itself_explains_how_to_bring_a_playlist(app):
    app.search("https://open.spotify.com/collection/tracks")
    app.at("import")
    app.wait("T.one('#main').innerText.includes('Spotify') && !!T.named('Choose a file', '#main')")


@pytest.mark.parametrize("link", [f"https://open.spotify.com/track/{'c' * 22}?si=0123456789abcdef", f"spotify:track:{'c' * 22}"])
def test_a_song_on_spotify_shows_the_same_song(app, link):
    app.search(link)
    app.wait("T.one('#main .top-result .title')?.innerText === 'Around the World'")


def test_an_album_and_an_artist_on_spotify_open_here(app):
    app.search(f"https://open.spotify.com/intl-de/album/{'d' * 22}")
    app.at("album")
    app.search(f"https://open.spotify.com/artist/{'e' * 22}")
    app.at("artist")


def test_something_on_spotify_that_is_not_here(app):
    app.spotify.pages[f"album/{'f' * 22}"] = {"type": "album", "title": "Unheard of", "by": "Nobody", "cut": False, "songs": []}
    app.search(f"https://open.spotify.com/album/{'f' * 22}")
    app.wait("T.one('#main').innerText.includes('“Unheard of” by Nobody wasn')")


def test_music_on_this_computer_is_found_too(driver, songs):
    mine = {**songs[1], "id": "local:0011223344556677", "source": "local", "title": "Daft tape", "added": 1}
    driver.local.tracks = lambda: [mine]
    driver.library.create_playlist("Daft favourites", songs[:2])
    app = driver.open()
    app.search("daft", enter=True)
    app.wait("T.texts('#main .shelf h2').includes('Yours')")
    found = app.js("T.all('#main .shelf').find((s) => T.one('h2', s).innerText === 'Yours').innerText")
    assert "Daft tape" in found and "Daft favourites" in found


def test_numbers_that_are_long_out_of_date_are_left_out(driver):
    # they were written down on the day when it was saved
    driver.library.save({"type": "artist", "id": "UC1", "title": "Daft Trio", "subtitle": "4M monthly audience"}, True)
    driver.library.save({"type": "playlist", "id": "PL1", "title": "Daft mix", "author": "Ada", "subtitle": "Ada • 6M views"}, True)
    driver.library.save({"type": "playlist", "id": "PL2", "title": "Daft and others", "author": "", "subtitle": "Mob, The Bells"}, True)
    app = driver.open()
    app.search("daft", enter=True)
    app.wait("T.texts('#main .shelf h2').includes('Yours')")
    own = "T.all('#main .shelf').find((s) => T.one('h2', s).innerText === 'Yours')"
    kept = dict(app.js(f"T.all('.card', {own}).map((card) => ['.title', '.under'].map((part) => T.one(part, card).innerText))"))
    assert kept == {"Daft Trio": "Artist", "Daft mix": "Ada", "Daft and others": "Mob, The Bells"}
    app.go("library")
    app.wait("T.texts('#main .grid .card .title').includes('Daft mix')")
    assert kept.items() <= dict(app.js("T.all('#main .grid .card').map((card) => ['.title', '.under'].map((part) => T.one(part, card).innerText))")).items()


def test_what_is_ones_own_is_found_without_a_connection_too(driver, songs):
    driver.local.tracks = lambda: [{**songs[1], "id": "local:0011223344556677", "source": "local", "title": "Daft tape", "added": 1}]
    driver.library.create_playlist("Daft favourites", songs[:2])
    app = driver.open()
    working = app.api.catalogue.search

    def away(query):
        raise Unreachable("Can't reach YouTube Music")
    app.api.catalogue.search = away
    app.search("daft", enter=True)
    app.wait("!!T.named('Try again', '#main')")
    assert app.texts("#main .shelf h2") == ["Yours"]
    assert {"Daft tape", "Daft favourites"} <= set(app.texts("#main .shelf .title"))
    app.search("zzzz", enter=True)
    app.wait("!!T.named('Try again', '#main') && !T.one('#main .shelf')")
    app.search("daft", enter=True)
    app.wait("!!T.named('Try again', '#main') && !!T.one('#main .shelf')")
    app.api.catalogue.search = working
    app.window.page.tell({"type": "online"})
    app.wait("!!T.one('#main .top-result')")
    assert app.js("T.named('Try again', '#main')") is None and "Yours" in app.texts("#main .shelf h2")


@pytest.mark.parametrize("width", [480, 700, 1300])
def test_no_line_of_a_message_has_a_single_word(driver, width):
    app = driver.open(size=(width, 800))

    def away(query):
        raise Unreachable("Can't reach YouTube Music")
    app.api.catalogue.search = away
    app.search("daft", enter=True)
    app.wait("!!T.one('#main .empty p')")
    lines = app.js("""(() => {
        const range = document.createRange(), lines = {};
        range.selectNodeContents(T.one('#main .empty p'));
        for (const { top, width } of range.getClientRects()) lines[top] = (lines[top] ?? 0) + width;
        return Object.values(lines);
    })()""")
    assert min(lines) > max(lines) / 2, lines


def test_nothing_found_says_so(app):
    app.api.catalogue.search = lambda query: {"top": None, "songs": [], "videos": [], "albums": [], "artists": [], "playlists": [], "podcasts": [], "episodes": []}
    app.search("zzzzqqq", enter=True)
    app.wait("T.one('#main .empty')?.innerText.includes('zzzzqqq')")


def test_an_older_search_never_replaces_a_newer_one(app):
    import threading
    slow, answered = threading.Event(), []
    real = app.api.catalogue.search

    def search(query):
        if query == "slow":
            slow.wait(5)
        answered.append(query)
        return {**real(query), "top": {"type": "album", "id": "MPREb_x", "title": f"Found {query}", "artists": [], "thumb": None, "year": None, "kind": "Album"}}
    app.api.catalogue.search = search
    app.search("slow", enter=True)
    app.pump(0.2)
    app.search("fast", enter=True)
    app.wait("T.one('#main .top-result .title')?.innerText === 'Found fast'")
    slow.set()
    app.until(lambda: "slow" in answered, what="the slow answer")
    app.pump(0.2)
    assert app.js("T.one('#main .top-result .title').innerText") == "Found fast"


def test_escape_empties_the_box_and_goes_back(app):
    app.at("home")
    app.search("daft punk", enter=True)
    app.wait("!!T.one('#main .top-result')")
    app.window.search_box.emit("stop-search")
    app.at("home")
    assert app.window.search_box.get_text() == ""


def text(value):
    return json.dumps(value)


def test_suggestions_keep_their_distance(driver):
    """From the edge above them, and from the tabs beneath."""
    app = driver.open()
    app.search("daft punk", enter=True)
    app.wait("T.all('#main .ideas-row .chip').length > 0 && !!T.one('#main .tabs')")
    edge, top, bottom, tabs = app.js("""[T.one('#main').getBoundingClientRect().top, T.one('#main .ideas-row .chip').getBoundingClientRect().top,
        T.one('#main .ideas-row .chip').getBoundingClientRect().bottom, T.one('#main [role=tab]').getBoundingClientRect().top]""")
    assert top - edge >= 16 and tabs - bottom >= 12
