import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { YouTubeEngine, NativeEngine, fitting } = load(['engines.js'], ['YouTubeEngine', 'NativeEngine', 'fitting']);
const settle = () => new Promise((r) => setTimeout(r, 0));
const track = (id, extra = {}) => ({ id, title: id, duration: 200, ...extra });
const [UNSTARTED, ENDED, PLAYING, PAUSED, BUFFERING, CUED] = [-1, 0, 1, 2, 3, 5];

// Behaves like the recorded player: right after a change of song it knows nothing at all,
// and the first news about the new song is that the old one was paused.
class FakeYouTube {
  constructor(id, options, events) { this.events = events; this.log = [`open ${id}@${options.start}${options.autoplay ? '' : ' paused'}`]; this.id = id; this.t = options.start; this.state = UNSTARTED; this.speed = 1; }
  loadVideoById({ videoId, startSeconds }) { this.log.push(`load ${videoId}@${startSeconds}`); this.forget(videoId, startSeconds); }
  cueVideoById({ videoId, startSeconds }) { this.log.push(`cue ${videoId}@${startSeconds}`); this.forget(videoId, startSeconds); }
  forget(id, t) { this.speed = 1; this.nextId = id; this.id = undefined; this.t = undefined; this.nextT = t; this.state = undefined; }
  playVideo() { this.log.push('play'); }
  pauseVideo() { this.log.push('pause'); }
  stopVideo() { this.log.push('stop'); }
  seekTo(t) { this.log.push(`seek ${t}`); }
  setVolume(v) { this.log.push(`volume ${v}`); this.volume = v; }
  setPlaybackRate(r) { this.log.push(`speed ${r}`); this.speed = r; }
  getPlaybackRate() { return this.speed; }
  destroy() { this.log.push('destroy'); }
  // The list leaves out captions that were made automatically. If there are no others, they are the usual ones.
  getOption(part, what) { assert.equal(part, 'captions'); return what === 'tracklist' ? this.captions : this.usual; }
  setOption(part, what, track) { assert.deepEqual([part, what], ['captions', 'track']); this.log.push(`captions ${track.languageCode ?? 'off'}${track.kind ? ` ${track.kind}` : ''}`); }
  learn(captions, usual = captions?.[0]) { [this.captions, this.usual] = [captions, usual]; this.events.onApiChange(); }
  getCurrentTime() { return this.t; }
  getDuration() { return this.length ?? 0; }
  getPlayerState() { return this.state; }
  getVideoUrl() { return this.id && `https://www.youtube.com/watch?v=${this.id}`; }
  tell(state, { id = this.nextId ?? this.id, t = this.nextT ?? this.t } = {}) { this.id = id; this.t = t; this.nextT = undefined; this.state = state; this.events.onStateChange({ data: state }); }
}

function setup() {
  const clock = { now: 0 };
  const heard = [];
  const s = { clock, heard, opened: [], fail: false, timers: new Set() };
  // Lets time pass, a twentieth of a second at a time.
  s.pass = (seconds) => { for (let i = 0; i < seconds * 20; i++) { clock.now += 50; for (const run of [...s.timers]) run(); } };
  s.engine = new YouTubeEngine({
    now: () => clock.now,
    every: (milliseconds, run) => { assert.equal(milliseconds, 50); s.timers.add(run); return () => s.timers.delete(run); },
    open: async (id, options, events) => {
      if (s.fail) throw new Error('no network');
      s.yt = new FakeYouTube(id, options, events);
      s.opened.push(s.yt);
      return s.yt;
    },
  });
  s.engine.on = (type, data, id) => heard.push(data ? [type, id, data] : [type, id]);
  s.ready = async () => { await settle(); s.yt.events.onReady(); };
  return s;
}

test('the first song opens the player and starts on its own', async () => {
  const s = setup();
  s.engine.setVolume(0.5);
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  assert.deepEqual(s.yt.log, ['open a@0', 'volume 50']);
  s.yt.tell(PLAYING);
  assert.deepEqual(s.heard, [['playing', 'a']]);
});

test('later songs reuse the same player', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.engine.load(track('b'), { start: 42, play: true });
  assert.equal(s.opened.length, 1);
  assert.equal(s.yt.log.at(-1), 'load b@42');
  s.engine.load(track('c'), { start: 5, play: false });
  assert.equal(s.yt.log.at(-1), 'cue c@5');
});

