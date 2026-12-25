"""Musify on a real GNOME desktop: media keys, closing while music plays, and every way back to the window."""

import time

import pytest

from tests.gnome.desktop import APP, ScreenSaver, until
from musify.library import Library
from musify.palette import CLEARER, THEMES


def test_media_keys(desktop, musify, song):
    musify.play(song("One"), song("Two"))
    desktop.media_key("next")
    until(lambda: musify.title() == "Two", "the next song")
    desktop.media_key("previous")
    until(lambda: musify.title() == "One", "the song before")
    desktop.media_key("play or pause")
    until(lambda: musify.ask("status") == "Paused", "a pause")
    desktop.media_key("play or pause")
    until(musify.playing, "the music to go on")
    desktop.media_key("stop")
    until(lambda: not musify.playing(), "silence")


def by_notification(desktop):
    desktop.click(*desktop.place("a.constructor.name === 'NotificationMessage'"))


def by_dash(desktop):
    desktop.media_key("super")
    until(lambda: desktop.js("Main.overview.visible"), "the overview")
    desktop.click(*desktop.place(f"a.app?.get_id?.() === '{APP}.desktop'", "Main.overview.dash"))


def by_search(desktop):
    desktop.media_key("super")
    until(lambda: desktop.js("Main.overview.visible"), "the overview")
    desktop.write("musify")
    desktop.place(f"a.app?.get_id?.() === '{APP}.desktop'", "Main.overview.searchController")
    desktop.key("Return")


def by_media_card(desktop):
    desktop.click(720, 15)
    desktop.click(*desktop.place("a.constructor.name === 'MediaMessage'"))


@pytest.mark.parametrize("way", [by_notification, by_dash, by_search, by_media_card])
def test_the_window_comes_back(desktop, musify, song, way):
    musify.play(song("One"))
    musify.close_window()
    until(musify.hidden, "the window to close")
    assert musify.playing()
    way(desktop)
    until(musify.in_front, "the window")
    assert musify.playing()


def test_the_queue_goes_on_while_the_window_is_put_away(desktop, musify, song):
    musify.play(song("One", 4), song("Two", 4), song("Three"))
    musify.close_window()
    until(musify.hidden, "the window to close")
    until(lambda: musify.title() == "Three" and musify.playing(), "the third song")
    assert musify.hidden()


def test_the_screen_stays_on_only_while_the_large_view_can_be_seen(desktop, musify, song):
    screen = ScreenSaver()
    try:
        musify.play(song("One"))
        desktop.click(500, 700)  # so that the page has the keyboard
        assert not screen.asked, "music alone lets it go dark"
        desktop.key("n")
        until(lambda: screen.asked, "the screen to stay on")
        musify.close_window()
        until(lambda: not screen.asked, "the screen to be let go")
        assert musify.hidden() and musify.playing()
        by_dash(desktop)
        until(lambda: screen.asked, "the screen to stay on again")
        desktop.key("n")
        until(lambda: not screen.asked, "the end of the large view")
    finally:
        screen.close()


def test_a_new_start_comes_to_the_front_and_the_music_goes_on(desktop, musify, song):
    """For what only a new start can change, such as the language. There is a window behind it. GNOME gives every new
    window the focus; others want a permission for that, which the first one gets from the desktop and hands on."""
    files = desktop.start("nautilus", "--new-window", desktop.home.as_uri())
    try:
        until(lambda: desktop.js("global.display.focus_window?.get_wm_class()") == "org.gnome.Nautilus", "the file manager")
        musify.play(song("One"))
        assert desktop.start(desktop.command, "--safe-graphics").wait(20) == 0
        until(lambda: musify.process.poll() == 0, "the end of the first one")
        until(lambda: desktop.window() and musify.in_front(), "the window of the second one")
        until(musify.playing, "the music")
        assert musify.surroundings().get("XDG_ACTIVATION_TOKEN"), "the permission"
    finally:
        files.terminate()


