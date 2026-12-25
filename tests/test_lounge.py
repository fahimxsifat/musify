"""Musify as the remote control of the YouTube app on a TV, against a stand-in for the TV and for YouTube's servers."""

import time

import pytest
from gi.repository import GLib

from musify import lounge
from musify.lounge import Lounge, TvError

from tests.living_room import PAUSED, PLAYING, LivingRoom

TV = {"id": "screen-1", "name": "Living room TV"}
ON = {"on": True, "tv": "screen-1", "name": "Living room TV"}


@pytest.fixture
def room():
    room = LivingRoom()
    yield room
    room.close()


@pytest.fixture
def remote(room, monkeypatch):
    monkeypatch.setattr(lounge, "PAUSES", (0.05, 0.1, 0.2))
    monkeypatch.setattr(lounge, "COMES_WITHIN", 0.6)
    monkeypatch.setattr(lounge, "LASTS_AT_LEAST", 0)
    remote = Lounge("me", room.address)
    remote.news = []
    remote.tell = remote.news.append
    yield remote
    remote.close()


@pytest.fixture
def connected(room, remote):
    remote.open(TV)
    until(lambda: ON in remote.news and room.commands("setAutoplayMode"))
    pump(0.05)
    remote.news.clear()
    room.heard.clear()
    return remote


@pytest.fixture
def playing(room, connected):
    connected.do("setPlaylist", videoId="abc", videoIds="abc", currentIndex=0, currentTime=0)
    until(lambda: any(news.get("kind") == "playing" for news in connected.news))
    connected.news.clear()
    room.heard.clear()
    return connected


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "that never happened"
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


def over(remote):
    """Why the TV isn't connected any more."""
    ends = [news for news in remote.news if news.get("on") is False]
    assert len(ends) <= 1 and all(news["tv"] == TV["id"] for news in ends)
    return ends[0]["text"] if ends else None


class TestLinking:
    @pytest.mark.parametrize("typed", ["123456789012", "123 456 789 012", " 123-456-789-012 ", "١٢٣ ٤٥٦ ٧٨٩ ٠١٢", "۱۲۳۴۵۶۷۸۹۰۱۲"])
    def test_a_tv_is_linked_with_the_code_it_shows(self, remote, typed):
        assert remote.link(typed) == TV

    @pytest.mark.parametrize("typed", ["123", "", "hello", "1234567890123", "12345678901²"])
    def test_what_cannot_be_a_code(self, room, remote, typed):
        room.reachable = False  # nobody has to be asked
        with pytest.raises(TvError, match="12 digits"):
            remote.link(typed)

    def test_a_code_that_no_tv_shows(self, remote):
        with pytest.raises(TvError, match="No TV shows this code"):
            remote.link("111111111111")

    def test_without_a_connection(self, room, remote):
        room.reachable = False
        with pytest.raises(TvError, match="Can't reach YouTube"):
            remote.link("123456789012")
        with pytest.raises(TvError, match="Can't reach YouTube"):
            Lounge("me", "http://127.0.0.1:9").link("123456789012")

    def test_a_tv_without_a_name(self, room, remote):
        room.name = ""
        assert remote.link("123456789012") == {"id": "screen-1", "name": "YouTube on TV"}


class TestWhichTvsAreOn:
    def test_a_tv_with_the_app_open(self, room, remote):
        others = [{"id": "screen-2", "name": "Bedroom"}, TV, {"id": "screen-3", "name": "Kitchen"}]
        assert remote.ready(others) == {"screen-1"}
        room.on = False
        assert remote.ready(others) == set()

    def test_without_tvs_nobody_is_asked(self, room, remote):
        room.reachable = False
        assert remote.ready([]) == set()

    def test_without_a_connection(self, room, remote):
        room.reachable = False
        with pytest.raises(TvError, match="Can't reach YouTube"):
            remote.ready([TV])


