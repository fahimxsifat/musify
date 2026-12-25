// SPDX-License-Identifier: MIT
// What makes the sound: YouTube's own player, this computer's for files, or a TV.
// All of them give Player the same controls and tell it what happens through `on(type, data, id)`.

const [UNSTARTED, ENDED, PLAYING, PAUSED, BUFFERING] = [-1, 0, 1, 2, 3]; // YouTube's numbers
const NEWS = { [PLAYING]: 'playing', [PAUSED]: 'paused', [BUFFERING]: 'buffering' };
const OPENING_TAKES_AT_MOST = 10000; // milliseconds
const JUMP_TAKES_AT_MOST = 4000;
const CLOSE_ENOUGH = 1.5; // seconds
const FADE_STEP = 50; // milliseconds
const SPEED_AGAIN_AFTER = 2000;
const NEAR_THE_END = 3; // seconds
const TV_GOES_ON_WITHIN = 4000; // milliseconds, to the next song
const TV_STAYS_SILENT = 3000; // after that somebody has closed the video
const TV_BEGINS_WITHIN = 25000;
const TV_NEWS_TAKES = 3000; // what it says so soon after a wish may be older than the wish
const NOBODY_LOOKED = 30000; // for so long only when the computer was asleep

const repeat = (milliseconds, run) => {
  const timer = setInterval(run, milliseconds);
  return () => clearInterval(timer);
};

// Which of the captions somebody wants who likes to read this language best.
function fitting(captions, language) {
  const base = (code) => code.split('-')[0];
  return captions.find((one) => one.code === language) || captions.find((one) => language && base(one.code) === base(language))
    || captions.find((one) => one.usual) || captions[0];
}

class YouTubeEngine {
  // `open(id, {start, autoplay}, events)` puts YouTube's player on the page and resolves with it.
  constructor({ open, now = () => performance.now(), every = repeat, online = () => navigator.onLine !== false }) {
    this.open = open;
    this.now = now;
    this.every = every;
    this.online = online;
    this.on = () => {};
    this.loudness = 1;
    this.share = 1; // how far the volume is open: it moves evenly while a song fades
    this.hold = () => {}; // stops that
    this.speed = 1;
    this.wanted = null; // {id, start, play}: what should be playing, whatever the player says
    this.player = null;
    this.opening = null;
    this.ready = false;
    this.old = false; // whether another player has to take its place
    this.advert = null; // true, false, or null while nobody has looked; set from outside
    this.target = null;
    this.captions = []; // what there is for this video
    this.language = null; // of the captions; '' leaves it to YouTube, null shows none
  }

  // ---- controls

  load(track, { start = 0, play = true } = {}) {
    this.wanted = { id: track.id, start, play };
    this.lastState = null;
    this.toldSpeedAt = -Infinity;
    this.started = false; // whether it has made a sound yet
    this.finished = false;
    this.advert = null;
    this.captions = [];
    this.aim(start);
    if (this.ready && !this.old) this.give();
    else if (this.old || !this.opening || this.now() - this.openedAt > OPENING_TAKES_AT_MOST) this.start();
  }

  // Somebody else is signed in at YouTube now, which it only notices when it is opened. The song that plays may end first.
  renew() { this.old = true; }

  play() {
    if (this.wanted) this.wanted.play = true;
    if (this.ready) this.player.playVideo();
  }

  pause() {
    if (this.wanted) this.wanted.play = false;
    if (this.ready) this.player.pauseVideo();
  }

  stop() {
    this.wanted = null;
    this.advert = null;
    if (this.ready) this.player.stopVideo();
  }

  seek(seconds) {
    if (!this.wanted) return;
    this.aim(seconds);
    if (this.started) { this.player.seekTo(seconds, true); return; }
    // Until its first sound the player loses jumps, so it is given the song again instead.
    this.wanted.start = seconds;
    if (this.ready) this.give();
  }

  nudge() { if (this.ready) this.player.playVideo(); }

  setVolume(loudness) {
    this.loudness = loudness;
    if (!this.ready) return;
    const heard = loudness * Math.sin(this.share * Math.PI / 2); // so that two songs which overlap are as loud as one
    const percent = heard > 0 ? Math.max(1, Math.round(heard * 100)) : 0;
    if (percent !== this.percent) this.player.setVolume(percent);
    this.percent = percent;
  }

