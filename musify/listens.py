# SPDX-License-Identifier: MIT
"""Tells Last.fm and ListenBrainz what is heard, for listeners who have an account there and want that.

What can't be sent waits in the library until it can. Everything here may take a while and belongs on a worker thread.
"""

import hashlib
import re
import threading

from requests import RequestException

from . import __version__
from .web import Session
from .words import tr
from .ytmusic import clean_title

SONG = "https://music.youtube.com/watch?v="
DASH = re.compile(r"\s+[-–—]\s+")


class Trouble(Exception):
    """`code` is what the server calls it."""

    def __init__(self, code=None):
        super().__init__(code)
        self.code = code


class Later(Trouble):
    """It can't be reached, or has no time for this now."""


class Refused(Trouble):
    """It doesn't know this account, or no longer."""


class Unwanted(Trouble):
    """Something is wrong with what was sent."""


class AccountError(Exception):
    """With words for the listener."""


def ask(method, address, **more):
    """The status and the answer. Anything but JSON comes from something on the way there."""
    try:
        answer = Session().request(method, address, timeout=(6, 20), **more)
        body = answer.json()
    except (RequestException, ValueError) as error:
        raise Later from error
    return answer.status_code, body if isinstance(body, dict) else {}


def listen_of(track):
    """What is told about a song, or None if nobody knows who made it, or if it is no music."""
    title, by = track["title"], [artist for artist in track.get("artists") or [] if artist.get("name")]
    artists = [artist["name"].removesuffix(" - Topic") for artist in by]
    if not artists or track.get("kind") == "episode":
        return None
    if track.get("kind") == "video":
        title = clean_title(title)
        first, *rest = DASH.split(title, maxsplit=1)
        if rest and first.casefold() in (name.casefold() for name in artists):
            title = rest[0]
        elif rest and by[0].get("channel"):  # somebody uploaded it, so the name of who made it is in the title
            artists, title = [first], rest[0]
    return {"id": track["id"], "title": title, "artists": artists, "album": (track.get("album") or {}).get("name"), "duration": track.get("duration")}


class ListenBrainz:
    key, name, most = "listenbrainz", "ListenBrainz", 50
    SERVER = "https://api.listenbrainz.org"

    def __init__(self, account, ask):
        self._account, self._ask = account, ask

    @classmethod
    def account(cls, ask, token, server=""):
        """`server` is the address of another one that understands the same."""
        server = server.strip().rstrip("/").removesuffix("/1") or cls.SERVER
        found = {"token": token.strip(), "server": server if "://" in server else f"https://{server}"}
        about = cls(found, ask)._call("GET", "validate-token")
        if not about.get("valid"):
            raise Refused
        return {**found, "name": about.get("user_name") or ""}

    def _call(self, method, path, **more):
        status, body = self._ask(method, f"{self._account['server']}/1/{path}", headers={"Authorization": f"Token {self._account['token']}"}, **more)
        if status in (401, 403):
            raise Refused(status)
        if status == 429 or status >= 500:
            raise Later(status)
        if status >= 400:
            raise Unwanted(status)
        return body

    def _submit(self, kind, payload):
        self._call("POST", "submit-listens", json={"listen_type": kind, "payload": payload})

    def playing(self, listen):
        self._submit("playing_now", [{"track_metadata": self._about(listen)}])

    def heard(self, listens):
        self._submit("single" if len(listens) == 1 else "import",
                     [{"listened_at": listen["at"], "track_metadata": self._about(listen)} for listen in listens])

    @staticmethod
    def _about(listen):
        more = {"media_player": "Musify", "submission_client": "Musify", "submission_client_version": __version__, "artist_names": listen["artists"]}
        if listen["duration"]:
            more["duration_ms"] = round(listen["duration"] * 1000)
        if not listen["id"].startswith("local:"):
            more |= {"music_service": "music.youtube.com", "origin_url": SONG + listen["id"]}
        return {"artist_name": ", ".join(listen["artists"]), "track_name": listen["title"],
                **({"release_name": listen["album"]} if listen["album"] else {}), "additional_info": more}


class LastFm:
    key, name, most = "lastfm", "Last.fm", 50
    SERVER = "https://ws.audioscrobbler.com/2.0/"
    PERMISSION = "https://www.last.fm/api/auth/"
    WRONG_KEY, WRONG_SECRET, NOT_YET, EXPIRED, SUSPENDED = 10, 13, 14, 15, 26
    NOT_VALID = (4, 9, WRONG_KEY, WRONG_SECRET, NOT_YET, EXPIRED, SUSPENDED)
    NO_TIME = (8, 11, 16, 29)

    def __init__(self, account, ask):
        self._account, self._ask = account, ask

    def call(self, method, **data):
        """Every request is signed with the secret of the API key."""
        data = {**data, "method": method, "api_key": self._account["key"], **({"sk": self._account["session"]} if "session" in self._account else {})}
        text = "".join(name + data[name] for name in sorted(data)) + self._account["secret"]
        data |= {"api_sig": hashlib.md5(text.encode(), usedforsecurity=False).hexdigest(), "format": "json"}
        status, body = self._ask("POST", self.SERVER, data=data)
        error = body.get("error")
        if error in self.NOT_VALID:
            raise Refused(error)
        if error in self.NO_TIME or status == 429 or status >= 500:
            raise Later(error)
        if error or status >= 400:
            raise Unwanted(error)
        return body

    @staticmethod
    def _about(listen):
        """Only the first artist: several names together would be somebody else there."""
        about = {"artist": listen["artists"][0], "track": listen["title"], "album": listen["album"], "duration": listen["duration"] and str(round(listen["duration"]))}
        return {name: value for name, value in about.items() if value}

    def playing(self, listen):
        self.call("track.updateNowPlaying", **self._about(listen))

    def heard(self, listens):
        self.call("track.scrobble", **{f"{name}[{n}]": value for n, listen in enumerate(listens)
                                       for name, value in {**self._about(listen), "timestamp": str(listen["at"])}.items()})


