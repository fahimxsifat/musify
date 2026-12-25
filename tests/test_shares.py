"""Music folders on another computer. The desktop's part in it is played by a stand-in here; tests/network has the real one."""

import errno
import os
import pathlib
import shutil
import socket
import threading
import time

import pytest

gi = pytest.importorskip("gi")
from gi.repository import Gio, GLib  # noqa: E402

from musify import shares as module  # noqa: E402
from musify.library import Library  # noqa: E402
from musify.shares import ShareError, Shares, Unreadable, mounted, proper, reach  # noqa: E402
from tests.fake_desktop import Desktop  # noqa: E402

NAS = "smb://nas/music"


@pytest.mark.parametrize("typed, address", [
    (NAS, NAS),
    ("  smb://nas/music/ ", NAS),
    ("nas/music", NAS),
    ("nas", "smb://nas"),
    (r"\\nas\music\Rock & Pop", "smb://nas/music/Rock%20&%20Pop"),
    ("//nas/music", NAS),
    ("cifs://nas/music", NAS),
    ("SMB://NAS/Music", "smb://nas/Music"),
    ("https://cloud.example.com/remote.php/dav/files/ann/Music", "davs://cloud.example.com/remote.php/dav/files/ann/Music"),
    ("http://192.168.1.5:8080/dav", "dav://192.168.1.5:8080/dav"),
    ("webdavs://cloud.example.com/Music", "davs://cloud.example.com/Music"),
    ("ssh://ann@server/home/ann/Music", "sftp://ann@server/home/ann/Music"),
    ("sftp://server:2222/srv/Müsik", "sftp://server:2222/srv/M%C3%BCsik"),
    ("sftp://[FE80::1]/srv", "sftp://[fe80::1]/srv"),
    ("smb://ann:secret@nas/music", "smb://ann@nas/music"),  # a password is for the desktop's keyring only
    ("smb://WORKGROUP;ann@nas/music", "smb://WORKGROUP;ann@nas/music"),
])
def test_an_address_as_people_write_it(typed, address):
    assert proper(typed) == address


@pytest.mark.parametrize("typed", ["", "   ", "smb://", "gopher://old/music", "file:///home/ann/Music", "https://", "smb:nas", "/home/ann/Music", "my nas"])
def test_not_an_address(typed):
    with pytest.raises(ShareError):
        proper(typed)


@pytest.mark.parametrize("address, name", [
    (NAS, "music on nas"),
    ("smb://ann@nas/music/Rock%20&%20Pop", "Rock & Pop on nas"),
    ("davs://cloud.example.com/remote.php/dav/files/ann/Music", "Music on cloud.example.com"),
    ("sftp://server", "server"),
    ("dav://192.168.1.5:8080/dav", "dav on 192.168.1.5"),
])
def test_a_name_for_people(address, name):
    assert Shares.named(address) == name


# ---- is there a computer at all?


@pytest.fixture
def port(monkeypatch):
    """Of a server on this computer."""
    with socket.create_server(("127.0.0.1", 0)) as server:
        monkeypatch.setitem(module.PORTS, "smb", server.getsockname()[1])
        yield server.getsockname()[1]


def test_a_computer_that_answers(port):
    assert reach("smb://127.0.0.1/music") is None
    assert reach(f"sftp://ann@127.0.0.1:{port}/music") is None


def test_a_computer_without_shared_folders(port):
    problem = reach("sftp://127.0.0.1:9/music")
    assert "127.0.0.1" in str(problem) and not problem.perhaps


def test_a_computer_that_is_off(monkeypatch):
    def silent(place, timeout):
        assert place == ("nas", 445) and timeout <= 5
        raise TimeoutError
    monkeypatch.setattr(socket, "create_connection", silent)
    problem = reach(NAS)
    assert "nas" in str(problem) and "switched on" in str(problem) and not problem.perhaps


