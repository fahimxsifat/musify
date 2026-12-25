"""The calls the interface can make, end to end over real storage and recorded pages."""

import errno
import pathlib
import re
import shutil
import time

import pytest
from mutagen.flac import FLAC
from tests.fake_music import Browser

from musify.api import Api, ApiError
from musify.genres import Genres
from musify.library import Library
from musify.lounge import TvError
from musify.shares import ShareError
from musify.local import LocalMusic
from musify.sound import NEUTRAL
from musify.spotify import SpotifyError
from musify.translate import TranslatorError
from musify.youtube import Account
from musify.ytmusic import Catalogue, CatalogueError
from tests.made_up import artist_page, episode, more_episodes, podcast_page, row, sections, show_card

FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def song(name):
    return {"type": "track", "id": name, "title": f"Song {name}", "artists": [], "thumb": None, "kind": "song"}


@pytest.fixture
def api(tmp_path, transport):
    def browse(prefix):
        return lambda e, b, c: (b.get("browseId") or "").startswith(prefix)
    catalogue = Catalogue(transport([
        (browse("VLOLAK5uy"), "album_audio"), (browse("VL"), "playlist"), (browse("MPREb"), "album"), (browse("UC"), "artist"),
        (browse("FEmusic_home"), "home"), (browse("FEmusic_moods_and_genres"), "moods"),
        (lambda e, b, c: e == "next", "next_radio"),
        (lambda e, b, c: e == "search", "search_songs"),
    ]))
    lyrics_calls = []

    class Lyrics:
        calls = lyrics_calls

        def find(self, track, own=""):
            lyrics_calls.append(track["id"])
            return {"synced": [], "plain": own or "la", "instrumental": False, "source": "file" if own else "LRCLIB"}

    library = Library(tmp_path / "l.db")
    account = Account(library, catalogue.transport, tmp_path / "youtube.json", look=Browser())
    return Api(library, LocalMusic(tmp_path / "f.db"), catalogue, account, Lyrics(), music_dir=tmp_path / "Music")


def test_only_listed_calls_are_possible(api):
    for name in ("__init__", "library", "_folders", "nonsense"):
        with pytest.raises(ApiError, match="Unknown"):
            api.call(name, [])


def test_wrong_arguments_are_an_error_not_a_crash(api):
    with pytest.raises(ApiError):
        api.call("album", [])


def test_catalogue_problems_arrive_as_readable_messages(api):
    def down(*_):
        raise CatalogueError("Can't reach YouTube Music")
    api.catalogue._call = down
    with pytest.raises(ApiError, match="Can't reach YouTube Music"):
        api.call("artist", ["UCnew"])


def test_another_listener_gets_pages_of_their_own(api):
    asked = api.catalogue.transport.calls
    api.call("home", [])
    api.call("home", [])
    assert len(asked) == 1, "a page is remembered for a while"
    api.catalogue.transport.visitor = "somebody"
    api.on_account = lambda: api.call("home", [])
    api.account.use_browser()
    assert len(asked) == 2 and api.catalogue.transport.visitor is None


def test_own_and_public_playlists_open_the_same_way(api):
    track = api.call("album", ["MPREb_K8qWMWVqXGi"])["tracks"][0]
    mine = api.call("createPlaylist", ["Mine", [track]])
    assert api.call("playlist", [mine["id"]])["tracks"][0]["title"] == track["title"]
    assert api.call("playlist", ["PLx"])["title"].startswith("Daft punk")


def test_a_deleted_playlist_says_so(api):
    with pytest.raises(ApiError, match="no longer"):
        api.call("playlist", ["mine:gone"])


def test_all_tracks_of_something_can_be_fetched_at_once(api):
    assert len(api.call("tracksOf", [{"type": "album", "id": "MPREb_K8qWMWVqXGi"}])) == 6
    assert api.call("tracksOf", [{"type": "playlist", "id": "PLx"}])
    assert api.call("tracksOf", [{"type": "liked", "id": "liked"}]) == []
    assert api.call("tracksOf", [{"type": "artist", "id": "UCRr1xG_2WIDs18a6cIiCxeA"}])
    assert api.call("tracksOf", [{"type": "radio", "id": "4D7u5KF7SP8"}])


def test_lyrics_are_looked_up_once(api):
    track = {"id": "a", "title": "T", "artists": []}
    assert api.call("lyrics", [track])["plain"] == "la"
    assert api.call("lyrics", [track])["plain"] == "la"
    assert api.lyrics_finder.calls == ["a"]


def test_lyrics_that_are_early_or_late_stay_corrected(api):
    track = {"id": "a", "title": "T", "artists": []}
    api.call("lyrics", [track])
    api.call("shiftLyrics", ["a", 1.5])
    assert api.call("lyrics", [track]) == {"synced": [], "plain": "la", "instrumental": False, "source": "LRCLIB", "shift": 1.5}
    api.call("shiftLyrics", ["a", 0])
    assert "shift" not in api.call("lyrics", [track])
    api.call("shiftLyrics", ["nobody asked for these", 1])  # there is nothing to correct


def test_lyrics_kept_by_an_older_version_are_looked_up_again_once(api):
    old = {"synced": [{"t": 1.0, "text": "la"}], "plain": "la", "instrumental": False, "shift": 1.5}
    api.library.keep_lyrics("x", old)
    finder = api.lyrics_finder
    better = {"synced": [{"t": 1.0, "text": "la", "words": [[1.0, "la"]]}], "plain": "la", "instrumental": False, "source": "LRCLIB"}

    def out_of_reach(*_, **__):
        raise OSError("no network")
    finder.find = out_of_reach
    assert api.call("lyrics", [{"id": "x"}]) == old, "better than nothing"
    finder.find = lambda *_, **__: better
    assert api.call("lyrics", [{"id": "x"}]) == {**better, "shift": 1.5}
    finder.find = out_of_reach
    assert api.call("lyrics", [{"id": "x"}]) == {**better, "shift": 1.5}


