import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

class Problem extends Error {}
const explain = (problem) => (problem instanceof Problem ? problem.message : 'Something went wrong. Please try again.');
const { Player, Queue, Phones } = load(['format.js', 'queue.js', 'player.js', 'phones.js'], ['Player', 'Queue', 'Phones'], { explain });

const PICTURE = 'https://lh3.googleusercontent.com/abc=w60-h60-l90-rj';
const song = (n, extra = {}) => ({ type: 'track', id: `song${n}`, title: `Song ${n}`, artists: [{ name: 'Ann Example', id: 'UCann' }], album: null, thumb: PICTURE, duration: 200, kind: 'song', explicit: false, ...extra });
const songs = (n) => Array.from({ length: n }, (_, i) => song(i + 1));
const settle = () => new Promise((done) => { setTimeout(done, 0); });
const all = async (pages) => { const found = []; for await (const tracks of pages) found.push(tracks.map(({ title }) => title)); return found; };

class Engine {
  constructor() { this.t = { pos: 0, dur: 200 }; }
  load(track, { start }) { this.id = track.id; this.t = { pos: start, dur: track.duration }; }
  play() { this.on('playing', null, this.id); }
  pause() { this.on('paused', null, this.id); }
  stop() { this.id = null; }
  seek(to) { this.t.pos = to; }
  time() { return { ...this.t }; }
  waiting() { return false; }
  nudge() {} setVolume() {} fade() {} hold() {} follow() {} setSpeed() {}
}

// The app with its player, and the messages that each phone got.
function setup(more = {}) {
  const engine = new Engine();
  const clock = { now: 1000 };
  const player = new Player({
    engines: { yt: engine, files: new Engine(), spare: new Engine() }, queue: new Queue(() => 0), now: () => clock.now,
    api: { alternatives: async () => [], radio: async () => ({ tracks: [] }), episodesAfter: async () => [], leftAt: () => 0, reached() {}, recordPlay() {}, began() {}, heard() {} },
  });
  const sent = [];
  const done = [];
  const kept = new Set();
  const looks = { theme: 'light', accent: 'ember', desktop: ['#111', '#222', '#333'], song: 'rgb(240, 230, 220)' };
  const note = { now: null };
  const phones = new Phones({
    player, now: () => clock.now, looks: () => looks, note: () => note.now, isKept: (track) => kept.has(track.id),
    send: (message, phone) => sent.push([JSON.parse(JSON.stringify(message)), phone]),
    run: {
      play: () => player.play(), pause: () => player.pause(), next: () => player.next(), previous: () => player.previous(), seek: (to) => player.seek(to), volume: (to) => player.setVolume(to),
      shuffle: (on) => player.arrange('setShuffle', on), repeat: (way) => player.arrange('setRepeat', way),
    },
    keep: (track, on) => { kept[on ? 'add' : 'delete'](track.id); done.push([on ? 'keep' : 'let go', track.id]); },
    play: (item, how) => done.push(['play', item.id, how]), add: (item, say) => { done.push(['add', item.id]); say(`“${item.title}” added to the queue`); },
    describe: (item) => (item.type === 'track' ? 'Ann Example' : `About ${item.title}`),
    library: async () => [], find: async () => ({ groups: [] }), async* inside() { yield {}; },
    ...more,
  });
  player.onChange = () => {};
  const wish = (what, phone = 1) => phones.hear({ phone, wish: what });
  const come = (phone = 1) => { phones.hear({ phone, on: true }); };
  const told = () => sent.splice(0);
  const start = (tracks = songs(3), at = 0, context = null) => { player.playList(tracks, at, { context }); engine.on('playing', null, engine.id); };
  return { player, phones, engine, clock, sent, done, kept, looks, note, wish, come, told, start };
}

// ---- what a phone is told

