import textwrap

import pytest

from musify.lyrics import LyricsFinder, own_words, parse_lrc, parse_sheet

TRACK = {"id": "a", "title": "Get Lucky (Official Audio)", "artists": [{"name": "Daft Punk"}], "album": None, "duration": 248}


def hit(**extra):
    return {"trackName": "Get Lucky", "artistName": "Daft Punk", "duration": 248, "instrumental": False,
            "syncedLyrics": "[00:01.50] One\n[00:03.00] Two", "plainLyrics": "One\nTwo", **extra}


class Web:
    def __init__(self, exact=None, search=()):
        self.exact, self.results, self.asked = exact, list(search), []

    def __call__(self, path, params):
        self.asked.append((path, params))
        return self.exact if path == "get" else self.results


def test_timestamps_become_seconds():
    assert parse_lrc("[01:02.50] Hello\n[01:04] World") == [{"t": 62.5, "text": "Hello"}, {"t": 64.0, "text": "World"}]


def test_repeated_lines_and_tags():
    lines = parse_lrc("[ar:Someone]\n[00:10.00][00:20.00] Chorus\n[00:15.00]")
    assert [(l["t"], l["text"]) for l in lines] == [(10.0, "Chorus"), (15.0, ""), (20.0, "Chorus")]


def test_an_lrc_line_may_say_when_each_word_starts():
    assert parse_lrc("[00:10.00] <00:10.00>Get <00:10.40>lucky <00:11.00>") == [
        {"t": 10.0, "text": "Get lucky", "words": [[10.0, "Get "], [10.4, "lucky"]], "end": 11.0}]
    assert parse_lrc("[00:10.00][00:20.00] <00:10.00>Get <00:10.40>lucky")[1] == {"t": 20.0, "text": "Get lucky"}, "those times are not for the repetition"


SHEET = textwrap.dedent("""\
    version: '1.0'
    metadata:
      title: Get Lucky
      duration_ms: 248000
    lines:
    - text: ''
      start_ms: 0
      end_ms: 1400
    - text: We're up all night
      start_ms: 1500
      end_ms: 2900
      words:
      - text: 'We''re '
        start_ms: 1520
      - text: 'up '
        start_ms: 1700
      - text: 'all '
        start_ms: 1900
      - text: night
        start_ms: 2100
    - text: No
      start_ms: 3000
      end_ms: 3500
      words:
      - text: No
        start_ms: 3010
    plain: |-
      We're up all night
      No
    """)


def test_a_sheet_says_when_each_word_starts():
    assert parse_sheet(SHEET) == [
        {"t": 0, "text": ""},
        {"t": 1.5, "text": "We're up all night", "words": [[1.52, "We're "], [1.7, "up "], [1.9, "all "], [2.1, "night"]], "end": 2.9},
        {"t": 3.0, "text": "No", "words": [[3.01, "No"]], "end": 3.5}]


@pytest.mark.parametrize("words", ["['Something else']", "[We're, night]", "[We're, up, all]"])
def test_words_that_are_not_those_of_the_line_are_left_out(words):
    told = "".join(f"\n    - {{text: {word.strip()}, start_ms: 1500}}" for word in words[1:-1].replace("'Som", "Som").replace("else'", "else").split(","))
    assert parse_sheet(f"lines:\n- text: We're up all night\n  start_ms: 1500\n  words:{told}\n") == [{"t": 1.5, "text": "We're up all night"}]


def test_words_without_spaces_between_them_still_read_as_the_line_does():
    [line] = parse_sheet("lines:\n- {text: up all night, start_ms: 0, words: [{text: up, start_ms: 0}, {text: all, start_ms: 90}, {text: night, start_ms: 200}]}")
    assert "".join(word for _, word in line["words"]) == "up all night"


@pytest.mark.parametrize("damaged", [None, "", "lines: 3", "lines:\n- text: a", "{", "lines:\n- 5", "lines: null"])
def test_a_damaged_sheet_says_nothing(damaged):
    assert parse_sheet(damaged) == []


def test_a_long_pause_is_a_line_of_its_own():
    sheet = "lines:" + "".join(f"\n- {{text: {name}, start_ms: {start}, end_ms: {end}, words: [{{text: {name}, start_ms: {start}}}]}}"
                               for name, start, end in (("One", 9000, 12000), ("Two", 16000, 18000), ("Three", 24000, 25000)))
    found = LyricsFinder(Web(exact=hit(hasWordSync=True, lyricsfile=sheet))).find(TRACK)
    assert [(line["t"], line["text"]) for line in found["synced"]] == [(0, ""), (9, "One"), (16, "Two"), (18, ""), (24, "Three"), (25, "")]


