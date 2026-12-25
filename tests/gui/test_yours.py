"""Music on this computer, listening history, bringing playlists in, and the library on the left."""

import pathlib
import shutil
import threading

import mutagen
import pytest

from tests.conftest import FIXTURES


@pytest.fixture
def with_files(driver):
    for n, name in enumerate(("beep.flac", "beep.ogg")):
        folder = driver.music / f"Folder {n}"
        folder.mkdir()
        shutil.copy(FIXTURES / name, folder / name)
    return driver.open()


# ---- music on this computer

def test_files_are_found_and_listed(with_files):
    app = with_files
    app.go("local")
    app.wait("T.all('#main .row').length === 2")
    assert app.js("T.one('#main h1').innerText") == "Your files"


def test_a_file_plays_without_youtube(with_files):
    app = with_files
    app.go("local")
    app.wait("T.all('#main .row').length === 2")
    app.js("T.twice(T.one('#main .row'))")
    app.wait("!!T.named('Pause', '#bar')")
    assert app.js("FakeYouTube.opened") == 0
    assert app.js("!T.one('#stage')")


def test_albums_on_this_computer(driver):
    path = driver.music / "beep.flac"
    shutil.copy(FIXTURES / "beep.flac", path)
    audio = mutagen.File(path)
    audio.update({"title": "Beep", "artist": "The Machines", "album": "Noises"})
    audio.save()
    app = driver.open()
    app.go("local")
    app.press("Albums", "#main .tabs")
    app.wait("T.texts('#main .grid .card .title').includes('Noises')")
    app.js("T.one('#main .grid .card').click()")
    app.wait("T.one('#main h1')?.innerText === 'Noises' && T.all('#main .row').length === 1")


def test_files_that_belong_to_no_album(with_files):
    app = with_files
    app.go("local")
    app.press("Albums", "#main .tabs")
    app.wait("T.one('#main .empty')?.innerText.includes('album')")
    app.press("Songs", "#main .tabs")
    app.wait("T.all('#main .row').length === 2 && !T.one('#main .empty')")


def test_no_files_yet(app):
    app.go("local")
    app.wait("!!T.one('#main .empty')")
    assert app.js("!T.named('Play', '#main') && T.all('#main .meta > span').length === 0")
    app.press("Look for new files", "#main")
    app.wait("T.texts('#toasts .toast').length === 1")


def test_the_first_files_bring_the_play_button(app):
    app.go("local")
    app.wait("!!T.one('#main .empty')")
    shutil.copy(FIXTURES / "beep.flac", app.music / "First.flac")
    app.press("Look for new files", "#main")
    app.wait("T.all('#main .row').length === 1 && !!T.named('Play', '#main .head')")
    app.wait("T.texts('#main .meta > span').join() === '1 song, 1 sec'")


def test_no_files_explains_where_to_put_them(app):
    app.go("local")
    app.wait("T.one('#main .empty')?.innerText.includes('Music')")
    chosen = []
    app.window.choose_folders = lambda: chosen.append(True)
    app.press("Add a folder", "#main .empty")
    app.until(lambda: chosen, what="the folder window")


def test_new_files_show_up_after_a_scan(with_files):
    app = with_files
    app.go("local")
    app.wait("T.all('#main .row').length === 2")
    shutil.copy(FIXTURES / "beep.flac", pathlib.Path(app.music) / "Another one.flac")
    app.press("Look for new files", "#main .head")
    app.wait("T.all('#main .row').length === 3")


# ---- history

def test_history(driver, songs):
    for song in songs[:3]:
        driver.library.record_play(song, None)
    app = driver.open()
    app.go("history")
    app.wait("T.all('#main .row').length === 3")
    assert "Today" in app.js("T.one('#main .row').innerText")
    app.press("Clear history", "#main")
    app.wait("!!T.one('dialog[open]')")
    app.press("Clear", "dialog")
    app.wait("!!T.one('#main .empty') && T.all('#main .row').length === 0")
    assert app.library.recent_tracks() == []


def heard(app, title):
    """The figure above a caption on the page about listening."""
    return app.js(f"T.all('#main .fact').find((f) => T.one('.label', f).innerText === '{title}')?.querySelector('.value').innerText")


