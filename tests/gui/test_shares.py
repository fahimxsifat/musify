"""Music folders on another computer: adding and connecting them, and what happens when they aren't there."""

import json
import pathlib
import shutil
import time

import pytest
from gi.repository import Gtk

from musify import sharepage, shares, window
from musify.shares import ShareError
from tests.fake_desktop import Desktop, hands_off
from tests.gui.test_accounts import button, page, told
from tests.gui.test_menu import chooser  # noqa: F401

FIXTURES = pathlib.Path(__file__).parent.parent / "fixtures"
NAS = "smb://nas/music"
OFF = "“nas” doesn't answer. Is it switched on?"


@pytest.fixture
def desktop(driver, monkeypatch):
    made = Desktop(driver.folder)
    monkeypatch.setattr(shares, "Desktop", lambda: made)
    return made


@pytest.fixture
def app(desktop, driver):  # in this order
    return driver.open()


@pytest.fixture
def form(app):
    """The page of the preferences where a folder on the network is added."""
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog, what="the dialog")
    app.dialog().set_visible_page_name("music")
    app.dialog().activate_action("folders.there", None)
    app.until(lambda: page(app) == "Folder on the network" and button(app, "Connect"), what="the form")
    return app


def connect(app, address=NAS):
    app.row("Address").set_text(address)
    button(app, "Connect").emit("clicked")


def asked(desktop):
    """The addresses that were opened, and whether the listener was there to type a password."""
    return [(address, isinstance(asking, Gtk.MountOperation)) for address, asking in desktop.asked]


# ---- adding one

def test_a_folder_on_the_network_is_added(form, desktop):
    assert not button(form, "Connect").get_sensitive(), "there is nothing to connect with yet"
    connect(form)
    form.until(lambda: page(form) != "Folder on the network", what="the form to go")
    form.until(lambda: form.row("music on nas"), what="the folder in the list")
    assert form.row("music on nas").get_subtitle() == NAS
    form.until(lambda: "Added music on nas" in told(form), what="a word about it")
    assert form.api.call("folders", []) == [str(form.music), desktop.path(NAS)] and asked(desktop)[0] == (NAS, True)


def test_what_is_wrong_can_be_corrected(form, desktop):
    desktop.unreachable["nas"] = ShareError(OFF)
    connect(form)
    form.until(lambda: OFF in told(form), what="the reason")
    assert page(form) == "Folder on the network" and form.row("Address").get_text() == NAS and desktop.asked == []
    desktop.unreachable.clear()
    form.until(lambda: button(form, "Connect") and button(form, "Connect").get_sensitive(), what="the button again")
    connect(form)
    form.until(lambda: form.row("music on nas"), what="the folder in the list")


def test_an_address_that_is_none(form, desktop):
    connect(form, "my nas")
    form.until(lambda: any("isn't the address" in text for text in told(form)), what="the reason")
    assert desktop.looked == desktop.asked == []


def test_closing_the_question_for_the_password_is_no_mistake(form, desktop):
    desktop.mount = lambda address, asking, done: done(ShareError("", locked=True))
    connect(form)
    form.until(lambda: desktop.looked, what="a look at the computer")
    form.until(lambda: button(form, "Connect") and button(form, "Connect").get_sensitive(), what="the button again")
    assert told(form) == [] and page(form) == "Folder on the network"


def test_one_of_several_folders(form, desktop):
    desktop.offers["nas"] = [("films", "smb://nas/films"), ("music & more", "smb://nas/music%20&%20more")]
    connect(form, "nas")
    form.until(lambda: form.row("music & more"), what="the folders to choose from")
    assert form.find(lambda w: isinstance(w, Gtk.Label) and w.get_text() == "Which folder of “nas”?")
    form.row("music & more").activate()
    form.until(lambda: page(form) != "Folder on the network", what="the form to go")
    form.until(lambda: form.row("music & more on nas"), what="the folder in the list")
    assert len(form.api.call("folders", [])) == 2


def test_an_address_with_a_mistake_takes_the_choice_away(form, desktop):
    desktop.offers["nas"] = [("films", "smb://nas/films"), ("music", NAS)]
    connect(form, "nas")
    form.until(lambda: form.row("films"), what="the folders to choose from")
    connect(form, "my nas")
    form.until(lambda: not form.row("films"), what="them to go")


@pytest.fixture
def nearby(app, desktop, monkeypatch):
    """The form, while the desktop finds two computers in the network."""
    monkeypatch.setattr(sharepage, "AGAIN", 0.1)
    desktop.nearby = [("Attic NAS (File Sharing)", "smb://attic.local:445/"), ("STUDY", "smb://study/")]
    desktop.offers["attic.local"] = [("films", "smb://attic.local/films"), ("music", "smb://attic.local/music")]
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog, what="the dialog")
    app.dialog().activate_action("folders.there", None)
    app.until(lambda: app.row("Attic NAS") and app.row("STUDY"), what="the computers")
    return app


