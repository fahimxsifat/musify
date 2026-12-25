"""Lists of songs: albums, playlists and Liked Songs."""

import json
import threading

import pytest
from gi.repository import GdkPixbuf

ALBUM = "MPREb_K8qWMWVqXGi"


def rows(app):
    return app.js("T.all('#main .row').map((r) => T.one('.title', r).innerText)")


def open_mine(app, songs, title="Road trip"):
    playlist = app.library.create_playlist(title, songs)
    app.window.page.tell({"type": "library"})
    app.go("playlist", playlist)
    app.wait(f"T.one('#main h1')?.innerText === {json.dumps(title)} && T.all('#main .row').length > 0")
    return playlist


def row(name):
    return f"T.all('#main .row').find((r) => T.one('.title', r).innerText === {json.dumps(name)})"


def test_an_album_page(app):
    app.go("album", ALBUM)
    app.wait("T.all('#main .row').length === 6")
    page = app.js("T.one('#main .head').innerText")
    for part in ("Album", "Random Access Memories", "Daft Punk", "2013", "6 songs"):
        assert part in page
    assert rows(app)[:2] == ["Give Life Back to Music", "The Game of Love"]
    app.wait("T.texts('#main h2').includes('Other versions')")


def test_a_double_click_plays_from_that_song_and_marks_it(app, songs):
    open_mine(app, songs)
    app.js(f"T.twice({row('Song 3')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 3'")
    app.wait(f"{row('Song 3')}.classList.contains('playing')")
    app.press("Next", "#bar")
    app.wait(f"{row('Song 4')}.classList.contains('playing') && !{row('Song 3')}.classList.contains('playing')")


def test_the_number_turns_into_a_play_button(app, songs):
    open_mine(app, songs)
    app.press("Play Song 5", "#main")
    app.wait("T.one('#bar .title')?.innerText === 'Song 5' && !!T.named('Pause Song 5', '#main')")
    app.press("Pause Song 5", "#main")
    app.wait("!!T.named('Play', '#bar') && !!T.named('Play Song 5', '#main')")


@pytest.mark.parametrize("size", [(1800, 900), (1360, 860), (900, 800), (700, 700)])
def test_the_headings_belong_to_the_columns_and_stay_in_view(driver, songs, size):
    app = driver.open(size=size)
    open_mine(app, [{**songs[n % 10], "id": f"many{n:07d}"} for n in range(60)])
    columns = "(row) => T.all(':scope > *', T.one(row)).map((e) => [[...e.classList].find((c) => c.startsWith('c-')), Math.round(e.getBoundingClientRect().x)])"
    app.pump(0.2)
    heading, first = app.js(f"[({columns})('#main .columns'), ({columns})('#main .row')]")
    assert heading == first and len(heading) >= 3
    clock, length = app.js("[T.one('#main .columns .icon[data-icon=clock]'), T.one('#main .row .length')].map((e) => Math.round(e.getBoundingClientRect().right))")
    assert abs(clock - length) <= 1
    places = "(() => { const at = (s) => T.one(s).getBoundingClientRect(); return [at('#main .columns').bottom, at('#main .row').top, at('#main .columns').top - at('#main .page').top]; })()"
    bottom, top, _ = app.js(places)
    assert 0 <= top - bottom <= 12
    app.js("(T.one('#main .page').scrollTop = 1500)")
    app.wait("T.one('#main .top-bar-inside')?.innerText.includes('Road trip') && !!T.named('Play', '#main .top-bar-inside')")
    assert app.js(places)[2] == app.js("T.one('#main .top-bar-inside').offsetHeight") == 60


def test_a_screen_reader_can_read_a_list_as_a_table(app, songs):
    open_mine(app, songs)
    count = len(songs)
    assert app.js("""(() => {
        const grid = T.one('#main [role=grid]');
        const [heads, first] = grid.querySelectorAll('[role=row]');
        return { rows: grid.ariaRowCount, heads: [...heads.children].map((head) => [head.role || head.getAttribute('role'), head.ariaLabel]),
          at: [heads.ariaRowIndex, first.ariaRowIndex], cells: [...first.children].map((cell) => cell.getAttribute('role')) };
    })()""") == {
        "rows": str(count + 1), "at": ["1", "2"], "cells": ["gridcell"] * 5,
        "heads": [["columnheader", name] for name in ("Number", "Title", "Album", "Added", "Length")]}


