"""Podcasts: the page of a show, its episodes, and going on where an episode was left."""

import pytest

from tests import made_up
from tests.made_up import episode, episode_row, found, more_episodes, one_episode, podcast_page, row, sections, show_card, show_link, show_row

SHOW = "MPSPPLnight"
OWLS, BATS, FOXES = "owls0000001", "bats0000002", "foxes000003"
NAMES = {OWLS: "Owls", BATS: "Bats", FOXES: "Foxes"}
BY = [{"name": "Night Talk", "id": SHOW}]
PLAYED = "(FakeYouTube.log.filter((line) => /^(load|cue)/.test(line)).at(-1) || '')"
FOLLOWED = {"type": "podcast", "id": SHOW, "title": "Night Talk", "artists": [{"name": "Ann Example", "id": "UCann"}], "thumb": None}


def line(title, where="#main .episode"):
    return f"T.all('{where}').find((e) => T.one('.title', e).innerText === '{title}')"


def facts(title, where="#main .episode"):
    return f"T.one('.facts-line', {line(title, where)} || document.head)?.innerText"


@pytest.fixture
def driver(driver):
    """In the catalogue there is a podcast with three episodes, the newest first."""
    listed = [episode(OWLS, "Owls", "1d ago", about="Who is awake at night?"), episode(BATS, "Bats", "3d ago", "1 hr 5 min"), episode(FOXES, "Foxes", "30d ago")]
    front = sections(Popular_shows=[show_card()], Popular_episodes=[episode("moths000004", "Moths", show=show_link("Other Talk", "MPSPPLother"))])
    driver.pages.answers[:0] = [
        (lambda endpoint, body, token: body.get("browseId") == SHOW, lambda: podcast_page(*listed)),
        (lambda endpoint, body, token: body.get("browseId") == "FEmusic_non_music_audio", lambda: front),
        (lambda endpoint, body, token: endpoint == "next" and body.get("videoId") in NAMES, lambda body, token: one_episode(body["videoId"], NAMES[body["videoId"]])),
        (lambda endpoint, body, token: endpoint == "watch" and body.get("videoId") in NAMES, lambda: made_up.page(description=made_up.VIDEO, token=None)),
        (lambda endpoint, body, token: (body.get("browseId") or "").startswith("MPPR"), lambda: sections(Suggested_podcasts=[show_card("Other Talk", "MPSPPLother")])),
    ]
    return driver


@pytest.fixture
def app(driver):
    return driver.open()


@pytest.fixture
def page(app):
    app.go("podcast", SHOW)
    app.wait("T.all('#main .episode').length === 3")
    app.js("(FakeYouTube.length = 2640)")
    return app


def play(page, title, begin=0):
    page.js(f"T.tap(T.one('.lines', {line(title)}))")
    page.wait(f"{PLAYED}.endsWith('@{begin}') && T.one('#bar .title').innerText === '{title}' && FakeYouTube.player.getCurrentTime() > {begin}")


def test_the_page_of_a_podcast(page):
    assert page.texts("#main h1") == ["Night Talk"]
    assert page.texts("#main .head .kind") == ["Podcast"]
    assert page.texts("#main .head .meta") == ["Ann Example"]
    assert page.texts("#main .head .description") == ["Two people talk about the night."]
    assert page.texts("#main .episode .title") == ["Owls", "Bats", "Foxes"]
    assert "Who is awake at night?" in page.js(f"{line('Owls')}.innerText")
    assert [page.js(facts(title)) for title in ("Owls", "Bats")] == ["Yesterday • 44 min", "3 days ago • 1 hr 5 min"]
    assert page.js(f"(({{ width, height }}) => [width, height])(T.one('.cover', {line('Owls')}).getBoundingClientRect())") == [128, 72]


def test_an_episode_goes_on_where_it_was_left(page):
    play(page, "Owls")
    page.window.page.tell({"type": "command", "name": "seek", "value": 600})
    page.wait("FakeYouTube.player.getCurrentTime() >= 600")
    page.press("Pause", "#bar")
    page.wait(f"{facts('Owls')} === 'Yesterday • 34 min left'")
    assert page.js(f"T.one('.far', {line('Owls')}).getBoundingClientRect().width") > 10
    assert page.library.how_far()[OWLS] == [600, 2640, False]
    play(page, "Bats")
    page.press("Pause", "#bar")
    page.press("Play", "#main .head")  # what was heard last comes first
    page.wait(f"{PLAYED}.startsWith('load {BATS}')")
    play(page, "Owls", 600)


