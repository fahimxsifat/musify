# SPDX-License-Identifier: MIT
"""The music catalogue: search, artists, albums, playlists, radio.

It asks YouTube Music for the same pages its website shows, to a visitor or to
a listener who connected an account, and turns them into small plain
dictionaries for the interface.
Nothing here fetches audio: songs are played by YouTube's own embedded player.
"""

import base64
import collections
import contextlib
import datetime
import difflib
import functools
import itertools
import json
import re
import threading
import time
import unicodedata
import urllib.parse
import zlib
from concurrent.futures import ThreadPoolExecutor

import requests
import requests.adapters

from . import lines, watch, web
from .jsonpages import find, find_all, text_of
from .lines import ALBUM_KINDS, how_many, is_count, only_number, page_type, parse_duration, parse_length, people_in, read_line, without_kind
from .words import tr

BASE = "https://music.youtube.com"
YOUTUBE = "https://www.youtube.com"

SEARCH_KINDS = {
    "songs": "EgWKAQIIAWoKEAkQBRAKEAMQBA%3D%3D",
    "videos": "EgWKAQIQAWoKEAkQChAFEAMQBA%3D%3D",
    "albums": "EgWKAQIYAWoKEAkQChAFEAMQBA%3D%3D",
    "artists": "EgWKAQIgAWoKEAkQChAFEAMQBA%3D%3D",
    "playlists": "EgeKAQQoAEABagoQAxAEEAoQCRAF",
    "podcasts": "EgWKAQJQAWoQEBEQEBAEEAMQBRAKEAkQFQ%3D%3D",
    "episodes": "EgWKAQJIAWoQEBEQEBAEEAMQBRAKEAkQFQ%3D%3D",
}
MUSIC = ("songs", "videos", "albums", "artists", "playlists")

EPISODE = "MUSIC_VIDEO_TYPE_PODCAST_EPISODE"


class CatalogueError(Exception):
    """The catalogue could not be reached, or answered with something unusable."""


class Unreachable(CatalogueError):
    """It couldn't be reached, or doesn't want to answer now. Later it may."""


class Refused(CatalogueError):
    """It was reached, but it doesn't do this."""


class SignedOut(CatalogueError):
    """It belongs to a listener, and YouTube Music doesn't know which one is asking."""

    def __init__(self):
        super().__init__(tr("YouTube Music doesn't know you any more. Connect it again under Preferences, Accounts."))


# ---------------------------------------------------------------- transport


def youtube_code(language):
    """What YouTube calls a language."""
    return {"he": "iw", "zh": "zh-CN"}.get(language, language)


def accepting(language):
    return {"Accept-Language": "en-US,en;q=0.9" if language == "en" else f"{language},en;q=0.5"}


class HttpTransport:
    """Sends catalogue calls over HTTPS, reusing connections. The answers are in `language`."""

    TRIES = 3
    SIGNATURES = 2  # that are shown one after the other

    def __init__(self, region="", language="en", session=None, pause=0.6):
        self.region = region
        self.language = language
        self.visitor = None
        self.pause = pause
        self.account = None  # whoever has `signature` and `refuse`, see youtube.py
        self.session = session or self._new_session()

    @staticmethod
    def _new_session():
        session = web.Session()
        session.mount("https://", requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=16))
        session.headers.update({
            "Origin": BASE,
            "Referer": BASE + "/",
        })
        return session

    def in_english(self):
        """The same, for names as the rest of the world knows them."""
        return functools.partial(self, language="en")

    def __call__(self, endpoint, body, continuation=None, language=None):
        """Asks as the listener if there is an account, or else as a visitor."""
        if endpoint == "watch":
            return self._watch({**body, **({"continuation": continuation} if continuation else {})})
        try:
            return self.as_listener(endpoint, body, continuation, language)
        except SignedOut:
            return self._music(endpoint, body, continuation, language=language)

    def as_listener(self, endpoint, body, continuation=None, language=None):
        """The same, but never as a visitor."""
        for _ in range(self.SIGNATURES):
            signature = self.account and self.account.signature()
            if not signature:
                break
            with contextlib.suppress(SignedOut):
                return self.as_somebody(signature, endpoint, body, continuation, language)
            self.account.refuse(signature)
        raise SignedOut

    def as_somebody(self, signature, endpoint, body, continuation=None, language=None):
        data = self._music(endpoint, body, continuation, signature, language)
        if knows_the_listener(data) is False:
            raise SignedOut
        return data

    def _client(self, name, version, language):
        """What YouTube is told about whoever asks."""
        return {"clientName": name, "clientVersion": time.strftime(version, time.gmtime()), "hl": youtube_code(language), **({"gl": self.region} if self.region else {})}

    def _music(self, endpoint, body, continuation, signature=None, language=None):
        language = language or self.language
        client = self._client("WEB_REMIX", "1.%Y%m%d.01.00", language)
        if self.visitor:
            client["visitorData"] = self.visitor
        params = {"prettyPrint": "false"}
        if continuation:
            params.update(ctoken=continuation, continuation=continuation, type="next")
        data = self._post(f"{BASE}/youtubei/v1/{endpoint}", params, {"context": {"client": client}, **body}, {**accepting(language), **(signature or {})})
        self.visitor = self.visitor or data.get("responseContext", {}).get("visitorData")
        return data

    def _watch(self, body):
        """YouTube's own page about a video, in the language in which watch.py reads it. Or what follows further down: what people write."""
        language = self.language if "continuation" in body else "en"
        client = self._client("WEB", "2.%Y%m%d.01.00", language)
        return self._post(f"{YOUTUBE}/youtubei/v1/next", {"prettyPrint": "false"}, {"context": {"client": client}, **body}, {**accepting(language), "Origin": YOUTUBE, "Referer": YOUTUBE + "/"})

    def _post(self, address, params, body, headers):
        problem = None
        for attempt in range(self.TRIES):
            if attempt:
                time.sleep(self.pause * attempt)
            try:
                answer = self.session.post(address, params=params, json=body, headers=headers, timeout=(8, 20))
            except (requests.RequestException, OSError) as error:
                problem = Unreachable(tr("Can't reach YouTube Music"))
                problem.__cause__ = error
                continue
            if answer.status_code == 429 or answer.status_code >= 500:
                problem = Unreachable(tr("YouTube Music is busy (error {number})", number=answer.status_code))
                continue
            if answer.status_code == 403:
                raise Unreachable(tr("YouTube Music doesn't want to answer right now. Try again in a few minutes. If you use a VPN, that may be why."))
            if answer.status_code == 401 and "Authorization" in headers:
                raise SignedOut
            if answer.status_code != 200:
                raise Refused(tr("YouTube Music answered with error {number}", number=answer.status_code))
            try:
                return answer.json()
            except ValueError as error:
                raise CatalogueError(tr("YouTube Music sent an unreadable answer")) from error
        raise problem


