// SPDX-License-Identifier: MIT
// Decides what the engines do: YouTube's player for the catalogue, and two of the system's for files,
// so that one song can begin while the last one still fades. Or a TV plays instead of this computer.
// It knows nothing about the screen; `onChange` tells the interface that something is different.

const NUDGE_AFTER = 6; // seconds without progress before a gentle push
const RELOAD_AFTER = 15;
const REVIVE_AFTER = 28;
const GIVE_UP_AFTER = 40;
const ADVERT_HINT_AFTER = 3;
const MAX_FAILURES = 5;
const COUNTS_AS_PLAYED = 30; // seconds, or half of the song
const HEARD_AFTER = 240; // the same for what Last.fm and the like are told
const WORTH_TELLING = 30; // seconds; they don't want to know about shorter ones
const UNDER_WAY = 3; // seconds heard before a failure counts as stopping part-way
const RECOVERED = 10; // seconds heard after a restart before another restart is worth trying
const MAX_CUT_SHORT = 2;
const SHORTEST_BLEND = 1; // seconds; less isn't worth it
const SILENT_END = 1; // seconds before the end of a song that has faded, YouTube gets the next one
const SURELY_SILENT = 0.1; // seconds before that, the fading is over
const RISE = 1.5; // seconds in which that one comes up
const SOUND_IS_BACK = 0.3; // seconds after a pause or a jump
const DOZING = 10; // seconds in which the music gets quiet before the sleep timer stops it
const KEEP_PLACE_EVERY = 10; // seconds of an episode
const LEVEL_SETTLES = 1500; // milliseconds in which a TV still answers to the volume before the last one
const [SLOWEST, FASTEST] = [0.5, 2];

class Player {
  constructor({ engines, queue, api, now = () => performance.now(), clock = () => Date.now() / 1000, notify = () => {} }) {
    this.engines = engines;
    this.queue = queue;
    this.api = api;
    this.now = now;
    this.clock = clock;
    this.notify = notify;
    this.onChange = () => {};
    this.revive = () => false; // restarts whatever plays YouTube; true if it is about to happen
    this.status = 'idle'; // 'idle' | 'loading' | 'playing' | 'paused'
    this.context = null;
    this.volume = 0.8;
    this.muted = false;
    this.home = null; // the same for this computer, while a TV plays
    this.knowsVolume = true; // a TV has to tell its own first
    this.levelAt = -Infinity; // when the listener has changed it
    this.autoplay = true;
    this.sleep = null; // null | 'track' | { until }
    this.dozing = false;
    this.speeds = { music: 1, talk: 1 };
    this.party = null; // when others listen along; see party.js
    this.pace = null; // the speed that everybody has then
    this.aside = null; // the listener's own music, while somebody else leads
    this.blend = 0; // seconds in which one song goes over into the next
    this.leaving = null; // the engine of the last song, while it still fades
    this.failures = 0;
    this.cuts = 0; // songs in a row that YouTube stopped part-way
    this.trouble = null; // null | 'cut short' | 'away' | 'taken' | 'only here': something the listener should read
    this.why = ''; // no computer to get the file from, in words
    this.lastTick = null;
    this.loaded = null; // what the engine plays; when something else was chosen, that is not the current song any more
    this.resetSong(0);
    for (const engine of Object.values(engines)) {
      engine.on = (type, data, id) => { if (engine === this.engine && id === this.loaded?.id) this.heard(type, data); };
    }
    this.applyVolume();
  }

  get track() { return this.queue.current?.track || null; }
  get playing() { return this.status === 'playing' || this.status === 'loading'; }
  get loudness() { return this.muted || this.onTv ? 0 : this.volume ** 2; } // ears are not linear: half way along the slider should sound about half as loud
  get speed() { return this.pace ?? this.speeds[isEpisode(this.track) ? 'talk' : 'music']; }
  get led() { return this.party?.role === 'guest'; }
  get onTv() { return this.home !== null; }
  get ownSound() { return this.home || { volume: this.volume, muted: this.muted }; }
  get canSkip() { return this.queue.hasNext || (this.led ? this.party.lead.more : this.autoplay && !!this.track && !this.isLocal()); }
  get fading() { return this.sinking || this.rise > 0 || this.now() < this.risen; }

