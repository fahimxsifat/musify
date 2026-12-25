# SPDX-License-Identifier: MIT
"""Everything the listener owns: likes, playlists, saved pages, history, settings.

It all lives in one SQLite file on this computer. What is played is told to others only if the listener has connected
an account for that (listens.py and discord.py). For the genres in the replay, genres.py asks for the names of artists.
"""

import contextlib
import datetime
import json
import pathlib
import secrets
import sqlite3
import threading
import time

from . import former
from .words import tr

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks   (id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS likes    (track TEXT PRIMARY KEY, added REAL NOT NULL);
CREATE TABLE IF NOT EXISTS playlists(id TEXT PRIMARY KEY, title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                                     created REAL NOT NULL, changed REAL NOT NULL, deleted REAL);
CREATE TABLE IF NOT EXISTS entries  (entry INTEGER PRIMARY KEY AUTOINCREMENT, playlist TEXT NOT NULL,
                                     track TEXT NOT NULL, position REAL NOT NULL, added REAL NOT NULL);
CREATE INDEX IF NOT EXISTS entries_by_playlist ON entries(playlist, position);
CREATE TABLE IF NOT EXISTS saved    (id TEXT PRIMARY KEY, type TEXT NOT NULL, data TEXT NOT NULL, added REAL NOT NULL);
CREATE TABLE IF NOT EXISTS plays    (track TEXT NOT NULL, at REAL NOT NULL, context TEXT, context_id TEXT);
CREATE INDEX IF NOT EXISTS plays_by_time ON plays(at);
CREATE INDEX IF NOT EXISTS plays_by_place ON plays(context_id, at);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS lyrics   (track TEXT PRIMARY KEY, data TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS outbox   (id INTEGER PRIMARY KEY AUTOINCREMENT, service TEXT NOT NULL, listen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS episodes (track TEXT PRIMARY KEY, position REAL NOT NULL, duration REAL NOT NULL, finished INTEGER NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS loudness (track TEXT PRIMARY KEY, lufs REAL NOT NULL, peak REAL NOT NULL, seconds REAL NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS shared   (kind TEXT NOT NULL, id TEXT NOT NULL, came INTEGER NOT NULL, PRIMARY KEY(kind, id));
CREATE TABLE IF NOT EXISTS wishes   (kind TEXT NOT NULL, id TEXT NOT NULL, wanted INTEGER NOT NULL, item TEXT NOT NULL, at REAL NOT NULL, sent REAL, PRIMARY KEY(kind, id));
CREATE TABLE IF NOT EXISTS lists    (id TEXT PRIMARY KEY, head TEXT NOT NULL, tracks TEXT);
"""

# STEPS[0] turns a library of version 1 into version 2, and so on: each step is a few statements.
# SCHEMA above is always the newest form, for new libraries.
STEPS = []

TRACK_FIELDS = ("type", "id", "title", "artists", "album", "thumb", "duration", "explicit", "kind", "source", "published")
MUSIC = "json_extract(data,'$.kind') IS NOT 'episode'"
BACKUP_FORMAT = "musify-library"
MONTH = 30
SETTLING = 600  # seconds in which an account may still show what was before a change


class NewerLibrary(Exception):
    """A newer version of Musify has been here. Its library is left alone, because this one can't read all of it."""


def slim(track):
    """Only the parts of a song worth keeping."""
    return {k: track[k] for k in TRACK_FIELDS if track.get(k) is not None}


def covers_of(tracks):
    """Up to four pictures that stand for a playlist. Each music file has one of its own, but those of an album look the same."""
    found = {}
    for track in tracks:
        if track.get("thumb"):
            album = track.get("source") == "local" and (track.get("album") or {}).get("id")
            found.setdefault(album or track["thumb"], track["thumb"])
        if len(found) == 4:
            break
    return list(found.values())


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class Library:
    def __init__(self, path, clock=time.time):
        self._clock = clock
        self._lock = threading.RLock()
        path = pathlib.Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._prepare(path)
        except Exception:
            self._db.close()
            raise

    def _prepare(self, path):
        newest = 1 + len(STEPS)
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version > newest:
            raise NewerLibrary(tr("Your library was last used by a newer version of Musify. Please install the newest version again. "
                               "Your library is safe: nothing in it was changed."))
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        if self._db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("the library is damaged")
        if 0 < version < newest:
            self._bring_up_to_date(path, version)
        self._db.executescript(SCHEMA)
        self._db.execute(f"PRAGMA user_version={newest}")
        # A deleted playlist can be brought back until the app is next started.
        self._db.execute("DELETE FROM entries WHERE playlist IN (SELECT id FROM playlists WHERE deleted IS NOT NULL)")
        self._db.execute("DELETE FROM playlists WHERE deleted IS NOT NULL")

    def _bring_up_to_date(self, path, version):
        """All of it or nothing, and the library as it was stays next to it."""
        with contextlib.closing(sqlite3.connect(path.with_name(f"{path.name}.version-{version}"))) as copy:
            self._db.backup(copy)
        with self._write():
            for step in STEPS[version - 1:]:
                for statement in step:
                    self._db.execute(statement)
            self._db.execute(f"PRAGMA user_version={1 + len(STEPS)}")

    def close(self):
        with self._lock:
            self._db.close()

    def _rows(self, sql, *args):
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _write(self):
        return _Transaction(self._db, self._lock)

    def _remember(self, track):
        if not (isinstance(track["id"], str) and isinstance(track["title"], str)):
            raise TypeError("a song needs an id and a title")
        self._db.execute("INSERT INTO tracks VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                         (track["id"], dump(slim(track))))

    def follow(self, look):
        """The files of songs may have got other titles. `look(id)` knows the present ones, or None if a song is gone."""
        with self._write():
            for track_id, data in self._rows("SELECT id, data FROM tracks WHERE id LIKE 'local:%'"):
                track = look(track_id)
                if track and dump(slim(track)) != data:
                    self._remember(track)

    # ---- likes

    def like(self, track, liked, added=None):
        """`added` gives a song that was unliked by mistake its old place back."""
        with self._write():
            if liked:
                self._remember(track)
                self._db.execute("INSERT OR IGNORE INTO likes VALUES(?,?)", (track["id"], added or self._clock()))
            else:
                self._db.execute("DELETE FROM likes WHERE track=?", (track["id"],))

    def liked(self):
        rows = self._rows("SELECT data, added FROM likes JOIN tracks ON id=track ORDER BY added DESC")
        return [{**json.loads(data), "added": added} for data, added in rows]

    def liked_ids(self):
        return [row[0] for row in self._rows("SELECT track FROM likes")]

    # ---- playlists

    def create_playlist(self, title="", tracks=(), description=""):
        playlist_id = "mine:" + secrets.token_hex(6)
        with self._write():
            title, now = title.strip() or self.free_title(), self._clock()
            self._db.execute("INSERT INTO playlists VALUES(?,?,?,?,?,NULL)", (playlist_id, title, description, now, now))
            self._append(playlist_id, tracks)
        return playlist_id

    def free_title(self):
        """A name for a playlist that didn't get one."""
        taken = {title for title, in self._rows("SELECT title FROM playlists WHERE deleted IS NULL UNION SELECT json_extract(head,'$.title') FROM lists")}
        number = 1
        while (title := tr("My playlist #{n}", n=number)) in taken:
            number += 1
        return title

    def _append(self, playlist_id, tracks):
        last = self._rows("SELECT COALESCE(MAX(position),0) FROM entries WHERE playlist=?", playlist_id)[0][0]
        for offset, track in enumerate(tracks, 1):
            self._remember(track)
            self._db.execute("INSERT INTO entries(playlist,track,position,added) VALUES(?,?,?,?)",
                             (playlist_id, track["id"], last + offset, self._clock()))

    def _touch(self, playlist_id):
        self._db.execute("UPDATE playlists SET changed=? WHERE id=?", (self._clock(), playlist_id))

    def add_to_playlist(self, playlist_id, tracks, allow_repeats=False):
        with self._write():
            present = {r[0] for r in self._rows("SELECT track FROM entries WHERE playlist=?", playlist_id)}
            new = [t for t in tracks if allow_repeats or t["id"] not in present]
            self._append(playlist_id, new)
            self._touch(playlist_id)
        return {"added": len(new), "skipped": len(tracks) - len(new)}

    def remove_from_playlist(self, playlist_id, entries):
        """Returns what was removed, in the form `put_back` takes."""
        with self._write():
            removed = [list(row) for entry in entries for row in self._rows(
                "SELECT entry, track, position, added FROM entries WHERE playlist=? AND entry=?", playlist_id, entry)]
            self._db.executemany("DELETE FROM entries WHERE entry=?", [(row[0],) for row in removed])
            self._touch(playlist_id)
        return removed

    def put_back(self, playlist_id, removed):
        with self._write():
            self._db.executemany("INSERT OR IGNORE INTO entries(playlist,entry,track,position,added) VALUES(?,?,?,?,?)",
                                 [(playlist_id, *row) for row in removed])
            self._touch(playlist_id)

    def move_in_playlist(self, playlist_id, entries, before):
        """Puts `entries`, in that order, just before the entry `before`, or last when that is None."""
        with self._write():
            order = [r[0] for r in self._rows("SELECT entry FROM entries WHERE playlist=? ORDER BY position", playlist_id)]
            moving = [e for e in entries if e in order]
            after = order[order.index(before):] if before in order else []
            order = [e for e in order if e not in moving]
            place = next((order.index(e) for e in after if e not in moving), len(order))
            order[place:place] = moving
            self._db.executemany("UPDATE entries SET position=? WHERE entry=?", [(n, e) for n, e in enumerate(order, 1)])
            self._touch(playlist_id)

    def edit_playlist(self, playlist_id, title, description):
        with self._write():
            self._db.execute("UPDATE playlists SET title=?, description=? WHERE id=?",
                             (title.strip() or tr("Untitled playlist"), description.strip(), playlist_id))
            self._touch(playlist_id)

    def delete_playlist(self, playlist_id):
        with self._write():
            self._db.execute("UPDATE playlists SET deleted=? WHERE id=?", (self._clock(), playlist_id))

    def restore_playlist(self, playlist_id):
        with self._write():
            self._db.execute("UPDATE playlists SET deleted=NULL WHERE id=?", (playlist_id,))

    def _covers(self, playlist_id):
        return covers_of(json.loads(data) for data, in self._rows("SELECT data FROM entries JOIN tracks ON id=track WHERE playlist=? "
                                                                  "ORDER BY position LIMIT 40", playlist_id))

    def heard_from(self):
        """When music was last played from each album, playlist and so on: {id: {"played": the time}}."""
        return {i: {"played": at} for i, at in self._rows("SELECT context_id, MAX(at) FROM plays WHERE context_id IS NOT NULL GROUP BY context_id")}

    def playlists(self):
        rows = self._rows("SELECT p.id, p.title, p.description, p.created, p.changed, COUNT(e.entry) FROM playlists p "
                          "LEFT JOIN entries e ON e.playlist=p.id WHERE p.deleted IS NULL "
                          "GROUP BY p.id ORDER BY p.changed DESC")
        heard = self.heard_from()
        return [{"type": "playlist", "id": i, "title": t, "description": d, "added": a, "changed": c, "count": n,
                 "mine": True, "covers": self._covers(i), **heard.get(i, {})} for i, t, d, a, c, n in rows]

    def playlist(self, playlist_id):
        head = self._rows("SELECT title, description, changed FROM playlists WHERE id=? AND deleted IS NULL", playlist_id)
        if not head:
            return None
        rows = self._rows("SELECT data, entry, added FROM entries JOIN tracks ON id=track WHERE playlist=? "
                          "ORDER BY position", playlist_id)
        title, description, changed = head[0]
        return {"type": "playlist", "id": playlist_id, "title": title, "description": description, "changed": changed,
                "mine": True, "covers": self._covers(playlist_id), "count": len(rows),
                "tracks": [{**json.loads(d), "entry": e, "added": a} for d, e, a in rows]}

    # ---- saved albums, artists and other people's playlists

    def save(self, item, saved, added=None):
        with self._write():
            if saved:
                kept = {k: v for k, v in item.items() if k not in ("tracks", "sections", "songs", "next", "description")}
                self._db.execute("INSERT OR IGNORE INTO saved VALUES(?,?,?,?)",
                                 (item["id"], item["type"], dump(kept), added or self._clock()))
            else:
                self._db.execute("DELETE FROM saved WHERE id=?", (item["id"],))

    def saved(self, kind=None):
        rows, heard = self._rows("SELECT id, data, added FROM saved WHERE ?1 IS NULL OR type=?1 ORDER BY added DESC", kind), self.heard_from()
        return [{**json.loads(data), "added": added, **heard.get(i, {})} for i, data, added in rows]

    def face(self, artist_id):
        """The picture of an artist who is followed or whose page was looked up before."""
        followed = self._rows("SELECT data FROM saved WHERE id=?", artist_id)
        return (json.loads(followed[0][0]).get("thumb") if followed else None) or self.get(f"face.{artist_id}")

    def keep_face(self, artist_id, picture):
        self.put(f"face.{artist_id}", picture)

    def genres(self, artist, again):
        """What an artist is known for, {} if nobody knows, or None if that was never asked, or longer ago than `again` seconds."""
        kept = self.get(f"genres.{artist}")
        if kept is None or not kept["genres"] and self._clock() - kept["at"] > again:
            return None
        return kept["genres"]

    def keep_genres(self, artist, genres):
        self.put(f"genres.{artist}", {"genres": genres, "at": self._clock()})

    # ---- history

    def record_play(self, track, context):
        with self._write():
            self._remember(track)
            self._db.execute("INSERT INTO plays VALUES(?,?,?,?)",
                             (track["id"], self._clock(), dump(context) if context else None,
                              context["id"] if context else None))

    def play_counts(self):
        return dict(self._rows("SELECT track, COUNT(*) FROM plays GROUP BY track"))

    def played(self, track_id):
        """How often a song was played, and since when."""
        times, first = self._rows("SELECT COUNT(*), MIN(at) FROM plays WHERE track=?", track_id)[0]
        return {"times": times, "first": first}

    def recent_tracks(self, limit=100, only_music=False):
        rows = self._rows("SELECT data, MAX(at) AS last FROM plays JOIN tracks ON id=track "
                          f"WHERE {MUSIC if only_music else 'true'} GROUP BY track ORDER BY last DESC LIMIT ?", limit)
        return [{**json.loads(data), "played": last} for data, last in rows]

    def recent_contexts(self, limit=12):
        rows = self._rows("SELECT context, MAX(at) AS last FROM plays WHERE context_id IS NOT NULL "
                          "GROUP BY context_id ORDER BY last DESC LIMIT ?", limit)
        return [json.loads(context) for context, _ in rows]

    def top_tracks(self, days=MONTH, limit=50):
        rows = self._rows("SELECT data, COUNT(*) AS n, MAX(at) AS last FROM plays JOIN tracks ON id=track "
                          f"WHERE at>? AND {MUSIC} GROUP BY track ORDER BY n DESC, last DESC LIMIT ?",
                          self._clock() - days * 86400, limit)
        return [{**json.loads(data), "count": n} for data, n, _ in rows]

    @staticmethod
    def _artists_of(rows):
        """Tells who made a song. `rows` are all songs, how often they were played and when last. Files only have the names of artists;
        whoever has a page as well is the same one. And YouTube Music writes some names in other letters when Musify gets another
        language; the last one is what the listener reads now."""
        pages, names = {}, {}
        for track, _, _ in sorted(rows, key=lambda row: row[2]):
            for artist in track.get("artists", [])[:1]:
                if artist["id"]:
                    pages[artist["name"].casefold()] = artist["id"]
                    names[artist["id"]] = artist["name"]

        def first(track):
            for artist in track.get("artists", [])[:1]:
                page = artist["id"] or pages.get(artist["name"].casefold())
                return {**artist, "id": page, "name": names.get(page, artist["name"])}
        return first

    def top_artists(self, days=3 * MONTH, limit=12):
        rows = [(json.loads(data), n, last) for data, n, last in self._rows(
            f"SELECT data, COUNT(*), MAX(at) FROM plays JOIN tracks ON id=track WHERE at>? AND {MUSIC} GROUP BY track", self._clock() - days * 86400)]
        tally, artist_of = {}, self._artists_of(rows)
        for track, n, _ in rows:
            if artist := artist_of(track):
                entry = tally.setdefault(artist["id"] or artist["name"], {**artist, "count": 0})
                entry["count"] += n
        return sorted(tally.values(), key=lambda a: -a["count"])[:limit]

    def listening(self, days=None, year=None, songs=100, others=12):
        """The music that was played most in the last so many days, in a year, or ever, and when."""
        since, until = self._clock() - days * 86400 if days else 0, float("inf")
        if year:
            since, until = (datetime.datetime(y, 1, 1).timestamp() for y in (year, year + 1))

        def counted(what, more):
            return self._rows(f"SELECT {what}, COUNT(*) AS n, MAX(at) AS last FROM plays JOIN tracks ON id=track "
                              f"WHERE at>=? AND at<? AND {MUSIC} GROUP BY {more}", since, until)
        rows = [(json.loads(data), n, last) for data, n, last in counted("data", "track ORDER BY n DESC, last DESC")]
        hours = {hour: n for hour, n, _ in counted("CAST(strftime('%H', at, 'unixepoch', 'localtime') AS INTEGER) AS hour", "hour")}
        best = counted("date(at, 'unixepoch', 'localtime') AS day", "day ORDER BY n DESC, last DESC LIMIT 1")
        years = self._rows("SELECT DISTINCT CAST(strftime('%Y', at, 'unixepoch', 'localtime') AS INTEGER) AS year "
                           f"FROM plays JOIN tracks ON id=track WHERE {MUSIC} ORDER BY year DESC")
        artists, albums, artist_of = {}, {}, self._artists_of(rows)
        for track, n, _ in rows:  # most played first, so an artist or album gets the cover of its best known song
            artist, album = artist_of(track), track.get("album")
            if artist:
                entry = artists.setdefault(artist["id"] or artist["name"], {
                    "type": "artist", "id": artist["id"], "title": artist["name"], "thumb": track.get("thumb"), "count": 0})
                entry["count"] += n
            if album and album.get("id"):
                entry = albums.setdefault(album["id"], {
                    "type": "album", "id": album["id"], "title": album["name"], "artists": [artist] if artist else [], "thumb": track.get("thumb"), "count": 0})
                entry["count"] += n

        def most(tally):
            return sorted(tally.values(), key=lambda entry: -entry["count"])[:others]

        def faced(artist):
            face = artist["id"] and self.face(artist["id"])
            return {**artist, "thumb": face or artist["thumb"], "face": bool(face)}
        return {
            "plays": sum(n for _, n, _ in rows), "seconds": sum(n * (track.get("duration") or 0) for track, n, _ in rows),
            "songs": [{**track, "count": n} for track, n, _ in rows[:songs]], "songCount": len(rows),
            "artists": [faced(artist) for artist in most(artists)], "artistCount": len(artists), "albums": most(albums),
            "hours": [hours.get(hour, 0) for hour in range(24)], "best": {"day": best[0][0], "plays": best[0][1]} if best else None,
            "years": [year for year, in years],
        }

    def clear_history(self):
        with self._write():
            self._db.execute("DELETE FROM plays")
            self._db.execute("DELETE FROM episodes")

    # ---- episodes of podcasts: how far the listener got in them

    def reached(self, track, position, duration, finished, at=None):
        """One that is neither begun nor finished is as good as new."""
        with self._write():
            if position or finished:
                self._remember(track)
                self._db.execute("INSERT OR REPLACE INTO episodes VALUES(?,?,?,?,?)", (track["id"], position, duration or 0, bool(finished), at or self._clock()))
            else:
                self._db.execute("DELETE FROM episodes WHERE track=?", (track["id"],))

    def how_far(self):
        """For each episode where it was stopped, how long it is, and whether it was heard to the end."""
        return {track: [position, duration, bool(finished)] for track, position, duration, finished in self._rows("SELECT track, position, duration, finished FROM episodes")}

    def unfinished(self, limit=12):
        rows = self._rows("SELECT data, position, duration FROM episodes JOIN tracks ON id=track WHERE NOT finished ORDER BY at DESC LIMIT ?", limit)
        return [{**json.loads(data), "duration": duration, "position": position} for data, position, duration in rows]

    # ---- settings

    def get(self, key, default=None):
        rows = self._rows("SELECT value FROM settings WHERE key=?", key)
        return json.loads(rows[0][0]) if rows else default

    def put(self, key, value):
        with self._write():
            self._db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             (key, dump(value)))

    # ---- lyrics that were already looked up

    def lyrics(self, track_id):
        rows = self._rows("SELECT data, at FROM lyrics WHERE track=?", track_id)
        if not rows:
            return None
        found = json.loads(rows[0][0])
        if found is None and self._clock() - rows[0][1] > 86400:
            return None  # look again: someone may have added them since
        return {"lyrics": found}

    def keep_lyrics(self, track_id, found):
        with self._write():
            self._db.execute("INSERT OR REPLACE INTO lyrics VALUES(?,?,?)", (track_id, dump(found), self._clock()))

    def shift_lyrics(self, track_id, seconds):
        """Remembers that the lyrics of a song should come so much later, or earlier when it is less than nothing."""
        self.amend_lyrics(track_id, "shift", seconds or None)

    def amend_lyrics(self, track_id, what, value):
        """Keeps something with the lyrics of a song, as long as they are the ones that are kept."""
        with self._write():
            rows = self._rows("SELECT data FROM lyrics WHERE track=?", track_id)
            found = json.loads(rows[0][0]) if rows else None
            if found:
                found = {**{k: v for k, v in found.items() if k != what}, **({} if value is None else {what: value})}
                self._db.execute("UPDATE lyrics SET data=? WHERE track=?", (dump(found), track_id))

    # ---- how loud songs are, once they were measured

    def loudness(self, track_id, since=0):
        """How loud, the loudest moment, and how many seconds were heard for that; None if it isn't known `since` then."""
        rows = self._rows("SELECT lufs, peak, seconds FROM loudness WHERE track=? AND at>=?", track_id, since)
        return rows[0] if rows else None

    def keep_loudness(self, track_id, lufs, peak, seconds):
        with self._write():
            self._db.execute("INSERT OR REPLACE INTO loudness VALUES(?,?,?,?,?)", (track_id, lufs, peak, seconds, self._clock()))

    # ---- songs that Last.fm or ListenBrainz still have to be told about

    def keep_listen(self, service, listen):
        with self._write():
            self._db.execute("INSERT INTO outbox(service, listen) VALUES(?,?)", (service, dump(listen)))

    def kept_listens(self, service, limit):
        """The oldest ones, each with the number that `drop_listens` takes."""
        rows = self._rows("SELECT id, listen FROM outbox WHERE service=? ORDER BY id LIMIT ?", service, limit)
        return [(number, json.loads(listen)) for number, listen in rows]

    def drop_listens(self, service, numbers=None):
        """Without numbers, all of them."""
        with self._write():
            if numbers is None:
                self._db.execute("DELETE FROM outbox WHERE service=?", (service,))
            else:
                self._db.executemany("DELETE FROM outbox WHERE id=?", [(number,) for number in numbers])

    # ---- the account at YouTube Music: what it has as well, and what it has to be told
    #
    # `kind` is "song" for likes, or the type of what was saved.

    def wish(self, kind, item, wanted):
        """Something was liked or saved here, or no longer, and the account should follow."""
        with self._write():
            self._db.execute("INSERT OR REPLACE INTO wishes VALUES(?,?,?,?,?,NULL)", (kind, item["id"], bool(wanted), dump(slim(item) if kind == "song" else item), self._clock()))

    def wishes(self):
        """What the account wasn't told yet, the oldest first."""
        rows = self._rows("SELECT kind, item, wanted, at FROM wishes WHERE sent IS NULL ORDER BY at, rowid")
        return [{"kind": kind, "item": json.loads(item), "wanted": bool(wanted), "at": at} for kind, item, wanted, at in rows]

    def grant(self, wish):
        """The account was told, unless the listener has thought better of it since."""
        with self._write():
            self._db.execute("UPDATE wishes SET sent=? WHERE kind=? AND id=? AND at=?", (self._clock(), wish["kind"], wish["item"]["id"], wish["at"]))
            if not wish["wanted"]:
                self._db.execute("DELETE FROM shared WHERE kind=? AND id=?", (wish["kind"], wish["item"]["id"]))

    def drop_wish(self, wish):
        with self._write():
            self._db.execute("DELETE FROM wishes WHERE kind=? AND id=? AND at=?", (wish["kind"], wish["item"]["id"], wish["at"]))

    def shared(self, kind):
        """What the account had when it was last looked at, and whether it came here from there."""
        return {number: bool(came) for number, came in self._rows("SELECT id, came FROM shared WHERE kind=?", kind)}

    def missing(self, kind, there):
        """What the account had, but not among the ids `there`. What was changed here is left out."""
        busy = self._busy(kind)
        return [number for number in self.shared(kind) if number not in there and number not in busy]

    def _busy(self, kind):
        return {number for number, in self._rows("SELECT id FROM wishes WHERE kind=?", kind)}

    def meet(self, kind, there, gone=(), first=False):
        """Takes over what the account has. `there` are the things of one kind in it, the newest first, and `gone` the ids of those that
        are certainly no longer in it. What was changed here a moment ago stays. Returns how many came, and how many went."""
        with self._write():
            now = self._clock()
            self._db.execute("DELETE FROM wishes WHERE sent<?", (now - SETTLING,))
            busy, known, here = self._busy(kind), self.shared(kind), self._here(kind)
            new = [item for item in {item["id"]: item for item in there}.values() if item["id"] not in known and item["id"] not in busy]
            for place, item in enumerate(new):
                if item["id"] not in here:  # when the first ones were liked, nobody knows, so they get the oldest dates there are
                    self._take_in(kind, item, len(new) - place if first else now - place / 1000)
                self._db.execute("INSERT INTO shared VALUES(?,?,?)", (kind, item["id"], item["id"] not in here))
            lost = [number for number in gone if number in known and number not in busy]
            for number in lost:
                self._db.execute("DELETE FROM likes WHERE track=?" if kind == "song" else "DELETE FROM saved WHERE id=?", (number,))
                self._db.execute("DELETE FROM shared WHERE kind=? AND id=?", (kind, number))
        return sum(item["id"] not in here for item in new), sum(number in here for number in lost)

    def _here(self, kind):
        return set(self.liked_ids()) if kind == "song" else {number for number, in self._rows("SELECT id FROM saved WHERE type=?", kind)}

    def _take_in(self, kind, item, added):
        if kind == "song":
            self.like(item, True, added)
        else:
            self.save(item, True, added)

    def only_here(self):
        """What the account doesn't have, the oldest first. Music files and episodes can't be in it."""
        liked = [("song", track) for track in self.liked() if track.get("kind") != "episode"]
        saved = [(item["type"], item) for item in self.saved() if item["type"] != "track"]
        known = set(self._rows("SELECT kind, id FROM shared UNION SELECT kind, id FROM wishes"))
        return [(kind, item) for kind, item in reversed([*liked, *saved]) if (kind, item["id"]) not in known and not item["id"].startswith("local")]

    def part(self, keep):
        """The account is no longer used here. Without `keep`, what came from it goes too."""
        with self._write():
            if not keep:
                self._db.execute("DELETE FROM likes WHERE track IN (SELECT id FROM shared WHERE kind='song' AND came)")
                self._db.execute("DELETE FROM saved WHERE id IN (SELECT id FROM shared WHERE kind!='song' AND came)")
            for table in ("shared", "wishes", "lists"):
                self._db.execute(f"DELETE FROM {table}")

    def lists(self):
        """What is known about the listener's own playlists in the account, by their ids. lists.py looks after them."""
        return {number: json.loads(head) for number, head in self._rows("SELECT id, head FROM lists")}

    def list(self, number):
        """What is known about one, and its songs if they are known."""
        found = self._rows("SELECT head, tracks FROM lists WHERE id=?", number)
        return [part and json.loads(part) for part in found[0]] if found else (None, None)

    def keep_list(self, number, head, tracks):
        with self._write():
            self._db.execute("INSERT OR REPLACE INTO lists VALUES(?,?,?)", (number, dump(head), None if tracks is None else dump(tracks)))

    def keep_head(self, number, head):
        """Like `keep_list`, but its songs stay as they are."""
        with self._write():
            self._db.execute("INSERT INTO lists VALUES(?,?,NULL) ON CONFLICT(id) DO UPDATE SET head=excluded.head", (number, dump(head)))

    def drop_list(self, number):
        with self._write():
            self._db.execute("DELETE FROM lists WHERE id=?", (number,))

    # ---- backup

    def export(self):
        return {
            "format": BACKUP_FORMAT, "version": 1, "liked": self.liked(), "saved": self.saved(),
            "playlists": [self.playlist(p["id"]) for p in self.playlists()], "history": self._history(), "episodes": self._episodes(),
        }

    def _episodes(self):
        rows = self._rows("SELECT data, position, duration, finished, at FROM episodes JOIN tracks ON id=track ORDER BY at, id")
        return [{"episode": json.loads(data), "position": position, "duration": duration, "finished": bool(finished), "at": at} for data, position, duration, finished, at in rows]

    def _history(self):
        """Every song and every place it was played from only once, as there can be many thousands of plays."""
        with self._lock:
            songs = self._rows("SELECT data FROM tracks WHERE id IN (SELECT track FROM plays) ORDER BY id")
            places = self._rows("SELECT context, MAX(at) FROM plays WHERE context_id IS NOT NULL GROUP BY context_id ORDER BY context_id")
            plays = self._rows("SELECT track, at, context_id FROM plays WHERE track IN (SELECT id FROM tracks) ORDER BY at, track")
        return {"songs": [json.loads(data) for data, in songs], "places": [json.loads(context) for context, _ in places],
                "plays": [list(play) for play in plays]}

    def restore(self, backup):
        """Adds a backup's contents to this library, skipping what is already here."""
        kind = backup.get("format") if isinstance(backup, dict) else None
        if kind == former.BACKUP_FORMAT:
            backup = former.renewed(backup)
        elif kind != BACKUP_FORMAT:
            raise ValueError(tr("That file isn't a Musify backup"))
        try:
            with self._write():
                return self._add_backup(backup)
        except (LookupError, TypeError, AttributeError, sqlite3.Error) as error:
            raise ValueError(tr("That backup is damaged. Nothing was changed.")) from error

    def _add_backup(self, backup):
        summary = {"liked": 0, "playlists": 0, "saved": 0, "plays": 0, "episodes": 0}
        liked = set(self.liked_ids())
        for track in reversed(backup.get("liked", [])):
            if track["id"] not in liked:
                self.like(track, True)
                summary["liked"] += 1
        saved = {item["id"] for item in self.saved()}
        for item in reversed(backup.get("saved", [])):
            if item["id"] not in saved:
                self.save(item, True)
                summary["saved"] += 1
        here = {(p["title"], tuple(t["id"] for t in self.playlist(p["id"])["tracks"])) for p in self.playlists()}
        for playlist in reversed(backup.get("playlists", [])):
            tracks = playlist.get("tracks", [])
            if (playlist["title"], tuple(t["id"] for t in tracks)) not in here:
                self.create_playlist(playlist["title"], tracks, playlist.get("description", ""))
                summary["playlists"] += 1
        history = backup.get("history", {"songs": [], "places": [], "plays": []})
        songs, places = ({one["id"]: one for one in history[kind]} for kind in ("songs", "places"))
        known = set(self._rows("SELECT track, at FROM plays"))
        for song, at, place in history["plays"]:
            if (song, at + 0.0) not in known:
                self._remember(songs[song])
                self._db.execute("INSERT INTO plays VALUES(?,?,?,?)", (song, at + 0.0, dump(places[place]) if place else None, place))
                summary["plays"] += 1
        known = dict(self._rows("SELECT track, at FROM episodes"))
        for far in backup.get("episodes", []):
            if far["at"] > known.get(far["episode"]["id"], 0):
                self.reached(far["episode"], far["position"] + 0.0, far["duration"] + 0.0, far["finished"], far["at"])
                summary["episodes"] += 1
        return summary


class _Transaction:
    """Holds the lock and commits, or puts everything back if something fails."""

    def __init__(self, db, lock):
        self._db, self._lock = db, lock

    def __enter__(self):
        self._lock.acquire()
        self._nested = self._db.in_transaction
        if not self._nested:
            self._db.execute("BEGIN IMMEDIATE")

    def __exit__(self, kind, error, trace):
        try:
            if not self._nested:
                self._db.execute("ROLLBACK" if kind else "COMMIT")
        finally:
            self._lock.release()
