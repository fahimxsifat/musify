"""The words of the song, in the panel and in the large view."""


import pytest

from musify.words import speak
from tests.gui.test_lists import open_mine, row

NOW = "T.one('#now .lyric.now')?.innerText"
LIT = "T.all('#now .lyric.now .word.on').map((w) => w.textContent.trim()).join(' ')"


@pytest.fixture
def playing(app, songs):
    open_mine(app, songs)
    app.wait(f"!!{row('Song 3')}")
    app.js(f"T.twice({row('Song 3')})")
    app.wait("T.one('#bar .title')?.innerText === 'Song 3' && FakeYouTube.player.getPlayerState() === 1")
    return app


def choose(app, name, where="#now"):
    app.press("Lyrics options", where)
    app.wait("!!T.one('[role=menu]')")
    app.press(name, "[role=menu]")


def options(app, where="#now"):
    app.press("Lyrics options", where)
    app.wait("!!T.one('[role=menu]')")
    names = app.js("T.texts('[role=menu] [role^=menuitem]')")
    app.js("T.key('Escape')")
    app.wait("!T.one('[role=menu]')")
    return names


def test_lyrics_follow_the_song_and_lead_to_places_in_it(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.texts('#now .lyric').length === 3")
    playing.wait("T.one('#now .lyric.now')?.innerText === 'First line'")
    playing.press("Third line", "#now")
    playing.wait("FakeYouTube.player.getCurrentTime() >= 60 && T.one('#now .lyric.now')?.innerText === 'Third line'")


def test_words_light_up_as_they_are_sung(playing):
    playing.lyrics.answer = {"synced": [{"t": 0, "text": "Get lucky now", "words": [[0, "Get "], [0.6, "lucky "], [30, "now"]], "end": 40}, {"t": 50, "text": "Next"}],
                             "plain": "Get lucky now\nNext", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait(f"{LIT} === 'Get lucky'")
    assert playing.js(NOW) == "Get lucky now"
    assert playing.js("T.one('#now .lyric:not(.now)').querySelector('.word')") is None, "only words with times are cut apart"
    playing.press("Get lucky now", "#now")  # back to its start
    playing.wait(f"{LIT} === 'Get'")
    playing.wait(f"{LIT} === 'Get lucky'")


def test_each_word_lights_up_at_its_time(playing):
    playing.lyrics.answer = {"synced": [{"t": 1, "text": "a b c d", "words": [[1.5, "a "], [1.63, "b "], [1.76, "c "], [1.89, "d"]], "end": 40}],
                             "plain": "a b c d", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .word').length === 4")
    playing.js("""(() => {
        const at = window.litAt = {}, words = T.all('#now .word');
        const watch = new MutationObserver(() => { for (const w of words) if (w.classList.contains('on')) at[w.textContent.trim()] ??= FakeYouTube.player.getCurrentTime(); });
        for (const w of words) watch.observe(w, { attributes: true });
        FakeYouTube.player.seekTo(1.2);
    })()""")
    playing.wait("Object.keys(litAt).length === 4")
    late = {word: at - due for (word, at), due in zip(playing.js("litAt").items(), (1.5, 1.63, 1.76, 1.89), strict=True)}
    assert all(-0.06 < by < 0.09 for by in late.values()), late


def test_words_that_run_from_right_to_left(playing):
    playing.lyrics.answer = {"synced": [{"t": 0, "text": "שיר חדש", "words": [[0, "שיר "], [30, "חדש"]], "end": 40}], "plain": "שיר חדש\nLa la",
                             "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .word.on').length === 1")
    first, second = playing.js("T.all('#now .word').map((w) => Math.round(w.getBoundingClientRect().right))")
    edge = playing.js("Math.round(T.one('#now .lyric').getBoundingClientRect().right)")
    assert first > second and edge - first < 20, "it starts at the right"


def test_dots_pass_the_time_while_nobody_sings(playing):
    playing.lyrics.answer = {"synced": [{"t": 0, "text": ""}, {"t": 30, "text": "At last"}, {"t": 40, "text": ""}],
                             "plain": "At last", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric.now .word').length === 3")
    assert playing.js("T.one('#now .lyric.now').getAttribute('aria-label')") == "Nobody sings for a while"
    assert playing.js("T.all('#now .lyric').length") == 2, "the end of the song needs no dots"


def test_lyrics_that_come_too_early_can_be_put_right(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.texts('#now .lyric').length === 3")
    assert playing.js("!T.one('#now .timing')")
    choose(playing, "Too early or late?")
    playing.wait("T.one('#now .timing')?.innerText.includes('In time')")
    for _ in range(3):
        playing.press("Show the lyrics later", "#now")
    playing.wait("T.one('#now .timing').innerText.includes('1.5s later')")
    playing.press("Second line", "#now")  # it is written down for second 5
    playing.wait("FakeYouTube.player.getCurrentTime() >= 6.4 && T.one('#now .lyric.now')?.innerText === 'Second line'")
    playing.until(lambda: playing.library.lyrics("song0000003")["lyrics"].get("shift") == 1.5, what="the timing to be kept")
    for _ in range(4):
        playing.press("Show the lyrics earlier", "#now")
    playing.wait("T.one('#now .timing').innerText.includes('0.5s earlier')")
    playing.press("In time again", "#now")
    playing.wait("T.one('#now .timing').innerText.includes('In time')")
    playing.until(lambda: "shift" not in playing.library.lyrics("song0000003")["lyrics"], what="the timing to be as it was")
    playing.press("Done", "#now .timing")
    playing.wait("!T.one('#now .timing')")


def test_only_lyrics_with_times_can_be_moved(playing):
    playing.lyrics.answer = {"synced": [], "plain": "Just\nwords", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.texts('#now .lyric-plain').length === 2")
    assert options(playing) == ["Translation", "Copy", "Share as a picture", "Other lyrics"]


def test_other_scripts_can_be_shown_in_latin_letters_too(playing):
    playing.lyrics.answer = {"synced": [{"t": 0, "text": "사랑을 했다"}, {"t": 5, "text": "baby"}, {"t": 60, "text": "우리가 만나"}],
                             "plain": "사랑을 했다\nbaby\n우리가 만나", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    assert playing.js("T.all('#now .latin').length") == 0
    choose(playing, "In Latin letters too")
    playing.wait("T.texts('#now .lyric .latin').join() === 'sarangeul haetda,uriga manna'")
    playing.until(lambda: playing.library.get("setting.latin", False) is True, what="it to be remembered")
    playing.press("Next", "#bar")
    playing.wait("T.texts('#now .lyric .latin').length === 2")
    choose(playing, "In Latin letters too")
    playing.wait("T.all('#now .latin').length === 0")


def test_plain_lyrics_in_latin_letters(playing):
    playing.library.put("setting.latin", True)
    playing.lyrics.answer = {"synced": [], "plain": "Я свободен\n\nLa la", "instrumental": False, "source": "LRCLIB"}
    playing.api.call("setSetting", ["latin", True])
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric-plain').length === 3")
    choose(playing, "In Latin letters too")
    playing.wait("T.texts('#now .latin').join() === 'Ya svoboden'")


def translate_into(app, name):
    app.press("Lyrics options", "#now")
    app.press("Translation", "[role=menu]")
    app.wait("!!T.one('[role=menu].sub')")
    names = app.js("T.texts('[role=menu].sub [role^=menuitem]')")
    app.press(name, "[role=menu].sub")
    return names


def test_lyrics_in_another_language(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    names = translate_into(playing, "Bangla")
    assert names[:2] == ["Off", "English"] and names.count("English") == 1 and "Traditional Chinese" in names
    assert names[2:] == sorted(names[2:])
    playing.wait("T.one('#now .fetching')?.innerText.includes('Translating from Korean needs a download of 24 MB, once.')")
    playing.translator.gate.clear()
    playing.press("Download", "#now")
    playing.wait("T.one('#now .fetching').innerText.includes('49%')")
    assert playing.js("T.texts('button', '#now .fetching')") == [], "it can't be declined any more"
    playing.translator.gate.set()
    playing.wait("T.texts('#now .lyric .meaning').join() === 'bn: First line,bn: Second line,bn: Third line'")
    assert playing.js("T.one('#now .fetching')") is None
    playing.press("Next", "#bar")
    playing.wait("T.one('#now .title').innerText === 'Song 4' && T.texts('#now .meaning').length === 3")
    translate_into(playing, "Off")
    playing.wait("!T.one('#now .meaning')")
    assert playing.library.get("setting.translation") == ""


def test_a_language_that_arrived_is_used_everywhere(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    playing.press("Large view", "#bar")
    playing.wait("T.all('#large .lyric').length === 3")
    playing.press("Close the large view", "#large")
    translate_into(playing, "English")
    playing.press("Download", "#now")
    playing.wait("T.all('#now .meaning').length === 3")
    playing.press("Large view", "#bar")
    playing.wait("T.all('#large .meaning').length === 3 && !T.one('#large .fetching')")


@pytest.mark.parametrize("chosen, first", [("", ["Dutch", "Japanese", "English"]), ("he", ["Hebrew", "Dutch", "Japanese", "English"])])
def test_what_the_listener_reads_comes_first(driver, red_record, chosen, first):
    """That is the language that Musify speaks, if they have chosen one, and what the desktop is set to, whether Musify speaks it or not."""
    speak("en", ["nl_NL.UTF-8", "nl_NL", "nl", "ja", "C"])
    driver.api.call("setSetting", ["language", chosen])
    app = driver.open()
    speak("en", [])
    app.window.open_files([driver.local.path(red_record["id"])])
    app.press("Lyrics", "#bar")
    app.wait("T.all('#now .lyric').length === 3")
    assert translate_into(app, "Off")[1:1 + len(first)] == first


def test_a_translation_can_be_declined(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    translate_into(playing, "English")
    playing.wait("!!T.one('#now .fetching')")
    playing.press("Not now", "#now")
    playing.wait("!T.one('#now .fetching')")
    assert playing.js("T.all('#now .meaning').length") == 0
    playing.until(lambda: playing.library.get("setting.translation") == "", what="it to be off again")


def test_a_song_that_needs_no_translation(playing, monkeypatch):
    monkeypatch.setattr(playing.translator, "translate", lambda *_: None)
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    translate_into(playing, "English")
    playing.wait("T.texts('.toast').join().includes('This song is in English already, or in a language that can\\'t be translated')")


def test_latin_letters_stand_above_the_translation(playing):
    playing.translator.ready = True
    playing.lyrics.answer = {"synced": [{"t": 0, "text": "사랑을 했다"}, {"t": 60, "text": "우리가 만나"}], "plain": "사랑을 했다\n우리가 만나", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 2")
    translate_into(playing, "English")
    playing.wait("T.all('#now .meaning').length === 2")
    choose(playing, "In Latin letters too")
    playing.wait("T.all('#now .latin').length === 2")
    assert playing.js("T.all('.lyric span', '#now').map((s) => s.className).join()") == "latin,meaning,latin,meaning"


def test_other_lyrics_can_be_looked_for(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Other lyrics")
    playing.wait("T.all('#now .offer').length === 3")
    assert playing.js("T.named('Look for lyrics', '#now').value") == playing.lyrics.asked == "Song 3 Artist 0"
    assert playing.js("T.texts('#now .offer')")[0] == "Song 3 (Live) Artist • On stage • 4:05 Word by word"
    playing.js("T.type(T.named('Look for lyrics', '#now'), 'song three')")
    playing.js("T.named('Look for lyrics', '#now').form.requestSubmit()")
    playing.until(lambda: playing.lyrics.asked == "song three", what="the new question")
    playing.wait("T.all('#now .offer').length === 3")
    playing.js("T.all('#now .offer')[1].click()")
    playing.wait("T.texts('#now .lyric').join() === 'These are number 8'")
    assert playing.library.lyrics("song0000003")["lyrics"]["chosen"] is True
    choose(playing, "Other lyrics")
    playing.press("Use what Musify finds by itself", "#now")
    playing.wait("T.texts('#now .lyric').length === 3")
    assert "chosen" not in playing.library.lyrics("song0000003")["lyrics"]


def test_other_lyrics_are_looked_for_by_the_name_that_others_use(playing):
    playing.api.catalogue.known_as = lambda track: [{**track, "artists": [{"name": "Their Own Name", "id": None}]}]
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Other lyrics")
    playing.wait("T.named('Look for lyrics', '#now')?.value === 'Song 3 Their Own Name'")
    playing.wait("T.all('#now .offer').length === 3")
    assert playing.lyrics.asked == "Song 3 Their Own Name"


def test_leaving_the_other_lyrics_without_choosing(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Other lyrics")
    playing.wait("T.all('#now .offer').length === 3")
    playing.press("Back to the lyrics", "#now")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Other lyrics")
    playing.wait("T.all('#now .offer').length === 3")
    playing.press("Next", "#bar")
    playing.wait("T.all('#now .lyric').length === 3 && !T.one('#now .offer')")


def test_when_there_are_no_other_lyrics(playing):
    playing.lyrics.others = []
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Other lyrics")
    playing.wait("T.one('#now .lyrics').innerText.includes('Nothing was found')")
    playing.lyrics.others = OSError("no network")
    playing.js("T.named('Look for lyrics', '#now').form.requestSubmit()")
    playing.wait("T.one('#now .lyrics').innerText.includes(\"Can't reach the lyrics service\")")


def test_lyrics_from_a_file(playing, tmp_path):
    (tmp_path / "mine.lrc").write_text("[00:00.00]Written by hand", encoding="utf-8")
    (tmp_path / "empty.lrc").write_text("", encoding="utf-8")
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    playing.window.use_lyrics_file("song0000003", str(tmp_path / "empty.lrc"))
    playing.wait("T.texts('.toast').join().includes('There are no lyrics in this file')")
    playing.window.use_lyrics_file("song0000003", str(tmp_path / "mine.lrc"))
    playing.wait("T.texts('#now .lyric').join() === 'Written by hand'")
    assert playing.js("T.one('#now .lyric-lines').innerText.includes('Lyrics from a file')")


def test_lyrics_can_be_copied(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Copy")
    playing.until(lambda: clipboard(playing) == "First line\nSecond line\nThird line", what="the words to be in the clipboard")
    playing.js("T.menu(T.named('Second line', '#now'))")
    playing.press("Copy this line", "[role=menu]")
    playing.until(lambda: clipboard(playing) == "Second line", what="the line to be in the clipboard")


def clipboard(app):
    heard = []
    app.window.get_clipboard().read_text_async(None, lambda board, result: heard.append(board.read_text_finish(result)))
    app.until(lambda: heard, what="the clipboard")
    return heard[0]


@pytest.mark.parametrize("large", [False, True])
def test_a_picture_of_some_lines(playing, large, tmp_path):
    playing.press("Lyrics", "#bar")
    where = "#large" if large else "#now"
    if large:
        playing.press("Large view", "#bar")
    playing.wait(f"T.all('{where} .lyric').length === 3")
    choose(playing, "Share as a picture", where)
    playing.wait(f"T.one('{where} .picking')?.innerText.includes('Choose up to 6 lines')")
    picked = f"T.texts('{where} .lyric.picked').join()"
    playing.wait(f"{picked} === 'First line'")  # the line that is being sung
    playing.press("Second line", where)
    playing.wait(f"{picked} === 'First line,Second line'")
    playing.press("First line", where)
    playing.wait(f"{picked} === 'Second line'")
    assert playing.js(f"T.named('Second line', '{where}').ariaPressed + T.named('Third line', '{where}').ariaPressed") == "truefalse"
    assert playing.js("FakeYouTube.player.getCurrentTime()") < 5, "lines don't lead anywhere meanwhile"
    playing.press("Make the picture", where)
    playing.wait("!!T.one('dialog[open] canvas')")
    size = playing.js("(({ width, height }) => [width, height])(T.one('dialog canvas'))")
    assert size[0] == 1080 and 400 < size[1] < 2000
    saved = tmp_path / "words.png"
    playing.window.choose_picture_place = lambda name, picture: saved.write_bytes(picture)
    playing.press("Save", "dialog")
    playing.until(saved.exists, what="the picture")
    assert saved.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    playing.wait(f"!T.one('dialog') && !T.one('{where} .picking')")


RED = """((canvas) => {
  const { data } = canvas.getContext('2d').getImageData(0, 180, canvas.width, 1);
  const red = (x) => data[4 * x] > 180 && data[4 * x + 1] < 60;
  return [red(96 + 84), red(1080 - 96 - 84)];
})(T.one('dialog canvas'))"""


@pytest.mark.parametrize("words, sides", [("One word", [True, False]), ("מילה אחת", [False, True])])
def test_the_picture_goes_the_way_of_the_words(driver, red_record, words, sides):
    driver.library.like(red_record, True)
    driver.lyrics.answer = {"synced": [], "plain": words, "instrumental": False, "source": "LRCLIB"}
    app = driver.open()
    app.go("liked")
    app.wait("T.all('#main .rows > *').length === 1")
    app.js("T.twice(T.one('#main .rows > *')) || 1")
    app.press("Lyrics", "#bar")
    app.wait("T.all('#now .lyric-plain').length === 1")
    choose(app, "Share as a picture")
    app.press("Make the picture", "#now")
    app.wait("!!T.one('dialog[open] canvas')")
    assert app.js(RED) == sides


def test_the_picture_goes_to_the_clipboard(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    playing.js("T.menu(T.named('First line', '#now'))")
    playing.press("Share as a picture", "[role=menu]")
    playing.wait("T.texts('#now .lyric.picked').join() === 'First line'")
    playing.press("Make the picture", "#now")
    playing.wait("!!T.one('dialog[open] canvas')")
    playing.press("Copy", "dialog")
    playing.until(lambda: playing.window.get_clipboard().get_formats().contain_mime_type("image/png"), what="a picture that other programs can paste")


def test_lines_without_times_can_be_picked_with_the_keyboard_too(playing):
    playing.lyrics.answer = {"synced": [], "plain": "One\n\nTwo\nThree\nFour", "instrumental": False, "source": "LRCLIB"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric-plain').length === 5")
    picked = "T.texts('#now .picked').join()"
    choose(playing, "Share as a picture")
    playing.wait(f"{picked} === 'One'")
    playing.js("(T.all('#now .lyric-plain')[2].focus(), T.key('Enter'))")
    playing.wait(f"{picked} === 'One,Two'")  # a gap between two verses to be no gap
    playing.js("(T.all('#now .lyric-plain')[4].focus(), T.key(' '))")
    playing.wait(f"{picked} === 'Four'")  # a line further away to start anew
    playing.press("Cancel", "#now .picking")
    playing.wait("!T.one('#now .picked') && T.all('#now .lyric-plain').every((line) => line.tabIndex === -1)")


def test_leaving_the_choice_of_lines(playing):
    playing.press("Lyrics", "#bar")
    playing.wait("T.all('#now .lyric').length === 3")
    choose(playing, "Share as a picture")
    playing.wait("!!T.one('#now .picking')")
    playing.press("Cancel", "#now .picking")
    playing.wait("!T.one('#now .picking') && !T.one('#now .picked')")
    playing.press("Third line", "#now")
    playing.wait("FakeYouTube.player.getCurrentTime() >= 60")


def test_a_song_without_lyrics(playing):
    playing.lyrics.answer = None
    playing.press("Lyrics", "#bar")
    playing.wait("T.one('#now .lyrics').innerText.includes('No lyrics were found')")
    assert options(playing) == ["Other lyrics"]
    playing.press("Look for others", "#now")
    playing.wait("T.all('#now .offer').length === 3")


def test_when_the_lyrics_cannot_be_reached(playing):
    playing.lyrics.answer = OSError("no network")
    playing.press("Lyrics", "#bar")
    playing.wait("T.one('#now .lyrics').innerText.includes(\"Can't reach the lyrics service\")")
    del playing.lyrics.answer
    playing.press("Try again", "#now")
    playing.wait("T.texts('#now .lyric').length === 3")


def test_the_lyrics_come_by_themselves_when_the_connection_is_back(playing, monkeypatch):
    from musify import window
    monkeypatch.setattr(window, "SETTLES", 0.1)
    playing.lyrics.answer = OSError("no network")
    playing.press("Lyrics", "#bar")
    playing.wait("T.one('#now .lyrics').innerText.includes(\"Can't reach the lyrics service\")")
    del playing.lyrics.answer
    playing.window._network_changed(True)
    playing.wait("T.texts('#now .lyric').length === 3")


def test_who_the_words_are_from(playing):
    playing.lyrics.answer = {"synced": [], "plain": "Words", "instrumental": False, "source": "LyricFind"}
    playing.press("Lyrics", "#bar")
    playing.wait("T.one('#now .lyric-lines').innerText.includes('Lyrics from LyricFind, by way of YouTube Music')")
