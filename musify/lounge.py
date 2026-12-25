# SPDX-License-Identifier: MIT
"""A TV that shows the YouTube app, and Musify as its remote control.

YouTube's servers are between the two: what Musify wants is said there, and a long answer brings the news from the TV.
None of that is documented. YouTube's web player does the same, and this follows it."""

import codecs
import contextlib
import json
import math
import random
import re
import time
from urllib.parse import urlencode

import gi
import requests

gi.require_version("Soup", "3.0")
from gi.repository import GLib, Soup  # noqa: E402

from . import web  # noqa: E402
from .listening import Listening  # noqa: E402
from .words import tr  # noqa: E402

YOUTUBE = "https://www.youtube.com"
UNNAMED = "YouTube on TV"
PAUSES = (1, 2, 4, 8, 15)  # seconds before the next try
TRIES = 10  # before the connection is given up, after a minute and a half
SETTLING = 0.3  # seconds; news about the network comes in bursts
COMES_WITHIN = 20  # seconds; TVs take a moment
ASKS_EVERY = 20  # seconds; where the song is, some TVs only say when they are asked
SILENT_AT_MOST = 75  # seconds; YouTube gives a sign of life every 25
LASTS_AT_LEAST = 2  # seconds; a long answer that has ended before that isn't one
ANSWERS_WITHIN = 10  # seconds
TAKES_AT_MOST = (5, 10)  # seconds, to reach YouTube and until it answers
LAST_WORDS_TAKE = (1, 1)
LONGEST = 1 << 17  # letters that make no sense
STRANGERS = (400, 401, 404, 410)  # the answers to somebody whom YouTube doesn't know, or not any more
KINDS = {"0": "ended", "1": "playing", "2": "paused", "3": "buffering", "5": "buffering"}
ADVERT, SKIPPED = "1081", "1082"  # some TVs call that a state of the song
FOR_CHILDREN = "TVHTML5_FOR_KIDS"
REMOTE = {"device": "REMOTE_CONTROL", "name": "Musify"}
CAN = {"app": "web", "mdx-version": 3, "capabilities": "que,dsdtr,atp,vsp", "magnaKey": "cloudPairedDevice", "ui": "false", "theme": "cl"}
GOODBYE = {"ui": "", "TYPE": "terminate", "clientDisconnectReason": "MDX_SESSION_DISCONNECT_REASON_DISCONNECTED_BY_USER"}
ABOUT_A_SONG = {"setPlaylist", "addVideo", "removeVideo", "seekTo", "play", "pause", "stopVideo", "skipAd"}
IN_PLACE_OF = {  # a wish → the older ones that it makes pointless, as long as they haven't been said
    "setPlaylist": ABOUT_A_SONG, "stopVideo": ABOUT_A_SONG, "play": {"play", "pause"}, "pause": {"play", "pause"}, "seekTo": {"seekTo"},
    "setVolume": {"setVolume"}, "setPlaybackSpeed": {"setPlaybackSpeed"}, "setAutoplayMode": {"setAutoplayMode"},
    "getNowPlaying": {"getNowPlaying"}, "getVolume": {"getVolume"},
}


class TvError(Exception):
    """Something the listener should be told, in words that make sense to them."""


def unreachable():
    return TvError(tr("Can't reach YouTube. Check your internet connection."))


