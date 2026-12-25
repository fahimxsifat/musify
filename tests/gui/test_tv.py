"""Music that plays on a TV instead of this computer. The TV and YouTube's servers are a stand-in; see living_room.py."""

import json

import pytest

from musify import lounge, nearby
from musify.nearby import Nearby
from tests.fake_ntfy import FakeNtfy
from tests.home_network import CastTv, DialTv, HomeNetwork
from tests.living_room import PAUSED, PLAYING, LivingRoom

TV = {"id": "screen-1", "name": "Living room TV", "devices": []}
KITCHEN = {"id": "screen-2", "name": "Kitchen TV", "devices": []}
FOUND = {**TV, "devices": ["dial:0d1a1000-0000-4000-8000-000000000001"]}
SHEET = '.sheet[aria-label="Play on"]'
DIALOG = 'dialog[aria-label="Link with a TV"]'
TITLE = "T.one('#bar .title')?.innerText"
HERE = "FakeYouTube.player?.getPlayerState() === 1"
NOTICE = "#now .notice"


@pytest.fixture
def room(driver, monkeypatch):
    monkeypatch.setattr(lounge, "PAUSES", (0.05, 0.1, 0.2))
    monkeypatch.setattr(lounge, "COMES_WITHIN", 0.8)
    room = LivingRoom()
    driver.api.lounge._address = room.address
    yield room
    room.close()


def begin(app, songs):
    playlists = app.library.playlists()
    app.go("playlist", playlists[0]["id"] if playlists else app.library.create_playlist("Road trip", songs))
    app.press("Play", "#main")
    app.wait(f"{HERE} && {TITLE} === 'Song 1'")
    return app


@pytest.fixture
def playing(room, app, songs):
    return begin(app, songs)


@pytest.fixture
def linked(room, driver, songs):
    """The TV was linked before."""
    driver.library.put("tvs", [TV])
    return begin(driver.open(), songs)


@pytest.fixture
def home(room, driver, monkeypatch):
    """The TVs in the network. They are there, but nobody has opened YouTube."""
    monkeypatch.setattr(nearby, "ASKS_AT", (0, 0.1))
    monkeypatch.setattr(nearby, "LOOKS_FOR", 1)
    monkeypatch.setattr(nearby, "ANSWERS_WITHIN", 1)
    monkeypatch.setattr(nearby, "PAUSES", (0.1, 0.1, 0.2, 0.2))
    room.on = False
    home = HomeNetwork()
    driver.api.nearby = Nearby(driver.api.lounge, home.dial, home.cast)
    yield home
    home.close()


@pytest.fixture
def on_tv(linked, room):
    choose(linked, "Living room TV")
    there(linked, room, 1)
    linked.until(lambda: room.volume and linked.js("!T.named('Volume', '#bar').disabled"), what="the volume of the TV")
    return linked


def there(app, room, number):
    """That song plays on the TV, and the window says so."""
    app.until(lambda: room.playing and room.playing["videoId"] == f"song{number:07d}" and room.playing["state"] == PLAYING, what=f"song {number} on the TV")
    app.wait(f"!!T.named('Playing on Living room TV', '#bar') && !!T.named('Pause', '#bar') && {TITLE} === 'Song {number}'")


def open_sheet(app):
    app.js("T.press(T.one('#bar .cast').getAttribute('aria-label'), '#bar')")
    app.wait(f"!!T.one('{SHEET}')")


def choose(app, name):
    open_sheet(app)
    app.press(name, SHEET)


def rows(app):
    """What stands in the sheet: the names, what is said about them, and which one is chosen."""
    return app.js(f"T.all('{SHEET} [role=radio]').map((row) => [row.innerText.replace(/\\s*\\n\\s*/g, ' | '), row.getAttribute('aria-checked') === 'true'])")


def toasts(app):
    return app.texts(".toast > span")


def test_a_tv_is_linked_with_the_code_that_it_shows(playing, room):
    open_sheet(playing)
    assert rows(playing) == [["This computer", True]]
    playing.press("Link with a TV code…", SHEET)
    playing.wait(f"!!T.one('{DIALOG}')")
    playing.js(f"T.type(T.named('TV code', '{DIALOG}'), '123 456 789 012')")
    playing.press("Connect", DIALOG)
    there(playing, room, 1)
    assert not playing.js(f"!!T.one('{DIALOG}')")
    assert playing.js(f"!({HERE}) && document.getElementById('stage').hidden")
    assert playing.js("T.named('Playing on Living room TV', '#bar').getAttribute('aria-pressed')") == "true"
    playing.until(lambda: playing.library.get("tvs") == [TV], what="the TV to be remembered")


