"""The panel on the right with what comes next and the lyrics, the large view, and the bar."""

import json
import pathlib
import re
import shutil
import threading

import pytest
from gi.repository import Gtk

from musify.palette import THEMES
from tests.gui.test_lists import open_mine, row


@pytest.fixture
def playing(app, songs):
    open_mine(app, songs)
    app.wait(f"!!{row('Song 3')}")
    app.js(f"T.twice({row('Song 3')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 3' && !!T.named('Pause', '#bar')")
    return app


def test_a_long_name_of_what_plays_is_cut_short(app, songs):
    app.go("playlist", app.library.create_playlist("Songs for a very long road trip through the rain and the night", songs))
    app.wait("T.one('#main h1')?.innerText.startsWith('Songs for')")
    app.press("Play", "#main .head")
    app.wait("T.one('#now .now-from .link')?.innerText.startsWith('Songs for')")
    line, name = app.js("['.now-from', '.now-from .link'].map((s) => T.one('#now ' + s).getBoundingClientRect())")
    assert line["right"] - 40 < name["right"] <= line["right"] + 1


UPCOMING = "T.texts('#now .queue-row .title')"


def queued(name):
    return f"T.all('#now .queue-row').find((r) => T.one('.title', r).innerText === {json.dumps(name)})"


def test_the_panel_says_what_is_playing_and_from_where(playing):
    assert playing.js("T.one('#now > header').innerText.replace(/\\s+/g, ' ').trim()") == "Playing from Road trip"
    assert playing.texts("#now .now-song .title") == ["Song 3"]
    playing.press("Add to Liked Songs", "#now .now-song")
    playing.until(lambda: [t["title"] for t in playing.library.liked()] == ["Song 3"], what="the liked song")
    playing.press("More options for this song", "#now .now-song")
    names = playing.texts(".menu [role^=menuitem]")
    for name in ("Add to queue", "Add to playlist", "Start radio", "Go to artist", "Go to album", "Copy link"):
        assert name in names


def test_what_comes_next(playing):
    playing.wait(f"{UPCOMING}.length > 4")
    assert playing.js(UPCOMING)[:3] == ["Song 4", "Song 5", "Song 6"]
    assert "Next from Road trip" in playing.texts("#now .queue-heading h3")


def test_queued_songs_come_first_and_can_be_cleared(playing):
    playing.js(f"T.menu({row('Song 9')})")
    playing.press("Add to queue", "[role=menu]")
    playing.wait(f"{UPCOMING}[0] === 'Song 9'")
    assert "Next in the queue" in playing.js("T.one('#now').innerText")
    playing.press("Clear", "#now")
    playing.wait(f"{UPCOMING}[0] === 'Song 4'")


def test_removing_and_jumping(playing):
    playing.press("Remove Song 4 from the queue", "#now")
    playing.wait(f"{UPCOMING}[0] === 'Song 5'")
    playing.js(f"T.twice({queued('Song 7')})")
    playing.wait("T.one('#bar .title').innerText === 'Song 7'")


CHOSEN = "T.all('#now .queue-row.selected').map((r) => T.one('.title', r).innerText)"


def choose_queued(app, *names, **held):
    """Clicks the first one, and the others with a key held down."""
    for i, name in enumerate(names):
        app.js(f"(T.tap({queued(name)}, {json.dumps(held if i else {})}), 1)")


def test_several_songs_are_removed_from_the_queue_at_once(playing):
    playing.wait(f"{UPCOMING}.length > 6")
    choose_queued(playing, "Song 4", "Song 6", shiftKey=True)
    assert playing.js(CHOSEN) == ["Song 4", "Song 5", "Song 6"]
    playing.js("T.key('Delete')")
    playing.wait(f"{UPCOMING}[0] === 'Song 7'")
    playing.wait("T.one('#toasts').innerText.includes('Removed 3 songs')")
    playing.press("Undo", "#toasts")
    playing.wait(f"{UPCOMING}.slice(0, 4).join() === 'Song 4,Song 5,Song 6,Song 7'")


def test_the_menu_of_the_queue_is_for_all_chosen_songs(playing):
    playlist = playing.library.create_playlist("Evening", [])
    playing.window.page.tell({"type": "library"})
    playing.wait("T.texts('#library .item .title').includes('Evening')")
    choose_queued(playing, "Song 5", "Song 8", ctrlKey=True)
    playing.js(f"T.menu({queued('Song 8')})")
    playing.press("Add to playlist", "[role=menu]")
    playing.wait("!!T.named('Evening', '[role=menu]:last-of-type')")
    playing.press("Evening", "[role=menu]:last-of-type")
    playing.until(lambda: [track["title"] for track in playing.library.playlist(playlist)["tracks"]] == ["Song 5", "Song 8"], what="both in the playlist")
    playing.js(f"T.menu({queued('Song 8')})")
    playing.press("Remove from the queue", "[role=menu]")
    playing.wait(f"{UPCOMING}.slice(0, 5).join() === 'Song 4,Song 6,Song 7,Song 9,Song 10'")


