"""Messages from the interface: who may send them and what comes back."""

import json
import threading

import pytest

from musify.api import ApiError
from musify.bridge import Bridge


class Desk:
    """Runs work at once and collects the replies."""

    queue = staticmethod(lambda name, args: "library" if name == "like" else None)

    def __init__(self):
        self.done, self.asked = [], []
        self.bridge = Bridge("secret", self, {"title": lambda *a: self.asked.append(a), "sum": lambda a, b: a + b},
                             run=lambda work, queue: work())

    def call(self, name, args):
        if name == "bad":
            raise ApiError("Not like that")
        if name == "bug":
            raise ZeroDivisionError("oops")
        return {"name": name, "args": args}

    def send(self, message, **changes):
        answers = []
        text = message if isinstance(message, str) else json.dumps({"key": "secret", **message, **changes})
        self.bridge.receive(text, lambda ok, value: answers.append((ok, json.loads(value) if ok else value)))
        assert len(answers) == 1, "every message gets exactly one answer"
        return answers[0]


@pytest.fixture
def desk():
    return Desk()


def test_calls_reach_the_api_and_come_back(desk):
    assert desk.send({"call": "search", "args": ["é"]}) == (True, {"name": "search", "args": ["é"]})


def test_window_commands_are_separate_from_api_calls(desk):
    assert desk.send({"do": "title", "args": ["Song"]}) == (True, None)
    assert desk.asked == [("Song",)]
    assert desk.send({"do": "sum", "args": [1, 2]}) == (True, 3)


def test_messages_without_the_key_are_refused(desk):
    """YouTube's frame can see the same message port; it must not be able to use it."""
    for key in ("", "wrong", None, 5):
        ok, problem = desk.send({"do": "title", "args": ["Hacked"]}, key=key)
        assert not ok
    assert desk.asked == []


def test_nonsense_is_refused_without_crashing(desk):
    for text in ("", "null", "[]", "{", '{"key":"secret"}', '{"key":"secret","do":"nothing","args":[]}',
                 '{"key":"secret","do":"title","args":5}', '{"key":"secret","call":"x"}'):
        ok, _ = desk.send(text)
        assert not ok, text


def test_problems_come_back_in_words_the_listener_can_read(desk):
    assert desk.send({"call": "bad", "args": []}) == (False, "Not like that")


def test_a_bug_is_reported_without_its_details(desk, capsys):
    ok, problem = desk.send({"call": "bug", "args": []})
    assert not ok and "oops" not in problem
    assert "ZeroDivisionError" in capsys.readouterr().err


def test_a_failing_window_command_is_an_answer_too(desk):
    ok, _ = desk.send({"do": "sum", "args": [1]})
    assert not ok


def test_api_calls_leave_the_main_thread():
    threads = []

    class Api:
        queue = staticmethod(lambda name, args: args[0] if args else None)

        def call(self, name, args):
            threads.append(threading.current_thread())

    work = []
    bridge = Bridge("k", Api(), {}, run=lambda *asked: work.append(asked))
    for args in ([], ["library"]):
        bridge.receive(json.dumps({"key": "k", "call": "like", "args": args}), lambda ok, value: None)
    assert threads == []
    assert [queue for _, queue in work] == [None, "library"], "what changes the library waits for the change before it"
    worker = threading.Thread(target=work[0][0])
    worker.start()
    worker.join()
    assert threads == [worker]
