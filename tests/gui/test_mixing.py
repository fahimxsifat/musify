"""From one song to the next: without a gap, or over into each other. And how fast they play."""

import mutagen
import pytest
from gi.repository import Gst

FIRST, SECOND, ONLINE = "A first tune", "B second tune", "zKSsP2084nU"
LOUD = 0.8 ** 2  # what the volume that Musify starts with is for the ears


@pytest.fixture
def tunes(driver):
    """Two music files of eight seconds."""
    for title, tone in ((FIRST, 440), (SECOND, 660)):
        file = driver.music / f"{title}.flac"
        making = Gst.parse_launch(f'audiotestsrc num-buffers=400 samplesperbuffer=882 freq={tone} volume=0.3 ! audio/x-raw,rate=44100 ! flacenc ! filesink location="{file}"')
        making.set_state(Gst.State.PLAYING)
        making.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS)
        making.set_state(Gst.State.NULL)
        song = mutagen.File(file)
        song.update({"title": title, "artist": "Band"})
        song.save()
    return driver


def files(app):
    app.go("local")
    app.wait("T.all('#main .row').length === 2")


def play_files(app):
    files(app)
    app.js("T.twice(T.one('#main .row'))")
    app.wait("!!T.named('Pause', '#bar')")


def play_online(app, length=8):
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.press("Play", "#main")
    app.wait("!!T.named('Pause', '#bar') && FakeYouTube.player?.getPlayerState() === 1")
    app.js(f"FakeYouTube.length = {length}")


def command(app, name, value=None):
    app.window.page.tell({"type": "command", "name": name, "value": value})


def goes_over_to(app, title):
    app.wait(f"T.one('#bar .title').innerText === '{title}'")


def volume(app, player):
    return app.window.amplifier.players[player]._volume.get_property("volume")


def news(app):
    """Collects what the file players tell the page, without the time."""
    told, tell = [], app.window.page.tell

    def listen(message):
        if message["type"] == "native" and message["kind"] != "time":
            told.append((message["player"], message["kind"]))
        tell(message)
    app.window.page.tell = listen
    return told


def test_files_follow_each_other_without_a_gap(tunes):
    app = tunes.open()
    told = news(app)
    play_files(app)
    command(app, "seek", 6.5)
    goes_over_to(app, SECOND)
    assert told[-1] == ("files", "next") and ("files", "ended") not in told
    app.wait("Number(T.one('#bar .seek .slider').value) > 0.4 && T.one('#bar .total').innerText === '0:08'")
    assert "spare" not in app.window.amplifier.players


def test_two_files_overlap_when_songs_fade(tunes):
    tunes.library.put("setting.sound", {"fade": 2})
    app = tunes.open()
    play_files(app)
    app.until(lambda: volume(app, "files") == pytest.approx(LOUD))
    command(app, "seek", 5.5)
    goes_over_to(app, SECOND)
    app.until(lambda: volume(app, "spare") > 0.6 * LOUD, what="the second song")
    assert 0.5 * LOUD < volume(app, "files") < 0.95 * LOUD, "both can be heard"
    app.until(lambda: not app.window.amplifier.players["files"]._track, what="the end of the first")
    assert volume(app, "spare") == pytest.approx(LOUD, rel=0.1)


def test_youtubes_player_stays_in_view_until_its_song_has_faded(tunes):
    tunes.library.put("setting.sound", {"fade": 2})
    app = tunes.open()
    play_online(app)
    files(app)
    app.js("T.menu(T.one('#main .row'))")
    app.press("Play next")
    command(app, "seek", 5.5)
    goes_over_to(app, FIRST)
    app.wait("FakeYouTube.player.volume < 55")
    box = app.js("(() => { const { width, height } = T.one('#stage').getBoundingClientRect(); return [width, height]; })()")
    assert min(box) >= 200 and app.js("FakeYouTube.player.getPlayerState()") == 1
    assert volume(app, "files") > 0.1
    app.wait("!T.one('#stage') && FakeYouTube.player.getPlayerState() !== 1")
    assert app.js("FakeYouTube.player.getCurrentTime()") <= 8


