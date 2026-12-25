"""The catalogue parser, checked against recorded YouTube Music pages."""

import datetime
import json
import re
import tracemalloc

import pytest

from tests.conftest import fixture
from musify.jsonpages import find, find_all
from musify.ytmusic import Catalogue, CatalogueError, Refused, clean_title, sized_thumb
from tests.made_up import artist_page, episode, episode_row, found, leads_to, more_episodes, one_episode, panel_row, podcast_page, row, sections, show_card, show_link, show_row


def always(name):
    return [(lambda *_: True, name)]


def browse(browse_id):
    return lambda endpoint, body, cont: endpoint == "browse" and body.get("browseId") == browse_id


def lyrics_page(words="One\r\nTwo", source="Source: LyricFind"):
    return {"contents": {"sectionListRenderer": {"contents": [{"musicDescriptionShelfRenderer": {
        "description": {"runs": [{"text": words}]}, "footer": {"runs": [{"text": source}]}}}]}}}


def test_the_lyrics_of_youtube_music_come_with_their_credit(transport):
    asked = transport([(lambda e, *_: e == "next", "next_radio"), (browse("MPLYt_K8qWMWVqXGi-8"), lambda: lyrics_page())])
    assert Catalogue(asked).lyrics("5NV6Rdv1a3I") == {"synced": [], "plain": "One\nTwo", "instrumental": False, "source": "LyricFind"}


@pytest.mark.parametrize("credit, source", [
    ("Fuente: Musixmatch", "Musixmatch"), ("提供元: LyricFind", "LyricFind"), ("来源：Musixmatch", "Musixmatch"), ("Källa: A: B", "A: B"), ("LyricFind", "LyricFind"), ("", "YouTube Music"),
])
def test_the_credit_in_other_languages(transport, credit, source):
    asked = transport([(lambda e, *_: e == "next", "next_radio"), (lambda *_: True, lambda: lyrics_page(source=credit))])
    assert Catalogue(asked).lyrics("5NV6Rdv1a3I")["source"] == source


def test_not_every_song_has_lyrics_there(transport):
    nothing = {"contents": {"messageRenderer": {"text": {"runs": [{"text": "Lyrics not available"}]}}}}
    for page in (lambda: nothing, lambda: lyrics_page(words="")):
        assert Catalogue(transport([(lambda e, *_: e == "next", "next_radio"), (lambda e, *_: e == "browse", page)])).lyrics("x") is None
    without = {"contents": {}}
    assert Catalogue(transport([(lambda e, *_: e == "next", lambda: without)])).lyrics("x") is None


def test_remembered_pages_take_little_room():
    """As Python has it, a page is seven times as large as the text it came from."""
    page = json.dumps({"rows": [{"title": f"Song {n}", "links": [{"id": str(n)}]} for n in range(3000)]})
    catalogue = Catalogue(lambda _endpoint, _body, _continuation: json.loads(page))
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        for n in range(10):
            assert catalogue._ask("browse", {"browseId": str(n)}) == json.loads(page)
        taken = tracemalloc.get_traced_memory()[0] - before
    finally:
        tracemalloc.stop()
    assert taken < 3 * len(page), "ten pages in the room of three"
    assert catalogue._ask("browse", {"browseId": "3"}) == json.loads(page)


def test_cover_urls_are_resized():
    url = "https://lh3.googleusercontent.com/abc=w120-h120-l90-rj"
    assert sized_thumb(url, 544) == "https://lh3.googleusercontent.com/abc=w544-h544-l90-rj"


def test_video_stills_are_left_alone():
    url = "https://i.ytimg.com/vi/x/hqdefault.jpg?sqp=1"
    assert sized_thumb(url, 544) == url


class TestSongs:
    def test_song_search_gives_playable_tracks(self, transport):
        page = Catalogue(transport(always("search_songs"))).search_kind("daft punk", "songs")
        track = page["items"][0]
        assert track["type"] == "track"
        assert track["id"] == "_vOcbrUsmjM"
        assert track["title"] == "The Game of Love"
        assert track["artists"] == [{"name": "Daft Punk", "id": "UCRr1xG_2WIDs18a6cIiCxeA"}]
        assert track["album"] == {"name": "Random Access Memories", "id": "MPREb_K8qWMWVqXGi"}
        assert track["duration"] == 323
        assert track["thumb"].startswith("https://")
        assert track["kind"] == "song"

    def test_song_search_can_continue(self, transport):
        cat = Catalogue(transport([
            (lambda e, b, c: c is None, "search_songs"),
            (lambda e, b, c: c is not None, "songs_more"),
        ]))
        first = cat.search_kind("daft punk", "songs")
        assert first["next"]
        more = cat.search_kind("daft punk", "songs", first["next"])
        assert more["items"] and more["items"][0]["type"] == "track"

    def test_videos_are_marked_as_videos_with_an_artist(self, transport):
        page = Catalogue(transport(always("search_videos"))).search_kind("daft punk", "videos")
        track = page["items"][0]
        assert track["kind"] == "video"
        assert track["artists"][0]["name"] == "Daft Punk"
        assert track["album"] is None

    def test_unknown_search_kind_is_refused(self, transport):
        with pytest.raises(ValueError):
            Catalogue(transport([])).search_kind("x", "smells")


class TestOtherKinds:
    def test_albums(self, transport):
        item = Catalogue(transport(always("search_albums"))).search_kind("daft punk", "albums")["items"][0]
        assert (item["type"], item["id"], item["title"]) == ("album", "MPREb_K8qWMWVqXGi", "Random Access Memories")
        assert item["artists"][0]["name"] == "Daft Punk"
        assert item["year"] == "2013"
        assert item["kind"] == "Album"

    def test_artists(self, transport):
        item = Catalogue(transport(always("search_artists"))).search_kind("daft punk", "artists")["items"][0]
        assert (item["type"], item["id"], item["title"]) == ("artist", "UCRr1xG_2WIDs18a6cIiCxeA", "Daft Punk")
        assert item["subtitle"] == "75.7M monthly audience"

    def test_playlists_drop_the_browse_prefix(self, transport):
        item = Catalogue(transport(always("search_playlists"))).search_kind("daft punk", "playlists")["items"][0]
        assert item["type"] == "playlist"
        assert item["id"] == "PLoQ2yyK6btZ8tlpaz4E2owmMT9yOUNM1q"
        assert item["author"] == "Hana Brook"


