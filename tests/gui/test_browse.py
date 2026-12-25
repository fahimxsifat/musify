"""Artists, moods, charts, new releases, and the pages that shelves lead to."""

import re
import threading

import pytest

from musify.ytmusic import CatalogueError

DAFT = "UCRr1xG_2WIDs18a6cIiCxeA"


def test_where_nobody_says_how_long_songs_are_their_titles_have_the_room(app):
    cells = "['.c-title', '.c-plays', '.c-length', '.heart', '.icon-button:not(.heart)', ''].map((part) => document.querySelector(`#main .row ${part}`).getBoundingClientRect())"
    app.go("artist", DAFT)
    app.wait("T.all('#main .row').length === 5")
    title, plays, end, heart, more, row = app.js(cells)
    assert end["width"] <= 80 and end["left"] <= heart["left"] and heart["right"] <= more["left"] and more["right"] <= end["right"]
    assert title["width"] + plays["width"] > row["width"] - 170
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.wait("T.all('#main .row').length > 5")
    assert app.js(cells)[2]["width"] > 100, "an album does say it"


def test_an_artist(app):
    app.go("artist", DAFT)
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk'")
    assert "75.7M monthly audience" in app.js("T.one('#main .head').innerText")
    assert "=w1600-h640-p" in app.js("document.querySelector('#main .head.banner .backdrop').src")
    assert app.js("!T.one('#main .head .cover')"), "the wide picture is enough"
    assert app.js("T.all('#main .popular .row').length") == 5
    heads = app.texts("#main .shelf h2")
    for part in ("Albums", "Singles & EPs", "Videos", "Fans might also like"):
        assert part in heads
    assert "electronic music duo" in app.js("T.one('#main .about').innerText")
    about = app.texts("#main .shelf .card.album .under")
    assert "Album • 2013" in about and not any("Daft Punk" in text for text in about), "whose they are goes without saying"


def test_an_artist_whose_wide_picture_is_missing_gets_a_round_one(app):
    app.go("artist", DAFT)
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk'")
    app.js("document.querySelector('#main .backdrop').dispatchEvent(new Event('error'))")
    app.wait("!!T.one('#main .head .cover.artist') && !document.querySelector('#main :is(.banner, .backdrop)')")


def test_playing_an_artist(app):
    app.go("artist", DAFT)
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar') && !!T.named('Pause', '#main .head')")
    app.wait("T.texts('#now .queue-heading').some((line) => line.includes('Next from Daft Punk'))")


def test_following_an_artist(app):
    app.go("artist", DAFT)
    app.press("Follow", "#main .head")
    app.wait("T.texts('#library .item .title').includes('Daft Punk') && !!T.named('Unfollow', '#main .head')")


def test_the_name_of_a_shelf_leads_to_all_of_it(app):
    app.go("artist", DAFT)
    app.press("Albums", "#main .shelf")
    app.wait("T.one('#main h1')?.innerText === 'Albums' && T.all('#main .grid .card').length === 7")


def test_moods_lead_to_playlists(app):
    app.go("moods")
    app.wait("T.all('#main .mood').length > 10")
    for theme in ("light", "dark"):
        app.api.call("setSetting", ["theme", theme])
        app.wait(f"document.documentElement.dataset.theme === '{theme}'")
        assert app.js("new Set(T.all('#main .mood').map((m) => getComputedStyle(m).backgroundColor)).size") > 5, "each with its colour"
        weak = app.js("T.all('#main .mood').map((m) => [m.innerText, T.contrast(m)]).filter(([, c]) => c < 7)")
        assert weak == [], "and its name easy to read"
    app.press("Chill", "#main")
    app.wait("T.one('#main h1')?.innerText === 'Chill' && T.texts('#main .shelf h2').includes('Classic hits')")