test('a phone that comes is told everything', () => {
  const { come, told, start, player, engine } = setup();
  start(songs(3), 0, { type: 'album', id: 'MPREb1', title: 'Owls' });
  engine.t.pos = 61.27;
  player.setVolume(0.5);
  come();
  const [[news, phone], ...rest] = told();
  assert.equal(phone, 1);
  assert.deepEqual(rest, []);
  assert.deepEqual(news.song, { id: 'song1', type: 'track', title: 'Song 1', under: 'Ann Example', covers: [PICTURE.replace('w60-h60', 'w544-h544')], kept: false });
  assert.deepEqual(news.play, { on: true, going: true, at: 61.3, length: 200, speed: 1 });
  assert.deepEqual(news.sound, { volume: 0.5, muted: false });
  assert.deepEqual(news.order, { shuffle: false, repeat: 'off', more: true });
  assert.equal(news.from, 'Owls');
  assert.equal(news.note, null);
  assert.deepEqual(news.looks, { theme: 'light', accent: 'ember', desktop: ['#111', '#222', '#333'], song: 'rgb(240, 230, 220)' });
  assert.deepEqual(news.next.rest, 0);
  assert.deepEqual(news.next.songs.map(({ title, under, length, queued }) => [title, under, length, queued]), [['Song 2', 'Ann Example', '3:20', false], ['Song 3', 'Ann Example', '3:20', false]]);
  assert.equal(new Set(news.next.songs.map(({ uid }) => uid)).size, 2);
  assert.match(news.next.songs[0].covers[0], /=w226-h226/, 'small ones for the list');
});

test('before anything plays there is nothing to see', () => {
  const { come, told } = setup();
  come();
  const [[news]] = told();
  assert.equal(news.song, null);
  assert.deepEqual(news.play, { on: false, going: false, at: 0, length: 0, speed: 1 });
  assert.deepEqual(news.next, { songs: [], rest: 0 });
  assert.equal(news.from, '');
});

test('after that it only hears what has changed', () => {
  const { come, told, start, phones, player, kept, looks, note } = setup();
  start();
  come();
  told();
  phones.tell();
  assert.deepEqual(told(), []);
  player.setVolume(0.3);
  phones.tell();
  assert.deepEqual(told(), [[{ sound: { volume: 0.3, muted: false } }, undefined]]);
  kept.add('song1');
  looks.theme = 'dark';
  note.now = 'YouTube is playing an ad.';
  phones.tell();
  const [[news], ...rest] = told();
  assert.deepEqual(Object.keys(news).sort(), ['looks', 'note', 'song']);
  assert.equal(news.song.kept, true);
  assert.equal(news.note, 'YouTube is playing an ad.');
  assert.deepEqual(rest, []);
});

test('a second phone gets everything, and the first one nothing twice', () => {
  const { come, told, start } = setup();
  start();
  come(1);
  told();
  come(2);
  const all = told();
  assert.equal(all.length, 1);
  assert.equal(all[0][1], 2);
  assert.equal(all[0][0].song.title, 'Song 1');
});

test('a phone that wakes up can ask for everything again', () => {
  const { come, told, start, wish } = setup();
  start();
  come(1);
  come(2);
  told();
  wish({ do: 'look' }, 2);
  const [[news, phone], ...rest] = told();
  assert.deepEqual([phone, news.song.title, news.next.songs.length, rest], [2, 'Song 1', 2, []]);
});

test('nothing is worked out while there is no phone', () => {
  const { come, told, start, phones, player } = setup();
  start();
  phones.tell();
  come();
  phones.hear({ phone: 1, on: false });
  told();
  player.next();
  phones.tell();
  assert.deepEqual(told(), []);
  assert.equal(phones.count, 0);
  come(2);
  assert.equal(told()[0][0].song.title, 'Song 2');
});