class TestSearchEverything:
    @pytest.fixture
    def result(self, transport):
        def params(prefix):
            return lambda e, b, c: (b.get("params") or "").startswith(prefix)
        cat = Catalogue(transport([
            (lambda e, b, c: "params" not in b, "search_top"),
            (params("EgWKAQII"), "search_songs"),
            (params("EgWKAQIY"), "search_albums"),
            (params("EgWKAQIg"), "search_artists"),
            (params("EgeKAQQo"), "search_playlists"),
            (params("EgWKAQIQ"), "search_videos"),
        ]))
        return cat.search("daft punk get lucky")

    def test_top_result_is_the_highlighted_card(self, result):
        assert result["top"]["type"] == "track"
        assert result["top"]["id"] == "4D7u5KF7SP8"
        assert result["top"]["duration"] == 370
        assert [a["name"] for a in result["top"]["artists"]] == ["Daft Punk", "Pharrell Williams", "Nile Rodgers"]

    def test_every_kind_is_present(self, result):
        for kind in ("songs", "albums", "artists", "playlists", "videos"):
            assert result[kind], kind

    def test_one_failing_kind_does_not_spoil_the_rest(self, transport):
        def boom():
            raise CatalogueError("no")
        cat = Catalogue(transport([
            (lambda e, b, c: (b.get("params") or "").startswith("EgWKAQIY"), boom),
            (lambda *_: True, "search_songs"),
        ]))
        result = cat.search("x")
        assert result["albums"] == []
        assert result["songs"]

    def test_when_everything_fails_the_error_is_reported(self, transport):
        def boom():
            raise CatalogueError("offline")
        with pytest.raises(CatalogueError):
            Catalogue(transport([(lambda *_: True, boom)])).search("x")


def test_suggestions_give_queries_and_direct_matches(transport):
    result = Catalogue(transport(always("suggest"))).suggestions("daft")
    assert "daft punk" in result["queries"]
    assert any(i["type"] == "artist" and i["title"] == "Daft Punk" for i in result["items"])


class TestHome:
    def test_sections_have_titles_and_items(self, transport):
        page = Catalogue(transport(always("home"))).home()
        titles = [s["title"] for s in page["sections"]]
        assert "Song mixes" in titles
        songs = next(s for s in page["sections"] if s["title"] == "Song mixes")
        assert songs["items"][0]["type"] == "track"
        assert songs["items"][0]["album"]["name"] == "Under the Mistletoe"

    def test_home_continues(self, transport):
        cat = Catalogue(transport([
            (lambda e, b, c: c is None, "home"),
            (lambda e, b, c: c is not None, "home_more"),
        ]))
        page = cat.home()
        assert page["next"]
        assert cat.home(page["next"])["sections"]

    def test_home_has_moods_to_choose_from(self, transport):
        moods = Catalogue(transport(always("home"))).home()["moods"]
        assert [mood["title"] for mood in moods] == [
            "Sleep", "Relax", "Energize", "Workout", "Romance", "Sad", "Commute", "Feel good", "Party", "Focus"], "podcasts have a page of their own"
        assert len({mood["params"] for mood in moods}) == 10

    def test_a_mood_has_shelves_of_its_own(self, transport):
        asked = transport([(lambda e, b, c: c is None, "home"), (lambda e, b, c: c is not None, "home_more")])
        cat = Catalogue(asked)
        sleep = cat.home()["moods"][0]["params"]
        page = cat.home(mood=sleep)
        assert asked.calls[-1][1] == {"browseId": "FEmusic_home", "params": sleep}
        assert cat.home(page["next"])["sections"], "and they go on like those without a mood"


class TestExplore:
    def test_moods_are_grouped(self, transport):
        groups = Catalogue(transport(always("moods"))).moods()
        assert [g["title"] for g in groups] == ["Moods & moments", "Genres"]
        first = groups[0]["items"][0]
        assert first["title"] == "Chill"
        assert first["params"]
        colours = [item["color"] for group in groups for item in group["items"]]
        assert all(re.fullmatch("#[0-9a-f]{6}", colour) for colour in colours) and len(set(colours)) > 5

    def test_a_mood_page_has_playlists(self, transport):
        page = Catalogue(transport(always("mood"))).mood("ggMP")
        assert page["sections"][0]["title"] == "Feel-good music"
        assert page["sections"][0]["items"][0]["type"] == "playlist"

    def test_new_releases_are_albums(self, transport):
        sections = Catalogue(transport(always("newrel"))).new_releases()["sections"]
        albums = next(s for s in sections if s["title"] == "Albums & singles")
        album = next(i for i in albums["items"] if i["title"] == "Feature Presentation")
        assert album["type"] == "album"
        assert album["artists"][0]["name"] == "CZARFACE"

    def test_charts_of_the_chosen_country(self, transport):
        call = transport(always("charts"))
        Catalogue(call).charts()
        call.region = "DE"
        Catalogue(call).charts()
        assert [body.get("formData") for _, body, _ in call.calls] == [None, {"selectedValues": ["DE"]}]

    def test_an_answer_from_before_a_change_is_not_remembered(self, transport):
        def answer():
            if len(call.calls) == 1:
                catalogue.forget()  # another country is chosen while the first answer is on its way
            return fixture("charts")
        call = transport([(lambda *_: True, answer)])
        catalogue = Catalogue(call)
        catalogue.charts()
        catalogue.charts()
        catalogue.charts()
        assert len(call.calls) == 2

    def test_charts_leave_out_podcasts(self, transport):
        sections = Catalogue(transport(always("charts"))).charts()["sections"]
        titles = [s["title"] for s in sections]
        assert "Top artists" in titles
        assert not any("podcast" in t.lower() for t in titles)