def test_a_computer_that_was_found_in_the_network(nearby, desktop):
    assert nearby.find(lambda w: isinstance(w, Gtk.Label) and w.get_text() == "Computers in your network")
    nearby.row("Attic NAS").activate()
    nearby.until(lambda: nearby.row("films") and nearby.row("music"), what="its folders")
    assert not nearby.row("STUDY") and nearby.row("Address").get_text() == "smb://attic.local"
    button(nearby, "Other computers").emit("clicked")
    assert nearby.row("STUDY") and not nearby.row("music")
    nearby.row("Attic NAS").activate()
    nearby.until(lambda: nearby.row("music"), what="its folders again")
    nearby.row("music").activate()
    nearby.until(lambda: nearby.row("music on attic"), what="the folder in the list")


def test_the_computers_are_offered_again_when_one_does_not_answer(nearby, desktop):
    desktop.unreachable["study"] = ShareError("“study” doesn't answer. Is it switched on?")
    nearby.row("STUDY").activate()
    nearby.until(lambda: told(nearby), what="the reason")
    assert nearby.row("Attic NAS") and nearby.row("STUDY")


def test_more_computers_may_be_found_after_a_while(nearby, desktop):
    desktop.nearby.append(("Kitchen", "smb://kitchen/"))
    nearby.until(lambda: nearby.row("Kitchen"), what="the new one")
    row = nearby.row("Kitchen")
    before = desktop.searched
    nearby.until(lambda: desktop.searched > before + 2, what="some more looks")
    assert nearby.row("Kitchen") == row, "nothing is drawn again without a reason"
    form = nearby.find(lambda w: isinstance(w, sharepage.SharePage))
    nearby.dialog().pop_subpage()
    nearby.until(lambda: not form.get_mapped(), what="the form to go")
    before = desktop.searched
    nearby.pump(0.5)
    assert desktop.searched == before, "nobody looks any longer"


def test_a_folder_chosen_in_the_files_dialog_may_be_on_another_computer(form, desktop):
    desktop.mount(NAS, None, lambda _problem: None)
    form.window.add_folders([desktop.path(NAS)])
    form.until(lambda: form.row("music on nas"), what="the folder in the list")


# ---- when it isn't there

@pytest.fixture
def far(desktop, driver, monkeypatch):
    """A folder of the listener on a NAS, with one song. The computer was started anew since."""
    folder = pathlib.Path(desktop.path(NAS))
    folder.mkdir(parents=True)
    for name in ("One", "Two"):
        shutil.copy(FIXTURES / "beep.flac", folder / f"Someone - {name}.flac")
    driver.library.put("shares", {str(folder): NAS})
    driver.api.set_folders([str(folder)])
    driver.local.scan([folder])
    hands_off(monkeypatch, folder)
    monkeypatch.setattr(window, "SETTLES", 0.1)
    return folder


def notice(app):
    return app.js("T.one('#main .away')?.innerText.replace(/\\s+/g, ' ')")


def test_it_is_connected_without_a_question(far, desktop, driver):
    app = driver.open()
    app.go("local")
    app.until(lambda: desktop.asked == [(NAS, None)], what="the NAS to be connected")
    app.wait("T.all('#main .row').length === 2 && document.querySelector('#main .scan-progress').textContent === ''")
    assert notice(app) is None


@pytest.fixture
def away(far, desktop, driver):
    """The page of the files, while the NAS is off."""
    desktop.unreachable["nas"] = ShareError(OFF)
    app = driver.open()
    app.go("local")
    app.wait("!!T.one('#main .away')")
    return app


def test_the_page_says_what_is_missing_and_keeps_the_songs(away, desktop):
    assert notice(away) == f"Can't reach music on nas {OFF} Connect"
    assert away.js("T.all('#main .row').length") == 2 and away.js("T.texts('#toasts .toast')") == []
    desktop.unreachable.clear()
    away.press("Connect", "#main .away")
    away.wait("!T.one('#main .away')")
    assert asked(desktop)[0] == (NAS, True)


def test_connecting_does_not_work(away, desktop):
    desktop.unreachable["nas"] = ShareError("There is something else")
    away.press("Connect", "#main .away")
    away.wait("T.texts('#toasts .toast').join() === 'There is something else'")
    away.wait("T.one('#main .away')?.innerText.includes('There is something else') && !T.named('Connect', '#main .away').disabled")


