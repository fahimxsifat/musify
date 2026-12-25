"""The listener's account at YouTube Music in the preferences: connecting it, what is done with it, and leaving."""

import threading
import time

import pytest
from gi.repository import Adw, Gtk, Soup

from tests.fake_music import Channel
from tests.gui.test_account import filled, quick, shown  # noqa: F401
from tests.gui.test_accounts import page, told

NAME = "YouTube Music"


def texts(app):
    """What the page of the account says: {title: what stands below it}, only what can be seen."""
    found = {}
    app.find(lambda w: isinstance(w, Adw.ActionRow) and w.get_mapped() and found.update({w.get_title(): w.get_subtitle() or ""}))
    return found


def inside(app, title, label):
    """A button in the row with that title."""
    row = app.row(title)
    return row and app.find(lambda w: isinstance(w, Gtk.Button) and w.get_label() == label and w.get_mapped(), row)


def answer(app, response):
    question = app.until(lambda: app.window.get_visible_dialog() if isinstance(app.window.get_visible_dialog(), Adw.AlertDialog) else None, what="the question")
    question.emit("response", response)
    question.force_close()
    return question


def open_page(app):
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog, what="the dialog")
    app.dialog().set_visible_page_name("accounts")
    app.row(NAME).activate()
    app.until(lambda: page(app) == NAME and texts(app), what="the page")
    app.pump(0.3)  # it slides in


@pytest.fixture
def app(filled):  # noqa: F811
    app = filled.open()
    app.opened = []
    app.window.open_link = app.opened.append
    app.browser.jars = {"first": "proof/1"}
    return app


@pytest.fixture
def connected(filled):  # noqa: F811
    filled.api.account.use_browser()
    app = filled.open()
    app.opened = []
    app.window.open_link = app.opened.append
    app.until(lambda: app.api.sync.compared, what="the first comparison")
    return app


# ---- connecting


def test_with_the_sign_in_of_firefox(app):
    open_page(app)
    assert list(texts(app)) == ["Use the sign-in of Firefox", "Sign in here"]
    inside(app, "Use the sign-in of Firefox", "Connect").emit("clicked")
    app.until(lambda: "Ann Example" in texts(app), what="the account")
    app.until(lambda: "Connected to YouTube Music as Ann Example" in told(app), what="a word about it")
    assert texts(app)["Ann Example"] == "@ann" and "Sign in here" not in texts(app)
    app.until(lambda: "Compared just now" in texts(app), what="the first comparison")
    assert len(app.library.liked()) == 5
    app.dialog().pop_subpage()
    app.until(lambda: page(app) != NAME, what="the way back")
    assert app.row(NAME).get_subtitle() == "Connected as Ann Example"


def test_nobody_is_signed_in_at_firefox(app):
    app.browser.jars.clear()
    open_page(app)
    inside(app, "Use the sign-in of Firefox", "Connect").emit("clicked")
    app.until(lambda: "Nobody is signed in to YouTube in Firefox" in texts(app).get("Use the sign-in of Firefox", ""), what="the reason")
    app.row("Open music.youtube.com").activate()
    assert app.opened == ["https://music.youtube.com"]
    app.browser.jars["first"] = "proof/1"
    app.until(lambda: inside(app, "Use the sign-in of Firefox", "Connect").get_sensitive(), what="the button again")
    inside(app, "Use the sign-in of Firefox", "Connect").emit("clicked")
    app.until(lambda: "Ann Example" in texts(app), what="the account")


def test_the_page_may_be_left_meanwhile(app, recwarn):
    open_page(app)
    inside(app, "Use the sign-in of Firefox", "Connect").emit("clicked")
    app.dialog().force_close()
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Connected to YouTube Music as Ann Example'))")
    app.wait("T.texts('#library .item .title').includes('Uno')")
    assert not any("no handler" in str(warning.message) for warning in recwarn), "a closed page is only filled, not used"


# ---- on Google's own page


def baked(name, value, domain):
    made = Soup.Cookie.new(name, value, domain, "/", 10**6)
    made.set_secure(True)
    made.set_same_site_policy(Soup.SameSitePolicy.NONE)
    return made


@pytest.fixture
def at_google(app, monkeypatch):
    monkeypatch.setattr("musify.signin.ADDRESS", "about:blank")
    open_page(app)
    app.row("Sign in here").activate()
    app.until(lambda: page(app) not in (NAME, None), what="Google's page")
    app.google = app.until(lambda: app.find(lambda w: type(w).__name__ == "WebView" and w.get_mapped()), what="a view")
    app.go_to = lambda address: app.google.load_html("<p>Made up</p>", address)
    return app


