"""Likes, playlists, saved items, history and settings, on a real database file."""

import json
import time

import pytest

from musify.library import Library


def song(n, **extra):
    return {"type": "track", "id": f"id{n}", "title": f"Song {n}", "artists": [{"name": f"Artist {n % 3}", "id": f"UC{n % 3}"}],
            "album": None, "thumb": f"https://t/{n}", "duration": 200 + n, "explicit": False, "kind": "song", **extra}


@pytest.fixture
def clock():
    class Clock:
        now = 1_800_000_000.0

        def __call__(self):
            self.now += 1
            return self.now
    return Clock()


@pytest.fixture
def lib(tmp_path, clock):
    return Library(tmp_path / "library.db", clock=clock)


class TestLikes:
    def test_liked_songs_are_listed_newest_first(self, lib):
        lib.like(song(1), True)
        lib.like(song(2), True)
        assert [t["id"] for t in lib.liked()] == ["id2", "id1"]
        assert lib.liked()[0]["title"] == "Song 2"

    def test_unliking_removes_the_song(self, lib):
        lib.like(song(1), True)
        lib.like(song(1), False)
        assert lib.liked() == []
        assert lib.liked_ids() == []

    def test_liking_twice_keeps_one(self, lib):
        lib.like(song(1), True)
        lib.like(song(1), True)
        assert lib.liked_ids() == ["id1"]


class TestPlaylists:
    def test_new_playlist_with_songs(self, lib):
        pid = lib.create_playlist("Road trip", [song(1), song(2)])
        page = lib.playlist(pid)
        assert page["title"] == "Road trip"
        assert [t["id"] for t in page["tracks"]] == ["id1", "id2"]
        assert lib.playlists()[0]["count"] == 2

    def test_when_it_was_made_and_played(self, lib):
        first, second = lib.create_playlist("One"), lib.create_playlist("Two")
        lib.save({"type": "album", "id": "album", "title": "Album", "artists": []}, True)
        assert [p["title"] for p in sorted(lib.playlists(), key=lambda p: p["added"])] == ["One", "Two"]
        assert not any("played" in item for item in [*lib.playlists(), *lib.saved()])
        lib.record_play(song(1), {"type": "playlist", "id": second, "title": "Two"})
        lib.record_play(song(1), {"type": "playlist", "id": first, "title": "One"})
        lib.record_play(song(2), {"type": "album", "id": "album", "title": "Album"})
        lib.record_play(song(2), None)
        played = {item["title"]: item["played"] for item in [*lib.playlists(), *lib.saved()]}
        assert sorted(played, key=played.get) == ["Two", "One", "Album"]

    def test_blank_names_get_a_number(self, lib):
        first, second = lib.create_playlist("  "), lib.create_playlist("")
        assert lib.playlist(first)["title"] == "My playlist #1"
        assert lib.playlist(second)["title"] == "My playlist #2"

    def test_adding_reports_what_was_already_there(self, lib):
        pid = lib.create_playlist("A", [song(1)])
        assert lib.add_to_playlist(pid, [song(1), song(2)]) == {"added": 1, "skipped": 1}
        assert lib.add_to_playlist(pid, [song(1)], allow_repeats=True) == {"added": 1, "skipped": 0}
        assert [t["id"] for t in lib.playlist(pid)["tracks"]] == ["id1", "id2", "id1"]

    def test_removing_one_copy_leaves_the_other(self, lib):
        pid = lib.create_playlist("A", [song(1), song(2)])
        lib.add_to_playlist(pid, [song(1)], allow_repeats=True)
        entry = lib.playlist(pid)["tracks"][0]["entry"]
        lib.remove_from_playlist(pid, [entry])
        assert [t["id"] for t in lib.playlist(pid)["tracks"]] == ["id2", "id1"]

    def test_moving_a_song(self, lib):
        pid = lib.create_playlist("A", [song(n) for n in range(5)])
        entries = [t["entry"] for t in lib.playlist(pid)["tracks"]]
        lib.move_in_playlist(pid, [entries[4]], entries[1])
        assert [t["id"] for t in lib.playlist(pid)["tracks"]] == ["id0", "id4", "id1", "id2", "id3"]
        lib.move_in_playlist(pid, [entries[0]], None)
        assert [t["id"] for t in lib.playlist(pid)["tracks"]] == ["id4", "id1", "id2", "id3", "id0"]

    def test_rename_and_describe(self, lib):
        pid = lib.create_playlist("A")
        lib.edit_playlist(pid, "B", "Words")
        assert (lib.playlist(pid)["title"], lib.playlist(pid)["description"]) == ("B", "Words")

    def test_delete_and_undo(self, lib):
        pid = lib.create_playlist("A", [song(1)])
        lib.delete_playlist(pid)
        assert lib.playlists() == []
        lib.restore_playlist(pid)
        assert lib.playlist(pid)["tracks"][0]["id"] == "id1"

    def test_a_missing_playlist_is_none(self, lib):
        assert lib.playlist("mine:nope") is None

    def test_songs_of_one_album_on_this_computer_have_the_same_cover(self, lib):
        """Each file has a picture of its own, but nobody wants to see that four times."""
        def file(n, album):
            return {**song(n), "id": f"local:{n}", "source": "local", "thumb": f"musify-art://cover/{n}", "album": album and {"name": album, "id": f"local-album:{album}"}}
        lib.create_playlist("Mine", [file(1, "one"), file(2, "one"), file(3, "two"), file(4, None), file(5, None), file(6, "two")])
        assert lib.playlists()[0]["covers"] == [f"musify-art://cover/{n}" for n in (1, 3, 4, 5)]

    def test_covers_come_from_the_first_songs(self, lib):
        pid = lib.create_playlist("A", [song(n) for n in range(6)])
        assert lib.playlists()[0]["covers"] == [f"https://t/{n}" for n in range(4)]
        assert lib.playlist(pid)["covers"] == [f"https://t/{n}" for n in range(4)]


