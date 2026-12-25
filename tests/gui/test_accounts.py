"""Accounts at Last.fm and ListenBrainz: connecting, being told what is heard, and leaving."""

import pytest
from gi.repository import Adw, Gio, Gtk

from musify.listens import Later
from tests.fake_discord import ID, App

ANN = (200, {"valid": True, "user_name": "ann"})
TOKEN, SESSION, NOT_YET = (200, {"token": "t0k"}), (200, {"session": {"name": "ann", "key": "s3ss"}}), (403, {"error": 14})


def button(app, label):
    return app.find(lambda w: isinstance(w, Gtk.Button) and w.get_label() == label and w.get_mapped())


def page(app):
    """The name of the page of the preferences that is on top, or None."""
    top = app.find(lambda w: isinstance(w, Adw.NavigationView)).get_visible_page()
    return top.get_title() if top else None


def told(app):
    """The short messages in the dialog."""
    found = []
    app.find(lambda w: isinstance(w, Gtk.Label) and w.has_css_class("heading") and w.get_mapped() and found.append(w.get_text()))
    return found


@pytest.fixture
def preferences(app):
    app.opened = []
    app.window.open_link = app.opened.append
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog, what="the dialog")
    app.dialog().set_visible_page_name("accounts")
    return app


def says(app, title):
    return app.row(title).get_subtitle()


def open_form(app, title):
    app.row(title).activate()
    app.until(lambda: page(app) == title and button(app, "Connect"), what="the form")


def connect_brainz(app, answer=ANN):
    open_form(app, "ListenBrainz")
    assert not button(app, "Connect").get_sensitive(), "there is nothing to connect with yet"
    app.row("User token").set_text("1234")
    app.web.answers = [answer]
    button(app, "Connect").emit("clicked")


def test_connecting_and_leaving(preferences):
    app = preferences
    assert (says(app, "Last.fm"), says(app, "ListenBrainz")) == ("Not connected", "Not connected")
    connect_brainz(app)
    app.until(lambda: says(app, "ListenBrainz") == "Connected as ann", what="the account")
    app.until(lambda: page(app) != "ListenBrainz", what="the form to go")
    app.until(lambda: "Connected to ListenBrainz as ann" in told(app), what="a word about it")
    assert app.web.asked[0][2]["headers"] == {"Authorization": "Token 1234"}
    assert not app.row("ListenBrainz").get_activatable(), "there is nothing more to do"
    button(app, "Disconnect").emit("clicked")
    app.until(lambda: says(app, "ListenBrainz") == "Not connected", what="the account to go")
    assert app.library.get("account.listenbrainz") is None
    assert not button(app, "Disconnect")


def test_where_to_find_the_token(preferences):
    open_form(preferences, "ListenBrainz")
    preferences.row("Open your ListenBrainz settings").activate()
    assert preferences.opened == ["https://listenbrainz.org/settings/"]


def test_a_server_of_ones_own(preferences):
    app = preferences
    open_form(app, "ListenBrainz")
    app.row("Address of another server (optional)").set_text("music.example.org")
    app.row("User token").set_text("1234")
    app.web.answers = [ANN]
    app.row("User token").emit("entry-activated")  # the Enter key
    app.until(lambda: says(app, "ListenBrainz") == "Connected as ann", what="the account")
    assert app.web.asked[0][1] == "https://music.example.org/1/validate-token"


def test_a_token_that_is_wrong_can_be_corrected(preferences):
    app = preferences
    connect_brainz(app, (200, {"valid": False}))
    app.until(lambda: "ListenBrainz doesn't know this token" in told(app), what="the problem")
    assert page(app) == "ListenBrainz"
    app.web.answers = [ANN]
    app.until(lambda: button(app, "Connect") and button(app, "Connect").get_sensitive(), what="the button again")
    button(app, "Connect").emit("clicked")
    app.until(lambda: says(app, "ListenBrainz") == "Connected as ann", what="the account")


@pytest.fixture
def at_the_browser(preferences, monkeypatch):
    """Last.fm waits for a yes in the browser."""
    app = preferences
    monkeypatch.setattr("musify.accounts.ASK_EVERY", 50)
    open_form(app, "Last.fm")
    app.row("Make a key").activate()
    assert app.opened == ["https://www.last.fm/api/account/create"]
    app.row("API key").set_text("k3y")
    assert not button(app, "Connect").get_sensitive()
    app.row("Shared secret").set_text("s3cret")
    app.web.answers, app.web.usual = [TOKEN], NOT_YET
    button(app, "Connect").emit("clicked")
    app.until(lambda: len(app.opened) == 2, what="the browser")
    assert app.opened[1] == "https://www.last.fm/api/auth/?api_key=k3y&token=t0k"
    app.until(lambda: len(app.web.asked) > 3, what="more than one look")
    return app


