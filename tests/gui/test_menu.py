"""The main menu, GNOME's own dialogs that open from it, and keyboard shortcuts."""

import json
import pathlib
import shutil
import time

import pytest
from gi.repository import Adw, Gio, GLib, Gtk

from musify import __version__
from musify.shortcuts import accelerators, sections


def entries(menu):
    for i in range(menu.get_n_items()):
        section = menu.get_item_link(i, Gio.MENU_LINK_SECTION)
        if section:
            yield from entries(section)
        else:
            yield tuple(menu.get_item_attribute_value(i, name).get_string() for name in ("label", "action"))


def run(app, name):
    app.window.activate_action(f"win.{name}", None)


def test_every_menu_entry_does_something(app):
    found = list(entries(app.window.menu))
    assert len(found) >= 8
    for label, action in found:
        group, _, name = action.partition(".")
        assert (app.window if group == "win" else app.app).lookup_action(name), label


def test_a_new_playlist_from_the_menu(app):
    run(app, "new-playlist")
    app.wait("T.one('.ask h2')?.innerText === 'New playlist'")


def test_your_listening_from_the_menu(app):
    chosen = "T.one('#main h1')?.innerText === 'Your listening' && T.one('#main .tabs [aria-selected=true]')?.innerText"
    run(app, "history")
    app.wait(f"({chosen}) === 'History'")
    run(app, "most-played")
    app.wait(f"({chosen}) === 'Most played'")


def test_files_and_playlists_from_the_menu(app):
    asked = []
    app.window.choose_songs = lambda: asked.append("songs")
    app.window.choose_playlist_file = lambda: asked.append("playlist")
    run(app, "open-files")
    run(app, "import")
    assert asked == ["songs", "playlist"]


# ---- the desktop's file dialog

class Chooser:
    """Answers in place of the file dialog, and remembers what it was asked for."""
    ways = ("open", "open_multiple", "save", "select_folder", "select_multiple_folders")

    def __init__(self, monkeypatch):
        self.asked = []
        self.answer = []  # paths; none when it is closed without choosing
        for way in self.ways:
            monkeypatch.setattr(Gtk.FileDialog, way, lambda dialog, _parent, _cancellable, done: self._ask(dialog, done))
            monkeypatch.setattr(Gtk.FileDialog, f"{way}_finish", lambda _dialog, _result, way=way: self._chosen("multiple" in way))

    def _ask(self, dialog, done):
        self.asked.append(dialog)
        done(dialog, None)

    def _chosen(self, several):
        if not self.answer:
            raise GLib.Error("Dismissed")
        files = [Gio.File.new_for_uri(a) if "://" in a else Gio.File.new_for_path(a) for a in map(str, self.answer)]
        return files if several else files[0]


@pytest.fixture
def chooser(app, monkeypatch, tmp_path):
    folders = {getattr(GLib.UserDirectory, f"DIRECTORY_{name}"): tmp_path / name for name in ("DOWNLOAD", "DOCUMENTS")}
    for folder in folders.values():
        folder.mkdir()
    monkeypatch.setattr(GLib, "get_user_special_dir", lambda kind: str(folders[kind]))
    return Chooser(monkeypatch)


@pytest.mark.parametrize("ask, title, folder", [
    ("choose_songs", "Open music files", "Music"), ("choose_playlist_file", "Choose a playlist file", "DOWNLOAD"),
    ("choose_backup_place", "Save a backup", "DOCUMENTS"), ("choose_backup", "Choose a backup", "DOCUMENTS"),
])
def test_files_are_looked_for_where_they_usually_are(app, chooser, tmp_path, ask, title, folder):
    getattr(app.window, ask)()
    dialog, = chooser.asked
    assert (dialog.get_title(), dialog.get_initial_folder().get_path()) == (title, str(tmp_path / folder))
    shutil.rmtree(tmp_path / folder)
    getattr(app.window, ask)()
    assert chooser.asked[1].get_initial_folder() is None, "that folder is gone"


def test_chosen_songs_are_played(app, chooser, tmp_path):
    shutil.copy(pathlib.Path(__file__).parents[1] / "fixtures" / "beep.flac", tmp_path / "Chosen.flac")
    app.window.choose_songs()
    chooser.answer = [tmp_path / "Chosen.flac"]
    app.window.choose_songs()
    app.wait("!!T.one('#bar .title')")


