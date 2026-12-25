"""TVs in the home network are found, and YouTube opens on them, against stand-ins for the TVs."""

import json
import struct
import time

import pytest

from musify import nearby
from musify.lounge import Lounge, TvError
from musify.nearby import Nearby

from tests.home_network import CastTv, DialTv, HomeNetwork
from tests.living_room import LivingRoom

DIAL, CAST = "dial:0d1a1000-0000-4000-8000-000000000001", "cast:0ca50000000000000000000000000001"
TV = {"id": "screen-1", "name": "Living room TV"}


@pytest.fixture
def room():
    room = LivingRoom()
    room.on = False
    yield room
    room.close()


@pytest.fixture
def home():
    home = HomeNetwork()
    yield home
    home.close()


@pytest.fixture
def near(room, home, monkeypatch):
    monkeypatch.setattr(nearby, "ASKS_AT", (0, 0.1))
    monkeypatch.setattr(nearby, "LOOKS_FOR", 0.5)
    monkeypatch.setattr(nearby, "ANSWERS_WITHIN", 0.6)
    monkeypatch.setattr(nearby, "PAUSES", (0.05, 0.1, 0.1, 0.2))
    monkeypatch.setattr(nearby, "OPENS_WITHIN", 1)
    monkeypatch.setattr(nearby, "ASKS_AGAIN", 0.1)
    near = Nearby(Lounge("me", room.address), home.dial, home.cast)
    near.told = []
    near.tell = lambda found: near.told.append((time.monotonic(), found))
    return near


def tv(*devices, name="Living room TV", **more):
    return {"devices": list(devices), "name": name, "id": None, **more}


