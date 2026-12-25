# SPDX-License-Identifier: MIT
"""The sign-in at YouTube that the listener's own Firefox has, from made-up profiles."""

import os
import sqlite3
import time

import pytest

from musify import firefox

NOW = int(time.time())
LATER = NOW + 86400 * 300
TABLE = """CREATE TABLE moz_cookies (id INTEGER PRIMARY KEY, originAttributes TEXT NOT NULL DEFAULT '', name TEXT, value TEXT, host TEXT,
    path TEXT, expiry INTEGER, lastAccessed INTEGER, creationTime INTEGER, isSecure INTEGER, isHttpOnly INTEGER, inBrowserElement INTEGER DEFAULT 0,
    sameSite INTEGER DEFAULT 0, schemeMap INTEGER DEFAULT 0, isPartitionedAttributeSet INTEGER DEFAULT 0,
    CONSTRAINT moz_uniqueid UNIQUE (name, host, path, originAttributes))"""


def cookie(name, value="made-up", host=".youtube.com", expiry=LATER, used=NOW, where="", same=0, secure=1, hidden=0):
    return (where, name, value, host, "/", expiry, used * 1_000_000, used * 1_000_000, secure, hidden, same)


SIGNED_IN = [cookie("SAPISID", "proof/1"), cookie("__Secure-3PAPISID", "proof/1"), cookie("SID", "sid", hidden=1), cookie("PREF", "tz=UTC", secure=0, same=1)]


def write(path, cookies, version=17):
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute(f"PRAGMA user_version={version}")
    db.execute(TABLE)
    db.executemany("INSERT INTO moz_cookies(originAttributes, name, value, host, path, expiry, lastAccessed, creationTime, isSecure, isHttpOnly, sameSite) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?,?)", cookies)
    db.commit()
    return db


@pytest.fixture
def home(tmp_path):
    return tmp_path


@pytest.fixture
def firefox_with(home):
    """Makes a Firefox with these cookies in a profile."""
    def make(cookies, folder=".mozilla/firefox", profile="abc.default-release", ini=True, keep=False):
        place = home / folder / profile
        place.mkdir(parents=True)
        if ini:
            with open(home / folder / "profiles.ini", "a") as file:
                number = len(list((home / folder).glob("*/cookies.sqlite")))
                file.write(f"[Profile{number}]\nName={profile}\nIsRelative=1\nPath={profile}\n\n")
        db = write(place / "cookies.sqlite", cookies)
        if keep:
            return db  # like a Firefox that is running
        db.close()
    return make


def names(found):
    return {c["name"] for c in found.cookies}


def test_without_a_browser_there_is_nothing(home):
    assert firefox.signed_in(home) is None


def test_the_sign_in_at_youtube_is_found(home, firefox_with):
    firefox_with([*SIGNED_IN, cookie("SESSION", host=".bank.example"), cookie("SID", host=".google.com"), cookie("SID", host=".notyoutube.com")])
    found = firefox.signed_in(home)
    assert found.browser == "Firefox"
    assert names(found) == {"SAPISID", "__Secure-3PAPISID", "SID", "PREF"}
    assert {c["domain"] for c in found.cookies} == {".youtube.com"}, "nothing of any other site is read"


def test_a_cookie_keeps_what_belongs_to_it(home, firefox_with):
    firefox_with(SIGNED_IN)
    by_name = {c["name"]: c for c in firefox.signed_in(home).cookies}
    assert by_name["SID"] == {"name": "SID", "value": "sid", "domain": ".youtube.com", "path": "/", "expires": LATER, "secure": True, "hidden": True, "same": "none"}
    assert (by_name["PREF"]["secure"], by_name["PREF"]["same"]) == (False, "lax")


def test_somebody_who_never_signed_in(home, firefox_with):
    firefox_with([cookie("PREF"), cookie("VISITOR_INFO1_LIVE")])
    assert firefox.signed_in(home) is None


def test_what_is_out_of_date_does_not_count(home, firefox_with):
    firefox_with([cookie("SAPISID", expiry=NOW - 10), cookie("SID")])
    assert firefox.signed_in(home) is None


def test_newer_versions_of_firefox_count_in_milliseconds(home, firefox_with):
    firefox_with([cookie("SAPISID", expiry=LATER * 1000), cookie("SID", expiry=(NOW - 10) * 1000)])
    found = firefox.signed_in(home)
    assert [(c["name"], c["expires"]) for c in found.cookies] == [("SAPISID", LATER)]


def test_firefox_may_be_running(home, firefox_with):
    """Then what is new is not in the file itself yet, but next to it."""
    db = firefox_with(SIGNED_IN, keep=True)
    db.execute("PRAGMA wal_autocheckpoint=0")
    db.execute("UPDATE moz_cookies SET value='proof/2' WHERE name='SAPISID'")
    db.commit()
    before = {p.name: p.stat().st_mtime_ns for p in (home / ".mozilla/firefox/abc.default-release").iterdir()}
    assert next(c for c in firefox.signed_in(home).cookies if c["name"] == "SAPISID")["value"] == "proof/2"
    assert before == {p.name: p.stat().st_mtime_ns for p in (home / ".mozilla/firefox/abc.default-release").iterdir()}, "nothing in its folder changes"
    db.close()