def test_words_in_a_music_file_are_read_again_when_they_change(api, tmp_path):
    folder = tmp_path / "Music"
    folder.mkdir()
    shutil.copy(FIXTURES / "beep.flac", folder / "Beep.flac")
    api.local.scan([folder])
    [song] = api.local.tracks()
    calls = api.lyrics_finder.calls
    assert api.call("lyrics", [song])["plain"] == "la"
    (folder / "Beep.lrc").write_text("mine", encoding="utf-8")
    assert api.call("lyrics", [song])["plain"] == "mine"
    api.call("shiftLyrics", [song["id"], 2])
    before = len(calls)
    assert api.call("lyrics", [song])["shift"] == 2
    assert len(calls) == before, "nothing changed"
    (folder / "Beep.lrc").write_text("mine, corrected", encoding="utf-8")
    found = api.call("lyrics", [song])
    assert (found["plain"], found["shift"]) == ("mine, corrected", 2)


def test_words_that_were_taken_out_of_a_file_are_gone(api, tmp_path):
    folder = tmp_path / "Music"
    folder.mkdir()
    shutil.copy(FIXTURES / "beep.flac", folder / "Beep.flac")
    (folder / "Beep.lrc").write_text("mine", encoding="utf-8")
    api.local.scan([folder])
    [song] = api.local.tracks()
    api.call("lyrics", [song])
    api.call("shiftLyrics", [song["id"], 2])
    (folder / "Beep.lrc").unlink()
    api.lyrics_finder.find = lambda *_, **__: None
    assert api.call("lyrics", [song]) is None


def test_other_lyrics_can_be_chosen_and_stay(api):
    track, finder = {"id": "a", "title": "T", "artists": []}, api.lyrics_finder
    api.call("lyrics", [track])
    api.call("shiftLyrics", ["a", 2])
    finder.search = lambda text: [{"id": 7, "title": text}]
    assert api.call("searchLyrics", ["other words"]) == [{"id": 7, "title": "other words"}]
    finder.get = lambda number: {"synced": [], "plain": f"number {number}", "instrumental": False, "source": "LRCLIB"}
    chosen = api.call("chooseLyrics", [track, 7])
    assert (chosen["plain"], chosen["chosen"], "shift" in chosen) == ("number 7", True, False), "the timing was for the others"
    assert api.call("lyrics", [track]) == chosen
    again = api.call("chooseLyrics", [track, None])
    assert (again["plain"], "chosen" in again) == ("la", False)
    assert api.call("lyrics", [track]) == again


def test_what_was_chosen_stays_when_the_lyrics_cannot_be_reached(api):
    track, finder = {"id": "a", "title": "T", "artists": []}, api.lyrics_finder
    finder.get = lambda number: {"synced": [], "plain": "mine", "instrumental": False, "source": "LRCLIB"}
    api.call("chooseLyrics", [track, 7])

    def out_of_reach(*_, **__):
        raise OSError("no network")
    finder.find = finder.get = finder.search = out_of_reach
    for wrong in (("chooseLyrics", [track, None]), ("chooseLyrics", [track, 8]), ("searchLyrics", ["x"])):
        with pytest.raises(ApiError, match="Can't reach"):
            api.call(*wrong)
    assert api.call("lyrics", [track])["plain"] == "mine"
    finder.get = lambda number: None
    with pytest.raises(ApiError, match="no longer there"):
        api.call("chooseLyrics", [track, 8])


def test_lyrics_in_latin_letters(api):
    pytest.importorskip("icu")
    assert api.call("latin", [["사랑", "la la"]]) == ["sarang", None]


def test_lyrics_from_a_file_of_ones_own(api, tmp_path):
    (tmp_path / "words.lrc").write_text("[00:01.00]Mine", encoding="utf-8")
    (tmp_path / "empty.lrc").write_text("", encoding="utf-8")
    api.lyrics_from_file("a", tmp_path / "words.lrc")
    kept = api.call("lyrics", [{"id": "a"}])
    assert (kept["synced"], kept["source"], kept["chosen"]) == ([{"t": 1.0, "text": "Mine"}], "file", True)
    for wrong, why in (("empty.lrc", "no lyrics"), ("missing.lrc", "can't be read: No such file")):
        with pytest.raises(ApiError, match=why):
            api.lyrics_from_file("a", tmp_path / wrong)
    assert api.call("lyrics", [{"id": "a"}]) == kept


def test_startup_brings_everything_the_first_screen_needs(api):
    start = api.call("startup", [])
    assert set(start) >= {"settings", "liked", "playlists", "saved", "session", "version"}


def test_the_moods_of_the_start_page_are_there_right_away_the_next_time(api, dictionary):
    assert api.call("startup", [])["moods"] == []
    moods = api.call("home", [])["moods"]
    api.call("home", [None, moods[0]["params"]])
    assert api.call("startup", [])["moods"] == moods != []
    dictionary("de", {})
    assert api.call("startup", [])["moods"] == [], "their names are in another language"


def test_it_is_light_until_someone_wants_it_dark(api):
    assert api.call("startup", [])["settings"]["theme"] == "light"
    api.call("setSetting", ["theme", "dark"])
    assert api.call("startup", [])["settings"]["theme"] == "dark"


def test_settings_are_checked(api):
    api.call("setSetting", ["autoplay", False])
    assert api.call("startup", [])["settings"]["autoplay"] is False
    with pytest.raises(ApiError):
        api.call("setSetting", ["unknown", 1])
    with pytest.raises(ApiError):
        api.call("setSetting", ["autoplay", "yes please"])
    api.call("setSetting", ["accent", "sky"])
    with pytest.raises(ApiError):
        api.call("setSetting", ["accent", "beige"])


def test_pins_are_the_names_of_things(api):
    assert api.settings()["pins"] == []
    api.call("setSetting", ["pins", ["mine:1", "MPREb_2"]])
    assert api.settings()["pins"] == ["mine:1", "MPREb_2"]
    for wrong in ("mine:1", [1], [None]):
        with pytest.raises(ApiError):
            api.call("setSetting", ["pins", wrong])
    api.library.put("setting.pins", [{"id": "from another version"}])
    assert api.settings()["pins"] == []


