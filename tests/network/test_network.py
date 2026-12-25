# SPDX-License-Identifier: MIT
"""Music on other computers, with real servers and the desktop's real way to them: a NAS, a cloud, a server, and one that hangs.

run.sh makes them. That is for a container that is thrown away afterwards; ../README.md has the whole command."""

import concurrent.futures
import os
import pathlib
import subprocess
import time

import gi
import pytest

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

from musify import native, reading  # noqa: E402
from musify.backups import Backups  # noqa: E402
from musify.library import Library  # noqa: E402
from musify.local import LocalMusic  # noqa: E402
from musify.native import NativePlayer  # noqa: E402
from musify.pictures import Pictures  # noqa: E402
from musify.reading import Reading  # noqa: E402
from musify.shares import Shares  # noqa: E402

Gst.init(None)

pytestmark = pytest.mark.skipif(os.environ.get("THROWAWAY") != "yes", reason="only for a container that is thrown away afterwards")

MUSIC = {"nas": "smb://nas/music", "cloud": "dav://cloud:8081/dav", "server": "sftp://ann@server:2222/srv/music"}
COPIES = {"nas": "smb://nas/copies", "cloud": "dav://cloud:8081/copies", "server": "sftp://ann@server:2222/srv/copies"}
LOCKED = {"nas": "smb://nas/private", "cloud": "dav://cloud:8081/locked"}
SERVES = {"nas": "smbd", "cloud": "httpd", "server": "sshd-session sftp-server"}
ON_TIME = 0.25  # seconds. Nobody notices when the window stands still for less


class Desk:
    """The window's thread. It knows how long it had to stand still."""

    def __init__(self):
        self.paused = 0
        self.workers = concurrent.futures.ThreadPoolExecutor(4)

    def until(self, check, seconds=30):
        last = begun = time.monotonic()
        while not check():
            now = time.monotonic()
            assert now - begun < seconds, "that takes too long"
            self.paused, last = max(self.paused, now - last), now
            GLib.MainContext.default().iteration(False) or time.sleep(0.004)

    def later(self, work, done):
        def tell(finished):
            GLib.idle_add(lambda: done(finished.result()) and False)
        self.workers.submit(work).add_done_callback(tell)

    def aside(self, work):
        """What `work()` gives, which is done by somebody else."""
        doing = self.workers.submit(work)
        self.until(doing.done)
        return doing.result()

    def asked(self, ask):
        """What `ask(done)` tells."""
        came = []
        ask(lambda *news: came.append(news))
        self.until(lambda: came)
        return came[0][0] if len(came[0]) == 1 else came[0]


def answer(name, password):
    """A listener who is asked for a password, or whether the other computer is the right one."""
    asking, asked = Gio.MountOperation(), []

    def give(asking, *_about):
        asked.append(name)
        asking.set_username(name)
        asking.set_password(password)
        asking.reply(Gio.MountOperationResult.HANDLED if len(asked) == 1 else Gio.MountOperationResult.ABORTED)

    def agree(asking, *_about):
        asking.set_choice(0)
        asking.reply(Gio.MountOperationResult.HANDLED)
    asking.connect("ask-password", give)
    asking.connect("ask-question", agree)
    return asking


@pytest.fixture(scope="module", autouse=True)
def on_the_bus():
    subprocess.run(["gio", "mount", "-l"], check=True, capture_output=True)  # which starts all of it


@pytest.fixture
def desk():
    return Desk()


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "library.db")


@pytest.fixture
def shares(library, desk):
    return Shares(library, desk.later)


@pytest.fixture
def close(desk):
    """Closes a folder, as the end of a session does."""
    def close(address):
        try:
            mount = Gio.File.new_for_uri(address).find_enclosing_mount()
        except GLib.Error:
            return
        desk.asked(lambda done: mount.unmount_with_operation(Gio.MountUnmountFlags.FORCE, None, None, done))
    for address in (*MUSIC.values(), *COPIES.values(), *LOCKED.values()):
        close(address)
    return close


@pytest.fixture
def add(shares, close, desk):
    def add(address, asking=None):
        folder, problem = desk.asked(lambda done: shares.add(address, asking or answer("ann", "wrong"), done))
        assert not problem, problem
        return folder
    return add


@pytest.fixture
def order():
    """Stops one of the servers, so that it only hangs, or lets it go on. That takes more rights than the tests have; see run.sh."""
    stopped = set()

    def order(signal, computer):
        pathlib.Path("/tmp/orders").write_text(f"{signal} {SERVES[computer]}\n")
        assert pathlib.Path("/tmp/done").read_text().strip() == signal
        (stopped.add if signal == "STOP" else stopped.discard)(computer)
    yield order
    for computer in list(stopped):
        order("CONT", computer)


@pytest.fixture(params=MUSIC)
def computer(request):
    return request.param


def test_the_songs_of_another_computer(computer, add, shares, desk, tmp_path):
    folder = add(MUSIC[computer])
    local = LocalMusic(tmp_path / "files.db")
    local.shares, local.pictures = shares, Pictures(tmp_path / "covers.db")
    assert desk.aside(lambda: local.scan([folder])) == {"count": 3, "read": 3, "missing": {}}
    assert desk.aside(lambda: local.scan([folder]))["read"] == 0
    song = next(track for track in local.tracks() if track["title"] == "One")
    assert song["artists"][0]["name"] == "Band"
    assert desk.aside(lambda: local.cover(song["id"].removeprefix("local:")))[1] == "image/png"
    assert shares.name_of(folder).endswith(f" on {computer}") and shares.address_of(folder) == MUSIC[computer]
    assert desk.paused < ON_TIME