# ------------------------------------------------------------- small helpers


def knows_the_listener(data):
    """Whether an answer is for somebody YouTube Music knows, or for a visitor. None when it doesn't say."""
    said = {one.get("value") for params in find_all(data.get("responseContext"), "params") for one in params if one.get("key") == "logged_in"}
    return "0" not in said if said else None


NEW_FOR = 14  # days
NEW_OF_EACH = 3  # episodes of one podcast among the new ones
FURTHER_PARTS = 5  # of a long podcast, to find an episode in it
IN_SHORT = 400  # letters about an episode; lists show two lines of them


def sized_thumb(url, size):
    """Google's image hosts resize on request; other hosts are left alone."""
    if not url or "ytimg.com" in url:
        return url
    return re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", url)


def best_thumb(node):
    thumbs = find(node, "thumbnails") or find(node, "sources") or []
    if not thumbs:
        return None
    url = max(thumbs, key=lambda t: t.get("width", 0)).get("url")
    if url and url.startswith("//"):
        url = "https:" + url
    return sized_thumb(url, 544)


def is_explicit(node):
    return any(b.get("musicInlineBadgeRenderer", {}).get("icon", {}).get("iconType") == "MUSIC_EXPLICIT_BADGE"
               for b in (node.get("badges") or node.get("subtitleBadges") or []))


# ------------------------------------------------------------- item parsers


def make_track(video_id, title, info, thumb, explicit=False, video_type=""):
    """A podcast stands in the place of the artist of its episodes. What is on an artist's own channel is a song, whatever else it is called."""
    kind = "episode" if video_type == EPISODE else "video" if video_type and not video_type.endswith("_ATV") and not info["topic"] else "song"
    return {
        "type": "track",
        "id": video_id,
        "title": title,
        "artists": info["artists"],
        "album": info["album"],
        "thumb": thumb,
        "duration": info["duration"],
        "explicit": explicit,
        "kind": kind,
        "plays": only_number(info["count"]),
        **({"published": info["published"]} if kind == "episode" else {}),
    }


def make_collection(endpoint, title, info, thumb, explicit=False, subtitle=""):
    browse_id = endpoint.get("browseId", "")
    kind = page_type(endpoint)
    if kind == "ALBUM" or browse_id.startswith("MPREb_"):
        return {
            "type": "album", "id": browse_id, "title": title, "artists": info["artists"],
            "year": info["year"], "thumb": thumb, "explicit": explicit,
            "kind": info["kind"] if info["kind"] in ALBUM_KINDS else "Album",
        }
    if kind == "ARTIST" or (kind == "" and browse_id.startswith("UC")):
        return {"type": "artist", "id": browse_id, "title": title, "thumb": thumb,
                "subtitle": info["count"] or ""}
    if kind == "PLAYLIST" or browse_id.startswith("VL"):
        return {
            "type": "playlist", "id": browse_id.removeprefix("VL"), "title": title, "thumb": thumb,
            "author": ", ".join(a["name"] for a in info["artists"]),
            "subtitle": without_kind(subtitle),
        }
    if kind == "PODCAST_SHOW_DETAIL_PAGE" or browse_id.startswith("MPSP"):
        return {"type": "podcast", "id": browse_id, "title": title, "artists": info["artists"], "thumb": thumb}
    if browse_id.startswith("MPED"):
        return make_track(browse_id.removeprefix("MPED"), title, info, thumb, explicit, EPISODE)
    return None  # profiles and other things that can't be played


def parse_row(row):
    """A list row (musicResponsiveListItemRenderer): a song, or a link to a page."""
    columns = [c.get("musicResponsiveListItemFlexColumnRenderer", {}).get("text", {})
               for c in row.get("flexColumns", [])]
    if not columns:
        return None
    title = text_of(columns[0]).strip()
    thumb = best_thumb(row.get("thumbnail", {}))
    grey = []
    for column in columns[1:]:
        if column.get("runs"):
            grey += [{"text": " • "}] if grey else []
            grey += column["runs"]
    info = read_line(grey)
    endpoint = row.get("navigationEndpoint", {}).get("browseEndpoint")
    if endpoint:
        return make_collection(endpoint, title, info, thumb, is_explicit(row),
                               text_of(columns[1]) if len(columns) > 1 else "")
    watch = find(columns[0], "watchEndpoint") or {}
    video_id = row.get("playlistItemData", {}).get("videoId") or watch.get("videoId")
    if not video_id or not title:
        return None
    for column in row.get("fixedColumns", []):
        text = text_of(column.get("musicResponsiveListItemFixedColumnRenderer", {}).get("text"))
        info["duration"] = parse_duration(text) or info["duration"]
    video_type = EPISODE if page_type(columns[0]) == "NON_MUSIC_AUDIO_TRACK_PAGE" else find(watch, "musicVideoType", "")
    # A plain third column with no link is the album's name on some pages.
    if info["album"] is None and len(columns) > 2:
        last = text_of(columns[-1]).strip()
        if last and not is_count(last) and parse_duration(last) is None:
            info["album"] = {"name": last, "id": find(columns[-1], "browseId")}
    track = make_track(video_id, title, info, thumb, is_explicit(row), video_type)
    if row.get("index"):  # on the page of an album
        if info["topic"] and not any(artist["id"] for artist in track["artists"]):
            track["artists"] = []  # it is the artist of the album
        track["number"] = int(re.sub(r"\D", "", text_of(row["index"])) or 0) or None
    return track


