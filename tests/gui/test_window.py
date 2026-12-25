"""The window around the interface."""

import os
import pathlib
import subprocess
import threading
import time

import pytest
from gi.repository import Adw, Gdk, Gio, GObject, Gtk, WebKit

from musify.palette import ACCENTS, THEMES, from_desktop
from musify.webpage import NOT_WHILE_HIDDEN


def test_the_window_opens_with_the_interface_in_it(app):
    assert app.window.get_title() == "Musify"
    assert app.js("!!document.querySelector('#main')")


def test_the_page_stays_put_when_something_tries_to_leave(app):
    app.js("(location.href = 'https://example.com/', 1)")
    app.pump(0.4)
    assert app.js("location.hostname") == "app.musify.musify"
    assert app.js("document.documentElement.dataset.ready") == "yes"


def test_links_to_the_web_open_in_the_browser(app):
    opened = []
    app.window.open_link = opened.append
    app.js("(() => { const a = document.createElement('a'); a.href = 'https://example.com/x'; a.target = '_blank'; document.body.append(a); a.click(); })()")
    app.until(lambda: opened, what="the browser")
    assert opened == ["https://example.com/x"]


def test_the_ways_back_and_forward_are_always_there_and_work_when_they_lead_somewhere(app):
    def find(widget, name):
        if isinstance(widget, Gtk.Button) and widget.get_action_name() == name:
            return widget
        child, found = widget.get_first_child(), None
        while child and not found:
            found, child = find(child, name), child.get_next_sibling()
        return found
    back, forward = (find(app.window, f"win.{name}") for name in ("back", "forward"))

    def lead():
        assert [(way.get_mapped(), way.get_opacity()) for way in (back, forward)] == [(True, 1)] * 2
        return back.is_sensitive(), forward.is_sensitive()
    assert lead() == (False, False)
    app.go("charts")
    app.until(lambda: lead() == (True, False), what="the way back")
    back.emit("clicked")
    app.until(lambda: lead() == (False, True), what="the way forward")


def test_a_screen_reader_can_name_the_search_box(app):
    assert Gtk.test_accessible_has_property(app.window.search_box, Gtk.AccessibleProperty.LABEL)


@pytest.mark.parametrize("theme, ground", [("light", "panel"), ("dark", "raised")])
def test_the_search_box_stands_out_from_the_title_bar(app, theme, ground):
    app.api.call("setSetting", ["theme", theme])
    app.until(lambda: app.colour_at(app.window.search_box, 300, 5) == THEMES[theme][ground], what="a field as light as the panels")


def test_the_search_box_keeps_room_in_a_narrow_window(driver):
    app = driver.open(size=(360, 640))
    box = app.window.search_box
    app.until(lambda: box.get_placeholder_text() == "Search" and box.get_width() >= 80, what="a short text in a box of some size")
    app.window.set_default_size(1200, 800)
    app.until(lambda: box.get_placeholder_text() == "What do you want to play?", what="the long text")


def ground(app):
    """The colour of the title bar between its buttons."""
    return app.colour_at(app.window, 200, 8)


USUAL = THEMES["light"]["bg"]


def test_a_question_comes_first(app, songs):
    """Until it is answered, neither the page behind it nor the title bar does anything, and both show it."""
    trip = app.library.create_playlist("Road trip", songs)
    app.go("playlist", trip)
    app.wait("T.all('#main .row').length > 3")
    app.js("T.menu(T.one('#main .row'))")
    app.wait("!!T.one('.menu')")
    app.until(lambda: ground(app) == USUAL, what="the first picture")
    app.window.activate_action("win.new-playlist", None)
    app.wait("!!T.one('.ask input')")
    assert app.js("!T.one('.menu')"), "no menu may lie over the question"
    app.until(lambda: ground(app) != USUAL, what="the title bar in the shade")
    assert app.js("!document.elementFromPoint(60, 300).closest('#library')")
    assert app.js("!document.elementFromPoint(innerWidth - 60, 300).closest('.page')")
    app.window.activate_action("win.home", None)
    app.pump(0.3)
    app.at("playlist")
    app.js("T.key('Escape')")
    app.wait("!T.one('.ask')")
    app.until(lambda: ground(app) == USUAL, what="the usual title bar")
    app.window.activate_action("win.home", None)
    app.at("home")


