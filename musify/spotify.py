# SPDX-License-Identifier: MIT
"""Links to Spotify: what the page that Spotify makes for other websites tells about them, without an account."""

import json
import re

from requests import RequestException

from .web import Session
from .words import tr

PAGE = "https://open.spotify.com/embed/"
DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL)
MOST = 100  # songs. Of a longer playlist, the page has only the first ones
BETWEEN = ",\u00a0"  # artists. With an ordinary space after it, a comma belongs to a name


class SpotifyError(Exception):
    """With words for the listener."""


def _get(address):
    answer = Session().get(address, timeout=(6, 15), headers={"Accept-Language": "en"})
    if answer.status_code != 404:  # that page tells it too
        answer.raise_for_status()
    answer.encoding = "utf-8"
    return answer.text


def look_up(link, get=_get):
    """What is behind a link such as "playlist/37i9…": {"type", "title", "by", "songs", "cut"}."""
    try:
        text = get(PAGE + link)
    except RequestException as error:
        raise SpotifyError(tr("Can't reach Spotify. Check your internet connection.")) from error
    try:
        about = json.loads(DATA.search(text).group(1))["props"]["pageProps"]
        if about.get("status") == 404:
            raise SpotifyError(tr("Spotify shows nothing at that link. It may be private, or gone."))
        found = about["state"]["data"]["entity"]
        kind, title = found["type"], found["title"]
        by = found["artists"][0]["name"] if kind == "track" else found.get("subtitle") or ""
        songs = [_song(found["title"], by, found)] if kind == "track" else [
            _song(song["title"], song.get("subtitle") or "", song, title if kind == "album" else "")
            for song in found.get("trackList") or () if song.get("entityType") != "episode"]
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as error:
        raise SpotifyError(tr("Spotify's page has changed, and Musify can't read it any more")) from error
    return {"type": kind, "title": title, "by": by.replace(BETWEEN, ", "), "songs": songs, "cut": len(found.get("trackList") or ()) >= MOST}


def _song(title, artists, about, album=""):
    length = about.get("duration")
    return {"title": title, "artist": artists.split(BETWEEN)[0], "album": album, "duration": round(length / 1000) if length else None}
