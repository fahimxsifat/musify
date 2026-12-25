"""On a long day every page is drawn anew many times. What was there before must be gone for good, or the
app would get slower by the hour."""

import shutil

import mutagen
import pytest

from tests.conftest import FIXTURES


def listening(app):
    """How many listen, once the page has come to rest."""
    seen = [app.js("T.listening()")]
    while len(seen) < 5 or len(set(seen[-5:])) > 1:
        app.pump(0.1)
        seen.append(app.js("T.listening()"))
        assert len(seen) < 150, "it never comes to rest"
    return seen[-1]


def drawn_anew(app, selector, change):
    """Makes a change, waits until the thing on the page was replaced, and counts who listens."""
    app.wait(f"!!T.one({selector!r})")
    app.js(f"void (T.one({selector!r}).isOld = true)")
    change()
    app.wait(f"T.one({selector!r}) && !T.one({selector!r}).isOld")
    return listening(app)


def steady(app, selector, *changes):
    """The same changes over and over, and nothing piles up."""
    counts = []
    for _ in range(4):
        for change in changes:
            counts.append(drawn_anew(app, selector, change))
    turns = [counts[i:i + len(changes)] for i in range(0, len(counts), len(changes))]
    assert turns[1] == turns[2] == turns[3], turns


def test_the_first_page(driver, songs):
    for song in songs:
        driver.library.record_play(song, None)
    app = driver.open()
    app.wait("T.all('#main .shelf').length === 7")  # all parts of the page have arrived

    def after_a_song():
        driver.library.record_play(songs[0], None)
        app.go("moods")
        app.at("moods")
        app.window.page.tell({"type": "back"})
        app.at("home")
    steady(app, "#main .quicks", after_a_song)


def test_searching(app):
    app.search("daft punk", enter=True)
    steady(app, "#main .top-result", lambda: app.search("daft", enter=True), lambda: app.search("daft punk", enter=True))


def test_one_kind_of_results(app):
    app.search("daft punk", enter=True)
    app.press("Songs", "#main .tabs")
    steady(app, "#main .songs", lambda: app.search("daft", enter=True), lambda: app.search("daft punk", enter=True))
    app.press("Albums", "#main .tabs")
    steady(app, "#main .grid", lambda: app.search("daft", enter=True), lambda: app.search("daft punk", enter=True))


def test_what_was_played_most(driver, songs):
    for song in songs:
        driver.library.record_play(song, None)
    app = driver.open()
    app.go("history", "top")
    steady(app, "#main .facts", lambda: app.press("All time", "#main"), lambda: app.press("Last 7 days", "#main"))


def test_music_on_this_computer(driver):
    shutil.copy(FIXTURES / "beep.flac", driver.music / "one.flac")
    tags = mutagen.File(driver.music / "one.flac")
    tags.update(title="One", artist="Somebody", album="Numbers")
    tags.save()
    app = driver.open()
    app.go("local")
    app.press("Albums", "#main .tabs")
    app.wait("!!T.one('#main .grid .card')")
    steady(app, "#main .grid", lambda: app.press("Look for new files", "#main"))


def test_songs_that_would_fit(driver):
    app = driver.open()
    song = {"type": "track", "id": "lYBUbBu4W08", "title": "Never Gonna", "artists": [], "album": None, "thumb": None, "duration": 200, "explicit": False, "kind": "song"}
    app.go("playlist", driver.library.create_playlist("Road trip", [song]))
    steady(app, "#main .idea", lambda: app.press("Show others", "#main"))


@pytest.mark.parametrize("place", ["import", "moods", "charts", "liked", "local", "history", "library", "home"])
def test_a_page_that_was_left_is_gone(app, place):
    app.at("home")
    listening(app)

    def visit():
        app.go("new")
        app.at("new")
        app.window.page.tell({"type": "back"})  # what lies ahead is forgotten with the next step
        app.at("home")
        app.go(place)
        app.wait(f"T.one('#main .page')?.dataset.place === {place!r} && !T.one('#main .outlines')")
        count = listening(app)
        app.window.page.tell({"type": "back"})
        app.at("home")
        return count
    counts = [visit() for _ in range(4)]
    assert counts[1] == counts[2] == counts[3], counts