class TestSaved:
    ALBUM = {"type": "album", "id": "MPREb_1", "title": "Album", "artists": [], "thumb": None}

    def test_saving_and_removing(self, lib):
        lib.save(self.ALBUM, True)
        assert [i["id"] for i in lib.saved("album")] == ["MPREb_1"]
        assert lib.saved("artist") == []
        lib.save(self.ALBUM, False)
        assert lib.saved("album") == []


class TestHistory:
    def test_recent_songs_appear_once(self, lib):
        for n in (1, 2, 1):
            lib.record_play(song(n), None)
        assert [t["id"] for t in lib.recent_tracks()] == ["id1", "id2"]

    def test_recent_places(self, lib):
        album = {"type": "album", "id": "MPREb_1", "title": "Album"}
        lib.record_play(song(1), album)
        lib.record_play(song(2), album)
        lib.record_play(song(3), None)
        assert [c["id"] for c in lib.recent_contexts()] == ["MPREb_1"]

    def test_most_played(self, lib):
        for n in (1, 2, 2, 2, 1, 5):
            lib.record_play(song(n), None)
        assert [t["id"] for t in lib.top_tracks()][:2] == ["id2", "id1"]
        assert lib.top_artists()[0]["name"] == "Artist 2"

    def test_an_artist_with_two_names_is_one(self, lib, clock):
        """In another language YouTube Music may write them in other letters. The last one is what the listener reads now."""
        for number, name, page in ((1, "Oasis", "UCoasis"), (2, "オアシス", "UCoasis"), (3, "Oasis", None), (4, "Ann", "UCann"), (4, "Ann", "UCann")):
            clock.now += 1
            lib.record_play({**song(number), "artists": [{"name": name, "id": page}]}, None)
        assert [(artist["name"], artist["id"], artist["count"]) for artist in lib.top_artists()] == [("オアシス", "UCoasis", 3), ("Ann", "UCann", 2)]
        assert [(artist["title"], artist["count"]) for artist in lib.listening()["artists"]] == [("オアシス", 3), ("Ann", 2)]

    def test_old_plays_do_not_count_as_favourites(self, lib, clock):
        lib.record_play(song(1), None)
        clock.now += 100 * 86400
        assert lib.top_tracks(days=30) == []

    def test_what_was_played_in_a_period(self, lib, clock):
        album = {"name": "One", "id": "MPREb_1"}
        lib.record_play(song(1, album=album), None)
        clock.now += 40 * 86400
        for n in (1, 2, 1, 4, 1):
            lib.record_play(song(n, album=album if n == 1 else None), None)
        month = lib.listening(28)
        assert [(t["id"], t["count"]) for t in month["songs"]] == [("id1", 3), ("id4", 1), ("id2", 1)]
        assert (month["plays"], month["songCount"], month["artistCount"]) == (5, 3, 2)
        assert month["seconds"] == 3 * 201 + 202 + 204
        assert month["artists"] == [{"type": "artist", "id": "UC1", "title": "Artist 1", "thumb": "https://t/1", "count": 4, "face": False},
                                    {"type": "artist", "id": "UC2", "title": "Artist 2", "thumb": "https://t/2", "count": 1, "face": False}]
        assert month["albums"] == [{"type": "album", "id": "MPREb_1", "title": "One", "thumb": "https://t/1", "count": 3,
                                    "artists": [{"name": "Artist 1", "id": "UC1"}]}]
        ever = lib.listening()
        assert (ever["plays"], ever["albums"][0]["count"]) == (6, 4)

    def test_artists_without_a_page(self, lib):
        lib.record_play(song(1, artists=[{"name": "My brother", "id": None}], duration=None), None)
        found = lib.listening()
        assert (found["artistCount"], found["seconds"]) == (1, 0)
        assert found["artists"] == [{"type": "artist", "id": None, "title": "My brother", "thumb": "https://t/1", "count": 1, "face": False}]

    def test_the_same_artist_among_the_files_and_online(self, lib):
        for _ in range(2):
            lib.record_play(song(1, artists=[{"name": "ann", "id": None}]), None)
        lib.record_play(song(2, artists=[{"name": "Ann", "id": "UC1"}]), None)
        found = lib.listening()
        assert [(artist["id"], artist["count"]) for artist in found["artists"]] == [("UC1", 3)] and found["artistCount"] == 1

    def test_artists_have_their_own_picture_once_it_is_known(self, lib):
        for n in (1, 2, 3):
            lib.record_play(song(n), None)
        lib.keep_face("UC1", "https://t/face1")
        lib.save({"type": "artist", "id": "UC2", "title": "Artist 2", "thumb": "https://t/face2"}, True)
        lib.save({"type": "artist", "id": "UC0", "title": "Artist 3"}, True)
        assert {a["id"]: (a["thumb"], a["face"]) for a in lib.listening()["artists"]} == {
            "UC1": ("https://t/face1", True), "UC2": ("https://t/face2", True), "UC0": ("https://t/3", False)}

    def test_when_music_was_played(self, lib, clock):
        for day, hour in ((3, 8), (3, 21), (4, 21), (4, 21), (4, 22), (5, 0)):
            clock.now = time.mktime((2026, 12, day, hour, 59, 0, 0, 0, -1))
            lib.record_play(song(1), None)
        found = lib.listening()
        assert {hour: n for hour, n in enumerate(found["hours"]) if n} == {0: 1, 8: 1, 21: 3, 22: 1} and len(found["hours"]) == 24
        assert found["best"] == {"day": "2026-12-04", "plays": 3}

    def test_the_latest_of_equally_good_days(self, lib, clock):
        for day in (3, 4):
            clock.now = time.mktime((2026, 12, day, 12, 0, 0, 0, 0, -1))
            lib.record_play(song(1), None)
        assert lib.listening()["best"] == {"day": "2026-12-04", "plays": 1}

    def test_a_single_year(self, lib, clock):
        for n, date in enumerate([(2024, 7, 1, 12, 0, 0), (2025, 12, 31, 23, 59, 58), (2026, 1, 1, 0, 0, 0), (2026, 12, 23, 9, 0, 0)]):
            clock.now = time.mktime((*date, 0, 0, -1))
            lib.record_play(song(n), None)
        assert [t["id"] for t in lib.listening(year=2026)["songs"]] == ["id3", "id2"]
        assert [t["id"] for t in lib.listening(year=2025)["songs"]] == ["id1"]
        assert lib.listening(year=2025)["best"] == {"day": "2025-12-31", "plays": 1}
        assert lib.listening(7)["years"] == [2026, 2025, 2024]

    def test_nothing_played_yet(self, lib):
        assert lib.listening(28) == {"plays": 0, "seconds": 0, "songs": [], "songCount": 0, "artists": [], "artistCount": 0, "albums": [],
                                     "hours": [0] * 24, "best": None, "years": []}

    def test_clearing(self, lib):
        lib.record_play(song(1), None)
        lib.clear_history()
        assert lib.recent_tracks() == []


