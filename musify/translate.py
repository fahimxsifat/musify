# SPDX-License-Identifier: MIT
"""Translates lyrics on this computer, with the engine and the models that Mozilla made for Firefox.

Nobody else learns what is translated. A model is fetched once for each language, by way of English.
"""

import contextlib
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import zlib
from collections import Counter

from .web import Session
from .words import tr

LIST = "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data/db/models.json"
LIST_IS_NEW_FOR = 30 * 24 * 3600  # seconds
TARGETS = ("af ar az be bg bn bs ca cs da de el en es et eu fa fi fr gl gu he hi hr hu id is it ja kn ko lt lv ml mr ms "
           "nb nl pl pt ro ru sk sl sq sr sv ta te th tl tr ug uk ur vi zh zh_hant").split()
HERE = pathlib.Path(__file__).parent / "translator"
TAKES_AT_MOST = 120  # seconds, for one song on a slow computer
IN_LATIN = set("af az bs ca cs da de en es et eu fi fr gl hr hu id is it lt lv ms nb nl no pl pt ro sk sl sq sv tl tr vi".split())

# ---- which language is it?

ONE_LANGUAGE = {"BENGALI": "bn", "GUJARATI": "gu", "TAMIL": "ta", "TELUGU": "te", "KANNADA": "kn", "MALAYALAM": "ml",
                "THAI": "th", "GREEK": "el", "HEBREW": "he"}
# Letters that only some of the languages with the same script have; the first that fits is the language.
TELLING = {
    "CYRILLIC": [("әғқңөұүһѓќѕ", None), ("ў", "be"), ("їєґ", "uk"), ("ђћџј", "sr"), ("ыэё", "ru"), ("і", "uk")],
    "ARABIC": [("ۈۋې", "ug"), ("ٹڈڑںے", "ur"), ("پچژگ", "fa")],
}
TRADITIONAL = "們個這說對時會來還沒過國學愛聽無夢淚後給讓裡樂為開關長間從兒點頭邊見風雲飛車門問馬與"
SIMPLIFIED = "们个这说对时会来还没过国学爱听无梦泪后给让里乐为开关长间从儿点头边见风云飞车门问马与"
SUNG = re.compile(r"(?:(?:la|na|da|ba|doo?|du|sha|ha|ah|oh|ooh|uh|eh|ay|ey|hey|yeah|yea|woo|whoa|woah|h?m+|o+h*|a+h*|u+h*)-?)+")
# Common words of languages that are often written in Latin letters, although nobody translates them that way.
WRITTEN_OTHERWISE = [frozenset(words.split()) for words in (
    "hai hain nahi nahin mein tere mere tera mera teri meri tujhe mujhe tumhe kya kyun dil yeh woh hoon aur toh bhi jaise pyaar pyar ishq zindagi jaan raat tum hum koi kuch",
    "ami tumi amar tomar amake tomake ache nei jani kichu bhalobasha bhalobashi mon keno ekta shudhu kothay ashe jabo chai pashe tomay amay",
    "tenu mainu tainu kudi munda jatt sohniye mundeya kithe nahi meri teri mera tera",
    "kimi boku watashi anata kokoro sekai yume ima zutto itsu itsumo nai kara made dake demo desu shite wo ga wa ni",
    "neoui neoreul naega nae neol geu sarang sarangi eopseo isseo haneul geudae geudaeui uri uriga gateun hago naui nan neon",
    "naan enna unna unnai nee oru illa ennai nenu neevu cheppu kaadu ledu ante naa",
)]


def _script(letter):
    return unicodedata.name(letter, "?").split()[0]


def _guess(text):
    from langdetect import DetectorFactory, LangDetectException, detect_langs  # few need it, and it reads many files
    DetectorFactory.seed = 0  # the same answer every time
    try:
        found = {guess.lang: guess.prob for guess in detect_langs(text)}
    except LangDetectException:
        return None
    best, sure = next(((language, prob) for language, prob in found.items() if language != "en" and prob > 0.3), ("en", 0))
    return best if sure + found.get("en", 0) > 0.8 else None  # many songs are partly in English


def language_of(text):
    """The language of some lyrics as Mozilla calls it, or None when it isn't clear."""
    letters = Counter(_script(letter) for letter in text if letter.isalpha())
    total = sum(letters.values())
    if total < 6:
        return None
    if letters["HIRAGANA"] + letters["KATAKANA"] > total * 0.05:
        return "ja"
    if letters["HANGUL"] > total * 0.1:
        return "ko"
    if letters["CJK"] > total * 0.1:
        return "zh_hant" if sum(map(text.count, TRADITIONAL)) > sum(map(text.count, SIMPLIFIED)) else "zh"
    script, many = max(((s, n) for s, n in letters.items() if s != "LATIN"), key=lambda found: found[1], default=("", 0))
    if many > total * 0.25:
        if script in ONE_LANGUAGE:
            return ONE_LANGUAGE[script]
        for telling, language in TELLING.get(script, ()):
            if any(letter in text.lower() for letter in telling):
                return language
        guess = _guess(text)
        return guess if guess in ({"hi", "mr"} if script == "DEVANAGARI" else {"ar"} if script == "ARABIC" else {"ru", "bg", "uk"}) else None
    words = [word for word in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)?", text.lower()) if not SUNG.fullmatch(word)]
    if len(set(words)) < 4 or any(sum(word in common for word in words) > len(words) * 0.16 for common in WRITTEN_OTHERWISE):
        return None
    return _guess(" ".join(words))


def target_for(name):
    """What the translator calls a language of the desktop, such as "pt_BR.UTF-8"."""
    language, _, place = name.partition(".")[0].replace("-", "_").partition("_")
    if language == "zh" and place.upper() in ("TW", "HK", "MO", "HANT"):
        return "zh_hant"
    language = {"nn": "nb", "no": "nb", "fil": "tl", "iw": "he", "in": "id"}.get(language, language)
    return language if language in TARGETS else None


