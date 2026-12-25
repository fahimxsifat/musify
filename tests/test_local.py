"""Scanning real (tiny) audio files, made with GStreamer on the spot."""

import errno
import os
import pathlib
import shutil
import threading

import mutagen
import pytest
from mutagen.flac import FLAC, Picture
from mutagen.id3 import ID3, SYLT, USLT

from musify import local as module
from musify.local import LocalMusic, codec_name, written_words
from musify.pictures import Pictures

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c49444154789c63f8cfc000000301010018dd8db00000000049454e44ae426082")
ANOTHER = PNG + b"which looks different"


@pytest.fixture
def music(tmp_path):
    folder = tmp_path / "Music" / "Band" / "Record"
    folder.mkdir(parents=True)
    for n in (2, 1):
        path = folder / f"{n:02}.flac"
        shutil.copy(FIXTURES / "beep.flac", path)
        audio = FLAC(path)
        audio.update({"title": f"Tune {n}", "artist": "Band", "album": "Record", "tracknumber": f"{n}/2", "date": "1999-01-01"})
        audio.save()
    shutil.copy(FIXTURES / "beep.ogg", tmp_path / "Music" / "Someone - Loose song.ogg")
    (tmp_path / "Music" / "notes.txt").write_text("not music")
    (tmp_path / "Music" / "broken.mp3").write_bytes(b"not really an mp3")
    return tmp_path / "Music"


@pytest.fixture
def local(tmp_path):
    return LocalMusic(tmp_path / "library.db")


def test_finds_songs_and_reads_their_tags(local, music):
    result = local.scan([music])
    assert result["count"] == 3
    tune = next(t for t in local.tracks() if t["title"] == "Tune 1")
    assert tune["artists"] == [{"name": "Band", "id": None}]
    assert tune["album"]["name"] == "Record"
    assert tune["source"] == "local"
    assert tune["id"].startswith("local:")
    assert tune["duration"] == 1


def test_untagged_files_use_their_file_name(local, music):
    local.scan([music])
    loose = next(t for t in local.tracks() if t["title"] == "Loose song")
    assert loose["artists"][0]["name"] == "Someone"


def without_artist(music):
    """A record whose files don't say who plays."""
    folder = music / "Found"
    folder.mkdir()
    for n in (1, 2):
        shutil.copy(FIXTURES / "beep.flac", folder / f"{n}.flac")
        song = FLAC(folder / f"{n}.flac")
        song.update(title=f"Nameless {n}", album="Found tapes")
        song.save()


def test_nobody_is_named_when_a_file_does_not_say_who_plays(local, music):
    without_artist(music)
    local.scan([music])
    assert [song["artists"] for song in local.tracks() if song["title"].startswith("Nameless")] == [[], []]
    albums = local.albums()
    assert [(album["title"], [by["name"] for by in album["artists"]], album["count"]) for album in albums] == [("Record", ["Band"], 2), ("Found tapes", [], 2)]
    assert [song["title"] for song in local.album(albums[1]["id"])["tracks"]] == ["Nameless 1", "Nameless 2"]


def test_the_list_of_an_older_version_names_nobody_either(music, tmp_path, monkeypatch):
    """It doesn't have to be read again for that: it may be long, and on another computer."""
    without_artist(music)
    monkeypatch.setattr(module, "FORMAT", 1)
    old = LocalMusic(tmp_path / "library.db")
    old.scan([music])
    keys = {album["title"]: album["id"] for album in old.albums()}
    old._db.execute("""UPDATE files SET data=replace(replace(data, '"artists": []', '"artists": [{"name": "Unknown artist", "id": null}]'),
                                                     '"owner": ""', '"owner": "Unknown artist"')""")
    assert "Unknown artist" in str(old.albums())
    old._db.close()
    monkeypatch.undo()
    new = LocalMusic(tmp_path / "library.db")
    assert "Unknown artist" not in str(new.albums()) + str(new.tracks())
    assert {album["title"]: album["id"] for album in new.albums()} == keys, "playlists and shortcuts go on finding them"
    assert new.scan([music])["read"] == 0