def test_songs_from_youtube_fade_out_and_in(tunes, songs):
    """YouTube allows one player."""
    tunes.library.put("setting.sound", {"fade": 2})
    app = tunes.open()
    app.window.page.tell({"type": "files", "tracks": songs[:3]})
    app.wait("FakeYouTube.player?.getPlayerState() === 1")
    app.js("FakeYouTube.length = 8")
    first = app.js("FakeYouTube.player.id")
    app.js("(window.heard = [], setInterval(() => { const { player } = FakeYouTube; heard.push([player.id, player.volume]); }, 40), true)")
    command(app, "seek", 5.5)
    app.wait(f"FakeYouTube.player.id !== '{first}' && FakeYouTube.player.volume === 64")
    heard = app.js("heard")
    before, after = ([volume for song, volume in heard if (song == first) is this] for this in (True, False))
    assert before[-1] == 0 and before == sorted(before, reverse=True)
    assert after[0] < 6 and after == sorted(after) and any(6 < volume < 64 for volume in after)  # as good as silent at first
    assert app.js("FakeYouTube.opened") == 1


def test_a_song_from_youtube_comes_in_while_a_file_fades(tunes):
    tunes.library.put("setting.sound", {"fade": 2})
    app = tunes.open()
    files(app)
    app.js("T.twice(T.one('#main .row'))")
    app.wait("!!T.named('Pause', '#bar')")
    app.go("album", "MPREb_K8qWMWVqXGi")
    app.wait("T.all('#main .row').length === 6")
    app.js("T.menu(T.one('#main .row'))")
    app.press("Play next")
    command(app, "seek", 5.5)
    goes_over_to(app, "Give Life Back to Music")
    app.wait("FakeYouTube.player?.volume > 0 && FakeYouTube.player.volume < 64")
    assert 0 < volume(app, "files") < LOUD
    app.wait("FakeYouTube.player.volume === 64")
    app.until(lambda: not app.window.amplifier.players["files"]._track, what="the end of the file")


def test_the_window_knows_what_the_levelling_needs(tunes):
    app = tunes.open()
    states = []
    app.window.on_state = states.append
    play_files(app)
    app.until(lambda: states and states[-1]["status"] == "playing" and states[-1]["following"])
    now = states[-1]
    assert now["following"] == next(t["id"] for t in tunes.local.tracks() if t["title"] == SECOND)
    assert {key: now[key] for key in ("loudness", "advert", "fading", "overlap", "speed")} == {
        "loudness": pytest.approx(LOUD), "advert": False, "fading": False, "overlap": 0, "speed": 1}
    app.js("T.press('Mute', '#bar')")
    app.until(lambda: states[-1]["loudness"] == 0)
    play_online(app)
    app.window.page.tell({"type": "advert", "on": True})
    app.until(lambda: states[-1]["advert"] is True and states[-1]["following"] is None)


def test_the_speed_holds_for_all_songs(tunes):
    app = tunes.open()
    play_online(app, length=100)
    command(app, "speed", 1.5)
    app.wait("FakeYouTube.player.rate === 1.5")
    app.press("Next", "#bar")
    app.wait("FakeYouTube.log.length > 1 && FakeYouTube.player.getPlayerState() === 1 && FakeYouTube.player.rate === 1.5")
    play_files(app)
    assert app.window.amplifier.players["files"]._speed == 1.5


def test_a_new_page_silences_the_files(tunes):
    """The page can be gone from one moment to the next; the songs that it began must not go on without it."""
    app = tunes.open()
    play_files(app)
    app.window.playing = False
    app.view.terminate_web_process()
    app.until(lambda: not app.window.amplifier.players["files"]._track, what="silence")
    app.wait("document.documentElement.dataset.ready === 'yes'")