def test_it_goes_on_after_a_restart(driver):
    driver.library.reached({"type": "track", "id": BATS, "title": "Bats", "artists": BY, "kind": "episode"}, 1200, 3900, False)
    app = driver.open()
    app.go("podcast", SHOW)
    app.wait(f"{facts('Bats')} === '3 days ago • 45 min left'")
    app.js("(FakeYouTube.length = 3900)")
    app.press("Play", "#main .head")
    app.wait(f"{PLAYED} === 'load {BATS}@1200'")


def test_newer_episodes_come_next(page):
    play(page, "Foxes")
    page.wait("T.all('#now .queue-row').length === 2")
    assert page.texts("#now .queue-heading") == ["Newer episodes"]
    assert page.texts("#now .queue-row .title") == ["Bats", "Owls"]
    page.js("FakeYouTube.player.seekTo(2639.8)")
    page.wait(f"{PLAYED} === 'load {BATS}@0'")
    page.wait(f"{facts('Foxes')}.endsWith('• Played')")
    assert page.texts("#now .now-from") == ["Playing from Night Talk"]


def test_buttons_to_jump(page):
    play(page, "Owls")
    names = page.js("T.all('#bar .transport button').map((b) => b.getAttribute('aria-label'))")
    assert names == ["Previous", "Back 15 seconds", "Pause", "Forward 30 seconds", "Next"]
    page.js("FakeYouTube.player.seekTo(600)")
    page.wait("T.one('#bar').innerText.includes('10:0')")
    page.press("Forward 30 seconds", "#bar")
    page.wait("Math.floor(FakeYouTube.player.getCurrentTime()) === 630")
    page.press("Back 15 seconds", "#bar")
    page.wait("Math.floor(FakeYouTube.player.getCurrentTime()) === 615")


def test_a_narrow_window_keeps_what_matters(driver):
    app = driver.open(size=(600, 800))
    app.go("podcast", SHOW)
    app.wait("T.all('#main .episode').length > 1")
    play(app, "Bats")
    assert app.js("T.all('#bar .transport button').map((b) => b.getAttribute('aria-label'))") == ["Back 15 seconds", "Pause", "Forward 30 seconds"]
    app.press("More options", "#bar")
    names = app.texts(".menu [role^=menuitem]")
    assert "Shuffle" not in names and "Lyrics" not in names
    app.press("Next", ".menu")
    app.wait(f"{PLAYED} === 'load {OWLS}@0'")


def test_shuffle_and_repeat_are_for_songs(page, songs):
    play(page, "Owls")
    page.js("T.key('s', {}, document.body)")
    page.js("T.key('r', {}, document.body)")
    page.window.page.tell({"type": "files", "tracks": songs[:2]})
    page.wait("T.named('Shuffle', '#bar')?.getAttribute('aria-pressed') === 'false' && !!T.named('Repeat: off', '#bar')")


def test_songs_have_their_usual_buttons(page, songs):
    page.window.page.tell({"type": "files", "tracks": songs[:2]})
    page.wait("!!T.named('Shuffle', '#bar') && !!T.named('Repeat: off', '#bar') && !T.named('Back 15 seconds', '#bar')")


def test_the_beginning_by_mistake(page):
    play(page, "Owls")
    page.js("FakeYouTube.player.seekTo(600)")
    page.wait("T.one('#bar').innerText.includes('10:0')")
    page.press("Previous", "#bar")
    page.wait("FakeYouTube.player.getCurrentTime() < 5")
    page.press("Undo", ".toast")
    page.wait("FakeYouTube.player.getCurrentTime() >= 600")


def test_following_a_podcast(page):
    page.press("Follow", "#main .head")
    page.wait("T.texts('.toast').some((text) => text.includes('Following Night Talk'))")
    page.wait("T.texts('#library .item .title').includes('Night Talk')")
    assert page.js("T.one('.under', T.all('#library .item').find((i) => i.title === 'Night Talk')).innerText") == "Podcast • Ann Example"
    page.go("podcasts")
    page.wait("T.texts('#main .shelf h2').includes('New episodes')")
    assert page.texts("#main .shelf h2")[:3] == ["New episodes", "Your podcasts", "Popular shows"]
    assert page.js("T.texts('.song-tile .title', T.all('#main .shelf')[0])") == ["Owls", "Bats"], "the third is too old to be new"


