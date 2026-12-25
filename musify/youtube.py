# SPDX-License-Identifier: MIT
"""The listener's account at YouTube Music, for those who want to use it here.

Musify never sees a password. It shows YouTube Music the sign-in that a browser of the listener has, or the one that Google's
page gave in a window of Musify, and it does so only after the listener has said yes.
"""

import hashlib
import json
import os
import pathlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import firefox
from .jsonpages import find, find_all, text_of
from .listens import AccountError
from .words import tr
from .ytmusic import BASE, CatalogueError, Refused, SignedOut, best_thumb

KEY = "account.youtube"
MOST = 5  # Google accounts that a browser is signed in to
HOSTS = (".youtube.com", "music.youtube.com", ".music.youtube.com")
PATHS = ("/", "/youtubei", "/youtubei/")


def not_accepted():
    return tr("YouTube doesn't accept this sign-in. Please sign in at music.youtube.com again.")


class Account:
    def __init__(self, library, transport, place, look=firefox.signed_in, clock=time.time):
        """`place` is the file for a sign-in of Musify's own, `look` asks the browser for its one."""
        self._library, self._transport, self._place = library, transport, pathlib.Path(place)
        self._look, self._clock = look, clock
        self._lock = threading.RLock()
        self._kept = library.get(KEY)
        self._cookies = []
        self._refused = None  # what YouTube didn't accept
        self.on_change = lambda: None
        transport.account = self

    # ---- who it is

    def about(self):
        """The account, or None. `out` says why it can't be used now, if it can't: the sign-in of the "browser" or Musify's "own"
        one is no longer valid, or some"other" person has signed in at the browser."""
        kept = self._kept
        return kept and {name: kept[name] for name in ("id", "name", "handle", "picture", "browser", "out")}

    def cookies(self):
        """For YouTube's player. It always plays for the first account of a browser, and for the channel that was chosen there, so with
        another one it plays for a visitor: nobody else's history shall get these songs."""
        kept = self._kept
        return self._cookies if kept and kept["user"] == 0 and kept["chosen"] else []

    def signature(self):
        """What a request has to come with to be the listener's. None for a visitor."""
        with self._lock:
            return self._sign(self._cookies, self._kept["user"], self._kept["page"]) if self._cookies else None

    def _sign(self, cookies, user, page=None):
        values = {cookie["name"]: cookie["value"] for cookie in cookies}
        proof = next((values[name] for name in firefox.PROOFS if name in values), "")
        now = int(self._clock())
        seal = hashlib.sha1(f"{now} {proof} {BASE}".encode(), usedforsecurity=False).hexdigest()
        return {"Authorization": f"SAPISIDHASH {now}_{seal}", "X-Origin": BASE, "X-Goog-AuthUser": str(user), "Cookie": _header(cookies),
                **({"X-Goog-PageId": page} if page else {})}

    # ---- connecting

    def use_browser(self):
        found = self._look()
        if not found:
            raise AccountError(tr("Nobody is signed in to YouTube in Firefox. Open music.youtube.com there, sign in, and come back."))
        self._begin(found.cookies, browser=found.browser, jar=found.jar)
        self._place.unlink(missing_ok=True)

    def use(self, cookies):
        """A sign-in that only Musify has."""
        self._begin(cookies, browser=None, jar=None)
        self._place.parent.mkdir(parents=True, exist_ok=True)
        fresh = self._place.with_suffix(".new")
        with open(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump(cookies, file)
        fresh.replace(self._place)

    def _begin(self, cookies, **way):
        found, problem = self._people(cookies)
        if not found:
            raise AccountError(str(problem or not_accepted()))
        first = next((one for one in found if one["chosen"]), found[0])
        with self._lock:
            self._cookies = cookies
            self._keep({**way, **first, "out": None})
        self.on_change()

    def leave(self):
        with self._lock:
            self._cookies = []
            self._keep(None)
        self._place.unlink(missing_ok=True)
        self.on_change()

    def _keep(self, kept):
        self._kept = kept
        self._library.put(KEY, kept)

    # ---- the accounts and channels of one sign-in

    def profiles(self):
        found, problem = self._people(self._cookies)
        if not found:
            raise AccountError(str(problem or not_accepted()))
        return [{**{name: one[name] for name in ("id", "name", "handle", "picture")}, "chosen": self._is(one)} for one in found]

    def choose(self, profile):
        found, problem = self._people(self._cookies)
        one = next((one for one in found if one["id"] == profile), None)
        if not one:
            raise AccountError(str(problem or tr("This account isn't there any more")))
        with self._lock:
            self._keep({**self._kept, **one, "out": None})
        self.on_change()

    def _is(self, one):
        """Whether this is whom the listener has chosen."""
        return one["id"] == self._kept["id"] or bool(one["handle"]) and one["handle"] == self._kept["handle"]

    def _people(self, cookies):
        """Everybody who belongs to a sign-in, and what went wrong, if something did."""
        def look(user):
            try:
                return self._channels(cookies, user), None
            except CatalogueError as problem:
                return [], problem
        with ThreadPoolExecutor(MOST) as pool:
            found = list(pool.map(look, range(MOST)))
        return [one for channels, _ in found for one in channels], next((problem for _, problem in found if problem), None)

    def _channels(self, cookies, user):
        signature = self._sign(cookies, user)
        try:
            found = [_read(item, user) for item in find_all(self._transport.as_somebody(signature, "account/accounts_list", {}), "accountItem")]
            if found:
                return found
            only = find(self._transport.as_somebody(signature, "account/account_menu", {}), "activeAccountHeaderRenderer")
            return [{**_read(only, user), "chosen": True}] if only else []
        except (SignedOut, Refused):
            return []

    # ---- whether it can still be used

    def wake(self):
        """When Musify starts. Nothing is asked for on the internet."""
        if self._kept and self._kept["out"] != "other":
            self._cookies = self._fetch()
            self._keep({**self._kept, "out": None if self._cookies else self._way()})

    def _way(self):
        return "browser" if self._kept["jar"] else "own"

    def _fetch(self):
        if self._kept["jar"]:
            found = self._look(jar=self._kept["jar"])
            return found.cookies if found else []
        try:
            return json.loads(self._place.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def refuse(self, signature):
        """YouTube didn't accept this one. A browser may have a newer one."""
        with self._lock:
            if not self._cookies or signature["Cookie"] != _header(self._cookies):
                return  # another request was here first
            self._refused, self._cookies = signature["Cookie"], self._fetch()
            if _header(self._cookies) == self._refused:
                self._cookies = []
            if not self._cookies:
                self._keep({**self._kept, "out": self._way()})
        self.on_change()

    def look_again(self):
        """Whether an account that couldn't be used is back."""
        if not self._kept or not self._kept["out"]:
            return
        with self._lock:
            fresh = self._fetch()
            if not fresh or _header(fresh) == self._refused:
                return
            self._cookies = fresh
        if self._kept["out"] == "other":
            try:
                if not self.is_the_same():
                    return
            except SignedOut:
                return
        self._keep({**self._kept, "out": None})
        self.on_change()

    def is_the_same(self):
        """Whether it is still the person who connected it. Somebody else's library must never get mixed with theirs."""
        while signature := self.signature():
            if any(map(self._is, self._channels(self._cookies, self._kept["user"]))):
                return True
            found, problem = self._people(self._cookies)
            if found or problem:
                break
            self.refuse(signature)  # nobody is signed in with this one any more
        else:
            raise SignedOut
        one = next(filter(self._is, found), None)
        if not one and problem:
            raise problem
        with self._lock:
            if one:  # the accounts of a browser can change places
                self._keep({**self._kept, "user": one["user"], "page": one["page"]})
            else:
                self._cookies = []
                self._keep({**self._kept, "out": "other"})
        self.on_change()
        return bool(one)


def _header(cookies):
    return "; ".join(f"{cookie['name']}={cookie['value']}" for cookie in cookies if cookie["domain"] in HOSTS and cookie["path"] in PATHS)


def _read(item, user):
    """An account or a channel, as the menu of YouTube Music shows it. `page` is only there for further channels."""
    name, handle, page = text_of(item.get("accountName")), text_of(item.get("channelHandle")), find(item, "pageId")
    person = next((value for value in find_all(item, "datasyncIdToken") if isinstance(value, str)), "").partition("||")[0]
    return {"id": person or find(item, "obfuscatedGaiaId") or page or handle or name, "name": name or "YouTube Music", "handle": handle,
            "picture": best_thumb(item.get("accountPhoto")), "user": user, "page": page, "chosen": item.get("isSelected") is True}