test('the place in the song is only told when a phone cannot know it', () => {
  const { come, told, start, phones, player, engine, clock } = setup();
  const pass = (seconds, moved = seconds) => { clock.now += seconds * 1000; engine.t.pos += moved; phones.tell(); };
  start();
  come();
  told();
  for (let i = 0; i < 20; i++) pass(0.5);
  assert.deepEqual(told(), [], 'it counts for itself');
  pass(5, 3);
  assert.equal(told()[0][0].play.at, 13, 'the music stood still for a while');
  player.seek(100);
  phones.tell();
  assert.equal(told()[0][0].play.at, 100);
  engine.on('buffering', null, engine.id);
  phones.tell();
  assert.deepEqual(told()[0][0].play, { on: true, going: false, at: 100, length: 200, speed: 1 });
  pass(3, 0);
  assert.deepEqual(told(), []);
  engine.on('playing', null, engine.id);
  player.setSpeed(1.5);
  phones.tell();
  assert.equal(told()[0][0].play.speed, 1.5);
  pass(4, 6);
  assert.deepEqual(told(), []);
  player.pause();
  phones.tell();
  assert.deepEqual(told()[0][0].play, { on: false, going: false, at: 106, length: 200, speed: 1.5 });
});

test('a long queue is shown in part', () => {
  const { come, told, start, player } = setup();
  start(songs(200));
  player.arrange('add', [song(500)]);
  come();
  const [[{ next }]] = told();
  assert.equal(next.songs.length, 40);
  assert.equal(next.rest, 160);
  assert.deepEqual([next.songs[0].title, next.songs[0].queued, next.songs[1].queued], ['Song 500', true, false]);
});

test('covers of music files come from this computer', () => {
  const { come, told, start } = setup();
  start([song(1, { id: 'local:ab12', source: 'local', thumb: 'musify-art://cover/ab12' }), song(2, { id: 'local:cd34', source: 'local', thumb: null })]);
  come();
  const [[{ song: now, next }]] = told();
  assert.deepEqual(now.covers, ['art/ab12']);
  assert.deepEqual(next.songs[0].covers, []);
  start([song(3), song(1, { id: 'local:ab12', source: 'local', thumb: 'musify-art://cover/ab12' })]);
  come(2);
  assert.deepEqual(told().at(-1)[0].next.songs[0].covers, ['art/small/ab12']);
});

test('an episode has other buttons', () => {
  const { come, told, start } = setup();
  start([song(1, { kind: 'episode' })]);
  come();
  assert.equal(told()[0][0].song.type, 'episode');
});

test('what the player has to say reaches the phones', () => {
  const { come, told, phones } = setup();
  phones.say('Nobody hears this');
  come(1);
  come(2);
  told();
  phones.say('No similar songs were found.');
  phones.say('Only for you', 2);
  assert.deepEqual(told(), [[{ say: 'No similar songs were found.' }, undefined], [{ say: 'Only for you' }, 2]]);
});

// ---- what a phone may do

test('what is pressed on a phone happens here, and is told at once', () => {
  const { come, told, start, player, wish, engine } = setup();
  start();
  come();
  told();
  wish({ do: 'pause' });
  assert.equal(player.playing, false);
  assert.equal(told()[0][0].play.on, false);
  wish({ do: 'play' });
  assert.equal(player.playing, true);
  wish({ do: 'next' });
  assert.equal(player.track.id, 'song2');
  assert.equal(told().at(-1)[0].song.title, 'Song 2');
  wish({ do: 'previous' });
  assert.equal(player.track.id, 'song1');
  wish({ do: 'seek', value: 42.5, id: 'song1' });
  assert.equal(engine.t.pos, 42.5);
  wish({ do: 'volume', value: 0.25 });
  assert.equal(player.volume, 0.25);
  wish({ do: 'mute', value: true });
  assert.equal(player.muted, true);
  wish({ do: 'mute', value: true });
  assert.equal(player.muted, true);
  wish({ do: 'shuffle', value: true });
  assert.equal(player.queue.shuffle, true);
  wish({ do: 'repeat', value: 'one' });
  assert.equal(player.queue.repeat, 'one');
});