def test_a_code_that_is_wrong_can_be_corrected(playing, room):
    choose(playing, "Link with a TV code…")
    field = f"T.named('TV code', '{DIALOG}')"
    for typed, says in (("1234", "The code has 12 digits"), ("111111111111", "No TV shows this code")):
        playing.wait(f"!!{field}")
        playing.js(f"T.type({field}, '{typed}')")
        playing.press("Connect", DIALOG)
        playing.wait(f"T.one('{DIALOG} .wrong')?.innerText.startsWith({json.dumps(says)})")
        assert playing.js(f"document.activeElement === {field} && {field}.value") == typed
    playing.js(f"T.type({field}, '123456789012')")
    assert playing.js(f"T.one('{DIALOG} .wrong')") is None
    playing.press("Connect", DIALOG)
    there(playing, room, 1)


def test_the_music_goes_on_at_its_place_there_and_here_again(linked, room):
    linked.js("FakeYouTube.player.at = 42, 1")
    choose(linked, "Living room TV")
    there(linked, room, 1)
    assert 42 <= room.playing["currentTime"] < 60
    room.become(PLAYING, 90)
    linked.wait("T.one('#bar .elapsed').innerText.startsWith('1:3')")
    choose(linked, "This computer")
    linked.wait(f"{HERE} && FakeYouTube.player.getCurrentTime() >= 90 && !!T.named('Play on a TV', '#bar')")
    linked.until(lambda: room.commands("goodbye"), what="a goodbye to the TV")
    assert room.playing is None
    assert not linked.js("!!T.one('.stage-slot .on-tv')")


def test_the_songs_follow_each_other_on_the_tv(on_tv, room):
    assert on_tv.until(lambda: room.queue[1:]) == ["song0000002"]
    room.go_on()
    there(on_tv, room, 2)
    on_tv.until(lambda: room.queue[-1] == "song0000003", what="the song after that")
    assert not on_tv.js(HERE)


def test_the_buttons_are_the_tvs(on_tv, room):
    on_tv.press("Pause", "#bar")
    on_tv.until(lambda: room.playing["state"] == PAUSED, what="a pause")
    on_tv.press("Play", "#bar")
    on_tv.until(lambda: room.playing["state"] == PLAYING, what="the music to go on")
    on_tv.js("T.key('ArrowRight', { shiftKey: true })")
    on_tv.until(lambda: room.commands("seekTo"), what="a jump")
    on_tv.press("Next", "#bar")
    there(on_tv, room, 2)


def test_somebody_uses_the_tvs_own_remote_control(on_tv, room):
    room.become(PAUSED, 30)
    on_tv.wait("!!T.named('Play', '#bar') && T.one('#bar .elapsed').innerText === '0:30'")
    room.become(PLAYING, 31)
    on_tv.wait("!!T.named('Pause', '#bar')")


def test_the_volume_is_the_tvs(on_tv, room):
    volume = "T.named('Volume', '#bar')"
    on_tv.wait(f"Math.round({volume}.value) === 30")
    room.tell("onVolumeChanged", volume=55, muted="false")
    on_tv.wait(f"Math.round({volume}.value) === 55")
    on_tv.js(f"T.type({volume}, 70)")
    on_tv.until(lambda: room.volume["volume"] == 70, what="another volume")
    on_tv.press("Mute", "#bar")
    on_tv.until(lambda: room.volume["muted"] == "true", what="silence")
    on_tv.wait("!!T.named('Unmute', '#bar')")
    choose(on_tv, "This computer")
    on_tv.wait(f"{HERE} && !!T.named('Mute', '#bar') && Math.round({volume}.value) === 80 && FakeYouTube.player.volume === 64")
    assert on_tv.api.settings()["volume"] == 0.8