def test_folders_with_music_are_added(app, chooser, tmp_path):
    chooser.answer = [tmp_path / "DOCUMENTS"]
    app.window.choose_folders()
    assert app.api.call("folders", []) == [str(app.music), str(tmp_path / "DOCUMENTS")]


@pytest.mark.parametrize("ask", ["choose_songs", "choose_playlist_file", "choose_backup_place", "choose_backup", "choose_folders"])
def test_what_is_on_no_disk_of_this_computer_is_explained(app, chooser, ask):
    chooser.answer = ["https://example.com/music/song.mp3"]
    getattr(app.window, ask)()
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('on this computer'))")


# ---- preferences

@pytest.fixture
def preferences(app):
    run(app, "preferences")
    app.until(app.dialog, what="the dialog")
    return app


def test_switches_show_and_change_the_settings(preferences):
    row = preferences.row("Keep playing similar songs")
    assert row.get_active()
    row.set_active(False)
    assert preferences.api.settings()["autoplay"] is False
    preferences.dialog().force_close()
    preferences.until(lambda: not preferences.dialog(), what="the dialog to go")
    run(preferences, "preferences")
    assert not preferences.row("Keep playing similar songs").get_active()


def test_another_language_comes_with_a_new_start(preferences, monkeypatch):
    begun = []
    monkeypatch.setattr(preferences.app, "restart", lambda: begun.append(True))
    row, hint = preferences.row("Language"), preferences.row("Musify has to start again for that")
    names = [row.get_model().get_string(i) for i in range(row.get_model().get_n_items())]
    assert names[0] == "Same as the desktop" == row.get_selected_item().get_string() and {"English", "Deutsch", "日本語", "עברית"} < set(names)
    assert not hint.get_visible()
    row.set_selected(names.index("Deutsch"))
    assert preferences.api.settings()["language"] == "de" and hint.get_visible()
    row.set_selected(names.index("English"))
    assert preferences.api.settings()["language"] == "en" and not hint.get_visible(), "it is spoken already"
    row.set_selected(names.index("日本語"))
    preferences.find(lambda widget: isinstance(widget, Gtk.Button), hint).emit("clicked")
    assert begun and preferences.api.settings()["language"] == "ja"
    row.set_selected(0)
    assert preferences.api.settings()["language"] == "" and not hint.get_visible()


def test_a_message_service_of_ones_own(preferences):
    row = preferences.row("Another service than ntfy.sh (optional)")
    row.set_text("not a name")
    row.emit("apply")
    assert row.has_css_class("error")
    assert preferences.api.settings()["partyServer"] == ""
    row.set_text(" https://Ntfy.Example.org/ ")
    row.emit("apply")
    assert not row.has_css_class("error")
    assert row.get_text() == preferences.api.settings()["partyServer"] == "ntfy.example.org"
    row.set_text("ntfy.sh")
    row.emit("apply")
    assert preferences.api.settings()["partyServer"] == "", "that is the usual one"


def test_an_open_dialog_comes_first(preferences):
    dialog = preferences.dialog()
    run(preferences, "preferences")
    run(preferences, "history")
    assert preferences.dialog() is dialog
    run(preferences, "close")
    preferences.until(lambda: not preferences.dialog(), what="the dialog to go")
    assert preferences.window.is_visible()
    preferences.at("home")  # what was asked for behind the dialog didn't happen


def test_the_latest_word_is_the_one_to_see(preferences):
    def seen():
        return {text for text in labels(preferences.dialog()) if text.startswith("Word")}
    preferences.window.say("Word 1")
    preferences.until(lambda: seen() == {"Word 1"}, what="the first")
    begun = time.monotonic()
    preferences.window.say("Word 2")
    preferences.until(lambda: seen() == {"Word 2"}, what="only the second")
    assert time.monotonic() - begun < 2, "the first one stays for five seconds"


def test_the_page_follows_the_preferences(preferences):
    preferences.go("moods")
    preferences.row("Appearance").set_selected(1)
    preferences.wait("document.documentElement.dataset.theme === 'dark'")
    preferences.find(lambda w: w.get_tooltip_text() == "Sky").set_active(True)
    preferences.wait("document.documentElement.dataset.accent === 'sky'")
    assert preferences.api.settings()["accent"] == "sky"


def test_choosing_a_country(preferences):
    row = preferences.row("Country")
    names = [row.get_model().get_string(i) for i in range(row.get_model().get_n_items())]
    assert names[0] == "Where you are"
    row.set_selected(names.index("Bangladesh"))
    assert preferences.api.settings()["region"] == "BD"
    row.set_selected(0)
    assert preferences.api.settings()["region"] == ""


