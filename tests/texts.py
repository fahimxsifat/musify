# SPDX-License-Identifier: MIT
"""The texts that people read, as they are found in the code: those that can be translated, and those that somebody forgot
to mark. Texts are marked with `tr` and `plural`, and in the scripts also with `trWith`.

`python3 -I tests/texts.py` prints everything that there is to translate, as JSON.
"""
import ast
import json
import re
from collections import namedtuple
from pathlib import Path

MUSIFY = Path(__file__).resolve().parent.parent / "musify"
SCRIPTS = sorted([*(MUSIFY / "ui").rglob("*.js"), *(MUSIFY / "phone").glob("*.js")])
MODULES = sorted(MUSIFY.glob("*.py"))

PLACE = re.compile(r"\{(\w+)\}")
Text = namedtuple("Text", "text one place")  # `one` is the English singular if the text is about a number of things

# ---- scripts

Token = namedtuple("Token", "kind value line")
TOKEN = re.compile(r"""
    (?P<nothing> \s+ | //[^\n]* | /\*.*?\*/ )
  | (?P<text> '(?:[^'\\\n]|\\.)*' | "(?:[^"\\\n]|\\.)*" )
  | (?P<number> \.?\d[\w.]* )
  | (?P<name> [A-Za-z_$][\w$]* )
  | (?P<sign> => | \?\. | \?\? | \.\.\. | \S )
""", re.X | re.S)
PIECE = re.compile(r"(?:[^`\\$]|\\.|\$(?!\{))*", re.S)  # what stands between the values of a template
PATTERN = re.compile(r"/(?:[^/\\\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/[a-z]*")
BEFORE_A_PATTERN = {"return", "typeof", "case", "in", "of", "await", "yield", "else"}
ESCAPED = re.compile(r"\\(?:u\{([0-9a-fA-F]+)\}|u([0-9a-fA-F]{4})|x([0-9a-fA-F]{2})|(.))", re.S)


def unescaped(text):
    letters = {"n": "\n", "t": "\t", "\n": ""}
    return ESCAPED.sub(lambda m: chr(int(m[1] or m[2] or m[3], 16)) if m[4] is None else letters.get(m[4], m[4]), text)


def tokens_of(code):
    """Everything in a script but its comments. A template is a "`", its pieces, and a "`"; values stand between "${" and "}"."""
    tokens, inside, at, line = [], [], 0, 1

    def add(kind, value, length):
        nonlocal at, line
        if kind != "nothing":
            tokens.append(Token(kind, value, line))
        line += code.count("\n", at, at + length)
        at += length

    def pattern_may_follow():
        if not tokens:
            return True
        last = tokens[-1]
        return last.value in BEFORE_A_PATTERN if last.kind == "name" else last.kind == "sign" and last.value not in (")", "]", "}", "`")

    while at < len(code):
        if inside and inside[-1] == "`":
            piece = PIECE.match(code, at).group()
            add("piece", unescaped(piece), len(piece))
            if code.startswith("${", at):
                add("sign", "${", 2)
                inside.append("${")
            else:
                add("sign", "`", 1)
                inside.pop()
            continue
        found = TOKEN.match(code, at)
        kind, value = found.lastgroup, found.group()
        if value == "/" and pattern_may_follow() and (pattern := PATTERN.match(code, at)):
            add("pattern", pattern.group(), len(pattern.group()))
            continue
        if value == "`" or value == "{":
            inside.append(value)
        elif value == "}":
            inside.pop()
        add(kind, unescaped(value[1:-1]) if kind == "text" else value, len(value))
    return tokens


def end_of_argument(tokens, at):
    """Where the argument of a call that begins at `at` ends: at a comma, or at the bracket behind the last one."""
    depth = 0
    for i in range(at, len(tokens)):
        kind, value, _ = tokens[i]
        if kind != "sign":
            continue
        if depth == 0 and value in (",", ")"):
            return i
        depth += (value in ("(", "[", "{", "${")) - (value in (")", "]", "}"))
    raise ValueError("a call without an end")