def test_beside_the_panel_there_is_room_for_every_column(driver, songs):
    app = driver.open(size=(1430, 890))
    open_mine(app, songs)
    app.press("Play", "#main .head")
    app.wait("!!T.one('#now')")
    assert app.texts("#main .columns > *") == ["#", "Title", "Album", "Added", ""]


@pytest.mark.parametrize("name", ["Lieblingssongs", "Schwimmbadpommes mit Ketchup", "Donaudampfschifffahrtsgesellschaft", "WWW MIAMI"])
def test_the_words_of_a_headline_stay_whole(driver, songs, name):
    """The letters are as large as the longest word allows."""
    app = driver.open(size=(1330, 800))
    open_mine(app, songs, name)
    broken, size = "T.cramped([T.one('#main .head h1').innerText], T.one('#main .headline'))", "parseFloat(getComputedStyle(T.one('#main .head h1')).fontSize)"
    alone = app.js(size)
    assert app.js(broken) == []
    app.press("Play", "#main .head")  # now the panel takes its share
    app.wait("!!T.one('#now .queue-row')")
    assert app.js(broken) == []
    assert 20 <= app.js(size) <= alone


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_nothing_lies_over_the_title(app, songs, theme):
    app.api.call("setSetting", ["theme", theme])
    open_mine(app, songs)
    app.js("(T.one('#main .page').style.setProperty('--tint', 'rgb(0, 0, 255)'), 1)")
    app.pump(0.8)
    app.picture(app.folder / "page.png")
    picture = GdkPixbuf.Pixbuf.new_from_file(str(app.folder / "page.png"))
    box = app.js("(() => { const b = T.one('#main h1').getBoundingClientRect(); return [b.x, b.y, b.width, b.height].map(Math.round); })()")
    colour = app.js("getComputedStyle(T.one('#main h1')).color.match(/[\\d.]+/g).slice(0, 3).map(Number)")
    pixels, stride, channels = picture.get_pixels(), picture.get_rowstride(), picture.get_n_channels()
    drawn = (pixels[y * stride + x * channels:][:3] for y in range(box[1], box[1] + box[3]) for x in range(box[0], box[0] + 200))
    assert any(all(abs(a - b) < 20 for a, b in zip(pixel, colour)) for pixel in drawn), "the title keeps its full colour"


def test_the_pause_button_of_a_list_can_be_seen(app, songs):
    open_mine(app, songs)
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#main .head')")
    app.pump(0.4)  # its colours change gently
    colours = app.js("(() => { const look = getComputedStyle(T.named('Pause', '#main .head')); return [look.color, look.backgroundColor]; })()")
    assert colours[0] != colours[1]


def test_shuffle_play(app, songs):
    open_mine(app, songs)
    app.press("Shuffle", "#main .head")
    app.wait("!!T.one('#bar .title') && T.named('Shuffle', '#bar').getAttribute('aria-pressed') === 'true'")


def test_filter_and_sort(app, songs):
    open_mine(app, songs)
    app.press("Filter", "#main")
    app.js("T.type(T.named('Filter this list', '#main'), 'artist 2')")
    app.wait("T.all('#main .row').length === 3")
    assert rows(app) == ["Song 2", "Song 5", "Song 8"]
    app.js("T.key('Escape', {}, T.named('Filter this list', '#main'))")
    app.wait("T.all('#main .row').length === 10")
    app.js("T.press('Title', '#main .columns')")
    app.wait("T.all('#main .row').length === 10")
    app.js("T.press('Title', '#main .columns')")
    app.wait("T.one('#main .row .title').innerText === 'Song 10'")
    app.js("T.press('Title', '#main .columns')")
    app.wait("T.one('#main .row .title').innerText === 'Song 1' && T.texts('#main .row .title')[1] === 'Song 2'")


def titles(app):
    return app.texts("#main .row .title")


