# SPDX-License-Identifier: MIT
"""Writes lyrics in Latin letters, so that one can sing along without knowing the script.

Korean follows the official rules, Japanese the usual Hepburn spelling (read by MeCab), and everything else what ICU knows. Scripts
that leave out the vowels, such as Arabic and Hebrew, can't be sung from their letters alone and stay as they are.
"""

import functools
import re
import subprocess
import unicodedata

HAN, KANA = "\u3005-\u3007\u3400-\u9fff\uf900-\ufaff", "\u3041-\u3096\u309d-\u30ff"
CYRILLIC, GREEK = re.compile("[\u0400-\u04ff]+"), re.compile("[\u0370-\u03ff\u1f00-\u1fff'’]*[\u0370-\u03ff\u1f00-\u1fff]")
NEAR_CYRILLIC = (("іїєґ", "Ukrainian"), ("ѓќѕ", "Macedonian"), ("јљњћђџ", "Serbian"), ("ў", "Belarusian"), ("ыэё", "Russian"), ("ъ", "Bulgarian"))
INDIC = {
    "Devanagari": "\u0900-\u097f", "Bengali": "\u0980-\u09ff", "Gurmukhi": "\u0a00-\u0a7f", "Gujarati": "\u0a80-\u0aff", "Tamil": "\u0b80-\u0bff",
    "Telugu": "\u0c00-\u0c7f", "Kannada": "\u0c80-\u0cff", "Malayalam": "\u0d00-\u0d7f",
}
ENDS_QUIETLY = {"Devanagari", "Bengali", "Gurmukhi", "Gujarati"}  # the "a" that ends most words is not said


def latin(lines):
    """Each line in Latin letters, or None where there is nothing to change."""
    plain = [unicodedata.normalize("NFKC", line) for line in lines]
    song = "\n".join(plain)
    written = plain
    for change in (_korean, _east_asian, _cyrillic, _greek, _indic, _caucasian):
        written = change(written, song)
    return [re.sub(r"\s+", " ", new).strip() if new != old else None for new, old in zip(written, plain, strict=True)]


@functools.cache
def _icu(kind):
    import icu  # few need it, and it is large
    return icu.Transliterator.createInstance(kind).transliterate


def _replace(lines, pattern, say):
    """Puts `say(part)` for every part that fits the pattern, with a space where it would touch another word."""
    def put(match):
        text, start, end = match.string, match.start(), match.end()
        before, after = text[start - 1:start], text[end:end + 1]
        return " " * before.isalnum() + say(match[0]) + " " * after.isalnum()
    return [re.sub(pattern, put, line) for line in lines]


# ---- Korean

FIRST = "g kk n d tt r m b pp s ss _ j jj ch k t p h".split()
MIDDLE = "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split()
LAST = ["", *"g kk gs n nj nh d l lg lm lb ls lt lp lh m b bs s ss ng j ch k t p h".split()]
STOPS = {"g": "k", "kk": "k", "gs": "k", "k": "k", "lg": "k", "d": "t", "s": "t", "ss": "t", "j": "t", "ch": "t", "t": "t", "h": "t",
         "b": "p", "bs": "p", "p": "p", "lp": "p", "n": "n", "nj": "n", "nh": "n", "m": "m", "lm": "m", "ng": "ng",
         "l": "l", "lb": "l", "ls": "l", "lt": "l", "lh": "l"}  # how the end of a syllable is said before a consonant
NASAL = {"k": "ng", "t": "n", "p": "m"}
BREATHED = {"g": "k", "d": "t", "j": "ch", "b": "p"}


