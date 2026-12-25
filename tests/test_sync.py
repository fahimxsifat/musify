# SPDX-License-Identifier: MIT
"""Keeping the library here and the one of an account at YouTube Music the same, without the internet."""

import threading

import pytest
from tests.fake_music import Browser, Channel, FakeMusic, connected

from musify.holdings import Holdings
from musify.library import Library
from musify.lists import Lists
from musify.sync import Sync
from musify.ytmusic import Catalogue, CatalogueError, Refused, SignedOut


@pytest.fixture
def clock():
    class Clock:
        now = 1_800_000_000.0

        def __call__(self):
            self.now += 0.001
            return self.now
    return Clock()


@pytest.fixture
def music():
    return FakeMusic()


@pytest.fixture
def ann(music):
    return music.ann


@pytest.fixture
def lib(tmp_path, clock):
    library = Library(tmp_path / "library.db", clock=clock)
    yield library
    library.close()


@pytest.fixture
def browser():
    return Browser()


@pytest.fixture
def sync(tmp_path, music, lib, clock, browser):
    account, transport = connected(tmp_path, lib, music, clock, browser)
    holdings = Holdings(transport, Catalogue(transport))
    sync = Sync(lib, account, holdings, Lists(lib, holdings, clock), clock=clock, pause=0)
    sync.account = account
    sync.news = []
    sync.on_change = lambda: sync.news.append(liked(lib))
    return sync


def track(number, title=None, **more):
    return {"type": "track", "id": number, "title": title or f"Song {number}", "artists": [{"name": "Ann Example", "id": "UCann"}], "kind": "song", **more}


def songs(*numbers):
    return [{"id": number, "title": f"Song {number}"} for number in numbers]


def ids(things):
    return [one["id"] for one in things]


def liked(lib):
    return ids(lib.liked())


def like(sync, lib, number, on=True, **more):
    """As the interface does it."""
    song = track(number, **more)
    lib.like(song, on)
    sync.note("song", song, on)


def save(sync, lib, item, on=True):
    lib.save(item, on)
    sync.note(item["type"], item, on)


def later(clock, hours):
    clock.now += hours * 3600


@pytest.fixture
def filled(ann, sync, lib, music):
    """Both sides have the same."""
    ann.liked = songs("a", "b", "c", "d")
    ann.albums = [{"id": "MPREb_1", "list": "OLAK5uy_1", "title": "One"}, {"id": "MPREb_2", "list": "OLAK5uy_2", "title": "Two"}]
    ann.artists = [{"id": "UC1", "title": "Uno"}]
    ann.podcasts = [{"id": "MPSPPLshow1", "title": "Night Talk"}]
    ann.playlists = [{"id": "PLchill", "title": "Chill", "own": False, "songs": []}]
    music.signed_in["proof/9"] = [[Channel("Cleo", "@cleo", "999", playlists=[{**ann.playlists[0], "own": True}])]]
    sync.round()
    sync.news.clear()
    return sync


# ---- the first time


def test_everything_comes_in(filled, lib):
    assert liked(lib) == ["a", "b", "c", "d"]
    assert {(item["type"], item["title"]) for item in lib.saved()} == {("album", "One"), ("album", "Two"), ("artist", "Uno"), ("podcast", "Night Talk"), ("playlist", "Chill")}


def test_what_is_here_already_stays_and_is_not_sent_unasked(sync, lib, ann, music):
    lib.like(track("mine"), True)
    lib.like(track("both"), True)
    ann.liked = songs("both", "theirs")
    assert sync.round() == (1, 0)
    assert liked(lib) == ["both", "mine", "theirs"] and ids(ann.liked) == ["both", "theirs"]
    assert sync.news == [["both", "mine", "theirs"]]


# ---- changes here


def test_a_change_here_is_told_to_the_account(filled, lib, ann, music):
    like(filled, lib, "e")
    like(filled, lib, "b", False)
    save(filled, lib, {"type": "album", "id": "MPREb_3", "title": "Three", "playlistId": "OLAK5uy_3"})
    save(filled, lib, {"type": "artist", "id": "UC1", "title": "Uno"}, False)
    save(filled, lib, {"type": "podcast", "id": "MPSPPLshow2", "title": "More Talk"})
    save(filled, lib, {"type": "playlist", "id": "PLchill", "title": "Chill"}, False)
    music.asked.clear()
    assert filled.round() == (0, 0)
    assert ids(ann.liked) == ["e", "a", "c", "d"] and ids(ann.albums) == ["MPREb_3", "MPREb_1", "MPREb_2"]
    assert (ids(ann.artists), ids(ann.podcasts), ids(ann.playlists)) == ([], ["MPSPPLshow2", "MPSPPLshow1"], [])
    assert not music.done("browse"), "nothing was compared, as it isn't time for that"
    assert filled.waiting == 0


