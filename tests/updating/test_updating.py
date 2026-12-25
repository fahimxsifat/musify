# SPDX-License-Identifier: MIT
"""Musify is updated while somebody uses it, by dnf and for real: from an older package, and then from a place online.

This installs and removes packages and makes a user, so it is for a container that is thrown away afterwards, and it only runs with
THROWAWAY=yes; ../README.md has the whole command. The steps build on each other.
"""

import functools
import http.server
import os
import pathlib
import re
import shutil
import subprocess
import threading
import time

import pytest

from musify import __version__

ROOT = pathlib.Path(__file__).resolve().parents[2]
OLDER = os.environ.get("OLDER", "")  # the package to begin with
HOME = pathlib.Path("/home/someone")
SONG = HOME / "Music" / "Beep.flac"
SESSION = f"""
pipewire & sleep 1; wireplumber & pipewire-pulse & sleep 2
echo $DBUS_SESSION_BUS_ADDRESS > {HOME}/bus
sleep infinity
"""
LIBRARY = """
import importlib, pathlib, sys
app = sys.argv[1]
sys.path.insert(0, "/usr/share/" + app)
library = importlib.import_module(app + ".library").Library(pathlib.Path.home() / ".local/share" / app / "library.db")
"""

pytestmark = pytest.mark.skipif(os.environ.get("THROWAWAY") != "yes", reason="only for a container that is thrown away afterwards")


def run(*command, **more):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=400, **more)
    assert done.returncode == 0, f"{command}\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}"
    return done.stdout


def dnf(*command):
    return run("dnf", "-y", "--setopt=fedora-cisco-openh264.enabled=0", *command)


def installed():
    return run("rpm", "-q", "--qf", "%{version}", "musify")


def name_of(package):
    """The app had another name up to version 1.0.0."""
    return run("rpm", "-qp", "--qf", "%{name}", package)


