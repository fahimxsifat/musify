"""The remote on a phone: its window here, and the page that the phone shows; see phone.py."""

import ipaddress
import json
import re

import pytest

from gi.repository import Gtk

import musify.remote
from musify.page import UI
from tests.gui.phone import Phone
from tests.made_up import episode, one_episode, podcast_page
from tests.test_remote import fetch, free_port

DIALOG = "dialog[aria-label=\"Phone remote\"]"
HOME = ipaddress.ip_interface("127.0.0.1/8")


@pytest.fixture(autouse=True)
def network(monkeypatch):
    """The networks this computer is in. This one has nothing but the computer itself."""
    there = [HOME]
    monkeypatch.setattr(musify.remote, "networks", lambda: there)
    return there


def ready(driver):
    app = driver.open()
    app.window.remote._first = free_port()  # many tests run side by side
    return app


@pytest.fixture
def app(driver):
    return ready(driver)


def open_dialog(app):
    app.window.activate_action("win.phone-remote", None)
    app.wait(f"!!T.one('{DIALOG} h2')")


def address(app):
    return app.js(f"T.one('{DIALOG} .address').innerText.trim()")


def turn_on(app):
    """Gives the address that a phone needs."""
    open_dialog(app)
    app.press("Turn on", DIALOG)
    app.wait(f"!!T.one('{DIALOG} .code')")
    return address(app)


def close_dialog(app):
    app.press("Done", DIALOG)
    app.wait(f"!T.one('{DIALOG}')")


def words(app):
    return app.js(f"T.one('{DIALOG}').innerText")


# ---- the window on the computer

def test_it_is_off_until_it_is_wanted(app):
    assert app.api.settings()["phoneRemote"] is False
    assert not app.window.remote.on
    open_dialog(app)
    assert "same network" in words(app)
    assert not app.js(f"T.one('{DIALOG} .code')")
    app.press("Not now", DIALOG)
    app.wait(f"!T.one('{DIALOG}')")
    assert not app.window.remote.on


def test_switched_on_it_shows_a_code_for_the_phone(app):
    there = turn_on(app)
    assert re.fullmatch(r"127\.0\.0\.1:\d+/[2-9a-z]{5}-[2-9a-z]{5}", there)
    assert there == app.window.remote.address()
    assert fetch(f"http://{there}/")[0] == 200
    assert app.api.settings()["phoneRemote"] is True
    code = (UI / "qr.js").read_text(encoding="utf-8")
    meant = app.js(f"(() => {{ {code}; return qrCode({json.dumps(f'http://{there}')}); }})()")
    shown = app.js(f"T.one('{DIALOG} .code path').getAttribute('d')")
    assert {(int(x), int(y)) for x, y in re.findall(r"M(\d+) (\d+)h1v1h-1z", shown)} == {(x, y) for y, row in enumerate(meant) for x, dark in enumerate(row) if dark}
    assert app.js(f"T.one('{DIALOG} .code').getAttribute('viewBox')") == f"-4 -4 {len(meant) + 8} {len(meant) + 8}", "with a white edge"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_the_code_is_dark_on_white_in_every_theme(app, theme):
    app.api.call("setSetting", ["theme", theme])
    app.wait(f"document.documentElement.dataset.theme === '{theme}'")
    turn_on(app)
    assert app.js(f"getComputedStyle(T.one('{DIALOG} .code')).backgroundColor") == "rgb(255, 255, 255)"
    assert app.js(f"getComputedStyle(T.one('{DIALOG} .code path')).fill") == "rgb(0, 0, 0)"


def test_it_is_switched_off_again(app):
    there = turn_on(app)
    app.press("Turn off", DIALOG)
    app.wait(f"!!T.named('Turn on', '{DIALOG}')")
    assert not app.window.remote.on
    assert app.api.settings()["phoneRemote"] is False
    app.press("Turn on", DIALOG)
    app.wait(f"!!T.one('{DIALOG} .code')")
    assert address(app) == there, "phones that know the code need no new one"


def test_the_next_start_goes_on_with_the_same_code(driver):
    app = ready(driver)
    key = turn_on(app).split("/")[1]
    app.window.destroy()
    app.pump(0.05)
    driver.open()
    assert driver.window.remote.on
    assert driver.window.remote.address().endswith(f"/{key}")


