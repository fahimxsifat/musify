import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Player, Queue } = load(['format.js', 'queue.js', 'player.js'], ['Player', 'Queue']);

const song = (id, extra = {}) => ({ type: 'track', id, title: id, artists: [{ name: 'X' }], duration: 200, ...extra });
const local = (id, extra = {}) => song(`local:${id}`, { source: 'local', ...extra });
const settle = () => new Promise((r) => setTimeout(r, 0));

class FakeEngine {
  constructor(name) { this.name = name; this.log = []; this.t = { pos: 0, dur: 200 }; this.busy = false; this.fades = []; this.next = null; this.speed = 1; }
  load(track, options) { this.id = track.id; this.log.push(`load ${track.id}@${options.start}${options.play ? '' : ' paused'}`); this.t = { pos: options.start, dur: track.duration }; }
  play() { this.log.push('play'); }
  pause() { this.log.push('pause'); }
  stop() { this.log.push('stop'); this.id = null; }
  seek(t) { this.log.push(`seek ${t}`); this.t.pos = t; }
  nudge() { this.log.push('nudge'); }
  setVolume(v) { this.volume = v; }
  fade(share, seconds = 0) { this.fades.push(`${share} in ${Math.round(seconds * 10) / 10}`); }
  hold() { this.fades.push('hold'); }
  follow(track) { this.next = track?.id || null; }
  setSpeed(speed) { this.speed = speed; }
  setLevel(volume, muted) { this.log.push(`level ${volume}${muted ? ' muted' : ''}`); }
  time() { return this.t; }
  waiting() { return this.busy; }
  emit(type, data, id = this.id) { this.on(type, data, id); }
}

function setup(options = {}) {
  const yt = new FakeEngine('yt');
  const files = new FakeEngine('files');
  const spare = new FakeEngine('spare');
  const screen = new FakeEngine('screen');
  const calls = [];
  const told = [];
  const reached = [];
  const api = {
    alternatives: async (t) => { calls.push(`alternatives ${t.id}`); return options.alternatives || []; },
    radio: async (id) => { calls.push(`radio ${id}`); return { tracks: options.similar || [], next: null }; },
    episodesAfter: async (t) => { calls.push(`after ${t.id}`); return options.newer || []; },
    leftAt: (t) => options.left?.[t.id] || 0,
    reached: (t, pos, dur, finished) => reached.push(`${t.id} ${pos}/${dur}${finished ? ' finished' : ''}`),
    recordPlay: (t, c) => calls.push(`played ${t.id}${c ? ' from ' + c.id : ''}`),
    began: (t) => told.push(`began ${t.id}`),
    heard: (t, since) => told.push(`heard ${t.id} since ${since}`),
  };
  const notices = [];
  const clock = { now: 0 };
  const p = new Player({ engines: { yt, files, spare, screen }, queue: new Queue(() => 0), api, now: () => clock.now, clock: () => 5000 + clock.now / 1000, notify: (m) => notices.push(m) });
  p.autoplay = options.autoplay || false;
  // Lets `seconds` pass; the song moves along unless it is stuck.
  const pass = (seconds, stuck = false) => {
    for (let i = 0; i < seconds * 2; i++) {
      clock.now += 500;
      const e = p.engine;
      if (!stuck && p.status === 'playing' && e) e.t.pos += 0.5 * p.speed;
      p.tick();
    }
  };
  api.onSameComputer = async (id, others) => { calls.push(`near ${id}`); return others.filter((other) => other.startsWith('local:nas')); };
  return { p, yt, files, spare, screen, calls, told, reached, notices, clock, pass };
}

const refuse = async (yt) => { yt.emit('error', { reason: 'refused' }); await settle(); };

test('a song can begin somewhere inside it', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b')], 0, { at: 124 });
  assert.equal(yt.log.at(-1), 'load a@124');
  yt.emit('playing');
  p.next();
  assert.equal(yt.log.at(-1), 'load b@0');
});

test('a catalogue song plays through YouTube, a file through the local player', () => {
  const { p, yt, files } = setup();
  p.playList([song('a'), local('b')]);
  assert.deepEqual(yt.log.slice(-1), ['load a@0']);
  p.next();
  assert.equal(yt.log.at(-1), 'stop');
  assert.equal(files.log.at(-1), 'load local:b@0');
});

test('shows loading, then playing', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  assert.equal(p.status, 'loading');
  yt.emit('playing');
  assert.equal(p.status, 'playing');
});

test('goes to the next song when one ends', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  yt.emit('ended');
  assert.equal(p.track.id, 'b');
  assert.equal(yt.log.at(-1), 'load b@0');
});

test('late news about the previous song is ignored', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b'), song('c')]);
  p.next();
  yt.emit('ended', null, 'a');
  assert.equal(p.track.id, 'b');
});

test('stops at the end of the list, ready to play it again', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  yt.emit('ended');
  assert.equal(p.status, 'paused');
  p.toggle();
  assert.equal(yt.log.at(-1), 'load a@0');
});

test('play and pause', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  p.toggle();
  assert.equal(yt.log.at(-1), 'pause');
  yt.emit('paused');
  assert.equal(p.status, 'paused');
  p.toggle();
  assert.equal(yt.log.at(-1), 'play');
});

test('previous restarts a song that is under way, and goes back when it just began', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a'), song('b')], 1);
  yt.emit('playing');
  pass(10);
  p.previous();
  assert.equal(yt.log.at(-1), 'seek 0');
  p.previous();
  assert.equal(p.track.id, 'a');
});

test('seeking stays inside the song', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  p.seek(-5);
  assert.equal(yt.log.at(-1), 'seek 0');
  p.seek(9999);
  assert.equal(yt.log.at(-1), 'seek 199');
});

test('a song that refuses to play is replaced by another upload, unnoticed', async () => {
  const { p, yt, calls, notices } = setup({ alternatives: [song('a2')] });
  p.playList([song('a'), song('b')]);
  yt.emit('error', { reason: 'refused' });
  await settle();
  assert.equal(calls[0], 'alternatives a');
  assert.equal(yt.log.at(-1), 'load a2@0');
  assert.equal(p.queue.position, 0);
  assert.deepEqual(notices, []);
});

test('a stand-in recording still knows which song it stands for', async () => {
  const { p, yt } = setup({ alternatives: [song('other')] });
  p.playList([song('a')]);
  await refuse(yt);
  assert.equal(p.track.id, 'other');
  assert.equal(p.track.was, 'a');
});

test('without another upload it says so and moves on', async () => {
  const { p, yt, notices } = setup();
  p.playList([song('a'), song('b')]);
  yt.emit('error', { reason: 'refused' });
  await settle();
  assert.equal(p.track.id, 'b');
  assert.match(notices[0], /a.*can't be played/);
});

test('every alternative is tried once before giving up', async () => {
  const { p, yt } = setup({ alternatives: [song('a2'), song('a3')] });
  p.playList([song('a'), song('b')]);
  for (let i = 0; i < 3; i++) { yt.emit('error', { reason: 'refused' }); await settle(); }
  assert.equal(p.track.id, 'b');
  assert.deepEqual(yt.log.filter((l) => l.startsWith('load')), ['load a@0', 'load a2@0', 'load a3@0', 'load b@0']);
});

test('choosing another song while an alternative is looked up wins', async () => {
  const { p, yt } = setup({ alternatives: [song('a2')] });
  p.playList([song('a')]);
  yt.emit('error', { reason: 'refused' });
  p.playList([song('z')]);
  await settle();
  assert.equal(p.track.id, 'z');
  assert.equal(yt.log.at(-1), 'load z@0');
});

test('stops after several failures in a row instead of racing through the list', async () => {
  const { p, yt, notices } = setup();
  p.playList('abcdefghij'.split('').map((id) => song(id)));
  for (let i = 0; i < 10; i++) { yt.emit('error', { reason: 'refused' }); await settle(); }
  assert.equal(p.status, 'paused');
  assert.ok(yt.log.filter((l) => l.startsWith('load')).length <= 5);
  assert.match(notices.at(-1), /Several songs/);
});

test('a stuck song is nudged, then reloaded where it was', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  pass(30);
  yt.busy = true;
  yt.emit('buffering');
  pass(7, true);
  assert.equal(yt.log.at(-1), 'nudge');
  pass(10, true);
  assert.equal(yt.log.at(-1), 'load a@30');
});