class TestArtist:
    @pytest.fixture
    def page(self, transport):
        return Catalogue(transport(always("artist"))).artist("UCRr1xG_2WIDs18a6cIiCxeA")

    def test_header(self, page):
        assert page["title"] == "Daft Punk"
        assert page["listeners"] == "75.7M monthly audience"
        assert "electronic music duo" in page["description"]
        assert page["thumb"].startswith("https://")

    def test_top_songs_lead_to_the_full_list(self, page):
        assert len(page["songs"]) == 5
        assert page["songs"][0]["type"] == "track"
        assert page["songs"][0]["plays"] == "1.2B", "the heading says what is counted"
        assert page["songsPlaylist"].startswith("OLAK5uy")

    def test_shelves(self, page):
        titles = [s["title"] for s in page["sections"]]
        assert titles[:2] == ["Albums", "Singles & EPs"]
        albums = page["sections"][0]
        assert albums["more"]["browseId"].startswith("MPAD")
        assert albums["items"][0]["year"] == "2023"

    def test_albums_without_an_artist_get_the_page_artist(self, page):
        assert page["sections"][0]["items"][0]["artists"][0]["name"] == "Daft Punk"

    def test_somebody_who_makes_podcasts(self, transport):
        """The episodes are a shelf like the others, not songs."""
        page = Catalogue(transport([(lambda *_: True, lambda: artist_page(Latest_episodes=[episode("a", "Owls")], Podcasts=[show_card()]))])).artist("UCann")
        assert (page["songs"], page["songsPlaylist"]) == ([], None)
        assert [s["title"] for s in page["sections"]] == ["Latest episodes", "Podcasts"]

    def test_all_albums(self, transport):
        page = Catalogue(transport(always("artist_albums"))).more("MPADUCx", "abc")
        assert page["sections"][0]["items"][0]["type"] == "album"
        assert page["next"] is None

    def test_a_long_list_of_albums_comes_in_parts(self, transport):
        asked = transport([(lambda e, b, c: c is not None, "more_rest"), (lambda *_: True, "more_long")])
        catalogue = Catalogue(asked)
        page = catalogue.more("MPADUCx", "abc")
        assert len(page["sections"][0]["items"]) == 4
        rest = catalogue.more_rest(page["next"])
        assert [i["type"] for i in rest["items"]] == ["album"] * 3
        assert rest["next"] is None
        assert asked.calls[-1][2] == page["next"]

    def test_a_page_youtube_fails_to_make_is_a_problem_and_not_remembered(self, transport):
        asked = transport(always("more_refused"))
        catalogue = Catalogue(asked)
        for _ in range(2):
            with pytest.raises(CatalogueError, match="YouTube Music can't show this list"):
                catalogue.more("MPADUCx", "abc")
        assert len(asked.calls) == 2


class TestAlbum:
    @pytest.fixture
    def page(self, transport):
        return Catalogue(transport([
            (browse("MPREb_K8qWMWVqXGi"), "album"),
            (lambda e, b, c: b["browseId"].startswith("VLOLAK5uy"), "album_audio"),
        ])).album("MPREb_K8qWMWVqXGi")

    def test_header(self, page):
        assert page["title"] == "Random Access Memories"
        assert page["artists"] == [{"name": "Daft Punk", "id": "UCRr1xG_2WIDs18a6cIiCxeA"}]
        assert page["year"] == "2013"
        assert page["kind"] == "Album"
        assert page["playlistId"].startswith("OLAK5uy")

    def test_tracks_inherit_the_album_and_its_cover(self, page):
        track = page["tracks"][1]
        assert track["title"] == "The Game of Love"
        assert track["album"] == {"name": "Random Access Memories", "id": "MPREb_K8qWMWVqXGi"}
        assert track["thumb"] == page["thumb"]
        assert track["duration"] == 323
        assert track["artists"][0]["name"] == "Daft Punk"
        assert track["number"] == 2

    def test_the_artists_own_channel_is_the_artist(self, transport):
        """In some languages an album says of some of its songs who has uploaded them: the channel that YouTube makes for an artist."""
        page = fixture("album")
        first, second, third, *_ = find_all(page, "musicResponsiveListItemRenderer")
        first["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"] = {"runs": [{"text": "傻瓜龐克 - 主題"}]}
        second["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"] = {"runs": [{"text": "Somebody Else"}]}
        third["flexColumns"][1]["musicResponsiveListItemFlexColumnRenderer"]["text"] = {"runs": [{"text": "Daft Punk"}, {"text": " & "}, {"text": "Somebody Else"}]}
        tracks = Catalogue(transport([(browse("MPREb_x"), lambda: page), (lambda *_: True, lambda: {})])).album("MPREb_x")["tracks"]
        punk, other = {"name": "Daft Punk", "id": "UCRr1xG_2WIDs18a6cIiCxeA"}, {"name": "Somebody Else", "id": None}
        assert [track["artists"] for track in tracks[:3]] == [[punk], [other], [punk, other]], "not every name has a link"

    def test_studio_audio_is_used_instead_of_music_videos(self, page):
        assert [t["id"] for t in page["tracks"][:2]] == ["zKSsP2084nU", "_vOcbrUsmjM"]
        assert all(t["kind"] == "song" for t in page["tracks"])

    def test_the_album_still_opens_without_the_audio_list(self, transport):
        def boom():
            raise CatalogueError("no")
        page = Catalogue(transport([
            (browse("MPREb_K8qWMWVqXGi"), "album"),
            (lambda *_: True, boom),
        ])).album("MPREb_K8qWMWVqXGi")
        assert page["tracks"][1]["id"] == "ajGKWk0auOc"


class TestPlaylist:
    def test_header_and_tracks(self, transport):
        page = Catalogue(transport(always("playlist"))).playlist("PLoQ2yyK6btZ8tlpaz4E2owmMT9yOUNM1q")
        assert page["title"].startswith("Daft punk")
        assert page["author"] == "Hana Brook"
        assert page["tracks"][0]["title"].startswith("Instant Crush")
        assert [a["name"] for a in page["tracks"][0]["artists"]] == ["Daft Punk", "Julian Casablancas"]
        assert page["tracks"][0]["album"]["name"] == "Random Access Memories"
        assert page["tracks"][0]["duration"] == 338
        assert page["count"] == 52

    def test_asks_with_the_browse_prefix(self, transport):
        fake = transport(always("playlist"))
        Catalogue(fake).playlist("PLabc")
        assert fake.calls[0][1]["browseId"] == "VLPLabc"

    def test_long_playlists_continue(self, transport):
        cat = Catalogue(transport([
            (lambda e, b, c: "browseId" in b, "playlist_long"),
            (lambda e, b, c: "continuation" in b, "playlist_more"),
        ]))
        page = cat.playlist("PLlong")
        assert len(page["tracks"]) == 3 and page["next"]
        more = cat.playlist_more(page["next"])
        assert len(more["tracks"]) == 3 and more["next"]