def test_a_new_code_ends_the_old_one(app):
    old = turn_on(app)
    app.press("New code", DIALOG)
    app.wait(f"T.one('{DIALOG} .address').innerText.trim() !== {json.dumps(old)}")
    new = address(app)
    assert fetch(f"http://{new}/")[0] == 200
    assert fetch(f"http://{old}/")[0] == 404


def test_without_a_network_it_says_so(app, network):
    network.clear()
    open_dialog(app)
    app.press("Turn on", DIALOG)
    app.wait(f"T.one('{DIALOG}').innerText.includes(\"isn't connected to a network\")")
    assert not app.js(f"T.one('{DIALOG} .code')")
    network.append(HOME)
    app.window.page.tell({"type": "network"})
    app.wait(f"!!T.one('{DIALOG} .code')")


def test_when_there_is_no_room_it_says_so(app, monkeypatch):
    monkeypatch.setattr(musify.remote, "DOORS", 0)
    open_dialog(app)
    app.press("Turn on", DIALOG)
    app.wait("T.texts('.toast > span').some((text) => text.includes('another program uses its place'))")
    assert app.js(f"!!T.named('Turn on', '{DIALOG}')")
    assert app.api.settings()["phoneRemote"] is False


def test_it_says_how_many_phones_are_connected(app):
    there = turn_on(app)
    assert "No phone is connected yet" in words(app)
    one = Phone(there)
    app.wait(f"T.one('{DIALOG}').innerText.includes('1 phone is connected')")
    two = Phone(there)
    app.wait(f"T.one('{DIALOG}').innerText.includes('2 phones are connected')")
    one.close()
    app.wait(f"T.one('{DIALOG}').innerText.includes('1 phone is connected')")
    two.close()
    app.wait(f"T.one('{DIALOG}').innerText.includes('No phone is connected')")


def test_the_keyboard_works_in_its_window(app):
    turn_on(app)
    assert app.js("document.activeElement.innerText") == "Done"
    app.js("T.key('Enter')")
    app.js("document.activeElement.click()")
    app.wait(f"!T.one('{DIALOG}')")
    assert app.window.remote.on, "it only closes the window"


# ---- the page on the phone

TITLE = "T.one('#bar .title')?.innerText"
PLAYS = "FakeYouTube.player?.getPlayerState() === 1"


@pytest.fixture
def phone(app):
    there = turn_on(app)
    close_dialog(app)
    made = Phone(there)
    yield made
    made.close()


@pytest.fixture
def playing(app, songs):
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.window.page.tell({"type": "library"})
    app.wait("T.texts('#library .title').includes('Road trip')")
    app.press("Play", "#main")
    app.wait(f"{PLAYS} && {TITLE} === 'Song 1'")
    return app


@pytest.fixture
def both(playing, phone):
    """The app while it plays, and the phone that knows it."""
    phone.wait("T.one('#player .title')?.innerText === 'Song 1'")
    return playing, phone


def plays(app, title):
    app.wait(f"{TITLE} === {json.dumps(title)} && {PLAYS}")


def shows(phone, title):
    phone.wait(f"T.one('#player .title')?.innerText === {json.dumps(title)}")


def titles(phone, where):
    return phone.texts(f"{where} .row .title")


def drag(phone, name, share):
    """Moves a finger along a slider, to a share of its way."""
    phone.js(f"""(() => {{
      const slide = T.named({json.dumps(name)}).closest('.slide');
      const box = slide.getBoundingClientRect();
      const to = {{ clientX: box.x + 8 + (box.width - 16) * {share} }};
      T.pointer(slide, 'pointerdown', {{ clientX: box.x + 8 }}); T.pointer(slide, 'pointermove', to); T.pointer(slide, 'pointerup', to);
      return true;
    }})()""")


def look_around(phone):
    """Opens the library on the phone."""
    phone.tap("Your library", "#player")
    phone.wait("T.all('#music .row').length > 1")


def row(title):
    return f"T.all('#music .row').find((row) => row.querySelector('.title').innerText === {json.dumps(title)})"


def tap(phone, title):
    phone.wait(f"!!{row(title)}")
    phone.js(f"{row(title)}.querySelector('.go').click()")


def test_with_no_music_the_phone_offers_to_choose_some(app, phone):
    assert phone.texts("#player h1") == ["Nothing is playing"]
    assert phone.js("getComputedStyle(document.activeElement).outlineStyle") == "none", "there is no ring around the whole page"
    assert not phone.js("T.named('Next')")
    phone.tap("Choose some music")
    phone.wait("T.texts('#music .row .title').includes('Liked Songs')")