class TestConnecting:
    def test_it_knows_its_tv(self, room, remote):
        assert remote.tv is None
        remote.open(TV)
        assert remote.tv == TV
        room.name = "Bedroom TV"
        until(lambda: remote.news)
        assert remote.tv == {"id": "screen-1", "name": "Bedroom TV"}
        remote.close()
        assert remote.tv is None

    def test_it_says_what_the_tv_is_doing(self, room, remote):
        room.playing = {"videoId": "abc", "state": PAUSED, "currentTime": 12.5, "duration": 200}
        remote.open(TV)
        until(lambda: ON in remote.news)
        assert {"volume": 30, "muted": False} in remote.news
        assert {"kind": "paused", "id": "abc", "pos": 12.5, "dur": 200} in remote.news
        assert remote.news[0] == ON

    def test_the_tv_is_told_who_it_is(self, room, connected):
        assert room.greeting["name"] == "Musify"
        assert room.greeting["id"] == "me"
        assert room.agent.startswith("Musify/")

    def test_the_tv_may_have_another_name_now(self, room, remote):
        room.name = "Bedroom TV"
        remote.open(TV)
        until(lambda: {"on": True, "tv": "screen-1", "name": "Bedroom TV"} in remote.news)

    def test_a_tv_that_is_not_there(self, room, remote):
        room.on = False
        remote.open(TV)
        until(lambda: over(remote))
        assert over(remote) == "“Living room TV” doesn't answer. Is it on, with the YouTube app open?"
        until(lambda: room.remotes == 0)
        pump(0.3)
        assert room.binds == 1

    def test_a_tv_that_takes_a_moment(self, room, remote):
        room.on = False
        remote.open(TV)
        until(lambda: room.listens == 1)
        pump(0.2)
        room.switch(True)
        until(lambda: ON in remote.news)
        pump(0.6)
        assert over(remote) is None

    def test_a_tv_for_children(self, room, remote):
        """YouTube Kids can't be controlled like that."""
        room.app = "TVHTML5_FOR_KIDS"
        remote.open(TV)
        until(lambda: over(remote))
        assert "YouTube Kids" in over(remote)
        assert ON not in remote.news
        until(lambda: room.remotes == 0)
        assert room.heard == [("goodbye", {})]

    def test_without_a_connection_that_is_said_at_once(self, room, remote):
        room.reachable = False
        remote.open(TV)
        until(lambda: over(remote), seconds=1)
        assert "Can't reach YouTube" in over(remote)

    def test_the_tv_does_not_choose_music_by_itself(self, room, remote):
        """That would go on after the last song of the queue. When Musify leaves, the TV is as it was."""
        remote.open(TV)
        until(lambda: room.autoplay == "DISABLED")
        remote.close()
        until(lambda: room.autoplay == "ENABLED" and room.heard[-1] == ("goodbye", {}))

    @pytest.mark.parametrize("usual", ["DISABLED", "UNSUPPORTED"])
    def test_a_tv_that_does_not_do_that_anyway(self, room, remote, usual):
        room.autoplay = usual
        remote.open(TV)
        until(lambda: ON in remote.news)
        pump(0.2)
        remote.close()
        until(lambda: ("goodbye", {}) in room.heard)
        assert room.commands("setAutoplayMode") == []

    def test_another_tv(self, room, connected):
        other = LivingRoom()
        other.screen, other.name = "screen-2", "Kitchen TV"
        connected._address = other.address
        connected.open({"id": "screen-2", "name": "Kitchen TV"})
        until(lambda: {"on": True, "tv": "screen-2", "name": "Kitchen TV"} in connected.news)
        connected.do("pause")
        until(lambda: other.commands("pause"))
        assert room.commands("pause") == []
        other.close()


