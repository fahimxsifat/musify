# SPDX-License-Identifier: MIT
"""Keeps the library here and the one of the listener's account at YouTube Music the same.

What is liked or saved here is told to the account, and every few hours both are compared. The pages of the account can
change, or show only a part. So nothing goes here because it is missing there: YouTube Music is asked about it first.
"""

import threading
import time

from .ytmusic import CatalogueError, SignedOut, Unreachable

KEY = "account.together"
KINDS = ("song", "playlist", "album", "artist", "podcast")
EVERY = 3 * 3600  # seconds
GLANCE = 300  # seconds between two quick looks at what is new
FEW = 10  # changes; if there are more, YouTube Music is given more time
MOST_QUESTIONS = 200  # about what seems to be gone, each time
TOO_MANY = 4  # things that are still there, though the page left them out


class Sync:
    def __init__(self, library, account, holdings, lists, clock=time.time, pause=0.3):
        self.holdings, self.lists = holdings, lists
        self._library, self._account = library, account
        self._clock, self._pause = clock, pause
        self._lock = threading.Lock()
        self._keeping = threading.RLock()  # held while the library is changed for the account, or parts from it
        self._again = self._compare = self._glance = False
        self._looked = 0
        self.busy = False
        self.on_wish = lambda: None  # there is something to tell the account
        self.on_change = lambda: None  # something came or went here

    # ---- what is known

    def _state(self):
        """Whom the library was compared with, which kinds of things, and when."""
        return {"on": True, "id": None, "handle": None, "done": [], "at": 0, **(self._library.get(KEY) or {})}

    def _keep(self, **news):
        self._library.put(KEY, {**self._state(), **news})

    @property
    def on(self):
        """Whether the listener wants this."""
        return self._state()["on"]

    @on.setter
    def on(self, on):
        self._keep(on=on)

    @property
    def compared(self):
        """When, or 0 if that was never done."""
        return self._state()["at"]

    @property
    def waiting(self):
        """How much the account has to be told."""
        return len(self._library.wishes())

    def only_here(self):
        """How much the account doesn't have."""
        return len(self._library.only_here())

    @property
    def came(self):
        """How much of what is here came from the account."""
        return sum(sum(self._library.shared(kind).values()) for kind in KINDS)

    # ---- what the listener does

    def note(self, kind, item, wanted):
        """Something was liked or saved here, or no longer."""
        if self._account.about() and kind in KINDS and item.get("kind") != "episode" and not item["id"].startswith("local"):
            self._library.wish(kind, item, wanted)
            self.on_wish()

    def add_all(self):
        """The account shall have everything that is here. Returns how much that is."""
        things = self._library.only_here()
        for kind, item in things:
            self._library.wish(kind, item, True)
        self.on_wish()
        return len(things)

    def leave(self, keep):
        """The account is no longer used here. Without `keep`, what came from it goes too."""
        with self._keeping:
            self._account.leave()
            self._library.part(keep)
            self._library.put(KEY, None)

    # ---- the work

    def round(self, compare=False, glance=False):
        """Tells the account what was changed, and compares both if it is time for that, or if `compare` asks for it. A `glance` finds
        what is new among the likes and the own playlists. Returns how much came and how much went here, or None if this is being
        done right now. Then it is done once more after that."""
        with self._lock:
            self._compare, self._glance = self._compare or compare, self._glance or glance
            if self.busy:
                self._again = True
                return None
            self.busy = True
        came = went = 0
        try:
            while True:
                more, less = self._turn()
                came, went = came + more, went + less
                with self._lock:
                    if not self._again:
                        self.busy = False
                        return came, went
                    self._again = False
        except BaseException:
            with self._lock:
                self.busy = self._again = self._compare = self._glance = False
            raise

    def _turn(self):
        with self._lock:
            compare, self._compare = self._compare, False
            glance, self._glance = self._glance and self._clock() - self._looked > GLANCE, False
        if not self._account.signature():
            return 0, 0
        state = self._state()
        new = not self._is(state)
        compare = compare or new or self._clock() - state["at"] > EVERY
        if not (compare or glance) and not (self.on and self.waiting) or not self._account.is_the_same():
            return 0, 0
        if new:
            with self._keeping:
                if state["id"]:  # another profile of the listener has a library of its own
                    self._library.part(keep=False)
                who = self._account.about()
                self._keep(id=who["id"], handle=who["handle"], done=[], at=0)
        if self.on:
            self._tell()
        return self._look(compare) if compare or glance else (0, 0)

    def _is(self, state):
        """Whether this is still about the account that is used now."""
        who = self._account.about()
        return bool(who) and (who["id"] == state["id"] or bool(who["handle"]) and who["handle"] == state["handle"])

    def _tell(self):
        wishes, state = self._library.wishes(), self._state()
        for wish in wishes:
            if not self._is(state):
                return
            try:
                self.holdings.put(wish["kind"], wish["item"], wish["wanted"])
            except (SignedOut, Unreachable):
                raise
            except CatalogueError:  # it doesn't do this, and asking again would hold up everything else
                self._library.drop_wish(wish)
            else:
                self._library.grant(wish)
            time.sleep(self._pause if len(wishes) <= FEW else self._pause * 5)

    def _look(self, whole):
        came = went = 0
        problem = None
        for kind in (KINDS if whole else ("song", "playlist")) if self.on else ("playlist",):
            try:
                more, less = self._bring_together(kind, whole)
            except (SignedOut, Unreachable):
                raise
            except CatalogueError as error:
                problem = problem or error
            else:
                came, went = came + more, went + less
        self._looked = self._clock()
        with self._keeping:
            if whole and self._is(self._state()):
                self._keep(at=self._clock())
        if problem:
            raise problem
        return came, went

    def _bring_together(self, kind, whole):
        """The listener's own playlists stay in the account. They are only shown here, also when the rest is kept apart."""
        state, together = self._state(), self.on
        if not self._is(state):  # another account was chosen meanwhile
            return 0, 0
        own, there = self.holdings.playlists() if kind == "playlist" else ([], self.holdings.all(kind, whole))
        gone = self._gone(kind, self._library.missing(kind, {item["id"] for item in there})) if together and whole else []
        more = less = news = 0
        with self._keeping:
            if not self._is(state):
                return 0, 0
            if kind == "playlist":
                news = self.lists.take(own)
            if together:
                more, less = self._library.meet(kind, there, gone, first=kind not in state["done"])
                self._keep(done=[*{*state["done"], kind}])
        if more or less or news:
            self.on_change()
        return more, less

    def _gone(self, kind, missing):
        """Which of them really are no longer there."""
        gone, still = [], 0
        for number in missing[:MOST_QUESTIONS]:
            if self.holdings.has(kind, number) is False:
                gone.append(number)
            else:
                still += 1
                if still >= TOO_MANY and still > len(gone):  # the page left them out
                    break
            time.sleep(self._pause)
        return gone