class Lounge:
    """`tell` hears {"on": True, "tv": its id, "name"} when the TV is there and {"on": False, "tv", "text"} when it isn't, or
    not any more, {"missing": bool} when it can't hear anything for a while, and what it does:
    {"kind": "playing" | "paused" | "buffering" | "ended" | "stopped", "id", "pos", "dur"},
    {"volume": 0 to 100, "muted": bool} and {"advert": bool, "skip": whether that can be skipped now}."""

    def __init__(self, me, address=YOUTUBE):
        self.tell = lambda news: None
        self._me, self._address = me, address
        self._mouth = web.Session()
        self._visit = None

    # ---- on a worker thread

    def link(self, typed):
        """The TV that shows this code, as {"id", "name"}."""
        code = "".join(str(int(letter)) if letter.isdecimal() else letter for letter in typed if not letter.isspace() and letter != "-")
        if not re.fullmatch("[0-9]{12}", code):
            raise TvError(tr("The code has 12 digits. The TV shows it under Settings → Add a device."))
        if screen := self.who_shows(code):
            return screen
        raise TvError(tr("No TV shows this code. It changes from time to time, so have another look."))

    def who_shows(self, code):
        """The same for a code that YouTube on a TV was given. None as long as there is nobody with it."""
        try:
            screen = self._ask("get_screen", pairing_code=code)["screen"]
            return {"id": str(screen["screenId"]), "name": str(screen.get("name") or UNNAMED)}
        except (KeyError, TypeError, AttributeError):
            return None

    def ready(self, tvs):
        """The ids of those that show the YouTube app right now."""
        if not tvs:
            return set()
        try:
            of_token = {screen["loungeToken"]: screen["screenId"] for screen in self._ask("get_lounge_token_batch", screen_ids=",".join(tv["id"] for tv in tvs))["screens"]}
            screens = self._ask("get_screen_availability", lounge_token=",".join(of_token)).get("screens", [])
            return {of_token[screen["loungeToken"]] for screen in screens if screen.get("status") == "online"}
        except (KeyError, TypeError, AttributeError) as error:
            raise unreachable() from error

    def _ask(self, what, **values):
        """Nothing if YouTube doesn't know."""
        try:
            answer = self._mouth.post(f"{self._address}/api/lounge/pairing/{what}", data=values, timeout=TAKES_AT_MOST)
            return {} if answer.status_code == 404 else (answer.raise_for_status(), answer.json())[1]
        except (requests.RequestException, OSError, ValueError) as error:
            raise unreachable() from error

    # ---- in the window's thread

    @property
    def tv(self):
        """The one that is connected, or will be in a moment."""
        return self._visit and dict(self._visit.tv)

    def open(self, tv):
        """`tv` is what `link` gave."""
        if self._visit and self._visit.tv["id"] == tv["id"]:
            self._visit.introduce()
            return
        self.close()
        self._visit = Visit(self._address, self._me, tv, self._hear)

    def do(self, command, **values):
        """One of the words that YouTube's remote controls use."""
        if self._visit:
            self._visit.do(command, **values)

    def close(self):
        """Gives the TV back."""
        visit, self._visit = self._visit, None
        if visit:
            visit.end()

    def again(self):
        """The computer was asleep or is in another network, so the connection may be dead without knowing it."""
        if self._visit:
            self._visit.again()

    def leave(self):
        """The app ends. Nobody could stop the music on the TV after that."""
        visit, self._visit = self._visit, None
        if visit:
            visit.leave(self._mouth)

    def _hear(self, news):
        if "on" in news:
            news = {**news, "tv": self._visit.tv["id"]}
            self._visit = self._visit if news["on"] else None
        self.tell(news)


class News:
    """Finds the pieces of news in a long answer: again and again a line with a length, and after it a list in JSON."""

    def __init__(self):
        self._decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        self._text = ""

    def read(self, data):
        self._text += self._decode(data)
        found = []
        while True:
            rest = self._text.lstrip().partition("\n")[2].lstrip()
            try:
                news, end = json.JSONDecoder().raw_decode(rest)
            except ValueError:  # there is more to come
                break
            self._text = rest[end:]
            if isinstance(news, list):
                found += news
        if len(self._text) > LONGEST:
            raise ValueError("that isn't news")
        return found


