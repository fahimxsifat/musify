"""The way to those who listen along, against a stand-in for the message service on this computer."""

import json
import time

import pytest
from gi.repository import GLib

from musify import relay as relays
from musify.relay import Relay, RelayError, address

from tests.fake_ntfy import FakeNtfy

ROOM = "0123456789abcdef0123456789abcdef"
ON, OFF = {"on": True}, {"on": False}


@pytest.fixture
def service():
    with FakeNtfy() as service:
        yield service


@pytest.fixture
def relay(service, monkeypatch):
    monkeypatch.setattr(relays, "PAUSES", (0.1, 0.2, 0.4))
    relay = Relay()
    relay.heard = []
    relay.tell = relay.heard.append
    yield relay
    relay.close()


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


def test_what_is_said_in_the_room_is_heard(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    said = relay.say(service.name, ROOM, "Grüße 🎵")
    assert abs(said - time.time()) < 2
    relay.say(service.name, "f" * 32, "for others")
    relay.say(service.name, ROOM, "and more")
    until(lambda: len(relay.heard) == 3)
    pump(0.2)
    assert relay.heard == [ON, {"text": "Grüße 🎵"}, {"text": "and more"}]


def test_nothing_is_kept_there(service, relay):
    relay.say(service.name, ROOM, "hello")
    (room, _text, headers), = service.passed
    assert room == ROOM
    assert (headers["Cache"], headers["Firebase"]) == ("no", "no")
    assert headers["User-Agent"].startswith("Musify/")


def test_who_listens_says_which_program_it_is(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    assert service.agent.startswith("Musify/")


def test_a_connection_that_ends_is_made_again(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    service.hang_up()
    until(lambda: relay.heard == [ON, OFF, ON])
    relay.say(service.name, ROOM, "still there")
    until(lambda: relay.heard[-1] == {"text": "still there"})


def test_a_service_that_is_gone_is_tried_less_and_less_often(service, relay):
    service.open = False
    relay.open(service.name, ROOM, "will")
    until(lambda: len(service.visits) == 5)
    waited = [later - earlier for earlier, later in zip(service.visits, service.visits[1:])]
    assert waited == pytest.approx([0.1, 0.2, 0.4, 0.4], abs=0.09)
    assert relay.heard == [], "it was never there"
    service.open = True
    until(lambda: relay.heard == [ON])
    service.hang_up()
    until(lambda: len(relay.heard) == 3)
    assert service.visits[-1] - service.visits[-2] < 0.4, "and it begins anew"


def test_a_connection_that_says_nothing_is_not_trusted(service, relay, monkeypatch):
    monkeypatch.setattr(relays, "SILENT_AT_MOST", 1)
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    until(lambda: relay.heard == [ON, OFF, ON])


def test_when_the_network_changes_nobody_waits(service, relay, monkeypatch):
    monkeypatch.setattr(relays, "PAUSES", (60,))
    service.open = False
    relay.open(service.name, ROOM, "will")
    until(lambda: len(service.visits) == 1)
    pump(0.2)
    service.open = True
    relay.again()
    until(lambda: relay.heard == [ON])
    relay.again()
    until(lambda: relay.heard == [ON, OFF, ON])
    until(lambda: service.listeners == 1)


def test_after_closing_nothing_is_heard(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    relay.close()
    until(lambda: service.listeners == 0)
    relay.say(service.name, ROOM, "hello?")
    pump(0.5)
    assert relay.heard == [ON]
    assert len(service.visits) == 1
    relay.again()
    pump(0.3)
    assert len(service.visits) == 1


def test_the_same_room_again_keeps_the_connection(service, relay):
    relay.open(service.name, ROOM, "will")
    relay.open(service.name, ROOM, "will 2")
    until(lambda: relay.heard == [ON])
    relay.open(service.name, ROOM, "will 3")
    assert relay.heard == [ON, ON]
    pump(0.3)
    assert len(service.visits) == 1
    relay.open(service.name, "e" * 32, "will")
    until(lambda: relay.heard == [ON, ON, ON])
    until(lambda: service.listeners == 1)


def test_the_last_will(service, relay):
    relay.leave()
    assert service.passed == []
    relay.open(service.name, ROOM, "will")
    relay.open(service.name, ROOM, "goodbye")
    until(lambda: ON in relay.heard)
    relay.leave()
    assert [(room, text) for room, text, _headers in service.passed] == [(ROOM, "goodbye")]
    until(lambda: service.listeners == 0)
    relay.leave()
    assert len(service.passed) == 1


def test_a_will_that_reaches_nobody_holds_nothing_up(relay, monkeypatch):
    monkeypatch.setattr(relays, "address", lambda _server: "http://127.0.0.1:9")
    relay.open("ntfy.sh", ROOM, "goodbye")
    begun = time.monotonic()
    relay.leave()
    assert time.monotonic() - begun < 3


@pytest.mark.parametrize("answer, said", [
    ((429, '{"code":42908,"error":"limit reached: daily message quota reached"}'), "passes on no more messages from you today. The preferences have a place for another service"),
    ((429, '{"code":42901,"error":"limit reached: too many requests"}'), "is busy"),
    ((500, "oh no"), "Check your internet connection"),
    ((200, "<html>welcome</html>"), "Check your internet connection"),
])
def test_what_goes_wrong_is_told_in_words(service, relay, answer, said):
    service.answer = answer
    with pytest.raises(RelayError, match="didn't reach the others") as problem:
        relay.say(service.name, ROOM, "hello")
    assert said in str(problem.value)


def test_without_a_service(relay, monkeypatch):
    monkeypatch.setattr(relays, "address", lambda _server: "http://127.0.0.1:9")
    with pytest.raises(RelayError, match="Check your internet connection"):
        relay.say("ntfy.sh", ROOM, "hello")


def test_nonsense_is_left_out(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    for line in (b"nonsense\n", b"\n", b"[]\n", b"\xff\xfe\n", b'{"event": "message"}\n', b'{"event": "message", "message": 5}\n', b'{"event": "keepalive"}\n'):
        service.send(line)
    service.send(json.dumps({"event": "message", "message": "hi"}).encode()[:9])
    service.send(json.dumps({"event": "message", "message": "hi"}).encode()[9:] + b"\n")
    until(lambda: relay.heard == [ON, {"text": "hi"}])


def test_nobody_can_fill_the_memory(service, relay):
    relay.open(service.name, ROOM, "will")
    until(lambda: relay.heard == [ON])
    for _ in range(40):
        service.send(b"x" * 8192)
    until(lambda: relay.heard == [ON, OFF, ON])


@pytest.mark.parametrize("server, expected", [
    ("ntfy.sh", "https://ntfy.sh"), ("notes.example.org:8443", "https://notes.example.org:8443"), ("172.15.0.1", "https://172.15.0.1"), ("10.example.org", "https://10.example.org"),
    ("192.168.1.5:8080", "http://192.168.1.5:8080"), ("10.0.0.7", "http://10.0.0.7"), ("172.16.3.4:80", "http://172.16.3.4:80"), ("localhost:8000", "http://localhost:8000"),
    ("musicbox:8080", "http://musicbox:8080"), ("box.local", "http://box.local"), ("127.0.0.1:99", "http://127.0.0.1:99"),
])
def test_at_home_nothing_has_certificates(server, expected):
    assert address(server) == expected


@pytest.mark.parametrize("server", ["", "a b", "example.org/path", "user@example.org", "-x.org", "ex..org", "x" * 300, 'a"b', "example.org:99999", "example.org:"])
def test_not_everything_is_a_server(server):
    with pytest.raises(RelayError):
        address(server)
