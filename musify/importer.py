# SPDX-License-Identifier: MIT
"""Bringing playlists in: YouTube links, and files exported from other services."""

import csv
import io
import pathlib
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, urlsplit

from .words import tr
from .ytmusic import CatalogueError, clean_title, same_song

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
SPOTIFY_KINDS = {"playlist", "album", "track", "artist"}
COLUMNS = {
    "title": ("track name", "title", "song", "song name", "track title", "name", "track"),
    "artist": ("artist name(s)", "artist name", "artist", "artists", "track artist"),
    "album": ("album name", "album", "album title"),
    "milliseconds": ("duration (ms)", "track duration (ms)", "duration_ms"),
}


def parse_link(text):
    """What a pasted address points to, or None when it isn't one we know."""
    text = (text or "").strip()
    if text.startswith("spotify:"):
        return {"type": "spotify", "id": _on_spotify(text.split(":"))}
    if " " in text or "." not in text:
        return None
    url = urlsplit(text if "://" in text else "https://" + text)
    host, query = (url.hostname or "").lower(), parse_qs(url.query)
    if host == "open.spotify.com":
        return {"type": "spotify", "id": _on_spotify(url.path.split("/"))}
    if host not in YOUTUBE_HOSTS:
        return None
    parts = [p for p in url.path.split("/") if p]
    video = parts[0] if host == "youtu.be" and parts else query.get("v", [None])[0]
    playlist = query.get("list", [None])[0]
    if playlist and not playlist.startswith("RD"):
        return {"type": "playlist", "id": playlist}
    if video:
        return {"type": "track", "id": video}
    if len(parts) == 2 and parts[0] in ("podcast", "live", "shorts"):
        return {"type": "track", "id": parts[1]}
    if len(parts) == 2 and parts[0] in ("browse", "channel"):
        target = parts[1]
        if target.startswith("VL"):
            return {"type": "playlist", "id": target[2:]}
        if target.startswith("MPREb_"):
            return {"type": "album", "id": target}
        if target.startswith("UC"):
            return {"type": "artist", "id": target}
        if target.startswith("MPSP"):
            return {"type": "podcast", "id": target}
    return None


def _on_spotify(parts):
    """What an address there is about, such as "playlist/37i9…", or None."""
    pairs = zip(parts, parts[1:], strict=False)
    return next((f"{kind}/{name}" for kind, name in pairs if kind in SPOTIFY_KINDS and re.fullmatch("[0-9A-Za-z]{22}", name)), None)


def read_playlist_file(path):
    """Song names from a CSV or M3U file: {"title", "songs": [{title, artist, album, duration}]}."""
    path = pathlib.Path(path)
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    if not text.strip():
        raise ValueError(tr("That file is empty"))
    songs = _from_m3u(text) if text.lstrip().startswith("#EXTM3U") else _from_table(text)
    if not songs:
        raise ValueError(tr("No songs were found in that file"))
    return {"title": path.stem.replace("_", " ").strip(), "songs": songs}


def _from_m3u(text):
    songs = []
    for length, name in re.findall(r"^#EXTINF:(-?\d+)[^,]*,(.+)$", text, re.MULTILINE):
        artist, dash, title = name.strip().partition(" - ")
        songs.append({"title": title if dash else name.strip(), "artist": artist if dash else "", "album": "",
                      "duration": int(length) if int(length) > 0 else None})
    return songs


def _from_table(text):
    first_line = text.lstrip().splitlines()[0]
    divider = max(",;\t", key=first_line.count)
    rows = csv.DictReader(io.StringIO(text), delimiter=divider)
    names = {(n or "").strip().casefold(): n for n in rows.fieldnames or []}
    column = {part: next((names[c] for c in choices if c in names), None) for part, choices in COLUMNS.items()}
    if not column["title"]:
        raise ValueError(tr("That file has no column with song titles"))
    songs = []
    for row in rows:
        def cell(part, row=row):
            return (row.get(column[part]) or "").strip() if column[part] else ""
        if not cell("title"):
            continue
        length = cell("milliseconds")
        songs.append({
            "title": cell("title"), "artist": re.split(r"\s*[;,]\s*", cell("artist"))[0], "album": cell("album"),
            "duration": round(int(length) / 1000) if length.isdigit() else None,
        })
    return songs


def _names(item):
    return " ".join(artist["name"] for artist in item.get("artists", ())).casefold()


def match_songs(songs, catalogue, progress=lambda done, total: None):
    """Finds each named song in the catalogue, keeping the order. Their artists may have the names that all the world knows, or those
    that the listener reads."""
    problems = []

    def find(song):
        try:
            offered = catalogue.english.search_kind(f"{clean_title(song['title'])} {song['artist']}".strip(), "songs")["items"][:8]
        except CatalogueError as problem:
            problems.append(problem)
            return None
        return best(song, offered) or best(song, catalogue.here(offered))

    def best(song, offered):
        wanted = {"title": song["title"], "artists": [{"name": song["artist"]}] if song["artist"] else []}

        def rank(track):
            gap = abs(track["duration"] - song["duration"]) if song["duration"] and track.get("duration") else None
            by_them = song["artist"].casefold() in _names(track)
            if not by_them and (gap is None or gap > 3):  # a name may be written another way, but then the length has to fit
                return None
            return (not by_them, (gap or 0) > 5, clean_title(track["title"]) != track["title"])
        ranks = {place: rank(track) for place, track in enumerate(offered) if same_song(wanted, track)}
        first = min((place for place in ranks if ranks[place]), key=ranks.get, default=None)
        return None if first is None else offered[first]

    tracks, missing = [], []
    with ThreadPoolExecutor(5) as pool:
        for done, (song, track) in enumerate(zip(songs, pool.map(find, songs), strict=True), 1):
            if track:
                tracks.append(track)
            else:
                missing.append(f"{song['artist']} – {song['title']}" if song["artist"] else song["title"])
            progress(done, len(songs))
    if problems and not tracks:
        raise problems[0]
    return {"tracks": catalogue.here(tracks), "missing": missing}


def same_music(found, catalogue):
    """The song, album or artist here that another service calls {"type", "title", "by", "songs"}, or None."""
    title, by = found["title"], found["by"]
    if found["type"] == "track":
        return next(iter(match_songs(found["songs"], catalogue)["tracks"]), None)

    def look(catalogue):
        if found["type"] == "artist":
            return next((artist for artist in catalogue.search_kind(title, "artists")["items"] if artist["title"].casefold() == title.casefold()), None)
        albums = [album for album in catalogue.search_kind(f"{title} {by}", "albums")["items"]
                  if same_song({"title": title}, album) and any(artist["name"].casefold() in by.casefold() for artist in album["artists"])]
        return min(albums, key=lambda album: album["title"].casefold() != title.casefold(), default=None)
    return look(catalogue.english) or look(catalogue)  # an artist may have another name there
