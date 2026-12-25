# SPDX-License-Identifier: MIT
"""The colours: text is readable in both themes, with every accent."""

import re

import gi
import pytest

gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402

from musify.api import SETTINGS  # noqa: E402
from musify.dialogs import accent_names  # noqa: E402
from musify.palette import ACCENTS, CLEARER, THEMES, from_desktop, page_css, swatch_css, window_css  # noqa: E402

GROUNDS = ("bg", "panel", "raised")  # what is written on: the window, the panels, and fields and menus


def light(colour):
    parts = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one, other):
    brighter, darker = sorted((light(one), light(other)), reverse=True)
    return (brighter + 0.05) / (darker + 0.05)


def check(colours, pairs):
    weak = {f"{a} on {b}": round(contrast(colours[a], colours[b]), 2) for a, b, least in pairs if contrast(colours[a], colours[b]) < least}
    assert weak == {}


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_text_can_be_read(theme):
    check(THEMES[theme], [("text", ground, 7) for ground in (*GROUNDS, "high")]
          + [(name, ground, 4.5) for name in ("dim", "danger") for ground in GROUNDS]
          + [("faint", ground, 4.5) for ground in ("panel", "raised")])


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("accent", ACCENTS)
def test_accents_can_be_read(theme, accent):
    colour, high, ink = ACCENTS[accent][theme]
    check({**THEMES[theme], "accent": colour, "high accent": high, "ink": ink},
          [("accent", ground, 4.5) for ground in GROUNDS] + [("ink", "accent", 4.5), ("ink", "high accent", 4.5)])


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("accent", [value for name, value in vars(Adw.AccentColor).items() if name.isupper()])
def test_the_accents_of_the_desktop_can_be_read(theme, accent):
    colour, high, ink = from_desktop(accent.to_standalone_rgba(theme == "dark"), theme)
    check({**THEMES[theme], "accent": colour, "high accent": high, "ink": ink},
          [("accent", ground, 4.5) for ground in GROUNDS] + [("ink", "accent", 4.5), ("ink", "high accent", 4.5)])


DESKTOP = [value for name, value in vars(Adw.AccentColor).items() if name.isupper()]


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("accent", [*ACCENTS, *DESKTOP])
def test_with_more_contrast_everything_is_clearer(theme, accent):
    """For those who ask their desktop for it. The accent is then what it otherwise turns into under the mouse."""
    look = ACCENTS[accent][theme] if accent in ACCENTS else from_desktop(accent.to_standalone_rgba(theme == "dark"), theme)
    check({**THEMES[theme], **CLEARER[theme], "accent": look[1], "ink": look[2]},
          [("text", ground, 12) for ground in GROUNDS] + [(name, ground, 7) for name in ("dim", "faint", "danger") for ground in GROUNDS]
          + [("line", ground, 3) for ground in GROUNDS] + [("accent", ground, 5.5) for ground in GROUNDS] + [("ink", "accent", 5.5)])


def test_the_page_gets_the_clearer_colours_too():
    css = page_css()
    for theme, colours in CLEARER.items():
        block = re.search(r":root\[data-contrast\]\[data-theme=%s\] \{([^}]*)\}" % theme, css).group(1)
        assert all(f"--{name}: {value};" in block for name, value in colours.items())
        for accent, by_theme in ACCENTS.items():
            block = re.search(r":root\[data-contrast\]\[data-theme=%s\]\[data-accent=%s\] \{([^}]*)\}" % (theme, accent), css).group(1)
            assert block.strip() == f"--accent: {by_theme[theme][1]};"


def test_the_parts_that_gnome_draws_are_clearer_too():
    css = window_css("dark", ACCENTS["sky"]["dark"], clear=True)
    assert f"--window-fg-color: {CLEARER['dark']['text']};" in css
    assert f"--accent-bg-color: {ACCENTS['sky']['dark'][1]};" in css


def test_every_ground_is_warm():
    for colours in THEMES.values():
        for name in (*GROUNDS, "high"):
            red, green, blue = (int(colours[name][i : i + 2], 16) for i in (1, 3, 5))
            assert red > green > blue, name


def test_the_panels_stand_out_from_the_window():
    for colours in THEMES.values():
        assert contrast(colours["bg"], colours["panel"]) > 1.05
        assert contrast(colours["panel"], colours["raised"]) > 1.05


def test_a_new_app_has_the_first_accent():
    assert SETTINGS["accent"] == next(iter(ACCENTS)) == "ember"
    assert list(accent_names()) == [*ACCENTS, "system"]


def test_no_two_accents_are_alike():
    for theme in ("dark", "light"):
        assert len({ACCENTS[accent][theme][0] for accent in ACCENTS}) == len(ACCENTS)


def test_the_page_gets_every_colour():
    css = page_css()
    for theme, colours in THEMES.items():
        block = re.search(r":root\[data-theme=%s\] \{([^}]*)\}" % theme, css).group(1)
        assert all(f"--{name}: {value};" in block for name, value in colours.items())
        for accent, by_theme in ACCENTS.items():
            block = re.search(r":root\[data-theme=%s\]\[data-accent=%s\] \{([^}]*)\}" % (theme, accent), css).group(1)
            assert f"--accent: {by_theme[theme][0]};" in block


def test_the_parts_that_gnome_draws_get_the_same_colours():
    css = window_css("light", ACCENTS["sky"]["light"])
    assert f"--window-bg-color: {THEMES['light']['bg']};" in css
    assert f"--view-bg-color: {THEMES['light']['panel']};" in css
    assert f"--accent-bg-color: {ACCENTS['sky']['light'][0]};" in css


def test_every_accent_can_be_seen_before_it_is_chosen():
    css = swatch_css("light", "#123456")
    for accent, by_theme in ACCENTS.items():
        assert f"button.swatch.{accent} {{ background-color: {by_theme['light'][0]}; }}" in css
    assert "button.swatch.system { background-color: #123456; }" in css