def test_the_order_of_lists_is_remembered(api):
    assert (api.settings()["sorts"], api.settings()["libraryOrder"]) == ({}, "changed")
    api.call("setSetting", ["sorts", {"liked": "-plays", "mine:1": "title"}])
    api.call("setSetting", ["libraryOrder", "title"])
    assert (api.settings()["sorts"], api.settings()["libraryOrder"]) == ({"liked": "-plays", "mine:1": "title"}, "title")
    for key, wrong in (("sorts", ["liked"]), ("sorts", {"liked": 1}), ("sorts", None), ("libraryOrder", "size")):
        with pytest.raises(ApiError):
            api.call("setSetting", [key, wrong])


def test_how_often_songs_were_played(api):
    for name in "abb":
        api.call("recordPlay", [{"type": "track", "id": name, "title": name, "artists": []}])
    assert api.call("playCounts", []) == {"a": 1, "b": 2}


def test_changing_region_asks_the_catalogue_again(api):
    class Transport:
        region = "US"
        visitor = "x"
    api.catalogue._call = Transport()
    api.call("setSetting", ["region", "GB"])
    assert api.catalogue.transport.region == "GB"
    api.call("setSetting", ["region", ""])
    assert api.catalogue.transport.region == ""
    for wrong in ("England", "gb", "ZZ"):
        with pytest.raises(ApiError):
            api.call("setSetting", ["region", wrong])
    assert api.catalogue.transport.visitor is None


def test_the_music_folder_is_used_until_folders_are_chosen(api, tmp_path):
    assert api.call("folders", []) == [str(tmp_path / "Music")]
    api.set_folders([str(tmp_path / "A")])
    assert api.call("folders", []) == [str(tmp_path / "A")]


def test_personal_shelves_come_from_listening(api):
    assert api.call("forYou", []) == {"recent": [], "songs": [], "artists": [], "rotation": [], "unfinished": []}
    track = {"type": "track", "id": "a", "title": "T", "artists": [{"name": "N", "id": "UC1"}]}
    api.call("recordPlay", [track, {"type": "album", "id": "MPREb_1", "title": "A"}])
    you = api.call("forYou", [])
    assert you["recent"][0]["id"] == "MPREb_1"
    assert you["songs"][0]["id"] == "a"
    assert you["artists"][0]["name"] == "N"


def shows(api, transport, *episodes, page=None):
    """The podcast "Night Talk" has these episodes."""
    api.catalogue = Catalogue(transport([(lambda *_: True, page or (lambda: podcast_page(*episodes)))]))


def test_podcasts(api, transport):
    shows(api, transport, episode("new", "Owls"), episode("old", "Bats"), page=lambda body, token: more_episodes(episode("older", "Foxes")) if token else podcast_page(episode("new", "Owls"), token="b"))
    show = api.call("podcast", ["MPSPPLnight"])
    assert (show["title"], show["episodes"][0]["id"], show["next"]) == ("Night Talk", "new", "b")
    more = api.call("podcastMore", ["b", {"name": "Night Talk", "id": "MPSPPLnight"}])
    assert more["episodes"][0]["artists"] == [{"name": "Night Talk", "id": "MPSPPLnight"}]


def test_the_front_page_of_podcasts(api, transport):
    shows(api, transport, page=lambda: sections(Popular_shows=[show_card()]))
    assert api.call("podcasts", [])["sections"][0]["items"][0]["title"] == "Night Talk"


def test_playing_somebody_without_songs(api, transport):
    listed = [episode("new", "Owls"), episode("old", "Bats")]
    shows(api, transport, page=lambda body, _token: podcast_page(*listed) if body["browseId"] == "MPSPPLnight" else artist_page(Latest_episodes=listed, Podcasts=[show_card()]))
    assert [t["id"] for t in api.call("tracksOf", [{"type": "artist", "id": "UCann"}])] == ["new"], "the episode to go on with"
    shows(api, transport, page=lambda: artist_page(Videos=[row("a", "One", kind="OMV"), row("b", "Two", kind="OMV")]))
    assert [t["id"] for t in api.call("tracksOf", [{"type": "artist", "id": "UCben"}])] == ["a", "b"]


def test_how_far_you_got_in_an_episode(api, transport):
    shows(api, transport, episode("ep3", "Three", "1d ago"), episode("ep2", "Two", "2d ago"), episode("ep1", "One", "3d ago"))
    three, two, one = api.call("podcast", ["MPSPPLnight"])["episodes"]
    show = {"type": "podcast", "id": "MPSPPLnight"}
    assert [e["id"] for e in api.call("tracksOf", [show])] == ["ep3"], "the first one in the list"
    api.call("reached", [three, 3600, 3600, True])
    assert [e["id"] for e in api.call("tracksOf", [show])] == ["ep2"], "the first one that wasn't heard"
    api.call("reached", [one, 60, 3600, False])
    assert [e["id"] for e in api.call("tracksOf", [show])] == ["ep1"], "the one that was stopped in the middle"
    assert api.call("startup", [])["episodes"] == {"ep3": [3600, 3600, True], "ep1": [60, 3600, False]}
    assert [(e["id"], e["position"]) for e in api.call("forYou", [])["unfinished"]] == [("ep1", 60)]
    api.call("recordPlay", [one])
    assert api.call("forYou", [])["songs"] == [], "podcasts have a shelf of their own"
    assert [e["id"] for e in api.call("unfinished", [])] == ["ep1"]
    assert [e["id"] for e in api.call("episodesAfter", [one])] == ["ep2"], "the third was heard already"
    assert api.queue("reached", []) == "library"
    for heard in (one, two):
        api.call("reached", [heard, 3600, 3600, True])
    assert [e["id"] for e in api.call("tracksOf", [show])] == ["ep3"], "from the start once all were heard"


