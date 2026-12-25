# SPDX-License-Identifier: MIT
"""The app's window: GNOME's title bar with the search box, and the interface below it."""

import base64
import json
import os
import pathlib
import re
import time

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from . import tidy  # noqa: E402
from .amplifier import Amplifier  # noqa: E402
from .api import ApiError  # noqa: E402
from .backups import no_backup, written  # noqa: E402
from .dialogs import Preferences, show_about, show_shortcuts  # noqa: E402
from .keeper import Keeper  # noqa: E402
from .local import EXTENSIONS  # noqa: E402
from .palette import ACCENTS, from_desktop, swatch_css, window_css  # noqa: E402
from .relay import RelayError  # noqa: E402
from .remote import Remote, RemoteError, new_key  # noqa: E402
from .shares import SAVES_WITHIN, Shares  # noqa: E402
from .sound import BANDS, LIMIT, presets  # noqa: E402
from .translate import TARGETS, target_for  # noqa: E402
from .webpage import Page  # noqa: E402
from .words import desktop, isolated, listed, plural, spoken, tr  # noqa: E402
from .ytmusic import youtube_code  # noqa: E402

SCHEMES = {"dark": Adw.ColorScheme.FORCE_DARK, "light": Adw.ColorScheme.FORCE_LIGHT, "system": Adw.ColorScheme.DEFAULT}
PLAYLIST_FILES = {".csv", ".m3u", ".m3u8"}
LYRICS_FILES = {".lrc", ".txt"}
PAGE_FOLLOWS = {"accent", "autoplay", "region"}  # settings that may change while the page is open
SAVING_TAKES_AT_MOST = 3000  # milliseconds; the window is gone by then
SIZES = (1.0, 1.1, 1.25, 1.4, 1.6)  # of text and pictures; smaller, and YouTube's player would be too small
CRASHES = (3, 60)  # this many in so many seconds means that starting again doesn't help
MOUSE_BUTTONS = {8: "back", 9: "forward"}
SETTLES = 3  # seconds from the news that there is a network until everything in it can be reached


def words(track):
    """How a song is named in the window's title: "One More Time – Daft Punk"."""
    artists = listed(isolated(a["name"]) for a in track.get("artists") or [])
    return f"{isolated(track['title'])} – {artists}" if artists else track["title"]


def usual_folder(kind):
    """Where the listener keeps DOCUMENTS or a DOWNLOAD, if there is such a folder."""
    folder = GLib.get_user_special_dir(getattr(GLib.UserDirectory, f"DIRECTORY_{kind}"))
    return folder if folder and os.path.isdir(folder) else None


def show_in_files(address):
    """Shows a file on another computer in the file manager, which knows it under this address."""
    Gio.bus_get_sync(Gio.BusType.SESSION).call(
        "org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "ShowItems",
        GLib.Variant("(ass)", ([address], "")), None, Gio.DBusCallFlags.NONE, -1, None, None)


def first_name():
    """What friends may call whoever this account on the computer belongs to."""
    name = GLib.get_real_name()
    return "" if name == "Unknown" else name.partition(" ")[0]


def languages_read(chosen):
    """What the listener reads, the favourite first, as the translator calls it. English is always among them."""
    found = map(target_for, [*filter(None, [chosen]), *desktop()])
    return list(dict.fromkeys([*filter(None, found), "en"]))


