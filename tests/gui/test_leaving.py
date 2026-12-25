"""Closing the window, quitting, and a web view that keeps failing."""

import threading
import time

import pytest
from gi.repository import Adw, Gtk


@pytest.fixture
def playing(app, songs):
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.press("Play", "#main")
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.until(lambda: app.window.playing, what="the window to hear of it")
    return app


@pytest.fixture
def notifications(app, monkeypatch):
    sent = []
    monkeypatch.setattr(app.app, "send_notification", lambda name, _message: sent.append(name))
    return sent


def gone(app):
    return app.window not in app.app.get_windows()


def ends(app):
    """Whether the window is gone soon after somebody closed it."""
    try:
        app.until(lambda: gone(app), 5, "the window to close")
    except AssertionError:
        return False
    return True


def test_slow_files_hold_up_nobody_else(app):
    """Each cover and each song may have to come from another computer. Neither the search nor the end of Musify waits for that."""
    gate, others = threading.Event(), []
    for _ in range(20):
        app.window.page.run(lambda: gate.wait(20), "files")
    app.window.page.run(lambda: others.append(True))
    app.until(lambda: others, 2, "something else")
    app.window.close()
    assert ends(app)
    gate.set()


def next_start_goes_on_with(app):
    queue = app.library.get("session")["queue"]
    return queue["entries"][queue["position"]]["track"]["title"]


def test_closing_while_music_plays_puts_the_window_away_and_explains_it_once(playing, notifications, monkeypatch):
    away = []
    monkeypatch.setattr(playing.window, "minimize", lambda: away.append(True))
    playing.window.close()
    playing.window.close()
    playing.pump(1)
    assert not gone(playing)
    assert (away, notifications) == ([True, True], ["background"])
    assert playing.js("FakeYouTube.player.getPlayerState()") == 1


def test_closing_ends_the_music_when_that_is_wanted(playing, notifications):
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 2'")
    playing.api.call("setSetting", ["background", False])
    playing.window.close()
    assert ends(playing) and notifications == []
    assert next_start_goes_on_with(playing) == "Song 2"


def test_closing_ends_the_program_when_nothing_plays(playing, notifications):
    playing.press("Pause", "#bar")
    playing.until(lambda: not playing.window.playing, what="the pause")
    playing.window.close()
    assert ends(playing) and notifications == []


def test_quitting_ends_the_music(playing, notifications):
    playing.window.quit()
    assert ends(playing) and notifications == []


def test_the_about_window_leads_to_where_problems_are_reported(app):
    app.window.activate_action("win.about")
    about = app.until(app.dialog, what="the dialog")
    assert about.get_website() == "https://github.com/fahimxsifat/musify"
    assert about.get_issue_url() == "https://github.com/fahimxsifat/musify/issues"


@pytest.mark.parametrize("dialog", ["about", "preferences", "shortcuts"])
def test_quitting_does_not_wait_for_a_dialog_that_is_open(app, dialog):
    app.window.activate_action(f"win.{dialog}")
    app.until(app.window.get_visible_dialog, what="the dialog")
    app.pump(0.4)
    app.window.quit()
    assert ends(app)


def test_a_busy_page_gets_the_time_to_save(playing):
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 2'")
    playing.view.evaluate_javascript("{ const end = performance.now() + 1200; while (performance.now() < end); }", -1, None, None, None, None, None)
    playing.window.quit()
    assert not playing.window.get_visible(), "nobody has to wait for it"
    assert ends(playing)
    assert next_start_goes_on_with(playing) == "Song 2"


def test_what_was_changed_last_is_saved_however_long_that_takes(app, songs):
    like, started = app.library.like, []

    def slow(track, liked, added=None):
        started.append(track["id"])
        time.sleep(0.5)
        like(track, liked, added)
    app.library.like = slow
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.wait("T.all('#main .row').length > 3")
    app.js("(() => { for (const row of T.all('#main .row').slice(0, 3)) T.named('Add to Liked Songs', row).click(); })()")
    app.until(lambda: started, what="the first one to be on its way")
    app.window.close()
    assert ends(app)
    assert len(app.library.liked()) == 3


def test_what_is_on_its_way_to_the_account_gets_a_moment(app):
    done = []
    app.window.page.run(lambda: (time.sleep(0.4), done.append(True)), "account")
    app.window.quit()
    assert ends(app) and done


def test_an_account_that_does_not_answer_holds_nobody_up(app, monkeypatch):
    monkeypatch.setattr("musify.webpage.ACCOUNT_GETS", 0.3)
    gate, done = threading.Event(), []
    app.window.page.run(lambda: gate.wait(20), "account")
    app.window.page.run(lambda: done.append(True), "account")
    begun = time.monotonic()
    app.window.quit()
    assert ends(app) and time.monotonic() - begun < 3
    gate.set()
    app.pump(0.2)
    assert not done, "nothing new is begun once the window is gone"


def test_a_web_view_that_keeps_ending_is_explained(app, monkeypatch):
    restarted = []
    monkeypatch.setattr(app.app, "restart", lambda: restarted.append(True))
    for _ in range(3):
        app.until(lambda: app.alive() and app.js("document.documentElement.dataset.ready") == "yes", 15, "the page")
        app.view.terminate_web_process()
        app.pump(0.1)
    page = app.until(lambda: app.find(lambda w: isinstance(w, Adw.StatusPage), app.window), what="an explanation")
    assert page.get_title() == "Musify can't show its window"
    app.find(lambda w: isinstance(w, Gtk.Button), page).emit("clicked")
    assert restarted and app.api.settings()["safeGraphics"] is True
