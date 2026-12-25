"""Everything that Musify says can be translated, and is."""

import functools
import json
import re

import pytest
import texts
from musify.words import FOLDER, FROM_RIGHT_TO_LEFT, LANGUAGES, plural, speak

OTHERS = sorted(set(LANGUAGES) - {"en"})
ENDS = {".": ".。।", "?": "?？؟", "…": "…", ":": ":："}  # how a text ends in English, and in others
WITHOUT_ENDS = {"th": ".?"}  # Thai has no full stop, and hardly ever a question mark
LETTER_FROM_THE_RIGHT = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")


def found_in(folder, name, code):
    path = folder / name
    path.write_text(code, encoding="utf-8")
    found, forgotten = texts.in_script(path) if path.suffix == ".js" else texts.in_module(path)
    return [(text.one, text.text) if text.one else text.text for text in found], [line.partition(": ")[2] for line in forgotten]


def test_nobody_has_forgotten_to_mark_a_text():
    assert texts.everything()[1] == []


def test_no_sentence_is_made_out_of_pieces():
    """Other languages put the words in another order. Only what ends with "…" says all there is to say, and a number may follow."""
    pieces = re.compile(r"""(?:tr|plural)\((?:'[^']*[^'…]'|"[^"]*[^"…]")[^`{}]*\)\} \$\{|\} \$\{(?:tr|plural)\(""")
    assert [f"{path.name}: {line.strip()}" for path in texts.SCRIPTS for line in path.read_text(encoding="utf-8").splitlines() if pieces.search(line)] == []


def test_texts_are_found_in_scripts(tmp_path):
    assert found_in(tmp_path, "some.js", r"""
        // Nobody reads 'This one'
        const a = tr('Play it'), b = 'Not marked', c = `${many} songs were found, see /* here */`, d = many / 2 / 'x'.length;
        plural(songs.length, '{n} song in {place}', '{n} songs in {place}', { place: tr('It\'s here') });
        h('p', { title: "Another one" }, trWith('From {site}', { site: link('LRCLIB') }), icon('play'), /Not “this” pattern/u);
        const e = { 'aria-label': `Say ${kind === 'x' ? 'Yes please' : `${tr('No')}, never mind`} now` };
    """) == (
        ["Play it", ("{n} song in {place}", "{n} songs in {place}"), "It's here", "From {site}", "No"],
        ["Not marked", " songs were found, see /* here */", "Another one", "Say ", "Yes please", ", never mind"])


def test_texts_are_found_in_python(tmp_path):
    assert found_in(tmp_path, "some.py", '''
"""Nobody reads this one."""
WAYS = {"near": "In this room", "gtk": require_version("Gtk", "4.0")}
def say(name, many):
    """Nor this one."""
    row.set_title(tr("Play it"), subtitle=f"By {name} and others")
    row.set_name("a.b-c", "SELECT x FROM y", "Content-Type", "MIXED_up", "playbin")
    return plural(many, "{n} song", "{n} songs"), name.tr("Go on")
''') == (["Play it", ("{n} song", "{n} songs"), "Go on"], ["In this room", "By ", " and others"])


def test_a_text_stands_in_the_call_itself(tmp_path):
    """Otherwise nobody knows what there is to translate."""
    problem = "the text has to stand in the call itself"
    assert found_in(tmp_path, "some.js", "tr(name); tr(`Added ${name}`); tr('Added ' + name); plural(n, one, '{n} songs'); tr('Fine', { name });") == (
        ["Fine"], [problem] * 4 + ["Added "] * 2)
    assert found_in(tmp_path, "some.py", "def say(name):\n    tr(name), tr(f'Added {name}'), plural(2, name, '{n} songs')\n")[1][:3] == [problem] * 3


def test_every_place_in_a_text_is_filled(tmp_path):
    assert found_in(tmp_path, "some.js", "tr('{a} by {b}', { a, c: [1, { b }] }); tr('{a} and {b}', { ...all }); tr('{a} alone'); plural(n, '{n} in {place}', '{n} in {place}', { place });")[1] == [
        "nothing is given for {b}", "nothing is given for {a}"]
    assert found_in(tmp_path, "some.py", "def say():\n    tr('{a} by {b}', a=1), plural(2, '{n} in {place}', '{n} in {place}', place=2)\n")[1] == ["nothing is given for {b}"]


# ---- the translations


@functools.cache
def to_translate():
    """Every text, and with it whether it is about a number of things."""
    return {text.text: text.one is not None for text in texts.everything()[0]}


