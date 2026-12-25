"""The listener's account at YouTube Music while the window is open. Nothing goes to the internet: `fake_music.py` answers."""

import pytest
from gi.repository import Soup

from tests.fake_music import Channel
from tests.gui.test_accounts import page
from tests.gui.test_leaving import ends


def shown(app):
    """What the web view would show YouTube: {name: cookie}."""
    found = []
    jar = app.view.get_network_session().get_cookie_manager()
    jar.get_all_cookies(None, lambda _jar, result: found.append(jar.get_all_cookies_finish(result)))
    app.until(lambda: found, what="the cookies")
    return {cookie.get_name(): cookie for cookie in found[0]}


def proof(app):
    cookie = shown(app).get("SAPISID")
    return cookie and cookie.get_value()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """Nobody waits for the account in a test."""
    monkeypatch.setattr("musify.keeper.FIRST", 0.1)
    monkeypatch.setattr("musify.keeper.SOON", 0.1)


@pytest.fixture
def filled(driver):
    """Ann has something in her library."""
    driver.ann.liked = [{"id": f"liked{n}", "title": f"Liked {n}"} for n in range(5)]
    driver.ann.artists = [{"id": "UC1", "title": "Uno"}]
    driver.ann.playlists = [{"id": "PLtrip", "title": "Road trip", "own": True, "songs": [{"id": "a", "title": "A", "entry": "SETa"}]}]
    return driver


@pytest.fixture
def signed_in(filled):
    filled.api.account.use_browser()
    return filled


@pytest.fixture
def app(signed_in):
    app = signed_in.open()
    app.until(lambda: app.api.sync.compared, what="the first comparison")
    app.wait("T.texts('#library .item .title').includes('Uno')")
    return app


# ---- YouTube's player


def test_a_visitor_shows_nothing(filled):
    app = filled.open()
    assert app.view.is_loading() or app.alive()
    assert shown(app) == {} and app.js("document.documentElement.dataset.ready") == "yes"
    app.pump(0.3)
    assert app.pages.music.asked == [], "nobody is asked for an account that isn't there"


def test_the_player_gets_the_sign_in_before_anything_is_loaded(signed_in):
    signed_in.open(wait=False)
    assert not signed_in.view.is_loading(), "it waits for that"
    signed_in.wait("document.documentElement?.dataset.ready === 'yes'")
    cookie = shown(signed_in)["SAPISID"]
    assert (cookie.get_value(), cookie.get_domain(), cookie.get_path()) == ("proof/1", ".youtube.com", "/")
    assert cookie.get_secure() and cookie.get_same_site_policy() == Soup.SameSitePolicy.NONE, "or it wouldn't be shown to a player on this page"
    assert cookie.get_expires().to_unix() > 2 * 10**9


def test_a_sign_in_that_is_over_soon_is_left_out(signed_in, monkeypatch):
    fine, over = ({"name": name, "value": "1", "domain": ".youtube.com", "path": "/", "expires": expires, "secure": True, "hidden": True, "same": "lax"}
                  for name, expires in (("FINE", 0), ("OVER", 1_700_000_000)))
    monkeypatch.setattr(signed_in.api.account, "cookies", lambda: [fine, over])
    cookies = shown(signed_in.open())
    assert list(cookies) == ["FINE"] and cookies["FINE"].get_http_only() and cookies["FINE"].get_same_site_policy() == Soup.SameSitePolicy.LAX


def test_connecting_while_a_song_plays(filled, songs):
    app = filled.open()
    app.window.page.tell({"type": "files", "tracks": songs[:3]})
    app.wait("FakeYouTube.player?.getCurrentTime() > 0")
    app.api.account.use_browser()
    app.until(lambda: proof(app) == "proof/1", what="the sign-in")
    app.pump(0.2)
    assert app.js("FakeYouTube.opened") == 1 and app.js("FakeYouTube.player.getPlayerState()") == 1, "the song goes on"
    app.press("Next", "#bar")
    app.wait("FakeYouTube.opened === 2 && T.one('#bar .title').innerText === 'Song 2' && FakeYouTube.player.getCurrentTime() > 0")
    app.press("Next", "#bar")
    app.wait("FakeYouTube.log.at(-1).includes('song0000003')")
    assert app.js("FakeYouTube.opened") == 2


def test_leaving(app):
    app.api.sync.leave(keep=False)
    app.until(lambda: not shown(app), what="the sign-in to go")
    app.wait("!T.texts('#library .item .title').includes('Uno') && !T.texts('#library .item .title').includes('Road trip')")


