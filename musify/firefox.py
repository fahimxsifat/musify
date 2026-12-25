# SPDX-License-Identifier: MIT
"""The sign-in at YouTube that the listener's own Firefox has.

This is read only after the listener has said so in the preferences, and of everything a browser knows, only what belongs to
youtube.com. Nothing in the browser's own folder is changed.
"""

import configparser
import contextlib
import dataclasses
import os
import pathlib
import shutil
import sqlite3
import tempfile
import time

PROOFS = ("SAPISID", "__Secure-3PAPISID", "__Secure-1PAPISID")  # whoever has one of these is signed in

# Firefox, the browsers that are made from it, and where they keep their profiles
BROWSERS = {
    "Firefox": (".mozilla/firefox", ".config/mozilla/firefox", ".var/app/org.mozilla.firefox/.mozilla/firefox",
                ".var/app/org.mozilla.firefox/config/mozilla/firefox"),
    "LibreWolf": (".librewolf", ".config/librewolf/librewolf", ".var/app/io.gitlab.librewolf-community/.librewolf"),
    "Zen": (".zen", ".config/zen", ".var/app/app.zen_browser.zen/.zen"),
}
SAME = {0: "none", 1: "lax", 2: "strict"}
COOKIES = ("SELECT originAttributes, name, value, host, path, expiry, lastAccessed, isSecure, isHttpOnly, sameSite FROM moz_cookies "
           "WHERE host='youtube.com' OR host LIKE '%.youtube.com'")


@dataclasses.dataclass
class SignIn:
    browser: str
    cookies: list = dataclasses.field(repr=False)
    jar: str  # where in the browser it is


def signed_in(home=None, jar=None):
    """The sign-in that was last used at YouTube, or the one in this `jar`. None if there isn't one."""
    home = pathlib.Path(home or pathlib.Path.home())
    found = [(used, SignIn(browser, cookies, f"{where} {profile}")) for browser, folders in BROWSERS.items() for folder in folders
             for profile in _profiles(home / folder) for used, where, cookies in _jars(profile)]
    if jar:
        found = [(used, one) for used, one in found if one.jar == jar]
    return max(found, key=lambda one: one[0])[1] if found else None


def _profiles(folder):
    names = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        names.read(folder / "profiles.ini", encoding="utf-8")
    except (configparser.Error, UnicodeError):
        return []
    return [folder / names[one]["Path"] for one in names.sections() if one.startswith("Profile") and "Path" in names[one]]


def _jars(profile):
    """[(when it was last used, which one it is, its cookies)] of every jar in a profile that belongs to somebody who is signed in.
    A profile has several: one for each container, and one for each site that YouTube is embedded in."""
    jars = {}
    for where, name, value, host, path, expires, used, secure, hidden, same in _rows(profile):
        if expires > 1e11:  # since Firefox 142 in milliseconds
            expires //= 1000
        if "partitionKey" in where or expires < time.time():
            continue
        cookies = jars.setdefault(where, {})
        cookies[name, host, path] = used, {"name": name, "value": value, "domain": host, "path": path, "expires": expires,
                                           "secure": bool(secure), "hidden": bool(hidden), "same": SAME.get(same, "lax")}
    found = []
    for where, cookies in jars.items():
        proofs = [used for (name, _, _), (used, _) in cookies.items() if name in PROOFS]
        if proofs:
            found.append((max(proofs), where, [cookie for _, cookie in cookies.values()]))
    return found


def _rows(profile):
    """A running Firefox keeps its file to itself, and the newest part of it next to it. So a copy is looked at, in memory where possible."""
    try:
        with tempfile.TemporaryDirectory(prefix="musify-", dir=os.environ.get("XDG_RUNTIME_DIR")) as place:
            copy = pathlib.Path(place) / "cookies.sqlite"
            shutil.copyfile(profile / "cookies.sqlite", copy)
            with contextlib.suppress(FileNotFoundError):
                shutil.copyfile(profile / "cookies.sqlite-wal", pathlib.Path(place) / "cookies.sqlite-wal")
            with contextlib.closing(sqlite3.connect(copy)) as db:
                return db.execute(COOKIES).fetchall()
    except (OSError, sqlite3.Error):
        return []
