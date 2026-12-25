import pytest

from musify.importer import match_songs, parse_link, read_playlist_file, same_music
from musify.ytmusic import CatalogueError


@pytest.mark.parametrize("text, expected", [
    ("https://music.youtube.com/watch?v=4D7u5KF7SP8&list=RDAMVM4D7u5KF7SP8", {"type": "track", "id": "4D7u5KF7SP8"}),
    ("https://www.youtube.com/watch?v=4D7u5KF7SP8", {"type": "track", "id": "4D7u5KF7SP8"}),
    ("https://youtu.be/4D7u5KF7SP8?si=abc", {"type": "track", "id": "4D7u5KF7SP8"}),
    ("https://music.youtube.com/playlist?list=PLabc_-123", {"type": "playlist", "id": "PLabc_-123"}),
    ("https://www.youtube.com/watch?v=4D7u5KF7SP8&list=PLabc123", {"type": "playlist", "id": "PLabc123"}),
    ("https://music.youtube.com/browse/VLPLabc", {"type": "playlist", "id": "PLabc"}),
    ("https://music.youtube.com/browse/MPREb_K8q", {"type": "album", "id": "MPREb_K8q"}),
    ("https://music.youtube.com/channel/UCRr1xG", {"type": "artist", "id": "UCRr1xG"}),
    ("music.youtube.com/playlist?list=PLabc", {"type": "playlist", "id": "PLabc"}),
    ("https://music.youtube.com/browse/MPSPPLnight", {"type": "podcast", "id": "MPSPPLnight"}),
    ("https://music.youtube.com/podcast/4D7u5KF7SP8", {"type": "track", "id": "4D7u5KF7SP8"}),
    ("https://www.youtube.com/live/4D7u5KF7SP8?feature=share", {"type": "track", "id": "4D7u5KF7SP8"}),
    ("https://music.youtube.com/podcast", None),
    ("https://open.spotify.com/playlist/37i9dQ", {"type": "spotify", "id": None}),
    ("https://example.com/watch?v=4D7u5KF7SP8", None),
    ("daft punk", None),
    ("", None),
])
def test_links(text, expected):
    assert parse_link(text) == expected


def write(tmp_path, name, text, encoding="utf-8"):
    path = tmp_path / name
    path.write_bytes(text.encode(encoding))
    return path


def test_exportify_file(tmp_path):
    path = write(tmp_path, "Road_trip.csv",
                 'Track URI,Track Name,Album Name,Artist Name(s),Duration (ms)\n'
                 'spotify:1,Get Lucky,Random Access Memories,"Daft Punk;Pharrell Williams",369626\n')
    assert read_playlist_file(path) == {
        "title": "Road trip",
        "songs": [{"title": "Get Lucky", "artist": "Daft Punk", "album": "Random Access Memories", "duration": 370}],
    }


def test_other_services_column_names(tmp_path):
    path = write(tmp_path, "mix.csv", "Title;Artist;Album\nCreep;Radiohead;Pablo Honey\n", "utf-8-sig")
    assert read_playlist_file(path)["songs"] == [
        {"title": "Creep", "artist": "Radiohead", "album": "Pablo Honey", "duration": None}]


def test_m3u_file(tmp_path):
    path = write(tmp_path, "mix.m3u8", "#EXTM3U\n#EXTINF:238,Radiohead - Creep\ncreep.mp3\n")
    assert read_playlist_file(path)["songs"] == [
        {"title": "Creep", "artist": "Radiohead", "album": "", "duration": 238}]


def test_a_table_without_song_names_is_refused(tmp_path):
    with pytest.raises(ValueError, match="song titles"):
        read_playlist_file(write(tmp_path, "x.csv", "a,b\n1,2\n"))


def test_an_empty_file_is_refused(tmp_path):
    with pytest.raises(ValueError):
        read_playlist_file(write(tmp_path, "x.csv", ""))


class English:
    """A catalogue whose listener reads the same names as everybody else."""

    @property
    def english(self):
        return self

    def here(self, tracks):
        return tracks


class FakeCatalogue(English):
    def search_kind(self, query, kind):
        if "Creep" not in query:
            return {"items": []}
        return {"items": [
            {"id": "cover", "title": "Creep (Cover)", "artists": [{"name": "Someone"}], "duration": 238},
            {"id": "real", "title": "Creep", "artists": [{"name": "Radiohead"}], "duration": 239},
        ]}


def test_matching_prefers_the_right_artist_and_keeps_order():
    steps = []
    songs = [{"title": "Nope", "artist": "N", "album": "", "duration": None},
             {"title": "Creep", "artist": "Radiohead", "album": "", "duration": 238}]
    result = match_songs(songs, FakeCatalogue(), lambda done, total: steps.append((done, total)))
    assert [t["id"] for t in result["tracks"]] == ["real"]
    assert result["missing"] == ["N – Nope"]
    assert steps[-1] == (2, 2)


class Namesakes(English):
    def search_kind(self, query, kind):
        return {"items": [{"id": "x", "title": "Tomorrow", "artists": [{"name": "아이유"}], "duration": 200}]}


