# SPDX-License-Identifier: MIT
"""What kind of music somebody plays. MusicBrainz, the open encyclopedia of music, knows the genres of artists."""

import pathlib
import threading
import time
import unicodedata

from .listens import Later, ask

ADDRESS = "https://musicbrainz.org/ws/2/artist"
OF_EACH, SHOWN = 3, 5  # genres
MOST = 100  # artists in one answer
AGAIN = 30 * 86400  # seconds until somebody who wasn't known is looked for again
# Seconds between two questions: one a second is allowed. The server is often busy, so those after the first are for asking again.
PAUSES = (1.1, 1.1, 1.5, 2, 2.5, 3, 3.5)


def plain(name):
    return "".join(c for c in unicodedata.normalize("NFD", name) if not unicodedata.combining(c)).casefold()


class Genres:
    KNOWN = frozenset((pathlib.Path(__file__).parent / "genres.txt").read_text(encoding="utf-8").splitlines())  # from MusicBrainz

    def __init__(self, library, ask=ask, wait=time.sleep):
        self._library, self._ask, self._wait = library, ask, wait
        self._turn = threading.Lock()
        self._asked = float("-inf")

    def of(self, artists):
        """The most important ones with their shares. `artists` have a title and a count of what was played.
        This may take a few seconds when somebody is new. Who can't be looked up now is left out."""
        with self._turn:
            known = {artist["title"]: self._library.genres(artist["title"], AGAIN) for artist in artists}
            if new := [name for name, genres in known.items() if genres is None]:
                found = self._look_up(new)
                for name, genres in found.items():
                    self._library.keep_genres(name, genres)
                known |= found
        tally = {}
        for artist in artists:
            genres = known[artist["title"]] or {}
            for genre, n in genres.items():
                tally[genre] = tally.get(genre, 0) + artist["count"] * n / sum(genres.values())
        whole = sum(tally.values())
        return [{"name": genre, "share": round(n / whole, 3)} for genre, n in sorted(tally.items(), key=lambda one: (-round(one[1], 9), one[0]))[:SHOWN]]

    def _look_up(self, names):
        """The genres that most people gave each of these artists, with the number of those people. Nothing, if nobody is known by that name."""
        found = {}
        for last in (False, True):
            answer = self._question(names)
            if answer is None:
                break
            artists = answer.get("artists") or []
            for name in names:
                same = [self._tags(artist) for artist in artists if plain(name) in {plain(one["name"]) for one in [artist, *(artist.get("aliases") or [])]}]
                if same:  # of several, the best known one is meant
                    found[name] = dict(sorted(max(same, key=lambda tags: sum(tags.values())).items(), key=lambda tag: -tag[1])[:OF_EACH])
                elif last or answer.get("count", 0) <= MOST:
                    found[name] = {}
            names = [name for name in names if name not in found]  # there was no room for them in that answer
            if not names:
                break
        return found

    def _tags(self, artist):
        return {tag["name"]: tag["count"] for tag in artist.get("tags") or [] if tag["count"] > 0 and tag["name"] in self.KNOWN}

    def _question(self, names):
        """What MusicBrainz says to all of these names at once, or None if it can't be asked now."""
        words = " OR ".join('"' + " ".join(name.replace('"', " ").replace("\\", " ").split()) + '"' for name in names)
        for pause in PAUSES:
            early = self._asked + pause - time.monotonic()
            if early > 0:
                self._wait(early)
            self._asked = time.monotonic()
            try:
                status, body = self._ask("GET", ADDRESS, params={"query": words, "fmt": "json", "limit": MOST})
            except Later:
                return None
            if status not in (429, 503):
                return body
        return None