class TestRadio:
    def test_similar_songs(self, transport):
        fake = transport(always("next_radio"))
        page = Catalogue(fake).radio("4D7u5KF7SP8")
        assert fake.calls[0][1]["playlistId"] == "RDAMVM4D7u5KF7SP8"
        track = page["tracks"][1]
        assert track["id"] == "wU26xVT_vBU"
        assert track["artists"][0]["name"] == "Daft Punk"
        assert track["album"]["name"] == "One More Time"
        assert track["duration"] == 321

    def test_radio_continues(self, transport):
        cat = Catalogue(transport([
            (lambda e, b, c: c is None, "next_radio"),
            (lambda e, b, c: c is not None, "radio_more"),
        ]))
        page = cat.radio("4D7u5KF7SP8")
        assert cat.radio("4D7u5KF7SP8", page["next"])["tracks"]


class TestAlternatives:
    """When a song refuses to play, another upload of the same recording is used."""

    TRACK = {"id": "gone", "title": "The Game of Love", "duration": 323,
             "artists": [{"name": "Daft Punk", "id": None}]}

    def test_finds_the_same_song(self, transport):
        found = Catalogue(transport(always("search_songs"))).alternatives(self.TRACK)
        assert found[0]["id"] == "_vOcbrUsmjM"

    def test_never_offers_the_upload_that_failed(self, transport):
        track = {**self.TRACK, "id": "_vOcbrUsmjM"}
        found = Catalogue(transport(always("search_songs"))).alternatives(track)
        assert all(t["id"] != "_vOcbrUsmjM" for t in found)

    def test_never_offers_a_different_song(self, transport):
        track = {**self.TRACK, "title": "Something Else Entirely"}
        assert Catalogue(transport(always("search_songs"))).alternatives(track) == []

    def test_never_offers_another_version(self, transport):
        track = {"id": "x", "title": "Smells Like Rain", "duration": 200, "artists": [{"name": "Ann", "id": None}]}
        rows = [row("live", "Smells Like Rain (Live)", length="3:21"), row("slow", "smells like rain - slowed + reverb", length="3:22"), row("right", "Smells Like Rain (Official Audio)", length="3:23")]
        others = Catalogue(transport([(lambda *_: True, lambda: found(*rows))])).alternatives(track)
        assert [other["id"] for other in others] == ["right"]