@functools.cache
def spoken_in(code):
    return json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8"))


@functools.cache
def numbers_of(code):
    """The forms that nouns have after a number, and the numbers up to 1000 that go with each: "one" [1], "few" [2, 3, 4, 22, …], …"""
    import icu
    rules, forms = icu.PluralRules.forLocale(icu.Locale(code)), {}
    for n in range(1001):
        forms.setdefault(rules.select(n), []).append(n)
    return forms


def versions(code):
    """Every translation with its English text; that of a number of things once for each form."""
    for text, said in spoken_in(code).items():
        yield from ((text, one) for one in (said.values() if isinstance(said, dict) else [said]))


@pytest.mark.parametrize("code", OTHERS)
def test_a_language_has_every_text_and_no_others(code):
    assert set(spoken_in(code)) == set(to_translate())


@pytest.mark.parametrize("code", OTHERS)
def test_numbers_of_things_have_every_form_of_the_language(code):
    forms = numbers_of(code)
    wrong = {text: said for text, said in spoken_in(code).items() if isinstance(said, dict) != (to_translate().get(text, False) and len(forms) > 1)
             or isinstance(said, dict) and set(said) != set(forms)}
    assert wrong == {}


@pytest.mark.parametrize("code", OTHERS)
def test_every_number_of_things_can_be_said(code):
    speak(code)
    try:
        for text in texts.everything()[0]:
            if text.one is not None:
                others = {name: name for name in texts.PLACE.findall(text.text) if name != "n"}
                said = [plural(n, text.one, text.text, **others) for n in (*range(31), 100, 101, 1000, 1_000_000)]
                assert all(one and "{" not in one for one in said)
    finally:
        speak("en")


@pytest.mark.parametrize("code", OTHERS)
def test_a_translation_has_the_same_places_to_fill(code):
    """Only a form for a single number can do without that number: "one song"."""
    wrong = []
    for text, said in spoken_in(code).items():
        for form, one in (said.items() if isinstance(said, dict) else [("", said)]):
            wanted, found = sorted(texts.PLACE.findall(text)), sorted(texts.PLACE.findall(one))
            alone = form and len(numbers_of(code)[form]) == 1
            if found != wanted and not (alone and found == sorted(set(wanted) - {"n"})):
                wrong.append((text, one))
    assert wrong == []


@pytest.mark.parametrize("code", OTHERS)
def test_a_translation_ends_like_the_text(code):
    def ending(text, signs):
        text = text.rstrip("»”」』“\"")
        return next((sign for sign in ENDS if text.endswith(tuple(signs[sign]))), "")
    without = WITHOUT_ENDS.get(code, "")
    english = {sign: sign for sign in ENDS}
    wrong = [(text, said) for text, said in versions(code) if ending(said, ENDS) != ending(text, english) and not (ending(text, english) in without and not ending(said, ENDS))]
    assert wrong == []


@pytest.mark.parametrize("code", OTHERS)
def test_a_translation_has_no_stray_signs(code):
    wrong = [(text, said) for text, said in versions(code) if not said or said != said.strip() or "  " in said or '"' in said or "<" in said
             or "&" in said and "&" not in text or said.count("\n") != text.count("\n") or "{" in texts.PLACE.sub("", said) or "}" in texts.PLACE.sub("", said)]
    assert wrong == []


@pytest.mark.parametrize("code", sorted(FROM_RIGHT_TO_LEFT))
def test_what_begins_with_another_script_still_goes_from_right_to_left(code):
    """GTK and the page go by the first letter of a text. An invisible mark is one, too."""
    wrong = [said for _, said in versions(code) if LETTER_FROM_THE_RIGHT.search(said) and re.match(r"[^\u0590-\u08ff\u200f]*(\{\w+\}|[A-Za-z])", said)]
    assert wrong == []


def test_the_button_at_discord_has_a_short_name():
    """Discord takes at most 32 characters, and otherwise shows nothing of the song."""
    names = {code: spoken_in(code)["Listen on YouTube Music"] for code in OTHERS}
    assert {code: name for code, name in names.items() if len(name) > 32} == {}


def test_python_says_nothing_before_the_language_is_known(tmp_path):
    early = "the language isn't known yet when this is said"
    assert found_in(tmp_path, "some.py", "NAME = tr('Early')\nclass A:\n    name = tr('Early too')\ndef say(name=tr('Also early')):\n    return tr('Late'), lambda: tr('Later')\n")[1] == [early] * 3