@pytest.mark.parametrize("address, perhaps", [(NAS, True), ("sftp://nas/music", False)])
def test_a_name_that_nobody_knows(monkeypatch, address, perhaps):
    """Windows has a way of its own to find computers, which the desktop knows as well."""
    def unknown(*_args, **_more):
        raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
    monkeypatch.setattr(socket, "create_connection", unknown)
    problem = reach(address)
    assert "“nas”" in str(problem) and problem.perhaps == perhaps


def test_a_cloud_may_be_behind_a_proxy(monkeypatch):
    monkeypatch.setattr(socket, "create_connection", None)
    assert reach("davs://cloud.example.com/Music") is None


# ---- which files are on another computer


MOUNTS = r"""
24 1 0:22 / / rw,relatime shared:1 - btrfs /dev/nvme0n1p3 rw,ssd
90 24 0:51 / /home rw,relatime shared:2 - btrfs /dev/nvme0n1p3 rw,ssd
91 24 0:60 / /mnt/nas rw,relatime shared:3 - nfs4 nas:/volume1 rw,vers=4.2
92 91 0:61 / /mnt/nas/usb rw - ext4 /dev/sdb1 rw
93 24 0:62 / /mnt/my\040cloud rw - fuse.rclone cloud: rw
94 24 0:63 / /srv/films rw - cifs //nas/films rw
95 24 0:64 / /run/user/1000/gvfs rw,nosuid,nodev - fuse.gvfsd-fuse gvfsd-fuse rw
96 24 0:65 / /home/ann/old rw - autofs systemd-1 rw
"""


@pytest.mark.parametrize("path, folder", [
    ("/home/ann/Music/a.mp3", None), ("/mnt/nas/Music/a.mp3", "/mnt/nas"), ("/mnt/nas", "/mnt/nas"), ("/mnt/nas/usb/a.mp3", None),
    ("/mnt/nas2/a.mp3", None), ("/mnt/my cloud/a.mp3", "/mnt/my cloud"), ("/srv/films/a.mp3", "/srv/films"),
    ("/run/user/1000/gvfs/smb-share:server=nas,share=music/a.mp3", "/run/user/1000/gvfs"),
    ("/home/ann/old/a.mp3", "/home/ann/old"),  # to look closer would connect it
])
def test_files_on_another_computer(monkeypatch, tmp_path, path, folder):
    mounts = tmp_path / "mountinfo"
    mounts.write_text(MOUNTS.strip())
    monkeypatch.setattr(module, "MOUNTS", mounts)
    assert mounted(path) == folder


def test_without_knowing_the_disks_everything_is_here(monkeypatch):
    monkeypatch.setattr(module, "MOUNTS", pathlib.Path("/nowhere"))
    assert mounted("/mnt/nas/a.mp3") is None


# ---- opening folders


@pytest.fixture
def shelf(tmp_path):
    library = Library(tmp_path / "library.db")
    yield library
    library.close()


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "PAUSE", 0.001)
    monkeypatch.setattr(module, "MISSING_FOR", 0.05)
    return Desktop(tmp_path)


@pytest.fixture
def make(shelf, desktop):
    return lambda: Shares(shelf, lambda work, done: done(work()), desktop)


@pytest.fixture
def shares(make):
    return make()


def add(shares, address=NAS, asking=None):
    came = []
    shares.add(address, asking, lambda folder, problem: came.append((folder, problem)))
    assert len(came) == 1
    return came[0]


def wake(shares, folder, asking=None):
    came = []
    shares.wake(folder, asking, came.append)
    assert len(came) == 1
    return came[0]


def wake_all(shares, folders):
    came = []
    shares.wake_all(folders, came.append)
    assert len(came) == 1
    return came[0]


def test_a_folder_is_opened_by_the_desktop_and_remembered(shares, desktop, make):
    asking = object()
    folder, problem = add(shares, r"\\nas\music", asking)
    assert problem is None and desktop.asked == [(NAS, asking)] and os.path.isdir(folder)
    assert shares.address_of(folder) == NAS and shares.name_of(folder) == "music on nas"
    assert make().address_of(folder) == NAS, "at the next start too"