def test_a_song_outside_of_the_chosen_ones_has_a_menu_of_its_own(playing):
    choose_queued(playing, "Song 5", "Song 6", ctrlKey=True)
    playing.js(f"T.menu({queued('Song 8')})")
    assert playing.js(CHOSEN) == ["Song 8"]


def test_what_comes_anyway_only_changes_its_place_when_it_is_queued(playing):
    choose_queued(playing, "Song 7", "Song 9", ctrlKey=True)
    playing.js(f"T.menu({queued('Song 7')})")
    playing.press("Play next", "[role=menu]")
    playing.wait(f"{UPCOMING}.join() === 'Song 7,Song 9,Song 4,Song 5,Song 6,Song 8,Song 10'")
    assert playing.texts("#now .queue-heading h3")[0] == "Next in the queue"


def test_chosen_songs_stay_chosen_when_the_music_goes_on(playing):
    choose_queued(playing, "Song 6", "Song 7", ctrlKey=True)
    playing.press("Next", "#bar")
    playing.wait(f"{UPCOMING}[0] === 'Song 5'")
    assert playing.js(CHOSEN) == ["Song 6", "Song 7"]
    assert playing.js(f"document.activeElement === {queued('Song 7')}")
    playing.js(f"T.twice({queued('Song 6')})")
    playing.wait(f"{UPCOMING}[0] === 'Song 7'")
    assert playing.js(CHOSEN) == []


def test_several_songs_move_together(playing):
    choose_queued(playing, "Song 6", "Song 8", ctrlKey=True)
    playing.js(f"T.drag({queued('Song 8')}, {queued('Song 4')}, 0.1)")
    playing.wait(f"{UPCOMING}.slice(0, 5).join() === 'Song 6,Song 8,Song 4,Song 5,Song 7'")
    assert playing.js(CHOSEN) == ["Song 6", "Song 8"]


def test_the_queue_with_the_keyboard(playing):
    """Tab reaches it as a whole. Headings are passed over, and after a song is removed, the next one has its place."""
    playing.js(f"T.menu({row('Song 9')})")
    playing.press("Add to queue", "[role=menu]")
    playing.wait(f"{UPCOMING}[0] === 'Song 9'")
    at = "T.one('.title', document.activeElement)?.innerText"
    playing.js("T.one('#now .rows [tabindex=\"0\"]').focus()")
    assert playing.js(at) == "Song 9"
    playing.js("T.key('ArrowDown')")
    assert playing.js(at) == "Song 4" and playing.js(CHOSEN) == ["Song 4"]
    playing.js("T.key('ArrowDown', { shiftKey: true })")
    assert playing.js(at) == "Song 5" and playing.js(CHOSEN) == ["Song 4", "Song 5"]
    playing.js("T.key('Escape')")
    assert playing.js(CHOSEN) == []
    playing.js("T.key('Home')")
    assert playing.js(at) == "Song 9"
    for then in ("Song 4", "Song 5", "Song 6"):
        playing.js("T.key('Delete')")
        playing.wait(f"{UPCOMING}[0] === '{then}'")
        assert playing.js(at) == then
    playing.js("T.key('a', { ctrlKey: true })")
    assert len(playing.js(CHOSEN)) == playing.js(f"{UPCOMING}.length") > 3


def test_reordering_what_comes_next(playing):
    playing.wait(f"{UPCOMING}.length > 4")
    playing.js(f"T.drag({queued('Song 6')}, {queued('Song 4')}, 0.1)")
    playing.wait(f"{UPCOMING}.slice(0, 3).join() === 'Song 6,Song 4,Song 5'")
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 6'")


