# SPDX-License-Identifier: MIT
"""GNOME's own dialogs: preferences, the list of shortcuts, and what the app is."""

import platform
import re
import urllib.parse

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, Gio, GLib, Gtk, WebKit  # noqa: E402

from . import __version__, words  # noqa: E402
from .accounts import Accounts  # noqa: E402
from .backups import no_backup  # noqa: E402
from .countries import COUNTRIES  # noqa: E402
from .relay import SERVICE, RelayError, address  # noqa: E402
from .sharepage import SharePage  # noqa: E402
from .shortcuts import sections  # noqa: E402
from .words import tr  # noqa: E402

HOME = "https://github.com/fahimxsifat/musify"
LUCIDE = """Copyright (c) Lucide Icons and Contributors 2026. Portions of Lucide come from Feather (MIT),
Copyright (c) 2013-present Cole Bemis.

Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is
hereby granted, provided that the above copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE
INCLUDING ALL IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE
FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES WHATSOEVER RESULTING FROM
LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION,
ARISING OUT OF OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE."""
ZERO = '<a href="https://creativecommons.org/publicdomain/zero/1.0/">CC0</a>'
SHARE_ALIKE = '<a href="https://creativecommons.org/licenses/by-nc-sa/3.0/">CC BY-NC-SA 3.0</a>'


def themes():
    return {"light": tr("Light"), "dark": tr("Dark"), "system": tr("Same as the desktop")}


def accent_names():
    return {"ember": tr("Ember"), "gold": tr("Gold"), "moss": tr("Moss"), "sky": tr("Sky"), "plum": tr("Plum"), "rose": tr("Rose"),
            "system": tr("Same as the desktop")}