def test_what_is_remembered_is_what_the_computer_shares(shares, desktop):
    """The folder in it is a folder like any other. So two of them are not opened twice."""
    rock, _ = add(shares, "smb://nas/music/Rock%20&%20Pop")
    jazz, _ = add(shares, "smb://nas/music/Jazz")
    assert list(shares.all().values()) == [NAS] and list(shares.all()) == [os.path.dirname(rock)]
    assert shares.address_of(rock) == "smb://nas/music/Rock%20&%20Pop" and shares.name_of(rock) == "Rock & Pop on nas"
    assert shares.name_of(jazz) == "Jazz on nas" and shares.name_of(os.path.dirname(jazz)) == "music on nas"


def test_a_folder_that_nobody_can_open(shares, desktop):
    desktop.down.add("nas")
    folder, problem = add(shares)
    assert folder is None and str(problem) == "No route to host" and shares.all() == {}
    folder, problem = add(shares, "gopher://old/music")
    assert folder is None and "gopher" in str(problem) and desktop.asked == [(NAS, None)]


@pytest.mark.parametrize("address, kind, message, says", [
    ("smb://nas/music/Rock", "FAILED", "Failed to mount Windows share: No such file or directory", "There is no folder “music/Rock” on “nas”"),
    ("dav://cloud.local/dav/A%20b", "NOT_FOUND", "HTTP Error: Not Found", "There is no folder “dav/A b” on “cloud”"),
    ("dav://cloud/", "NOT_FOUND", "HTTP Error: Not Found", "HTTP Error: Not Found"),
    ("dav://cloud/dav", "FAILED", "Not a WebDAV enabled share", "Not a WebDAV enabled share"),
    ("nfs://nas/music", "NOT_MOUNTED", "volume doesn’t implement mount", "Your desktop can't open such folders. The package gvfs-nfs teaches it to."),
    ("sftp://nas/music", "PERMISSION_DENIED", "Permission denied", "“nas” wants a password"),
])
def test_what_the_desktop_says_in_words_that_help(address, kind, message, says):
    assert str(module.Desktop._trouble(address, getattr(Gio.IOErrorEnum, kind), message, True, [])) == says


def test_nobody_is_asked_for_a_password_when_the_computer_is_off(shares, desktop):
    desktop.unreachable["nas"] = off = ShareError("It is off")
    assert add(shares, asking=object()) == (None, off) and desktop.asked == []


def test_a_name_that_perhaps_only_the_desktop_knows(shares, desktop):
    desktop.unreachable["nas"] = unknown = ShareError("Nobody knows it", perhaps=True)
    folder, problem = add(shares)
    assert folder and not problem
    desktop.start_anew()
    desktop.down.add("nas")
    assert add(shares) == (None, unknown), "that says more than the desktop"


def test_a_folder_that_the_computer_does_not_have(shares, desktop):
    desktop.empty.add("nas")
    folder, problem = add(shares, "smb://nas/music/Jazz")
    assert folder is None and "Jazz" in str(problem) and "nas" in str(problem) and shares.all() == {}


def test_a_folder_may_take_a_moment_to_show_up(shares, desktop, monkeypatch):
    monkeypatch.setattr(module, "MISSING_FOR", 5)
    desktop.empty.add("nas")
    slow = threading.Timer(0.1, lambda: os.makedirs(desktop.path(NAS)))
    slow.start()
    folder, problem = add(shares)
    slow.join()
    assert folder and not problem


def test_a_whole_computer_offers_its_folders(shares, desktop):
    asking = object()
    desktop.offers["nas"] = [("music", NAS), ("films", "smb://nas/films")]
    folder, problem = add(shares, "nas", asking)
    assert folder is None and problem.folders == desktop.offers["nas"] and "nas" in str(problem)
    assert shares.all() == {} and desktop.asked == [("smb://nas", asking)]