def test_new_episodes_of_what_you_follow(api, transport):
    shows(api, transport, episode("ep2", "Two", "1d ago"), episode("ep1", "One", "2d ago"))
    assert api.call("newEpisodes", []) == []
    api.call("save", [{"type": "podcast", "id": "MPSPPLnight", "title": "Night Talk"}, True])
    assert [e["id"] for e in api.call("newEpisodes", [])] == ["ep2", "ep1"]
    api.call("reached", [api.call("newEpisodes", [])[0], 60, 3600, False])
    assert [e["id"] for e in api.call("newEpisodes", [])] == ["ep1"], "you know the other one"


def test_most_played_over_a_period_and_ever(api):
    api.call("recordPlay", [{"type": "track", "id": "a", "title": "T", "artists": [{"name": "N", "id": "UC1"}], "duration": 100}])
    for days in ([], [None], [28]):
        found = api.call("listening", days)
        assert (found["plays"], found["seconds"], found["songs"][0]["count"]) == (1, 100, 1)


def test_most_played_in_a_year(api):
    api.call("recordPlay", [{"type": "track", "id": "a", "title": "T", "artists": [{"name": "N", "id": "UC1"}], "duration": 100}])
    year = time.localtime().tm_year
    assert [api.call("listening", [None, y])["plays"] for y in (year, year - 1)] == [1, 0]


def test_the_genres_of_what_was_played(api):
    for name, times in (("Daft Punk", 3), ("Nina Simone", 1)):
        for _ in range(times):
            api.call("recordPlay", [{"type": "track", "id": name, "title": "T", "artists": [{"name": name, "id": f"UC{name}"}], "duration": 100}])
    known = {"Daft Punk": {"house": 5, "disco": 5}, "Nina Simone": {"jazz": 7}}
    api.genres = Genres(api.library, ask=lambda _method, _address, params: (200, {"artists": [
        {"name": name, "score": 100, "tags": [{"name": tag, "count": n} for tag, n in tags.items()]}
        for name, tags in known.items() if name in params["query"]]}))
    assert api.call("genres", [28]) == [{"name": "disco", "share": 0.375}, {"name": "house", "share": 0.375}, {"name": "jazz", "share": 0.25}]
    assert api.call("genres", [None, 1999]) == []


def test_genres_are_looked_up_by_the_english_names(api):
    asked = []
    api.catalogue.known_abroad = lambda artists, songs: [{**artist, "title": f"{artist['title']} {len(songs)}"} for artist in artists]
    api.genres.of = lambda artists: asked.append([(artist["title"], artist["count"]) for artist in artists]) or []
    api.call("recordPlay", [{"type": "track", "id": "a", "title": "A", "artists": [{"name": "Ann", "id": "UCann"}]}])
    api.call("genres", [28])
    assert asked == [[("Ann 1", 1)]]


def test_the_name_by_which_others_know_a_song(api):
    api.catalogue.known_as = lambda track: [{**track, "artists": [{"name": "Oasis", "id": "UC1"}]}, track]
    assert api.call("knownAs", [{"type": "track", "id": "a", "title": "A", "artists": [{"name": "オアシス", "id": "UC1"}]}])["artists"] == [{"name": "Oasis", "id": "UC1"}]


def test_nobody_is_asked_for_genres_against_your_will(api, web):
    api.call("recordPlay", [{"type": "track", "id": "a", "title": "T", "artists": [{"name": "Daft Punk", "id": "UC1"}], "duration": 100}])
    api.genres = Genres(api.library, ask=web)
    api.call("setSetting", ["genres", False])
    assert api.call("genres", [28]) == [] and web.asked == []


def test_the_faces_of_artists_are_asked_for_once(api):
    song = {"type": "track", "id": "a", "title": "A", "artists": [{"name": "Daft Punk", "id": "UCdaft"}], "album": None,
            "thumb": "https://pictures.example/song.jpg", "duration": 100}
    api.call("recordPlay", [song, None])
    [artist] = api.call("listening", [None])["artists"]
    assert artist["thumb"] == song["thumb"] and artist["face"] is False, "the cover of a song until the face is known"

    ask = api.catalogue.artist

    def out_of_reach(_artist_id):
        raise CatalogueError("Can't reach YouTube Music")
    api.catalogue.artist = out_of_reach
    assert api.call("face", ["UCdaft"]) is None
    api.catalogue.artist = ask
    face = api.call("face", ["UCdaft"])
    assert face == api.call("artist", ["UCdaft"])["thumb"]
    api.catalogue.artist = out_of_reach
    assert api.call("face", ["UCdaft"]) == face, "it was kept"
    [artist] = api.call("listening", [None])["artists"]
    assert artist["thumb"] == face and artist["face"] is True


def test_the_faces_of_followed_artists_are_known(api):
    api.catalogue.artist = None
    api.call("save", [{"type": "artist", "id": "UCnina", "title": "Nina Simone", "thumb": "https://pictures.example/nina.jpg"}, True])
    assert api.call("face", ["UCnina"]) == "https://pictures.example/nina.jpg"


def test_pasted_links_are_recognised(api):
    assert api.call("link", ["https://music.youtube.com/browse/MPREb_1"]) == {"type": "album", "id": "MPREb_1"}


def test_scanning_reads_the_chosen_folders(api, tmp_path):
    folder = tmp_path / "A"
    folder.mkdir()
    (folder / "01 Beep.flac").write_bytes((FIXTURES / "beep.flac").read_bytes())
    api.set_folders([str(folder)])
    assert api.call("scan", [])["count"] == 1
    assert len(api.call("localTracks", [])) == 1


