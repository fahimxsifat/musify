"""Playing music: the buttons, the bar, YouTube's player on the page, and what happens in trouble."""

import json

import pytest

from tests.gui.driver import Driver

ALBUM = "MPREb_K8qWMWVqXGi"
FIRST, SECOND = "zKSsP2084nU", "_vOcbrUsmjM"


def open_album(app):
    app.go("album", ALBUM)
    app.wait("T.one('#main h1')?.innerText === 'Random Access Memories'")


@pytest.fixture
def playing(app):
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!T.named('Pause', '#bar') && FakeYouTube.player?.getPlayerState() === 1")
    return app


def loaded(app):
    return app.js("FakeYouTube.log.at(-1)")


def test_play_on_an_album_starts_its_first_song(playing):
    assert loaded(playing) == f"load {FIRST}@0" or playing.js("FakeYouTube.opened") == 1
    assert playing.texts("#bar .title") == ["Give Life Back to Music"]
    assert playing.texts("#bar .artists") == ["Daft Punk"]
    assert playing.js("T.one('#bar .total').innerText") in ("4:36", "3:20")


def test_the_window_title_names_the_song(playing):
    playing.until(lambda: playing.window.get_title() == "Give Life Back to Music – Daft Punk", what="the title")


def test_pause_and_play(playing):
    playing.press("Pause", "#bar")
    playing.wait("!!T.named('Play', '#bar') && FakeYouTube.player.getPlayerState() === 2")
    playing.press("Play", "#bar")
    playing.wait("FakeYouTube.player.getPlayerState() === 1")


def test_a_pause_while_a_song_is_still_loading_counts(playing):
    playing.js("(T.press('Next', '#bar'), T.press('Pause', '#bar'))")
    playing.wait("!!T.named('Play', '#bar') && T.one('#bar .title').innerText === 'The Game of Love'")
    playing.pump(0.3)
    assert playing.js("FakeYouTube.player.getPlayerState()") == -1
    playing.press("Play", "#bar")
    playing.wait("FakeYouTube.player.getPlayerState() === 1 && !!T.named('Pause', '#bar')")


def test_a_jump_while_a_song_is_still_loading_counts(playing):
    playing.js("(T.press('Next', '#bar'), T.key('ArrowRight', {shiftKey: true}, document.body))")
    playing.wait("FakeYouTube.player.getPlayerState() === 1 && FakeYouTube.player.getCurrentTime() >= 9.5")
    playing.wait("['0:10', '0:11'].includes(T.one('#bar .elapsed').innerText)")


def test_next_and_previous(playing):
    playing.press("Next", "#bar")
    playing.wait(f"FakeYouTube.log.at(-1) === 'load {SECOND}@0'")
    playing.wait("T.one('#bar .title').innerText === 'The Game of Love'")
    playing.press("Previous", "#bar")
    playing.wait(f"FakeYouTube.log.at(-1) === 'load {FIRST}@0'")


def test_the_time_moves_and_can_be_moved(playing):
    playing.wait("T.one('#bar .elapsed').innerText === '0:01'")
    playing.js("(() => { const s = T.named('Position in the song', '#bar'); T.type(s, '90'); s.dispatchEvent(new Event('change', {bubbles: true})); })()")
    playing.wait("Math.abs(FakeYouTube.player.getCurrentTime() - 90) < 3")
    playing.wait("T.one('#bar .elapsed').innerText.startsWith('1:3')")


def test_volume_and_mute(playing):
    playing.js("T.type(T.named('Volume', '#bar'), '50')")
    playing.wait("FakeYouTube.player.volume === 25")
    playing.press("Mute", "#bar")
    playing.wait("FakeYouTube.player.volume === 0")
    playing.press("Unmute", "#bar")
    playing.wait("FakeYouTube.player.volume === 25")
    playing.until(lambda: playing.library.get("setting.volume") == 0.5, what="the volume to be remembered")


@pytest.mark.parametrize("key, more, check", [
    (" ", {"code": "Space"}, "FakeYouTube.player.getPlayerState() === 2"),
    ("ArrowRight", {"ctrlKey": True}, f"FakeYouTube.log.at(-1) === 'load {SECOND}@0'"),
    ("ArrowRight", {"shiftKey": True}, "FakeYouTube.player.getCurrentTime() >= 9.5"),
    ("ArrowDown", {"ctrlKey": True}, "FakeYouTube.player.volume < 64"),
    ("m", {}, "FakeYouTube.player.volume === 0"),
    ("s", {}, "T.named('Shuffle', '#bar').getAttribute('aria-pressed') === 'true'"),
    ("r", {}, "T.named('Repeat: all', '#bar') !== null"),
    ("l", {}, "T.named('Remove from Liked Songs', '#bar') !== null"),
])
def test_keys(playing, key, more, check):
    import json
    playing.js(f"T.key({json.dumps(key)}, {json.dumps(more)}, document.body)")
    playing.wait(check)