def test_computers_that_the_desktop_finds_in_the_network(shares, desktop):
    came = []
    desktop.nearby = [("Study (File Sharing)", "smb://study.local:445/"), ("Attic (NAS) (File Sharing)", "smb://attic.local:445/"),
                      ("Attic (NAS) (Remote Login)", "sftp://attic.local:22/"), ("Attic (NAS) (dav+sd)", "dav+sd://Attic._webdav._tcp.local"),
                      ("Windows Network", "smb:///"), ("LAPTOP", "smb://192.168.1.7/"), ("LAPTOP", "smb://192.168.1.7/"), ("other", "smb://other:4450/")]
    shares.computers(came.append)
    assert came == [[("Attic (NAS)", "smb://attic.local"), ("LAPTOP", "smb://192.168.1.7"), ("other", "smb://other:4450"), ("Study", "smb://study.local")]], \
        "those that share folders like a NAS does"


def test_the_ending_that_all_have_is_left_out(shares, desktop):
    folder, _ = add(shares, "smb://attic.local/music")
    assert shares.name_of(folder) == "music on attic" and shares.address_of(folder) == "smb://attic.local/music"
    assert str(shares.silent(folder)) == "“attic” doesn't answer"


def test_the_only_folder_of_a_computer(shares, desktop):
    desktop.offers["nas"] = [("music", NAS)]
    folder, problem = add(shares, "nas")
    assert problem is None and shares.address_of(folder) == NAS


def test_a_computer_that_offers_nothing(shares, desktop):
    desktop.offers["nas"] = []
    folder, problem = add(shares, "nas")
    assert folder is None and "nas" in str(problem) and not problem.folders


def test_a_computer_may_be_one_folder(shares, desktop):
    folder, problem = add(shares, "sftp://nas")
    assert problem is None and shares.name_of(folder) == "nas" and shares.address_of(folder) == "sftp://nas"
    music, _ = add(shares, "sftp://nas/home/ann/Music")
    assert shares.name_of(music) == "Music on nas" and shares.address_of(music) == "sftp://nas/home/ann/Music"


def test_a_desktop_that_cannot_show_them_as_folders(shares, desktop, monkeypatch):
    monkeypatch.setattr(desktop, "path", lambda address: None)
    folder, problem = add(shares)
    assert folder is None and "gvfs-fuse" in str(problem)


def test_something_that_was_chosen_in_the_dialog_of_the_desktop(shares, desktop, tmp_path):
    desktop.mount("smb://nas/music/Rock", None, lambda problem: None)
    rock = desktop.path("smb://nas/music/Rock")
    shares.keep(rock + "/a.mp3")
    shares.keep(str(tmp_path / "Music"))
    shares.keep("/home/ann/gvfs/Music")
    assert shares.all() == {os.path.dirname(rock): NAS}, "the others are on this computer"


def test_a_folder_is_connected_again_without_a_question(shares, desktop, make):
    folder, _ = add(shares, "smb://nas/music/Rock", asking=object())
    desktop.start_anew()
    again = make()
    assert wake(again, folder + "/a.mp3") is None and os.path.isdir(again.holding(folder)) and desktop.asked == [(NAS, None)]


def test_a_folder_on_this_computer_needs_no_waking(shares, desktop):
    assert wake(shares, "/home/ann/Music") is None and wake_all(shares, ["/home/ann/Music"]) == {} and desktop.asked == []


def test_waking_all_of_them(shares, desktop):
    folders = [add(shares, f"smb://{host}/music/{name}")[0] for host, name in (("nas", "Rock"), ("nas", "Jazz"), ("attic", ""), ("cellar", ""), ("shed", ""))]
    desktop.start_anew()
    desktop.down.add("attic")
    desktop.wants_password.add("cellar")
    problems = wake_all(shares, ["/home/ann/Music", *folders[:4]])
    assert set(problems) == {folders[2], folders[3]} and problems[folders[3]].locked and not problems[folders[2]].locked
    assert sorted(address for address, _asking in desktop.asked) == ["smb://attic/music", "smb://cellar/music", NAS], "each once, and only those"