def sort(app, name):
    app.press("Sort", "#main .head")
    app.wait("!!T.one('[role=menu]')")
    app.press(name, "[role=menu]")


def test_sorting_with_the_menu(app, songs):
    """It has what is no column, and works where there is no room for the names of the columns."""
    playlist = open_mine(app, songs)
    app.press("Sort", "#main .head")
    assert app.texts("[role=menu] [role^=menuitem]") == ["Your order", "Title", "Artist", "Album", "Date added", "Length", "Most played"]
    app.press("Artist", "[role=menu]")
    app.wait("T.texts('#main .row .title').slice(0, 4).join() === 'Song 3,Song 6,Song 9,Song 1'")
    sort(app, "Reverse order")
    app.wait("T.texts('#main .row .title').slice(0, 4).join() === 'Song 2,Song 5,Song 8,Song 1'")
    assert app.api.settings()["sorts"] == {playlist: "-artist"}
    app.go("home")
    app.wait("!T.one('#main .row')")
    app.go("playlist", playlist)
    app.wait("T.one('#main .row .title')?.innerText === 'Song 2'")
    sort(app, "Your order")
    app.wait("T.one('#main .row .title').innerText === 'Song 1'")
    assert app.api.settings()["sorts"] == {}


def test_the_columns_and_the_menu_agree(app, songs):
    playlist = open_mine(app, songs)
    app.press("Title", "#main .columns")
    app.press("Title", "#main .columns")
    assert app.api.settings()["sorts"] == {playlist: "-title"}
    app.press("Sort", "#main .head")
    assert app.texts("[role=menu] [aria-checked=true]") == ["Title", "Reverse order"]
    app.press("Length", "[role=menu]")
    assert app.js("T.all('#main .columns [aria-sort]').map((e) => [e.ariaLabel, e.ariaSort])") == [["Length", "ascending"]]


def test_the_songs_played_most_come_first(app, songs):
    open_mine(app, songs)
    for song in (songs[4], songs[4], songs[7]):
        app.library.record_play(song, None)
    sort(app, "Most played")
    app.wait("T.texts('#main .row .title').slice(0, 3).join() === 'Song 5,Song 8,Song 1'")
    assert app.texts("#main .columns [role=columnheader]")[-2:-1] == ["Plays"], "in place of the date"
    assert app.texts("#main .c-plays")[1:3] == ["2", "1"]
    ends = app.js("""T.all('#main .c-plays').slice(0, 3).map((cell) => {
        const range = document.createRange();
        range.selectNode([cell, ...cell.childNodes].find((one) => one.nodeType === 3) || cell.firstChild);
        return Math.round(range.getBoundingClientRect().right);
    })""")
    assert len(set(ends)) == 1, "the numbers stand below their name"
    sort(app, "Your order")
    app.wait("T.texts('#main .columns [role=columnheader]').includes('Added')")


def test_the_play_button_plays_what_is_to_be_seen(app, songs):
    open_mine(app, songs)
    sort(app, "Title")
    sort(app, "Reverse order")
    app.press("Filter", "#main")
    app.js("T.type(T.named('Filter this list', '#main'), 'artist 2')")
    app.press("Play", "#main .head")
    app.wait("T.one('#bar .title')?.innerText === 'Song 10'")
    app.press("Next", "#bar")
    app.wait("T.one('#bar .title')?.innerText === 'Song 9'")


def test_playing_a_sorted_list_keeps_the_order_on_screen(app, songs):
    open_mine(app, songs)
    app.press("Title", "#main .columns")
    app.press("Title", "#main .columns")
    app.wait("T.one('#main .row .title').innerText === 'Song 10'")
    app.js(f"T.twice({row('Song 9')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 9'")
    app.press("Next", "#bar")
    app.wait("T.one('#bar .title')?.innerText === 'Song 8'")


def test_a_long_list_only_builds_what_is_on_screen(app, songs):
    many = [{**songs[0], "id": f"many{n:07d}", "title": f"Number {n}"} for n in range(1500)]
    playlist = app.library.create_playlist("Long", many)
    app.go("playlist", playlist)
    app.wait("T.all('#main .row').length > 5")
    assert app.js("document.querySelectorAll('#main .row').length") < 80
    app.js("(() => { const page = T.one('#main .page'); page.scrollTop = page.scrollHeight; })()")
    app.wait("T.texts('#main .row .title').includes('Number 1499')")
    assert app.js("document.querySelectorAll('#main .row').length") < 80


