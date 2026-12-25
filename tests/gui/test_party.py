"""Listening together, with a friend who has a player and a party of their own; see friend.py."""

import json

import pytest

from musify.webpage import GLib
from tests.fake_ntfy import FakeNtfy
from tests.gui.friend import Friend
from tests.made_up import panel_row

DIALOG = "dialog[aria-label=\"Listen together\"]"
TITLE = "T.one('#bar .title')?.innerText"
PLACE = "FakeYouTube.player.getCurrentTime()"


@pytest.fixture
def service(driver):
    with FakeNtfy() as running:
        driver.api.call("setSetting", ["partyServer", running.name])
        driver.api.call("setSetting", ["partyName", "Ann"])
        yield running


@pytest.fixture
def ben(service, songs):
    made = Friend("Ben", songs, service)
    yield made
    made.close()


@pytest.fixture
def app(driver, service):
    return driver.open()


@pytest.fixture
def playing(app, songs):
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.press("Play", "#main")
    app.wait(f"FakeYouTube.player?.getPlayerState() === 1 && {TITLE} === 'Song 1'")
    return app


def open_dialog(app):
    app.window.activate_action("win.listen-together", None)
    app.wait(f"!!T.one('{DIALOG}')")


def close_dialog(app):
    app.press("Done", DIALOG)
    app.wait(f"!T.one('{DIALOG}')")


def start(app):
    """Gives the code of the new party."""
    open_dialog(app)
    app.press("Start a party", DIALOG)
    app.wait("!!T.one('.party-code')")
    return app.js("T.one('.party-code').innerText.replace(/\\s/g, '')")


def join(app, text):
    open_dialog(app)
    app.js(f"T.type(T.named('Code or invitation', '{DIALOG}'), {json.dumps(text)})")
    app.press("Join", DIALOG)


def people(app):
    return app.texts(".people li")


def toasts(app):
    return app.texts(".toast > span")


def plays(app, song):
    app.wait(f"{TITLE} === {json.dumps(song)} && FakeYouTube.player?.getPlayerState() === 1")


def near(app, ben):
    """Both hear the same place of the same song."""
    app.until(lambda: abs(app.js(PLACE) - ben.js("friend.player.time().pos")) < 1.4 and app.js(TITLE) == ben.js("friend.player.track?.title"),
              what="the same place in the same song")


def test_a_friend_listens_along(playing, ben):
    code = start(playing)
    playing.wait("T.one('.people li').innerText.includes('Ann')")
    ben.join(code)
    playing.wait("T.all('.people li').length === 2")
    assert [line.replace("\n", " ") for line in people(playing)] == ["A Ann You lead", "B Ben"]
    assert toasts(playing) == [], "the window shows who came"
    close_dialog(playing)
    ben.wait("friend.player.track?.title === 'Song 1' && friend.player.status === 'playing'")
    near(playing, ben)
    assert ben.js("friend.next") == [f"Song {n}" for n in range(2, 11)]
    playing.press("Next", "#bar")
    ben.wait("friend.player.track?.title === 'Song 2' && friend.player.status === 'playing'")
    near(playing, ben)
    playing.press("Pause", "#bar")
    ben.wait("friend.player.status === 'paused'")


def test_who_comes_and_goes_is_told(playing, ben):
    code = start(playing)
    close_dialog(playing)
    ben.join(code)
    playing.wait("T.texts('.toast > span').includes('Ben is listening along')")
    ben.do("friend.party.leave()")
    playing.wait("T.texts('.toast > span').includes('Ben left')")


def test_what_the_friend_does_happens_here_too(playing, ben):
    ben.join(start(playing))
    close_dialog(playing)
    ben.do("friend.player.next()")
    plays(playing, "Song 2")
    playing.wait("T.texts('.toast > span').includes('Ben went to the next song')")
    ben.do("friend.player.pause()")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")
    ben.do(f"friend.player.arrange('add', {json.dumps([ben.songs[7]])})")
    playing.wait("T.texts('.toast > span').includes('Ben added “Song 8”')")
    playing.wait("T.one('#now .queue-heading')?.innerText.startsWith('Next in the queue')")


def test_many_songs_from_a_friend_are_looked_up(playing, ben):
    many = [{**ben.songs[0], "id": f"more{n:07d}", "title": f"More {n}"} for n in range(14)]
    found = [{"content": panel_row(song["id"], song["title"])} for song in many]
    playing.pages.answers.insert(0, (lambda endpoint, *_: endpoint == "music/get_queue",
                                     lambda body, _token: {"queueDatas": [row for row, song in zip(found, many, strict=True) if song["id"] in body["videoIds"]]}))
    ben.join(start(playing))
    close_dialog(playing)
    ben.do(f"friend.player.playList({json.dumps(many)}, 0)")
    plays(playing, "More 0")
    playing.wait("T.texts('#now .queue-row .title').includes('More 9')")