  time() {
    if (!this.engine) return { pos: this.startAt, dur: this.track?.duration || 0 };
    const t = this.engine.time();
    return { pos: t.pos || 0, dur: t.dur || this.track?.duration || 0 };
  }

  // ---- starting songs

  resetSong(startAt) {
    this.startAt = startAt;
    this.listened = 0; // seconds
    this.through = 0; // the same in seconds of the song, which are shorter when it plays faster
    this.since = null; // when it began
    this.counted = false;
    this.told = false;
    this.maybeAdvert = false;
    this.canSkipAdvert = false; // only a TV says so
    this.reviving = false;
    this.stuckSince = this.now();
    this.lastPos = startAt;
    this.pushed = 0;
    this.restarted = false;
    this.sinceRestart = 0;
    this.overlap = 0; // seconds in which it begins while the last one fades
    this.rise = 0; // seconds in which it will come up, as soon as it can be heard
    this.risen = 0; // when it has
    this.sinking = false; // whether it fades
    this.before = null; // the version that played before this one, until this one is heard
    this.keptAt = startAt; // the place in an episode that was remembered last
    this.over = false; // whether an episode was heard to its end, or marked as played
    this.captions = []; // that YouTube has for it
  }

  // False if that isn't for the listener to decide, like everything that changes the queue.
  playList(tracks, start = 0, { context = null, at } = {}) {
    if (!tracks.length) return false;
    start ??= this.queue.shuffle ? this.queue.anywhere(tracks) : 0;
    if (!this.may('choose', { tracks, start, context, at })) return false;
    this.context = context;
    this.failures = 0;
    this.queue.play(tracks, start);
    this.startSong({ at });
    return true;
  }

  // `same` goes on counting, because it is another version of the song that was heard already.
  startSong({ at, play = true, retry = false, over = 0, rise = over, same = false } = {}) {
    const track = this.track;
    if (!track) return this.halt();
    if (this.onTv && this.isLocal()) return this.passOver(at, play);
    this.keepPlace();
    at ??= retry && this.led ? this.party.ahead('song') : isEpisode(track) ? this.api.leftAt(track) : 0;
    if (retry) rise = this.rise;
    else { this.tried = null; this.letGo(); }
    const engine = this.engineFor(track, over);
    if (over) {
      this.leaving = this.engine;
      this.goneAt = this.now() + over * 1000;
      this.leaving.fade(0, over);
    } else if (this.engine && this.engine !== engine) this.engine.stop();
    this.engine = engine;
    const { soFar } = this;
    this.resetSong(at);
    if (same) Object.assign(this, soFar);
    this.overlap = over;
    this.rise = rise;
    engine.fade(rise ? 0 : 1);
    this.trouble = null;
    this.loaded = track;
    this.status = play ? 'loading' : 'paused';
    this.applySpeed();
    engine.load(track, { start: at, play });
    this.party?.begins(at);
    this.changed();
  }

  // The current song goes on as another version of itself.
  become(track, at) {
    if (!this.may('become', { track, at })) return;
    const before = { track: this.track, at: this.time().pos };
    this.queue.replaceCurrent(track);
    this.startSong({ at, play: this.playing, same: true });
    this.before = before;
  }

  engineFor(track, over) {
    const { yt, files, spare, screen } = this.engines;
    if (this.onTv) return screen;
    if (track.source !== 'local') return yt;
    const free = [files, spare].filter((engine) => engine !== this.leaving);
    return over ? free.find((engine) => engine !== this.engine) : free.find((engine) => engine === this.engine) || free[0];
  }

  letGo() {
    this.leaving?.stop();
    this.leaving = null;
  }

  halt(at = 0) {
    this.keepPlace();
    this.letGo();
    this.engine?.stop();
    this.engine = this.loaded = this.trouble = null;
    this.status = this.track ? 'paused' : 'idle';
    this.startAt = at;
    this.changed();
  }

  changed() {
    this.wasFading = this.fading;
    if (this.engine && (this.onTv || this.isLocal())) this.engine.follow(this.followsByItself());
    this.onChange();
  }

