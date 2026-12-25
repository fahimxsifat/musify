"""What the Discord app on this computer is told."""

import time

import pytest

from musify.discord import Discord, activity
from musify.library import Library
from musify.listens import AccountError
from tests.fake_discord import ID, App


def song(**extra):
    return {"id": "abc", "title": "One More Time", "artists": [{"name": "Ann"}, {"name": "Ben"}], "album": {"name": "First"},
            "thumb": "https://lh3.googleusercontent.com/x=w544-h544", "duration": 200, "kind": "song", **extra}


def state(status="playing", pos=50, speed=1, **extra):
    return {"track": song(**extra), "status": status, "pos": pos, "speed": speed}


def until(check, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.01)
    raise AssertionError("it never happened")


@pytest.fixture
def app(tmp_path):
    return App(tmp_path / "discord-ipc-0")


@pytest.fixture
def library(tmp_path):
    return Library(tmp_path / "library.db")


@pytest.fixture
def discord(library, tmp_path):
    made = Discord(library, tmp_path, pause=0.05, again=0.1)
    yield made
    made.close()


# ---- what friends see

def test_a_song_as_friends_see_it():
    assert activity(state(), now=1000) == {
        "type": 2, "status_display_type": 2, "details": "One More Time", "state": "Ann, Ben", "timestamps": {"start": 950000, "end": 1150000},
        "assets": {"large_image": "https://lh3.googleusercontent.com/x=w544-h544", "large_text": "First"},
        "buttons": [{"label": "Listen on YouTube Music", "url": "https://music.youtube.com/watch?v=abc"}]}


def test_time_runs_with_the_speed():
    assert activity(state(speed=2), now=1000)["timestamps"] == {"start": 975000, "end": 1075000}


@pytest.mark.parametrize("status", ["paused", "idle", "ended"])
def test_nothing_is_seen_while_nothing_plays(status):
    assert activity(state(status), now=1000) is None
    assert activity({"track": None, "status": "playing", "pos": 0, "speed": 1}, now=1000) is None


def test_a_file_has_no_address_and_no_picture_that_others_could_see():
    seen = activity(state(id="local:abc", thumb="musify://cover/abc", album=None, artists=[], duration=None), now=1000)
    assert seen == {"type": 2, "status_display_type": 2, "details": "One More Time", "timestamps": {"start": 950000}}


def test_names_have_the_length_that_discord_wants():
    seen = activity(state(title="I", artists=[{"name": "X" * 300}], album={"name": "é" * 200}), now=1000)
    assert len(seen["details"]) == 2 and seen["details"].startswith("I")
    assert seen["state"] == "X" * 127 + "…" and len(seen["assets"]["large_text"]) == 128


# ---- telling it

def test_the_song_is_shown_and_goes(app, discord):
    discord.connect(ID)
    discord.show(state())
    until(lambda: app.shows() == "One More Time")
    assert app.hello == {"v": 1, "client_id": ID}
    assert app.heard[0]["cmd"] == "SET_ACTIVITY" and app.heard[0]["args"]["pid"] > 0
    discord.show(state("paused"))
    until(lambda: app.shows() is None)
    assert app.visits == 2, "once to try the ID, and once for all of the music"


def test_it_is_only_told_when_something_changed(app, discord):
    discord.connect(ID)
    discord.show(state(pos=50))
    until(lambda: app.heard)
    for _ in range(5):
        discord.show(state(pos=50.4))
        time.sleep(0.02)
    time.sleep(0.2)
    assert len(app.heard) == 1
    discord.show(state(pos=100))  # the listener skipped ahead
    until(lambda: len(app.heard) == 2)


def test_many_changes_at_once_become_one(app, discord):
    """Discord wants no more than five in twenty seconds."""
    discord.connect(ID)
    for n in range(20):
        discord.show(state(title=f"Song {n}"))
    until(lambda: app.shows() == "Song 19")
    assert len(app.heard) <= 3


def test_loading_the_next_song_does_not_flicker(app, discord):
    discord.connect(ID)
    discord.show(state())
    until(lambda: app.heard)
    discord.show(state("loading", title="The next one", pos=0))
    until(lambda: app.shows() == "The next one")


@pytest.mark.parametrize("part", ["status_display_type", "assets", "buttons"])
def test_the_song_is_shown_even_if_discord_does_not_like_a_part_of_it(app, discord, part):
    app.refuses = part
    discord.connect(ID)
    discord.show(state())
    until(lambda: app.shows() == "One More Time")
    assert app.heard[0]["args"]["activity"]["state"] == "Ann, Ben"
    time.sleep(0.2)
    assert len(app.heard) == 1


def test_without_an_application_nobody_is_told(app, discord):
    discord.show(state())
    time.sleep(0.2)
    assert app.visits == 0


def test_when_it_is_switched_off_the_status_goes(app, discord):
    discord.connect(ID)
    discord.show(state())
    until(lambda: app.shows())
    discord.leave()
    until(lambda: app._guest.fileno() == -1)  # it forgets the song when the other side hangs up


def test_discord_may_start_later_and_start_again(tmp_path, discord):
    discord.connect(ID)
    discord.show(state())
    time.sleep(0.15)
    app = App(tmp_path / "app" / "com.discordapp.Discord" / "discord-ipc-0")  # the one from Flathub
    until(lambda: app.shows() == "One More Time")
    app.leave()
    other = App(tmp_path / "discord-ipc-1")
    until(lambda: other.shows() == "One More Time")


# ---- connecting

def test_it_is_remembered(app, library, discord, tmp_path):
    assert not discord.connected
    discord.connect(f" {ID} ")
    assert discord.connected
    discord.close()
    again = Discord(library, tmp_path, pause=0.05, again=0.1)
    assert again.connected
    again.show(state())
    until(lambda: app.shows() == "One More Time")
    again.leave()
    assert not again.connected and library.get("account.discord") is None
    again.close()


def test_an_application_that_discord_does_not_know(app, discord):
    with pytest.raises(AccountError, match="doesn't know this application ID"):
        discord.connect("223456789012345678")
    assert not discord.connected


@pytest.mark.parametrize("typed", ["", "musify", "12345", "https://discord.com/developers/applications/123456789012345678x"])
def test_what_is_no_application_id(discord, typed):
    with pytest.raises(AccountError, match="17 to 20 digits"):
        discord.connect(typed)


def test_discord_does_not_have_to_run_for_that(discord):
    discord.connect(ID)
    assert discord.connected


def test_leaving_ends_at_once(app, discord):
    discord.connect(ID)
    discord.show(state())
    until(lambda: app.shows())
    began = time.monotonic()
    discord.close()
    assert time.monotonic() - began < 1
    discord.show(state(title="Too late"))