def test_keys_stay_out_of_text_fields(playing):
    playing.js("(() => { const i = document.createElement('input'); i.id = 'field'; document.body.append(i); i.focus(); T.key(' ', {code: 'Space'}, i); T.key('m', {}, i); })()")
    playing.pump(0.2)
    assert playing.js("FakeYouTube.player.getPlayerState()") == 1
    assert playing.js("FakeYouTube.player.volume") > 0


def test_when_a_song_ends_the_next_one_starts(playing):
    playing.js("(FakeYouTube.speed = 2000)")
    playing.wait(f"FakeYouTube.log.includes('load {SECOND}@0')")


def test_repeat_goes_through_its_three_settings(playing):
    playing.press("Repeat: off", "#bar")
    playing.press("Repeat: all", "#bar")
    playing.press("Repeat: one song", "#bar")
    playing.wait("!!T.named('Repeat: off', '#bar')")


def test_liking_the_song(playing):
    playing.press("Add to Liked Songs", "#bar")
    playing.wait("!!T.named('Remove from Liked Songs', '#bar')")
    assert playing.library.liked_ids() == [FIRST]
    playing.press("Remove from Liked Songs", "#bar")
    playing.wait("!!T.named('Add to Liked Songs', '#bar')")
    playing.until(lambda: playing.library.liked_ids() == [], what="the like to go")


def test_what_was_playing_comes_back_next_time(playing, tmp_path):
    playing.press("Next", "#bar")
    playing.wait("T.one('#bar .title').innerText === 'The Game of Love' && !!T.named('Pause', '#bar')")
    playing.js("T.key('ArrowRight', {shiftKey: true}, document.body)")
    playing.wait("FakeYouTube.player.getCurrentTime() > 9")
    playing.window.keep_session(lambda: None)
    playing.until(lambda: ((playing.library.get("session") or {}).get("position") or 0) >= 9, what="the session")
    again = Driver(tmp_path).open()
    try:
        assert again.texts("#bar .title") == ["The Game of Love"]
        assert again.js("FakeYouTube.opened") == 0, "nothing plays by itself"
        assert again.js("T.one('#bar .elapsed').innerText") in ("0:09", "0:10", "0:11")
        again.press("Play", "#bar")
        again.wait("FakeYouTube.player?.getPlayerState() === 1 && FakeYouTube.player.getCurrentTime() >= 9")
    finally:
        again.close()


def test_a_song_that_may_not_be_played_is_replaced_quietly(app):
    app.js(f"(FakeYouTube.refuse = ['{FIRST}'])")
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.log.find((l) => l.startsWith('load ') && !l.includes('zKSsP2084nU')) || T.texts('#toasts .toast').length > 0")


# ---- YouTube's rules for its player: visible, at least 200 by 200, nothing on top of it

UNCOVERED = """(() => {
  const box = FakeYouTube.player.frame.getBoundingClientRect();
  const inside = (x, y) => FakeYouTube.player.frame.contains(document.elementFromPoint(x, y)) || document.elementFromPoint(x, y) === FakeYouTube.player.frame;
  const spots = [[.02, .02], [.5, .05], [.98, .02], [.02, .5], [.5, .5], [.98, .5], [.02, .97], [.5, .97], [.98, .97]];
  return {width: Math.round(box.width), height: Math.round(box.height),
    covered: spots.filter(([x, y]) => !inside(box.x + box.width * x, box.y + box.height * y)),
    onScreen: box.x >= 0 && box.y >= 0 && box.right <= innerWidth + .5 && box.bottom <= innerHeight + .5};
})()"""


def check_player(app, where):
    app.pump(0.3)
    seen = app.js(UNCOVERED)
    assert seen["width"] >= 200 and seen["height"] >= 200, f"too small {where}: {seen}"
    assert seen["covered"] == [] and seen["onScreen"], f"covered or off screen {where}: {seen}"


@pytest.mark.parametrize("size", [(1500, 900), (1280, 760), (1100, 760), (1200, 480), (940, 700), (760, 700), (560, 760), (400, 760), (360, 480)])
def test_the_player_is_always_in_plain_view(driver, size):
    app = driver.open(size=size)
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.player")
    check_player(app, f"at {size}")
    app.js("T.key('n', {}, document.body)")
    check_player(app, f"at {size} in the large view")
    app.js("T.key('Escape', {}, document.body)")
    check_player(app, f"at {size} back again")


def test_the_panel_waits_for_the_first_song(app):
    assert app.js("!T.one('#now')")
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!T.one('#now .queue-row')")


def test_hiding_the_panel_keeps_the_player_in_view(playing):
    playing.press("Hide this panel", "#now")
    playing.wait("!T.one('#now')")
    check_player(playing, "with the panel hidden")
    playing.press("Now playing panel", "#bar")
    playing.wait("!!T.one('#now')")
    check_player(playing, "with the panel back")


OVERLAP = """(selector) => {
  const [player, other] = ['#stage', selector].map((s) => T.one(s).getBoundingClientRect());
  return Math.min(player.right, other.right) - Math.max(player.left, other.left) > .5 && Math.min(player.bottom, other.bottom) - Math.max(player.top, other.top) > .5;
}"""