def test_the_front_page_of_podcasts(driver):
    driver.library.reached({"type": "track", "id": BATS, "title": "Bats", "artists": BY, "kind": "episode", "published": "2026-01-01"}, 1200, 3900, False)
    app = driver.open()
    app.press("Podcasts", "#main .quicks")
    app.at("podcasts")
    app.wait("T.all('#main .shelf').length === 3")
    assert app.texts("#main h1") == ["Podcasts"]
    assert app.texts("#main .shelf h2") == ["Continue listening", "Popular shows", "Popular episodes"]
    assert app.texts("#main .song-tile .title") == ["Bats", "Moths"]
    assert app.texts("#main .song-tile .under")[0] == "Night Talk • 45 min left"
    app.js("(FakeYouTube.length = 3900)")
    app.js("T.tap(T.one('#main .song-tile'))")
    app.wait(f"{PLAYED} === 'load {BATS}@1200'")
    app.press("Night Talk", "#main .song-tile")
    app.at("podcast")


def test_the_page_of_somebody_who_makes_podcasts(driver):
    listed = [episode(OWLS, "Owls"), episode(BATS, "Bats")]
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "UCann", lambda: made_up.artist_page(Latest_episodes=listed, Podcasts=[show_card()])))
    app = driver.open()
    app.go("artist", "UCann")
    app.wait("T.texts('#main .shelf h2').join() === 'Latest episodes,Podcasts'")
    assert app.texts("#main .head .kind") == ["Podcaster"]
    assert app.js("T.named('Shuffle', '#main .head')") is None
    app.press("Play", "#main .head")
    app.wait("T.one('#bar .title')?.innerText === 'Owls'")


def test_the_start_page_offers_what_was_begun(driver):
    driver.library.reached({"type": "track", "id": BATS, "title": "Bats", "artists": BY, "kind": "episode"}, 1200, 3900, False)
    driver.library.save(FOLLOWED, True)
    app = driver.open()
    app.wait("['Continue listening', 'New episodes'].every((title) => T.texts('#main .shelf h2').includes(title))")
    assert app.texts("#main .shelf h2")[0] == "Continue listening"
    app.press("Continue listening", "#main")
    app.at("podcasts")


def test_saving_an_episode_for_later(page):
    page.press("Save for later", "#main .episode")
    page.wait("T.texts('.toast').some((text) => text.includes('Saved for later'))")
    assert [(item["id"], item["kind"]) for item in page.library.saved()] == [(OWLS, "episode")]
    assert page.library.liked_ids() == []
    assert "Owls" not in page.texts("#library .item .title"), "the library on the left is for shows"
    page.go("podcasts")
    page.wait("T.texts('#main .shelf h2')[0] === 'Saved episodes'")
    page.js("T.tap(T.one('#main .song-tile'))")
    page.wait("!!T.named('Remove from saved episodes', '#now')")
    page.js("T.key('l', {}, document.body)")
    page.until(lambda: page.library.saved() == [], what="the empty list")


def test_what_can_be_done_with_an_episode(page):
    page.js(f"T.menu({line('Bats')})")
    names = page.texts(".menu [role^=menuitem]")
    assert names == ["Play next", "Add to queue", "Add to playlist", "Save for later", "Mark as played", "Go to podcast", "About this episode", "Copy link", "Open in YouTube Music"]
    page.press("Mark as played", ".menu")
    page.wait(f"{facts('Bats')} === '3 days ago • Played'")
    assert page.library.how_far()[BATS][2] is True
    page.js(f"T.menu({line('Bats')})")
    page.press("Mark as not played", ".menu")
    page.wait(f"{facts('Bats')} === '3 days ago • 1 hr 5 min'")
    assert page.library.how_far() == {}


def test_the_one_that_plays_can_be_marked_as_played(page):
    """It isn't begun again by going on for a moment."""
    play(page, "Owls")
    page.js(f"T.menu({line('Owls')})")
    page.press("Mark as played", ".menu")
    page.wait(f"{facts('Owls')} === 'Yesterday • Played'")
    page.press("Pause", "#bar")
    page.wait("!!T.named('Play', '#bar')")
    page.pump(.2)
    assert page.library.how_far()[OWLS][2] is True