  // To 0, silence, or 1, the volume that was asked for.
  fade(share, seconds = 0) {
    this.hold();
    const from = this.share;
    const begun = this.now();
    const step = () => {
      const done = seconds ? Math.min(1, (this.now() - begun) / 1000 / seconds) : 1;
      this.share = from + (share - from) * done;
      this.setVolume(this.loudness);
      if (done === 1) this.hold();
    };
    if (seconds) this.hold = this.every(FADE_STEP, step);
    step();
  }

  setSpeed(speed) {
    this.speed = speed;
    this.toldSpeedAt = -Infinity;
    this.keepSpeed();
  }

  // Its player goes back to the usual speed with every song.
  keepSpeed() {
    if (!this.isCurrent() || this.player.getPlaybackRate() === this.speed || this.now() - this.toldSpeedAt < SPEED_AGAIN_AFTER) return;
    this.toldSpeedAt = this.now();
    this.player.setPlaybackRate(this.speed);
  }

  follow() {} // only files can do that

  setCaptions(language) {
    this.language = language;
    this.showCaptions();
  }

  showCaptions() {
    if (!this.captions.length) return;
    const best = this.language !== null && fitting(this.captions, this.language);
    this.player.setOption('captions', 'track', best ? { languageCode: best.code, kind: best.kind } : {});
  }

  // The player learns what there is while it loads a video, and would show it without being asked. Its list leaves out
  // captions that were made automatically: when there are no others, they are what it calls the usual ones.
  findCaptions() {
    const option = (name) => this.player.getOption?.('captions', name) || null;
    if (!this.isCurrent()) return;
    const usual = option('track');
    const all = [...(option('tracklist') || [])];
    const isUsual = (one) => one.languageCode === usual?.languageCode && one.kind === usual.kind;
    if (usual?.languageCode && !all.some(isUsual)) all.push(usual);
    const captions = all.map((one) => ({ code: one.languageCode, name: one.displayName, kind: one.kind || '', usual: isUsual(one) }));
    if (JSON.stringify(captions) === JSON.stringify(this.captions)) return;
    this.captions = captions;
    this.showCaptions();
    this.on('captions', captions, this.wanted.id);
  }

  // ---- what the player says

  time() {
    this.look();
    const known = this.isCurrent();
    const dur = (known && this.player.getDuration()) || 0;
    const pos = known ? this.player.getCurrentTime() : undefined;
    if (this.target === null) return { pos: pos ?? 0, dur };
    const since = this.now() - this.aimedAt;
    const settled = known && this.player.getPlayerState() === PLAYING && since > JUMP_TAKES_AT_MOST;
    const near = (place) => Math.abs(pos - place) < CLOSE_ENOUGH;
    if (pos !== undefined && (settled || near(this.target) || near(this.target + since / 1000 * this.speed))) {
      this.target = null;
      return { pos, dur };
    }
    return { pos: this.target, dur };
  }

  waiting() {
    if (!this.wanted || this.advert) return false;
    if (!this.isCurrent()) return true;
    const state = this.player.getPlayerState();
    return state === BUFFERING || (state === UNSTARTED && this.advert === false);
  }

  // The player answers for the old song until it has caught up with the new one.
  isCurrent() {
    if (!this.ready || !this.wanted) return false;
    const address = this.player.getVideoUrl() || '';
    return new URLSearchParams(address.split('?')[1]).get('v') === this.wanted.id;
  }

  aim(seconds) {
    this.target = seconds;
    this.aimedAt = this.now();
  }

  // Passes on what changed. Also called from `time`, in case a message got lost.
  look() {
    if (!this.isCurrent()) return;
    const state = this.player.getPlayerState();
    if (state === PLAYING) this.keepSpeed();
    if (state === this.lastState) return;
    this.lastState = state;
    if (state === PLAYING || state === PAUSED) this.started = true;
    if (NEWS[state]) this.on(NEWS[state], null, this.wanted.id);
    else if (state === ENDED && !this.finished) {
      this.finished = true;
      this.on('ended', null, this.wanted.id);
    }
  }