class Visit:
    """One TV, from saying hello until it's over."""

    def __init__(self, address, me, tv, tell):
        self.tv, self._tell = dict(tv), tell
        self._address, self._who = address, {**REMOTE, "id": me}
        self._session = Soup.Session(user_agent=web.AGENT, max_conns_per_host=4)
        self._ear = self._asked = None  # the long answer, and a short one
        self._timers = {}  # what for → its number
        self._token = self._sid = self._key = None  # what YouTube knows the TV and this visit by
        self._number = 0  # of the last piece of news
        self._request = random.randrange(10000, 99999)  # the number of the last one. YouTube throws out those who skip one
        self._arrived = 0  # wishes since the last hello
        self._wishes, self._sent = [], []  # those that wait, and those that are on their way
        self._known = False  # whether YouTube has ever said hello
        self._failures = 0  # in a row
        self._cut = False  # whether the connection is broken
        self._there = self._met = False  # whether the TV is, and whether it ever was
        self._missing = False
        self._id = None  # of the song that it plays
        self._playing = False
        self._advert = (False, False)
        self._volume = None
        self._mode = self._usual = None  # whether the TV goes on by itself after the last song, now and before
        self._ended = False
        self._go_on()

    # ---- what the lounge uses

    def do(self, command, **values):
        self._wish(command, values)
        self._say()

    def introduce(self):
        """Tells once more what is going on."""
        if self._met:
            self._tell({"on": True, "name": self.tv["name"]})
            self._tell({"missing": self._missing})
            self._advert = (False, False)
            self.do("getNowPlaying")
            self.do("getVolume")

    def again(self):
        self._hush()
        self._session.abort()
        self._failures = 0
        self._later("again", SETTLING, self._go_on)

    def end(self):
        """In the background, the TV gets what was wanted last, is told to go on by itself if it did so before, and hears a goodbye."""
        self._finish()
        if self._ear:
            self._ear.stop()
        if not self._asked:
            self._say()

    def leave(self, mouth):
        """The same at once, and the music on the TV stops."""
        self._wish("stopVideo", {})
        self._finish()
        self._hush()
        if not self._sid:
            return
        on_their_way, self._sent = self._sent, []
        self._take_wishes()
        self._sent = on_their_way + self._sent
        with contextlib.suppress(requests.RequestException, OSError):
            for said, again in ((self._spoken(), on_their_way), (GOODBYE, False)):
                mouth.post(f"{self._address}/api/lounge/bc/bind", params=self._numbered(again), data=said, timeout=LAST_WORDS_TAKE)

    def _finish(self):
        if self._usual == "ENABLED":
            self._wish("setAutoplayMode", {"autoplayMode": self._usual})
        self._ended, self._tell = True, lambda _news: None
        for what in list(self._timers):
            self._never(what)

    # ---- the way to the TV

    def _go_on(self):
        """The next step of it."""
        if not self._token:
            self._ask("pairing/get_lounge_token_batch", {}, {"screen_ids": self.tv["id"]}, self._got_token)
        elif not self._sid:
            hello = {**self._who, **CAN, "loungeIdToken": self._token}
            self._ask("bc/bind", {**self._numbered(), "CVER": 1, "auth_failure_option": "send_error"}, hello, self._was_greeted)
        else:
            self._listen()

    def _got_token(self, status, data):
        try:
            self._token = str(json.loads(data)["screens"][0]["loungeToken"])
        except (ValueError, LookupError, TypeError):
            self._failed(status)
        else:
            self._go_on()

    def _was_greeted(self, status, data):
        self._number = self._arrived = 0
        wishes, self._sent, self._wishes = self._sent + self._wishes, [], []
        for wish in wishes:  # what was on its way may not have arrived
            self._wish(*wish)
        if status == 200:
            with contextlib.suppress(ValueError):
                self._take(News().read(data))
        if self._ended:
            self._say()
        elif self._sid and self._key:
            self._known, self._cut = True, False
            self._look()
            self._listen()
        else:
            self._failed(status)

    def _listen(self):
        news, came, begun = News(), False, time.monotonic()

        def hear(data):
            nonlocal came
            came, self._failures, self._cut = True, 0, False
            self._look()
            try:
                self._take(news.read(data))
            except ValueError:
                self._failed(0)

        def over(status):
            if status == 200 and came and time.monotonic() - begun >= LASTS_AT_LEAST:  # that is nothing special
                self._listen()
            else:
                self._failed(status)
        self._ear = Listening(self._message("bc/bind", {**self._place(), "RID": "rpc", "CI": 0, "TYPE": "xmlhttp"}), hear, over, SILENT_AT_MOST, self._session)

    def _failed(self, status):
        """There was no answer, or not a good one."""
        self._hush()
        if status == 401:
            self._token = None
        if status in STRANGERS:
            self._sid = self._key = None
        self._failures += 1
        if self._ended:
            return
        if not self._known:
            self._is_over(str(unreachable()))
        elif self._failures >= TRIES:
            self._is_over(tr("The connection to “{name}” was lost", name=self.tv["name"]))
        elif status in STRANGERS and self._failures == 1:
            self._go_on()
        else:
            self._cut = True
            self._look()
            self._later("again", PAUSES[min(self._failures, len(PAUSES)) - 1], self._go_on)

    def _hush(self):
        """Forgets about everything that was asked. What was on its way to the TV is said once more later."""
        self._never("again")
        for answer in (self._ear, self._asked):
            if answer:
                answer.stop()
        self._ear = self._asked = None

    def _is_over(self, text):
        tell = self._tell
        self.end()
        tell({"on": False, "text": text})

    # ---- what the TV says

    def _take(self, news):
        for piece in news:
            match piece:
                case [int(number), [str(name), *values]]:
                    self._number = max(self._number, number)
                    self._hear(name, values)

    def _hear(self, name, values):
        match name, values:
            case "c", [str(sid), *_]:
                self._sid = sid
            case "S", [str(key)]:
                self._key = key
            case _ if self._ended:
                pass
            case "gracefulReconnect", _:
                self._failed(410)
            case "loungeScreenDisconnected", _:
                self._is_there(False)
            case "nowPlaying", []:
                self._now_playing({})
            case _, [dict(values)]:
                match name:
                    case "loungeStatus":
                        self._devices(values)
                    case "nowPlaying":
                        self._now_playing(values)
                    case "onStateChange":
                        self._state(values)
                    case "adPlaying" | "onAdStateChange":
                        on = values.get("adState") in ("1", "2")
                        self._advert_is(on, on and values.get("isSkipEnabled") == "true")
                    case "onVolumeChanged":
                        self._volume_is(values)
                    case "onAutoplayModeChanged":
                        self._mode_is(values.get("autoplayMode"))

    def _devices(self, values):
        try:
            screens = [device for device in json.loads(values["devices"]) if device["type"] == "LOUNGE_SCREEN"]
            app = json.loads(screens[0].get("deviceInfo") or "{}").get("clientName") if screens else None
            name = str(screens[0].get("name") or self.tv["name"]) if screens else None
        except (KeyError, TypeError, ValueError, AttributeError):
            return
        if app == FOR_CHILDREN:
            self._is_over(tr("“{name}” shows YouTube Kids, which has no remote controls. Open the YouTube app instead.", name=name))
        else:
            self._is_there(bool(screens), name)

    def _is_there(self, there, name=None):
        came, self._there = there and not self._there, there
        if there:
            self._never("comes")
            if not self._met or name != self.tv["name"]:
                self._met, self.tv["name"] = True, name
                self._tell({"on": True, "name": name})
        elif "comes" not in self._timers:
            self._later("comes", COMES_WITHIN, self._does_not_come)
        self._look()
        if came:
            self.do("getNowPlaying")
            self.do("getVolume")

    def _does_not_come(self):
        name = self.tv["name"]
        self._is_over(tr("“{name}” is no longer connected. Was it switched off?", name=name) if self._met
                      else tr("“{name}” doesn't answer. Is it on, with the YouTube app open?", name=name))

    def _look(self):
        """Tells whether the TV can hear anything at the moment."""
        missing = self._met and (self._cut or not self._there)
        if missing != self._missing:
            self._missing = missing
            self._tell({"missing": missing})
        self._say()

    def _now_playing(self, values):
        self._id = values.get("videoId") or None
        self._state(values)

    def _state(self, values):
        state = values.get("state")
        if state == ADVERT:
            self._advert_is(True, False)
            return
        if state in ("0", "1", "2", SKIPPED):  # the song goes on
            self._advert_is(False, False)
        if state == SKIPPED:
            return
        kind = KINDS.get(state, "stopped")
        self._playing = kind == "playing"
        self._tell({"kind": kind, "id": self._id, "pos": seconds(values.get("currentTime")), "dur": seconds(values.get("duration"))})
        self._ask_later()

    def _ask_later(self):
        if self._playing:
            self._later("asks", ASKS_EVERY, self._ask_where)

    def _ask_where(self):
        if self._playing and not self._advert[0]:
            self.do("getNowPlaying")
            self._ask_later()

    def _advert_is(self, on, skip):
        if (on, skip) != self._advert:
            self._advert = (on, skip)
            self._tell({"advert": on, "skip": skip})

    def _volume_is(self, values):
        try:
            self._volume = min(max(int(values["volume"]), 0), 100)
        except (KeyError, ValueError, TypeError):
            return
        self._tell({"volume": self._volume, "muted": values.get("muted") == "true"})

    def _mode_is(self, mode):
        """After its last song a TV may choose more by itself. That is Musify's part now."""
        changed, self._mode, self._usual = mode != self._mode, mode, self._usual or mode
        if changed and mode == "ENABLED":
            self.do("setAutoplayMode", autoplayMode="DISABLED")

    # ---- what the TV is told

    def _wish(self, command, values):
        pointless = IN_PLACE_OF.get(command, ())
        self._wishes = [wish for wish in self._wishes if wish[0] not in pointless] + [(command, values)]

    def _say(self):
        """One request at a time, so that everything arrives in its order."""
        if self._asked or not self._sid:
            return
        if self._there and not self._cut:
            again = bool(self._sent)
            self._take_wishes()
            if self._sent:
                self._ask("bc/bind", self._numbered(again), self._spoken(), self._was_said)
                return
        if self._ended:
            self._ask("bc/bind", self._numbered(), GOODBYE, lambda _status, _data: self._session.abort())
            self._sid = None

    def _was_said(self, status, _data):
        if status != 200:
            self._failed(status)
            return
        self._arrived += len(self._sent)
        self._sent = []
        self._say()

    def _take_wishes(self):
        """Those that were on their way before are said again first, as they were: YouTube knows by the numbers whether it has heard them."""
        if self._sent:
            return
        self._sent, self._wishes = self._wishes, []
        for command, values in self._sent:
            if command == "setVolume" and self._volume is not None:  # some TVs only know louder and quieter
                values["delta"], self._volume = values["volume"] - self._volume, values["volume"]

    def _spoken(self):
        said = {"count": len(self._sent), "ofs": self._arrived + 1}
        for i, (command, values) in enumerate(self._sent):
            said[f"req{i}__sc"] = command
            for name, value in values.items():
                said[f"req{i}_{name}"] = str(value).lower() if isinstance(value, bool) else value
        return said

    # ---- requests

    def _place(self):
        return {**self._who, "app": "youtube-desktop", "loungeIdToken": self._token, "v": 2, "VER": 8,
                **({"SID": self._sid, "gsessionid": self._key, "AID": self._number} if self._sid else {})}

    def _numbered(self, again=False):
        self._request += not again
        return {**self._place(), "RID": self._request}

    def _message(self, place, asked, said=None):
        message = Soup.Message.new("GET" if said is None else "POST", f"{self._address}/api/lounge/{place}?{urlencode(asked)}")
        if said is not None:
            message.set_request_body_from_bytes("application/x-www-form-urlencoded", GLib.Bytes.new(urlencode(said).encode()))
        return message

    def _ask(self, place, asked, said, done):
        """`done` gets the status and the answer."""
        pieces = []

        def over(status):
            self._asked = None
            done(status, b"".join(pieces))
        self._asked = Listening(self._message(place, asked, said), pieces.append, over, ANSWERS_WITHIN, self._session)

    # ---- waiting

    def _later(self, what, pause, run):
        def now():
            del self._timers[what]
            run()
        self._never(what)
        self._timers[what] = GLib.timeout_add(round(pause * 1000), now)

    def _never(self, what):
        if what in self._timers:
            GLib.source_remove(self._timers.pop(what))


def seconds(text):
    try:
        number = float(text)
    except (TypeError, ValueError):
        return 0
    return number if math.isfinite(number) and number > 0 else 0