def test_the_profile_that_was_used_last(home, firefox_with):
    firefox_with([cookie("SAPISID", "old", used=NOW - 9000)], profile="one")
    firefox_with([cookie("SAPISID", "new", used=NOW - 10)], profile="two")
    firefox_with([cookie("PREF", used=NOW)], profile="three")
    assert [c["value"] for c in firefox.signed_in(home).cookies] == ["new"]


def test_a_container_of_firefox(home, firefox_with):
    """YouTube may have been put into a container of its own, and what other sites embed has a jar of its own too."""
    firefox_with([cookie("SAPISID", "inside", where="^userContextId=2"), cookie("SID", "inside", where="^userContextId=2"), cookie("PREF", "outside"),
                  cookie("SAPISID", "elsewhere", where="^partitionKey=%28https%2Cexample.com%29", used=NOW + 50)])
    assert {c["value"] for c in firefox.signed_in(home).cookies} == {"inside"}


@pytest.mark.parametrize("folder, browser", [
    (".config/mozilla/firefox", "Firefox"), (".var/app/org.mozilla.firefox/.mozilla/firefox", "Firefox"),
    (".librewolf", "LibreWolf"), (".var/app/app.zen_browser.zen/.zen", "Zen")])
def test_where_browsers_keep_their_profiles(home, firefox_with, folder, browser):
    firefox_with(SIGNED_IN, folder=folder)
    assert firefox.signed_in(home).browser == browser


def test_a_profile_somewhere_else(home, tmp_path):
    away = tmp_path / "usb stick" / "profile"
    away.mkdir(parents=True)
    write(away / "cookies.sqlite", SIGNED_IN).close()
    (home / ".mozilla/firefox").mkdir(parents=True)
    (home / ".mozilla/firefox/profiles.ini").write_text(f"[General]\nStartWithLastProfile=1\n\n[Profile0]\nName=x\nIsRelative=0\nPath={away}\n")
    assert names(firefox.signed_in(home)) >= {"SAPISID"}


def test_damaged_files_are_passed_over(home, firefox_with):
    firefox_with(SIGNED_IN, profile="good")
    broken = home / ".mozilla/firefox/broken"
    broken.mkdir()
    (broken / "cookies.sqlite").write_bytes(b"not a database at all" * 100)
    with open(home / ".mozilla/firefox/profiles.ini", "a") as file:
        file.write("[Profile7]\nName=b\nIsRelative=1\nPath=broken\n[Profile8]\nName=c\nIsRelative=1\nPath=missing\n[Profile9]\nName=d\n")
    assert firefox.signed_in(home).browser == "Firefox"


def test_an_older_form_of_the_file(home):
    place = home / ".mozilla/firefox/abc"
    place.mkdir(parents=True)
    (home / ".mozilla/firefox/profiles.ini").write_text("[Profile0]\nPath=abc\nIsRelative=1\n")
    db = sqlite3.connect(place / "cookies.sqlite")
    db.execute("CREATE TABLE something (id INTEGER)")
    db.commit()
    db.close()
    assert firefox.signed_in(home) is None


@pytest.mark.skipif(os.geteuid() == 0, reason="nothing is closed to root")
def test_files_that_may_not_be_read(home, firefox_with):
    firefox_with(SIGNED_IN)
    (home / ".mozilla/firefox/abc.default-release/cookies.sqlite").chmod(0)
    assert firefox.signed_in(home) is None


def test_no_copy_stays_behind(home, firefox_with, monkeypatch, tmp_path):
    """The file is looked at in a copy, which must not lie around anywhere afterwards."""
    room = tmp_path / "run"
    room.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(room))
    firefox_with(SIGNED_IN)
    used = []
    real = firefox.tempfile.TemporaryDirectory
    monkeypatch.setattr(firefox.tempfile, "TemporaryDirectory", lambda **how: used.append(how["dir"]) or real(**how))
    assert firefox.signed_in(home)
    assert used == [str(room)]
    assert list(room.iterdir()) == []


def test_the_sign_in_does_not_show_itself(home, firefox_with):
    """Were it printed by accident, nobody could use what is seen."""
    firefox_with(SIGNED_IN)
    assert "proof" not in repr(firefox.signed_in(home))


def test_the_same_profile_as_the_last_time(home, firefox_with):
    """Another one, or another container, may belong to somebody else."""
    firefox_with([cookie("SAPISID", "hers", used=NOW - 9000), cookie("SAPISID", "at work", where="^userContextId=2", used=NOW - 5000)], profile="one")
    firefox_with([cookie("SAPISID", "his", used=NOW - 10)], profile="two")

    def value(jar=None):
        found = firefox.signed_in(home, jar)
        return found and (found.cookies[0]["value"], found.jar)
    his = value()
    assert his[0] == "his" and value(his[1]) == his
    (home / ".mozilla/firefox/two/cookies.sqlite").unlink()
    work = value()
    assert work[0] == "at work" and value(work[1]) == work
    assert value(his[1]) is None