class TestPlaying:
    def test_a_song_plays_there(self, room, connected):
        connected.do("setPlaylist", videoId="abc", videoIds="abc", currentIndex=0, currentTime=3)
        until(lambda: {"kind": "playing", "id": "abc", "pos": 3, "dur": 200} in connected.news)

    def test_what_is_wanted_reaches_the_tv_in_order(self, room, playing):
        for video in "defghi":
            playing.do("addVideo", videoId=video)
        playing.do("removeVideo", videoId="f")
        playing.do("pause")
        until(lambda: room.commands("pause"))
        assert room.queue == ["abc", "d", "e", "g", "h", "i"]

    def test_only_the_last_of_many_jumps_counts(self, room, playing):
        for n in range(30):
            playing.do("seekTo", newTime=n)
        playing.do("pause")
        until(lambda: room.commands("pause"))
        jumps = [int(values["newTime"]) for _name, values in room.commands("seekTo")]
        assert jumps == sorted(jumps) and jumps[-1] == 29 and len(jumps) < 5

    def test_only_the_last_of_many_songs_is_loaded(self, room, playing):
        """Somebody presses "next" many times."""
        for video in "defghijk":
            playing.do("setPlaylist", videoId=video, videoIds=video, currentIndex=0, currentTime=0)
            playing.do("addVideo", videoId=f"after {video}")
        until(lambda: room.queue == ["k", "after k"])
        assert len(room.commands("setPlaylist")) < 4

    def test_the_volume_is_set_in_steps_from_the_last_one(self, room, playing):
        """Some TVs only know louder and quieter."""
        playing.do("setVolume", volume=40, muted=False)
        until(lambda: {"volume": 40, "muted": False} in playing.news)
        playing.do("setVolume", volume=25, muted=True)
        until(lambda: {"volume": 25, "muted": True} in playing.news)
        assert room.commands("setVolume") == [("setVolume", {"volume": "40", "muted": "false", "delta": "10"}), ("setVolume", {"volume": "25", "muted": "true", "delta": "-15"})]

    def test_what_is_done_with_the_tvs_own_remote_control_is_heard(self, room, playing):
        room.become(PAUSED, 40)
        until(lambda: {"kind": "paused", "id": "abc", "pos": 40, "dur": 200} in playing.news)
        room.tell("onVolumeChanged", volume=55, muted="true")
        until(lambda: {"volume": 55, "muted": True} in playing.news)

    @pytest.mark.parametrize("number, kind", [(1, "playing"), (2, "paused"), (3, "buffering"), (0, "ended"), (-1, "stopped"), (4, "stopped"), (5, "buffering"), ("?", "stopped")])
    def test_the_numbers_of_the_states(self, room, connected, number, kind):
        room.play("abc", state=number, at=1)
        until(lambda: {"kind": kind, "id": "abc", "pos": 1, "dur": 200} in connected.news)

    def test_a_tv_that_plays_nothing_any_more(self, room, playing):
        room.tell("nowPlaying")
        until(lambda: {"kind": "stopped", "id": None, "pos": 0, "dur": 0} in playing.news)

    def test_adverts_on_the_tv(self, room, playing):
        room.tell("adPlaying", adVideoId="ad", adState=1, isSkipEnabled="false", currentTime=0, duration=15, contentVideoId="abc")
        until(lambda: {"advert": True, "skip": False} in playing.news)
        room.tell("onAdStateChange", adState=1, isSkipEnabled="true", currentTime=5)
        until(lambda: {"advert": True, "skip": True} in playing.news)
        room.tell("onAdStateChange", adState=0, isSkipEnabled="false", currentTime=15)
        until(lambda: {"advert": False, "skip": False} in playing.news)
        assert all("kind" not in news for news in playing.news)

    def test_some_tvs_call_an_advert_a_state(self, room, playing):
        room.become(1081, 0)
        until(lambda: {"advert": True, "skip": False} in playing.news)
        room.become(PLAYING, 0)
        until(lambda: {"advert": False, "skip": False} in playing.news)
        until(lambda: {"kind": "playing", "id": "abc", "pos": 0, "dur": 200} in playing.news)

    @pytest.mark.parametrize("state", [PLAYING, PAUSED])
    def test_when_the_song_goes_on_the_advert_is_over(self, room, playing, state):
        """Not every TV says so."""
        room.tell("adPlaying", adVideoId="ad", adState=1, isSkipEnabled="true", currentTime=0, duration=15, contentVideoId="abc")
        until(lambda: {"advert": True, "skip": True} in playing.news)
        room.become(state, 3)
        until(lambda: {"advert": False, "skip": False} in playing.news)

    def test_an_advert_that_was_skipped_with_the_tvs_own_remote_control(self, room, playing):
        room.become(1081, 0)
        until(lambda: {"advert": True, "skip": False} in playing.news)
        room.become(1082, 0)
        until(lambda: {"advert": False, "skip": False} in playing.news)
        pump(0.05)
        assert not any("kind" in news for news in playing.news)

    def test_during_an_advert_the_tv_is_not_asked(self, room, playing, monkeypatch):
        """It might answer with what it does with the song."""
        monkeypatch.setattr(lounge, "ASKS_EVERY", 0.1)
        room.become(PLAYING, 0)
        until(lambda: room.commands("getNowPlaying"))
        room.tell("adPlaying", adVideoId="ad", adState=1, isSkipEnabled="false", currentTime=0, duration=15, contentVideoId="abc")
        until(lambda: {"advert": True, "skip": False} in playing.news)
        asked = len(room.commands("getNowPlaying"))
        pump(0.4)
        assert len(room.commands("getNowPlaying")) <= asked + 1

    def test_now_and_then_the_tv_is_asked_where_the_song_is(self, room, playing, monkeypatch):
        """Like YouTube's own remote controls do."""
        monkeypatch.setattr(lounge, "ASKS_EVERY", 0.2)
        room.become(PLAYING, 60)
        until(lambda: len(room.commands("getNowPlaying")) >= 3)
        room.become(PAUSED, 61)
        until(lambda: any(news.get("kind") == "paused" for news in playing.news))
        asked = len(room.commands("getNowPlaying"))
        pump(0.6)
        assert len(room.commands("getNowPlaying")) <= asked + 1

    def test_letters_of_all_languages_in_small_pieces(self, room, connected):
        room.pieces = 7
        room.hang_up()
        until(lambda: room.listens == 2)
        room.name = "Küche 客厅 🎵"
        room.switch(True)
        room.play("abc", at=2)
        until(lambda: {"kind": "playing", "id": "abc", "pos": 2, "dur": 200} in connected.news)
        assert {"on": True, "tv": "screen-1", "name": "Küche 客厅 🎵"} in connected.news