def test_the_library_follows_what_is_changed_in_the_files(api, tmp_path):
    """Liked songs, playlists and the history have what was known about them when they were put in."""
    folder = tmp_path / "A"
    folder.mkdir()
    shutil.copy(FIXTURES / "beep.flac", folder / "Beep.flac")
    api.set_folders([str(folder)])
    api.call("scan", [])
    [song] = api.call("localTracks", [])
    other = {"type": "track", "id": "song0000001", "title": "Elsewhere", "artists": [], "kind": "song"}
    for one in (song, other):
        api.call("like", [one, True])
    file = FLAC(folder / "Beep.flac")
    file.update(title="Better title", artist="Somebody")
    file.save()
    api.call("scan", [])
    assert [(one["title"], [by["name"] for by in one["artists"]]) for one in reversed(api.call("liked", []))] == [("Better title", ["Somebody"]), ("Elsewhere", [])]
    (folder / "Beep.flac").unlink()
    api.call("scan", [])
    assert "Better title" in [one["title"] for one in api.call("liked", [])], "it may come back"


def test_scanning_reports_how_far_it_is(api, tmp_path, monkeypatch):
    monkeypatch.setattr("musify.local.TELLS_EVERY", 0)
    folder = tmp_path / "A"
    folder.mkdir()
    for n in range(3):
        (folder / f"{n}.flac").write_bytes((FIXTURES / "beep.flac").read_bytes())
    api.set_folders([str(folder)])
    seen = []
    api.on_scan_progress = lambda songs, new: seen.append((songs, new))
    api.call("scan", [])
    api.call("scan", [])
    assert seen == [(3, 3), (3, 0)]


class Far:
    """What is on other computers, as in shares.py. `wrong` has what can't be opened."""

    def __init__(self, folder):
        self.folder, self.wrong, self.connected = folder, {}, []

    def connect(self, paths):
        self.connected.append(paths)
        return self.wrong

    def line_to(self, path):
        return self.folder if path.startswith(self.folder) else None

    def name_of(self, path):
        return f"{pathlib.Path(path).name} on nas" if self.line_to(path) else path

    def silent(self, _path):
        return ShareError("“nas” doesn't answer")

    @staticmethod
    def wait_for(_path, work):
        return work()


def test_folders_on_other_computers_are_opened_before_the_scan(api, tmp_path):
    here, there = tmp_path / "A", tmp_path / "nas" / "Rock"
    for folder in (here, there):
        folder.mkdir(parents=True)
        shutil.copy(FIXTURES / "beep.flac", folder)
    api.set_folders([str(here), str(there), str(tmp_path / "Gone")])
    far = api.local.shares = Far(str(tmp_path / "nas"))
    assert api.call("scan", []) == {"count": 2, "read": 2, "missing": [str(tmp_path / "Gone")], "away": []}
    assert far.connected == [[str(here), str(there), str(tmp_path / "Gone")]]

    far.wrong = {str(tmp_path / "nas"): ShareError("“nas” wants a password", locked=True)}
    there.rename(tmp_path / "elsewhere")
    away = [{"folder": str(there), "name": "Rock on nas", "text": "“nas” wants a password", "locked": True}]
    assert api.call("scan", []) == {"count": 2, "read": 0, "missing": [str(tmp_path / "Gone")], "away": away}
    assert api.away == away and api.call("startup", [])["away"] == away
    far.wrong = {}
    assert api.call("scan", [])["away"] == [{**away[0], "text": "This folder is no longer there", "locked": False}]

    def lost(_path, _work):
        raise problem
    far.wait_for = lost
    for problem, text in ((TimeoutError(errno.ETIMEDOUT, "“nas” is off"), "“nas” is off"), (OSError(errno.EIO, "Input/output error"), "“nas” doesn't answer")):
        assert [each["text"] for each in api.call("scan", [])["away"]] == [text]


def test_which_songs_are_on_the_same_computer(api, tmp_path):
    for name in ("A", "nas/Rock", "nas/Jazz"):
        (tmp_path / name).mkdir(parents=True)
        shutil.copy(FIXTURES / "beep.flac", tmp_path / name)
    api.set_folders([str(tmp_path)])
    api.call("scan", [])
    api.local.shares = Far(str(tmp_path / "nas"))
    ids = {pathlib.Path(api.local.path(track["id"])).parent.name: track["id"] for track in api.call("localTracks", [])}
    others = [ids["A"], ids["Jazz"], "local:gone", "online"]
    assert api.call("onSameComputer", [ids["Rock"], others]) == [ids["Jazz"]]
    assert api.call("onSameComputer", [ids["A"], others]) == [], "each file of this computer has troubles of its own"
    assert api.call("onSameComputer", ["local:gone", others]) == []


def test_what_is_wrong_with_a_file(api):
    def broken(_track_id):
        raise OSError(errno.ETIMEDOUT, "“nas” doesn't answer")
    api.local.details = broken
    with pytest.raises(ApiError, match="^“nas” doesn't answer$"):
        api.call("song", ["local:1"])


def test_the_position_is_saved_without_the_whole_queue(api):
    api.call("savePosition", [5])
    assert api.call("startup", [])["session"] is None, "there is no song to be at"
    api.call("saveSession", [{"queue": {"entries": ["a", "b"]}, "position": 3, "context": None}])
    api.call("savePosition", [42])
    assert api.call("startup", [])["session"] == {"queue": {"entries": ["a", "b"]}, "position": 42, "context": None}
    api.call("saveSession", [{"queue": {"entries": ["c"]}, "position": 0, "context": None}])
    assert api.call("startup", [])["session"]["position"] == 0


def test_what_changes_the_library_is_done_in_order(api):
    """Two quick presses of a heart must not be saved the wrong way round. What goes online must not hold them up."""
    for name in ("like", "save", "setSetting", "saveSession", "savePosition", "moveInPlaylist", "shiftLyrics", "recordPlay"):
        assert api.queue(name, ["mine:1"]) == "library"
    for name in ("search", "home", "album", "playlist", "radio", "lyrics", "copyPlaylist", "song", "nonsense"):
        assert api.queue(name, []) is None