test('for somebody else it opens another player, but not in the middle of a song', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  const first = s.yt;
  s.engine.renew();
  first.tell(PLAYING);
  s.engine.seek(30);
  assert.equal(first.log.at(-1), 'seek 30');
  s.engine.load(track('b'), { start: 0, play: true });
  s.engine.load(track('c'), { start: 7, play: true });
  assert.equal(first.log.at(-1), 'destroy');
  await s.ready();
  assert.equal(s.opened.length, 2);
  assert.deepEqual(s.yt.log.filter((l) => /open|load/.test(l)), ['open b@0', 'load c@7']);
  s.yt.tell(PLAYING);
  assert.deepEqual(s.heard, [['playing', 'a'], ['playing', 'c']]);
  s.engine.load(track('d'), { start: 0, play: true });
  assert.equal(s.opened.length, 2);
});

test('choosing another song before the player is ready plays only the last choice', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  s.engine.load(track('b'), { start: 0, play: true });
  s.engine.load(track('c'), { start: 9, play: true });
  await s.ready();
  assert.equal(s.opened.length, 1);
  assert.deepEqual(s.yt.log.filter((l) => l.startsWith('load')), ['load c@9']);
});

test('pausing before the player is ready is honoured', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  s.engine.pause();
  await s.ready();
  assert.equal(s.yt.log.at(-1), 'pause');
});

test('a jump while the song is still loading is not lost', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.engine.seek(10);
  assert.equal(s.yt.log.at(-1), 'load a@10', 'the player forgets jumps before the first sound, so it gets the song again');
  s.yt.tell(PLAYING);
  s.engine.load(track('b'), { start: 0, play: true });
  s.engine.seek(25);
  assert.equal(s.yt.log.at(-1), 'load b@25');
  s.yt.tell(BUFFERING);
  s.engine.seek(30);
  assert.equal(s.yt.log.at(-1), 'load b@30');
  s.yt.tell(PLAYING);
  s.yt.tell(BUFFERING);
  s.engine.seek(40);
  assert.equal(s.yt.log.at(-1), 'seek 40');
});

test('a jump in a song that waits to be played leaves it waiting', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: false });
  await s.ready();
  s.yt.tell(CUED);
  s.engine.seek(50);
  assert.equal(s.yt.log.at(-1), 'cue a@50');
});

test('news about the previous song is not mistaken for the new one', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.engine.load(track('b'), { start: 0, play: true });
  s.heard.length = 0;
  s.yt.tell(ENDED, { id: 'a' });
  assert.deepEqual(s.heard, []);
  s.yt.tell(PLAYING, { id: 'b' });
  assert.deepEqual(s.heard, [['playing', 'b']]);
});

test('a song ends once', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.yt.tell(ENDED);
  s.yt.tell(ENDED);
  assert.equal(s.heard.filter(([type]) => type === 'ended').length, 1);
});

test('the same song can play again after it ended', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.yt.tell(ENDED);
  s.engine.load(track('a'), { start: 0, play: true });
  s.yt.tell(PLAYING);
  s.yt.tell(ENDED);
  assert.deepEqual(s.heard.map(([type]) => type), ['playing', 'ended', 'playing', 'ended']);
});

test('a missed change is noticed the next time anyone looks at the clock', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.id = 'a';
  s.yt.state = PLAYING;
  s.engine.time();
  assert.deepEqual(s.heard, [['playing', 'a']]);
});

test('the clock shows where a jump leads until the player gets there', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.length = 248.66;
  s.clock.now += 6000;
  s.yt.tell(PLAYING, { t: 6 });
  assert.deepEqual(s.engine.time(), { pos: 6, dur: 248.66 });
  s.engine.seek(100);
  assert.equal(s.yt.log.at(-1), 'seek 100');
  assert.equal(s.engine.time().pos, 100);
  s.yt.t = 100.4;
  assert.equal(s.engine.time().pos, 100.4);
  s.yt.t = 104;
  assert.equal(s.engine.time().pos, 104);
});

test('a late look at the clock still finds the right time', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 40, play: true });
  await s.ready();
  s.clock.now += 3000;
  s.yt.tell(PLAYING, { t: 42.8 });
  assert.equal(s.engine.time().pos, 42.8);
});

