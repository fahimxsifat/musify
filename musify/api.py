# SPDX-License-Identifier: MIT
"""The calls the interface can make. Everything here may run on a worker thread."""

import contextlib
import inspect
import threading
import uuid

from . import __version__
from .backups import Backups
from .countries import COUNTRIES
from .importer import match_songs, parse_link, read_playlist_file, same_music
from .discord import Discord
from .genres import Genres
from .holdings import Holdings
from .latin import latin
from .listens import Listens
from .lists import Lists
from .local import read_text, short_hash
from .lounge import Lounge, TvError
from .lyrics import own_words
from .nearby import Nearby
from .palette import ACCENTS
from .relay import Relay, RelayError
from .sound import NEUTRAL, outputs, tidy
from .spotify import SpotifyError, look_up
from .sync import Sync
from .translate import TARGETS, TranslatorError
from .words import LANGUAGES, spoken, tr
from .ytmusic import CatalogueError

SETTINGS = {
    "volume": 0.8, "muted": False, "autoplay": True, "notifications": True, "background": True,
    "theme": "light", "accent": "ember", "language": "", "region": "", "panel": True, "safeGraphics": False, "zoom": 1.0,
    "pins": [],  # the ids of what stays at the top of the library
    "latin": False,  # lyrics in other scripts are shown in Latin letters too
    "translation": "",  # the language that lyrics are translated into
    "sound": NEUTRAL,
    "genres": True,  # they are looked up for the replay
    "talkSpeed": 1.0,  # of podcasts
    "captions": False,  # of videos
    "captionLanguage": "",  # the one that was chosen last; empty: as YouTube suggests
    "libraryOrder": "changed",
    "sorts": {},  # the order of a list of songs, where it isn't the usual one: "title", or "-title" from Z to A
    "home": [],  # the parts of the start page in their order, with a minus before those that are hidden; empty: as usual
    "homeVideos": True,
    "partyName": "",  # what others see who listen along
    "partyServer": "",  # the message service for it, if it isn't the usual one
    "phoneRemote": False,  # whether phones can be used as a remote
    "playlistsThere": True,  # whether new playlists are made in the listener's account at YouTube Music, if they have one
}
CHOICES = {
    "theme": {"light", "dark", "system"}, "accent": {*ACCENTS, "system"}, "language": {"", *LANGUAGES}, "region": {"", *COUNTRIES},
    "translation": {"", *TARGETS},
    "libraryOrder": {"changed", "played", "added", "title"},
}

ABOUT_ONE_SONG = {"song", "lyrics"}
ABOUT_ONE_PLAYLIST = {"addToPlaylist", "removeFromPlaylist", "putBack", "moveInPlaylist", "editPlaylist", "deletePlaylist"}
MOST_PODCASTS = 20  # that are asked for new episodes
MOST_BEGUN = 200


class ApiError(Exception):
    """Something the listener should be told, in words that make sense to them."""


@contextlib.contextmanager
def reaching_lyrics():
    try:
        yield
    except Exception as error:
        raise ApiError(tr("Can't reach the lyrics service")) from error


def exposed(name, in_order=False):
    """`in_order` is for what changes the library: each change waits for the one before it."""
    def mark(method):
        method.exposed_as, method.in_order = name, in_order
        return method
    return mark