test('nonsense does nothing', () => {
  const { come, start, player, wish, done } = setup();
  start();
  come();
  const before = JSON.stringify([player.save(), player.volume, player.muted, player.status]);
  for (const nonsense of [
    {}, { do: 'constructor' }, { do: '__proto__' }, { do: 'hasOwnProperty' }, { do: 7 }, { do: 'seek' }, { do: 'seek', value: '9', id: 'song1' }, { do: 'seek', value: -1, id: 'song1' }, { do: 'seek', value: null, id: 'song1' },
    { do: 'volume', value: 2 }, { do: 'volume', value: 'loud' }, { do: 'shuffle', value: 1 }, { do: 'repeat', value: 'twice' }, { do: 'mute' }, { do: 'jump', uid: 'x' }, { do: 'remove', uid: null }, { do: 'keep', value: 'yes', id: 'song1' },
    { do: 'pick' }, { do: 'pick', id: 'unknown' }, { do: 'add', id: {} }, { do: 'find', value: 7, turn: 1 }, { do: 'open', id: 'unknown' },
  ]) wish(nonsense);
  assert.equal(JSON.stringify([player.save(), player.volume, player.muted, player.status]), before);
  assert.deepEqual(done, []);
});

test('a phone that is gone has no wishes any more', () => {
  const { start, player, wish, come, phones } = setup();
  start();
  wish({ do: 'pause' });
  assert.equal(player.playing, true, 'it never came');
  come();
  phones.hear({ phone: 1, on: false });
  wish({ do: 'pause' });
  assert.equal(player.playing, true);
});

test('a late press does not hit the next song', () => {
  const { come, start, wish, engine, player, done } = setup();
  start();
  come();
  wish({ do: 'keep', value: true, id: 'song1' });
  player.next();
  wish({ do: 'keep', value: true, id: 'song1' });
  wish({ do: 'seek', value: 90, id: 'song1' });
  assert.deepEqual(done, [['keep', 'song1']]);
  assert.equal(engine.t.pos, 0);
});

test('songs of the queue can be jumped to and taken out', () => {
  const { come, told, start, player, wish } = setup();
  start(songs(5));
  come();
  const { songs: next } = told()[0][0].next;
  wish({ do: 'remove', uid: next[1].uid });
  assert.deepEqual(told()[0][0].next.songs.map((s) => s.title), ['Song 2', 'Song 4', 'Song 5']);
  wish({ do: 'jump', uid: next[2].uid });
  assert.equal(player.track.title, 'Song 4');
  wish({ do: 'jump', uid: next[1].uid });
  assert.equal(player.track.title, 'Song 4', 'it is no longer there');
});

test('in a party the phone cannot do more than its owner', () => {
  const { come, told, start, player, wish } = setup();
  start();
  player.party = { role: 'guest', asks: () => false, lead: { more: true } };
  come();
  told();
  for (const what of [{ do: 'pause' }, { do: 'next' }, { do: 'seek', value: 9, id: 'song1' }, { do: 'shuffle', value: true }]) wish(what);
  assert.deepEqual([player.playing, player.track.id, player.queue.shuffle], [true, 'song1', false]);
  assert.deepEqual(told(), []);
});

// ---- choosing music

const ALBUM = { type: 'album', id: 'MPREb1', title: 'Owls', artists: [{ name: 'Ann Example' }], thumb: PICTURE };
const SINGER = { type: 'artist', id: 'UCann', title: 'Ann Example', thumb: PICTURE };
const MIX = { type: 'playlist', id: 'mine:1', title: 'Road trip', mine: true, covers: [1, 2, 3, 4].map((n) => PICTURE.replace('abc', `c${n}`)) };

test('without words the library is shown', async () => {
  const { come, told, wish } = setup({ library: async () => [{ items: [{ type: 'liked', id: 'liked', title: 'Liked Songs' }, MIX, SINGER] }] });
  come();
  told();
  wish({ do: 'find', value: '', turn: 3 });
  await settle();
  const [[{ list }, phone]] = told();
  assert.equal(phone, 1);
  assert.equal(list.turn, 3);
  assert.deepEqual(list.groups[0].rows.map(({ id, type, title, under, opens }) => [id, type, title, under, opens]), [
    ['liked', 'liked', 'Liked Songs', 'About Liked Songs', true], ['mine:1', 'playlist', 'Road trip', 'About Road trip', true], ['UCann', 'artist', 'Ann Example', 'About Ann Example', true]]);
  assert.deepEqual(list.groups[0].rows.map(({ covers }) => covers.length), [0, 4, 1]);
});