def test_what_played_before(playing):
    button = "Show what played before"
    assert playing.js(f"T.named('{button}', '#now')") is None, "nothing did"
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 4'")
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 5'")
    playing.press(button, "#now")
    playing.wait(f"{UPCOMING}[0] === 'Song 3'")
    assert playing.js(UPCOMING)[:3] == ["Song 3", "Song 4", "Song 6"]
    assert playing.texts("#now .queue-heading h3")[0] == "Played before"
    playing.js(f"T.menu({queued('Song 3')})")
    assert playing.js("!T.named('Remove from the queue', '[role=menu]')")
    playing.js("T.key('Escape')")
    playing.js(f"T.twice({queued('Song 3')})")
    playing.wait("T.one('#bar .title').innerText === 'Song 3'")
    playing.wait(f"!T.named('{button}', '#now') && {UPCOMING}[0] === 'Song 4'")


def test_a_song_that_played_before_can_be_queued_again(playing):
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'Song 4'")
    playing.press("Show what played before", "#now")
    playing.wait(f"{UPCOMING}[0] === 'Song 3'")
    playing.js(f"T.drag({queued('Song 3')}, {queued('Song 7')})")
    playing.wait("T.texts('#now .queue-heading h3').includes('Next in the queue')")
    assert playing.js(UPCOMING)[:3] == ["Song 3", "Song 3", "Song 5"]


def test_dropping_a_song_from_a_list_queues_it(playing):
    playing.js(f"T.drag({row('Song 1')}, T.one('#now .up-next'), 0.4)")
    playing.wait(f"{UPCOMING}[0] === 'Song 1'")


def test_the_queue_becomes_a_playlist(playing):
    playing.wait(f"{UPCOMING}.length > 4")
    playing.press("Save as a playlist", "#now")
    playing.wait("!!T.one('dialog[open]')")
    playing.js("T.type(T.named('Name', 'dialog'), 'Tonight')")
    playing.press("Create", "dialog")
    playing.wait("T.texts('#library .item .title').includes('Tonight')")
    made = playing.library.playlist(next(p["id"] for p in playing.library.playlists() if p["title"] == "Tonight"))
    assert [t["title"] for t in made["tracks"]] == [f"Song {n}" for n in range(3, 11)]


def test_the_panel_stays_hidden_next_time(playing):
    playing.press("Hide this panel", "#now")
    playing.wait("!T.one('#now')")
    playing.until(lambda: playing.library.get("setting.panel") is False, what="the choice to be kept")
    playing.press("Now playing panel", "#bar")
    playing.wait("!!T.one('#now')")
    playing.until(lambda: playing.library.get("setting.panel") is True, what="the other choice to be kept")


def test_without_the_panel_the_options_of_the_song_are_in_the_bar(playing):
    assert playing.js("T.named('More options for this song', '#bar')") is None
    playing.press("Now playing panel", "#bar")
    playing.press("More options for this song", "#bar")
    playing.wait("!!T.named('Add to playlist', '.menu')")


@pytest.mark.parametrize("width", [360, 420, 560, 1000, 1300])
def test_the_names_of_the_tabs_stand_in_one_line(driver, songs, width):
    app = driver.open(size=(width, 700))
    app.window.page.tell({"type": "files", "tracks": songs[:4]})
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.window.page.tell({"type": "command", "name": "next"})
    app.wait("T.one('#bar .title').innerText === 'Song 2'")
    app.js("T.key('n', {}, document.body)")
    app.wait("!!T.one('#large')")
    for tab in ("Up next", "Lyrics", "Sound"):
        app.press(tab, "#large")
        app.pump(0.1)
        tops, header, inside = app.js("""(() => {
            const tabs = T.all('#large header [role=tab]').map((e) => e.getBoundingClientRect()), buttons = T.all('#large .large-right header button').map((e) => e.getBoundingClientRect());
            const box = T.one('#large .large-right header').getBoundingClientRect();
            return [new Set(tabs.map((b) => b.top)).size, box.height, [...tabs, ...buttons].every((b) => b.left >= box.left && b.right <= box.right + 0.5)];
        })()""")
        assert (tops, inside) == (1, True) and header < 62, (tab, header)


@pytest.mark.parametrize("where", ["#now", "#large .large-right"])
def test_what_belongs_to_a_tab_begins_where_the_tabs_do(playing, where):
    """The tabs, what comes next, the lyrics and the sound share one edge."""
    if where != "#now":
        playing.js("T.key('n', {}, document.body) || 1")
        playing.wait("!!T.one('#large header')")
    edges = {}
    for i, inside in enumerate([".queue-heading h3, .queue-row .cover", ".lyric", ".tune > :first-child, .plot"]):
        playing.js(f"T.all('{where} [role=tab]')[{i}].click() || 1")
        playing.wait(f"!!T.one({json.dumps(inside)}, '{where}')")
        for selector in ("[role=tab]", *inside.split(", ")):
            edges[selector] = playing.js(f"T.one({json.dumps(selector)}, '{where}').getBoundingClientRect().left - T.one('{where}').getBoundingClientRect().left")
    assert {name: round(edge) for name, edge in edges.items()} == dict.fromkeys(edges, 16)