class TestSettings:
    def test_defaults_and_changes(self, lib):
        assert lib.get("volume", 0.8) == 0.8
        lib.put("volume", 0.3)
        assert lib.get("volume", 0.8) == 0.3

    def test_everything_survives_a_restart(self, tmp_path, lib):
        lib.put("volume", 0.3)
        lib.like(song(1), True)
        pid = lib.create_playlist("A", [song(2)])
        lib.close()
        again = Library(tmp_path / "library.db")
        assert again.get("volume") == 0.3
        assert again.liked_ids() == ["id1"]
        assert again.playlist(pid)["tracks"][0]["id"] == "id2"


class TestBackup:
    def test_a_backup_restores_into_an_empty_library(self, tmp_path, lib):
        lib.like(song(1), True)
        lib.create_playlist("A", [song(2), song(3)])
        lib.save(TestSaved.ALBUM, True)
        backup = lib.export()
        other = Library(tmp_path / "other.db")
        summary = other.restore(backup)
        assert summary == {"liked": 1, "playlists": 1, "saved": 1, "plays": 0, "episodes": 0}
        assert other.liked_ids() == ["id1"]
        assert [t["id"] for t in other.playlist(other.playlists()[0]["id"])["tracks"]] == ["id2", "id3"]
        assert other.saved("album")[0]["title"] == "Album"

    def test_restoring_twice_adds_nothing(self, lib):
        lib.like(song(1), True)
        lib.create_playlist("A", [song(2)])
        backup = lib.export()
        assert not any(lib.restore(backup).values())
        assert len(lib.playlists()) == 1

    def test_what_you_played_comes_along(self, tmp_path, lib, clock):
        for n, context in ((1, TestSaved.ALBUM), (2, None), (1, None)):
            lib.record_play(song(n), context)
        backup = json.loads(json.dumps(lib.export()))
        other = Library(tmp_path / "other.db", clock=clock)
        other.record_play(song(3), None)
        assert other.restore(backup) == {"liked": 0, "playlists": 0, "saved": 0, "plays": 3, "episodes": 0}
        assert other.recent_tracks()[1:] == lib.recent_tracks() and other.recent_contexts() == lib.recent_contexts()
        assert [(track["id"], track["count"]) for track in other.top_tracks()][0] == ("id1", 2)
        assert other.restore(backup)["plays"] == 0, "it is there already"

    def test_a_backup_from_the_time_of_the_old_name_can_be_read(self, lib):
        own = song(1, id="local:a1", source="local", thumb="trilby-art://cover/a1")
        lib.restore({"format": "trilby-library", "version": 1, "liked": [own], "saved": [], "playlists": []})
        assert lib.liked()[0]["thumb"] == "musify-art://cover/a1"

    def test_a_file_that_is_not_a_backup_is_refused(self, lib):
        with pytest.raises(ValueError):
            lib.restore({"hello": 1})

    @pytest.mark.parametrize("damage", [
        {"liked": [song(4), {"title": "no id"}]}, {"liked": "x"}, {"playlists": [{"title": "B", "tracks": [song(5)]}, {"tracks": 3}]},
        {"saved": [None]}, {"liked": [{**song(4), "id": 7}]}, {"history": 3}, {"history": {"songs": [], "places": [], "plays": [["id4", 5.0, None]]}},
        {"history": {"songs": [song(4)], "places": [], "plays": [["id4", "yesterday", None]]}},
        {"episodes": [{"episode": song(4), "position": "far"}]},
    ])
    def test_a_damaged_backup_changes_nothing(self, lib, damage):
        lib.like(song(1), True)
        before = lib.export()
        with pytest.raises(ValueError):
            lib.restore({**before, **damage})
        assert lib.export() == before