  // Files can follow each other without a gap, if their player knows in time. A TV goes on by itself, too.
  followsByItself() {
    const next = this.queue.following?.track;
    if (!next || next.id === this.track.id || this.sleep === 'track' || this.dozing) return null;
    const can = this.onTv ? next.source !== 'local' && !(isEpisode(next) && this.api.leftAt(next)) : next.source === 'local' && !this.blendNow();
    return can ? next : null;
  }

  // ---- buttons

  // Whether the listener may do that now. If others listen along, they get to know about it.
  may(what, value) { return !this.party || this.party.asks(what, value); }

  toggle() {
    if (this.playing) this.pause(); else this.play();
  }

  play() {
    if (!this.track || (this.engine && this.status === 'playing') || !this.may('play')) return;
    this.trouble = null;
    if (!this.engine) {
      const { startAt, soFar } = this;
      this.startSong({ at: startAt || undefined });
      if (startAt) Object.assign(this, soFar); // it goes on where it was
      return;
    }
    this.status = 'loading';
    this.stuckSince = this.now();
    this.steady();
    this.engine.play();
    this.changed();
  }

  pause() {
    if (this.engine && this.playing && this.may('pause')) this.rest();
  }

  rest() {
    this.status = 'paused';
    this.letGo();
    this.engine.hold();
    this.sinking = false;
    this.engine.pause();
    this.keepPlace();
    this.changed();
  }

  next() {
    if (!this.may('next')) return;
    this.failures = 0;
    if (this.queue.next()) this.startSong();
    else if (this.autoplay && this.track && !this.isLocal() && !this.led) this.continueWithSimilar({ orGoOn: true });
  }

  previous() {
    if (!this.track || !this.may('previous')) return;
    if (this.time().pos > 3 || !this.queue.hasPrevious) { this.place(0); return; }
    this.failures = 0;
    this.queue.previous();
    this.startSong();
  }

  jump(uid) {
    if (!this.may('jump', uid)) return;
    this.failures = 0;
    if (this.queue.jump(uid)) this.startSong();
  }

  seek(seconds) {
    if (!this.track) return;
    const { dur } = this.time();
    const to = Math.max(0, dur ? Math.min(seconds, Math.max(0, dur - 1)) : seconds);
    if (this.may('seek', to)) this.place(to);
  }

  place(to) {
    const { dur } = this.time();
    if (this.engine) this.engine.seek(to); else this.startAt = to;
    if (isEpisode(this.track)) { this.over = false; this.reached(this.track, to, dur); }
    this.lastPos = to;
    this.stuckSince = this.now();
    if (this.sinking && !this.dozing) this.steady();
    this.party?.moves(to);
    this.changed();
  }

  // For the music, or for all podcasts if one of them plays.
  setSpeed(speed) {
    speed = Math.min(FASTEST, Math.max(SLOWEST, speed));
    if (!this.may('speed', speed)) return;
    if (this.pace === null) this.speeds[isEpisode(this.track) ? 'talk' : 'music'] = speed; else this.pace = speed;
    this.applySpeed();
    if (!this.dozing) this.sinking = false; // the end comes at another time
    this.changed();
  }

  applySpeed() {
    for (const engine of Object.values(this.engines)) if (engine.speed !== this.speed) engine.setSpeed(this.speed);
  }

  // ---- what comes next

  // Changes the queue with one of its own methods.
  arrange(what, ...how) {
    if (!this.may(what, how.length > 1 ? how : how[0])) return false;
    const idle = !this.track;
    this.queue[what](...how);
    if (idle && this.track) this.startSong(); else this.changed();
    return true;
  }

  // The current song goes on, and `tracks` come after it.
  follow(tracks, context) {
    if (!this.may('follow', { tracks, context })) return false;
    this.queue.follow(tracks);
    this.context = context;
    this.changed();
    return true;
  }

  // ---- while somebody else leads

  setAside(queue) {
    this.halt(this.time().pos);
    this.aside = { queue: this.queue, saved: this.save() };
    this.queue = queue;
    this.context = null;
    this.halt();
  }

  bringBack() {
    this.halt();
    const { queue, saved } = this.aside;
    this.aside = this.pace = null;
    this.queue = queue;
    this.restore(saved);
    this.applySpeed();
  }