def test_a_question_goes_away_with_its_page(app):
    app.until(lambda: ground(app) == USUAL, what="the first picture")
    app.window.activate_action("win.new-playlist", None)
    app.wait("!!T.one('.ask input')")
    app.until(lambda: ground(app) != USUAL, what="the title bar in the shade")
    app.window.page.tell({"type": "go", "place": {"name": "moods"}})  # as from a notification
    app.at("moods")
    app.wait("!T.one('.ask')")
    app.until(lambda: ground(app) == USUAL, what="the usual title bar")


def test_closing_closes_the_question_first(app):
    app.window.activate_action("win.new-playlist", None)
    app.wait("!!T.one('.ask input')")
    app.window.activate_action("win.close", None)
    app.wait("!T.one('.ask')")
    app.pump(0.2)
    assert app.window in app.app.get_windows()


def test_only_text_that_is_typed_can_be_selected(app):
    def selectable(selector):
        return app.js(f"getComputedStyle(T.one({selector!r})).webkitUserSelect")
    app.wait("!!T.one('#main .shelf h2')")
    assert [selectable(s) for s in ("#main h1", "#main .shelf h2", "#main .title")] == ["none"] * 3
    app.library.create_playlist("Road trip", [])
    app.window.page.tell({"type": "library"})
    app.wait("!!T.one('#library input')")
    app.window.page.tell({"type": "newPlaylist"})
    app.wait("!!T.one('.ask input')")
    assert [selectable(s) for s in ("#library input", ".ask input", ".ask textarea")] == ["text"] * 3


def test_strangers_cannot_use_the_message_port(app):
    answer = app.js("""webkit.messageHandlers.musify.postMessage(JSON.stringify({key: 'guess', do: 'quit', args: []}))
        .then(() => 'accepted', (e) => 'refused: ' + (e.message || e))""")
    assert answer.startswith("refused")


def test_colours_follow_the_setting(app):
    def shown():
        return app.js("getComputedStyle(document.body).backgroundColor")
    app.wait("document.documentElement.dataset.theme === 'light'")
    light = shown()
    app.api.call("setSetting", ["theme", "dark"])
    app.wait("document.documentElement.dataset.theme === 'dark'")
    assert shown() != light


@pytest.mark.parametrize("accent", ["sky", "system"])
def test_the_accent_is_the_same_on_the_page_and_in_dialogs(app, accent):
    button = Gtk.Button(label="Yes", css_classes=["suggested-action"])
    Adw.Dialog(child=button).present(app.window)
    app.api.call("setSetting", ["accent", accent])
    app.wait(f"document.documentElement.dataset.accent === '{accent}'")
    app.pump(0.4)  # colours change gently
    colours = ACCENTS["sky"]["light"] if accent == "sky" else from_desktop(Adw.StyleManager.get_default().get_accent_color().to_standalone_rgba(False), "light")
    assert app.js("['--accent', '--accent-high', '--on-accent'].map((n) => getComputedStyle(document.body).getPropertyValue(n).trim())") == list(colours)
    ink = button.get_color()
    assert "#" + "".join(f"{round(part * 255):02x}" for part in (ink.red, ink.green, ink.blue)) == colours[2]


def test_a_crash_of_the_web_view_brings_the_page_back(app):
    app.js("(document.documentElement.dataset.marked = 1)")
    app.view.terminate_web_process()
    app.until(lambda: app.alive() and app.js("document.documentElement.dataset.ready") == "yes", 15, "the page to return")
    assert app.js("document.documentElement.dataset.marked") is None


def test_quick_changes_are_saved_in_the_order_they_were_made(app, songs):
    """Pressing a heart twice must not leave the song liked because the first press took longer to save."""
    like = app.library.like

    def slow_to_like(track, liked, added=None):
        time.sleep(0.2 if liked else 0)
        like(track, liked, added)
    app.library.like = slow_to_like
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.press("Add to Liked Songs", "#main .row")
    app.press("Remove from Liked Songs", "#main .row")
    app.pump(0.6)
    assert app.library.liked() == []