def parse_card(card):
    """A square or wide card (musicTwoRowItemRenderer)."""
    title = text_of(card.get("title")).strip()
    thumb = best_thumb(card.get("thumbnailRenderer", {}))
    subtitle = card.get("subtitle", {})
    info = read_line(subtitle.get("runs", []))
    target = card.get("navigationEndpoint", {})
    if "watchEndpoint" in target:
        watch = target["watchEndpoint"]
        if not watch.get("videoId"):
            return None
        return make_track(watch["videoId"], title, info, thumb, is_explicit(card),
                          find(watch, "musicVideoType", "MUSIC_VIDEO_TYPE_OMV"))
    if "watchPlaylistEndpoint" in target:
        return {"type": "playlist", "id": target["watchPlaylistEndpoint"]["playlistId"], "title": title,
                "thumb": thumb, "author": "", "subtitle": text_of(subtitle)}
    if "browseEndpoint" in target:
        return make_collection(target["browseEndpoint"], title, info, thumb, is_explicit(card), text_of(subtitle))
    return None


def parse_top_card(card):
    """The highlighted result at the top of a search."""
    title_run = (card.get("title", {}).get("runs") or [{}])[0]
    target = title_run.get("navigationEndpoint") or card.get("onTap") or {}
    info = read_line(card.get("subtitle", {}).get("runs", []))
    thumb = best_thumb(card.get("thumbnail", {}))
    title = text_of(card.get("title")).strip()
    if "watchEndpoint" in target:
        watch = target["watchEndpoint"]
        return make_track(watch["videoId"], title, info, thumb, is_explicit(card), find(watch, "musicVideoType", ""))
    if "browseEndpoint" in target:
        return make_collection(target["browseEndpoint"], title, info, thumb, is_explicit(card),
                               text_of(card.get("subtitle")))
    return None


def parse_panel_track(row):
    """A song in a radio queue (playlistPanelVideoRenderer)."""
    if not row.get("videoId"):
        return None
    info = read_line(row.get("longBylineText", {}).get("runs", []))
    info["duration"] = parse_duration(text_of(row.get("lengthText"))) or info["duration"]
    return make_track(row["videoId"], text_of(row.get("title")).strip(), info, best_thumb(row.get("thumbnail", {})),
                      is_explicit(row), find(row.get("navigationEndpoint", {}), "musicVideoType", ""))


def in_short(text):
    """The beginning of a text, on one line."""
    words = " ".join(text.split())
    return words if len(words) <= IN_SHORT else words[:IN_SHORT - 1].rsplit(" ", 1)[0] + "…"


def parse_episode(row):
    """An episode on the page of its podcast or on a shelf (musicMultiRowListItemRenderer)."""
    watch = find(row.get("onTap", {}), "watchEndpoint") or {}
    title = text_of(row.get("title")).strip()
    if not watch.get("videoId") or not title:
        return None
    info = {**read_line(row.get("subtitle", {}).get("runs", [])), "artists": people_in(row.get("secondTitle", {}).get("runs", [])),
            "duration": parse_length(text_of(find(row.get("playbackProgress", {}), "durationText")))}
    return {**make_track(watch["videoId"], title, info, best_thumb(row.get("thumbnail", {})), is_explicit(row), EPISODE), "description": in_short(text_of(row.get("description")))}


def parse_items(contents):
    items = []
    for entry in contents:
        if "musicResponsiveListItemRenderer" in entry:
            item = parse_row(entry["musicResponsiveListItemRenderer"])
        elif "musicTwoRowItemRenderer" in entry:
            item = parse_card(entry["musicTwoRowItemRenderer"])
        elif "musicMultiRowListItemRenderer" in entry:
            item = parse_episode(entry["musicMultiRowListItemRenderer"])
        else:
            item = None
        if item:
            items.append(item)
    return items


def is_talk(item):
    return item["type"] == "podcast" or item.get("kind") == "episode"


PODCASTS = 12  # the start page's number for them; the moods have others


def chosen_mood(params):
    """The number of the mood that these parameters turn on. They name every mood there is, and whether it is on."""
    try:
        said = base64.urlsafe_b64decode(urllib.parse.unquote(params) + "==")
    except ValueError:
        return None
    on = said.find(b"\x10\x03")
    return said[on - 1] if on > 0 else None


SHELVES = ("musicCarouselShelfRenderer", "musicShelfRenderer", "gridRenderer", "musicPlaylistShelfRenderer")


def parse_section(entry):
    for name in SHELVES:
        if name not in entry:
            continue
        shelf = entry[name]
        header = shelf.get("header", {})
        basic = next((v for v in header.values() if isinstance(v, dict)), {}) if isinstance(header, dict) else {}
        title = text_of(shelf.get("title")) or text_of(basic.get("title"))
        items = parse_items(shelf.get("contents") or shelf.get("items") or [])
        if not items:
            return None
        more = find(basic.get("moreContentButton", {}), "browseEndpoint") or find(shelf.get("title", {}), "browseEndpoint")
        return {
            "title": title.strip(),
            "strap": text_of(basic.get("strapline")).strip(),
            "layout": "tracks" if all(i["type"] == "track" and i["kind"] != "video" for i in items) else "cards",
            "items": items,
            "more": {"browseId": more["browseId"], "params": more.get("params")} if more else None,
        }
    return None