# ---- the engine

class TranslatorError(Exception):
    """Something the listener should be told."""


def run_engine(models, lines):
    """Translates in a program of its own: it needs a lot of memory, but only for a moment."""
    try:
        ran = subprocess.run([sys.executable, "-I", "-B", str(HERE / "run.py")], input=json.dumps({"models": models, "lines": lines}),
                             capture_output=True, text=True, encoding="utf-8", timeout=TAKES_AT_MOST)
        return json.loads(ran.stdout)["lines"] if ran.returncode == 0 else _failed()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        _failed()


def _failed():
    raise TranslatorError(tr("The translator doesn't work on this computer"))


class Network:
    def size(self, address):
        answer = Session().head(address, timeout=(6, 15))
        answer.raise_for_status()
        return int(answer.headers.get("Content-Length") or 0)

    def read(self, address):
        with Session().get(address, timeout=(6, 30), stream=True, headers={"Accept-Encoding": "identity"}) as answer:
            answer.raise_for_status()
            yield from answer.iter_content(1 << 16)


class Translator:
    def __init__(self, folder, network=None, engine=run_engine):
        self._folder = pathlib.Path(folder)
        self._network = network or Network()
        self._engine = engine
        self._list = None
        self._busy = threading.Lock()  # one after the other: each takes all the memory it can use

    def translate(self, lines, target, fetch=False, progress=lambda done, total: None):
        """The lines in another language, with None where that is of no use. None when there is nothing to translate.

        Without `fetch`, a missing model is only offered: {"needs": bytes}.
        """
        source = language_of("\n".join(lines))
        if not source or source == target:
            return None
        with self._busy:
            steps = [(source, target)] if "en" in (source, target) else [(source, "en"), ("en", target)]
            names = ["-".join(step) for step in steps]
            missing = [name for name in names if not (self._folder / name / "model").exists()]
            if missing:
                files = {name: self._files(name) for name in missing}
                if None in files.values():
                    return None
                with self._reaching():
                    sizes = {address: self._network.size(address) for parts in files.values() for address, _hash in parts.values()}
                total = sum(sizes.values())
                if not fetch:
                    return {"from": source, "to": target, "needs": total}
                done = 0
                for name, parts in files.items():
                    done = self._fetch(name, parts, done, total, progress)
            return {"from": source, "to": target, "lines": self._translated(names, lines, source not in IN_LATIN and target == "en")}

    def _translated(self, names, lines, latin_is_english):
        """`latin_is_english`: in a Korean song, for example, a line in Latin letters needs no translation into English."""
        wanted = [line for line in dict.fromkeys(lines) if re.search(r"[^\W\d_]", line) and not (latin_is_english and line.isascii())]
        models = [{"name": name, **{part: str(self._folder / name / part) for part in ("model", "shortlist")},
                   "vocabs": [str(path) for path in sorted((self._folder / name).glob("vocab*"))]} for name in names]
        said = dict(zip(wanted, self._engine(models, wanted), strict=True)) if wanted else {}
        return [said[line] if line in said and said[line].strip().casefold() != line.strip().casefold() else None for line in lines]

    # ---- the models

    @contextlib.contextmanager
    def _reaching(self):
        try:
            yield
        except (OSError, zlib.error, EOFError, ValueError) as error:
            raise TranslatorError(tr("Can't reach the place where the translations come from")) from error

    def _models(self):
        kept = self._folder / "models.json"
        if self._list is None:
            try:
                if time.time() - kept.stat().st_mtime < LIST_IS_NEW_FOR:
                    self._list = json.loads(kept.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        if self._list is None:
            with self._reaching():
                text = b"".join(self._network.read(LIST))
                self._list = json.loads(text)
            self._folder.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(text)
        return self._list

    def _files(self, name):
        """The addresses of a model's files, each with its hash where it is known; None when there is no such model."""
        models = self._models()
        found = min(models["models"].get(name, ()), default=None, key=lambda model: (
            not (model.get("releaseStatus") or "").startswith("Release"), model["files"]["model"].get("uncompressedSize") or 0))
        if not found:
            return None
        parts = {"model": "model", "lexicalShortlist": "shortlist", "vocab": "vocab", "srcVocab": "vocab1", "trgVocab": "vocab2"}
        return {parts[part]: (f"{models['baseUrl']}/{file['path']}", file.get("uncompressedHash"))
                for part, file in found["files"].items() if part in parts}

    def _fetch(self, name, parts, done, total, progress):
        """Puts a model in its place only when all of it has arrived."""
        self._folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self._folder, prefix=".arriving-") as arriving:
            made = pathlib.Path(arriving, name)
            made.mkdir()
            for part, (address, known) in parts.items():
                seen, unpack = hashlib.sha256(), zlib.decompressobj(zlib.MAX_WBITS | 16)
                with self._reaching(), open(made / part, "wb") as file:
                    for piece in self._network.read(address):
                        done += len(piece)
                        progress(done, total)
                        data = unpack.decompress(piece)
                        seen.update(data)
                        file.write(data)
                if known and seen.hexdigest() != known or not unpack.eof:
                    raise TranslatorError(tr("The translation arrived damaged. Please try again."))
            shutil.rmtree(self._folder / name, ignore_errors=True)
            made.rename(self._folder / name)
        return done

    def room(self):
        """How many bytes the models take on this computer."""
        return sum(path.stat().st_size for path in self._folder.glob("*/*") if path.is_file())

    def clear(self):
        with self._busy:
            shutil.rmtree(self._folder, ignore_errors=True)
            self._list = None