def test_only_what_can_be_there(filled, lib, ann):
    like(filled, lib, "local:x", source="local")
    save(filled, lib, track("talk", kind="episode"))
    save(filled, lib, {"type": "album", "id": "local-album:x", "title": "Files"})
    assert filled.waiting == 0


def test_there_is_word_of_it_so_that_it_can_be_sent_soon(filled, lib):
    told = []
    filled.on_wish = lambda: told.append(filled.waiting)
    like(filled, lib, "e")
    assert told == [1]


def test_without_a_connection_it_waits(filled, lib, ann, music):
    music.down = True
    like(filled, lib, "e")
    with pytest.raises(CatalogueError):
        filled.round()
    assert filled.waiting == 1
    music.down = False
    filled.round()
    assert ids(ann.liked)[0] == "e" and filled.waiting == 0


def test_signed_out_it_waits_too(filled, lib, ann, music, browser):
    browser.jars, music.signed_in = {}, {}
    like(filled, lib, "e")
    with pytest.raises(SignedOut):
        filled.round()
    assert filled.account.about()["out"] == "browser"
    filled.round()
    assert filled.waiting == 1, "there is nothing to be done until the sign-in is back"
    browser.jars, music.signed_in = {"first": "proof/2"}, {"proof/2": [[ann]]}
    filled.account.look_again()
    filled.round()
    assert ids(ann.liked)[0] == "e"


def test_what_youtube_refuses_does_not_hold_up_the_rest(filled, lib, ann, music, monkeypatch):
    put = filled.holdings.put

    def picky(kind, item, on):
        if item["id"] == "no":
            raise Refused("error 400")
        put(kind, item, on)
    monkeypatch.setattr(filled.holdings, "put", picky)
    like(filled, lib, "no")
    like(filled, lib, "e")
    filled.round()
    assert ids(ann.liked)[0] == "e" and filled.waiting == 0
    assert liked(lib)[:2] == ["e", "no"], "it stays here"


# ---- changes there


def test_it_is_compared_every_few_hours(filled, ann, music, clock):
    music.asked.clear()
    filled.round()
    assert music.asked == []
    later(clock, 4)
    filled.round()
    assert music.done("browse")


def test_what_was_changed_on_the_phone(filled, lib, ann, clock):
    ann.liked = songs("new", "a", "c", "d")
    ann.albums = ann.albums[:1]
    ann.artists = [{"id": "UC2", "title": "Due"}]
    ann.podcasts = []
    ann.playlists = []
    assert filled.round() == (0, 0)
    assert filled.round(compare=True) == (2, 5)
    assert liked(lib) == ["new", "a", "c", "d"], "the new one is the newest"
    assert {(item["type"], item["title"]) for item in lib.saved()} == {("album", "One"), ("artist", "Due")}


def test_a_page_that_leaves_something_out(filled, lib, ann, music, monkeypatch, clock):
    """Nothing goes because it isn't on a page. YouTube Music is asked about that very thing."""
    everything = filled.holdings.all
    monkeypatch.setattr(filled.holdings, "all", lambda kind, whole: [item for item in everything(kind, whole) if item["id"] not in ("b", "MPREb_1")])
    del ann.liked[2]
    assert filled.round(compare=True) == (0, 1)
    assert liked(lib) == ["a", "b", "d"] and len(lib.saved("album")) == 2


def test_an_empty_page_empties_nothing(filled, lib, ann, music, monkeypatch):
    ann.liked = songs(*(f"song{n}" for n in range(60)))
    filled.round(compare=True)
    monkeypatch.setattr(filled.holdings, "all", lambda kind, whole: [])
    before = liked(lib), lib.saved()
    music.asked.clear()
    assert filled.round(compare=True) == (0, 0)
    assert (liked(lib), lib.saved()) == before and len(before[0]) == 60
    assert len(music.done("next")) < 10, "after a few answers it is clear that the page is wrong"


def test_when_nobody_knows_whether_it_is_gone(filled, lib, ann, monkeypatch):
    ann.liked = []
    monkeypatch.setattr(filled.holdings, "has", lambda kind, number: None)
    assert filled.round(compare=True) == (0, 0) and len(liked(lib)) == 4


def test_a_playlist_that_its_maker_has_deleted(filled, lib, ann, music):
    """YouTube Music can't say anything about it any more, so it stays until the listener removes it."""
    ann.playlists = []
    del music.signed_in["proof/9"]
    assert filled.round(compare=True) == (0, 0) and len(lib.saved("playlist")) == 1