  setPace(speed) {
    this.pace = speed;
    this.applySpeed();
  }

  // ---- on a TV

  // The music goes over to it, at its place.
  goToTv() {
    if (this.onTv) return;
    const { playing } = this;
    this.halt(this.time().pos);
    this.home = this.ownSound;
    this.muted = this.knowsVolume = false;
    this.levelAt = -Infinity;
    this.captions = [];
    this.goOn(playing);
  }

  comeHome({ play = this.playing } = {}) {
    if (!this.onTv) return;
    this.halt(this.time().pos);
    Object.assign(this, this.home, { home: null, knowsVolume: true });
    this.applyVolume();
    this.goOn(play);
  }

  goOn(play) {
    if (play && this.track) this.play(); else this.changed();
  }

  // A TV can't get at files, so the next song that isn't one has its turn.
  passOver(at, play) {
    const other = this.toCome.find((e) => e.track.source !== 'local');
    if (!other) {
      this.halt(at);
      this.trouble = 'only here';
      this.changed();
      return;
    }
    this.notify(tr("Your own files can't play in the TV's YouTube app, so they were skipped."));
    this.queue.jump(other.uid);
    this.startSong({ play });
  }

  // The TV says how loud it is.
  hearLevel(volume, muted) {
    const late = this.now() - this.levelAt < LEVEL_SETTLES && (volume !== this.volume || muted !== this.muted);
    if (!this.onTv || late) return;
    Object.assign(this, { volume, muted, knowsVolume: true });
    this.changed();
  }

  // ---- episodes of podcasts go on where they were left

  keepPlace() {
    const { loaded: track, engine } = this;
    if (!isEpisode(track) || !engine || !this.listened || this.over) return;
    const { pos, dur } = engine.time();
    this.reached(track, pos, dur || track.duration);
  }

  reached(episode, pos, dur) {
    this.keptAt = pos;
    this.api.reached(episode, Math.floor(pos), Math.round(dur || 0), heardOut(pos, dur));
  }

  // ---- volume

  setVolume(volume) { this.setLevel(Math.min(1, Math.max(0, volume)), false); }

  toggleMute() { this.setLevel(this.volume, !this.muted); }

  setLevel(volume, muted) {
    if (!this.knowsVolume) return;
    Object.assign(this, { volume, muted, levelAt: this.now() });
    if (this.onTv) this.engines.screen.setLevel(volume, muted); else this.applyVolume();
    this.changed();
  }

  applyVolume() {
    for (const engine of Object.values(this.engines)) engine.setVolume(this.loudness);
  }

  // ---- from one song to the next

  // How long before its end this song gives way to the next one, in seconds; 0 if it doesn't.
  blendNow() {
    const next = this.queue.following?.track;
    const { dur } = this.time();
    if (!this.blend || this.onTv || !next || !dur || this.sleep === 'track' || this.dozing || this.belongTogether(this.track, next) || isEpisode(this.track) || isEpisode(next)) return 0;
    const seconds = Math.min(this.blend, Math.min(dur, next.duration || Infinity) / 4 / this.speed);
    return seconds < SHORTEST_BLEND ? 0 : seconds;
  }

  // The songs of a record follow each other as they were meant to.
  belongTogether(one, other) { return !this.queue.shuffle && !!one.album?.id && one.album.id === other.album?.id; }

  left() {
    const { pos, dur } = this.time();
    return (dur - pos) / this.speed;
  }

  goOver() {
    const blend = this.blendNow();
    const left = this.left();
    if (!blend || left > blend) return;
    if (this.engineFor(this.queue.following.track, blend) !== this.engine) this.ended({ over: left });
    else if (left <= SILENT_END) this.ended({ rise: Math.min(RISE, blend / 2) }); // YouTube has only one player
    else if (!this.sinking) this.sink(Math.max(0, left - SILENT_END - SURELY_SILENT));
  }

  sink(seconds) {
    this.sinking = true;
    this.engine.fade(0, seconds);
    this.changed();
  }

  // The sound is back, unless this is the end of the song anyway.
  steady() {
    this.rise = this.risen = 0;
    this.sinking = false;
    const blend = this.blendNow();
    if (!blend || this.left() > blend) this.engine.fade(1, SOUND_IS_BACK);
  }