def test_albums_group_songs_in_track_order(local, music):
    local.scan([music])
    album = next(a for a in local.albums() if a["title"] == "Record")
    assert album["year"] == "1999"
    assert [t["title"] for t in local.album(album["id"])["tracks"]] == ["Tune 1", "Tune 2"]


def test_a_second_scan_only_reads_what_changed(local, music):
    local.scan([music])
    assert local.scan([music])["read"] == 0
    audio = FLAC(music / "Band" / "Record" / "01.flac")
    audio["title"] = "New name for it"
    audio.save()
    assert local.scan([music])["read"] == 1
    assert any(t["title"] == "New name for it" for t in local.tracks())


def test_deleted_files_disappear(local, music):
    local.scan([music])
    (music / "Band" / "Record" / "01.flac").unlink()
    local.scan([music])
    assert len(local.tracks()) == 2


def test_an_unplugged_folder_is_not_mistaken_for_deleted_music(local, music, tmp_path):
    local.scan([music])
    music.rename(tmp_path / "elsewhere")
    result = local.scan([music])
    assert list(result["missing"]) == [str(music)]
    assert len(local.tracks()) == 3


def test_a_folder_that_cannot_be_looked_into_loses_no_songs(local, music, monkeypatch):
    """The line to another computer may break at any moment."""
    local.scan([music])
    look, broken = os.scandir, str(music / "Band")

    def scandir(path="."):
        if str(path).startswith(broken):
            raise OSError(errno.EIO, "Input/output error", str(path))
        return look(path)
    monkeypatch.setattr(os, "scandir", scandir)
    (music / "Someone - Loose song.ogg").unlink()
    result = local.scan([music])
    assert (result["count"], result["missing"]) == (2, {}), "only the one that is really gone"


def test_something_odd_in_a_folder_is_no_reason_to_give_up(local, music, monkeypatch):
    """A place, for example, where something was mounted that is gone."""
    look = os.scandir

    class Odd:
        name = "gone"

        @staticmethod
        def is_dir():
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")

    class Listing(list):
        def __enter__(self):
            return self

        def __exit__(self, *_problem):
            pass

    monkeypatch.setattr(os, "scandir", lambda path: Listing([Odd, *look(path)]))
    (music / "Same as Band").symlink_to(music / "Band")
    assert local.scan([music])["count"] == 3, "and links to folders are left alone, because they may lead in circles"


def test_when_a_song_was_changed_is_known_without_looking(local, music, monkeypatch):
    file = music / "Band" / "Record" / "01.flac"
    os.utime(file, (1000, 1000))
    local.scan([music])
    song = next(track["id"] for track in local.tracks() if local.path(track["id"]) == str(file))
    os.utime(file, (2000, 2000))
    with monkeypatch.context() as blind:
        blind.setattr(os, "stat", None)
        changed = local.changed(song), local.changed("local:unknown")
    assert changed == (1000, 0), "as it was at the last scan"


def test_a_song_that_cannot_be_read_now_is_read_the_next_time(local, music, monkeypatch):
    """It isn't damaged. Those are not tried again until they change."""
    def broken(*_args, **_more):
        raise mutagen.MutagenError(OSError(errno.EIO, "Input/output error")) from OSError(errno.EIO, "Input/output error")
    with monkeypatch.context() as patch:
        patch.setattr(mutagen, "File", broken)
        assert local.scan([music])["count"] == 0
    assert local.scan([music])["count"] == 3
    assert local.scan([music])["read"] == 0, "not even the damaged one"


def test_it_tells_how_far_it_is(local, music, monkeypatch):
    monkeypatch.setattr(module, "TELLS_EVERY", 0)
    told = []
    local.scan([music], lambda *numbers: told.append(numbers))
    assert told == [(2, 2), (4, 4)], "files, and new ones among them. One is damaged."
    told.clear()
    local.scan([music], lambda *numbers: told.append(numbers))
    assert told[-1] == (4, 0)