def test_changes_on_both_sides(filled, lib, ann, clock):
    like(filled, lib, "here")
    like(filled, lib, "a", False)
    ann.liked = songs("there", *"abcd")
    filled.round(compare=True)
    assert liked(lib) == ["there", "here", "b", "c", "d"] and ids(ann.liked) == ["here", "there", "b", "c", "d"]
    later(clock, 1)
    assert filled.round(compare=True) == (0, 0)
    assert liked(lib) == ["there", "here", "b", "c", "d"]


def test_a_part_that_cannot_be_read_does_not_hold_up_the_others(filled, lib, ann, monkeypatch):
    everything = filled.holdings.all

    def picky(kind, whole):
        if kind == "album":
            raise CatalogueError("YouTube Music sent an unreadable answer")
        return everything(kind, whole)
    monkeypatch.setattr(filled.holdings, "all", picky)
    ann.artists = [{"id": "UC2", "title": "Due"}, *ann.artists]
    with pytest.raises(CatalogueError, match="unreadable"):
        filled.round(compare=True)
    assert len(lib.saved("artist")) == 2 and len(lib.saved("album")) == 2


# ---- whose library it is


def test_somebody_else_has_signed_in_at_the_browser(filled, lib, ann, music):
    ben = Channel("Ben", "@ben", "222", liked=songs("bens"))
    music.signed_in = {"proof/1": [[ben]]}
    like(filled, lib, "e")
    assert filled.round(compare=True) == (0, 0)
    assert ids(ben.liked) == ["bens"] and "bens" not in liked(lib)
    assert filled.account.about()["out"] == "other" and filled.waiting == 1


def test_another_profile_of_the_listener(filled, lib, ann, music):
    lib.like(track("own"), True)
    club = Channel("The Club", "@club", "333", page="p1", liked=songs("x", "a"))
    music.signed_in = {"proof/1": [[ann, club]]}
    filled.account.choose("333")
    filled.round()
    assert liked(lib) == ["own", "x", "a"] and lib.saved() == [], "what came from the other one is gone"
    assert ids(ann.liked) == ["a", "b", "c", "d"], "there it is untouched"


def test_leaving(filled, lib):
    filled.leave(keep=False)
    assert liked(lib) == [] and lib.saved() == [] and filled.account.about() is None
    filled.account.use_browser()
    filled.round()
    assert len(liked(lib)) == 4
    filled.leave(keep=True)
    assert len(liked(lib)) == 4 and filled.account.about() is None
    like(filled, lib, "e")
    assert filled.waiting == 0 and filled.round() == (0, 0)


def test_it_can_be_switched_off(filled, lib, ann, music):
    filled.on = False
    like(filled, lib, "e")
    ann.liked = songs("there", *"abc")
    assert filled.round() == filled.round(compare=True) == (0, 0)
    assert liked(lib) == ["e", "a", "b", "c", "d"] and ids(ann.liked) == ["there", "a", "b", "c"]
    filled.on = True
    assert Sync(lib, filled.account, filled.holdings, filled.lists).on is True
    assert filled.round(compare=True) == (1, 1), "what happened in the meantime is made up for"
    assert set(liked(lib)) == set(ids(ann.liked)) == {"there", "e", "a", "b", "c"}


def test_a_backup_that_is_put_back_sends_nothing_out(filled, lib, ann, clock):
    backup = {**lib.export(), "liked": [track("old"), track("b")], "saved": [{"type": "album", "id": "MPREb_9", "title": "Nine"}]}
    for name in "bc":  # one that the backup has, and one that it doesn't have
        like(filled, lib, name, on=False)
    filled.round()
    assert ids(ann.liked) == ["a", "d"]
    lib.restore(backup)
    assert filled.waiting == 0 and filled.round(compare=True) == (0, 0)
    later(clock, 1)
    assert filled.round(compare=True) == (0, 0)
    assert ids(ann.liked) == ["a", "d"] and ids(ann.albums) == ["MPREb_1", "MPREb_2"]
    assert set(liked(lib)) == {"old", "b", "a", "d"} and "MPREb_9" in ids(lib.saved())
    assert {one["id"] for _, one in lib.only_here()} == {"old", "b", "MPREb_9"}, "they can be added to the account with one click"


# ---- the listener's own playlists


def trip(ann, *names):
    ann.playlists.append({"id": "PLtrip", "title": "Road trip", "own": True, "songs": [{"id": name, "title": name, "entry": f"SET{name}"} for name in names]})
    return ann.playlists[-1]