class Preferences(Adw.PreferencesDialog):
    def __init__(self, window):
        super().__init__(title=tr("Preferences"), search_enabled=True)
        self._window = window
        self._settings = window.api.settings()
        self._folder_rows = []
        self._said = None
        self._ties = []
        self._closed = False
        self.connect("closed", lambda _dialog: self._let_go())
        self.accounts = Accounts(window, self)
        self.music = self._music()
        for page in (self._general(), self.music, self.accounts):
            self.add(page)

    def on(self, widget, signal, run):
        """Connects them until the dialog is closed. For ever would mean that the dialog stays in memory: it has the widget, and
        `run` has the dialog."""
        tie = widget.connect(signal, run)
        self._ties.append((widget, tie))
        return tie

    def _let_go(self):
        self._closed = True
        for widget, tie in self._ties:
            widget.disconnect(tie)
        self._ties.clear()

    def say(self, text):
        """A new message takes the place of the one before, which would keep it waiting for five seconds."""
        if self._said:
            self._said.dismiss()
        self._said = Adw.Toast(title=text, use_markup=False)
        self.add_toast(self._said)

    def _set(self, key, value):
        self._window.api.call("setSetting", [key, value])

    def _switch(self, key, title, subtitle):
        row = Adw.SwitchRow(title=title, subtitle=subtitle, active=self._settings[key])
        self.on(row, "notify::active", lambda *_: self._set(key, row.get_active()))
        return row

    @staticmethod
    def _group(title, *rows, **more):
        group = Adw.PreferencesGroup(title=title, **more)
        for row in rows:
            group.add(row)
        return group

    # ---- the app itself

    def _general(self):
        page = Adw.PreferencesPage(title=tr("General"), icon_name="preferences-other-symbolic")
        page.add(self._group(
            tr("Playing"),
            self._sound(),
            self._switch("autoplay", tr("Keep playing similar songs"), tr("When your music ends, songs like it follow")),
            self._switch("background", tr("Keep playing when the window is closed"), tr("The window is minimized; Ctrl+Q quits")),
            self._switch("notifications", tr("Announce new songs"), tr("With a notification, while you use other apps"))))
        page.add(self._group(tr("Looks and language"), self._theme(), self._accents(), *self._language()))
        page.add(self._group(
            tr("Listening together"), self._service(),
            description=tr("Your computers tell each other what plays. That is encrypted, and {service} passes it on, or a service like it of your own.",
                           service=SERVICE)))
        page.add(self._group(
            tr("If something looks wrong"),
            self._switch("safeGraphics", tr("Simpler graphics"), tr("For a window that stays empty or flickers; takes effect at the next start"))))
        return page

    def _sound(self):
        """The way to the tab, for those who look for an equaliser here."""
        def show():
            self.close()
            self._window.page.tell({"type": "sound"})
        ready = self._window.lookup_action("sound").get_enabled()
        row = self._action(tr("Equalizer and sound"), tr("Also speed, fading between songs, and where the music plays") if ready else
                           tr("Play a song first, to hear what you change"), show)
        row.set_sensitive(ready)
        return row

    def _service(self):
        """The message service that parties use which are started here. Whoever joins one has it in the code."""
        row = Adw.EntryRow(title=tr("Another service than {service} (optional)", service=SERVICE), text=self._settings["partyServer"], show_apply_button=True)

        def use(_row):
            server = re.sub(r"^https?://|/+$", "", row.get_text().strip().lower())
            try:
                if server:
                    address(server)
            except RelayError as problem:
                row.add_css_class("error")
                self.say(str(problem))
                return
            row.remove_css_class("error")
            row.set_text(server)
            self._set("partyServer", server if server != SERVICE else "")
        self.on(row, "apply", use)
        return row

    def _theme(self):
        names = themes()
        row = Adw.ComboRow(title=tr("Appearance"), model=Gtk.StringList.new(list(names.values())), selected=list(names).index(self._settings["theme"]))
        self.on(row, "notify::selected", lambda *_: self._set("theme", list(names)[row.get_selected()]))
        return row

    def _accents(self):
        row = Adw.ActionRow(title=tr("Accent color"))
        first = None
        for key, name in accent_names().items():
            swatch = Gtk.ToggleButton(css_classes=["swatch", key], tooltip_text=name, valign=Gtk.Align.CENTER, group=first)
            if key == "system":
                swatch.set_child(Gtk.Image(icon_name="computer-symbolic", pixel_size=14))
            swatch.update_property([Gtk.AccessibleProperty.LABEL], [name])
            first = first or swatch
            swatch.set_active(key == self._settings["accent"])
            self.on(swatch, "toggled", lambda button, key=key: button.get_active() and self._set("accent", key))
            row.add_suffix(swatch)
        return row

    def _language(self):
        """What Musify speaks. Everything that can be seen would have to be said again, so that takes a new start."""
        codes = ["", *words.LANGUAGES]
        row = Adw.ComboRow(title=tr("Language"), model=Gtk.StringList.new([tr("Same as the desktop"), *words.LANGUAGES.values()]),
                           selected=codes.index(self._settings["language"]))
        hint = Adw.ActionRow(title=tr("Musify has to start again for that"), visible=False)
        again = Gtk.Button(label=tr("Start again"), valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
        hint.add_suffix(again)

        def choose(*_):
            code = codes[row.get_selected()]
            self._set("language", code)
            hint.set_visible(words.would_speak(code) != words.spoken()["code"])
        self.on(row, "notify::selected", choose)
        self.on(again, "clicked", lambda _button: self._window.get_application().restart())
        return row, hint

    # ---- music and the library

    def _music(self):
        page = Adw.PreferencesPage(title=tr("Music"), name="music", icon_name="folder-music-symbolic")
        ways, menu = Gio.SimpleActionGroup(), Gio.Menu()
        for name, label, run in (("here", tr("On This Computer…"), self._window.choose_folders), ("there", tr("On the Network…"), self.add_share)):
            way = Gio.SimpleAction(name=name)
            self.on(way, "activate", lambda _way, _value, run=run: run())
            ways.add_action(way)
            menu.append(label, f"folders.{name}")
        self.insert_action_group("folders", ways)
        add = Gtk.MenuButton(icon_name="list-add-symbolic", tooltip_text=tr("Add a folder"), css_classes=["flat"], menu_model=menu)
        self._folders = self._group(tr("Music folders"), description=tr("Musify looks for music files in these folders."), header_suffix=add)
        self.show_folders()
        page.add(self._folders)
        page.add(self._group(tr("From YouTube Music"), self._country()))
        room = self._window.api.translator.room()
        if room:
            page.add(self._languages(room))
        page.add(self._group(
            tr("What you played"),
            self._switch("genres", tr("Genres in your replay"), tr("MusicBrainz is asked about the artists you play most")),
            self._action(tr("Clear listening history"), tr("Your replay, stations and shortcuts begin anew"), self._ask_to_clear)))
        page.add(self._group(
            tr("Backups"),
            self._backups(),
            self._action(tr("Save a backup"), tr("Your library, and what you played"), self._window.choose_backup_place),
            self._action(tr("Put a backup back"), tr("Adds what is in it to your library"), self._window.choose_backup)))
        return page

    def _backups(self):
        """The switch for those that make themselves. The folder can be on another computer that has to be connected first."""
        backups, shares = self._window.api.backups, self._window.shares
        row = Adw.SwitchRow(title=tr("Back up automatically"), use_markup=False)
        again = Gtk.Button(label=tr("Connect"), valign=Gtk.Align.CENTER)
        row.add_suffix(again)

        def show():
            if self._closed:
                return
            folder, late = backups.folder, backups.behind > 1
            name = shares.name_of(folder) if folder else None
            row.set_subtitle(no_backup(backups.behind, name) if late else tr("Once a day, into {folder}", folder=name) if name else tr("Once a day, into a folder you choose"))
            again.set_visible(late and bool(shares.holding(folder)))
            with row.handler_block(switched):
                row.set_active(bool(folder))

        def keep_up():
            self._window.later(backups.keep_up, lambda _days: show())

        def switch(*_):
            if row.get_active():
                self._window.choose_backup_folder(show)
            else:
                backups.stop()
                show()
        switched = self.on(row, "notify::active", switch)
        self.on(again, "clicked", lambda _button: self._window.connect_folder(backups.folder, keep_up))
        show()
        keep_up()  # perhaps the disk is there again
        return row

    def _action(self, title, subtitle, run):
        row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True)
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        self.on(row, "activated", lambda _row: run())
        return row

    def add_share(self):
        """The page for a folder on another computer."""
        self.push_subpage(SharePage(self._window, self))

    def show_folders(self):
        for row in self._folder_rows:
            self._folders.remove(row)
        self._folder_rows = []
        shares, unreachable = self._window.shares, {each["folder"]: each for each in self._window.api.away}
        for folder in self._window.api.call("folders", []):
            row = Adw.ActionRow(title=shares.name_of(folder), use_markup=False)
            if problem := unreachable.get(folder):
                row.set_subtitle(tr("Not connected. {reason}", reason=problem["text"]))
                again = Gtk.Button(label=tr("Connect"), valign=Gtk.Align.CENTER)
                self.on(again, "clicked", lambda button, folder=folder: button.set_sensitive(False) or self._window.connect_folder(folder))
                row.add_suffix(again)
            elif shares.address_of(folder):
                row.set_subtitle(urllib.parse.unquote(shares.address_of(folder)))
            away = Gtk.Button(icon_name="user-trash-symbolic", tooltip_text=tr("Stop looking in {folder}", folder=folder), valign=Gtk.Align.CENTER, css_classes=["flat"])
            self.on(away, "clicked", lambda _button, folder=folder: self._window.remove_folder(folder))
            row.add_suffix(away)
            self._folder_rows.append(row)
        if not self._folder_rows:
            self._folder_rows.append(Adw.ActionRow(title=tr("No folders"), css_classes=["dim-label"]))
        for row in self._folder_rows:
            self._folders.add(row)

    def _languages(self, room):
        row = Adw.ActionRow(title=tr("Languages for translating lyrics"), subtitle=tr("They take {size} on this computer", size=words.megabytes(room)))
        group = self._group(tr("Lyrics"), row)

        def remove(button):
            button.set_sensitive(False)
            self._window.later(self._window.api.translator.clear, lambda _done: group.set_visible(False) or group.remove(row))
        away = Gtk.Button(label=tr("Remove"), valign=Gtk.Align.CENTER)
        self.on(away, "clicked", remove)
        row.add_suffix(away)
        return group

    def _country(self):
        names = {words.country(code): code for code in COUNTRIES}
        codes = ["", *(names[name] for name in words.in_order(names))]
        row = Adw.ComboRow(title=tr("Country"), subtitle=tr("For the start page, new releases and charts"), enable_search=True,
                           model=Gtk.StringList.new([tr("Where you are"), *words.in_order(names)]),
                           expression=Gtk.PropertyExpression.new(Gtk.StringObject, None, "string"),
                           search_match_mode=Gtk.StringFilterMatchMode.SUBSTRING, selected=codes.index(self._settings["region"]))
        self.on(row, "notify::selected", lambda *_: self._set("region", codes[row.get_selected()]))
        return row

    def _ask_to_clear(self):
        question = Adw.AlertDialog(heading=tr("Clear your listening history?"),
                                   body=tr("Your replay, and the stations and shortcuts on the start page, are based on it and will begin anew. "
                                        "How far you got in podcasts will be forgotten too."))
        question.add_response("cancel", tr("Cancel"))
        question.add_response("clear", tr("Clear"))
        question.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        question.set_default_response("cancel")
        question.set_close_response("cancel")
        question.connect("response", lambda _question, answer: answer == "clear" and self._window.clear_history())
        question.present(self)