class TestPodcasts:
    SHOW = {"type": "podcast", "id": "MPSPPLnight", "title": "Night Talk", "artists": [{"name": "Ann Example", "id": "UCann", "channel": True}], "thumb": "https://i.ytimg.com/MPSPPLnight.jpg"}
    BY = [{"name": "Night Talk", "id": "MPSPPLnight"}]

    @pytest.fixture(autouse=True)
    def christmas(self, monkeypatch):
        monkeypatch.setattr("musify.lines.today", lambda: datetime.date(2026, 12, 24))

    @staticmethod
    def catalogue(transport, answer):
        return Catalogue(transport([(lambda *_: True, answer)]))

    def test_the_page_of_a_podcast(self, transport):
        page = self.catalogue(transport, lambda: podcast_page(episode("new", "Owls", "4h ago", "1 hr 5 min", "Who is awake?"), episode("old", "Bats", "Dec 12, 2025", "44 min"), token="more")).podcast("MPSPPLnight")
        assert {key: page[key] for key in self.SHOW} == self.SHOW
        assert (page["description"], page["next"]) == ("Two people talk about the night.", "more")
        assert page["episodes"][0] == {
            "type": "track", "id": "new", "title": "Owls", "artists": self.BY, "album": None, "thumb": "https://i.ytimg.com/new.jpg", "duration": 3900, "explicit": False,
            "kind": "episode", "plays": "4.8K", "published": "2026-12-24", "description": "Who is awake?"}
        assert [(e["published"], e["duration"]) for e in page["episodes"][1:]] == [("2025-12-12", 2640)]

    def test_a_long_story_is_cut_short(self, transport):
        """What is written about an episode can fill pages, and a list has room for two lines of it."""
        about = "Who is awake at night?\n\n" + "Owls and   bats. " * 100
        told = self.catalogue(transport, lambda: podcast_page(episode("new", "Owls", about=about))).podcast("MPSPPLnight")["episodes"][0]["description"]
        assert told.startswith("Who is awake at night? Owls and bats. Owls")
        assert 300 < len(told) <= 400 and told.endswith("bats.…")

    def test_more_episodes(self, transport):
        asked = transport([(lambda *_: True, lambda: more_episodes(episode("older", "Foxes"), token="and more"))])
        part = Catalogue(asked).podcast_more("more", self.BY[0])
        assert ([e["title"] for e in part["episodes"]], part["episodes"][0]["artists"], part["next"]) == (["Foxes"], self.BY, "and more")
        assert asked.calls[0][2] == "more"

    def test_one_that_is_gone(self, transport):
        with pytest.raises(CatalogueError, match="isn't available"):
            self.catalogue(transport, lambda: {}).podcast("MPSPPLgone")

    def test_searching(self, transport):
        shows = self.catalogue(transport, lambda: found(show_row())).search_kind("night", "podcasts")["items"]
        assert [{key: show[key] for key in self.SHOW} for show in shows] == [self.SHOW]
        episodes = self.catalogue(transport, lambda: found(episode_row("ep", "Owls"), episode_row("ep2", "Bats", "Mar 7, 2024"))).search_kind("owls", "episodes")["items"]
        assert [(e["title"], e["kind"], e["artists"], e["published"]) for e in episodes] == [("Owls", "episode", self.BY, "2026-09-26"), ("Bats", "episode", self.BY, "2024-03-07")]

    def test_a_search_for_everything_finds_what_fits_best(self, transport):
        """Podcasts are only offered where the first page of the search has some, so nobody is bothered with them."""
        everything = {"contents": [found(show_row()), found(row("s", "Night"), episode_row("ep", "Owls"))]}
        found_ = Catalogue(transport([(lambda e, b, c: "params" in b, lambda: found()), (lambda *_: True, lambda: everything)])).search("night")
        assert ([s["id"] for s in found_["podcasts"]], [e["id"] for e in found_["episodes"]]) == (["MPSPPLnight"], ["ep"])

    @pytest.mark.parametrize("rows, best", [
        ([show_row(), row("s", "Night")], "MPSPPLnight"), ([episode_row("ep", "Owls"), show_row()], "ep"), ([row("s", "Night"), show_row()], "song"),
    ])
    def test_a_podcast_is_the_best_match_if_it_comes_first(self, transport, rows, best):
        answers = [(lambda e, b, c: b.get("params", "").startswith("EgWKAQII"), lambda: found(row("song", "Night"))), (lambda e, b, c: "params" in b, lambda: found()),
                   (lambda *_: True, lambda: {"contents": [found(*rows)]})]
        assert Catalogue(transport(answers)).search("night")["top"]["id"] == best

    def test_the_front_page(self, transport):
        answer = sections(Popular_shows=[show_card()], Popular_episodes=[episode("ep", "Owls", show=show_link("Other Talk", "MPSPPLother"))])
        front = self.catalogue(transport, lambda: answer).podcasts()
        assert [(s["title"], s["layout"]) for s in front["sections"]] == [("Popular shows", "cards"), ("Popular episodes", "tracks")]
        assert front["sections"][0]["items"][0]["type"] == "podcast"
        assert front["sections"][1]["items"][0]["artists"] == [{"name": "Other Talk", "id": "MPSPPLother"}]

    def test_the_start_page_is_for_music(self, transport):
        answer = sections(Popular_shows=[show_card()], Popular_episodes=[episode("ep", "Owls")], Songs=[row("s", "Night")])
        assert [s["title"] for s in self.catalogue(transport, lambda: answer).home()["sections"]] == ["Songs"]

    @pytest.mark.parametrize("order", [1, -1])
    def test_what_follows_an_episode(self, transport, order):
        """The newer ones in the order they came out, whichever way round the podcast lists them."""
        listed = [episode(f"ep{n}", f"Part {n}", f"{9 - n}d ago") for n in range(1, 5)][::order]
        catalogue = self.catalogue(transport, lambda: podcast_page(*listed))
        assert [e["id"] for e in catalogue.episodes_after({"id": "ep2", "artists": self.BY})] == ["ep3", "ep4"]
        assert catalogue.episodes_after({"id": "ep4", "artists": self.BY}) == []
        assert catalogue.episodes_after({"id": "long ago", "artists": self.BY}) == []
        assert catalogue.episodes_after({"id": "ep2", "artists": [{"name": "Nobody", "id": None}]}) == []

    def test_what_follows_is_looked_for_on_further_pages(self, transport):
        parts = {None: podcast_page(episode("ep1", "1", "Mar 1"), episode("ep2", "2", "Mar 2"), token="b"),
                 "b": more_episodes(episode("ep3", "3", "Mar 3"), episode("ep4", "4", "Mar 4"), token="c"), "c": more_episodes(episode("ep5", "5", "Mar 5"))}
        calls = transport([(lambda *_: True, lambda body, token: parts[token])])
        catalogue = Catalogue(calls)
        assert [e["id"] for e in catalogue.episodes_after({"id": "ep1", "artists": self.BY})] == ["ep2"]
        assert len(calls.calls) == 1, "no more is asked for than it takes"
        assert [e["id"] for e in catalogue.episodes_after({"id": "ep2", "artists": self.BY})] == ["ep3", "ep4"]
        assert [e["id"] for e in catalogue.episodes_after({"id": "ep4", "artists": self.BY})] == ["ep5"]

    def test_the_newer_ones_are_known_once_an_older_one_is_found(self, transport):
        parts = {None: podcast_page(episode("ep4", "4", "Mar 4"), episode("ep3", "3", "Mar 3"), token="b"), "b": more_episodes(episode("ep2", "2", "Mar 2"), episode("ep1", "1", "Mar 1"), token="c")}
        catalogue = Catalogue(transport([(lambda *_: True, lambda body, token: parts[token])]))
        assert [e["id"] for e in catalogue.episodes_after({"id": "ep2", "artists": self.BY})] == ["ep3", "ep4"]

    def test_new_episodes_of_several_podcasts(self, transport):
        pages = {"MPSPa": podcast_page(episode("a1", "A1", "3d ago"), episode("a2", "A2", "Dec 1")), "MPSPb": podcast_page(episode("b1", "B1", "1d ago"), episode("b2", "B2", "9d ago")), "MPSPgone": {}}
        catalogue = Catalogue(transport([(lambda *_: True, lambda body, _: pages[body["browseId"]])]))
        assert [e["id"] for e in catalogue.new_episodes(["MPSPa", "MPSPgone", "MPSPb"])] == ["b1", "a1", "b2"]
        assert catalogue.new_episodes([]) == []
        with pytest.raises(CatalogueError):
            catalogue.new_episodes(["MPSPgone"])

    def test_a_podcast_that_never_stops_leaves_room_for_the_others(self, transport):
        pages = {"MPSPa": podcast_page(*(episode(f"a{n}", f"A{n}", f"{n}h ago") for n in range(1, 7))), "MPSPb": podcast_page(episode("b1", "B1", "3d ago"))}
        catalogue = Catalogue(transport([(lambda *_: True, lambda body, _: pages[body["browseId"]])]))
        assert [e["id"] for e in catalogue.new_episodes(["MPSPa", "MPSPb"])] == ["a1", "a2", "a3", "b1"]
        assert [e["id"] for e in catalogue.new_episodes(["MPSPa", "MPSPb"], heard={"a1", "a3"})] == ["a2", "a4", "a5", "b1"]

    def test_a_playlist_that_is_a_podcast(self, transport):
        """YouTube Music gives it no title of its own then."""
        as_playlist = {"contents": {"musicPlaylistShelfRenderer": {"contents": [episode_row("ep", "Owls")]}}}
        answers = [(browse("VLPLnight"), lambda: as_playlist), (browse("MPSPPLnight"), lambda: podcast_page(episode("ep", "Owls")))]
        page = Catalogue(transport(answers)).playlist("PLnight")
        assert (page["type"], page["id"], page["title"]) == ("podcast", "MPSPPLnight", "Night Talk")

    def test_an_episode_by_its_number(self, transport):
        panel = {"playlistPanelVideoRenderer": {"videoId": "ep", "title": {"runs": [{"text": "Owls"}]}, "lengthText": {"runs": [{"text": "1:02:03"}]}, "longBylineText": {"runs": [show_link()]},
                                                "navigationEndpoint": {"watchEndpoint": {"kind": {"musicVideoType": "MUSIC_VIDEO_TYPE_PODCAST_EPISODE"}}}}}
        track = self.catalogue(transport, lambda: panel).song("ep")["track"]
        assert (track["kind"], track["artists"], track["duration"]) == ("episode", self.BY, 3723)


@pytest.mark.parametrize("title, name", [
    ("Bohemian Rhapsody - Remastered 2011", "Bohemian Rhapsody"), ("Heroes - 2017 Remaster", "Heroes"), ("Time - 2011 Remastered Version", "Time"), ("Help! - Remastered", "Help!"),
    ("Night (Official Video) [4K]", "Night"), ("The Remastered Life", "The Remastered Life"), ("99 - 100", "99 - 100"),
])
def test_the_own_name_of_a_song(title, name):
    assert clean_title(title) == name