def test_a_folder_inside_another_is_read_once(local, music):
    assert local.scan([music, music / "Band"])["read"] == 4 and len(local.tracks()) == 3


def test_removing_a_folder_from_the_list_removes_its_songs(local, music, tmp_path):
    local.scan([music])
    other = tmp_path / "Other"
    other.mkdir()
    local.scan([other])
    assert local.tracks() == []


def test_embedded_cover(local, music):
    path = music / "Band" / "Record" / "01.flac"
    audio = FLAC(path)
    picture = Picture()
    picture.type, picture.mime, picture.data = 3, "image/png", PNG
    audio.add_picture(picture)
    audio.save()
    local.scan([music])
    track = next(t for t in local.tracks() if t["title"] == "Tune 1")
    assert track["thumb"].partition("?")[0] == f"musify-art://cover/{track['id'][6:]}"
    data, mime = local.cover(track["id"][6:])
    assert (data, mime) == (PNG, "image/png")


def test_cover_from_the_folder(local, music):
    (music / "Band" / "Record" / "cover.png").write_bytes(PNG)
    local.scan([music])
    track = next(t for t in local.tracks() if t["title"] == "Tune 1")
    assert local.cover(track["id"][6:])[0] == PNG


def test_a_picture_that_is_put_beside_the_songs_later(local, music):
    def cover():
        local.scan([music])
        song = next(t for t in local.tracks() if t["title"] == "Tune 1")
        return song["thumb"], song["thumb"] and local.cover(song["id"][6:])[0]
    image = music / "Band" / "Record" / "cover.png"
    assert cover() == (None, None)
    image.write_bytes(PNG)
    first, picture = cover()
    assert picture == PNG and local.scan([music])["read"] == 0
    image.write_bytes(ANOTHER)
    os.utime(image, ns=(10**18, 10**18))
    second, picture = cover()
    assert picture == ANOTHER and second != first, "or the page would go on showing the one that it has"
    image.unlink()
    assert cover() == (None, None)


def test_songs_without_a_cover_have_none(local, music):
    local.scan([music])
    loose = next(t for t in local.tracks() if t["title"] == "Loose song")
    assert loose["thumb"] is None
    assert local.cover(loose["id"][6:]) is None


def test_path_is_only_given_for_known_songs(local, music):
    local.scan([music])
    track = local.tracks()[0]
    assert pathlib.Path(local.path(track["id"])).exists()
    assert local.path("local:unknown") is None


def test_opening_single_files_from_the_file_manager(local, music):
    tracks = local.open_files([music / "Band" / "Record" / "01.flac", music / "notes.txt"])
    assert [t["title"] for t in tracks] == ["Tune 1"]
    assert local.path(tracks[0]["id"]).endswith("01.flac")
    assert local.tracks() == []


def test_opened_files_can_still_be_played_after_a_restart(local, music, tmp_path):
    track = local.open_files([music / "Band" / "Record" / "01.flac"])[0]
    again = LocalMusic(tmp_path / "library.db")
    assert again.path(track["id"]).endswith("01.flac")
    again.scan([tmp_path / "Empty"])
    assert again.path(track["id"]).endswith("01.flac"), "a scan leaves them alone"
    assert again.tracks() == []


def test_a_newer_version_reads_the_folders_anew_and_still_plays_opened_files(local, music, tmp_path):
    [opened] = local.open_files([music / "Band" / "Record" / "01.flac"])
    local.scan([music])
    local._rows("PRAGMA user_version=0")  # as if an older version had made this list
    later = LocalMusic(tmp_path / "library.db")
    assert later.tracks() == []
    assert later.path(opened["id"]) == str(music / "Band" / "Record" / "01.flac")