def test_further_pages_of_a_public_playlist_arrive_by_themselves(app):
    app.go("playlist", "LONG")
    app.wait("T.one('#main h1')?.innerText.startsWith('Spotify Top 500')")
    app.wait("T.all('#main .row').length === 6")


def test_selecting_several_songs(app, songs):
    open_mine(app, songs)
    app.js(f"T.tap({row('Song 2')})")
    app.js(f"T.tap({row('Song 4')}, {{shiftKey: true}})")
    app.js(f"T.tap({row('Song 7')}, {{ctrlKey: true}})")
    selected = "T.all('#main .row.selected').map((r) => T.one('.title', r).innerText)"
    assert app.js(selected) == ["Song 2", "Song 3", "Song 4", "Song 7"]
    app.js("T.key('a', {ctrlKey: true}, T.one('#main .row.selected'))")
    app.wait(f"({selected}).length === 10")


SELECTED = "T.all('#main .row.selected').map((r) => T.one('.title', r).innerText)"


def test_chosen_songs_stay_chosen_when_more_of_a_long_list_comes(driver):
    more = threading.Event()
    i, match = next((i, match) for i, (match, page) in enumerate(driver.pages.answers) if page == "playlist_more")
    driver.pages.answers[i] = (lambda *asked: match(*asked) and more.wait(20), "playlist_more")
    app = driver.open()
    app.go("playlist", "LONG")
    app.wait("T.all('#main .row').length > 1")
    before = app.js("T.all('#main .row').length")
    app.js("(T.tap(T.all('#main .row')[0]), T.tap(T.all('#main .row')[1], { ctrlKey: true }), 1)")
    chosen = app.js(SELECTED)
    more.set()
    app.wait(f"T.all('#main .row').length > {before}")
    assert app.js(SELECTED) == chosen and len(chosen) == 2
    assert app.js("document.activeElement === T.all('#main .row')[1]"), "and the keyboard is still where it was"


def test_chosen_songs_stay_chosen_when_the_list_is_sorted(app, songs):
    open_mine(app, songs)
    app.js(f"(T.tap({row('Song 2')}), T.tap({row('Song 4')}, {{ ctrlKey: true }}), 1)")
    app.press("Length", "#main .columns")
    app.press("Length", "#main .columns")
    app.wait("T.one('#main .row .title').innerText === 'Song 10'")
    assert app.js(SELECTED) == ["Song 4", "Song 2"]
    assert app.js("T.one('.title', document.activeElement)?.innerText") != "Song 10", "nobody is there"


def test_chosen_songs_stay_chosen_when_the_list_is_read_anew(driver, songs):
    """As it is when a song comes back after all."""
    for song in (songs[0], songs[2], songs[4]):
        driver.library.like(song, True)
    app = driver.open()
    app.go("liked")
    app.wait("T.all('#main .row').length === 3")
    app.js(f"(T.tap({row('Song 1')}), T.tap({row('Song 5')}, {{ ctrlKey: true }}), 1)")
    app.js(f"T.one('.heart', {row('Song 3')}).click()")
    app.wait("T.all('#main .row').length === 2")
    assert app.js(SELECTED) == ["Song 5", "Song 1"]
    app.press("Undo", "#toasts")
    app.wait("T.all('#main .row').length === 3")
    assert app.js(SELECTED) == ["Song 5", "Song 1"]
    assert app.js(f"document.activeElement === {row('Song 5')}")


def test_one_song_after_the_other_can_be_removed_with_the_keyboard(app, songs):
    open_mine(app, songs)
    app.js(f"T.tap({row('Song 2')})")
    for gone in ("Song 2", "Song 3"):
        app.js("T.key('Delete')")
        app.wait(f"!{row(gone)}")
    app.until(lambda: [track["title"] for track in app.library.playlist(app.library.playlists()[0]["id"])["tracks"]][:2] == ["Song 1", "Song 4"], what="the shorter playlist")


