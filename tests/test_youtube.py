# SPDX-License-Identifier: MIT
"""The listener's account at YouTube Music. Nothing here goes to the internet: `fake_music.py` answers."""

import stat

import pytest
from tests.fake_music import NOW, Browser, Channel, FakeMusic, cookie

from musify.firefox import SignIn
from musify.library import Library
from musify.listens import AccountError
from musify.youtube import Account
from musify.ytmusic import CatalogueError, HttpTransport, SignedOut


@pytest.fixture
def music():
    return FakeMusic()


@pytest.fixture
def browser():
    return Browser()


@pytest.fixture
def transport(music):
    return HttpTransport(session=music, pause=0)


@pytest.fixture
def library(tmp_path):
    kept = Library(tmp_path / "library.db")
    yield kept
    kept.close()


@pytest.fixture
def begin(tmp_path, library, transport, browser):
    """Musify starts."""
    def begin():
        account = Account(library, transport, tmp_path / "data" / "youtube.json", look=browser, clock=lambda: NOW)
        account.changes = []
        account.on_change = lambda: account.changes.append(account.about() and account.about()["out"])
        account.wake()
        return account
    return begin


@pytest.fixture
def account(begin):
    return begin()


@pytest.fixture
def connected(account):
    account.use_browser()
    account.changes.clear()
    return account


def who_asks(transport, music):
    transport("browse", {"browseId": "VLnothing"})
    return music.asked[-1][2]


# ---- connecting


def test_at_first_everybody_is_a_visitor(account, transport, music):
    assert account.about() is None and account.signature() is None and account.cookies() == []
    assert who_asks(transport, music) is None


def test_the_account_of_the_browser(account, transport, music):
    account.use_browser()
    assert account.about() == {"id": "111", "name": "Ann Example", "handle": "@ann", "picture": "https://yt3.ggpht.com/ann=s108-c", "browser": "Firefox", "out": None}
    assert who_asks(transport, music) == "Ann Example"
    assert account.changes == [None]


def test_what_is_shown(connected):
    assert connected.signature() == {
        "Authorization": "SAPISIDHASH 1700000000_981cf7d0163788335605655ffb5a55c8767a8861", "X-Origin": "https://music.youtube.com",
        "X-Goog-AuthUser": "0", "Cookie": "SAPISID=proof/1; SID=sid"}


def test_only_what_belongs_to_the_music_site_is_shown(account, browser, monkeypatch):
    jar = [cookie("SAPISID", "proof/1"), cookie("A", "1", domain="music.youtube.com"), cookie("B", "2", domain="www.youtube.com"),
           cookie("C", "3", domain="studio.youtube.com"), cookie("D", "4", path="/embed"), cookie("E", "5", path="/youtubei")]
    monkeypatch.setattr(Browser, "__call__", lambda self, jar_=None: SignIn("Firefox", jar, "first"))
    account.use_browser()
    assert account.signature()["Cookie"] == "SAPISID=proof/1; A=1; E=5"
    assert account.cookies() == jar, "the player gets all of them and picks what is meant for it"


@pytest.mark.parametrize("name, seal", [("__Secure-3PAPISID", "59108919c51713d33062092edc22858e55123944")])
def test_browsers_that_keep_out_part_of_the_proof(account, monkeypatch, music, name, seal):
    music.signed_in["proof/3"] = [[music.ann]]
    monkeypatch.setattr(Browser, "__call__", lambda self, jar=None: SignIn("Firefox", [cookie(name, "proof/3")], "first"))
    account.use_browser()
    assert account.signature()["Authorization"].endswith(seal)


def test_nobody_is_signed_in_at_the_browser(account, browser, transport, music):
    browser.jars.clear()
    with pytest.raises(AccountError, match="Nobody is signed in to YouTube in Firefox"):
        account.use_browser()
    assert account.about() is None and who_asks(transport, music) is None


def test_youtube_does_not_accept_it(account, browser):
    browser.jars["first"] = "too old"
    with pytest.raises(AccountError, match="YouTube doesn't accept"):
        account.use_browser()
    assert account.about() is None and account.signature() is None