def talk(n, **extra):
    return song(n, id=f"ep{n}", title=f"Episode {n}", kind="episode", artists=[{"name": "Night Talk", "id": "MPSPPLnight"}], published="2026-12-04", **extra)


class TestEpisodes:
    """How far the listener got in each episode of a podcast."""

    def test_it_is_remembered(self, lib):
        lib.reached(talk(1), 600, 3600, False)
        lib.reached(talk(2), 30, 1800, False)
        assert lib.how_far() == {"ep1": [600, 3600, False], "ep2": [30, 1800, False]}
        lib.reached(talk(1), 700.5, 3600, False)
        assert [(e["id"], e["title"], e["kind"], e["published"], e["duration"], e["position"]) for e in lib.unfinished()] == [
            ("ep1", "Episode 1", "episode", "2026-12-04", 3600, 700.5), ("ep2", "Episode 2", "episode", "2026-12-04", 1800, 30)]
        assert [e["id"] for e in lib.unfinished(1)] == ["ep1"]

    def test_finished_ones(self, lib):
        lib.reached(talk(1), 3590, 3600, True)
        assert lib.how_far() == {"ep1": [3590, 3600, True]}
        assert lib.unfinished() == []

    def test_one_that_counts_as_new_again(self, lib):
        lib.reached(talk(1), 3590, 3600, True)
        lib.reached(talk(1), 0, 3600, False)
        assert lib.how_far() == {}

    def test_they_are_no_songs(self, lib):
        for track in (talk(1), talk(1), song(1)):
            lib.record_play(track, None)
        assert [track["id"] for track in lib.top_tracks()] == ["id1"]
        assert [artist["name"] for artist in lib.top_artists()] == ["Artist 1"]
        replay = lib.listening()
        assert (replay["plays"], replay["songCount"], replay["seconds"], sum(replay["hours"]), replay["best"]["plays"]) == (1, 1, 201, 1, 1)
        assert {track["id"] for track in lib.recent_tracks()} == {"ep1", "id1"}
        assert [track["id"] for track in lib.recent_tracks(only_music=True)] == ["id1"]

    def test_a_year_of_nothing_but_podcasts(self, lib):
        lib.record_play(talk(1), None)
        assert lib.listening()["years"] == []

    def test_clearing_the_history_clears_them_too(self, lib):
        lib.reached(talk(1), 600, 3600, False)
        lib.clear_history()
        assert (lib.how_far(), lib.unfinished()) == ({}, [])

    def test_a_backup_takes_them_along(self, tmp_path, lib, clock):
        other = Library(tmp_path / "other.db", clock=clock)
        other.reached(talk(2), 5, 1800, False)  # heard further since
        lib.reached(talk(1), 600, 3600, False)
        lib.reached(talk(2), 30, 1800, False)
        lib.reached(talk(3), 1800, 1800, True)
        other.reached(talk(3), 1800, 1800, True)
        backup = json.loads(json.dumps(lib.export()))
        assert other.restore(backup)["episodes"] == 2
        assert other.how_far() == lib.how_far()
        assert other.unfinished() == lib.unfinished()
        lib.reached(talk(1), 700, 3600, False)
        assert lib.restore(backup)["episodes"] == 0
        assert lib.how_far()["ep1"] == [700, 3600, False]


