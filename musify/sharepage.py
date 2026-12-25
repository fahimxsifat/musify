# SPDX-License-Identifier: MIT
"""The page of the preferences where a music folder on another computer is added. See shares.py."""

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .forms import Form  # noqa: E402
from .words import tr  # noqa: E402

AGAIN = 3  # seconds until the next look for them


class SharePage(Form):
    def __init__(self, window, preferences):
        super().__init__(window, preferences, tr("Folder on the network"))
        self._group.set_description(tr("Music on a NAS, on a server or in a cloud. It stays there, and Musify plays it from there."))
        self._address = self._field(tr("Address"))
        self._group.add(Gtk.Label(label=tr("For example smb://nas/music, davs://cloud.example.com/music or sftp://ann@server/music"), wrap=True, xalign=0,
                                  margin_top=12, margin_start=12, margin_end=12, css_classes=["dim-label", "caption"]))
        self._computers = []  # that announce themselves in the network
        self._chosen = False  # whether the listener has chosen one, or typed an address
        self._choices = None  # the computers, or else the folders of the chosen one
        self._again = None
        preferences.on(self, "map", lambda _page: self._look())
        preferences.on(self, "unmap", lambda _page: self._stop_looking())
        self._show()

    # ---- computers show up one after the other, as they answer

    def _look(self):
        self._again = None
        self._window.shares.computers(self._found)
        return GLib.SOURCE_REMOVE

    def _found(self, computers):
        if computers != self._computers:
            self._computers = computers
            if not self._chosen:
                self._offer_computers()
        if self.get_mapped() and not self._again:
            self._again = GLib.timeout_add(round(AGAIN * 1000), self._look)

    def _stop_looking(self):
        if self._again:
            GLib.source_remove(self._again)
            self._again = None

    def _offer_computers(self):
        self._chosen = False
        self._offer(tr("Computers in your network"), self._computers, "go-next-symbolic")

    # ---- adding a folder

    def _begin(self):
        self._add(self._address.get_text())

    def _add(self, address):
        self._chosen = True
        self._show(tr("Connecting…"))
        self._offer()
        self._window.add_share(address, self._came)

    def _came(self, folder, problem):
        """It was added, or there is something wrong. A listener who has closed the question for the password knows that already."""
        self._show()
        if folder:
            self._leave()
            self._window.say(tr("Added {name}", name=self._window.shares.name_of(folder)))
        elif problem.folders:
            self._offer(str(problem), problem.folders, "list-add-symbolic")
            if self._computers:
                back = Gtk.Button(label=tr("Other computers"), valign=Gtk.Align.CENTER, css_classes=["flat"])
                self._preferences.on(back, "clicked", lambda _button: self._offer_computers())
                self._choices.set_header_suffix(back)
        else:
            self._offer_computers()
            if str(problem):
                self._window.say(str(problem))

    def _offer(self, title="", choices=(), picture=""):
        """Things to choose from: (name, address)."""
        def choose(address):
            self._address.set_text(address)
            self._add(address)
        if self._choices:
            self._page.remove(self._choices)
        self._choices = Adw.PreferencesGroup(title=title) if choices else None
        for name, address in choices:
            row = Adw.ActionRow(title=name, use_markup=False, activatable=True)
            row.add_suffix(Gtk.Image(icon_name=picture))
            self._preferences.on(row, "activated", lambda _row, address=address: choose(address))
            self._choices.add(row)
        if self._choices:
            self._page.add(self._choices)
