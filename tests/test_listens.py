"""What Last.fm and ListenBrainz are told, and what happens when they can't be reached. No internet needed."""

import hashlib

import pytest

from musify.library import Library
from musify.listens import AccountError, LastFm, Later, ListenBrainz, Listens, listen_of


def song(n=1, **extra):
    return {"type": "track", "id": f"video{n}", "title": f"Song {n}", "artists": [{"name": "Ann", "id": "UC1"}, {"name": "Ben", "id": "UC2"}],
            "album": {"name": "First", "id": "MPRE1"}, "thumb": None, "duration": 200, "kind": "song", **extra}


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "library.db")


@pytest.fixture
def listens(library, web):
    return Listens(library, ask=web)


@pytest.fixture
def brainz(listens, web):
    """With an account at ListenBrainz."""
    web.answers = [(200, {"valid": True, "user_name": "ann"})]
    listens.connect("listenbrainz", token=" 1234 ")
    web.asked.clear()
    return listens


@pytest.fixture
def lastfm(listens, web):
    """With an account at Last.fm."""
    web.answers = [(200, {"token": "t0k"}), (200, {"session": {"name": "ann", "key": "s3ss"}})]
    address = listens.ask_lastfm("k3y", "s3cret")
    assert address == "https://www.last.fm/api/auth/?api_key=k3y&token=t0k"
    assert listens.finish_lastfm()
    web.asked.clear()
    return listens


# ---- what is told about a song

def test_what_is_told_about_a_song():
    assert listen_of(song()) == {"id": "video1", "title": "Song 1", "artists": ["Ann", "Ben"], "album": "First", "duration": 200}


def test_a_song_without_a_name_behind_it_is_kept_to_oneself():
    assert listen_of(song(artists=[])) is None


def test_podcasts_are_no_music():
    assert listen_of(song(kind="episode")) is None


ANN, WORLD = {"name": "Ann", "id": "UC1"}, {"name": "Lyrics World", "id": "UC9", "channel": True}


@pytest.mark.parametrize("title, by, told", [
    ("Ann - Hello (Official Video)", ANN, ("Hello", ["Ann"])),
    ("Hello (Official Audio)", ANN, ("Hello", ["Ann"])),
    ("Hello - Live at Home", ANN, ("Hello - Live at Home", ["Ann"])),
    ("ANN – Hello - Goodbye", ANN, ("Hello - Goodbye", ["Ann"])),
    ("Ann – Hello [Lyrics]", WORLD, ("Hello", ["Ann"])),
    ("Hello", {"name": "Ann - Topic", "id": "UC9", "channel": True}, ("Hello", ["Ann"])),
])
def test_videos_are_called_by_the_names_of_their_songs(title, by, told):
    said = listen_of(song(title=title, artists=[by], album=None, kind="video"))
    assert (said["title"], said["artists"]) == told


def test_songs_keep_their_names_as_they_are():
    assert listen_of(song(title="One - Two (Remastered 2011)"))["title"] == "One - Two (Remastered 2011)"


# ---- ListenBrainz

def test_connecting_to_listenbrainz(listens, web):
    web.answers = [(200, {"valid": True, "user_name": "ann"})]
    assert listens.accounts() == {}
    listens.connect("listenbrainz", token=" 1234 ")
    assert web.asked == [("GET", "https://api.listenbrainz.org/1/validate-token", {"headers": {"Authorization": "Token 1234"}})]
    assert listens.accounts() == {"listenbrainz": {"name": "ann", "refused": False}}, "and the token is nobody's business"


def test_a_token_that_is_wrong(listens, web):
    web.answers = [(200, {"valid": False, "message": "Token invalid."})]
    with pytest.raises(AccountError, match="doesn't know this token"):
        listens.connect("listenbrainz", token="1234")
    assert listens.accounts() == {}


def test_a_server_of_ones_own(listens, web):
    web.usual = (200, {"valid": True, "user_name": "ann"})
    listens.connect("listenbrainz", token="1234", server="music.example.org/apis/listenbrainz/1/")
    assert web.asked[0][1] == "https://music.example.org/apis/listenbrainz/1/validate-token"
    listens.heard(song(), 1000)
    assert web.asked[1][1] == "https://music.example.org/apis/listenbrainz/1/submit-listens"


def test_no_internet_while_connecting(listens, web):
    web.answers = [Later()]
    with pytest.raises(AccountError, match="Can't reach ListenBrainz"):
        listens.connect("listenbrainz", token="1234")


