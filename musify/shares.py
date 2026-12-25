# SPDX-License-Identifier: MIT
"""Music on another computer: a NAS, a server, a cloud. The desktop opens it (GVfs) and asks for the password, which it can keep.
What is open then looks like a folder of this computer, so the rest of Musify reads it like any other. The difference is that
reading may take long, and that the other computer may be off."""

import contextlib
import errno
import os
import pathlib
import queue
import re
import socket
import stat
import threading
import time
import urllib.parse

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib  # noqa: E402

from .words import tr  # noqa: E402

KEPT = "shares"  # where the library keeps {what is open: its address}
MEANT = {  # how people and other programs call them, and how the desktop does
    "smb": "smb", "cifs": "smb", "dav": "dav", "http": "dav", "webdav": "dav", "davs": "davs", "https": "davs", "webdavs": "davs",
    "sftp": "sftp", "ssh": "sftp", "ftp": "ftp", "nfs": "nfs", "afp": "afp"}
PORTS = {"smb": 445, "sftp": 22, "ftp": 21, "nfs": 2049, "afp": 548}  # not of clouds: there may be a proxy on the way to them
TEACHES = {"smb": "gvfs-smb", "nfs": "gvfs-nfs", "afp": "gvfs-afp"}  # which package has it
UNTOUCHED = "/!$&'()*+,;=:@"  # by GLib, when it writes an address
OPENED = re.compile(r"(.*?/\.?gvfs/[a-z0-9-]+:[^/]+)(?:/|$)")  # what the desktop opens in one go: below it are folders like any others
MANY = 100  # folders of a computer, read in one go

MOUNTS = pathlib.Path("/proc/self/mountinfo")
ELSEWHERE = {"nfs", "nfs4", "cifs", "smb3", "smbfs", "smbnetfs", "9p", "afs", "ceph", "glusterfs", "davfs", "davfs2", "autofs", "gvfsd-fuse",
             "sshfs", "rclone", "s3fs", "curlftpfs", "google-drive-ocamlfuse", "onedriver", "jmtpfs"}

# In seconds:
ANSWERS_WITHIN = 5
WAKES_WITHIN = 40
APPEARS_WITHIN = 5  # a folder that the desktop has just opened. There can be errors for the first two
MISSING_FOR = 1.5  # what isn't there after that never will be. The kernel remembers for a second that there was nothing
GOOD_FOR, BAD_FOR = 10, 30  # what was found out about a computer
SURELY_BAD_FOR = 2  # and for somebody who really wants a song
WAITS = 20  # for one step with a file. A cloud may need some of that for a song with a large picture.
SAVES_WITHIN = 300  # sending something there can take much longer
TRIES, PAUSE = 8, 0.3
STRIKES = 2  # so many of those steps in a row that came to nothing, and a computer is taken for one that hangs


class ShareError(Exception):
    """Something the listener should be told; without a text they know it already. `locked` if a password is missing, `perhaps` if
    it is worth a try all the same. `folders` has (name, address) of those to choose from."""

    def __init__(self, text, locked=False, perhaps=False, folders=()):
        super().__init__(text)
        self.locked, self.perhaps, self.folders = locked, perhaps, list(folders)


class Unreadable(ShareError):
    """This is about a file and not about the way to it, so there is no point in trying again."""


def no_address():
    return ShareError(tr("That isn't the address of a folder on the network. It looks like smb://nas/music"))


def no_folder(folder, computer):
    return ShareError(tr("There is no folder “{folder}” on “{computer}”", folder=folder, computer=computer))


def proper(typed):
    """The address as the desktop wants it, from what people write or copy. Without a password: that is for the desktop's keyring."""
    text = typed.strip().replace("\\", "/")
    kind, sign, rest = text.partition("://")
    if not sign:
        kind, rest = "smb", text.lstrip("/") if text.startswith("//") else text
    kind = kind.lower()
    if kind not in MEANT:
        raise ShareError(tr("Musify can't open “{kind}” folders", kind=kind)) if re.fullmatch(r"[a-z][a-z0-9+.-]*", kind) else no_address()
    host, _, path = rest.partition("/")
    user, at, host = host.rpartition("@")
    if not re.fullmatch(r"(\[[0-9a-f:.]+\]|[\w.-]+)(:\d{1,5})?", host.lower()):
        raise no_address()
    path = urllib.parse.unquote("/".join(filter(None, path.split("/"))))
    return f"{MEANT[kind]}://{user.partition(':')[0]}{at}{host.lower()}" + (f"/{urllib.parse.quote(path, safe=UNTOUCHED)}" if path else "")


