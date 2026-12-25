"""How the catalogue connection behaves when the network or the site misbehaves."""

import pytest
import requests

from musify.ytmusic import CatalogueError, HttpTransport, SignedOut


class Answer:
    def __init__(self, status=200, data=None):
        self.status_code = status
        self._data = data

    def json(self):
        if self._data is None:
            raise ValueError("not json")
        return self._data


class ScriptedSession:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def post(self, url, **options):
        self.sent.append((url, options))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def connect(*answers):
    transport = HttpTransport("GB", session=ScriptedSession(*answers), pause=0)
    return transport, transport.session


def test_sends_the_chosen_country():
    transport, session = connect(Answer(data={"ok": 1}), Answer(data={"ok": 1}))
    transport("browse", {"browseId": "x"})
    assert session.sent[0][1]["json"]["context"]["client"]["gl"] == "GB"
    transport.region = ""  # then YouTube Music goes by where the listener is
    transport("browse", {"browseId": "x"})
    assert "gl" not in session.sent[1][1]["json"]["context"]["client"]


def asked(session):
    """In which language, and what for."""
    return [(options["json"]["context"]["client"]["hl"], options["headers"]["Accept-Language"], address.rsplit("/", 1)[1]) for address, options in session.sent]


@pytest.mark.parametrize("language, code, accepted", [("en", "en", "en-US,en;q=0.9"), ("pl", "pl", "pl,en;q=0.5"), ("he", "iw", "he,en;q=0.5"), ("zh", "zh-CN", "zh,en;q=0.5"), ("zh-HK", "zh-HK", "zh-HK,en;q=0.5")])
def test_asks_in_the_language_of_the_listener(language, code, accepted):
    transport, session = connect(Answer(data={"ok": 1}))
    transport.language = language
    transport("browse", {"browseId": "x"})
    assert asked(session) == [(code, accepted, "browse")]


def test_names_can_be_asked_for_in_english():
    transport, session = connect(*[Answer(data={"ok": 1})] * 3)
    transport.language = "ja"
    english = transport.in_english()
    english("search", {"query": "x"})
    english("search", {}, "more")
    transport("search", {"query": "x"})
    assert [language for language, _, _ in asked(session)] == ["en", "en", "ja"]
    assert [options["json"]["context"]["client"]["gl"] for _, options in session.sent] == ["GB"] * 3


def test_the_page_about_a_video_is_read_in_english():
    """Musify knows its words. What people have written there is only shown."""
    transport, session = connect(*[Answer(data={"ok": 1})] * 2)
    transport.language = "pt"
    transport("watch", {"videoId": "x"})
    transport("watch", {}, "comments")
    assert [language for language, _, _ in asked(session)] == ["en", "pt"]


def test_a_busy_site_is_asked_again():
    transport, session = connect(Answer(503), Answer(data={"ok": 1}))
    assert transport("browse", {}) == {"ok": 1}
    assert len(session.sent) == 2


def test_a_dropped_connection_is_tried_again():
    transport, _ = connect(requests.ConnectionError("reset"), Answer(data={"ok": 1}))
    assert transport("browse", {}) == {"ok": 1}


def test_gives_up_after_three_tries_with_a_readable_message():
    transport, session = connect(*[requests.ConnectionError("down")] * 5)
    with pytest.raises(CatalogueError, match="Can't reach YouTube Music"):
        transport("browse", {})
    assert len(session.sent) == 3


def test_a_refused_request_is_not_repeated():
    transport, session = connect(Answer(400), Answer(data={"ok": 1}))
    with pytest.raises(CatalogueError, match="400"):
        transport("browse", {})
    assert len(session.sent) == 1


def test_a_block_is_explained():
    transport, session = connect(Answer(403), Answer(data={"ok": 1}))
    with pytest.raises(CatalogueError, match="a few minutes"):
        transport("browse", {})
    assert len(session.sent) == 1, "asking again right away would only make it worse"


def test_an_unreadable_answer_is_reported():
    transport, _ = connect(Answer(200, None))
    with pytest.raises(CatalogueError, match="unreadable"):
        transport("browse", {})


def test_the_visitor_token_is_kept_for_following_pages():
    transport, session = connect(
        Answer(data={"responseContext": {"visitorData": "abc"}}), Answer(data={"ok": 1}))
    transport("browse", {})
    transport("browse", {}, "token")
    assert session.sent[1][1]["json"]["context"]["client"]["visitorData"] == "abc"
    assert session.sent[1][1]["params"]["ctoken"] == "token"


