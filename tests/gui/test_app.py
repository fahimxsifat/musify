"""The program as it is started from the app menu: a process of its own, here without internet."""

import json
import os
import pathlib
import signal
import sqlite3
import stat
import subprocess
import sys
import time

import pytest

from musify import __version__
from musify.library import Library
from musify.words import FOLDER

ROOT = pathlib.Path(__file__).resolve().parents[2]
PATIENCE = 25  # seconds; starting takes a moment, more so with other tests at the same time


class Program:
    def __init__(self, home):
        self.home = home
        self.library = home / "data" / "musify" / "library.db"
        self.how = ["-m", "musify"]
        self.started = []
        (home / "Music").mkdir()

    def start(self, *arguments, **surroundings):
        nowhere = "http://127.0.0.1:9"
        environment = {**os.environ, "HOME": str(self.home), "XDG_DATA_HOME": str(self.home / "data"), "XDG_CACHE_HOME": str(self.home / "cache"),
                       "XDG_CONFIG_HOME": str(self.home / "config"), "https_proxy": nowhere, "http_proxy": nowhere, "HTTPS_PROXY": nowhere,
                       "HTTP_PROXY": nowhere, "no_proxy": "", "PYTHONUNBUFFERED": "1", **surroundings}
        process = subprocess.Popen([sys.executable, "-W", "ignore::DeprecationWarning", *self.how, *map(str, arguments)], cwd=ROOT,
                                   env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.started.append(process)
        return process

    def ask(self, *arguments):
        """What the desktop's media controls get to hear."""
        return subprocess.run(["playerctl", "-p", "musify", *arguments], capture_output=True, text=True).stdout.strip()

    @staticmethod
    def bus(name, path, method, *arguments):
        return subprocess.run(["dbus-send", "--session", "--print-reply", f"--dest={name}", path, method, *arguments],
                              capture_output=True, text=True).stdout

    def connection(self):
        """Every start has a connection to the bus of its own. None while there is no program."""
        said = self.bus("org.freedesktop.DBus", "/", "org.freedesktop.DBus.GetNameOwner", "string:org.mpris.MediaPlayer2.musify")
        return said.split('"')[1] if '"' in said else None

    def until(self, check, what):
        end = time.monotonic() + PATIENCE
        while time.monotonic() < end:
            if value := check():
                return value
            time.sleep(0.1)
        raise AssertionError(f"waited for {what}; the program said: {self.words()}")

    def running(self):
        return self.until(lambda: self.ask("status"), "the media controls")

    def quit(self):
        self.bus("org.mpris.MediaPlayer2.musify", "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Quit")

    def words(self):
        first = self.started.pop(0)
        first.kill()
        return first.communicate()[0]

    def setting(self, key):
        library = Library(self.library)
        value = library.get(key)
        library.close()
        return value


def said_in(code, text):
    """What Musify says instead of that English text."""
    return text if code == "en" else json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8"))[text]


@pytest.fixture
def program(tmp_path):
    made = Program(tmp_path)
    yield made
    for process in made.started:
        process.kill()
        process.wait()
        process.stdout.close()


@pytest.fixture
def beeps(tmp_path):
    """Two short music files."""
    files = []
    for name in ("One", "Two"):
        path = tmp_path / f"{name}.wav"
        subprocess.run(["gst-launch-1.0", "-q", "audiotestsrc", "num-buffers=900", "!", "audio/x-raw,rate=44100", "!", "wavenc", "!", "filesink",
                        f"location={path}"], check=True)
        files.append(path)
    return files


def test_the_version(program):
    said, _ = program.start("--version").communicate(timeout=PATIENCE)
    assert said.strip() == f"Musify {__version__}"


def test_the_help_is_in_the_language_of_the_desktop(program):
    said, _ = program.start("--help", LANGUAGE="de").communicate(timeout=PATIENCE)
    for text in ("Show the version", "Use simpler graphics from now on, for a window that stays empty", "[music files, playlists or YouTube links]"):
        assert said_in("de", text) in said
    assert " musify [" in said, "and it is called what one types"


def test_it_starts_without_internet_and_quits_from_the_media_controls(program):
    process = program.start()
    assert program.running() == "Stopped"
    program.quit()
    assert process.wait(PATIENCE) == 0
    words = process.communicate()[0].splitlines()
    assert [line for line in words if line and "Gdk-WARNING" not in line and "Vulkan" not in line] == []  # that is the graphics driver
    assert program.setting("window")["width"] > 0


def test_it_quits_even_when_a_graphics_driver_gets_stuck(program):
    """GTK 4.25 waited for one forever while it took the window apart. Musify would stay behind, without a window, and not start again."""
    program.how = ["-c", "import time; from musify import app, window; window.Window.destroy = lambda _: time.sleep(99); app.main()"]
    process = program.start()
    assert program.running() == "Stopped"
    program.ask("volume", "0.5")
    process.send_signal(signal.SIGTERM)
    assert process.wait(PATIENCE / 2) == 0
    assert program.setting("window")["width"] > 0


def test_what_it_keeps_is_for_the_listener_alone(program):
    """Accounts are in there, too."""
    program.library.parent.mkdir(parents=True)
    program.library.parent.chmod(0o755)  # as older versions made it
    program.start()
    program.running()
    assert stat.S_IMODE(program.library.parent.stat().st_mode) == 0o700


def test_a_second_start_hands_over_its_files(program, beeps):
    first = program.start()
    program.running()
    second = program.start(*beeps)
    assert second.wait(PATIENCE) == 0
    program.until(lambda: program.ask("metadata", "title") == "One" and program.ask("status") == "Playing", "the first song")
    program.ask("next")
    program.until(lambda: program.ask("metadata", "title") == "Two" and program.ask("status") == "Playing", "the second song")
    program.ask("play-pause")
    program.until(lambda: program.ask("status") == "Paused", "the pause")
    assert first.poll() is None


def test_the_next_start_goes_on_where_this_one_ended(program, beeps):
    process = program.start(*beeps)
    program.until(lambda: program.ask("status") == "Playing" and float(program.ask("position") or 0) > 2, "some music")
    process.send_signal(signal.SIGTERM)  # what a desktop sends when it shuts down
    assert process.wait(PATIENCE) == 0
    program.start()
    program.until(lambda: program.ask("metadata", "title") == "One", "the same song")
    assert program.ask("status") == "Paused"
    assert float(program.ask("position")) > 1


def test_the_music_goes_on_when_it_has_to_start_anew(program, beeps):
    first = program.start(*beeps)
    program.until(lambda: program.ask("status") == "Playing" and float(program.ask("position") or 0) > 2, "some music")
    before = program.connection()
    assert program.start("--safe-graphics").wait(PATIENCE) == 0  # for one thing that only a new start can change
    assert first.wait(PATIENCE) == 0
    program.until(lambda: program.connection() not in (before, None) and program.ask("status") == "Playing" and program.ask("metadata", "title") == "One"
                  and float(program.ask("position") or 0) > 2, "the same song in the new one")
    program.quit()
    program.until(lambda: not program.connection(), "the end")
    program.start()
    program.until(lambda: program.ask("metadata", "title") == "One", "the same song")
    assert program.ask("status") == "Paused", "the next start is a usual one"


@pytest.mark.parametrize("chosen, desktop, said", [
    ("", "ja:en", ["ja", "ja", "ltr", "ja:en"]), ("he", "ja:en", ["he", "he", "rtl", "ja:en"]), ("zh-HK", "de", ["zh-HK", "zh_HK", "ltr", "de"]),
    ("", "ar", ["en", "en", "ltr", "ar"]), ("en", "de", ["en", "en", "ltr", "de"]),
])
def test_everything_is_in_one_language(program, chosen, desktop, said):
    """GTK has texts of its own, and it goes by the environment. The next program that Musify starts doesn't get to see that."""
    library = Library(program.library)
    library.put("setting.language", chosen)
    library.close()
    program.how = ["-c", """if True:
        import os, sys
        from gi.repository import Gtk
        from musify import app, ending, words
        def window(*_, **__):
            print("says", words.spoken()["code"], os.environ["LANGUAGE"], Gtk.Widget.get_default_direction().value_nick)
            app.App.get_default().again = {}
            app.App.get_default().quit()
        app.Window = window
        ending.subprocess.Popen = lambda again, env: print("says", env["LANGUAGE"])
        app.main()"""]
    words = program.start(LANGUAGE=desktop).communicate(timeout=PATIENCE)[0]
    assert [word for line in words.splitlines() if line.startswith("says") for word in line.split()[1:]] == said, words


def test_who_is_asked_in_which_language(program):
    """YouTube Music in that of the listener, and everybody else by the names that artists go by."""
    library = Library(program.library)
    library.put("setting.language", "ja")
    library.put("account.listenbrainz", {"token": "x", "server": "https://listens.example", "name": "ann"})
    library.close()
    program.how = ["-c", """if True:
        import json, urllib.parse
        import requests
        from musify import app
        from tests.made_up import artist_page, leads_to, row
        def send(self, request, **_):
            place, asked, said = urllib.parse.urlsplit(request.url), json.loads(request.body or "{}"), {}
            answer = requests.Response()
            answer.status_code = 200
            if place.path.startswith("/youtubei/"):
                print("says: YouTube Music in", asked["context"]["client"]["hl"])
                if asked.get("browseId") == "UCoasis":
                    said = artist_page("Oasis", Songs=[row("wall", "Wonderwall", by={"text": "Oasis", **leads_to("UCoasis", "ARTIST")})])
            elif place.hostname == "lrclib.net":
                print("says: words of", urllib.parse.parse_qs(place.query)["artist_name"][0])
                answer.status_code = 404
            else:
                print("says: listens to", asked["payload"][0]["track_metadata"]["artist_name"])
            answer._content = json.dumps(said).encode()
            return answer
        requests.adapters.HTTPAdapter.send = send
        def window(_, api, *__, **___):
            song = {"id": "wall", "title": "Wonderwall", "kind": "song", "duration": 250, "artists": [{"name": "オアシス", "id": "UCoasis"}], "album": None}
            api.call("lyrics", [song])
            api.listens.playing(song)
            app.App.get_default().quit()
        app.Window = window
        app.main()"""]
    words = program.start().communicate(timeout=PATIENCE)[0]
    said = [line.removeprefix("says: ") for line in words.splitlines() if line.startswith("says: ")]
    assert list(dict.fromkeys(said)) == ["YouTube Music in en", "words of Oasis", "YouTube Music in ja", "listens to Oasis"], words


def test_a_damaged_library_is_kept_and_a_new_one_begun(program):
    program.library.parent.mkdir(parents=True)
    program.library.write_bytes(b"This was a library once. " * 400)
    process = program.start()
    program.running()
    kept = [p for p in program.library.parent.iterdir() if "damaged" in p.name]
    assert len(kept) == 1 and kept[0].read_bytes().startswith(b"This was a library once.")
    assert process.poll() is None


@pytest.mark.parametrize("language", ["en", "de"])
def test_a_library_that_cannot_be_opened_is_explained(program, language):
    program.library.mkdir(parents=True)  # a folder where the file should be
    process = program.start(LANGUAGE=language)
    title = said_in(language, "Musify can't start")
    named = program.until(lambda: subprocess.run(["xdotool", "search", "--name", title], capture_output=True, text=True).stdout, "the window")
    assert named and process.poll() is None


def test_a_library_of_a_newer_musify_is_explained_and_left_alone(program):
    Library(program.library).close()
    with sqlite3.connect(program.library) as database:
        database.execute("PRAGMA user_version=99")
    before = program.library.read_bytes()
    process = program.start()
    program.until(lambda: subprocess.run(["xdotool", "search", "--name", "Musify can't start"], capture_output=True, text=True).stdout, "the window")
    assert process.poll() is None and program.library.read_bytes() == before


def test_simpler_graphics_from_the_command_line_stay_on(program):
    process = program.start("--safe-graphics")
    program.running()
    process.send_signal(signal.SIGTERM)
    assert process.wait(PATIENCE) == 0
    assert program.setting("setting.safeGraphics") is True


def test_simpler_graphics_for_a_program_that_runs_already(program):
    first = program.start()
    program.running()
    before = program.connection()
    assert program.start("--safe-graphics").wait(PATIENCE) == 0
    assert first.wait(PATIENCE) == 0
    program.until(lambda: program.connection() not in (before, None), "the new start")
    program.running()
    assert program.setting("setting.safeGraphics") is True
    program.quit()
    program.until(lambda: not program.connection(), "the end")