test('when reloading does not help either, the player engine is restarted', () => {
  const { p, yt, pass } = setup();
  let restarts = 0;
  p.revive = () => { restarts++; return true; };
  p.playList([song('a')]);
  yt.busy = true;
  pass(27, true);
  assert.equal(restarts, 0);
  pass(20, true);
  assert.equal(restarts, 1);
  assert.equal(p.track.id, 'a', 'and the song is not given up meanwhile');
});

test('a restart that was refused does not stop the usual giving up', async () => {
  const { p, yt, pass } = setup();
  p.revive = () => false;
  p.playList([song('a'), song('b')]);
  yt.busy = true;
  pass(41, true);
  await settle();
  assert.equal(p.track.id, 'b');
});

test('a song that never recovers is treated as unplayable', async () => {
  const { p, yt, calls, pass } = setup();
  p.playList([song('a'), song('b')]);
  yt.busy = true;
  pass(60, true);
  await settle();
  assert.ok(calls.includes('alternatives a'));
});

test('waiting for an advert to finish is not mistaken for being stuck', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a')]);
  yt.busy = false; // the player is running something, just not the song yet
  pass(45, true);
  assert.deepEqual(yt.log, ['load a@0']);
  assert.equal(p.maybeAdvert, true);
});

test('a known advert is announced at once, wherever it comes', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  pass(60);
  yt.advert = true;
  yt.emit('buffering');
  pass(1, true);
  assert.equal(p.maybeAdvert, true);
  pass(50, true);
  assert.equal(yt.log.filter((l) => l.startsWith('load')).length, 1);
  yt.advert = false;
  yt.emit('playing');
  assert.equal(p.maybeAdvert, false);
});

test('a paused song is never considered stuck', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  p.toggle();
  yt.emit('paused');
  yt.busy = true;
  pass(60, true);
  assert.equal(yt.log.at(-1), 'pause');
});

test('similar songs follow when the list runs out', async () => {
  const { p, yt, calls } = setup({ autoplay: true, similar: [song('a'), song('s1'), song('s2')] });
  p.playList([song('a')]);
  yt.emit('playing');
  await settle();
  assert.ok(calls.includes('radio a'));
  yt.emit('ended');
  assert.equal(p.track.id, 's1');
});

test('if similar songs arrive late, they still start', async () => {
  const { p, yt } = setup({ autoplay: true, similar: [song('s1')] });
  p.playList([song('a')]);
  yt.emit('playing');
  yt.emit('ended');
  await settle();
  assert.equal(p.track.id, 's1');
});

test('no similar songs with repeat on, or when switched off', async () => {
  const one = setup({ autoplay: true, similar: [song('s1')] });
  one.p.queue.repeat = 'all';
  one.p.playList([song('a')]);
  one.yt.emit('playing');
  await settle();
  assert.deepEqual(one.calls, []);
  const two = setup({ autoplay: false });
  two.p.playList([song('a')]);
  two.yt.emit('playing');
  await settle();
  assert.deepEqual(two.calls, []);
});

test('a song counts as played after half a minute, once', () => {
  const { p, yt, calls, pass } = setup();
  p.playList([song('a')], 0, { context: { type: 'album', id: 'AL', title: 'Al' } });
  yt.emit('playing');
  pass(20);
  assert.deepEqual(calls, []);
  pass(60);
  assert.deepEqual(calls, ['played a from AL']);
});

test('a short song counts after half of it', () => {
  const { p, yt, calls, pass } = setup();
  p.playList([song('a', { duration: 30 })]);
  yt.emit('playing');
  pass(16);
  assert.deepEqual(calls, ['played a']);
});

test('others are told when a song begins, and once half of it was heard', () => {
  const { p, yt, told, pass } = setup();
  p.playList([song('a'), song('b')]);
  pass(7);
  assert.deepEqual(told, [], 'it is still loading');
  yt.emit('playing');
  pass(95);
  assert.deepEqual(told, ['began a']);
  pass(100);
  assert.deepEqual(told, ['began a', 'heard a since 5007.5']);
  yt.emit('ended');
  yt.emit('playing');
  pass(1);
  assert.equal(told.at(-1), 'began b');
});

test('four minutes of a long song are enough, and very short ones are not worth telling', () => {
  const { p, yt, told, pass } = setup();
  p.playList([song('a', { duration: 3600 }), song('b', { duration: 30 })]);
  yt.emit('playing');
  pass(238);
  assert.equal(told.length, 1);
  pass(4);
  assert.match(told[1], /^heard a/);
  p.next();
  yt.emit('playing');
  pass(29);
  assert.deepEqual(told.slice(2), ['began b']);
});

test('half of a song is half of it at any speed', () => {
  const { p, yt, calls, told, pass } = setup();
  p.setSpeed(2);
  p.playList([song('a', { duration: 40 })]);
  yt.emit('playing');
  pass(11);
  assert.deepEqual(calls, ['played a']);
  assert.match(told.at(-1), /^heard a/);
});

test('a song that goes on after a restart is not told twice', () => {
  const one = setup();
  one.p.playList([song('a')]);
  one.yt.emit('playing');
  one.pass(120);
  assert.equal(one.told.length, 2);
  const two = setup();
  two.p.restore(JSON.parse(JSON.stringify(one.p.save())));
  two.p.play();
  two.yt.emit('playing');
  two.pass(75);
  assert.deepEqual([two.calls, two.told], [[], []]);
  two.yt.emit('ended');
  two.p.play();
  two.yt.emit('playing');
  two.pass(1);
  assert.deepEqual(two.told, ['began a'], 'played again, it counts again');
});

test('what was heard before a restart counts too', () => {
  const one = setup();
  one.p.playList([song('a')]);
  one.yt.emit('playing');
  one.pass(80);
  const two = setup();
  two.p.restore(JSON.parse(JSON.stringify(one.p.save())));
  two.p.play();
  two.yt.emit('playing');
  two.pass(25);
  assert.deepEqual(two.told, [`heard a since ${one.p.since}`]);
});

test('skipping ahead does not count as listening', () => {
  const { p, yt, calls, pass } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  pass(2);
  p.seek(150);
  pass(3);
  assert.deepEqual(calls, []);
});

test('volume follows how loud it sounds, and mute remembers', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  p.setVolume(0.5);
  assert.equal(yt.volume, 0.25);
  p.toggleMute();
  assert.equal(yt.volume, 0);
  p.toggleMute();
  assert.equal(yt.volume, 0.25);
  p.toggleMute();
  p.setVolume(0.8);
  assert.equal(p.muted, false);
});

test('both players get the volume', () => {
  const { p, files, spare } = setup();
  p.setVolume(1);
  p.playList([local('b')]);
  assert.deepEqual([files.volume, spare.volume], [1, 1]);
});

test('the sleep timer pauses the music', () => {
  const { p, yt, notices, pass } = setup();
  p.playList([song('a', { duration: 5000 })]);
  yt.emit('playing');
  p.sleepIn(15);
  pass(14 * 60);
  assert.equal(p.status, 'playing');
  pass(61);
  assert.equal(yt.log.at(-1), 'pause');
  assert.equal(p.sleep, null);
  assert.equal(notices.length, 1);
});