def test_connecting_lastfm(at_the_browser):
    app = at_the_browser
    assert button(app, "Waiting for your yes in the browser…") and not button(app, "Connect")
    assert says(app, "Last.fm") == "Not connected"
    app.web.answers = [SESSION]
    app.until(lambda: says(app, "Last.fm") == "Connected as ann", what="the account")
    app.until(lambda: "Connected to Last.fm as ann" in told(app), what="a word about it")
    app.until(lambda: page(app) != "Last.fm", what="the form to go")
    asked = len(app.web.asked)
    app.pump(0.3)
    assert len(app.web.asked) == asked, "it stops asking"


def test_the_preferences_may_be_closed_meanwhile(at_the_browser):
    app = at_the_browser
    app.dialog().force_close()
    app.until(lambda: not app.dialog(), what="the end of the preferences")
    app.web.answers = [SESSION]
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Connected to Last.fm as ann'))")


def test_waiting_too_long(at_the_browser):
    app = at_the_browser
    app.web.answers = [(403, {"error": 15})]
    app.until(lambda: "That took too long. Please connect again." in told(app), what="the problem")
    app.until(lambda: button(app, "Connect") and button(app, "Connect").get_sensitive(), what="the button again")
    asked = len(app.web.asked)
    app.pump(0.3)
    assert len(app.web.asked) == asked


def test_going_back_ends_the_waiting(at_the_browser):
    app = at_the_browser
    app.dialog().pop_subpage()
    app.until(lambda: page(app) != "Last.fm", what="the form to go")
    app.pump(0.1)
    asked = len(app.web.asked)
    app.pump(0.3)
    assert len(app.web.asked) == asked


def test_connecting_and_leaving_discord(preferences):
    app = preferences
    assert says(app, "Discord") == "Not connected"
    open_form(app, "Discord")
    app.row("Make an application").activate()
    assert app.opened == ["https://discord.com/developers/applications"]
    app.row("Application ID").set_text("12345")
    button(app, "Connect").emit("clicked")
    app.until(lambda: "An application ID has 17 to 20 digits" in told(app), what="the problem")
    app.until(lambda: button(app, "Connect") and button(app, "Connect").get_sensitive(), what="the button again")
    app.row("Application ID").set_text(ID)
    button(app, "Connect").emit("clicked")
    app.until(lambda: says(app, "Discord") == "Friends see what you play", what="the account")
    app.until(lambda: "Connected to Discord" in told(app), what="a word about it")
    button(app, "Disconnect").emit("clicked")
    app.until(lambda: says(app, "Discord") == "Not connected", what="it to go")
    assert not app.api.discord.connected


# ---- while music plays

def test_friends_on_discord_see_the_song(driver, songs):
    discord = App(driver.folder / "discord-ipc-0")
    driver.api.discord.connect(ID)
    app = driver.open()
    app.window.page.tell({"type": "files", "tracks": songs[:2]})
    app.until(lambda: discord.shows() == "Song 1", what="the song")
    app.press("Next", "#bar")
    app.until(lambda: discord.shows() == "Song 2", what="the next one")
    app.press("Pause", "#bar")
    app.until(lambda: discord.shows() is None, what="nothing")


@pytest.fixture
def ann(driver):
    """Has an account at ListenBrainz."""
    driver.web.answers = [ANN]
    driver.api.listens.connect("listenbrainz", token="1234")
    driver.web.asked.clear()
    return driver


def test_others_hear_what_is_played(ann, songs):
    app = ann.open()
    app.window.page.tell({"type": "files", "tracks": [{**songs[0], "duration": 32}]})
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.js("(FakeYouTube.length = 32, FakeYouTube.speed = 3)")  # faster would look like skipping
    app.until(lambda: app.web.asked, what="what is playing now")
    now = app.web.sent()[0]
    assert now["listen_type"] == "playing_now" and now["payload"][0]["track_metadata"]["track_name"] == "Song 1"
    app.until(lambda: len(app.web.asked) > 1, timeout=12, what="what was heard")
    assert app.web.sent()[1]["listen_type"] == "single"


def test_an_account_that_is_gone(ann, songs):
    app = ann.open()
    app.web.answers = [(401, {})]
    app.window.page.tell({"type": "files", "tracks": songs[:1]})
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('ListenBrainz no longer accepts your account'))")
    app.press("Connect again", "#toasts")
    app.until(app.dialog, what="the preferences")
    assert app.dialog().get_visible_page_name() == "accounts"
    assert says(app, "ListenBrainz") == "Not accepted any more. Connect it again."
    connect_brainz(app)
    app.until(lambda: says(app, "ListenBrainz") == "Connected as ann", what="the account")


def test_what_waits_is_sent_at_the_start_and_when_the_network_is_back(ann, songs):
    ann.web.answers = [Later()]
    ann.api.listens.heard(songs[0], 1000)
    ann.web.asked.clear()
    ann.web.answers = [Later()]
    app = ann.open()
    app.until(lambda: len(app.web.asked) == 1, what="a try at the start")
    app.pump(0.1)
    Gio.NetworkMonitor.get_default().emit("network-changed", False)
    app.pump(0.1)
    assert len(app.web.asked) == 1
    Gio.NetworkMonitor.get_default().emit("network-changed", True)
    app.until(lambda: len(app.web.asked) == 2, what="another try")
    assert app.web.sent()[1]["payload"][0]["listened_at"] == 1000
