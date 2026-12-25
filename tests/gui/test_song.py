"""The page about one song: what is known about it, its best part, and what people write."""

import pathlib
import shutil

import pytest
from gi.repository import Gtk

from musify.ytmusic import CatalogueError
from tests import made_up
from tests.gui.test_lists import open_mine, row

SONG, VIDEO = "night000001", "video000001"
LATEST = "FakeYouTube.log.at(-1)"
FACTS = "Object.fromEntries(T.all('#main .fact').map((f) => [T.one('.label', f).innerText, T.one('.value', f).innerText]))"


@pytest.fixture
def page(app):
    app.go("song", SONG)
    app.wait("T.all('#main .fact').length > 0")
    return app


def answer(driver, endpoint, reply):
    """Puts another answer in place of the usual one."""
    driver.pages.answers.insert(0, (lambda asked, body, token: asked == endpoint and not token, reply))


def test_everything_about_a_song(page):
    assert page.texts("#main h1") == ["Night Drive"]
    assert page.texts("#main .head .kind") == ["Song"]
    assert page.js("T.one('#main .head .meta').innerText.split('\\n').filter(Boolean)") == ["Ann", "3:20"]
    assert page.js(FACTS) == {"Plays": "363M", "Likes": "3.4M", "Released": "May 20, 2013"}
    assert page.js("T.one('#main .fact .value').title") == "363,198,095"
    assert page.texts("#main .credits .title") == ["Ann Example", "Tyler, The Baker", "Ben Example", "Cleo Example", "Dee Example"]
    assert page.texts("#main .credits .under")[:2] == ["Vocal, Lyricist, Composer", "Performer"]
    assert "℗ 2013 Small Label" in page.js("T.one('#main .rights').innerText")
    assert page.texts("#main .shelf h2") == ["You might also like", "Other performances"]
    assert "Ann Example was made up" in page.js("T.one('#main .about').innerText")


@pytest.mark.parametrize("width", [380, 700, 1400])
def test_a_cover_that_is_missing_has_a_whole_sign_in_its_place(driver, width):
    app = driver.open(size=(width, 800))
    app.go("song", SONG)
    app.wait("!!T.one('#main .card.wide .cover')")
    cover, sign = app.js("((cover) => [cover, T.one('.icon', cover)].map((e) => e.getBoundingClientRect()))(T.one('#main .card.wide .cover'))")
    assert cover["height"] * 0.3 < sign["height"] < cover["height"] * 0.6
    assert abs((cover["top"] + cover["bottom"]) - (sign["top"] + sign["bottom"])) < 2, "in the middle"


def test_the_way_there(app, songs):
    open_mine(app, songs)
    app.js(f"T.menu({row('Song 3')})")
    app.press("About this song", ".menu")
    app.at("song")
    app.wait("T.one('#main h1')?.innerText === 'Night Drive'")
    assert ("next", {"videoId": songs[2]["id"], "isAudioOnly": True}, None) in app.pages.calls


def test_playing_it_from_its_page(page):
    page.press("Play", "#main .head")
    page.wait("T.one('#bar .title')?.innerText === 'Night Drive' && !!T.named('Pause', '#main .head')")
    page.press("Pause", "#main .head")
    page.wait("!!T.named('Play', '#main .head') && !!T.named('Play', '#bar')")


def test_liking_it_on_its_page(page):
    page.press("Add to Liked Songs", "#main .head")
    page.until(lambda: [song["title"] for song in page.library.liked()] == ["Night Drive"], what="the liked song")
    page.wait("!!T.named('Remove from Liked Songs', '#main .head')")