def test_no_connection(account, music):
    music.down = True
    with pytest.raises(AccountError, match="Can't reach YouTube Music"):
        account.use_browser()
    assert account.about() is None


def test_leaving(connected, transport, music, library, begin):
    connected.leave()
    assert connected.about() is None and connected.signature() is None and connected.changes == [None]
    assert who_asks(transport, music) is None
    assert begin().about() is None


# ---- the next time Musify starts


def test_it_stays_connected(connected, begin, transport, music, browser):
    music.asked.clear()
    account = begin()
    assert account.about()["name"] == "Ann Example" and music.asked == [], "nobody has to wait for that"
    assert who_asks(transport, music) == "Ann Example"


def test_the_browser_was_signed_out_meanwhile(connected, begin, browser, transport, music):
    browser.jars.clear()
    account = begin()
    assert account.about()["out"] == "browser" and account.signature() is None and account.cookies() == []
    assert who_asks(transport, music) is None
    browser.jars["first"] = "proof/1"
    assert begin().about()["out"] is None


def test_another_profile_of_the_browser_is_somebody_else(connected, begin, browser):
    browser.jars = {"second": "proof/2"}
    assert begin().about()["out"] == "browser"


# ---- while it runs


def test_the_browser_renewed_its_sign_in(connected, browser, transport, music):
    music.signed_in = {"proof/2": music.signed_in["proof/1"]}
    browser.jars["first"] = "proof/2"
    assert who_asks(transport, music) == "Ann Example"
    assert connected.changes == [None], "the player has to know"


@pytest.mark.parametrize("strict", [False, True])
def test_youtube_signed_the_listener_out(connected, transport, music, strict):
    music.signed_in.clear()
    music.strict = strict
    assert who_asks(transport, music) is None
    assert connected.about()["out"] == "browser" and connected.changes == ["browser"]
    asked = len(music.asked)
    who_asks(transport, music)
    assert len(music.asked) == asked + 1, "it isn't tried again and again"
    with pytest.raises(SignedOut):
        transport.as_listener("browse", {"browseId": "FEmusic_liked_albums"})


def test_coming_back(connected, browser, transport, music):
    accounts, music.signed_in = music.signed_in["proof/1"], {}
    who_asks(transport, music)
    connected.look_again()
    assert connected.about()["out"] == "browser", "the same sign-in is still not valid"
    music.signed_in["proof/2"] = accounts
    browser.jars["first"] = "proof/2"
    connected.changes.clear()
    connected.look_again()
    assert connected.about()["out"] is None and connected.changes == [None]
    assert who_asks(transport, music) == "Ann Example"


def test_looking_again_does_nothing_while_all_is_well(connected, music):
    music.asked.clear()
    connected.look_again()
    assert music.asked == [] and connected.changes == []


# ---- whose account it is


def test_it_is_still_the_same_person(connected):
    assert connected.is_the_same()


def test_somebody_else_signed_in_at_the_same_browser(connected, browser, music, transport):
    """Their library must not get mixed with this one."""
    music.signed_in = {"proof/1": [[Channel("Ben Example", "@ben", "222")]]}
    assert not connected.is_the_same()
    assert connected.about()["out"] == "other" and connected.about()["name"] == "Ann Example"
    assert who_asks(transport, music) is None and connected.changes == ["other"]


def test_a_sign_in_that_has_ended_is_nobody_elses(connected, browser, music, transport):
    music.signed_in = {"proof/2": [[music.ann]]}
    browser.jars = {"first": "proof/2"}
    assert connected.is_the_same(), "the browser has a newer one"
    music.signed_in, browser.jars = {}, {}
    with pytest.raises(SignedOut):
        connected.is_the_same()
    assert connected.about()["out"] == "browser"
    with pytest.raises(SignedOut):
        connected.is_the_same()


def test_the_accounts_of_the_browser_changed_places(connected, music, transport):
    music.signed_in["proof/1"].insert(0, [Channel("Ben Example", "@ben", "222")])
    assert who_asks(transport, music) == "Ben Example"
    assert connected.is_the_same()
    assert who_asks(transport, music) == "Ann Example"


