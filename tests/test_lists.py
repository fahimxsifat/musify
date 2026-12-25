# SPDX-License-Identifier: MIT
"""The listener's playlists that live in their account at YouTube Music."""

import pytest
from tests.fake_music import FakeMusic, connected

from musify.holdings import Holdings
from musify.library import Library
from musify.lists import Lists
from musify.ytmusic import Catalogue, CatalogueError


@pytest.fixture
def clock():
    class Clock:
        now = 1_800_000_000.0

        def __call__(self):
            return self.now
    return Clock()


@pytest.fixture
def music():
    return FakeMusic()


@pytest.fixture
def lib(tmp_path, clock):
    library = Library(tmp_path / "library.db", clock=clock)
    yield library
    library.close()


@pytest.fixture
def lists(tmp_path, music, lib, clock):
    _, transport = connected(tmp_path, lib, music, clock)
    return Lists(lib, Holdings(transport, Catalogue(transport)), clock=clock)


def make(ann, number, title, *names):
    ann.playlists.append({"id": number, "title": title, "description": "For the road", "own": True, "songs": [{"id": name, "title": f"Song {name}", "entry": f"SET{name}"} for name in names]})
    return ann.playlists[-1]


@pytest.fixture
def trip(music, lists):
    """A playlist that was seen in the account, and opened."""
    one = make(music.ann, "PL1", "Road trip", *"abcde")
    lists.take(lists.holdings.playlists()[0])
    lists.open("PL1")
    music.asked.clear()
    return one


def track(name, **more):
    return {"type": "track", "id": name, "title": f"Song {name}", "artists": [{"name": "Ann Example", "id": "UCann"}], "thumb": f"https://i.ytimg.com/{name}", "kind": "song", **more}


def names(things):
    return "".join(one["id"] for one in things)


def here(lists, number="PL1"):
    return names(lists.open(number)["tracks"])


# ---- seeing them


def test_they_look_like_the_others(lists, music, clock):
    make(music.ann, "PL1", "Road trip", *"abcde")
    make(music.ann, "PL2", "Rain")
    lists.take(lists.holdings.playlists()[0])
    found = lists.all()
    assert [(one["type"], one["id"], one["title"], one["count"], one["mine"]) for one in found] == [("playlist", "PL1", "Road trip", 5, True), ("playlist", "PL2", "Rain", 0, True)]
    assert found[0]["added"] > found[1]["added"] > clock.now - 1 and found[0]["changed"] == found[0]["added"]
    assert "PL1" in lists and "PLother" not in lists


def test_opening_one(lists, trip, music, clock):
    page = lists.open("PL1")
    assert (page["type"], page["title"], page["description"], page["count"], page["mine"]) == ("playlist", "Road trip", "For the road", 5, True)
    assert [(one["id"], one["entry"]) for one in page["tracks"]] == [(name, f"SET{name}") for name in "abcde"]
    assert len(page["covers"]) == 4 and lists.all()[0]["covers"] == page["covers"]
    assert music.asked == [], "it is kept here"


def test_one_that_was_never_seen(lists, music):
    make(music.ann, "PL1", "Road trip", *"ab")
    with pytest.raises(CatalogueError):
        lists.open("PL1")


def test_without_a_connection_the_copy_is_shown(lists, trip, music, clock):
    music.down, clock.now = True, clock.now + 10**6
    assert here(lists) == "abcde"
    with pytest.raises(CatalogueError):
        lists.renew("PL1")
    assert here(lists) == "abcde"


def test_changes_from_elsewhere(lists, trip, music, clock):
    trip["songs"].pop(0)
    trip["title"] = "Long trip"
    assert not lists.renew("PL1") and music.asked == [], "it was read a moment ago"
    clock.now += 60
    assert lists.renew("PL1")
    assert here(lists) == "bcde" and (lists.all()[0]["title"], lists.all()[0]["count"], lists.all()[0]["changed"]) == ("Long trip", 4, clock.now)
    clock.now += 60
    assert not lists.renew("PL1"), "nothing has changed"


def test_what_the_account_has_now(lists, trip, music, clock):
    """`take` is called now and then with everything that is there."""
    make(music.ann, "PL2", "Rain", "x")
    clock.now += 3600
    lists.take(lists.holdings.playlists()[0])
    assert [one["title"] for one in lists.all()] == ["Rain", "Road trip"]
    before = lists.all()[1]
    clock.now += 3600
    lists.take(lists.holdings.playlists()[0])
    assert lists.all()[1] == before, "nothing has changed"
    trip["songs"].pop()
    trip["title"] = "Long trip"
    lists.take(lists.holdings.playlists()[0])
    assert (lists.all()[0]["title"], lists.all()[0]["count"], lists.all()[0]["changed"]) == ("Long trip", 4, clock.now)
    assert lists.renew("PL1") and here(lists) == "abcd"
    del music.ann.playlists[0]
    lists.take(lists.holdings.playlists()[0])
    assert [one["title"] for one in lists.all()] == ["Rain"]


