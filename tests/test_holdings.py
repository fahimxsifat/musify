# SPDX-License-Identifier: MIT
"""Reading and changing what somebody has in their account at YouTube Music."""

import pytest
from tests.fake_music import FakeMusic

from musify.holdings import Holdings
from musify.ytmusic import Catalogue, CatalogueError, HttpTransport, Refused, SignedOut


@pytest.fixture
def music():
    return FakeMusic()


@pytest.fixture
def ann(music):
    return music.ann


class Signed:
    """Somebody whose sign-in is always valid."""

    def __init__(self, music):
        self.music, self.valid = music, True

    def signature(self):
        return {"Cookie": "", "somebody": self.music.ann} if self.valid else None

    def refuse(self, _signature):
        self.valid = False


@pytest.fixture
def account(music, monkeypatch):
    monkeypatch.setattr(music, "who", lambda headers: (headers or {}).get("somebody"))
    return Signed(music)


@pytest.fixture
def holdings(music, account):
    transport = HttpTransport(session=music, pause=0)
    transport.account = account
    return Holdings(transport, Catalogue(transport))


def songs(*numbers):
    return [{"id": f"song{number:07}", "title": f"Song {number}"} for number in numbers]


def own_list(number, title, *content, own=True):
    return {"id": number, "title": title, "description": "For the road", "own": own, "songs": [{**song, "entry": f"SET{i}"} for i, song in enumerate(content, 1)]}


# ---- reading


def test_liked_songs_from_the_newest_to_the_oldest(holdings, ann):
    ann.liked = songs(*range(1, 9))
    found = holdings.all("song")
    assert [track["title"] for track in found] == [f"Song {n}" for n in range(1, 9)], "several parts of a page"
    assert found[0]["artists"] == [{"name": "Ann Example", "id": "UCann"}] and found[0]["duration"] == 200


def test_an_episode_is_no_song(holdings, ann):
    """It can be marked with a thumb there, but likes here are music."""
    ann.liked = [*songs(1), {"id": "talk0000001", "title": "Night Talk 12", "kind": "PODCAST_EPISODE"}, *songs(2)]
    assert [track["title"] for track in holdings.all("song")] == ["Song 1", "Song 2"]


def test_albums(holdings, ann):
    ann.albums = [{"id": f"MPREb_{n}", "list": f"OLAK5uy_{n}", "title": f"Album {n}"} for n in range(5)]
    found = holdings.all("album")
    assert [(one["type"], one["id"], one["title"], one["playlistId"]) for one in found] == [("album", f"MPREb_{n}", f"Album {n}", f"OLAK5uy_{n}") for n in range(5)]


def test_artists(holdings, ann):
    ann.artists = [{"id": f"UC{n}", "title": f"Artist {n}"} for n in range(4)]
    assert [(one["type"], one["id"], one["title"]) for one in holdings.all("artist")] == [("artist", f"UC{n}", f"Artist {n}") for n in range(4)]


def test_podcasts(holdings, ann):
    ann.podcasts = [{"id": "MPSPPLnight", "title": "Night Talk"}]
    assert [(one["type"], one["id"], one["title"]) for one in holdings.all("podcast")] == [("podcast", "MPSPPLnight", "Night Talk")]


def test_playlists_of_ones_own_and_of_others(holdings, ann):
    """The tile for a new one and the list of liked songs are no playlists."""
    ann.playlists = [own_list("PL1", "Road trip", *songs(1, 2)), own_list("PL2", "Chill mix", *songs(3), own=False), own_list("PL3", "Party"), own_list("PL4", "Rain")]
    own, others = holdings.playlists()
    assert [(one["id"], one["title"], one["count"]) for one in own] == [("PL1", "Road trip", 2), ("PL3", "Party", 0), ("PL4", "Rain", 0)]
    assert [(one["type"], one["id"], one["title"], one["author"]) for one in others] == [("playlist", "PL2", "Chill mix", "Somebody Else")]
    assert holdings.all("playlist") == others


def test_ones_own_playlists_are_known_by_what_can_be_added_to_as_well(holdings, ann, music, monkeypatch):
    """In case the menu of a playlist changes one day."""
    monkeypatch.setattr(FakeMusic, "_card", staticmethod(lambda number, title, one, who=None, card=FakeMusic._card: card(number, title, one and {**one, "own": False}, who)))
    ann.playlists = [own_list("PL1", "Road trip"), own_list("PL2", "Chill mix", own=False)]
    assert [[one["id"] for one in part] for part in holdings.playlists()] == [["PL1"], ["PL2"]]