def test_two_who_want_the_same_folder_wait_for_it_together(shelf, desktop):
    waiting, came = [], []
    shares = Shares(shelf, lambda work, done: waiting.append((work, done)), desktop)
    shelf.put("shares", {"/gvfs/a": NAS})
    shares.wake("/gvfs/a/1.mp3", None, lambda problem: came.append(("one", problem)))
    shares.wake("/gvfs/a/2.mp3", None, lambda problem: came.append(("two", problem)))
    assert len(waiting) == 1 and came == []
    work, done = waiting.pop()
    done(work())
    assert came == [("one", None), ("two", None)] and len(desktop.asked) == 1
    shares.wake("/gvfs/a/1.mp3", None, came.append)
    assert len(waiting) == 1, "the next one is a new try"


def test_whoever_can_be_asked_is_asked_even_if_a_try_without_a_question_is_on_its_way(shelf, desktop):
    waiting, came, asking = [], [], object()
    shares = Shares(shelf, lambda work, done: waiting.append((work, done)), desktop)
    shelf.put("shares", {"/gvfs/a": NAS})
    desktop.wants_password.add("nas")
    shares.wake("/gvfs/a", None, lambda problem: came.append(("quiet", problem and problem.locked)))
    shares.wake("/gvfs/a", asking, lambda problem: came.append(("asked", problem)))
    while waiting:
        work, done = waiting.pop()
        done(work())
    assert came == [("quiet", True), ("asked", None)] and desktop.asked == [(NAS, None), (NAS, asking)]


def test_which_share_a_song_is_in(shares):
    folder, _ = add(shares)
    assert shares.holding(folder) == shares.holding(folder + "/Rock/a.mp3") == folder
    assert shares.holding(folder + "2/a.mp3") is None and shares.holding("/home/ann/Music/a.mp3") is None
    assert shares.name_of("/home/ann/Music") == "/home/ann/Music" and shares.address_of("/home/ann/Music") is None


def test_what_is_far_away(shares, tmp_path, monkeypatch):
    folder, _ = add(shares)
    assert shares.line_to(f"{folder}/a.mp3") == folder and shares.line_to(str(tmp_path / "a.mp3")) is None
    (tmp_path / "mounts").write_text("22 1 0:20 / /srv/nas rw - nfs4 nas:/music rw\n")
    monkeypatch.setattr(module, "MOUNTS", tmp_path / "mounts")
    assert shares.line_to("/srv/nas/a.mp3") == "/srv/nas", "the system has mounted that one"


# ---- songs in them, for those who can wait


class Reader:
    """Opens a song like a reader does: not on the window's thread, which goes on meanwhile."""

    def __init__(self, shares, path):
        self.file = self.problem = None

        def work():
            try:
                self.file = shares.open(path)
            except ShareError as problem:
                self.problem = problem
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        end = time.monotonic() + 5
        while thread.is_alive():
            assert time.monotonic() < end, "it waits forever"
            GLib.MainContext.default().iteration(False) or time.sleep(0.001)


@pytest.fixture
def song(shares):
    folder, _ = add(shares)
    path = pathlib.Path(folder, "a.mp3")
    path.write_bytes(b"music")
    return str(path)


def test_opening_a_song(shares, desktop, song):
    desktop.asked.clear()
    with Reader(shares, song).file as file:
        assert file.read() == b"music" and desktop.asked == []


def test_a_song_on_this_computer(shares, tmp_path):
    path = tmp_path / "b.mp3"
    path.write_bytes(b"other music")
    assert Reader(shares, str(path)).file.read() == b"other music"
    gone = Reader(shares, str(tmp_path / "c.mp3")).problem
    assert "no longer there" in str(gone) and isinstance(gone, Unreadable), "there is no point in waiting"