  failed() {
    if (!this.wanted) return;
    const offline = { reason: 'offline', message: tr("Can't reach YouTube. Check your internet connection, then press play.") };
    this.on('error', this.opening && this.online() ? { reason: 'refused' } : offline, this.wanted.id);
  }

  // ---- opening it

  async start() {
    if (this.player) this.player.destroy();
    this.player = null;
    this.ready = this.old = false;
    const first = { ...this.wanted };
    const attempt = {};
    this.opening = attempt;
    this.openedAt = this.now();
    const ifCurrent = (react) => (event) => { if (this.opening === attempt) react(event); };
    try {
      const player = await this.open(first.id, { start: first.start, autoplay: first.play }, {
        onReady: ifCurrent(() => this.becomeReady(first)),
        onStateChange: ifCurrent(() => this.look()),
        onApiChange: ifCurrent(() => this.findCaptions()),
        onError: ifCurrent(() => this.failed()),
      });
      if (this.opening === attempt) this.player = player; else player.destroy();
    } catch {
      if (this.opening !== attempt) return;
      this.opening = null;
      this.failed();
    }
  }

  becomeReady(first) {
    this.ready = true;
    this.percent = null;
    this.setVolume(this.loudness);
    if (!this.wanted) this.player.stopVideo();
    else if (this.wanted.id !== first.id || this.wanted.start !== first.start) this.give();
    else if (this.wanted.play !== first.play) this.player[this.wanted.play ? 'playVideo' : 'pauseVideo']();
  }

  give() {
    const { id, start, play } = this.wanted;
    this.player[play ? 'loadVideoById' : 'cueVideoById']({ videoId: id, startSeconds: start });
  }
}

class NativeEngine {
  // `send(command, ...values)` reaches the part of the app that plays files.
  constructor({ send, now = () => performance.now() }) {
    this.send = send;
    this.now = now;
    this.on = () => {};
    this.advert = false;
    this.state = 'idle';
    this.patient = false; // it fetches a file from another computer, and says itself when there is no hope
    this.speed = 1;
    this.set(0, 0);
  }

  set(pos, dur) {
    this.pos = pos;
    this.dur = dur;
    this.at = this.now();
  }

  load(track, { start = 0, play = true } = {}) {
    this.id = track.id;
    this.next = null;
    this.state = play ? 'loading' : 'paused';
    this.patient = false;
    this.set(start, 0);
    this.send('load', track.id, start, play);
  }

  play() { this.send('play'); }
  pause() { this.send('pause'); }
  nudge() { this.send('play'); }
  setVolume(loudness) { this.send('volume', loudness); }
  fade(share, seconds = 0) { this.send('fade', share, seconds); }
  hold() { this.send('hold'); }

  // The song that is to come without a gap, or null.
  follow(track) {
    const id = track?.id || null;
    if (id !== this.next) this.send('follow', id);
    this.next = id;
  }

  setSpeed(speed) {
    this.set(this.time().pos, this.dur);
    this.speed = speed;
    this.send('speed', speed);
  }

  stop() {
    this.state = 'idle';
    this.next = null;
    this.id = null;
    this.send('stop');
  }

  seek(seconds) {
    this.set(seconds, this.dur);
    this.send('seek', seconds);
  }

  time() {
    const since = this.state === 'playing' ? (this.now() - this.at) / 1000 * this.speed : 0;
    return { pos: this.pos + since, dur: this.dur };
  }

  waiting() { return this.state === 'loading'; }

  hear(kind, data, id) {
    if (kind === 'next' && data.after === this.id) {
      this.id = id;
      this.next = null;
      this.set(0, 0);
      this.on('next', id, data.after);
    }
    if (id !== this.id || kind === 'next') return;
    if (kind === 'time') { this.set(data.pos, data.dur); return; }
    this.set(this.time().pos, this.dur);
    this.patient = kind === 'buffering';
    this.state = this.patient ? 'loading' : kind === 'playing' || kind === 'paused' ? kind : 'idle';
    this.on(kind, data, id);
  }
}