SERVICES = {service.key: service for service in (LastFm, ListenBrainz)}


class Listens:
    """`names` gives a song with each of the names by which its artists may be known, the likeliest first."""

    def __init__(self, library, ask=ask, names=lambda track: [track]):
        self._library = library
        self._ask, self._names = ask, names
        self._turns = {key: threading.Lock() for key in SERVICES}
        self._wish = None  # the API key and the token that wait for a yes in the browser
        self.on_refused = lambda name: None

    # ---- accounts

    def _account(self, key):
        return self._library.get(f"account.{key}")

    def _keep(self, key, account):
        self._library.put(f"account.{key}", account)

    def accounts(self):
        """Who the listener is at the services that are connected."""
        return {key: {"name": account["name"], "refused": bool(account.get("refused"))} for key in SERVICES if (account := self._account(key))}

    def connect(self, key, **given):
        service = SERVICES[key]
        try:
            account = service.account(self._ask, **given)
        except Later as problem:
            raise AccountError(tr("Can't reach {service}. Check your internet connection.", service=service.name)) from problem
        except Trouble as problem:
            raise AccountError(tr("{service} doesn't know this token", service=service.name)) from problem
        self._keep(key, account)
        self._empty(key)

    def ask_lastfm(self, key, secret):
        """Returns the page in the browser where the listener says yes."""
        wish = {"key": key.strip(), "secret": secret.strip()}
        try:
            wish["token"] = LastFm(wish, self._ask).call("auth.getToken")["token"]
        except (Trouble, KeyError) as problem:
            raise AccountError({
                LastFm.WRONG_KEY: tr("Last.fm doesn't know this API key"),
                LastFm.WRONG_SECRET: tr("That shared secret doesn't belong to this API key"),
                LastFm.SUSPENDED: tr("Last.fm has suspended this API key"),
            }.get(getattr(problem, "code", None), tr("Last.fm doesn't answer. Please try again in a moment."))) from problem
        self._wish = wish
        return f"{LastFm.PERMISSION}?api_key={wish['key']}&token={wish['token']}"

    def finish_lastfm(self):
        """Whether the listener has said yes by now."""
        wish = {name: self._wish[name] for name in ("key", "secret")}
        try:
            session = LastFm(wish, self._ask).call("auth.getSession", token=self._wish["token"])["session"]
        except Refused as problem:
            if problem.code == LastFm.NOT_YET:
                return False
            raise AccountError(tr("That took too long. Please connect again.")) from problem
        except (Trouble, KeyError):
            return False
        self._keep(LastFm.key, {**wish, "session": session["key"], "name": session["name"]})
        self._empty(LastFm.key)
        return True

    def leave(self, key):
        self._keep(key, None)
        self._library.drop_listens(key)

    # ---- telling

    def _connected(self):
        for key in SERVICES:
            account = self._account(key)
            if account:
                yield key, account

    def _told(self, track):
        """The accounts that want to hear about it, and what they are told."""
        accounts = list(self._connected())
        listen = accounts and listen_of(self._names(track)[0])
        return (accounts, listen) if listen else ([], None)

    def playing(self, track):
        accounts, listen = self._told(track)
        for key, account in accounts:
            if not account.get("refused"):
                try:
                    SERVICES[key](account, self._ask).playing(listen)
                except Refused:
                    self._lost(key)
                except Trouble:
                    pass  # it is only about now

    def heard(self, track, at):
        """`at` is when it began."""
        accounts, listen = self._told(track)
        for key, _account in accounts:
            self._library.keep_listen(key, {**listen, "at": int(at)})
            self._empty(key)

    def send(self):
        """Everything that still waits."""
        for key, _account in self._connected():
            self._empty(key)

    def _empty(self, key):
        with self._turns[key]:
            account = self._account(key)
            if not account or account.get("refused"):
                return
            service = SERVICES[key](account, self._ask)
            try:
                while waiting := self._library.kept_listens(key, service.most):
                    self._tell(service, waiting)
            except Later:
                pass
            except Refused:
                self._lost(key)

    def _tell(self, service, waiting):
        try:
            service.heard([listen for _number, listen in waiting])
        except Unwanted:  # one is enough to spoil all of them
            if len(waiting) > 1:
                for one in waiting:
                    self._tell(service, [one])
                return
        self._library.drop_listens(service.key, [number for number, _listen in waiting])

    def _lost(self, key):
        if account := self._account(key):
            self._keep(key, {**account, "refused": True})
            self.on_refused(SERVICES[key].name)