def test_opening_a_folder_opens_its_songs_in_order(local, music):
    assert [t["title"] for t in local.open_files([music / "Band"])][:2] == ["Tune 1", "Tune 2"]


# ---- lyrics that come with the files

def test_words_in_a_file_beside_the_song(local, music):
    local.scan([music])
    tune = next(t for t in local.tracks() if t["title"] == "Tune 1")
    assert local.words(tune["id"]) == ""
    beside = music / "Band" / "Record" / "01.lrc"
    for written in ("[00:01.00]Grüße".encode("utf-8-sig"), "[00:01.00]Grüße".encode("utf-16"), "[00:01.00]Grüße".encode("cp1252")):
        beside.write_bytes(written)
        assert local.words(tune["id"]) == "[00:01.00]Grüße"
    assert local.words("local:unknown") == ""


def test_words_in_the_tags_of_a_flac_file(local, music):
    path = music / "Band" / "Record" / "01.flac"
    audio = FLAC(path)
    audio["LYRICS"] = "Only words"
    audio.save()
    local.scan([music])
    tune = next(t for t in local.tracks() if t["title"] == "Tune 1")
    assert local.words(tune["id"]) == "Only words"
    audio["SYNCEDLYRICS"] = "[00:01.00]Words with times"
    audio.save()
    assert local.words(tune["id"]) == "[00:01.00]Words with times", "those say more"


def test_words_in_the_tags_of_an_mp3_file(local, tmp_path):
    folder = tmp_path / "Music"
    folder.mkdir()
    path = folder / "Someone - Tune.mp3"
    path.write_bytes((b"\xff\xfb\x90\x64" + bytes(413)) * 60)  # silence
    tags = ID3()
    tags.add(USLT(encoding=3, lang="eng", desc="", text="Only words"))
    tags.save(path)
    local.scan([folder])
    [tune] = local.tracks()
    assert local.words(tune["id"]) == "Only words"
    tags.add(SYLT(encoding=3, lang="eng", format=2, type=1, desc="", text=[("\nOne", 1000), (" two", 1500), ("\nThree", 62250)]))
    tags.save(path)
    assert local.words(tune["id"]) == "[00:01.000]<00:01.000>One<00:01.500> two\n[01:02.250]<01:02.250>Three"


def test_words_in_the_tags_of_other_files():
    class Audio:
        def __init__(self, tags):
            self.tags = tags
    assert written_words(Audio({"\xa9lyr": ["Words"]})) == "Words"
    assert written_words(Audio({"WM/Lyrics": ["Words"]})) == "Words"
    assert written_words(Audio(None)) == ""
    assert written_words(None) == ""


class TestAFileInDetail:
    def test_what_it_is(self, local, music):
        local.scan([music])
        tune = next(t for t in local.tracks() if t["title"] == "Tune 1")
        path = music / "Band" / "Record" / "01.flac"
        assert local.details(tune["id"]) == {"track": tune, "file": {
            "path": str(path), "size": path.stat().st_size, "codec": "FLAC", "rate": 44100, "bits": 8, "channels": 1, "bitrate": mutagen.File(path).info.bitrate}}

    def test_an_opened_one(self, local, music):
        song = local.open_files([music / "Someone - Loose song.ogg"])[0]
        found = local.details(song["id"])
        assert (found["track"], found["file"]["codec"], found["file"]["bits"]) == (song, "Ogg Vorbis", None)

    def test_that_is_gone(self, local, music):
        song = local.open_files([music / "Someone - Loose song.ogg"])[0]
        (music / "Someone - Loose song.ogg").unlink()
        assert local.details(song["id"]) is None and local.details("local:nothing") is None

    @pytest.mark.parametrize("name, codec, says", [
        ("MP4", "mp4a.40.2", "AAC"), ("MP4", "alac", "ALAC"), ("MP3", None, "MP3"), ("OggOpus", None, "Opus"), ("ASF", None, "WMA"), ("WAVE", None, "WAV"), ("WavPack", None, "WavPack"),
    ])
    def test_the_names_of_formats(self, name, codec, says):
        info = type("Info", (), {"codec": codec} if codec else {})()
        assert codec_name(type(name, (), {"info": info})()) == says