def test_the_phone_shows_what_plays(both):
    playing, phone = both
    assert phone.texts("#player .under")[0] == "Artist 1"
    assert "Road trip" in phone.js("T.one('#player .from').innerText")
    assert phone.js("document.title") == "Song 1 – Artist 1"
    assert phone.js("!!T.named('Pause')")
    phone.wait("T.texts('#next .row .title').length === 9")
    assert titles(phone, "#next")[:3] == ["Song 2", "Song 3", "Song 4"]
    assert "3:20" in phone.js("T.one('#player .total').innerText"), "as long as the video is"
    playing.press("Next", "#bar")
    shows(phone, "Song 2")
    assert titles(phone, "#next")[0] == "Song 3"


def test_the_buttons_on_the_phone_work(both):
    playing, phone = both
    phone.tap("Pause")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")
    phone.wait("!!T.named('Play', '#player')")
    phone.tap("Play", "#player")
    playing.wait(PLAYS)
    phone.tap("Next")
    plays(playing, "Song 2")
    shows(phone, "Song 2")
    phone.tap("Previous")
    plays(playing, "Song 1")


def test_shuffle_and_repeat_on_the_phone(both):
    playing, phone = both
    phone.tap("Shuffle")
    phone.wait("T.named('Shuffle').getAttribute('aria-pressed') === 'true'")
    assert playing.js("T.named('Shuffle', '#bar').getAttribute('aria-pressed')") == "true"
    phone.tap("Repeat: off")
    phone.wait("!!T.named('Repeat: all')")
    phone.tap("Repeat: all")
    phone.wait("!!T.named('Repeat: one song')")
    assert playing.js("!!T.named('Repeat: one song', '#bar')")
    phone.tap("Repeat: one song")
    phone.wait("!!T.named('Repeat: off')")


def test_the_phone_counts_along_and_moves_the_song(both):
    playing, phone = both
    phone.wait("T.one('#player .elapsed').innerText !== '0:00'")
    drag(phone, "Position in the song", 0.5)
    playing.wait("Math.abs(FakeYouTube.player.getCurrentTime() - 100) < 4")
    phone.wait("/^1:4/.test(T.one('#player .elapsed').innerText)")
    at = playing.js("FakeYouTube.player.getCurrentTime()")
    told = phone.js("T.one('#player .elapsed').innerText")
    phone.pump(1.3)
    assert phone.js("T.one('#player .elapsed').innerText") != told, "it goes on by itself"
    assert abs(playing.js("FakeYouTube.player.getCurrentTime()") - at - 1.3) < 1.5


def test_the_volume_on_the_phone(both):
    playing, phone = both
    drag(phone, "Volume", 0.5)
    playing.wait("Math.abs(FakeYouTube.player.volume - 25) < 2")  # that sounds half as loud
    phone.wait("Math.abs(T.named('Volume').value - 0.5) < 0.02")
    assert playing.js("Math.abs(T.named('Volume', '#bar').value - 50) < 2")
    phone.tap("Mute")
    playing.wait("FakeYouTube.player.volume === 0")
    phone.tap("Unmute")
    playing.wait("Math.abs(FakeYouTube.player.volume - 25) < 2")


def test_the_phone_from_right_to_left(driver, dictionary, songs):
    """The volume grows to the left then, like everything else. A song still runs from left to right."""
    dictionary("he", {"Volume": "עוצמה", "Up next": "הבא בתור"})
    driver.library.like({**songs[0], "artists": [{"name": "Ann", "id": None}, {"name": "Ben", "id": None}]}, True)
    driver.library.like(songs[1], True)
    app = ready(driver)
    app.go("liked")
    app.wait("T.all('#main .rows > *').length === 2")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.wait("window.FakeYouTube?.player?.getCurrentTime() > 0")
    phone = Phone(turn_on(app))
    phone.wait("!!T.one('#player .title')?.innerText")
    assert phone.js("document.documentElement.dir") == "rtl"
    drag(phone, "עוצמה", 0.25)
    app.wait("Math.abs(FakeYouTube.player.volume - 56) < 2")  # 0.75 of the way, and as loud as that sounds
    phone.js("T.named('עוצמה').focus()")
    phone.js("T.key('ArrowLeft')")
    app.wait("Math.abs(FakeYouTube.player.volume - 64) < 2")
    drag(phone, "Position in the song", 0.25)
    app.wait("Math.abs(FakeYouTube.player.getCurrentTime() - 50) < 5")  # of 200 seconds
    lefts = phone.js("['Shuffle', 'Previous', 'Pause', 'Next', 'Repeat: off'].map((name) => T.named(name, '#player .transport').getBoundingClientRect().left)")
    assert lefts == sorted(lefts)
    assert phone.js("getComputedStyle(T.one('#player .title')).direction") == "ltr"
    lefts = phone.js("""((line) => ['Ann', 'Ben', '1:41'].map((part) => {
      const range = document.createRange(), from = line.data.indexOf(part);
      range.setStart(line, from);
      range.setEnd(line, from + part.length);
      return range.getBoundingClientRect().left;
    }))(T.one('#next .under').firstChild)""")
    assert lefts == sorted(lefts, reverse=True), "names, too"
    phone.close()