test('the sleep timer can wait for the end of the song', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  p.sleepIn('track');
  yt.emit('ended');
  assert.equal(p.track.id, 'b');
  assert.equal(p.status, 'paused');
  assert.equal(yt.log.at(-1), 'load b@0 paused');
});

test('after a restart the last song waits where it was left', () => {
  const { p, yt } = setup();
  const saved = { entries: [{ track: song('a'), from: 'context', order: 1 }, { track: song('b'), from: 'context', order: 2 }], position: 1 };
  p.restore({ queue: saved, position: 42, context: { id: 'AL' } });
  assert.equal(p.track.id, 'b');
  assert.equal(p.status, 'paused');
  assert.deepEqual(yt.log, []);
  assert.equal(p.time().pos, 42);
  p.toggle();
  assert.equal(yt.log.at(-1), 'load b@42');
});

test('seeking before pressing play after a restart', () => {
  const { p, yt } = setup();
  p.restore({ queue: { entries: [{ track: song('a'), from: 'context', order: 1 }], position: 0 }, position: 42 });
  p.seek(90);
  assert.equal(p.time().pos, 90);
  p.toggle();
  assert.equal(yt.log.at(-1), 'load a@90');
});

test('says what changed, so the screen can follow', () => {
  const { p, yt } = setup();
  let changes = 0;
  p.onChange = () => { changes++; };
  p.playList([song('a')]);
  yt.emit('playing');
  assert.ok(changes >= 2);
  const before = changes;
  p.tick();
  assert.equal(changes, before);
});

// ---- songs that stop part-way

const alternativesAsked = (calls) => calls.filter((c) => c.startsWith('alternatives')).length;

test('a song that stops part-way is picked up where it was, not started over', async () => {
  const { p, yt, calls, pass } = setup({ alternatives: [song('other')] });
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(48);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load a@48');
  assert.equal(p.status, 'loading');
  assert.equal(alternativesAsked(calls), 0);
});

test('a song that stops again at once is skipped, and says so', async () => {
  const { p, yt, notices, pass } = setup();
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(48);
  await refuse(yt);
  await refuse(yt);
  assert.equal(p.track.id, 'b');
  assert.match(notices.at(-1), /YouTube stopped “a”/);
});

test('a song that carries on after the restart gets another chance later', async () => {
  const { p, yt, pass } = setup();
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(48);
  await refuse(yt);
  yt.emit('playing');
  pass(40);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load a@88');
});

const cutShort = async ({ yt, pass }) => {
  yt.emit('playing');
  pass(48);
  await refuse(yt);
  await refuse(yt);
};

test('when a second song is cut short the music pauses with an explanation', async () => {
  const s = setup();
  s.p.playList([song('a'), song('b'), song('c')]);
  await cutShort(s);
  await cutShort(s);
  assert.equal(s.p.track.id, 'b');
  assert.equal(s.p.status, 'paused');
  assert.equal(s.p.trouble, 'cut short');
  s.p.play();
  assert.equal(s.p.trouble, null);
  assert.equal(s.yt.log.at(-1), 'load b@48');
});

test('a song heard to its end clears the record of interrupted ones', async () => {
  const s = setup();
  s.p.playList(['a', 'b', 'c', 'd'].map((id) => song(id)));
  await cutShort(s);
  s.yt.emit('playing');
  s.pass(199);
  s.yt.emit('ended');
  await cutShort(s);
  assert.equal(s.p.track.id, 'd');
  assert.equal(s.p.trouble, null);
});

test('the only song being cut short is explained at once', async () => {
  const s = setup();
  s.p.playList([song('a')]);
  await cutShort(s);
  assert.equal(s.p.trouble, 'cut short');
  assert.equal(s.p.track.id, 'a');
});

test('a jump ahead that never loads counts as being cut short, not as a refused song', async () => {
  const { p, yt, calls, notices, pass } = setup({ alternatives: [song('other')] });
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(20);
  p.seek(120);
  yt.emit('buffering');
  yt.busy = true;
  pass(16, true);
  assert.equal(yt.log.at(-1), 'load a@120');
  await refuse(yt);
  assert.equal(p.track.id, 'b');
  assert.equal(alternativesAsked(calls), 0);
  assert.match(notices.at(-1), /stopped/);
});

// ---- from one song to the next

test('the next file is announced, so that it can follow without a gap', () => {
  const { p, files } = setup();
  p.playList([local('a'), local('b'), song('c')]);
  assert.equal(files.next, 'local:b');
  p.queue.repeat = 'one';
  p.changed();
  assert.equal(files.next, null, 'a song starts again by itself');
  p.queue.repeat = 'off';
  p.sleepIn('track');
  assert.equal(files.next, null, 'the music stops here');
  p.sleepIn(null);
  p.queue.next();
  p.startSong();
  assert.equal(files.next, null, 'what follows is no file');
});

test('a file that followed by itself is the current song', () => {
  const { p, files, calls, pass } = setup();
  let changes = 0;
  p.playList([local('a'), local('b'), local('c')]);
  files.emit('playing');
  pass(199);
  p.onChange = () => { changes++; };
  files.t = { pos: 0, dur: 200 };
  files.emit('next', 'local:b');
  assert.equal(p.track.id, 'local:b');
  assert.equal(p.status, 'playing');
  assert.equal(files.log.length, 1, 'and is not loaded again');
  assert.equal(files.next, 'local:c');
  assert.equal(changes, 1);
  files.id = 'local:b';
  pass(40);
  assert.deepEqual(calls, ['played local:a', 'played local:b']);
  files.emit('ended');
  assert.equal(files.log.at(-1), 'load local:c@0', 'news about it are heard');
});

test('when another file followed than is wanted by now, the right one starts', () => {
  const { p, files } = setup();
  p.playList([local('a'), local('b'), local('c')]);
  files.emit('playing');
  p.queue.remove(p.queue.upcoming[0].uid); // too late for the player
  files.emit('next', 'local:b');
  assert.equal(p.track.id, 'local:c');
  assert.equal(files.log.at(-1), 'load local:c@0');
});

test('two files overlap when songs are to fade', () => {
  const { p, files, spare, pass } = setup();
  p.blend = 6;
  p.playList([local('a'), local('b'), local('c')]);
  files.emit('playing');
  assert.equal(files.next, null);
  assert.deepEqual(files.fades, ['1 in 0']);
  pass(193.5);
  assert.equal(p.track.id, 'local:a');
  pass(0.5);
  assert.equal(p.track.id, 'local:b');
  assert.deepEqual(spare.log, ['load local:b@0']);
  assert.deepEqual(files.fades.slice(1), ['0 in 6']);
  assert.deepEqual(spare.fades, ['0 in 0']);
  assert.ok(p.fading && p.overlap === 6);
  spare.emit('playing');
  assert.deepEqual(spare.fades.slice(1), ['1 in 6']);
  assert.ok(!files.log.includes('stop'));
  pass(6.5);
  assert.equal(files.log.at(-1), 'stop', 'the old song is over');
  assert.ok(!p.fading);
  pass(188);
  assert.deepEqual([p.track.id, files.log.at(-1)], ['local:c', 'load local:c@0'], 'and back again');
});

test('a file and a song from YouTube overlap too', () => {
  const { p, yt, files, pass } = setup();
  p.blend = 4;
  p.playList([song('a'), local('b')]);
  yt.emit('playing');
  pass(196);
  assert.deepEqual([yt.fades.at(-1), files.log.at(-1)], ['0 in 4', 'load local:b@0']);
});

