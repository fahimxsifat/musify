"""Answers that take their time, against a server on this computer."""

import time

import gi
import pytest

gi.require_version("Soup", "3.0")
from gi.repository import GLib, Soup  # noqa: E402

from musify.listening import Listening  # noqa: E402

from tests.fake_ntfy import FakeNtfy  # noqa: E402


@pytest.fixture
def service():
    with FakeNtfy() as service:
        yield service


@pytest.fixture
def listen(service):
    """`listen()` begins to listen; `heard` and `over` are what it was told."""
    begun = []

    def listen(address=f"http://{service.name}/room/json", silent_at_most=5, **more):
        listening = Listening(Soup.Message.new("GET", address), lambda data: listening.heard.append(data), lambda status: listening.over.append(status), silent_at_most, **more)
        listening.heard, listening.over = [], []
        begun.append(listening)
        return listening
    yield listen
    for listening in begun:
        listening.stop()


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


def test_everything_is_heard_as_soon_as_it_is_said(service, listen):
    one = listen()
    until(lambda: one.heard and b'"open"' in one.heard[0])
    service.send(b"hello\n")
    until(lambda: one.heard[-1] == b"hello\n")
    pump(0.1)
    service.send(b"again\n")
    until(lambda: one.heard[-1] == b"again\n")
    assert one.over == []


def test_an_answer_that_ends(service, listen):
    one = listen()
    until(lambda: one.heard)
    service.hang_up()
    until(lambda: one.over)
    pump(0.1)
    assert one.over == [200]


def test_an_answer_that_is_a_refusal(service, listen):
    service.open = False
    one = listen()
    until(lambda: one.over)
    assert (one.heard, one.over) == ([], [503])


def test_without_an_answer(listen):
    one = listen("http://127.0.0.1:9/room/json")
    until(lambda: one.over)
    assert (one.heard, one.over) == ([], [0])


def test_who_says_nothing_for_too_long_is_not_there_any_more(service, listen):
    """The connection itself often doesn't notice, for example when the router has forgotten it."""
    one = listen(silent_at_most=0.5)
    until(lambda: one.heard)
    begun = time.monotonic()
    until(lambda: one.over)
    assert 0.3 < time.monotonic() - begun < 1.5
    until(lambda: service.listeners == 0)


def test_who_never_answers_is_not_there_either(listen):
    with __import__("socket").create_server(("127.0.0.1", 0)) as silent:
        one = listen(f"http://127.0.0.1:{silent.getsockname()[1]}/", silent_at_most=0.5)
        until(lambda: one.over, seconds=3)
        assert one.over == [0]


def test_every_word_is_a_sign_of_life(service, listen):
    one = listen(silent_at_most=0.6)
    for _ in range(6):
        pump(0.25)
        service.send(b"\n")
    assert one.over == []


def test_after_stopping_nothing_is_heard(service, listen):
    one = listen(silent_at_most=0.4)
    until(lambda: one.heard)
    one.stop()
    said = len(one.heard)
    service.send(b"hello?\n")
    until(lambda: service.listeners == 0)
    pump(0.6)
    assert (len(one.heard), one.over) == (said, [])
    one.stop()


def test_somebody_who_stops_while_listening(service, listen):
    """What was heard may be the reason for it."""
    one = listen()
    until(lambda: one.heard)
    hear = one.heard

    class Ear(list):
        def append(self, data):
            super().append(data)
            one.stop()
    one.heard = Ear(hear)
    service.send(b"stop\n")
    until(lambda: one.heard[-1] == b"stop\n")
    service.send(b"more\n")
    until(lambda: service.listeners == 0)
    assert one.heard[-1] == b"stop\n" and one.over == []


def test_several_may_share_their_connections(service, listen):
    session = Soup.Session(user_agent="Musify/9")
    one, two = listen(session=session), listen(session=session)
    until(lambda: one.heard and two.heard)
    one.stop()
    until(lambda: service.listeners == 1)
    service.send(b"hello\n")
    until(lambda: two.heard[-1] == b"hello\n")
    assert service.agent == "Musify/9"


def test_who_listens_says_which_program_it_is(service, listen):
    one = listen()
    until(lambda: one.heard)
    assert service.agent.startswith("Musify/")