class TestChangingYourMind:
    def test_removed_songs_go_back_to_where_they_were(self, lib):
        playlist = lib.create_playlist("P", [song(n) for n in range(5)])
        before = lib.playlist(playlist)["tracks"]
        removed = lib.remove_from_playlist(playlist, [before[1]["entry"], before[3]["entry"]])
        assert len(lib.playlist(playlist)["tracks"]) == 3
        lib.put_back(playlist, removed)
        assert lib.playlist(playlist)["tracks"] == before

    def test_only_songs_of_that_playlist_are_removed(self, lib):
        one, two = lib.create_playlist("1", [song(1)]), lib.create_playlist("2", [song(2)])
        assert lib.remove_from_playlist(one, [lib.playlist(two)["tracks"][0]["entry"]]) == []
        assert len(lib.playlist(two)["tracks"]) == 1

    def test_an_unliked_song_can_get_its_old_place_back(self, lib):
        for n in range(3):
            lib.like(song(n), True)
        before = lib.liked()
        lib.like(song(1), False)
        lib.like(song(1), True, added=before[1]["added"])
        assert lib.liked() == before

    def test_several_songs_move_together_and_keep_their_order(self, lib):
        playlist = lib.create_playlist("P", [song(n) for n in range(6)])
        entries = [t["entry"] for t in lib.playlist(playlist)["tracks"]]
        lib.move_in_playlist(playlist, [entries[4], entries[1]], entries[3])
        assert [t["id"] for t in lib.playlist(playlist)["tracks"]] == ["id0", "id2", "id4", "id1", "id3", "id5"]
        lib.move_in_playlist(playlist, [entries[0]], None)
        assert [t["id"] for t in lib.playlist(playlist)["tracks"]][-1] == "id0"
        lib.move_in_playlist(playlist, [entries[2], entries[4]], entries[4])
        assert [t["id"] for t in lib.playlist(playlist)["tracks"]] == ["id2", "id4", "id1", "id3", "id5", "id0"]