def test_many_changes_at_once(app):
    """The last one counts, whatever is still on its way of those before it."""
    for number in range(2, 8):
        app.pages.music.signed_in[f"proof/{number}"] = [[app.ann]]
        app.browser.jars["first"] = f"proof/{number}"
        app.api.account.use_browser()
    app.pump(0.4)
    assert proof(app) == "proof/7"
    app.api.account.use_browser()
    app.api.account.leave()
    app.pump(0.4)
    assert shown(app) == {}


# ---- what comes and goes


def test_everything_comes_by_itself(app):
    assert len(app.library.liked()) == 5
    app.wait("T.texts('#library .item .title').includes('Road trip')")
    app.go("liked")
    app.wait("T.texts('#main .row .title').includes('Liked 4')")


def test_what_comes_later_disturbs_nobody(app, songs):
    app.go("playlist", app.library.create_playlist("Long", songs * 4))
    app.wait("T.all('#main .row').length > 5")
    app.js("(() => { window.before = T.one('#main .page'); before.scrollTop = 300; })()")
    app.ann.artists.insert(0, {"id": "UC2", "title": "Due"})
    app.window.keeper.compare()
    app.wait("T.texts('#library .item .title').includes('Due')")
    app.pump(0.1)
    assert app.js("[T.one('#main .page') === before, before.scrollTop]") == [True, 300]


def test_a_heart_is_told_soon(app, songs):
    app.window.page.tell({"type": "files", "tracks": songs[:1]})
    app.press("Add to Liked Songs", "#bar")
    app.until(lambda: app.ann.liked[0]["id"] == songs[0]["id"], what="the account to know it")
    app.press("Remove from Liked Songs", "#bar")
    app.until(lambda: app.ann.liked[0]["id"] == "liked0", what="the account to know that too")


def test_without_a_connection_it_is_told_later(app, songs):
    app.pages.music.down = True
    app.window.page.tell({"type": "files", "tracks": songs[:1]})
    app.press("Add to Liked Songs", "#bar")
    app.until(lambda: app.window.keeper.trouble, what="a try")
    assert app.ann.liked[0]["id"] == "liked0" and app.api.sync.waiting == 1
    app.pages.music.down = False
    app.window._network_changed(True)
    app.until(lambda: app.ann.liked[0]["id"] == songs[0]["id"], what="the account to know it")
    app.until(lambda: not app.window.keeper.trouble, what="the end of the trouble")


def test_what_was_changed_last_is_still_told(app, songs, monkeypatch):
    monkeypatch.setattr("musify.keeper.SOON", 60)
    app.window.page.tell({"type": "files", "tracks": songs[:1]})
    app.press("Add to Liked Songs", "#bar")
    app.until(lambda: app.api.sync.waiting, what="the heart")
    app.window.quit()
    assert ends(app)
    assert app.ann.liked[0]["id"] == songs[0]["id"]


def test_coming_back_to_the_window(app, monkeypatch):
    """Something was liked on the phone meanwhile."""
    monkeypatch.setattr("musify.sync.GLANCE", 0)
    app.ann.liked.insert(0, {"id": "phone", "title": "From the phone"})
    app.window.is_active = lambda: True
    app.window.notify("is-active")
    app.until(lambda: "phone" in app.library.liked_ids(), what="what was liked on the phone")
    app.pages.music.asked.clear()
    app.window.is_active = lambda: False
    app.window.notify("is-active")
    app.pump(0.2)
    assert app.pages.music.asked == [], "going away is no reason to look"


def test_it_looks_every_hour(app, monkeypatch):
    looked = []
    monkeypatch.setattr(app.api.sync, "round", lambda **how: looked.append(how))
    app.window.keeper.each_hour()
    app.until(lambda: looked, what="a look")


def test_nothing_goes_on_without_the_window(app):
    keeper = app.window.keeper
    app.window.destroy()
    app.pages.music.asked.clear()
    app.api.sync.on_wish()
    app.api.sync.on_change()
    app.api.on_account()
    keeper.look()
    app.pump(0.3)
    assert app.pages.music.asked == []


# ---- when it can't be used any more


def test_signed_out_at_the_browser(app):
    app.pages.music.signed_in.clear()
    app.window.keeper.compare()
    app.wait("T.texts('#toasts .toast').some((t) => t.includes(\"You're no longer signed in to YouTube in Firefox\"))")
    app.until(lambda: not shown(app), what="the sign-in to go")
    assert "Uno" in app.texts("#library .item .title"), "the library stays"
    app.press("Connect again", "#toasts")
    app.until(app.dialog, what="the preferences")
    app.until(lambda: page(app) == "YouTube Music", what="the page about it")