class TestLooking:
    def test_a_tv_is_found(self, near, room, home):
        found = home.add(DialTv(room))
        assert near.look() == [tv(DIAL)]
        assert [(what, where) for what, where, *_ in found.asked] == [("GET", "/dd.xml"), ("GET", "/apps/YouTube")]
        question = next(question for question in home.asked if question.startswith(b"M-SEARCH"))
        assert b'\r\nMAN: "ssdp:discover"\r\n' in question and question.endswith(b"\r\n\r\n")

    def test_some_say_which_screen_they_are(self, near, room, home):
        home.add(DialTv(room)).says_id = True
        assert near.look() == [tv(DIAL, id="screen-1")]

    def test_a_tv_with_google_cast_is_found(self, near, room, home):
        home.add(CastTv(room, name="Küche – “oben”"))
        assert near.look() == [tv(CAST, name="Küche – “oben”")]

    def test_who_can_be_opened_in_both_ways_is_one_tv(self, near, room, home):
        home.add(DialTv(room, name="[LG] webOS TV", host="127.0.0.4"))
        home.add(CastTv(room, name="Living room", host="127.0.0.4"))
        assert near.look() == [tv(DIAL, CAST, name="[LG] webOS TV")]

    def test_several_have_the_order_of_their_names(self, near, room, home):
        home.add(DialTv(room, name="kitchen", number="k", host="127.0.0.5"))
        home.add(DialTv(room, name="Attic", number="a", host="127.0.0.6"))
        home.add(CastTv(room, name="Bedroom"))
        assert [found["name"] for found in near.look()] == ["Attic", "Bedroom", "kitchen"]

    def test_loudspeakers_and_tvs_without_youtube_are_left_out(self, near, room, home):
        home.add(CastTv(room, can=4))
        home.add(DialTv(room)).state = None
        home.add(DialTv(room, number="2", host="127.0.0.5")).state = "installable=https://example.com/youtube"
        assert near.look() == []

    def test_one_that_does_not_say_what_it_can_may_be_a_tv(self, near, room, home):
        home.add(CastTv(room, can=None))
        assert near.look() == [tv(CAST)]

    def test_everybody_is_told_of_as_soon_as_possible(self, near, room, home):
        home.add(DialTv(room))
        near.look()
        end = time.monotonic()
        when, found = near.told[0]
        assert found == [tv(DIAL)] and end - when > 0.25

    def test_nobody_is_there(self, near):
        begun = time.monotonic()
        assert near.look() == [] and near.told == []
        assert 0.4 < time.monotonic() - begun < 1

    def test_one_that_was_switched_off_is_gone_the_next_time(self, near, room, home):
        home.add(DialTv(room)).there = True
        assert near.look() == [tv(DIAL)]
        home.tvs[0].there = False
        assert near.look() == []

    def test_one_that_hangs_holds_nobody_up_for_long(self, near, room, home):
        home.add(DialTv(room)).hangs = True
        home.add(CastTv(room))
        begun = time.monotonic()
        assert near.look() == [tv(CAST)]
        assert time.monotonic() - begun < 1.5

    def test_nobody_can_send_musify_somewhere_else(self, near, room, home):
        """A device may only speak for itself. Otherwise it could make Musify ask the router for something, for example."""
        innocent = DialTv(room, number="2", host="127.0.0.5")
        try:
            home.add(DialTv(room)).elsewhere = innocent.address
            assert near.look() == [] and innocent.asked == []
            liar = home.add(DialTv(room, number="3", host="127.0.0.6"))
            liar.address, there = innocent.address, liar.address
            liar.elsewhere = there
            assert near.look() == [] and innocent.asked == []
            assert [where for _, where, *_ in liar.asked] == ["/dd.xml"]
        finally:
            innocent.close()

    @pytest.mark.parametrize("noise", [
        b"", b"\0", b"\xff" * 700, b"HTTP/1.1 200 OK\r\n\r\n", b"HTTP/1.1 200 OK\r\nLOCATION: http://127.0.0.9:x/\r\nST: dial-multiscreen\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nLOCATION: http://[::1/dd.xml\r\n\r\n", b"HTTP/1.1 200 OK\r\nLOCATION: file:///etc/passwd\r\n\r\n",
        struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0) + b"\xc0\x0c" + b"\0" * 10,  # a name that points to itself
        struct.pack("!HHHHHH", 0, 0x8400, 0, 60000, 0, 0) + b"\0\0\x10\0\1\0\0\0\0\xff\xff",
    ])
    def test_nonsense_is_ignored(self, near, room, home, noise):
        home.noise.append(noise)
        home.add(DialTv(room))
        home.add(CastTv(room))
        assert near.look() == [tv(DIAL), tv(CAST)]

    @pytest.mark.parametrize("name", ["<no end", "&unknown;", "x" * 400000])
    def test_a_description_that_makes_no_sense(self, near, room, home, name):
        home.add(DialTv(room, name=name))
        assert near.look() == []

    def test_one_without_a_name(self, near, room, home):
        home.add(DialTv(room, name=" "))
        assert near.look() == [tv(DIAL, name="TV")]


