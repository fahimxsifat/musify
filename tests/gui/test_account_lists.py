"""The listener's own playlists in their account at YouTube Music: they stand among those of this computer, and are changed in the same way."""

import json

import pytest

from tests.gui.test_account import app, filled, quick, signed_in  # noqa: F401
from tests.gui.test_leaving import ends  # noqa: F401
from tests.gui.test_lists import row, rows

TRIP = "PLtrip"
FILE = {"type": "track", "id": "local:0123456789abcdef", "title": "Demo", "artists": [{"name": "Band", "id": None}], "album": None, "thumb": None, "duration": 60, "kind": "song", "source": "local"}


@pytest.fixture
def trip(app):  # noqa: F811
    """Its page is open. `app.trip()` is what it consists of in the account."""
    there = app.ann.playlists[0]
    app.trip = lambda: [song["id"] for song in there["songs"]]
    app.go("playlist", TRIP)
    app.wait("T.one('#main h1')?.innerText === 'Road trip' && T.all('#main .row').length === 1")
    return app


@pytest.fixture
def longer(filled, signed_in):  # noqa: F811
    """There are four songs in it, and its page is open."""
    filled.ann.playlists[0]["songs"] = [{"id": name.lower(), "title": name, "entry": f"SET{name.lower()}"} for name in "ABCD"]
    app = signed_in.open()  # noqa: F811
    app.trip = lambda: "".join(song["id"] for song in app.ann.playlists[0]["songs"])
    app.wait("T.texts('#library .item .title').includes('Road trip')")
    app.go("playlist", TRIP)
    app.wait("T.all('#main .row').length === 4")
    return app


def item(title):
    return f"T.all('#library .item').find((i) => T.one('.title', i).innerText === {json.dumps(title)})"


def under(app, title):  # noqa: F811
    return app.js(f"T.one('.under', {item(title)})?.innerText")


def entries(app):  # noqa: F811
    return app.js("T.texts('[role=menu]:last-of-type [role^=menuitem]')")


def says(app, text):  # noqa: F811
    app.wait(f"T.texts('#toasts .toast').some((t) => t.includes({json.dumps(text)}))")


def open_menu(app, title, where="#main .head"):  # noqa: F811
    app.press(f"More options for {title}", where)
    app.wait("!!T.one('[role=menu]')")


def make(app, title, songs):  # noqa: F811
    """A playlist on this computer."""
    playlist = app.library.create_playlist(title, songs)
    app.window.page.tell({"type": "library"})
    app.wait(f"T.texts('#library .item .title').includes({json.dumps(title)})")
    return playlist


# ---- showing them


def test_they_stand_among_the_others_and_say_where_they_live(app, songs):  # noqa: F811
    make(app, "Kitchen", songs[:2])
    assert under(app, "Road trip") == "YouTube Music • 1 song"
    assert under(app, "Kitchen") == "Playlist • 2 songs"


def test_the_page_of_one(trip):
    app = trip
    assert "Your playlist on YouTube Music" in app.js("T.one('#main .head').innerText")
    assert rows(app) == ["A"]
    assert "Added" not in app.js("T.one('#main .columns').innerText"), "YouTube Music doesn't say when that was"
    app.press("Play", "#main")
    app.wait("T.one('#bar .title')?.innerText === 'A'")
    app.wait("T.one('#library .item.playing .title')?.innerText === 'Road trip'")


def test_what_can_be_done_with_one(trip):
    app = trip
    open_menu(app, "Road trip")
    names = entries(app)
    for name in ("Play", "Shuffle", "Add to playlist", "Pin to the top", "Edit details", "Delete", "Copy to this computer", "Open in YouTube Music"):
        assert name in names, name
    for name in ("Save to your library", "Remove from your library", "Make my own copy", "Copy link", "Copy to YouTube Music"):
        assert name not in names, name
    app.opened = []
    app.window.open_link = app.opened.append
    app.press("Open in YouTube Music", "[role=menu]")
    app.until(lambda: app.opened == [f"https://music.youtube.com/playlist?list={TRIP}"], what="the browser")


def test_what_was_changed_on_the_phone_shows_when_it_is_opened_again(longer, monkeypatch):
    monkeypatch.setattr("musify.lists.FRESH", 0)
    app = longer
    app.ann.playlists[0]["songs"].append({"id": "e", "title": "E", "entry": "SETe"})
    app.go("home")
    app.wait("!T.one('#main .row')")
    app.window.page.tell({"type": "back"})
    app.wait("T.texts('#main .row .title').join('') === 'ABCDE'")
    app.wait("T.one('#main .head').innerText.includes('5 songs')")


def test_a_change_that_a_comparison_brings_shows_on_the_open_page(longer):
    app = longer
    app.ann.playlists[0].update(title="Long trip", songs=[{"id": "x", "title": "X", "entry": "SETx"}])
    app.window.keeper.compare()
    app.wait("T.one('#main h1').innerText === 'Long trip'")
    app.wait("T.texts('#library .item .title').includes('Long trip')")