def next_token(node):
    """The token for the following page, in either of the two forms in use."""
    command = find(node, "continuationCommand")
    if command and command.get("token"):
        return command["token"]
    data = find(node, "nextContinuationData") or find(node, "nextRadioContinuationData")
    return data.get("continuation") if data else None


# ------------------------------------------------------------- matching songs

NOISE = re.compile(
    r"\s*[\(\[][^)\]]*\b(official|video|audio|lyrics?|lyric|visuali[sz]er|hd|hq|4k|mv|m/v|explicit|clean|remaster(ed)?|"
    r"feat\.?|ft\.?|with)\b[^)\]]*[\)\]]|\s+(feat\.?|ft\.?)\s.+$|\s*[|/]\s*official.*$|"
    r"\s+-\s+(\d{4}\s+)?(digital(ly)?\s+)?remaster(ed)?(\s+version)?(\s+\d{4})?\s*$",
    re.IGNORECASE,
)


def clean_title(title):
    """The song's own name, without "(Official Video)", "[Lyrics]" or "feat. …"."""
    cleaned = NOISE.sub("", title or "").strip(" -–|")
    return cleaned or (title or "").strip()


EDITS = re.compile(r"\s*[\(\[](radio edit|radio version|album version|single version|single edit|original mix|original version)[\)\]]", re.IGNORECASE)
OTHER_RECORDINGS = re.compile(
    r"\b(live|remix|cover|karaoke|acoustic|instrumental|demo|unplugged|reverb|slowed|sped up|nightcore|medley|mashup|reaction|tutorial|parody|8d)\b")
SAME_LENGTH = 3  # seconds between two uploads of one recording
SONGS_AT_ONCE = 50


def names_in(track):
    return [artist["name"].casefold() for artist in track.get("artists") or []]


def same_title(track, candidate):
    """Whether two uploads seem to have the same song, and neither is a remix or a concert that the other one isn't."""
    titles = []
    for item in (track, candidate):
        title = EDITS.sub("", clean_title(item["title"])).casefold()
        for prefix in (name + sep for name in names_in(track) + names_in(candidate) for sep in (" - ", " – ", ": ")):  # uploads are often called "Artist - Title"
            title = title.removeprefix(prefix)
        titles.append(title)
    kinds = [set(OTHER_RECORDINGS.findall(item["title"].casefold())) for item in (track, candidate)]
    return kinds[0] == kinds[1] and difflib.SequenceMatcher(None, *titles).ratio() >= 0.8


def same_song(track, candidate, tolerance=12):
    if not same_title(track, candidate):
        return False
    return not (track.get("duration") and candidate.get("duration")) or abs(track["duration"] - candidate["duration"]) <= tolerance


def same_artist(track, candidate):
    """Whether they have an artist in common. A video that a fan uploaded only has the artist in its title."""
    def within(name, text):
        return re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text)

    pages = [{artist.get("id") for artist in one.get("artists") or []} - {None} for one in (track, candidate)]
    if pages[0] & pages[1]:
        return True
    offered = names_in(candidate)
    if any(within(one, other) or within(other, one) for one in names_in(track) for other in offered):
        return True
    return track.get("kind") == "video" and clean_title(track["title"]).casefold().startswith(tuple(name + sep for name in offered for sep in (" - ", " – ")))


LETTERS = {  # in which the names of artists may be written; Chinese and Japanese songs share theirs
    "CJK": "CJK", "HIRAGANA": "CJK", "KATAKANA": "CJK", "KATAKANA-HIRAGANA": "CJK", "IDEOGRAPHIC": "CJK",
    **{name: name for name in ("HANGUL", "CYRILLIC", "THAI", "DEVANAGARI", "ARABIC", "HEBREW")},
}


def letters_of(text):
    """Which letters there are besides those of English."""
    return {LETTERS[kind] for letter in unicodedata.normalize("NFKC", text) for kind in [unicodedata.name(letter, "?").split()[0]] if kind in LETTERS}


# ------------------------------------------------------------- the catalogue


