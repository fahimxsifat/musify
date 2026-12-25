import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { ScreenEngine } = load(['engines.js'], ['ScreenEngine']);
const track = (id, extra = {}) => ({ id, title: id, duration: 200, ...extra });

// `sent` is what the TV was told, in short, and `heard` what the engine told the player.
function setup() {
  const clock = { now: 0, wall: 0 };
  const [sent, heard] = [[], []];
  const words = {
    setPlaylist: (v) => { assert.equal(v.videoIds, v.videoId); assert.equal(v.currentIndex, 0); return `${v.videoId}@${v.currentTime}`; },
    seekTo: (v) => v.newTime, addVideo: (v) => v.videoId, removeVideo: (v) => v.videoId, setPlaybackSpeed: (v) => v.playbackSpeed,
    setVolume: (v) => `${v.volume}${v.muted ? ' muted' : ''}`,
  };
  const engine = new ScreenEngine({
    now: () => clock.now, clock: () => clock.wall,
    send: (command, values) => sent.push(words[command] ? `${command} ${words[command](values)}` : command),
  });
  engine.on = (type, data, id) => heard.push(data === undefined || data === null ? [type, id] : [type, id, data]);
  const s = { clock, sent, heard, engine };
  s.pass = (seconds) => { for (let i = 0; i < seconds * 2; i++) { clock.now += 500; clock.wall += 500; engine.time(); } };
  s.says = (kind, id, pos = 0, dur = 200) => engine.hear({ kind, id, pos, dur });
  // A song that plays there for a while.
  s.playing = (id = 'a', next) => {
    engine.load(track(id));
    if (next) engine.follow(track(next));
    s.says('playing', id, 0);
    s.pass(10);
    sent.length = heard.length = 0;
  };
  s.told = () => heard.map(([type]) => type);
  return s;
}

test('a song starts on the TV, at its place', () => {
  const s = setup();
  s.engine.load(track('a'), { start: 42 });
  assert.deepEqual(s.sent, ['setPlaylist a@42']);
  assert.equal(s.engine.waiting(), true);
  assert.deepEqual(s.engine.time(), { pos: 42, dur: 0 });
  s.says('buffering', 'a', 42);
  s.says('playing', 'a', 42);
  assert.deepEqual(s.heard, [['buffering', 'a'], ['playing', 'a']]);
  assert.equal(s.engine.waiting(), false);
});

test('between two pieces of news the time goes on by itself', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.says('playing', 'a', 3);
  s.pass(5);
  assert.deepEqual(s.engine.time(), { pos: 8, dur: 200 });
  s.says('playing', 'a', 8.4);
  assert.equal(s.engine.time().pos, 8.4);
  s.says('paused', 'a', 9);
  s.pass(5);
  assert.equal(s.engine.time().pos, 9);
  s.says('playing', 'a', 199);
  s.pass(3);
  assert.equal(s.engine.time().pos, 200, 'but not over the end');
  assert.deepEqual(s.told(), ['playing', 'paused', 'playing']);
});

test('a song that should not play yet is only given to the TV when it should', () => {
  const s = setup();
  s.engine.load(track('a'), { start: 42, play: false });
  s.engine.follow(track('b'));
  assert.deepEqual(s.sent, []);
  s.engine.play();
  assert.deepEqual(s.sent, ['setPlaylist a@42', 'addVideo b']);
  s.playing();
  s.engine.load(track('c'), { play: false });
  assert.deepEqual(s.sent, ['stopVideo'], 'and what plays there ends');
});

test('play, pause and jumps', () => {
  const s = setup();
  s.playing();
  s.engine.pause();
  s.says('paused', 'a', 10);
  s.engine.seek(50);
  assert.equal(s.engine.time().pos, 50);
  s.engine.play();
  assert.deepEqual(s.sent, ['pause', 'seekTo 50', 'play']);
  s.engine.stop();
  assert.equal(s.sent.at(-1), 'stopVideo');
  s.says('playing', 'a', 51);
  assert.deepEqual(s.told(), ['paused'], 'nothing that comes later counts');
});

test('a jump before the first sound gives the song to the TV once more', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.engine.follow(track('b'));
  s.engine.seek(30);
  assert.deepEqual(s.sent, ['setPlaylist a@0', 'addVideo b', 'setPlaylist a@30', 'addVideo b']);
});