test('a small jump back does not flicker', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.clock.now += 50000;
  s.yt.tell(PLAYING, { t: 50 });
  s.engine.time();
  s.engine.seek(45);
  s.clock.now += 100;
  s.yt.t = 50.1;
  assert.equal(s.engine.time().pos, 45);
});

test('if the player settles somewhere else the clock follows it', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING, { t: 6 });
  s.engine.seek(100);
  s.engine.time();
  s.clock.now += 5000;
  s.yt.t = 88;
  assert.equal(s.engine.time().pos, 88);
});

test('a jump while paused is remembered', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PAUSED, { t: 6 });
  s.engine.seek(100);
  s.clock.now += 60000;
  assert.equal(s.engine.time().pos, 100);
});

test('while a song loads the clock shows its starting point, not the old song', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING, { t: 150 });
  s.engine.load(track('b'), { start: 30, play: true });
  assert.deepEqual(s.engine.time(), { pos: 30, dur: 0 });
});

test('waiting means the player is really fetching something', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  assert.equal(s.engine.waiting(), true, 'still opening');
  await s.ready();
  s.yt.tell(BUFFERING);
  assert.equal(s.engine.waiting(), true);
  s.yt.tell(UNSTARTED);
  assert.equal(s.engine.waiting(), false, 'an advert may be showing');
  s.yt.tell(PLAYING);
  assert.equal(s.engine.waiting(), false);
});

test('an advert is never mistaken for a song that is stuck', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(BUFFERING);
  s.engine.advert = true;
  assert.equal(s.engine.waiting(), false);
  s.engine.load(track('b'), { start: 0, play: true });
  assert.equal(s.engine.advert, null, 'nothing is known yet about a new song');
});

test('a song that never begins counts as stuck once an advert is ruled out', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(UNSTARTED);
  assert.equal(s.engine.waiting(), false, 'it could be an advert');
  s.engine.advert = false;
  assert.equal(s.engine.waiting(), true);
});

test('losing the connection during a song is not blamed on the song', async () => {
  const s = setup();
  s.engine.online = () => false;
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.yt.events.onError({ data: 5 });
  assert.equal(s.heard.at(-1)[2].reason, 'offline');
});

test('a refused song is reported with the reason', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(UNSTARTED);
  s.yt.events.onError({ data: 150 });
  assert.deepEqual(s.heard.at(-1), ['error', 'a', { reason: 'refused' }]);
});

test('without a connection it says so, and the next try opens the player again', async () => {
  const s = setup();
  s.fail = true;
  s.engine.load(track('a'), { start: 0, play: true });
  await settle();
  assert.equal(s.heard[0][0], 'error');
  assert.equal(s.heard[0][2].reason, 'offline');
  assert.match(s.heard[0][2].message, /reach YouTube/);
  s.fail = false;
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  assert.equal(s.opened.length, 1);
});

test('a player that never gets ready is opened afresh when loading again', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await settle();
  s.clock.now += 15000;
  s.engine.load(track('a'), { start: 0, play: true });
  await settle();
  assert.equal(s.opened.length, 2);
  assert.equal(s.opened[0].log.at(-1), 'destroy');
});

test('volume follows, even before the player exists', async () => {
  const s = setup();
  s.engine.setVolume(0.64);
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  assert.equal(s.yt.volume, 64);
  s.engine.setVolume(0);
  assert.equal(s.yt.volume, 0);
  s.engine.setVolume(0.004);
  assert.equal(s.yt.volume, 1, 'very quiet is not silent');
});

test('stop leaves nothing playing and nothing to report', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.engine.stop();
  assert.equal(s.yt.log.at(-1), 'stop');
  s.heard.length = 0;
  s.yt.tell(CUED);
  s.yt.tell(PAUSED);
  assert.deepEqual(s.heard, []);
});

test('stop before the player is ready means nothing starts', async () => {
  const s = setup();
  s.engine.load(track('a'), { start: 0, play: true });
  s.engine.stop();
  await s.ready();
  assert.equal(s.yt.log.at(-1), 'stop');
});

// ---- files on this computer