class Catalogue:
    def __init__(self, transport=None, workers=8):
        self._call = transport or HttpTransport()
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="catalogue")
        self._cache = {}
        self._names = {}  # of artists that others know by another one: page → the likeliest name, and the English one
        self._era = 0  # counts how often everything was forgotten
        self._lock = threading.Lock()

    @property
    def transport(self):
        return self._call

    @functools.cached_property
    def english(self):
        """The same catalogue with the names that the rest of the world knows, for whatever is compared with what others say. If Musify
        speaks English, that is this one."""
        return self if getattr(self._call, "language", "en") == "en" else Catalogue(self._call.in_english())

    def forget(self):
        """Drops remembered pages, for example after the region changes."""
        with self._lock:
            self._cache.clear()
            self._names.clear()
            self._era += 1
        if self.english is not self:
            self.english.forget()

    def _ask(self, endpoint, body, continuation=None, keep=600):
        return self._remember((endpoint, repr(sorted(body.items())), continuation), keep, lambda: self._call(endpoint, body, continuation))

    def _remember(self, key, keep, make):
        """What `make` gives, or gave less than `keep` seconds ago. It is kept packed, for forty times less memory."""
        with self._lock:
            until, packed = self._cache.get(key, (0, None))
            era = self._era
        if until > time.monotonic():
            return json.loads(zlib.decompress(packed))
        made = make()
        packed = zlib.compress(json.dumps(made).encode(), 1)
        with self._lock:
            if era != self._era:
                return made
            if len(self._cache) > 80:
                for old in sorted(self._cache, key=lambda k: self._cache[k][0])[:30]:
                    del self._cache[old]
            self._cache[key] = (time.monotonic() + keep, packed)
        return made

    def _forget(self, endpoint, body, continuation=None):
        with self._lock:
            self._cache.pop((endpoint, repr(sorted(body.items())), continuation), None)

    # ---- search

    def search_kind(self, query, kind, continuation=None):
        if kind not in SEARCH_KINDS:
            raise ValueError(f"unknown kind of search: {kind}")
        if continuation:
            data = self._ask("search", {}, continuation)
        else:
            data = self._ask("search", {"query": query, "params": SEARCH_KINDS[kind]})
        shelf = find(data, "musicShelfContinuation") or find(data, "musicShelfRenderer") or {}
        wanted = {"songs": "track", "videos": "track", "episodes": "track"}.get(kind, kind.rstrip("s"))
        items = [i for i in parse_items(shelf.get("contents", [])) if i["type"] == wanted]
        return {"items": items, "next": next_token(shelf)}

    def search(self, query):
        """Everything about a query at once: the best match, then each kind. Podcasts only if they are among the first results."""
        def attempt(work):
            try:
                return work(), None
            except CatalogueError as error:
                return None, error

        jobs = {kind: self._pool.submit(attempt, lambda k=kind: self.search_kind(query, k)["items"])
                for kind in MUSIC}
        jobs["top"] = self._pool.submit(attempt, lambda: self._ask("search", {"query": query}))
        done = {name: job.result() for name, job in jobs.items()}
        errors = [error for _, error in done.values() if error]
        if len(errors) == len(done):
            raise errors[0]
        result = {kind: done[kind][0] or [] for kind in MUSIC}
        page = done["top"][0] or {}
        first = self._all_in(page)
        result["top"] = self._best_match(query, page, first, result)
        result["podcasts"] = [item for item in first if item["type"] == "podcast"]
        result["episodes"] = [item for item in first if item.get("kind") == "episode"]
        return result

    @staticmethod
    def _all_in(page):
        """Whatever is on the first page of a search for everything."""
        items = [parse_top_card(card) for card in find_all(page, "musicCardShelfRenderer")] + [parse_row(row) for row in find_all(page, "musicResponsiveListItemRenderer")]
        return [item for item in items if item]

    @staticmethod
    def _best_match(query, page, first, result):
        card = find(page, "musicCardShelfRenderer")
        top = parse_top_card(card) if card else None
        if top:
            return top
        if first and (first[0]["type"] == "podcast" or first[0].get("kind") == "episode"):
            return first[0]
        wanted = query.casefold().strip()
        for artist in result["artists"][:3]:
            if artist["title"].casefold() == wanted:
                return artist
        return next((result[k][0] for k in ("songs", "artists", "albums", "playlists", "videos") if result[k]), None)

    def suggestions(self, text):
        data = self._ask("music/get_search_suggestions", {"input": text})
        queries = [text_of(s.get("suggestion")).strip() for s in find_all(data, "searchSuggestionRenderer")]
        items = [parse_row(r) for r in find_all(data, "musicResponsiveListItemRenderer")]
        return {"queries": [q for q in queries if q], "items": [i for i in items if i]}

    # ---- front pages

    def _sections(self, data, only_music=False):
        holder = find(data, "sectionListContinuation") or find(data, "sectionListRenderer") or {}
        sections = [parse_section(entry) for entry in holder.get("contents", [])]
        token = next((next_token(c) for c in holder.get("continuations", [])), None)
        return {"sections": [s for s in sections if s and not (only_music and any(map(is_talk, s["items"])))], "next": token}

    def home(self, continuation=None, mood=None):
        """The start page, or what it shows for a mood. Its beginning says which moods there are."""
        if continuation:
            return self._sections(self._ask("browse", {}, continuation), only_music=True)
        data = self._ask("browse", {"browseId": "FEmusic_home", **({"params": mood} if mood else {})})
        page = self._sections(data, only_music=True)
        if mood and not page["sections"]:
            raise CatalogueError(tr("YouTube Music can't show this list right now"))
        moods = [{"title": text_of(chip.get("text")), "params": find(chip.get("navigationEndpoint"), "params")} for chip in find_all(data, "chipCloudChipRenderer")]
        return {**page, "moods": [one for one in moods if one["params"] and chosen_mood(one["params"]) != PODCASTS]}

    def charts(self):
        country = getattr(self._call, "region", "")
        chosen = {"formData": {"selectedValues": [country]}} if country else {}
        return self._sections(self._ask("browse", {"browseId": "FEmusic_charts", **chosen}), only_music=True)

    def new_releases(self):
        return self._sections(self._ask("browse", {"browseId": "FEmusic_new_releases"}))

    def moods(self):
        data = self._ask("browse", {"browseId": "FEmusic_moods_and_genres"}, keep=86400)
        groups = []
        for grid in find_all(data, "gridRenderer"):
            items = []
            for button in find_all(grid.get("items", []), "musicNavigationButtonRenderer"):
                colour = int(find(button, "leftStripeColor", 0x777777)) & 0xFFFFFF  # opacity comes before the colour
                items.append({"title": text_of(button.get("buttonText")), "params": find(button, "params"), "color": f"#{colour:06x}"})
            groups.append({"title": text_of(find(grid.get("header", {}), "title")), "items": items})
        return groups

    def mood(self, params):
        return self.more("FEmusic_moods_and_genres_category", params)

    def more(self, browse_id, params=None):
        """The page behind a section's "Show all"."""
        body = {"browseId": browse_id}
        if params:
            body["params"] = params
        data = self._ask("browse", body)
        page = self._sections(data)
        if not page["sections"] and find(data, "messageRenderer"):
            # YouTube Music itself fails on some of the longest lists. Trying again later may help.
            self._forget("browse", body)
            raise CatalogueError(tr("YouTube Music can't show this list right now"))
        page["title"] = text_of(find(data.get("header", {}), "title"))
        if len(page["sections"]) == 1:
            page["next"] = page["next"] or next_token(find(data, "gridRenderer") or find(data, "musicPlaylistShelfRenderer") or {})
        return page

    def more_rest(self, token):
        """The next part of a page that is one long list."""
        data = self._ask("browse", {}, token)
        part = find(data, "gridContinuation") or find(data, "musicPlaylistShelfContinuation") or find(data, "appendContinuationItemsAction") or {}
        return {"items": parse_items(part.get("items") or part.get("contents") or part.get("continuationItems") or []), "next": next_token(part)}

    # ---- pages about one thing

    def artist(self, channel_id):
        data = self._ask("browse", {"browseId": channel_id})
        header = (find(data, "musicImmersiveHeaderRenderer") or find(data, "musicVisualHeaderRenderer")
                  or find(data.get("header", {}), "musicHeaderRenderer"))
        if not header:
            raise CatalogueError(tr("That artist page isn't available"))
        name = text_of(header.get("title"))
        me = [{"name": name, "id": channel_id}]
        page = {
            "type": "artist", "id": channel_id, "title": name, "thumb": best_thumb(header.get("thumbnail", {})),
            "listeners": text_of(header.get("monthlyListenerCount")),
            "description": text_of(header.get("description")),
            "songs": [], "songsPlaylist": None, "sections": [],
        }
        for section in self._sections(data)["sections"]:
            for item in section["items"]:
                if "artists" in item and not item["artists"]:
                    item["artists"] = me
            if section["layout"] == "tracks" and not page["songs"] and not any(map(is_talk, section["items"])):
                page["songs"] = section["items"]
                if section["more"]:
                    page["songsPlaylist"] = section["more"]["browseId"].removeprefix("VL")
            else:
                page["sections"].append(section)
        return page

    def album(self, album_id):
        data = self._ask("browse", {"browseId": album_id})
        header = find(data, "musicResponsiveHeaderRenderer")
        if not header:
            raise CatalogueError(tr("That album isn't available"))
        info = read_line(header.get("subtitle", {}).get("runs", []))
        artists = people_in((header.get("straplineTextOne") or {}).get("runs", []))
        title, thumb = text_of(header.get("title")), best_thumb(header.get("thumbnail", {}))
        play = find(header.get("buttons", []), "playNavigationEndpoint") or {}
        page = {
            "type": "album", "id": album_id, "title": title, "artists": artists, "year": info["year"],
            "kind": info["kind"] if info["kind"] in ALBUM_KINDS else "Album", "thumb": thumb,
            "explicit": is_explicit(header), "description": text_of(find(header, "description")),
            "playlistId": find(play, "playlistId"), "tracks": [], "sections": [],
        }
        if isinstance(find(header, "description"), dict) and not page["description"]:
            page["description"] = text_of(find(header["description"], "description"))
        for section in self._sections(data)["sections"]:
            if section["items"][0]["type"] == "track" and not page["tracks"] and not section["title"]:
                page["tracks"] = section["items"]
            else:
                page["sections"].append(section)
        known = {artist["name"]: artist for artist in artists}  # the songs have no link to them now and then
        for position, track in enumerate(page["tracks"], 1):
            track["album"] = {"name": title, "id": album_id}
            track["thumb"] = thumb
            track["artists"] = [artist if artist["id"] else known.get(artist["name"], artist) for artist in track["artists"]] or artists
            track["number"] = track.get("number") or position
        self._use_studio_audio(page)
        return page

    def _use_studio_audio(self, page):
        """Album pages may list music videos; swap in the album's own recordings."""
        if not page["playlistId"] or all(t["kind"] == "song" for t in page["tracks"]):
            return
        try:
            data = self._ask("browse", {"browseId": "VL" + page["playlistId"]})
        except CatalogueError:
            return
        shelf = find(data, "musicPlaylistShelfRenderer") or {}
        studio, _ = self._playlist_part(shelf.get("contents", []))
        for track, recording in zip(page["tracks"], studio):
            if recording["kind"] == "song" and recording["title"] == track["title"]:
                track["id"], track["kind"] = recording["id"], "song"
                track["duration"] = recording["duration"] or track["duration"]

    def playlist(self, playlist_id):
        data = self._ask("browse", {"browseId": "VL" + playlist_id})
        header = find(data, "musicResponsiveHeaderRenderer") or find(data, "musicDetailHeaderRenderer")
        shelf = find(data, "musicPlaylistShelfRenderer") or find(data, "musicShelfRenderer")
        show = "MPSP" + playlist_id
        if not header and show in find_all(shelf or {}, "browseId"):
            return self.podcast(show)
        if not header or shelf is None:
            raise CatalogueError(tr("That playlist isn't available"))
        details = text_of(header.get("secondSubtitle"))
        tracks, token = self._playlist_part(shelf.get("contents", []))
        author = text_of(find(header.get("facepile", {}), "text")) or text_of(header.get("straplineTextOne"))
        return {
            "type": "playlist", "id": playlist_id, "title": text_of(header.get("title")),
            "author": author, "thumb": best_thumb(header.get("thumbnail", {})),
            "description": text_of(find(header.get("description", {}), "description") or header.get("description")),
            "count": how_many(details) or len(tracks),
            "details": details, "tracks": tracks, "next": token,
        }

    def playlist_more(self, token):
        data = self._ask("browse", {"continuation": token})
        items = [entry for part in find_all(data, "continuationItems") for entry in part]
        tracks, following = self._playlist_part(items)
        return {"tracks": tracks, "next": following}

    @staticmethod
    def _playlist_part(contents):
        tracks = [i for i in parse_items(contents) if i["type"] == "track"]
        return tracks, next_token([c for c in contents if "continuationItemRenderer" in c])

    # ---- podcasts; these pages are large too, so only what was read in them is kept

    def podcasts(self):
        """What is popular, and something of every kind."""
        return self._remember("podcasts", 3600, lambda: self._sections(self._call("browse", {"browseId": "FEmusic_non_music_audio"})))

    def podcast(self, show_id):
        return self._remember(("podcast", show_id), 600, lambda: self._read_podcast(show_id))

    def _read_podcast(self, show_id):
        data = self._call("browse", {"browseId": show_id})
        header, shelf = find(data, "musicResponsiveHeaderRenderer"), find(data, "musicShelfRenderer")
        if not header or shelf is None:
            raise CatalogueError(tr("That podcast isn't available"))
        title = text_of(header.get("title")).strip()
        return {
            "type": "podcast", "id": show_id, "title": title, "artists": people_in((header.get("straplineTextOne") or {}).get("runs", [])),
            "thumb": best_thumb(header.get("thumbnail", {})), "description": text_of(find(header.get("description", {}), "description")),
            **self._episodes(shelf, {"name": title, "id": show_id}),
        }

    def podcast_more(self, token, show):
        return self._remember(("podcast", token), 600, lambda: self._episodes(find(self._call("browse", {}, token), "musicShelfContinuation") or {}, show))

    @staticmethod
    def _episodes(shelf, show):
        episodes = [{**item, "artists": [show]} for item in parse_items(shelf.get("contents", [])) if item.get("kind") == "episode"]
        return {"episodes": episodes, "next": next_token(shelf.get("continuations", []))}

    def episodes_after(self, track):
        """The newer episodes of the same podcast, in the order they came out."""
        show = next((artist["id"] for artist in track["artists"] if (artist["id"] or "").startswith("MPSP")), None)
        if not show:
            return []
        part = self.podcast(show)
        by = {"name": part["title"], "id": show}
        episodes = part["episodes"]
        backwards = bool(episodes) and (episodes[0]["published"] or "") > (episodes[-1]["published"] or "")
        for _ in range(FURTHER_PARTS):
            place = next((i for i, episode in enumerate(episodes) if episode["id"] == track["id"]), None)
            found = place is not None and (backwards or place + 1 < len(episodes))
            if found or not part["next"]:
                break
            part = self.podcast_more(part["next"], by)
            episodes = episodes + part["episodes"]
        else:
            return []
        if place is None:
            return []
        return episodes[:place][::-1] if backwards else episodes[place + 1:]

    def new_episodes(self, shows, heard=()):
        """What came out lately in these podcasts, the newest first, and not too much of any one of them."""
        def look(show):
            try:
                return self.podcast(show)["episodes"], None
            except CatalogueError as error:
                return [], error
        found = list(self._pool.map(look, shows))
        if found and all(error for _, error in found):
            raise found[0][1]
        since = (lines.today() - datetime.timedelta(days=NEW_FOR)).isoformat()
        new = ([episode for episode in episodes if (episode["published"] or "") >= since and episode["id"] not in heard][:NEW_OF_EACH] for episodes, _ in found)
        return sorted(itertools.chain(*new), key=lambda episode: episode["published"], reverse=True)

    # ---- one song

    def song(self, video_id):
        """A song, a video or an episode by its number, and the name of the page with what goes with it."""
        data = self._ask("next", {"videoId": video_id, "isAudioOnly": True})
        rows = (parse_panel_track(row) for row in find_all(data, "playlistPanelVideoRenderer") if row.get("videoId") == video_id)
        track = next((track for track in rows if track), None)
        if not track:
            raise CatalogueError(tr("That song isn't available"))
        pages = (page for page in find_all(data, "browseId") if page.startswith(("MPTR", "MPPR")))  # of songs and of episodes
        return {"track": track, "related": next(pages, None)}

    def songs(self, video_ids):
        """Songs by their numbers, without those that are gone."""
        wanted = list(dict.fromkeys(video_ids))
        parts = [wanted[start:start + SONGS_AT_ONCE] for start in range(0, len(wanted), SONGS_AT_ONCE)]
        found = {track["id"]: track for part in parts for track in self._songs_of(part)}
        return [found[video_id] for video_id in video_ids if video_id in found]

    def _songs_of(self, part):
        """If one of them is gone, YouTube Music answers about none. Halving the list finds it."""
        try:
            data = self._ask("music/get_queue", {"videoIds": part}, keep=60)
        except Refused:
            half = len(part) // 2
            return [*self._songs_of(part[:half]), *self._songs_of(part[half:])] if half else []
        return [track for track in map(parse_panel_track, find_all(data, "playlistPanelVideoRenderer")) if track]

    def related(self, page):
        """What goes with a song, and a few words about who made it."""
        def read():
            data = self._call("browse", {"browseId": page})
            words = text_of((find(data, "musicDescriptionShelfRenderer") or {}).get("description"))
            return {"sections": self._sections(data)["sections"], "artist": "\n".join(words.splitlines()).strip()}
        return self._remember(("related", page), 600, read)

    # Here too, only what was read is kept.

    def about(self, video_id):
        return self._remember(("about", video_id), 3600, lambda: watch.about(self._call("watch", {"videoId": video_id})))

    def comments(self, token):
        return self._remember(("comments", token), 600, lambda: watch.comments(self._call("watch", {}, token)))

    # ---- radio

    def radio(self, video_id, continuation=None):
        """Songs that go well with one song, starting with the song itself."""
        body = {"videoId": video_id, "playlistId": "RDAMVM" + video_id, "isAudioOnly": True}
        data = self._ask("next", body, continuation, keep=60)
        panel = find(data, "playlistPanelContinuation") or find(data, "playlistPanelRenderer") or {}
        tracks = [parse_panel_track(r) for r in find_all(panel.get("contents", []), "playlistPanelVideoRenderer")]
        return {"tracks": [t for t in tracks if t], "next": next_token(panel.get("continuations", []))}

    def lyrics(self, video_id):
        """The words of a song as YouTube Music shows them, with the name of who they are from."""
        body = {"videoId": video_id, "playlistId": "RDAMVM" + video_id, "isAudioOnly": True}
        pages = [find(tab, "browseId", "") for tab in find_all(self._ask("next", body, keep=60), "tabRenderer")]
        page = next((p for p in pages if p.startswith("MPLYt")), None)
        shelf = find(self._ask("browse", {"browseId": page}), "musicDescriptionShelfRenderer") if page else None
        words = "\n".join(text_of((shelf or {}).get("description")).splitlines()).strip()
        if not words:
            return None
        source = re.split("[:：]", text_of(shelf.get("footer")), maxsplit=1)[-1].strip()  # "Source: LyricFind", in any language
        return {"synced": [], "plain": words, "instrumental": False, "source": source or "YouTube Music"}

    # ---- artists whom others know by other names. YouTube Music writes many in the letters of the listener's language.

    def known_as(self, track):
        """A song with the names by which its artists may be known elsewhere, the likeliest first."""
        artists = track.get("artists") or []
        foreign = {artist["id"]: artist["name"] for artist in artists if (artist["id"] or "").startswith("UC") and letters_of(artist["name"])}
        if self.english is self or track["id"].startswith("local:") or not foreign:
            return [track]
        try:
            names = {page: self._names_of(page, shown) for page, shown in foreign.items()}
        except CatalogueError:
            return [track]
        likeliest, english = ({**track, "artists": [{**artist, "name": names[artist["id"]][which]} if artist["id"] in names else artist for artist in artists]} for which in (0, -1))
        return [likeliest] if likeliest == english else [likeliest, english]

    def _names_of(self, page, shown):
        """The name that an artist goes by, and the English one. Whoever mostly sings in the letters of the name that is shown here has
        it from there. All others only got it from YouTube Music."""
        if page not in self._names:
            artist = self.english.artist(page)
            songs = [song for song in itertools.chain(artist["songs"], *(section["items"] for section in artist["sections"])) if any(by["id"] == page for by in song.get("artists") or [])]
            letters = collections.Counter(kind for song in songs for kind in letters_of(song["title"]))
            own = letters and letters.most_common(1)[0][0] in letters_of(shown)
            self._names[page] = [*([shown] if own else []), artist["title"] or shown]
        return self._names[page]

    def known_abroad(self, artists, songs):
        """Artists, {"id", "title"}, with their English names. `songs` are some of theirs, because one can ask about many at once."""
        foreign = {artist["id"] for artist in artists if artist["id"] and letters_of(artist["title"])}
        if self.english is self or not foreign:
            return artists
        theirs = {by["id"]: song["id"] for song in reversed(songs) for by in song.get("artists") or [] if by["id"] in foreign}
        try:
            names = {by["id"]: by["name"] for song in self.english.songs(list(dict.fromkeys(theirs.values()))) for by in song["artists"]}
        except CatalogueError:
            return artists
        return [{**artist, "title": names.get(artist["id"], artist["title"])} for artist in artists]

    def here(self, tracks):
        """Songs that were found in English, with the names that the listener knows."""
        if self.english is self or not tracks:
            return tracks
        try:
            named = {track["id"]: track for track in self.songs([track["id"] for track in tracks])}
        except CatalogueError:
            return tracks
        return [named.get(track["id"], track) for track in tracks]

    def _in_english(self, find, track):
        """What this finds for a song. The titles of videos have the English names of artists in them."""
        return self.here(find(next(iter(self.english.songs([track["id"]])), track)))

    def counterpart(self, track):
        """The music video of a song, or the song of a video. None when their artist has none."""
        if self.english is not self:
            return next(iter(self._in_english(lambda known: list(filter(None, [self.english.counterpart(known)])), track)), None)
        kinds = ("songs", "song") if track.get("kind") == "video" else ("videos", "video")
        title = clean_title(track["title"])
        query = title if " - " in title else " ".join([title, *(artist["name"] for artist in (track.get("artists") or [])[:1])])
        # What the search for videos finds is not always the same. The one for everything knows the famous ones.
        for look in (lambda: self.search_kind(query, kinds[0])["items"], lambda: self._all_in(self._ask("search", {"query": query}))):
            fitting = [other for other in look() if other["type"] == "track" and other["kind"] == kinds[1] and other["id"] != track["id"] and same_artist(track, other) and same_title(track, other)]
            if fitting:
                return next((other for other in fitting if track.get("duration") and same_song(track, other, SAME_LENGTH)), fitting[0])
        return None

    def alternatives(self, track, limit=4):
        """Other uploads of the same recording, for when one refuses to play."""
        if self.english is not self:
            return self._in_english(lambda known: self.english.alternatives(known, limit), track)
        artist = track["artists"][0]["name"] if track.get("artists") else ""
        query = f"{clean_title(track['title'])} {artist}".strip()
        found = []
        for kind in ("songs", "videos"):
            try:
                found += self.search_kind(query, kind)["items"]
            except CatalogueError:
                continue
        seen, result = {track["id"]}, []
        for candidate in found:
            if candidate["id"] not in seen and same_song(track, candidate):
                seen.add(candidate["id"])
                result.append(candidate)
        return result[:limit]
