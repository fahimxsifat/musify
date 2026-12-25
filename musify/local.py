# SPDX-License-Identifier: MIT
"""The listener's own music files: finding them, reading their tags and covers."""

import base64
import concurrent.futures
import errno
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import threading
import time

import mutagen
from mutagen.flac import Picture

EXTENSIONS = {".mp3", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".aac", ".wav", ".wma", ".aiff", ".aif", ".ape", ".wv", ".mka"}
FOLDER_COVERS = ("cover", "folder", "front", "album", "albumart")
WORDS_IN = ("syncedlyrics", "lyrics", "unsyncedlyrics", "\xa9lyr", "wm/lyrics")  # tags, by the names that different programs use
CODECS = {"OggVorbis": "Ogg Vorbis", "OggOpus": "Opus", "OggFLAC": "FLAC", "ASF": "WMA", "WAVE": "WAV", "MonkeysAudio": "Monkey's Audio"}  # by the names in Mutagen
LOSSLESS = {"FLAC", "ALAC", "WAV", "AIFF", "WavPack", "Monkey's Audio"}
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
TELLS_EVERY = 0.5  # seconds, how far a scan is
NOBODY = "Unknown artist"  # only the ids of albums still go by that

# For files on another computer, where most of the time goes by with waiting for each answer:
READS_AHEAD = 256 * 1024  # bytes
AT_ONCE = 4  # songs

# To be raised when the table of files, or what is kept about a song, takes another form. That table is then made anew. The one of
# opened files can't be: only it knows where they are, and playlists may have them.
FORMAT = 2
SCHEMA = """
CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, stamp TEXT NOT NULL,
                                  data TEXT NOT NULL, album_key TEXT, sort TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS files_by_album ON files(album_key);
CREATE TABLE IF NOT EXISTS opened (id TEXT PRIMARY KEY, path TEXT NOT NULL);
"""


# What the first one had where the second one has nothing.
FIRST_FORMAT = {f'"artists": [{{"name": "{NOBODY}", "id": null}}]': '"artists": []', f'"owner": "{NOBODY}"': '"owner": ""'}


def short_hash(text):
    return hashlib.sha1(str(text).encode("utf-8", "surrogateescape"), usedforsecurity=False).hexdigest()[:16]


def first_number(text):
    match = re.match(r"\d+", str(text or ""))
    return int(match.group()) if match else 0


def unreadable(problem):
    """The OSError behind an error of Mutagen, if that is what it comes from. Of a damaged file it isn't: that one ends too early."""
    while problem and not isinstance(problem, OSError):
        problem = problem.__cause__ or problem.__context__
    return problem if problem and problem.errno != errno.EINVAL else None


def is_folder(entry):
    try:
        return entry.is_dir()
    except OSError:
        return False


def read_text(path):
    """What a text file says, whichever program wrote it."""
    raw = pathlib.Path(path).read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def timed_words(parts):
    """[("\\nOne", 1000), (" two", 1500)] as a line of an .lrc file."""
    a_line_each = not any("\n" in text for text, _ in parts)
    lines = []
    for text, at in parts:
        moment = f"{at // 60000:02}:{at % 60000 / 1000:06.3f}"
        if a_line_each or not lines or text.startswith("\n"):
            lines.append(f"[{moment}]")
        lines[-1] += f"<{moment}>{text.strip(chr(10))}"
    return "\n".join(lines)


def written_words(audio):
    """The lyrics in the tags of a song, those with times before any others."""
    tags = getattr(audio, "tags", None)
    if hasattr(tags, "getall"):
        found = [timed_words(frame.text) for frame in tags.getall("SYLT") if frame.format == 2] + [str(frame) for frame in tags.getall("USLT")]
    else:
        values = [value for name, value in (tags or {}).items() if name.casefold() in WORDS_IN]
        found = [str(value[0] if isinstance(value, list) else value) for value in values]
    return max(found, key=lambda text: (bool(re.search(r"\[\d+:\d", text)), bool(text.strip())), default="").strip()