def test_an_episode_in_a_playlist(driver):
    """It can stand among songs, and nobody looks for songs that would go with it."""
    bats = {"type": "track", "id": BATS, "title": "Bats", "artists": BY, "kind": "episode", "duration": 3900}
    made = driver.library.create_playlist("Mixture", [bats])
    app = driver.open()
    app.go("playlist", made)
    app.wait("T.all('#main .row').length === 1")
    assert app.js("!!T.named('Save for later', '#main .row')")
    app.js("T.twice(T.one('#main .row'))")
    app.wait(f"{PLAYED} === 'load {BATS}@0'")
    assert not any(body.get("playlistId") for _, body, _ in app.pages.calls), "no radio was asked for"


def test_more_episodes_as_you_go(driver):
    listed = [episode(f"ep{n:09}", f"Episode {n}", f"{20 - n + 1}d ago") for n in range(20, 0, -1)]
    parts = {None: podcast_page(*listed, token="more"), "more": more_episodes(*[episode(f"old{n:08}", f"Old {n}", "Jan 1, 2020") for n in range(30)])}
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == SHOW or token == "more", lambda body, token: parts[token]))
    app = driver.open()
    app.go("podcast", SHOW)
    app.wait("T.all('#main .episode').length > 3")
    app.js("T.one('#main .page').scrollTo(0, 1e6)")
    app.wait("T.one('.rows').getBoundingClientRect().height > 45 * 100")
    app.js("T.one('#main .page').scrollTo(0, 1e6)")
    app.wait("T.texts('#main .episode .title').includes('Old 29')")


def test_finding_an_episode(page):
    page.press("Filter", "#main .head")
    page.js("T.type(T.one('#main input.filter'), 'awake')")
    page.wait("T.texts('#main .episode .title').join() === 'Owls'")
    page.js("T.type(T.one('#main input.filter'), 'bat')")
    page.wait("T.texts('#main .episode .title').join() === 'Bats'")


def test_moving_through_the_list_with_the_keyboard(page):
    page.js("T.one('#main .rows [tabindex=\"0\"]').focus()")
    page.wait("document.activeElement.classList.contains('episode')")
    page.js("T.key('ArrowDown')")
    page.js("T.key('Enter')")
    page.wait(f"{PLAYED} === 'load {BATS}@0'")


def test_what_an_episode_is_about(page):
    """It has no lyrics, so what is written about it stands in their place."""
    play(page, "Owls")
    page.press("About", "#now")
    page.wait("T.one('#now .lyrics')?.innerText.includes('Drums')")
    page.press("1:30", "#now .lyrics")
    page.wait("FakeYouTube.player.getCurrentTime() >= 90")
    page.js("T.one('.title', T.one('#bar .bar-song')).click()")
    page.at("song")
    page.wait("T.one('#main .head .kind')?.innerText === 'Episode'")


def test_songs_have_lyrics_again(page, songs):
    play(page, "Owls")
    page.press("About", "#now")
    page.wait("T.one('#now .lyrics')?.innerText.includes('Drums')")
    page.window.page.tell({"type": "files", "tracks": songs[:1]})
    page.wait("!!T.named('Lyrics', '#now') && T.one('#now .lyrics').innerText.includes('Second line')")


def test_searching(driver):
    driver.pages.answers[:0] = [
        (lambda endpoint, body, token: endpoint == "search" and body.get("params", "").startswith("EgWKAQJQ"), lambda: found(show_row())),
        (lambda endpoint, body, token: endpoint == "search" and body.get("params", "").startswith("EgWKAQJI"), lambda: found(episode_row(OWLS, "Owls"))),
        (lambda endpoint, body, token: endpoint == "search" and "params" in body, lambda: found()),
        (lambda endpoint, body, token: endpoint == "search", lambda: {"contents": [found(row("song0000001", "Night"), show_row(), episode_row(OWLS, "Owls"))]}),
    ]
    app = driver.open()
    app.search("night", enter=True)
    app.wait("T.texts('#main .shelf h2').join() === 'Podcasts,Episodes'")
    app.press("Podcasts", "#main .page-tabs")
    app.wait("T.texts('#main .grid .card .title').join() === 'Night Talk'")
    assert app.texts("#main .grid .card .under") == ["Ann Example"]
    app.press("Episodes", "#main .page-tabs")
    app.wait("T.texts('#main .episode .title').join() === 'Owls'")
    assert app.js(f"T.one('.artists', {line('Owls')}).innerText") == "Night Talk"
    boxes = app.js(f"['.facts-line', '.dot', '.artists'].map((part) => T.one(part, {line('Owls')}).getBoundingClientRect()).map((box) => [box.left, box.right])")
    assert [round(after[0] - before[1]) for before, after in zip(boxes, boxes[1:])] == [0, 0], "no holes before and after the dot"
    app.press("Night Talk", "#main .episode")
    app.at("podcast")