def test_one_that_was_deleted_elsewhere_is_left(longer):
    app = longer
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.wait("T.one('#main h1')?.innerText === 'Random Access Memories'")
    app.go("playlist", TRIP)
    app.wait("T.one('#main h1')?.innerText === 'Road trip'")
    app.ann.playlists.clear()
    app.window.keeper.compare()
    app.wait("T.one('#main h1')?.innerText === 'Random Access Memories'")
    app.wait("!T.texts('#library .item .title').includes('Road trip')")


def test_without_a_connection_it_shows_as_it_was_last_seen(longer):
    app = longer
    app.pages.music.down = True
    app.go("home")
    app.wait("!T.one('#main .row')")
    app.go("playlist", TRIP)
    app.wait("T.texts('#main .row .title').join('') === 'ABCD'")
    app.pump(0.3)
    assert app.js("T.texts('#toasts .toast')") == []


# ---- changing them


def test_adding_a_song(app, songs):  # noqa: F811
    make(app, "Kitchen", songs[:2])
    app.js(f"T.tap({item('Kitchen')})")
    app.wait("T.all('#main .row').length === 2")
    app.js(f"T.menu({row('Song 1')})")
    app.press("Add to playlist", "[role=menu]")
    app.press("Road trip", "[role=menu].sub")
    says(app, "Added “Song 1” to Road trip")
    assert [song["id"] for song in app.ann.playlists[0]["songs"]] == ["a", "song0000001"]
    app.wait("T.texts('#library .item .under').includes('YouTube Music • 2 songs')")


def test_music_files_cannot_be_there(app, songs):  # noqa: F811
    make(app, "Mixed", [songs[0], FILE])
    app.js(f"T.menu({item('Mixed')})")
    app.press("Add to playlist", "[role=menu]")
    app.press("Road trip", "[role=menu].sub")
    says(app, "to Road trip (1 music file can't be there)")
    assert len(app.ann.playlists[0]["songs"]) == 2


def test_only_music_files(app):  # noqa: F811
    make(app, "Files", [FILE])
    app.js(f"T.menu({item('Files')})")
    app.press("Add to playlist", "[role=menu]")
    app.press("Road trip", "[role=menu].sub")
    says(app, "Music files from this computer can't be added to a playlist on YouTube Music")


def test_removing_songs_can_be_undone(longer):
    app = longer
    app.js(f"T.menu({row('B')})")
    app.press("Remove from this playlist", "[role=menu]")
    app.wait("T.texts('#main .row .title').join('') === 'ACD'")
    app.until(lambda: app.trip() == "acd", what="the removal")
    app.wait("T.one('#main .head').innerText.includes('3 songs')")
    app.press("Undo", "#toasts")
    app.wait("T.texts('#main .row .title').join('') === 'ABCD'")
    app.until(lambda: app.trip() == "abcd", what="the song back in place")


def test_reordering_by_dragging(longer):
    app = longer
    app.js(f"T.drag({row('D')}, {row('B')}, 0.1)")
    app.wait("T.texts('#main .row .title').join('') === 'ADBC'")
    app.until(lambda: app.trip() == "adbc", what="the new order")


def test_what_cannot_be_sent_is_taken_back(longer):
    app = longer
    app.pages.music.down = True
    app.js(f"T.drag({row('D')}, {row('B')}, 0.1)")
    says(app, "Can't reach YouTube Music")
    app.wait("T.texts('#main .row .title').join('') === 'ABCD'")
    app.js(f"T.menu({row('B')})")
    app.press("Remove from this playlist", "[role=menu]")
    app.pump(0.4)
    app.wait("T.texts('#main .row .title').join('') === 'ABCD'")
    assert app.trip() == "abcd"
    assert not app.js("T.texts('#toasts .toast').some((t) => t.includes('Removed'))")


def test_renaming(trip):
    app = trip
    open_menu(app, "Road trip")
    app.press("Edit details", "[role=menu]")
    app.wait("!!T.one('dialog[open]')")
    app.js("(T.type(T.named('Name', 'dialog'), 'Holiday'), T.type(T.named('Description', 'dialog'), 'Sun and sea'))")
    app.press("Save", "dialog")
    app.wait("T.one('#main h1').innerText === 'Holiday' && T.one('#main .head').innerText.includes('Sun and sea')")
    assert (app.ann.playlists[0]["title"], app.ann.playlists[0]["description"]) == ("Holiday", "Sun and sea")