class TestTheConnection:
    def test_a_tv_that_is_switched_off(self, room, playing):
        room.switch(False)
        until(lambda: {"missing": True} in playing.news)
        assert over(playing) is None, "it may be back in a moment"
        until(lambda: over(playing))
        assert over(playing) == "“Living room TV” is no longer connected. Was it switched off?"
        until(lambda: room.remotes == 0)

    def test_a_tv_that_is_back_in_a_moment(self, room, playing):
        room.switch(False)
        until(lambda: {"missing": True} in playing.news)
        playing.do("setPlaylist", videoId="abc", videoIds="abc", currentIndex=0, currentTime=9)
        pump(0.1)
        assert room.commands("setPlaylist") == [], "nobody would hear it"
        room.switch(True)
        until(lambda: {"kind": "playing", "id": "abc", "pos": 9, "dur": 200} in playing.news)
        assert {"missing": False} in playing.news
        pump(0.8)
        assert over(playing) is None

    def test_a_long_answer_ends_after_a_while(self, room, playing):
        """That is nothing special."""
        room.hang_up()
        until(lambda: room.listens == 2)
        room.become(PAUSED, 5)
        until(lambda: {"kind": "paused", "id": "abc", "pos": 5, "dur": 200} in playing.news)
        assert room.binds == 1
        assert all("missing" not in news for news in playing.news)

    def test_long_answers_that_end_at_once(self, room, playing, monkeypatch):
        """Musify would do nothing else than ask again and again."""
        monkeypatch.setattr(lounge, "LASTS_AT_LEAST", 0.5)
        monkeypatch.setattr(lounge, "PAUSES", (0.2,))
        for _ in range(12):
            room.hang_up()
            pump(0.1)
        assert 3 <= room.listens <= 8
        assert over(playing) is None

    def test_what_was_said_in_between_is_not_lost(self, room, playing):
        room.reachable = False
        room.hang_up()
        until(lambda: room.listens == 2)
        (remote,) = room._remotes.values()
        room._part(remote, [["onVolumeChanged", {"volume": "77", "muted": "false"}]])
        room.reachable = True
        until(lambda: {"volume": 77, "muted": False} in playing.news)

    def test_when_youtube_has_forgotten_musify(self, room, playing):
        room.forget()
        until(lambda: room.binds == 2)
        playing.do("pause")
        until(lambda: room.commands("pause"))
        assert over(playing) is None

    def test_youtube_may_ask_for_a_new_connection(self, room, playing):
        room.tell("gracefulReconnect")
        until(lambda: room.binds == 2)
        playing.do("pause")
        until(lambda: room.commands("pause"))
        assert over(playing) is None

    def test_youtube_may_not_forget_musify_again_and_again(self, room, playing, monkeypatch):
        """Otherwise both would be busy with nothing else."""
        monkeypatch.setattr(lounge, "PAUSES", (0.2,))
        monkeypatch.setattr(lounge, "TRIES", 100)
        monkeypatch.setattr(room, "listen", lambda ask, _asked: ask.refuse(400, "Unknown SID"))
        room.forget()
        until(lambda: room.binds >= 2)
        before = room.binds
        pump(1)
        assert 3 <= room.binds - before <= 6

    def test_a_wish_that_finds_out_about_it(self, room, playing):
        for sid in list(room._remotes):
            room._remotes[f"old {sid}"] = room._remotes.pop(sid)
        playing.do("seekTo", newTime=7)
        playing.do("pause")
        until(lambda: room.commands("pause"))
        assert [name for name, _values in room.commands("seekTo", "pause")] == ["seekTo", "pause"]

    def test_a_token_that_is_too_old(self, room, playing):
        room.token = "token-2"
        playing.do("pause")
        until(lambda: room.commands("pause"))
        room.token = "token-3"
        room.hang_up()
        until(lambda: room.binds == 3)
        assert over(playing) is None

    def test_when_youtube_cannot_be_reached_for_a_moment(self, room, playing):
        room.reachable = False
        room.hang_up()
        playing.do("pause")
        until(lambda: {"missing": True} in playing.news)
        assert over(playing) is None and room.commands("pause") == []
        room.reachable = True
        until(lambda: room.commands("pause") and {"missing": False} in playing.news)
        assert len(room.commands("pause")) == 1

    def test_an_answer_that_gets_lost(self, room, playing, monkeypatch):
        """Musify can't know whether the TV has heard it."""
        monkeypatch.setattr(lounge, "ANSWERS_WITHIN", 0.3)
        room.lost = 1
        playing.do("addVideo", videoId="b")
        until(lambda: room.commands("addVideo"))
        playing.do("addVideo", videoId="c")
        until(lambda: len(room.queue) == 3)
        pump(0.2)
        assert room.queue == ["abc", "b", "c"]
        assert room.binds == 1

    def test_when_youtube_cannot_be_reached_any_more(self, room, playing, monkeypatch):
        monkeypatch.setattr(lounge, "TRIES", 4)
        room.reachable = False
        room.hang_up()
        until(lambda: over(playing))
        assert over(playing) == "The connection to “Living room TV” was lost"

    def test_a_connection_that_says_nothing_is_not_trusted(self, room, playing, monkeypatch):
        monkeypatch.setattr(lounge, "SILENT_AT_MOST", 0.3)
        room.hang_up()
        until(lambda: room.listens >= 4)
        assert over(playing) is None

    def test_when_the_network_changes_nobody_waits(self, room, playing, monkeypatch):
        monkeypatch.setattr(lounge, "PAUSES", (60,))
        room.reachable = False
        room.hang_up()
        until(lambda: room.listens == 2)
        pump(0.1)
        room.reachable = True
        monkeypatch.setattr(lounge, "SETTLING", 0.05)
        playing.again()
        room.become(PAUSED, 5)
        until(lambda: {"kind": "paused", "id": "abc", "pos": 5, "dur": 200} in playing.news)

    def test_without_a_tv_the_network_may_change(self, room, remote):
        remote.again()
        pump(0.1)
        assert room.binds == 0

    def test_nonsense(self, room, playing):
        (remote,) = room._remotes.values()
        for said in ("[]", "{}", "[[7]]", '[[8,["onStateChange"]]]', '[[9,["nowPlaying","?"]]]', '[["x",["onVolumeChanged",{"volume":"loud"}]]]',
                     '[[10,["loungeStatus",{"devices":"?"}]]]', '[[11,["onVolumeChanged",{}]]]', '[[12,[{}]]]', '[[13,["onStateChange",{"state":"1","currentTime":"?","duration":"NaN"}]]]'):
            remote["news"].put(["noop"])
            room._part = lambda _remote, _news, said=said: f"{len(said)}\n{said}\n"
            pump(0.05)
        del room._part
        room.become(PAUSED, 5)
        until(lambda: {"kind": "paused", "id": "abc", "pos": 5, "dur": 200} in playing.news)
        assert over(playing) is None

    def test_an_answer_that_makes_no_sense_at_all(self, room, playing):
        room._part = lambda _remote, _news: "x" * 200000
        room.become(PAUSED, 5)
        until(lambda: room.listens >= 2)
        del room._part
        room.become(PAUSED, 6)
        until(lambda: {"kind": "paused", "id": "abc", "pos": 6, "dur": 200} in playing.news)


