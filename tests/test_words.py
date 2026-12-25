"""Musify speaks the listener's language; the code has the English texts."""

import pytest

from musify import words
from musify.words import LANGUAGES, dotted, fitting, listed, number, plural, speak, spoken, tr


@pytest.fixture(autouse=True)
def in_english():
    yield
    speak("en")


def test_english_stands_in_the_code():
    assert spoken()["code"] == "en"
    assert tr("Play") == "Play"
    assert tr("Added {name}", name="music on nas") == "Added music on nas"
    assert plural(1, "{n} song", "{n} songs") == "1 song" and plural(2500, "{n} song", "{n} songs") == "2,500 songs"


def test_a_translation_takes_its_place(dictionary):
    dictionary("de", {"Play": "Abspielen", "Added {name}": "{name} hinzugefügt", "{n} songs in {place}": {"one": "{n} Titel in {place}", "other": "{n} Titel in {place}"}})
    assert tr("Play") == "Abspielen"
    assert tr("Added {name}", name="Musik auf nas") == "Musik auf nas hinzugefügt"
    assert plural(2500, "{n} song in {place}", "{n} songs in {place}", place="Musik") == "2.500 Titel in Musik"
    assert tr("Something new") == "Something new", "what has no translation is said in English"


def test_every_language_has_its_own_forms_for_numbers(dictionary):
    dictionary("pl", {"{n} songs": {"one": "{n} utwór", "few": "{n} utwory", "many": "{n} utworów"}})
    assert [plural(n, "{n} song", "{n} songs") for n in (1, 3, 5, 22, 25)] == ["1 utwór", "3 utwory", "5 utworów", "22 utwory", "25 utworów"]
    dictionary("ja", {"{n} songs": "{n} 曲"})
    assert plural(1, "{n} song", "{n} songs") == "1 曲"
    dictionary("fa", {})
    assert number(12) == "۱۲"


def kept(name):
    """With the invisible marks that keep it together."""
    return f"\u2068{name}\u2069"


def test_a_name_that_is_written_in_the_other_direction_keeps_together(dictionary):
    assert tr("Added {name}", name="שיר (חי)") == f"Added {kept('שיר (חי)')}"
    dictionary("he", {"Added {name}": "נוסף: {name}", "{n} songs in {place}": {"one": "שיר אחד בתוך {place}", "other": "{n} שירים בתוך {place}"}})
    assert tr("Added {name}", name="Music (nas)") == f"נוסף: {kept('Music (nas)')}"
    assert plural(1234, "{n} song in {place}", "{n} songs in {place}", place="Music") == f"1,234 שירים בתוך {kept('Music')}", "numbers fit in anywhere"
    assert tr("Added {name}", name=7) == "נוסף: 7"


def test_facts_in_a_line_stand_in_the_order_of_the_interface(dictionary):
    assert dotted("Ann, Ben", None, "Long Roads") == "Ann, Ben • Long Roads"
    assert dotted("Ann", "") == "Ann" and dotted() == ""
    assert dotted("דנה", "Long Roads") == f"\u200e{kept('דנה')} • Long Roads"
    dictionary("he", {})
    assert dotted("Ann", "Long Roads") == f"\u200f{kept('Ann')} • {kept('Long Roads')}"
    assert dotted("Ann") == "Ann", "a name alone has its own direction"
    both = listed([kept("Ann"), kept("Ben")])
    assert dotted(both, "Long Roads") == f"\u200f\u2067{both}\u2069 • {kept('Long Roads')}", "a list has that of the interface"


def test_a_list_has_the_commas_of_the_language(dictionary):
    assert listed(["2 songs", None, "3 playlists"]) == "2 songs, 3 playlists" and listed([]) == ""
    for code, says in (("de", "A, B"), ("ja", "A、B"), ("zh-HK", "A、B"), ("ko", "A, B"), ("fa", "A، B")):
        dictionary(code, {})
        assert listed(["A", "B"]) == says, code


def test_names_may_look_like_a_part_of_the_text():
    assert tr("“{name}” in {folder}", name="{folder} %s \\1", folder="Music") == "“{folder} %s \\1” in Music"