class TestOpening:
    def test_youtube_opens(self, near, room, home):
        television = home.add(DialTv(room))
        television.takes = 0.15
        near.look()
        television.asked.clear()
        assert near.open([DIAL]) == TV
        what, where, headers, body = television.asked[0]
        assert (what, where) == ("POST", "/apps/YouTube") and room.on
        assert body.startswith("pairingCode=") and len(room.code) == 36
        assert "Origin" not in headers and headers["Content-Type"].startswith("text/plain")

    def test_its_own_name_is_better_than_the_one_of_the_app(self, near, room, home):
        room.name = "YouTube on TV"
        home.add(DialTv(room, name="Attic"))
        near.look()
        assert near.open([DIAL]) == {"id": "screen-1", "name": "Attic"}

    def test_one_that_was_not_looked_for_yet(self, near, room, home, monkeypatch):
        """It is opened as soon as it has answered."""
        monkeypatch.setattr(nearby, "LOOKS_FOR", 5)
        home.add(DialTv(room, host="127.0.0.4"))
        home.add(CastTv(room, host="127.0.0.4"))
        home.add(CastTv(room, name="Attic", number="2"))
        begun = time.monotonic()
        assert near.open([DIAL, CAST]) == TV
        assert time.monotonic() - begun < 2.5
        assert home.tvs[0].asked[-1][0] == "POST" and not home.tvs[1].heard, "the first way comes first"

    def test_one_way_to_it_is_gone(self, near, room, home):
        home.add(DialTv(room))
        assert near.open(["cast:unknown", DIAL]) == TV

    def test_the_others_are_not_forgotten_meanwhile(self, near, room, home):
        home.add(CastTv(room, name="Attic", number="2"))
        near.look()
        home.tvs[0].there = False
        home.add(DialTv(room))
        near.open([DIAL])
        home.tvs[1].there = False
        assert near.open(["cast:2"])["name"] == "Attic"

    def test_one_that_says_who_it_is(self, near, room, home):
        """Then nothing has to be waited for. It is asked to open YouTube all the same, because that may be in the background."""
        television = home.add(DialTv(room))
        television.says_id = room.on = True
        television.takes = 30
        begun = time.monotonic()
        near.look()
        assert near.open([DIAL]) == TV
        assert time.monotonic() - begun < 1.5
        assert television.asked[2][0] == "POST"

    def test_it_is_not_there(self, near):
        with pytest.raises(TvError, match="Can't find that TV in your network. Is it switched on?"):
            near.open([DIAL])

    @pytest.mark.parametrize("status", [403, 404, 503])
    def test_it_does_not_want_to(self, near, room, home, status):
        home.add(DialTv(room)).opens = status
        with pytest.raises(TvError, match="“Living room TV” doesn't open YouTube. Open it there yourself, and try again."):
            near.open([DIAL])

    def test_it_opens_but_nothing_comes(self, near, room, home):
        home.add(DialTv(room)).takes = 30
        with pytest.raises(TvError, match="“Living room TV” doesn't open YouTube"):
            near.open([DIAL])

    def test_without_the_internet(self, near, room, home):
        home.add(DialTv(room))
        room.reachable = False
        with pytest.raises(TvError, match="Can't reach YouTube. Check your internet connection."):
            near.open([DIAL])

    def test_youtube_opens_with_google_cast(self, near, room, home):
        television = home.add(CastTv(room))
        television.shy = 1
        near.look()
        assert near.open([CAST]) == TV
        assert room.on and television.app == CastTv.YOUTUBE
        kinds = [(whom, said["type"]) for whom, _, said in television.heard if said["type"] != "PONG"]
        assert kinds == [("receiver-0", "CONNECT"), ("receiver-0", "GET_STATUS"), ("receiver-0", "LAUNCH"), ("pid-233637DE", "CONNECT"),
                         ("pid-233637DE", "getMdxSessionStatus"), ("pid-233637DE", "getMdxSessionStatus")]
        assert ("receiver-0", "urn:x-cast:com.google.cast.tp.heartbeat", {"type": "PONG"}) in television.heard

    def test_when_youtube_is_open_nothing_is_opened(self, near, room, home):
        television = home.add(CastTv(room))
        television.app = CastTv.YOUTUBE
        assert near.open([CAST]) == TV
        assert "LAUNCH" not in [said["type"] for *_, said in television.heard]

    def test_google_cast_does_not_want_to(self, near, room, home):
        home.add(CastTv(room)).refuses = "NOT_ALLOWED"
        with pytest.raises(TvError, match="“Living room TV” doesn't open YouTube"):
            near.open([CAST])

    def test_google_cast_never_says_which_screen_it_is(self, near, room, home):
        home.add(CastTv(room)).shy = 1000
        begun = time.monotonic()
        with pytest.raises(TvError, match="“Living room TV” doesn't open YouTube"):
            near.open([CAST])
        assert time.monotonic() - begun < 3

    def test_what_does_not_work_in_one_way_may_in_the_other(self, near, room, home):
        home.add(DialTv(room, host="127.0.0.4")).opens = 403
        cast = home.add(CastTv(room, host="127.0.0.4"))
        assert near.open([DIAL, CAST]) == TV
        assert cast.app == CastTv.YOUTUBE

    def test_a_long_name_in_the_messages(self, near, room, home):
        """Sizes above 127 take two bytes."""
        room.screen = "s" * 300
        room.token = "t"
        home.add(CastTv(room))
        assert near.open([CAST]) == {"id": "s" * 300, "name": "Living room TV"}
        assert json.dumps(near.look()[0]["devices"]) == f'["{CAST}"]'
