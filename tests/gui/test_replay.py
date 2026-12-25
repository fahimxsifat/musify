"""What somebody listened to, as numbers, as a story and as a picture to share."""

import pytest

from tests.gui.test_yours import heard

NOW = "T.one('#main .story h1')?.innerText"


def label(app, chart="#main .day-chart"):
    return app.js(f"T.one('{chart} .reading')?.innerText")


# ---- on the page

def test_when_music_was_played(listened):
    app = listened.open()
    app.go("history", "top")
    app.wait("T.texts('#main .habits h2').includes('When you listen')")
    assert "Evenings are your time" in app.js("T.one('#main .habits').innerText")
    assert app.js("T.all('#main .day-chart .hour').length") == 24
    assert label(app) == "5 songs, 9 PM to 10 PM", "the fullest hour is read out"
    app.js("T.pointer(T.all('#main .day-chart .hour')[8], 'pointerenter')")
    app.wait("T.one('#main .day-chart .reading').innerText === '1 song, 8 AM to 9 AM'")
    app.js("T.pointer(T.one('#main .day-chart'), 'pointerleave')")
    app.wait("T.one('#main .day-chart .reading').innerText.startsWith('5 songs')")
    heights = app.js("T.all('#main .day-chart .hour i').map((bar) => Math.round(bar.getBoundingClientRect().height))")
    assert heights[21] == max(heights) > 60 and heights[3] <= 2 and abs(heights[20] - heights[21] * 2 / 5) <= 2
    assert heard(app, "Biggest day") == "December 4"


def test_the_hours_can_be_read_with_the_keyboard(listened):
    app = listened.open()
    app.go("history", "top")
    app.wait("!!T.one('#main .day-chart')")
    app.js("T.one('#main .day-chart').focus()")
    app.js("T.key('ArrowRight')")
    app.wait("T.one('#main .day-chart .reading').innerText === '1 song, 10 PM to 11 PM'")
    for _ in range(2):
        app.js("T.key('ArrowRight')")
    app.wait("T.one('#main .day-chart .reading').innerText === '1 song, 12 AM to 1 AM'")
    app.js("T.key('ArrowLeft')")
    app.wait("T.one('#main .day-chart .reading').innerText === 'No songs, 11 PM to 12 AM'")


def test_the_reading_stays_inside_the_chart(listened):
    app = listened.open()
    app.go("history", "top")
    app.wait("!!T.one('#main .day-chart')")
    for hour in (0, 12, 23):
        app.js(f"T.pointer(T.all('#main .day-chart .hour')[{hour}], 'pointerenter')")
        assert app.js("((chart, text) => text.left >= chart.left - 1 && text.right <= chart.right + 1)("
                      "T.one('#main .day-chart').getBoundingClientRect(), T.one('#main .reading').getBoundingClientRect())"), hour


def test_genres_are_shown_when_they_are_known(listened, genres):
    app = listened.open()
    app.go("history", "top")
    app.wait("T.all('#main .genres li').length === 4")
    assert app.js("T.all('#main .genres li').map((one) => one.innerText.replace(/\\s+/g, ' ').trim())") == [
        "Pop 54%", "Contemporary R&B 17%", "Jazz 17%", "K-pop 13%"]
    widths = app.js("T.all('#main .genres i').map((bar) => bar.getBoundingClientRect().width)")
    assert widths == sorted(widths, reverse=True) and widths[3] > 8
    assert app.texts("#main .habits .quiet-text")[1] == "According to MusicBrainz"


def test_genres_that_nobody_knows_leave_no_gap(listened):
    app = listened.open()
    app.go("history", "top")
    app.wait("!!T.one('#main .day-chart')")
    app.until(lambda: listened.web.asked, what="MusicBrainz to be asked")
    app.pump(0.2)
    assert app.texts("#main .habits h2") == ["When you listen"]


def test_years_can_be_chosen(listened):
    app = listened.open()
    app.go("history", "top")
    app.wait("T.all('#main .periods .chip').length > 0")
    assert app.texts("#main .periods .chip") == ["Last 7 days", "Last 4 weeks", "Last 6 months", "2026", "All time"]
    app.press("2026", "#main .periods")
    app.wait("T.named('2026', '#main .periods').ariaPressed === 'true'")
    assert heard(app, "Songs played") == "12"


def test_a_few_songs_make_no_habit(driver, songs):
    for song in songs[:9]:
        driver.library.record_play(song, None)
    app = driver.open()
    app.go("history", "top")
    app.wait("!!T.one('#main .fact')")
    assert app.js("!T.one('#main .habits') && !T.named('Open your replay', '#main')")


# ---- as a story