def given(tokens, at):
    """The names of the values in the "{ … }" that begins at `at`. None if it isn't as simple as that."""
    if tokens[at].value != "{":
        return None
    names, depth = set(), 0
    for i in range(at, len(tokens)):
        kind, value, _ = tokens[i]
        depth += (kind == "sign" and value in ("(", "[", "{", "${")) - (kind == "sign" and value in (")", "]", "}"))
        if depth == 0:
            return names
        if depth == 1 and tokens[i - 1].value in ("{", ",") and tokens[i - 1].kind == "sign":
            if value == "...":
                return None
            names.add(value)
    raise ValueError("an object without an end")


def missing(text, values):
    """The places in a text that nothing was given for."""
    return sorted(set(PLACE.findall(text)) - values) if values is not None else []


def in_script(path):
    """(the marked texts, those that look as if somebody should read them, but aren't marked) of a script."""
    tokens = tokens_of(path.read_text(encoding="utf-8"))
    name = Path(*path.parts[-2:])
    texts, marked, forgotten = [], set(), []
    for i, token in enumerate(tokens[:-1]):
        if token.kind != "name" or token.value not in ("tr", "trWith", "plural") or tokens[i + 1].value != "(" or tokens[i - 1].value in ("function", "."):
            continue
        place = f"{name}:{token.line}"
        at = i + 2
        if token.value == "plural":
            one = end_of_argument(tokens, at) + 1
            many = end_of_argument(tokens, one) + 1
            here = [one, many]
        else:
            here = [at]
        if any(tokens[spot].kind != "text" or tokens[spot + 1].value not in (",", ")") for spot in here):
            forgotten.append(f"{place}: the text has to stand in the call itself")
            continue
        marked.update(here)
        texts.append(Text(tokens[here[-1]].value, tokens[here[0]].value if len(here) == 2 else None, place))
        values = given(tokens, here[-1] + 2) if tokens[here[-1] + 1].value == "," else set()
        if values is not None and len(here) == 2:
            values.add("n")
        for spot in here:
            forgotten += [f"{place}: nothing is given for {{{gap}}}" for gap in missing(tokens[spot].value, values)]
    if name.name not in WITHOUT_TEXTS:
        forgotten += [f"{name}:{line}: {value}" for i, (kind, value, line) in enumerate(tokens)
                      if kind in ("text", "piece") and i not in marked and looks_like_text(value)]
    return texts, forgotten


# ---- Python

def in_module(path):
    """The same for a module. What it says while it is loaded would always be in English, so that counts as forgotten too."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    name = Path(*path.parts[-2:])
    texts, known, forgotten = [], set(), []
    early = {id(node) for node in at_once(tree)}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and ast.get_docstring(node) is not None:
            known.add(id(node.body[0].value))
        if not isinstance(node, ast.Call):
            continue
        called = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
        if called in WITH_CODES:
            known.update(id(part) for argument in node.args for part in ast.walk(argument))
        here = {"tr": node.args[:1], "plural": node.args[1:3]}.get(called)
        if not here:
            continue
        place = f"{name}:{node.lineno}"
        if any(not isinstance(one, ast.Constant) or not isinstance(one.value, str) for one in here):
            forgotten.append(f"{place}: the text has to stand in the call itself")
            continue
        if id(node) in early:
            forgotten.append(f"{place}: the language isn't known yet when this is said")
        known.update(map(id, here))
        texts.append(Text(here[-1].value, here[0].value if len(here) == 2 else None, place))
        values = {word.arg for word in node.keywords} | ({"n"} if len(here) == 2 else set())
        for one in here:
            forgotten += [f"{place}: nothing is given for {{{gap}}}" for gap in missing(one.value, values)]
    if name.name not in WITHOUT_TEXTS:
        forgotten += [f"{name}:{node.lineno}: {node.value}" for node in ast.walk(tree)
                      if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in known and looks_like_text(node.value)]
    return texts, forgotten


def at_once(node):
    """Everything in a module that runs when it is loaded: all but what stands in functions. Their default values do."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            parts = [*child.args.defaults, *filter(None, child.args.kw_defaults), *getattr(child, "decorator_list", ())]
        else:
            parts = [child]
        for part in parts:
            yield part
            yield from at_once(part)