class Api:
    def __init__(self, library, local, catalogue, account, lyrics_finder, music_dir, translator=None):
        self.library = library
        self.local = local
        self.catalogue = catalogue
        self.account = account
        self.holdings = Holdings(catalogue.transport, catalogue)
        account.on_change = self._account_changed
        self.lists = Lists(library, self.holdings)
        self.sync = Sync(library, account, self.holdings, self.lists)
        self.lyrics_finder = lyrics_finder
        self.translator = translator
        self.music_dir = str(music_dir)
        self.on_setting = lambda key, value: None
        self.on_account = lambda: None  # another account is used, or none any more, or it has a new sign-in; from any thread
        self.on_import_progress = lambda done, total: None
        self.on_scan_progress = lambda songs, new: None
        self.away = []  # music folders on other computers that can't be reached
        self.on_translator_progress = lambda done, total: None
        self.listens = Listens(library, names=catalogue.known_as)
        self.discord = Discord(library)
        self.genres = Genres(library)
        self.relay = Relay()
        if not library.get("tvRemote"):  # TVs know this remote control by it
            library.put("tvRemote", str(uuid.uuid4()))
        self.lounge = Lounge(library.get("tvRemote"))
        self.nearby = Nearby(self.lounge)
        self.backups = Backups(library)
        self.look_up = look_up
        self._behind = {}  # what the last link to Spotify led to
        self._bringing = threading.Lock()  # one playlist after the other
        self._methods = {
            method.exposed_as: method
            for _, method in inspect.getmembers(self, callable) if hasattr(method, "exposed_as")
        }

    def _account_changed(self):
        self._start_over()  # YouTube Music has other pages for them
        self.on_account()

    def _start_over(self):
        self.catalogue.transport.visitor = None
        self.catalogue.forget()

    def queue(self, name, args):
        """In which line a call has to wait. What is changed in the account can take long, so it has a line of its own.
        So has what is read from files, which may be on another computer."""
        method = self._methods.get(name)
        if not method or not method.in_order:
            return "files" if name == "scan" or name in ABOUT_ONE_SONG and self._is_own(*args[:1]) else None
        there = args[3:4] == [True] if name == "createPlaylist" else name in ABOUT_ONE_PLAYLIST and self._is_there(*args[:1])
        return "account" if there else "library"

    @staticmethod
    def _is_own(song=None):
        """Whether a song, or the ID of one, is a file of the listener."""
        return str(song.get("id") if isinstance(song, dict) else song).startswith("local:")

    def _is_there(self, playlist_id=None):
        """Whether it is a playlist in the listener's account."""
        return isinstance(playlist_id, str) and playlist_id in self.lists

    def call(self, name, args):
        method = self._methods.get(name)
        if not method:
            raise ApiError(f"Unknown request: {name}")
        try:
            inspect.signature(method).bind(*args)
        except TypeError as error:
            raise ApiError(f"Wrong request: {name}") from error
        try:
            return method(*args)
        except (CatalogueError, RelayError, TvError) as error:
            raise ApiError(str(error)) from error

    # ---- starting up

    def settings(self):
        """What was chosen, except for values that only another version of Musify knows."""
        chosen = {key: self.library.get("setting." + key, default) for key, default in SETTINGS.items()}
        return {**{key: value if self._fits(key, value) else SETTINGS[key] for key, value in chosen.items()}, "sound": tidy(chosen["sound"])}

    @staticmethod
    def _fits(key, value):
        if type(value) is not type(SETTINGS[key]):
            return False
        if isinstance(value, list):
            return all(isinstance(part, str) for part in value)
        if key == "sorts":
            return all(isinstance(part, str) for part in value.values())
        return key not in CHOICES or value in CHOICES[key]

    @exposed("startup")
    def startup(self):
        return {
            "version": __version__, "settings": self.settings(),
            "liked": self.library.liked_ids(), "playlists": self.playlists(), "saved": self.library.saved(), "account": self.account.about(),
            "session": self._session(), "searches": self.library.get("searches", []), "episodes": self.library.how_far(), "away": self.away,
            "tvs": self.library.get("tvs", []), "moods": self._moods(),
        }

    def _moods(self):
        """Those that the start page had the last time, so that they are there right away."""
        kept = self.library.get("moods") or {}
        return kept["all"] if kept.get("language") == spoken()["code"] else []

    def _session(self):
        session = self.library.get("session")
        return session and {**session, "position": self.library.get("position", 0)}

    @exposed("setSetting", in_order=True)
    def set_setting(self, key, value):
        if key not in SETTINGS:
            raise ApiError(f"Unknown setting: {key}")
        if type(SETTINGS[key]) is float and type(value) is int:
            value = float(value)
        if not self._fits(key, value):
            raise ApiError(f"Wrong value for {key}")
        if key == "sound":
            value = tidy(value)
        self.library.put("setting." + key, value)
        if key == "region":
            self.catalogue.transport.region = value
            self._start_over()
        self.on_setting(key, value)

    @exposed("outputs")
    def outputs(self):
        return outputs()

    @exposed("saveSession", in_order=True)
    def save_session(self, session):
        self.library.put("session", session)
        self.library.put("position", session["position"])

    @exposed("tellParty")
    def tell_party(self, server, room, text):
        return self.relay.say(server, room, text)

    @exposed("linkTv")
    def link_tv(self, code):
        return self.lounge.link(code)

    @exposed("readyTvs")
    def ready_tvs(self, tvs):
        return sorted(self.lounge.ready(tvs))

    @exposed("saveTvs", in_order=True)
    def save_tvs(self, tvs):
        self.library.put("tvs", [{key: tv[key] for key in ("id", "name", "devices")} for tv in tvs])

    @exposed("findTvs")
    def find_tvs(self):
        return self.nearby.look()

    @exposed("wakeTv")
    def wake_tv(self, devices):
        return self.nearby.open(devices)

    @exposed("savePosition", in_order=True)
    def save_position(self, seconds):
        self.library.put("position", seconds)

    @exposed("saveSearches", in_order=True)
    def save_searches(self, searches):
        self.library.put("searches", searches[:12])

    # ---- the catalogue

    @exposed("search")
    def search(self, query):
        return self.catalogue.search(query)

    @exposed("searchKind")
    def search_kind(self, query, kind, token=None):
        return self.catalogue.search_kind(query, kind, token)

    @exposed("suggestions")
    def suggestions(self, text):
        return self.catalogue.suggestions(text)

    @exposed("link")
    def link(self, text):
        return parse_link(text)

    @exposed("home")
    def home(self, token=None, mood=None):
        page = self.catalogue.home(token, mood)
        if page.get("moods"):
            self.library.put("moods", {"language": spoken()["code"], "all": page["moods"]})
        return page

    @exposed("moods")
    def moods(self):
        return self.catalogue.moods()

    @exposed("mood")
    def mood(self, params):
        return self.catalogue.mood(params)

    @exposed("newReleases")
    def new_releases(self):
        return self.catalogue.new_releases()

    @exposed("charts")
    def charts(self):
        return self.catalogue.charts()

    @exposed("more")
    def more(self, browse_id, params=None):
        return self.catalogue.more(browse_id, params)

    @exposed("moreRest")
    def more_rest(self, token):
        return self.catalogue.more_rest(token)

    @exposed("artist")
    def artist(self, artist_id):
        artist = self.catalogue.artist(artist_id)
        if artist["thumb"]:
            self.library.keep_face(artist_id, artist["thumb"])
        return artist

    @exposed("face")
    def face(self, artist_id):
        """The picture of an artist, for pages that only know their songs. None if it can't be had right now."""
        try:
            return self.library.face(artist_id) or self.artist(artist_id)["thumb"]
        except CatalogueError:
            return None

    @exposed("album")
    def album(self, album_id):
        if album_id.startswith("local-album:"):
            album = self.local.album(album_id)
            if not album:
                raise ApiError(tr("That album is no longer in your music folders"))
            return album
        return self.catalogue.album(album_id)

    @exposed("playlist")
    def playlist(self, playlist_id):
        if playlist_id.startswith("mine:"):
            playlist = self.library.playlist(playlist_id)
            if not playlist:
                raise ApiError(tr("That playlist no longer exists"))
            return playlist
        return self.lists.open(playlist_id) if self._is_there(playlist_id) else self.catalogue.playlist(playlist_id)

    @exposed("renewPlaylist")
    def renew_playlist(self, playlist_id):
        """Whether a playlist was changed elsewhere. For the listener's own ones in the account: they are shown as they were last seen."""
        return self._is_there(playlist_id) and self.lists.renew(playlist_id)

    @exposed("playlistMore")
    def playlist_more(self, token):
        return self.catalogue.playlist_more(token)

    @exposed("radio")
    def radio(self, track_id, token=None):
        return self.catalogue.radio(track_id, token)

    @exposed("alternatives")
    def alternatives(self, track):
        return self.catalogue.alternatives(track)

    @exposed("tracksOf")
    def tracks_of(self, item):
        """Every song of an album, playlist, artist or radio, for playing it without opening it."""
        kind, item_id = item["type"], item["id"]
        if kind == "liked":
            return self.library.liked()
        if kind == "album":
            return self.album(item_id)["tracks"]
        if kind == "radio":
            return self.catalogue.radio(item_id)["tracks"]
        if kind == "artist":
            page = self.catalogue.artist(item_id)
            if page["songsPlaylist"]:
                try:
                    return self.catalogue.playlist(page["songsPlaylist"])["tracks"] or page["songs"]
                except CatalogueError:
                    pass
            around = [thing for section in page["sections"] for thing in section["items"]]
            shows = [thing["id"] for thing in around if thing["type"] == "podcast"]
            return page["songs"] or (self._next_episode(shows[0]) if shows else [thing for thing in around if thing["type"] == "track"])
        if kind == "playlist":
            page = self.playlist(item_id)
            tracks, token = list(page["tracks"]), page.get("next")
            while token and len(tracks) < 2000:
                part = self.catalogue.playlist_more(token)
                tracks += part["tracks"]
                token = part["next"]
            return tracks
        if kind == "podcast":
            return self._next_episode(item_id)
        raise ApiError(f"Can't play this kind of thing: {kind}")

    # ---- podcasts

    @exposed("podcasts")
    def podcasts(self):
        return self.catalogue.podcasts()

    @exposed("podcast")
    def podcast(self, show_id):
        return self.catalogue.podcast(show_id)

    @exposed("podcastMore")
    def podcast_more(self, token, show):
        return self.catalogue.podcast_more(token, show)

    @exposed("reached", in_order=True)
    def reached(self, track, position, duration, finished):
        self.library.reached(track, position, duration, finished)

    @exposed("episodesAfter")
    def episodes_after(self, track):
        """What to go on with after this episode."""
        return self._unheard(self.catalogue.episodes_after(track))

    @exposed("newEpisodes")
    def new_episodes(self):
        """What came out lately in the podcasts that are followed."""
        return self.catalogue.new_episodes([show["id"] for show in self.library.saved("podcast")[:MOST_PODCASTS]], heard=self.library.how_far())

    @exposed("unfinished")
    def unfinished(self):
        """The episodes that were stopped in the middle, the last one first."""
        return self.library.unfinished()

    def _unheard(self, episodes):
        far = self.library.how_far()
        return [episode for episode in episodes if not far.get(episode["id"], [0, 0, False])[2]]

    def _next_episode(self, show_id):
        """The one that was stopped in the middle, or else the first in the list that wasn't heard."""
        begun = [episode for episode in self.library.unfinished(MOST_BEGUN) if any(by["id"] == show_id for by in episode["artists"])]
        if begun:
            return begun[:1]
        episodes = self.catalogue.podcast(show_id)["episodes"]
        return (self._unheard(episodes) or episodes)[:1]

    # ---- everything about one song

    @exposed("song")
    def song(self, track_id):
        """The song itself, and what this computer knows about it. The rest is asked for bit by bit."""
        if track_id.startswith("local:"):
            try:
                found = self.local.details(track_id)
            except OSError as problem:
                raise ApiError(problem.strerror or tr("That file can't be read")) from problem
            if not found:
                raise ApiError(tr("That file isn't there any more"))
        else:
            found = self.catalogue.song(track_id)
        return {**found, "mine": self.library.played(track_id)}

    @exposed("songs")
    def songs(self, track_ids):
        return self.catalogue.songs(track_ids)

    @exposed("aboutSong")
    def about_song(self, track_id):
        return self.catalogue.about(track_id)

    @exposed("related")
    def related(self, page):
        return self.catalogue.related(page)

    @exposed("comments")
    def comments(self, token):
        return self.catalogue.comments(token)

    @exposed("counterpart")
    def counterpart(self, track):
        return self.catalogue.counterpart(track)

    # ---- lyrics

    @exposed("lyrics")
    def lyrics(self, track):
        own = self.local.words(track["id"]) if track["id"].startswith("local:") else ""
        mark = short_hash(own) if own else None
        known = self.library.lyrics(track["id"])
        old = known and known["lyrics"]
        if known and (not old or "source" in old) and (old or {}).get("own") == mark or old and old.get("chosen"):
            return old
        try:
            return self._find_lyrics(track, own, old or {})
        except ApiError:
            if old:
                return old
            raise

    def _find_lyrics(self, track, own, old):
        with reaching_lyrics():
            found = self.lyrics_finder.find(track, own=own)
        if not found and old and "source" not in old:  # kept by a version that didn't know the times of words
            found = {**old, "source": "LRCLIB"}
        if found:
            found = {**found, **({"own": short_hash(own)} if own else {}), **({"shift": old["shift"]} if old.get("shift") else {})}
        self.library.keep_lyrics(track["id"], found)
        return found

    @exposed("knownAs")
    def known_as(self, track):
        """A song with the names by which others most likely know its artists."""
        return self.catalogue.known_as(track)[0]

    @exposed("searchLyrics")
    def search_lyrics(self, text):
        with reaching_lyrics():
            return self.lyrics_finder.search(text)

    @exposed("chooseLyrics", in_order=True)
    def choose_lyrics(self, track, number):
        """Gives a song the lyrics with this number at LRCLIB. Without a number, it is looked up as if nothing had been chosen."""
        if number is None:
            return self._find_lyrics(track, self.local.words(track["id"]) if track["id"].startswith("local:") else "", {})
        with reaching_lyrics():
            found = self.lyrics_finder.get(number)
        if not found:
            raise ApiError(tr("These lyrics are no longer there"))
        return self._keep_chosen(track["id"], found)

    @exposed("latin")
    def latin(self, lines):
        return latin(lines)

    @exposed("translation")
    def translation(self, track_id, lines, target, fetch=False):
        """The words of a song in another language: {"lines"}, or {"needs"} bytes that have to be fetched for it first
        (with `fetch` they are). None when there is nothing to translate."""
        if target not in TARGETS:
            raise ApiError(f"Unknown language: {target}")
        mark = short_hash("\n".join(lines))
        known = (self.library.lyrics(track_id) or {}).get("lyrics") or {}
        kept = known.get("translation")
        if kept and (kept["of"], kept["to"]) == (mark, target):
            return kept
        try:
            found = self.translator.translate(lines, target, fetch, self.on_translator_progress)
        except TranslatorError as error:
            raise ApiError(str(error)) from error
        if found and "lines" in found:
            self.library.amend_lyrics(track_id, "translation", {**found, "of": mark})
        return found

    def read_file(self, path, reader):
        """What `reader` makes of a file that the listener has chosen. It may be on another computer."""
        try:
            return self.local.shares.wait_for(path, lambda: reader(path))
        except OSError as problem:
            raise ApiError(tr("That file can't be read: {reason}", reason=problem.strerror)) from problem

    def lyrics_from_file(self, track_id, path):
        found = own_words(self.read_file(path, read_text))
        if not found:
            raise ApiError(tr("There are no lyrics in this file"))
        return self._keep_chosen(track_id, found)

    def _keep_chosen(self, track_id, found):
        found = {**found, "chosen": True}
        self.library.keep_lyrics(track_id, found)
        return found

    @exposed("shiftLyrics", in_order=True)
    def shift_lyrics(self, track_id, seconds):
        self.library.shift_lyrics(track_id, seconds)

    # ---- the library

    @exposed("like", in_order=True)
    def like(self, track, liked, added=None):
        self.library.like(track, liked, added)
        self.sync.note("song", track, liked)

    @exposed("liked")
    def liked(self):
        return self.library.liked()

    @exposed("save", in_order=True)
    def save(self, item, saved):
        self.library.save(item, saved)
        self.sync.note(item["type"], item, saved)
        return self.library.saved()

    @exposed("playlists")
    def playlists(self):
        """The listener's own, those here and those in the account, the last changed first."""
        return sorted([*self.library.playlists(), *self.lists.all()], key=lambda one: one["changed"], reverse=True)

    # Playlists here begin with "mine:". Those in the account have the numbers of YouTube Music.

    @exposed("createPlaylist", in_order=True)
    def create_playlist(self, title, tracks=(), description="", there=False):
        """`there`: in the account. Then `files` says how many had to be left out."""
        if there:
            online = self._not_files(tracks)
            return {**self.lists.create(title, online, description), "files": len(tracks) - len(online)}
        return self.library.playlist(self.library.create_playlist(title, tracks, description))

    @staticmethod
    def _not_files(tracks):
        online = [track for track in tracks if not track["id"].startswith("local:")]
        if tracks and not online:
            raise ApiError(tr("Music files from this computer can't be added to a playlist on YouTube Music"))
        return online

    @exposed("addToPlaylist", in_order=True)
    def add_to_playlist(self, playlist_id, tracks, allow_repeats=False):
        if not self._is_there(playlist_id):
            return self.library.add_to_playlist(playlist_id, tracks, allow_repeats)
        online = self._not_files(tracks)
        return {**self.lists.add(playlist_id, online, allow_repeats), "files": len(tracks) - len(online)}

    @exposed("removeFromPlaylist", in_order=True)
    def remove_from_playlist(self, playlist_id, entries):
        return (self.lists.remove if self._is_there(playlist_id) else self.library.remove_from_playlist)(playlist_id, entries)

    @exposed("putBack", in_order=True)
    def put_back(self, playlist_id, removed):
        (self.lists.put_back if self._is_there(playlist_id) else self.library.put_back)(playlist_id, removed)

    @exposed("moveInPlaylist", in_order=True)
    def move_in_playlist(self, playlist_id, entries, before=None):
        (self.lists.move if self._is_there(playlist_id) else self.library.move_in_playlist)(playlist_id, entries, before)

    @exposed("editPlaylist", in_order=True)
    def edit_playlist(self, playlist_id, title, description):
        (self.lists.edit if self._is_there(playlist_id) else self.library.edit_playlist)(playlist_id, title, description)

    @exposed("deletePlaylist", in_order=True)
    def delete_playlist(self, playlist_id):
        (self.lists.delete if self._is_there(playlist_id) else self.library.delete_playlist)(playlist_id)

    @exposed("restorePlaylist", in_order=True)
    def restore_playlist(self, playlist_id):
        self.library.restore_playlist(playlist_id)

    # ---- listening history

    @exposed("playCounts")
    def play_counts(self):
        return self.library.play_counts()

    @exposed("recordPlay", in_order=True)
    def record_play(self, track, context=None):
        self.library.record_play(track, context)

    # What Last.fm and ListenBrainz are told, if there is an account. A slow server must not hold up the library.

    @exposed("began")
    def began(self, track):
        self.listens.playing(track)

    @exposed("heard")
    def heard(self, track, at):
        self.listens.heard(track, at)

    @exposed("history")
    def history(self):
        return self.library.recent_tracks()

    @exposed("historyThere")
    def history_there(self):
        """What was heard on all devices with the listener's account at YouTube Music. It only says roughly when."""
        return [{**track, "day": part["title"]} for part in self.holdings.history() for track in part["items"]]

    @exposed("listening")
    def listening(self, days=None, year=None):
        return self.library.listening(days, year)

    @exposed("genres")
    def genres_of_listening(self, days=None, year=None):
        """This may take a few seconds."""
        if not self.settings()["genres"]:
            return []
        found = self.library.listening(days, year)
        return self.genres.of(self.catalogue.known_abroad(found["artists"], found["songs"]))

    @exposed("clearHistory", in_order=True)
    def clear_history(self):
        self.library.clear_history()

    @exposed("forYou")
    def for_you(self):
        return {
            "recent": self.library.recent_contexts(), "songs": self.library.recent_tracks(12, only_music=True),
            "artists": self.library.top_artists(), "rotation": self.library.top_tracks(limit=30), "unfinished": self.library.unfinished(),
        }

    # ---- music on this computer

    @exposed("folders")
    def folders(self):
        chosen = self.library.get("folders")
        return [self.music_dir] if chosen is None else chosen

    def set_folders(self, folders):
        self.library.put("folders", folders)

    @exposed("scan")
    def scan(self):
        """Brings the list of own songs up to date. Before that, folders on other computers are opened as far as nobody has to be asked."""
        shares, folders = self.local.shares, self.folders()
        wrong = shares.connect(folders)
        found = self.local.scan(folders, self.on_scan_progress)
        self.library.follow(self.local.track)

        def about(folder, problem):
            trouble = wrong.get(shares.line_to(folder))
            text = str(trouble) if trouble else problem.strerror if isinstance(problem, TimeoutError) else (
                tr("This folder is no longer there") if isinstance(problem, FileNotFoundError) else str(shares.silent(folder)))
            return {"folder": folder, "name": shares.name_of(folder), "text": text, "locked": bool(trouble and trouble.locked)}
        far = {folder: problem for folder, problem in found["missing"].items() if shares.line_to(folder)}
        self.away = [about(*each) for each in far.items()]
        return {**found, "missing": [folder for folder in found["missing"] if folder not in far], "away": self.away}

    @exposed("onSameComputer")
    def on_same_computer(self, track_id, others):
        """Which of the other songs hang on the same computer as this one, if that isn't this computer."""
        def line(song_id):
            path = song_id.startswith("local:") and self.local.path(song_id)
            return path and self.local.shares.line_to(path)
        where = line(track_id)
        return [other for other in others if where and line(other) == where]

    @exposed("localTracks")
    def local_tracks(self):
        return self.local.tracks()

    @exposed("localAlbums")
    def local_albums(self):
        return self.local.albums()

    # ---- bringing playlists in

    def import_file(self, path):
        """Makes a playlist from an exported file; returns it with the names that weren't found."""
        try:
            found = self.read_file(path, read_playlist_file)
        except ValueError as error:
            raise ApiError(str(error)) from error
        return self._bring_in(found, tr("None of the songs in that file were found"))

    @exposed("spotify")
    def spotify(self, link):
        """The same song, album or artist here as behind a link to Spotify. A playlist is only described."""
        found = self._look_behind(link)
        if found["type"] == "playlist":
            return found
        same = same_music(found, self.catalogue)
        if not same:
            raise ApiError(tr("“{title}” wasn't found on YouTube Music", title=found["title"]) if found["type"] == "artist" else
                           tr("“{title}” by {artist} wasn't found on YouTube Music", title=found["title"], artist=found["by"]))
        return same

    def import_link(self, link):
        """The same as `import_file`, for a playlist on Spotify."""
        return self._bring_in(self._look_behind(link), tr("None of its songs were found on YouTube Music"))

    def _look_behind(self, link):
        known = self._behind
        if link not in known:
            try:
                known = self._behind = {link: self.look_up(link)}
            except SpotifyError as problem:
                raise ApiError(str(problem)) from problem
        return known[link]

    def _bring_in(self, found, nothing):
        with self._bringing:
            try:
                matched = match_songs(found["songs"], self.catalogue, self.on_import_progress)
            except CatalogueError as problem:
                raise ApiError(str(problem)) from problem
        if not matched["tracks"]:
            raise ApiError(nothing)
        return {"playlist": self.create_playlist(found["title"], matched["tracks"]), "missing": matched["missing"]}

    @exposed("copyPlaylist")
    def copy_playlist(self, playlist_id, title=None, there=False):
        """Makes a playlist of the listener's own that has the same songs, here or in the account."""
        page = self.playlist(playlist_id)
        tracks = self.tracks_of({"type": "playlist", "id": playlist_id})
        return self.create_playlist(title or page["title"], tracks, there=there)