def give(app, *cookies):
    given = []
    for cookie in cookies:
        app.google.get_network_session().get_cookie_manager().add_cookie(cookie, None, lambda jar, result: given.append(jar.add_cookie_finish(result)))
    app.until(lambda: len(given) == len(cookies), what="the cookies")


def test_signing_in_on_googles_page(at_google):
    app = at_google
    app.go_to("https://accounts.google.com/v3/signin/identifier?service=youtube")
    app.until(lambda: page(app) == "accounts.google.com", what="the address")
    give(app, baked("SID", "for google only", ".google.com"), baked("SAPISID", "google", ".google.com"))
    app.go_to("https://music.youtube.com/")
    app.pump(0.3)
    assert not app.api.account.about(), "nobody is signed in there yet"
    give(app, baked("SAPISID", "proof/1", ".youtube.com"), baked("LOGIN_INFO", "info", ".youtube.com"))
    app.go_to("https://music.youtube.com/?hl=en")
    app.until(lambda: app.api.account.about(), what="the account")
    assert {(cookie["name"], cookie["domain"]) for cookie in app.api.account.cookies()} == {("SAPISID", ".youtube.com"), ("LOGIN_INFO", ".youtube.com")}
    assert app.api.account.about()["browser"] is None
    app.until(lambda: page(app) == NAME and "Ann Example" in texts(app), what="the page of the account")
    app.until(lambda: "SAPISID" in shown(app), what="the player to know")


def test_google_speaks_the_language_of_the_listener(dictionary, driver, monkeypatch, request):
    dictionary("sv", {"Sign in": "Somewhere else"})
    google = request.getfixturevalue("at_google").google
    said = []
    google.evaluate_javascript("navigator.language", -1, None, None, None, lambda view, result: said.append(view.evaluate_javascript_finish(result).to_string()))
    driver.until(lambda: said, what="the language")
    assert said == ["sv"]


def test_going_back_from_googles_page(at_google):
    app = at_google
    app.dialog().pop_subpage()
    app.until(lambda: page(app) == NAME, what="the way back")
    assert not app.api.account.about() and "Sign in here" in texts(app)


def test_google_does_not_want_to(at_google):
    """It refuses apps now and then. Nothing is done against that."""
    app = at_google
    app.go_to("https://accounts.google.com/v3/signin/rejected?rrk=46")
    banner = app.until(lambda: app.find(lambda w: isinstance(w, Adw.Banner) and w.get_revealed()), what="an explanation")
    assert "Firefox" in banner.get_title()
    banner.emit("button-clicked")
    app.until(lambda: page(app) == NAME, what="the way back")


def test_a_sign_in_that_youtube_does_not_know(at_google):
    app = at_google
    give(app, baked("SAPISID", "nonsense", ".youtube.com"))
    app.go_to("https://music.youtube.com/")
    app.until(lambda: any("YouTube doesn't accept this sign-in" in text for text in told(app)), what="the reason")
    assert not app.api.account.about()


# ---- what is done with it


def test_what_is_only_here_can_be_added(connected, songs):
    app = connected
    app.library.like(songs[0], True)
    app.library.like(songs[1], True)
    open_page(app)
    assert "2 things are only in Musify" in texts(app)
    inside(app, "2 things are only in Musify", "Add to your account").emit("clicked")
    app.until(lambda: len(app.ann.liked) == 7, what="the songs to be there")
    app.until(lambda: not any("only in Musify" in title for title in texts(app)), what="the row to go")


def test_it_can_be_kept_apart(connected, songs):
    app = connected
    open_page(app)
    app.row("Keep both the same").set_active(False)
    assert not app.api.sync.on
    app.api.call("like", [songs[0], True])
    app.pump(0.4)
    assert len(app.ann.liked) == 5
    app.row("Keep both the same").set_active(True)
    app.until(lambda: len(app.ann.liked) == 6, what="the song to be told now")


def test_comparing_now(connected):
    app = connected
    open_page(app)
    app.ann.artists.insert(0, {"id": "UC2", "title": "Due"})
    inside(app, "Compared just now", "Compare now").emit("clicked")
    app.until(lambda: any(one["title"] == "Due" for one in app.library.saved()), what="what is new")


def test_what_went_wrong_is_told_here(connected):
    app = connected
    open_page(app)
    app.pages.music.down = True
    inside(app, "Compared just now", "Compare now").emit("clicked")
    app.until(lambda: "Can't reach YouTube Music" in texts(app).get("Compared just now", ""), what="the trouble")