def show_shortcuts(window):
    dialog = Adw.ShortcutsDialog()
    for title, shortcuts in sections():
        section = Adw.ShortcutsSection(title=title)
        for name, keys, _ in shortcuts:
            section.add(Adw.ShortcutsItem(title=name, accelerator=keys))
        dialog.add(section)
    dialog.present(window)


def _system():
    """What a report about a problem should mention."""
    try:
        name = platform.freedesktop_os_release()["PRETTY_NAME"]
    except (OSError, KeyError):
        name = "unknown system"

    def version(module):
        return ".".join(str(getattr(module, f"{part}_VERSION")) for part in ("MAJOR", "MINOR", "MICRO"))
    return "\n".join([
        f"Musify {__version__}", name, f"WebKitGTK {version(WebKit)}", f"GTK {version(Gtk)}", f"libadwaita {version(Adw)}",
        f"Python {platform.python_version()}", f"Session: {GLib.getenv('XDG_SESSION_TYPE') or 'unknown'}, {GLib.getenv('XDG_CURRENT_DESKTOP') or 'unknown'}",
    ])


def show_about(window, icon):
    dialog = Adw.AboutDialog(
        application_name="Musify", application_icon=icon, version=__version__, license_type=Gtk.License.MIT_X11,
        website=HOME, issue_url=f"{HOME}/issues",
        copyright=tr("© 2026 The Musify contributors"), debug_info=_system(), debug_info_filename="musify.txt",
        comments=tr("Search, playlists, lyrics and your own music files in one place.\n\n"
                 "Songs play in YouTube's own player, and the catalogue is that of YouTube Music. Musify is not made by, "
                 "or connected with, YouTube or Google.\n\n"
                 "Your library, history and settings stay on this computer. What you listen to is only shared if you connect Last.fm, "
                 "ListenBrainz, Discord or your account at YouTube Music, and with those you listen together with. "
                 "Nothing that YouTube stores is kept when Musify is closed."))
    dialog.add_link(tr("YouTube's Terms of Service"), "https://www.youtube.com/t/terms")
    dialog.add_link(tr("Google's Privacy Policy"), "https://policies.google.com/privacy")
    dialog.add_link(tr("LRCLIB, where the lyrics come from"), "https://lrclib.net")
    dialog.add_link(tr("MusicBrainz, where the genres come from"), "https://musicbrainz.org")
    dialog.add_legal_section(tr("Lucide icons"), None, Gtk.License.CUSTOM, GLib.markup_escape_text(LUCIDE))
    dialog.add_legal_section(tr("Bergamot, which translates lyrics"), tr("© The Bergamot project. The languages are Mozilla's."), Gtk.License.MPL_2_0)
    dialog.add_legal_section(tr("MusicBrainz, which knows the genres"), None, Gtk.License.CUSTOM, tr(
        "The list of genres is in the public domain ({zero}). Which genres an artist has was decided by the listeners at MusicBrainz, and is under the license {license}.",
        zero=ZERO, license=SHARE_ALIKE))
    dialog.present(window)