def test_without_a_connection_nobody_can_say(connected, music):
    music.down = True
    with pytest.raises(CatalogueError):
        connected.is_the_same()
    assert connected.about()["out"] is None


# ---- several accounts and channels


@pytest.fixture
def many(music):
    music.signed_in["proof/1"] = [[music.ann, Channel("Ann's Band", "@band", "333", page="12345")], [Channel("Ann at Work", "@work", "444")]]
    return music


def test_every_account_and_channel_can_be_chosen(connected, many, transport, begin):
    found = connected.profiles()
    assert [(one["id"], one["name"], one["handle"], one["chosen"]) for one in found] == [
        ("111", "Ann Example", "@ann", True), ("333", "Ann's Band", "@band", False), ("444", "Ann at Work", "@work", False)]
    connected.choose("333")
    assert connected.about()["name"] == "Ann's Band" and connected.signature()["X-Goog-PageId"] == "12345" and connected.changes == [None]
    assert who_asks(transport, many) == "Ann's Band" and connected.is_the_same()
    connected.choose("444")
    assert who_asks(transport, many) == "Ann at Work" and connected.signature()["X-Goog-AuthUser"] == "1" and "X-Goog-PageId" not in connected.signature()
    assert [one["chosen"] for one in connected.profiles()] == [False, False, True]
    begin()
    assert who_asks(transport, many) == "Ann at Work"


def test_the_player_only_gets_an_account_that_it_would_use(connected, many):
    """It plays for the first account of the browser, and for the channel that was chosen there. Somebody else's history must not get songs."""
    assert connected.cookies()
    for other in ("333", "444"):
        connected.choose(other)
        assert connected.signature() and connected.cookies() == []
    connected.choose("111")
    assert connected.cookies()


def test_a_profile_that_is_gone(connected):
    with pytest.raises(AccountError, match="isn't there any more"):
        connected.choose("999")
    assert connected.about()["name"] == "Ann Example"


def test_the_channel_that_was_chosen_at_the_site_comes_first(account, many):
    account.use_browser()
    assert account.about()["name"] == "Ann Example"


def test_a_person_without_a_channel(account, music):
    """Then there is only a name in the menu."""
    music._account_accounts_list = lambda *_: {"actions": []}
    account.use_browser()
    assert (account.about()["name"], account.about()["id"]) == ("Ann Example", "@ann")
    assert account.is_the_same() and account.cookies()


# ---- a sign-in in a window of Musify


def test_a_sign_in_of_its_own(account, transport, music, begin, tmp_path):
    given = [cookie("SAPISID", "proof/1"), cookie("SID", "sid")]
    account.use(given)
    assert account.about()["browser"] is None and who_asks(transport, music) == "Ann Example"
    file = tmp_path / "data" / "youtube.json"
    assert stat.S_IMODE(file.stat().st_mode) == 0o600, "nobody else at this computer may read it"
    again = begin()
    assert again.cookies() == given and who_asks(transport, music) == "Ann Example"
    again.leave()
    assert not file.exists()


def test_a_sign_in_of_its_own_that_is_no_longer_valid(account, transport, music, begin):
    account.use([cookie("SAPISID", "proof/1")])
    music.signed_in.clear()
    who_asks(transport, music)
    assert account.about()["out"] == "own"
    account.look_again()
    assert account.about()["out"] == "own"


def test_the_browser_instead_of_a_sign_in_of_its_own(account, tmp_path):
    account.use([cookie("SAPISID", "proof/1")])
    account.use_browser()
    assert account.about()["browser"] == "Firefox" and not (tmp_path / "data" / "youtube.json").exists()


def test_a_sign_in_that_is_refused_leaves_nothing_behind(account, tmp_path):
    with pytest.raises(AccountError):
        account.use([cookie("SAPISID", "nonsense")])
    assert account.about() is None and not (tmp_path / "data" / "youtube.json").exists()


def test_a_damaged_file(account, begin, tmp_path):
    account.use([cookie("SAPISID", "proof/1")])
    (tmp_path / "data" / "youtube.json").write_text("{")
    assert begin().about()["out"] == "own"


def test_it_does_not_show_itself(connected):
    assert "proof" not in repr(connected) and "proof" not in repr(connected.about())