def test_songs_that_cannot_be_played_any_more_are_no_change(lists, trip, clock):
    """The account counts them, but doesn't say what they are."""
    trip["songs"].append({"id": "", "title": "", "entry": "SETgone"})
    clock.now += 3600
    lists.take(lists.holdings.playlists()[0])
    lists.renew("PL1")
    changed = lists.all()[0]["changed"]
    assert here(lists) == "abcde" and lists.all()[0]["count"] == 5
    clock.now += 3600
    lists.take(lists.holdings.playlists()[0])
    assert lists.all()[0]["changed"] == changed and lists.all()[0]["count"] == 5


# ---- changing them


def test_adding_songs(lists, trip, clock):
    clock.now += 60
    assert lists.add("PL1", [track("x"), track("y")]) == {"added": 2, "skipped": 0}
    assert names(trip["songs"]) == here(lists) == "abcdexy"
    assert [one["entry"] for one in lists.open("PL1")["tracks"][5:]] == [one["entry"] for one in trip["songs"][5:]]
    assert lists.open("PL1")["tracks"][5]["title"] == "Song x" and lists.all()[0]["changed"] == clock.now


def test_songs_that_are_in_it_already(lists, trip):
    assert lists.add("PL1", [track("a"), track("x"), track("b")]) == {"added": 1, "skipped": 2}
    assert lists.add("PL1", [track("a")]) == {"added": 0, "skipped": 1}
    assert names(trip["songs"]) == here(lists) == "abcdex"
    assert lists.add("PL1", [track("a")], repeats=True) == {"added": 1, "skipped": 0}
    assert names(trip["songs"]) == here(lists) == "abcdexa"


def test_a_song_that_somebody_added_elsewhere(lists, trip):
    trip["songs"].append({"id": "x", "title": "Song x", "entry": "SETx"})
    assert lists.add("PL1", [track("x"), track("y")]) == {"added": 1, "skipped": 1}
    assert names(trip["songs"]) == here(lists) == "abcdexy"


def test_adding_to_one_that_was_not_opened_yet(lists, music):
    trip = make(music.ann, "PL1", "Road trip", *"abc")
    lists.take(lists.holdings.playlists()[0])
    music.asked.clear()
    assert lists.add("PL1", [track("x")]) == {"added": 1, "skipped": 0}
    assert not music.done("browse"), "this way it is quick"
    assert lists.all()[0]["count"] == 4 and here(lists) == names(trip["songs"]) == "abcx"
    assert lists.add("PL1", [track("x"), track("y")]) == {"added": 1, "skipped": 1}


def test_adding_very_many(lists, trip):
    many = [track(f"many{n}") for n in range(120)]
    assert lists.add("PL1", [*many, track("a")]) == {"added": 120, "skipped": 1}
    assert len(trip["songs"]) == len(lists.open("PL1")["tracks"]) == 125


def test_when_it_is_not_said_what_became_of_them(lists, trip, music, monkeypatch):
    edit = FakeMusic._browse_edit_playlist
    monkeypatch.setattr(FakeMusic, "_browse_edit_playlist", lambda *args: {"status": edit(*args)["status"]})
    lists.add("PL1", [track("x")])
    assert here(lists) == "abcdex" and all(one["entry"] for one in lists.open("PL1")["tracks"]), "it is read again"


def test_removing_songs_and_putting_them_back(lists, trip):
    removed = lists.remove("PL1", ["SETb", "SETc", "SETe"])
    assert names(trip["songs"]) == here(lists) == "ad" and lists.all()[0]["count"] == 2
    lists.put_back("PL1", removed)
    assert names(trip["songs"]) == here(lists) == "abcde"
    assert [one["entry"] for one in lists.open("PL1")["tracks"]] == [one["entry"] for one in trip["songs"]]


@pytest.mark.parametrize("moving, before, after", [("de", "b", "adebc"), ("ab", None, "cdeab"), ("ca", "e", "bdcae"), ("bc", "c", "abcde"), ("ed", "e", "abced")])
def test_moving_songs(lists, trip, moving, before, after):
    lists.move("PL1", [f"SET{name}" for name in moving], before and f"SET{before}")
    assert names(trip["songs"]) == here(lists) == after


def test_a_new_name(lists, trip):
    lists.edit("PL1", " By night ", " Slow ones ")
    assert (trip["title"], trip["description"]) == ("By night", "Slow ones")
    assert (lists.open("PL1")["title"], lists.open("PL1")["description"], lists.all()[0]["title"]) == ("By night", "Slow ones", "By night")
    lists.edit("PL1", " ", "")
    assert trip["title"] == "Untitled playlist"


def test_deleting(lists, trip, music):
    lists.delete("PL1")
    assert music.ann.playlists == [] and lists.all() == []