def test_an_advert_there(on_tv, room):
    room.tell("adPlaying", adState=1, isSkipEnabled="false")
    on_tv.wait(f"T.one('{NOTICE}')?.innerText.trim() === 'YouTube is playing an ad. Your song follows.'")
    room.tell("adPlaying", adState=1, isSkipEnabled="true")
    on_tv.press("Skip", NOTICE)
    on_tv.until(lambda: room.commands("skipAd"), what="the advert to be skipped")
    room.tell("onAdStateChange", adState=0)
    on_tv.wait(f"!T.one('{NOTICE}')")


def test_somebody_chooses_something_else_there(on_tv, room):
    room.play("something01")
    on_tv.wait(f"T.one('{NOTICE}')?.innerText.includes('Something else is playing on Living room TV now.') && !!T.named('Play', '#bar')")
    on_tv.press("Play here", NOTICE)
    on_tv.wait(f"{HERE} && !T.one('{NOTICE}')")
    on_tv.until(lambda: room.commands("goodbye"), what="a goodbye to the TV")
    assert room.playing["videoId"] == "something01", "what somebody has chosen there plays on"


def test_files_can_only_play_here(on_tv, room, red_record):
    on_tv.go("local")
    on_tv.press("Play", "#main .head")
    on_tv.wait(f"T.one('{NOTICE}')?.innerText.includes(\"Your own files can't play in the TV's YouTube app.\")")
    on_tv.until(lambda: not room.playing, what="silence on the TV")
    assert not on_tv.window.amplifier.players, "nor does anything sound here"
    on_tv.press("Play here", NOTICE)
    on_tv.wait(f"{TITLE} === 'Red tune' && !!T.named('Pause', '#bar') && !!T.named('Play on a TV', '#bar')")
    assert on_tv.window.amplifier.players


def test_a_tv_that_is_switched_off(on_tv, room):
    room.switch(False)
    on_tv.wait(f"!!T.named('Looking for Living room TV', '#bar') && T.one('{NOTICE}')?.innerText.trim() === 'Looking for Living room TV…'")
    on_tv.until(lambda: "“Living room TV” is no longer connected. Was it switched off?" in toasts(on_tv), what="what has happened")
    on_tv.wait("!!T.named('Play on a TV', '#bar') && !!T.named('Play', '#bar')")
    assert not on_tv.js(HERE), "nobody wants to be startled"
    on_tv.press("Play", "#bar")
    on_tv.wait(HERE)


def test_a_tv_that_does_not_answer(linked, room):
    room.on = False
    choose(linked, "Living room TV")
    linked.wait(f"!!T.named('Connecting to Living room TV', '#bar') && T.one('{SHEET}').innerText.includes('Connecting…')")
    linked.until(lambda: "“Living room TV” doesn't answer. Is it on, with the YouTube app open?" in toasts(linked), what="what is wrong")
    assert linked.js(f"{HERE} && !!T.named('Play on a TV', '#bar')"), "the music has never stopped"
    assert rows(linked)[0] == ["This computer", True]


def test_which_tvs_have_youtube_open(driver, room, songs):
    driver.library.put("tvs", [TV, KITCHEN])
    app = begin(driver.open(), songs)
    open_sheet(app)
    app.wait(f"T.one('{SHEET}').innerText.includes('isn')")
    assert rows(app) == [["This computer", True], ["Living room TV", False], ["Kitchen TV | YouTube isn't open there", False]]


def test_without_a_connection_to_youtube(linked, room):
    room.reachable = False
    open_sheet(linked)
    linked.wait(f"T.one('{SHEET}').innerText.includes(\"Can't reach YouTube. Check your internet connection.\")")


def test_a_tv_can_be_forgotten(on_tv, room):
    open_sheet(on_tv)
    assert rows(on_tv) == [["This computer", False], ["Living room TV", True]]
    on_tv.press("Forget Living room TV", SHEET)
    on_tv.wait(HERE)
    on_tv.until(lambda: on_tv.library.get("tvs") == [], what="the TV to be forgotten")
    if not on_tv.js(f"!!T.one('{SHEET}')"):
        open_sheet(on_tv)
    assert rows(on_tv) == [["This computer", True]]


