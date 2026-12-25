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
# People may update their computer, but nobody asks them about a new key while GNOME Software does it in the background.
RULE = """
polkit.addRule(function(action, subject) {
    if (subject.user == "someone" && action.id != "org.rpm.dnf.v0.rpm.Repo.confirm_key") {
        return polkit.Result.YES;
    }
});
"""
# What GNOME Software does then: it has the update prepared, and the next start of the computer installs it. All updates of Fedora are in
# it as well, so one that fails keeps back the others. It says no to a new key, because there is nobody to say whether it is right.
IN_THE_BACKGROUND = """
import sys
from gi.repository import Gio, GLib

bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
loop = GLib.MainLoop()
problems = []


def ask(interface, method, signature="()", *values, path="/org/rpm/dnf/v0"):
    return bus.call_sync("org.rpm.dnf.v0", path, "org.rpm.dnf.v0." + interface, method, GLib.Variant(signature, values), None, 0, 300_000).unpack()


def about_a_key(_bus, _sender, _path, _interface, _signal, values):
    problems.append("asked about the key " + values[1])
    ask("rpm.Repo", "confirm_key", "(sb)", values[1], False, path=session)


def is_prepared(_bus, result):
    try:
        bus.call_finish(result)
    except GLib.Error as error:
        problems.append(error.message)
        problems.extend(ask("Goal", "get_transaction_problems_string", path=session)[0])
    loop.quit()


session, = ask("SessionManager", "open_session", "(a{sv})", {})
bus.signal_subscribe(None, "org.rpm.dnf.v0.Base", "repo_key_import_request", None, None, 0, about_a_key)
ask("rpm.Rpm", "upgrade", "(asa{sv})", ["musify"], {}, path=session)
ask("Goal", "resolve", "(a{sv})", {}, path=session)
bus.call("org.rpm.dnf.v0", session, "org.rpm.dnf.v0.Goal", "do_transaction", GLib.Variant("(a{sv})", ({"offline": GLib.Variant("b", True)},)), None, 0, 300_000, None,
         is_prepared)
loop.run()
if not problems:
    is_ready, problem = ask("Offline", "set_finish_action", "(s)", "reboot", path=session)
    problems.extend([] if is_ready else [problem])
sys.exit("\\n".join(problems) or 0)
"""

pytestmark = pytest.mark.skipif(os.environ.get("THROWAWAY") != "yes", reason="only for a container that is thrown away afterwards")


def run(*command, **more):
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, timeout=400, **more)
    assert done.returncode == 0, f"{command}\n{done.stdout[-3000:]}\n{done.stderr[-3000:]}"
    return done.stdout


def dnf(*command):
    return run("dnf", "-y", "--setopt=fedora-cisco-openh264.enabled=0", *command)