test('what is found can be played, put into the queue, or opened', async () => {
  const asked = [];
  const { come, told, wish, done } = setup({ find: async (text) => { asked.push(text); return { groups: [{ title: 'Songs', items: [song(7), song(8)] }, { title: 'Albums', items: [ALBUM] }, { title: 'Artists', items: [] }] }; } });
  come();
  told();
  wish({ do: 'find', value: '  owls ', turn: 1 });
  await settle();
  const [[{ list }]] = told();
  assert.deepEqual(asked, ['owls']);
  assert.deepEqual(list.groups.map(({ title, rows }) => [title, rows.length]), [['Songs', 2], ['Albums', 1]]);
  assert.deepEqual(list.groups[0].rows[0], { id: 'song7', type: 'track', title: 'Song 7', under: 'Ann Example', covers: [PICTURE.replace('w60-h60', 'w226-h226')], length: '3:20', opens: false });
  wish({ do: 'pick', id: 'song8' });
  wish({ do: 'pick', id: 'MPREb1', shuffle: true });
  wish({ do: 'add', id: 'song7' });
  assert.deepEqual(done.map(([what, id]) => [what, id]), [['play', 'song8'], ['play', 'MPREb1'], ['add', 'song7']]);
  assert.equal(done[1][2].shuffle, true);
  assert.deepEqual(told(), [[{ say: '“Song 7” added to the queue' }, 1]]);
});

test('a search that fails or finds nothing says so', async () => {
  let how = async () => { throw new Problem("Can't reach YouTube Music"); };
  const { come, told, wish } = setup({ find: (text) => how(text) });
  come();
  told();
  wish({ do: 'find', value: 'owls', turn: 1 });
  await settle();
  assert.deepEqual(told()[0][0].list, { turn: 1, wrong: "Can't reach YouTube Music" });
  how = async () => ({ groups: [{ title: 'Songs', items: [] }] });
  wish({ do: 'find', value: 'zzz', turn: 2 });
  await settle();
  assert.deepEqual(told()[0][0].list, { turn: 2, groups: [] });
});

test('what could be found is there, together with why that is not everything', async () => {
  const { come, told, wish, done } = setup({ find: async () => ({ groups: [{ title: 'Yours', items: [song(7)] }], problem: new Problem("Can't reach YouTube Music") }) });
  come();
  told();
  wish({ do: 'find', value: 'song', turn: 1 });
  await settle();
  const [[{ list }]] = told();
  assert.equal(list.wrong, "Can't reach YouTube Music");
  assert.deepEqual(list.groups.map(({ title, rows }) => [title, rows.map((row) => row.id)]), [['Yours', ['song7']]]);
  wish({ do: 'pick', id: 'song7' });
  assert.deepEqual(done.map(([what, id]) => [what, id]), [['play', 'song7']]);
});

test('an album shows its songs, and plays from any of them', async () => {
  const { come, told, wish, done } = setup({ library: async () => [{ items: [ALBUM] }], async* inside(item) { assert.equal(item, ALBUM); yield { tracks: songs(3) }; } });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  told();
  wish({ do: 'open', id: 'MPREb1', turn: 2 });
  await settle();
  const [[{ list }]] = told();
  assert.deepEqual([list.turn, list.of.id, list.of.title, list.of.under, list.from, list.more], [2, 'MPREb1', 'Owls', 'About Owls', 0, false]);
  assert.deepEqual(list.of.covers, [PICTURE.replace('w60-h60', 'w544-h544')]);
  assert.deepEqual(list.groups[0].rows.map(({ title, n }) => [title, n]), [['Song 1', 0], ['Song 2', 1], ['Song 3', 2]]);
  wish({ do: 'pick', id: 'song2', of: 'MPREb1', n: 1 });
  const [[what, id, { start, pages }]] = done;
  assert.deepEqual([what, id, start], ['play', 'MPREb1', 1]);
  assert.deepEqual(await all(pages), [['Song 1', 'Song 2', 'Song 3']]);
  wish({ do: 'pick', id: 'song2', of: 'MPREb1', n: 2 });
  wish({ do: 'pick', id: 'song2', of: 'MPREb1', n: 'x' });
  assert.equal(done.length, 1, 'that is another song');
});

