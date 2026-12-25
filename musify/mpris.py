# SPDX-License-Identifier: MIT
"""Media keys, the lock screen and the desktop's media controls (the MPRIS standard)."""

import re
import time

from gi.repository import Gio, GLib

PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
SECOND = 1_000_000
SLOWEST, FASTEST = 0.5, 2.0  # as in player.js

INTERFACES = """
<node>
  <interface name="org.mpris.MediaPlayer2">
    <method name="Raise"/>
    <method name="Quit"/>
    <property name="CanQuit" type="b" access="read"/>
    <property name="CanRaise" type="b" access="read"/>
    <property name="HasTrackList" type="b" access="read"/>
    <property name="Identity" type="s" access="read"/>
    <property name="DesktopEntry" type="s" access="read"/>
    <property name="SupportedUriSchemes" type="as" access="read"/>
    <property name="SupportedMimeTypes" type="as" access="read"/>
  </interface>
  <interface name="org.mpris.MediaPlayer2.Player">
    <method name="Next"/>
    <method name="Previous"/>
    <method name="Pause"/>
    <method name="PlayPause"/>
    <method name="Stop"/>
    <method name="Play"/>
    <method name="Seek"><arg direction="in" name="Offset" type="x"/></method>
    <method name="SetPosition">
      <arg direction="in" name="TrackId" type="o"/><arg direction="in" name="Position" type="x"/>
    </method>
    <method name="OpenUri"><arg direction="in" name="Uri" type="s"/></method>
    <signal name="Seeked"><arg name="Position" type="x"/></signal>
    <property name="PlaybackStatus" type="s" access="read"/>
    <property name="LoopStatus" type="s" access="readwrite"/>
    <property name="Rate" type="d" access="readwrite"/>
    <property name="Shuffle" type="b" access="readwrite"/>
    <property name="Metadata" type="a{sv}" access="read"/>
    <property name="Volume" type="d" access="readwrite"/>
    <property name="Position" type="x" access="read"/>
    <property name="MinimumRate" type="d" access="read"/>
    <property name="MaximumRate" type="d" access="read"/>
    <property name="CanGoNext" type="b" access="read"/>
    <property name="CanGoPrevious" type="b" access="read"/>
    <property name="CanPlay" type="b" access="read"/>
    <property name="CanPause" type="b" access="read"/>
    <property name="CanSeek" type="b" access="read"/>
    <property name="CanControl" type="b" access="read"/>
  </interface>
</node>
"""

STATUS = {"playing": "Playing", "loading": "Playing", "paused": "Paused"}
LOOP = {"off": "None", "one": "Track", "all": "Playlist"}
KEYS = {"Next": "next", "Previous": "previous", "Pause": "pause", "Stop": "pause", "Play": "play", "PlayPause": "toggle"}