def test_the_volume_follows_the_finger(both):
    """And not only when it leaves the screen."""
    playing, phone = both
    phone.js("""(() => {
      const slide = T.named('Volume').closest('.slide'), box = slide.getBoundingClientRect();
      T.pointer(slide, 'pointerdown', { clientX: box.x + 8 });
      T.pointer(slide, 'pointermove', { clientX: box.x + box.width / 2 });
      return true;
    })()""")
    playing.wait("Math.abs(FakeYouTube.player.volume - 25) < 2")
    phone.js("T.pointer(T.named('Volume').closest('.slide'), 'pointerup')")


def test_liking_the_song_from_the_phone(both):
    playing, phone = both
    phone.tap("Add to Liked Songs")
    phone.wait("!!T.named('Remove from Liked Songs')")
    assert playing.library.liked_ids() == ["song0000001"]
    playing.press("Remove from Liked Songs", "#bar")
    phone.wait("!!T.named('Add to Liked Songs')")


def test_what_comes_next_can_be_played_and_taken_out(both):
    playing, phone = both
    assert not phone.js("T.all('#next [aria-label^=Remove]').length"), "only what was put into the queue leaves it"
    playing.js("T.menu(T.all('#main .row')[8])")
    playing.press("Add to queue", ".menu")
    phone.wait("T.texts('#next .row .title')[0] === 'Song 9'")
    phone.tap("Remove Song 9 from the queue")
    phone.wait("T.texts('#next .row .title')[0] === 'Song 2'")
    phone.js("T.all('#next .row')[3].querySelector('.go').click()")
    plays(playing, "Song 5")
    shows(phone, "Song 5")


def test_a_playlist_is_opened_and_played_from_the_phone(both):
    playing, phone = both
    look_around(phone)
    assert titles(phone, "#music") == ["Liked Songs", "Your files", "Road trip"]
    assert phone.texts("#music .row .under")[2] == "Playlist • 10 songs"
    tap(phone, "Road trip")
    phone.wait("T.all('#music .row').length === 10")
    assert phone.texts("#music h1") == ["Road trip"]
    assert phone.texts("#music .row .under")[1] == "Artist 2 • 1:42"
    tap(phone, "Song 7")
    plays(playing, "Song 7")
    phone.wait("T.one('#music .row.current .title')?.innerText === 'Song 7'")
    assert phone.texts("#mini .title") == ["Song 7"]
    assert playing.texts("#now .queue-row .title")[0] == "Song 8"
    phone.tap("Pause", "#mini")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")
    phone.js("T.one('#mini .go').click()")
    shows(phone, "Song 7")


def test_a_list_can_be_played_whole_or_shuffled(both):
    playing, phone = both
    look_around(phone)
    tap(phone, "Road trip")
    phone.wait("T.all('#music .row').length === 10")
    phone.tap("Shuffle", "#music")
    playing.wait("T.named('Shuffle', '#bar').getAttribute('aria-pressed') === 'true'")
    playing.press("Shuffle", "#bar")
    playing.wait("T.named('Shuffle', '#bar').getAttribute('aria-pressed') === 'false'")
    phone.tap("Play", "#music .head")
    plays(playing, "Song 1")