def test_opening_a_song_connects_its_folder_again(shares, desktop, song):
    folder = os.path.dirname(song)
    desktop.opened.clear()
    shutil.move(folder, folder + ".away")
    mount = desktop.mount

    def connect(address, asking, done):
        shutil.move(folder + ".away", folder)
        mount(address, asking, done)
    desktop.mount = connect
    assert Reader(shares, song).file.read() == b"music" and desktop.asked == [(NAS, None)] * 2


def test_a_song_that_was_deleted(shares, desktop, song):
    os.remove(song)
    gone = Reader(shares, song).problem
    assert "no longer there" in str(gone) and isinstance(gone, Unreadable) and desktop.asked == [(NAS, None)], "it wasn't opened again"


def test_a_song_that_nobody_may_read(shares, song, monkeypatch):
    tries = []

    def closed(path, *_args, **_more):
        tries.append(path)
        raise PermissionError(errno.EACCES, "Permission denied")
    monkeypatch.setattr(module, "open", closed, raising=False)
    problem = Reader(shares, song).problem
    assert isinstance(problem, Unreadable) and "allowed" in str(problem) and len(tries) == 1


def test_a_folder_that_only_seems_to_be_open(shares, desktop, song, monkeypatch):
    """The kernel remembers for a second what was there, and what wasn't."""
    monkeypatch.setattr(module, "MISSING_FOR", 5)
    desktop.opened.clear()
    os.rename(song, song + ".away")
    mount = desktop.mount

    def connect(address, asking, done):
        threading.Timer(0.1, lambda: os.rename(song + ".away", song)).start()
        mount(address, asking, done)
    desktop.mount = connect
    assert Reader(shares, song).file.read() == b"music" and len(desktop.asked) == 2


@pytest.fixture
def dazed(monkeypatch):
    """For the first moments after the desktop has opened a folder, it gives nothing but errors."""
    def begin(looks, what="stat", problem=OSError(errno.EIO, "Input/output error")):
        def look(path, *args, look=getattr(os, what), **more):
            if "gvfs" in str(path) and left:
                left.pop()
                raise problem
            return look(path, *args, **more)
        left = [None] * looks
        monkeypatch.setattr(os, what, look)
        return left
    return begin


def test_a_folder_that_is_dazed_at_first(shares, desktop, song, dazed, monkeypatch):
    monkeypatch.setattr(module, "APPEARS_WITHIN", 5)
    desktop.start_anew()
    desktop.empty.add("nas")
    mount = desktop.mount

    def connect(address, asking, done):
        os.makedirs(os.path.dirname(song))
        pathlib.Path(song).write_bytes(b"music")
        dazed(100)
        mount(address, asking, done)
    desktop.mount = connect
    assert Reader(shares, song).file.read() == b"music"


def test_a_song_on_a_computer_that_is_off(shares, desktop, song):
    desktop.unreachable["nas"] = off = ShareError("It is off")
    problem = Reader(shares, song).problem
    assert problem is off, "the folder may still look as if it was open, and reading there would take forever"
    assert not isinstance(problem, Unreadable)


def test_what_is_said_of_a_computer_that_does_not_answer(shares, song, tmp_path):
    assert str(shares.silent(song)) == "“nas” doesn't answer"
    assert str(shares.silent(str(tmp_path / "mounted by the system.mp3"))) == "The other computer doesn't answer"


def test_a_song_in_a_folder_that_wants_a_password(shares, desktop, song):
    desktop.wants_password.add("nas")
    desktop.opened.clear()
    shutil.rmtree(os.path.dirname(song))
    problem = Reader(shares, song).problem
    assert problem.locked and str(problem)


def test_the_first_try_after_a_pause_may_fail(shares, song, monkeypatch):
    """The desktop only notices then that the line is a new one."""
    tries = []

    def flaky(path, *args, **more):
        tries.append(path)
        if len(tries) < 3:
            raise OSError(errno.EIO, "Input/output error")
        return open(path, *args, **more)
    monkeypatch.setattr(module, "open", flaky, raising=False)
    assert Reader(shares, song).file.read() == b"music" and tries == [song] * 3