def test_not_together_with_a_party(on_tv, room):
    with FakeNtfy() as service:
        on_tv.api.call("setSetting", ["partyServer", service.name])
        on_tv.window.page.tell({"type": "setting", "key": "partyServer", "value": service.name})
        on_tv.window.activate_action("win.listen-together", None)
        on_tv.press("Start a party", "dialog")
        on_tv.wait(f"!!T.one('.party-code') && {HERE} && !!T.named('Play on a TV', '#bar')")
        on_tv.until(lambda: room.commands("goodbye"), what="a goodbye to the TV")
        on_tv.press("Done", "dialog")
        open_sheet(on_tv)
        assert "Not while you listen together." in on_tv.js(f"T.one('{SHEET}').innerText")
        assert on_tv.js(f"T.named('Living room TV', '{SHEET}').disabled")


def test_when_the_app_ends_the_music_there_ends_too(on_tv, room):
    on_tv.window.destroy()
    on_tv.until(lambda: room.commands("goodbye"), what="a goodbye to the TV")
    assert room.playing is None


def test_it_goes_on_there_after_a_crash(on_tv, room):
    room.become(PLAYING, 70)
    on_tv.wait("T.one('#bar .elapsed').innerText.startsWith('1:1')")
    on_tv.until_kept()
    room.heard.clear()
    on_tv.window.page.view.terminate_web_process()
    on_tv.until(lambda: not on_tv.alive(), what="the page to be gone")
    on_tv.until(on_tv.alive, what="a new page")
    there(on_tv, room, 1)
    assert not on_tv.js(f"!!({HERE})")
    assert room.commands("goodbye") == []


def test_what_it_looks_like(on_tv):
    """The cover takes the place of the video, and says where the music is."""
    chip = "T.one('#now .stage-slot .on-tv')"
    assert on_tv.js(f"{chip}.innerText.trim()") == "Living room TV"
    assert on_tv.js(f"T.contrast({chip})") >= 4.5
    on_tv.js(f"{chip}.click()")
    on_tv.wait(f"!!T.one('{SHEET}')")
    box = on_tv.js(f"(() => {{ const b = T.one('{SHEET}').getBoundingClientRect(); return [b.left, b.top, innerWidth - b.right, innerHeight - b.bottom]; }})()")
    assert min(box) >= 0


def test_the_sign_on_the_cover_can_be_read_in_the_large_view(on_tv):
    on_tv.press("Large view", "#bar")
    chip = "T.one('#large .stage-slot .on-tv')"
    on_tv.wait(f"!!{chip}")
    assert on_tv.js(f"T.contrast({chip})") >= 4.5
    ground = on_tv.js(f"getComputedStyle({chip}).backgroundColor")
    assert "/" not in ground and not ground.startswith("rgba("), "the cover would shine through"


@pytest.mark.parametrize("size", [(900, 760), (600, 800)])
def test_without_the_panel_a_notice_has_a_place_of_its_own(driver, room, songs, size):
    driver.library.put("tvs", [TV])
    app = begin(driver.open(size=size), songs)
    app.js("T.key('p')")
    app.press("Living room TV", SHEET)
    app.wait("!!T.named('Playing on Living room TV', '#bar')")
    app.until(lambda: room.playing and room.playing["state"] == PLAYING, what="the music on the TV")
    assert not app.js("T.one('#floating')?.offsetHeight")
    room.play("something01")
    app.wait("T.one('#floating .notice')?.innerText.includes('Something else is playing')")
    assert not app.js("T.one('#floating .stage-slot')"), "there is no video"
    app.js("T.key('c')")  # there are no captions, and a message says so
    app.wait("!!T.one('.toast')")
    boxes = app.js("['#floating .notice', '.toast', '#bar'].map((name) => { const b = T.one(name).getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })")
    for i, one in enumerate(boxes):
        for other in boxes[:i]:
            assert one[0] >= other[2] or one[2] <= other[0] or one[1] >= other[3] or one[3] <= other[1], f"{one} lies on {other}"
    app.press("Play here", "#floating .notice")
    app.wait(f"{HERE} && !T.one('#floating .notice') && !!T.one('#floating .stage-slot')")


def test_the_keyboard(linked, room):
    linked.js("T.key('p')")
    linked.wait(f"!!T.one('{SHEET}')")
    linked.js("T.key('Escape')")
    linked.wait(f"!T.one('{SHEET}')")


def test_in_a_narrow_window(driver, room, songs):
    driver.library.put("tvs", [TV])
    app = begin(driver.open(size=(600, 800)), songs)
    assert not app.js("!!T.one('#bar .cast')")
    app.press("More options", "#bar")
    app.press("Play on a TV…", ".menu")
    app.press("Living room TV", SHEET)
    app.wait("!!T.named('Playing on Living room TV', '#bar')")
    app.js("T.key('p')")
    app.wait(f"!!T.one('{SHEET}')")