def test_music_is_found_on_the_phone(both):
    playing, phone = both
    phone.tap("Search")
    assert phone.js("document.activeElement.type") == "search", "the keyboard of the phone opens at once"
    phone.type("daft punk")
    phone.wait("T.texts('#music h2').includes('Songs')")
    groups = phone.texts("#music h2")
    assert groups[0] == "Top result" and {"Artists", "Albums", "Playlists", "Videos"} <= set(groups)
    song = phone.js("T.all('#music section').find((part) => part.querySelector('h2').innerText === 'Songs').querySelector('.row .title').innerText")
    phone.js("T.all('#music section').find((part) => part.querySelector('h2').innerText === 'Songs').querySelector('.row .icon-button').click()")
    phone.wait("T.texts('.toast').some((text) => text.includes('added to the queue'))")
    playing.wait(f"T.texts('#now .queue-row .title')[0] === {json.dumps(song)}")
    tap(phone, song)
    plays(playing, song)
    assert phone.js("T.one('input[type=search]').value") == "daft punk", "one can go on looking"


def test_a_search_is_cleared_with_one_tap(both):
    _playing, phone = both
    phone.tap("Search")
    assert not phone.js("T.named('Clear')"), "there is nothing to clear yet"
    phone.type("daft punk")
    phone.wait("T.texts('#music h2').includes('Songs')")
    phone.js("(scrollTo(0, 300), true)")
    phone.wait("T.one('#music header').classList.contains('scrolled')")
    phone.tap("Clear")
    phone.wait("T.texts('#music .row .title')[0] === 'Liked Songs'")
    assert phone.js("[T.one('input[type=search]').value, document.activeElement.type, scrollY]") == ["", "search", 0]
    phone.wait("!T.named('Clear') && !T.one('#music header').classList.contains('scrolled')")


def test_an_artist_and_an_album_on_the_phone(both):
    playing, phone = both
    phone.tap("Search")
    phone.type("daft punk")
    phone.wait("T.texts('#music h2').includes('Artists')")
    phone.js("T.all('#music section').find((part) => part.querySelector('h2').innerText === 'Artists').querySelector('.go').click()")
    phone.wait("T.texts('#music h2').includes('Popular')")
    popular = phone.js("T.texts('#music .row .title')[0]")
    assert "Albums" in phone.texts("#music h2")
    phone.js("T.all('#music section').find((part) => part.querySelector('h2').innerText === 'Albums').querySelector('.go').click()")
    phone.wait("!T.texts('#music h2').includes('Popular') && T.all('#music .row').length > 5")
    phone.js("history.back()")
    phone.wait(f"T.texts('#music .row .title')[0] === {json.dumps(popular)}")
    tap(phone, popular)
    plays(playing, popular)


def test_the_way_back_on_the_phone(both):
    _playing, phone = both
    look_around(phone)
    tap(phone, "Road trip")
    phone.wait("T.all('#music .row').length === 10")
    phone.js("history.back()")
    phone.wait("T.texts('#music .row .title').includes('Liked Songs')")
    phone.tap("Back", "#music")
    phone.wait("!!T.one('#player') && !T.one('#music')")


def test_a_search_that_finds_nothing_or_fails(both):
    playing, phone = both
    playing.pages.answers.insert(0, (lambda endpoint, *_: endpoint == "search", lambda *_: {}))
    phone.tap("Search")
    phone.type("zzzzzz")
    phone.wait("T.one('#music').innerText.includes('Nothing was found')")

    def broken(*_):
        raise ConnectionError
    playing.pages.answers.insert(0, (lambda endpoint, *_: endpoint == "search", broken))
    phone.type("yyyyyy")
    phone.wait("!!T.named('Try again', '#music')")
    del playing.pages.answers[:2]
    phone.tap("Try again", "#music")
    phone.wait("T.all('#music .row').length > 3")


def test_a_search_finds_what_is_ones_own_without_the_internet(both, songs):
    playing, phone = both
    playing.local.tracks = lambda: [{**songs[1], "id": "local:0011223344556677", "source": "local", "title": "Daft tape", "added": 1}]

    def broken(*_):
        raise ConnectionError
    playing.pages.answers.insert(0, (lambda endpoint, *_: endpoint == "search", broken))
    phone.tap("Search")
    phone.type("daft")
    phone.wait("!!T.named('Try again', '#music')")
    assert phone.texts("#music h2") == ["Yours"] and phone.texts("#music .row .title") == ["Daft tape"]
    above, below = phone.js("""(() => {
        const [row, again] = [T.one('#music .row'), T.named('Try again', '#music')], text = again.previousElementSibling;
        const [a, b, c] = [row, text, again].map((e) => e.getBoundingClientRect());
        return [b.top - a.bottom, c.top - b.bottom];
    })()""")
    assert above >= 24 and below >= 12, "the message has room around it"
    del playing.pages.answers[0]
    phone.tap("Try again", "#music")
    phone.wait("T.texts('#music h2').includes('Songs')")
    assert "Yours" in phone.texts("#music h2") and phone.js("T.named('Try again', '#music')") is None


