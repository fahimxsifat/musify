"""Backups that make themselves, in real folders."""

import json
import threading
import time

import pytest

from musify.backups import KEPT, Backups
from musify.library import Library

DAY = 86400


class Clock:
    now = time.mktime((2026, 12, 4, 21, 0, 0, 0, 0, -1))

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "library.db")


@pytest.fixture
def backups(library, clock):
    return Backups(library, clock)


@pytest.fixture
def folder(tmp_path):
    made = tmp_path / "Copies"
    made.mkdir()
    return made


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def test_nothing_happens_without_a_folder(backups, library):
    assert backups.folder == "" and backups.keep_up() is None
    assert library.get("backups") is None


def test_the_first_one_is_made_at_once(backups, library, folder):
    library.create_playlist("Straße & Co")
    backups.use(str(folder))
    assert names(folder) == ["Musify backup 2026-12-04.json"] and backups.folder == str(folder)
    assert json.loads((folder / "Musify backup 2026-12-04.json").read_text(encoding="utf-8")) == library.export()


def test_one_a_day_if_there_is_anything_new(backups, library, clock, folder):
    backups.use(str(folder))
    library.create_playlist("A")
    clock.now += 2 * 3600
    backups.keep_up()
    assert len(names(folder)) == 1, "the same day"
    clock.now += 2 * 3600
    backups.keep_up()
    assert names(folder)[1:] == ["Musify backup 2026-12-05.json"], "a new day, after midnight"
    clock.now += DAY
    backups.keep_up()
    assert len(names(folder)) == 2, "nothing has changed"
    library.create_playlist("B")
    clock.now += DAY
    assert backups.keep_up() is None
    assert names(folder)[2:] == ["Musify backup 2026-12-07.json"]


def test_one_that_was_thrown_away_is_made_again(backups, clock, folder):
    backups.use(str(folder))
    (folder / "Musify backup 2026-12-04.json").unlink()
    clock.now += DAY
    backups.keep_up()
    assert names(folder) == ["Musify backup 2026-12-05.json"]


def test_a_disk_that_is_not_plugged_in(backups, library, clock, folder, tmp_path):
    backups.use(str(folder))
    library.create_playlist("A")
    folder.rename(tmp_path / "elsewhere")
    clock.now += DAY
    assert backups.keep_up() is None and not folder.exists(), "a day isn't worth a word"
    assert backups.behind == 1
    clock.now += 6 * DAY
    assert backups.keep_up() == backups.behind == 7
    (tmp_path / "elsewhere").rename(folder)
    clock.now += 3600
    assert backups.keep_up() is None and backups.behind == 0
    assert names(folder)[1:] == ["Musify backup 2026-12-11.json"]


def test_the_last_ten_are_kept_and_nothing_else_is_touched(backups, library, clock, folder):
    (folder / "Musify backup 2025-01-01.json").write_text("mine")
    (folder / "photo.png").write_text("mine")
    backups.use(str(folder))
    for n in range(KEPT + 2):
        library.create_playlist(f"P{n}")
        clock.now += DAY
        backups.keep_up()
    found = names(folder)
    assert len(found) == KEPT + 2 and {"Musify backup 2025-01-01.json", "photo.png"} <= set(found)
    assert "Musify backup 2026-12-06.json" not in found and "Musify backup 2026-12-16.json" in found


def test_a_file_of_that_name_that_somebody_else_made(backups, library, folder):
    """The folder can be shared by two computers, or have a backup in it that was saved by hand."""
    (folder / "Musify backup 2026-12-04.json").write_text("mine")
    backups.use(str(folder))
    assert names(folder) == ["Musify backup 2026-12-04 (2).json", "Musify backup 2026-12-04.json"]
    library.create_playlist("A")
    backups.use(str(folder))
    assert len(names(folder)) == 2, "its own is made anew"
    assert (folder / "Musify backup 2026-12-04.json").read_text() == "mine"
    assert json.loads((folder / "Musify backup 2026-12-04 (2).json").read_text())["playlists"][0]["title"] == "A"


def test_a_folder_that_cannot_be_used(backups, library, folder, tmp_path):
    with pytest.raises(OSError):
        backups.use(str(tmp_path / "nowhere"))
    assert backups.folder == ""
    backups.use(str(folder))
    with pytest.raises(OSError):
        backups.use(str(tmp_path / "nowhere"))
    assert backups.folder == str(folder), "the one that works stays"


def test_a_full_disk_leaves_no_half_file(backups, library, clock, folder, monkeypatch):
    backups.use(str(folder))
    library.create_playlist("A")

    def full(_file):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr("musify.backups.os.fsync", full)
    clock.now += DAY
    backups.keep_up()
    assert names(folder) == ["Musify backup 2026-12-04.json"] and backups.behind == 1


class Far:
    """The folder is on another computer."""

    def __init__(self):
        self.opened, self.problem = [], None

    def work_in(self, folder, work):
        self.opened.append(folder)
        if self.problem:
            raise self.problem
        return work()


def test_a_folder_on_another_computer(backups, library, clock, folder):
    backups.shares = far = Far()
    backups.use(str(folder))
    library.create_playlist("A")
    clock.now += DAY
    backups.keep_up()
    assert far.opened == [str(folder)] * 2 and len(names(folder)) == 2
    library.create_playlist("B")
    clock.now += DAY
    far.problem = OSError(110, "“nas” doesn't answer")
    assert backups.keep_up() is None and backups.behind == 1
    clock.now += 6 * DAY
    assert backups.keep_up() == 7 and len(names(folder)) == 2
    with pytest.raises(OSError, match="nas"):
        backups.use(str(folder))


def test_one_that_nobody_waits_for_any_longer_goes_on_alone(backups, library, clock, folder):
    """The next one is made after it, and not at the same time."""
    let_go, begun, helpers = threading.Event(), [], []

    class Slow(Far):
        def work_in(self, folder, work):
            helpers.append(threading.Thread(target=work))
            helpers[-1].start()
            raise OSError(110, "“nas” doesn't answer")

    def write(path, text, write=backups._write):
        begun.append(path.name)
        let_go.wait(5)
        write(path, text)
    backups._write = write
    backups.shares = Slow()
    for _ in range(2):
        with pytest.raises(OSError):
            backups.use(str(folder))
    helpers[1].join(0.1)
    assert len(begun) == 1 and names(folder) == []
    let_go.set()
    for helper in helpers:
        helper.join(5)
    assert names(folder) == ["Musify backup 2026-12-04.json"] and backups.folder == str(folder)


def test_stopping_and_beginning_again(backups, library, clock, folder):
    backups.use(str(folder))
    backups.stop()
    library.create_playlist("A")
    clock.now += DAY
    assert backups.keep_up() is None and backups.folder == "" and backups.behind == 0
    assert len(names(folder)) == 1, "what was made stays"
    for n in range(KEPT):
        library.create_playlist(f"P{n}")
        backups.use(str(folder))
        clock.now += DAY
    assert len(names(folder)) == KEPT, "and still counts as its own"


def test_what_another_version_has_kept_does_not_hurt(library, clock, folder):
    library.put("backups", {"folder": str(folder), "on": True, "more": 1})
    Backups(library, clock).keep_up()
    assert len(names(folder)) == 1
    library.put("backups", "?")
    assert Backups(library, clock).folder == ""