// A TV with the YouTube app. It goes on from one song to the next by itself, and everybody in the room can use it too.
class ScreenEngine {
  // `send(command, values)` reaches it.
  constructor({ send, now = () => performance.now(), clock = () => Date.now() }) {
    this.send = send;
    this.now = now;
    this.clock = clock;
    this.on = () => {};
    this.speed = 1;
    this.patient = true; // it notices itself when there is no hope
    this.advert = false;
    this.missing = false; // whether nobody can reach it
    this.wishedAt = -Infinity; // the last time it was told to play or to pause
    this.forget();
  }

  forget() {
    this.id = null;
    this.next = null; // what it goes on with
    this.list = new Set(); // all that it was given since the last beginning
    this.state = 'idle';
    this.told = null; // the last state that the player has heard about
    this.given = false; // whether it was told to play this song, and nobody has closed it
    this.seen = false; // whether it has said something about it
    this.begun = false; // whether it has played it
    this.taken = false; // whether it plays something else
    this.silentSince = null; // when it said that nothing plays
    this.unsure = false; // whether the computer was asleep since the TV has last played
    this.lookedAt = this.clock();
    this.target = null; // where a jump goes to
    this.set(0, 0);
  }

  set(pos, dur) {
    this.pos = pos;
    this.dur = dur;
    this.at = this.now();
  }

  // ---- controls

  load(track, { start = 0, play = true } = {}) {
    const busy = this.given;
    this.forget();
    this.id = track.id;
    this.set(start, 0);
    this.state = play ? 'loading' : 'paused';
    if (play) this.give();
    else if (busy) this.send('stopVideo');
  }

  // Its list begins anew, with this song.
  give() {
    Object.assign(this, { given: true, seen: false, begun: false, taken: false, silentSince: null, target: null, toldSpeed: 1, since: this.now(), list: new Set([this.id]) });
    this.send('setPlaylist', { videoId: this.id, videoIds: this.id, currentIndex: 0, currentTime: Math.floor(this.pos) });
    if (this.next) this.add(this.next);
  }

  add(id) {
    this.list.add(id);
    this.send('addVideo', { videoId: id });
  }

  // The song that is to come next, or null. One that it has had already is given to it when its turn comes: twice in
  // one list, the TV could take the first for the second.
  follow(track) {
    let id = track?.id || null;
    if (id === this.next) return;
    if (this.list.has(id)) id = null;
    if (this.next && this.given) {
      this.list.delete(this.next);
      this.send('removeVideo', { videoId: this.next });
    }
    this.next = id;
    if (id && this.given) this.add(id);
  }

  play() {
    this.wish('loading');
    this.since = this.now();
    if (this.given) this.send('play'); else this.give();
  }

  pause() {
    this.wish('paused');
    this.send('pause');
  }

  wish(state) {
    this.set(this.where(), this.dur);
    this.state = state;
    this.told = null;
    this.wishedAt = this.now();
  }

  nudge() { this.send('play'); }

  stop() {
    if (this.given) this.send('stopVideo');
    this.forget();
  }

  seek(seconds) {
    this.set(seconds, this.dur);
    if (this.given && this.begun) {
      this.target = seconds;
      this.send('seekTo', { newTime: Math.round(seconds) });
    } else if (this.given) this.give(); // it would lose the jump
  }

  setSpeed(speed) {
    this.set(this.where(), this.dur);
    this.speed = speed;
    if (this.given && this.begun) this.tellSpeed();
  }

  // Every song begins at the usual speed.
  tellSpeed() {
    if (this.speed !== this.toldSpeed) this.send('setPlaybackSpeed', { playbackSpeed: this.speed });
    this.toldSpeed = this.speed;
  }

  // The TV's own volume, which is something else than the one of this computer.
  setLevel(volume, muted) { this.send('setVolume', { volume: Math.round(volume * 100), muted }); }
  setVolume() {}
  fade() {}
  hold() {}

  skipAdvert() { this.send('skipAd'); }

  // ---- what the TV says

  time() {
    this.look();
    return { pos: this.where(), dur: this.dur };
  }

  where() {
    const goesOn = this.state === 'playing' && !this.advert && this.silentSince === null;
    const pos = this.pos + (goesOn ? (this.now() - this.at) / 1000 * this.speed : 0);
    return this.dur ? Math.min(pos, this.dur) : pos;
  }