def test_listening_along_and_leaving(playing, ben):
    ben.play(4, 5, 6, at=30)
    code = ben.start()
    join(playing, f"Listen along with me in Musify: {code.lower()}")
    plays(playing, "Song 5")
    assert [line.replace("\n", " ") for line in people(playing)] == ["B Ben Leads", "A Ann You"]
    near(playing, ben)
    close_dialog(playing)
    assert playing.texts("#now .queue-row .title") == ["Song 6", "Song 7"]
    playing.press("Next", "#bar")
    ben.wait("friend.player.track?.title === 'Song 6'")
    near(playing, ben)
    open_dialog(playing)
    playing.press("Leave the party", DIALOG)
    playing.wait(f"!T.one('{DIALOG}') && {TITLE} === 'Song 1'")
    ben.until(lambda: "Ann left" in ben.told, what="Ben to hear of it")
    assert playing.js("FakeYouTube.player.getPlayerState()") != 1, "the own music waits"
    assert playing.texts("#now .queue-row .title")[0] == "Song 2"


def test_the_own_music_is_what_is_remembered(playing, ben):
    ben.play(4, 5)
    join(playing, ben.start())
    plays(playing, "Song 5")
    playing.pump(1.5)
    session = playing.library.get("session")
    assert [track["title"] for track in [entry["track"] for entry in session["queue"]["entries"]]][0] == "Song 1"


def test_only_whoever_leads_may_choose(playing, ben):
    ben.play(4, 5)
    join(playing, ben.start(open=False))
    plays(playing, "Song 5")
    assert "Only Ben chooses the music" in playing.js(f"T.one('{DIALOG}').innerText")
    close_dialog(playing)
    playing.press("Next", "#bar")
    playing.wait("T.texts('.toast > span').includes('Only Ben chooses the music in this party')")
    assert playing.js(TITLE) == "Song 5"
    playing.press("Pause", "#bar")
    playing.wait("FakeYouTube.player.getPlayerState() === 2")
    assert ben.js("friend.player.status") == "playing"
    playing.pump(2)
    playing.press("Play", "#bar")
    playing.wait("FakeYouTube.player.getPlayerState() === 1")
    near(playing, ben)


def test_the_leader_decides_who_may_choose_and_who_may_stay(playing, ben):
    ben.join(start(playing))
    playing.wait("T.all('.people li').length === 2")
    playing.press("Everybody can choose the music", DIALOG)
    ben.wait("friend.party.lead.open === false")
    assert ben.js("friend.party.mayChoose") is False
    playing.js("T.named('Remove Ben from the party', 'dialog').focus()")
    playing.press("Remove Ben from the party", DIALOG)
    playing.wait("T.all('.people li').length === 1")
    assert playing.js("document.activeElement === T.named('Done', 'dialog')"), "the keyboard stays in the window"
    ben.wait("friend.party.role === null")
    assert ben.told[-1] == "Ann took you out of the party"


def test_ending_the_party(playing, ben):
    ben.join(start(playing))
    playing.press("End the party", DIALOG)
    playing.wait(f"!T.one('{DIALOG}') && !T.named('Listening together with Ben', '#bar')")
    ben.wait("friend.party.role === null")
    assert ben.told[-1] == "Ann ended the party"
    assert playing.js("FakeYouTube.player.getPlayerState()") == 1, "the music goes on"


def test_the_bar_shows_that_others_listen_along(playing, ben):
    assert not playing.js("!!T.one('#bar .party')")
    code = start(playing)
    close_dialog(playing)
    assert playing.js("T.one('#bar .party').title") == "Nobody is listening along yet"
    ben.join(code)
    playing.wait("T.one('#bar .party').title === 'Listening together with Ben'")
    assert playing.js("T.one('#bar .party').innerText") == "2"
    playing.press("Listening together with Ben", "#bar")
    playing.wait(f"!!T.one('{DIALOG}')")


def test_without_a_connection(playing, ben, service):
    ben.join(start(playing))
    close_dialog(playing)
    service.open = False
    service.hang_up()
    playing.wait("T.one('#bar .party').title === 'Listening together: no connection'")
    service.open = True
    playing.wait("T.one('#bar .party').title === 'Listening together with Ben'", timeout=12)


def test_what_does_not_lead_to_a_party(app, service):
    join(app, "hello there")
    app.wait(f"T.one('{DIALOG} .wrong')?.innerText === 'There is no code in that. One looks like K7PM-2QXD.'")
    app.js(f"T.type(T.named('Code or invitation', '{DIALOG}'), 'K7PM-2QXD@999.1.1.1:99999')")
    app.wait(f"!T.one('{DIALOG} .wrong')")
    app.press("Join", DIALOG)
    app.wait(f"T.one('{DIALOG} .wrong')?.innerText === '“999.1.1.1:99999” isn\\'t the address of a message service'")
    assert app.js(f"T.named('Code or invitation', '{DIALOG}').value") == "K7PM-2QXD@999.1.1.1:99999", "it can be corrected"