def test_whether_it_is_worth_a_try(shares, desktop, song):
    """Somebody who only wants to know asks the other computer now and then, and not for each of a thousand covers."""
    desktop.looked.clear()
    assert shares.answers(song) and shares.answers(song) and desktop.looked == [NAS]
    desktop.unreachable["nas"] = ShareError("It is off")
    shares.look_again()
    assert not shares.answers(song) and not shares.answers(song) and desktop.looked == [NAS] * 2
    assert shares.answers("/home/ann/Music/a.mp3") and len(desktop.looked) == 2


# ---- whatever else there is to do with files


@pytest.fixture
def stuck():
    """A file that nobody gets any further with."""
    forever = threading.Event()
    yield forever.wait
    forever.set()


def test_files_of_this_computer_are_read_right_away(shares, tmp_path):
    assert shares.wait_for(str(tmp_path / "a.mp3"), threading.current_thread) is threading.current_thread()


def test_files_of_others_are_read_on_the_side(shares, song):
    assert shares.wait_for(song, lambda: (threading.current_thread(), pathlib.Path(song).read_bytes())) != (threading.current_thread(), b"music")


def test_what_goes_wrong_there_is_passed_on(shares, song):
    with pytest.raises(FileNotFoundError):
        shares.wait_for(song, lambda: os.stat(song + ".gone"))


def test_nobody_waits_forever(shares, song, stuck, monkeypatch):
    monkeypatch.setattr(module, "WAITS", 0.05)
    with pytest.raises(OSError, match="“nas” doesn't answer"):
        shares.wait_for(song, stuck)
    assert shares.wait_for(song, lambda: "fine") == "fine", "one slow file is no reason to give up on all the others"
    for _ in range(module.STRIKES):
        with pytest.raises(OSError, match="doesn't answer"):
            shares.wait_for(song, stuck)
    assert not shares.answers(song), "but this looks as if that computer hangs, even if it still can be reached"
    tried = []
    with pytest.raises(TimeoutError, match="doesn't answer"):
        shares.wait_for(song, lambda: tried.append(True))
    shares.look_again()
    shares.wait_for(song, lambda: tried.append(True))
    assert tried == [True]


def test_a_computer_that_is_off_is_not_asked(shares, desktop, song):
    desktop.unreachable["nas"] = ShareError("It is off")
    tried = []
    with pytest.raises(TimeoutError, match="It is off") as problem:  # whoever goes through a folder can stop then
        shares.wait_for(song, lambda: tried.append(True))
    assert problem.value.strerror == "It is off"
    assert tried == []


def test_what_the_system_has_mounted_may_hang_as_well(shares, stuck, tmp_path, monkeypatch):
    (tmp_path / "mounts").write_text("22 1 0:20 / /srv/nas rw - nfs4 nas:/music rw\n")
    monkeypatch.setattr(module, "MOUNTS", tmp_path / "mounts")
    monkeypatch.setattr(module, "WAITS", 0.05)
    assert shares.answers("/srv/nas/a.mp3") and shares.wait_for("/srv/nas/a.mp3", lambda: 1) == 1
    for _ in range(module.STRIKES):
        with pytest.raises(OSError, match="The other computer doesn't answer"):
            shares.wait_for("/srv/nas/a.mp3", stuck)
    assert not shares.answers("/srv/nas/b.mp3") and shares.answers(str(tmp_path / "c.mp3"))


def test_one_computer_does_not_hold_up_another(shares, desktop, song):
    """Whoever wants something from the cloud needn't wait until it is known that the NAS is off."""
    cloud, _ = add(shares, "davs://cloud.example.com/Music")
    shares.look_again()
    looking, looked = threading.Event(), threading.Event()

    def reach(address):
        if "nas" in address:
            looking.set()
            looked.wait(5)
        return None
    desktop.reach = reach
    other = threading.Thread(target=shares.answers, args=(song,))
    other.start()
    looking.wait(5)
    begun = time.monotonic()
    assert shares.answers(f"{cloud}/b.mp3") and time.monotonic() - begun < 1
    looked.set()
    other.join()