def test_what_was_played_most(driver, songs):
    for n in (1, 2, 1, 4, 1):
        driver.library.record_play(songs[n], None)
    driver.library._db.execute("UPDATE plays SET at = at - 40 * 86400 WHERE track = ?", (songs[4]["id"],))
    app = driver.open()
    app.window.activate_action("win.most-played", None)
    app.wait("T.one('#main h1')?.innerText === 'Your listening' && T.all('#main .row').length === 2")
    assert app.texts("#main .row .title") == ["Song 2", "Song 3"]
    assert app.texts("#main .row .c-plays") == ["3", "1"]
    assert (heard(app, "Songs played"), heard(app, "Different songs"), heard(app, "Artists")) == ("4", "2", "2")
    assert heard(app, "Time") == "6 min"  # 3 × 102 s and 103 s
    app.press("All time", "#main")
    app.wait("T.all('#main .row').length === 3")
    assert heard(app, "Songs played") == "5"
    assert app.js("T.named('All time', '#main').ariaPressed") == "true"
    assert {"Artists", "Albums"} <= set(app.texts("#main .shelf h2"))
    app.press("Play", "#main .most-played")
    app.wait("T.one('#bar .title')?.innerText === 'Song 2'")


@pytest.mark.parametrize("width", [370, 460, 540, 620])
def test_titles_have_room_in_every_list(listened, songs, width):
    """However narrow the window is, the titles are what a list is about."""
    for song in songs:
        listened.library.like(song, True)
    mine = listened.library.create_playlist("Road trip", songs, "")
    app = listened.open(size=(width, 640))
    for place, id in (("liked", None), ("playlist", mine), ("history", "top"), ("history", "all"), ("album", "MPREb_K8qWMWVqXGi")):
        app.go(place, id)
        app.at(place)
        if id == "top":  # there it comes last
            app.wait("!!T.one('#main .most-played')")
            app.js("T.one('#main .most-played').scrollIntoView({ block: 'end' }) || 1")
        app.wait("!!T.one('#main .row')")
        room = "(({ width }, cover) => width - (cover ? 52 : 0))(T.one('#main .c-title').getBoundingClientRect(), T.one('#main .c-title .cover'))"
        assert app.js(room) > 100, f"{place} {id}"


def test_the_artists_played_most_are_shown_with_their_faces(driver, songs):
    for song in songs[:3]:
        driver.library.record_play(song, None)
    app = driver.open()
    app.go("history", "top")
    faces = "T.all('#main .card.artist .cover').map((c) => c.querySelector('img')?.src.split('=')[0])"
    app.wait(f"{faces}.length === 3")
    face = driver.api.catalogue.artist("UCartist1")["thumb"].split("=")[0]
    app.wait(f"{faces}.every((src) => src === {face!r})")


def test_the_most_played_songs_become_a_playlist(driver, songs):
    for song in songs[:3]:
        driver.library.record_play(song, None)
    app = driver.open()
    app.go("history", "top")
    app.press("Save as a playlist", "#main")
    app.wait("!!T.one('dialog[open]')")
    assert app.js("T.named('Name', 'dialog').value") == "Most played, last 4 weeks"
    app.press("Create", "dialog")
    app.wait("T.texts('#library .item .title').includes('Most played, last 4 weeks')")
    [made] = driver.library.playlists()
    assert made["count"] == 3


def test_the_two_sides_of_your_listening(driver, songs):
    driver.library.record_play(songs[0], None)
    app = driver.open()
    app.go("history")
    app.wait("T.one('#main h1')?.innerText === 'Your listening' && !!T.named('Clear history', '#main')")
    app.press("Most played", "#main .tabs")
    app.wait("!!T.one('#main .fact') && !T.named('Clear history', '#main')")
    app.press("History", "#main .tabs")
    app.wait("!!T.named('Clear history', '#main') && !T.one('#main .fact')")
    app.window.page.tell({"type": "back"})
    app.wait("T.one('#main h1')?.innerText !== 'Your listening'")  # the tabs are one page


def test_nothing_played_in_this_period(driver, songs):
    app = driver.open()
    app.go("history", "top")
    app.wait("T.one('#main .empty')?.innerText.includes('Nothing played yet')")
    assert app.js("!T.one('#main .fact') && !T.named('Save as a playlist', '#main')")


# ---- bringing playlists in

