# SPDX-License-Identifier: MIT
"""Connects the player with the rest of the desktop: media controls, notifications, and staying awake."""

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, Gtk  # noqa: E402

from .words import dotted, isolated, listed, tr  # noqa: E402

NOTIFICATION = "song"


def announcement(track):
    """A song in two lines, for a notification."""
    return track["title"], dotted(listed(isolated(a["name"]) for a in track.get("artists") or []), (track.get("album") or {}).get("name"))


class Desktop:
    """`controls` is the player's MPRIS side. `later(work, done)` does slow work and hands over what came of it."""

    def __init__(self, app, window, controls, find_cover, later, settings):
        self._app = app
        self._window = window
        self._controls = controls
        self._find_cover = find_cover
        self._later = later
        self._settings = settings
        self._state = {"track": None, "status": "idle"}
        self._song = None  # the id of the song that the next three are about
        self._cover = None
        self._looking = False
        self._announced = False
        self._awake = {}  # what may not go to sleep now, with the desktop's receipt for that
        window.on_state = self.show
        window.on_view = self._stay_awake
        window.connect("notify::is-active", lambda *_: window.is_active() and app.withdraw_notification(NOTIFICATION))

    def show(self, state):
        track = state["track"]
        song = track and track["id"]
        self._state = state
        if song != self._song:
            self._song, self._cover, self._looking, self._announced = song, None, bool(song), False
            if song:
                self._later(lambda: self._find_cover(track), lambda path: self._found(song, path))
        self._controls.update({**state, "art": self._cover and self._cover.as_uri()})
        self._stay_awake()
        if not self._looking:
            self._announce()

    def _found(self, song, path):
        if song == self._song:
            self._cover, self._looking = path, False
            self.show(self._state)

    def _announce(self):
        if self._announced or self._state["status"] != "playing":
            return
        self._announced = True
        if self._window.is_active() or not self._settings()["notifications"]:
            return
        title, body = announcement(self._state["track"])
        message = Gio.Notification.new(title)
        message.set_body(body)
        message.set_priority(Gio.NotificationPriority.LOW)
        message.set_default_action("app.show")
        if self._state.get("canNext"):
            message.add_button(tr("Next"), "app.next")
        if self._cover:
            message.set_icon(Gio.FileIcon.new(Gio.File.new_for_path(str(self._cover))))
        self._app.send_notification(NOTIFICATION, message)

    def _stay_awake(self):
        """The computer doesn't fall asleep in the middle of a song. The screen may go dark, unless someone watches."""
        playing = self._state["status"] in ("playing", "loading")
        for what, wanted in ((Gtk.ApplicationInhibitFlags.SUSPEND, playing), (Gtk.ApplicationInhibitFlags.IDLE, playing and self._window.watched)):
            if wanted and what not in self._awake:
                self._awake[what] = self._app.inhibit(self._window, what, tr("Music is playing"))
            elif not wanted and (receipt := self._awake.pop(what, 0)):
                self._app.uninhibit(receipt)