def test_deleting_asks_first_because_it_is_for_good(trip):
    app = trip
    for name, left in (("Cancel", 1), ("Delete", 0)):
        open_menu(app, "Road trip")
        app.press("Delete", "[role=menu]")
        app.wait("!!T.one('dialog[open]')")
        assert "Delete Road trip?" in app.js("T.one('dialog').innerText") and "YouTube Music" in app.js("T.one('dialog').innerText")
        assert app.js("document.activeElement.innerText") == "Cancel", "a key that was pressed too often deletes nothing"
        app.press(name, "dialog")
        app.wait("!T.one('dialog[open]')")
        app.pump(0.2)
        assert len(app.ann.playlists) == left
    app.wait("!T.texts('#library .item .title').includes('Road trip')")
    says(app, "Deleted Road trip")
    assert not app.js("T.named('Undo', '#toasts')")
    app.wait("T.one('#main h1')?.innerText !== 'Road trip'")


# ---- new ones


def new_playlist(app, title):  # noqa: F811
    app.press("Add to your library", "#library")
    app.press("New playlist", "[role=menu]")
    app.wait("!!T.one('dialog[open]')")
    app.js(f"T.type(T.named('Name', 'dialog'), {json.dumps(title)})")


def test_a_new_playlist_is_there_or_here(app):  # noqa: F811
    new_playlist(app, "Sunday")
    assert app.js("T.one('dialog [role=switch]').ariaChecked") == "true", "usually on all devices"
    app.press("Create", "dialog")
    app.wait("T.one('#main h1')?.innerText === 'Sunday' && T.one('#main .head').innerText.includes('YouTube Music')")
    assert [one["title"] for one in app.ann.playlists] == ["Sunday", "Road trip"]
    new_playlist(app, "Monday")
    app.press("Keep it in YouTube Music", "dialog")
    assert app.js("T.one('dialog [role=switch]').ariaChecked") == "false"
    app.press("Create", "dialog")
    app.wait("T.one('#main h1')?.innerText === 'Monday'")
    assert [one["title"] for one in app.library.playlists()] == ["Monday"] and len(app.ann.playlists) == 2
    new_playlist(app, "Tuesday")
    assert app.js("T.one('dialog [role=switch]').ariaChecked") == "false", "as it was wanted last"


def test_without_an_account_there_is_nothing_to_choose(filled):  # noqa: F811
    app = filled.open()  # noqa: F811
    new_playlist(app, "Sunday")
    assert not app.js("T.one('dialog [role=switch]')")
    app.press("Create", "dialog")
    app.wait("T.one('#main h1')?.innerText === 'Sunday'")
    assert len(app.library.playlists()) == 1 and len(app.ann.playlists) == 1


# ---- copies


def test_copying_one_of_this_computer(app, songs):  # noqa: F811
    make(app, "Mixed", [*songs[:2], FILE])
    app.js(f"T.tap({item('Mixed')})")
    app.wait("T.one('#main h1')?.innerText === 'Mixed'")
    open_menu(app, "Mixed")
    assert "Copy link" not in entries(app)
    app.press("Copy to YouTube Music", "[role=menu]")
    says(app, "Copied 2 songs to YouTube Music (1 music file can't be there)")
    assert [song["id"] for song in app.ann.playlists[0]["songs"]] == ["song0000001", "song0000002"] and app.ann.playlists[0]["title"] == "Mixed"
    app.press("Open", "#toasts")
    app.wait("T.one('#main .head')?.innerText.includes('YouTube Music')")


def test_copying_one_to_this_computer(trip):
    app = trip
    open_menu(app, "Road trip")
    app.press("Copy to this computer", "[role=menu]")
    says(app, "Copied 1 song to this computer")
    assert [(one["title"], one["count"]) for one in app.library.playlists()] == [("Road trip", 1)]


def test_a_copy_of_somebody_elses(app):  # noqa: F811
    app.go("playlist", "PLabc")
    app.wait("T.one('#main h1')?.innerText.startsWith('Daft punk /Moby')")
    title = app.js("T.one('#main h1').innerText")
    open_menu(app, title)
    app.press("Make my own copy", "[role=menu]")
    app.wait("!!T.one('[role=menu].sub')")
    assert app.js("T.texts('[role=menu].sub [role=menuitem]')") == ["In YouTube Music", "On this computer"]
    app.press("On this computer", "[role=menu].sub")
    says(app, "to this computer")
    assert [one["title"] for one in app.library.playlists()] == [title]


def test_without_an_account_a_copy_is_one_step(filled):  # noqa: F811
    app = filled.open()  # noqa: F811
    app.go("playlist", "PLabc")
    app.wait("T.one('#main h1')?.innerText.startsWith('Daft punk /Moby')")
    open_menu(app, app.js("T.one('#main h1').innerText"))
    app.press("Make my own copy", "[role=menu]")
    says(app, "to a playlist of your own")
    assert len(app.library.playlists()) == 1


# ---- when the account goes


def test_the_page_of_one_is_left_with_the_account(trip):
    app = trip
    app.window.later(lambda: app.api.sync.leave(True), lambda _none: None)
    app.wait("T.one('#main h1')?.innerText !== 'Road trip'")
    app.wait("!T.texts('#library .item .title').includes('Road trip')")
    app.pump(0.3)
    assert not app.js("T.one('#main .empty')"), "no page that can't be shown"