# ---- songs on another computer (see shares.py)

class Far:
    """A folder on another computer. Nobody may touch it other than in `wait_for`, and what is `slow` doesn't come in time."""

    def __init__(self, folder, monkeypatch):
        self.folder, self.slow, self.asked = str(folder), set(), []
        self._inside = threading.local()
        self.meet = lambda path: None
        for place, name in ((os, "scandir"), (os, "stat"), (os, "listdir"), (os.path, "isdir"), (os.path, "isfile"), (os.path, "getsize"), (module, "open")):
            def look(path, *args, look=getattr(place, name, open), name=name, **more):
                assert not str(path).startswith(self.folder) or getattr(self._inside, "yes", False), f"{name} may take forever"
                return look(path, *args, **more)
            monkeypatch.setattr(place, name, look, raising=False)

    def line_to(self, path):
        return self.folder if str(path).startswith(self.folder) else None

    def wait_for(self, path, work):
        self.asked.append(os.path.relpath(path, self.folder))
        if self.asked[-1] in self.slow:
            raise TimeoutError(errno.ETIMEDOUT, "“nas” doesn't answer")
        self.meet(self.asked[-1])
        self._inside.yes = True
        try:
            return work()
        finally:
            self._inside.yes = False


@pytest.fixture
def far(local, music, monkeypatch):
    (music / "Band" / "Record" / "cover.png").write_bytes(PNG)
    (music / "Someone - Loose song.lrc").write_text("[00:01.00]Words")
    local.shares = Far(music, monkeypatch)
    return local.shares


def test_songs_on_another_computer(local, far, music):
    assert local.scan([music]) == {"count": 3, "read": 4, "missing": {}}
    assert local.scan([music])["read"] == 0
    tune = next(t for t in local.tracks() if t["title"] == "Tune 1")
    loose = next(t for t in local.tracks() if t["title"] == "Loose song")
    assert local.cover(tune["id"][6:])[0] == PNG and local.cover(loose["id"][6:]) is None
    assert local.words(loose["id"]) == "[00:01.00]Words"
    assert local.details(tune["id"])["file"]["codec"] == "FLAC"
    assert [t["title"] for t in local.open_files([music / "Band"])] == ["Tune 1", "Tune 2"]


def test_several_of_them_are_read_at_once(local, far, music):
    """Most of the time goes by with waiting for an answer."""
    together = threading.Barrier(2)
    far.meet = lambda name: together.wait(5) if name.endswith(".flac") else None
    assert local.scan([music])["count"] == 3


def test_each_is_only_opened_once(local, far, music, monkeypatch):
    """Every time takes a while."""
    opened = []
    monkeypatch.setattr(module, "open", lambda path, *args, open=module.open, **more: opened.append((path, more)) or open(path, *args, **more))
    local.scan([music])
    assert len(opened) == 4 and {more["buffering"] for _, more in opened} == {module.READS_AHEAD}


def test_a_computer_that_no_longer_answers(local, far, music):
    local.scan([music])
    (music / "New.ogg").write_bytes((FIXTURES / "beep.ogg").read_bytes())
    (music / "Someone - Loose song.ogg").unlink()
    (music / "Lasts").mkdir()
    far.slow.add("Band")
    far.asked.clear()
    result = local.scan([music])
    assert "doesn't answer" in str(result["missing"].pop(str(music)))
    assert result == {"count": 4, "read": 1, "missing": {}}, "nothing is lost, and what was new until then is there"
    assert "Lasts" not in far.asked, "whoever goes on asking would wait each time"
    far.slow.clear()
    assert local.scan([music]) == {"count": 3, "read": 0, "missing": {}}