test('YouTube has one player, so its songs fade out and in', () => {
  const { p, yt, pass } = setup();
  p.blend = 5;
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(195);
  assert.equal(yt.fades.at(-1), '0 in 3.9', 'surely silent when the last second begins');
  assert.equal(p.track.id, 'a');
  assert.ok(p.fading);
  pass(4);
  assert.equal(p.track.id, 'b', 'the last second is silent anyway');
  assert.equal(yt.fades.at(-1), '0 in 0');
  yt.emit('playing');
  assert.equal(yt.fades.at(-1), '1 in 1.5');
});

test('songs of a record follow each other as they were meant to', () => {
  const on = (id, album) => local(id, { album: { id: album, name: album } });
  const { p, files, pass } = setup();
  p.blend = 6;
  p.playList([on('a', 'A'), on('b', 'A'), on('c', 'B')]);
  files.emit('playing');
  assert.equal(files.next, 'local:b');
  pass(198);
  assert.equal(p.track.id, 'local:a');
  p.queue.shuffle = true; // then it is no record any more
  p.changed();
  assert.equal(files.next, null);
});

test('short songs fade shortly, and very short ones not at all', () => {
  const { p, files, spare, pass } = setup();
  p.blend = 12;
  p.playList([local('a', { duration: 20 }), local('b', { duration: 3 }), local('c')]);
  files.emit('playing');
  assert.equal(files.next, 'local:b', 'a quarter of three seconds is not worth it');
  files.emit('ended');
  files.emit('playing');
  files.emit('ended');
  assert.equal(p.track.id, 'local:c');
  p.playList([local('a', { duration: 20 }), local('c')]);
  p.engine.emit('playing');
  pass(14.5);
  assert.equal(p.track.id, 'local:a');
  pass(0.5);
  assert.equal(p.track.id, 'local:c');
  assert.deepEqual(files.fades.at(-1), '0 in 5');
});

test('nothing fades at the end of the list, or when the music is to stop', () => {
  const { p, files, pass } = setup();
  p.blend = 6;
  p.playList([local('a'), local('b')]);
  p.sleepIn('track');
  files.emit('playing');
  pass(199);
  files.emit('ended');
  assert.equal(p.status, 'paused');
  assert.equal(p.track.id, 'local:b');
  p.play();
  files.emit('playing');
  pass(199);
  assert.ok(!files.fades.includes('0 in 6'));
});

test('jumping back out of the end brings the sound back', () => {
  const { p, yt, pass } = setup();
  p.blend = 5;
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(197);
  assert.ok(p.fading);
  p.seek(100);
  assert.equal(yt.fades.at(-1), '1 in 0.3');
  assert.ok(!p.fading);
  pass(95);
  assert.equal(yt.fades.at(-1), '0 in 3.9');
});

test('a pause while the song fades holds it there', () => {
  const { p, yt, pass } = setup();
  p.blend = 5;
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  pass(197);
  p.pause();
  yt.emit('paused');
  assert.equal(yt.fades.at(-1), 'hold');
  p.play();
  yt.emit('playing');
  pass(0.5);
  assert.equal(yt.fades.at(-1), '0 in 1.4', 'and it goes on from there');
});

test('a pause while two songs overlap leaves only the new one', () => {
  const { p, files, spare, pass } = setup();
  p.blend = 6;
  p.playList([local('a'), local('b')]);
  files.emit('playing');
  pass(194);
  spare.emit('playing');
  pass(2);
  p.pause();
  assert.equal(files.log.at(-1), 'stop');
  assert.equal(spare.log.at(-1), 'pause');
  p.play();
  assert.equal(spare.fades.at(-1), '1 in 0.3');
});

test('choosing another song ends everything that still fades', () => {
  const { p, files, spare, pass } = setup();
  p.blend = 6;
  p.playList([local('a'), local('b'), local('c')]);
  files.emit('playing');
  pass(194);
  p.next();
  assert.equal(files.log.at(-1), 'stop');
  assert.equal(spare.log.at(-1), 'load local:c@0');
  assert.equal(spare.fades.at(-1), '1 in 0');
});

test('a song that cannot come in does not end the one that goes', async () => {
  const { p, yt, files, pass } = setup({ alternatives: [song('b2')] });
  p.blend = 6;
  p.playList([local('a'), song('b')]);
  files.emit('playing');
  pass(194);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load b2@0');
  assert.ok(!files.log.includes('stop'));
  pass(6.5, true);
  assert.equal(files.log.at(-1), 'stop');
});

// ---- speed

test('another speed holds for every song, and time runs with it', () => {
  const { p, yt, files, spare, calls, pass } = setup();
  p.setSpeed(2);
  p.playList([song('a')]);
  yt.emit('playing');
  assert.deepEqual([yt.speed, files.speed, spare.speed], [2, 2, 2]);
  pass(20);
  assert.equal(p.time().pos, 40);
  assert.deepEqual(calls, [], 'twenty seconds of listening');
  pass(11);
  assert.deepEqual(calls, ['played a']);
  p.setSpeed(9);
  assert.equal(p.speed, 2);
  p.setSpeed(0);
  assert.equal(p.speed, 0.5);
});

test('fading takes as long as ever at another speed', () => {
  const { p, files, pass } = setup();
  p.blend = 6;
  p.setSpeed(2);
  p.playList([local('a'), local('b')]);
  files.emit('playing');
  pass(94);
  assert.equal(p.track.id, 'local:b');
  assert.equal(files.fades.at(-1), '0 in 6');
});

// ---- falling asleep

test('the music gets quiet before the sleep timer stops it', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a', { duration: 5000 })]);
  yt.emit('playing');
  p.sleepIn(15);
  pass(14 * 60 + 45);
  assert.deepEqual(yt.fades, ['1 in 0']);
  pass(5);
  assert.equal(yt.fades.at(-1), '0 in 10');
  pass(10);
  assert.equal(p.status, 'paused');
  yt.emit('paused');
  p.play();
  assert.equal(yt.fades.at(-1), '1 in 0.3', 'and is as loud as before in the morning');
});

test('staying awake brings the sound back', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a', { duration: 5000 })]);
  yt.emit('playing');
  p.sleepIn(1);
  pass(55);
  p.sleepIn(null);
  assert.equal(yt.fades.at(-1), '1 in 0.3');
});

test('a song that ends while the music gets quiet is the last one', () => {
  const { p, yt, pass } = setup();
  p.playList([song('a', { duration: 5000 }), song('b')]);
  yt.emit('playing');
  p.sleepIn(1);
  pass(55);
  yt.emit('ended');
  assert.equal(yt.log.at(-1), 'load b@0 paused');
  assert.equal(p.sleep, null);
});

// ---- a song and its video

const clip = { ...song('clip'), title: 'a', kind: 'video', was: 'a', duration: 300, first: { kind: 'song', duration: 200 } };

test('the song goes on as a video, and counts once', () => {
  const { p, yt, calls, told, pass } = setup();
  p.playList([song('a', { kind: 'song' }), song('b')]);
  yt.emit('playing');
  pass(40);
  p.become(clip, 40);
  assert.equal(yt.log.at(-1), 'load clip@40');
  yt.emit('playing');
  pass(100);
  assert.equal(calls.filter((call) => call.startsWith('played')).length, 1);
  assert.equal(told.filter((news) => news.startsWith('began')).length, 1);
  assert.equal(p.queue.upcoming[0].track.id, 'b', 'what comes next stays');
});

test('a paused song stays paused when it turns into a video', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  p.pause();
  yt.emit('paused');
  p.become(clip, 0);
  assert.equal(yt.log.at(-1), 'load clip@0 paused');
});