class TestLeaving:
    def test_after_closing_nothing_is_heard_any_more(self, room, playing):
        playing.close()
        room.tell("onVolumeChanged", volume=1, muted="false")
        pump(0.3)
        assert playing.news == []
        assert room.remotes == 0
        playing.do("pause")
        pump(0.1)
        assert room.commands("pause") == []

    def test_somebody_who_changes_their_mind(self, room, remote):
        """Before YouTube has said hello."""
        room.takes = 0.3
        remote.open(TV)
        until(lambda: room.binds == 1)
        remote.close()
        until(lambda: room.heard == [("goodbye", {})])
        assert room.remotes == 0 and remote.news == []

    def test_the_last_wishes_still_reach_the_tv(self, room, playing):
        playing.do("stopVideo")
        playing.close()
        until(lambda: ("goodbye", {}) in room.heard)
        assert [name for name, _values in room.heard] == ["stopVideo", "setAutoplayMode", "goodbye"]

    def test_at_the_end_of_the_app_there_is_no_time(self, room, playing):
        """Nothing runs any more after that."""
        playing.leave()
        assert [name for name, _values in room.heard] == ["stopVideo", "setAutoplayMode", "goodbye"]
        playing.leave()
        assert len(room.heard) == 3

    def test_what_was_on_its_way_at_the_end(self, room, playing):
        """It may have arrived or not, so it is said again with its number."""
        playing.do("setVolume", volume=40, muted=False)
        until(lambda: room.commands("setVolume"))
        assert playing._visit._sent, "the answer hasn't been read yet"
        playing.leave()
        assert [name for name, _values in room.heard] == ["setVolume", "stopVideo", "setAutoplayMode", "goodbye"]

    def test_without_a_tv_there_is_nothing_to_leave(self, room, remote):
        remote.leave()
        remote.close()
        pump(0.1)
        assert room.heard == []

    def test_the_end_does_not_wait_for_long(self, room, playing, monkeypatch):
        monkeypatch.setattr(room, "post", lambda *_: time.sleep(20))
        begun = time.monotonic()
        playing.leave()
        assert time.monotonic() - begun < 3

    def test_the_same_tv_again(self, room, playing):
        playing.close()
        playing.open(TV)
        until(lambda: ON in playing.news)
        playing.do("pause")
        until(lambda: room.commands("pause"))