def until(check, what, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := check():
            return value
        time.sleep(0.1)
    raise AssertionError(f"waited for {what}")


class Website(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class Publisher:
    """The folder of the source code of one who brings out new versions, and the place online they put them."""

    def __init__(self, folder):
        self.folder = folder / "musify"
        self.keys = folder / "keys"
        self.keys.mkdir(mode=0o700)
        shutil.copytree(ROOT, self.folder, ignore=shutil.ignore_patterns("dist", ".git", "__pycache__", "RPM-GPG-KEY-musify"))
        self.make("key")
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Website, directory=self.folder / "dist" / "repo"))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def make(self, *what):
        run("make", *what, cwd=self.folder, env={**os.environ, "GNUPGHOME": str(self.keys)})

    def publish(self, version=__version__):
        for file, line in (("musify/__init__.py", r'(__version__ = ")[^"]+'), ("packaging/musify.spec", r"(Version: +)\S+")):
            path = self.folder / file
            path.write_text(re.sub(line, rf"\g<1>{version}", path.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        self.make("repo", f"UPDATES=http://127.0.0.1:{self.server.server_port}")
        return self.folder / "dist" / f"musify-{version}-1.noarch.rpm"


class Someone:
    """A person at this computer, with a screen, sound and a song of their own."""

    app = "musify"  # the one they use now

    def __init__(self):
        run("useradd", "-m", "someone")
        self.screen = subprocess.Popen(["Xvfb", "-displayfd", "1", "-screen", "0", "1440x900x24"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        display = ":" + self.screen.stdout.readline().strip()
        self.runtime = pathlib.Path("/tmp/someone")
        self.environment = {"HOME": str(HOME), "XDG_RUNTIME_DIR": str(self.runtime), "DISPLAY": display, "GDK_BACKEND": "x11", "PATH": os.environ["PATH"],
                            "LIBGL_ALWAYS_SOFTWARE": "1", "LANG": "C.UTF-8", "http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
        run("install", "-d", "-m", "700", "-o", "someone", self.runtime)
        self.session = self.start("dbus-run-session", "--", "bash", "-c", SESSION)
        bus = until(lambda: (HOME / "bus").exists() and (HOME / "bus").read_text().strip(), "a session")
        self.environment["DBUS_SESSION_BUS_ADDRESS"] = bus
        self.does("mkdir", "-p", SONG.parent)
        self.does("gst-launch-1.0", "-q", "audiotestsrc", "num-buffers=8000", "!", "audio/x-raw,rate=44100", "!", "flacenc", "!", "filesink", f"location={SONG}")

    def command(self, *command):
        return ["runuser", "-u", "someone", "--", *map(str, command)]

    def start(self, *command, **more):
        return subprocess.Popen(self.command(*command), env=self.environment, cwd=HOME, stdout=subprocess.DEVNULL, **{"stderr": subprocess.DEVNULL, **more})

    def does(self, *command):
        return run(*self.command(*command), env=self.environment, cwd=HOME)

    def asks(self, *question):
        return subprocess.run(self.command("playerctl", "-p", self.app, *question), env=self.environment, capture_output=True, text=True).stdout.strip()

    def opens_it(self, *files, status):
        self.program = self.start(self.app, *files, stderr=subprocess.PIPE, text=True)
        until(lambda: self.asks("status") == status, f"{self.app} to be {status}, not {self.asks('status')}")

    def quits_it(self):
        self.does("dbus-send", "--session", "--type=method_call", f"--dest=org.mpris.MediaPlayer2.{self.app}", "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Quit")
        self.saw_it_end(self.program)

    def saw_it_end(self, program):
        _, said = program.communicate(timeout=20)
        assert program.returncode == 0
        assert "Traceback" not in said, said

    def with_the_library(self, code):
        """Runs `code` with what the installed version makes of the library."""
        return self.does("python3", "-IBc", LIBRARY + code, self.app).strip()

    def has(self):
        return self.with_the_library("print(library.liked_ids(), [p['title'] for p in library.playlists()], library.get('setting.theme'))")


@pytest.fixture(scope="module")
def publisher(tmp_path_factory):
    return Publisher(tmp_path_factory.mktemp("publisher"))


@pytest.fixture(scope="module")
def someone():
    made = Someone()
    yield made
    subprocess.run(made.command("bash", "-c", "kill -- -1"))  # everything they started
    made.session.wait()
    made.screen.terminate()


THEIRS = "['a'] ['Road trip'] dark"


def test_someone_uses_an_older_version(publisher, someone):
    package = publisher.publish()
    dnf("install", OLDER or package)
    someone.app = name_of(OLDER or package)
    someone.with_the_library("""
library.like({"type": "track", "id": "a", "title": "One"}, True)
library.create_playlist("Road trip")
library.put("setting.theme", "dark")
library.close()""")
    someone.opens_it(SONG, status="Playing")
    assert someone.has() == THEIRS


def test_the_new_version_can_be_installed_while_the_older_one_plays(publisher, someone):
    dnf("install" if OLDER else "reinstall", publisher.folder / "dist" / f"musify-{__version__}-1.noarch.rpm")
    assert installed() == __version__
    before = float(someone.asks("position"))
    until(lambda: float(someone.asks("position")) > before + 1, "the music to go on")


def test_the_new_one_has_everything_and_goes_on_where_the_older_one_was(someone):
    older = someone.program
    if someone.app == "musify":
        someone.quits_it()
    else:  # the new one asks it to quit
        someone.app = "musify"
    someone.opens_it(status="Paused")
    if older.returncode is None:
        someone.saw_it_end(older)
    assert someone.asks("metadata", "title") == "Beep"
    assert float(someone.asks("position")) > 1
    assert someone.has() == THEIRS


def test_the_next_version_is_found_online(publisher, someone):
    someone.asks("play")
    publisher.publish("99.0")
    dnf("upgrade", "--refresh", "musify")
    assert installed() == "99.0"
    until(lambda: someone.asks("status") == "Playing", "the music to go on")
    someone.quits_it()
    someone.opens_it(status="Paused")
    assert someone.asks("metadata", "title") == "Beep"
    assert someone.has() == THEIRS
    someone.quits_it()


def test_a_version_that_someone_else_signed_is_refused(publisher, tmp_path):
    tmp_path.chmod(0o700)
    stranger = {**os.environ, "GNUPGHOME": str(tmp_path)}
    run("gpg", "--batch", "--passphrase", "", "--quick-generate-key", "Stranger", "rsa4096", "sign", "never", env=stranger)
    publisher.publish("99.1")
    online = publisher.folder / "dist" / "repo"
    run("rpmsign", "--define", "_gpg_name Stranger", "--resign", online / "musify-99.1-1.noarch.rpm", env=stranger)
    run("createrepo_c", "--quiet", online)
    with pytest.raises(AssertionError, match="(?i)signature|key"):
        dnf("upgrade", "--refresh", "musify")
    assert installed() == "99.0"


def test_the_library_stays_when_musify_goes():
    dnf("remove", "musify")
    assert not os.path.exists("/usr/bin/musify") and not os.path.exists("/usr/share/musify")
    assert not os.path.exists("/etc/yum.repos.d/musify.repo")
    assert (HOME / ".local" / "share" / "musify" / "library.db").exists()