def test_a_song_opened_in_the_file_manager_brings_the_window_to_the_front(desktop, musify, song):
    musify.play(song("One"))
    musify.close_window()
    until(musify.hidden, "the window to close")
    (desktop.home / ".config" / "mimeapps.list").write_text(f"[Default Applications]\naudio/x-wav={APP}.desktop\naudio/vnd.wave={APP}.desktop\n")
    files = desktop.start("nautilus", "--new-window", "--select", song("Two").as_uri())
    try:
        until(lambda: desktop.js("global.display.focus_window?.get_wm_class()") == "org.gnome.Nautilus", "the file manager")
        until(lambda: desktop.key("Return") or musify.title() == "Two", "the other song")
        until(musify.in_front, "the window")
    finally:
        files.terminate()


def test_a_song_dragged_from_the_file_manager_is_played(desktop, musify, song):
    musify.play(song("One"))
    folder = desktop.home / "Alone"
    folder.mkdir()
    dragged = song("Two").rename(folder / "Two.wav")
    files = desktop.start("nautilus", "--new-window", folder.as_uri())
    try:
        until(lambda: desktop.focused() == "Alone", "the file manager")
        desktop.js("global.display.focus_window.move_resize_frame(true, 20, 60, 700, 480); 0")
        time.sleep(1.5)  # until it has drawn the only file there is
        desktop.drag((290, 180), (1000, 700))
        until(lambda: musify.title() == "Two" and musify.playing(), "the dropped song")
    finally:
        files.terminate()
        dragged.unlink()
        folder.rmdir()


def test_files_are_chosen_in_the_dialog_of_the_desktop(desktop, musify, song):
    musify.play(song("One"))
    two = song("Two")
    desktop.key("Control_L", "o")
    until(lambda: desktop.focused() == "Open music files", "the dialog")
    time.sleep(0.5)
    desktop.write(str(two))
    until(lambda: desktop.focused() != "Open music files" or desktop.key("Return"), "the choice")
    until(lambda: musify.title() == "Two" and musify.playing(), "the chosen song")


def test_who_pinned_it_to_the_dash_under_its_old_name_finds_it_there(desktop, musify):
    Library(desktop.home / ".local/share/trilby/library.db").close()
    desktop.setting("org.gnome.shell", "favorite-apps", "['app.trilby.Trilby.desktop']")
    musify.start()
    assert desktop.js("global.settings.get_strv('favorite-apps')") == [f"{APP}.desktop"]
    musify.quit()  # it is the pin that is seen, not that it runs
    desktop.media_key("super")
    until(lambda: desktop.js("Main.overview.visible"), "the overview")
    desktop.place(f"a.app?.get_id?.() === '{APP}.desktop'", "Main.overview.dash")


def test_the_looks_can_follow_the_desktop(desktop, musify):
    library = Library(desktop.home / ".local" / "share" / "musify" / "library.db")
    library.put("setting.theme", "system")
    library.close()
    musify.start()
    empty = (300, 885)  # in the bar, while nothing plays
    try:
        for scheme, theme in (("default", "light"), ("prefer-dark", "dark"), ("default", "light")):
            desktop.setting("org.gnome.desktop.interface", "color-scheme", scheme)
            until(lambda: desktop.colour(*empty) == THEMES[theme]["bg"], f"the {theme} looks")
    finally:
        desktop.setting("org.gnome.desktop.interface", "color-scheme", "default")


def test_who_asks_the_desktop_for_more_contrast_gets_it_here_too(desktop, musify):
    musify.start()
    edge, across = CLEARER["light"]["line"], (0, 500, 400)  # through the library, where nothing is written
    assert edge not in desktop.colours(*across)
    try:
        for wish in (True, False):
            desktop.setting("org.gnome.desktop.a11y.interface", "high-contrast", str(wish).lower())
            until(lambda: (edge in desktop.colours(*across)) == wish, f"edges: {wish}")
    finally:
        desktop.setting("org.gnome.desktop.a11y.interface", "high-contrast", "false")


def test_full_screen_and_back(desktop, musify, song):
    musify.play(song("One"))
    desktop.click(500, 700)  # so that the page has the keyboard
    desktop.key("F11")
    until(lambda: desktop.window()["full"], "the full screen")
    desktop.key("Escape")
    until(lambda: not desktop.window()["full"], "the window")
    assert musify.playing()