class TestTheBestPart:
    READING = "T.one('#main .peaks .reading').innerText"
    # The mouse at a share of the width of the picture.
    AT = "(() => {{ const box = T.one('#main .peaks').getBoundingClientRect(); return {{ clientX: box.x + box.width * {} }}; }})()"

    def test_is_read_out(self, page):
        assert page.js(self.READING) == "2:05"

    def test_can_be_played(self, page):
        page.press("Play the best part", "#main")
        page.wait(f"{LATEST} === 'load {SONG}@119' && !!T.named('Pause', '#bar')")
        page.js("FakeYouTube.player.seekTo(20)")
        page.press("Play the best part", "#main")
        page.wait("Math.abs(FakeYouTube.player.getCurrentTime() - 119) < 2")
        assert page.js("FakeYouTube.log.filter((line) => line.startsWith('load')).length") == 1, "it goes there without starting the song again"

    def test_every_other_part_can_be_played_too(self, page):
        page.js(f"T.pointer(T.one('#main .peaks'), 'pointermove', {self.AT.format(0.25)})")
        page.wait(f"{self.READING} === '0:50'")
        page.js(f"T.tap(T.one('#main .peaks'), {self.AT.format(0.25)})")
        page.wait(f"{LATEST} === 'load {SONG}@50'")
        page.js("T.pointer(T.one('#main .peaks'), 'pointerleave')")
        page.wait(f"{self.READING} === '2:05'")

    def test_with_the_keyboard(self, page):
        page.js("T.one('#main .peaks').focus()")
        page.js("[1, 2, 3].forEach(() => T.key('ArrowLeft'))")
        page.wait(f"{self.READING} === '1:50' && document.activeElement.getAttribute('aria-valuetext') === '1:50'")
        page.js("T.key('Enter')")
        page.wait(f"{LATEST} === 'load {SONG}@110'")

    def test_where_the_song_is(self, page):
        assert page.js("T.one('#main .peaks').classList.contains('playing')") is False
        page.press("Play the best part", "#main")
        page.wait("T.one('#main .peaks.playing') && Math.abs(parseFloat(T.one('#main .peaks').style.getPropertyValue('--done')) - 0.6) < 0.02")

    def test_when_nobody_knows_it(self, app):
        app.go("song", VIDEO)
        app.wait("T.all('#main .fact').length > 0")
        assert app.js("!T.one('#main .peaks') && !T.named('Play the best part', '#main')")


def test_a_video(app):
    app.go("song", VIDEO)
    app.wait("T.all('#main .fact').length > 0")
    assert app.texts("#main .head .kind") == ["Video"]
    assert app.js(FACTS) == {"Views": "1.2K", "Likes": "87", "On YouTube since": "December 1, 2020"}
    assert app.texts("#main .written .link") == ["https://example.org", "0:00", "1:30"], "the last moment is after its end"
    app.opened = []
    app.window.open_link = app.opened.append
    app.press("https://example.org", "#main .written")
    app.until(lambda: app.opened == ["https://example.org"], what="the browser")
    app.press("1:30", "#main .written")
    app.wait(f"{LATEST} === 'load {VIDEO}@90'")