function files() {
  const clock = { now: 0 };
  const sent = [];
  const heard = [];
  const engine = new NativeEngine({ send: (...m) => sent.push(m), now: () => clock.now });
  engine.on = (type, data, id) => heard.push([type, id]);
  return { clock, sent, heard, engine };
}

// ---- captions

const words = (languageCode, displayName, kind = '') => ({ languageCode, displayName, kind, vss_id: `${kind && 'a'}.${languageCode}`, is_translateable: true });
const [ENGLISH, GERMAN, AUTOMATIC] = [words('en', 'English'), words('de-DE', 'German (Germany)'), words('en', 'English (auto-generated)', 'asr')];
const captionsIn = (s) => s.yt.log.filter((line) => line.startsWith('captions'));

test('YouTube shows captions by itself, but only who wants them gets to see them', async () => {
  const s = setup();
  s.engine.load(track('a'));
  await s.ready();
  s.yt.learn([ENGLISH, GERMAN]);
  assert.deepEqual(captionsIn(s), ['captions off']);
  assert.deepEqual(s.heard, [['captions', 'a', [{ code: 'en', name: 'English', kind: '', usual: true }, { code: 'de-DE', name: 'German (Germany)', kind: '', usual: false }]]]);
  s.yt.learn([ENGLISH, GERMAN]);
  assert.equal(s.heard.length, 1);
  assert.equal(captionsIn(s).length, 1);
  s.engine.setCaptions('de');
  assert.equal(s.yt.log.at(-1), 'captions de-DE');
  s.engine.setCaptions('');
  assert.equal(s.yt.log.at(-1), 'captions en');
  s.engine.setCaptions(null);
  assert.equal(s.yt.log.at(-1), 'captions off');
});

test('captions stay with the next video, if it has any', async () => {
  const s = setup();
  s.engine.setCaptions('de');
  s.engine.load(track('a'));
  await s.ready();
  s.yt.learn([ENGLISH, GERMAN]);
  assert.deepEqual(captionsIn(s), ['captions de-DE']);
  s.engine.load(track('b'));
  s.yt.events.onApiChange(); // it still talks about the last one
  assert.equal(s.heard.length, 1);
  s.yt.tell(PLAYING);
  s.yt.learn([ENGLISH]);
  assert.deepEqual(captionsIn(s), ['captions de-DE', 'captions en']);
  s.engine.load(track('c'));
  s.yt.tell(PLAYING);
  s.yt.learn(undefined, undefined);
  s.yt.learn('', '');
  assert.equal(captionsIn(s).length, 2);
  assert.deepEqual(s.heard.filter(([what]) => what === 'captions').map(([, id]) => id), ['a', 'b']);
});

test('captions that were made automatically are there as well', async () => {
  const s = setup();
  s.engine.setCaptions('');
  s.engine.load(track('a'));
  await s.ready();
  s.yt.learn([], AUTOMATIC);
  assert.deepEqual(s.heard, [['captions', 'a', [{ code: 'en', name: 'English (auto-generated)', kind: 'asr', usual: true }]]]);
  assert.deepEqual(captionsIn(s), ['captions en asr']);
});

test('the captions of a video may come in several parts', async () => {
  const s = setup();
  s.engine.setCaptions('');
  s.engine.load(track('a'));
  await s.ready();
  s.yt.learn([], undefined);
  assert.deepEqual(s.heard, []);
  s.yt.learn([ENGLISH]);
  assert.deepEqual(captionsIn(s), ['captions en']);
});

test('a player that knows nothing about captions plays all the same', async () => {
  const s = setup();
  s.engine.load(track('a'));
  await s.ready();
  s.yt.getOption = s.yt.setOption = undefined;
  s.engine.setCaptions('de');
  s.yt.events.onApiChange();
  s.yt.tell(PLAYING);
  assert.deepEqual(s.heard, [['playing', 'a']]);
});

test('which captions fit best', () => {
  const of = (...codes) => codes.map((code, i) => ({ code, usual: i === 1 }));
  const best = (captions, language) => fitting(captions, language)?.code;
  assert.equal(best(of('en', 'fr', 'de'), 'de'), 'de');
  assert.equal(best(of('en', 'fr', 'de-AT', 'de'), 'de'), 'de');
  assert.equal(best(of('en', 'fr', 'pt-BR'), 'pt-PT'), 'pt-BR');
  assert.equal(best(of('en', 'fr', 'de'), 'ko'), 'fr');
  assert.equal(best(of('en', 'fr', 'de'), ''), 'fr');
  assert.equal(best(of('en'), 'ko'), 'en');
  assert.equal(best([], 'ko'), undefined);
});

