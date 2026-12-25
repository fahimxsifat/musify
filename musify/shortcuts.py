# SPDX-License-Identifier: MIT
"""Every keyboard shortcut: what it does, its keys, and the action it belongs to.

Shortcuts without an action are handled by the page; see main.js and songs.js.
"""

from .words import tr


def sections():
    return [
        (tr("Playing"), [
            (tr("Play or pause"), "space", None),
            (tr("Next song"), "<Control>Right", None),
            (tr("Previous song"), "<Control>Left", None),
            (tr("10 seconds ahead"), "<Shift>Right", None),
            (tr("10 seconds back"), "<Shift>Left", None),
            (tr("Louder"), "<Control>Up", None),
            (tr("Quieter"), "<Control>Down", None),
            (tr("Sound on or off"), "m", None),
            (tr("Shuffle"), "s", None),
            (tr("Repeat"), "r", None),
            (tr("Like the song that is playing"), "l", None),
            (tr("Its video instead, or the song"), "v", None),
            (tr("Captions of a video"), "c", None),
        ]),
        (tr("Finding your way"), [
            (tr("Search"), "<Control>f <Control>k", "win.search"),
            (tr("Search, with one key"), "slash", None),
            (tr("Up next"), "q", None),
            (tr("Lyrics"), "y", None),
            (tr("Sound"), "e", None),
            (tr("Large view"), "n", None),
            (tr("Full screen"), "F11", "win.full-screen"),
            (tr("Home"), "<Alt>Home", "win.home"),
            (tr("Back"), "<Alt>Left", "win.back"),
            (tr("Forward"), "<Alt>Right", "win.forward"),
        ]),
        (tr("Lists of songs"), [
            (tr("Play the song"), "Return", None),
            (tr("Select all songs"), "<Control>a", None),
            (tr("Remove from your playlist or the queue"), "Delete", None),
            (tr("Open the menu of the song"), "<Shift>F10", None),
        ]),
        (tr("The app"), [
            (tr("New playlist"), "<Control>n", "win.new-playlist"),
            (tr("Open music files"), "<Control>o", "win.open-files"),
            (tr("Play on a TV"), "p", None),
            (tr("Listen together"), "t", None),
            (tr("Larger text and pictures"), "<Control>plus <Control>equal <Control>KP_Add", "win.larger"),
            (tr("Smaller text and pictures"), "<Control>minus <Control>KP_Subtract", "win.smaller"),
            (tr("Usual size"), "<Control>0", "win.usual-size"),
            (tr("Preferences"), "<Control>comma", "win.preferences"),
            (tr("Keyboard shortcuts"), "<Control>question", "win.shortcuts"),
            (tr("Close the window"), "<Control>w", "win.close"),
            (tr("Quit"), "<Control>q", "app.quit"),
        ]),
    ]


def accelerators():
    """The keys of each action."""
    return {action: keys.split() for _, shortcuts in sections() for _, keys, action in shortcuts if action}