  // ---- news from the engines

  heard(type, data) {
    if (type === 'playing') {
      if (this.status === 'paused' && !this.may('play')) { this.engine.pause(); return; } // there are buttons in YouTube's player too
      this.status = 'playing';
      this.maybeAdvert = this.canSkipAdvert = false;
      this.trouble = null;
      this.before = null;
      this.stuckSince = this.now();
      if (this.rise) {
        this.engine.fade(1, this.rise);
        this.risen = this.now() + this.rise * 1000;
        this.rise = 0;
      }
      this.wantMore();
    } else if (type === 'paused') {
      if (this.status === 'playing' || (this.onTv && this.playing)) { this.may('pause'); this.status = 'paused'; }
    } else if (type === 'buffering') {
      if (this.status === 'playing') { this.status = 'loading'; this.stuckSince = this.now(); }
    } else if (type === 'captions') {
      this.captions = data;
    } else if (type === 'advert') {
      this.maybeAdvert = data.on;
      this.canSkipAdvert = data.on && data.skip;
    } else if (type === 'taken') { // somebody has chosen something else on the TV
      this.status = 'paused';
      this.trouble = 'taken';
    } else if (type === 'ended') {
      this.ended();
      return;
    } else if (type === 'next') {
      this.wentOn(data);
      return;
    } else if (type === 'error') {
      this.unplayable(data);
      return;
    }
    this.changed();
  }

  ended(how) {
    this.cuts = 0;
    if (isEpisode(this.track)) {
      const { dur } = this.time();
      this.reached(this.track, dur, dur);
      this.over = true;
    }
    const stopHere = this.sleep === 'track' || this.dozing;
    if (stopHere) { this.sleep = null; this.party?.rest(); }
    this.dozing = false;
    if (this.queue.next({ ended: true })) this.startSong({ play: !stopHere && !this.party?.early, ...how });
    else if (this.autoplay && !stopHere && !this.isLocal() && !this.led) this.continueWithSimilar();
    else this.halt();
  }

  // A file followed the last one by itself.
  wentOn(id) {
    if (this.queue.following?.track.id !== id || this.sleep === 'track' || this.dozing) { this.ended(); return; } // that has changed too late
    this.cuts = 0;
    this.queue.next({ ended: true });
    this.tried = this.trouble = null;
    this.resetSong(0);
    this.loaded = this.track;
    this.status = 'playing';
    this.changed();
  }

  isLocal() { return this.track?.source === 'local'; }

  // Everything that may still have its turn.
  get toCome() { return [...this.queue.upcoming, ...(this.queue.again === 'all' ? this.queue.entries.slice(0, this.queue.position) : [])]; }

  // ---- keeping the music going

  // Fetches similar songs, or the newer episodes of a podcast, shortly before the list runs out.
  wantMore() {
    if (!this.autoplay || this.led || this.queue.again !== 'off' || this.isLocal() || this.queue.upcoming.length > 1) return;
    this.fetchSimilar();
  }

  fetchSimilar() {
    const seed = this.track && songId(this.track);
    if (!seed || this.similarFor === seed) return this.similarWork || Promise.resolve();
    this.similarFor = seed;
    const found = isEpisode(this.track) ? this.api.episodesAfter(this.track) : this.api.radio(seed).then((page) => page.tracks);
    this.similarWork = found.then((tracks) => {
      if (!this.track || songId(this.track) !== seed) return;
      this.queue.addSimilar(tracks);
      this.changed();
    }).catch(() => { this.similarFor = null; });
    return this.similarWork;
  }

  // If there are none, the current song goes on or, at its end, the music stops.
  async continueWithSimilar({ orGoOn = false } = {}) {
    const { track, status } = this;
    this.status = 'loading';
    this.changed();
    await this.fetchSimilar();
    if (this.track !== track) return; // something else was chosen meanwhile
    if (this.queue.next()) this.startSong();
    else if (orGoOn && this.engine) {
      if (this.status === 'loading') this.status = status;
      this.notify(isEpisode(track) ? tr("That's the newest episode.") : tr('No similar songs were found.'));
      this.changed();
    } else this.halt();
  }