def test_searching_for_a_podcast(driver):
    """It is the top result then, with its episodes next to it."""
    songs = "EgWKAQII"
    driver.pages.answers[:0] = [
        (lambda endpoint, body, token: endpoint == "search" and body.get("params", "").startswith(songs), lambda: found(row("song0000001", "Night"))),
        (lambda endpoint, body, token: endpoint == "search" and "params" in body, lambda: found()),
        (lambda endpoint, body, token: endpoint == "search", lambda: {"contents": [found(show_row(), episode_row(OWLS, "Owls"), row("song0000001", "Night"))]}),
    ]
    app = driver.open()
    app.search("night talk", enter=True)
    app.wait("T.texts('#main .best h2').join() === 'Top result,Episodes'")
    assert app.texts("#main .top-result .title") == ["Night Talk"]
    assert app.texts("#main .best .song-tile .title") == ["Owls"]
    assert app.texts("#main .shelf h2") == ["Songs"]
    app.press("Play Night Talk", "#main .best")
    app.wait(f"{PLAYED} === 'load {OWLS}@0'")


@pytest.mark.parametrize("link", ["https://music.youtube.com/browse/MPSPPLnight", "https://www.youtube.com/playlist?list=PLnight"])
def test_a_link_to_a_podcast(driver, link):
    """A podcast is a playlist as well, but one that YouTube Music gives no title."""
    driver.pages.answers.insert(0, (lambda endpoint, body, token: body.get("browseId") == "VLPLnight", lambda: {"contents": {"musicPlaylistShelfRenderer": {"contents": [episode_row(OWLS, "Owls")]}}}))
    app = driver.open()
    app.search(link)
    app.wait("T.all('#main .episode').length === 3")
    app.at("podcast")


def test_a_speed_for_podcasts(driver, songs):
    app = driver.open()
    app.go("podcast", SHOW)
    app.wait("T.all('#main .episode').length === 3")
    play(app, "Owls")
    app.press("Sound", "#now")
    app.press("Speed: Normal", "#now")
    app.press("1.5×", ".menu")
    app.wait("FakeYouTube.player.getPlaybackRate() === 1.5")
    app.until(lambda: app.library.get("setting.talkSpeed") == 1.5, what="the speed in the settings")
    app.window.page.tell({"type": "files", "tracks": songs[:1]})
    app.wait("!!T.named('Speed: Normal', '#now') && FakeYouTube.player.getPlaybackRate() === 1")


def test_the_speed_is_remembered(driver):
    driver.library.put("setting.talkSpeed", 1.5)
    app = driver.open()
    app.go("podcast", SHOW)
    app.wait("T.all('#main .episode').length === 3")
    play(app, "Owls")
    app.wait("FakeYouTube.player.getPlaybackRate() === 1.5")


def test_stopping_after_an_episode(page):
    play(page, "Owls")
    page.press("Sleep timer", "#bar")
    page.press("When this episode ends", ".menu")
    page.wait("T.texts('.toast').some((text) => text.includes('after this episode'))")


def test_clearing_the_history_forgets_the_places_too(driver):
    bats = {"type": "track", "id": BATS, "title": "Bats", "artists": BY, "kind": "episode"}
    driver.library.record_play(bats, None)
    driver.library.reached(bats, 1200, 3900, False)
    app = driver.open()
    app.go("history")
    app.press("Clear history", "#main")
    app.wait("!!T.one('.ask')?.innerText.includes('podcasts')")
    app.press("Clear", ".ask")
    app.until(lambda: app.library.how_far() == {}, what="the empty list")
    app.go("podcast", SHOW)
    app.wait(f"{facts('Bats')} === '3 days ago • 1 hr 5 min'")


def test_leaving_keeps_the_place(page):
    play(page, "Owls")
    page.js("FakeYouTube.player.seekTo(1000)")
    page.wait("T.one('#bar').innerText.includes('16:4')")
    page.window.page.tell({"type": "save"})
    page.until(lambda: page.library.how_far().get(OWLS, [0])[0] == 1000, what="the place in the library")