def test_a_link_from_another_app_is_followed(both):
    playing, phone = both
    phone.tap("Search")
    phone.type("https://music.youtube.com/playlist?list=PLabc")
    phone.wait("T.texts('#music h2').includes('Behind that link')")
    phone.js("T.one('#music .go').click()")
    phone.wait("!!T.named('Shuffle', '#music') && T.all('#music .row').length > 5")


def test_a_long_playlist_goes_on_as_one_scrolls(app, phone, songs):
    app.library.create_playlist("Very long", [{**songs[0], "id": f"long{n:07}", "title": f"Long {n}"} for n in range(1, 251)])
    app.window.page.tell({"type": "library"})
    app.wait("T.texts('#library .title').includes('Very long')")
    phone.tap("Choose some music")
    tap(phone, "Very long")
    phone.wait("T.all('#music .row').length === 100")
    for rows in (200, 250):
        phone.js("(scrollTo(0, document.documentElement.scrollHeight), true)")
        phone.wait(f"T.all('#music .row').length === {rows}")
    assert titles(phone, "#music") == [f"Long {n}" for n in range(1, 251)]
    assert phone.js("T.all('#music .rows').length") == 1
    tap(phone, "Long 249")
    plays(app, "Long 249")
    assert app.texts("#now .queue-row .title")[0] == "Long 250"


def test_episodes_have_other_buttons(app, phone):
    listed = [episode("owls0000001", "Owls", "1d ago"), episode("bats0000002", "Bats", "3d ago", "1 hr 5 min"), episode("foxes000003", "Foxes", "30d ago")]
    app.pages.answers[:0] = [
        (lambda endpoint, body, _token: body.get("browseId") == "MPSPPLnight", lambda: podcast_page(*listed)),
        (lambda endpoint, body, _token: endpoint == "next" and body.get("videoId") == "bats0000002", lambda: one_episode("bats0000002", "Bats"))]
    app.library.save({"type": "podcast", "id": "MPSPPLnight", "title": "Night Talk", "artists": [{"name": "Ann Example", "id": None}], "thumb": None}, True)
    app.window.page.tell({"type": "library"})
    app.wait("T.texts('#library .title').includes('Night Talk') && !!(FakeYouTube.length = 2640)")
    phone.tap("Choose some music")
    tap(phone, "Night Talk")
    phone.wait("T.all('#music .row').length === 3")
    assert phone.texts("#music .row .under")[1] == "3 days ago • 1:05:00", "it goes without saying whose they are"
    tap(phone, "Bats")
    plays(app, "Bats")
    phone.js("T.one('#mini .go').click()")
    shows(phone, "Bats")
    assert phone.texts("#player .under")[0] == "Night Talk"
    assert not phone.js("T.named('Shuffle', '#player') || T.named('Repeat: off')")
    phone.tap("Forward 30 seconds")
    app.wait("FakeYouTube.player.getCurrentTime() >= 30")
    phone.wait("/^0:3/.test(T.one('#player .elapsed').innerText)")
    phone.tap("Back 15 seconds")
    app.wait("FakeYouTube.player.getCurrentTime() < 25")
    phone.tap("Save for later")
    phone.wait("!!T.named('Remove from saved episodes')")
    assert [item["title"] for item in app.library.saved()][0] == "Bats"


def test_music_from_this_computer_has_its_cover_on_the_phone(app, record, phone):
    song = record("Red", 0xc81e14)
    app.window.open_files([app.local.path(song["id"])])
    app.wait(f"{TITLE} === 'Red tune'")
    shows(phone, "Red tune")
    phone.wait("T.one('#player .cover img')?.naturalWidth === 64")
    look_around(phone)
    tap(phone, "Your files")
    phone.wait("T.one('#music .row .cover img')?.naturalWidth === 144")