@pytest.mark.parametrize("kind", ["song", "album", "artist", "podcast", "playlist"])
def test_an_empty_library(holdings, kind):
    assert holdings.all(kind) == []


@pytest.mark.parametrize("kind", ["song", "album", "artist", "podcast", "playlist"])
def test_for_a_visitor_it_is_not_empty_but_unknown(holdings, account, kind):
    account.valid = False
    with pytest.raises(SignedOut):
        holdings.all(kind)


def test_a_sign_in_that_ends_between_two_parts(holdings, ann, music, monkeypatch):
    ann.liked = songs(*range(1, 9))
    asked = music.answer
    monkeypatch.setattr(music, "answer", lambda endpoint, body, token, who, headers=None: asked(endpoint, body, token, None if "continuation" in body else who, headers))
    with pytest.raises(SignedOut):
        holdings.all("song")


@pytest.mark.parametrize("following", [
    {"contents": {}},  # in a form nobody knows
    {"continuationContents": {"gridContinuation": {"items": [], "continuations": [{"nextContinuationData": {"continuation": "FEmusic_liked_albums#3"}}]}}},  # in circles
])
def test_a_page_that_cannot_be_read_to_its_end(holdings, ann, music, monkeypatch, following):
    ann.albums = [{"id": f"MPREb_{n}", "list": f"OLAK5uy_{n}", "title": f"Album {n}"} for n in range(5)]
    part = FakeMusic._part
    monkeypatch.setattr(FakeMusic, "_part", lambda self, page, start, who: following if start else part(self, page, start, who))
    with pytest.raises(CatalogueError):
        holdings.all("album")


def test_an_answer_that_does_not_say_who_it_is_for(holdings, ann, music, monkeypatch):
    ann.liked = songs(1)
    asked = music.answer
    monkeypatch.setattr(music, "answer", lambda *args: {**asked(*args), "responseContext": {}})
    with pytest.raises(CatalogueError):
        holdings.all("song")


def test_the_songs_of_a_playlist(holdings, ann):
    ann.playlists = [own_list("PL1", "Road trip", *songs(*range(1, 9)))]
    found = holdings.content("PL1")
    assert (found["title"], found["description"]) == ("Road trip", "For the road")
    assert [(track["title"], track["entry"]) for track in found["tracks"]] == [(f"Song {n}", f"SET{n}") for n in range(1, 9)]


def test_what_was_heard_on_every_device(holdings, ann):
    ann.history = [("Today", songs(1, 2)), ("Yesterday", songs(3))]
    assert [(part["title"], [track["title"] for track in part["items"]]) for part in holdings.history()] == [("Today", ["Song 1", "Song 2"]), ("Yesterday", ["Song 3"])]


# ---- one thing


@pytest.mark.parametrize("kind, there, elsewhere", [
    ("song", "song0000001", "song0000002"), ("album", "MPREb_1", "MPREb_2"), ("artist", "UC1", "UC2"), ("podcast", "MPSPPL1", "MPSPPL2"), ("playlist", "PL1", "PL2")])
def test_whether_it_is_there(holdings, ann, music, kind, there, elsewhere):
    ann.liked, ann.albums, ann.artists = songs(1), [{"id": "MPREb_1", "list": "OLAK5uy_1", "title": "A"}], [{"id": "UC1", "title": "B"}]
    ann.podcasts, ann.playlists = [{"id": "MPSPPL1", "title": "C"}], [own_list("PL1", "D", own=False)]
    music.signed_in["proof/2"] = [[type(ann)("Ben", "@ben", "222", playlists=[own_list("PL2", "E")])]]
    assert holdings.has(kind, there) is True
    assert holdings.has(kind, elsewhere) is False


@pytest.mark.parametrize("kind, number", [("song", "x"), ("album", "MPREb_1"), ("artist", "UC1"), ("podcast", "MPSPPL1"), ("playlist", "PL1")])
def test_when_nothing_is_said_about_it_nobody_knows(holdings, music, monkeypatch, kind, number):
    monkeypatch.setattr(FakeMusic, "_browse", lambda *_: {"contents": {}})
    monkeypatch.setattr(FakeMusic, "_next", lambda *_: {})
    assert holdings.has(kind, number) is None


