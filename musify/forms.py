# SPDX-License-Identifier: MIT
"""A page of the preferences with something to fill in."""

import weakref

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gtk  # noqa: E402

from .words import tr  # noqa: E402


class Form(Adw.NavigationPage):
    """Its button says "Connect", and calls `_begin`."""

    def __init__(self, window, preferences, title):
        super().__init__(title=title)
        self._window = window
        self._preferences = weakref.proxy(preferences)  # which have this form. If it had them too, neither would ever go
        self._left = False  # the listener went back
        preferences.on(self, "hiding", lambda _page: setattr(self, "_left", True))
        self._needed = []  # fields that can't be left empty
        self._group = Adw.PreferencesGroup()
        self._button = Gtk.Button(halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
        preferences.on(self._button, "clicked", lambda _button: self._begin())
        self._spinner = Adw.Spinner(halign=Gtk.Align.CENTER, height_request=24)
        below = Adw.PreferencesGroup()
        for part in (self._button, self._spinner):
            below.add(part)
        self._page = Adw.PreferencesPage()
        self._page.add(self._group)
        self._page.add(below)
        view = Adw.ToolbarView(content=self._page)
        view.add_top_bar(Adw.HeaderBar())
        self.set_child(view)

    def _link(self, title, subtitle, address):
        row = Adw.ActionRow(title=title, subtitle=subtitle, activatable=True)
        row.add_suffix(Gtk.Image(icon_name="adw-external-link-symbolic"))
        self._preferences.on(row, "activated", lambda _row: self._window.open_link(address))
        self._group.add(row)

    def _field(self, title, kind=Adw.EntryRow, needed=True):
        row = kind(title=title)
        self._preferences.on(row, "changed", lambda _row: self._show())
        self._preferences.on(row, "entry-activated", lambda _row: self._button.get_sensitive() and self._begin())
        self._group.add(row)
        if needed:
            self._needed.append(row)
        return row

    def _show(self, busy=None):
        """`busy` says what it is waiting for."""
        self._button.set_label(busy or tr("Connect"))
        self._button.set_sensitive(not busy and all(row.get_text().strip() for row in self._needed))
        self._spinner.set_visible(bool(busy))
        self._group.set_sensitive(not busy)

    def _leave(self):
        """Back to the page before it, unless the listener has gone there already."""
        if self.get_mapped() and not self._left:
            self._preferences.pop_subpage()