def test_the_phone_looks_like_the_app(both):
    playing, phone = both
    ground = "getComputedStyle(document.body).backgroundColor"
    light = phone.js(ground)
    assert phone.js("document.documentElement.dataset.theme") == "light"
    playing.api.call("setSetting", ["theme", "dark"])
    phone.wait("document.documentElement.dataset.theme === 'dark'")
    phone.wait(f"{ground} !== {json.dumps(light)}")
    phone.wait(f"document.querySelector('meta[name=theme-color]').content === {ground}")
    look_around(phone)
    playing.api.call("setSetting", ["accent", "sky"])
    phone.wait("getComputedStyle(document.body).getPropertyValue('--ink').trim() === '#6cb4f0'")


def test_the_phone_takes_the_colour_of_the_song(app, record, phone):
    song = record("Red", 0xc81e14)
    app.window.open_files([app.local.path(song["id"])])
    shows(phone, "Red tune")
    app.wait("!!document.body.style.getPropertyValue('--song')")
    colour = app.js("document.body.style.getPropertyValue('--song').replaceAll(',', ', ')")
    phone.wait(f"getComputedStyle(document.body).backgroundColor === {json.dumps(colour)}")


def test_an_advert_is_explained_on_the_phone(both):
    playing, phone = both
    playing.window.page.tell({"type": "advert", "on": True})
    playing.js("(FakeYouTube.player.become(3), FakeYouTube.player.at = 0)")
    phone.wait("T.one('#player').innerText.includes('YouTube is playing an ad')")
    elapsed = phone.js("T.one('#player .elapsed').innerText")
    phone.pump(1.2)
    assert phone.js("T.one('#player .elapsed').innerText") == elapsed
    playing.window.page.tell({"type": "advert", "on": False})
    playing.js("FakeYouTube.player.become(1)")
    phone.wait("!T.one('#player').innerText.includes('YouTube is playing an ad')")


# ---- when something is in the way

def test_when_musify_ends_the_phone_waits_for_it(both):
    playing, phone = both
    remote = playing.window.remote
    key, remote._first = remote._key, remote.port
    remote.close()
    phone.wait("T.one('#trouble')?.innerText.includes(\"Musify can't be reached\")")
    assert phone.js("T.one('#player').closest('[inert]') !== null"), "nothing can be pressed meanwhile"
    remote.open(key)
    phone.wait("!T.one('#trouble')", 12)
    phone.tap("Pause")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")


def test_a_phone_with_an_old_code_is_told_so(both):
    playing, phone = both
    remote = playing.window.remote
    remote._first = remote.port
    playing.window._phone_remote(True, True)
    phone.wait("T.one('#trouble')?.innerText.includes('no longer valid')")
    phone.pump(1.5)
    assert remote.phones == [], "it doesn't try again and again"


def test_too_many_phones(both, monkeypatch):
    playing, phone = both
    monkeypatch.setattr(musify.remote, "MOST_PHONES", 1)
    other = Phone(playing.window.remote.address(), wait=False)
    other.wait("T.one('#trouble')?.innerText.includes('Too many phones')")
    phone.window.set_visible(False)
    phone.view.load_uri("about:blank")
    playing.until(lambda: not playing.window.remote.phones)
    other.tap("Try again")
    shows(other, "Song 1")
    other.close()
    playing.until(lambda: not playing.window.remote.phones)
    phone.window.set_visible(True)
    phone.load()


def test_a_phone_that_wakes_up_knows_at_once_what_plays(both):
    """While it slept the connection may have died without a word."""
    playing, phone = both
    remote = playing.window.remote
    line = remote._lines[remote.phones[0]]
    remote._lines[remote.phones[0]] = type("Deaf", (), {"get_state": lambda _self: None, "close": lambda *_: None})()
    playing.press("Next", "#bar")
    plays(playing, "Song 2")
    phone.pump(0.3)
    assert phone.js("T.one('#player .title').innerText") == "Song 1"
    remote.tell = lambda news: None if news.get("wish") else playing.window.page.tell({"type": "phone", **news})  # it hears nothing any more
    phone.js("document.dispatchEvent(new Event('visibilitychange'))")
    phone.until(lambda: len(remote.phones) >= 1 and phone.js("T.one('#player .title')?.innerText") == "Song 2", 8, "a new connection")
    assert line


def test_the_phone_stays_when_the_page_in_the_app_starts_anew(both):
    playing, phone = both
    playing.until_kept()
    playing.view.terminate_web_process()
    playing.until(lambda: playing.alive() and playing.js("document.documentElement.dataset.ready") == "yes", 15, "the page to return")
    plays(playing, "Song 1")
    playing.press("Next", "#bar")
    shows(phone, "Song 2")
    phone.tap("Pause")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")


