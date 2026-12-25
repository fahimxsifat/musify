# SPDX-License-Identifier: MIT
"""The listener's own playlists that live in their account at YouTube Music.

A copy of each is kept here, so that they show at once, next to those of this computer. A change goes to the account
first, and the copy follows when that went well. YouTube Music's own pages may take minutes to show a change, so
what was changed here isn't read again right away.
"""

import collections
import contextlib
import threading
import time

from .holdings import AT_ONCE
from .library import SETTLING, covers_of, slim
from .words import tr
from .ytmusic import CatalogueError, Refused

FRESH = 30  # seconds after which a playlist is read again
SLOW = 120  # the same, after it was changed here
EMPTY = {"title": "", "description": "", "thumb": None, "covers": [], "count": 0, "said": 0, "read": 0, "edited": 0, "deleted": False}


class Lists:
    def __init__(self, library, holdings, clock=time.time):
        self.holdings = holdings
        self._library, self._clock = library, clock
        self._lock = threading.RLock()  # held while a copy is changed, but never while the account is asked
        self._running, self._done = collections.Counter(), collections.Counter()  # changes of each playlist

    # ---- showing them

    def __contains__(self, number):
        head, _ = self._library.list(number)
        return bool(head) and not head["deleted"]

    def all(self):
        """All of them without their songs, the last changed first."""
        heard = self._library.heard_from()
        found = [{**self._face(number, head), **heard.get(number, {})} for number, head in self._library.lists().items() if not head["deleted"]]
        return sorted(found, key=lambda one: one["changed"], reverse=True)

    @staticmethod
    def _face(number, head):
        thumb = {"thumb": head["thumb"]} if head["count"] and not head["covers"] else {}
        return {"type": "playlist", "id": number, "mine": True, **thumb, **{name: head[name] for name in ("title", "description", "covers", "count", "added", "changed")}}

    def open(self, number):
        """One with its songs. If they aren't known yet, the account is asked."""
        head, tracks = self._library.list(number)
        if not head or head["deleted"]:
            raise CatalogueError(tr("That playlist isn't available"))
        if tracks is None:
            found, _ = self._read(number)
            tracks = self._kept(found["tracks"])
            head = {**head, "title": found["title"], "description": found["description"], "covers": covers_of(tracks), "count": len(tracks)}
        return {**self._face(number, head), "tracks": tracks}

    # ---- what the account says

    def take(self, own):
        """These are the playlists that the account has now, the newest first. Returns whether that is any news."""
        news = []
        with self._lock:
            now, known = self._clock(), self._library.lists()
            for place, one in enumerate(own):
                head = known.pop(one["id"], None)
                if self._running[one["id"]] or head and now - head["edited"] < SETTLING:
                    continue
                if not head or head["deleted"]:
                    head = {**EMPTY, "added": now - place / 1000, "changed": now - place / 1000, "count": one["count"]}
                    news.append(one)
                elif (one["title"], one["count"]) != (head["title"], head["said"]):
                    head.update(changed=now, count=head["count"] if one["count"] == head["said"] else one["count"])
                    news.append(one)
                self._library.keep_head(one["id"], {**head, "title": one["title"], "thumb": one["thumb"], "said": one["count"]})
            for number, head in known.items():
                if now - head["edited"] >= SETTLING:
                    self._library.drop_list(number)
                    news.append(head)
        return bool(news)

    def renew(self, number):
        """Looks whether one was changed elsewhere, and returns that. A moment after the last look it doesn't look again."""
        head, _ = self._library.list(number)
        now = self._clock()
        if not head or head["deleted"] or now - head["read"] < FRESH or now - head["edited"] < SLOW:
            return False
        return self._read(number)[1]

    def _read(self, number):
        """What the account has, and whether that changed the copy."""
        with self._lock:
            before = self._running[number], self._done[number]
        found = self.holdings.content(number)
        with self._lock:
            if before != (0, self._done[number]) or self._running[number]:  # it may have been read before a change, and kept after it
                return found, False
            return found, self._take_over(number, found)

    def _take_over(self, number, found):
        with self._lock:
            head, old = self._library.list(number)
            if not head:
                return False
            tracks, now = self._kept(found["tracks"]), self._clock()
            new = old is not None and (self._outline(old), head["title"], head["description"]) != (self._outline(tracks), found["title"], found["description"])
            news = {"title": found["title"], "description": found["description"], "covers": covers_of(tracks), "count": len(tracks), "read": now}
            self._library.keep_list(number, {**head, **news, "changed": now if new else head["changed"]}, tracks)
            return new

    @staticmethod
    def _kept(tracks):
        return [{**slim(track), "entry": track["entry"]} for track in tracks]

    @staticmethod
    def _outline(tracks):
        return [(track["entry"], track["id"]) for track in tracks]

    # ---- changing them

    @contextlib.contextmanager
    def _changing(self, number):
        with self._lock:
            self._running[number] += 1
        try:
            yield
        finally:
            with self._lock:
                self._running[number] -= 1
                self._done[number] += 1

    def _change(self, number, work, more=0, **news):
        """`work` turns the songs of the copy into what they are now, and `more` is how many came. Without `work` they are no longer known."""
        with self._lock:
            head, tracks = self._library.list(number)
            tracks = work(tracks) if work and tracks is not None else None
            known = {} if tracks is None else {"covers": covers_of(tracks), "count": len(tracks)}
            now = self._clock()
            self._library.keep_list(number, {**head, "count": head["count"] + more, "said": head["said"] + more, "changed": now, "edited": now, **known, **news}, tracks)

    @staticmethod
    def _parts(things):
        return [things[start:start + AT_ONCE] for start in range(0, len(things), AT_ONCE)]

    def add(self, number, tracks, repeats=False):
        """Adds songs at the end. Without `repeats`, those that are there already are skipped."""
        added = 0
        with self._changing(number):
            for part in self._parts(list(tracks) if repeats else self._new(number, tracks)):
                try:
                    entries = self._send(number, part, repeats)
                except Refused:
                    if repeats:
                        raise
                    self._take_over(number, self.holdings.content(number))  # one was added elsewhere
                    if len(rest := self._new(number, part)) == len(part):
                        raise
                    entries, part = self._send(number, rest, repeats), rest
                self._append(number, part, entries)
                added += len(part)
        return {"added": added, "skipped": len(tracks) - added}

    def _new(self, number, tracks):
        there = {track["id"] for track in self._library.list(number)[1] or ()}
        return [track for track in {track["id"]: track for track in tracks}.values() if track["id"] not in there]

    def _send(self, number, tracks, repeats):
        return self.holdings.add(number, [track["id"] for track in tracks], repeats) if tracks else []

    def _append(self, number, tracks, entries):
        if len(entries) == len(tracks) and all(entries):
            new = [{**slim(track), "entry": entry} for track, entry in zip(tracks, entries, strict=True)]
            self._change(number, lambda old: old + new, len(tracks))
        elif tracks:
            self._change(number, None, len(tracks))

    def remove(self, number, entries):
        """Returns what `put_back` takes: the songs, and before which others they were."""
        chosen, removed, after = set(entries), [], None
        for track in reversed(self.open(number)["tracks"]):
            if track["entry"] in chosen:
                removed.insert(0, [track, after])
            else:
                after = track["entry"]
        with self._changing(number):
            for part in self._parts(self._outline(track for track, _ in removed)):
                self.holdings.remove(number, part)
                gone = {entry for entry, _ in part}
                self._change(number, lambda old, gone=gone: [track for track in old if track["entry"] not in gone], -len(part))
        return removed

    def put_back(self, number, removed):
        with self._changing(number):
            for part in self._parts(removed):
                entries = self._send(number, [track for track, _ in part], repeats=True)
                self._append(number, [track for track, _ in part], entries)
                there = {entry for entry, _ in self._outline(self._library.list(number)[1] or ())}
                self._arrange(number, [(entry, before) for entry, (_, before) in zip(entries, part, strict=False) if entry and before in there])

    def move(self, number, entries, before):
        """Puts songs, in that order, just before the entry `before`, or last when that is None."""
        order = [track["entry"] for track in self.open(number)["tracks"]]
        moving = [entry for entry in entries if entry in order]
        after = order[order.index(before):] if before in order else []
        goal = next((entry for entry in after if entry not in moving), None)
        rest = [entry for entry in order if entry not in moving]
        place = rest.index(goal) if goal else len(rest)
        if rest[:place] + moving + rest[place:] != order:
            with self._changing(number):
                self._arrange(number, [(entry, goal) for entry in moving])

    def _arrange(self, number, moves):
        for part in self._parts(moves):
            self.holdings.move(number, part)
            self._change(number, lambda old, part=part: self._moved(old, part))

    @staticmethod
    def _moved(tracks, moves):
        tracks = list(tracks)
        for entry, before in moves:
            if one := next((track for track in tracks if track["entry"] == entry), None):
                tracks.remove(one)
                tracks.insert(next((place for place, track in enumerate(tracks) if track["entry"] == before), len(tracks)), one)
        return tracks

    def edit(self, number, title, description):
        title, description = title.strip() or tr("Untitled playlist"), description.strip()
        with self._changing(number):
            self.holdings.edit(number, title, description)
            self._change(number, lambda old: old, title=title, description=description)

    def delete(self, number):
        with self._changing(number):
            self.holdings.delete(number)
            self._change(number, lambda old: old, deleted=True)

    def create(self, title, tracks=(), description=""):
        """Makes one that only the listener can see, and returns it."""
        title, description = title.strip() or self._library.free_title(), description.strip()
        number, now = self.holdings.create(title, description), self._clock()
        self._library.keep_list(number, {**EMPTY, "title": title, "description": description, "added": now, "changed": now, "edited": now, "read": now}, [])
        self.add(number, tracks, repeats=True)
        return self.open(number)