class TestTheOtherVersion:
    SONG = {"type": "track", "id": "song", "title": "Night Drive (feat. Ben)", "duration": 200, "kind": "song", "artists": [{"name": "Ann", "id": None}, {"name": "Ben", "id": None}]}
    VIDEO = {"type": "track", "id": "video", "title": "Night Drive (Official Video)", "duration": 212, "kind": "video", "artists": [{"name": "Ann", "id": None}]}

    @pytest.fixture
    def offered(self, transport):
        def ask(track, *rows):
            self.asked = transport([(lambda *_: True, lambda: found(*rows))])
            other = Catalogue(self.asked).counterpart(track)
            return other and other["id"]
        return ask

    def test_the_video_of_a_song(self, offered):
        """It may be longer, but it has to be from the same artist."""
        rows = [row("fan", "Ann - Night Drive (with lyrics)", by="Somebody", length="3:20", kind="UGC"), row("clip", "Night Drive", by="Ann", length="5:10", kind="OMV"), row("same", "Another", by="Ann", length="3:20", kind="OMV")]
        assert offered(self.SONG, *rows) == "clip"
        assert self.asked.calls[0][1]["query"] == "Night Drive Ann"

    def test_the_one_that_sounds_the_same_comes_first(self, offered):
        rows = [row("album", "Night Drive", by="Ann", length="6:10"), row("radio", "Night Drive (Radio Edit)", by="Ann", length="3:33")]
        assert offered({**self.VIDEO, "duration": 213}, *rows) == "radio"
        assert offered({**self.VIDEO, "duration": 300}, *rows) == "album"

    def test_a_concert_is_not_the_video(self, offered):
        rows = [row("live", "Night Drive (Live in Oslo)", by="Ann", length="3:20", kind="OMV"), row("mix", "Night Drive (Cleo Remix)", by="Ann", length="3:20", kind="OMV")]
        assert offered(self.SONG, *rows) is None

    def test_a_video_that_a_fan_uploaded(self, offered):
        fan = {**self.VIDEO, "title": "Ann - Night Drive [Lyrics]", "artists": [{"name": "Somebody", "id": None}]}
        assert offered(fan, row("wrong", "Night Drive", by="Zoe"), row("song", "Night Drive", by="Ann")) == "song"
        assert self.asked.calls[0][1]["query"] == "Ann - Night Drive", "the name of the fan would only confuse the search"

    def test_a_second_look(self, transport):
        """What a search for videos finds is not always the same. The one for everything knows the famous ones."""
        fan, clip = row("fan", "Night Drive", by="Somebody", length="3:20", kind="UGC"), row("clip", "Night Drive", by="Ann", length="5:10", kind="OMV")
        asked = transport([(lambda e, b, c: "params" in b, lambda: found(fan)), (lambda *_: True, lambda: {"contents": [found(row("song2", "Night Drive", by="Ann")), found(fan, clip)]})])
        assert Catalogue(asked).counterpart(self.SONG)["id"] == "clip"

    def test_there_is_none(self, offered):
        assert offered(self.SONG) is None
        assert offered({**self.SONG, "artists": []}, row("clip", "Night Drive", by="Ann")) is None


def test_the_kind_of_an_album_is_always_said_in_english(transport, dictionary):
    """The interface translates it, also that of an album that was saved when Musify spoke another language."""
    dictionary("de", {"Album": "Something else"})
    page = fixture("album")
    asked = transport([(browse("MPREb_x"), lambda: page), (lambda *_: True, lambda: {})])
    assert Catalogue(asked).album("MPREb_x")["kind"] == "Album"
    find(page, "musicResponsiveHeaderRenderer")["subtitle"] = {"runs": [{"text": "2013"}]}
    assert Catalogue(asked).album("MPREb_x")["kind"] == "Album"


def test_what_an_artists_own_channel_has_is_a_song(transport):
    """In Thai, YouTube Music calls it something that a fan has uploaded."""
    rows = [row("a", "Night Drive", by="Ann Example - หัวข้อ", length="3:20", kind="UGC"), row("b", "Night Drive", by="Somebody", length="3:20", kind="UGC")]
    items = Catalogue(transport([(lambda *_: True, lambda: found(*rows))])).search_kind("night", "videos")["items"]
    assert [(item["kind"], item["artists"][0]["name"]) for item in items] == [("song", "Ann Example"), ("video", "Somebody")]