def test_short_pauses_are_not_worth_a_line():
    lrc = "[00:01.00]One\n[00:03.00]\n[00:04.50]Two\n[00:08.00]\n[00:14.00]Three\n[00:20.00]"
    found = LyricsFinder(Web(exact=hit(syncedLyrics=lrc))).find(TRACK)
    assert [(line["t"], line["text"]) for line in found["synced"]] == [(1, "One"), (4.5, "Two"), (8, ""), (14, "Three"), (20, "")]


def test_songs_whose_words_have_times_are_preferred():
    timed = hit(hasWordSync=True, lyricsfile=SHEET, duration=249)
    [line, _, the_end] = LyricsFinder(Web(exact=hit(hasWordSync=True, lyricsfile=SHEET))).find(TRACK)["synced"]
    assert the_end == {"t": 3.5, "text": ""}
    assert line["words"][0] == [1.52, "We're "]
    web = Web(exact=hit(), search=[hit(duration=248, plainLyrics="lines only"), timed])
    assert "words" in LyricsFinder(web).find(TRACK)["synced"][0]
    web = Web(exact=hit(), search=[hit(hasWordSync=True, lyricsfile=SHEET, duration=252)])
    assert LyricsFinder(web).find(TRACK)["synced"] == parse_lrc(hit()["syncedLyrics"]), "that one may be another recording"


def test_words_that_come_with_a_file():
    assert own_words("[ar:Somebody]\n[00:01.00]One\n[00:02.00]Two\n") == {
        "synced": [{"t": 1.0, "text": "One"}, {"t": 2.0, "text": "Two"}], "plain": "One\nTwo", "instrumental": False, "source": "file"}
    assert own_words("One\r\n\r\nTwo\r\n") == {"synced": [], "plain": "One\n\nTwo", "instrumental": False, "source": "file"}
    assert own_words(" \n") is None
    assert own_words("[00:01.00]\n") is None


def test_a_file_may_say_that_all_its_times_are_off():
    assert parse_lrc("[offset:+500]\n[00:10.00] <00:10.00>One <00:10.50>two") == [{"t": 9.5, "text": "One two", "words": [[9.5, "One "], [10.0, "two"]]}]
    assert parse_lrc("[offset: -250]\n[00:10.00]One")[0]["t"] == 10.25
    assert parse_lrc("[offset:+5000]\n[00:01.00]One")[0]["t"] == 0
    assert parse_lrc("[offset:soon]\n[00:01.00]One")[0]["t"] == 1


def test_timed_words_of_the_file_come_first_and_plain_ones_only_when_nothing_better_is_found():
    timed, untimed = "[00:01.00]Mine", "Mine"

    def nobody_is_asked(path, params):
        raise AssertionError("not needed")
    assert LyricsFinder(nobody_is_asked).find(TRACK, own=timed)["source"] == "file"
    assert LyricsFinder(Web(exact=hit())).find(TRACK, own=untimed)["source"] == "LRCLIB"
    assert LyricsFinder(Web(search=[hit(syncedLyrics=None, plainLyrics="Theirs")])).find(TRACK, own=untimed)["plain"] == "Mine"

    def out_of_reach(path, params):
        raise OSError("no network")
    assert LyricsFinder(out_of_reach).find(TRACK, own=untimed)["plain"] == "Mine"


def test_the_lyrics_of_youtube_music_are_the_last_resort():
    asked = []

    def last(video_id):
        asked.append(video_id)
        return {"synced": [], "plain": "From there", "instrumental": False, "source": "LyricFind"}
    track = {**TRACK, "id": "abc"}
    assert LyricsFinder(Web(exact=hit()), last).find(track)["source"] == "LRCLIB"
    assert not asked
    assert LyricsFinder(Web(), last).find(track)["source"] == "LyricFind"
    assert asked == ["abc"]
    assert LyricsFinder(Web(), last).find({**track, "id": "local:1"}) is None
    assert asked == ["abc"], "it knows nothing about files"

    def broken(_video_id):
        raise OSError("no network")
    assert LyricsFinder(Web(), broken).find(track) is None