def test_the_large_view(playing):
    playing.js("T.key('n', {}, document.body)")
    playing.wait("!!T.one('#large') && !T.one('#main .page')")
    assert playing.js("T.one('#large .title').innerText") == "Song 3"
    playing.wait("T.texts('#large .lyric').length === 3")
    playing.press("Up next", "#large")
    playing.wait("T.texts('#large .queue-row .title').includes('Song 4')")
    playing.js("T.key('Escape', {}, document.body)")
    playing.wait("!T.one('#large') && !!T.one('#main .page')")


@pytest.fixture
def coloured(driver, record):
    """A red record and a blue one, with the red one in the player."""
    app = driver.open()
    app.go("playlist", driver.library.create_playlist("Mine", [record("Red", 0xc81e14), record("Blue", 0x1e46c8)]))
    app.press("Play", "#main .head")
    app.press("Pause", "#bar")  # the record is short
    app.wait("!!T.named('Play', '#bar') && T.one('#bar .title').innerText === 'Red tune'")
    return app


def usual(theme):
    return tuple(bytes.fromhex(THEMES[theme]["bg"][1:]))


def ground(app):
    """The colour that the title bar and the page have in common once nothing changes any more, or None."""
    def page():
        return tuple(int(part) for part in re.findall(r"\d+", app.js("getComputedStyle(document.body).backgroundColor"))[:3])
    before = page()
    app.pump(0.1)
    bar = app.colour_at(app.window, 200, 8)
    if not bar or page() != before or any(abs(a - b) > 2 for a, b in zip(bytes.fromhex(bar[1:]), before)):
        return None
    return before


class TestTheVideoOfASong:
    PLAYED = "FakeYouTube.log.filter((line) => /^(load|cue)/.test(line)).at(-1)"

    @pytest.fixture
    def asked(self, playing):
        """Every song has a video that is as long as the song."""
        asked = []

        def counterpart(track):
            asked.append(track)
            return {**track, "id": "clip0000003", "title": "Song 3 (Official Video)", "kind": "video", "thumb": "https://i.ytimg.com/vi/clip0000003/hq.jpg"}
        playing.api.catalogue.counterpart = counterpart
        playing.wait("FakeYouTube.player.getCurrentTime() > 0")
        playing.js("FakeYouTube.player.seekTo(40)")
        playing.wait("T.one('#bar').innerText.includes('0:4')")
        return asked

    @pytest.mark.parametrize("where", ["#now", "#large"])
    def test_there_and_back(self, playing, asked, where):
        if where == "#large":
            playing.press("Large view", "#bar")
        playing.wait(f"!!T.named('Switch to the video', '{where}')")
        playing.press("Switch to the video", where)
        playing.wait(f"{self.PLAYED}.startsWith('load clip0000003@4') && !!T.named('Pause', '#bar')")
        assert playing.texts(f"{where} .now-song .title") == ["Song 3"], "it keeps its name"
        playing.press("Switch to the song", where)
        playing.wait(f"{self.PLAYED}.startsWith('load song0000003@4')")
        playing.wait(f"!!T.named('Switch to the video', '{where}')")
        assert [track["id"] for track in asked] == ["song0000003"], "one question is enough"

    def test_with_the_menu_and_a_key(self, playing, asked):
        playing.js(f"T.menu({row('Song 3')})")
        playing.press("Switch to the video", ".menu")
        playing.wait(f"{self.PLAYED}.startsWith('load clip0000003')")
        playing.js(f"T.menu({row('Song 4')})")
        assert not [name for name in playing.texts(".menu [role^=menuitem]") if name.startswith("Switch")], "only the song that plays can be switched"
        playing.js("T.key('Escape')")
        playing.js("T.key('v', {}, document.body)")
        playing.wait(f"{self.PLAYED}.startsWith('load song0000003')")

    def test_it_is_still_the_song_that_was_liked_and_listed(self, playing, asked):
        playing.press("Switch to the video", "#now")
        playing.wait(f"{self.PLAYED}.startsWith('load clip')")
        assert playing.js(f"{row('Song 3')}.classList.contains('playing')")
        playing.press("Add to Liked Songs", "#now .now-song")
        playing.until(lambda: playing.library.liked_ids() == ["song0000003"], what="the liked song")
        assert (playing.library.liked()[0]["kind"], playing.library.liked()[0]["duration"]) == ("song", 103)

    def test_there_is_none(self, playing):
        playing.api.catalogue.counterpart = lambda track: None
        playing.press("Switch to the video", "#now")
        playing.wait("T.texts('.toast').some((text) => text.includes(\"There's no video of “Song 3”\"))")
        playing.pump(0.3)
        assert playing.js(f"{self.PLAYED}.startsWith('load song0000003')")

    def test_another_song_came_in_between(self, playing):
        go = threading.Event()
        playing.api.catalogue.counterpart = lambda track: go.wait(5) and {**track, "id": "clip0000003", "kind": "video"}
        playing.press("Switch to the video", "#now")
        playing.press("Next", "#bar")
        playing.wait("T.one('#bar .title').innerText === 'Song 4'")
        go.set()
        playing.pump(0.4)
        assert playing.js(f"{self.PLAYED}.startsWith('load song0000004')")

    def test_a_video_that_must_not_play_here(self, playing, asked):
        playing.js("FakeYouTube.refuse.push('clip0000003')")
        playing.press("Switch to the video", "#now")
        playing.wait(f"{self.PLAYED}.startsWith('load song0000003@4') && T.texts('.toast').some((text) => text.includes(\"doesn't play here\"))")

    def test_a_file_has_none(self, app):
        shutil.copy(pathlib.Path(__file__).parents[1] / "fixtures" / "beep.flac", app.music / "Somebody - Beep.flac")
        app.window.open_files([str(app.music / "Somebody - Beep.flac")])
        app.wait("T.one('#bar .title')?.innerText === 'Beep' && !!T.one('#now .now-song')")
        assert app.js("!T.named('Switch to the video', '#now')")
        app.press("More options for this song", "#now")
        assert "Switch to the video" not in app.texts(".menu [role^=menuitem]")