def test_importing_a_playlist_file(app, tmp_path):
    file = tmp_path / "From Spotify.csv"
    file.write_text("Track Name,Artist Name(s),Album Name,Duration (ms)\nAround the World,Daft Punk,Discovery,430000\n"
                    "Nothing like this,Nobody at all,Nowhere,1000\n")
    app.go("import")
    app.wait("!!T.named('Choose a file', '#main')")
    app.window.import_file(str(file))
    app.wait("T.one('#main').innerText.includes('1 song')")
    app.wait("T.texts('#library .item .title').includes('From Spotify')")
    assert "Nothing like this" in app.js("T.one('#main').innerText")
    app.press("Open the playlist", "#main")
    app.wait("T.one('#main h1')?.innerText === 'From Spotify'")


ROAD_TRIP, LONG_WAY = (f"https://open.spotify.com/playlist/{letter * 22}" for letter in "ab")


def test_a_playlist_from_spotify_by_its_link(app):
    app.search(ROAD_TRIP)
    app.at("import")
    app.wait("T.one('#main h1')?.innerText === 'Road trip'")
    assert app.texts("#main .on-spotify .title") == ["Around the World"] * 3
    shown = app.js("T.one('#main').innerText")
    assert "Somebody" in shown and "3 songs" in shown and "first 100" not in shown
    assert app.library.playlists() == [], "it is only shown"
    app.press("Add to your library", "#main")
    app.at("playlist")
    app.wait("T.one('#main h1')?.innerText === 'Road trip' && T.all('#main .row').length === 3")
    assert app.spotify.asked == [f"playlist/{'a' * 22}"]


def test_what_is_missing_from_a_playlist_from_spotify(app):
    app.go("import")
    app.at("import")
    app.js(f"T.type(T.named('Link to a playlist', '#main'), {LONG_WAY!r})")
    app.press("Continue", "#main")
    app.wait("T.one('#main h1')?.innerText === 'Long way'")
    assert "Spotify only shows the first 100" in app.js("T.one('#main').innerText"), "a longer one needs a file"
    app.press("Add to your library", "#main")
    app.wait("T.one('#main .import-news')?.innerText.includes('Nobody at all – Nothing like this')")
    assert app.js("T.named('Add to your library', '#main')") is None, "a second time would make a second playlist"
    app.press("Open the playlist", "#main")
    app.wait("T.one('#main h1')?.innerText === 'Long way' && T.one('#main .meta').innerText.includes('99 songs')")
    app.library.delete_playlist(app.library.playlists()[0]["id"])
    app.window.page.tell({"type": "library"})
    app.wait("!T.texts('#library .item .title').includes('Long way')")
    app.at("import")  # the page of what is gone is left
    app.wait("!!T.named('Add to your library', '#main')")
    assert app.js("T.named('Open the playlist', '#main')") is None, "it is gone"


def test_a_playlist_that_spotify_does_not_show(app):
    app.search(f"https://open.spotify.com/playlist/{'x' * 22}")
    app.at("import")
    app.wait("T.one('#main').innerText.includes('It may be private') && !!T.named('Choose a file', '#main')")


def test_the_listener_can_go_elsewhere_while_a_playlist_is_brought_in(app, tmp_path):
    answer, working = threading.Event(), app.api.catalogue._call
    app.api.catalogue._call = lambda *asked: (asked[0] == "search" and answer.wait(10), working(*asked))[1]
    file = tmp_path / "Long.csv"
    file.write_text("Track Name,Artist Name(s)\n" + "Around the World,Daft Punk\n" * 12)
    app.go("home")
    app.at("home")
    app.window.import_file(str(file))
    app.at("import")
    app.go("liked")
    app.at("liked")
    answer.set()
    app.wait("T.texts('#toasts .toast').some((t) => t.startsWith('“Long” is here, with 12 songs'))")
    app.at("liked")  # it doesn't pull them back
    app.press("Open", "#toasts")
    app.wait("T.one('#main h1')?.innerText === 'Long'")


def test_a_file_that_is_no_playlist(app, tmp_path):
    file = tmp_path / "notes.csv"
    file.write_text("")
    app.window.import_file(str(file))
    app.wait("T.one('#main').innerText.includes('That file is empty')")