def test_music_folders_can_be_added_and_taken_away(preferences, tmp_path):
    app = preferences
    other = tmp_path / "Other"
    other.mkdir()
    app.window.add_folders([str(other)])
    app.until(lambda: app.row(str(other)), what="the folder in the list")
    assert app.api.call("folders", []) == [str(app.music), str(other)]
    app.window.add_folders([str(other / "Inside")])
    assert app.api.call("folders", []) == [str(app.music), str(other)], "it is in there already"
    app.find(lambda w: isinstance(w, Gtk.Button) and w.get_tooltip_text() == f"Stop looking in {app.music}").emit("clicked")
    app.until(lambda: app.api.call("folders", []) == [str(other)], what="the folder to go")
    app.until(lambda: not app.row(str(app.music)), what="its row to go")


def test_genres_are_only_looked_up_if_you_want(preferences):
    row = preferences.row("Genres in your replay")
    assert row.get_active() and "MusicBrainz" in row.get_subtitle()
    row.set_active(False)
    assert preferences.api.settings()["genres"] is False


def test_languages_for_the_lyrics_can_be_removed(app):
    run(app, "preferences")
    assert not app.row("Languages for translating lyrics")
    run(app, "close")
    app.until(lambda: not app.dialog(), what="the dialog to go")
    app.translator.ready = True
    run(app, "preferences")
    app.until(lambda: app.row("Languages for translating lyrics"), what="the row")
    assert app.row("Languages for translating lyrics").get_subtitle() == "They take 49 MB on this computer"
    app.find(lambda w: isinstance(w, Gtk.Button) and w.get_label() == "Remove").emit("clicked")
    app.until(lambda: not app.translator.ready, what="them to go")
    app.until(lambda: not app.row("Languages for translating lyrics"), what="the row to go")


def test_a_backup_and_back(driver, songs, tmp_path):
    driver.library.create_playlist("Road trip", songs)
    app = driver.open()
    path = tmp_path / "backup.json"
    app.window.save_backup(str(path))
    app.until(path.exists, what="the backup")
    app.until(lambda: json.loads(path.read_text())["playlists"], what="all of it")
    app.library.delete_playlist(app.library.playlists()[0]["id"])
    app.window.restore_backup(str(path))
    app.wait("T.texts('#library .title').includes('Road trip')")
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('1 playlist'))")


def test_backups_that_make_themselves(app, chooser, tmp_path):
    run(app, "preferences")
    row = app.row("Back up automatically")
    assert not row.get_active() and row.get_subtitle() == "Once a day, into a folder you choose"
    row.set_active(True)
    app.until(lambda: not row.get_active(), what="the switch to go back, as no folder was chosen")
    chooser.answer = [folder] = [tmp_path / "A & B"]
    row.set_active(True)
    app.until(lambda: not row.get_active(), what="the switch to go back, as there is no such folder")
    app.until(lambda: any("could not be saved" in text for text in labels(app.dialog())), what="the reason")
    folder.mkdir()
    row.set_active(True)
    app.until(lambda: list(folder.glob("*.json")), what="the first one")
    app.until(lambda: row.get_subtitle() == f"Once a day, into {folder}", what="the name of the folder")
    run(app, "close")
    app.until(lambda: not app.dialog(), what="the dialog to go")
    run(app, "preferences")
    row = app.row("Back up automatically")
    assert row.get_active() and str(folder) in row.get_subtitle()
    row.set_active(False)
    app.until(lambda: app.api.backups.folder == "", what="the end of it")
    assert row.get_subtitle() == "Once a day, into a folder you choose"


@pytest.mark.parametrize("days, told", [(3, False), (9, True)])
def test_backups_that_cannot_be_made(driver, tmp_path, days, told):
    driver.library.put("backups", {"folder": str(tmp_path / "gone"), "on": True, "at": time.time() - days * 86400})
    app = driver.open()
    if told:
        app.wait("T.texts('#toasts .toast').some((t) => t.startsWith('No backup for 9 days'))")
    run(app, "preferences")
    assert app.row("Back up automatically").get_subtitle() == f"No backup for {days} days: {tmp_path / 'gone'} can't be reached"
    assert told or app.js("T.all('#toasts .toast').length") == 0


def test_a_file_that_is_no_backup(app, tmp_path):
    path = tmp_path / "photo.json"
    path.write_text("not json")
    app.window.restore_backup(str(path))
    app.wait("T.texts('#toasts .toast').some((t) => t.includes(\"isn't a Musify backup\"))")


