"""Links to Spotify: what its page for other websites tells, and the same music here."""

import json

import pytest
import requests

from musify.importer import parse_link
from musify.spotify import SpotifyError, look_up

SONG = {"uri": "spotify:track:a", "title": "Get Lucky (feat. Pharrell Williams)", "subtitle": "Daft Punk,\u00a0Pharrell Williams", "duration": 369626, "entityType": "track"}
ID = "37i9dQZF1DXcBWIGoYBM5M"


def page(entity=None, **more):
    about = {"state": {"data": {"entity": entity}}} if entity else {"status": 404, "title": "Page not found"}
    text = json.dumps({"props": {"pageProps": {**about, **more}}})
    return f'<!DOCTYPE html><html><body><div id="__next"></div><script id="__NEXT_DATA__" type="application/json">{text}</script></body></html>'


@pytest.mark.parametrize("text, expected", [
    (f"https://open.spotify.com/playlist/{ID}?si=0123456789abcdef", f"playlist/{ID}"),
    (f"open.spotify.com/album/{ID}", f"album/{ID}"),
    (f"https://open.spotify.com/intl-de/track/{ID}", f"track/{ID}"),
    (f"https://open.spotify.com/embed/artist/{ID}?utm_source=generator", f"artist/{ID}"),
    (f"https://open.spotify.com/user/somebody/playlist/{ID}", f"playlist/{ID}"),
    (f"spotify:playlist:{ID}", f"playlist/{ID}"),
    ("https://open.spotify.com/collection/tracks", None),
    ("https://open.spotify.com/playlist/../../x", None),
])
def test_links(text, expected):
    assert parse_link(text) == {"type": "spotify", "id": expected}


def test_a_playlist():
    asked = []
    found = look_up(f"playlist/{ID}", lambda address: asked.append(address) or page({"type": "playlist", "title": "Road trip", "subtitle": "Somebody", "trackList": [SONG]}))
    assert asked == [f"https://open.spotify.com/embed/playlist/{ID}"]
    assert found == {"type": "playlist", "title": "Road trip", "by": "Somebody", "cut": False,
                     "songs": [{"title": "Get Lucky (feat. Pharrell Williams)", "artist": "Daft Punk", "album": "", "duration": 370}]}


def test_of_a_long_playlist_the_page_has_only_the_beginning():
    found = look_up(f"playlist/{ID}", lambda _: page({"type": "playlist", "title": "Long", "subtitle": "Me", "trackList": [SONG] * 100}))
    assert found["cut"] and len(found["songs"]) == 100


def test_episodes_of_podcasts_are_not_songs():
    found = look_up(f"playlist/{ID}", lambda _: page({"type": "playlist", "title": "Mixed", "subtitle": "Me", "trackList": [{**SONG, "entityType": "episode"}, SONG]}))
    assert len(found["songs"]) == 1


def test_an_artist_with_a_comma_in_the_name():
    found = look_up(f"album/{ID}", lambda _: page({"type": "album", "title": "X", "subtitle": "Tyler, The Creator", "trackList": [{**SONG, "subtitle": "Tyler, The Creator,\u00a0Kali Uchis"}]}))
    assert found["songs"][0]["artist"] == found["by"] == "Tyler, The Creator"


def test_an_album_belongs_to_its_songs():
    found = look_up(f"album/{ID}", lambda _: page({"type": "album", "title": "Random Access Memories", "subtitle": "Daft Punk", "trackList": [SONG]}))
    assert (found["title"], found["by"], found["songs"][0]["album"]) == ("Random Access Memories", "Daft Punk", "Random Access Memories")


def test_a_song():
    entity = {"type": "track", "title": "Get Lucky", "artists": [{"name": "Daft Punk", "uri": "spotify:artist:x"}, {"name": "Pharrell Williams"}], "duration": 369626}
    assert look_up(f"track/{ID}", lambda _: page(entity)) == {
        "type": "track", "title": "Get Lucky", "by": "Daft Punk", "cut": False, "songs": [{"title": "Get Lucky", "artist": "Daft Punk", "album": "", "duration": 370}]}


def test_an_artist():
    found = look_up(f"artist/{ID}", lambda _: page({"type": "artist", "title": "Daft Punk", "subtitle": "Top tracks", "trackList": [SONG]}))
    assert (found["type"], found["title"]) == ("artist", "Daft Punk")


def test_one_that_is_private_or_gone():
    with pytest.raises(SpotifyError, match="private"):
        look_up(f"playlist/{ID}", lambda _: page())


@pytest.mark.parametrize("answer", ["<html>Something new</html>", page().replace("props", "other"), '<script id="__NEXT_DATA__" type="application/json">{broken</script>'])
def test_a_page_that_has_changed(answer):
    with pytest.raises(SpotifyError, match="Spotify's page has changed"):
        look_up(f"playlist/{ID}", lambda _: answer)


def test_without_the_internet():
    def fail(_address):
        raise requests.ConnectionError("no route")
    with pytest.raises(SpotifyError, match="Can't reach Spotify"):
        look_up(f"playlist/{ID}", fail)