def _between(last, first, vowel):
    """What is said where two syllables meet."""
    if first == "_":  # nothing: the end of the one becomes the start of the other
        stays, moves = (last[:-1], last[-1]) if last in ("gs", "nj", "lg", "lm", "lb", "ls", "lt", "lp", "bs") else ("", last)
        if last in ("h", "ng", ""):
            return "ng" if last == "ng" else ""
        if last in ("nh", "lh"):
            return {"nh": "n", "lh": "r"}[last]
        if vowel == "i" and moves in ("d", "t"):
            moves = {"d": "j", "t": "ch"}[moves]
        return {"g": "k", "b": "p"}.get(stays, stays) + ("r" if moves == "l" else moves)
    if last in ("h", "nh", "lh") and first in BREATHED:
        return last[:-1] + BREATHED[first]
    if last in ("h", "nh", "lh") and first == "s":
        return last[:-1] + "s"
    if last == "h" and first == "n":
        return "nn"
    if first == "h" and last in ("g", "lg", "d", "b", "lb", "j", "nj"):
        return last[:-1] + BREATHED[last[-1]]
    if first == "h" and last in ("s", "t", "ch"):
        return "t" if last != "ch" else "ch"
    end = STOPS.get(last, "")
    if first in ("n", "m") and end in NASAL:
        return NASAL[end] + first
    if first == "r":
        if end in ("n", "l"):
            return "ll"
        return {**NASAL, "m": "m", "ng": "ng"}.get(end, "") + ("n" if end else "r")
    if first == "n" and end == "l":
        return "ll"
    return end + first


