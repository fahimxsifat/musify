"""Drives the real window, in a real web view, over recorded catalogue pages and a stand-in player."""

import functools
import json
import os
import pathlib
import sys
import threading
import time

import gi

gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gst", "1.0")
gi.require_version("Gtk", "4.0")
gi.require_version("WebKit", "6.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Graphene, Gst, Gtk, WebKit  # noqa: E402, F401

from tests import made_up  # noqa: E402
from tests.conftest import FakeTransport, FakeWeb  # noqa: E402
from tests.fake_music import Browser  # noqa: E402
from musify.api import Api  # noqa: E402
from musify.app import App  # noqa: E402
from musify.discord import Discord  # noqa: E402
from musify.genres import Genres  # noqa: E402
from musify.library import Library  # noqa: E402
from musify.listens import Listens  # noqa: E402
from musify.local import LocalMusic  # noqa: E402
from musify.nearby import Nearby  # noqa: E402
from musify.spotify import SpotifyError  # noqa: E402
from musify.youtube import Account  # noqa: E402
from musify.ytmusic import SEARCH_KINDS, Catalogue  # noqa: E402

Gst.init(None)
HERE = pathlib.Path(__file__).parent
PATIENCE = float(os.environ.get("WAIT", 8))  # seconds
NOBODY = ("127.0.0.1", 9)  # listens there


def browse(prefix):
    return lambda endpoint, body, token: endpoint == "browse" and (body.get("browseId") or "").startswith(prefix)


def searching(kind=None):
    wanted = SEARCH_KINDS[kind] if kind else None
    return lambda endpoint, body, token: endpoint == "search" and not token and body.get("params") == wanted


def rest_of(name, read):
    """Matches the request for what follows a recorded page."""
    token = read(Catalogue(FakeTransport([(lambda *_: True, name)])))["next"]
    assert token
    return lambda endpoint, body, given: token in (given, body.get("continuation"))


@functools.cache
def following_pages():
    def nothing_more():
        return {}
    home, playlist = (lambda c: c.home("x")), (lambda c: c.playlist_more("x"))
    songs = (lambda c: c.search_kind("a", "songs", "x"))
    return [
        (rest_of("home", lambda c: c.home()), "home_more"), (rest_of("home_more", home), nothing_more),
        (rest_of("playlist_long", lambda c: c.playlist("LONG")), "playlist_more"), (rest_of("playlist_more", playlist), nothing_more),
        (rest_of("search_songs", lambda c: c.search_kind("a", "songs")), "songs_more"), (rest_of("songs_more", songs), nothing_more),
        (rest_of("more_long", lambda c: c.more("x")), "more_rest"),
    ]


def recorded_pages():
    return [
        *following_pages(),
        (browse("VLOLAK5uy"), "album_audio"), (browse("VLLONG"), "playlist_long"), (browse("VL"), "playlist"),
        (browse("MPREb"), "album"), (browse("UC"), "artist"),
        (browse("FEmusic_home"), "home"), (browse("FEmusic_moods_and_genres_category"), "mood"),
        (browse("FEmusic_moods_and_genres"), "moods"), (browse("FEmusic_charts"), "charts"),
        (browse("FEmusic_new_releases"), "newrel"), (browse("MPAD"), "more_long"),
        (lambda e, b, c: e == "next" and not b.get("playlistId"), made_up.one_song), (browse("MPTR"), made_up.related_page),
        (lambda e, b, c: e == "watch", lambda b, c: made_up.comments_page(b, c) if c else made_up.song_page(b, c)),
        (lambda e, b, c: e == "next", "next_radio"),
        (lambda e, b, c: e == "music/get_search_suggestions", "suggest"),
        (searching("songs"), "search_songs"), (searching("videos"), "search_videos"), (searching("albums"), "search_albums"),
        (searching("artists"), "search_artists"), (searching("playlists"), "search_playlists"), (searching(), "search_top"),
    ]


class Lyrics:
    answer = {"synced": [{"t": 0, "text": "First line"}, {"t": 5, "text": "Second line"}, {"t": 60, "text": "Third line"}],
              "plain": "First line\nSecond line\nThird line", "instrumental": False, "source": "LRCLIB"}
    others = [{"id": 7, "title": "Song 3 (Live)", "artist": "Artist", "album": "On stage", "duration": 245, "kind": "words"},
              {"id": 8, "title": "Song 3", "artist": "Artist", "album": "", "duration": 0, "kind": "lines"},
              {"id": 9, "title": "Song 3", "artist": "Somebody", "album": "Covers", "duration": 200, "kind": "text"}]
    asked = None

    def find(self, track, own=""):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def search(self, text):
        self.asked = text
        if isinstance(self.others, Exception):
            raise self.others
        return self.others

    def get(self, number):
        return {"synced": [{"t": 0, "text": f"These are number {number}"}], "plain": f"These are number {number}", "instrumental": False, "source": "LRCLIB"}


class Translator:
    """Knows one foreign language once it has been fetched. `gate` can hold it up."""

    def __init__(self):
        self.ready = False
        self.gate = threading.Event()
        self.gate.set()

    def translate(self, lines, target, fetch=False, progress=lambda done, total: None):
        if not (self.ready or fetch):
            return {"from": "ko", "to": target, "needs": 24_300_000}
        if not self.ready:
            progress(12_000_000, 24_300_000)
        self.gate.wait(20)
        self.ready = True
        return {"from": "ko", "to": target, "lines": [f"{target}: {line}" for line in lines]}

    def room(self):
        return 48_600_000 if self.ready else 0

    def clear(self):
        self.ready = False


class Spotify:
    """The pages that Spotify makes for other websites."""

    def __init__(self):
        around, nothing = ({"title": title, "artist": artist, "album": "", "duration": length} for title, artist, length in (
            ("Around the World", "Daft Punk", 429), ("Nothing like this", "Nobody at all", 61)))
        self.pages = {
            f"playlist/{'a' * 22}": {"type": "playlist", "title": "Road trip", "by": "Somebody", "cut": False, "songs": [around] * 3},
            f"playlist/{'b' * 22}": {"type": "playlist", "title": "Long way", "by": "Somebody", "cut": True, "songs": [around] * 99 + [nothing]},
            f"track/{'c' * 22}": {"type": "track", "title": "Around the World", "by": "Daft Punk", "cut": False, "songs": [around]},
            f"album/{'d' * 22}": {"type": "album", "title": "Discovery", "by": "Daft Punk", "cut": False, "songs": [around]},
            f"artist/{'e' * 22}": {"type": "artist", "title": "Daft Punk", "by": "Top tracks", "cut": False, "songs": [around]},
        }
        self.asked = []

    def __call__(self, link):
        self.asked.append(link)
        if link not in self.pages:
            raise SpotifyError("Spotify shows nothing at that link. It may be private, or gone.")
        return self.pages[link]


@functools.cache
def the_application():
    app = App(application_id="app.musify.Musify.Test", flags=Gio.ApplicationFlags.HANDLES_OPEN | Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    return app


class Driver:
    """The app with a pair of hands."""

    def __init__(self, folder, pages=None):
        self.folder = folder
        self.music = folder / "Music"
        self.music.mkdir(exist_ok=True)
        self.library = Library(folder / "library.db")
        self.local = LocalMusic(folder / "files.db")
        self.pages = FakeTransport(pages or recorded_pages())
        self.browser = Browser()  # where Ann is signed in
        self.ann = self.pages.music.ann
        self.lyrics = Lyrics()
        self.translator = Translator()
        account = Account(self.library, self.pages, folder / "youtube.json", look=self.browser)
        self.api = Api(self.library, self.local, Catalogue(self.pages), account, self.lyrics, music_dir=self.music, translator=self.translator)
        self.api.look_up = self.spotify = Spotify()
        self.web = FakeWeb()
        self.api.listens = Listens(self.library, ask=self.web)
        self.api.discord = Discord(self.library, folder, pause=0.05, again=0.1)
        self.api.genres = Genres(self.library, ask=self.web, wait=lambda _seconds: None)
        self.api.nearby = Nearby(self.api.lounge, NOBODY, NOBODY)
        self.mistakes = []  # what went wrong in the program itself, where nobody would hear of it
        sys.excepthook = self._mistake
        self.window = None

    def open(self, wait=True, size=(1400, 880), **more):
        from musify.window import Window
        self.app = the_application()
        scripts = [(HERE / name).read_text(encoding="utf-8") for name in ("fake_youtube.js", "helpers.js")]

        def silence():
            return Gst.parse_launch("fakesink sync=true")  # as slow as a real loudspeaker
        self.window = Window(self.app, self.api, self.local, scripts=scripts, **{"sink": silence, **more})
        self.app.window = self.window
        self.window.set_default_size(*size)
        self.window.present()
        self.view = self.window.page.view
        if wait:
            self.wait("document.documentElement.dataset.ready === 'yes'")
        return self

    def _mistake(self, kind, value, trace):
        self.mistakes.append(value)
        sys.__excepthook__(kind, value, trace)

    def close(self):
        problems = []
        if self.window and self.window in self.app.get_windows():  # a test may have closed it
            problems = self.js("T.problems") if self.alive() else []
            self.window.destroy()
            self.pump(0.05)
        sys.excepthook = sys.__excepthook__
        assert problems == []
        assert self.mistakes == []

    def alive(self):
        try:
            return self.js("!!window.T", timeout=3)
        except AssertionError:
            return False

    # ---- GNOME's own dialogs

    def dialog(self):
        return self.window.get_visible_dialog()

    def find(self, check, within=None):
        """The first widget that `check` says yes to, in the open dialog or `within` another widget."""
        def look(widget):
            if check(widget):
                return widget
            child = widget.get_first_child()
            while child:
                if found := look(child):
                    return found
                child = child.get_next_sibling()
            return None
        return look(within or self.dialog())

    def row(self, title):
        return self.find(lambda widget: isinstance(widget, Adw.PreferencesRow) and widget.get_title() == title)

    # ---- time

    def pump(self, seconds):
        until = time.monotonic() + seconds
        context = GLib.MainContext.default()
        while time.monotonic() < until:
            if not context.iteration(False):
                time.sleep(0.002)

    def until_kept(self):
        """Waits until the songs that play are in the library, so that they outlast a crash. An empty list is written at the start."""
        self.until(lambda: ((self.library.get("session") or {}).get("queue") or {}).get("entries"), what="the session to be kept")

    def until(self, check, timeout=PATIENCE, what="it"):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            value = check()
            if value:
                return value
            self.pump(0.02)
        raise AssertionError(f"waited {timeout} s for {what}")

    # ---- the page

    def js(self, expression, timeout=8):
        """The value of an expression in the page; promises are waited for."""
        answer = []

        def done(view, result):
            try:
                value = view.call_async_javascript_function_finish(result)
                answer.append((True, json.loads(value.to_string())))
            except GLib.Error as error:
                answer.append((False, error.message))
        body = f"const v = await ({expression}); return JSON.stringify(v === undefined ? null : v instanceof Element ? true : v);"
        self.view.call_async_javascript_function(body, -1, None, None, None, None, done)
        self.until(lambda: answer, timeout, f"an answer to {expression[:80]}")
        good, value = answer[0]
        assert good, f"{value}\nin: {expression[:300]}"
        return value

    def wait(self, expression, timeout=PATIENCE):
        end = time.monotonic() + timeout
        value = None
        while time.monotonic() < end:
            value = self.js(expression)
            if value:
                return value
            self.pump(0.02)
        problems = self.js("T.problems")
        shown = self.js("(document.querySelector('#main') || document.body).innerText.slice(0, 1200)")
        raise AssertionError(f"never became true: {expression}\nlast value: {value!r}\nproblems: {problems}\npage says:\n{shown}")

    def press(self, name, where=None):
        self.wait(f"[T.named({json.dumps(name)}, {json.dumps(where)})].some((button) => button && !button.disabled)")
        self.js(f"T.press({json.dumps(name)}, {json.dumps(where)})")

    def texts(self, selector, where=None):
        return self.js(f"T.texts({json.dumps(selector)}, {json.dumps(where)})")

    def search(self, text, enter=False):
        """Types in the search box."""
        self.window.search_box.set_text(text)
        if enter:
            self.window.search_box.emit("activate")

    def go(self, name, id=None):
        """Opens a page the way a link would."""
        self.window.page.tell({"type": "go", "place": {"name": name, **({"id": id} if id else {})}})

    def at(self, name):
        """Waits until the page of that name is the one on show."""
        self.wait(f"T.one('#main .page')?.dataset.place === {json.dumps(name)}")

    def colour_at(self, widget, x, y):
        """The colour of the window at a point of one of its widgets, as #rrggbb; None before it is drawn."""
        return next(iter(self.colours(widget, x, y, 1, 1)), None)

    def colours(self, widget, x, y, across, down):
        """Every colour that the window has in a part of one of its widgets."""
        whole, drawn = Gtk.WidgetPaintable(widget=self.window), Gtk.Snapshot()
        width, height = whole.get_intrinsic_width(), whole.get_intrinsic_height()
        whole.snapshot(drawn, width, height)
        drawing = drawn.to_node()
        if not drawing:
            return set()
        picture = self.window.get_native().get_renderer().render_texture(drawing, Graphene.Rect().init(0, 0, width, height))
        reader = Gdk.TextureDownloader.new(picture)
        reader.set_format(Gdk.MemoryFormat.R8G8B8A8)
        data, stride = reader.download_bytes()
        _found, spot = widget.compute_point(self.window, Graphene.Point().init(x, y))
        frame = (width - self.window.get_width()) // 2  # drawn around the window
        left, top, pixels = int(spot.x + frame), int(spot.y + frame), data.get_data()
        starts = (row * stride + column * 4 for row in range(top, top + down) for column in range(left, left + across))
        return {"#" + pixels[at:at + 3].hex() for at in starts}

    def picture(self, path):
        """Saves what the page looks like."""
        done = []

        def ready(view, result):
            done.append(view.get_snapshot_finish(result))
        self.view.get_snapshot(WebKit.SnapshotRegion.VISIBLE, WebKit.SnapshotOptions.NONE, None, ready)
        self.until(lambda: done, 10, "a picture")
        done[0].save_to_png(str(path))