class Window(Adw.ApplicationWindow):
    def __init__(self, app, api, local, scripts=(), goes_on=False, **sinks):
        """`goes_on`: it was only started anew, and what played goes on playing."""
        super().__init__(application=app, title="Musify")
        self.api = api
        self.local = local
        self.on_state = lambda state: None  # what plays; the desktop integration listens
        self.on_view = lambda: None  # `watched` may have changed
        self.on_end = self.destroy  # somebody closed it, and everything is saved
        self.playing = False
        self.shares = local.shares = api.backups.shares = Shares(api.library, self.later)
        self.amplifier = Amplifier(api.library, local, self.shares, lambda message: self.page.tell(message), self.later, self.say, **sinks)
        self._after_saving = None
        self._leaving = False
        self._quitting = False
        self._reviving = False
        self._resume = goes_on
        self._revived_at = None
        self._party = None  # what the next page needs to go on with it
        self._crashes = []
        self.remote = Remote(local.cover, lambda work: self.page.run(work, "files"))
        self.remote.tell = lambda news: self.page.tell({"type": "phone", **news})
        self.set_size_request(360, 480)
        self._restore_size()
        self._add_actions()

        self.page = Page(api, self._actions(), local.cover, self._handed, lambda address: self.open_link(address),
                         self._crashed, scripts, simple=api.settings()["safeGraphics"])
        self.page.view.set_zoom_level(api.settings()["zoom"])
        self._layout = Adw.ToolbarView(content=self.page.view)
        self._layout.add_top_bar(self._title_bar())
        self._full = self._large = False  # whether the window has all of the screen, and the page shows its large view
        self._asking = False  # whether the page has a question open
        self._song_colour = None  # what the large view is filled with
        self.connect("notify::fullscreened", lambda *_: self.full_screen_changed(self.is_fullscreen()))
        self.connect("notify::suspended", lambda *_: self.on_view())
        self.connect("notify::is-active", lambda *_: self.is_active() and self.keeper.returned())
        self.set_content(self._layout)
        self.set_focus(self.page.view)
        self._listen_to_the_mouse()

        self._css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(self.get_display(), self._css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._style = Adw.StyleManager.get_default()
        self._watching = [self._style.connect(f"notify::{name}", lambda *_: self._show_colours()) for name in ("dark", "accent-color", "high-contrast")]
        self._desktop = Gtk.Settings.get_default()
        self._animated = self._desktop.connect("notify::gtk-enable-animations", lambda *_: self._keep_calm())
        self._keep_calm()
        api.on_setting = lambda key, value: GLib.idle_add(self._setting_changed, key, value)
        api.on_scan_progress = lambda songs, read: self._tell_soon({"type": "scanning", "songs": songs, "read": read})
        api.on_import_progress = lambda done, total: self._tell_soon({"type": "import", "done": done, "total": total})
        api.on_translator_progress = lambda done, total: self._tell_soon({"type": "translator", "done": done, "total": total})
        api.listens.on_refused = lambda name: GLib.idle_add(lambda: self._account_lost(tr("{service} no longer accepts your account", service=name)) and False)
        api.relay.tell = lambda news: self.page.tell({"type": "party", **news})
        api.lounge.tell = lambda news: self.page.tell({"type": "tv", **news})
        api.nearby.tell = lambda tvs: self._tell_soon({"type": "nearby", "tvs": tvs})
        self._network = Gio.NetworkMonitor.get_default()
        self._network_back = [self._network.connect("network-changed", lambda _monitor, there: self._network_changed(there)),
                              self._network.connect("notify::connectivity", lambda monitor, _: self._reach_changed(monitor.get_connectivity()))]
        self._settling = None  # the network is back, and it takes a moment until everything can be reached
        self._style.set_color_scheme(SCHEMES[api.settings()["theme"]])
        self._show_colours()

        self.connect("close-request", self._closing)
        self.amplifier.use(api.settings()["sound"])
        self.keeper = Keeper(api, self.page, self.accounts_changed, lambda reason: self._account_lost(reason, music=True))
        self._load()
        self._tidying = tidy.begin()
        if api.settings()["phoneRemote"]:
            self._let_phones_in()
        self._send_listens()
        self.later(api.backups.keep_up, lambda days: days and self.say(no_backup(days, self.shares.name_of(api.backups.folder))))
        self._each_hour = GLib.timeout_add_seconds(3600, self._hour_passed)

    def _hour_passed(self):
        self.page.run(self.api.backups.keep_up)
        self.keeper.each_hour()
        return GLib.SOURCE_CONTINUE

    # ---- what the menu, the shortcuts and the title bar can do

    def _add_actions(self):
        def tell(**message):
            return lambda: self.page.tell(message)
        for name, run in {
            "back": tell(type="back"), "forward": tell(type="forward"), "home": tell(type="go", place={"name": "home"}),
            "history": tell(type="go", place={"name": "history"}), "most-played": tell(type="go", place={"name": "history", "id": "top"}),
            "new-playlist": tell(type="newPlaylist"), "sound": tell(type="sound"), "listen-together": tell(type="together"),
            "phone-remote": tell(type="remote"),
            "full-screen": lambda: self.unfullscreen() if self.is_fullscreen() else self.fullscreen(),
            "search": lambda: self.focus_search(), "import": lambda: self.choose_playlist_file(), "open-files": lambda: self.choose_songs(),
            "preferences": lambda: Preferences(self).present(self), "shortcuts": lambda: show_shortcuts(self),
            "about": lambda: show_about(self, self.get_application().get_application_id()), "close": self.close,
            "larger": lambda: self._resize(1), "smaller": lambda: self._resize(-1), "usual-size": lambda: self._resize(0),
        }.items():
            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda _action, _value, name=name, run=run: self._act(name, run))
            self.add_action(action)
        self._show_places(False, False)
        self.lookup_action("sound").set_enabled(False)  # until there is something to hear

    def _act(self, name, run):
        dialog = self.get_visible_dialog()
        if name == "close" and (dialog or self._asking):
            dialog.close() if dialog else self.page.tell({"type": "leaveQuestion"})
        elif not (dialog or self._asking) or name in ("larger", "smaller", "usual-size"):  # what is behind a dialog waits
            run()

    def _show_asking(self, asking):
        """A question in the page puts the title bar in the shade like GNOME's own dialogs do."""
        self._asking = asking
        for part in self._bar_parts:
            part.set_can_target(not asking)
        (self._layout.add_css_class if asking else self._layout.remove_css_class)("asking")

    def _resize(self, steps):
        now = self.api.settings()["zoom"]
        at = min(range(len(SIZES)), key=lambda i: abs(SIZES[i] - now))
        size = SIZES[max(0, min(len(SIZES) - 1, at + steps))] if steps else 1.0
        self.api.call("setSetting", ["zoom", size])
        self.page.view.set_zoom_level(size)

    def _listen_to_the_mouse(self):
        """The mouse's own back and forward buttons, and files that are dropped on the window."""
        def pressed(gesture, _count, _x, _y):
            action = MOUSE_BUTTONS.get(gesture.get_current_button())
            gesture.set_state(Gtk.EventSequenceState.CLAIMED if action else Gtk.EventSequenceState.DENIED)
            if action:
                self.activate_action(f"win.{action}", None)
        buttons = Gtk.GestureClick(button=0, propagation_phase=Gtk.PropagationPhase.CAPTURE)
        buttons.connect("pressed", pressed)
        self.add_controller(buttons)
        drops = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        drops.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drops.connect("drop", lambda _target, files, _x, _y: self.open_files([f.get_path() for f in files.get_files() if f.get_path()]) or True)
        self._layout.add_controller(drops)

    # ---- the title bar

    def _title_bar(self):
        def button(icon, name, action):
            return Gtk.Button(icon_name=icon, tooltip_text=name, action_name=f"win.{action}")
        home = button("go-home-symbolic", tr("Home"), "home")
        forward = button("go-next-symbolic", tr("Forward"), "forward")

        self.search_box = Gtk.SearchEntry(placeholder_text=tr("What do you want to play?"), hexpand=True)
        self.search_box.update_property([Gtk.AccessibleProperty.LABEL], [tr("Search")])
        self._typing = self.search_box.connect("changed", lambda box: self._search(box.get_text()))
        self.search_box.connect("activate", lambda box: self._search(box.get_text(), now=True))
        self.search_box.connect("stop-search", self._leave_search)
        self._catch_keys(self.search_box, {Gdk.KEY_Down: self._to_results})
        clicked = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        clicked.connect("released", lambda *_: self._search(self.search_box.get_text()))
        self.search_box.add_controller(clicked)

        middle = Gtk.Box(spacing=6, hexpand=True)
        middle.append(home)
        middle.append(self.search_box)
        bar = Adw.HeaderBar(title_widget=Adw.Clamp(child=middle, maximum_size=560, hexpand=True))
        back = button("go-previous-symbolic", tr("Back"), "back")
        bar.pack_start(back)
        bar.pack_start(forward)
        self.menu = self._menu()
        opener = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text=tr("Main menu"), primary=True, menu_model=self.menu)
        bar.pack_end(opener)
        self._bar_parts = (back, forward, middle, opener)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 560sp"))
        narrow.add_setter(self.search_box, "placeholder-text", tr("Search"))
        narrow.add_setter(forward, "visible", False)
        self.add_breakpoint(narrow)
        return bar

    @staticmethod
    def _menu():
        menu = Gio.Menu()
        for group in (
            ((tr("New playlist"), "win.new-playlist"), (tr("Import a playlist…"), "win.import"), (tr("Open files…"), "win.open-files")),
            ((tr("Listen together…"), "win.listen-together"), (tr("Phone remote…"), "win.phone-remote"), (tr("Most played"), "win.most-played"),
             (tr("Listening history"), "win.history"), (tr("Equalizer"), "win.sound")),
            ((tr("Preferences"), "win.preferences"), (tr("Keyboard shortcuts"), "win.shortcuts"), (tr("About Musify"), "win.about")),
            ((tr("Quit"), "app.quit"),),
        ):
            section = Gio.Menu()
            for name, action in group:
                section.append(name, action)
            menu.append_section(None, section)
        return menu

    @staticmethod
    def _catch_keys(widget, keys):
        def pressed(_controller, value, _code, _state):
            if value not in keys:
                return False
            keys[value]()
            return True
        controller = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        controller.connect("key-pressed", pressed)
        widget.add_controller(controller)

    def _search(self, text, now=False):
        self.page.tell({"type": "search", "text": text, "now": now})

    def _show_search_text(self, text):
        if self.search_box.get_text() == text:
            return
        with self.search_box.handler_block(self._typing):
            self.search_box.set_text(text)
            self.search_box.set_position(-1)

    def _to_results(self):
        self.set_focus(self.page.view)
        self.page.tell({"type": "results"})

    def _leave_search(self, _box):
        self._show_search_text("")
        self.set_focus(self.page.view)
        self.page.tell({"type": "leaveSearch"})

    def look_up(self, link):
        """As if it had been pasted into the search box."""
        self._show_search_text(link)
        self._search(link, now=True)

    def focus_search(self):
        self.search_box.grab_focus()
        self._search(self.search_box.get_text())

    # ---- what the interface asks for

    def _actions(self):
        return {
            "state": self._heard_state, "places": self._show_places, "searchText": self._show_search_text,
            "focusSearch": self.focus_search, "open": lambda address: self.open_link(address), "copy": self._copy,
            "native": self.amplifier.command, "showFile": self._show_file, "importFile": lambda: self.choose_playlist_file(),
            "importLink": self.import_link,
            "chooseFolders": lambda: self.choose_folders(), "addShare": self._add_share_page, "lookForMusic": self.look_for_music,
            "connect": lambda folder: self.connect_folder(folder), "connectSong": self._connect_song, "revive": self._revive, "saved": self._saved,
            "fullScreen": lambda on: self.fullscreen() if on else self.unfullscreen(), "large": self._show_large,
            "asking": self._show_asking, "ground": self._show_ground, "accounts": self._show_accounts,
            "chooseLyrics": lambda track_id: self.choose_lyrics(track_id), "copyPicture": self._copy_picture,
            "savePicture": lambda picture, name: self.choose_picture_place(name, base64.b64decode(picture)),
            "joinRoom": self._join_room, "leaveRoom": self.api.relay.close, "rejoinRoom": self.api.relay.again,
            "openTv": self.api.lounge.open, "tellTv": lambda command, values: self.api.lounge.do(command, **values), "closeTv": self.api.lounge.close,
            "phoneRemote": self._phone_remote, "tellPhones": self.remote.say,
        }

    def _handed(self):
        handed = {
            **self._looks(), "startup": self.api.call("startup", []), "languages": languages_read(self.api.settings()["language"]), "targets": TARGETS,
            "sound": {"bands": BANDS, "limit": LIMIT, "presets": presets()},
            "resume": self._resume, "revivedAt": self._revived_at, "name": first_name(), "party": self._party,
            "phones": self.remote.phones, "tv": self.api.lounge.tv, "youtubeLanguage": youtube_code(spoken()["code"]),
        }
        self._resume = False
        return handed

    def _heard_state(self, state):
        track = state["track"]
        self.playing = state["status"] in ("playing", "loading")
        self._party = state.get("party")
        self.set_title(words(track) if track else "Musify")
        self.lookup_action("sound").set_enabled(bool(track))
        self.amplifier.show(state)
        self.api.discord.show(state)
        self.on_state(state)

    def _join_room(self, *room):
        try:
            self.api.relay.open(*room)
        except RelayError as problem:
            raise ApiError(str(problem)) from problem

    def _network_changed(self, there):
        self.page.tell({"type": "network"})
        if there:
            self._send_listens()
            self.api.relay.again()
            self.api.lounge.again()
            self.keeper.look()
            self.shares.look_again()
            self._settle()

    def _reach_changed(self, reach):
        """How far this computer gets: the wireless network of a hotel leads nowhere until somebody has signed in to it."""
        if reach == Gio.NetworkConnectivity.FULL:
            self._settle()

    def _settle(self):
        """Soon everything is asked for again that couldn't be reached."""
        if not self._settling:
            self._settling = GLib.timeout_add(int(SETTLES * 1000), self._settled)

    def _settled(self):
        self._settling = None
        self.page.tell({"type": "online"})
        if self.api.away:
            self.look_for_music()
        return GLib.SOURCE_REMOVE

    # ---- phones that are used as a remote

    def _phone_remote(self, on=None, renew=False):
        """How it is with the remote. It can be switched on or off, and `renew` is for phones that shall not get in any more."""
        library = self.api.library
        if renew or not library.get("phoneKey"):
            library.put("phoneKey", new_key())
        if on:
            try:
                self.remote.open(library.get("phoneKey"))
            except RemoteError as problem:
                raise ApiError(str(problem)) from problem
        elif on is not None:
            self.remote.close()
        if on is not None:
            self.api.call("setSetting", ["phoneRemote", on])
        return {"on": self.remote.on, "address": self.remote.address()}

    def _let_phones_in(self):
        try:
            self._phone_remote(True)
        except ApiError as problem:
            self.say(str(problem))

    def _show_places(self, back, forward):
        self.lookup_action("back").set_enabled(back)
        self.lookup_action("forward").set_enabled(forward)

    def open_link(self, address):
        Gtk.UriLauncher(uri=address).launch(self, None, None)

    def _copy(self, text):
        self.get_clipboard().set(text)

    def _copy_picture(self, picture):
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(base64.b64decode(picture)))
        self.get_clipboard().set(GObject.Value(Gdk.Texture, texture))  # with its general type, or other programs couldn't paste it

    def _show_file(self, track_id):
        path = self.local.path(track_id)
        address = path and self.shares.address_of(path)
        if address:
            show_in_files(address)
            return
        if not path or not self.shares.line_to(path) and not pathlib.Path(path).exists():
            raise ApiError(tr("That file is no longer there"))
        Gtk.FileLauncher(file=Gio.File.new_for_path(path)).open_containing_folder(self, None, None)

    def _tell_soon(self, message):
        """The same as `page.tell`, from any thread."""
        GLib.idle_add(lambda: self.page.tell(message) and False)

    # ---- files, folders and playlists

    def open_files(self, paths):
        """Songs start playing; playlist files are imported."""
        for path in paths:
            self.shares.keep(path)
        lists = [path for path in paths if pathlib.Path(path).suffix.lower() in PLAYLIST_FILES]
        for path in lists:
            self.import_file(path)
        others = [path for path in paths if path not in lists]

        def read():
            tracks = self.local.open_files(others)
            if tracks or not lists:
                self._tell_soon({"type": "files", "tracks": tracks} if tracks else {"type": "toast", "text": tr("Those files can't be played")})
        if others:
            self.page.run(read, "files")

    def import_file(self, path):
        self._bring_in(lambda: self.api.import_file(path))

    def import_link(self, link):
        """A playlist on Spotify."""
        self._bring_in(lambda: self.api.import_link(link), link)

    def _bring_in(self, bring, link=None):
        def tell(**news):
            self._tell_soon({"type": "import", "link": link, **news})

        def work():
            try:
                made = bring()
            except ApiError as problem:
                tell(problem=str(problem))
            else:
                tell(playlist={key: value for key, value in made["playlist"].items() if key != "tracks"}, missing=made["missing"])
        tell(begun=True)
        self.page.run(work)

    def choose_lyrics(self, track_id):
        self._choose("open", tr("Open lyrics"), lambda paths: self.use_lyrics_file(track_id, paths[0]), usual_folder("DOWNLOAD"), tr("Lyrics (LRC, TXT)"), LYRICS_FILES)

    def use_lyrics_file(self, track_id, path):
        def work():
            try:
                self.api.lyrics_from_file(track_id, path)
            except ApiError as problem:
                self._tell_soon({"type": "toast", "text": str(problem)})
                return
            self._tell_soon({"type": "lyrics", "song": track_id})
        self.page.run(work)

    def choose_picture_place(self, name, picture):
        self._choose("save", tr("Save the picture"), lambda paths: self.save_picture(paths[0], picture), usual_folder("PICTURES"), tr("Pictures (PNG)"), {".png"},
                     initial_name=re.sub(r"[/\0]", "-", name))

    def save_picture(self, path, picture):
        def work():
            try:
                self.shares.wait_for(path, lambda: pathlib.Path(path).write_bytes(picture), SAVES_WITHIN)
                return tr("Picture saved")
            except OSError as problem:
                return tr("The picture could not be saved: {reason}", reason=problem.strerror)
        self.later(work, self.say)

    def choose_playlist_file(self):
        self._choose("open", tr("Choose a playlist file"), lambda paths: self.import_file(paths[0]),
                     usual_folder("DOWNLOAD"), tr("Playlists (CSV, M3U)"), PLAYLIST_FILES)

    def choose_songs(self):
        music = next((folder for folder in self.api.folders() if self.shares.line_to(folder) or os.path.isdir(folder)), None)
        self._choose("open_multiple", tr("Open music files"), self.open_files, music, tr("Music"), EXTENSIONS)

    def choose_folders(self):
        self._choose("select_multiple_folders", tr("Choose a folder with music"), self.add_folders)

    def add_folders(self, folders):
        known = self.api.call("folders", [])
        for folder in folders:
            self.shares.keep(folder)
            if not any(pathlib.Path(folder).is_relative_to(other) for other in known):
                known.append(folder)
        self._set_folders(known)
        if not self.get_visible_dialog():
            self.page.tell({"type": "go", "place": {"name": "local"}})

    def remove_folder(self, folder):
        self.api.away = [each for each in self.api.away if each["folder"] != folder]
        self._set_folders([other for other in self.api.call("folders", []) if other != folder])

    def _set_folders(self, folders):
        self.api.set_folders(folders)
        self._show_folders()
        self.look_for_music()

    def _show_folders(self):
        if isinstance(dialog := self.get_visible_dialog(), Preferences):
            dialog.show_folders()

    def look_for_music(self):
        """Brings the list of the listener's own songs up to date."""
        def done(found):
            self.page.tell({"type": "scanned", **found})
            self._show_folders()
        self.later(self.api.scan, done, "files")

    # ---- music on other computers

    def _add_share_page(self):
        dialog = Preferences(self)
        dialog.set_visible_page(dialog.music)
        dialog.add_share()
        dialog.present(self)

    def add_share(self, typed, done):
        """A folder on another computer for the listener's music. `done` hears where it is on this one, or else what was wrong."""
        def added(folder, problem):
            if folder:
                self.add_folders([folder])
            done(folder, problem)
        self.shares.add(typed, Gtk.MountOperation(parent=self), added)

    def connect_folder(self, path, then=lambda: None):
        """Opens the folder on another computer that this one, or a file, is in. The listener may be asked for a password."""
        def also(each):
            return self.shares.line_to(each["folder"]) == self.shares.line_to(path)

        def connected(problem):
            if not problem:
                self.api.away = [each for each in self.api.away if not also(each)]
                then()
                self.look_for_music()
            elif str(problem):
                self.api.away = [{**each, "text": str(problem)} if also(each) else each for each in self.api.away]
                self.say(str(problem))
            self.page.tell({"type": "away", "away": self.api.away})
            self._show_folders()
        self.shares.wake(path, Gtk.MountOperation(parent=self), connected)

    def _connect_song(self, track_id):
        path = self.local.path(track_id)
        if path:
            self.connect_folder(path, lambda: self.page.tell({"type": "connected", "song": track_id}))

    # ---- accounts

    def _send_listens(self):
        """What couldn't be sent before."""
        self.page.run(self.api.listens.send)

    def _account_lost(self, reason, music=False):
        """`music`: it is the one at YouTube Music."""
        if isinstance(self.get_visible_dialog(), Preferences):
            self.accounts_changed()
            self.say(reason)
        else:
            self.page.tell({"type": "toast", "text": reason, "account": "music" if music else "other"})

    def _show_accounts(self, music=False):
        dialog = Preferences(self)
        dialog.set_visible_page(dialog.accounts)
        if music:
            dialog.accounts.open_music(dialog)
        dialog.present(self)

    def accounts_changed(self):
        if isinstance(dialog := self.get_visible_dialog(), Preferences):
            dialog.accounts.refresh()

    # ---- backups, and starting anew

    def choose_backup_place(self):
        self._choose("save", tr("Save a backup"), lambda paths: self.save_backup(paths[0]), usual_folder("DOCUMENTS"),
                     initial_name=time.strftime("Musify backup %Y-%m-%d.json"))

    def choose_backup(self):
        self._choose("open", tr("Choose a backup"), lambda paths: self.restore_backup(paths[0]), usual_folder("DOCUMENTS"),
                     tr("Backups (JSON)"), [".json"])

    def save_backup(self, path):
        def work():
            try:
                self.shares.wait_for(path, lambda: pathlib.Path(path).write_text(written(self.api.library), encoding="utf-8"), SAVES_WITHIN)
                return tr("Your backup is saved")
            except OSError as problem:
                return tr("The backup could not be saved: {reason}", reason=problem.strerror)
        self.later(work, self.say)

    def choose_backup_folder(self, settled):
        """For those that make themselves. `settled` is called at the end, whatever came of it."""
        def use(paths):
            self.shares.keep(paths[0])

            def work():
                try:
                    self.api.backups.use(paths[0])
                except OSError as problem:
                    return tr("The backup could not be saved: {reason}", reason=problem.strerror)
            self.later(work, lambda problem: (problem and self.say(problem), settled()))
        self._choose("select_folder", tr("Choose a folder for backups"), use, usual_folder("DOCUMENTS"), given_up=settled)

    def restore_backup(self, path):
        def work():
            try:
                kept = self.api.read_file(path, lambda file: json.loads(pathlib.Path(file).read_text(encoding="utf-8")))
                added = self.api.library.restore(kept)
            except ApiError as problem:
                return str(problem)
            except ValueError as problem:
                return tr("That file isn't a Musify backup") if isinstance(problem, (json.JSONDecodeError, UnicodeError)) else str(problem)
            self._tell_soon({"type": "library"})
            came = listed(text for many, text in (
                (added["playlists"], plural(added["playlists"], "{n} playlist", "{n} playlists")),
                (added["liked"], plural(added["liked"], "{n} liked song", "{n} liked songs")),
                (added["saved"], plural(added["saved"], "{n} saved page", "{n} saved pages")),
                (added["plays"], plural(added["plays"], "{n} play", "{n} plays")),
                (added["episodes"], plural(added["episodes"], "{n} podcast episode", "{n} podcast episodes"))) if many)
            return tr("Added to your library: {things}", things=came) if came else tr("Everything in that backup is in your library already")
        self.later(work, self.say)

    def clear_history(self):
        self.api.call("clearHistory", [])
        self.page.tell({"type": "library"})

    def say(self, text):
        """A short message at the bottom of what is on screen."""
        dialog = self.get_visible_dialog()
        if isinstance(dialog, Preferences):
            dialog.say(text)
        else:
            self.page.tell({"type": "toast", "text": text})

    def later(self, work, done, queue=None):
        """Does slow work on the side; `done` hears what came of it, back in the window's own thread. For `queue` see `Api.queue`."""
        def run():
            result = work()
            GLib.idle_add(lambda: done(result) and False)
        self.page.run(run, queue)

    def _choose(self, way, title, chosen, folder=None, kind=None, endings=(), given_up=lambda: None, **more):
        """Asks for files with the desktop's own dialog. `way` is the method of it to use; `chosen` gets a list of paths."""
        dialog = Gtk.FileDialog(title=title, **more)
        if folder:
            dialog.set_initial_folder(Gio.File.new_for_path(folder))
        if kind:
            only = Gtk.FileFilter(name=kind)
            for ending in sorted(endings):
                only.add_suffix(ending[1:])
            filters = Gio.ListStore.new(Gtk.FileFilter)
            filters.append(only)
            dialog.set_filters(filters)

        def done(_dialog, result):
            try:
                files = getattr(dialog, f"{way}_finish")(result)
            except GLib.Error:  # closed without choosing
                return given_up()
            paths = [f.get_path() for f in (files if "multiple" in way else [files]) if f.get_path()]
            if paths:
                return chosen(paths)
            self.say(tr("Musify can only use files on this computer"))
            given_up()
        getattr(dialog, way)(self, None, done)

    def _load(self):
        self.amplifier.stop()
        self._show_large(False)
        self._show_asking(False)
        self._show_ground("")
        self.page.load(self.api.account.cookies())
        self.full_screen_changed(self._full)

    # ---- when something goes wrong with the web view

    def _revive(self, session):
        """YouTube's player hangs for good; a new web process picks the song up where it was."""
        self.api.call("saveSession", [session])
        self._revived_at = time.time() * 1000
        self.playing = True
        self._reviving = True
        self.page.view.terminate_web_process()

    def _crashed(self, _reason):
        self._resume = self.playing
        if not self._reviving:
            most, seconds = CRASHES
            now = time.monotonic()
            self._crashes = [at for at in self._crashes if now - at < seconds] + [now]
            if len(self._crashes) >= most:
                self._give_up()
                return
        self._reviving = False
        self._load()

    def _give_up(self):
        """Says so when the web view keeps ending. The usual suspect is the graphics driver."""
        self.api.relay.leave()
        self.api.lounge.leave()
        self.remote.close()
        simple = self.api.settings()["safeGraphics"]
        again = Gtk.Button(label=tr("Start again") if simple else tr("Start again with simpler graphics"), halign=Gtk.Align.CENTER,
                           css_classes=["pill", "suggested-action"])

        def start_again(_button):
            self.api.call("setSetting", ["safeGraphics", True])
            self.get_application().restart()
        again.connect("clicked", start_again)
        self._layout.set_content(Adw.StatusPage(
            icon_name="dialog-warning-symbolic", title=tr("Musify can't show its window"), child=again,
            description=tr("The part that draws it keeps stopping.") if simple else
                        tr("The part that draws it keeps stopping. That is often the graphics driver's doing, and simpler graphics help.")))

    # ---- looks

    def _setting_changed(self, key, value):
        if key == "theme":
            self._style.set_color_scheme(SCHEMES[value])
        elif key == "accent":
            self._show_colours()
        elif key == "sound":
            self.amplifier.use(value)
        if key in PAGE_FOLLOWS:
            self.page.tell({"type": "setting", "key": key, "value": value})
        return GLib.SOURCE_REMOVE

    def _keep_calm(self):
        """GTK has two settings for less motion, and the web view only goes by the newer one, which GTK has had since 4.22."""
        name = "gtk-interface-reduced-motion"
        if self._desktop.find_property(name):
            if self._desktop.props.gtk_enable_animations:
                self._desktop.reset_property(name)
            else:
                self._desktop.set_property(name, Gtk.ReducedMotion.REDUCE)

    def _looks(self):
        """The theme, and the accent of the desktop for when that is wanted."""
        dark = self._style.get_dark()
        theme = "dark" if dark else "light"
        return {"theme": theme, "desktop": from_desktop(self._style.get_accent_color().to_standalone_rgba(dark), theme)}

    def _show_colours(self):
        self.page.tell({"type": "theme", **self._dress()})

    def _dress(self):
        """Gives the parts that GNOME draws the colours of the page."""
        looks = self._looks()
        accent = ACCENTS.get(self.api.settings()["accent"])
        self._css.load_from_string(window_css(looks["theme"], accent[looks["theme"]] if accent else looks["desktop"], self._song_colour,
                                              self._style.get_high_contrast())
                                   + swatch_css(looks["theme"], looks["desktop"][0]))
        return looks

    def _show_ground(self, colour):
        """In the large view the title bar belongs to the page: it has the colour of the song, or "" for the usual one."""
        found = Gdk.RGBA()
        self._song_colour = found.to_string() if colour and found.parse(colour) else None
        self._dress()

    # ---- all of the screen: the large view without a title bar

    def full_screen_changed(self, on):
        self._full = on
        self.page.tell({"type": "fullScreen", "on": on})
        self._show_title_bar()

    @property
    def watched(self):
        """Whether someone may be watching a video or reading along: the large view is open, and to be seen."""
        return self._large and not self.is_suspended()

    def _show_large(self, on):
        self._large = on
        self._show_title_bar()
        self.on_view()

    def _show_title_bar(self):
        self._layout.set_reveal_top_bars(not (self._full and self._large))

    # ---- size, and closing

    def _restore_size(self):
        size = self.api.library.get("window") or {}
        self.set_default_size(size.get("width", 1360), size.get("height", 860))
        if size.get("maximized"):
            self.maximize()

    def keep_size(self):
        width, height = self.get_default_size()
        self.api.library.put("window", {"width": width, "height": height, "maximized": self.is_maximized()})

    def keep_session(self, done):
        """Has the interface save what is playing. `done` is called soon, whatever happens."""
        def finish():
            if self._after_saving is finish:
                self._after_saving = None
                done()
            return GLib.SOURCE_REMOVE
        self._after_saving = finish
        self.page.tell({"type": "save"})
        GLib.timeout_add(SAVING_TAKES_AT_MOST, finish)

    def _saved(self):
        if self._after_saving:
            self._after_saving()

    def quit(self):
        self._quitting = True
        self._closing()  # `close()` would only close a dialog that is open

    def _closing(self, _window=None):
        """Puts the window away while music plays, and otherwise ends it. True: GTK itself has nothing left to do."""
        if self._leaving:
            return True
        self.keep_size()
        if self.playing and not self._quitting and self.api.settings()["background"]:
            self.minimize()
            self._explain_background()
        else:
            self._leaving = True
            self.set_visible(False)  # at once; what is still to be saved needs no window
            self.keep_session(self.on_end)
        return True

    def _explain_background(self):
        """Once, because the music goes on although the window is gone."""
        if self.api.library.get("explained.background"):
            return
        self.api.library.put("explained.background", True)
        message = Gio.Notification.new(tr("Musify keeps playing"))
        message.set_body(tr("Click to bring the window back."))
        message.set_default_action("app.show")
        self.get_application().send_notification("background", message)

    def let_go(self):
        """Ends the music and saves the last changes."""
        for watch in self._watching:
            self._style.disconnect(watch)
        self._desktop.disconnect(self._animated)
        for watch in self._network_back:
            self._network.disconnect(watch)
        if self._settling:
            GLib.source_remove(self._settling)
        GLib.source_remove(self._each_hour)
        GLib.source_remove(self._tidying)
        self.amplifier.close()
        self.api.discord.close()
        self.api.relay.leave()
        self.api.lounge.leave()
        self.remote.close()
        self.keeper.close()
        self.page.close()

    def destroy(self):
        self.let_go()
        super().destroy()