def test_a_new_one(lists, music, clock):
    made = lists.create("Rain", [track("a"), track("b")], "Grey days")
    assert (made["title"], made["description"], names(made["tracks"]), made["count"]) == ("Rain", "Grey days", "ab", 2)
    assert (music.ann.playlists[0]["id"], names(music.ann.playlists[0]["songs"])) == (made["id"], "ab")
    lists.take([])
    assert len(lists.all()) == 1, "the account may need a while to show it"
    clock.now += 3600
    lists.take([])
    assert lists.all() == []


def test_a_deleted_one_does_not_come_back_at_once(lists, trip, clock):
    before = lists.holdings.playlists()[0]
    lists.delete("PL1")
    lists.take(before)
    assert lists.all() == [] and "PL1" not in lists, "the account may still show it for a while"
    clock.now += 3600
    lists.take(before)
    assert len(lists.all()) == 1, "it really is still there"


def test_what_was_done_here_is_no_change_from_elsewhere(lists, trip, clock):
    clock.now += 60
    before = lists.holdings.playlists()[0]
    lists.add("PL1", [track("x"), track("y"), track("z")])
    lists.remove("PL1", ["SETa"])
    lists.edit("PL1", "Long trip", "")
    changed = clock.now
    clock.now += 60
    lists.take(before)
    assert (lists.all()[0]["title"], lists.all()[0]["count"]) == ("Long trip", 7), "its pages may still show how it was"
    clock.now += 3600
    lists.take(lists.holdings.playlists()[0])
    assert (lists.all()[0]["count"], lists.all()[0]["changed"]) == (7, changed)


def test_after_a_change_it_is_not_read_right_away(lists, trip, music, clock):
    lists.add("PL1", [track("x")])
    music.asked.clear()
    clock.now += 60
    assert not lists.renew("PL1") and music.asked == []
    clock.now += 120
    assert not lists.renew("PL1") and music.done("browse")


def test_the_account_is_looked_at_while_songs_are_added(lists, trip, monkeypatch):
    add = lists.holdings.add

    def slow(*args):
        entries = add(*args)
        lists.take(lists.holdings.playlists()[0])
        return entries
    monkeypatch.setattr(lists.holdings, "add", slow)
    lists.add("PL1", [track("x"), track("y")])
    assert lists.all()[0]["count"] == 7


def test_a_move_that_changes_nothing(lists, trip, music):
    lists.move("PL1", ["SETb"], "SETc")
    lists.move("PL1", ["SETe"], None)
    assert music.asked == [] and here(lists) == "abcde"


def test_opening_one_that_is_being_changed(lists, music, monkeypatch):
    make(music.ann, "PL1", "Road trip", *"abc")
    lists.take(lists.holdings.playlists()[0])
    add, seen = lists.holdings.add, []

    def slow(*args):
        seen.append(here(lists))
        return add(*args)
    monkeypatch.setattr(lists.holdings, "add", slow)
    lists.add("PL1", [track("x")])
    assert seen == ["abc"] and here(lists) == "abcx"


def test_pictures(lists, music):
    """Before it is opened, YouTube Music's own picture stands for it."""
    make(music.ann, "PL1", "Road trip", *"ab")
    make(music.ann, "PL2", "Rain")
    lists.take(lists.holdings.playlists()[0])
    full, empty = lists.all()
    assert full["thumb"] and not full["covers"] and not empty.get("thumb")
    lists.open("PL1")
    assert len(lists.all()[0]["covers"]) == 2


def test_new_ones_without_a_name(lists, lib):
    lib.create_playlist("My playlist #1")
    assert [lists.create("", [])["title"] for _ in range(2)] == ["My playlist #2", "My playlist #3"]
    assert lib.playlist(lib.create_playlist(""))["title"] == "My playlist #4"


def test_when_a_change_does_not_work(lists, trip, music):
    music.down = True
    for change in (lambda: lists.add("PL1", [track("x")]), lambda: lists.remove("PL1", ["SETa"]), lambda: lists.move("PL1", ["SETa"], None),
                   lambda: lists.edit("PL1", "x", ""), lambda: lists.delete("PL1"), lambda: lists.create("New", [])):
        with pytest.raises(CatalogueError):
            change()
    assert here(lists) == "abcde" and [one["title"] for one in lists.all()] == ["Road trip"]


def test_a_change_while_it_is_read(lists, trip, clock, monkeypatch):
    """What is read then is older than the change."""
    clock.now += 60
    content = lists.holdings.content

    def slow(number):
        found = content(number)
        lists.remove("PL1", ["SETa"])
        return found
    monkeypatch.setattr(lists.holdings, "content", slow)
    assert not lists.renew("PL1")
    assert here(lists) == "bcde"


def test_when_it_was_heard(lists, lib, trip):
    lib.record_play(track("a"), {"type": "playlist", "id": "PL1", "title": "Road trip"})
    assert lists.all()[0]["played"]


def test_leaving_the_account(lists, lib, trip):
    lib.part(keep=True)
    assert lists.all() == []
