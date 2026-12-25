"""Stands in for YouTube Music as people with an account see it, in the form of its real answers.

`post` takes the place of the connection to the internet. Whoever shows a valid signature is somebody; everybody else is a visitor,
to whom the pages of a library look empty.
"""

import dataclasses
import hashlib
import itertools

from tests.made_up import leads_to, picture, show_card

from musify.firefox import SignIn
from musify.youtube import Account
from musify.ytmusic import HttpTransport

ORIGIN = "https://music.youtube.com"
AT_ONCE = 3  # so many things are on one part of a page
NOW = 1_700_000_000


def cookie(name, value, **more):
    return {"name": name, "value": value, "domain": ".youtube.com", "path": "/", "expires": 3 * 10**9, "secure": True, "hidden": False, "same": "none", **more}


class Browser:
    """Stands in for Firefox. It shows its sign-in in the jar that is asked for."""

    def __init__(self):
        self.jars = {"first": "proof/1"}

    def __call__(self, jar=None):
        jar = jar or next(iter(self.jars), None)
        proof = self.jars.get(jar)
        return proof and SignIn("Firefox", [cookie("SAPISID", proof), cookie("SID", "sid")], jar)


def runs(*texts):
    return {"runs": [text if isinstance(text, dict) else {"text": text} for text in texts]}


@dataclasses.dataclass
class Channel:
    """Somebody's library. `page` is the number of a further channel that belongs to the same Google account."""

    name: str
    handle: str
    person: str
    page: str | None = None
    liked: list = dataclasses.field(default_factory=list)  # {"id", "title"}, the newest first
    albums: list = dataclasses.field(default_factory=list)
    artists: list = dataclasses.field(default_factory=list)
    podcasts: list = dataclasses.field(default_factory=list)
    playlists: list = dataclasses.field(default_factory=list)  # {"id", "title", "description", "own", "songs": [{"id", "title", "entry"}]}
    history: list = dataclasses.field(default_factory=list)  # [(day, [song])]


def connected(path, library, music, clock, browser=None):
    """The account of whoever has signed in, and what it asks through."""
    transport = HttpTransport(session=music, pause=0)
    account = Account(library, transport, path / "youtube.json", look=browser or Browser(), clock=clock)
    account.use_browser()
    return account, transport


class Answer:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


