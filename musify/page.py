# SPDX-License-Identifier: MIT
"""Puts the interface's files together into the one page the window shows."""

import functools
import json
import pathlib

from . import words
from .palette import page_css

UI = pathlib.Path(__file__).parent / "ui"
SCRIPTS = [
    "words.js", "icons.js", "format.js", "colour.js", "places.js", "room.js", "lists.js", "qr.js", "queue.js", "engines.js", "player.js", "party.js",
    "phones.js", "casting.js", "dom.js", "bridge.js", "store.js", "menus.js", "drag.js", "parts.js", "actions.js", "songs.js", "cards.js", "episodes.js",
    "stage.js", "together.js", "remote.js", "playon.js", "bar.js", "share.js", "lyrics.js", "equaliser.js", "sound.js", "now.js", "sidebar.js", "pages.js",
    "views/home.js", "views/search.js", "views/explore.js", "views/artist.js", "views/collection.js", "views/song.js", "views/podcasts.js",
    "views/replay.js", "views/yours.js", "main.js",
]
PHONE = pathlib.Path(__file__).parent / "phone"  # the page for phones that are used as a remote; see remote.py
PHONE_SCRIPTS = ["words.js", "icons.js", "format.js", "dom.js"]  # what its own script needs of the interface
YOUTUBE = "https://www.youtube.com"


def policy(nonce):
    """What the page may load: its own script and style, YouTube's player, and pictures."""
    return "; ".join([
        "default-src 'none'", f"script-src 'nonce-{nonce}' {YOUTUBE}", f"frame-src {YOUTUBE}",
        "img-src https: musify-art:", f"style-src 'nonce-{nonce}'", "form-action 'none'", "base-uri 'none'",
    ])


def for_script(value):
    """JSON that is safe inside a script tag."""
    return json.dumps(value).replace("<", "\\u003c")


@functools.cache
def read(name):
    """Read once: when Musify is updated while it runs, the page must not change under the old program."""
    return (UI / name).read_text(encoding="utf-8").strip()


def script(given, *files):
    """One script of several files, and of what it is given: {name: value}."""
    code = "\n".join([*(f"const {name} = {for_script(value)};" for name, value in given.items()), *files])
    return f'(() => {{\n"use strict";\n{code}\n}})();'


def filled(page, **parts):
    """The page with what stands for {{THESE}}. The language is the same everywhere."""
    language = words.spoken()
    for name, text in {"LANGUAGE": language["code"], "DIRECTION": language["direction"], **parts}.items():
        page = page.replace("{{" + name + "}}", text)
    return page


def build_page(nonce, handed):
    """`handed` is what the page knows from the start, such as the key for sending messages."""
    return filled(read("index.html"), POLICY=policy(nonce), NONCE=nonce, STYLE=page_css() + read("style.css"),
                  SCRIPT=script({"HANDED": handed, "SPOKEN": words.spoken()}, *map(read, SCRIPTS)))


def phone_files():
    """What a phone loads: name → (kind, content). It is read when the app starts, for the same reason as above."""
    own = {name: (PHONE / name).read_text(encoding="utf-8") for name in ("index.html", "phone.css", "phone.js")}
    code = script({"SPOKEN": words.spoken()}, *map(read, PHONE_SCRIPTS), own["phone.js"])
    return {
        "": ("text/html; charset=utf-8", filled(own["index.html"]).encode()),
        "phone.css": ("text/css; charset=utf-8", (page_css() + own["phone.css"]).encode()),
        "phone.js": ("text/javascript; charset=utf-8", code.encode()),
        "icon.png": ("image/png", (PHONE / "icon.png").read_bytes()),
    }