test('a video that does not play here gives way to the song, where that was', async () => {
  const { p, yt, calls, notices, pass } = setup();
  const first = song('a', { kind: 'song' });
  p.playList([first, song('b')]);
  yt.emit('playing');
  pass(50);
  p.become(clip, 0);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load a@50');
  assert.equal(p.track, first);
  assert.match(notices[0], /That version doesn't play here/);
  assert.ok(!calls.some((call) => call.startsWith('alternatives')));
});

test('once it has played, it is a song like any other', async () => {
  const { p, yt, pass } = setup({ alternatives: [song('c')] });
  p.playList([song('a')]);
  yt.emit('playing');
  pass(10);
  p.become(clip, 0);
  yt.emit('playing');
  pass(5);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load clip@5', 'it is picked up where it was');
});

test('what stood in for a song before makes way for the song itself', async () => {
  const { p, yt } = setup({ alternatives: [song('c')] });
  p.playList([{ ...song('x'), title: 'a', was: 'a' }]);
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load a@0');
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load c@0');
  assert.equal(p.track.was, 'a');
});

test('songs like these are looked for by the song itself', async () => {
  const { p, yt, calls } = setup({ autoplay: true });
  p.playList([clip]);
  yt.emit('playing');
  await settle();
  assert.deepEqual(calls.filter((call) => call.startsWith('radio')), ['radio a']);
});

// ---- podcasts

const episode = (id, extra = {}) => song(id, { kind: 'episode', duration: 3600, ...extra });

test('an episode goes on where it was left, unless a moment was chosen', () => {
  const { p, yt } = setup({ left: { a: 600 } });
  p.playList([episode('a'), episode('b')]);
  assert.equal(yt.log.at(-1), 'load a@600');
  p.next();
  assert.equal(yt.log.at(-1), 'load b@0');
  p.playList([episode('a')], 0, { at: 90 });
  assert.equal(yt.log.at(-1), 'load a@90');
  p.playList([episode('a')], 0, { at: 0 });
  assert.equal(yt.log.at(-1), 'load a@0');
});

test('how far an episode was heard is kept while it plays, at a pause, and when something else begins', () => {
  const { p, yt, reached, pass } = setup();
  p.playList([episode('a'), song('b')]);
  yt.emit('playing');
  pass(25);
  assert.deepEqual(reached.splice(0), ['a 10/3600', 'a 20/3600']);
  p.pause();
  assert.deepEqual(reached.splice(0), ['a 25/3600']);
  p.play();
  yt.emit('playing');
  pass(3);
  p.next();
  assert.deepEqual(reached.splice(0), ['a 28/3600']);
  yt.emit('playing');
  pass(30);
  p.pause();
  assert.deepEqual(reached, [], 'songs begin at the beginning');
});

test('an episode that never began to play keeps its place', () => {
  const { p, yt, reached } = setup({ left: { a: 600 } });
  p.playList([episode('a'), episode('b')]);
  yt.t = { pos: 0, dur: 0 };
  p.next();
  assert.deepEqual(reached, []);
});

test('the place is kept after a jump, also before anything plays', () => {
  const { p, yt, reached } = setup();
  p.restore({ queue: { entries: [{ track: episode('a'), from: 'context' }], position: 0 }, position: 100 });
  p.seek(1000);
  assert.deepEqual(reached.splice(0), ['a 1000/3600']);
  p.play();
  assert.equal(yt.log.at(-1), 'load a@1000');
  yt.emit('playing');
  p.seek(0);
  assert.deepEqual(reached, ['a 0/3600']);
});

test('an episode is finished shortly before its end, and at the end', () => {
  const { p, yt, reached } = setup();
  p.playList([episode('a'), episode('b')]);
  yt.emit('playing');
  p.seek(3530);
  p.seek(3550);
  assert.deepEqual(reached.splice(0), ['a 3530/3600', 'a 3550/3600 finished']);
  yt.t = { pos: 0, dur: 3600 }; // what YouTube says after the end
  yt.emit('ended');
  assert.deepEqual(reached, ['a 3600/3600 finished']);
  assert.equal(yt.log.at(-1), 'load b@0');
});

test('an episode that was marked as played stays so until the listener goes somewhere in it', () => {
  const { p, yt, reached, pass } = setup();
  p.playList([episode('a')]);
  yt.emit('playing');
  pass(3);
  p.over = true;
  pass(30);
  p.pause();
  assert.deepEqual(reached, []);
  p.seek(60);
  p.play();
  yt.emit('playing');
  pass(11);
  assert.deepEqual(reached, ['a 60/3600', 'a 70/3600']);
});

test('newer episodes follow, and no music', async () => {
  const { p, yt, calls } = setup({ autoplay: true, newer: [episode('b'), episode('c')] });
  p.playList([episode('a')]);
  yt.emit('playing');
  await settle();
  assert.deepEqual(calls, ['after a']);
  yt.emit('ended');
  assert.equal(p.track.id, 'b');
});

test('an episode is not repeated, whatever was chosen for the music', async () => {
  for (const repeat of ['all', 'one']) {
    const { p, yt } = setup({ autoplay: true });
    p.queue.repeat = repeat;
    p.playList([episode('a')]);
    yt.emit('playing');
    yt.emit('ended');
    await settle();
    assert.equal(p.status, 'paused');
    p.playList([episode('a'), song('b')]);
    yt.emit('playing');
    yt.emit('ended');
    assert.equal(p.track.id, 'b');
    yt.emit('ended');
    assert.equal(p.track.id, repeat === 'one' ? 'b' : 'a', 'the songs are');
  }
});

test('nothing changes when nothing is left to go on with', async () => {
  const { p, yt, notices } = setup({ autoplay: true });
  p.playList([episode('a')]);
  yt.emit('playing');
  p.next();
  await settle();
  assert.equal(p.status, 'playing');
  assert.equal(yt.log.at(-1), 'load a@0');
  assert.deepEqual(notices, ["That's the newest episode."]);
  p.playList([song('b')]);
  yt.emit('playing');
  p.next();
  await settle();
  assert.equal(p.status, 'playing');
  assert.equal(notices.at(-1), 'No similar songs were found.');
});

test('talk never fades into anything', () => {
  const { p, yt, pass } = setup();
  p.blend = 6;
  p.playList([episode('a'), song('b')]);
  yt.emit('playing');
  p.seek(3590);
  pass(5);
  assert.deepEqual(yt.fades, ['1 in 0']);
});

test('podcasts have a speed of their own', () => {
  const { p, yt, files } = setup();
  p.playList([song('a'), episode('b'), local('c')]);
  p.setSpeed(0.75);
  p.next();
  assert.deepEqual([p.speed, yt.speed], [1, 1]);
  p.setSpeed(1.5);
  assert.equal(yt.speed, 1.5);
  p.next();
  assert.deepEqual([p.speed, files.speed], [0.75, 0.75]);
  p.previous();
  assert.deepEqual([p.speed, yt.speed], [1.5, 1.5]);
});

test('an episode that does not play here has no other uploads', async () => {
  const { p, yt, calls, notices } = setup({ alternatives: [song('cover')] });
  p.playList([episode('a'), episode('b')]);
  await refuse(yt);
  assert.deepEqual([p.track.id, calls], ['b', []]);
  assert.match(notices[0], /“a” can't be played here/);
});

test('an episode that YouTube keeps stopping is not skipped', async () => {
  const { p, yt, pass } = setup();
  p.playList([episode('a'), episode('b')]);
  for (const _ of [1, 2]) {
    yt.emit('playing');
    pass(5);
    await refuse(yt);
  }
  assert.deepEqual([p.track.id, p.status, p.trouble], ['a', 'paused', 'cut short']);
});

test('pressing play while it plays changes nothing', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  p.play();
  assert.equal(p.status, 'playing');
  assert.deepEqual(yt.log, ['load a@0']);
});

test('the queue is changed in one place, and starts if nothing played', () => {
  const { p, yt } = setup();
  let changes = 0;
  p.onChange = () => changes++;
  assert.equal(p.arrange('add', [song('a'), song('b'), song('c')]), true);
  assert.equal(yt.log.at(-1), 'load a@0');
  const loads = yt.log.length;
  const [b, c] = p.queue.upcoming;
  changes = 0;
  p.arrange('move', c.uid, b.uid);
  assert.deepEqual(p.queue.upcoming.map((e) => e.track.id), ['c', 'b']);
  p.arrange('remove', b.uid);
  p.arrange('addNext', [song('d')]);
  assert.deepEqual(p.queue.upcoming.map((e) => e.track.id), ['d', 'c']);
  p.arrange('clearQueued');
  assert.equal(p.queue.upcoming.length, 0);
  p.arrange('setRepeat', 'all');
  p.arrange('setShuffle', true);
  assert.deepEqual([p.queue.repeat, p.queue.shuffle], ['all', true]);
  assert.equal(changes, 6);
  assert.equal(yt.log.length, loads, 'the song goes on');
});

test('songs like the current one follow it', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b')], 0, { context: { type: 'album', id: 'x' } });
  p.follow([song('a'), song('c')], { type: 'radio', id: 'a' });
  assert.deepEqual(p.queue.upcoming.map((e) => e.track.id), ['c']);
  assert.equal(p.context.type, 'radio');
  assert.deepEqual(yt.log, ['load a@0']);
});