test('an episode is followed by the newer ones, not by those below it', async () => {
  const show = { type: 'playlist', id: 'MPSPshow', title: 'Owl talk', thumb: PICTURE }; // some playlists turn out to be podcasts
  const { come, wish, done } = setup({ library: async () => [{ items: [show] }], async* inside() { yield { talk: true, tracks: [song(1, { kind: 'episode' }), song(2, { kind: 'episode' })] }; } });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  wish({ do: 'open', id: 'MPSPshow', turn: 2 });
  await settle();
  wish({ do: 'pick', id: 'song2', of: 'MPSPshow', n: 1 });
  assert.deepEqual([done[0][1], done[0][2].start, done[0][2].pages], ['song2', undefined, undefined]);
});

test('when a page of a long list fails, it can be asked for again', async () => {
  let broken = true;
  const { come, told, wish } = setup({
    library: async () => [{ items: [MIX] }],
    async* inside() { yield { tracks: songs(100), more: true }; if (broken) throw new Problem("Can't reach YouTube Music"); yield { tracks: songs(100), more: false }; },
  });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  wish({ do: 'open', id: 'mine:1', turn: 2 });
  await settle();
  told();
  wish({ do: 'open', id: 'mine:1', turn: 3, from: 100 });
  await settle();
  assert.deepEqual(told()[0][0].list, { turn: 3, wrong: "Can't reach YouTube Music" });
  broken = false;
  wish({ do: 'open', id: 'mine:1', turn: 4, from: 100 });
  await settle();
  const { list } = told()[0][0];
  assert.deepEqual([list.turn, list.from, list.groups[0].rows.length, list.more], [4, 100, 100, false]);
});

test('a long list comes in parts, page after page', async () => {
  let pages = 0;
  const { come, told, wish } = setup({
    library: async () => [{ items: [MIX] }],
    async* inside() { for (let i = 0; i < 5; i++) { pages++; yield { tracks: songs(100).map((s) => ({ ...s, id: `${s.id}p${i}` })), more: i < 4 }; } },
  });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  told();
  wish({ do: 'open', id: 'mine:1', turn: 2 });
  await settle();
  let { list } = told()[0][0];
  assert.deepEqual([list.groups[0].rows.length, list.from, list.more], [100, 0, true]);
  assert.equal(pages, 1, 'no more than is needed');
  wish({ do: 'open', id: 'mine:1', turn: 3, from: 100 });
  await settle();
  ({ list } = told()[0][0]);
  assert.deepEqual([list.groups[0].rows.length, list.groups[0].rows[0].n, list.from, list.more], [100, 100, 100, true]);
  for (const from of [200, 300, 400]) { wish({ do: 'open', id: 'mine:1', turn: 4, from }); await settle(); }
  ({ list } = told().at(-1)[0]);
  assert.deepEqual([list.groups[0].rows.length, list.more], [100, false]);
  wish({ do: 'open', id: 'mine:1', turn: 5 });
  await settle();
  assert.equal(pages, 6, 'opened anew, it is read anew');
});