def aside(work):
    """What `work()` gives on another thread, while the window's goes on."""
    came = []
    thread = threading.Thread(target=lambda: came.append(work()), daemon=True)
    thread.start()
    end = time.monotonic() + 5
    while thread.is_alive():
        assert time.monotonic() < end, "it waits forever"
        GLib.MainContext.default().iteration(False) or time.sleep(0.001)
    return came[0]


def test_connecting_everything_before_it_is_looked_through(shares, desktop, tmp_path):
    first, _ = add(shares)
    second, _ = add(shares, "davs://cloud.example.com/Music")
    desktop.start_anew()
    desktop.down.add("cloud.example.com")
    wrong = aside(lambda: shares.connect([f"{first}/Rock", second, str(tmp_path)]))
    assert list(wrong) == [shares.holding(second)] and "No route" in str(wrong[shares.holding(second)])
    assert sorted(address for address, _asking in desktop.asked) == ["davs://cloud.example.com", NAS]
    assert aside(lambda: shares.connect([str(tmp_path)])) == {}


@pytest.mark.parametrize("what", ["stat", "listdir"])
def test_connecting_takes_until_the_folders_can_be_read(shares, desktop, dazed, monkeypatch, what):
    """The system remembers for a second that there is a folder. Only what is in there has to come from the other computer."""
    monkeypatch.setattr(module, "APPEARS_WITHIN", 5)
    folder, _ = add(shares)
    desktop.start_anew()
    left = dazed(30, what)
    assert aside(lambda: shares.connect([folder])) == {} and left == []


def test_a_folder_that_nobody_may_look_into(shares, desktop, dazed):
    """It is there, and whoever wants to read it will hear why that isn't possible."""
    dazed(1, "listdir", PermissionError(errno.EACCES, "Permission denied"))
    folder, problem = add(shares)
    assert folder and not problem


def test_working_in_a_folder_that_has_to_be_opened(shares, desktop):
    folder, _ = add(shares)
    desktop.start_anew()
    (thread, inside), window = aside(lambda: shares.work_in(folder, lambda: (threading.current_thread(), os.listdir(folder)))), threading.current_thread()
    assert inside == [] and thread is not window and desktop.asked == [(NAS, None)]


def test_working_in_a_folder_that_cannot_be_opened(shares, desktop):
    folder, _ = add(shares)
    desktop.start_anew()
    desktop.wants_password.add("nas")
    problem = aside(lambda: pytest.raises(OSError, shares.work_in, folder, os.getpid)).value
    assert problem.strerror == "“nas” wants a password"


def test_saving_something_may_take_longer_than_reading(shares, desktop, stuck, monkeypatch):
    monkeypatch.setattr(module, "WAITS", 0.01)
    monkeypatch.setattr(module, "SAVES_WITHIN", 0.3)
    folder, _ = add(shares)
    assert aside(lambda: shares.work_in(folder, lambda: time.sleep(0.05) or "saved")) == "saved"
    assert "doesn't answer" in str(aside(lambda: pytest.raises(OSError, shares.work_in, folder, stuck)).value)


def test_working_in_a_folder_of_this_computer(shares, desktop, tmp_path):
    assert shares.work_in(str(tmp_path), threading.current_thread) is threading.current_thread() and desktop.asked == []


def test_a_desktop_that_does_not_come_back(shares, desktop, song, monkeypatch):
    monkeypatch.setattr(module, "WAKES_WITHIN", 0.1)
    desktop.mount = lambda *_: None
    wrong = aside(lambda: shares.connect([os.path.dirname(song)]))
    assert list(wrong) == [os.path.dirname(song)] and "doesn't answer" in str(wrong[os.path.dirname(song)])