@pytest.mark.parametrize("way", ["the name", "the menu", "the page that is there already"])
def test_the_large_view_makes_way_for_a_page(playing, way):
    if way == "the page that is there already":
        playing.go("artist", "UCartist0")
        playing.at("artist")
    playing.press("Large view", "#bar")
    playing.wait("!!T.one('#large')")
    if way == "the menu":
        playing.press("More options for this song", "#large")
        playing.press("Go to artist", ".menu")
    else:
        playing.press("Artist 0", "#large .now-song")
    playing.wait("!T.one('#large') && T.one('#main .page')?.dataset.place === 'artist'")


def test_the_large_view_stays_when_only_the_page_behind_it_is_made_anew(playing):
    playing.press("Large view", "#bar")
    playing.wait("!!T.one('#large')")
    playing.api.call("setSetting", ["region", "DE"])
    playing.pump(0.5)
    assert playing.js("!!T.one('#large')")


def test_the_large_view_has_the_colour_of_the_song(coloured):
    def wait_for(check, what):
        return coloured.until(lambda: (now := ground(coloured)) and check(*now) and now, what=what)
    wait_for(lambda *now: now == usual("light"), "the usual ground")
    coloured.press("Large view", "#bar")
    red, green, blue = wait_for(lambda r, g, b: r > g * 1.1 and r > b * 1.1, "a soft red like the cover")
    assert min(red, green, blue) > 160, "light, as the theme is"
    coloured.press("Next", "#bar")
    wait_for(lambda r, g, b: b > r * 1.1, "the blue of the next song")
    coloured.api.call("setSetting", ["theme", "dark"])
    wait_for(lambda r, g, b: b > r * 1.4 and r + g + b < 250, "a dark blue")
    coloured.press("Close the large view", "#large")
    wait_for(lambda *now: now == usual("dark"), "the usual ground of this theme")


def test_a_song_without_a_cover_has_no_colour_to_give(playing):
    playing.press("Large view", "#bar")
    playing.wait("!!T.one('#large')")
    playing.pump(0.8)
    assert playing.until(lambda: ground(playing), what="a still picture") == usual("light")


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("contrast, large, small", [("normal", 3, 4.5), ("more", 7, 7)])
def test_everything_in_the_large_view_can_be_read(coloured, desktop_settings, theme, contrast, large, small):
    if contrast == "more":
        desktop_settings("gtk-interface-contrast", Gtk.InterfaceContrast.MORE)
    coloured.api.call("setSetting", ["theme", theme])
    coloured.press("Large view", "#bar")
    for tab in ("Up next", "Lyrics"):
        coloured.press(tab, "#large")
        coloured.until(lambda: (now := ground(coloured)) and now != usual(theme), what="the colour of the song")
        weak = coloured.js("""T.all('#large *, #bar *').filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.data.trim()) || e.matches('.icon-button:not(:disabled)'))
            .map((e) => {
                const { fontSize, fontWeight, opacity } = getComputedStyle(e);
                const large = parseFloat(fontSize) >= 24 || (parseFloat(fontSize) >= 18.6 && fontWeight >= 700) || e.matches('.icon-button');
                return [e.innerText || e.ariaLabel, T.contrast(e), large ? %s : %s, opacity];
            }).filter(([, is, least, opacity]) => opacity > 0 && is < least)""" % (large, small))
        assert weak == [], tab