def test_listenbrainz_hears_what_is_playing_and_what_was_heard(brainz, web):
    brainz.playing(song())
    brainz.heard(song(), 1000.7)
    (_, address, now), (_, _, then) = web.asked
    assert address == "https://api.listenbrainz.org/1/submit-listens"
    assert now["headers"] == {"Authorization": "Token 1234"}
    about = now["json"]["payload"][0]["track_metadata"]
    assert now["json"] == {"listen_type": "playing_now", "payload": [{"track_metadata": about}]}
    more = about.pop("additional_info")
    assert about == {"artist_name": "Ann, Ben", "track_name": "Song 1", "release_name": "First"}
    assert more["origin_url"] == "https://music.youtube.com/watch?v=video1" and more["music_service"] == "music.youtube.com"
    assert more["artist_names"] == ["Ann", "Ben"] and more["duration_ms"] == 200000 and more["media_player"] == "Musify"
    assert then["json"]["listen_type"] == "single" and then["json"]["payload"][0]["listened_at"] == 1000


def test_artists_are_told_by_their_own_names(library, brainz, web):
    """YouTube Music may write them in other letters for the listener."""
    asked = []

    def names(track):
        asked.append(track["id"])
        return [{**track, "artists": [{"name": "Oasis", "id": "UC1"}]}, {**track, "artists": [{"name": "Never", "id": "UC1"}]}]
    listens = Listens(library, ask=web, names=names)
    listens.playing(song(title="Oasis - Wonderwall", kind="video", artists=[{"name": "オアシス", "id": "UC1"}]))
    listens.heard(song(2, artists=[{"name": "オアシス", "id": "UC1"}]), 1000)
    told = [sent["payload"][0]["track_metadata"] for sent in web.sent()]
    assert [(about["artist_name"], about["track_name"]) for about in told] == [("Oasis", "Wonderwall"), ("Oasis", "Song 2")]
    assert asked == ["video1", "video2"]
    listens.leave("listenbrainz")
    listens.playing(song())
    listens.heard(song(), 1000)
    assert asked == ["video1", "video2"], "without an account nobody has to know"


def test_files_have_no_address(brainz, web):
    brainz.heard(song(id="local:abc", source="local", album=None), 1000)
    about = web.sent()[0]["payload"][0]["track_metadata"]
    assert "release_name" not in about
    assert "origin_url" not in about["additional_info"] and "music_service" not in about["additional_info"]


# ---- Last.fm

def signed(data, secret="s3cret"):
    text = "".join(name + data[name] for name in sorted(data) if name not in ("format", "api_sig"))
    return hashlib.md5((text + secret).encode()).hexdigest()


def test_connecting_to_lastfm(listens, web):
    web.answers = [(200, {"token": "t0k"}), (403, {"error": 14, "message": "Unauthorized Token"}), (200, {"session": {"name": "ann", "key": "s3ss"}})]
    listens.ask_lastfm(" k3y ", "s3cret")
    assert web.asked[0][:2] == ("POST", "https://ws.audioscrobbler.com/2.0/")
    asked = web.sent()[0]
    assert asked == {"method": "auth.getToken", "api_key": "k3y", "format": "json", "api_sig": signed(asked)}
    assert not listens.finish_lastfm(), "it hasn't been allowed in the browser yet"
    assert listens.accounts() == {}
    assert listens.finish_lastfm()
    assert web.sent()[2]["token"] == "t0k" and web.sent()[2]["api_sig"] == signed(web.sent()[2])
    assert listens.accounts() == {"lastfm": {"name": "ann", "refused": False}}


@pytest.mark.parametrize("error, words", [(10, "doesn't know this API key"), (13, "shared secret"), (26, "suspended"), (8, "try again")])
def test_what_can_be_wrong_with_a_key(listens, web, error, words):
    web.answers = [(403, {"error": error, "message": "No"})]
    with pytest.raises(AccountError, match=words):
        listens.ask_lastfm("k3y", "s3cret")


def test_waiting_too_long_in_the_browser(listens, web):
    web.answers = [(200, {"token": "t0k"}), (403, {"error": 15, "message": "Token has expired"})]
    listens.ask_lastfm("k3y", "s3cret")
    with pytest.raises(AccountError, match="took too long"):
        listens.finish_lastfm()


def test_no_internet_for_a_moment_while_waiting(listens, web):
    web.answers = [(200, {"token": "t0k"}), Later()]
    listens.ask_lastfm("k3y", "s3cret")
    assert not listens.finish_lastfm()


def test_lastfm_hears_what_is_playing_and_what_was_heard(lastfm, web):
    lastfm.playing(song())
    lastfm.heard(song(), 1000.7)
    now, then = web.sent()
    assert now == {"method": "track.updateNowPlaying", "artist": "Ann", "track": "Song 1", "album": "First", "duration": "200",
                   "api_key": "k3y", "sk": "s3ss", "format": "json", "api_sig": signed(now)}, "only the first artist: more would be somebody else there"
    assert then == {"method": "track.scrobble", "artist[0]": "Ann", "track[0]": "Song 1", "album[0]": "First", "duration[0]": "200", "timestamp[0]": "1000",
                    "api_key": "k3y", "sk": "s3ss", "format": "json", "api_sig": signed(then)}