  async unplayable({ reason, message } = {}) {
    const entry = this.queue.current;
    if (!entry) return;
    if (this.before) {
      const { track, at } = this.before;
      this.notify(tr("That version doesn't play here, so it's the other one again."));
      this.queue.replaceCurrent(track);
      this.startSong({ at, same: true });
      return;
    }
    if (reason === 'away') { this.lose(entry, message); return; }
    const failed = entry.track;
    if (failed.source !== 'local' && reason !== 'offline' && this.listened >= UNDER_WAY) { this.cutShort(); return; }
    if (!this.tried) this.tried = { original: original(failed), ids: new Set(), options: null };
    const attempt = this.tried;
    attempt.ids.add(failed.id);
    if (failed.source !== 'local' && reason !== 'offline' && !isEpisode(failed)) {
      if (!attempt.ids.has(attempt.original.id)) { // something stood in for it, but now it may play itself
        this.queue.replaceCurrent(attempt.original);
        this.startSong({ retry: true });
        return;
      }
      if (!attempt.options) {
        this.status = 'loading';
        this.changed();
        attempt.options = await this.api.alternatives(attempt.original).catch(() => []);
        if (this.tried !== attempt || this.queue.current !== entry) return;
      }
      const other = attempt.options.find((t) => !attempt.ids.has(t.id));
      if (other) {
        this.queue.replaceCurrent(playedAs(attempt.original, other));
        this.startSong({ retry: true });
        return;
      }
      this.queue.replaceCurrent(attempt.original);
    }
    this.failures++;
    if (this.failures >= MAX_FAILURES || reason === 'offline') {
      this.notify(reason === 'offline' ? message : tr("Several songs in a row wouldn't play. Check your internet connection, then press play."));
      this.failures = 0;
      this.halt();
      return;
    }
    const { title } = attempt.original;
    if (this.led) this.notify(tr("“{title}” can't be played here. The next song brings you back to the others.", { title }));
    else this.notify(message || tr("“{title}” can't be played here, so it was skipped.", { title }));
    if (!this.led && this.queue.next()) this.startSong(); else this.halt();
  }

  // The computer that the file is on can't be reached, so none of its songs will play. The next one from elsewhere does, or else
  // the music waits at this place.
  async lose(entry, why) {
    const { queue, toCome: others } = this;
    const { pos } = this.time();
    this.status = 'loading';
    this.changed();
    const lost = await this.api.onSameComputer(entry.track.id, others.map((e) => e.track.id)).catch(() => []);
    if (this.queue !== queue || queue.current !== entry) return; // the listener wants something else
    const other = this.status === 'loading' && others.find((e) => !lost.includes(e.track.id));
    if (other) {
      this.notify(sentences(why, tr('Its songs were skipped.')));
      queue.jump(other.uid);
      this.startSong();
      return;
    }
    this.halt(pos);
    Object.assign(this, { trouble: 'away', why });
    this.changed();
  }

  // The listener has connected the computer that this song is on.
  found(id) {
    if (this.trouble === 'away' && this.track.id === id) this.play();
  }

  // Everything can be reached again.
  reachable() {
    if (this.trouble !== 'away') return;
    this.trouble = null;
    this.changed();
  }

  // YouTube stopped a song that was playing. Another recording would start from the beginning, so
  // this one is picked up where it was; if that doesn't help, the next song gets a turn.
  cutShort() {
    const at = Math.floor(this.time().pos || this.lastPos);
    if (!this.restarted) {
      this.reload(at);
      return;
    }
    this.cuts++;
    if (this.cuts >= MAX_CUT_SHORT || !this.queue.hasNext || this.led || isEpisode(this.track)) { // an episode is to be heard to its end
      this.halt(at);
      this.trouble = 'cut short';
      this.changed();
      return;
    }
    this.notify(tr('YouTube stopped “{title}” part-way, so it was skipped.', { title: this.track.title }));
    this.queue.next();
    this.startSong();
  }

  reload(at) {
    this.restarted = true;
    this.sinceRestart = 0;
    this.stuckSince = this.now();
    this.status = 'loading';
    this.engine.load(this.track, { start: at, play: true });
    this.changed();
  }