# ---- what looks as if somebody should read it

WITHOUT_TEXTS = {  # they are full of words, but no part of them is said to anybody
    "countries.py", "emptybus.py", "firefox.py", "former.py", "genres.py", "icons.js", "latin.py", "levelling.py", "lines.py", "mpris.py",
    "page.py", "palette.py", "pictures.py", "watch.py", "web.py", "words.py",
}
WITH_CODES = {"require_version", "execute", "executescript", "_rows", "getenv"}  # functions that are never given a text
AS_THEY_ARE = {
    "Musify", "YouTube Music", "YouTube on TV", "LRCLIB", "Discord", "ListenBrainz", "Last.fm",  # they have the same name everywhere
    "Arrow", "Delete", "Enter", "Escape", "Return", "Tab",  # keys
    "Armn", "Beng", "Cyrl", "Deva", "Geor", "Grek", "Gujr", "Guru", "Han", "Hang", "Hira", "Kana", "Knda", "Mlym", "Taml", "Telu",  # scripts
    "Authorization", "Cache", "Cookie", "Firebase", "Location", "Origin", "Referer", "SAPISIDHASH", "Token",  # what is said between programs
    "Hz", "Opus", "Ogg Vorbis", "Monkey's Audio", "Title", "Author", "Unknown artist", "Music",  # in or about files
    "Album",  # the kind of an album, which only the page translates
    "track name", "track title", "song name", "artist name", "artist name(s)", "track artist", "album name", "album title",
    "track duration (ms)", "Gain 1", "Gain 2",
    "Release", "Unknown",
    "Unknown request:", "Wrong request:", "Unknown setting:", "Wrong value for", "Can't play this kind of thing:", "Unknown language:",
    "unknown kind of search:", "the library is damaged", "a song needs an id and a title", "that isn't news", "that is no description",
    "that goes round in circles", "nobody says that much", "it has hung up", "that isn't one of the kinds", "no cover",
    "unknown system", "WebKitGTK", "GTK", "Python", "Session:",  # only a programmer gets to see these
    "cut short", "only here", "listening together",  # names in the code
}
NOT_PROSE = re.compile(r"""
    [\W\d_]*[A-Z][A-Z\d_%=+/-]*t? $             # a code in capitals
  | \S* ([a-z][A-Z] | [\d_] | -[A-Z]) \S* $      # names of things in the code, and of headers
  | \s* ([.\#\[{<\\] | \(\(\)\ => | " )       # styles, other languages, patterns
  | [a-z-]+ (\.[a-z-]+)+                        # addresses
  | [\w-]+ (\ [\w-]+){9,} $                     # lists of words
  | .* (\ !\ | \ \{\ | =\ | %Y | Audio/)         # for GStreamer and PipeWire, names of files
  | Copyright
  | .* (\bSELECT\b | \bORDER\ BY\b | \bWHERE\b | \bINTO\b | \bCREATE\ TABLE\b | \bSET\b.*=\? | \bDROP\ TABLE\b | \bDELETE\ FROM\b | \bIS\ NOT\ NULL\b | \bAS\ INTEGER\b)
""", re.X | re.S)


def looks_like_text(text):
    words = text.strip()
    if words in AS_THEY_ARE or NOT_PROSE.match(text):
        return False
    return bool(re.match(r"[A-Z“][a-zA-Z’']", words) or re.search(r"[a-z…] [a-zA-Z]", words))


def everything():
    """(all marked texts, all forgotten ones)"""
    texts, forgotten = [], []
    for found, missed in [*map(in_script, SCRIPTS), *map(in_module, MODULES)]:
        texts += found
        forgotten += missed
    return texts, forgotten


if __name__ == "__main__":
    print(json.dumps([text._asdict() for text in everything()[0]], ensure_ascii=False, indent=1))