def test_a_change_just_before_closing_is_not_lost(driver, songs):
    app = driver.open()
    like, started = app.library.like, []

    def slow(track, liked, added=None):
        started.append(track["id"])
        time.sleep(0.2)
        like(track, liked, added)
    app.library.like = slow
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.wait("T.all('#main .row').length > 3")
    app.js("(() => { for (const row of T.all('#main .row').slice(0, 3)) T.named('Add to Liked Songs', row).click(); })()")
    app.until(lambda: started, what="the first one to be on its way")
    app.window.destroy()
    assert len(app.library.liked()) == 3


def test_a_slow_account_does_not_hold_up_the_library(app):
    gate, done = threading.Event(), []
    for queue, work in (("account", lambda: gate.wait(5)), ("account", lambda: done.append("account")), ("library", lambda: done.append("library"))):
        app.window.page.run(work, queue)
    app.until(lambda: done, what="the library")
    app.pump(0.2)
    assert done == ["library"]
    gate.set()
    app.until(lambda: done == ["library", "account"], what="the account")


def test_songs_change_in_time_while_the_window_is_put_away(app):
    """The timers of a hidden page run once a second, unless these switches are off. WebKit may rename them one day."""
    features = WebKit.Settings.get_all_features()
    there = {feature.get_identifier(): feature for feature in (features.get(n) for n in range(features.get_length()))}
    for name in NOT_WHILE_HIDDEN:
        assert not app.view.get_settings().get_feature_enabled(there[name]), name


def test_mistakes_on_the_side_are_heard_of(app):
    app.window.page.run(lambda: 1 / 0)
    app.until(lambda: app.mistakes, what="the mistake")
    assert isinstance(app.mistakes.pop(), ZeroDivisionError)


def test_the_window_remembers_its_size(driver):
    driver.open(size=(1111, 777))
    driver.pump(0.2)
    driver.window.keep_size()
    assert driver.library.get("window")["width"] == 1111


def web_processes():
    """The web processes that this test run has started and not ended."""
    parents = {}
    for stat in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            name, rest = stat.read_text().split("(", 1)[1].rsplit(")", 1)
        except OSError:  # it ended while we looked
            continue
        parents[int(stat.parent.name)] = (name, int(rest.split()[1]))

    def ours(process):
        while process in parents:
            if process == os.getpid():
                return True
            process = parents[process][1]
        return False
    return {process for process, (name, _) in parents.items() if name.startswith("WebKitWebProces") and ours(process)}


def test_closing_the_window_ends_its_web_processes(driver):
    others = web_processes()
    app = driver.open()
    started = web_processes() - others
    assert started
    app.window.destroy()
    app.until(lambda: not started & web_processes(), what="the web processes to end")


# ---- the real mouse and keyboard