  waiting() { return this.state === 'loading'; }

  hear(news) {
    this.wake();
    if ('advert' in news) {
      this.set(this.where(), this.dur);
      this.advert = news.advert;
      this.since = this.now();
      if (this.id) this.on('advert', { on: news.advert, skip: news.skip }, this.id);
    } else if ('missing' in news) {
      this.missing = news.missing;
      this.since = this.now();
    } else if (news.kind && this.id) this.hearState(news);
  }

  hearState({ kind, id, pos, dur }) {
    const silent = kind === 'ended' || kind === 'stopped';
    if (id && id !== this.id) {
      if (silent || !this.given) return;
      if (id !== this.next) { this.isTaken(); return; }
      this.goOn(id);
      if (this.id !== id) return; // the player wants something else
    }
    if (silent) { this.fallSilent(pos, dur); return; }
    if (!this.given && !(this.begun && kind === 'playing')) return;
    const soon = this.now() - this.wishedAt < TV_NEWS_TAKES;
    if (this.state === 'paused' && (kind === 'buffering' || (kind === 'playing' && soon))) {
      if (kind === 'playing' && !this.begun) this.send('pause'); // that got lost while it was loading
      this.seen = this.begun = this.begun || kind === 'playing';
      return;
    }
    if (kind === 'paused' && this.state === 'loading' && this.begun && soon) return;
    Object.assign(this, { given: true, seen: true, taken: false, silentSince: null });
    this.hearPlace(pos, dur);
    if (kind === 'buffering' && this.state !== 'loading') this.since = this.now();
    this.state = kind === 'buffering' ? 'loading' : kind;
    if (kind === 'playing') {
      this.begun = true;
      this.unsure = false;
      this.tellSpeed();
    }
    this.tell(kind);
  }

  hearPlace(pos, dur) {
    const since = this.now() - this.at;
    const before = this.target !== null && since < JUMP_TAKES_AT_MOST && Math.abs(pos - this.target) > CLOSE_ENOUGH + since / 1000 * this.speed;
    if (before) { this.dur = dur || this.dur; return; } // older than the jump
    this.target = null;
    this.set(pos, dur || this.dur);
  }

  tell(kind) {
    if (kind === this.told) return;
    this.told = kind;
    this.on(kind, null, this.id);
  }

  goOn(id) {
    const before = this.id;
    Object.assign(this, { id, next: null, state: 'loading', told: null, seen: true, begun: false, silentSince: null, target: null, toldSpeed: 1, since: this.now() });
    this.set(0, 0);
    this.on('next', id, before);
  }

  // Somebody has chosen something else there. Right after a beginning, that is only the song before.
  isTaken() {
    this.taken = true;
    if (this.seen) this.leaveIt('taken');
  }

  // Nobody is to fight about a TV.
  leaveIt(why, data = null) {
    this.set(this.where(), this.dur);
    Object.assign(this, { given: false, state: 'paused', told: why, silentSince: null });
    this.on(why, data, this.id);
  }

  // Some say that while they load, too, so it only counts if nothing else comes.
  fallSilent(pos, dur) {
    if (!this.given || !this.begun || this.silentSince !== null) return;
    this.set(this.where(), dur || this.dur);
    this.silentSince = this.now();
    this.atEnd = !this.unsure && this.dur > 0 && Math.max(this.pos, pos) >= this.dur - NEAR_THE_END;
    this.look();
  }

  wake() {
    const wall = this.clock();
    if (wall - this.lookedAt > NOBODY_LOOKED) this.unsure = true;
    this.lookedAt = wall;
  }

  // Also called from `time`, because of what does not happen.
  look() {
    this.wake();
    if (this.silentSince !== null) {
      const silent = this.now() - this.silentSince;
      if (this.atEnd ? silent >= TV_GOES_ON_WITHIN || !this.next : silent >= TV_STAYS_SILENT) this.leaveIt(this.atEnd ? 'ended' : 'paused');
    } else if (this.state === 'loading' && !this.advert && !this.missing && this.now() - this.since > TV_BEGINS_WITHIN) {
      if (this.taken) this.leaveIt('taken'); else this.leaveIt('error', { reason: 'stuck' });
    }
  }
}
