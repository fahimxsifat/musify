"""A real GNOME desktop without a monitor, and hands on its mouse and keyboard.

Run it inside a session bus of its own: dbus-run-session -- python3 -m pytest tests/gnome
Set MUSIFY=/usr/bin/musify to try the installed program instead of this folder.
"""

import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import threading
import time

import gi

gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
APP = "app.musify.Musify"
NOWHERE = "http://127.0.0.1:9"  # these tests do without the internet
PATIENCE = 20  # seconds
CODES = {"next": 163, "play or pause": 164, "previous": 165, "stop": 166, "super": 125}  # as a keyboard sends them
NAMES = {" ": "space", "/": "slash", ".": "period", "-": "minus", "_": "underscore"}
HAND = """(() => {
  const {Clutter} = imports.gi;
  const backend = Clutter.get_default_backend ? Clutter.get_default_backend() : global.stage.get_context().get_backend();
  const seat = backend.get_default_seat();
  globalThis.hand = {mouse: seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE), keys: seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE)};
})()"""


def until(check, what, seconds=PATIENCE):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(0.05)
    raise AssertionError(f"waited for {what}")


class Desktop:
    def __init__(self, folder):
        self.home = folder / "home"
        self.log = folder / "shell.log"
        self.started = []
        run, share = folder / "run", folder / "share"
        for place in (self.home / "Music", run, share):
            place.mkdir(parents=True)
        run.chmod(0o700)
        for name in ("DISPLAY", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"):
            os.environ.pop(name, None)
        os.environ.update(
            HOME=str(self.home), XDG_RUNTIME_DIR=str(run), XDG_CONFIG_HOME=str(self.home / ".config"), GSETTINGS_BACKEND="keyfile",
            XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="wayland", LIBGL_ALWAYS_SOFTWARE="1", WAYLAND_DISPLAY="wayland-musify",
            https_proxy=NOWHERE, http_proxy=NOWHERE, HTTPS_PROXY=NOWHERE, HTTP_PROXY=NOWHERE, no_proxy="", NO_PROXY="")
        self.command = os.environ.get("MUSIFY") or self._install(share)
        subprocess.run(["dbus-update-activation-environment", "--all"], check=True)
        self.start("pipewire")
        until(lambda: (run / "pipewire-0").exists(), "the sound server")
        self.start("wireplumber")
        self.start("pipewire-pulse")
        self.setting("org.gnome.shell", "welcome-dialog-last-shown-version", "99")
        self.setting("org.gnome.desktop.interface", "enable-hot-corners", "false")
        self.setting("org.gnome.desktop.interface", "enable-animations", "false")
        self.start("gnome-shell", "--headless", "--unsafe-mode", "--no-x11", "--wayland-display=wayland-musify", "--virtual-monitor", "1440x900")
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        until(lambda: self._up("Main.layoutManager._startingUp === false"), "the desktop to start", 60)
        until(lambda: self._up("Main.overview.hide(), Main.overview.visible === false"), "an empty desktop")
        self.start("/usr/libexec/gsd-media-keys")
        until(lambda: self.js("Main.shellDBusService._grabbedAccelerators.size") > 10, "the media keys")
        self.js(HAND)
        self.move(700, 500)
        until(lambda: self._sound(), "a sound output")

    def _install(self, share):
        """Puts this folder where a package would, for this desktop only."""
        command = share.parent / "musify"
        command.write_text(f'#!/bin/sh\nPYTHONPATH={ROOT} exec {sys.executable} -W ignore::DeprecationWarning -m musify "$@"\n')
        command.chmod(0o755)
        entry = (ROOT / "data" / f"{APP}.desktop").read_text().replace("Exec=musify", f"Exec={command}")
        (share / "applications").mkdir()
        (share / "applications" / f"{APP}.desktop").write_text(entry)
        shutil.copytree(ROOT / "data" / "icons", share / "icons")
        shutil.copy("/usr/share/icons/hicolor/index.theme", share / "icons" / "hicolor")
        os.environ["XDG_DATA_DIRS"] = f"{share}:/usr/local/share:/usr/share"
        return str(command)

    def start(self, *command, **options):
        process = subprocess.Popen(command, stdout=self.log.open("a"), stderr=subprocess.STDOUT, **options)
        self.started.append(process)
        return process

    def close(self):
        for process in reversed(self.started):
            if process.poll() is None:
                process.send_signal(signal.SIGTERM)
        for process in self.started:
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()

    @staticmethod
    def _sound():
        return subprocess.run(["pactl", "list", "short", "sinks"], capture_output=True, text=True).stdout.strip()

    @staticmethod
    def setting(schema, key, value):
        subprocess.run(["gsettings", "set", schema, key, value], check=True)

    # ---- the shell

    def call(self, name, path, method, arguments=None):
        interface, _, member = method.rpartition(".")
        return self.bus.call_sync(name, path, interface, member, arguments, None, Gio.DBusCallFlags.NONE, 20000, None)

    def js(self, code):
        worked, said = self.call("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell.Eval", GLib.Variant("(s)", (code,))).unpack()
        assert worked, said
        return json.loads(said) if said else None

    def _up(self, check):
        try:
            return self.js(check)
        except (GLib.Error, AssertionError):
            return False

    def picture(self, file):
        self.call("org.gnome.Shell.Screenshot", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot.Screenshot",
                  GLib.Variant("(bbs)", (False, False, str(file))))

    def colours(self, x, y, width):
        """What a line of the screen looks like: every point as #rrggbb."""
        file = self.home / "colour.png"
        self.picture(file)
        line = GdkPixbuf.Pixbuf.new_from_file(str(file)).new_subpixbuf(x, y, width, 1)
        points, size = line.get_pixels(), line.get_n_channels()
        return ["#" + bytes(points[i * size : i * size + 3]).hex() for i in range(width)]

    def colour(self, x, y):
        return self.colours(x, y, 1)[0]

    def focused(self):
        """The title of the window with the keyboard."""
        return self.js("global.display.focus_window?.get_title() ?? ''")

    def window(self):
        """Musify's window: is it minimised, does it have the focus, all of the screen, and its title. None without a window."""
        found = self.js("global.get_window_actors().map(a => a.meta_window).filter(w => w.get_wm_class() === '" + APP
                        + "').map(w => ({minimised: w.minimized, focus: w.has_focus(), full: w.is_fullscreen(), title: w.get_title()}))")
        return found[0] if found else None

    def tidy(self):
        """Closes what a test that failed may have left open."""
        self.js("Main.overview.hide(); Main.panel.closeCalendar(); 0")
        until(lambda: self.js("Main.overview.visible === false"), "an empty desktop")

    # ---- mouse and keyboard

    def _hand(self, call):
        self.js(f"(() => {{ const {{Clutter}} = imports.gi; hand.{call}; }})()")
        time.sleep(0.03)

    def move(self, x, y):
        self._hand(f"mouse.notify_absolute_motion(0, {x}, {y})")

    def button(self, state, button=1):
        self._hand(f"mouse.notify_button(0, {button}, Clutter.ButtonState.{state})")

    def click(self, x, y, button=1):
        self.move(x - 3, y - 2)
        self.move(x, y)
        self.button("PRESSED", button)
        self.button("RELEASED", button)

    def drag(self, start, end, steps=12):
        self.move(*start)
        self.button("PRESSED")
        for step in range(1, steps + 1):
            self.move(*(a + (b - a) * step // steps for a, b in zip(start, end)))
        self.button("RELEASED")

    def key(self, *names):
        """Presses keys together, named as in "Control_L" or "space"."""
        for state, order in (("PRESSED", names), ("RELEASED", names[::-1])):
            for name in order:
                self._hand(f"keys.notify_keyval(0, Clutter.KEY_{name}, Clutter.KeyState.{state})")

    def media_key(self, name):
        for state in ("PRESSED", "RELEASED"):
            self._hand(f"keys.notify_key(0, {CODES[name]}, Clutter.KeyState.{state})")

    def write(self, text):
        for letter in text:
            self.key(NAMES.get(letter, letter))

    def place(self, check, root="global.stage"):
        """Where the middle of something in the shell is, once it is there. `check` is JavaScript about an actor `a`."""
        code = f"""(() => {{
          const find = (a) => {{ if ({check}) return a; for (const c of a.get_children()) {{ const f = find(c); if (f) return f; }} return null; }};
          const a = find({root}); if (!a || !a.mapped) return null;
          const [x, y] = a.get_transformed_position(), [w, h] = a.get_transformed_size(); return [x + w / 2, y + h / 2];
        }})()"""
        return until(lambda: self.js(code), check)


class ScreenSaver:
    """Stands in for the service that a desktop asks to keep the screen on. It answers while a test waits."""

    NAME, PATH = "org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver"
    METHODS = f"""<node><interface name="{NAME}">
      <method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
      <method name="UnInhibit"><arg type="u" direction="in"/></method></interface></node>"""

    def __init__(self):
        self.asked = {}  # who wants the screen to stay on now
        self._context = GLib.MainContext.new()
        self._loop = GLib.MainLoop.new(self._context, False)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._ready = threading.Event()
        self._thread.start()
        assert self._ready.wait(5)

    def _run(self):
        self._context.push_thread_default()
        flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
        bus = Gio.DBusConnection.new_for_address_sync(os.environ["DBUS_SESSION_BUS_ADDRESS"], flags, None, None)
        bus.register_object(self.PATH, Gio.DBusNodeInfo.new_for_xml(self.METHODS).interfaces[0], self._heard, None, None)
        bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                      GLib.Variant("(su)", (self.NAME, 0)), None, Gio.DBusCallFlags.NONE, -1, None)
        self._ready.set()
        self._loop.run()
        bus.close_sync(None)

    def _heard(self, _bus, _sender, _path, _interface, method, values, call):
        if method == "Inhibit":
            receipt = max(self.asked, default=0) + 1
            self.asked[receipt] = values.unpack()[0]
            call.return_value(GLib.Variant("(u)", (receipt,)))
        else:
            del self.asked[values.unpack()[0]]
            call.return_value(None)

    def close(self):
        self._loop.quit()
        self._thread.join(5)


class Musify:
    """The program on that desktop."""

    def __init__(self, desktop):
        self.desktop = desktop
        self.process = None

    def start(self, *arguments):
        self.process = self.desktop.start(self.desktop.command, *map(str, arguments))
        until(lambda: self.desktop.window(), "the window")
        until(lambda: self.ask("status"), "the media controls")

    def play(self, *files):
        self.start(*files)
        until(self.playing, "the music")
        self.focus()

    def focus(self):
        self.desktop.click(250, 55)  # an empty place in the title bar
        until(lambda: self.desktop.window()["focus"], "the focus")

    @staticmethod
    def ask(*arguments):
        return subprocess.run(["playerctl", "-p", "musify", *arguments], capture_output=True, text=True).stdout.strip()

    def playing(self):
        return self.ask("status") == "Playing"

    def title(self):
        return self.ask("metadata", "title")

    def close_window(self):
        self.desktop.key("Control_L", "w")

    def hidden(self):
        return self.desktop.window()["minimised"]

    def surroundings(self):
        """The environment that the running one was started with."""
        number, = self.desktop.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus.GetConnectionUnixProcessID", GLib.Variant("(s)", (APP,))).unpack()
        said = pathlib.Path(f"/proc/{number}/environ").read_bytes().decode().split("\0")
        return dict(one.split("=", 1) for one in said if "=" in one)

    def in_front(self):
        window = self.desktop.window()
        return window["focus"] and not window["minimised"]

    def quit(self):
        self.desktop.call("org.mpris.MediaPlayer2.musify", "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Quit")
        until(lambda: not self.desktop.window(), "the end of the program")
        until(lambda: not self.ask("status"), "the end of the media controls")