def test_the_panel_has_a_touch_of_the_song(coloured):
    def touch():
        found = re.findall(r"[\d.]+", coloured.js("getComputedStyle(T.one('#now')).getPropertyValue('--tint')"))
        return [float(part) for part in found[:3]] if len(found) == 3 else [0, 0, 0]
    coloured.until(lambda: touch()[0] > touch()[2] * 1.1, what="a soft red")
    coloured.press("Next", "#bar")
    coloured.until(lambda: touch()[2] > touch()[0] * 1.1, what="a soft blue")


def test_what_is_switched_on_has_a_dot(playing):
    """The colour alone would not tell everyone."""
    dot = "getComputedStyle(T.named('Shuffle', '#bar'), '::after').content"
    assert playing.js(dot) == "none"
    playing.press("Shuffle", "#bar")
    playing.wait(f"{dot} !== 'none'")


def test_the_large_view_is_there_to_be_watched(playing):
    changes = []
    playing.window.on_view = lambda: changes.append(playing.window.watched)
    assert not playing.window.watched
    playing.press("Large view", "#bar")
    playing.until(lambda: changes, what="news of the large view")
    assert playing.window.watched
    playing.press("Close the large view", "#large")
    playing.until(lambda: changes == [True, False], what="news of its end")
    assert not playing.window.watched


@pytest.fixture
def full(playing):
    """`full.asked` is what the window was asked for; without a real desktop `full_screen_changed` has to answer."""
    playing.asked = []
    playing.window.fullscreen, playing.window.unfullscreen = (lambda: playing.asked.append(True)), (lambda: playing.asked.append(False))
    playing.title_bar = playing.window.get_content().get_reveal_top_bars
    return playing


def test_full_screen_is_the_large_view_alone(full):
    full.window.activate_action("win.full-screen", None)
    assert full.asked == [True]
    full.window.full_screen_changed(True)
    full.wait("!!T.one('#large')")
    full.until(lambda: not full.title_bar(), what="the title bar to go")
    full.js("T.key('Escape', {}, document.body)")
    full.until(lambda: full.asked == [True, False], what="the wish to leave")
    full.window.full_screen_changed(False)
    full.wait("!T.one('#large') && !!T.one('#main .page')")
    full.until(full.title_bar, what="the title bar")


def test_the_large_view_stays_when_it_was_there_before_the_full_screen(full):
    full.press("Large view", "#bar")
    full.press("Full screen", "#large")
    full.until(lambda: full.asked == [True], what="the wish for all of the screen")
    full.window.full_screen_changed(True)
    full.press("Leave full screen", "#large")
    full.until(lambda: full.asked == [True, False], what="the wish to leave")
    full.window.full_screen_changed(False)
    full.wait("!!T.named('Full screen', '#large')")
    full.until(full.title_bar, what="the title bar")


def test_closing_the_large_view_on_the_full_screen_brings_the_title_bar(full):
    full.window.full_screen_changed(True)
    full.until(lambda: not full.title_bar(), what="the title bar to go")
    full.press("Close the large view", "#large")
    full.until(full.title_bar, what="the title bar")


def test_the_full_screen_outlasts_the_web_process(full):
    full.window.full_screen_changed(True)
    full.until(lambda: not full.title_bar(), what="the title bar to go")
    full.until_kept()
    full.view.terminate_web_process()
    full.until(lambda: full.alive() and full.js("document.documentElement.dataset.ready") == "yes", 15, "the page to return")
    full.wait("!!T.named('Leave full screen', '#large')")
    assert not full.title_bar()


def test_full_screen_without_a_song(app):
    app.window.full_screen_changed(True)
    app.pump(0.3)
    assert app.window.get_content().get_reveal_top_bars() and app.js("!T.one('#large')")