// ---- when others listen along (see party.test.mjs for what a party does with this)

function inCompany(options = {}) {
  const made = setup(options);
  const asked = [];
  const news = [];
  const party = {
    role: 'guest', yes: true, early: false, lead: { more: true },
    asks(what, value) { asked.push(value === undefined ? what : [what, value]); return this.yes; },
    begins: (at) => news.push(`begins ${at}`), moves: (to) => news.push(`moves ${to}`), rest: () => news.push('rests'), ahead: () => 77,
  };
  return { ...made, party, asked, news };
}

test('in company, whatever the listener wants is asked for, once', () => {
  const { p, yt, party, asked } = inCompany();
  const [a, b, c] = ['a', 'b', 'c'].map((id) => song(id));
  p.party = party;
  const context = { type: 'album', id: 'x' };
  assert.equal(p.playList([a, b, c], 0, { context, at: 5 }), true);
  yt.emit('playing');
  p.pause();
  p.toggle();
  yt.emit('playing');
  p.next();
  yt.emit('playing');
  p.previous();
  p.seek(500);
  p.jump(p.queue.upcoming[1].uid);
  p.setSpeed(9);
  p.become(song('film'), 0);
  p.arrange('add', [a]);
  p.arrange('move', 4, null);
  p.arrange('clearQueued');
  assert.equal(p.follow([b], context), true);
  assert.deepEqual(asked, [['choose', { tracks: [a, b, c], start: 0, context, at: 5 }], 'pause', 'play', 'next', 'previous', ['seek', 199], ['jump', 3], ['speed', 2],
    ['become', { track: song('film'), at: 0 }], ['add', [a]], ['move', [4, null]], 'clearQueued', ['follow', { tracks: [b], context }]]);
});

test('and without a yes it does not happen', () => {
  const { p, yt, party, news } = inCompany();
  p.playList([song('a'), song('b'), song('c')], 1);
  yt.emit('playing');
  yt.t.pos = 50;
  Object.assign(p, { party });
  party.yes = false;
  const before = [...yt.log];
  p.pause();
  p.next();
  p.previous();
  p.seek(3);
  p.jump(p.queue.entries[0].uid);
  p.setSpeed(2);
  p.become(song('film'), 0);
  assert.equal(p.playList([song('x')]), false);
  assert.equal(p.follow([song('x')], null), false);
  for (const change of [['add', [song('x')]], ['addNext', [song('x')]], ['extend', [song('x')]], ['remove', 3], ['clearQueued'], ['setShuffle', true], ['setRepeat', 'one']]) {
    assert.equal(p.arrange(...change), false);
  }
  assert.deepEqual(yt.log, before);
  assert.equal(p.status, 'playing');
  assert.equal(p.speed, 1);
  assert.deepEqual(p.queue.entries.map((e) => e.track.id), ['a', 'b', 'c']);
  assert.deepEqual([p.queue.shuffle, p.queue.repeat], [false, 'off']);
  assert.deepEqual(news, []);
});

test('the buttons in YouTube\'s own player are asked for too', () => {
  const { p, yt, party, asked } = inCompany();
  p.playList([song('a')]);
  p.party = party;
  yt.emit('playing');
  assert.deepEqual(asked, [], 'that was no button');
  yt.emit('buffering');
  yt.emit('playing');
  assert.deepEqual(asked, []);
  yt.emit('paused');
  yt.emit('playing');
  assert.deepEqual(asked, ['pause', 'play']);
  assert.equal(p.status, 'playing');
  yt.emit('paused');
  party.yes = false;
  yt.emit('playing');
  assert.equal(p.status, 'paused');
  assert.equal(yt.log.at(-1), 'pause');
});

test('a party hears where songs begin, and where they are moved to', () => {
  const { p, yt, party, news } = inCompany();
  p.party = party;
  p.playList([song('a'), song('b')], 0, { at: 12 });
  yt.emit('playing');
  p.seek(100);
  p.place(120);
  yt.emit('ended');
  assert.deepEqual(news, ['begins 12', 'moves 100', 'moves 120', 'begins 0']);
});

test('who follows gets no songs of their own', async () => {
  const { p, yt, party, calls } = inCompany({ autoplay: true, similar: [song('x')] });
  p.playList([song('a')]);
  assert.equal(p.canSkip, true);
  p.party = party;
  yt.emit('playing');
  p.next();
  await settle();
  assert.equal(p.track.id, 'a');
  assert.equal(p.canSkip, true, 'the one who leads will find some');
  party.lead.more = false;
  assert.equal(p.canSkip, false);
  yt.emit('ended');
  await settle();
  assert.deepEqual(calls, []);
  assert.equal(p.status, 'paused');
  assert.equal(p.engine, null);
});

test('who follows doesn\'t skip what won\'t play here', async () => {
  const { p, yt, party, notices, calls } = inCompany();
  p.playList([song('a'), song('b')]);
  p.party = party;
  await refuse(yt);
  assert.deepEqual(calls, ['alternatives a'], 'another version of it is fine');
  assert.equal(p.track.id, 'a');
  assert.equal(p.engine, null);
  assert.equal(p.status, 'paused');
  assert.deepEqual(notices, ['“a” can\'t be played here. The next song brings you back to the others.']);
});

test('another version begins where the others are', async () => {
  const { p, yt, party } = inCompany({ alternatives: [song('z')] });
  p.playList([song('a'), song('b')]);
  p.party = party;
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load z@77');
  party.role = 'host';
  p.next();
  await refuse(yt);
  assert.equal(yt.log.at(-1), 'load z@0', 'whoever leads begins at the beginning');
});

test('who follows doesn\'t skip a song that YouTube stops', () => {
  const { p, yt, pass, party } = inCompany();
  p.playList([song('a'), song('b')]);
  p.party = party;
  for (let i = 0; i < 2; i++) {
    yt.emit('playing');
    pass(5);
    yt.emit('error', { reason: 'refused' });
  }
  assert.equal(p.track.id, 'a');
  assert.equal(p.trouble, 'cut short');
});

test('a song that is over too early waits for the others', () => {
  const { p, yt, party } = inCompany();
  p.playList([song('a'), song('b')]);
  p.party = party;
  yt.emit('playing');
  party.early = true;
  yt.emit('ended');
  assert.equal(yt.log.at(-1), 'load b@0 paused');
});