def test_youtube_itself_is_asked_about_a_video():
    transport, session = connect(Answer(data={"ok": 1, "responseContext": {"visitorData": "not for the music pages"}}), Answer(data={"ok": 2}))
    assert transport("watch", {"videoId": "x"}) == {"ok": 1, "responseContext": {"visitorData": "not for the music pages"}}
    transport("watch", {}, "what follows")
    [(address, asked), (_, further)] = session.sent
    assert address == "https://www.youtube.com/youtubei/v1/next" and asked["json"]["videoId"] == "x"
    assert asked["json"]["context"]["client"]["clientName"] == "WEB" and asked["json"]["context"]["client"]["gl"] == "GB"
    assert asked["headers"] == {"Origin": "https://www.youtube.com", "Referer": "https://www.youtube.com/", "Accept-Language": "en-US,en;q=0.9"}
    assert further["json"]["continuation"] == "what follows"
    assert transport.visitor is None


# ---- with an account


class Listener:
    """Stands in for the account: `signatures` are what it can show, one after the other."""

    def __init__(self, *signatures):
        self.signatures, self.refused = list(signatures), []

    def signature(self):
        return self.signatures[0] if self.signatures else None

    def refuse(self, signature):
        self.refused.append(signature)
        if signature in self.signatures:
            self.signatures.remove(signature)


def answer_for(listener, **more):
    return Answer(data={"responseContext": {"serviceTrackingParams": [
        {"service": "CSI", "params": [{"key": "c", "value": "WEB_REMIX"}]},
        {"service": "GFEEDBACK", "params": [{"key": "logged_in", "value": "1" if listener else "0"}]}]}, **more})


def with_account(account, *answers):
    transport, session = connect(*answers)
    transport.account = account
    return transport, session


def shown(session):
    """The signature that each request came with."""
    return [(options["headers"] or {}).get("Authorization") for _, options in session.sent]


FIRST, SECOND = {"Authorization": "first", "Cookie": "a=1"}, {"Authorization": "second", "Cookie": "a=2"}


def test_a_visitor_shows_nothing():
    transport, session = connect(Answer(data={"ok": 1}))
    transport("browse", {})
    assert shown(session) == [None]


def test_the_account_is_shown_to_youtube_music_only():
    transport, session = with_account(Listener(FIRST), answer_for(True, ok=1), Answer(data={"ok": 2}))
    assert transport("browse", {}, "further")["ok"] == 1
    assert transport("watch", {})["ok"] == 2
    assert shown(session) == ["first", None]
    assert "Cookie" not in session.sent[1][1]["headers"]


def test_an_account_that_was_signed_out_meanwhile_is_looked_up_again():
    account = Listener(FIRST, SECOND)
    transport, session = with_account(account, answer_for(False), answer_for(True, ok=1))
    assert transport("browse", {})["ok"] == 1
    assert shown(session) == ["first", "second"] and account.refused == [FIRST]


@pytest.mark.parametrize("refusal", [answer_for(False), Answer(401)], ids=["as a visitor", "with an error"])
def test_without_a_valid_account_the_listener_is_a_visitor(refusal):
    account = Listener(FIRST)
    transport, session = with_account(account, refusal, answer_for(False, ok=1))
    assert transport("browse", {})["ok"] == 1
    assert shown(session) == ["first", None] and account.refused == [FIRST]


def test_it_does_not_go_on_for_ever():
    account = Listener(*[{"Authorization": str(number)} for number in range(9)])
    transport, session = with_account(account, *[answer_for(False)] * 9)
    transport("browse", {})
    assert shown(session) == ["0", "1", None]


def test_what_belongs_to_the_listener_is_never_asked_for_as_a_visitor():
    """The page of a library looks empty to a visitor. Nobody may think that it is."""
    transport, session = with_account(Listener(FIRST), answer_for(False), answer_for(False))
    with pytest.raises(SignedOut):
        transport.as_listener("browse", {})
    assert shown(session) == ["first"]
    with pytest.raises(SignedOut):
        transport.as_listener("browse", {})
    assert len(session.sent) == 1
    transport, session = connect()
    with pytest.raises(SignedOut):
        transport.as_listener("browse", {})


def test_an_answer_that_does_not_say_for_whom_it_is_counts():
    transport, session = with_account(Listener(FIRST), Answer(data={"ok": 1}))
    assert transport.as_listener("browse", {}) == {"ok": 1}


def test_being_signed_out_is_no_reason_to_think_the_site_is_down():
    assert issubclass(SignedOut, CatalogueError)