def test_the_buttons_for_the_panel_show_what_is_open(driver, songs):
    app = driver.open(size=(900, 760))  # too narrow for the panel
    app.go("playlist", driver.library.create_playlist("Road trip", songs))
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar')")
    pressed = "T.all('#bar .bar-side [aria-pressed=true]').map((b) => b.ariaLabel)"
    assert app.js(pressed) == []
    app.press("Up next", "#bar")
    app.wait("!!T.one('#large .up-next')")
    assert app.js(pressed) == ["Up next", "Large view"]
    app.press("Up next", "#bar")
    app.wait("!T.one('#large')")
    app.window.set_default_size(1400, 860)
    app.wait(f"!!T.one('#now') && ({pressed}).join() === 'Up next,Now playing panel'")
    app.press("Up next", "#bar")
    app.wait(f"!T.one('#now') && ({pressed}).length === 0")


def test_the_button_of_the_panel_leads_out_of_the_large_view(playing):
    pressed = "T.all('#bar .bar-side button').filter((b) => b.ariaPressed === 'true').map((b) => b.ariaLabel).join()"
    playing.press("Large view", "#bar")
    playing.wait(f"!!T.one('#large') && {pressed} === 'Lyrics,Large view'")
    playing.press("Now playing panel", "#bar")
    playing.wait(f"!T.one('#large') && !!T.one('#now') && {pressed} === 'Up next,Now playing panel'")


SLEEPY = "T.named('Sleep timer', '#bar').getAttribute('aria-pressed') === 'true'"


def test_the_sleep_timer(playing):
    playing.press("Sleep timer", "#bar")
    playing.press("When this song ends", ".menu")
    playing.wait(SLEEPY)
    playing.js("(FakeYouTube.speed = 3000)")
    playing.wait("!!T.named('Play', '#bar') && T.one('#bar .title').innerText === 'Song 4'")
    playing.wait(f"!({SLEEPY})")


def test_the_sleep_timer_can_be_turned_off(playing):
    playing.press("Sleep timer", "#bar")
    assert playing.js("T.named('Turn the timer off', '.menu')") is None
    playing.press("In 30 minutes", ".menu")
    playing.wait(SLEEPY)
    playing.press("Sleep timer", "#bar")
    playing.press("Turn the timer off", ".menu")
    playing.wait(f"!({SLEEPY})")


def choose(app, *names):
    """Goes through the menu behind the dots in the bar of a narrow window."""
    app.press("More options", "#bar")
    for depth, name in enumerate(names):
        app.press(name, ".menu.sub" if depth else ".menu")


def test_in_a_narrow_window_the_menu_has_the_buttons_that_do_not_fit(driver, songs):
    app = driver.open(size=(560, 760))
    app.go("playlist", driver.library.create_playlist("Road trip", songs))
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar')")
    gone = ["Up next", "Lyrics", "Shuffle", "Repeat: off", "Sleep timer", "Mute", "Now playing panel", "Add to Liked Songs"]
    assert app.js(f"{gone}.filter((name) => T.named(name, '#bar'))") == []
    app.press("More options", "#bar")
    names = app.texts(".menu [role^=menuitem]")
    for name in ("Add to Liked Songs", "Add to playlist", "Start radio", "Go to artist", "Go to album", "Copy link", "Sleep timer", "Large view", "Full screen"):
        assert name in names
    app.js("T.key('Escape', {}, T.one('.menu'))")

    def kept(name):
        return ((app.library.get("session") or {}).get("queue") or {}).get(name)
    choose(app, "Shuffle")
    app.until(lambda: kept("shuffle") is True, what="the shuffled queue")
    choose(app, "Repeat", "One song")
    app.until(lambda: kept("repeat") == "one", what="the repeated song")
    choose(app, "Up next")
    app.wait("!!T.one('#large .up-next')")
    choose(app, "Lyrics")
    app.wait("T.texts('#large .lyric').length === 3")


BOXES = "[...document.querySelectorAll('#bar .elapsed, #bar .seek .slider, #bar .total, #bar .toggle, #bar')].map((e) => e.getBoundingClientRect())"


def test_the_position_is_a_line_between_two_times_below_the_buttons(playing):
    bar, button, elapsed, line, total = playing.js(BOXES)
    assert elapsed["right"] <= line["left"] < line["right"] <= total["left"]
    assert button["bottom"] <= line["top"] and line["bottom"] <= bar["bottom"]
    assert abs((line["left"] + line["right"]) / 2 - (button["left"] + button["right"]) / 2) <= 1, "both in the middle"


