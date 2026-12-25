# SPDX-License-Identifier: MIT
"""The program: one window, the library behind it, and the connections to the rest of the desktop."""

import os
import pathlib
import signal
import sqlite3
import sys
import time
import traceback

import gi

gi.require_version("Adw", "1")
gi.require_version("GLibUnix", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gio, GLib, GLibUnix, Gtk  # noqa: E402

from . import APP_ID, __version__, former, words  # noqa: E402
from .api import Api  # noqa: E402
from .covers import CoverFiles  # noqa: E402
from .desktop import Desktop  # noqa: E402
from .ending import leave  # noqa: E402
from .library import Library  # noqa: E402
from .local import LocalMusic  # noqa: E402
from .lyrics import LyricsFinder  # noqa: E402
from .mpris import Mpris  # noqa: E402
from .pictures import Pictures  # noqa: E402
from .shortcuts import accelerators  # noqa: E402
from .translate import Translator  # noqa: E402
from .window import Window  # noqa: E402
from .words import tr  # noqa: E402
from .youtube import Account  # noqa: E402
from .ytmusic import Catalogue, HttpTransport  # noqa: E402

GOES_ON = "MUSIFY_GOES_ON"  # says to a new start that the music hasn't ended
TOKENS = ("XDG_ACTIVATION_TOKEN", "DESKTOP_STARTUP_ID")  # a desktop puts the window of a program without them behind others
SOURCE_ICONS = pathlib.Path(__file__).resolve().parent.parent / "data" / "icons"  # when it runs without being installed


def open_database(make, path):
    """`make(path)`, and where a damaged file was put, if there was one. It is kept, and a new one begun."""
    try:
        return make(path), None
    except sqlite3.OperationalError:  # a full disk, or no permission: there is nothing wrong with the file
        raise
    except sqlite3.DatabaseError:
        kept = path.with_name(f"{path.name}.damaged-{time.strftime('%Y-%m-%d-%H%M%S')}")
        path.rename(kept)
        for ending in ("-wal", "-shm"):
            path.with_name(path.name + ending).unlink(missing_ok=True)
        return make(path), kept


class App(Adw.Application):
    """Starting Musify again shows the window that is there, and hands over files and links."""

    def __init__(self, goes_on=False, **options):
        super().__init__(**{"application_id": APP_ID, "flags": Gio.ApplicationFlags.HANDLES_OPEN, **options})
        self.window = None
        self.again = None  # what a new start has to know, once it is clear that there will be one
        self._goes_on = goes_on
        self._simpler = False
        self._library = None
        self._controls = None
        for name, about in (("version", tr("Show the version")), ("safe-graphics", tr("Use simpler graphics from now on, for a window that stays empty"))):
            self.add_main_option(name, 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE, about, None)
        self.set_option_context_parameter_string(tr("[music files, playlists or YouTube links]"))

    # ---- starting

    def do_handle_local_options(self, options):
        if options.contains("version"):
            print(f"Musify {__version__}")
            return 0
        if options.contains("safe-graphics"):
            self._simpler = True
            self.register(None)
            if self.get_is_remote():  # the one that runs already is the one with the trouble
                self.activate_action("simpler-graphics", None)
                return 0
        return -1

    def do_startup(self):
        GLib.set_prgname(APP_ID)  # so that a desktop knows whose windows they are; the help has said its real name by now
        Adw.Application.do_startup(self)
        for name, run in {"quit": self._leave, "show": self._show, "next": lambda: self._command("next"),
                          "simpler-graphics": self._use_simpler_graphics}.items():
            action = Gio.SimpleAction(name=name)
            action.connect("activate", lambda _action, _value, run=run: run())
            self.add_action(action)
        for action, keys in accelerators().items():
            self.set_accels_for_action(action, keys)

    def do_activate(self):
        self._show()

    def _show(self):
        """Brings the window to the front, and makes it first if need be.

        Don't call `activate()` for this: GNOME hands over a permission to come to the front with each click,
        and that would throw it away.
        """
        if not self.window:
            try:
                self._build()
            except Exception as problem:
                traceback.print_exc()
                self.window = self._explain(problem)
        self.window.present()

    def do_open(self, files, _count, _hint):
        self._show()
        if isinstance(self.window, Window):
            self.window.open_files([f.get_path() for f in files if f.get_path()])
            for link in (f.get_uri() for f in files if not f.get_path()):
                self.window.look_up(link)

    def _build(self):
        data, cache = (pathlib.Path(folder) / "musify" for folder in (GLib.get_user_data_dir(), GLib.get_user_cache_dir()))
        former.take_over(data, cache, self.get_dbus_connection(), former.gnome_shell())
        data.mkdir(parents=True, exist_ok=True)
        data.chmod(0o700)  # nobody else on this computer has to know, least of all the keys to accounts
        library, kept = open_database(Library, data / "library.db")
        local, _ = open_database(LocalMusic, data / "files.db")
        local.pictures = Pictures(cache / "covers.db")
        music = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC) or pathlib.Path.home() / "Music"
        transport = HttpTransport()
        catalogue = Catalogue(transport)
        account = Account(library, transport, data / "youtube.json")
        api = Api(library, local, catalogue, account, LyricsFinder(last_resort=catalogue.lyrics, names=catalogue.known_as), music, Translator(cache / "translation"))
        if self._simpler:
            api.call("setSetting", ["safeGraphics", True])
        settings = api.settings()
        transport.region = settings["region"]
        if settings["safeGraphics"]:
            os.environ["GSK_RENDERER"] = "cairo"
        self._speak(settings["language"])
        transport.language = words.spoken()["code"]

        display = Gtk.Window().get_display()
        if SOURCE_ICONS.is_dir():
            Gtk.IconTheme.get_for_display(display).add_search_path(str(SOURCE_ICONS))
        Gtk.Window.set_default_icon_name(APP_ID)
        self._library = library
        self.window = Window(self, api, local, goes_on=self._goes_on)
        self.window.on_end = self._end
        if bus := self.get_dbus_connection():
            self._controls = Mpris(bus, APP_ID, self._command)
            Desktop(self, self.window, self._controls, CoverFiles(cache / "covers", local.cover).find, self.window.later, api.settings)
        for ending in (signal.SIGTERM, signal.SIGHUP):
            GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, ending, lambda: self._leave() or GLib.SOURCE_CONTINUE)
        if kept:
            self.window.say(tr("Your library was damaged, so Musify has begun a new one. The old file is kept as {file}", file=kept))

    @staticmethod
    def _speak(language):
        """The texts that GTK brings along follow the environment, and are looked up when they are needed."""
        words.speak(language)
        spoken = words.spoken()
        os.environ["LANGUAGE"] = spoken["code"].replace("-", "_")
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if spoken["direction"] == "rtl" else Gtk.TextDirection.LTR)

    def _explain(self, problem):
        """A window for when there can be no other."""
        text = str(problem)
        if isinstance(problem, (OSError, sqlite3.Error)):
            folder = pathlib.Path(GLib.get_user_data_dir()) / "musify"
            text += "\n\n" + tr("Musify keeps its library in {folder}. Is the disk full, or that folder not yours?", folder=folder)
        layout = Adw.ToolbarView(content=Adw.StatusPage(icon_name="dialog-warning-symbolic", title=tr("Musify can't start"), description=GLib.markup_escape_text(text)))
        layout.add_top_bar(Adw.HeaderBar())
        return Adw.ApplicationWindow(application=self, title=tr("Musify can't start"), content=layout, default_width=560, default_height=440)

    # ---- running

    def _command(self, name, value=None):
        """What media keys and the desktop's media controls ask for."""
        if name == "raise":
            self._show()
        elif name == "quit":
            self._leave()
        elif isinstance(self.window, Window):
            self.window.page.tell({"type": "command", "name": name, "value": value})

    def _use_simpler_graphics(self):
        if isinstance(self.window, Window):
            self.window.api.call("setSetting", ["safeGraphics", True])
            self.restart()

    # ---- leaving

    def restart(self):
        """Starts anew, for what can't be changed any more in a program that runs. The music goes on."""
        token = self.window.get_display().get_app_launch_context().get_startup_notify_id(None, [])
        self.again = {**(dict.fromkeys(TOKENS, token) if token else {}), **({GOES_ON: "yes"} if self.window.playing else {})}
        self._leave()

    def _leave(self):
        if isinstance(self.window, Window):
            self.window.quit()  # it saves first
        else:
            self.quit()

    def _end(self):
        """Without taking the window apart first: a graphics driver can get stuck in that, and Musify would stay behind unseen."""
        self.window.let_go()
        self.quit()

    def do_shutdown(self):
        if self._controls:
            self._controls.close()
        if self._library:
            self._library.close()
        Adw.Application.do_shutdown(self)


def main():
    goes_on = bool(os.environ.pop(GOES_ON, None))
    surroundings = {name: value for name, value in os.environ.items() if name not in TOKENS}  # as the desktop made them
    GLib.set_prgname("musify")
    GLib.set_application_name("Musify")
    words.speak("", GLib.get_language_names())  # what the listener has chosen is in the library, which isn't open yet
    app = App(goes_on)
    status = app.run(sys.argv)
    files = len(sys.argv) - 1
    leave(status, app.again is not None and [sys.executable, *sys.orig_argv[1 : len(sys.orig_argv) - files]], {**surroundings, **(app.again or {})})