def test_a_password_is_missing(far, desktop, driver):
    desktop.wants_password.add("nas")
    app = driver.open()
    app.go("local")
    app.wait("T.one('#main .away')?.innerText.includes('wants a password')")
    app.press("Connect", "#main .away")
    app.wait("!T.one('#main .away')")


def test_the_network_comes_back(away, desktop):
    desktop.unreachable.clear()
    for _ in range(3):  # it always says so several times
        away.window._network_changed(True)
    away.wait("!T.one('#main .away')")
    assert asked(desktop) == [(NAS, False)], "and one of these is enough"


def test_the_preferences_can_connect_it_too(away, desktop):
    away.window.activate_action("win.preferences", None)
    away.until(away.dialog, what="the dialog")
    away.dialog().set_visible_page_name("music")
    away.until(lambda: button(away, "Connect"), what="the button")
    assert away.row("music on nas").get_subtitle() == f"Not connected. {OFF}"
    button(away, "Connect").emit("clicked")
    away.until(lambda: OFF in told(away), what="the reason why that doesn't work")
    desktop.unreachable.clear()
    away.until(lambda: button(away, "Connect") and button(away, "Connect").get_sensitive(), what="the button again")
    button(away, "Connect").emit("clicked")
    away.until(lambda: away.row("music on nas").get_subtitle() == NAS and not button(away, "Connect"), what="the NAS")


def test_a_long_scan_tells_how_far_it_is(far, driver):
    app = driver.open()
    app.go("local")
    app.wait("T.all('#main .row').length === 2 && document.querySelector('#main .scan-progress').textContent === ''")
    app.window.page.tell({"type": "scanning", "songs": 1250, "read": 0})
    app.wait("T.one('#main .scan-progress').innerText === 'Looking for music… 1,250 songs'")


def test_the_list_grows_during_a_long_scan_and_nobody_is_disturbed(far, driver):
    app = driver.open()
    app.go("local")
    app.wait("T.all('#main .row').length === 2 && document.querySelector('#main .scan-progress').textContent === ''")
    app.press("Filter", "#main .head")
    app.js("T.type(T.one('#main input'), 'tw')")
    app.wait("T.all('#main .row').length === 1 && document.activeElement === T.one('#main input')")
    shutil.copy(FIXTURES / "beep.flac", driver.music / "Someone - Twelve.flac")
    app.local.scan([far, driver.music])
    app.js("(performance.now = ((clock) => () => clock() + 6000)(performance.now.bind(performance)), 1)")  # six seconds later
    app.window.page.tell({"type": "scanning", "songs": 1250, "read": 1})
    app.wait("T.all('#main .row').length === 2")
    assert app.js("[T.one('#main input').value, document.activeElement === T.one('#main input')]") == ["tw", True]
    assert app.js("T.one('#main .scan-progress').innerText") == "Looking for music… 1,250 songs"


def test_a_folder_on_the_network_can_be_added_from_the_page_of_the_files(far, driver):
    app = driver.open()
    app.go("local")
    app.wait("T.all('#main .row').length === 2")
    app.press("Add a music folder", "#main .head")
    app.press("Add a folder on the network")
    app.until(lambda: app.dialog() and page(app) == "Folder on the network", what="the form")


def test_a_song_that_cannot_be_reached_offers_to_connect_its_computer(away, desktop):
    away.press("Play", "#main .head")
    away.wait("T.one('#now .notice')?.innerText.includes('Is it switched on?')")
    assert away.js("T.one('#bar .title').innerText") == "One" and away.js("!!T.named('Play', '#bar')")
    away.press("Connect", "#now .notice")
    away.wait("T.texts('#toasts .toast').length === 1")
    assert away.js("!!T.one('#now .notice')"), "it is still off"
    desktop.unreachable.clear()
    away.press("Connect", "#now .notice")
    away.wait("!!T.named('Pause', '#bar') && !T.one('#now .notice')")
    assert away.js("T.one('#bar .title').innerText") == "One"


# ---- the window goes on, whatever a file on another computer does

def test_it_plays(far, driver):
    app = driver.open()
    app.go("local")
    app.wait("T.all('#main .row').length === 2")
    app.press("Play", "#main .head")
    app.wait("T.one('#bar .title')?.innerText === 'One' && !!T.named('Pause', '#bar')")
    app.wait("T.one('#bar .title')?.innerText === 'Two'")


def test_opening_songs_from_the_file_manager(far, desktop, driver):
    driver.library.put("shares", {})
    desktop.mount(NAS, None, lambda _problem: None)
    app = driver.open()
    app.window.open_files([str(far)])
    app.wait("T.one('#bar .title')?.innerText === 'One'")
    assert app.library.get("shares") == {str(far): NAS}, "so that they can be found again another time"


