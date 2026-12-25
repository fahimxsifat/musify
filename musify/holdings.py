# SPDX-License-Identifier: MIT
"""What the listener has in their account at YouTube Music: reading it, and changing it.

These are the pages of the library on its website, in the same form. They change now and then, and somebody's whole
library depends on them being read right: a page that breaks off, or that doesn't say whom it is for, is an error.
"""

import contextlib
import itertools

from .jsonpages import find, find_all, text_of
from .lines import how_many
from .words import tr
from .ytmusic import CatalogueError, Refused, knows_the_listener, next_token, parse_items, parse_row

PAGES = {
    "song": "VLLM",
    "album": "FEmusic_liked_albums",
    "artist": "FEmusic_library_corpus_artists",
    "podcast": "FEmusic_library_non_music_audio_list",
    "playlist": "FEmusic_liked_playlists",
}
SHELVES = ("musicPlaylistShelfRenderer", "musicShelfRenderer", "gridRenderer")
FURTHER = ("musicPlaylistShelfContinuation", "musicShelfContinuation", "gridContinuation", "appendContinuationItemsAction")
BY_ITSELF = {"LM", "SE", "RDPN"}  # liked songs, saved episodes and new episodes: YouTube Music fills these lists
SOME_SONG = "dQw4w9WgXcQ"  # it wants to know what is to be added before it says to which playlists something can be
AT_ONCE = 50  # changes
MOST_PARTS = 600  # of one page


