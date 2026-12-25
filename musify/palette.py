# SPDX-License-Identifier: MIT
"""The app's colours, for the page and for the parts of the window that GNOME draws."""

# Warm all through: the window's ground, the panels that lie on it, and `raised` and `high` for fields, menus
# and buttons on the panels. `faint` is for what matters least and is never written on the window's ground.
THEMES = {
    "dark": {
        "bg": "#15110f", "panel": "#1e1916", "raised": "#29231f", "high": "#362e29",
        "text": "#f6efe8", "dim": "#b8aca1", "faint": "#978b80", "danger": "#ff8a80",
        "line": "rgb(255 240 225 / .09)", "hover": "rgb(255 240 225 / .06)", "press": "rgb(255 240 225 / .12)",
        "shadow": "0 10px 30px rgb(0 0 0 / .45)",
    },
    "light": {
        "bg": "#e9e3da", "panel": "#fcfaf7", "raised": "#f2ede6", "high": "#e6dfd5",
        "text": "#241c17", "dim": "#62564d", "faint": "#766a60", "danger": "#b3261e",
        "line": "rgb(60 35 15 / .13)", "hover": "rgb(60 35 15 / .06)", "press": "rgb(60 35 15 / .12)",
        "shadow": "0 10px 30px rgb(60 35 15 / .22)",
    },
}
# What is different for those who asked their desktop for more contrast. Their accent is the one that is otherwise under the mouse.
CLEARER = {
    "dark": {"text": "#ffffff", "dim": "#e2d8ce", "faint": "#c4b8ad", "danger": "#ffb4ab", "line": "#a09388",
             "hover": "rgb(255 240 225 / .12)", "press": "rgb(255 240 225 / .2)"},
    "light": {"text": "#120c08", "dim": "#3a302a", "faint": "#4a4038", "danger": "#8c1d18", "line": "#7d6f64",
              "hover": "rgb(60 35 15 / .1)", "press": "rgb(60 35 15 / .2)"},
}
# The accent, what it turns into under the mouse, and the colour of what is written on it. A new app has the first one.
ACCENTS = {
    "ember": {"dark": ("#ff7a4a", "#ff9468", "#241008"), "light": ("#b43c13", "#9b310e", "#fff8f3")},
    "gold": {"dark": ("#e8b84a", "#f2ca6d", "#261a02"), "light": ("#7f5a08", "#694a05", "#fffaf0")},
    "moss": {"dark": ("#8fc46b", "#a6d685", "#12200a"), "light": ("#3f7019", "#335c13", "#f8fff2")},
    "sky": {"dark": ("#6cb4f0", "#8bc6f7", "#06192a"), "light": ("#1763a6", "#0f5189", "#f3f9ff")},
    "plum": {"dark": ("#c59af2", "#d4b3f7", "#1f0d33"), "light": ("#7a3fb5", "#663199", "#fbf6ff")},
    "rose": {"dark": ("#ff73a6", "#ff94bb", "#330914"), "light": ("#c2185b", "#a4134c", "#fff5f8")},
}
INK = {"dark": "#17110d", "light": "#ffffff"}
FIELD = {"dark": "raised", "light": "panel"}  # the search box in the title bar, as light as the panels
AWAY = {"dark": 1.0, "light": 0.0}  # white or black, whichever is further from the background


def from_desktop(colour, theme):
    """The accent chosen in GNOME's settings, moved a little away from our background to stay readable."""
    def mixed(share):
        parts = (part + (AWAY[theme] - part) * share for part in (colour.red, colour.green, colour.blue))
        return "#" + "".join(f"{round(part * 255):02x}" for part in parts)
    return mixed(0.12), mixed(0.3), INK[theme]


def _block(selector, colours):
    return f"{selector} {{ {' '.join(f'--{name}: {value};' for name, value in colours.items())} }}\n"


def page_css():
    names = ("accent", "accent-high", "on-accent")
    css = "".join(_block(f":root[data-theme={theme}]", {"color-scheme": theme, **colours}).replace("--color-scheme", "color-scheme")
                  for theme, colours in THEMES.items())
    css += "".join(_block(f":root[data-contrast][data-theme={theme}]", colours) for theme, colours in CLEARER.items())
    for accent, by_theme in ACCENTS.items():
        for theme, colours in by_theme.items():
            css += _block(f":root[data-theme={theme}][data-accent={accent}]", dict(zip(names, colours)))
            css += _block(f":root[data-contrast][data-theme={theme}][data-accent={accent}]", {"accent": colours[1]})
    css += _block(":root[data-accent=system]", {name: f"var(--desktop-{name})" for name in names})
    return css + _block(":root[data-contrast][data-accent=system]", {"accent": "var(--desktop-accent-high)"})


def swatch_css(theme, desktop):
    """For the row of accents in the preferences; `desktop` is the accent that GNOME itself uses."""
    css = "button.swatch { min-width: 26px; min-height: 26px; padding: 0; margin: 0 2px; border-radius: 99px; color: %s; }\n" % INK[theme]
    css += "button.swatch:checked { outline: 2px solid var(--window-fg-color); outline-offset: 2px; }\n"
    colours = {**{accent: by_theme[theme][0] for accent, by_theme in ACCENTS.items()}, "system": desktop}
    return css + "".join(f"button.swatch.{accent} {{ background-color: {colour}; }}\n" for accent, colour in colours.items())


def window_css(theme, accent, song=None, clear=False):
    """`accent` is one of the triples above. In the large view the title bar has the colour of the song. `clear` is more contrast."""
    colours = THEMES[theme] | (CLEARER[theme] if clear else {})
    colour, high, ink = accent
    if clear:
        colour = high
    ground = {"window": "bg", "headerbar": "bg", "view": "panel", "dialog": "panel", "popover": "raised"}
    variables = {f"{part}-bg-color": colours[name] for part, name in ground.items()}
    variables |= {f"{part}-fg-color": colours["text"] for part in ground}
    return (_block(":root", {**variables, "accent-color": colour, "accent-bg-color": colour, "accent-fg-color": ink})
            + f"toolbarview > .top-bar {{ background-color: {song or colours['bg']}; transition: filter 120ms{', background-color 500ms' if song else ''}; }}\n"
            + "toolbarview.asking > .top-bar { filter: brightness(0.6); }\n"
            + f"toolbarview > .top-bar entry {{ background-color: {'alpha(currentColor, 0.09)' if song else colours[FIELD[theme]]}; }}\n")