def test_liking_and_unliking(holdings, ann, music):
    ann.liked = songs(1)
    holdings.put("song", {"id": "song0000002"}, True)
    assert [song["id"] for song in ann.liked] == ["song0000002", "song0000001"]
    holdings.put("song", {"id": "song0000001"}, False)
    assert [song["id"] for song in ann.liked] == ["song0000002"]
    assert music.done("like/like") == [{"target": {"videoId": "song0000002"}}]


def test_saving_an_album_whose_number_as_a_playlist_is_not_known(holdings, ann, music):
    holdings.put("album", {"id": "MPREb_7"}, True)
    holdings.put("album", {"id": "MPREb_8", "playlistId": "OLAK5uy_8"}, True)
    assert [one["id"] for one in ann.albums] == ["MPREb_8", "MPREb_7"]
    assert music.done("browse") == [{"browseId": "MPREb_7"}]
    holdings.put("album", {"id": "MPREb_7"}, False)
    assert [one["id"] for one in ann.albums] == ["MPREb_8"]


def test_following_artists_and_podcasts_and_saving_playlists(holdings, ann, music):
    holdings.put("artist", {"id": "UC5"}, True)
    holdings.put("podcast", {"id": "MPSPPLshow5"}, True)
    holdings.put("playlist", {"id": "PL5"}, True)
    assert [one["id"] for one in (*ann.artists, *ann.podcasts, *ann.playlists)] == ["UC5", "MPSPPLshow5", "PL5"]
    for kind, number in (("artist", "UC5"), ("podcast", "MPSPPLshow5"), ("playlist", "PL5")):
        holdings.put(kind, {"id": number}, False)
    assert not (ann.artists or ann.podcasts or ann.playlists)


def test_a_visitor_changes_nothing(holdings, account, ann, music):
    account.valid = False
    with pytest.raises(SignedOut):
        holdings.put("song", {"id": "song0000001"}, True)
    assert music.asked == []


# ---- playlists


@pytest.fixture
def trip(ann):
    ann.playlists = [own_list("PL1", "Road trip", *songs(1, 2, 3, 4))]
    return ann.playlists[0]


def titles(one):
    return [song["title"] for song in one["songs"]]


def test_a_new_playlist(holdings, ann):
    number = holdings.create("Rain", "For grey days")
    assert [(one["id"], one["title"], one["description"], one["privacy"]) for one in ann.playlists] == [(number, "Rain", "For grey days", "PRIVATE")]


def test_adding_songs_says_which_numbers_they_have_there(holdings, trip):
    numbers = holdings.add("PL1", ["song0000009", "song0000008"])
    assert [(song["id"], song["entry"]) for song in trip["songs"][4:]] == [("song0000009", numbers[0]), ("song0000008", numbers[1])]


def test_songs_that_are_there_already(holdings, trip):
    with pytest.raises(Refused):
        holdings.add("PL1", ["song0000009", "song0000001"])
    assert len(trip["songs"]) == 4
    assert len(holdings.add("PL1", ["song0000009", "song0000001"], repeats=True)) == 2 and len(trip["songs"]) == 6


def test_adding_many_songs(holdings, trip, music):
    numbers = holdings.add("PL1", [f"many{n:07}" for n in range(120)])
    assert [song["entry"] for song in trip["songs"][4:]] == numbers and len(numbers) == 120
    assert len(music.done("browse/edit_playlist")) == 3


def test_removing_songs(holdings, trip):
    holdings.remove("PL1", [("SET2", "song0000002"), ("SET4", "song0000004")])
    assert titles(trip) == ["Song 1", "Song 3"]


def test_moving_songs(holdings, trip):
    holdings.move("PL1", [("SET3", "SET1"), ("SET4", "SET1")])
    assert titles(trip) == ["Song 3", "Song 4", "Song 1", "Song 2"]
    holdings.move("PL1", [("SET3", None), ("SET1", None)])
    assert titles(trip) == ["Song 4", "Song 2", "Song 3", "Song 1"]


def test_a_new_name(holdings, trip):
    holdings.edit("PL1", "By night", "")
    assert (trip["title"], trip["description"]) == ("By night", "")


def test_deleting_a_playlist(holdings, trip, ann):
    holdings.delete("PL1")
    assert ann.playlists == []


def test_what_cannot_be_done(holdings, trip):
    with pytest.raises(Refused):
        holdings.add("PLother", ["song0000009"])