def hand(*command):
    return subprocess.run(["xdotool", *map(str, command)], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def typing(app):
    """The app with the keyboard, which there is no window manager here to give."""
    hand("windowfocus", "--sync", hand("search", "--onlyvisible", "--name", "^Musify$").split()[-1])
    app.until(app.window.is_active, what="the keyboard")
    return app


def has_keyboard(app, widget):
    focus = app.window.get_focus()  # None for a moment while a dialog comes or goes
    return focus is widget or bool(focus and focus.is_ancestor(widget))


def test_the_back_and_forward_buttons_of_the_mouse(app):
    app.at("home")
    app.go("charts")
    app.at("charts")
    hand("mousemove", 700, 500, "click", 8)
    app.at("home")
    hand("click", 9)
    app.at("charts")


def test_shortcuts_work_while_the_page_has_the_keyboard(typing):
    app = typing
    assert has_keyboard(app, app.view)
    hand("key", "ctrl+f")
    app.until(lambda: has_keyboard(app, app.window.search_box), what="the search box")
    hand("key", "Escape")
    app.until(lambda: has_keyboard(app, app.view), what="the page")
    app.go("charts")
    app.at("charts")
    hand("key", "alt+Left")
    app.at("home")
    hand("key", "ctrl+plus")
    app.until(lambda: app.view.get_zoom_level() == 1.1, what="larger text")
    hand("key", "ctrl+0")
    app.until(lambda: app.view.get_zoom_level() == 1, what="the usual size")
    hand("key", "ctrl+n")
    app.wait("!!T.one('.ask input')")
    hand("key", "Escape")
    app.wait("!T.one('.ask')")
    hand("key", "ctrl+comma")
    app.until(lambda: app.dialog() and has_keyboard(app, app.dialog()), what="the preferences")
    hand("key", "Escape")
    app.until(lambda: not app.dialog() and has_keyboard(app, app.view), what="the page again")


def test_more_contrast_reaches_the_page(app, songs, desktop_settings):
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.wait("T.all('#main .row').length > 5")
    edges = "['#library', '#main'].map((panel) => getComputedStyle(T.one(panel)).borderTopWidth).join()"
    faint = "T.all('#main .c-length .length, #library .under').filter((text) => T.contrast(text) < 7).length"
    assert app.js(edges) == "0px,0px" and app.js(faint) > 0
    desktop_settings("gtk-interface-contrast", Gtk.InterfaceContrast.MORE)
    app.wait(f"{edges} === '1px,1px' && {faint} === 0")

    desktop_settings("gtk-interface-contrast", Gtk.InterfaceContrast.NO_PREFERENCE)
    app.wait(f"{edges} === '0px,0px'")


@pytest.mark.parametrize("name, id, there", [
    ("home", None, ".quick"), ("search", "daft punk", ".top-result"), ("artist", "UCRr1xG_2WIDs18a6cIiCxeA", ".about"), ("song", "night000001", ".facts"),
    ("history", "top", ".habits"), ("moods", None, ".mood"), ("library", None, ".card"),
])
def test_with_more_contrast_everything_has_an_edge(app, songs, desktop_settings, name, id, there):
    """Otherwise some things stand out from the page only by their ground, which is hardly lighter or darker."""
    for song in songs:
        app.library.record_play(song, None)
        app.library.like(song, True)
    desktop_settings("gtk-interface-contrast", Gtk.InterfaceContrast.MORE)
    app.go(name, id)
    app.wait(f"!!T.one('#main {there}') && document.documentElement.hasAttribute('data-contrast')")
    assert app.js("""((probe) => {
        probe.style.background = 'var(--raised)';
        const raised = getComputedStyle(probe).backgroundColor;
        probe.remove();
        return T.all('#library *, #main *').filter((e) => {
            const { backgroundColor, borderTopStyle, outlineStyle } = getComputedStyle(e);
            return backgroundColor === raised && borderTopStyle === 'none' && outlineStyle === 'none' && e.offsetHeight > 24;
        }).map((e) => `${e.tagName}.${e.className}`);
    })(document.body.appendChild(document.createElement('i')))""") == []


@pytest.mark.parametrize("share", [1.25, 1.5])
def test_everything_can_be_reached_with_large_text_in_the_smallest_window(driver, songs, desktop_settings, share):
    """GNOME's large text is 1.25 times as large as usual, and the page has as much less room then."""
    outside = """T.all('%s').map((button) => [button.ariaLabel ?? button.innerText, button.getBoundingClientRect(), button.closest('%s').getBoundingClientRect()])
        .filter(([, is, room]) => is.left < room.left - 1 || is.right > room.right + 1).map(([name]) => name)"""
    desktop_settings("gtk-xft-dpi", int(share * 96 * 1024))
    road = driver.library.create_playlist("Road trip", songs)
    app = driver.open(size=(370, 640))
    app.until(lambda: app.js("innerWidth") == round(360 / share), what="less room")
    app.go("playlist", road)
    app.wait("T.all('#main .row').length > 3")
    assert app.js(outside % ("#main .actions button", "#main")) == []
    app.press("Filter", "#main .head")
    app.wait("T.one('#main .filter')?.getBoundingClientRect().width > 100")
    assert app.js(outside % ("#main .actions :is(button, input)", "#main")) == []
    app.js("T.twice(T.all('#main .row')[2]) || 1")
    app.wait("T.one('#bar .title')?.innerText === 'Song 3'")
    room = app.js("T.one('#bar .bar-song').getBoundingClientRect().width")
    assert room >= (90 if share < 1.5 else 45), "some of the title can be read"
    assert app.js(outside % ("#bar button", "#bar")) == []
    app.js("T.key('n', {}, document.body) || 1")
    app.wait("!!T.one('#large header')")
    assert app.js("T.crowded('#large header')") == []


def test_no_animations_are_no_animations_in_the_page_either(app, desktop_settings):
    """GTK has two settings for that, and the web view only goes by the newer one."""
    app.wait("T.one('#main .quick')")
    pace = "getComputedStyle(T.one('#main .quick')).transitionDuration"
    assert app.js(pace) == "0.15s"
    desktop_settings("gtk-enable-animations", False)
    app.wait(f"{pace} === '0s'")
    desktop_settings("gtk-enable-animations", True)
    app.wait(f"{pace} === '0.15s'")


def test_what_is_still_loading_turns_even_without_animations(app, desktop_settings):
    """As GNOME's own ring does: one that stands still would look as if nothing happened any more."""
    desktop_settings("gtk-enable-animations", False)
    app.wait("'calm' in document.documentElement.dataset")
    app.js("document.body.append(Object.assign(document.createElement('i'), { className: 'spinner' })) || 1")
    look = "getComputedStyle(document.querySelector('body > .spinner'))"
    assert app.js(f"[{look}.animationDuration, {look}.animationIterationCount]") == ["2s", "infinite"]


def test_tab_leads_into_a_list_and_out_of_it_again(typing, songs):
    """In both directions, and always to the row where one was."""
    app = typing
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.wait("T.all('#main .row').length > 5")
    app.js("(T.twice(T.all('#main .row')[1]), 1)")
    app.wait("T.all('#now .queue-row').length > 5")

    def leads(key, there):
        """The headings in the queue have links and buttons of their own, so it can take two or three times."""
        for _ in range(4):
            app.js("(window.was = document.activeElement, 1)")
            hand("key", key)
            app.wait("document.activeElement !== window.was")
            if app.js(there):
                return
        raise AssertionError(f"{key} leads to {app.js('document.activeElement.outerHTML')[:200]}")

    for rows, row in (("#main .rows", ".row"), ("#now .rows", ".queue-row")):
        outside, inside = f"!document.activeElement.closest('{rows}')", f"document.activeElement.matches('{rows} > {row}')"
        app.js(f"(T.one('{rows} [tabindex=\"0\"]').focus(), T.key('ArrowDown'), T.key('ArrowDown'), 1)")
        assert app.js(inside)
        name = app.js("document.activeElement.innerText")
        for way, back in (("shift+Tab", "Tab"), ("Tab", "shift+Tab")):
            leads(way, outside)
            leads(back, inside)
            assert app.js("document.activeElement.innerText") == name


def test_tab_brings_a_row_into_view(typing, songs):
    """Nothing of it stays below the bar at the top of the page."""
    app = typing
    app.go("playlist", app.library.create_playlist("Long", [{**songs[0], "id": f"many{n:07d}", "title": f"Number {n}"} for n in range(300)]))
    app.wait("T.all('#main .row').length > 5")
    app.js("(T.tap(T.all('#main .row')[4]), T.all('#main .columns button').at(-1).focus(), T.one('#main .page').scrollTop = 6000)")
    app.wait("T.texts('#main .row .title').includes('Number 104')")
    hand("key", "Tab")
    app.wait("document.activeElement.innerText.includes('Number 4')")
    top = app.wait("document.activeElement.getBoundingClientRect().top - T.one('#main .page').getBoundingClientRect().top")
    assert top >= 99


def test_tab_stays_in_a_question(typing):
    hand("key", "ctrl+n")
    typing.wait("document.activeElement === T.one('.ask input')")
    stops = typing.js("T.all('.ask :is(input, textarea, button)').length")
    names = []
    for key in ["shift+Tab"] * stops + ["Tab"] * stops:
        at = typing.js("(window.was = document.activeElement, 1)")
        hand("key", key)
        typing.wait("document.activeElement !== window.was")
        names.append(typing.js("!!document.activeElement.closest('.ask') && (document.activeElement.ariaLabel || document.activeElement.innerText)"))
        assert at and names[-1], names
    assert len(set(names)) == stops and names[stops - 1] == names[-1] == typing.js("T.one('.ask input').ariaLabel")


@pytest.mark.parametrize("key", ["Tab", "shift+Tab"])
def test_tab_closes_a_menu(typing, songs, key):
    app = typing
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.wait("T.all('#main .row').length > 5")
    app.js("T.menu(T.all('#main .row')[1])")
    app.wait("!!T.one('[role=menu]')")
    hand("key", key)
    app.wait("!T.one('[role=menu]')")


def test_what_is_typed_goes_to_the_search_box_and_not_to_the_player(typing, songs):
    app = typing
    app.go("playlist", app.library.create_playlist("Road trip", songs))
    app.press("Play", "#main")
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    hand("key", "slash")
    app.until(lambda: has_keyboard(app, app.window.search_box), what="the search box")
    hand("type", "miles s m")
    app.until(lambda: app.window.search_box.get_text() == "miles s m", what="the words")
    assert app.js("FakeYouTube.player.getPlayerState()") == 1 and app.js("FakeYouTube.player.volume") > 0
    hand("key", "Escape")
    app.until(lambda: has_keyboard(app, app.view), what="the page")
    hand("key", "space")
    app.wait("FakeYouTube.player.getPlayerState() === 2")


# ---- what other programs hand over

def test_files_dropped_on_the_window_are_played(app, tmp_path):
    song = tmp_path / "Dropped.wav"
    subprocess.run(["gst-launch-1.0", "-q", "audiotestsrc", "num-buffers=200", "!", "wavenc", "!", "filesink", f"location={song}"], check=True)
    whole = app.window.get_content()
    target = next(c for c in whole.observe_controllers() if isinstance(c, Gtk.DropTarget))
    files = GObject.Value(Gdk.FileList, Gdk.FileList.new_from_array([Gio.File.new_for_path(str(song))]))
    assert target.emit("drop", files, 700, 500)
    app.wait("T.one('#bar .title')?.innerText === 'Dropped'")


def test_a_link_given_to_the_program_opens_its_page(app):
    app.app.open([Gio.File.new_for_uri("https://music.youtube.com/playlist?list=PLabc")], "")
    app.wait("T.one('#main h1')?.innerText.startsWith('Daft punk /Moby')")


# ---- letting go

@pytest.fixture
def ends():
    """The threads on which something came to its end."""
    return []


@pytest.fixture
def tidy(driver, monkeypatch):
    """The app, which clears up all the time."""
    monkeypatch.setattr("musify.tidy.EVERY", 1)
    return driver.open()


@pytest.mark.parametrize("name", ["preferences", "account", "about", "shortcuts"])
def test_a_closed_dialog_is_let_go(tidy, ends, name):
    """It takes some megabytes."""
    tidy.window.activate_action(f"win.{'preferences' if name == 'account' else name}", None)
    tidy.until(tidy.dialog)
    if name == "account":
        tidy.row("ListenBrainz").activate()
        tidy.until(lambda: tidy.row("User token"))
    tidy.dialog().weak_ref(lambda: ends.append(threading.current_thread()))
    tidy.dialog().force_close()
    tidy.until(lambda: ends, 4, "the dialog to be gone")
    assert ends == [threading.main_thread()]


def test_python_clears_up_on_the_window_s_own_thread(tidy, ends):
    """It does so wherever there is much to do, and that is nearly always another one. But WebKit ends the whole program when
    a web view is taken apart there, and GTK isn't made for it either."""
    label = Gtk.Label()
    label.itself = [label]
    label.weak_ref(lambda: ends.append(threading.current_thread()))
    del label
    done = []
    tidy.window.page.run(lambda: done.append(len([[{}] for _ in range(1_500_000)])))
    tidy.until(lambda: done, 20)
    tidy.until(lambda: ends, 4, "the label to be gone")
    assert ends == [threading.main_thread()]


def test_what_slow_work_knew_is_let_go_on_the_window_s_own_thread(app, ends):
    class Known:
        def __del__(self):
            ends.append(threading.current_thread())

    def work(_known=Known()):
        pass
    app.window.page.run(work)
    del work
    app.until(lambda: ends)
    assert ends == [threading.main_thread()]