def test_the_library_leads_to_the_account(filled):
    app = filled.open()
    app.press("Add to your library", "#library")
    app.press("Connect YouTube Music", "[role=menu]")
    app.until(app.dialog, what="the preferences")
    app.until(lambda: page(app) == "YouTube Music", what="the page about it")


def test_who_is_connected_is_not_asked_to(app):
    app.press("Add to your library", "#library")
    app.wait("!!T.named('New playlist', '[role=menu]')")
    assert not app.js("T.named('Connect YouTube Music', '[role=menu]')")
    app.pages.music.signed_in.clear()
    app.window.keeper.compare()
    app.until(lambda: app.api.account.about()["out"], what="the end")
    app.wait("!!T.one('#toasts .toast')")
    app.press("Add to your library", "#library")
    app.wait("!!T.named('Connect YouTube Music', '[role=menu]')")


def test_signed_in_at_the_browser_again(app, monkeypatch):
    monkeypatch.setattr("musify.keeper.AGAIN", 0)
    accounts = app.pages.music.signed_in.pop("proof/1")
    app.window.keeper.compare()
    app.until(lambda: app.api.account.about()["out"], what="the end")
    app.until(lambda: not shown(app), what="the sign-in to go")
    app.pages.music.signed_in["proof/2"] = accounts
    app.browser.jars["first"] = "proof/2"
    app.ann.artists.insert(0, {"id": "UC2", "title": "Due"})
    app.window.is_active = lambda: True
    app.window.notify("is-active")
    app.until(lambda: proof(app) == "proof/2", what="the new sign-in")


def test_somebody_else_is_signed_in_there_now(app):
    app.pages.music.signed_in["proof/1"] = [[Channel("Ben Example", "@ben", "222")]]
    app.window.keeper.compare()
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Somebody else is signed in to YouTube in Firefox now'))")
    assert len(app.library.liked()) == 5


def test_it_is_said_once_that_the_sign_in_is_gone(app):
    app.browser.jars.clear()
    for said in (1, 0):
        app.window.destroy()
        app.pump(0.05)
        app.open()
        app.pump(0.5)
        assert app.js("T.texts('#toasts .toast').filter((t) => t.includes('YouTube in Firefox')).length") == said


# ---- pages


def test_what_was_heard_on_all_devices(app):
    app.ann.history = [("Today", [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]), ("Last week", [{"id": "a", "title": "A"}])]
    app.go("history")
    app.wait("T.one('#main h1')?.innerText === 'Your listening'")
    app.press("YouTube Music", "#main .tabs")
    app.wait("T.all('#main .row').length === 3")
    assert app.texts("#main .row .title") == ["A", "B", "A"]
    assert app.texts("#main .row .c-played") == ["Today", "Today", "Last week"]
    assert not app.js("T.named('Clear history', '#main')"), "that is about what was heard here"
    app.go("home")
    app.wait("!T.one('#main .row .c-played')")
    app.window.page.tell({"type": "back"})
    app.wait("T.all('#main .row').length === 3 && T.one('#main .tabs [aria-selected=true]').innerText === 'YouTube Music'")


def test_the_history_without_a_connection(app):
    app.pages.music.down = True
    app.go("history", "there")
    app.wait("T.one('#main .empty')?.innerText.includes(\"Can't reach YouTube Music\")")
    app.pages.music.down = False
    app.press("Try again", "#main")
    app.wait("T.one('#main .empty')?.innerText.includes('Nothing here yet')")
    app.press("History", "#main .tabs")
    app.wait("T.one('#main .empty')?.innerText.includes('Nothing played yet')")


def test_no_account_no_history_of_one(filled):
    app = filled.open()
    app.go("history", "there")
    app.wait("T.one('#main h1')?.innerText === 'Your listening'")
    assert app.texts("#main .tabs button") == ["Most played", "History"]
    assert app.js("T.one('#main .tabs [aria-selected=true]').innerText") == "History"


def test_another_person_sees_another_start_page(filled):
    app = filled.open()
    app.wait("T.all('#main .card').length > 0")
    asked = len([1 for endpoint, body, _ in app.pages.calls if body.get("browseId") == "FEmusic_home"])
    app.api.account.use_browser()
    app.until(lambda: len([1 for endpoint, body, _ in app.pages.calls if body.get("browseId") == "FEmusic_home"]) > asked, what="the new page")
    app.wait("T.all('#main .card').length > 0")
