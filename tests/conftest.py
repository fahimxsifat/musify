import inspect
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIXTURES = pathlib.Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def dictionary(tmp_path, monkeypatch):
    """Puts a small dictionary in the place of a real one, and speaks its language until the end of the test."""
    from musify import words
    folder = tmp_path / "languages"
    folder.mkdir()
    monkeypatch.setattr(words, "FOLDER", folder)

    def write(code, entries):
        (folder / f"{code}.json").write_text(json.dumps(entries), encoding="utf-8")
        words.speak(code)
    yield write
    words.speak("en")


class FakeTransport:
    """Answers catalogue calls from recorded or made-up pages and remembers what was asked. What only somebody with an account
    can ask goes to `music`."""

    language = "en"  # of the answers
    abroad = None  # another one, for when they are in another language

    def __init__(self, answers):
        from tests.fake_music import FakeMusic

        from musify.ytmusic import HttpTransport
        self.answers = answers
        self.calls = []
        self.music = FakeMusic()
        self._signed = HttpTransport(session=self.music, pause=0)
        self.as_listener, self.as_somebody = self._signed.as_listener, self._signed.as_somebody

    @property
    def account(self):
        return self._signed.account

    @account.setter
    def account(self, account):
        self._signed.account = account

    def in_english(self):
        return self.abroad

    def __call__(self, endpoint, body, continuation=None):
        self.calls.append((endpoint, body, continuation))
        for match, answer in self.answers:
            if match(endpoint, body, continuation):
                if not callable(answer):
                    return fixture(answer)
                return answer(body, continuation) if inspect.signature(answer).parameters else answer()
        raise AssertionError(f"unexpected call {endpoint} {body} {continuation}")


class FakeWeb:
    """Stands in for the servers of Last.fm and ListenBrainz. `answers` holds what they say next: (status, body), or an exception."""

    def __init__(self):
        self.asked, self.answers, self.usual = [], [], (200, {"status": "ok"})

    def __call__(self, method, address, **more):
        self.asked.append((method, address, more))
        answer = self.answers.pop(0) if self.answers else self.usual
        if isinstance(answer, Exception):
            raise answer
        return answer

    def sent(self):
        return [more["json"] if "json" in more else more.get("data") for _method, _address, more in self.asked]


@pytest.fixture
def web():
    return FakeWeb()


@pytest.fixture
def transport():
    return FakeTransport