def test_an_artist_may_have_two_names():
    """LRCLIB knows songs by the names that somebody gave them there."""
    asked = []

    def web(path, params):
        asked.append((path, params["artist_name"]))
        return hit(artistName="Kenshi Yonezu") if path == "get" and params["artist_name"] == "Kenshi Yonezu" else [] if path == "search" else None

    def names(track):
        return [{**track, "artists": [{"name": name}]} for name in ("米津玄師", "Kenshi Yonezu", "Nobody")]
    assert LyricsFinder(web, names=names).find(TRACK)["source"] == "LRCLIB"
    assert asked == [("get", "米津玄師"), ("search", "米津玄師"), ("get", "Kenshi Yonezu"), ("search", "Kenshi Yonezu")]


def test_other_lyrics_can_be_looked_for():
    asked = []

    def web(path, params):
        asked.append((path, params))
        return [{**hit(hasWordSync=True), "id": 1, "albumName": "RAM"}, {**hit(), "id": 2}, {**hit(syncedLyrics=None), "id": 3},
                {**hit(syncedLyrics=None, plainLyrics=None), "id": 4}, {**hit(instrumental=True, syncedLyrics=None, plainLyrics=None), "id": 5}]
    found = LyricsFinder(web).search("get lucky live")
    assert asked == [("search", {"q": "get lucky live"})]
    assert found[0] == {"id": 1, "title": "Get Lucky", "artist": "Daft Punk", "album": "RAM", "duration": 248, "kind": "words"}
    assert [(f["id"], f["kind"]) for f in found] == [(1, "words"), (2, "lines"), (3, "text"), (5, "instrumental")]
    assert LyricsFinder(lambda path, params: []).search("x") == []


def test_chosen_lyrics_keep_their_times_whatever_their_length():
    asked = []

    def web(path, params):
        asked.append((path, params))
        return {**hit(duration=999), "id": 7}
    assert [line["text"] for line in LyricsFinder(web).get(7)["synced"]] == ["One", "Two"]
    assert asked == [("get/7", {})]
    assert LyricsFinder(lambda path, params: None).get(7) is None


def test_it_says_where_the_words_are_from():
    assert LyricsFinder(Web(exact=hit())).find(TRACK)["source"] == "LRCLIB"


def test_what_was_found_is_not_lost_when_looking_for_better_fails():
    class Shaky(Web):
        def __call__(self, path, params):
            if path == "search":
                raise OSError("no network")
            return super().__call__(path, params)
    assert LyricsFinder(Shaky(exact=hit())).find(TRACK)["plain"] == "One\nTwo"
    with pytest.raises(OSError):
        LyricsFinder(Shaky()).find(TRACK)


def test_an_empty_answer_does_not_end_the_search():
    nothing = hit(syncedLyrics=None, plainLyrics=None)
    assert LyricsFinder(Web(exact=nothing, search=[hit(syncedLyrics=None, plainLyrics="Words")])).find(TRACK)["plain"] == "Words"


def test_a_damaged_sheet_leaves_the_lines():
    found = LyricsFinder(Web(exact=hit(hasWordSync=True, lyricsfile="{"))).find(TRACK)
    assert [line["text"] for line in found["synced"]] == ["One", "Two"]


def test_exact_match_is_used_with_a_clean_title():
    web = Web(exact=hit())
    found = LyricsFinder(web).find(TRACK)
    assert found["synced"][0] == {"t": 1.5, "text": "One"}
    assert web.asked[0][1]["track_name"] == "Get Lucky"


def test_falls_back_to_the_closest_length():
    web = Web(search=[hit(duration=300, plainLyrics="far"), hit(duration=250, plainLyrics="near")])
    assert LyricsFinder(web).find(TRACK)["plain"] == "near"


def test_a_very_different_length_is_not_the_same_recording_for_timing():
    web = Web(search=[hit(duration=400)])
    found = LyricsFinder(web).find(TRACK)
    assert found["synced"] == []
    assert found["plain"] == "One\nTwo"


def test_someone_elses_song_is_not_used():
    web = Web(search=[hit(artistName="Briar Finch")])
    assert LyricsFinder(web).find(TRACK) is None


def test_instrumentals_are_labelled():
    web = Web(exact=hit(instrumental=True, syncedLyrics=None, plainLyrics=None))
    assert LyricsFinder(web).find(TRACK)["instrumental"] is True


def test_nothing_found():
    assert LyricsFinder(Web()).find(TRACK) is None
