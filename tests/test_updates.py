# SPDX-License-Identifier: MIT
"""A newer or older Musify finds the listener's things as they were, and an update while it runs does no harm."""

import json
import pathlib
import re
import sqlite3
import subprocess
import sys

import pytest
from conftest import FakeTransport

import musify.library
import musify.page
from musify.api import SETTINGS, Api
from musify.library import Library, NewerLibrary
from musify.local import LocalMusic
from musify.youtube import Account
from musify.ytmusic import Catalogue

ROOT = pathlib.Path(__file__).resolve().parent.parent
SONG = {"type": "track", "id": "a", "title": "One"}


def version_of(path):
    with sqlite3.connect(path) as database:
        return database.execute("PRAGMA user_version").fetchone()[0]


@pytest.fixture
def path(tmp_path):
    """A library with a liked song in it."""
    library = Library(tmp_path / "library.db")
    library.like(SONG, True)
    library.close()
    return tmp_path / "library.db"


@pytest.fixture
def next_version(monkeypatch):
    """Musify as it might be one day."""
    def use(*statements):
        monkeypatch.setattr(musify.library, "STEPS", [*musify.library.STEPS, statements])
    return use


class TestTheLibrary:
    def test_it_says_which_version_it_has(self, path):
        assert version_of(path) == 1 + len(musify.library.STEPS)

    def test_a_newer_musify_brings_it_up_to_date(self, path, next_version):
        before = version_of(path)
        next_version("ALTER TABLE likes ADD COLUMN note TEXT NOT NULL DEFAULT ''", "UPDATE likes SET note='kept'")
        library = Library(path)
        assert library.liked_ids() == ["a"]
        assert library._rows("SELECT note FROM likes") == [("kept",)]
        assert version_of(path) == before + 1

    def test_a_copy_is_kept_from_before_the_change(self, path, next_version):
        before = version_of(path)
        next_version("DELETE FROM likes")
        assert Library(path).liked_ids() == []
        copy = path.with_name(f"library.db.version-{before}")
        assert version_of(copy) == before
        with sqlite3.connect(copy) as database:
            assert database.execute("SELECT track FROM likes").fetchall() == [("a",)]

    def test_a_change_that_fails_halfway_changes_nothing(self, path, next_version, monkeypatch):
        before = version_of(path)
        next_version("DELETE FROM likes", "INSERT INTO nowhere VALUES(1)")
        with pytest.raises(sqlite3.Error):
            Library(path)
        monkeypatch.undo()
        assert version_of(path) == before
        assert Library(path).liked_ids() == ["a"]

    def test_one_from_a_newer_musify_is_left_alone(self, path):
        with sqlite3.connect(path) as database:
            database.execute("PRAGMA user_version=99")
        whole = path.read_bytes()
        with pytest.raises(NewerLibrary, match="newer version of Musify"):
            Library(path)
        assert path.read_bytes() == whole

    def test_opening_it_again_makes_no_copies(self, path):
        Library(path).close()
        assert [p.name for p in path.parent.iterdir()] == ["library.db"]


def test_the_list_of_files_begins_anew_when_its_form_changed(tmp_path):
    path = tmp_path / "files.db"
    LocalMusic(path)
    with sqlite3.connect(path) as database:
        database.executescript("PRAGMA user_version=99; DROP TABLE files; CREATE TABLE files (nothing_like_it TEXT);")
    assert LocalMusic(path).tracks() == []


@pytest.mark.parametrize("key, value", [
    ("theme", "sepia"), ("accent", "teal"), ("region", "XX"), ("volume", "loud"), ("background", None), ("zoom", [1]), ("muted", 1)])
def test_a_setting_that_this_version_does_not_know_falls_back(tmp_path, key, value):
    library = Library(tmp_path / "library.db")
    library.put("setting." + key, value)
    catalogue = Catalogue(FakeTransport([]))
    api = Api(library, None, catalogue, Account(library, catalogue.transport, tmp_path / "youtube.json"), None, tmp_path)
    assert api.settings()[key] == SETTINGS[key]


def test_the_page_stays_the_same_when_its_files_change(tmp_path, monkeypatch):
    before = musify.page.build_page("n", {})
    changed = tmp_path / "ui"
    changed.mkdir()
    monkeypatch.setattr(musify.page, "UI", changed)  # empty: a page made of these files would fail
    assert musify.page.build_page("n", {}) == before


def test_every_part_of_the_program_is_loaded_at_the_start():
    listed = subprocess.run([sys.executable, "-W", "ignore", "-c", "import json, sys, musify.app; print(json.dumps(sorted(sys.modules)))"],
                            cwd=ROOT, capture_output=True, text=True, check=True).stdout
    parts = {f"musify.{p.stem}" for p in (ROOT / "musify").glob("*.py")} - {"musify.__init__", "musify.__main__"}
    assert parts <= set(json.loads(listed))


def test_every_file_says_which_version_of_a_library_it_needs():
    """Another program may have installed an older one next to it, and that would be taken, or a warning shown."""
    no_choice = {"GLib", "Gio", "GObject"}  # those that belong to Python's own connection
    with_gtk = {"Gdk", "GdkPixbuf", "Graphene", "Gsk", "Pango"}
    for file in ROOT.glob("musify/**/*.py"):
        code = file.read_text(encoding="utf-8")
        needed = {name.strip() for line in re.findall(r"^\s*from gi\.repository import ([^#\n]+)", code, re.M) for name in line.split(",")} - no_choice
        chosen = set(re.findall(r'^gi\.require_version\("(\w+)", "[\d.]+"\)', code, re.M))
        assert needed - chosen - (with_gtk if "Gtk" in chosen else set()) == set(), file.name