class Mpris:
    """`command(name, value)` hears what was asked for: next, toggle, seek, volume, raise, quit..."""

    def __init__(self, bus, app_id, command):
        self._bus = bus
        self._app_id = app_id
        self._command = command
        self._state = {}
        self._heard_at = time.monotonic()
        self._told = {}
        node = Gio.DBusNodeInfo.new_for_xml(INTERFACES)
        self._registered = [
            bus.register_object(PATH, info, self._called, self._read, self._changed_by_desktop) for info in node.interfaces
        ]
        self._name = Gio.bus_own_name_on_connection(bus, f"{ROOT}.musify", Gio.BusNameOwnerFlags.NONE, None, None)

    def close(self):
        Gio.bus_unown_name(self._name)
        for registration in self._registered:
            self._bus.unregister_object(registration)

    # ---- what the player tells the desktop

    def update(self, state):
        expected = self._position()
        same_song = self._track_path() == self._track_path(state.get("track"))
        self._state = {**self._state, **state}
        self._heard_at = time.monotonic()
        now = {name: self._value(name) for name in (
            "PlaybackStatus", "LoopStatus", "Shuffle", "Metadata", "Volume", "CanGoNext", "CanGoPrevious",
            "CanPlay", "CanPause", "CanSeek", "Rate")}
        changed = {k: v for k, v in now.items() if k not in self._told or not self._told[k].equal(v)}
        self._told = now
        if changed:
            self._bus.emit_signal(None, PATH, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                  GLib.Variant("(sa{sv}as)", (PLAYER, changed, [])))
        if same_song and abs(self._position() - expected) > 1.5 * SECOND:
            self._bus.emit_signal(None, PATH, PLAYER, "Seeked", GLib.Variant("(x)", (self._position(),)))

    def _position(self):
        """Where the song is now, in microseconds, counting on from the last report."""
        pos = self._state.get("pos") or 0
        if self._state.get("status") == "playing":
            pos += (time.monotonic() - self._heard_at) * self._speed
        length = (self._state.get("track") or {}).get("duration") or 0
        return int((min(pos, length) if length else pos) * SECOND)

    @property
    def _speed(self):
        return float(self._state.get("speed", 1))

    def _track_path(self, track=...):
        track = self._state.get("track") if track is ... else track
        if not track:
            return "/org/mpris/MediaPlayer2/TrackList/NoTrack"
        safe = re.sub(r"[^A-Za-z0-9]", lambda m: f"_{ord(m.group()):x}", track["id"])
        return f"/{self._app_id.replace('.', '/')}/track/{safe}"

    def _metadata(self):
        track = self._state.get("track")
        data = {"mpris:trackid": GLib.Variant("o", self._track_path())}
        if track:
            data["xesam:title"] = GLib.Variant("s", track.get("title") or "")
            data["xesam:artist"] = GLib.Variant("as", [a["name"] for a in track.get("artists") or []])
            if track.get("album"):
                data["xesam:album"] = GLib.Variant("s", track["album"]["name"])
            if track.get("duration"):
                data["mpris:length"] = GLib.Variant("x", int(track["duration"] * SECOND))
            if self._state.get("art"):
                data["mpris:artUrl"] = GLib.Variant("s", self._state["art"])
        return GLib.Variant("a{sv}", data)

    def _value(self, name):
        state, has_song = self._state, bool(self._state.get("track"))
        values = {
            "CanQuit": ("b", True), "CanRaise": ("b", True), "HasTrackList": ("b", False), "Identity": ("s", "Musify"),
            "DesktopEntry": ("s", self._app_id), "SupportedUriSchemes": ("as", []), "SupportedMimeTypes": ("as", []),
            "PlaybackStatus": ("s", STATUS.get(state.get("status"), "Stopped") if has_song else "Stopped"),
            "LoopStatus": ("s", LOOP.get(state.get("repeat"), "None")), "Rate": ("d", self._speed),
            "Shuffle": ("b", bool(state.get("shuffle"))), "Volume": ("d", float(state.get("volume", 1.0))),
            "Position": ("x", self._position()), "MinimumRate": ("d", SLOWEST), "MaximumRate": ("d", FASTEST),
            "CanGoNext": ("b", bool(state.get("canNext"))), "CanGoPrevious": ("b", bool(state.get("canPrevious"))),
            "CanPlay": ("b", has_song), "CanPause": ("b", has_song), "CanSeek": ("b", has_song), "CanControl": ("b", True),
        }
        return self._metadata() if name == "Metadata" else GLib.Variant(*values[name])

    # ---- what the desktop asks of the player

    def _read(self, _bus, _sender, _path, _interface, name):
        return self._value(name)

    def _changed_by_desktop(self, _bus, _sender, _path, _interface, name, value):
        value = value.unpack()
        if name == "Volume":
            self._command("volume", max(0.0, min(1.0, value)))
        elif name == "Rate":
            if value:
                self._command("speed", max(SLOWEST, min(FASTEST, value)))
            else:  # that is how the standard has it
                self._command("pause")
        elif name == "Shuffle":
            self._command("shuffle", value)
        elif name == "LoopStatus":
            self._command("repeat", next((k for k, v in LOOP.items() if v == value), "off"))
        return True

    def _called(self, _bus, _sender, _path, _interface, method, arguments, call):
        if method in KEYS:
            self._command(KEYS[method])
        elif method == "Seek":
            self._command("seek", max(0, self._position() + arguments.unpack()[0]) / SECOND)
        elif method == "SetPosition":
            track, position = arguments.unpack()
            if track == self._track_path():
                self._command("seek", position / SECOND)
        elif method in ("Raise", "Quit"):
            self._command(method.lower())
        call.return_value(None)