def parts(address):
    """What the computer is called, and which of its folders that is."""
    place = urllib.parse.urlsplit(address)
    return (place.hostname or "").removesuffix(".local"), urllib.parse.unquote(place.path).strip("/")


def reach(address):
    """What is wrong with that computer, or None. The desktop would ask for the password first, even of one that doesn't exist, and
    whoever reads from one that is off waits for minutes. This takes a few seconds at most."""
    place, name = urllib.parse.urlsplit(address), parts(address)[0]
    if place.scheme not in PORTS:
        return None
    try:
        socket.create_connection((place.hostname, place.port or PORTS[place.scheme]), timeout=ANSWERS_WITHIN).close()
    except socket.gaierror:
        return ShareError(tr("“{name}” can't be found in your network", name=name), perhaps=place.scheme == "smb")
    except ConnectionRefusedError:
        return ShareError(tr("“{name}” doesn't share folders in this way", name=name))
    except OSError:
        return ShareError(tr("“{name}” doesn't answer. Is it switched on?", name=name))
    return None


def mounted(path):
    """Where the system has put the disk with a file, if that is one of another computer. This doesn't touch the file."""
    try:
        mounts = MOUNTS.read_text(errors="surrogateescape")
    except OSError:
        return None
    nearest = kind = ""
    for line in mounts.splitlines():
        place, _, about = line.partition(" - ")
        folder = re.sub(r"\\(\d{3})", lambda found: chr(int(found[1], 8)), place.split()[4])
        if len(folder) >= len(nearest) and f"{path}/".startswith(folder.rstrip("/") + "/"):
            nearest, kind = folder, about.split()[0]
    return nearest if kind.removeprefix("fuse.") in ELSEWHERE else None


