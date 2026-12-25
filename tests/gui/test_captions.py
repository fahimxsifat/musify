"""Captions of videos: YouTube's player shows them, the listener decides whether and in which language."""

import pytest

from tests.gui.test_now import choose

CLIP, OTHER, SONG = "clip0000001", "clip0000002", "song0000001"
SHOWN = "FakeYouTube.captioned"
HEADER = "#now header"


def track(track_id, title, **more):
    return {"type": "track", "id": track_id, "title": title, "artists": [{"name": "Ann", "id": "UCann"}], "album": None, "thumb": None,
            "duration": 200, "explicit": False, "kind": "video", **more}


def captions(*names, kind=""):
    codes = {"English": "en", "German (Germany)": "de-DE", "Korean": "ko", "English (auto-generated)": "en"}
    return [{"languageCode": codes[name], "displayName": name, "kind": kind} for name in names]


@pytest.fixture
def driver(driver):
    driver.library.create_playlist("Clips", [track(CLIP, "Owls"), track(OTHER, "Bats"), track(SONG, "Moths", kind="song")])
    return driver


def begin(app):
    """Plays the three of them: a video in two languages, one that has only what was made automatically, and a song."""
    known = {CLIP: {"all": captions("English", "German (Germany)")},
             OTHER: {"all": [], "usual": captions("English (auto-generated)", kind="asr")[0]}}
    app.js(f"Object.assign(FakeYouTube.captions, {known}) && 1")
    app.go("playlist", app.library.playlists()[0]["id"])
    app.press("Play", "#main .head")
    app.wait("FakeYouTube.player?.getPlayerState() === 1 && T.one('#bar .title').innerText === 'Owls'")
    return app


@pytest.fixture
def clips(driver):
    return begin(driver.open())


def test_they_are_there_for_who_wants_them(clips):
    clips.wait(f"!!T.named('Show captions', '{HEADER}')")
    assert clips.js(SHOWN) is None, "YouTube would show them without being asked"
    clips.press("Show captions", HEADER)
    clips.wait(f"{SHOWN} === 'en' && T.named('Hide captions', '{HEADER}').getAttribute('aria-pressed') === 'true'")
    clips.press("Hide captions", HEADER)
    clips.wait(f"{SHOWN} === null && !!T.named('Show captions', '{HEADER}')")


def test_the_choice_stays(driver, clips):
    clips.press("Show captions", HEADER)
    clips.wait(f"{SHOWN} === 'en'")
    clips.press("Next", "#bar")
    clips.wait(f"T.one('#bar .title').innerText === 'Bats' && {SHOWN} === 'en asr'")
    assert clips.js(f"!!T.named('Hide captions', '{HEADER}')")
    clips.until(lambda: clips.api.settings()["captions"] is True, what="the setting")
    clips.window.destroy()
    clips.pump(0.05)
    again = begin(driver.open())
    again.wait(f"{SHOWN} === 'en'")


def test_another_language(clips):
    clips.wait(f"!!T.named('Show captions', '{HEADER}')")
    choices = "T.all('.menu.sub [role=menuitemradio]').map((e) => [e.innerText.trim(), e.getAttribute('aria-checked')].join())"
    clips.press("More options for this song", "#now")
    clips.press("Captions", ".menu")
    assert clips.js(choices) == ["Off,true", "English,false", "German (Germany),false"]
    clips.press("German (Germany)", ".menu.sub")
    clips.wait(f"{SHOWN} === 'de-DE' && !!T.named('Hide captions', '{HEADER}')")
    clips.press("More options for this song", "#now")
    clips.press("Captions", ".menu")
    assert clips.js(choices) == ["Off,false", "English,false", "German (Germany),true"]
    clips.press("Off", ".menu.sub")
    clips.wait(f"{SHOWN} === null")
    clips.press("Show captions", HEADER)
    clips.wait(f"{SHOWN} === 'de-DE'")


def test_a_song_has_none(clips):
    clips.wait(f"!!T.named('Show captions', '{HEADER}')")
    clips.press("Next", "#bar")
    clips.press("Next", "#bar")
    clips.wait("T.one('#bar .title').innerText === 'Moths' && FakeYouTube.player.getPlayerState() === 1")
    assert clips.js(f"!T.named('Show captions', '{HEADER}') && !T.named('Hide captions', '{HEADER}')")
    clips.press("More options for this song", "#now")
    assert "Captions" not in clips.texts(".menu [role^=menuitem]")


def test_with_one_key(clips):
    clips.wait(f"!!T.named('Show captions', '{HEADER}')")
    clips.js("T.key('c')")
    clips.wait(f"{SHOWN} === 'en'")
    clips.js("T.key('c')")
    clips.wait(f"{SHOWN} === null")
    clips.press("Next", "#bar")
    clips.press("Next", "#bar")
    clips.wait("T.one('#bar .title').innerText === 'Moths' && FakeYouTube.player.getPlayerState() === 1")
    clips.js("T.key('c')")
    clips.wait("T.texts('#toasts').join().includes('There are no captions for this song')")


def test_in_the_large_view_and_in_narrow_windows(driver):
    app = begin(driver.open(size=(560, 760)))
    app.until(lambda: app.js("FakeYouTube.player.getPlayerState()") == 1, what="the video")
    choose(app, "Captions", "German (Germany)")
    app.wait(f"{SHOWN} === 'de-DE'")
    choose(app, "Large view")
    app.wait("!!T.named('Close the large view', '#large')")
    choose(app, "Captions", "Off")
    app.wait(f"{SHOWN} === null")


def test_nothing_is_ever_in_front_of_the_video(clips):
    clips.press("Show captions", HEADER)
    clips.press("Large view", "#bar")
    clips.wait("!!T.named('Hide captions', '#large header')")
    assert clips.js("(({ left, right, top, bottom }) => { const at = T.named('Hide captions', '#large header').getBoundingClientRect();"
                    " return at.left >= right || at.right <= left || at.top >= bottom || at.bottom <= top; })(document.querySelector('#stage').getBoundingClientRect())")