def test_a_song_that_takes_too_long(local, far, music):
    far.slow.add("Band/Record/01.flac")
    result = local.scan([music])
    assert (result["count"], result["missing"]) == (2, {}), "the others don't have to wait for it"
    far.slow.clear()
    assert local.scan([music])["count"] == 3


def test_nobody_waits_for_covers_words_and_details(local, far, music):
    local.scan([music])
    song = next(t["id"] for t in local.tracks() if t["title"] == "Tune 1")
    far.slow.add("Band/Record/01.flac")
    assert (local.cover(song[6:]), local.words(song)) == (None, "")
    with pytest.raises(OSError, match="doesn't answer"):
        local.details(song)
    assert [t["title"] for t in local.open_files([music / "Band"])] == ["Tune 2"]


class TestCoversFromAnotherComputer:
    """They are kept here, so that they show at once, and while the other computer is off."""

    @pytest.fixture(autouse=True)
    def pictures(self, local, far, tmp_path):
        local.pictures = Pictures(tmp_path / "covers.db")
        return local.pictures

    @pytest.fixture
    def one(self, music):
        """A song with a picture inside, and none beside it."""
        (music / "Band" / "Record" / "cover.png").rename(music / "cover.png")
        return self.give(music / "Band" / "Record" / "01.flac", PNG)

    def give(self, path, data):
        audio, picture = FLAC(path), Picture()
        picture.type, picture.mime, picture.data = 3, "image/png", data
        audio.clear_pictures()
        audio.add_picture(picture)
        audio.save()
        return path

    def cover(self, local, title="Tune 1"):
        return local.cover(next(t["id"] for t in local.tracks() if t["title"] == title)[6:])

    def test_the_second_time(self, local, far, music):
        local.scan([music])
        assert self.cover(local) == (PNG, "image/png")
        far.asked.clear()
        assert self.cover(local) == (PNG, "image/png") and not far.asked

    def test_those_inside_the_songs_are_there_after_the_scan(self, local, far, one, music):
        local.scan([music])
        far.asked.clear()
        assert self.cover(local) == (PNG, "image/png") and not far.asked

    def test_another_one(self, local, far, one, music):
        local.scan([music])
        self.give(one, ANOTHER)
        local.scan([music])
        assert self.cover(local) == (ANOTHER, "image/png")

    def test_a_song_that_is_gone(self, local, far, pictures, one, music, monkeypatch):
        local.scan([music])
        song = next(t["id"] for t in local.tracks() if t["title"] == "Tune 1")[6:]
        stamp = local._rows("SELECT stamp FROM files WHERE id=?", song)[0][0]
        assert pictures.get(song, stamp)
        one.unlink()
        local.scan([music])
        assert not pictures.get(song, stamp)

    def test_files_of_this_computer_are_not_kept_twice(self, local, pictures, music, monkeypatch):
        monkeypatch.setattr(local.shares, "line_to", lambda path: None)
        monkeypatch.setattr(pictures, "keep", None)
        monkeypatch.setattr(pictures, "get", None)
        local.scan([music])
        assert self.cover(local) == (PNG, "image/png")


def test_a_folder_that_is_not_connected(local, far, music):
    local.scan([music])
    far.slow.add(".")
    result = local.scan([music])
    assert (result["count"], result["read"], list(result["missing"])) == (3, 0, [str(music)])


def test_two_scans_come_one_after_the_other(local, far, music):
    """Or both would read all of it."""
    begun, go_on, results = threading.Event(), threading.Event(), []
    far.meet = lambda _name: (begun.set(), go_on.wait(5))
    scans = [threading.Thread(target=lambda: results.append(local.scan([music])["read"])) for _ in range(2)]
    scans[0].start()
    begun.wait(5)
    scans[1].start()
    scans[1].join(0.1)
    go_on.set()
    for scan in scans:
        scan.join()
    assert results == [4, 0]