class Desktop:
    """What GVfs does. All of it is for the window's thread, because calls from any other end the program now and then. So nothing
    here waits for an answer."""

    reach = staticmethod(reach)  # this one waits, but has nothing to do with GVfs

    @staticmethod
    def mount(address, asking, done):
        """`asking` talks to the listener. Without it a password that the keyring has is used, and nobody is asked for any other."""
        place, asked, quiet = Gio.File.new_for_uri(address), [], not asking
        if quiet:
            asking = Gio.MountOperation()
            for question in ("ask-password", "ask-question"):
                asking.connect(question, lambda operation, *_: asked.append(True) or operation.reply(Gio.MountOperationResult.UNHANDLED))

        def opened(_place, result):
            try:
                place.mount_enclosing_volume_finish(result)
            except GLib.Error as error:
                kind = error.code if error.matches(Gio.io_error_quark(), error.code) else None
                if kind != Gio.IOErrorEnum.ALREADY_MOUNTED:
                    return done(Desktop._trouble(address, kind, error.message, quiet, asked))
            return done(None)
        place.mount_enclosing_volume(Gio.MountMountFlags.NONE, asking, None, opened)

    @staticmethod
    def _trouble(address, kind, message, quiet, asked):
        """An error of GVfs in words that help."""
        scheme = urllib.parse.urlsplit(address).scheme
        host, inside = parts(address)
        closed = kind in (Gio.IOErrorEnum.FAILED_HANDLED, Gio.IOErrorEnum.CANCELLED, Gio.IOErrorEnum.PERMISSION_DENIED)
        if asked or closed:
            return ShareError(tr("“{name}” wants a password", name=host) if quiet else "", locked=True)  # or the listener has closed the question
        if kind in (Gio.IOErrorEnum.NOT_MOUNTED, Gio.IOErrorEnum.NOT_SUPPORTED):
            return ShareError(tr("Your desktop can't open such folders. The package {package} teaches it to.", package=TEACHES.get(scheme, "gvfs")))
        if inside and (kind == Gio.IOErrorEnum.NOT_FOUND or message.endswith(os.strerror(errno.ENOENT))):  # that is what Windows folders say
            return no_folder(inside, host)
        return ShareError(message)

    @staticmethod
    def path(address):
        """Where something that is open is on this computer, or None."""
        return Gio.File.new_for_uri(address).get_path()

    @staticmethod
    def address(path):
        """Of something that is open. None if it is on this computer."""
        place = Gio.File.new_for_path(path)
        return None if place.is_native() else place.get_uri()

    @staticmethod
    def folders(address, done):
        """`done` hears (name, address) of those that a computer shares."""
        Desktop._ways(address, Gio.FileType.MOUNTABLE, done)

    @staticmethod
    def computers(done):
        """`done` hears (name, address) of whatever announces itself in the network. After a few seconds there can be more."""
        Desktop._ways("network:///", Gio.FileType.SHORTCUT, done)

    @staticmethod
    def _ways(address, kind, done):
        found = []

        def opened(place, result):
            try:
                children = place.enumerate_children_finish(result)
            except GLib.Error:
                return done(found)
            return children.next_files_async(MANY, GLib.PRIORITY_DEFAULT, None, came)

        def came(children, result):
            try:
                more = children.next_files_finish(result)
            except GLib.Error:
                more = []
            found.extend((info.get_display_name(), info.get_attribute_string("standard::target-uri")) for info in more
                         if info.get_file_type() == kind)
            return children.next_files_async(MANY, GLib.PRIORITY_DEFAULT, None, came) if more else done(found)
        Gio.File.new_for_uri(address).enumerate_children_async("standard::*", Gio.FileQueryInfoFlags.NONE, GLib.PRIORITY_DEFAULT, None, opened)