# ---- TVs in the network

def hint(app):
    return app.js(f"T.one('{SHEET} .hint')?.innerText")


def looks(app):
    return app.js(f"!!T.one('{SHEET} .spinner')")


def test_a_tv_in_the_network_is_found_and_youtube_opens_there(home, room, app, songs):
    playing = begin(app, songs)
    television = home.add(DialTv(room))
    television.takes = 0.5
    open_sheet(playing)
    playing.wait(f"T.named('Living room TV', '{SHEET}')")
    playing.press("Living room TV", SHEET)
    playing.wait("!!T.named('Connecting to Living room TV', '#bar')")
    assert playing.js(HERE), "until then the music goes on here"
    there(playing, room, 1)
    playing.until(lambda: playing.library.get("tvs") == [FOUND], what="the TV to be remembered")


def test_a_tv_with_google_cast(home, room, app, songs):
    playing = begin(app, songs)
    home.add(CastTv(room, name="Bedroom"))
    open_sheet(playing)
    playing.wait(f"T.named('Bedroom', '{SHEET}')")
    playing.press("Bedroom", SHEET)
    playing.wait(f"!!T.named('Playing on Bedroom', '#bar') && {TITLE} === 'Song 1'")
    playing.until(lambda: room.playing and room.playing["videoId"] == "song0000001", what="the song on the TV")


def test_while_it_looks_and_when_there_is_none(home, app, songs):
    playing = begin(app, songs)
    open_sheet(playing)
    assert looks(playing) and hint(playing) == "Looking for TVs in your network…"
    playing.wait(f"!T.one('{SHEET} .spinner')")
    assert hint(playing) == "No TV found in your network. You can also link one with a code."
    assert rows(playing) == [["This computer", True]]


def test_nothing_jumps_when_tvs_turn_up(home, app, songs, monkeypatch):
    """Somebody may be about to click."""
    monkeypatch.setattr(nearby, "LOOKS_FOR", 4)
    playing = begin(app, songs)
    open_sheet(playing)
    tops = f"T.all('{SHEET} [role=radio]').map((row) => Math.round(row.getBoundingClientRect().top))"
    seen = [playing.js(tops)]
    attic, bedroom = ({"id": None, "name": name, "devices": [f"dial:{name}"]} for name in ("Attic", "Bedroom"))
    for tvs in ([bedroom], [attic, bedroom]):
        playing.window.page.tell({"type": "nearby", "tvs": tvs})
        playing.wait(f"{tops}.length === {len(seen) + 1}")
        seen.append(playing.js(tops))
    assert seen[0] == seen[2][:1] and seen[1] == seen[2][:2]
    assert looks(playing) and [name for name, _ in rows(playing)] == ["This computer", "Bedroom", "Attic"]
    playing.press("Bedroom", SHEET)
    playing.wait(f"T.one('{SHEET} small')?.innerText === 'Connecting…'")
    assert playing.js(tops) == seen[2]


def test_a_tv_that_does_not_open_youtube(home, room, app, songs):
    playing = begin(app, songs)
    home.add(DialTv(room)).opens = 403
    open_sheet(playing)
    playing.wait(f"T.named('Living room TV', '{SHEET}')")
    playing.press("Living room TV", SHEET)
    playing.until(lambda: toasts(playing) == ["“Living room TV” doesn't open YouTube. Open it there yourself, and try again."], what="the reason")
    assert playing.js(f"{HERE} && !!T.named('Play on a TV', '#bar')")
    assert not playing.library.get("tvs")


def test_a_tv_that_was_used_before(home, room, driver, songs):
    driver.library.put("tvs", [FOUND])
    playing = begin(driver.open(), songs)
    open_sheet(playing)
    playing.wait(f"!T.one('{SHEET} .spinner')")
    assert rows(playing) == [["This computer", True], ["Living room TV | Not found in your network", False]]
    playing.js("T.key('Escape')")
    home.add(DialTv(room))
    open_sheet(playing)
    playing.until(lambda: rows(playing) == [["This computer", True], ["Living room TV", False]], what="the TV to be found")
    playing.press("Living room TV", SHEET)
    there(playing, room, 1)