def test_the_story(listened, genres):
    app = listened.open()
    app.go("history", "top")
    app.wait("!!T.named('Open your replay', '#main')")
    app.press("Open your replay", "#main")
    app.wait(f"{NOW} === 'Last 4 weeks'")
    text = app.js("T.one('#main .story').innerText")
    assert "20 min of music\n12 songs played • 5 different ones • by 3 artists" in text
    assert app.js("!T.named('Previous card', '#main')"), "there is nothing before it"
    seen = []
    for _ in range(4):
        app.press("Next card", "#main")
        app.wait(f"{NOW} !== {seen[-1]!r}" if seen else f"{NOW} !== 'Last 4 weeks'")
        seen.append(app.js(NOW))
    assert seen == ["Song 1", "Artist 1", "Evenings are your time", "Pop"]
    app.press("Next card", "#main")
    app.wait("!!T.one('#main .story canvas')")
    assert app.js("!T.named('Next card', '#main')"), "there is nothing after it"
    app.press("Previous card", "#main")
    app.wait(f"{NOW} === 'Pop'")
    assert app.js("T.all('#main .story-marks button').map((mark) => mark.ariaCurrent)") == [None, None, None, None, "step", None]
    app.js("T.all('#main .story-marks button')[1].click()")
    app.wait(f"{NOW} === 'Song 1'")
    app.press("Close", "#main .story")
    app.wait("T.one('#main h1')?.innerText === 'Your listening'")


def test_the_story_moves_on_with_a_click_or_the_arrow_keys(listened):
    app = listened.open()
    app.go("history", "top")
    app.go("replay", "28")
    app.wait(f"{NOW} === 'Last 4 weeks'")
    app.js("T.one('#main .story-card').click()")
    app.wait(f"{NOW} === 'Song 1'")
    app.js("T.key('ArrowRight', document.body)")
    app.wait(f"{NOW} === 'Artist 1'")
    app.js("T.key('ArrowLeft', document.body)")
    app.wait(f"{NOW} === 'Song 1'")
    app.js("T.key('Escape', document.body)")
    app.wait("T.one('#main h1')?.innerText === 'Your listening'")


def test_the_best_ones_and_those_after_them(listened):
    app = listened.open()
    app.go("replay", "28")
    app.wait(f"{NOW} === 'Last 4 weeks'")
    app.press("Next card", "#main")
    app.wait(f"{NOW} === 'Song 1'")
    assert app.texts("#main .story .best-after .title") == ["Song 2", "Song 3", "Song 5", "Song 4"]
    assert "5 plays" in app.js("T.one('#main .story').innerText")
    app.press("Play Song 1", "#main .story")
    app.wait("T.one('#bar .title')?.innerText === 'Song 1'")
    app.press("Next card", "#main")
    app.wait(f"{NOW} === 'Artist 1'")
    app.press("Artist 1", "#main .story h1")
    app.wait("T.one('#main .page').dataset.place === 'artist'")


def test_the_biggest_day_is_part_of_the_story(listened):
    app = listened.open()
    app.go("replay", "2026")
    app.wait(f"{NOW} === '2026'")
    app.js("T.all('#main .story-marks button')[3].click()")
    app.wait(f"{NOW} === 'Evenings are your time'")
    assert "Your biggest day was Friday, December 4, with 8 songs." in app.js("T.one('#main .story').innerText")
    assert label(app, "#main .story .day-chart") == "5 songs, 9 PM to 10 PM"


def test_genres_that_come_late_join_the_story(listened):
    known = {"name": "Artist 1", "tags": [{"name": "pop", "count": 3}]}
    listened.web.answers = [(200, {"artists": [known]})]
    app = listened.open()
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length === 6")
    app.js("T.all('#main .story-marks button')[4].click()")
    app.wait(f"{NOW} === 'Pop'")


def test_the_cards_have_the_colours_of_the_music(driver, record):
    for name, colour, times in (("Red", 0xc81e14, 6), ("Blue", 0x1432c8, 5), ("Green", 0x14a028, 4)):
        track = record(name, colour)
        for _ in range(times):
            driver.library.record_play(track, None)
    driver.library.keep_genres("Band", {"pop": 1})
    app = driver.open()
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length === 6")
    app.pump(0.8)
    tint = "getComputedStyle(T.one('#main .page')).getPropertyValue('--tint')"
    seen = [app.js(tint)]
    for card in range(1, 6):
        app.js(f"T.all('#main .story-marks button')[{card}].click()")
        app.pump(0.8)
        seen.append(app.js(tint))
        assert app.js("T.contrast(T.one('#main .story h1'))") >= 4.5
    assert all(one != next for one, next in zip(seen, seen[1:])), seen
    assert len(set(seen)) == 4, "three covers, and the last card has the colour of the page"