  // Called about twice a second.
  tick() {
    const now = this.now();
    const step = this.lastTick === null ? 0 : (now - this.lastTick) / 1000;
    this.lastTick = now;
    if (this.leaving && now >= this.goneAt) this.letGo();
    if (this.sleep?.until) this.dozeOff((this.sleep.until - now) / 1000);
    if (this.fading !== this.wasFading) this.changed();
    if (!this.engine || !this.playing) return;
    const { pos, dur } = this.time();
    const moved = pos - this.lastPos;
    this.lastPos = pos;
    if (moved > 0.05) {
      this.stuckSince = now;
      this.pushed = 0;
      this.failures = 0;
      this.sinceRestart += moved;
      if (this.sinceRestart > RECOVERED) this.restarted = false;
      if (this.maybeAdvert && !this.engine.advert) { this.maybeAdvert = false; this.changed(); }
      if (moved < (step + 1.5) * this.speed) this.countListening(moved, dur);
      if (pos - this.keptAt >= KEEP_PLACE_EVERY) this.keepPlace();
      this.goOver();
      return;
    }
    this.unstick((now - this.stuckSince) / 1000, pos);
  }

  countListening(moved, dur) {
    if (!this.since) {
      this.since = this.clock();
      this.api.began(this.track);
    }
    this.listened += moved / this.speed;
    this.through += moved;
    const half = dur > 0 && this.through >= dur / 2;
    if (!this.counted && (half || this.listened >= COUNTS_AS_PLAYED)) {
      this.counted = true;
      this.api.recordPlay(this.track, this.context);
    }
    if (!this.told && dur > WORTH_TELLING && (half || this.listened >= HEARD_AFTER)) {
      this.told = true;
      this.api.heard(this.track, this.since);
    }
  }

  get soFar() {
    const { listened, through, since, counted, told } = this;
    return { listened, through, since, counted, told };
  }

  unstick(waited, pos) {
    if (this.engine.patient) return;
    if (!this.engine.waiting()) {
      if (this.isLocal()) return;
      // YouTube is showing something of its own first. Leave it alone and say so.
      const advert = this.engine.advert || (waited > ADVERT_HINT_AFTER && pos < 0.5);
      if (advert && !this.maybeAdvert) { this.maybeAdvert = true; this.changed(); }
      return;
    }
    if (this.reviving) return;
    if (waited > GIVE_UP_AFTER && this.pushed < 4) {
      this.pushed = 4;
      this.unplayable({ reason: 'stuck' });
    } else if (waited > REVIVE_AFTER && this.pushed < 3) {
      this.pushed = 3;
      this.reviving = !this.isLocal() && this.revive();
    } else if (waited > RELOAD_AFTER && this.pushed < 2) {
      const since = this.stuckSince;
      this.reload(pos);
      this.stuckSince = since;
      this.pushed = 2;
    } else if (waited > NUDGE_AFTER && this.pushed < 1) {
      this.pushed = 1;
      this.engine.nudge();
    }
  }

  // ---- sleep timer: minutes, 'track', or null to cancel

  sleepIn(when) {
    this.sleep = when === 'track' || !when ? when || null : { until: this.now() + when * 60000 };
    if (this.dozing) {
      this.dozing = false;
      this.steady();
    }
    this.changed();
  }

  dozeOff(left) {
    if (left <= 0) {
      this.sleep = null;
      this.party?.rest();
      if (this.engine && this.playing) this.rest();
      this.dozing = false;
      this.notify(tr('Sleep timer: the music is paused. Good night.'));
      this.changed();
    } else if (left <= DOZING && !this.dozing && this.playing && this.engine) {
      this.dozing = true;
      this.sink(left);
    }
  }

  // ---- between runs

  save() {
    if (this.aside) return this.aside.saved;
    return { queue: this.queue.save(), position: Math.floor(this.time().pos), context: this.context, soFar: this.soFar };
  }

  restore(saved) {
    this.queue.load(saved?.queue);
    this.context = saved?.context || null;
    this.startAt = saved?.position || 0;
    Object.assign(this, saved?.soFar);
    this.status = this.track ? 'paused' : 'idle';
    this.changed();
  }
}