def _korean_word(word):
    said, last = "", None
    for letter in word:
        number = ord(letter) - 0xac00
        first, vowel, end = FIRST[number // 588], MIDDLE[number % 588 // 28], LAST[number % 28]
        said += (_between(last, first, vowel) if last is not None else first.strip("_")) + vowel
        last = end
    return said + STOPS.get(last, "")


def _korean(lines, _song):
    return _replace(lines, "[\uac00-\ud7a3]+", _korean_word)


# ---- Japanese and Chinese

MARKS = str.maketrans({"、": ", ", "。": ". ", "「": '"', "」": '"', "『": '"', "』": '"', "・": " ", "〜": "~"})
BELONGS_TO_VERB = {"て", "で", "ば", "ちゃ", "じゃ", "たり", "だり", "つつ"}
INFLECTED = {"動詞", "形容詞", "助動詞"}


def _east_asian(lines, song):
    """Where a song has kana, all of its signs are read as Japanese. Without any they are Chinese."""
    signs = re.compile(f"[{HAN}{KANA}]+")
    parts = sorted(set(signs.findall(song)))
    if not parts:
        return lines
    read = _japanese if re.search(f"[{KANA}]", song) else lambda parts: map(_icu("Han-Latin"), parts)
    said = dict(zip(parts, read(parts), strict=True))

    def change(line):
        inside = signs.findall(line)
        return _replace([line.translate(MARKS)], signs, said.get)[0] if inside and None not in map(said.get, inside) else line
    return [change(line) for line in lines]


def _japanese(parts):
    """How each part is read, or None where that isn't known."""
    parts = [re.sub("(?<![一二三四五六七八九十百千万])([一二])人(?![前組])", lambda m: {"一": "ひとり", "二": "ふたり"}[m[1]], part) for part in parts]
    try:
        answer = subprocess.run(["mecab"], input="".join(part + "\n" for part in parts), capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=20, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return [None if re.search(f"[{HAN}]", part) else _romaji(part) for part in parts]
    sentences = answer.split("EOS\n")
    return [_sentence([row.split("\t") for row in sentence.splitlines() if "\t" in row]) for sentence in sentences[:len(parts)]]


def _sentence(tokens):
    words, before, before_detail = [], "", ""
    for surface, features in tokens:
        kind, detail, *more = features.split(",")
        base, reading, spoken = more[4], *(more[5:7] if len(more) > 6 else (surface, surface))
        if reading[-1:] in "ハヘ" and spoken[-1:] in "ワエ":
            reading = reading[:-1] + spoken[-1]
        if surface == "を":
            reading = "オ"
        joined = before in INFLECTED and (
            kind == "助動詞" and base not in ("です", "だ", "らしい") or detail == "接続助詞" and surface in BELONGS_TO_VERB
            or kind == "動詞" and (detail == "接尾" or detail == "非自立" and surface[0] in "てでちじと"))
        joined = joined or kind == "名詞" and detail == "接尾" or before == "接頭詞" or detail == before_detail == "数"
        if joined and words:
            words[-1] += reading
        else:
            words.append(reading)
        before, before_detail = kind, detail
    return " ".join(map(_romaji, words))


def _romaji(kana):
    said = _icu("Katakana-Latin")(_icu("Hiragana-Katakana")(kana))
    return re.sub("u~(?=[aeio])", "w", re.sub("vu~(?=[aeio])", "v", said)).replace("dz", "z")


# ---- Russian and its relatives, Greek

def _cased(new, old):
    return new.upper() if len(old) > 1 and old.isupper() else new[:1].upper() + new[1:] if old[:1].isupper() else new


def _cyrillic(lines, song):
    song = song.casefold()
    language = next((name for letters, name in NEAR_CYRILLIC if any(letter in song for letter in letters)), "Russian")

    def say(word):
        said = re.sub("[ʹʺ·]", "", _icu(f"{language}-Latin/BGN")(word.lower()))
        return _cased(re.sub("(?<=h)ë", "o", said).replace("yë", "yo").replace("ë", "yo"), word)
    return _replace(lines, CYRILLIC, say)


def _greek(lines, _song):
    def say(text):
        return unicodedata.normalize("NFC", unicodedata.normalize("NFD", _icu("Greek-Latin/UNGEGN")(text)).replace("\u0331", ""))
    return _replace(lines, GREEK, say)


# ---- India and Bangladesh

VOWEL = "[aāiīuūeēoō]"
SOUND = re.compile(f"[kgcjṭḍṛtdpb]h|{VOWEL}|.")


def _said(word, kind):
    """Without the "a" that belongs to the letters but not to the word: "tuma" is said "tum", and "karanā" is said "karnā"."""
    sounds = SOUND.findall(word)
    vowel = [bool(re.fullmatch(VOWEL, sound)) for sound in sounds]
    if sounds[-1] == "a" and any(vowel[:-1]) and not vowel[-2]:
        crowded = not vowel[-3] if len(sounds) > 2 else False
        if not crowded or kind != "Bengali" and sounds[-2] not in "yrvl":
            del sounds[-1], vowel[-1]
    if kind != "Bengali":
        for i in range(len(sounds) - 3, 1, -1):
            if sounds[i] == "a" and vowel[i - 2] and not vowel[i - 1] and not vowel[i + 1] and vowel[i + 2]:
                del sounds[i], vowel[i]
    return "".join(sounds)


def _indic(lines, _song):
    for kind, letters in INDIC.items():
        def say(text, kind=kind):
            said = unicodedata.normalize("NFC", _icu(f"{kind}-Latin")(text.replace("ং", "ng"))).replace("m\u0310", "ṁ").replace("'", "")
            if kind in ENDS_QUIETLY:
                said = re.sub(r"\w+", lambda word: _said(word[0], kind), said)
            said = re.sub("ṁ(?=[pbm])", "m", said).replace("ṁ", "n").replace("ch", "\0").replace("c", "ch").replace("\0", "chh")
            said = re.sub("[śṣ]", "sh", said).replace("ḻ", "zh")
            return "".join(letter for letter in unicodedata.normalize("NFD", said) if not unicodedata.combining(letter))
        lines = _replace(lines, f"[{letters}\u200c\u200d]+", say)
    return lines


def _caucasian(lines, _song):
    for kind, letters in (("Georgian", "\u10a0-\u10ff"), ("Armenian", "\u0531-\u058f")):
        lines = _replace(lines, f"[{letters}]+", lambda text, kind=kind: _icu(f"{kind}-Latin/BGN")(text).replace("’", ""))
    return lines
