# SPDX-License-Identifier: MIT
"""Plays files with GStreamer, the media framework Fedora ships."""

import math
import threading
import time

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

from .shares import Unreadable  # noqa: E402
from .sound import OUTPUT  # noqa: E402
from .words import tr  # noqa: E402

PATIENCE = 30  # seconds. A sleeping NAS takes a while until its disks turn
REPORT_EVERY = 500  # milliseconds
FADE_STEP = 20
# The volume changes with each piece of sound. Those of a FLAC file are a tenth of a second long, and as steps that could be heard.
KNOBS = ("audioconvert ! scaletempo ! audioconvert ! audioresample ! capsfilter name=form "
         "! audiobuffersplit output-buffer-duration=1/100 ! volume name=volume")
FORM = "audio/x-raw,format=F32LE,channels=[2,8]"
AUDIO_ONLY = 0x02  # never open a video window


class NativePlayer:
    """`emit(kind, data, track_id)` hears: playing, paused, time, ended, error, next when a song has followed another, and buffering
    when it has to wait for another computer. How long it does is its own affair: in the end there is an error."""

    def __init__(self, emit, sink=None):
        Gst.init(None)
        self._emit = emit
        self._track = self._source = None
        self._following = self._coming = None  # the next song and its source: as wished for, and as already begun
        self._handing_over = threading.Lock()  # from the one to the other
        self._group = None  # GStreamer's number for the song that is heard
        self._start = 0
        self._jump = False  # whether the song has yet to be brought to where it starts, or to its speed
        self._speed = 1.0
        self._loudness = 1.0
        self._share = 1.0  # how far the volume is open: it moves evenly while a song fades
        self._fading = 0
        self._wanted = False
        self._begun = False  # GStreamer has the song
        self._ready = False
        self._waits = False  # for the network
        self._patience = 0
        self._timer = 0
        # Not `playbin3`: it gets stuck at the start of one song in a hundred.
        self._pipeline = Gst.ElementFactory.make("playbin") or Gst.ElementFactory.make("playbin3")
        self._pipeline.set_property("flags", AUDIO_ONLY)
        self._pipeline.set_property("audio-sink", self._with_knobs(sink or self._loudspeaker()))
        self._pipeline.connect("about-to-finish", self._nearly_over)
        self._pipeline.connect("source-setup", lambda _pipeline, element: (self._coming[1] if self._coming else self._source).feed(element))
        bus = self._pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._heard)

    @staticmethod
    def _loudspeaker():
        """The way that every Fedora desktop offers. Left to itself, GStreamer would pick PipeWire's
        own output, and with that one in seven songs didn't start."""
        speaker = Gst.ElementFactory.make("pulsesink")
        if not speaker or speaker.set_state(Gst.State.READY) == Gst.StateChangeReturn.FAILURE:
            return Gst.ElementFactory.make("autoaudiosink")
        speaker.set_state(Gst.State.NULL)
        speaker.set_property("client-name", "Musify")
        about = Gst.Structure.new_empty("properties")
        about.set_value("media.role", "music")
        about.set_value("application.icon_name", "app.musify.Musify")
        about.set_value("target.object", OUTPUT)  # see sound.py
        about.set_value("state.restore-props", "false")  # the volume it had last; that can be the one of YouTube's player
        speaker.set_property("stream-properties", about)
        return speaker

    def _with_knobs(self, speaker):
        """Musify has a volume of its own, so the one that GNOME shows and remembers for it is only the listener's.
        And at another speed, voices keep their pitch."""
        knobs = Gst.parse_bin_from_description(KNOBS, True)
        self._volume, self._form, self._speaker = knobs.get_by_name("volume"), knobs.get_by_name("form"), speaker
        sound = Gst.Bin.new("sound")
        sound.add(knobs)
        sound.add(speaker)
        knobs.link(speaker)
        sound.add_pad(Gst.GhostPad.new("sink", knobs.get_static_pad("sink")))
        return sound

    def _open_anew(self):
        """The loudspeaker is opened for this song: in the form that it has, and where the computer plays now."""
        self._form.set_property("caps", Gst.Caps.from_string(FORM))
        if self._speaker.find_property("device"):  # it would keep to the first one, even when headphones have been plugged in
            self._speaker.set_property("device", None)

    def _keep_open(self):
        """Songs that follow take on the form of this one, or there would be a gap."""
        self._form.set_property("caps", self._speaker.get_static_pad("sink").get_current_caps())

    # ---- controls

    def load(self, track_id, source, start=0, play=True):
        """`source` is a `File` or a `Reading`. If this song has been begun to be read, that goes on."""
        for known_id, known in ((self._track, self._source), self._coming or (None, None), self._following or (None, None)):
            if known_id == track_id and known.is_good:
                source = known
        self._drop(source)
        self._track, self._source, self._start, self._wanted = track_id, source, start, play
        self._jump = start > 0 or self._speed != 1
        source.begin(lambda news: self._heard_of(source, news))
        if source.is_open:
            self._begin()
        elif play:
            self._emit("buffering", None, track_id)
        self._be_patient()

    def _begin(self):
        self._begun = True
        self._open_anew()
        self._pipeline.set_property("uri", self._source.uri)
        self._pipeline.set_state(Gst.State.PAUSED)

    def _begin_again(self, seconds):
        """GStreamer is already at the next song, and has to go back to this one."""
        self._silence()
        self._coming, self._start, self._jump = None, seconds, True
        self._begin()

    def follow(self, track_id, source=None):
        """What comes next without a gap; None for nothing. That can be changed until a few seconds before the end.
        A song doesn't follow itself: GStreamer would swallow its last moments."""
        with self._handing_over:
            before, coming = self._following, self._coming
            if any(song and song[0] == track_id and song[1].is_good for song in (before, coming)):
                return
            self._following = (track_id, source) if track_id and track_id != self._track else None
        if before:
            before[1].close()
        self._read_ahead()

    def _read_ahead(self):
        """The next song is read as soon as that takes nothing from this one."""
        if self._following and self._source and self._source.is_full:
            source = self._following[1]
            source.begin(lambda news: self._heard_of(source, news))

    def once_more(self, track_id):
        """The source of a song that has been read, for somebody else who needs it. This can be asked from any thread."""
        for song in ((self._track, self._source), self._coming, self._following):
            if song and song[0] == track_id and song[1].is_full:
                return song[1].once_more()
        return None

    def play(self):
        self._wanted = True
        self._be_patient()
        if self._source and self._is_short:
            self._emit("buffering", None, self._track)
        elif self._ready:
            self._pipeline.set_state(Gst.State.PLAYING)

    def pause(self):
        self._wanted = False
        self._be_patient()
        if self._ready and self._waits:
            self._emit("paused", None, self._track)
        elif self._ready:
            self._pipeline.set_state(Gst.State.PAUSED)

    def stop(self):
        self.hold()
        self._drop()

    def _drop(self, but=None):
        """Lets go of everything, `but` one source."""
        self._silence()
        for source in (self._source, *(song[1] for song in (self._following, self._coming) if song)):
            if source and source is not but:
                source.close()
        self._track = self._source = self._following = self._coming = None
        self._wanted = False
        self._be_patient()

    def _silence(self):
        self._report_time(False)
        self._pipeline.set_state(Gst.State.NULL)
        # Anything still in the mailbox belongs to the song that was just dropped.
        bus = self._pipeline.get_bus()
        bus.set_flushing(True)
        bus.set_flushing(False)
        self._begun, self._ready, self._waits, self._group = False, False, False, None

    def seek(self, seconds):
        self._start = seconds
        if not self._ready:
            self._jump = True
        elif following := self._coming:  # GStreamer would jump into that song
            self._begin_again(seconds)
            self._following = following
        else:
            how = Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE
            self._pipeline.seek(self._speed, Gst.Format.TIME, how, Gst.SeekType.SET, int(seconds * Gst.SECOND), Gst.SeekType.NONE, -1)

    def set_speed(self, speed):
        if speed == self._speed:
            return
        self._speed = speed
        if self._ready:
            self.seek(self._where())

    def set_volume(self, loudness):
        self._loudness = max(0.0, min(1.0, loudness))
        self._turn()

    def fade(self, share, seconds=0):
        """To 0, silence, or 1, the volume that was asked for."""
        self.hold()
        begun, origin = time.monotonic(), self._share

        def step():
            done = min(1, (time.monotonic() - begun) / seconds) if seconds else 1
            self._share = origin + (share - origin) * done
            self._turn()
            if done == 1:
                self._fading = 0
            return done < 1
        if step():
            self._fading = GLib.timeout_add(FADE_STEP, step)

    def hold(self):
        """Lets a fade stay as far as it has come."""
        if self._fading:
            GLib.source_remove(self._fading)
            self._fading = 0

    def _turn(self):
        """Two songs that overlap are together as loud as one."""
        self._volume.set_property("volume", self._loudness * math.sin(self._share * math.pi / 2))

    # ---- what happens

    def _nearly_over(self, pipeline):
        """Everything of this song has been read. (This runs on a thread of GStreamer's.)"""
        if self._jump or self._speed != 1:  # it is read again; and the next one would begin at the usual speed
            return
        with self._handing_over:
            if not self._following or not self._following[1].is_full:  # it could get stuck. Then it begins like any other
                return
            self._coming, self._following = self._following, None
        pipeline.set_property("uri", self._coming[1].uri)

    def _heard_of(self, source, news):
        """What there is to tell of a song that isn't on this computer."""
        if source is not self._source:
            return
        if news == "open":
            if not self._begun:  # it can be open before anybody is told; begun once more, it would be played twice
                self._begin()
        elif news == "full":
            self._read_ahead()
        elif news == "failed":
            self._give_up()
        else:
            self._waits = news == "waiting"
            if self._ready and self._wanted:
                if self._waits:
                    self._pipeline.set_state(Gst.State.PAUSED)
                    self._report_time(False)
                    self._emit("buffering", None, self._track)
                else:
                    self._pipeline.set_state(Gst.State.PLAYING)
        self._be_patient()

    @property
    def _is_short(self):
        """Whether there is too little of the song to go on."""
        return self._waits or not self._source.is_open

    def _be_patient(self):
        """The time runs while the listener wants to hear something and has to wait for the network."""
        waits = self._wanted and self._is_short
        if waits and not self._patience:
            self._patience = GLib.timeout_add(int(PATIENCE * 1000), self._give_up)
        elif not waits and self._patience:
            GLib.source_remove(self._patience)
            self._patience = 0

    def _give_up(self):
        track, problem = self._track, self._source.problem or self._source.silent
        self.stop()
        reason = "refused" if isinstance(problem, Unreadable) else "away"
        self._emit("error", {"reason": reason, "message": str(problem), "locked": problem.locked}, track)
        return False

    def _heard(self, _bus, message):
        if not self._track:
            return
        kind = message.type
        if kind == Gst.MessageType.ERROR:
            if self._coming:  # that was the next song, and this one isn't over
                self._coming[1].close()
                self._begin_again(self._where())
                return
            error, _details = message.parse_error()
            track = self._track
            self.stop()
            self._emit("error", {"reason": "refused", "message": tr("That file couldn't be played: {reason}", reason=error.message)}, track)
        elif kind == Gst.MessageType.EOS:
            self._report_time(False)
            self._emit("ended", None, self._track)
        elif kind == Gst.MessageType.STREAM_START:
            _known, group = message.parse_group_id()
            if self._coming and self._group not in (None, group):
                before = self._track
                self._source.close()
                (self._track, self._source), self._coming = self._coming, None
                self._emit("next", {"after": before}, self._track)
            self._group = group
        elif kind == Gst.MessageType.ASYNC_DONE and not self._ready:
            self._ready = True
            self._keep_open()
            if self._jump:
                self._jump = False
                self.seek(self._start)
            if self._wanted and not self._waits:
                self._pipeline.set_state(Gst.State.PLAYING)
        elif kind == Gst.MessageType.STATE_CHANGED and message.src == self._pipeline and self._ready:
            _old, new, pending = message.parse_state_changed()
            if pending != Gst.State.VOID_PENDING:
                return
            if new == Gst.State.PLAYING:
                self._emit("playing", None, self._track)
                self._report_time(True)
            elif new == Gst.State.PAUSED and not self._wanted:
                self._report_time(False)
                self._emit("paused", None, self._track)

    def _report_time(self, on):
        if on and not self._timer:
            self._tell_time()
            self._timer = GLib.timeout_add(REPORT_EVERY, self._tell_time)
        elif not on and self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0

    def _time(self):
        """Where the song is and how long it is, in seconds."""
        found, position = self._pipeline.query_position(Gst.Format.TIME)
        known, duration = self._pipeline.query_duration(Gst.Format.TIME)
        return position / Gst.SECOND if found else None, duration / Gst.SECOND if known else 0

    def _where(self):
        position = self._time()[0] if self._ready else None
        return self._start if position is None else position  # GStreamer doesn't know while it is on its way there

    def _tell_time(self):
        position, duration = self._time()
        if position is not None:
            self._emit("time", {"pos": position, "dur": duration}, self._track)
        return True
