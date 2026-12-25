"""The interface is one self-contained page; nothing else may run in it."""

import json
import re

import pytest

from musify.page import PHONE, PHONE_SCRIPTS, SCRIPTS, UI, build_page, phone_files

# In these places left stays left, also in a language that is written from right to left: a script moves the drag image, a
# song runs from left to right everywhere, its lyrics have a direction of their own, a phone keeps its edges, and the rest is
# in the middle.
LEFT_IS_LEFT = {
    "style.css": {".ghost", ".cursor", ".peaks svg", ".now > .word", ".on-tv", ".icon-button[aria-pressed=true]::after"},
    "phone.css": {"#player", "#music"},
}


def test_every_script_is_on_the_page_once_and_in_order():
    page = build_page("nonce", {})
    places = [page.index((UI / name).read_text(encoding="utf-8").strip()[:200]) for name in SCRIPTS]
    assert places == sorted(places)
    assert {p.name for p in UI.glob("*.js")} | {f"views/{p.name}" for p in (UI / "views").glob("*.js")} == set(SCRIPTS)


def test_only_our_script_and_youtube_may_run():
    page = build_page("abc123", {})
    policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
    rules = dict((part.split() + [""])[0:1] + [part.split()[1:]] for part in policy.split(";") if part.strip())
    assert rules["default-src"] == ["'none'"]
    assert rules["script-src"] == ["'nonce-abc123'", "https://www.youtube.com"]
    assert rules["frame-src"] == ["https://www.youtube.com"]
    assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
    assert page.count("<script") == page.count('<script nonce="abc123"') == 1


def test_settings_handed_to_the_page_cannot_break_out_of_the_script():
    nasty = {"title": "</script><script>alert(1)</script>", "line": "\u2028", "quote": "\"'\\"}
    page = build_page("n", nasty)
    assert "<script>alert(1)" not in page
    handed = re.search(r"const HANDED = (.*?);\n", page).group(1)
    assert json.loads(handed) == nasty


def test_the_page_for_phones_has_the_same_helpers_and_colours():
    files = phone_files()
    script, style = (files[name][1].decode() for name in ("phone.js", "phone.css"))
    places = [script.index((UI / name).read_text(encoding="utf-8").strip()[:200]) for name in PHONE_SCRIPTS]
    assert places == sorted(places)
    assert (PHONE / "phone.js").read_text(encoding="utf-8").strip() in script
    assert ":root[data-theme=dark][data-accent=rose]" in style
    assert b"<script src=\"phone.js\" defer></script>" in files[""][1]


def test_both_pages_know_the_words_of_the_language(dictionary):
    dictionary("he", {"Play": "</script><b>נגן"})
    phone = {name: content.decode() for name, (_kind, content) in phone_files().items() if name != "icon.png"}
    for frame, code in ((build_page("n", {}), build_page("n", {})), (phone[""], phone["phone.js"])):
        assert '<html lang="he" dir="rtl">' in frame
        said = re.search(r"const SPOKEN = (.*?);\n", code)
        assert json.loads(said[1]) == {"code": "he", "words": {"Play": "</script><b>נגן"}, "direction": "rtl"}
        assert "<b>" not in code
        assert said.start() < code.index("const LANG = SPOKEN.code")


def test_scripts_do_not_contain_a_closing_tag():
    for name in SCRIPTS:
        assert "</script" not in (UI / name).read_text(encoding="utf-8").lower(), name


def test_the_interface_never_turns_text_into_markup():
    """Song titles come from strangers. Only icons, which ship with the app, are parsed as markup."""
    for file in [*(UI / name for name in SCRIPTS), PHONE / "phone.js"]:
        code = file.read_text(encoding="utf-8")
        for risky in ("insertAdjacentHTML", "outerHTML", "document.write", "eval(", "DOMParser"):
            assert risky not in code, f"{risky} in {file.name}"
        if file.name != "dom.js":
            assert "innerHTML" not in code, file.name


@pytest.mark.parametrize("style", [UI / "style.css", PHONE / "phone.css"], ids=lambda file: file.name)
def test_every_animation_has_a_name_of_its_own(style):
    """The second one of the same name would take the place of the first."""
    names = re.findall(r"@keyframes (\S+)", style.read_text(encoding="utf-8"))
    assert len(names) == len(set(names)), names


@pytest.mark.parametrize("style", [UI / "style.css", PHONE / "phone.css"], ids=lambda file: file.name)
def test_the_styles_know_a_start_and_an_end_but_no_left_and_right(style):
    """In Hebrew and Persian everything is the other way round."""
    text = re.sub(r"/\*.*?\*/", "", style.read_text(encoding="utf-8"), flags=re.S)
    sided = re.compile(r"(?<![-\w])(?:(?:margin|padding|border|scroll-margin|scroll-padding)-(?:left|right)\b|(?:left|right|float|clear) *:|text-align: *(?:left|right)\b|linear-gradient\((?:to (?:left|right)|90deg|270deg))")
    uneven = re.compile(r"(?<![-\w])(?:margin|padding|inset|border-width|border-color|border-style): *([^;}]+)")
    found = []
    for selector, rules in re.findall(r"([^{};]+)\{([^{}]*)\}", text):
        selector = " ".join(selector.split())
        four = [parts for value in uneven.findall(rules) if len(parts := re.findall(r"(?:[^\s()]+|\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))+", value)) == 4 and parts[1] != parts[3]]
        if (sided.search(rules) or four) and selector not in LEFT_IS_LEFT[style.name] and "rtl" not in selector:
            found.append(f"{selector} {{{rules}}}")
    assert found == []


def test_every_icon_that_is_drawn_is_there_and_no_other():
    code = "\n".join(file.read_text(encoding="utf-8") for file in [*(UI / name for name in SCRIPTS if name != "icons.js"), PHONE / "phone.js"])
    drawn = set(re.findall(r"^  '([a-z0-9-]+)': '<", (UI / "icons.js").read_text(encoding="utf-8"), re.M))
    words = set(re.findall(r"'([a-z0-9-]+)'", code))
    assert drawn <= words, f"nothing draws {drawn - words}"
    asked = set(re.findall(r"\b(?:icon\(|icon: |empty\()'([a-z0-9-]+)'", code)) | set(re.findall(r"(?:iconButton|knob)\([^,()]+, '([a-z0-9-]+)'", code))
    assert asked <= drawn, f"there is no picture for {asked - drawn}"