test('when the sleep timer ends the music, the party knows before it stops', () => {
  const { p, yt, pass, party, news, asked } = inCompany();
  p.playList([song('a'), song('b')]);
  yt.emit('playing');
  p.party = party;
  p.sleepIn(0.1);
  pass(8);
  assert.deepEqual(news, ['rests']);
  assert.deepEqual(asked, [], 'nobody is asked to be quiet');
  assert.equal(p.status, 'paused');
  p.party = null;
  p.play();
  yt.emit('playing');
  p.party = party;
  p.sleepIn('track');
  yt.emit('ended');
  assert.deepEqual(news, ['rests', 'rests', 'begins 0']);
});

test('one\'s own music is put aside, and comes back', () => {
  const { p, yt } = setup();
  const own = p.queue;
  p.playList([song('a'), song('b')], 0, { context: { type: 'album', id: 'x' } });
  p.setSpeed(1.5);
  yt.emit('playing');
  yt.t.pos = 42;
  p.setAside(new Queue());
  assert.equal(p.track, null);
  assert.equal(p.status, 'idle');
  assert.equal(yt.log.at(-1), 'stop');
  p.setPace(1.25);
  p.playList([song('theirs')]);
  yt.emit('playing');
  assert.equal(p.speed, 1.25);
  assert.equal(yt.speed, 1.25);
  yt.t.pos = 10;
  const saved = p.save();
  assert.deepEqual([saved.queue.entries[0].track.id, saved.position, saved.context.id], ['a', 42, 'x']);
  p.bringBack();
  assert.equal(p.queue, own);
  assert.deepEqual([p.track.id, p.status, p.time().pos, p.context.id, p.speed], ['a', 'paused', 42, 'x', 1.5]);
  assert.equal(yt.speed, 1.5);
  assert.deepEqual(p.queue.upcoming.map((e) => e.track.id), ['b']);
  p.play();
  assert.equal(yt.log.at(-1), 'load a@42');
});

// ---- files on another computer

const lost = async (engine) => { engine.emit('error', { reason: 'away', message: "“nas” doesn't answer", locked: false }); await settle(); };

test('while a file is fetched, nobody pushes', () => {
  const { p, files, pass } = setup();
  p.playList([local('nas1')]);
  files.busy = files.patient = true;
  files.emit('buffering');
  pass(100, true);
  assert.deepEqual(files.log, ['load local:nas1@0'], 'the one who fetches it knows best when there is no hope');
  assert.deepEqual([p.status, p.maybeAdvert], ['loading', false]);
});

test('a computer that is off takes all of its songs with it, and the next one from elsewhere plays', async () => {
  const { p, files, notices } = setup();
  p.playList([local('nas1'), local('nas2'), local('here'), song('a')]);
  files.emit('playing');
  await lost(files);
  assert.equal(p.track.id, 'local:here');
  assert.equal(p.status, 'loading');
  assert.deepEqual(notices, ["“nas” doesn't answer. Its songs were skipped."]);
  assert.equal(p.trouble, null);
});

test('if there is nothing else, the player waits where it was', async () => {
  const { p, files, notices, pass } = setup();
  p.playList([local('nas1'), local('nas2')]);
  files.emit('playing');
  pass(42);
  await lost(files);
  assert.deepEqual([p.track.id, p.status, p.time().pos, p.trouble, p.why], ['local:nas1', 'paused', 42, 'away', "“nas” doesn't answer"]);
  assert.deepEqual(notices, [], 'the reason stays where it can be read');
  assert.equal(files.log.at(-1), 'stop');
  p.play();
  assert.deepEqual([files.log.at(-1), p.trouble], ['load local:nas1@42', null]);
});

test('a list that repeats goes on from its beginning', async () => {
  const { p, yt, files } = setup();
  p.playList([song('a'), local('nas1'), local('nas2')], 1);
  p.queue.setRepeat('all');
  files.emit('playing');
  await lost(files);
  assert.equal(p.track.id, 'a');
  assert.equal(yt.log.at(-1), 'load a@0');
});

test('whoever chooses another song meanwhile gets that one', async () => {
  const { p, yt, files } = setup();
  p.playList([local('nas1'), local('nas2'), song('a'), song('b')]);
  files.emit('error', { reason: 'away', message: 'It is off' });
  p.jump(p.queue.upcoming[2].uid);
  await settle();
  assert.deepEqual([p.track.id, yt.log.at(-1)], ['b', 'load b@0']);
});

test('whoever pauses meanwhile finds the song where it was', async () => {
  const { p, files, notices, pass } = setup();
  p.playList([local('nas1'), song('a')]);
  files.emit('playing');
  pass(42);
  files.emit('error', { reason: 'away', message: 'It is off' });
  p.pause();
  await settle();
  assert.deepEqual([p.track.id, p.status, p.time().pos, p.trouble, p.why, notices.length], ['local:nas1', 'paused', 42, 'away', 'It is off', 0]);
  p.play();
  assert.equal(files.log.at(-1), 'load local:nas1@42');
});

test('the song goes on when its computer is back', async () => {
  const { p, files } = setup();
  p.playList([local('nas1')]);
  await lost(files);
  p.found('local:nas2');
  assert.equal(p.trouble, 'away', 'that was about another song');
  p.found('local:nas1');
  assert.deepEqual([p.status, p.trouble, files.log.at(-1)], ['loading', null, 'load local:nas1@0']);
});

test('nothing starts by itself when its computer is back', async () => {
  const { p, files } = setup();
  p.playList([local('nas1')]);
  await lost(files);
  p.reachable();
  assert.deepEqual([p.status, p.trouble, files.log.at(-1)], ['paused', null, 'stop']);
});

test('the reason goes when something else is played', async () => {
  const { p, yt, files } = setup();
  p.playList([local('nas1')]);
  await lost(files);
  p.playList([song('a')]);
  yt.emit('playing');
  assert.equal(p.trouble, null);
});

test('the captions of a video are there until the next song', () => {
  const { p, yt } = setup();
  p.playList([song('a'), song('b')]);
  assert.deepEqual(p.captions, []);
  let news = 0;
  p.onChange = () => { news++; };
  const captions = [{ code: 'en', name: 'English' }];
  yt.emit('captions', captions);
  assert.deepEqual([p.captions, news], [captions, 1]);
  assert.equal(p.status, 'loading');
  p.next();
  assert.deepEqual(p.captions, []);
});

// ---- on a TV

// Songs that play on a TV since `seconds`.
function onTv(tracks, options, seconds = 0) {
  const s = setup(options);
  s.p.playList(tracks);
  s.yt.emit('playing');
  s.pass(seconds);
  s.p.goToTv();
  s.screen.emit('playing');
  return s;
}

test('the music goes over to a TV and comes back, always at its place', () => {
  const { p, yt, screen, pass } = onTv([song('a'), song('b')], {}, 20);
  assert.equal(yt.log.at(-1), 'stop');
  assert.deepEqual(screen.log, ['load a@20']);
  assert.equal(p.onTv, true);
  pass(10);
  p.comeHome();
  assert.deepEqual(screen.log, ['load a@20', 'stop']);
  assert.equal(yt.log.at(-1), 'load a@30');
  assert.equal(p.status, 'loading');
  assert.equal(p.onTv, false);
  p.comeHome();
  assert.equal(yt.log.at(-1), 'load a@30');
});

test('music that is paused stays paused on its way', () => {
  const { p, yt, screen, pass } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  pass(20);
  p.pause();
  p.goToTv();
  assert.deepEqual([screen.log, p.status, p.time().pos], [[], 'paused', 20]);
  p.play();
  assert.deepEqual(screen.log, ['load a@20']);
  screen.emit('playing');
  pass(5);
  p.pause();
  p.comeHome();
  assert.deepEqual([yt.log.at(-1), p.status, p.time().pos], ['stop', 'paused', 25]);
});