class Holdings:
    def __init__(self, transport, catalogue):
        self._transport = transport
        self._catalogue = catalogue
        self._do = transport.as_listener  # for changes

    def _ask(self, endpoint, body, token=None):
        answer = self._transport.as_listener(endpoint, body, token)
        if not knows_the_listener(answer):
            raise CatalogueError(tr("YouTube Music sent an unreadable answer"))
        return answer

    # ---- reading

    def _contents(self, page):
        """The first part of a page, and then all its rows or cards, however many parts it has."""
        answer = self._ask("browse", {"browseId": page})
        yield answer
        part = self._shelf(answer, SHELVES)
        seen = set()
        while part:
            rows = part.get("contents") or part.get("items") or part.get("continuationItems") or []
            yield rows
            following, old = next_token([row for row in rows if "continuationItemRenderer" in row]), next_token(part.get("continuations", []))
            token = following or old
            if not token:
                return
            if token in seen or len(seen) == MOST_PARTS:
                raise CatalogueError(tr("YouTube Music sent an unreadable answer"))
            seen.add(token)
            part = self._shelf(self._ask("browse", {"continuation": following}) if following else self._ask("browse", {}, old), FURTHER)
            if part is None:
                raise CatalogueError(tr("YouTube Music sent only a part of your library"))

    @staticmethod
    def _shelf(answer, names):
        return next((found for name in names if (found := find(answer, name)) is not None), None)

    def _rows(self, page, whole=True):
        _, *parts = itertools.islice(self._contents(page), None if whole else 2)
        return [row for part in parts for row in part]

    def all(self, kind, whole=True):
        """Everything of one kind, the newest first, or only the first part of it. Of the playlists, only those of other people."""
        if kind == "playlist":
            return self.playlists()[1]
        wanted = "track" if kind == "song" else kind
        rows = [(row, item) for row in self._rows(PAGES[kind], whole) for item in parse_items([row]) if item["type"] == wanted and item.get("kind") != "episode"]
        return [{**item, "playlistId": self._as_playlist(row)} if kind == "album" else item for row, item in rows]

    @staticmethod
    def _as_playlist(card):
        """An album is also a playlist, and only as such it can be saved."""
        return next((number for number in find_all(card, "playlistId") if number.startswith("OLAK5uy_")), None)

    def playlists(self):
        """The listener's own playlists, and those of others."""
        cards = [(card, item) for card in self._rows(PAGES["playlist"]) for item in parse_items([card]) if item["type"] == "playlist" and item["id"] not in BY_ITSELF]
        may = set()
        if cards:
            with contextlib.suppress(Refused):
                may = {one.get("playlistId") for one in find_all(self._ask("playlist/get_add_to_playlist", {"videoIds": [SOME_SONG]}), "playlistAddToOptionRenderer")}
        own, others = [], []
        for card, item in cards:
            if item["id"] in may or any(True for name in ("deletePlaylistEndpoint", "playlistEditorEndpoint") for _ in find_all(card, name)):
                own.append({"id": item["id"], "title": item["title"], "thumb": item["thumb"], "count": how_many(item["subtitle"]) or 0})
            else:
                others.append(item)
        return own, others

    def content(self, playlist_id):
        """One of the listener's playlists with all its songs. `entry` is the number of a song in it."""
        first, *parts = self._contents("VL" + playlist_id)
        header = find(first, "musicResponsiveHeaderRenderer") or find(first, "musicDetailHeaderRenderer")
        if not header:
            raise CatalogueError(tr("That playlist isn't available"))
        rows = [row["musicResponsiveListItemRenderer"] for part in parts for row in part if "musicResponsiveListItemRenderer" in row]
        tracks = [{**track, "entry": self._entry(row)} for row in rows if (track := parse_row(row)) and track["type"] == "track"]
        return {"title": text_of(header.get("title")), "description": text_of(find(header.get("description", {}), "description") or header.get("description")), "tracks": tracks}

    @staticmethod
    def _entry(row):
        return row.get("playlistItemData", {}).get("playlistSetVideoId") or find(row.get("menu", {}), "setVideoId")

    def history(self):
        """What was heard, on every device, in parts such as "Today"."""
        shelves = find_all(self._ask("browse", {"browseId": "FEmusic_history"}), "musicShelfRenderer")
        parts = ({"title": text_of(shelf.get("title")), "items": [item for item in parse_items(shelf.get("contents", [])) if item["type"] == "track"]} for shelf in shelves)
        return [part for part in parts if part["items"]]

    def has(self, kind, number):
        """Whether one thing is there. None when that can't be found out."""
        try:
            if kind == "song":
                status = find(self._ask("next", {"videoId": number, "isAudioOnly": True}).get("playerOverlays"), "likeStatus")
                return None if status is None else status == "LIKE"
            answer = self._ask("browse", {"browseId": "VL" + number if kind == "playlist" else number})
        except Refused:
            return None
        if kind == "artist":
            return find(answer, "subscribed")
        header = find(answer, "musicResponsiveHeaderRenderer") or {}
        marks = [button["isToggled"] for button in find_all(header.get("buttons"), "toggleButtonRenderer")
                 if "BOOKMARK" in find(button.get("defaultIcon"), "iconType", "") and "isToggled" in button]
        return marks[0] if marks else None

    # ---- changing

    def put(self, kind, item, on):
        """Likes, saves or follows something, or no longer."""
        if kind == "artist":
            self._do("subscription/subscribe" if on else "subscription/unsubscribe", {"channelIds": [item["id"]]})
            return
        if kind == "song":
            target = {"videoId": item["id"]}
        elif kind == "album":
            target = {"playlistId": item.get("playlistId") or self._catalogue.album(item["id"])["playlistId"]}
        else:
            target = {"playlistId": item["id"].removeprefix("MPSP")}
        self._do("like/like" if on else "like/removelike", {"target": target})

    def create(self, title, description=""):
        """A new playlist that only the listener can see."""
        number = self._do("playlist/create", {"title": title, "description": description, "privacyStatus": "PRIVATE"}).get("playlistId")
        if not number:
            raise Refused(tr("YouTube Music didn't make the playlist"))
        return number

    def delete(self, playlist_id):
        self._do("playlist/delete", {"playlistId": playlist_id})

    def _edit(self, playlist_id, actions):
        results = []
        for start in range(0, len(actions), AT_ONCE):
            answer = self._do("browse/edit_playlist", {"playlistId": playlist_id, "actions": actions[start:start + AT_ONCE]})
            if answer.get("status") != "STATUS_SUCCEEDED":
                raise Refused(tr("YouTube Music didn't change the playlist"))
            results += answer.get("playlistEditResults") or []
        return results

    def add(self, playlist_id, video_ids, repeats=False):
        """Adds songs, and returns which entries they became. Without `repeats` it is refused if one of them is there already."""
        more = {"dedupeOption": "DEDUPE_OPTION_SKIP"} if repeats else {}  # what is skipped is the check
        results = self._edit(playlist_id, [{"action": "ACTION_ADD_VIDEO", "addedVideoId": number, **more} for number in video_ids])
        return [one.get("setVideoId") for one in find_all(results, "playlistEditVideoAddedResultData")]

    def remove(self, playlist_id, entries):
        """`entries` are pairs: the number of the entry, and of its song."""
        self._edit(playlist_id, [{"action": "ACTION_REMOVE_VIDEO", "setVideoId": entry, "removedVideoId": number} for entry, number in entries])

    def move(self, playlist_id, moves):
        """`moves` are pairs, done one after the other: an entry, and the one it goes before, or None to be the last."""
        self._edit(playlist_id, [{"action": "ACTION_MOVE_VIDEO_BEFORE", "setVideoId": entry, **({"movedSetVideoIdSuccessor": before} if before else {})} for entry, before in moves])

    def edit(self, playlist_id, title, description):
        self._edit(playlist_id, [{"action": "ACTION_SET_PLAYLIST_NAME", "playlistName": title}, {"action": "ACTION_SET_PLAYLIST_DESCRIPTION", "playlistDescription": description}])