def test_in_a_narrow_window_the_position_is_a_line_above_the_bar(driver, songs):
    app = driver.open(size=(560, 760))
    app.go("playlist", driver.library.create_playlist("Road trip", songs))
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar')")
    line, button, main = app.js("[T.one('#bar .slider'), T.named('Pause', '#bar'), T.one('#main')].map((e) => e.getBoundingClientRect())")
    assert line["left"] <= 16 and line["right"] >= app.js("innerWidth") - 16
    assert main["bottom"] - 4 <= line["top"] and line["bottom"] <= button["top"] + 4


def test_the_bar_is_there_from_the_start(app, songs):
    ready = "['Play', 'Previous', 'Next', 'Lyrics', 'Up next', 'Now playing panel', 'Large view'].filter((name) => !T.named(name, '#bar .bar-side')?.disabled && !T.named(name, '#bar .transport')?.disabled)"
    assert app.js(ready) == []
    assert app.js("!T.one('#bar .title') && !T.one('#bar .heart')")
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar') && T.one('#bar .title')?.innerText === 'Song 1'")
    app.wait(f"({ready}).length === 7")


@pytest.mark.parametrize("where", ["#now > header", "#now .queue-heading"])
def test_the_panel_leads_to_where_the_music_comes_from(playing, where):
    playing.go("home")
    playing.at("home")
    playing.press("Road trip", where)
    playing.wait("T.one('#main h1')?.innerText === 'Road trip'")


def test_songs_that_keep_being_stopped_are_explained(playing):
    fail = "FakeYouTube.player.options.events.onError({target: FakeYouTube.player, data: 5})"
    playing.js("(FakeYouTube.speed = 2.5)")
    for _ in range(4):  # both songs are given a second chance
        playing.wait("FakeYouTube.player.getPlayerState() === 1")
        playing.js("(window.from = FakeYouTube.player.getCurrentTime())")
        playing.wait("FakeYouTube.player.getCurrentTime() - window.from > 5")
        playing.js(f"({fail}, 1)")
        playing.pump(0.1)
    playing.wait("T.one('.notice.trouble')?.innerText.includes(\"doesn't trust the network\")")
    playing.press("Try again", ".notice")
    playing.wait("!!T.named('Pause', '#bar')")


def test_going_to_the_album_and_artist_of_the_song(playing):
    playing.press("Song 3", "#bar")
    playing.wait("T.one('#main h1')?.innerText === 'Random Access Memories'")
    playing.press("Artist 0", "#now .now-song")
    playing.wait("T.one('#main h1')?.innerText === 'Daft Punk'")


def test_starting_a_radio_keeps_the_song_playing(playing):
    loads = playing.js("FakeYouTube.log.length")
    playing.js("T.menu(T.one('#bar .bar-song'))")
    playing.press("Start radio", "[role=menu]")
    playing.wait(f"{UPCOMING}[0].startsWith('Get Lucky')")
    assert playing.js("FakeYouTube.log.length") == loads
    assert playing.texts("#bar .title") == ["Song 3"]


def test_questions_can_be_answered_in_the_large_view(playing):
    playing.press("Large view", "#bar")
    playing.wait("document.body.classList.contains('large')")
    playing.press("More options for this song", "#large")
    playing.press("Add to playlist", "[role=menu]")
    playing.press("New playlist", "[role=menu].sub")
    playing.wait("T.one('.ask h2')?.innerText === 'New playlist'")
    playing.js("T.type(T.named('Name', '.ask'), 'Made up here')")
    playing.press("Create", ".ask")
    playing.until(lambda: "Made up here" in [p["title"] for p in playing.library.playlists()], what="the new playlist")


def test_nothing_of_the_page_shines_through_the_large_view(playing):
    playing.js("""(() => {
        const page = T.one('#main .page');
        page.append(Object.assign(document.createElement('div'), { style: 'height: 3000px' }));
        page.scrollTop = 500; // the title and the play button are now in a bar at the top
    })()""")
    playing.wait("T.one('#main .top-bar-inside')?.innerText.includes('Road trip')")
    playing.press("Large view", "#bar")
    playing.js("document.getElementById('large').style.opacity = 0")
    playing.pump(0.6)
    left, top, right, bottom = playing.js("(({ left, top, right, bottom }) => [left, top, right, bottom].map(Math.round))(document.getElementById('main').getBoundingClientRect())")
    there = playing.until(lambda: playing.colours(playing.view, left, top, right - left, bottom - top) - {"#000000"}, what="a picture")  # black is the video
    assert len(there) == 1, f"{len(there)} colours where there should be nothing"
    playing.press("Close the large view", "#large")
    playing.wait("T.one('#main .page').scrollTop === 500")