class TestOtherLanguages:
    """YouTube Music writes many names in the letters of the listener's language, but the title of a song stays as it is. Who else
    knows songs knows them by the names that YouTube Music gives in English."""

    WONDERWALL = {"type": "track", "id": "wall", "title": "Wonderwall", "kind": "song", "duration": 250, "artists": [{"name": "オアシス", "id": "UCoasis"}], "album": None}

    @staticmethod
    def names(by, title="Wonderwall"):
        """What is answered about songs by their numbers."""
        return lambda body, _: {"contents": [panel_row(video_id, title, by=by, length="4:10", kind="MUSIC_VIDEO_TYPE_" + ("OMV" if video_id == "clip" else "ATV")) for video_id in body["videoIds"]]}

    @staticmethod
    def artist(name, *titles):
        """The page of an artist, with songs by them and somebody else's."""
        by = {"text": name, **leads_to("UCoasis", "ARTIST")}
        rows = [row(f"song{n}", title, by=by, length="4:10") for n, title in enumerate(titles)]
        return lambda: artist_page(name, Videos=rows, Featured_on=[row("other", "君の名は", by="Somebody", length="4:10")])

    @pytest.fixture
    def asked(self, transport):
        """Whoever is asked in Japanese, and in English."""
        here = transport([(lambda e, *_: e == "music/get_queue", self.names(("オアシス", "UCoasis")))])
        here.language = "ja"
        here.abroad = transport([(lambda e, *_: e == "music/get_queue", self.names(("Oasis", "UCoasis"), "Wonderwall - Translated")),
                                 (browse("UCoasis"), self.artist("Oasis", "Wonderwall", "Supersonic"))])
        return here

    @pytest.fixture
    def known_as(self, asked):
        """The names of the artists of a song abroad, the likeliest first."""
        def ask(*shown, **more):
            track = {**self.WONDERWALL, "artists": [{"name": name, "id": page} for name, page in shown], **more}
            forms = Catalogue(asked).known_as(track)
            assert all({**form, "artists": 0} == {**track, "artists": 0} for form in forms)
            return [", ".join(artist["name"] for artist in form["artists"]) for form in forms]
        return ask

    def test_an_artist_whose_name_was_only_written_in_other_letters(self, asked, known_as):
        assert known_as(("オアシス", "UCoasis")) == ["Oasis"]
        assert asked.calls == [] and [call[:2] for call in asked.abroad.calls] == [("browse", {"browseId": "UCoasis"})]

    @pytest.mark.parametrize("shown, english, titles, known", [
        ("米津玄師", "Kenshi Yonezu", ["Lemon", "KICK BACK", "感電"], ["米津玄師", "Kenshi Yonezu"]),  # one song says it
        ("아이유", "IU", ["Blueming", "밤편지"], ["아이유", "IU"]),
        ("Кино", "Kino", ["Кукушка"], ["Кино", "Kino"]),
        ("防弾少年団", "BTS", ["Dynamite", "봄날", "피 땀 눈물", "血、汗、涙"], ["BTS"]),  # they mostly sing in Korean
        ("एड शीरन", "Ed Sheeran", ["Shape of You"], ["Ed Sheeran"]),
        ("ヨアソビ", "YOASOBI", ["夜に駆ける"], ["ヨアソビ", "YOASOBI"]),
        ("あいみょん", "あいみょん", ["マリーゴールド"], ["あいみょん"]),
    ])
    def test_whose_name_is_it(self, asked, known_as, shown, english, titles, known):
        """Whoever sings in the letters of the name that is shown here has it from there. All others got it from YouTube Music."""
        asked.abroad.answers = [(browse("UCoasis"), self.artist(english, *titles))]
        assert known_as((shown, "UCoasis")) == known

    def test_several_artists(self, asked, known_as):
        asked.abroad.answers = [(browse("UCoasis"), self.artist("Oasis", "Wonderwall")), (browse("UCaimyon"), lambda: artist_page("aimyon", Songs=[row("m", "マリーゴールド", by={"text": "aimyon", **leads_to("UCaimyon", "ARTIST")})]))]
        assert known_as(("オアシス", "UCoasis"), ("あいみょん", "UCaimyon"), ("だれか", None), ("Ann", "UCann")) == ["Oasis, あいみょん, だれか, Ann", "Oasis, aimyon, だれか, Ann"]

    @pytest.mark.parametrize("shown, more", [([("Oasis", "UCoasis")], {}), ([("Beyoncé", "UCx")], {}), ([], {}), ([("だれか", None)], {}), ([("オアシス", "UCoasis")], {"id": "local:1"}), ([("夜の話", "MPSPnight")], {"kind": "episode"})])
    def test_nobody_is_asked_in_vain(self, asked, known_as, shown, more):
        assert known_as(*shown, **more) == [", ".join(name for name, _ in shown)]
        assert not asked.abroad.calls

    def test_an_artist_is_asked_about_once(self, asked):
        catalogue = Catalogue(asked)
        for number in "abc":
            catalogue.known_as({**self.WONDERWALL, "id": number})
        assert len(asked.abroad.calls) == 1
        catalogue.forget()
        catalogue.known_as(self.WONDERWALL)
        assert len(asked.abroad.calls) == 2

    def test_in_english_the_names_are_those(self, transport):
        english = Catalogue(transport([]))
        assert english.known_as(self.WONDERWALL) == [self.WONDERWALL] == english.here([self.WONDERWALL])
        assert english.known_abroad([{"id": "UCoasis", "title": "オアシス"}], [self.WONDERWALL]) == [{"id": "UCoasis", "title": "オアシス"}]

    def test_without_an_answer_they_keep_their_names(self, transport, asked):
        def down():
            raise CatalogueError("Can't reach YouTube Music")
        for answer in (down, lambda: {"contents": []}):
            asked.abroad = transport([(lambda *_: True, answer)])
            asked.answers = asked.abroad.answers
            catalogue = Catalogue(asked)
            assert catalogue.known_as(self.WONDERWALL) == [self.WONDERWALL] == catalogue.here([self.WONDERWALL])
            assert catalogue.known_abroad([{"id": "UCoasis", "title": "オアシス"}], [self.WONDERWALL]) == [{"id": "UCoasis", "title": "オアシス"}]

    def test_the_english_names_of_many_artists(self, asked):
        """All at once, by way of a song of each. A second song says nothing new, and neither do names that are written in Latin letters."""
        artists = [{"id": "UCoasis", "title": "オアシス", "count": 3}, {"id": "UCann", "title": "Ann", "count": 2}, {"id": None, "title": "だれか", "count": 1}, {"id": "UCx", "title": "Кино", "count": 1}]
        songs = [self.WONDERWALL, {**self.WONDERWALL, "id": "second"}, {**self.WONDERWALL, "id": "third", "artists": [{"name": "Ann", "id": "UCann"}]}]
        assert Catalogue(asked).known_abroad(artists, songs) == [{**artists[0], "title": "Oasis"}, *artists[1:]]
        assert asked.abroad.calls == [("music/get_queue", {"videoIds": ["wall"]}, None)]

    def test_songs_that_were_found_in_english(self, asked):
        """They are shown like all others."""
        track = {**self.WONDERWALL, "title": "Wonderwall - Translated", "artists": [{"name": "Oasis", "id": "UCoasis"}]}
        [shown] = Catalogue(asked).here([track])
        assert (shown["title"], shown["artists"]) == ("Wonderwall", [{"name": "オアシス", "id": "UCoasis"}])

    def test_the_other_version_is_looked_for_in_english(self, asked):
        """There the names of artists are those in the titles of their videos."""
        asked.abroad.answers = [(lambda e, *_: e == "music/get_queue", self.names(("Oasis", "UCoasis"))),
                                (lambda *_: True, lambda: found(row("clip", "Oasis - Wonderwall (Official Video)", by="Oasis", length="4:40", kind="OMV")))]
        other = Catalogue(asked).counterpart(self.WONDERWALL)
        assert (other["id"], other["kind"], other["artists"][0]["name"]) == ("clip", "video", "オアシス")
        assert asked.abroad.calls[1][1]["query"] == "Wonderwall Oasis"
        asked.abroad.answers[1:] = [(lambda *_: True, lambda: found())]
        assert Catalogue(asked).counterpart(self.WONDERWALL) is None

    def test_another_upload_is_looked_for_in_english(self, asked):
        asked.abroad.answers = [(lambda e, *_: e == "music/get_queue", self.names(("Oasis", "UCoasis"))),
                                (lambda *_: True, lambda: found(row("again", "Oasis - Wonderwall", by="Oasis", length="4:11"), row("wrong", "Hello", by="Oasis", length="4:11")))]
        assert [(track["id"], track["artists"][0]["name"]) for track in Catalogue(asked).alternatives(self.WONDERWALL)] == [("again", "オアシス")]

    def test_artists_are_the_same_whatever_they_are_called(self, transport):
        """Should their names ever be in different languages."""
        rows = [row("clip", "Wonderwall", by={"text": "Oasis", **leads_to("UCoasis", "ARTIST")}, length="4:40", kind="OMV")]
        assert Catalogue(transport([(lambda *_: True, lambda: found(*rows))])).counterpart(self.WONDERWALL)["id"] == "clip"