@pytest.mark.parametrize("artist, duration, found", [
    ("아이유", 230, ["x"]),   # another version by the same artist is better than none
    ("IU", 202, ["x"]),      # the name written another way, but just as long
    ("Somebody", 251, []),   # only the title is the same
    ("Somebody", None, []),
    ("", None, ["x"]),       # the file doesn't say who
])
def test_somebody_elses_song_with_the_same_title_is_not_taken(artist, duration, found):
    song = {"title": "Tomorrow", "artist": artist, "album": "", "duration": duration}
    assert [track["id"] for track in match_songs([song], Namesakes())["tracks"]] == found


class Offline(English):
    def search_kind(self, query, kind):
        raise CatalogueError("Can't reach YouTube Music")


def test_without_the_internet_nothing_is_called_missing():
    with pytest.raises(CatalogueError, match="Can't reach YouTube Music"):
        match_songs([{"title": "Creep", "artist": "Radiohead", "album": "", "duration": 238}] * 3, Offline())


class Albums(English):
    """Knows an album, and somebody else's with the same name."""

    def search_kind(self, query, kind):
        self.asked = query, kind
        return {"items": [
            {"id": "other", "title": "Discovery", "artists": [{"name": "Electric Light Orchestra"}]},
            {"id": "deluxe", "title": "Discovery (Deluxe Edition)", "artists": [{"name": "Daft Punk"}]},
            {"id": "right", "title": "Discovery", "artists": [{"name": "Daft Punk"}]},
        ] if kind == "albums" else [{"id": "tribute", "title": "Daft Punk Tribute"}, {"id": "them", "title": "Daft Punk"}]}


def test_the_same_album_and_artist():
    catalogue = Albums()
    assert same_music({"type": "album", "title": "Discovery", "by": "Daft Punk", "songs": []}, catalogue)["id"] == "right"
    assert catalogue.asked == ("Discovery Daft Punk", "albums")
    assert same_music({"type": "artist", "title": "Daft Punk", "by": "Top tracks", "songs": []}, catalogue)["id"] == "them"
    assert catalogue.asked == ("Daft Punk", "artists")
    assert same_music({"type": "album", "title": "Homework", "by": "Daft Punk", "songs": []}, catalogue) is None
    assert same_music({"type": "artist", "title": "Moby", "by": "", "songs": []}, catalogue) is None


def test_the_same_song():
    song = {"title": "Creep", "artist": "Radiohead", "album": "", "duration": 238}
    assert same_music({"type": "track", "title": "Creep", "by": "Radiohead", "songs": [song]}, FakeCatalogue())["id"] == "real"
    assert same_music({"type": "track", "title": "Nope", "by": "N", "songs": [{**song, "title": "Nope"}]}, FakeCatalogue()) is None


class Abroad:
    """For a listener who reads the names of artists in other letters. Other services mostly use the English ones."""
    NAMES = {"Oasis": "オアシス", "Kenshi Yonezu": "米津玄師"}

    def __init__(self):
        self.asked, self.english = [], self.Shop(self, lambda name: name)

    class Shop:
        def __init__(self, whole, name):
            self.whole, self.name = whole, name

        def search_kind(self, query, kind):
            self.whole.asked.append((self is self.whole.english, query, kind))
            if kind == "artists":
                return {"items": [{"type": "artist", "id": name, "title": self.name(name)} for name in Abroad.NAMES]}
            if kind == "albums":
                return {"items": [{"type": "album", "id": name, "title": "Best of", "artists": [{"name": self.name(name)}]} for name in Abroad.NAMES]}
            return {"items": [{"id": name, "title": "Wonderwall", "duration": 250, "artists": [{"name": self.name(name)}]} for name in Abroad.NAMES]}

    def search_kind(self, query, kind):
        return self.Shop(self, self.NAMES.get).search_kind(query, kind)

    def here(self, tracks):
        return [{**track, "artists": [{"name": self.NAMES.get(artist["name"], artist["name"])} for artist in track["artists"]]} for track in tracks]


@pytest.mark.parametrize("artist, found", [("Oasis", "オアシス"), ("米津玄師", "米津玄師"), ("Kenshi Yonezu", "米津玄師"), ("Somebody", None)])
def test_songs_are_found_by_either_name_and_shown_by_the_listeners(artist, found):
    catalogue = Abroad()
    tracks = match_songs([{"title": "Wonderwall", "artist": artist, "album": "", "duration": None}], catalogue)["tracks"]
    assert [track["artists"][0]["name"] for track in tracks] == ([found] if found else [])
    assert catalogue.asked == [(True, f"Wonderwall {artist}", "songs")]


@pytest.mark.parametrize("name, theirs", [("Oasis", "Oasis"), ("オアシス", "Oasis"), ("米津玄師", "Kenshi Yonezu"), ("Somebody", None)])
def test_albums_and_artists_are_found_by_either_name(name, theirs):
    album = same_music({"type": "album", "title": "Best of", "by": name, "songs": []}, Abroad())
    artist = same_music({"type": "artist", "title": name, "by": "", "songs": []}, Abroad())
    assert (album and album["id"], artist and artist["id"]) == (theirs, theirs)