def test_what_has_to_do_with_files_waits_in_another_line(api):
    """They may be on a slow disk, or on another computer. That must not hold up a search, for example."""
    assert api.queue("scan", []) == api.queue("song", ["local:1"]) == api.queue("lyrics", [{"id": "local:1"}]) == "files"
    assert api.queue("song", ["abc"]) is api.queue("lyrics", [{"id": "abc"}]) is api.queue("lyrics", [["odd"]]) is None
    assert api.queue("like", [[{"id": "local:1"}], True]) == "library"


# ---- with an account at YouTube Music


@pytest.fixture
def ann(api):
    """An account with a playlist, connected, and what is in it."""
    ann = api.catalogue.transport.music.ann
    ann.playlists = [{"id": "PLtrip", "title": "Road trip", "own": True, "songs": [{"id": name, "title": f"Song {name}", "entry": f"SET{name}"} for name in "abc"]}]
    api.account.use_browser()
    api.sync.round()
    return ann


def test_who_it_is_is_known_from_the_start(api, ann):
    account = api.call("startup", [])["account"]
    assert (account["name"], account["out"]) == ("Ann Example", None)
    api.account.leave()
    assert api.call("startup", [])["account"] is None


def test_what_is_liked_and_saved_goes_to_the_account(api, ann):
    told = []
    api.sync.on_wish = lambda: told.append(True)
    api.call("like", [song("x"), True])
    api.call("save", [{"type": "artist", "id": "UCnew", "title": "New"}, True])
    assert len(told) == 2
    api.sync.round()
    assert [one["id"] for one in ann.liked] == ["x"] and [one["id"] for one in ann.artists] == ["UCnew"]
    api.call("like", [song("x"), False])
    api.sync.round()
    assert ann.liked == []


def test_playlists_of_both_kinds_stand_next_to_each_other(api, ann):
    here = api.call("createPlaylist", ["Mine", [song("x")]])["id"]
    for playlists in (api.call("playlists", []), api.call("startup", [])["playlists"]):
        assert [one["title"] for one in playlists] == ["Mine", "Road trip"], "the last changed first"
    api.call("addToPlaylist", ["PLtrip", [song("y")]])
    assert [one["title"] for one in api.call("playlists", [])] == ["Road trip", "Mine"]
    assert [one["id"] for one in api.call("playlist", ["PLtrip"])["tracks"]] == ["a", "b", "c", "y"]
    assert [one["id"] for one in api.call("tracksOf", [{"type": "playlist", "id": "PLtrip"}])] == ["a", "b", "c", "y"]
    assert [one["id"] for one in api.call("playlist", [here])["tracks"]] == ["x"]


def test_playlists_of_the_account_are_changed_there(api, ann):
    def there():
        return "".join(one["id"] for one in ann.playlists[-1]["songs"])
    assert api.call("addToPlaylist", ["PLtrip", [song("d"), song("a")]]) == {"added": 1, "skipped": 1, "files": 0}
    assert api.call("addToPlaylist", ["PLtrip", [song("a")], True]) == {"added": 1, "skipped": 0, "files": 0}
    removed = api.call("removeFromPlaylist", ["PLtrip", ["SETb"]])
    assert there() == "acda"
    api.call("putBack", ["PLtrip", removed])
    api.call("moveInPlaylist", ["PLtrip", ["SETc"], "SETa"])
    assert there() == "cabda"
    api.call("moveInPlaylist", ["PLtrip", ["SETc"]])
    assert there() == "abdac"
    api.call("editPlaylist", ["PLtrip", "Long trip", "By night"])
    assert (ann.playlists[-1]["title"], ann.playlists[-1]["description"]) == ("Long trip", "By night")
    api.call("deletePlaylist", ["PLtrip"])
    assert ann.playlists == [] and api.call("playlists", []) == []


def test_a_new_playlist_goes_where_it_shall(api, ann):
    made = api.call("createPlaylist", ["Rain", [song("a")], "Grey days", True])
    assert (made["title"], made["id"], [one["id"] for one in made["tracks"]]) == ("Rain", ann.playlists[0]["id"], ["a"])
    here = api.call("createPlaylist", ["Sun", [song("a"), song("b")]])
    assert here["id"].startswith("mine:") and len(ann.playlists) == 2
    copy = api.call("copyPlaylist", [here["id"], None, True])
    assert copy["title"] == "Sun" and [one["id"] for one in ann.playlists[0]["songs"]] == ["a", "b"]
    back = api.call("copyPlaylist", ["PLtrip", "Trip here"])
    assert back["id"].startswith("mine:") and [one["id"] for one in back["tracks"]] == ["a", "b", "c"]


def test_music_files_cannot_be_in_the_account(api, ann):
    file = {**song("local:1"), "source": "local"}
    assert api.call("addToPlaylist", ["PLtrip", [file, song("x")]]) == {"added": 1, "skipped": 0, "files": 1}
    with pytest.raises(ApiError, match="files"):
        api.call("addToPlaylist", ["PLtrip", [file]])
    made = api.call("createPlaylist", ["Both", [file, song("x")], "", True])
    assert [one["id"] for one in made["tracks"]] == ["x"]
    with pytest.raises(ApiError, match="files"):
        api.call("createPlaylist", ["Files", [file], "", True])
    assert [one["title"] for one in ann.playlists] == ["Both", "Road trip"]


def test_what_was_heard_on_all_devices(api, ann):
    ann.history = [("Today", [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]), ("Yesterday", [{"id": "a", "title": "A"}])]
    assert [(track["id"], track["day"]) for track in api.call("historyThere", [])] == [("a", "Today"), ("b", "Today"), ("a", "Yesterday")]
    api.account.leave()
    with pytest.raises(ApiError):
        api.call("historyThere", [])


def test_a_playlist_is_looked_at_again_after_it_was_opened(api, ann, monkeypatch):
    api.call("playlist", ["PLtrip"])
    ann.playlists[0]["songs"].pop()
    now = time.time()
    monkeypatch.setattr(api.lists, "_clock", lambda: now + 60)
    assert api.call("renewPlaylist", ["PLtrip"]) is True
    assert api.call("renewPlaylist", ["PLtrip"]) is False
    assert api.call("renewPlaylist", ["mine:1"]) is api.call("renewPlaylist", ["PLother"]) is False