class TestComments:
    @pytest.fixture
    def below(self, page):
        page.js("T.one('#main .page').scrollTo(0, 1e6)")
        page.wait("T.all('#main .comment').length === 2")
        return page

    def test_come_when_somebody_goes_there(self, below):
        assert below.js("T.one('#main .comments h2').innerText.replace(/\\s+/g, ' ')") == "Comments 15,274"
        assert below.texts("#main .comment .by") == ["@ann", "@ben"]
        assert below.js("T.one('#main .comment .likes').innerText.trim()") == "7.1K"
        assert below.js("T.all('#main .comment .likes').length") == 1, "nobody liked the other one"

    def test_the_faces_are_round(self, below):
        assert below.js("T.all('#main .comment .cover').map((c) => [c.offsetWidth, c.offsetHeight].join())") == ["36,36", "36,36"]

    def test_are_not_asked_for_before(self, driver):
        app = driver.open(size=(1400, 500))
        app.go("song", SONG)
        app.wait("T.all('#main .fact').length > 0")
        app.pump(0.4)
        assert not [call for call in app.pages.calls if call[2] == "comments"]

    def test_more_of_them(self, below):
        below.press("Show more", "#main .comments")
        below.wait("T.all('#main .comment').length === 3 && !T.named('Show more', '#main .comments')")

    def test_a_moment_in_a_comment(self, below):
        below.press("2:04", "#main .comment")
        below.wait(f"{LATEST} === 'load {SONG}@124'")

    def test_long_ones_are_short_until_they_are_clicked(self, below):
        tall = "T.all('#main .comment')[1].offsetHeight"
        before = below.js(tall)
        below.js("T.one('.description', T.all('#main .comment')[1]).click()")
        below.wait(f"{tall} > {before} + 40")

    def test_that_do_not_arrive(self, page):
        page.pages.answers.insert(0, (lambda asked, body, token: token == "comments", self.fail))
        page.js("T.one('#main .page').scrollTo(0, 1e6)")
        page.wait("T.one('#main .comments').innerText.includes(\"Can't reach YouTube\")")
        page.pages.answers.pop(0)
        page.press("Try again", "#main .comments")
        page.wait("T.all('#main .comment').length === 2")

    @staticmethod
    def fail():
        raise CatalogueError("Can't reach YouTube Music")


def test_a_song_with_many_names(app):
    names = "\n".join(f"Producer: Person {n}" for n in range(20))
    answer(app, "watch", lambda: made_up.page(description=made_up.FROM_A_LABEL.replace("Mastering Engineer: Dee Example", names)))
    app.go("song", SONG)
    app.wait("T.all('#main .credits .title').length === 12")
    app.press("Show all 24", "#main")
    app.wait("T.all('#main .credits .title').length === 24 && !T.named('Show all 24', '#main')")


def test_a_song_that_youtube_says_nothing_about(app):
    def fail():
        raise CatalogueError("YouTube Music is busy (error 503)")
    answer(app, "watch", fail)
    app.go("song", SONG)
    app.wait("T.texts('#main .shelf h2').length === 2")
    assert app.js("!T.one('#main .facts') && !T.one('#main .credits') && !T.one('#main .comments')")
    app.pages.answers.pop(0)
    app.press("Try again", "#main")
    app.wait("T.all('#main .fact').length === 3 && !T.named('Try again', '#main')")


def test_a_song_that_is_gone(app):
    answer(app, "next", lambda: {"queue": []})
    app.go("song", SONG)
    app.wait("T.one('#main .empty h2')?.innerText === \"That song isn't available\"")


def test_how_often_the_listener_played_it(app):
    song = {"type": "track", "id": SONG, "title": "Night Drive", "artists": [], "album": None, "thumb": None, "duration": 200, "explicit": False, "kind": "song"}
    for _ in range(3):
        app.library.record_play(song, None)
    app.go("song", SONG)
    app.wait(f"{FACTS}['Your plays'] === '3'")


def test_a_file(app, monkeypatch):
    folder = app.music / "Records"
    folder.mkdir()
    shutil.copy(pathlib.Path(__file__).parents[1] / "fixtures" / "beep.flac", folder / "Somebody - Beep.flac")
    app.local.scan([app.music])
    track = app.local.tracks()[0]
    app.go("song", track["id"])
    app.wait("T.one('#main h1')?.innerText === 'Beep' && T.all('#main .fact').length > 0")
    assert app.texts("#main .head .kind") == ["Song on this computer"]
    facts = app.js(FACTS)
    assert (facts["Format"], facts["Quality"], facts["Size"]) == ("FLAC", "44.1 kHz, 8 bit, mono", "0.1 MB")
    assert app.texts("#main .path") == [str(folder / "Somebody - Beep.flac")]
    shown = []
    monkeypatch.setattr(Gtk.FileLauncher, "open_containing_folder", lambda launcher, *_: shown.append(launcher.get_file().get_path()))
    app.press("Show in Files", "#main .file")
    app.until(lambda: shown == [str(folder / "Somebody - Beep.flac")], what="the file manager")
