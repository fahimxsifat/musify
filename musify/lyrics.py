# SPDX-License-Identifier: MIT
"""Song words from LRCLIB (lrclib.net), a free and open lyrics collection, and the forms that words come in."""

import re

import yaml

from . import web
from .ytmusic import clean_title

SITE = "https://lrclib.net/api/"
TIME = r"(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)"
STAMP, WORD_STAMP = re.compile(rf"\[{TIME}\]"), re.compile(rf"<{TIME}>")
OFFSET = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)  # milliseconds that all lines should come sooner
SAME_RECORDING, NEARLY = 4, 2  # seconds that two lengths may be apart
PAUSE = 5  # seconds without words that are worth a line of their own
READER = getattr(yaml, "CBaseLoader", yaml.BaseLoader)  # it leaves everything text: a song may well say "No"


def seconds(minutes, rest, early=0):
    return max(0, round(int(minutes) * 60 + float(rest.replace(":", ".")) - early, 3))


def with_words(line, words, end=None):
    """Adds when each word starts, as long as the words are those of the line."""
    rest, cut = line["text"], []
    for start, word in words:
        word = word.strip()
        if not word:
            continue
        if not rest.startswith(word):
            return line
        rest = rest[len(word):]
        spaces = len(rest) - len(rest.lstrip())
        cut.append([start, word + rest[:spaces]])
        rest = rest[spaces:]
    if cut and not rest:
        line["words"] = cut
        if end:
            line["end"] = end
    return line


def parse_lrc(text):
    """Turns "[01:02.50] two words" lines into [{"t": 62.5, "text": "two words"}], in time order.

    A line may also say when each word starts, and when the last one ends: "[01:02.50] <01:02.50>two <01:03.10>words<01:04.00>".
    """
    lines, offset = [], OFFSET.search(text or "")
    early = int(offset[1]) / 1000 if offset else 0
    for raw in (text or "").splitlines():
        stamps = STAMP.findall(raw)
        first, *timed = WORD_STAMP.split(STAMP.sub("", raw))
        words = [[seconds(*timed[i:i + 2], early), timed[i + 2]] for i in range(0, len(timed), 3)]
        said = (first + "".join(word for _, word in words)).strip()
        end = words[-1][0] if words and not words[-1][1].strip() else None
        for stamp in stamps:
            lines.append(with_words({"t": seconds(*stamp, early), "text": said}, words if len(stamps) == 1 else [], end))
    return sorted(lines, key=lambda line: line["t"])


def parse_sheet(text):
    """The lines of a "lyricsfile", LRCLIB's newer form, which may know when each word is sung."""
    def moment(part, name):
        return int(part[name]) / 1000
    try:
        return [with_words({"t": moment(line, "start_ms"), "text": line["text"].strip()},
                           [[moment(word, "start_ms"), word["text"]] for word in line.get("words") or []],
                           "end_ms" in line and moment(line, "end_ms"))
                for line in yaml.load(text or "", Loader=READER)["lines"]]
    except (yaml.YAMLError, LookupError, TypeError, ValueError, AttributeError):
        return []


def with_pauses(lines):
    """Puts an empty line wherever nobody sings for a while, and leaves out those that are over at once."""
    whole, silent_from = [], 0
    for line in lines:
        if not line["text"]:
            silent_from = line["t"] if silent_from is None else silent_from
            continue
        if silent_from is not None and line["t"] - silent_from >= PAUSE:
            whole.append({"t": silent_from, "text": ""})
        whole.append(line)
        silent_from = line.get("end")
    return whole + [{"t": silent_from, "text": ""}] if whole and silent_from is not None else whole


def own_words(text):
    """The words that somebody put into a music file, or into an .lrc file beside it."""
    lines = parse_lrc(text)
    words = "\n".join(line["text"] for line in lines) if lines else "\n".join((text or "").splitlines())
    if not words.strip():
        return None
    return {"synced": with_pauses(lines), "plain": words.strip(), "instrumental": False, "source": "file"}