def test_moving_through_the_list_with_the_keyboard(app, songs):
    open_mine(app, songs)
    app.js(f"T.tap({row('Song 2')})")
    app.js("T.key('ArrowDown')")
    app.js("T.key('ArrowDown')")
    app.wait(f"document.activeElement === {row('Song 4')}")
    app.js("T.key('Enter')")
    app.wait("T.one('#bar .title')?.innerText === 'Song 4'")


# ---- the menu of a song

def test_the_menu_of_a_song(app, songs):
    open_mine(app, songs)
    app.js(f"T.menu({row('Song 2')})")
    app.wait("!!T.one('[role=menu]')")
    names = app.texts("[role=menu] [role^=menuitem]")
    for name in ("Play next", "Add to queue", "Add to playlist", "Add to Liked Songs", "Start radio", "Go to artist", "Go to album",
                 "Copy link", "Remove from this playlist"):
        assert name in names
    app.js("T.key('Escape')")
    app.wait("!T.one('[role=menu]')")


def test_pointer_and_keyboard_share_one_place_in_a_menu(app, songs):
    open_mine(app, songs)
    app.js(f"T.menu({row('Song 2')})")
    app.wait("!!T.one('[role=menu]')")
    lit = "T.all('[role=menu] [role^=menuitem]').filter((e) => getComputedStyle(e).backgroundColor !== 'rgba(0, 0, 0, 0)').map((e) => e.innerText)"
    app.js("T.key('ArrowDown')")
    app.wait(f"({lit}).join() === 'Play next'")
    app.js("T.pointer(T.named('Go to artist', '[role=menu]'), 'pointerenter')")
    app.wait(f"({lit}).join() === 'Go to artist'")
    app.js("T.key('ArrowDown')")
    app.wait(f"({lit}).join() === 'Go to album'")


def test_the_pointer_opens_a_smaller_menu_and_the_keyboard_goes_into_it(app, songs):
    app.library.create_playlist("Party", [])
    open_mine(app, songs)
    app.js(f"T.menu({row('Song 2')})")
    app.wait("!!T.one('[role=menu]')")
    app.js("T.pointer(T.named('Add to playlist', '[role=menu]'), 'pointerenter')")
    app.wait("!!T.one('[role=menu].sub')")
    assert app.js("document.activeElement.innerText") == "Add to playlist"
    app.js("T.key('ArrowRight')")
    app.wait("!!document.activeElement.closest('.sub')")
    app.js("T.key('ArrowLeft')")
    app.wait("!T.one('[role=menu].sub') && document.activeElement.innerText === 'Add to playlist'")


def test_queueing_from_the_menu(app, songs):
    open_mine(app, songs)
    app.js(f"T.twice({row('Song 1')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 1'")
    app.js(f"T.menu({row('Song 8')})")
    app.press("Play next", "[role=menu]")
    app.wait("T.texts('#toasts .toast').length > 0")
    app.press("Next", "#bar")
    app.wait("T.one('#bar .title').innerText === 'Song 8'")
    app.press("Next", "#bar")
    app.wait("T.one('#bar .title').innerText === 'Song 2'")


def test_adding_songs_to_another_playlist(app, songs):
    other = app.library.create_playlist("Favourites", songs[:1])
    open_mine(app, songs)
    app.wait("T.texts('#library .item .title').includes('Favourites')")
    app.js(f"(T.tap({row('Song 1')}), T.tap({row('Song 3')}, {{shiftKey: true}}), T.menu({row('Song 2')}))")
    app.press("Add to playlist", "[role=menu]")
    app.press("Favourites", "[role=menu] [role=menu], [role=menu].sub")
    app.until(lambda: len(app.library.playlist(other)["tracks"]) == 3, what="the songs in the other playlist")
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Added 2 songs to Favourites'))")