def test_copying_a_public_playlist(app):
    app.go("playlist", "PLx")
    app.wait("T.all('#main .row').length === 6")
    app.js("T.all('#main .head button').find((b) => b.getAttribute('aria-label')?.startsWith('More options')).click()")
    app.press("Make my own copy", "[role=menu]")
    app.wait("T.texts('#toasts .toast').some((t) => t.startsWith('Copied 6 songs'))")
    app.press("Open", "#toasts")
    app.wait("T.one('#main .kind')?.innerText.toLowerCase() === 'your playlist'")


# ---- the library on the left

def names(app):
    return app.texts("#library .item .title")


def test_the_library_lists_everything_that_is_kept(driver, songs):
    driver.library.create_playlist("Road trip", songs)
    driver.library.save({"type": "album", "id": "MPREb_1", "title": "Discovery", "artists": [{"name": "Daft Punk", "id": None}]}, True)
    driver.library.save({"type": "artist", "id": "UC1", "title": "Moby"}, True)
    app = driver.open()
    app.wait("T.all('#library .item').length === 5")
    assert names(app)[:2] == ["Liked Songs", "Your files"]
    assert set(app.texts("#library .item .under")) == {"0 songs", "Music folders", "Playlist • 10 songs", "Album • Daft Punk", "Artist"}
    assert app.texts("#library .chip") == ["Playlists", "Albums", "Artists"]
    app.js("T.named('Albums', '#library .chips').focus()")
    app.press("Albums", "#library .chips")
    assert app.js("document.activeElement.innerText") == "Albums", "the keyboard stays where it was"
    app.wait("T.all('#library .item').length === 1")
    assert names(app) == ["Discovery"]
    app.press("Albums", "#library .chips")
    app.js("T.type(T.named('Find in your library', '#library'), 'mob')")
    app.wait("T.all('#library .item').length === 1")
    assert names(app) == ["Moby"]
    app.js("T.key('ArrowDown', {}, T.named('Find in your library', '#library'))")
    app.wait("document.activeElement === T.one('#library .item')")
    app.js("T.type(T.named('Find in your library', '#library'), 'mobx')")
    app.wait("T.one('#library .items').innerText.includes('Nothing in your library matches that')")
    app.js("T.key('Escape', {}, T.named('Find in your library', '#library'))")
    app.wait("T.all('#library .item').length === 5 && T.named('Find in your library', '#library').value === ''")


def test_the_library_offers_only_what_helps(driver, songs):
    app = driver.open()
    app.wait("T.all('#library .item').length === 2")
    assert app.js("!T.one('#library .filter') && !T.one('#library .chip')"), "there is nothing to look for yet"
    driver.library.create_playlist("Road trip", songs)
    app.window.page.tell({"type": "library"})
    app.wait("!!T.named('Find in your library', '#library')")
    assert app.js("!T.one('#library .chip')"), "there are only playlists"


def test_the_library_only_draws_what_changed(driver, songs):
    """So that no cover flickers and the keyboard stays where it is."""
    trip = driver.library.create_playlist("Road trip", songs)
    driver.library.create_playlist("Rainy days", songs[:2])
    app = driver.open()
    app.wait("T.all('#library .item').length === 4")
    order = names(app)
    app.js("void T.all('#library .item').forEach((item, i) => { item.number = i; })")

    def numbers():
        return app.js("T.all('#library .item').map((item) => item.number ?? null)")

    def with_keyboard():
        return app.js("T.one('.title', document.activeElement)?.innerText")
    app.js("T.all('#library .item')[1].focus()")
    app.go("playlist", trip)
    app.wait("T.all('#main .row').length > 2")
    app.press("Add to Liked Songs", "#main .row")
    app.wait("T.one('#library .item .under').innerText === '1 song'")
    assert (names(app), numbers()) == (order, [None, 1, 2, 3])
    assert with_keyboard() == "Your files"
    place = order.index("Road trip")
    app.js(f"T.all('#library .item')[{place}].focus()")
    app.js("T.menu(T.one('#main .row'))")
    app.press("Remove from this playlist", ".menu")
    app.wait("T.texts('#library .item .under').includes('Playlist • 9 songs')")
    assert with_keyboard() == "Road trip"


@pytest.fixture
def kept(driver, songs):
    """A library with a few things in it."""
    driver.library.create_playlist("Road trip", songs)
    driver.library.save({"type": "album", "id": "MPREb_1", "title": "An album", "artists": [{"name": "Daft Punk", "id": None}]}, True)
    driver.library.save({"type": "artist", "id": "UC1", "title": "Mob", "subtitle": "4M monthly audience"}, True)
    driver.library.create_playlist("Calm", songs[:2])
    app = driver.open()
    app.wait("T.all('#library .item').length === 6")
    return app


