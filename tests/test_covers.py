# SPDX-License-Identifier: MIT
"""Covers as files, for the desktop's media controls and for notifications."""

import os

import pytest

from musify.covers import KEEP, CoverFiles

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 50
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50
COVER = "https://lh3.googleusercontent.com/abc=w60-h60-l90-rj"


@pytest.fixture
def asked():
    return []


@pytest.fixture
def covers(tmp_path, asked):
    def fetch(url):
        asked.append(url)
        return JPEG
    return CoverFiles(tmp_path / "covers", lambda song: (PNG, "image/png") if song == "local:1" else None, fetch)


def test_a_cover_is_fetched_once_and_large_enough(covers, asked):
    path = covers.find({"thumb": COVER})
    assert path.read_bytes() == JPEG and path.suffix == ".jpg"
    assert covers.find({"thumb": COVER}) == path
    assert asked == ["https://lh3.googleusercontent.com/abc=w512-h512-l90-rj"]


def test_pictures_of_videos_are_taken_as_they_are(covers, asked):
    covers.find({"thumb": "https://i.ytimg.com/vi/abc/hq720.jpg?sqp=x"})
    assert asked == ["https://i.ytimg.com/vi/abc/hq720.jpg?sqp=x"]


def test_covers_inside_music_files(covers, asked):
    path = covers.find({"thumb": "musify-art://cover/local:1"})
    assert path.read_bytes() == PNG and path.suffix == ".png"
    assert covers.find({"thumb": "musify-art://cover/local:1?7f3a"}).read_bytes() == PNG, "another version of it"
    assert covers.find({"thumb": "musify-art://cover/local:2"}) is None
    assert asked == []


def test_songs_without_a_cover(covers, asked):
    assert covers.find({"thumb": None}) is None
    assert covers.find({"thumb": "http://example.com/a.jpg"}) is None
    assert covers.find({"thumb": "file:///etc/passwd"}) is None
    assert asked == []


def test_a_failing_download_is_no_problem(tmp_path):
    def fetch(url):
        raise OSError("no network")
    assert CoverFiles(tmp_path, lambda song: None, fetch).find({"thumb": COVER}) is None


def test_something_that_is_no_picture_is_refused(tmp_path):
    assert CoverFiles(tmp_path, lambda song: None, lambda url: b"<html>").find({"thumb": COVER}) is None
    assert list(tmp_path.iterdir()) == []


def test_the_folder_stays_small(covers, tmp_path):
    first = covers.find({"thumb": COVER})
    os.utime(first, (1, 1))
    for n in range(KEEP + 5):
        path = covers.find({"thumb": f"https://lh3.googleusercontent.com/{n}=w60-h60"})
        os.utime(path, (n + 10, n + 10))
    kept = list((tmp_path / "covers").iterdir())
    assert len(kept) == KEEP
    assert first not in kept
