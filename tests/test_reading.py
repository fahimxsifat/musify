"""Songs that are read on the side, and what GStreamer gets of them."""

import errno
import random
import threading
import time

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from musify import reading as module  # noqa: E402
from musify.reading import Reading  # noqa: E402
from musify.shares import ShareError  # noqa: E402
from tests.far_file import FarFile  # noqa: E402

KB = 1024
SILENT = ShareError("“nas” doesn't answer")


def until(wanted, seconds=5):
    end = time.monotonic() + seconds
    while not wanted():
        assert time.monotonic() < end, "that never happened"
        GLib.MainContext.default().iteration(False) or time.sleep(0.002)


def wait(seconds):
    end = time.monotonic() + seconds
    until(lambda: time.monotonic() > end, seconds + 1)


@pytest.fixture(autouse=True)
def small_blocks(monkeypatch):
    monkeypatch.setattr(module, "BLOCK", 16 * KB)
    monkeypatch.setattr(module, "ENOUGH", 32 * KB)


@pytest.fixture
def far(tmp_path):
    """200 KB that look like nothing else."""
    (tmp_path / "song").write_bytes(random.Random(1).randbytes(200 * KB))
    return FarFile(tmp_path / "song")


class Reader:
    """GStreamer reading a song to its end, or up to where it stops. It can go a certain way at a time, like a player."""

    def __init__(self, reading, blocksize=10_000):
        Gst.init(None)
        self.got = bytearray()
        self.source = Gst.Element.make_from_uri(Gst.URIType.SRC, reading.uri)
        self.source.set_property("blocksize", blocksize)
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("sync", False)
        sink.set_property("signal-handoffs", True)
        sink.connect("handoff", lambda _sink, buffer, _pad: self.got.extend(buffer.extract_dup(0, buffer.get_size())))
        self.pipeline = Gst.Pipeline.new(None)
        for element in (self.source, sink):
            self.pipeline.add(element)
        self.source.link(sink)
        reading.feed(self.source)

    def start(self):
        self.pipeline.set_state(Gst.State.PLAYING)
        return self

    def jump(self, to):
        self.pipeline.seek_simple(Gst.Format.BYTES, Gst.SeekFlags.FLUSH, to)

    def is_over(self):
        return bool(self.pipeline.get_bus().pop_filtered(Gst.MessageType.EOS))

    def stop(self):
        self.pipeline.set_state(Gst.State.NULL)


@pytest.fixture
def begin(far):
    """Begins to read, and gives the reading with what it has told."""
    made, readers = [], []

    def begin(play=False):
        reading, heard = Reading(far.open, ".flac", SILENT), []
        made.append(reading)
        reading.begin(heard.append)
        if play:
            until(lambda: "open" in heard)
            readers.append(Reader(reading).start())
            return reading, heard, readers[-1]
        return reading, heard
    yield begin
    for reader in readers:
        reader.stop()
    for reading in made:
        reading.close()
    far.go_on()


def test_gstreamer_is_told_what_kind_of_file_it_is(far, begin):
    """Or it would look for signs of that everywhere in the song, which takes a while over a network."""
    assert Reading(far.open, ".flac").uri.endswith(".flac")
    assert Reading(far.open, ".flac").uri != Reading(far.open, ".flac").uri, "but no two of them are the same"
    _reading, _heard, reader = begin(play=True)
    asked = Gst.Query.new_uri()
    assert reader.source.get_static_pad("src").query(asked) and asked.parse_uri().endswith(".flac")


def test_nothing_happens_before_it_begins(far):
    Reading(far.open)
    wait(0.05)
    assert far.opened == 0


def test_it_tells_when_it_is_open_and_when_everything_is_there(begin, far):
    reading, heard = begin()
    until(lambda: "full" in heard)
    assert heard == ["open", "full"] and reading.is_open and reading.is_full
    assert (far.opened, far.closed) == (1, 1), "whoever has what they need lets go of the file"


def test_beginning_twice_is_beginning_once(begin, far):
    reading, _heard = begin()
    again = []
    reading.begin(again.append)
    until(lambda: "full" in again)
    assert far.opened == 1


def test_gstreamer_gets_the_song_as_it_is(begin, far):
    _reading, _heard, reader = begin(play=True)
    until(reader.is_over)
    assert reader.got == far.path.read_bytes()