def test_a_new_playlist_from_a_song(app, songs):
    open_mine(app, songs)
    app.js(f"T.menu({row('Song 2')})")
    app.press("Add to playlist", "[role=menu]")
    app.press("New playlist", "[role=menu].sub")
    app.wait("!!T.one('dialog[open]')")
    app.js("T.type(T.named('Name', 'dialog'), 'Sunday')")
    app.press("Create", "dialog")
    app.until(lambda: [p["title"] for p in app.library.playlists()].count("Sunday") == 1, what="the new playlist")
    made = next(p for p in app.library.playlists() if p["title"] == "Sunday")
    assert [t["title"] for t in app.library.playlist(made["id"])["tracks"]] == ["Song 2"]


def test_removing_songs_can_be_undone(app, songs):
    playlist = open_mine(app, songs)
    app.js(f"T.menu({row('Song 2')})")
    app.press("Remove from this playlist", "[role=menu]")
    app.wait("T.all('#main .row').length === 9")
    app.until(lambda: len(app.library.playlist(playlist)["tracks"]) == 9, what="the removal")
    app.press("Undo", "#toasts")
    app.wait("T.all('#main .row').length === 10")
    app.until(lambda: [t["title"] for t in app.library.playlist(playlist)["tracks"]] == [s["title"] for s in songs], what="the song back in place")


def test_reordering_by_dragging(app, songs):
    playlist = open_mine(app, songs)
    app.js(f"T.drag({row('Song 5')}, {row('Song 2')}, 0.1)")
    app.wait("T.texts('#main .row .title')[1] === 'Song 5'")
    app.until(lambda: app.library.playlist(playlist)["tracks"][1]["title"] == "Song 5", what="the new order to be kept")


def test_dragging_a_song_onto_a_playlist(app, songs):
    other = app.library.create_playlist("Favourites", [])
    open_mine(app, songs)
    app.wait("T.texts('#library .item .title').includes('Favourites')")
    app.js(f"T.drag({row('Song 6')}, T.all('#library .item').find((i) => T.one('.title', i).innerText === 'Favourites'))")
    app.until(lambda: [t["title"] for t in app.library.playlist(other)["tracks"]] == ["Song 6"], what="the dropped song")


def test_a_sorted_list_cannot_be_rearranged(app, songs):
    playlist = open_mine(app, songs)
    app.press("Title", "#main .columns")
    app.pump(0.1)
    app.js(f"T.drag({row('Song 5')}, {row('Song 2')}, 0.1)")
    app.pump(0.2)
    assert [t["title"] for t in app.library.playlist(playlist)["tracks"]] == [s["title"] for s in songs]


# ---- own playlists

def test_renaming_a_playlist(app, songs):
    playlist = open_mine(app, songs)
    app.press("More options for Road trip", "#main .head")
    app.press("Edit details", "[role=menu]")
    app.wait("!!T.one('dialog[open]')")
    app.js("(T.type(T.named('Name', 'dialog'), 'Holiday'), T.type(T.named('Description', 'dialog'), 'Sun and sea'))")
    app.press("Save", "dialog")
    app.wait("T.one('#main h1').innerText === 'Holiday' && T.one('#main .head').innerText.includes('Sun and sea')")
    app.wait("T.texts('#library .item .title').includes('Holiday')")
    assert app.library.playlist(playlist)["title"] == "Holiday"


def test_deleting_a_playlist_can_be_undone(app, songs):
    app.go("album", ALBUM)
    app.wait("T.all('#main .row').length === 6")
    playlist = open_mine(app, songs)
    app.press("More options for Road trip", "#main .head")
    app.press("Delete", "[role=menu]")
    app.wait("T.one('#main h1')?.innerText === 'Random Access Memories'")
    app.wait("!T.texts('#library .item .title').includes('Road trip')")
    app.press("Undo", "#toasts")
    app.wait("T.texts('#library .item .title').includes('Road trip')")
    assert app.library.playlist(playlist)["title"] == "Road trip"


def test_an_empty_playlist_helps_you_on(app):
    playlist = app.library.create_playlist("New one", [])
    app.go("playlist", playlist)
    app.wait("T.one('#main h1')?.innerText === 'New one'")
    app.wait("T.one('#main .empty')?.innerText.length > 10")