test('when the TV is gone, the music waits here instead of starting by itself', () => {
  const { p, yt, pass } = onTv([song('a')], {}, 20);
  pass(3);
  p.comeHome({ play: false });
  assert.deepEqual([yt.log.at(-1), p.status, p.time().pos], ['stop', 'paused', 23]);
});

test('without any music there is nothing to take along', () => {
  const { p, yt, screen } = setup();
  p.goToTv();
  assert.deepEqual([screen.log, p.status], [[], 'idle']);
  p.playList([song('a')]);
  assert.deepEqual([screen.log, yt.log], [['load a@0'], []]);
});

test('a song that is heard partly here and partly there counts once', () => {
  const { calls, pass } = onTv([song('a')], {}, 20);
  assert.deepEqual(calls, []);
  pass(15);
  assert.deepEqual(calls, ['played a']);
  pass(30);
  assert.equal(calls.length, 1);
});

test('the TV knows the next song in time and goes on by itself', () => {
  const { p, screen } = onTv([song('a'), song('b'), song('c')]);
  assert.equal(screen.next, 'b');
  screen.emit('next', 'b');
  assert.deepEqual([p.track.id, p.status, screen.next], ['b', 'playing', 'c']);
  assert.deepEqual(screen.log, ['load a@0']);
  p.queue.setRepeat('one');
  p.changed();
  assert.equal(screen.next, null);
  p.queue.setRepeat('off');
  p.sleepIn('track');
  assert.equal(screen.next, null);
});

test('an episode that was left part-way goes on there, so the TV must not begin it by itself', () => {
  const talk = (id) => song(id, { kind: 'episode' });
  const { screen } = onTv([talk('a'), talk('b')], { left: { b: 600 } });
  assert.equal(screen.next, null);
  screen.emit('ended');
  assert.equal(screen.log.at(-1), 'load b@600');
});

test('files cannot play on a TV, so they are skipped', () => {
  const { p, screen, notices } = onTv([song('a'), local('b'), local('c'), song('d')]);
  assert.equal(screen.next, null);
  screen.emit('ended');
  assert.equal(screen.log.at(-1), 'load d@0');
  assert.deepEqual(notices, ["Your own files can't play in the TV's YouTube app, so they were skipped."]);
  p.playList([local('b'), song('e')]);
  assert.equal(p.track.id, 'e');
  p.queue.setRepeat('all');
  p.playList([song('f'), local('b')], 1);
  assert.equal(p.track.id, 'f');
});

test('if there is nothing but files, they wait to be heard here', () => {
  const { p, yt, files, screen, notices, pass } = setup();
  p.playList([local('b'), local('c')]);
  files.emit('playing');
  pass(20);
  p.goToTv();
  assert.deepEqual([p.status, p.trouble, p.time().pos], ['paused', 'only here', 20]);
  assert.deepEqual([screen.log, notices], [[], []]);
  p.play();
  assert.equal(p.trouble, 'only here');
  p.comeHome({ play: true });
  assert.deepEqual([files.log.at(-1), p.trouble, yt.log], ['load local:b@20', null, []]);
});

test('at the end of a song the sleep timer does not start the next one there either', () => {
  const { p, screen } = onTv([song('a'), local('b'), song('c')]);
  p.sleepIn('track');
  screen.emit('ended');
  assert.deepEqual([p.track.id, p.status, screen.log.at(-1)], ['c', 'paused', 'load c@0 paused']);
});

test('a TV has its own volume, and here everything is as before afterwards', () => {
  const { p, yt, screen, clock } = setup();
  p.setVolume(0.4);
  p.toggleMute();
  p.goToTv();
  assert.deepEqual([p.knowsVolume, p.muted], [false, false]);
  p.setVolume(0.9);
  p.toggleMute();
  assert.deepEqual(screen.log, [], 'nobody knows how loud it is');
  p.hearLevel(0.3, false);
  assert.deepEqual([p.knowsVolume, p.volume, p.muted], [true, 0.3, false]);
  p.setVolume(0.5);
  p.toggleMute();
  assert.deepEqual(screen.log, ['level 0.5', 'level 0.5 muted']);
  assert.deepEqual(p.ownSound, { volume: 0.4, muted: true });
  assert.equal(yt.volume, 0);
  clock.now += 5000;
  p.comeHome();
  assert.deepEqual([p.volume, p.muted, p.knowsVolume, yt.volume], [0.4, true, true, 0]);
  p.hearLevel(0.7, false);
  assert.equal(p.volume, 0.4);
  assert.deepEqual(p.ownSound, { volume: 0.4, muted: true });
});

test('while the listener changes the volume of a TV, its answers come late', () => {
  const { p, clock } = setup();
  p.goToTv();
  p.hearLevel(0.3, false);
  p.setVolume(0.4);
  p.setVolume(0.5);
  p.hearLevel(0.4, false);
  assert.equal(p.volume, 0.5);
  p.hearLevel(0.5, false);
  clock.now += 5000;
  p.hearLevel(0.2, false);
  assert.equal(p.volume, 0.2);
});

test('on a TV one song does not fade into the next', () => {
  const { p, screen, pass } = onTv([song('a'), song('b')]);
  p.blend = 8;
  p.changed();
  assert.equal(screen.next, 'b');
  pass(199);
  assert.deepEqual(screen.fades.filter((f) => f.startsWith('0')), []);
  assert.deepEqual(screen.log, ['load a@0']);
});

test('when somebody chooses something else on the TV, the music here is paused', () => {
  const { p, screen } = onTv([song('a')]);
  screen.emit('taken');
  assert.deepEqual([p.status, p.trouble], ['paused', 'taken']);
  p.play();
  assert.deepEqual([p.status, p.trouble, screen.log.at(-1)], ['loading', null, 'play']);
  screen.emit('taken');
  screen.emit('playing');
  assert.deepEqual([p.status, p.trouble], ['playing', null]);
});

test('somebody uses the remote control of the TV', () => {
  const { p, screen } = onTv([song('a')]);
  screen.emit('paused');
  assert.equal(p.status, 'paused');
  screen.emit('playing');
  screen.emit('buffering');
  assert.equal(p.status, 'loading');
  screen.emit('paused');
  assert.equal(p.status, 'paused');
});

test('an advert on the TV is not over because the song went on until it began', () => {
  const { p, screen, pass } = onTv([song('a')]);
  pass(10);
  screen.t.pos += 0.3;
  screen.advert = true;
  screen.emit('advert', { on: true, skip: true });
  p.tick();
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [true, true]);
  screen.advert = false;
  screen.emit('advert', { on: false, skip: false });
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [false, false]);
});

test('adverts on the TV are no secret', () => {
  const { p, screen, clock } = onTv([song('a'), song('b')]);
  screen.emit('advert', { on: true, skip: false });
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [true, false]);
  screen.emit('advert', { on: true, skip: true });
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [true, true]);
  screen.emit('advert', { on: false, skip: false });
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [false, false]);
  screen.emit('advert', { on: true, skip: true });
  p.comeHome();
  assert.deepEqual([p.maybeAdvert, p.canSkipAdvert], [false, false]);
  clock.now += 1000;
});

test('a TV shows no captions of ours', () => {
  const { p, yt } = setup();
  p.playList([song('a')]);
  yt.emit('playing');
  yt.emit('captions', [{ code: 'en', name: 'English' }]);
  p.pause();
  yt.emit('paused');
  p.goToTv();
  assert.deepEqual([p.status, p.captions], ['paused', []]);
});
