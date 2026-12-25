# SPDX-License-Identifier: MIT
"""What Musify says, in the listener's language.

The code has it in English. The folder `languages` has a file for every other language, with the translations by their English text.
Which one it is gets decided once, before the window is made, see app.py. The page has the same functions, see ui/words.js.
"""

import functools
import json
import pathlib
import re
import unicodedata

FOLDER = pathlib.Path(__file__).parent / "languages"
LANGUAGES = {
    "id": "Bahasa Indonesia", "de": "Deutsch", "en": "English", "es": "Español", "fr": "Français", "it": "Italiano", "pl": "Polski",
    "pt": "Português", "sv": "Svenska", "vi": "Tiếng Việt", "tr": "Türkçe", "ru": "Русский", "he": "עברית", "fa": "فارسی", "hi": "हिन्दी",
    "th": "ไทย", "ja": "日本語", "zh": "简体中文", "zh-TW": "繁體中文 (台灣)", "zh-HK": "繁體中文 (香港)", "ko": "한국어",
}
FROM_RIGHT_TO_LEFT = {"fa", "he"}
LEFTWARD = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")  # Hebrew, Arabic and their relatives
COMMA = {"fa": "، ", "ja": "、", "zh": "、", "zh-TW": "、", "zh-HK": "、"}
OTHER_NAMES = {"iw": "he", "in": "id", "c": "en", "posix": "en"}
TRADITIONAL = {"TW": "zh-TW", "HK": "zh-HK", "MO": "zh-HK"}
LENGTHS = ((86400, "DAY"), (3600, "HOUR"), (60, "MINUTE"))

_spoken = {"code": "en", "words": {}}
_desktop = []


def fitting(names):
    """The first of these languages that Musify speaks. They are named as desktops do it, such as "zh_TW.UTF-8"."""
    for name in names:
        language, _, place = re.split("[.@]", name)[0].partition("_")
        code = OTHER_NAMES.get(language.lower(), language.lower())
        if code == "zh" and place in TRADITIONAL:
            return TRADITIONAL[place]
        if code in LANGUAGES:
            return code
    return "en"


def desktop():
    """The languages of the desktop, the favourite first."""
    return list(_desktop)


def would_speak(wish):
    """The language that Musify speaks if somebody wishes for this one, or for that of the desktop, which is ""."""
    return wish if wish in LANGUAGES else fitting(_desktop)


def speak(wish, desktop=None):
    """From now on everything is said in this language. `desktop` has those of the desktop, if they aren't known yet."""
    if desktop is not None:
        _desktop[:] = desktop
    code = would_speak(wish)
    words = {} if code == "en" else json.loads((FOLDER / f"{code}.json").read_text(encoding="utf-8")) if (FOLDER / f"{code}.json").exists() else {}
    _spoken.update(code=code, words=words)
    _icu.cache_clear()
    return code


def spoken():
    """What the page has to know."""
    return {**_spoken, "direction": "rtl" if _spoken["code"] in FROM_RIGHT_TO_LEFT else "ltr"}


def for_pages():
    """The languages in which websites shall be, the best one first."""
    return list(dict.fromkeys([_spoken["code"], "en"]))


def isolated(name):
    """A name that is written in the other direction would mix up the sentence that it stands in. Between two invisible marks it
    keeps together, and with it what follows. Numbers fit in anywhere. Several names, which have such marks of their own, stand in
    the order of the interface; one alone goes by its first letter."""
    name = str(name)
    leftward = _spoken["code"] in FROM_RIGHT_TO_LEFT
    if not (any(unicodedata.category(letter)[0] not in "NPZ" for letter in name) if leftward else LEFTWARD.search(name)):
        return name
    return f"{'\u2068' if '\u2068' not in name else '\u2067' if leftward else '\u2066'}{name}\u2069"


def _filled(text, values):
    return re.sub(r"\{(\w+)\}", lambda part: isolated(values.get(part[1], part[0])), text) if values else text


def tr(text, **values):
    """tr("Added {name}", name="Music") → "Added Music", or what that is in the listener's language."""
    return _filled(_spoken["words"].get(text, text), values)


def plural(n, one, many, **values):
    """plural(3, "{n} song", "{n} songs") → "3 songs". A translation has a text for each form that its language has."""
    forms = _spoken["words"].get(many)
    if forms is None:
        form = one if n == 1 else many
    elif isinstance(forms, str):
        form = forms
    else:
        form = forms.get(_icu("PluralRules").select(n)) or forms.get("other", many)
    return _filled(form, {"n": number(n), **values})


def dotted(*facts):
    """dotted("Album", "", "Ann") → "Album • Ann". They stand in the order of the interface, whatever they are written in."""
    facts = [str(fact) for fact in facts if fact]
    text = " • ".join(map(isolated, facts))
    if len(facts) < 2:
        return "".join(facts)
    return f"\u200f{text}" if _spoken["code"] in FROM_RIGHT_TO_LEFT else f"\u200e{text}" if "\u2068" in text else text


def listed(things):
    """What a list looks like: 2 songs, 7 min. Nothing is said of what is missing."""
    return COMMA.get(_spoken["code"], ", ").join(filter(None, things))


# ---- what is known about every language already

@functools.lru_cache
def _icu(kind):
    import icu  # large, and English does without most of it
    locale = icu.Locale(_spoken["code"])
    return {
        "PluralRules": icu.PluralRules.forLocale, "NumberFormat": icu.NumberFormat.createInstance, "Collator": icu.Collator.createInstance,
        "RelativeDateTimeFormatter": icu.RelativeDateTimeFormatter, "Locale": lambda locale: locale,
        "Megabytes": lambda locale: icu.NumberFormatter.withLocale(locale).unit(icu.MeasureUnit.createMegabyte()).precision(icu.Precision.integer()),
    }[kind](locale)


def number(n):
    return f"{n:,}" if _spoken["code"] == "en" else _icu("NumberFormat").format(n)


def ago(seconds):
    """'5 minutes ago'"""
    import icu
    for length, unit in LENGTHS:
        if seconds >= length:
            said = _icu("RelativeDateTimeFormatter").formatNumeric(-float(seconds // length), getattr(icu.URelativeDateTimeUnit, unit))
            return re.sub(r" \(\d+\)$", "", said)  # Hebrew has words of their own for one and two days, and adds the number
    return tr("just now")


def megabytes(size):
    """'42 MB'"""
    return _icu("Megabytes").formatDouble(size / 1e6)


def country(code):
    import icu
    if code == "HK":  # nobody would look for its full name, "Hong Kong SAR China"
        return icu.LocaleDisplayNames.createInstance(_icu("Locale"), [icu.UDisplayContext.LENGTH_SHORT]).regionDisplayName(code)
    return icu.Locale("", code).getDisplayCountry(_icu("Locale"))


def in_order(names):
    """Sorted as in a dictionary of the language."""
    return sorted(names, key=_icu("Collator").getSortKey)
