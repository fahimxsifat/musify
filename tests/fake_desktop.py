"""Stands in for the part of the desktop that opens folders on other computers (GVfs)."""

import os
import pathlib
import shutil
import threading
import urllib.parse

from musify.shares import ShareError


class Desktop:
    """They are folders below `root`/gvfs while they are open. The others are names of computers: those that are `down`, that have
    a password, and that are there but `empty`. `offers` has their folders, and `unreachable` what is wrong with them."""

    def __init__(self, root):
        self.root, self.asked, self.looked = root / "gvfs", [], []
        self.opened = {}  # what is open: its address
        self.down, self.wants_password, self.empty, self.offers, self.unreachable = set(), set(), set(), {}, {}
        self.nearby, self.searched = [], 0  # the names and addresses that it finds in the network, and how often it was asked for them

    def start_anew(self):
        """The computer was off since then."""
        shutil.rmtree(self.root)
        self.opened.clear()
        self.asked.clear()

    @staticmethod
    def _cut(address):
        """The computer, what is opened of it, and the rest."""
        kind, _, place = address.partition("://")
        host, _, inside = place.partition("/")
        share, _, rest = inside.partition("/")
        computer = host.rpartition("@")[2]
        return (computer, f"{kind}-share:server={computer},share={share}", rest) if kind == "smb" else (computer, f"{kind}:host={host}", inside)

    def path(self, address):
        _computer, opened, inside = self._cut(address)
        return "/".join(filter(None, (str(self.root / opened), urllib.parse.unquote(inside))))

    def address(self, path):
        """Of something that is open."""
        return self.opened.get(path)

    def reach(self, address):
        self.looked.append(address)
        return self.unreachable.get(self._cut(address)[0])

    def folders(self, address, done):
        done(self.offers[self._cut(address)[0]])

    def computers(self, done):
        self.searched += 1
        done(list(self.nearby))

    def mount(self, address, asking, done):
        self.asked.append((address, asking))
        computer, opened, inside = self._cut(address)
        root = str(self.root / opened)
        if computer in self.down and root not in self.opened:
            return done(ShareError("No route to host"))
        if computer in self.wants_password and not asking and root not in self.opened:
            return done(ShareError(f"“{computer}” wants a password", locked=True))
        self.opened[root] = address.removesuffix(f"/{inside}") if inside else address
        if computer not in self.empty:
            maker = threading.Thread(target=os.makedirs, args=(Desktop.path(self, address),), kwargs={"exist_ok": True})  # see `hands_off`
            maker.start()
            maker.join()
        return done(None)


def hands_off(monkeypatch, folder):
    """The window's thread mustn't look at what is in `folder`. On another computer that could take forever."""
    for place, name in ((os, "stat"), (os, "scandir"), (os, "listdir"), (os.path, "exists"), (os.path, "isfile"), (os.path, "isdir"),
                        (pathlib.Path, "exists"), (pathlib.Path, "stat"), (pathlib.Path, "is_dir")):
        def look(path, *args, look=getattr(place, name), name=name, **more):
            assert not str(path).startswith(str(folder)) or threading.current_thread() is not threading.main_thread(), f"{name} may take forever"
            return look(path, *args, **more)
        monkeypatch.setattr(place, name, look)