@pytest.mark.parametrize("pause", [0, 2])
def test_it_is_opened_again_when_it_is_needed(computer, pause, add, shares, close, desk):
    """After a restart for example, or when the desktop has closed it. For a moment, nothing in there can be read then."""
    folder = add(MUSIC[computer])
    song = os.path.join(folder, "Band", "Band - One.flac")
    size = os.path.getsize(song)
    close(MUSIC[computer])
    end = time.monotonic() + pause
    desk.until(lambda: time.monotonic() >= end)

    def read():
        with shares.open(song) as file:
            return len(file.read())
    assert desk.aside(read) == size
    close(MUSIC[computer])
    assert desk.aside(lambda: shares.connect([folder])) == {}
    assert sorted(os.listdir(folder)) == ["Band", "Long.flac"]
    assert desk.paused < ON_TIME


@pytest.mark.parametrize("computer", LOCKED)
def test_a_password(computer, shares, close, desk):
    def attempt(asking):
        return desk.asked(lambda done: shares.add(LOCKED[computer], asking, done))
    for asking in (None, answer("ann", "wrong")):
        folder, problem = attempt(asking)
        assert not folder and problem.locked
    folder, problem = attempt(answer("ann", "secret"))
    assert not problem and "Band" in os.listdir(folder)
    close(LOCKED[computer])
    wrong = desk.aside(lambda: shares.connect([folder]))
    assert [problem.locked for problem in wrong.values()] == [True], "nobody is asked while there is no window to do that"


@pytest.mark.parametrize("address, says", [
    ("nas/music/Nothing", "There is no folder “music/Nothing” on “nas”"), ("dav://cloud:8081/dav/Nothing", "There is no folder “dav/Nothing” on “cloud”"),
    ("sftp://nobody.invalid/music", "“nobody.invalid” can't be found in your network"), ("sftp://server:9/music", "“server” doesn't share folders in this way"),
    ("nas", "Which folder of “nas”?"),
])
def test_what_may_be_wrong(address, says, shares, close, desk):
    folder, problem = desk.asked(lambda done: shares.add(address, answer("ann", "secret"), done))
    assert (folder, str(problem)) == (None, says)


def test_a_song_while_the_other_computer_hangs(computer, add, shares, order, desk, monkeypatch):
    """And when it goes on again."""
    monkeypatch.setattr(native, "PATIENCE", 4)
    monkeypatch.setattr(reading, "ROOM", 2 * 1024 * 1024)  # or all of the song would be here within a second
    song = os.path.join(add(MUSIC[computer]), "Long.flac")
    news = []

    def play(at):
        news.clear()
        player.load("local:1", Reading(lambda: shares.open(song), ".flac", shares.silent(song)), at, True)

    def heard(kind, seconds=0):
        return any(what == kind and (kind != "time" or data["pos"] > seconds) for what, data in news)
    player = NativePlayer(lambda what, data, _track: news.append((what, data)), Gst.parse_launch("fakesink sync=true"))
    play(0)
    desk.until(lambda: heard("time", 1))
    order("STOP", computer)
    news.clear()
    player.seek(100)
    desk.until(lambda: heard("error"))
    assert [what for what, _ in news if what != "time"] == ["buffering", "error"] and news[-1][1]["reason"] == "away"
    order("CONT", computer)
    shares.look_again()
    play(60)
    desk.until(lambda: heard("time", 61))
    player.stop()
    assert desk.paused < ON_TIME


def test_backups(computer, add, close, library, shares, desk):
    class Clock:
        now = time.time()

        def __call__(self):
            return self.now
    clock = Clock()
    folder = os.path.join(add(COPIES[computer]), "")[:-1]
    backups = Backups(library, clock)
    backups.shares = shares
    desk.aside(lambda: backups.use(folder))
    close(COPIES[computer])
    library.create_playlist("New")
    clock.now += 24 * 3600
    assert desk.aside(backups.keep_up) is None and backups.behind == 0
    made = [name for name in os.listdir(folder) if name in {pathlib.Path(path).name for path in library.get("backups")["made"]}]
    assert len(made) == 2
    for name in made:
        os.unlink(os.path.join(folder, name))
    assert desk.paused < ON_TIME


def test_a_computer_that_announces_itself(shares, close, desk):
    found = []
    end = time.monotonic() + 20
    while ("Attic NAS", "smb://attic.local") not in found and time.monotonic() < end:
        found = desk.asked(shares.computers)
    assert [address for _name, address in found].count("smb://attic.local") == 1
    folder, problem = desk.asked(lambda done: shares.add("smb://attic.local", None, done))
    assert not folder and ("music", "smb://attic.local/music") in problem.folders
    folder, _ = desk.asked(lambda done: shares.add("smb://attic.local/music", None, done))
    assert "Band" in os.listdir(folder) and shares.name_of(folder) == "music on attic"