def test_also_when_the_network_brings_it_in_crumbs(begin, far):
    far.portion = 1000
    _reading, _heard, reader = begin(play=True)
    until(reader.is_over)
    assert reader.got == far.path.read_bytes()


def test_and_when_it_is_read_a_second_time(begin, far):
    reading, _heard, reader = begin(play=True)
    until(reader.is_over)
    reader.stop()
    second = Reader(reading).start()
    until(second.is_over)
    second.stop()
    assert second.got == far.path.read_bytes() and far.opened == 1


def test_somebody_else_can_have_it_from_memory(begin, far):
    reading, heard = begin()
    until(lambda: "full" in heard)
    other = reading.once_more()
    reading.close()
    reader = Reader(other).start()
    until(reader.is_over)
    reader.stop()
    assert reader.got == far.path.read_bytes() and far.opened == 1 and other.uri != reading.uri


def test_somebody_else_reads_it_again_if_it_is_not_there(begin, far):
    far.stuck_from = 60 * KB
    reading, heard = begin()
    until(lambda: "open" in heard)
    other, told = reading.once_more(), []
    assert not other.is_open
    far.go_on()
    other.begin(told.append)
    until(lambda: "full" in told)
    other.close()
    assert far.opened == 2


def test_a_song_that_cannot_be_opened(begin, far):
    problem = ShareError("“nas” wants a password")
    far.problems.append(problem)
    reading, heard = begin()
    until(lambda: heard)
    wait(0.05)
    assert heard == ["failed"] and reading.problem is problem and not reading.is_open and far.opened == 1


def test_something_unforeseen_is_a_problem_too(begin, far):
    far.problems.append(ValueError("what?"))
    reading, heard = begin()
    until(lambda: heard)
    assert heard == ["failed"] and reading.problem is SILENT


def test_the_first_reading_can_go_wrong(begin, far):
    far.accidents.append(OSError(errno.EIO, "Input/output error"))
    reading, heard = begin()
    until(lambda: heard)
    assert heard == ["failed"] and reading.problem is SILENT, "what the system says is of no help"


# ---- trouble on the way

def test_after_an_accident_it_is_opened_again(begin, far, monkeypatch):
    monkeypatch.setattr(module, "PAUSES", (0.05,))
    far.stuck_from = 60 * KB
    reading, heard, reader = begin(play=True)
    far.accidents += [OSError(errno.EIO, "Input/output error"), OSError(errno.EIO, "Input/output error")]
    far.go_on()
    until(reader.is_over)
    assert reader.got == far.path.read_bytes() and far.opened == 3 and "failed" not in heard
    assert reading.problem is None, "it is over"


def test_a_file_that_seems_to_end_too_early(begin, far, monkeypatch):
    """That is how some servers go away."""
    monkeypatch.setattr(module, "PAUSES", (0.05,))
    read = module.Reading._read
    seems = iter([False, True])
    monkeypatch.setattr(module.Reading, "_read", lambda self, file, number: read(self, _Ends(file) if next(seems, False) else file, number))
    _reading, _heard, reader = begin(play=True)
    until(reader.is_over)
    assert reader.got == far.path.read_bytes() and far.opened == 2


class _Ends:
    def __init__(self, file):
        self.seek, self.close = file.seek, file.close

    def read(self, _size):
        return b""


def test_when_gstreamer_has_to_wait_that_is_told(begin, far):
    far.stuck_from = 60 * KB
    _reading, heard, reader = begin(play=True)
    until(lambda: "waiting" in heard)
    far.go_on()
    until(lambda: "flowing" in heard)
    until(reader.is_over)
    assert [news for news in heard if news != "full"] == ["open", "waiting", "flowing"]
    assert reader.got == far.path.read_bytes()


def test_a_short_wait_is_not_worth_mentioning(begin, far):
    far.pause = 0.02
    _reading, heard, reader = begin(play=True)
    until(reader.is_over)
    assert "waiting" not in heard


def test_it_only_goes_on_when_there_is_enough(begin, far, monkeypatch):
    monkeypatch.setattr(module, "ENOUGH", 64 * KB)
    far.stuck_from = 48 * KB
    _reading, heard, reader = begin(play=True)
    until(lambda: "waiting" in heard)
    far.pause = 0.1
    far.go_on()
    until(lambda: len(reader.got) > 50 * KB)
    assert "flowing" not in heard, "the first of it has come, but the next moment there would be nothing again"
    until(lambda: "flowing" in heard)