def test_saving_an_album_to_the_library(app):
    app.go("album", ALBUM)
    app.press("Save to your library", "#main .head")
    app.wait("T.texts('#library .item .title').includes('Random Access Memories')")
    app.press("Remove from your library", "#main .head")
    app.wait("!T.texts('#library .item .title').includes('Random Access Memories')")


def test_liked_songs(app, songs):
    for song in songs[:3]:
        app.library.like(song, True)
    app.go("liked")
    app.wait("T.one('#main h1')?.innerText === 'Liked Songs' && T.all('#main .row').length === 0 || T.all('#main .row').length === 3")


def test_unliking_in_the_list_updates_it(driver, songs):
    for song in songs[:3]:
        driver.library.like(song, True)
    app = driver.open()
    app.go("liked")
    app.wait("T.all('#main .row').length === 3")
    app.press("Remove from Liked Songs", "#main .row")
    app.wait("T.all('#main .row').length === 2")


@pytest.fixture
def unreachable(app):
    """An album while the catalogue can't be reached. Calling this puts an end to that."""
    from musify.ytmusic import CatalogueError
    working = app.api.catalogue._call

    def broken(*_):
        raise CatalogueError("Can't reach YouTube Music")
    app.api.catalogue._call = broken
    app.go("album", "MPREb_other")
    app.wait("T.one('#main')?.innerText.includes(\"Can't reach YouTube Music\")")

    def back():
        app.api.catalogue._call = working
    return back


def test_a_page_that_cannot_load_offers_another_try(app, unreachable):
    unreachable()
    app.press("Try again", "#main")
    app.wait("T.all('#main .row').length === 6")


def test_a_page_that_did_not_load_is_asked_for_again_when_somebody_comes_back(app, unreachable):
    app.go("liked")
    app.wait("T.one('#main h1')?.innerText === 'Liked Songs'")
    unreachable()
    app.window.page.tell({"type": "back"})
    app.wait("T.all('#main .row').length === 6")


def test_covers_come_after_all_when_the_connection_is_back(driver, record, monkeypatch):
    from musify import window
    monkeypatch.setattr(window, "SETTLES", 0.1)
    song = record("Red", 0xc81e14)
    find, away = driver.local.cover, [True]
    monkeypatch.setattr(driver.local, "cover", lambda *what: None if away else find(*what))
    app = driver.open()
    app.go("playlist", app.library.create_playlist("Road trip", [song]))
    app.wait("!!T.one('#main .row .cover svg')")
    away.clear()
    app.window._network_changed(True)
    app.wait("T.one('#main .row .cover img')?.naturalWidth === 64")


@pytest.mark.parametrize("place", ["album", "artist", "playlist"])
def test_going_back_returns_to_the_same_spot(app, place):
    app.go("artist", "UCRr1xG_2WIDs18a6cIiCxeA")
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk' && T.all('#main .card').length > 10")
    app.js("(T.one('#main .page').scrollTop = 600)")
    app.pump(0.1)
    app.go(place, {"album": ALBUM, "artist": "UCother", "playlist": "PLx"}[place])
    app.wait("T.one('#main .page').scrollTop === 0 && T.all('#main h1').length === 1 && T.all('#main .row').length > 0")
    app.window.page.tell({"type": "back"})
    app.wait("T.one('#main h1')?.innerText === 'Daft Punk' && T.one('#main .page').scrollTop === 600")


def test_songs_that_would_fit_a_playlist_can_be_added(driver, songs):
    playlist = driver.library.create_playlist("Road trip", songs[:2])
    app = driver.open()
    app.go("playlist", playlist)
    app.wait("T.all('#main .suggested .idea').length === 5")
    first = app.texts("#main .suggested .idea .title")[0]
    app.press(f"Add {first}", "#main .suggested")
    app.until(lambda: [t["title"] for t in app.library.playlist(playlist)["tracks"]][2:] == [first], what="the song in the playlist")
    app.wait(f"T.texts('#toasts .toast').some((text) => text.includes({json.dumps(f'Added “{first}” to Road trip')}))")
    app.wait(f"T.texts('#main .row .title').includes({json.dumps(first)})")
    app.wait(f"T.all('#main .suggested .idea').length === 5 && !T.texts('#main .suggested .idea .title').includes({json.dumps(first)})")