def forget_the_key():
    """dnf has not seen the key of Musify yet."""
    known = [line.split()[0] for line in run("rpmkeys", "--list").splitlines() if "Musify" in line]
    if known:
        run("rpmkeys", "--delete", *known)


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
        shutil.copytree(ROOT, self.folder, ignore=shutil.ignore_patterns("dist", "updates", ".git", "__pycache__", "RPM-GPG-KEY-musify"))
        self.make("key")
        self.online = self.folder / "updates"
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Website, directory=self.online))
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def make(self, *what):
        run("make", *what, cwd=self.folder, env={**os.environ, "GNUPGHOME": str(self.keys)})

    def publish(self, version=__version__):
        for file, line in (("musify/__init__.py", r'(__version__ = ")[^"]+'), ("packaging/musify.spec", r"(Version: +)\S+")):
            path = self.folder / file
            path.write_text(re.sub(line, rf"\g<1>{version}", path.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        self.make("repo", f"UPDATES={self.address}")

    def listed(self):
        """The files that somebody who looks for updates now is told about."""
        return re.findall(r'href="([^"]+)"', (self.online / "repodata" / "repomd.xml").read_text(encoding="utf-8"))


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


@pytest.fixture
def service_of_dnf():
    """GNOME Software works with it. A desktop starts it when somebody needs it."""
    os.makedirs("/run/dbus", exist_ok=True)
    pathlib.Path("/etc/polkit-1/rules.d/00-someone.rules").write_text(RULE, encoding="utf-8")
    programs = []

    def is_there(name):
        question = ["dbus-send", "--system", "--print-reply", "--dest=org.freedesktop.DBus", "/", "org.freedesktop.DBus.NameHasOwner", "string:" + name]
        return "true" in subprocess.run(question, capture_output=True, text=True).stdout

    for name, *command in (("org.freedesktop.DBus", "dbus-daemon", "--system", "--nofork", "--nopidfile"),
                           ("org.freedesktop.PolicyKit1", "/usr/lib/polkit-1/polkitd", "--no-debug"), ("org.rpm.dnf.v0", "dnf5daemon-server")):
        programs.append(subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        until(lambda: is_there(name), name)
    yield
    for program in reversed(programs):
        program.terminate()
        program.wait()
    pathlib.Path("/run/dbus/system_bus_socket").unlink()  # playerctl gives up at one that nobody listens to


@pytest.fixture(scope="module")
def someone():
    made = Someone()
    yield made
    subprocess.run(made.command("bash", "-c", "kill -- -1"))  # everything they started
    made.session.wait()
    made.screen.terminate()


THEIRS = "['a'] ['Road trip'] dark"


def test_someone_uses_an_older_version(publisher, someone):
    publisher.publish()
    dnf("install", OLDER or f"{publisher.address}/musify.rpm")
    someone.app = name_of(OLDER) if OLDER else "musify"
    someone.with_the_library("""
library.like({"type": "track", "id": "a", "title": "One"}, True)
library.create_playlist("Road trip")
library.put("setting.theme", "dark")
library.close()""")
    someone.opens_it(SONG, status="Playing")
    assert someone.has() == THEIRS


def test_the_new_version_can_be_installed_while_the_older_one_plays(publisher, someone):
    dnf("install" if OLDER else "reinstall", f"{publisher.address}/musify.rpm")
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


def test_the_next_version_comes_with_the_updates_of_fedora(publisher, someone, service_of_dnf):
    forget_the_key()
    publisher.publish("97.0")
    dnf("makecache", "--refresh", "--repo=musify")  # Fedora looks for new versions every few hours
    someone.does("python3", "-Ic", IN_THE_BACKGROUND)
    assert installed() == __version__  # until the computer starts again
    run("dnf", "offline", "_execute", env={**os.environ, "DNF_SYSTEM_UPGRADE_NO_REBOOT": "1"})
    assert installed() == "97.0"
    assert someone.has() == THEIRS


def test_dnf_in_a_terminal_asks_only_whether_to_go_on(publisher):
    forget_the_key()
    publisher.publish("98.0")
    said = run("bash", "-c", "dnf --setopt=fedora-cisco-openh264.enabled=0 upgrade --refresh musify 2>&1", input="y\n")
    assert said.count("[y/N]") == 1, said
    assert installed() == "98.0"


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


def test_the_place_online_has_the_last_versions(publisher):
    before = publisher.listed()
    for version in ("99.0.1", "99.0.2"):
        publisher.publish(version)
    packages = sorted(path.name for path in publisher.online.glob("*.rpm"))
    assert packages == ["musify-97.0-1.noarch.rpm", "musify-98.0-1.noarch.rpm", "musify-99.0-1.noarch.rpm", "musify-99.0.1-1.noarch.rpm",
                        "musify-99.0.2-1.noarch.rpm", "musify.rpm"]
    assert (publisher.online / "musify.rpm").read_bytes() == (publisher.online / "musify-99.0.2-1.noarch.rpm").read_bytes()
    assert (publisher.online / "musify.repo").read_text() == pathlib.Path("/etc/yum.repos.d/musify.repo").read_text()
    assert not any((publisher.online / file).exists() for file in before)
    before = publisher.listed()
    publisher.publish("99.0.3")
    now = publisher.listed()
    assert set(now).isdisjoint(before)
    assert all((publisher.online / file).exists() for file in now + before)  # somebody may have read the list a minute ago


def test_a_version_that_someone_else_signed_is_refused(publisher, tmp_path):
    tmp_path.chmod(0o700)
    stranger = {**os.environ, "GNUPGHOME": str(tmp_path)}
    run("gpg", "--batch", "--passphrase", "", "--quick-generate-key", "Stranger", "rsa4096", "sign", "never", env=stranger)
    publisher.publish("99.1")
    run("rpmsign", "--define", "_gpg_name Stranger", "--resign", publisher.online / "musify-99.1-1.noarch.rpm", env=stranger)
    run("createrepo_c", "--quiet", "--excludes", "musify.rpm", publisher.online)
    with pytest.raises(AssertionError, match="(?i)signature|key"):
        dnf("upgrade", "--refresh", "musify")
    assert installed() == "99.0"


def test_the_library_stays_when_musify_goes():
    dnf("remove", "musify")
    assert not os.path.exists("/usr/bin/musify") and not os.path.exists("/usr/share/musify")
    assert not os.path.exists("/etc/yum.repos.d/musify.repo")
    assert (HOME / ".local" / "share" / "musify" / "library.db").exists()