def test_showing_one_in_the_file_manager(far, driver, monkeypatch):
    shown = []
    monkeypatch.setattr(window, "show_in_files", shown.append)
    app = driver.open()
    song = next(track["id"] for track in app.local.tracks() if track["title"] == "One")
    app.window._show_file(song)
    assert shown == ["smb://nas/music/Someone%20-%20One.flac"]


def test_choosing_songs_begins_in_that_folder(far, app, monkeypatch):
    chosen = []
    monkeypatch.setattr(app.window, "_choose", lambda *about, **_more: chosen.append(about))
    app.window.choose_songs()
    assert chosen[0][3] == str(far)


# ---- other files over there

@pytest.fixture
def copies(driver, desktop):
    """Where the backups go, which are three days late. The NAS wasn't connected yet today."""
    folder = desktop.path("smb://nas/copies")
    driver.library.put("shares", {folder: "smb://nas/copies"})
    driver.library.put("backups", {"folder": folder, "on": True, "at": time.time() - 3 * 86400})
    return pathlib.Path(folder)


def backups_row(app):
    app.window.activate_action("win.preferences", None)
    app.until(app.dialog, what="the dialog")
    app.dialog().set_visible_page_name("music")
    return app.row("Back up automatically")


def test_backups_go_to_a_nas(app, desktop, chooser, monkeypatch):  # noqa: F811
    desktop.mount("smb://nas/copies", None, lambda _problem: None)  # by the desktop's own dialog
    hands_off(monkeypatch, desktop.root)
    row = backups_row(app)
    chooser.answer = [desktop.path("smb://nas/copies")]
    row.set_active(True)
    app.until(lambda: row.get_subtitle() == "Once a day, into copies on nas", what="its name")
    monkeypatch.undo()
    assert len(list(pathlib.Path(desktop.path("smb://nas/copies")).glob("*.json"))) == 1


def test_the_nas_is_connected_for_a_backup(copies, driver, desktop):
    app = driver.open()
    app.until(lambda: list(copies.glob("*.json")), what="the backup")
    assert asked(desktop) == [("smb://nas/copies", False)]


def test_a_nas_for_backups_that_wants_a_password(copies, driver, desktop):
    desktop.wants_password.add("nas")
    app = driver.open()
    row = backups_row(app)
    app.until(lambda: button(app, "Connect"), what="a way to help")
    assert row.get_subtitle() == "No backup for 3 days: copies on nas can't be reached"
    button(app, "Connect").emit("clicked")
    app.until(lambda: list(copies.glob("*.json")), what="the backup")
    app.until(lambda: row.get_subtitle() == "Once a day, into copies on nas" and not button(app, "Connect"), what="everything to be fine")
    assert ("smb://nas/copies", True) in asked(desktop)


@pytest.fixture
def frozen(app, desktop):
    """A folder on a NAS that doesn't answer any more."""
    folder = pathlib.Path(desktop.path(NAS))
    app.window.shares.add(NAS, None, lambda _folder, _problem: None)
    app.until(app.window.shares.all, what="the folder")
    (folder / "list.m3u").write_text("song.mp3")
    (folder / "words.lrc").write_text("[00:01.00]La")
    (folder / "backup.json").write_text(json.dumps(app.library.export()))
    desktop.unreachable["nas"] = ShareError(OFF)
    app.window.shares.look_again()
    return folder


@pytest.mark.parametrize("use, told", [
    (lambda window, folder: window.save_backup(str(folder / "new.json")), "The backup could not be saved: "),
    (lambda window, folder: window.restore_backup(str(folder / "backup.json")), "That file can't be read: "),
    (lambda window, folder: window.save_picture(str(folder / "new.png"), b"picture"), "The picture could not be saved: "),
    (lambda window, folder: window.import_file(str(folder / "list.m3u")), "That file can't be read: "),
    (lambda window, folder: window.use_lyrics_file("song0000001", str(folder / "words.lrc")), "That file can't be read: "),
], ids=["save a backup", "restore a backup", "save a picture", "import a playlist", "open lyrics"])
def test_files_on_a_nas_that_does_not_answer(app, frozen, monkeypatch, use, told):  # noqa: F811
    hands_off(monkeypatch, frozen)
    use(app.window, frozen)
    app.wait(f"document.body.innerText.includes({json.dumps(told + OFF)})")


def test_a_picture_is_saved(app, tmp_path):
    app.window.save_picture(str(tmp_path / "new.png"), b"picture")
    app.wait("T.texts('#toasts .toast').some((t) => t.includes('Picture saved'))")
    assert (tmp_path / "new.png").read_bytes() == b"picture"