def test_the_artist_you_played_most_can_be_heard(driver, record):
    """Also one without a page, whose music is on this computer."""
    track = record("Red", 0xc81e14)
    for _ in range(10):
        driver.library.record_play(track, None)
    app = driver.open()
    app.go("history", "top")
    app.wait("T.texts('#main .shelf h2').join() === 'Albums'")
    app.go("replay", "28")
    app.wait(f"{NOW} === 'Last 4 weeks'")
    assert "always the same one" in app.js("T.one('#main .story').innerText")
    for card in ("Red tune", "Band"):
        app.press("Next card", "#main")
        app.wait(f"{NOW} === {card!r}")
    app.press("Play Band", "#main .story")
    app.wait("T.one('#bar .title')?.innerText === 'Red tune'")


def test_a_replay_that_is_still_too_short(driver, songs):
    driver.library.record_play(songs[0], None)
    app = driver.open()
    app.go("replay", "28")
    app.wait("T.one('#main .empty')?.innerText.includes('a few more songs')")


# ---- as a picture

def test_the_picture_has_the_letters_of_the_page(listened):
    """Titles in every script look as good there as here."""
    app = listened.open()
    app.js("""(window.fonts = new Set(), CanvasRenderingContext2D.prototype.fillText = new Proxy(CanvasRenderingContext2D.prototype.fillText, {
        apply(draw, pen, given) { fonts.add(pen.font.replace(/^.*?px /, '')); return Reflect.apply(draw, pen, given); } }), 1)""")
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length > 2")
    app.js("T.all('#main .story-marks button').at(-1).click()")
    app.wait("!!T.one('#main .story-picture canvas')")
    assert app.js("[...fonts]") == [app.js("Object.assign(document.createElement('canvas').getContext('2d'), { font: `9px ${getComputedStyle(document.body).fontFamily}` }).font.slice(4)")]


def test_the_picture_to_share(listened, genres, tmp_path):
    app = listened.open()
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length === 6")
    app.js("T.all('#main .story-marks button')[5].click()")
    app.wait("!!T.one('#main .story canvas')")
    assert app.js("(({ width, height }) => [width, height])(T.one('#main .story canvas'))") == [1080, 1350]
    assert "My last 4 weeks" in app.js("T.one('#main .story canvas').ariaLabel")
    saved = {}
    app.window.choose_picture_place = lambda name, picture: saved.update({name: picture})
    app.press("Save the picture", "#main .story")
    app.until(lambda: saved, what="the picture")
    assert saved["My last 4 weeks.png"][:8] == b"\x89PNG\r\n\x1a\n"
    app.press("Copy", "#main .story")
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Picture copied'))")
    app.until(lambda: app.window.get_clipboard().get_formats().contain_mime_type("image/png"), what="a picture that other programs can paste")


@pytest.mark.parametrize("size", [(420, 600), (1000, 620)])
def test_a_long_name_stays_whole(listened, size):
    listened.library._db.execute("UPDATE tracks SET data = replace(data, 'Artist 1', 'Fahrradreparaturwerkstatt')")
    app = listened.open(size=size)
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length > 2")
    app.js("T.all('#main .story-marks button')[2].click()")
    app.wait(f"{NOW} === 'Fahrradreparaturwerkstatt'")
    assert app.js("T.cramped(['Fahrradreparaturwerkstatt'], T.one('#main .headline'))") == []


@pytest.mark.parametrize("size", [(420, 600), (700, 460), (1000, 620), (1400, 860)])
def test_every_card_fits(listened, genres, size):
    listened.library._db.execute("UPDATE tracks SET data = replace(data, 'Song ', 'A song with a name that goes on and on and on ')")
    app = listened.open(size=size)
    app.go("replay", "28")
    app.wait("T.all('#main .story-marks button').length === 6")
    for card in range(6):
        app.js(f"T.all('#main .story-marks button')[{card}].click()")
        app.pump(0.35)
        room, need = app.js("((c) => [c.clientWidth, c.scrollWidth])(T.one('#main .story-card'))")
        assert need <= room, card
        assert app.js("getComputedStyle(T.one('#main .story-card')).borderBottomWidth") == "0px", card
        assert app.js("T.one('#main .story-top').getBoundingClientRect().right <= T.one('#main').getBoundingClientRect().right"), card
        assert app.js("((c) => c.firstElementChild.getBoundingClientRect().top >= c.getBoundingClientRect().top)(T.one('#main .story-card'))"), card
        assert app.js("((page, card) => card.bottom <= page.bottom + 1 && card.top >= page.top)("
                      "T.one('#main').getBoundingClientRect(), T.one('#main .story-card').getBoundingClientRect())"), card