# ---- when it doesn't work

def test_what_could_not_be_sent_is_sent_later(brainz, web):
    web.answers = [Later(), Later()]
    brainz.heard(song(1), 1000)
    brainz.heard(song(2), 2000)
    web.asked.clear()
    brainz.heard(song(3), 3000)
    (told,) = web.sent()
    assert told["listen_type"] == "import"
    assert [listen["listened_at"] for listen in told["payload"]] == [1000, 2000, 3000]
    web.asked.clear()
    brainz.send()
    assert not web.asked, "everything was said"


def test_it_waits_longer_than_musify_runs(library, brainz, web):
    web.answers = [Later()]
    brainz.heard(song(), 1000)
    web.asked.clear()
    Listens(library, ask=web).send()
    assert web.sent()[0]["payload"][0]["listened_at"] == 1000


@pytest.mark.parametrize("answer", [(500, {}), (503, {}), (429, {"error": "Too many"})])
def test_a_server_that_has_no_time(brainz, web, answer):
    web.answers = [answer]
    brainz.heard(song(), 1000)
    brainz.send()
    assert len(web.asked) == 2


@pytest.mark.parametrize("error", [8, 11, 16, 29])
def test_lastfm_has_no_time(lastfm, web, error):
    web.answers = [(200, {"error": error, "message": "Later"})]
    lastfm.heard(song(), 1000)
    lastfm.send()
    assert len(web.asked) == 2


def test_lastfm_takes_fifty_at_a_time(lastfm, web):
    web.answers = [Later()] * 60
    for n in range(60):
        lastfm.heard(song(n), 1000 + n)
    web.asked.clear()
    lastfm.send()
    first, second = web.sent()
    assert "artist[49]" in first and "artist[50]" not in first and first["timestamp[49]"] == "1049"
    assert second["timestamp[0]"] == "1050" and second["timestamp[9]"] == "1059"


def test_one_that_nobody_wants_does_not_hold_up_the_others(brainz, web):
    fine = (200, {"status": "ok"})
    web.answers = [Later(), Later(), (400, {}), fine, (400, {}), fine]
    for n in (1, 2, 3):
        brainz.heard(song(n), n)
    brainz.send()
    assert [[listen["listened_at"] for listen in told["payload"]] for told in web.sent()[2:]] == [[1, 2, 3], [1], [2], [3]]


def test_an_account_that_is_gone(library, brainz, web):
    gone = []
    brainz.on_refused = gone.append
    web.answers = [(401, {}), (401, {})]
    brainz.heard(song(1), 1000)
    brainz.heard(song(2), 2000)
    brainz.playing(song(2))
    assert gone == ["ListenBrainz"], "it is said once"
    assert len(web.asked) == 1, "and it isn't asked again"
    assert brainz.accounts() == {"listenbrainz": {"name": "ann", "refused": True}}
    web.answers = [(200, {"valid": True, "user_name": "ann"})]
    web.asked.clear()
    brainz.connect("listenbrainz", token="new")
    assert [listen["listened_at"] for listen in web.sent()[1]["payload"]] == [1000, 2000], "what was heard meanwhile comes after"


def test_a_session_at_lastfm_that_is_gone(lastfm, web):
    web.answers = [(403, {"error": 9, "message": "Invalid session key"})]
    lastfm.playing(song())
    assert lastfm.accounts() == {"lastfm": {"name": "ann", "refused": True}}


# ---- leaving

def test_leaving_forgets_everything(library, brainz, web):
    web.answers = [Later()]
    brainz.heard(song(), 1000)
    brainz.leave("listenbrainz")
    assert brainz.accounts() == {}
    web.asked.clear()
    brainz.playing(song())
    brainz.heard(song(), 2000)
    assert not web.asked
    web.answers = [(200, {"valid": True, "user_name": "ann"})]
    brainz.connect("listenbrainz", token="1234")
    assert len(web.asked) == 1, "nothing is left from before"


def test_nobody_is_told_without_an_account(listens, web):
    listens.playing(song())
    listens.heard(song(), 1000)
    listens.send()
    assert not web.asked


def test_a_backup_does_not_give_away_the_accounts(library, brainz):
    assert "1234" not in str(library.export())


def test_services_have_names():
    assert (LastFm.name, ListenBrainz.name) == ("Last.fm", "ListenBrainz")


def test_leaving_while_it_is_asked(brainz, web):
    """The answer that the account isn't valid may come when nobody wants it any more."""
    def leave_first(*_args, **_more):
        brainz.leave("listenbrainz")
        return 401, {}
    brainz._ask = leave_first
    brainz.playing(song())
    assert brainz.accounts() == {}