@pytest.mark.parametrize("desktop, language", [
    (["de_AT.UTF-8", "de_AT", "de.UTF-8", "de", "C"], "de"), (["en_US.UTF-8", "en_US", "en", "C"], "en"), (["C"], "en"), ([], "en"),
    (["zh_CN.UTF-8", "zh_CN", "zh", "C"], "zh"), (["zh_SG", "zh", "C"], "zh"), (["zh_TW.UTF-8", "zh_TW", "zh", "C"], "zh-TW"), (["zh_HK.utf8", "zh_HK", "zh"], "zh-HK"),
    (["zh_MO", "zh"], "zh-HK"), (["iw_IL", "iw", "C"], "he"), (["in_ID", "in"], "id"), (["pt_PT.UTF-8", "pt_PT", "pt", "C"], "pt"), (["ko_KR.eucKR", "ko_KR", "ko"], "ko"),
    (["nl_NL.UTF-8", "nl_NL", "nl", "de", "C"], "de"), (["nl_NL.UTF-8", "nl_NL", "nl", "en_GB", "de"], "en"), (["nl", "C"], "en"), (["POSIX"], "en"), (["fa_IR@euro"], "fa"),
])
def test_the_language_of_the_desktop(desktop, language):
    """Its own order counts. Where Musify knows none of its languages, it speaks English."""
    assert fitting(desktop) == language


def test_a_wish_comes_before_the_desktop():
    assert speak("", ["ja_JP", "ja"]) == "ja" == spoken()["code"]
    assert speak("sv") == "sv" == spoken()["code"] and words.desktop() == ["ja_JP", "ja"]
    assert speak("tlh") == "ja", "a language that a newer version had"
    assert [words.would_speak(wish) for wish in ("", "de", "tlh")] == ["ja", "de", "ja"] and spoken()["code"] == "ja"


def test_what_the_page_gets(dictionary):
    dictionary("he", {"Play": "הפעלה"})
    assert spoken() == {"code": "he", "words": {"Play": "הפעלה"}, "direction": "rtl"}
    speak("en")
    assert spoken() == {"code": "en", "words": {}, "direction": "ltr"}


def test_every_language_says_its_own_name():
    assert list(LANGUAGES.values()) == sorted(LANGUAGES.values()), "in an order in which one finds one's own"
    assert LANGUAGES["en"] == "English" and LANGUAGES["zh-TW"] == "繁體中文 (台灣)" and len(LANGUAGES) == 21


def test_how_long_ago(dictionary):
    assert [words.ago(seconds) for seconds in (20, 60, 59 * 60, 3600, 5 * 3600, 26 * 3600, 3 * 86400)] == [
        "just now", "1 minute ago", "59 minutes ago", "1 hour ago", "5 hours ago", "1 day ago", "3 days ago"]
    dictionary("de", {"just now": "gerade eben"})
    assert [words.ago(seconds) for seconds in (20, 5 * 60, 3 * 86400)] == ["gerade eben", "vor 5 Minuten", "vor 3 Tagen"]
    dictionary("he", {})
    assert words.ago(2 * 86400) == "לפני יומיים", "and not the number a second time, in brackets"


def test_names_of_countries(dictionary):
    assert words.country("DE") == "Germany"
    dictionary("fr", {})
    assert words.country("DE") == "Allemagne"


def test_hong_kong_is_called_what_people_call_it(dictionary):
    assert words.country("HK") == "Hong Kong" and words.country("GB") == "United Kingdom"
    dictionary("de", {})
    assert words.country("HK") == "Hongkong" and words.country("GB") == "Vereinigtes Königreich"


def test_in_the_order_of_a_dictionary(dictionary):
    assert words.in_order(["Zambia", "Åland", "Austria", "algeria"]) == ["Åland", "algeria", "Austria", "Zambia"]
    dictionary("sv", {})
    assert words.in_order(["Österrike", "Åland", "Zambia", "Algeriet"]) == ["Algeriet", "Zambia", "Åland", "Österrike"]


def test_how_large(dictionary):
    assert words.megabytes(42_400_000) == "42 MB"
    dictionary("fr", {})
    assert words.megabytes(42_400_000) == "42\u202fMo"