def test_the_end_is_read_right_after_the_beginning(begin, far):
    """Many kinds of files have something there that GStreamer wants to see before the music begins."""
    _reading, heard = begin()
    until(lambda: "full" in heard)
    assert far.read_at == [number * 16 * KB for number in (0, 12, *range(1, 12))]


def test_what_is_needed_now_is_read_first(begin, far):
    far.pause = 0.02
    _reading, _heard, reader = begin(play=True)
    before = len(far.read_at)
    reader.jump(128 * KB)
    until(lambda: len(far.read_at) > before + 4)
    assert 128 * KB in far.read_at[before:before + 2], "apart from what was under way"
    until(lambda: len(far.read_at) == 13)
    assert sorted(far.read_at) == [number * 16 * KB for number in range(13)], "and then the rest, each part once"


def test_a_jump_in_the_middle_of_waiting(begin, far):
    """What GStreamer had asked for before is of no use any more."""
    far.stuck_from = 100 * KB
    _reading, heard, reader = begin(play=True)
    until(lambda: "waiting" in heard)
    before = len(reader.got)
    reader.jump(20 * KB)
    until(lambda: "flowing" in heard)
    until(lambda: len(reader.got) - before >= 60 * KB)
    assert reader.got[before:before + 60 * KB] == far.path.read_bytes()[20 * KB:80 * KB]


# ---- big ones

def test_a_long_recording_does_not_fill_the_memory(begin, far, monkeypatch):
    monkeypatch.setattr(module, "ROOM", 6 * 16 * KB)
    most = []
    keep = module.Reading._keep
    monkeypatch.setattr(module.Reading, "_keep", lambda self, *block: keep(self, *block) or most.append(len(self._blocks)))
    reading, heard = begin()
    until(lambda: "full" in heard)
    assert len(reading._blocks) == 6 and len(far.read_at) == 6, "three quarters of the room, and the end"
    reader = Reader(reading).start()
    until(reader.is_over)
    assert reader.got == far.path.read_bytes() and max(most) == 7
    reader.jump(0)
    until(reader.is_over)
    reader.stop()
    assert reader.got[200 * KB:] == far.path.read_bytes() and max(most) == 7


def test_gstreamer_gets_more_than_there_is_room_for_if_it_wants_that_in_one_go(begin, far, monkeypatch):
    """A big picture in front of the music, for example."""
    monkeypatch.setattr(module, "ROOM", 4 * 16 * KB)
    reading, heard = begin()
    until(lambda: "open" in heard)
    reader = Reader(reading, blocksize=130 * KB).start()
    until(reader.is_over)
    reader.stop()
    assert reader.got == far.path.read_bytes()


# ---- when nobody needs it any more

def test_after_closing_nothing_is_told(begin, far):
    far.stuck_from = 60 * KB
    reading, heard, reader = begin(play=True)
    until(lambda: "waiting" in heard)
    reader.stop()
    told = list(heard)
    reading.close()
    assert not reading._blocks, "the memory is free at once"
    far.go_on()
    until(lambda: far.closed == 1)
    wait(0.05)
    assert heard == told and not reading._blocks


def test_closing_does_not_wait_for_a_file_that_is_stuck(begin, far):
    far.stuck_from = 0
    reading, heard = begin()
    until(lambda: far.read_at)
    begun = time.monotonic()
    reading.close()
    assert time.monotonic() - begun < 0.05
    far.go_on()
    until(lambda: far.closed == 1)
    assert heard == []


def test_closing_ends_the_thread(begin, far, monkeypatch):
    monkeypatch.setattr(module, "PAUSES", (30,))
    before = threading.active_count()
    far.stuck_from = 60 * KB
    reading, _heard = begin()
    until(lambda: len(far.read_at) > 3)
    far.accidents.append(OSError(errno.EIO, "Input/output error"))
    far.go_on()
    until(lambda: reading.problem)
    assert threading.active_count() == before + 1, "it waits for half a minute before the next try"
    reading.close()
    until(lambda: threading.active_count() == before)