def codec_name(audio):
    name = type(audio).__name__
    if name == "MP4":
        return "ALAC" if audio.info.codec == "alac" else "AAC"
    return CODECS.get(name, name)


class Here:
    """What there is to know about where files are as long as nobody knows better."""

    @staticmethod
    def line_to(_path):
        return None

    @staticmethod
    def wait_for(_path, work, _seconds=None):
        return work()

    @staticmethod
    def work_in(_folder, work):
        return work()

    @staticmethod
    def connect(_paths):
        return {}


class LocalMusic:
    """`shares` knows which files are on another computer, and doesn't wait forever for those; see shares.py.
    `pictures` keeps the covers of those, if there is any place for them; see pictures.py."""

    def __init__(self, database):
        self.shares, self.pictures = Here(), None
        self._lock = threading.RLock()
        self._scanning = threading.Lock()
        pathlib.Path(database).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(database, check_same_thread=False, isolation_level=None, timeout=15)
        version = self._db.execute("PRAGMA user_version").fetchone()[0]
        if version == 1:
            for old, new in FIRST_FORMAT.items():
                self._db.execute("UPDATE files SET data=replace(data, ?, ?)", (old, new))
        elif version != FORMAT:
            self._db.execute("DROP TABLE IF EXISTS files")
        self._db.executescript(f"{SCHEMA}PRAGMA user_version={FORMAT};")

    def _rows(self, sql, *args):
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # ---- scanning

    def scan(self, folders, progress=lambda songs, new: None):
        """Brings the list of songs up to date with what is in `folders`. `progress` hears how many have been looked at.
        Gives the `count` of songs, of those that were `read`, and {folder that is `missing`: its OSError}."""
        with self._scanning, concurrent.futures.ThreadPoolExecutor(AT_ONCE) as several:
            known = dict(self._rows("SELECT path, stamp FROM files"))
            seen, read, missing, closed, told = set(), 0, {}, [], time.monotonic()
            for folder in [str(pathlib.Path(folder)) for folder in folders]:
                try:
                    for place, names in self._walk(folder, closed):
                        songs = [path for path in self._songs_among(place, names) if path not in seen]
                        seen.update(songs)
                        image = self._image_stamp(place, names) if songs else ""
                        found = self._several(several, place)(
                            lambda path, names=names, image=image: self._news_of(path, names, known.get(path), image), songs)
                        new = [(path, *news) for path, news in zip(songs, found) if news]
                        self._store(new)
                        read += len(new)
                        if songs and time.monotonic() - told >= TELLS_EVERY:
                            told = time.monotonic()
                            progress(len(seen), read)
                except OSError as problem:
                    missing[folder] = problem
            # An unplugged drive, or a computer that is switched off, is not the same as deleted music.
            beyond = tuple(folder.rstrip("/") + "/" for folder in [*missing, *closed])
            gone = [(path,) for path in known if path not in seen and not path.startswith(beyond)]
            with self._lock:
                self._db.execute("BEGIN")
                self._db.executemany("DELETE FROM files WHERE path=?", gone)
                self._db.execute("COMMIT")
            if self.pictures:
                self.pictures.forget([short_hash(path) for path, in gone])
            count = self._rows("SELECT COUNT(*) FROM files WHERE data<>'null'")[0][0]
            return {"count": count, "read": read, "missing": missing}

    def _walk(self, folder, closed):
        """Every folder in there, with the names of its files. Those that can't be looked into are added to `closed`.
        OSError if there is no such folder, or if the computer that has it doesn't answer any more."""
        def look(place):
            inside, names = [], []
            with os.scandir(place) as entries:
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    if not is_folder(entry):
                        names.append(entry.name)
                    elif not entry.is_symlink():  # those may lead in circles
                        inside.append(entry.name)
            return sorted(inside, reverse=True), names

        waiting = [folder]
        while waiting:
            place = waiting.pop()
            try:
                inside, names = self.shares.wait_for(place, lambda place=place: look(place))
            except OSError as problem:
                if place == folder or isinstance(problem, TimeoutError):
                    raise
                if not isinstance(problem, FileNotFoundError):
                    closed.append(place)
                continue
            waiting += [os.path.join(place, name) for name in inside]
            yield place, names

    @staticmethod
    def _songs_among(place, names):
        return [os.path.join(place, name) for name in sorted(names) if os.path.splitext(name)[1].lower() in EXTENSIONS]

    def _several(self, workers, place):
        """How to go through the files there. A disk of this computer is faster with one after the other."""
        return workers.map if self.shares.line_to(place) else map

    def _image_stamp(self, place, names):
        """Something that changes whenever the picture beside the songs in a folder does."""
        image = self._folder_cover(os.path.join(place, "song"), names)
        try:
            return image and f":{os.path.basename(image)}:{self.shares.wait_for(image, lambda: os.stat(image).st_mtime_ns)}" or ""
        except TimeoutError:
            raise
        except OSError:
            return ""

    def _news_of(self, path, beside, known=None, image=None):
        """A song's stamp and what is in the file, if that stamp isn't the one that is `known`.
        `image` has the stamp of the picture beside it. Songs that aren't for the collection have none."""
        def look():
            info = os.stat(path)
            stamp = f"{info.st_mtime_ns}:{info.st_size}{image or ''}"
            return None if stamp == known else (stamp, self._read(path, beside))
        try:
            news = self.shares.wait_for(path, look)
        except OSError:  # it isn't damaged, so it is worth another look the next time
            return None
        stamp, song = news or (None, None)
        if song:
            cover = song.pop("cover")
            if cover and image is not None and self._keeps_cover_of(path):
                self.pictures.keep(short_hash(path), stamp, cover)
            if song["track"]["thumb"]:
                song["track"]["thumb"] += f"?{short_hash(stamp)[:6]}"  # so that the page doesn't go on showing the picture that it has
        return news

    def _store(self, songs):
        """[(path, stamp, song)]. All in one go, because the disk takes its time for each."""
        with self._lock:
            self._db.execute("BEGIN")
            self._db.executemany("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?)", [
                (short_hash(path), path, stamp, json.dumps(song["track"], ensure_ascii=False) if song else "null",
                 song and song["album_key"], song["sort"] if song else "") for path, stamp, song in songs])
            self._db.execute("COMMIT")

    def _open(self, path):
        return open(path, "rb", buffering=READS_AHEAD if self.shares.line_to(path) else -1)

    def _read(self, path, beside=None):
        """The song in a file, or None when the file can't be played. OSError if it can't even be read.
        `beside` are the names of the files in the same folder, if they are known. If none of those is a picture, there is
        the `cover` from inside the file, too."""
        with self._open(path) as file:
            try:
                audio = mutagen.File(file, easy=True)
            except Exception as problem:  # damaged files raise all sorts of errors
                if trouble := unreadable(problem):
                    raise trouble from None
                return None
            if audio is None or audio.info is None:
                return None
            image = self._folder_cover(path, beside)
            cover = None if image else self._embedded_cover(file)
        tags = audio.tags or {}

        def tag(*names):
            for name in names:
                try:
                    value = tags.get(name)
                except (KeyError, ValueError):
                    continue
                if value:
                    return str(value[0] if isinstance(value, list) else value).strip()
            return ""

        name_artist, name_title = self._from_file_name(path)
        artist = tag("artist", "albumartist", "Author") or name_artist
        album = tag("album", "WM/AlbumTitle")
        owner = tag("albumartist", "WM/AlbumArtist") or artist
        year = re.search(r"\d{4}", tag("date", "originaldate", "year"))
        disc, number = first_number(tag("discnumber")), first_number(tag("tracknumber"))
        song_id = short_hash(path)
        # Songs without an album artist still belong together when they share a folder.
        key = short_hash(f"{album.casefold()}\0{(owner or NOBODY).casefold()}") if album else None
        track = {
            "type": "track", "id": "local:" + song_id, "source": "local", "kind": "song",
            "title": tag("title", "Title") or name_title,
            "artists": [{"name": n.strip(), "id": None} for n in re.split(r"\s*;\s*|\s*/\s+", artist) if n.strip()],
            "album": {"name": album, "id": "local-album:" + key} if album else None,
            "duration": round(getattr(audio.info, "length", 0) or 0), "explicit": False,
            "thumb": f"musify-art://cover/{song_id}" if image or cover else None,
            "year": year.group() if year else None, "number": number or None, "owner": owner,
        }
        return {"track": track, "album_key": key, "sort": f"{disc:04}{number:05}{os.path.basename(path).casefold()}", "cover": cover}

    @staticmethod
    def _from_file_name(path):
        name = re.sub(r"^\d{1,3}[\s._-]+(?=\D)", "", pathlib.Path(path).stem).replace("_", " ").strip()
        artist, dash, title = name.partition(" - ")
        return (artist.strip(), title.strip()) if dash and title.strip() else ("", name)

    # ---- covers

    @staticmethod
    def _embedded_cover(file):
        file.seek(0)
        try:
            audio = mutagen.File(file)
        except Exception:
            return None
        if audio is None:
            return None
        pictures = list(getattr(audio, "pictures", []) or [])
        tags = audio.tags or {}
        if hasattr(tags, "getall"):
            pictures += tags.getall("APIC")
        for coded in (tags.get("metadata_block_picture") or []) if hasattr(tags, "get") else []:
            try:
                pictures.append(Picture(base64.b64decode(coded)))
            except Exception:
                continue
        if pictures:
            front = next((p for p in pictures if p.type == 3), pictures[0])
            return bytes(front.data), front.mime or "image/jpeg"
        mp4 = tags.get("covr") if hasattr(tags, "get") else None
        if mp4:
            return bytes(mp4[0]), "image/png" if getattr(mp4[0], "imageformat", 13) == 14 else "image/jpeg"
        return None

    @staticmethod
    def _folder_cover(path, names=None):
        try:
            names = os.listdir(os.path.dirname(path)) if names is None else names
        except OSError:
            return None
        images = {os.path.splitext(n)[0].lower(): n for n in names if os.path.splitext(n)[1].lower() in IMAGE_TYPES}
        for wanted in FOLDER_COVERS:
            if wanted in images:
                return os.path.join(os.path.dirname(path), images[wanted])
        return None

    def _keeps_cover_of(self, path):
        return self.pictures and self.shares.line_to(path)

    def cover(self, song_id):
        """(bytes, mime type) for a song's cover, or None."""
        path = self.path("local:" + song_id)
        stamp = path and self._keeps_cover_of(path) and self._rows("SELECT stamp FROM files WHERE id=?", song_id)
        if stamp and (kept := self.pictures.get(song_id, stamp[0][0])):
            return kept

        def look():
            with self._open(path) as file:
                if embedded := self._embedded_cover(file):
                    return embedded
            image = self._folder_cover(path)
            return image and (pathlib.Path(image).read_bytes(), IMAGE_TYPES[os.path.splitext(image)[1].lower()])
        try:
            found = self.shares.wait_for(path, look) if path else None
        except OSError:
            return None
        if found and stamp:
            self.pictures.keep(song_id, stamp[0][0], found)
        return found

    # ---- lyrics

    def words(self, track_id):
        """The lyrics that come with a song: in a file of the same name beside it, or in its tags."""
        path = self.path(track_id)

        def look():
            for ending in (".lrc", ".LRC"):
                try:
                    if text := read_text(os.path.splitext(path)[0] + ending).strip():
                        return text
                except OSError:
                    continue
            with self._open(path) as file:
                return written_words(mutagen.File(file))
        try:
            return self.shares.wait_for(path, look) if path else ""
        except Exception:  # damaged files raise all sorts of errors
            return ""

    # ---- reading the collection

    def tracks(self):
        rows = self._rows("SELECT data FROM files WHERE data<>'null'")
        songs = [json.loads(row[0]) for row in rows]
        return sorted(songs, key=lambda t: (t["title"].casefold(), t["id"]))

    def _album_rows(self, where, *args):
        groups = {}
        for data, key in self._rows(f"SELECT data, album_key FROM files WHERE {where} ORDER BY sort", *args):
            groups.setdefault(key, []).append(json.loads(data))
        albums = []
        for key, songs in groups.items():
            first = songs[0]
            albums.append({
                "type": "album", "id": "local-album:" + key, "source": "local", "kind": "Album",
                "title": first["album"]["name"], "artists": [{"name": first["owner"], "id": None}] if first["owner"] else [],
                "year": next((s["year"] for s in songs if s.get("year")), None),
                "thumb": next((s["thumb"] for s in songs if s["thumb"]), None), "tracks": songs, "sections": [],
            })
        return albums

    def albums(self):
        albums = self._album_rows("album_key IS NOT NULL AND data<>'null'")
        for album in albums:
            album["count"] = len(album.pop("tracks"))
        return sorted(albums, key=lambda a: (not a["artists"], [by["name"].casefold() for by in a["artists"]], a["year"] or "", a["title"].casefold()))

    def album(self, album_id):
        found = self._album_rows("album_key=? AND data<>'null'", album_id.removeprefix("local-album:"))
        return found[0] if found else None

    def track(self, track_id):
        """What is known about a song of the collection, or None."""
        rows = self._rows("SELECT data FROM files WHERE id=? AND data<>'null'", track_id.removeprefix("local:"))
        return json.loads(rows[0][0]) if rows else None

    def path(self, track_id):
        song_id = track_id.removeprefix("local:")
        rows = self._rows("SELECT path FROM files WHERE id=? UNION SELECT path FROM opened WHERE id=?", song_id, song_id)
        return rows[0][0] if rows else None

    def changed(self, track_id):
        """When the file of a song was changed, as far as that was known when it was looked at last. 0 if it isn't in the collection."""
        rows = self._rows("SELECT stamp FROM files WHERE id=?", track_id.removeprefix("local:"))
        return int(rows[0][0].partition(":")[0]) / 1e9 if rows else 0

    def details(self, track_id):
        """A song with what there is to know about its file, or None when that is gone. OSError if it can't be read."""
        path = self.path(track_id)

        def look():
            song = self._read(path) if os.path.isfile(path) else None
            if not song:
                return None
            with self._open(path) as file:
                return song["track"], mutagen.File(file), os.path.getsize(path)
        found = self.shares.wait_for(path, look) if path else None
        if not found:
            return None
        track, audio, size = found
        codec = codec_name(audio)
        rate, bits, channels, bitrate = (getattr(audio.info, name, None) or None for name in ("sample_rate", "bits_per_sample", "channels", "bitrate"))
        return {"track": track, "file": {
            "path": path, "size": size, "codec": codec, "rate": rate, "bits": bits if codec in LOSSLESS else None, "channels": channels, "bitrate": bitrate}}

    def open_files(self, paths):
        """Songs, or folders of them, opened from the file manager; they play without joining the collection."""
        songs = []
        with concurrent.futures.ThreadPoolExecutor(AT_ONCE) as several:
            for path in map(str, paths):
                for files, beside in self._to_open(path):
                    found = self._several(several, path)(lambda file, beside=beside: self._news_of(file, beside), files)
                    songs += [(file, news[1]["track"]) for file, news in zip(files, found) if news and news[1]]
        with self._lock:
            self._db.execute("BEGIN")
            self._db.executemany("INSERT OR REPLACE INTO opened VALUES(?,?)", [(short_hash(file), file) for file, _ in songs])
            self._db.execute("COMMIT")
        return [track for _, track in songs]

    def _to_open(self, path):
        """A file, or those in a folder: ([paths], what is in the same folder)."""
        try:
            if not self.shares.wait_for(path, lambda: os.path.isdir(path)):
                yield [path], None
                return
            for place, names in self._walk(path, []):
                yield self._songs_among(place, names), names
        except OSError:
            return