def test_own_playlists_come_too(filled, ann, music):
    one = trip(ann, "a", "b")
    music.asked.clear()
    filled.round(compare=True)
    assert [(item["title"], item["count"]) for item in filled.lists.all()] == [("Road trip", 2)]
    assert len([body for body in music.done("browse") if body.get("browseId") == "FEmusic_liked_playlists"]) == 1
    assert filled.news, "the library has to be drawn again"
    filled.news.clear()
    filled.round(compare=True)
    assert filled.news == [], "nothing is new"
    one["songs"].pop()
    filled.round(compare=True)
    assert filled.news and filled.lists.all()[0]["count"] == 1


def test_own_playlists_come_even_if_the_rest_is_kept_apart(filled, lib, ann, music, clock):
    filled.on = False
    trip(ann, "a")
    ann.liked = songs("new")
    later(clock, 4)
    music.asked.clear()
    assert filled.round() == (0, 0)
    assert [item["title"] for item in filled.lists.all()] == ["Road trip"] and "new" not in liked(lib)
    assert {body["browseId"] for body in music.done("browse") if "browseId" in body} == {"FEmusic_liked_playlists"}


def test_another_profile_has_other_playlists(filled, ann, music):
    trip(ann, "a")
    filled.round(compare=True)
    music.signed_in = {"proof/1": [[ann, Channel("The Club", "@club", "333", page="p1")]]}
    filled.account.choose("333")
    filled.round()
    assert filled.lists.all() == []


# ---- a quick look


def pages(music):
    return [body["browseId"] for body in music.done("browse") if "browseId" in body]


def test_a_glance_brings_what_is_new(filled, lib, ann, music, clock):
    """For whoever comes back from the phone. What went there is left to the next comparison."""
    music.asked.clear()
    filled.round(glance=True)
    assert music.asked == [], "all of it was looked at just now"
    later(clock, 0.2)
    ann.liked = songs("newest", "new", "a", "b", "d")
    trip(ann, "a")
    compared = filled.compared
    assert filled.round(glance=True) == (2, 0)
    assert liked(lib) == ["newest", "new", "a", "b", "c", "d"]
    assert [one["title"] for one in filled.lists.all()] == ["Road trip"] and filled.news
    assert pages(music) == ["VLLM", "FEmusic_liked_playlists"] and "VLLM#3" not in str(music.asked), "only the first part"
    assert filled.compared == compared
    music.asked.clear()
    filled.round(glance=True)
    assert music.asked == [], "once in a while is enough"


def test_a_glance_is_not_enough_after_a_few_hours(filled, music, clock):
    later(clock, 4)
    music.asked.clear()
    filled.round(glance=True)
    assert "FEmusic_liked_albums" in pages(music)


def test_a_glance_when_the_rest_is_kept_apart(filled, lib, ann, music, clock):
    filled.on = False
    later(clock, 0.2)
    ann.liked = songs("new")
    trip(ann, "a")
    music.asked.clear()
    assert filled.round(glance=True) == (0, 0)
    assert pages(music) == ["FEmusic_liked_playlists"] and filled.lists.all()


# ---- on request


def test_adding_everything_to_the_account(filled, lib, ann, music):
    lib.like(track("old"), True)
    lib.like(track("newer"), True)
    lib.save({"type": "album", "id": "MPREb_9", "title": "Nine", "playlistId": "OLAK5uy_9"}, True)
    assert filled.only_here() == 3
    assert filled.add_all() == 3 and filled.only_here() == 0
    filled.round()
    assert ids(ann.liked) == ["newer", "old", "a", "b", "c", "d"] and ids(ann.albums)[0] == "MPREb_9"


def test_how_much_came_from_the_account(filled, lib):
    assert filled.came == 9
    lib.like(track("mine"), True)
    like(filled, lib, "a", False)
    filled.round()
    assert filled.came == 8


def test_how_it_is_going(filled, clock, music):
    at = filled.compared
    assert clock.now - 1 < at <= clock.now
    music.down = True
    with pytest.raises(CatalogueError):
        filled.round(compare=True)
    assert filled.compared == at
    music.down = False
    filled.round(compare=True)
    assert filled.compared > at and not filled.busy


def test_one_after_the_other(filled, lib, ann, monkeypatch):
    """While one is at work, others only leave word, and nobody has to wait."""
    inside, on = threading.Event(), threading.Event()
    everything = filled.holdings.all

    def slow(kind, whole):
        inside.set()
        assert on.wait(5)
        return everything(kind, whole)
    monkeypatch.setattr(filled.holdings, "all", slow)
    first = threading.Thread(target=filled.round, args=[True])
    first.start()
    assert inside.wait(5) and filled.busy
    like(filled, lib, "e")
    assert filled.round() is None
    on.set()
    first.join(5)
    assert ids(ann.liked)[0] == "e" and filled.waiting == 0 and not filled.busy