test('played from the middle, the rest of a long list follows', async () => {
  let pages = 0;
  const { come, wish, done } = setup({ library: async () => [{ items: [MIX] }], async* inside() { for (let i = 0; i < 3; i++) { pages++; yield { tracks: [song(`${i}a`), song(`${i}b`)], more: i < 2 }; } } });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  wish({ do: 'open', id: 'mine:1', turn: 2 });
  await settle();
  assert.equal(pages, 3, 'so few songs are all shown at once');
  wish({ do: 'pick', id: 'song1b', of: 'mine:1', n: 3 });
  assert.equal(done[0][2].start, 3);
  assert.deepEqual((await all(done[0][2].pages)).flat(), ['Song 0a', 'Song 0b', 'Song 1a', 'Song 1b', 'Song 2a', 'Song 2b']);
});

test('what the phone has not seen yet is fetched when it plays', async () => {
  let pages = 0;
  const { come, wish, done } = setup({ library: async () => [{ items: [MIX] }], async* inside() { for (let i = 0; i < 3; i++) { pages++; yield { tracks: songs(100), more: i < 2 }; } } });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  wish({ do: 'open', id: 'mine:1', turn: 2 });
  await settle();
  wish({ do: 'pick', id: 'song5', of: 'mine:1', n: 4 });
  const seen = [];
  for await (const tracks of done[0][2].pages) seen.push([tracks.length, pages]);
  assert.deepEqual(seen, [[100, 1], [100, 2], [100, 3]], 'one after the other');
});

test('a very long page comes in parts too', async () => {
  const { come, told, wish } = setup({ library: async () => [{ items: [{ type: 'local', id: 'local', title: 'Files' }] }], async* inside() { yield { tracks: songs(250) }; } });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  told();
  const seen = [];
  for (const from of [0, 100, 200]) {
    wish({ do: 'open', id: 'local', turn: 2 + from, from });
    await settle();
    const { list } = told()[0][0];
    seen.push([list.groups[0].rows.length, list.more]);
  }
  assert.deepEqual(seen, [[100, true], [100, true], [50, false]]);
});

test('an artist has songs and more to open', async () => {
  const { come, told, wish, done } = setup({
    library: async () => [{ items: [SINGER] }], async* inside() { yield { title: 'Popular', tracks: songs(2), groups: [{ title: 'Albums', items: [ALBUM] }, { title: 'Videos', items: [song(9, { kind: 'video' })] }] }; },
  });
  come();
  wish({ do: 'find', value: '', turn: 1 });
  await settle();
  told();
  wish({ do: 'open', id: 'UCann', turn: 2 });
  await settle();
  const { list } = told()[0][0];
  assert.deepEqual(list.groups.map(({ title, rows }) => [title, rows.map((row) => row.title), rows[0].n]), [['Popular', ['Song 1', 'Song 2'], 0], ['Albums', ['Owls'], undefined], ['Videos', ['Song 9'], undefined]]);
  wish({ do: 'pick', id: 'song9' });
  assert.deepEqual(done[0].slice(0, 2), ['play', 'song9']);
});

test('what was found before a phone slept can still be played', async () => {
  const { come, wish, done, phones } = setup({ find: async () => ({ groups: [{ title: 'Songs', items: [song(7)] }] }) });
  come(1);
  wish({ do: 'find', value: 'x', turn: 1 });
  await settle();
  phones.hear({ phone: 1, on: false });
  come(2);
  wish({ do: 'pick', id: 'song7' }, 2);
  assert.deepEqual(done[0].slice(0, 2), ['play', 'song7']);
});

test('what the app no longer remembers has to be looked for again', () => {
  const { come, told, wish } = setup();
  come();
  told();
  wish({ do: 'pick', id: 'song7' });
  assert.deepEqual(told(), [[{ say: 'That was too long ago. Please look for it again.' }, 1]]);
});

test('it does not remember more and more', async () => {
  let n = 0;
  const { come, wish, phones } = setup({ find: async () => ({ groups: [{ title: 'Songs', items: songs(100).map((s) => ({ ...s, id: `x${n++}` })) }] }) });
  come();
  for (let i = 0; i < 60; i++) { wish({ do: 'find', value: 'x', turn: i }); await settle(); }
  assert.ok(phones.known.size <= 3000);
  assert.ok(phones.known.has(`x${n - 1}`));
});