def test_a_party_starts_whatever_is_in_the_field_for_a_code(playing):
    join(playing, "hello there")
    playing.wait(f"!!T.one('{DIALOG} .wrong')")
    playing.press("Start a party", DIALOG)
    playing.wait("!!T.one('.party-code')")


def test_enter_after_the_name_joins_if_there_is_a_code(app, service):
    open_dialog(app)
    app.js(f"T.type(T.named('Code or invitation', '{DIALOG}'), 'K7PM-2QXD@{service.name}')")
    app.js(f"T.key('Enter', {{}}, T.named('Your name', '{DIALOG}'))")
    app.wait(f"T.one('{DIALOG}').innerText.includes('Looking for the party')")


def test_giving_up_the_search_for_a_party(app, service):
    join(app, f"K7PM-2QXD@{service.name}")
    app.wait(f"T.one('{DIALOG}').innerText.includes('Looking for the party')")
    app.press("Cancel", DIALOG)
    app.wait(f"!!T.named('Start a party', '{DIALOG}')")
    app.until(lambda: not service.listeners, what="the connection to end")


def test_a_party_goes_on_after_a_crash(playing, ben):
    ben.join(start(playing))
    playing.wait("T.all('.people li').length === 2")
    playing.pump(0.3)
    playing.view.terminate_web_process()
    playing.until(lambda: playing.alive() and playing.js("document.documentElement.dataset.ready === 'yes'"), what="the new page")
    plays(playing, "Song 1")
    playing.wait("T.one('#bar .party')?.title === 'Listening together with Ben'")
    assert ben.js("friend.party.role") == "guest"
    near(playing, ben)
    playing.press("Next", "#bar")
    ben.wait("friend.player.track?.title === 'Song 2'")


def test_listening_along_goes_on_after_a_crash(playing, ben):
    ben.play(4, 5, at=20)
    join(playing, ben.start())
    plays(playing, "Song 5")
    playing.pump(0.3)
    playing.view.terminate_web_process()
    playing.until(lambda: playing.alive() and playing.js("document.documentElement.dataset.ready === 'yes'"), what="the new page")
    plays(playing, "Song 5")
    near(playing, ben)
    assert ben.js("friend.names") == ["Ben", "Ann"]


def test_the_others_hear_that_the_app_has_ended(playing, ben):
    ben.join(start(playing))
    playing.window.destroy()
    ben.wait("friend.party.role === null")
    assert ben.told[-1] == "Ann ended the party"


def test_the_leaders_own_files_play_only_there(playing, ben, red_record):
    ben.play(4, 5)
    join(playing, ben.start())
    plays(playing, "Song 5")
    close_dialog(playing)
    ben.do(f"Object.assign(friend.player.engines, {{ files: friend.player.engines.yt }}); friend.player.playList([{json.dumps(red_record)}, {json.dumps(ben.songs[6])}], 0)")
    playing.wait("T.one('#now .notice')?.innerText === 'Ben is playing a file that only they have. The next song is for everybody again.'")
    assert playing.js("FakeYouTube.player.getPlayerState()") == 2
    assert playing.texts("#now .queue-row .title") == ["Song 7"]
    ben.do("friend.player.next()")
    plays(playing, "Song 7")
    playing.wait("!T.one('#now .notice')")


def test_the_name_and_the_invitation(playing, monkeypatch):
    copied = []
    playing.window.page._actions["copy"] = copied.append
    open_dialog(playing)
    playing.js(f"T.type(T.named('Your name', '{DIALOG}'), '  Anna Lena ')")
    playing.press("Start a party", DIALOG)
    playing.wait("T.one('.people li')?.innerText.includes('Anna Lena')")
    assert playing.js("document.activeElement === T.named('Copy invitation', 'dialog')"), "that is what comes next"
    playing.until(lambda: playing.library.get("setting.partyName") == "Anna Lena", what="the name to be remembered")
    playing.press("Copy invitation", DIALOG)
    code = playing.js("T.one('.party-code').innerText.replace(/\\s/g, '')")
    playing.until(lambda: copied, what="the invitation")
    assert copied == [f"Listen along with me in Musify! Choose “Listen together” in its menu, and enter {code}"]


def test_the_name_of_the_account_is_suggested(driver, monkeypatch):
    monkeypatch.setattr(GLib, "get_real_name", lambda: "Ada Lovelace")
    app = driver.open()
    open_dialog(app)
    assert app.js(f"T.named('Your name', '{DIALOG}').value") == "Ada"


def test_the_keyboard_opens_it_and_closes_it(playing):
    playing.js("T.key('t', {}, document.body)")
    playing.wait(f"!!T.one('{DIALOG}')")
    assert playing.js("document.activeElement === T.named('Start a party', 'dialog')")
    playing.js("T.key('Escape', {}, document.activeElement)")
    playing.wait(f"!T.one('{DIALOG}')")