class Shares:
    """Remembers what is on another computer, and opens it again when it is needed. `later(work, done)` does slow work on the side.

    What is open is one thing for the desktop, like the share of a NAS or a whole server. The folders and songs in it are known by
    their paths, which begin with where that is on this computer."""

    def __init__(self, library, later, desktop=None):
        self._library, self._later, self._desktop = library, later, desktop or Desktop()
        self._waking = {}  # who waits for something that is being opened
        self._looked = {}  # when a computer was looked for the last time, and what was wrong
        self._locks = {}  # one for each of them, so that all who want to know that get the same answer
        self._late = {}  # how often somebody has waited there for nothing

    # ---- what is known

    def all(self):
        """{what is open: its address}"""
        return self._library.get(KEPT) or {}

    def holding(self, path):
        """In which of them a file or folder is. None if it is on this computer."""
        return next((opened for opened in self.all() if f"{path}/".startswith(opened + "/")), None)

    def line_to(self, path):
        """What a file on another computer hangs on: one of those here, or something that the system has mounted. Or None."""
        return self.holding(path) or mounted(path)

    def address_of(self, path):
        opened = self.holding(path)
        inside = opened and path[len(opened):].strip("/")
        return opened and self.all()[opened] + (f"/{urllib.parse.quote(inside, safe=UNTOUCHED)}" if inside else "")

    def name_of(self, path):
        """What to call it. On this computer that is the path itself."""
        address = self.address_of(path)
        return self.named(address) if address else path

    @staticmethod
    def named(address):
        host, inside = parts(address)
        return f"{inside.rpartition('/')[2]} on {host}" if inside else host

    # ---- opening them. This is for the window's thread

    def computers(self, done):
        """`done` hears (name, address) of the computers in the network that share folders in the way a NAS does."""
        def found(all_there_are):
            names = {}
            for name, address in all_there_are:
                place = urllib.parse.urlsplit(address)
                if place.scheme == "smb" and place.hostname:
                    host = place.netloc.removesuffix(f":{PORTS['smb']}")
                    names[f"smb://{host}"] = re.sub(r" \([^()]*\)$", "", name)  # which says how, like "Attic (File Sharing)"
            done(sorted(((name, address) for address, name in names.items()), key=lambda one: one[0].casefold()))
        self._desktop.computers(found)

    def add(self, typed, asking, done):
        """Opens a folder and remembers it. `done` hears where it is on this computer, and what was wrong if it is nowhere."""
        try:
            address = proper(typed)
        except ShareError as problem:
            return done(None, problem)
        host, inside = parts(address)

        def offered(folders):
            if len(folders) == 1:
                return self.add(folders[0][1], asking, done)
            text = tr("Which folder of “{name}”?", name=host) if folders else tr("“{name}” doesn't offer any folders", name=host)
            return done(None, ShareError(text, folders=folders))

        def opened(problem):
            if problem:
                return done(None, problem)
            if address.startswith("smb:") and not inside:  # that has folders, but isn't one itself
                return self._desktop.folders(address, offered)
            folder = self._desktop.path(address)
            if not folder:
                return done(None, ShareError(tr("Your desktop can't show network folders like those on this computer. The package {package} teaches it to.", package="gvfs-fuse")))
            return self._later(lambda: self._appears(folder), lambda there: seen(folder, there))

        def seen(folder, there):
            if not there:
                return done(None, no_folder(inside, host))
            self.keep(folder)
            return done(folder, None)
        return self._mount(address, asking, opened)

    def keep(self, path):
        """Remembers where something is that was chosen in the desktop's own dialogs, if it is on another computer."""
        found = OPENED.match(path)
        address = found and found[1] not in self.all() and self._desktop.address(found[1])
        if address:
            self._library.put(KEPT, {**self.all(), found[1]: proper(address)})

    def wake(self, path, asking, done):
        """Opens what holds that file or folder again, after a restart for example. If it still is open, that does no harm.
        `done` hears what was wrong, or None."""
        opened = self.holding(path)
        if not opened:
            done(None)
            return
        if opened in self._waking:  # somebody else is at it
            self._waking[opened].append((lambda problem: self.wake(path, asking, done) if problem else done(None)) if asking else done)
            return
        waiting = self._waking[opened] = [done]

        def woken(problem):
            del self._waking[opened]
            self._looked[opened] = (time.monotonic(), problem)
            for each in waiting:
                each(problem)
        self._mount(self.all()[opened], asking, woken)

    def wake_all(self, paths, done):
        """Whatever those files and folders are in, without a question. `done` hears {what couldn't be opened: what was wrong}."""
        waiting, wrong = {self.holding(path) for path in paths} - {None}, {}
        if not waiting:
            done(wrong)

        def woken(opened, problem):
            waiting.discard(opened)
            if problem:
                wrong[opened] = problem
            if not waiting:
                done(wrong)
        for each in list(waiting):
            self.wake(each, None, lambda problem, each=each: woken(each, problem))

    def _mount(self, address, asking, done):
        def looked(unreachable):
            if unreachable and not unreachable.perhaps:
                return done(unreachable)
            return self._desktop.mount(address, asking, lambda problem: done(problem and (unreachable or problem)))
        self._later(lambda: self._desktop.reach(address), looked)

    @staticmethod
    def _appears(path):
        """Whether it is there, as soon as that is certain. For a moment, the system may only remember that there is a folder. What
        is in there comes from the other computer."""
        begun = missing = now = time.monotonic()
        while now - begun <= APPEARS_WITHIN and now - missing <= MISSING_FOR:
            try:
                if stat.S_ISDIR(os.stat(path).st_mode):
                    os.listdir(path)
                return True
            except PermissionError:
                return True
            except FileNotFoundError:
                now = time.monotonic()
            except OSError:
                now = missing = time.monotonic()
            time.sleep(PAUSE / 5)
        return False

    # ---- reading. This is for any other thread, because it may take a while

    def connect(self, paths):
        """The same as `wake_all`: gives {what couldn't be opened: what was wrong}. The others can be read then."""
        lines = {self.holding(path) for path in paths} - {None}
        wrong = self._from_window(lambda done: self.wake_all(paths, done)) if lines else {}
        if isinstance(wrong, ShareError):
            return dict.fromkeys(lines, wrong)
        for path in paths:
            if self.holding(path) and self.holding(path) not in wrong:
                with contextlib.suppress(OSError):  # whoever reads there will see that too
                    self.wait_for(path, lambda path=path: self._appears(path))
        return wrong

    def look_again(self):
        """Something has changed: what was found out about the other computers no longer holds."""
        self._looked, self._late = {}, {}

    def answers(self, path):
        """Whether it is worth a try to read there."""
        line = self.line_to(path)
        return not line or not self._wrong_with(line, BAD_FOR)

    def _wrong_with(self, line, bad_for):
        with self._locks.setdefault(line, threading.Lock()):
            at, problem = self._looked.get(line, (-GOOD_FOR, None))
            if time.monotonic() - at > (bad_for if problem else GOOD_FOR):
                address = self.all().get(line)  # of what the system has mounted, there is none
                problem = address and self._desktop.reach(address)
                self._looked[line] = (time.monotonic(), problem)
        return None if problem and problem.perhaps else problem

    def work_in(self, folder, work):
        """What `work()` gives, after the folder was opened if need be. OSError says why that isn't possible."""
        for problem in self.connect([folder]).values():
            raise OSError(errno.EHOSTUNREACH, str(problem))
        return self.wait_for(folder, work, SAVES_WITHIN)

    def wait_for(self, path, work, seconds=None):
        """What `work()` finds out about a file or a folder. Nobody waits forever for another computer: that is an OSError then."""
        line = self.line_to(path)
        if not line:
            return work()
        if problem := self._wrong_with(line, BAD_FOR):
            raise TimeoutError(errno.ETIMEDOUT, str(problem))
        came = queue.SimpleQueue()

        def do():
            try:
                came.put((work(), None))
            except Exception as trouble:
                came.put((None, trouble))
        threading.Thread(target=do, daemon=True).start()
        try:
            found, trouble = came.get(timeout=seconds or WAITS)
        except queue.Empty:
            problem = self.silent(path)
            self._late[line] = self._late.get(line, 0) + 1
            if self._late[line] >= STRIKES:
                self._looked[line] = (time.monotonic(), problem)
            raise OSError(errno.ETIMEDOUT, str(problem)) from None
        self._late.pop(line, None)
        if trouble:
            raise trouble
        return found

    def open(self, path):
        """A song for reading. If need be, what it is in is opened again before. ShareError says why that isn't possible."""
        opened = self.holding(path)
        if opened and (problem := self._wrong_with(opened, SURELY_BAD_FOR)):
            raise problem
        file = self._try_to_open(path)
        if not file and opened and not self._from_window(lambda done: done(self._desktop.address(opened))):
            if problem := self._from_window(lambda done: self.wake(opened, None, done)):
                raise problem
            file = self._appears(path) and self._try_to_open(path)
        if not file:
            raise Unreadable(tr("That file is no longer there"))
        return file

    def silent(self, path):
        """What to say when that computer keeps everybody waiting."""
        opened = self.holding(path)
        return ShareError(tr("“{name}” doesn't answer", name=parts(self.all()[opened])[0]) if opened else tr("The other computer doesn't answer"))

    @staticmethod
    def _from_window(ask):
        """What is only for the window's thread to find out: `ask(done)`."""
        came = queue.SimpleQueue()
        GLib.idle_add(lambda: ask(came.put) and False, priority=GLib.PRIORITY_DEFAULT)
        try:
            return came.get(timeout=WAKES_WITHIN)
        except queue.Empty:
            return ShareError(tr("The other computer doesn't answer"))

    @staticmethod
    def _try_to_open(path):
        """After a pause the first try may fail, because the desktop only notices then that the line is a new one."""
        for _attempt in range(TRIES):
            try:
                return open(path, "rb", buffering=0)
            except FileNotFoundError:
                return None
            except PermissionError:
                raise Unreadable(tr("Musify isn't allowed to read that file")) from None
            except OSError as problem:
                trouble = problem
                time.sleep(PAUSE)
        raise ShareError(tr("That file can't be read: {reason}", reason=trouble.strerror))