@pytest.mark.parametrize("size", [(700, 700), (560, 760), (400, 760), (360, 480)])
def test_in_a_narrow_window_the_player_covers_nothing(driver, size):
    app = driver.open(size=size)
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.player")
    check_player(app, f"at {size}")
    assert app.js(f"['#main', '#library', '#bar'].filter({OVERLAP})") == []


@pytest.mark.parametrize("size", [(1360, 860), (1200, 480), (940, 700), (700, 700), (560, 760), (400, 760), (360, 480)])
def test_every_entry_of_a_menu_can_be_reached_beside_the_player(driver, size):
    app = driver.open(size=size)
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.player")

    def hidden(menu):
        return app.js("""((menu) => T.all('button', T.all(menu).pop()).filter((entry) => {
          entry.scrollIntoView({block: 'nearest'});
          const box = entry.getBoundingClientRect();
          return [.05, .5, .9].some((x) => !entry.contains(document.elementFromPoint(box.x + box.width * x, box.y + box.height / 2)));
        }).map((entry) => entry.innerText))(%s)""" % json.dumps(menu))
    for large in (False, True):
        if large:
            app.js("T.key('n', {}, document.body)")
            app.wait("!!T.one('#large')")
        if size[0] <= 760:
            app.press("More options", "#bar")
        elif app.js("!!T.one('#bar .bar-song')"):
            app.js("T.menu(T.one('#bar .bar-song'))")
        else:  # the title stands below the picture
            app.press("More options for this song", "#large")
        app.wait("!!T.one('.menu')")
        assert hidden(".menu") == [] and not app.js(f"({OVERLAP})('.menu')"), f"large view: {large}"
        app.press("Add to playlist", ".menu")
        app.wait("!!T.one('.menu.sub')")
        assert hidden(".menu.sub") == [] and not app.js(f"({OVERLAP})('.menu.sub')"), f"large view: {large}"
        check_player(app, "with a menu open")
        app.js("T.key('Escape', {}, T.one('.menu'))")
        app.wait("!T.one('.menu')")


def test_a_menu_does_not_outlast_the_view_it_was_opened_in(playing):
    playing.press("Sleep timer", "#bar")
    playing.wait("!!T.one('.menu')")
    playing.window.page.tell({"type": "fullScreen", "on": True})
    playing.wait("!!T.one('#large') && !T.one('.menu')")


def test_a_question_finds_a_new_place_when_the_window_changes(driver):
    app = driver.open(size=(1360, 860))
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.player")
    app.press("Add to your library", "#library")
    app.press("New playlist", "[role=menu]")
    app.wait("!!T.one('.ask')")

    def fits(width):
        box = app.js("T.one('.ask').getBoundingClientRect()")
        return box["left"] >= 0 and box["right"] <= width and not app.js(f"({OVERLAP})('.ask')")
    for size in ((400, 760), (940, 700)):
        app.window.set_default_size(*size)
        app.until(lambda: size[0] - 40 < app.js("innerWidth") <= size[0], what="the new size")
        app.pump(0.2)  # on a busy computer, the page may hear of it even later
        app.until(lambda: fits(size[0]), what=f"a good place at {size}")


@pytest.mark.parametrize("size", [(1500, 900), (1360, 860), (1100, 760), (1200, 480), (940, 700), (560, 760), (400, 760), (360, 480)])
def test_questions_and_messages_keep_clear_of_the_player(driver, size):
    app = driver.open(size=size)
    open_album(app)
    app.press("Play", "#main")
    app.wait("!!FakeYouTube.player")
    app.press("Add to your library", "#library")
    app.press("New playlist", "[role=menu]")
    app.window.page.tell({"type": "toast", "text": "A message of a common length"})
    app.wait("!!T.one('.ask') && !!T.one('#toasts .toast')")
    app.pump(0.3)
    boxes = app.js("['#stage', '.ask', '#toasts'].map((s) => { const b = T.one(s).getBoundingClientRect(); return [b.left, b.top, b.right, b.bottom]; })")
    stage, *others = boxes
    for left, top, right, bottom in others:
        assert left >= 0 and top >= 0 and right <= app.js("innerWidth") and bottom <= app.js("innerHeight"), boxes
        assert right <= stage[0] or left >= stage[2] or bottom <= stage[1] or top >= stage[3], boxes


def test_an_advert_is_explained(playing):
    playing.window.page.tell({"type": "advert", "on": True})
    playing.js("(FakeYouTube.player.become(3), FakeYouTube.player.at = 0)")
    playing.wait("T.texts('.notice').some((t) => t.includes('YouTube is playing an ad'))")
    playing.window.page.tell({"type": "advert", "on": False})
    playing.js("FakeYouTube.player.become(1)")
    playing.wait("T.texts('.notice').length === 0")


def test_pressing_the_button_again_closes_its_menu(playing):
    press = "T.tap(T.named('Sleep timer', '#bar'))"
    for shown in (True, False, True):
        playing.js(press)
        assert playing.js("!!T.one('.menu')") is shown