def test_the_internet_does_not_hold_up_the_library(api, ann):
    """What is changed in the account waits for the change before it there, and nothing else does."""
    for name in ("addToPlaylist", "removeFromPlaylist", "putBack", "moveInPlaylist", "editPlaylist", "deletePlaylist"):
        assert (api.queue(name, ["PLtrip", []]), api.queue(name, ["mine:1", []])) == ("account", "library")
    assert api.queue("createPlaylist", ["Rain", [], "", True]) == "account" and api.queue("createPlaylist", ["Rain", []]) == "library"
    assert api.queue("like", [song("x"), True]) == "library"
    assert api.queue("addToPlaylist", []) == api.queue("addToPlaylist", [["odd"]]) == "library"


def test_problems_with_the_account_are_told_in_words(api, ann):
    api.catalogue.transport.music.down = True
    with pytest.raises(ApiError, match="Can't reach YouTube Music"):
        api.call("addToPlaylist", ["PLtrip", [song("x")]])


class Words:
    """Stands in for the translator."""

    def __init__(self):
        self.asked, self.problem = [], None

    def translate(self, lines, target, fetch=False, progress=None):
        self.asked.append((lines, target, fetch))
        if self.problem:
            raise TranslatorError(self.problem)
        return {"from": "ko", "to": target, "lines": [f"{target} {line}" for line in lines]} if fetch else {"from": "ko", "to": target, "needs": 5}


def test_a_translation_is_kept_with_the_lyrics(api):
    api.translator = Words()
    api.call("lyrics", [{"id": "song0000001"}])
    assert api.call("translation", ["song0000001", ["la"], "en"])["needs"] == 5
    assert api.call("translation", ["song0000001", ["la"], "en", True])["lines"] == ["en la"]
    asked = len(api.translator.asked)
    assert api.call("translation", ["song0000001", ["la"], "en"])["lines"] == ["en la"]
    assert len(api.translator.asked) == asked, "nothing is translated twice"
    api.call("shiftLyrics", ["song0000001", 1.5])
    assert api.call("translation", ["song0000001", ["la"], "en"])["lines"] == ["en la"]
    assert api.call("translation", ["song0000001", ["la", "li"], "en"])["needs"] == 5, "other words need another translation"
    assert api.call("translation", ["song0000001", ["la"], "bn"])["needs"] == 5


def test_a_translation_that_fails_says_why(api):
    api.translator = Words()
    api.translator.problem = "No room"
    with pytest.raises(ApiError, match="No room"):
        api.call("translation", ["song0000001", ["la"], "en"])
    with pytest.raises(ApiError, match="Unknown language"):
        api.call("translation", ["song0000001", ["la"], "../etc"])


def test_the_language_for_translations_is_one_that_exists(api):
    for value in ("bn", "zh_hant", ""):
        api.call("setSetting", ["translation", value])
        assert api.settings()["translation"] == value
    with pytest.raises(ApiError):
        api.call("setSetting", ["translation", "klingon"])


def test_the_sound_settings_are_put_right(api):
    heard = []
    api.on_setting = lambda key, value: heard.append((key, value))
    api.call("setSetting", ["sound", {"preset": "bass", "stereo": 500, "nonsense": 1}])
    assert api.settings()["sound"] == {**NEUTRAL, "preset": "bass", "stereo": 200}
    assert heard == [("sound", api.settings()["sound"])]
    with pytest.raises(ApiError):
        api.call("setSetting", ["sound", "louder"])


@pytest.mark.parametrize("found, meant", [({"preset": "from another version", "voice": 40}, {**NEUTRAL, "voice": 40}), ("what?", NEUTRAL), (None, NEUTRAL)])
def test_sound_settings_of_another_version(api, found, meant):
    api.library.put("setting.sound", found)
    assert api.settings()["sound"] == meant


# ---- links to Spotify

HARDER = {"title": "Harder, Better, Faster, Stronger", "artist": "Daft Punk", "album": "", "duration": 226}


@pytest.fixture
def spotify(api):
    """What Spotify answers, and what it was asked for."""
    class Spotify:
        asked = []
        answer = {"type": "playlist", "title": "Road trip", "by": "Somebody", "cut": True, "songs": [HARDER, {**HARDER, "title": "Unheard of", "artist": "Nobody"}]}

        def __call__(self, link):
            self.asked.append(link)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
    api.look_up = Spotify()
    return api.look_up


def test_a_playlist_on_spotify_is_described_and_then_brought_in(api, spotify):
    assert api.call("spotify", ["playlist/abc"]) == spotify.answer
    steps = []
    api.on_import_progress = lambda done, total: steps.append((done, total))
    made = api.import_link("playlist/abc")
    assert made["playlist"]["title"] == "Road trip" and made["playlist"]["count"] == 1
    assert made["missing"] == ["Nobody – Unheard of"]
    assert steps[-1] == (2, 2)
    assert spotify.asked == ["playlist/abc"], "Spotify is asked once"


def test_a_song_on_spotify_is_found_here(api, spotify):
    spotify.answer = {"type": "track", "title": HARDER["title"], "by": "Daft Punk", "cut": False, "songs": [HARDER]}
    assert api.call("spotify", ["track/abc"])["id"] == "JhulBGMA7G4"


def test_a_song_on_spotify_that_is_not_here(api, spotify):
    spotify.answer = {"type": "track", "title": "Unheard of", "by": "Nobody", "cut": False, "songs": [{**HARDER, "title": "Unheard of"}]}
    with pytest.raises(ApiError, match="“Unheard of” by Nobody wasn't found on YouTube Music"):
        api.call("spotify", ["track/abc"])
    spotify.answer = {"type": "artist", "title": "Nobody at all", "by": "Top tracks", "cut": False, "songs": []}
    with pytest.raises(ApiError, match="“Nobody at all” wasn't found on YouTube Music"):
        api.call("spotify", ["artist/abc"])


