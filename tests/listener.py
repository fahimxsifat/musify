"""Somebody who listens to a player: with a silent sink that keeps real time, and hears how loud it is."""

import array
import math
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from musify.native import NativePlayer  # noqa: E402


class Listener:
    def __init__(self):
        self.events = []
        self.sound = []  # how loud each piece of it was; there are a hundred in a second
        Gst.init(None)
        sink = Gst.ElementFactory.make("fakesink")
        sink.set_property("sync", True)
        sink.set_property("signal-handoffs", True)
        sink.connect("handoff", self.hear)
        self.player = NativePlayer(self.emit, sink=sink)

    def emit(self, kind, data, track_id):
        self.events.append((kind, data, track_id))

    def hear(self, _sink, buffer, pad):
        kind = {"S16LE": "h", "S32LE": "i", "F32LE": "f", "F64LE": "d"}[pad.get_current_caps().get_structure(0).get_string("format")]
        full = 1 if kind in "fd" else 2 ** (8 * array.array(kind).itemsize - 1)
        parts = array.array(kind, buffer.extract_dup(0, buffer.get_size()))
        self.sound.append(math.sqrt(2 * sum(part * part for part in parts) / len(parts)) / full)

    def level(self):
        return self.sound[-1]

    def kinds(self):
        return [e[0] for e in self.events]

    def until(self, wanted, seconds=5):
        loop, found = GLib.MainLoop(), []

        def check():
            if wanted(self):
                found.append(True)
                loop.quit()
            return True
        poll = GLib.timeout_add(20, check)
        limit = GLib.timeout_add(int(seconds * 1000), lambda: loop.quit() or True)
        loop.run()
        GLib.source_remove(poll)
        GLib.source_remove(limit)
        assert found, f"never happened; events were {self.kinds()}"

    def wait(self, seconds):
        begun = time.monotonic()
        self.until(lambda _listener: time.monotonic() - begun > seconds)


def moments(listener):
    """When something happened, in seconds after the first sound."""
    seen, emit = {}, listener.player._emit

    def note(kind, data, track_id):
        seen.setdefault((kind, track_id), time.monotonic())
        emit(kind, data, track_id)
    listener.player._emit = note
    return lambda kind, track_id: seen[kind, track_id] - seen["playing", "a"]


def make(file, seconds, sound="wave=white-noise volume=0.3"):
    """A song."""
    making = Gst.parse_launch(f"audiotestsrc num-buffers={seconds * 50} samplesperbuffer=882 {sound} ! audio/x-raw,rate=44100,channels=1 ! flacenc ! filesink location={file}")
    making.set_state(Gst.State.PLAYING)
    making.get_bus().timed_pop_filtered(5 * Gst.SECOND, Gst.MessageType.EOS)
    making.set_state(Gst.State.NULL)
    return file