def test_clearing_the_history_asks_first(driver, songs):
    driver.library.record_play(songs[0], None)
    app = driver.open()
    app.go("history")
    app.wait("T.all('#main .row').length === 1")
    run(app, "preferences")
    app.row("Clear listening history").emit("activated")
    app.until(lambda: isinstance(app.dialog(), Adw.AlertDialog), what="the question")
    assert len(app.library.recent_tracks()) == 1
    app.dialog().emit("response", "clear")
    app.dialog().force_close()
    assert app.library.recent_tracks() == []
    app.wait("T.all('#main .row').length === 0 && !!T.one('#main .empty')")


# ---- about, and the shortcuts

def labels(widget):
    """Every text in it, also on the pages that aren't open."""
    found, child = {widget.get_label()} if isinstance(widget, Gtk.Label) else set(), widget.get_first_child()
    while child:
        found |= labels(child)
        child = child.get_next_sibling()
    return found


def test_about(app):
    run(app, "about")
    dialog = app.dialog()
    assert dialog.get_version() == __version__ and dialog.get_application_name() == "Musify"
    text = dialog.get_comments()
    assert "YouTube" in text
    written = labels(dialog)
    assert {"Lucide icons", "Bergamot, which translates lyrics", "MusicBrainz, which knows the genres"} <= written, "whose work is in it"


def test_the_list_of_shortcuts(app):
    run(app, "shortcuts")
    assert isinstance(app.dialog(), Adw.ShortcutsDialog)
    for _, shortcuts in sections():
        for name, keys, _ in shortcuts:
            for key in keys.split():
                good, *_ = Gtk.accelerator_parse(key)
                assert good, f"{name}: {key}"


def test_no_key_is_given_twice():
    keys = [key.lower() for _, shortcuts in sections() for _, keys, _ in shortcuts for key in keys.split()]
    assert sorted(keys) == sorted(set(keys))


def test_shortcuts_of_the_window_belong_to_actions(app):
    for action, keys in accelerators().items():
        group, _, name = action.partition(".")
        assert (app.window if group == "win" else app.app).lookup_action(name), action
        assert app.app.get_accels_for_action(action), action


def test_the_page_knows_every_other_shortcut(driver, songs):
    app = driver.open()
    playlist = driver.library.create_playlist("Road trip", songs)
    app.go("playlist", playlist)
    app.press("Play", "#main .head")
    app.wait("!!T.named('Pause', '#bar')")
    names = {"space": " ", "slash": "/", "Return": "Enter", "Right": "ArrowRight", "Left": "ArrowLeft", "Up": "ArrowUp", "Down": "ArrowDown"}
    for section, shortcuts in sections():
        for name, keys, action in shortcuts:
            for key in keys.split() if not action else ():
                *held, last = key.replace("<", " ").replace(">", " ").split()
                event = {"key": names.get(last, last), "bubbles": True, "cancelable": True, **{{"Control": "ctrlKey", "Shift": "shiftKey"}[h]: True for h in held}}
                where = "T.one('#main .row')" if section == "Lists of songs" else "document.body"
                app.go("playlist", playlist)
                app.wait("!!T.one('#main .row')")
                app.js(f"({where}.focus(), 1)")
                assert app.js(f"!{where}.dispatchEvent(new KeyboardEvent('keydown', {json.dumps(event)}))"), f"{name}: {key}"
                app.js("(T.key('Escape'), 1)")  # out of the large view again


def test_the_size_of_the_interface(app):
    before = app.js("innerWidth")
    run(app, "larger")
    app.wait(f"innerWidth < {before}")
    assert app.api.settings()["zoom"] > 1
    run(app, "usual-size")
    app.wait(f"innerWidth === {before}")
    run(app, "smaller")
    app.pump(0.2)
    assert app.js("innerWidth") == before, "YouTube's player would get too small"


def test_back_and_forward_by_shortcut(app):
    assert not app.window.lookup_action("back").get_enabled()
    app.go("charts")
    app.wait("T.one('#main h1')?.innerText === 'Charts'")
    app.until(lambda: app.window.lookup_action("back").get_enabled(), what="the way back")
    run(app, "back")
    app.at("home")
    app.until(lambda: app.window.lookup_action("forward").get_enabled(), what="the way forward")
    run(app, "forward")
    app.wait("T.one('#main h1')?.innerText === 'Charts'")