test('files are played by the computer', () => {
  const { engine, sent } = files();
  engine.load(track('local:1'), { start: 12, play: true });
  engine.pause();
  engine.play();
  engine.seek(50);
  engine.setVolume(0.3);
  engine.stop();
  assert.deepEqual(sent, [['load', 'local:1', 12, true], ['pause'], ['play'], ['seek', 50], ['volume', 0.3], ['stop']]);
});

test('its clock runs on between reports', () => {
  const { engine, clock, heard } = files();
  engine.load(track('local:1'), { start: 0, play: true });
  assert.equal(engine.waiting(), true);
  engine.hear('playing', null, 'local:1');
  engine.hear('time', { pos: 10, dur: 200 }, 'local:1');
  clock.now += 300;
  assert.deepEqual(engine.time(), { pos: 10.3, dur: 200 });
  engine.hear('paused', null, 'local:1');
  clock.now += 5000;
  assert.equal(engine.time().pos, 10.3);
  assert.equal(engine.waiting(), false);
  assert.deepEqual(heard, [['playing', 'local:1'], ['paused', 'local:1']]);
});

test('reports about an earlier file are ignored', () => {
  const { engine } = files();
  engine.load(track('local:2'), { start: 0, play: true });
  engine.hear('time', { pos: 99, dur: 100 }, 'local:1');
  assert.equal(engine.time().pos, 0);
});

test('a jump shows at once', () => {
  const { engine } = files();
  engine.load(track('local:1'), { start: 0, play: true });
  engine.hear('time', { pos: 10, dur: 200 }, 'local:1');
  engine.seek(90);
  assert.equal(engine.time().pos, 90);
});

// ---- fading, and speed

const playing = async (volume = 1) => {
  const s = setup();
  s.engine.setVolume(volume);
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  s.yt.tell(PLAYING);
  s.volumes = () => s.yt.log.filter((l) => l.startsWith('volume')).map((l) => +l.slice(7));
  return s;
};

test('a song fades so that two of them together stay as loud as one', async () => {
  const s = await playing();
  s.engine.fade(0, 2);
  s.pass(1);
  assert.equal(s.yt.volume, 71, 'half way it is half the power');
  s.pass(1);
  assert.equal(s.yt.volume, 0);
  assert.equal(s.timers.size, 0);
  const steps = s.volumes();
  assert.ok(steps.every((v, i) => !i || v < steps[i - 1]), 'nothing is said twice');
  s.engine.fade(1, 2);
  s.pass(1);
  assert.equal(s.yt.volume, 71);
  s.engine.fade(1);
  assert.equal(s.yt.volume, 100, 'at once');
  assert.equal(s.timers.size, 0);
});

test('the volume can be changed while a song fades', async () => {
  const s = await playing(0.8);
  s.engine.fade(0, 2);
  s.pass(1);
  assert.equal(s.yt.volume, 57);
  s.engine.setVolume(0.4);
  assert.equal(s.yt.volume, 28);
  s.engine.setVolume(0);
  assert.equal(s.yt.volume, 0);
  s.engine.setVolume(0.01);
  assert.equal(s.yt.volume, 1, 'the quietest that there is');
});

test('fading can be held, and goes on from there', async () => {
  const s = await playing();
  s.engine.fade(0, 2);
  s.pass(1);
  s.engine.hold();
  s.pass(5);
  assert.equal(s.yt.volume, 71);
  s.engine.fade(0, 1);
  s.pass(0.5);
  assert.equal(s.yt.volume, 38);
});

test('a song that begins silently opens the player silently', async () => {
  const s = setup();
  s.engine.setVolume(1);
  s.engine.fade(0);
  s.engine.load(track('a'), { start: 0, play: true });
  await s.ready();
  assert.equal(s.yt.volume, 0);
});

