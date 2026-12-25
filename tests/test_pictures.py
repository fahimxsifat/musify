# SPDX-License-Identifier: MIT
"""Covers of songs on other computers, kept on this one."""

import sqlite3

import pytest

from musify.pictures import Pictures

ONE, TWO = (b"one" * 1000, "image/png"), (b"two" * 1000, "image/jpeg")


class Clock:
    now = 1e9

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "cache" / "covers.db"


@pytest.fixture
def pictures(path, clock):
    return Pictures(path, room=10_000, clock=clock)


def kept(path):
    return sqlite3.connect(path).execute("SELECT COUNT(*) FROM pictures").fetchone()[0]


def test_a_picture_is_kept(pictures, path, clock):
    assert pictures.get("a", "1") is None
    pictures.keep("a", "1", ONE)
    assert pictures.get("a", "1") == ONE
    assert Pictures(path, room=10_000, clock=clock).get("a", "1") == ONE, "the next time, too"


def test_only_for_the_file_as_it_was(pictures):
    pictures.keep("a", "1", ONE)
    assert pictures.get("a", "2") is None
    pictures.keep("a", "2", TWO)
    assert pictures.get("a", "2") == TWO and pictures.get("a", "1") is None


def test_the_songs_of_an_album_have_it_only_once(pictures, path):
    for song in "abcdefgh":
        pictures.keep(song, "1", ONE)
    assert kept(path) == 1 and pictures.get("h", "1") == ONE


def test_songs_that_are_gone(pictures, path):
    for song in "abc":
        pictures.keep(song, "1", ONE)
    pictures.forget(["a", "b", "x"])
    assert pictures.get("a", "1") is None and pictures.get("c", "1") == ONE
    pictures.forget(["c"])
    assert kept(path) == 0


def test_there_is_only_so_much_room(pictures, path, clock):
    """Those that weren't shown for the longest time go first."""
    for song in "abc":
        pictures.keep(song, "1", (song.encode() * 3000, "image/png"))
        clock.now += 100_000
    assert pictures.get("a", "1")
    clock.now += 100_000
    pictures.keep("d", "1", (b"d" * 3000, "image/png"))
    assert [bool(pictures.get(song, "1")) for song in "abcd"] == [True, False, False, True]
    pictures.keep("e", "1", (b"e" * 9000, "image/png"))
    assert [bool(pictures.get(song, "1")) for song in "abcde"] == [False, False, False, False, True]


def test_how_full_it_is_is_known_the_next_time(pictures, path, clock):
    for song in "abc":
        pictures.keep(song, "1", (song.encode() * 3000, "image/png"))
        clock.now += 1
    again = Pictures(path, room=10_000, clock=clock)
    again.keep("d", "1", (b"d" * 3000, "image/png"))
    assert kept(path) < 4


def test_one_that_is_far_too_large(pictures, path):
    pictures.keep("a", "1", ONE)
    pictures.keep("b", "1", (b"b" * 20_000, "image/png"))
    assert pictures.get("b", "1") is None and pictures.get("a", "1") == ONE


def test_a_damaged_file_is_made_anew(pictures, path):
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a database, but long enough to look like one" * 100)
    assert pictures.get("a", "1") is None
    pictures.keep("a", "1", ONE)
    assert pictures.get("a", "1") == ONE


def test_one_that_is_damaged_later(pictures, path):
    pictures.keep("a", "1", ONE)
    size = path.stat().st_size
    with open(path, "r+b") as file:
        file.seek(100)
        file.write(b"x" * (size - 100))
    again = Pictures(path, room=10_000)
    again.get("a", "1")
    again.keep("b", "1", TWO)
    assert again.get("b", "1") == TWO


def test_nowhere_to_put_them(tmp_path):
    """It is only for speed, so it is never a reason to fail."""
    (tmp_path / "file").write_text("")
    pictures = Pictures(tmp_path / "file" / "covers.db")
    pictures.keep("a", "1", ONE)
    pictures.forget(["a"])
    assert pictures.get("a", "1") is None


def test_nothing_is_made_before_it_is_needed(pictures, path):
    assert not path.parent.exists()
    pictures.get("a", "1")
    pictures.forget([])
    assert not path.exists()