def test_an_empty_answer_is_an_error_not_a_crash(transport):
    with pytest.raises(CatalogueError):
        Catalogue(transport([(lambda *_: True, lambda: {})])).album("MPREb_x")


class TestOneSong:
    def test_by_its_number(self, transport):
        answer = {"tabs": [{"tabRenderer": {"endpoint": {"browseEndpoint": {"browseId": "MPTRt_1"}}}}], "queue": [panel_row("other", "Other"), panel_row("abc", "Night Drive")]}
        asked = transport([(lambda *_: True, lambda: answer)])
        found = Catalogue(asked).song("abc")
        assert found["related"] == "MPTRt_1"
        assert (found["track"]["title"], found["track"]["duration"], found["track"]["kind"]) == ("Night Drive", 250, "song")
        assert found["track"]["artists"] == [{"name": "Ann", "id": "UCann"}]
        assert asked.calls == [("next", {"videoId": "abc", "isAudioOnly": True}, None)]

    def test_an_episode_has_such_a_page_too(self, transport):
        found = Catalogue(transport([(lambda *_: True, lambda: one_episode("abc", "Owls"))])).song("abc")
        assert (found["track"]["kind"], found["track"]["artists"], found["related"]) == ("episode", [{"name": "Night Talk", "id": "MPSPPLnight"}], "MPPRabc")

    def test_that_is_gone(self, transport):
        with pytest.raises(CatalogueError, match="That song isn't available"):
            Catalogue(transport([(lambda *_: True, lambda: {"queue": []})])).song("abc")

    def test_many_at_once(self, transport):
        def answer(_body, _token):
            clip = {"playlistPanelVideoWrapperRenderer": {"primaryRenderer": panel_row("b", "Two"), "counterpart": [{"counterpartRenderer": panel_row("clip", "Two (Video)", kind="MUSIC_VIDEO_TYPE_OMV")}]}}
            return {"queueDatas": [{"content": panel_row("c", "Three")}, {"content": clip}, {"content": panel_row("a", "One")}]}
        asked = transport([(lambda *_: True, answer)])
        assert [song["title"] for song in Catalogue(asked).songs(["a", "b", "c", "a"])] == ["One", "Two", "Three", "One"]
        assert asked.calls == [("music/get_queue", {"videoIds": ["a", "b", "c"]}, None)]

    def test_very_many_are_asked_for_bit_by_bit(self, transport):
        ids = [f"song{i}" for i in range(120)]
        asked = transport([(lambda *_: True, lambda body, _token: {"queueDatas": [{"content": panel_row(i, i)} for i in body["videoIds"]]})])
        assert [song["id"] for song in Catalogue(asked).songs(ids)] == ids
        assert [len(body["videoIds"]) for _endpoint, body, _token in asked.calls] == [50, 50, 20]
        assert Catalogue(asked).songs([]) == []

    @pytest.mark.parametrize("gone", [["gone"], ["gone", "private"]])
    def test_songs_that_are_gone_do_not_take_the_others_with_them(self, transport, gone):
        """YouTube Music doesn't say which one it is: it refuses to answer about all of them."""
        def answer(body, _token):
            if {"gone", "private"} & set(body["videoIds"]):
                raise Refused("YouTube Music answered with error 404")
            return {"queueDatas": [{"content": panel_row(number, number)} for number in body["videoIds"]]}

        ids = [f"song{number}" for number in range(60)]
        asked = transport([(lambda *_: True, answer)])
        assert [song["id"] for song in Catalogue(asked).songs([*ids[:7], *gone, *ids[7:]])] == ids
        assert len(asked.calls) < 30
        assert Catalogue(asked).songs(gone) == []

    def test_what_goes_with_it(self, transport):
        def shelf(title, *rows):
            return {"musicCarouselShelfRenderer": {"header": {"musicCarouselShelfBasicHeaderRenderer": {"title": {"runs": [{"text": title}]}}}, "contents": list(rows)}}

        def row(video_id, title):
            return {"musicResponsiveListItemRenderer": {"playlistItemData": {"videoId": video_id}, "flexColumns": [
                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": title, "navigationEndpoint": {"watchEndpoint": {"videoId": video_id, "x": {"musicVideoType": "MUSIC_VIDEO_TYPE_ATV"}}}}]}}},
                {"musicResponsiveListItemFlexColumnRenderer": {"text": {"runs": [{"text": "Ben"}]}}}]}}
        answer = {"contents": {"sectionListRenderer": {"contents": [
            shelf("You might also like", row("a", "One")), shelf("Other performances", row("b", "Night Drive (Live)")),
            {"musicDescriptionShelfRenderer": {"header": {"runs": [{"text": "About the artist"}]}, "description": {"runs": [{"text": "Ann is made up.\r\nSo is Ben."}]}}}]}}}
        found = Catalogue(transport([(browse("MPTRt_1"), lambda: answer)])).related("MPTRt_1")
        assert [(section["title"], [item["id"] for item in section["items"]]) for section in found["sections"]] == [("You might also like", ["a"]), ("Other performances", ["b"])]
        assert found["artist"] == "Ann is made up.\nSo is Ben."

    def test_what_youtube_says_about_it_is_asked_once(self, transport):
        asked = transport([(lambda *_: True, lambda: {"videoPrimaryInfoRenderer": {"dateText": {"simpleText": "Apr 18, 2013"}}})])
        catalogue = Catalogue(asked)
        assert catalogue.about("abc")["published"] == catalogue.about("abc")["published"] == "2013-04-18"
        assert asked.calls == [("watch", {"videoId": "abc"}, None)]
        assert catalogue.comments("token") == {"count": None, "next": None, "items": []}
        assert asked.calls[1:] == [("watch", {}, "token")]