class TestLoudness:
    def test_how_loud_a_song_is_is_remembered(self, lib):
        assert lib.loudness("id1") is None
        lib.keep_loudness("id1", -9.5, 0.98, 40)
        assert lib.loudness("id1") == (-9.5, 0.98, 40)
        lib.keep_loudness("id1", -9.7, 0.99, 200)
        assert lib.loudness("id1") == (-9.7, 0.99, 200)

    def test_nothing_is_known_about_a_file_that_was_changed_since(self, lib, clock):
        lib.keep_loudness("local:1", -9.5, 0.98, 200)
        assert lib.loudness("local:1", since=clock.now - 60)
        assert lib.loudness("local:1", since=clock.now + 60) is None


def album(n):
    return {"type": "album", "id": f"MPREb_{n}", "title": f"Album {n}", "artists": [], "playlistId": f"OLAK5uy_{n}"}


class TestAnAccountWithTheSameThings:
    """Likes and saved things that are also in an account at YouTube Music."""

    def test_the_first_time_everything_comes_in(self, lib):
        lib.like(song(2), True)
        lib.like(song(9), True)
        assert lib.meet("song", [song(1), song(2), song(3)], first=True) == (2, 0)
        assert [track["id"] for track in lib.liked()] == ["id9", "id2", "id1", "id3"], "nobody knows when those were liked, so they come last, in their order"
        assert lib.shared("song") == {"id1": True, "id2": False, "id3": True}, "and whether they came from there"

    def test_later_ones_are_the_newest(self, lib):
        lib.meet("song", [song(1)], first=True)
        lib.like(song(5), True)
        assert lib.meet("song", [song(3), song(2), song(1)]) == (2, 0)
        assert [track["id"] for track in lib.liked()] == ["id3", "id2", "id5", "id1"]

    def test_other_things(self, lib):
        lib.save(album(1), True)
        assert lib.meet("album", [album(2), album(1), album(3)], first=True) == (2, 0)
        assert [item["title"] for item in lib.saved("album")] == ["Album 1", "Album 2", "Album 3"]
        assert lib.saved("album")[1]["playlistId"] == "OLAK5uy_2"
        assert lib.meet("album", [album(1)], gone=["MPREb_2", "MPREb_3"]) == (0, 2)
        assert [item["title"] for item in lib.saved("album")] == ["Album 1"] and lib.shared("album") == {"MPREb_1": False}

    def test_only_what_was_in_both_can_go(self, lib):
        lib.like(song(1), True)
        lib.meet("song", [song(2)], first=True)
        assert lib.meet("song", [], gone=["id1", "id2"]) == (0, 1)
        assert lib.liked_ids() == ["id1"]

    def test_what_was_removed_here_does_not_come_back(self, lib):
        lib.meet("song", [song(1)], first=True)
        lib.like(song(1), False)
        assert lib.meet("song", [song(1)]) == (0, 0) and lib.liked_ids() == []

    def test_changes_wait_until_the_account_was_told(self, lib):
        lib.wish("song", song(1), True)
        lib.wish("album", album(1), False)
        first, second = lib.wishes()
        assert [(wish["kind"], wish["item"]["id"], wish["wanted"]) for wish in (first, second)] == [("song", "id1", True), ("album", "MPREb_1", False)]
        assert second["item"]["playlistId"] == "OLAK5uy_1"
        lib.grant(first)
        assert lib.wishes() == [second]
        lib.drop_wish(second)
        assert lib.wishes() == []

    def test_somebody_who_changes_their_mind(self, lib):
        lib.wish("song", song(1), True)
        old, = lib.wishes()
        lib.wish("song", song(1), False)
        lib.grant(old)
        assert [wish["wanted"] for wish in lib.wishes()] == [False], "the account was told, but by now it is wrong"

    def test_what_was_changed_here_is_not_changed_back(self, lib, clock):
        """The account may show for a few minutes what was before."""
        lib.meet("song", [song(1), song(2)], first=True)
        lib.like(song(1), False)
        lib.wish("song", song(1), False)
        lib.like(song(3), True)
        lib.wish("song", song(3), True)
        assert lib.meet("song", [song(1), song(2)], gone=["id3"]) == (0, 0), "it wasn't told yet"
        for wish in lib.wishes():
            lib.grant(wish)
        clock.now += 300
        assert lib.meet("song", [song(1), song(2)]) == (0, 0), "it was told, but doesn't show it yet"
        assert [track["id"] for track in lib.liked()] == ["id3", "id2"]
        clock.now += 600
        assert lib.meet("song", [song(3), song(2)]) == (0, 0)
        assert lib.shared("song") == {"id2": True, "id3": False}
        assert lib.meet("song", [song(3), song(1), song(2)]) == (1, 0), "somebody liked it again elsewhere"

    def test_what_seems_to_be_missing(self, lib):
        lib.meet("song", [song(1), song(2), song(3)], first=True)
        lib.meet("album", [album(1)], first=True)
        lib.wish("song", song(3), True)
        assert lib.missing("song", {"id1"}) == ["id2"], "what was changed here is no question"
        assert lib.missing("album", set()) == ["MPREb_1"]

    def test_what_only_this_computer_has(self, lib):
        lib.meet("song", [song(1)], first=True)
        for one in (song(2), song(3, id="local:x", source="local"), song(4, kind="episode"), song(5)):
            lib.like(one, True)
        for one in (album(1), album(2), {**album(3), "id": "local-album:3"}, song(6, kind="episode")):
            lib.save(one, True)
        lib.meet("album", [album(2)], first=True)
        lib.wish("song", song(5), True)
        assert [(kind, item["id"]) for kind, item in lib.only_here()] == [("album", "MPREb_1"), ("song", "id2")]
        lib.like(song(7), True)
        assert [item["id"] for kind, item in lib.only_here()] == ["MPREb_1", "id2", "id7"], "the oldest first"

    def test_leaving_the_account(self, lib):
        def fill():
            lib.like(song(1), True)
            lib.meet("song", [song(1), song(2)], first=True)
            lib.meet("album", [album(1)], first=True)
            lib.wish("song", song(1), True)
        fill()
        lib.part(keep=True)
        assert [track["id"] for track in lib.liked()] == ["id1", "id2"] and lib.saved("album")
        assert lib.shared("song") == lib.shared("album") == {} and lib.wishes() == []
        lib.like(song(2), False)
        lib.save(album(1), False)
        fill()
        lib.part(keep=False)
        assert lib.liked_ids() == ["id1"] and lib.saved("album") == [], "what came from there goes with it"
        assert lib.shared("song") == lib.shared("album") == {} and lib.wishes() == []


def test_works_from_several_threads(lib):
    import threading
    threads = [threading.Thread(target=lambda n=n: lib.like(song(n), True)) for n in range(20)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(lib.liked_ids()) == 20