test('YouTube forgets the speed with every song, so it is told again', async () => {
  const s = await playing();
  s.engine.setSpeed(1.5);
  assert.equal(s.yt.log.at(-1), 'speed 1.5');
  s.engine.load(track('b'), { start: 0, play: true });
  s.yt.tell(PLAYING);
  assert.equal(s.yt.log.at(-1), 'speed 1.5');
  s.yt.tell(PAUSED);
  s.yt.tell(PLAYING);
  assert.equal(s.yt.log.filter((l) => l.startsWith('speed')).length, 2, 'but not without need');
  s.engine.setSpeed(1);
  assert.equal(s.yt.log.at(-1), 'speed 1');
});

test('a jump is recognised at another speed too', async () => {
  const s = await playing();
  s.engine.setSpeed(2);
  s.engine.seek(60);
  s.clock.now += 3000;
  s.yt.t = 66;
  assert.equal(s.engine.time().pos, 66);
});

test('files fade and change their speed where they are played', () => {
  const sent = [];
  const e = new NativeEngine({ now: () => 0, send: (...m) => sent.push(m) });
  e.fade(0, 5);
  e.hold();
  e.setSpeed(1.5);
  assert.deepEqual(sent, [['fade', 0, 5], ['hold'], ['speed', 1.5]]);
});

test('who follows is only said when it changes', () => {
  const sent = [];
  const e = new NativeEngine({ now: () => 0, send: (...m) => sent.push(m) });
  e.load(track('f1'));
  sent.length = 0;
  e.follow(track('f2'));
  e.follow(track('f2'));
  e.follow(null);
  e.follow(null);
  assert.deepEqual(sent, [['follow', 'f2'], ['follow', null]]);
  e.follow(track('f2'));
  e.load(track('f3')); // forgets it
  e.follow(track('f2'));
  assert.deepEqual(sent.at(-1), ['follow', 'f2']);
});

test('a file that followed by itself is what the clock is about', () => {
  const clock = { now: 0 };
  const heard = [];
  const e = new NativeEngine({ now: () => clock.now, send: () => {} });
  e.on = (type, data, id) => heard.push([type, data, id]);
  e.load(track('f1'));
  e.hear('playing', null, 'f1');
  e.hear('time', { pos: 199, dur: 200 }, 'f1');
  e.follow(track('f2'));
  e.hear('next', { after: 'f0' }, 'f9'); // from before
  e.hear('next', { after: 'f1' }, 'f2');
  assert.deepEqual(heard.at(-1), ['next', 'f2', 'f1']);
  assert.equal(heard.length, 2);
  clock.now += 2000;
  assert.equal(e.time().pos, 2);
  e.hear('time', { pos: 2.5, dur: 100 }, 'f2');
  assert.deepEqual(e.time(), { pos: 2.5, dur: 100 });
});

test('the clock of a file runs at its speed', () => {
  const clock = { now: 0 };
  const e = new NativeEngine({ now: () => clock.now, send: () => {} });
  e.load(track('f1'));
  e.hear('playing', null, 'f1');
  clock.now += 2000;
  e.setSpeed(2);
  assert.equal(e.time().pos, 2, 'what is behind stays as it was');
  clock.now += 2000;
  assert.equal(e.time().pos, 6);
});

test('a file on another computer may take a while', () => {
  const { engine, heard } = files();
  engine.load(track('local:1'), { start: 0, play: true });
  assert.equal(engine.patient, false, 'nothing is known about it yet');
  engine.hear('buffering', null, 'local:1');
  assert.deepEqual([engine.waiting(), engine.patient], [true, true], 'whoever fetches it says when there is no hope');
  engine.hear('playing', null, 'local:1');
  assert.deepEqual([engine.waiting(), engine.patient], [false, false]);
  engine.hear('buffering', null, 'local:1');
  assert.equal(engine.waiting(), true, 'also in the middle of the song');
  engine.load(track('local:2'), { start: 0, play: true });
  assert.equal(engine.patient, false);
  assert.deepEqual(heard.map(([kind]) => kind), ['buffering', 'playing', 'buffering']);
});

test('its clock stands still while a file is fetched', () => {
  const { engine, clock } = files();
  engine.load(track('local:1'), { start: 0, play: true });
  engine.hear('playing', null, 'local:1');
  engine.hear('time', { pos: 10, dur: 200 }, 'local:1');
  engine.hear('buffering', null, 'local:1');
  clock.now += 5000;
  assert.equal(engine.time().pos, 10);
});