def test_what_is_wrong_with_a_link_to_spotify_is_said(api, spotify):
    spotify.answer = SpotifyError("Spotify shows nothing at that link. It may be private, or gone.")
    with pytest.raises(ApiError, match="It may be private"):
        api.call("spotify", ["playlist/abc"])
    with pytest.raises(ApiError, match="It may be private"):
        api.import_link("playlist/abc")
    assert spotify.asked == ["playlist/abc"] * 2, "after a problem it is asked again"


def test_a_playlist_of_which_nothing_is_here(api, spotify):
    spotify.answer = {**spotify.answer, "songs": [{**HARDER, "title": "Unheard of"}]}
    with pytest.raises(ApiError, match="None of its songs were found"):
        api.import_link("playlist/abc")
    assert not api.library.playlists()


def test_others_are_told_what_is_heard(api):
    told = []

    class Others:
        def playing(self, track):
            told.append(("playing", track["id"]))

        def heard(self, track, at):
            told.append(("heard", track["id"], at))
    api.listens = Others()
    song = {"id": "a", "title": "A"}
    api.call("began", [song])
    api.call("heard", [song, 1000.5])
    assert told == [("playing", "a"), ("heard", "a", 1000.5)]
    assert api.queue("began", []) is api.queue("heard", []) is None, "a slow server must not hold up the library"


class TestOneSong:
    @pytest.fixture
    def song(self, api):
        track = {"type": "track", "id": "abc", "title": "Night Drive", "artists": [], "album": None, "thumb": None, "duration": 250, "explicit": False, "kind": "song"}
        api.catalogue.song = lambda video_id: {"track": {**track, "id": video_id}, "related": "MPTRt_1"}
        return track

    def test_with_how_often_it_was_played(self, api, song):
        found = api.call("song", ["abc"])
        assert (found["track"]["id"], found["related"], found["mine"]) == ("abc", "MPTRt_1", {"times": 0, "first": None})
        for at in (1_800_000_000, 1_800_500_000):
            api.library._clock = lambda: at
            api.call("recordPlay", [song])
        assert api.call("song", ["abc"])["mine"] == {"times": 2, "first": 1_800_000_000}

    def test_a_file(self, api, tmp_path):
        shutil.copy(FIXTURES / "beep.flac", tmp_path / "Tune.flac")
        track = api.local.open_files([tmp_path / "Tune.flac"])[0]
        api.call("recordPlay", [track])
        found = api.call("song", [track["id"]])
        assert (found["track"], found["file"]["codec"], found["mine"]["times"]) == (track, "FLAC", 1)
        (tmp_path / "Tune.flac").unlink()
        with pytest.raises(ApiError, match="That file isn't there any more"):
            api.call("song", [track["id"]])

    def test_what_youtube_knows(self, api, song):
        for name in ("about", "related", "comments", "counterpart", "songs"):
            setattr(api.catalogue, name, lambda *asked, name=name: (name, *asked))
        assert api.call("songs", [["abc", "def"]]) == ("songs", ["abc", "def"])
        assert api.call("aboutSong", ["abc"]) == ("about", "abc")
        assert api.call("related", ["MPTRt_1"]) == ("related", "MPTRt_1")
        assert api.call("comments", ["token"]) == ("comments", "token")
        assert api.call("counterpart", [song]) == ("counterpart", song)


class Lounge:
    """YouTube, between the TVs and their remote controls."""
    problem = None

    def link(self, code):
        if self.problem:
            raise TvError(self.problem)
        return {"id": f"screen-{code}", "name": "Living room TV"}

    def ready(self, tvs):
        self.asked = tvs
        return {tv["id"] for tv in tvs}


def test_tvs_are_linked_and_remembered(api):
    api.lounge = Lounge()
    assert api.call("startup", [])["tvs"] == []
    tv = api.call("linkTv", ["1"])
    assert tv == {"id": "screen-1", "name": "Living room TV"}
    api.call("saveTvs", [[{**tv, "devices": []}, {"id": "screen-2", "name": "Kitchen TV", "devices": ["dial:a"], "more": "than needed"}]])
    assert api.call("startup", [])["tvs"] == [{**tv, "devices": []}, {"id": "screen-2", "name": "Kitchen TV", "devices": ["dial:a"]}]
    assert api.call("readyTvs", [[tv]]) == ["screen-1"]
    assert api.lounge.asked == [tv]


class Nearby:
    """The TVs in the home network."""

    def look(self):
        return [{"devices": ["dial:a"], "name": "Attic", "id": None}]

    def open(self, devices):
        if devices != ["dial:a"]:
            raise TvError("Can't find that TV in your network. Is it switched on?")
        return {"id": "screen-3", "name": "Attic"}


def test_tvs_in_the_network(api):
    assert api.nearby._lounge is api.lounge
    api.nearby = Nearby()
    assert api.call("findTvs", []) == [{"devices": ["dial:a"], "name": "Attic", "id": None}]
    assert api.call("wakeTv", [["dial:a"]]) == {"id": "screen-3", "name": "Attic"}
    with pytest.raises(ApiError, match="Can't find that TV"):
        api.call("wakeTv", [["dial:b"]])


def test_a_wrong_code_arrives_as_readable_message(api):
    api.lounge = Lounge()
    api.lounge.problem = "No TV shows this code."
    with pytest.raises(ApiError, match="No TV shows this code"):
        api.call("linkTv", ["2"])


def test_tvs_know_this_musify_again(api, tmp_path):
    """They count everybody who controls them by this name."""
    name = api.library.get("tvRemote")
    assert re.fullmatch(r"[\da-f-]{36}", name)
    again = Api(api.library, api.local, api.catalogue, api.account, None, tmp_path)
    assert again.library.get("tvRemote") == name
    assert "tvRemote" not in str(api.library.export())