def named(app, where):
    return [name for name in app.texts(f"{where} .title") if name not in ("Liked Songs", "Your files")]


def test_the_library_in_another_order(kept):
    assert named(kept, "#library .item") == ["Calm", "Mob", "An album", "Road trip"]
    kept.press("Sort your library", "#library")
    assert kept.texts("[role=menu] [role^=menuitem]") == ["Recently changed", "Recently played", "Recently added", "A to Z"]
    kept.press("A to Z", "[role=menu]")
    kept.wait("T.texts('#library .item .title').indexOf('An album') < T.texts('#library .item .title').indexOf('Calm')")
    assert named(kept, "#library .item") == ["An album", "Calm", "Mob", "Road trip"]
    assert kept.api.settings()["libraryOrder"] == "title"


def test_what_was_played_last_comes_first(kept):
    kept.press("Sort your library", "#library")
    kept.press("Recently played", "[role=menu]")
    kept.js("T.twice(T.all('#library .item').find((e) => e.title === 'Road trip'))")
    kept.wait("!!T.named('Pause', '#bar')")
    assert kept.texts("#library .item .title")[2] != "Road trip"
    kept.js("(FakeYouTube.length = 20, FakeYouTube.speed = 3)")  # so that half of the song was soon heard
    kept.wait("T.texts('#library .item .title')[2] === 'Road trip'")


def test_the_whole_library_on_a_page(kept):
    kept.press("Your library", "#library")
    kept.wait("T.one('#main h1')?.innerText === 'Your library'")
    assert kept.texts("#main .card .title") == ["Liked Songs", "Your files", "Calm", "Mob", "An album", "Road trip"]
    assert kept.texts("#main .chip") == ["Playlists", "Albums", "Artists"]
    assert kept.js("T.one('#main .card.artist .under').innerText") == "Artist", "a number from the day it was saved says nothing"
    left = "(selector) => Math.round(T.one(selector).getBoundingClientRect().left)"
    assert kept.js(f"['#main h1', '#main .chip', '#main .card .cover'].map({left})") == [kept.js(f"({left})('#main h1')")] * 3, "all of it begins at one line"
    kept.press("Playlists", "#main .chips")
    kept.wait("T.texts('#main .card .title').join() === 'Calm,Road trip'")
    kept.press("Playlists", "#main .chips")
    kept.press("Sort your library", "#main")
    kept.press("A to Z", "[role=menu]")
    kept.wait("T.texts('#main .card .title')[2] === 'An album'")
    kept.press("Filter", "#main")
    kept.js("T.type(T.named('Filter this list', '#main'), 'daft')")
    kept.wait("T.texts('#main .card .title').join() === 'An album'")
    kept.js("T.type(T.named('Filter this list', '#main'), 'nothing like this')")
    kept.wait("T.one('#main').innerText.includes('Nothing in your library matches that')")


def test_the_page_of_the_library_follows_what_changes(kept):
    kept.press("Your library", "#library")
    kept.wait("T.one('#main h1')?.innerText === 'Your library' && T.all('#main .card').length === 6")
    kept.js("void T.all('#main .card').forEach((card, i) => { card.number = i; })")
    numbers = "T.all('#main .card').map((card) => card.number ?? null)"
    assert named(kept, "#main") == ["Calm", "Mob", "An album", "Road trip"]
    kept.js("T.menu(T.all('#main .card').at(-1))")
    kept.press("Pin to the top", "[role=menu]")
    kept.wait("T.texts('#main .card .title')[2] === 'Road trip'")
    assert kept.js(numbers) == [0, 1, 5, 2, 3, 4], "it was only moved"
    kept.js("T.menu(T.all('#main .card').at(-1))")
    kept.press("Remove from your library", "[role=menu]")
    kept.wait("T.all('#main .card').length === 5")
    assert kept.js(numbers) == [0, 1, 5, 2, 3], "the others were left alone"