test('news that was on its way during a jump does not count', () => {
  const s = setup();
  s.playing();
  s.engine.seek(100);
  s.says('playing', 'a', 11);
  assert.equal(s.engine.time().pos, 100);
  s.pass(1);
  s.says('playing', 'a', 100.5);
  assert.equal(s.engine.time().pos, 100.5);
  s.engine.seek(30);
  s.pass(6);
  s.says('playing', 'a', 106); // it never got there
  assert.equal(s.engine.time().pos, 106);
});

test('news that was on its way during a pause does not count either', () => {
  const s = setup();
  s.playing();
  s.engine.pause();
  s.says('playing', 'a', 10);
  assert.deepEqual(s.heard, []);
  s.says('paused', 'a', 10);
  s.engine.play();
  s.says('paused', 'a', 10);
  s.says('playing', 'a', 10);
  assert.deepEqual(s.told(), ['paused', 'playing']);
});

test('a TV that begins although it was told to pause meanwhile is told again', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.engine.pause();
  s.pass(1);
  s.says('playing', 'a', 0);
  assert.deepEqual(s.sent, ['setPlaylist a@0', 'pause', 'pause']);
  assert.deepEqual(s.heard, []);
});

test('the TV goes on with the next song by itself', () => {
  const s = setup();
  s.playing('a', 'b');
  s.says('playing', 'a', 198);
  s.says('ended', 'a', 200);
  s.pass(1);
  s.says('buffering', 'b', 0);
  s.says('playing', 'b', 0, 180);
  assert.deepEqual(s.heard, [['next', 'a', 'b'], ['buffering', 'b'], ['playing', 'b']]);
  assert.deepEqual(s.sent, []);
  assert.deepEqual(s.engine.time(), { pos: 0, dur: 180 });
});

test('another song may be next', () => {
  const s = setup();
  s.playing('a', 'b');
  s.engine.follow(track('b'));
  assert.deepEqual(s.sent, []);
  s.engine.follow(track('c'));
  s.engine.follow(null);
  assert.deepEqual(s.sent, ['removeVideo b', 'addVideo c', 'removeVideo c']);
});

test('a song that the TV has had already is given to it when its turn comes', () => {
  const s = setup();
  s.playing('a', 'b');
  s.says('playing', 'b', 0);
  s.engine.follow(track('a'));
  assert.deepEqual(s.sent, [], 'twice in one list, it would lose its way');
  s.engine.follow(track('c'));
  assert.deepEqual(s.sent, ['addVideo c']);
});

test('without a next song the end is the end', () => {
  const s = setup();
  s.playing();
  s.says('playing', 'a', 198);
  s.heard.length = 0;
  s.says('ended', 'a', 200);
  s.engine.time();
  assert.deepEqual(s.told(), ['ended']);
  s.pass(5);
  assert.deepEqual(s.told(), ['ended']);
});

test('a TV that should go on by itself but does not', () => {
  const s = setup();
  s.playing('a', 'b');
  s.says('playing', 'a', 198);
  s.heard.length = 0;
  s.says('ended', 'a', 200);
  s.pass(2);
  assert.deepEqual(s.heard, []);
  s.pass(4);
  assert.deepEqual(s.told(), ['ended']);
});

test('at the end some say nothing but that nothing plays', () => {
  const s = setup();
  s.playing();
  s.pass(188);
  s.engine.hear({ kind: 'stopped', id: null, pos: 0, dur: 0 });
  s.pass(1);
  assert.deepEqual(s.told(), ['ended']);
});

test('some TVs say that a song has ended while they still load it', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.says('ended', 'a', 0, 0);
  s.says('stopped', 'a', 0, 0);
  s.engine.hear({ kind: 'stopped', id: null, pos: 0, dur: 0 });
  s.pass(5);
  assert.deepEqual(s.heard, []);
  s.says('playing', 'a', 0);
  s.engine.seek(100);
  s.says('ended', 'a', 10);
  s.pass(1);
  s.says('playing', 'a', 101);
  s.pass(5);
  assert.deepEqual(s.told(), ['playing']);
});

test('somebody closes the video on the TV', () => {
  const s = setup();
  s.playing('a', 'b');
  s.engine.hear({ kind: 'stopped', id: null, pos: 0, dur: 0 });
  s.pass(1);
  assert.deepEqual(s.heard, []);
  s.pass(3);
  assert.deepEqual(s.told(), ['paused']);
  assert.ok(s.engine.time().pos >= 10 && s.engine.time().pos < 12, 'and the place is kept');
  s.engine.play();
  assert.deepEqual(s.sent, ['setPlaylist a@10', 'addVideo b'], 'it has to have the song again');
});