def test_the_phone_is_told_why_nothing_happens(both):
    playing, phone = both
    playing.pages.answers.insert(0, (lambda endpoint, body, _token: endpoint == "next", lambda *_: {}))
    playing.api.catalogue.forget()  # the page of the playlist may have looked for songs like this one
    phone.js("T.all('#next .row').at(-1).querySelector('.go').click()")
    plays(playing, "Song 10")
    phone.tap("Next")
    phone.wait("T.texts('.toast').some((text) => text.includes('No similar songs were found'))")


# ---- how it fits on all kinds of phones

@pytest.mark.parametrize("size", [(320, 568), (360, 640), (390, 844), (844, 390), (820, 880), (1180, 800)])
def test_everything_fits_on_the_screen(playing, size):
    there = turn_on(playing)
    close_dialog(playing)
    phone = Phone(there, size)
    shows(phone, "Song 1")
    phone.wait(f"innerWidth === {size[0]} && innerHeight === {size[1]}")
    wide = "document.documentElement.scrollWidth <= innerWidth"
    inside = "(({ left, top, right, bottom }) => left >= 0 && top >= 0 && right <= innerWidth && bottom <= innerHeight)"
    assert phone.js(wide)
    for name in ("Pause", "Next", "Previous", "Shuffle", "Repeat: off", "Volume", "Position in the song", "Search", "Your library", "Add to Liked Songs"):
        assert phone.js(f"{inside}(T.named({json.dumps(name)}).getBoundingClientRect())"), name
    small = phone.js("T.all('button').filter((b) => { const { width, height } = b.getBoundingClientRect(); return Math.min(width, height) < 40; }).map((b) => b.ariaLabel || b.innerText)")
    assert small == [], "a finger needs room"
    look_around(phone)
    assert phone.js(wide)
    tap(phone, "Road trip")
    phone.wait("T.all('#music .row').length === 10")
    assert phone.js(wide)
    phone.close()


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("contrast, clear, seen", [("normal", 4.5, 1.2), ("more", 7, 3)])
def test_everything_on_the_phone_can_be_read(app, record, phone, desktop_settings, theme, contrast, clear, seen):
    if contrast == "more":  # a phone can ask for it as well
        desktop_settings("gtk-interface-contrast", Gtk.InterfaceContrast.MORE)
    app.api.call("setSetting", ["theme", theme])
    song = record("Red", 0xc81e14)
    app.window.open_files([app.local.path(song["id"])])
    shows(phone, "Red tune")
    phone.wait(f"document.documentElement.dataset.theme === '{theme}'")
    phone.pump(0.7)  # colours change gently
    weak = "T.all('.title, .under, .from, .elapsed, .total, h1, h2, .length', '{0}').map((e) => [e.className, T.contrast(e)]).filter(([, clear]) => clear < {1})"
    assert phone.js(weak.format("#player", clear)) == []
    assert phone.js("""T.all('.slide').map((slide) => {
        const probe = slide.appendChild(document.createElement('i'));
        probe.style.color = 'var(--rail, var(--ground))';
        const clear = T.contrast(probe);
        probe.remove();
        return clear;
    }).filter((clear) => !(clear > %s))""" % seen) == [], "the rest of a slider"
    edge = "getComputedStyle(T.one('{0}')).outlineStyle"
    assert phone.js(edge.format("#player .cover")) == ("solid" if contrast == "more" else "none")
    look_around(phone)
    assert phone.js(weak.format("#music", clear)) == []
    for part in (".field input", ".cover"):
        assert phone.js(edge.format(f"#music {part}")) == ("solid" if contrast == "more" else "none"), part
    tap(phone, "Your files")
    phone.wait("!!T.one('#music .pill')")
    assert phone.js(edge.format("#music .pill")) == ("solid" if contrast == "more" else "none")


def test_every_button_on_the_phone_has_a_name(both):
    _playing, phone = both
    nameless = "T.all('button, input').filter((e) => !(e.ariaLabel || e.innerText || '').trim()).length"
    assert phone.js(nameless) == 0
    look_around(phone)
    assert phone.js(nameless) == 0
    tap(phone, "Road trip")
    phone.wait("T.all('#music .row').length === 10")
    assert phone.js(nameless) == 0