def test_an_empty_library_offers_to_bring_playlists_along(app, songs):
    app.press("Bring a playlist from Spotify", "#library")
    app.wait("!!T.named('Choose a file', '#main')")
    app.library.create_playlist("Road trip", songs)
    app.window.page.tell({"type": "library"})
    app.wait("T.texts('#library .item .title').includes('Road trip')")
    assert app.js("T.named('Bring a playlist from Spotify', '#library')") is None


@pytest.mark.parametrize("name", ["Liked Songs", "Your files"])
def test_what_only_you_have_has_no_link(app, name):
    app.js(f"T.menu(T.all('#library .item').find((i) => T.one('.title', i).innerText === {name!r}))")
    app.wait("!!T.named('Play', '[role=menu]')")
    assert app.js("T.named('Copy link', '[role=menu]')") is None


def test_it_shows_where_you_are_and_what_plays(driver, songs):
    driver.library.create_playlist("Road trip", songs)
    app = driver.open()
    item = "T.all('#library .item').find((i) => T.one('.title', i).innerText === 'Road trip')"
    app.wait(f"!!{item}")
    app.js(f"{item}.click()")
    app.wait(f"T.one('#main h1')?.innerText === 'Road trip' && {item}.classList.contains('here')")
    app.press("Play", "#main .head")
    app.wait(f"{item}.classList.contains('playing') && !{item}.classList.contains('still')")


def test_a_new_playlist_from_the_library(app):
    app.press("Add to your library", "#library")
    app.press("New playlist", "[role=menu]")
    app.wait("!!T.one('dialog[open]')")
    app.js("(T.type(T.named('Name', 'dialog'), 'Morning'), T.key('Enter', {}, T.named('Name', 'dialog')))")
    app.press("Create", "dialog")
    app.wait("T.one('#main h1')?.innerText === 'Morning'")
    assert "Morning" in names(app)


def test_things_in_the_library_can_be_pinned(driver, songs):
    old = driver.library.create_playlist("Old", songs[:1])
    driver.library.save({"type": "album", "id": "MPREb_1", "title": "Discovery", "artists": [{"name": "Daft Punk", "id": None}]}, True)
    app = driver.open()
    app.wait("T.all('#library .item').length === 4")
    assert names(app)[2:] == ["Discovery", "Old"]
    app.js("T.menu(T.all('#library .item').find((i) => T.one('.title', i).innerText === 'Old'))")
    app.press("Pin to the top", "[role=menu]")
    app.wait("T.texts('#library .item .title').slice(2).join() === 'Old,Discovery'")
    assert app.js("T.all('#library .item .pinned').length") == 1
    app.until(lambda: app.api.settings()["pins"] == [old], what="the pin to be kept")
    app.js("T.menu(T.all('#library .item').find((i) => T.one('.title', i).innerText === 'Old'))")
    app.press("Unpin", "[role=menu]")
    app.wait("T.texts('#library .item .title').slice(2).join() === 'Discovery,Old'")
    app.until(lambda: app.api.settings()["pins"] == [], what="the pin to be gone")


def test_only_what_is_in_the_library_can_be_pinned(app):
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.wait("!!T.one('#main .head h1')")
    app.js("T.all('#main .head button').find((b) => b.ariaLabel?.startsWith('More options')).click()")
    app.wait("!!T.named('Save to your library', '[role=menu]')")
    assert app.js("T.named('Pin to the top', '[role=menu]')") is None


def test_the_filters_of_the_library_stay_in_one_row(driver, songs):
    driver.library.create_playlist("Road trip", songs)
    for kind in ("album", "artist", "podcast"):
        driver.library.save({"type": kind, "id": kind, "title": f"One {kind}"}, True)
    app = driver.open()
    app.wait("T.all('#library .chip').length === 4")
    row = "T.one('#library .chips')"
    assert app.js("new Set(T.all('#library .chip').map((chip) => chip.getBoundingClientRect().top)).size") == 1
    assert app.js(f"{row}.classList.contains('more')"), "the row shows that it goes on"
    app.js(f"{row}.dispatchEvent(new WheelEvent('wheel', {{ deltaY: 400, bubbles: true, cancelable: true }}))")
    app.wait(f"{row}.scrollLeft > 20 && !{row}.classList.contains('more')")
    app.press("Podcasts", "#library .chips")
    app.wait("T.texts('#library .item .title').join() === 'One podcast'")
    assert app.js(f"{row}.scrollLeft") > 20, "it stays where it was"