test('somebody chooses something else on the TV', () => {
  const s = setup();
  s.playing('a', 'b');
  s.says('playing', 'x', 0);
  assert.deepEqual(s.told(), ['taken']);
  s.says('playing', 'x', 5);
  s.pass(40);
  assert.deepEqual(s.told(), ['taken']);
  s.engine.play();
  assert.deepEqual(s.sent, ['setPlaylist a@10', 'addVideo b']);
  s.says('playing', 'x', 50);
  s.says('playing', 'a', 10);
  assert.deepEqual(s.told(), ['taken', 'playing']);
});

test('news about the song before does not count', () => {
  const s = setup();
  s.playing();
  s.engine.load(track('b'));
  s.says('playing', 'a', 12);
  s.says('ended', 'a', 12);
  s.engine.hear({ kind: 'stopped', id: null, pos: 0, dur: 0 });
  s.says('playing', 'b', 0);
  assert.deepEqual(s.heard, [['playing', 'b']]);
});

test('a song that the TV cannot play is skipped by itself, or given up after a while', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.engine.follow(track('b'));
  s.says('buffering', 'b', 0);
  assert.deepEqual(s.heard, [['next', 'a', 'b'], ['buffering', 'b']]);
  s.engine.load(track('c'));
  s.heard.length = 0;
  s.pass(24);
  assert.deepEqual(s.heard, []);
  s.pass(2);
  assert.deepEqual(s.heard, [['error', 'c', { reason: 'stuck' }]]);
  s.pass(30);
  assert.equal(s.heard.length, 1);
});

test('a TV where somebody else is quicker is not fought about', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.says('playing', 'x', 0);
  s.pass(26);
  assert.deepEqual(s.told(), ['taken']);
});

test('the TV has time while it shows an advert, and while nobody can reach it', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.engine.hear({ advert: true, skip: false });
  s.pass(60);
  s.engine.hear({ advert: true, skip: true });
  s.engine.hear({ advert: false, skip: false });
  assert.deepEqual(s.heard, [['advert', 'a', { on: true, skip: false }], ['advert', 'a', { on: true, skip: true }], ['advert', 'a', { on: false, skip: false }]]);
  s.pass(20);
  s.engine.hear({ missing: true });
  s.pass(60);
  s.engine.hear({ missing: false });
  s.pass(20);
  assert.equal(s.heard.length, 3);
  s.pass(6);
  assert.deepEqual(s.told().at(-1), 'error');
});

test('during an advert the time of the song stands still', () => {
  const s = setup();
  s.playing();
  s.engine.hear({ advert: true, skip: true });
  assert.equal(s.engine.advert, true);
  s.pass(15);
  assert.equal(s.engine.time().pos, 10);
  s.engine.skipAdvert();
  assert.deepEqual(s.sent, ['skipAd']);
  s.engine.hear({ advert: false, skip: false });
  s.pass(2);
  assert.equal(s.engine.time().pos, 12);
});

test('after the computer has slept, no music starts by itself', () => {
  const s = setup();
  s.playing('a', 'b');
  s.pass(189);
  s.clock.wall += 3600000;
  s.engine.hear({ kind: 'stopped', id: null, pos: 0, dur: 0 });
  s.pass(5);
  assert.deepEqual(s.told(), ['paused']);
  s.engine.play();
  s.says('playing', 'a', 199);
  s.says('ended', 'a', 200);
  s.pass(5);
  assert.deepEqual(s.told(), ['paused', 'playing', 'ended'], 'but later everything is as usual');
});

test('podcasts may play faster there too', () => {
  const s = setup();
  s.engine.load(track('a'));
  s.engine.setSpeed(1.5);
  assert.deepEqual(s.sent, ['setPlaylist a@0']);
  s.says('playing', 'a', 0);
  assert.equal(s.sent.at(-1), 'setPlaybackSpeed 1.5');
  s.pass(10);
  assert.equal(s.engine.time().pos, 15);
  s.engine.setSpeed(1);
  assert.equal(s.sent.at(-1), 'setPlaybackSpeed 1');
  s.pass(10);
  assert.equal(s.engine.time().pos, 25);
  s.engine.load(track('b'));
  s.says('playing', 'b', 0);
  assert.equal(s.sent.at(-1), 'setPlaylist b@0');
});

test('the volume of the TV is its own', () => {
  const s = setup();
  s.engine.setVolume(0.2);
  s.engine.fade(0, 3);
  s.engine.hold();
  assert.deepEqual(s.sent, []);
  s.engine.setLevel(0.35, true);
  assert.deepEqual(s.sent, ['setVolume 35 muted']);
});