class FakeMusic:
    def __init__(self):
        self.ann = Channel("Ann Example", "@ann", "111")
        self.signed_in = {"proof/1": [[self.ann]]}  # what a browser shows: its Google accounts, each with its channels
        self.asked = []  # (endpoint, body, who)
        self.down = False
        self.numbers = itertools.count(1)
        self.strict = False  # it answers a wrong signature with an error, not as to a visitor

    # ---- who asks

    def who(self, headers):
        """The channel that a signature belongs to, or None."""
        headers = headers or {}
        shown = dict(part.split("=", 1) for part in headers.get("Cookie", "").split("; ") if "=" in part)
        proof = shown.get("SAPISID") or shown.get("__Secure-3PAPISID")
        time, _, seal = headers.get("Authorization", "").removeprefix("SAPISIDHASH ").partition("_")
        if not proof or seal != hashlib.sha1(f"{time} {proof} {ORIGIN}".encode()).hexdigest() or headers.get("X-Origin") != ORIGIN:
            return None
        accounts, number = self.signed_in.get(proof, []), int(headers.get("X-Goog-AuthUser", 0))
        if number >= len(accounts):
            return None
        return next((channel for channel in accounts[number] if channel.page == headers.get("X-Goog-PageId")), None)

    def post(self, address, params=None, json=None, headers=None, timeout=None):
        if self.down:
            raise ConnectionError("down")
        who = self.who(headers)
        if self.strict and "Authorization" in (headers or {}) and not who:
            return Answer(401, {})
        body = {name: value for name, value in json.items() if name != "context"}
        return Answer(200, self.answer(address.split("/v1/")[1], body, (params or {}).get("continuation"), who, headers))

    def answer(self, endpoint, body, token, who, headers=None):
        self.asked.append((endpoint, body, who and who.name))
        work = getattr(self, "_" + endpoint.replace("/", "_"), None)
        found = work(body, token, who, headers) if work else {}
        return {"responseContext": {"serviceTrackingParams": [{"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "1" if who else "0"}]}]}, **found}

    def done(self, *endpoints):
        """What was asked for at these places."""
        return [body for endpoint, body, _ in self.asked if endpoint in endpoints]

    # ---- accounts

    def _account_account_menu(self, _body, _token, who, _headers):
        header = {"header": {"activeAccountHeaderRenderer": {"accountName": runs(who.name), "channelHandle": runs(who.handle), "accountPhoto": self._face(who)}}} if who else {}
        return {"actions": [{"openPopupAction": {"popup": {"multiPageMenuRenderer": header}}}]}

    @staticmethod
    def _face(who):
        return {"thumbnails": [{"url": f"https://yt3.ggpht.com/{who.handle[1:]}=s108-c", "width": 108, "height": 108}]}

    def _account_accounts_list(self, _body, _token, who, headers):
        if not who:
            return {"actions": []}
        account = next(channels for accounts in self.signed_in.values() for channels in accounts if any(one is who for one in channels))
        items = [{"accountItem": {
            "accountName": {"simpleText": one.name}, "accountPhoto": self._face(one), "isSelected": one is who, "isDisabled": False, "hasChannel": True,
            "accountByline": {"simpleText": "12 subscribers"}, "channelHandle": {"simpleText": one.handle},
            "serviceEndpoint": {"selectActiveIdentityEndpoint": {"supportedTokens": [
                *([{"pageIdToken": {"pageId": one.page}}] if one.page else []),
                {"accountStateToken": {"hasChannel": True, "isMerged": False, "obfuscatedGaiaId": one.person}},
                {"datasyncIdToken": {"datasyncIdToken": f"{one.person}||"}}]}}}} for one in account]
        return {"actions": [{"getMultiPageMenuAction": {"menu": {"multiPageMenuRenderer": {"sections": [{"accountSectionListRenderer": {"contents": [
            {"accountItemSectionRenderer": {"contents": items}}]}}]}}}}]}

    # ---- the library

    def _browse(self, body, token, who, _headers):
        page = body.get("browseId")
        token = token or body.get("continuation")
        if token:
            page, _, start = token.rpartition("#")
            return self._part(page, int(start), who)
        if page.startswith("VL"):
            return self._playlist_page(page[2:], who)
        if page.startswith(("MPREb_", "MPSP", "UC")):
            return self._public_page(page, who)
        return self._part(page, 0, who)

    @staticmethod
    def _bookmark(on):
        return {"toggleButtonRenderer": {"isToggled": on, "defaultIcon": {"iconType": "BOOKMARK_BORDER"}, "toggledIcon": {"iconType": "BOOKMARK"}}}

    def _public_page(self, page, who):
        """An album, a podcast or an artist, with what the listener has to do with it."""
        if page.startswith("UC"):
            on = bool(who) and any(one["id"] == page for one in who.artists)
            return {"header": {"musicImmersiveHeaderRenderer": {"title": runs(f"Artist {page}"), "subscriptionButton": {"subscribeButtonRenderer": {"subscribed": on, "channelId": page}}}},
                    "contents": {"sectionListRenderer": {"contents": []}}}
        number = page.removeprefix("MPSP") if page.startswith("MPSP") else page.replace("MPREb_", "OLAK5uy_")
        on = bool(who) and any(one["id"] == page for one in who.albums + who.podcasts)
        play = {"musicPlayButtonRenderer": {"playNavigationEndpoint": {"watchEndpoint": {"playlistId": number}}}}
        header = {"musicResponsiveHeaderRenderer": {
            "title": runs(f"Page {page}"), "subtitle": runs("Album", " • ", "2020"), "straplineTextOne": runs({"text": "Ann Example", **leads_to("UCann", "ARTIST")}),
            "buttons": [self._bookmark(on), play], "description": {"musicDescriptionShelfRenderer": {
                "description": runs("About it"), "moreButton": {"toggleButtonRenderer": {"isToggled": False, "defaultIcon": {"iconType": "EXPAND"}}}}}}}
        return {"contents": {"twoColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {"contents": [header]}}}}],
                                                                "secondaryContents": {"sectionListRenderer": {"contents": [{"musicShelfRenderer": {"contents": []}}]}}}}}

    def _things(self, page, who):
        return {
            "FEmusic_liked_albums": lambda: [self._album(one) for one in who.albums],
            "FEmusic_library_corpus_artists": lambda: [self._artist(one) for one in who.artists],
            "FEmusic_library_non_music_audio_list": lambda: [show_card(one["title"], one["id"]) for one in who.podcasts],
            "FEmusic_liked_playlists": lambda: [self._new_playlist(), self._card("LM", "Liked Music", None), *[self._card(one["id"], one["title"], one, who) for one in who.playlists]],
        }[page]()

    def _part(self, page, start, who):
        """Part of a page: the first in one form, those that follow in another."""
        if page.startswith("VL"):
            rows = self._songs(page[2:], who)
            return {"onResponseReceivedActions": [{"appendContinuationItemsAction": {"continuationItems": self._with_more(page, rows, start)}}]}
        if page == "FEmusic_history":
            return self._history(who)
        if not who:
            return {"contents": {"singleColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {"contents": [
                {"itemSectionRenderer": {"contents": [{"messageRenderer": {"text": runs("Sign in to see your library")}}]}}]}}}}]}}}
        things = self._things(page, who)
        shelf, inside = ("musicShelfRenderer", "contents") if page.endswith("corpus_artists") else ("gridRenderer", "items")
        more = {"continuations": [{"nextContinuationData": {"continuation": f"{page}#{start + AT_ONCE}"}}]} if len(things) > start + AT_ONCE else {}
        part = {inside: things[start:start + AT_ONCE], **more}
        if start:
            return {"continuationContents": {shelf.replace("Renderer", "Continuation"): part}}
        content = [{shelf: part}] if things else [{"itemSectionRenderer": {"contents": [{"messageRenderer": {"text": runs("Nothing here yet")}}]}}]
        return {"contents": {"singleColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {"contents": content}}}}]}}}

    @staticmethod
    def _with_more(page, rows, start):
        more = [{"continuationItemRenderer": {"continuationEndpoint": {"continuationCommand": {"token": f"{page}#{start + AT_ONCE}"}}}}] if len(rows) > start + AT_ONCE else []
        return rows[start:start + AT_ONCE] + more

    @staticmethod
    def _album(one):
        return {"musicTwoRowItemRenderer": {
            "thumbnailRenderer": picture(one["id"]), "title": runs({"text": one["title"], **leads_to(one["id"], "ALBUM")}),
            "subtitle": runs("Album", " • ", {"text": "Ann Example", **leads_to("UCann", "ARTIST")}, " • ", "2020"), **leads_to(one["id"], "ALBUM"),
            "menu": {"menuRenderer": {"items": [{"toggleMenuServiceItemRenderer": {"defaultServiceEndpoint": {"likeEndpoint": {"status": "INDIFFERENT", "target": {"playlistId": one["list"]}}}}}]}}}}

    @staticmethod
    def _artist(one):
        return {"musicResponsiveListItemRenderer": {
            "thumbnail": picture(one["id"]), **leads_to(one["id"], "ARTIST"),
            "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": text}} for text in (runs(one["title"]), runs("1.2M subscribers"))]}}

    @staticmethod
    def _new_playlist():
        return {"musicTwoRowItemRenderer": {"title": runs("New playlist"), "navigationEndpoint": {"createPlaylistEndpoint": {}}}}

    @staticmethod
    def _card(number, title, one, who=None):
        """A playlist in the library. Only one's own can be deleted."""
        own = bool(one and one["own"])
        about = runs({"text": who.name if own else "Somebody Else", **leads_to("UCx", "USER_CHANNEL")}, " • ", f"{len(one['songs'])} tracks") if one else runs("Auto playlist")
        menu = [{"menuNavigationItemRenderer": {"text": runs("Shuffle play"), "navigationEndpoint": {"watchPlaylistEndpoint": {"playlistId": number}}}}]
        if own:
            menu.append({"menuNavigationItemRenderer": {"text": runs("Delete playlist"), "navigationEndpoint": {"confirmDialogEndpoint": {"content": {"confirmDialogRenderer": {
                "confirmButton": {"buttonRenderer": {"serviceEndpoint": {"deletePlaylistEndpoint": {"playlistId": number}}}}}}}}}})
        elif one:
            menu.append({"toggleMenuServiceItemRenderer": {"defaultServiceEndpoint": {"likeEndpoint": {"status": "INDIFFERENT", "target": {"playlistId": number}}}}})
        return {"musicTwoRowItemRenderer": {
            "thumbnailRenderer": picture(number), "title": runs({"text": title, **leads_to("VL" + number, "PLAYLIST")}), "subtitle": about,
            **leads_to("VL" + number, "PLAYLIST"), "menu": {"menuRenderer": {"items": menu}}}}

    # ---- playlists

    def _find(self, number, who):
        for one in who.playlists if who else ():
            if one["id"] == number:
                return one
        return next((one for accounts in self.signed_in.values() for channels in accounts for channel in channels for one in channel.playlists if one["id"] == number), None)

    def _songs(self, number, who):
        songs = who.liked if number == "LM" and who else (self._find(number, who) or {"songs": []})["songs"]
        own = number != "LM" and who and self._find(number, who) in who.playlists and self._find(number, who)["own"]
        return [self._song(one, number, own, who) for one in songs]

    @staticmethod
    def _song(one, number, own, who):
        watch = {"watchEndpoint": {"videoId": one["id"], "playlistId": number, "kind": {"musicVideoType": f"MUSIC_VIDEO_TYPE_{one.get('kind', 'ATV')}"}}}
        liked = bool(who) and any(song["id"] == one["id"] for song in who.liked)
        columns = [runs({"text": one["title"], "navigationEndpoint": watch}), runs({"text": "Ann Example", **leads_to("UCann", "ARTIST")}), runs({"text": "Long Roads", **leads_to("MPREb_1", "ALBUM")})]
        remove = {"playlistEditEndpoint": {"playlistId": number, "actions": [{"setVideoId": one.get("entry"), "action": "ACTION_REMOVE_VIDEO", "removedVideoId": one["id"]}]}}
        return {"musicResponsiveListItemRenderer": {
            "thumbnail": picture(one["id"]), "flexColumns": [{"musicResponsiveListItemFlexColumnRenderer": {"text": column}} for column in columns],
            "fixedColumns": [{"musicResponsiveListItemFixedColumnRenderer": {"text": runs("3:20")}}],
            "playlistItemData": {"videoId": one["id"], **({"playlistSetVideoId": one["entry"]} if one.get("entry") else {})},
            "menu": {"menuRenderer": {
                "items": [{"menuServiceItemRenderer": {"text": runs("Remove from playlist"), "serviceEndpoint": remove}}] if own else [],
                "topLevelButtons": [{"likeButtonRenderer": {"target": {"videoId": one["id"]}, "likeStatus": "LIKE" if liked else "INDIFFERENT", "likesAllowed": True}}]}}}}

    def _playlist_page(self, number, who):
        if number == "LM":
            if not who:
                return {"contents": {}}
            header, own = {"musicResponsiveHeaderRenderer": {"title": runs("Liked Music"), "secondSubtitle": runs("Auto playlist"), "thumbnail": picture("LM")}}, False
        else:
            one = self._find(number, who)
            if not one:
                return {"contents": {}}
            own = one["own"] and bool(who) and one in who.playlists
            header = {"musicResponsiveHeaderRenderer": {
                "thumbnail": picture(number), "title": runs(one["title"]), "secondSubtitle": runs(f"{len(one['songs'])} tracks", " • ", "10 minutes"),
                "facepile": {"avatarStackViewModel": {"text": {"content": who.name if own else "Somebody Else"}}},
                "buttons": [] if own else [self._bookmark(bool(who) and one in who.playlists)],
                "description": {"musicDescriptionShelfRenderer": {"description": runs(one.get("description", ""))}}}}
            if own:
                header = {"musicEditablePlaylistDetailHeaderRenderer": {
                    "header": header, "playlistId": number,
                    "editHeader": {"musicPlaylistEditHeaderRenderer": {"title": runs(one["title"]), "privacy": one.get("privacy", "PRIVATE")}}}}
        rows = self._with_more("VL" + number, self._songs(number, who), 0)
        return {"contents": {"twoColumnBrowseResultsRenderer": {
            "tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {"contents": [header]}}}}],
            "secondaryContents": {"sectionListRenderer": {"contents": [{"musicPlaylistShelfRenderer": {"playlistId": number, "contents": rows}}]}}}}}

    def _playlist_get_add_to_playlist(self, _body, _token, who, _headers):
        options = [{"playlistAddToOptionRenderer": {"playlistId": one["id"], "title": runs(one["title"])}} for one in who.playlists if one["own"]] if who else []
        return {"contents": [{"addToPlaylistRenderer": {"playlists": options}}]}

    def _playlist_create(self, body, _token, who, _headers):
        if not who:
            return {}
        number = f"PLnew{next(self.numbers)}"
        who.playlists.insert(0, {"id": number, "title": body["title"], "description": body.get("description", ""), "own": True, "privacy": body.get("privacyStatus"), "songs": []})
        for video in body.get("videoIds", []):
            self._add(who.playlists[0], video)
        return {"playlistId": number}

    def _playlist_delete(self, body, _token, who, _headers):
        if who:
            who.playlists[:] = [one for one in who.playlists if one["id"] != body["playlistId"]]
        return {}

    def _add(self, one, video):
        song = {"id": video, "title": f"Song {video}", "entry": f"SET{next(self.numbers):04}"}
        one["songs"].append(song)
        return song

    def _browse_edit_playlist(self, body, _token, who, _headers):
        one = who and next((one for one in who.playlists if one["id"] == body["playlistId"] and one["own"]), None)
        if not one:
            return {"status": "STATUS_FAILED"}
        songs, results = one["songs"], []
        there = {song["id"] for song in songs}
        if any(action.get("addedVideoId") in there and action.get("dedupeOption") != "DEDUPE_OPTION_SKIP" for action in body["actions"]):
            return {"status": "STATUS_FAILED"}
        for action in body["actions"]:
            kind = action["action"]
            if kind == "ACTION_ADD_VIDEO":
                song = self._add(one, action["addedVideoId"])
                results.append({"playlistEditVideoAddedResultData": {"videoId": song["id"], "setVideoId": song["entry"]}})
            elif kind == "ACTION_REMOVE_VIDEO":
                songs[:] = [song for song in songs if (song["entry"], song["id"]) != (action["setVideoId"], action["removedVideoId"])]
            elif kind == "ACTION_MOVE_VIDEO_BEFORE":
                moving = next(song for song in songs if song["entry"] == action["setVideoId"])
                songs.remove(moving)
                after = action.get("movedSetVideoIdSuccessor")
                songs.insert(next((i for i, song in enumerate(songs) if song["entry"] == after), len(songs)), moving)
            elif kind == "ACTION_SET_PLAYLIST_NAME":
                one["title"] = action["playlistName"]
            elif kind == "ACTION_SET_PLAYLIST_DESCRIPTION":
                one["description"] = action["playlistDescription"]
            else:
                raise AssertionError(kind)
        return {"status": "STATUS_SUCCEEDED", "playlistEditResults": results}

    # ---- likes, albums, artists

    def _song_named(self, video):
        return {"id": video, "title": f"Song {video}"}

    def _like_like(self, body, _token, who, _headers):
        target = body["target"]
        if who and "videoId" in target:
            if all(song["id"] != target["videoId"] for song in who.liked):
                who.liked.insert(0, self._song_named(target["videoId"]))
        elif who:
            self._keep_list(who, target["playlistId"])
        return {}

    @staticmethod
    def _keep_list(who, number):
        if number.startswith("OLAK5uy_"):
            who.albums.insert(0, {"id": number.replace("OLAK5uy_", "MPREb_"), "list": number, "title": f"Album {number[8:]}"})
        elif number.startswith("PLshow"):
            who.podcasts.insert(0, {"id": "MPSP" + number, "title": f"Podcast {number}"})
        else:
            who.playlists.insert(0, {"id": number, "title": f"List {number}", "own": False, "songs": []})

    def _like_removelike(self, body, _token, who, _headers):
        target = body["target"]
        if who and "videoId" in target:
            who.liked[:] = [song for song in who.liked if song["id"] != target["videoId"]]
        elif who:
            number = target["playlistId"]
            who.albums[:] = [one for one in who.albums if one["list"] != number]
            who.podcasts[:] = [one for one in who.podcasts if one["id"] != "MPSP" + number]
            who.playlists[:] = [one for one in who.playlists if one["id"] != number or one["own"]]
        return {}

    def _subscription_subscribe(self, body, _token, who, _headers):
        for number in body["channelIds"] if who else ():
            who.artists.insert(0, {"id": number, "title": f"Artist {number}"})
        return {}

    def _subscription_unsubscribe(self, body, _token, who, _headers):
        if who:
            who.artists[:] = [one for one in who.artists if one["id"] not in body["channelIds"]]
        return {}

    def _history(self, who):
        shelves = [{"musicShelfRenderer": {"title": runs(day), "contents": [self._song(song, "HISTORY", False, who) for song in songs]}} for day, songs in (who.history if who else [])]
        return {"contents": {"singleColumnBrowseResultsRenderer": {"tabs": [{"tabRenderer": {"content": {"sectionListRenderer": {"contents": shelves}}}}]}}}

    def _next(self, body, _token, who, _headers):
        """About one song: whether it is liked stands next to it."""
        liked = bool(who) and any(song["id"] == body["videoId"] for song in who.liked)
        return {"playerOverlays": {"playerOverlayRenderer": {"actions": [{"likeButtonRenderer": {
            "target": {"videoId": body["videoId"]}, "likeStatus": "LIKE" if liked else "INDIFFERENT", "likesAllowed": True}}]}}}