def fetch(path, params):
    """Asks LRCLIB; None when it has nothing."""
    answer = web.Session().get(SITE + path, params=params, timeout=(6, 15))
    if answer.status_code == 404:
        return None
    answer.raise_for_status()
    return answer.json()


def plain(name):
    return re.sub(r"[^\w]+", " ", name or "").casefold().strip()


class LyricsFinder:
    """`names` gives a song with each of the names by which its artists may be known, the likeliest first."""

    def __init__(self, web=fetch, last_resort=lambda video_id: None, names=lambda track: [track]):
        self._web = web
        self._last_resort = last_resort
        self._names = names

    def find(self, track, own=""):
        """The words of a song, or None. `own` are those that come with the file, if it is one."""
        mine = own_words(own)
        if mine and mine["synced"]:
            return mine
        try:
            found = next(filter(None, map(self._look_up, self._names(track))), None)
        except Exception:
            if mine:
                return mine
            raise
        if found and (found["synced"] or found["instrumental"] or not mine):
            return found
        return mine or self._ask_last(track)

    def search(self, text):
        """Other lyrics to choose from: how they are called, and how well they can follow the music."""
        def kind(result):
            if result.get("instrumental"):
                return "instrumental"
            if result.get("hasWordSync"):
                return "words"
            return "lines" if result.get("syncedLyrics") else "text" if result.get("plainLyrics") else None
        return [{"id": result["id"], "title": result.get("trackName") or "", "artist": result.get("artistName") or "",
                 "album": result.get("albumName") or "", "duration": round(result.get("duration") or 0), "kind": kind(result)}
                for result in self._web("search", {"q": text}) or [] if kind(result)]

    def get(self, number):
        result = self._web(f"get/{number}", {})
        return result and self._shape(result, True)

    def _ask_last(self, track):
        if track.get("id", "").startswith("local:"):
            return None
        try:
            return self._last_resort(track.get("id", ""))
        except Exception:
            return None

    def _look_up(self, track):
        """What LRCLIB has. Timed lines are only given when they will match the sound."""
        artist = track["artists"][0]["name"] if track.get("artists") else ""
        title, length = clean_title(track["title"]), track.get("duration") or 0
        question = {"track_name": title, "artist_name": artist}
        exact = None
        if length:
            extra = {"album_name": track["album"]["name"]} if track.get("album") else {}
            exact = self._web("get", {**question, **extra, "duration": length})
            if exact and (exact.get("hasWordSync") or exact.get("instrumental")):
                return self._shape(exact, True)
        try:
            others = [r for r in self._web("search", question) or [] if self._by(r, artist)]
        except Exception:
            if not exact:
                raise
            others = []

        def apart(result):
            return abs((result.get("duration") or 0) - length) if length else 0

        def rank(result):  # the same recording first, then the one whose words can be followed best
            return (apart(result) > SAME_RECORDING, not result.get("syncedLyrics"), apart(result) > NEARLY,
                    not result.get("hasWordSync"), apart(result))
        shaped = (self._shape(result, apart(result) <= SAME_RECORDING) for result in sorted([exact, *others] if exact else others, key=rank))
        return next(filter(None, shaped), None)

    @staticmethod
    def _by(result, artist):
        offered, wanted = plain(result.get("artistName")), plain(artist)
        return not wanted or wanted in offered or offered in wanted

    @staticmethod
    def _shape(result, same_timing):
        lines = parse_sheet(result.get("lyricsfile")) if result.get("hasWordSync") else []
        lines = lines or parse_lrc(result.get("syncedLyrics"))
        words = result.get("plainLyrics") or "\n".join(line["text"] for line in lines)
        if not words and not result.get("instrumental"):
            return None
        return {"synced": with_pauses(lines) if same_timing else [], "plain": words, "instrumental": bool(result.get("instrumental")),
                "source": "LRCLIB"}