def test_charts_and_new_releases(app):
    app.go("charts")
    app.wait("T.texts('#main .shelf h2').includes('Top albums')")
    app.go("new")
    app.wait("T.one('#main h1')?.innerText === 'New releases' && T.texts('#main .shelf h2').includes('Music videos')")


def test_shelves_move_sideways(app):
    app.go("artist", DAFT)
    app.wait("T.all('#main .shelf .card').length > 10")
    strip = "T.one('#main .shelf .strip')"
    app.js("T.press('Scroll on', '#main .shelf')")
    app.wait(f"{strip}.scrollLeft > 100")
    app.js("T.press('Scroll back', '#main .shelf')")
    app.wait(f"{strip}.scrollLeft < 5")


def test_pages_stay_ready_for_a_while_but_not_for_ever(app):
    for n in range(14):
        app.go("artist", f"UCnumber{n}")
        app.wait("T.one('#main h1')?.innerText === 'Daft Punk'")
    asked = len(app.pages.calls)
    app.window.page.tell({"type": "back"})
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk'")
    assert len(app.pages.calls) == asked, "the last page is still there"
    for _ in range(12):
        app.window.page.tell({"type": "back"})
        app.pump(0.03)
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk' && T.all('#main .row').length === 5")


def test_a_fault_in_the_program_is_told_in_plain_words(app):
    app.go("nowhere")
    app.wait("T.one('#main').innerText.includes('Something went wrong')")
    assert "VIEWS" not in app.js("T.one('#main').innerText")


def test_a_first_shelf_without_a_name_leaves_no_gap(app):
    app.go("new")
    app.wait("T.all('#main .shelf').length > 1")
    assert not app.js("T.one('#main .shelf').querySelector('h2')")
    app.wait("T.one('#main .strip').getBoundingClientRect().top - T.one('#main .simple-head').getBoundingClientRect().bottom < 40")


def test_an_album_that_is_gone_is_not_called_a_bad_connection(app):
    def gone(*_):
        raise CatalogueError("That album isn't available")
    app.api.catalogue.album = gone
    app.go("album", "MPREb_gone")
    app.wait("T.one('#main .empty')?.innerText.includes(\"That album isn't available\")")
    assert "Songs on this computer" not in app.js("T.one('#main .empty').innerText")


# ---- the colour of a page, which comes from its cover

def colour_of(app):
    """What the page is washed in, as (red, green, blue), or None."""
    found = re.findall(r"[\d.]+", app.js("getComputedStyle(T.one('#main .page')).getPropertyValue('--tint')"))
    return tuple(map(float, found[:3])) if len(found) == 3 else None


def test_the_top_of_a_page_has_the_colour_of_its_cover(driver, red_record):
    app = driver.open()
    app.go("playlist", driver.library.create_playlist("Mine", [red_record]))
    app.until(lambda: colour_of(app), what="the colour")
    light = colour_of(app)
    assert light[0] > light[1] * 1.3 and light[0] > light[2] * 1.3, "red like the cover"
    app.api.call("setSetting", ["theme", "dark"])
    app.until(lambda: colour_of(app) != light, what="the darker colour of the other theme")
    app.pump(0.5)  # it changes gently
    dark = colour_of(app)
    assert dark[0] > dark[1] * 1.8 and sum(dark) < sum(light), "still red"


def test_a_page_without_a_cover_has_no_colour_of_another(driver, red_record, songs):
    app = driver.open()
    red, plain = (driver.library.create_playlist(name, tracks) for name, tracks in (("Mine", [red_record]), ("Plain", songs)))
    app.go("playlist", red)
    app.until(lambda: colour_of(app), what="the colour")
    app.go("playlist", plain)
    app.wait("T.one('#main h1')?.innerText === 'Plain'")
    app.pump(0.3)
    assert colour_of(app) is None


COLUMN = 24  # pixels from the edge of the panel to everything on a page