def test_when_it_was_compared(connected, monkeypatch):
    app = connected
    at = app.api.sync.compared
    open_page(app)
    for hours, words in ((0.2, "12 minutes ago"), (1.1, "1 hour ago"), (5, "5 hours ago"), (50, "2 days ago")):
        monkeypatch.setattr("musify.accountpage.time.time", lambda: at + hours * 3600)
        app.window.accounts_changed()
        assert f"Compared {words}" in texts(app)
    monkeypatch.setattr("musify.accountpage.time.time", time.time)


# ---- several channels


def test_another_channel(connected):
    app = connected
    club = Channel("The Club", "@club", "333", page="p1", artists=[{"id": "UC9", "title": "Nove"}])
    app.pages.music.signed_in["proof/1"] = [[app.ann, club]]
    open_page(app)
    choice = app.until(lambda: app.find(lambda w: isinstance(w, Adw.ComboRow) and w.get_mapped()), what="a choice")
    assert [choice.get_model().get_string(i) for i in range(2)] == ["Ann Example (@ann)", "The Club (@club)"] and choice.get_selected() == 0
    choice.set_selected(1)
    app.until(lambda: "The Club" in texts(app), what="the other one")
    app.until(lambda: [one["title"] for one in app.library.saved("artist")] == ["Nove"], what="its library")
    app.until(lambda: not shown(app), what="the player to play for nobody in particular")


def test_a_channel_that_is_no_longer_there(connected):
    app = connected
    club = Channel("The Club", "@club", "333", page="p1")
    app.pages.music.signed_in["proof/1"] = [[app.ann, club]]
    open_page(app)
    choice = app.until(lambda: app.find(lambda w: isinstance(w, Adw.ComboRow) and w.get_mapped()), what="a choice")
    app.pages.music.signed_in["proof/1"] = [[app.ann]]
    choice.set_selected(1)
    app.until(lambda: "This account isn't there any more" in told(app), what="the reason")
    app.until(lambda: choice.get_selected() == 0 and choice.is_sensitive(), what="the choice to be as before")
    app.pages.music.signed_in["proof/1"] = [[app.ann, club]]
    choice.set_selected(1)
    app.until(lambda: "The Club" in texts(app), what="the other one")
    choice.set_selected(0)
    app.until(lambda: "Ann Example" in texts(app), what="the first one again")


def test_without_a_choice_there_is_none(connected):
    open_page(connected)
    connected.pump(0.3)
    assert not connected.find(lambda w: isinstance(w, Adw.ComboRow) and w.get_mapped())


# ---- leaving


@pytest.mark.parametrize("response, liked, account", [("cancel", 6, True), ("keep", 6, False), ("remove", 1, False)])
def test_leaving(connected, songs, response, liked, account):
    app = connected
    app.library.like(songs[0], True)
    open_page(app)
    inside(app, "Ann Example", "Disconnect").emit("clicked")
    question = answer(app, response)
    assert "6 songs, albums and artists" in question.get_body()
    if account:
        app.pump(0.2)
    else:
        app.until(lambda: "Sign in here" in texts(app), what="the beginning")
    assert bool(app.api.account.about()) == account and len(app.library.liked()) == liked
    assert len(app.ann.liked) == 5, "nothing is changed there"


def test_signed_out_at_the_browser(connected):
    app = connected
    app.pages.music.signed_in.clear()
    app.window.keeper.compare()
    app.until(lambda: app.api.account.about()["out"], what="the end")
    open_page(app)
    found = texts(app)
    assert found["Ann Example"] == "You're no longer signed in to YouTube in Firefox"
    assert "Use the sign-in of Firefox" in found and not any(title.startswith("Compared") for title in found)


# ---- when it is closed


@pytest.mark.parametrize("connected_already", [True, False])
def test_nothing_of_it_stays_behind(filled, monkeypatch, connected_already):  # noqa: F811
    monkeypatch.setattr("musify.tidy.EVERY", 1)
    monkeypatch.setattr("musify.signin.ADDRESS", "about:blank")
    if connected_already:
        filled.api.account.use_browser()
    app = filled.open()
    open_page(app)
    if connected_already:
        app.until(lambda: "Compared just now" in texts(app), what="the first comparison")
    else:
        app.row("Sign in here").activate()
        app.until(lambda: page(app) not in (NAME, None), what="Google's page")
    ends = []
    app.dialog().weak_ref(lambda: ends.append(threading.current_thread()))
    app.dialog().force_close()
    app.until(lambda: ends, 4, "the dialog to be gone")
    assert ends == [threading.main_thread()]