@pytest.mark.parametrize("place, parts", [
    (("home",), ["h1", ".quick", ".strip.cards .cover", ".strip.tracks .cover", ".shelf h2"]),
    (("playlist", "PLx"), [".head .cover"]),
    (("artist", DAFT), [".head h1", ".popular h2", ".strip .cover", ".shelf h2", ".about"]),
    (("moods",), ["h1", ".moods h2", ".mood"]),
    (("charts",), ["h1", ".strip .cover", ".shelf h2"]),
])
def test_everything_on_a_page_begins_at_the_same_line(app, place, parts):
    app.go(*place)
    app.at(place[0])
    app.wait(f"{parts!r}.every((part) => !!T.one('#main ' + part))")
    left = app.js("T.one('#main').getBoundingClientRect().left")
    starts = app.js(f"{parts!r}.map((part) => T.one('#main ' + part).getBoundingClientRect().left)")
    assert dict(zip(parts, [start - left for start in starts])) == dict.fromkeys(parts, COLUMN)


def test_covers_come_in_gently_and_only_once(driver, red_record):
    app = driver.open()
    mine, other = (driver.library.create_playlist(name, tracks) for name, tracks in (("Mine", [red_record]), ("Empty", [])))
    app.js("""(window.first = [], new MutationObserver((news) => {
        for (const { addedNodes } of news) for (const node of addedNodes) for (const img of node.querySelectorAll?.('.head .cover img') || []) first.push(getComputedStyle(img).opacity);
    }).observe(document.getElementById('main'), { childList: true, subtree: true }), 1)""")
    picture = "T.one('#main .head .cover img')"
    app.go("playlist", mine)
    app.wait(f"{picture} && getComputedStyle({picture}).opacity === '1'")
    assert set(app.js("first")) == {"0"}, "it comes in once it has arrived"
    app.go("playlist", other)
    app.wait("T.one('#main h1')?.innerText === 'Empty'")
    app.js("first.length = 0")
    app.go("playlist", mine)
    app.wait("T.one('#main h1')?.innerText === 'Mine' && first.length")
    assert set(app.js("first")) == {"1"}, "and is there at once from then on"


@pytest.mark.parametrize("place, parts", [
    (("album", "MPREb_x"), {".cover": "#main .head .cover", ".line.large": "#main .head h1", ".list .line": "#main .row .title"}),
    (("playlist", "PLx"), {".cover": "#main .head .cover", ".list i.cover": "#main .row .cover"}),
    (("artist", DAFT), {".line.large": "#main .head h1", ".list i.cover": "#main .row .cover"}),
    (("charts",), {".line.name": "#main h1", ".cards i.cover": "#main .card .cover"}),
    (("moods",), {".line.name": "#main h1", ".tiles i": "#main .mood"}),
    (("home",), {".cards i.cover": "#main .strip.cards .cover"}),
])
def test_a_page_that_takes_long_shows_its_outlines(app, place, parts):
    """They stand where the real things will be, so nothing jumps when those arrive."""
    app.go("import")
    app.at("import")
    answer, working = threading.Event(), app.api.catalogue._call
    app.api.catalogue._call = lambda *asked: (answer.wait(10), working(*asked))[1]
    app.go(*place)
    app.wait("!!T.one('#main .outlines')")
    assert app.js("T.one('#main .outlines').getAttribute('aria-label')") == "Loading"
    spot = "((box) => [box.left, box.top, box.width].map(Math.round))"
    before = {name: app.js(f"{spot}(T.one('#main .outlines {name}').getBoundingClientRect())") for name in parts}
    answer.set()
    app.wait(f"!T.one('#main .outlines') && {list(parts.values())!r}.every((part) => !!T.one(part))")
    for name, real in parts.items():
        after = app.js(f"{spot}(T.one({real!r}).getBoundingClientRect())")
        assert abs(before[name][0] - after[0]) <= 2, f"{name}: from the left {before[name]} {after}"
        if name.endswith("cover"):
            assert abs(before[name][2] - after[2]) <= 2, f"{name}: width {before[name]} {after}"
