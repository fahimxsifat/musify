import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Player, Queue, Party, newCode, codeIn, keysOf, lock, unlock } = load(['format.js', 'queue.js', 'player.js', 'party.js'],
  ['Player', 'Queue', 'Party', 'newCode', 'codeIn', 'keysOf', 'lock', 'unlock']);

const catalogue = new Map(); // what can be found by its id
function song(name, extra = {}) {
  const made = {
    type: 'track', id: name.padEnd(11, '-'), title: name, artists: [{ name: 'Ann Example', id: 'UCann' }], album: null, duration: 200,
    thumb: 'https://i.ytimg.com/vi/x/default.jpg', explicit: false, kind: 'song', ...extra,
  };
  catalogue.set(made.id, made);
  return made;
}
const [ONE, TWO, THREE] = ['one', 'two', 'three'].map((name) => song(name));

// ---- the code, and what is said

test('a code can be read aloud without mistakes', () => {
  const codes = Array.from({ length: 500 }, newCode);
  for (const code of codes) assert.match(code, /^(?=.*\d)[2-9A-HJKMNP-Z]{4}-[2-9A-HJKMNP-Z]{4}$/);
  assert.equal(new Set(codes).size, 500);
});

test('a code is found in what was typed or pasted', () => {
  assert.equal(codeIn('k7pm-2qxd'), 'K7PM-2QXD');
  assert.equal(codeIn('  K7PM2QXD '), 'K7PM-2QXD');
  assert.equal(codeIn('k7pm 2qxd'), 'K7PM-2QXD');
  assert.equal(codeIn('Hear what they hear, with Musify: K7PM-2QXD. See you there!'), 'K7PM-2QXD');
  assert.equal(codeIn('Meet me here K7PM-2QXD'), 'K7PM-2QXD');
  assert.equal(codeIn('k7pm-2qxd@Notes.Example.org.'), 'K7PM-2QXD@notes.example.org');
  for (const nothing of ['', 'K7PM', 'K0PM-2QXD', 'what they hear', 'AK7PM-2QXD', 'K7PM-2QXDA']) assert.equal(codeIn(nothing), null, nothing);
});

test('only who knows the code can read what is said', async () => {
  const [mine, yours, other] = await Promise.all([keysOf('K7PM-2QXD'), keysOf('K7PM-2QXD'), keysOf('K7PM-2QXE')]);
  assert.equal(mine.room, yours.room);
  assert.notEqual(mine.room, other.room);
  assert.match(mine.room, /^[\w-]{20,64}$/);
  assert.doesNotMatch(mine.room, /K7PM|2QXD/i);
  const said = await lock(mine.key, { what: 'Owls' });
  assert.doesNotMatch(atob(said), /Owls/);
  assert.deepEqual(await unlock(yours.key, said), { what: 'Owls' });
  assert.equal(await unlock(other.key, said), null);
  assert.equal(await unlock(yours.key, 'nonsense'), null);
  assert.notEqual(said, await lock(mine.key, { what: 'Owls' }), 'the same words look different every time');
});

// ---- several people with a player each. Time only passes when a test says so.

class Engine {
  constructor(clock, wait) { this.clock = clock; this.wait = wait; this.t = { pos: 0, dur: 200 }; this.speed = 1; this.log = []; this.starts = null; this.sounds = false; }
  load(track, { start, play }) {
    this.id = track.id;
    this.log.push(`load ${track.title}@${Math.round(start)}`);
    this.t = { pos: start, dur: this.lasts?.[track.title] || track.duration };
    this.sounds = false;
    this.refused = this.refuses?.includes(track.title);
    this.starts = play || this.refused ? this.clock.now + this.wait * 1000 : null;
  }
  play() { this.log.push('play'); if (!this.sounds) this.starts = this.clock.now + 100; }
  pause() { this.log.push('pause'); this.sounds = false; this.starts = null; }
  stop() { this.id = null; this.sounds = false; this.starts = null; }
  seek(to) { this.log.push(`seek ${Math.round(to)}`); this.t.pos = to; if (this.sounds) { this.sounds = false; this.starts = this.clock.now + this.wait * 1000; } }
  nudge() {} setVolume() {} fade() {} hold() {} follow() {}
  setSpeed(speed) { this.speed = speed; }
  time() { return { ...this.t }; }
  waiting() { return false; }
  pass(seconds) {
    if (this.starts !== null && this.clock.now >= this.starts) {
      this.starts = null;
      if (this.refused) { this.on('error', { reason: 'refused' }, this.id); return; }
      this.sounds = true;
      this.on('playing', null, this.id);
    }
    if (!this.sounds) return;
    this.t.pos += seconds * this.speed;
    if (this.t.pos >= this.t.dur) { this.sounds = false; this.on('ended', null, this.id); }
  }
}

const MISSED = "That didn't reach the others. Check your internet connection."; // as the wire says it

// Passes everything on to everybody in the same room, the sender included, like the service does. That may take a while.
// What is said at the same time gets there in the order of the people, however long it took to encrypt it.
class Service {
  constructor(clock) { this.clock = clock; this.wires = []; this.passed = []; this.down = false; this.takes = () => 0; this.sent = []; this.mail = []; }
  deliver() {
    for (const { wire, ...letter } of this.sent.splice(0).sort((one, other) => this.wires.indexOf(one.wire) - this.wires.indexOf(other.wire))) {
      this.mail.push({ ...letter, at: Math.max(this.clock.now + this.takes() * 1000, this.mail.at(-1)?.at ?? 0) });
    }
    const due = this.mail.filter((letter) => letter.at <= this.clock.now);
    this.mail = this.mail.slice(due.length);
    for (const { room, text } of due) for (const { party, room: here, dead } of this.wires) if (here === room && !dead) party.hear(text);
    return due.length > 0;
  }
  wire() {
    const wire = {
      open: (place) => { Object.assign(wire, place); if (!this.down) queueMicrotask(() => wire.party.connected(true)); },
      close: () => { wire.room = null; },
      again: () => { wire.dead = false; queueMicrotask(() => wire.party.connected(true)); },
      send: async ({ room }, text) => {
        if (this.down) throw new Error(MISSED);
        this.passed.push(text);
        this.sent.push({ wire, room, text });
        return Math.floor(this.clock.now / 1000);
      },
    };
    this.wires.push(wire);
    return wire;
  }
}

function world() {
  const clock = { now: 1_800_000_000_000 };
  const service = new Service(clock);
  const people = [];
  const person = (name, { wrong = 0, wait = 0.5, ...how } = {}) => {
    const engine = Object.assign(new Engine(clock, wait), how);
    const told = [];
    const asked = [];
    const api = {
      alternatives: async () => [], radio: async (id) => { asked.push(id); return { tracks: [song('similar')] }; }, episodesAfter: async () => [],
      leftAt: () => 0, reached() {}, recordPlay() {}, began() {}, heard() {},
    };
    const player = new Player({ engines: { yt: engine }, queue: new Queue(() => 0), api, now: () => clock.now, notify: (text) => told.push(text) });
    player.autoplay = false;
    const wire = service.wire();
    const party = wire.party = new Party({ player, wire, find: async (ids) => ids.map((id) => catalogue.get(id)).filter(Boolean), now: () => clock.now + wrong * 1000, notify: (text) => told.push(text) });
    player.onChange = () => party.check();
    const me = { name, player, engine, party, told, asked, wire, get at() { return player.time().pos; }, get next() { return player.queue.upcoming.map((entry) => entry.track.title); } };
    people.push(me);
    return me;
  };
  // Until everybody has read and said everything.
  const settle = async () => {
    for (let quiet = 0; quiet < 2; quiet++) {
      const before = people.flatMap(({ party }) => [party.hearing, party.saying]);
      await Promise.all(before);
      await new Promise((done) => setImmediate(done));
      if (people.flatMap(({ party }) => [party.hearing, party.saying]).some((work, i) => work !== before[i])) quiet = -1;
      else if (service.deliver()) quiet = -1;
    }
  };
  // Lets `seconds` pass for everybody.
  const pass = async (seconds) => {
    for (let i = 0; i < seconds * 4; i++) {
      clock.now += 250;
      service.deliver();
      for (const { engine, player, party } of people) { engine.pass(0.25); player.tick(); party.tick(); }
      await settle();
    }
  };
  return { clock, service, person, pass, settle };
}

// Ann leads, and Ben joins while her first song plays.
async function together({ open = true, ann: hers = {}, ben: his = {}, songs = [ONE, TWO, THREE] } = {}) {
  const w = world();
  const [ann, ben] = [w.person('Ann', hers), w.person('Ben', his)];
  ann.player.playList(songs, 0);
  await w.pass(10);
  await ann.party.start('Ann', { open });
  await w.settle();
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(6);
  const carl = async () => { const other = w.person('Carl'); await other.party.join(ann.party.code, 'Carl'); await w.pass(4); return other; };
  return { ...w, ann, ben, carl };
}

const near = (one, other, what) => assert.ok(Math.abs(one.at - other.at) < 1.3, `${what || 'they hear the same'}: ${one.at} and ${other.at}`);
const jumps = ({ engine }) => engine.log.filter((line) => line.startsWith('seek')).length;
const loads = ({ engine }) => engine.log.filter((line) => line.startsWith('load')).length;
const names = ({ party }) => party.people.map((person) => person.name);

test('who joins hears the same song at the same place', async () => {
  const { ann, ben } = await together();
  assert.equal(ben.player.track.id, ONE.id);
  assert.equal(ben.player.status, 'playing');
  near(ann, ben);
  assert.deepEqual(names(ann), ['Ann', 'Ben']);
  assert.deepEqual(names(ben), ['Ann', 'Ben']);
  assert.ok(ann.told.includes('Ben is listening along'));
  assert.equal(loads(ben), 1);
});

test('pausing, going on, jumping and the next song happen for both', async () => {
  const { ann, ben, pass } = await together();
  ann.player.pause();
  await pass(2);
  assert.equal(ben.player.status, 'paused');
  near(ann, ben, 'paused at the same place');
  ann.player.play();
  await pass(3);
  assert.equal(ben.player.status, 'playing');
  near(ann, ben);
  ann.player.seek(120);
  await pass(4);
  near(ann, ben, 'after a jump');
  ann.player.next();
  await pass(4);
  assert.equal(ben.player.track.id, TWO.id);
  near(ann, ben, 'in the next song');
  assert.deepEqual(ben.told, ['Ann paused the music', 'Ann pressed play', 'Ann jumped to 2:00', 'Ann went to the next song']);
});

test('one song follows the other without anybody doing anything', async () => {
  const { ann, ben, pass, service } = await together();
  ann.player.seek(190);
  await pass(4);
  const before = service.passed.length;
  await pass(12);
  assert.equal(ann.player.track.id, TWO.id);
  assert.equal(ben.player.track.id, TWO.id);
  near(ann, ben);
  assert.equal(loads(ben), 2, 'nobody is thrown back');
  await pass(60);
  assert.equal(service.passed.length, before + 1, 'there is one message for each song');
});

test('whoever is slower catches up, and stays near from then on', async () => {
  const { ann, ben, pass } = await together({ ben: { wait: 2.5 } });
  await pass(12);
  near(ann, ben);
  const before = jumps(ben);
  assert.ok(before <= 2, `${before} jumps`);
  ann.player.seek(100);
  await pass(10);
  near(ann, ben);
  assert.ok(jumps(ben) <= before + 2, `${jumps(ben) - before} more jumps`);
});

test('going on after a pause is quicker than a jump, and one says nothing about the other', async () => {
  const { ann, ben, pass } = await together({ open: false, ben: { wait: 1.75 } });
  await pass(20);
  const before = jumps(ben);
  for (let i = 0; i < 4; i++) {
    ben.player.pause();
    await pass(8);
    ben.player.play();
    await pass(8);
    near(ann, ben, `pause ${i}`);
  }
  assert.equal(jumps(ben), before + 4, 'each of them takes one jump');
  ann.player.seek(20);
  await pass(8);
  near(ann, ben, 'after a jump');
  assert.equal(jumps(ben), before + 5);
});

test('if the one who leads is slow, everybody else goes on, and they catch up', async () => {
  const { ann, ben, pass } = await together();
  ann.engine.wait = 4;
  ann.player.next();
  await pass(12);
  near(ann, ben);
  assert.equal(jumps(ben), 0);
});

for (const who of ['ann', 'ben']) {
  test(`a clock that is wrong does no harm: ${who}`, async () => {
    const { ann, ben, pass } = await together({ [who]: { wrong: 95 } });
    await pass(6);
    near(ann, ben);
    ann.player.next();
    await pass(4);
    near(ann, ben);
  });
}

test('after an advert, one is where the others are', async () => {
  const { ann, ben, pass } = await together();
  const before = jumps(ben);
  ann.player.next();
  await pass(0.25);
  Object.assign(ben.engine, { starts: null, sounds: false }); // something else is shown
  await pass(15);
  assert.equal(jumps(ben), before, 'it is left alone meanwhile');
  ben.engine.starts = 0;
  await pass(6);
  near(ann, ben);
});

// ---- who may choose

test('if everybody may choose, the buttons work for everybody', async () => {
  const { ann, ben, pass } = await together();
  ben.player.next();
  assert.equal(ben.player.track.id, TWO.id, 'at once on the own computer');
  await pass(3);
  assert.equal(ann.player.track.id, TWO.id);
  near(ann, ben);
  assert.equal(loads(ben), 2, 'the answer changes nothing');
  assert.deepEqual(ann.told.splice(0), ['Ben is listening along', 'Ben went to the next song']);
  ben.player.pause();
  await pass(2);
  assert.equal(ann.player.status, 'paused');
  ben.player.play();
  await pass(2);
  assert.equal(ann.player.status, 'playing');
  ben.player.seek(50);
  await pass(4);
  assert.ok(ann.at > 50 && ann.at < 58, String(ann.at));
  near(ann, ben);
  assert.deepEqual(ann.told.splice(0), ['Ben paused the music', 'Ben pressed play', 'Ben jumped to 0:50']);
  assert.deepEqual(ben.told, [], 'nobody is told what they did themselves');
});

test('songs, albums and playlists that somebody chooses play for everybody', async () => {
  const { ann, ben, pass, carl: comes } = await together();
  const carl = await comes();
  const list = Array.from({ length: 80 }, (_, i) => song(`song${i}`));
  const context = { type: 'playlist', id: 'PLowls', title: 'Owls' };
  ben.player.playList(list, 4, { context });
  assert.equal(ben.player.track.title, 'song4');
  await pass(4);
  assert.equal(ann.player.track.title, 'song4');
  assert.equal(ann.player.queue.upcoming.length, 75, 'the whole rest of the list');
  assert.deepEqual(ann.next.slice(0, 3), ['song5', 'song6', 'song7']);
  assert.equal(ann.player.context.title, 'Owls');
  assert.equal(carl.player.track.title, 'song4');
  assert.ok(carl.player.queue.upcoming.length >= 10);
  assert.equal(carl.player.context.title, 'Owls');
  near(ann, ben);
  near(ann, carl);
  assert.equal(loads(ben), 2);
  assert.ok(ann.told.includes('Ben chose “song4”') && carl.told.includes('Ben chose “song4”'));
  carl.player.jump(carl.player.queue.upcoming[2].uid);
  await pass(4);
  for (const one of [ann, ben, carl]) assert.equal(one.player.track.title, 'song7');
  assert.ok(ben.told.includes('Carl chose “song7”'));
});

test('if one chooses, the others can only pause for themselves', async () => {
  const { ann, ben, pass } = await together({ open: false });
  ben.player.next();
  ben.player.seek(3);
  ben.player.playList([song('owls')], 0);
  assert.equal(ben.player.arrange('add', [song('owls')]), false);
  await pass(4);
  assert.equal(ann.player.track.id, ONE.id);
  assert.equal(ben.player.track.id, ONE.id);
  assert.deepEqual(ben.told, ['Only Ann chooses the music in this party'], 'said once');
  near(ann, ben);
  ben.player.pause();
  await pass(20);
  assert.equal(ann.player.status, 'playing');
  assert.equal(ben.player.status, 'paused');
  assert.equal(ben.party.apart, true);
  ann.player.next();
  await pass(4);
  ben.player.play();
  await pass(6);
  assert.equal(ben.player.track.id, TWO.id);
  near(ann, ben, 'caught up');
  assert.equal(ben.party.apart, false);
});

test('who leads can change who may choose', async () => {
  const { ann, ben, pass } = await together();
  ann.party.setOpen(false);
  await pass(1);
  ben.player.next();
  await pass(2);
  assert.equal(ann.player.track.id, ONE.id);
  assert.deepEqual(ben.told, ['Now only Ann chooses the music', 'Only Ann chooses the music in this party']);
  ann.party.setOpen(true);
  await pass(1);
  ben.player.next();
  await pass(2);
  assert.equal(ann.player.track.id, TWO.id);
  assert.equal(ben.told.at(-1), 'Now everybody can choose the music');
});

test('pressing a button twice counts twice', async () => {
  const { ann, ben, pass, service } = await together();
  service.takes = () => 0.4;
  ann.player.next();
  await pass(3);
  ann.player.jump(ann.player.queue.entries[0].uid);
  await pass(3);
  ben.player.next();
  ben.player.next();
  await pass(6);
  for (const one of [ann, ben]) assert.equal(one.player.track.id, THREE.id);
  assert.equal(ann.player.queue.position, 2);
});

test('and so it does right after choosing something', async () => {
  const { ann, ben, pass, service } = await together();
  service.takes = () => 0.4;
  ben.player.playList([song('x1'), song('x2'), song('x3')], 0);
  ben.player.next();
  await pass(6);
  for (const one of [ann, ben]) assert.equal(one.player.track.title, 'x2');
});

test('two people who press the same button at the same time skip one song', async () => {
  const { ann, ben, pass, carl: comes } = await together();
  const carl = await comes();
  ben.player.next();
  carl.player.next();
  await pass(4);
  for (const one of [ann, ben, carl]) assert.equal(one.player.track.id, TWO.id);
});

test('songs can be added for everybody, and the list can be changed', async () => {
  const { ann, ben, pass } = await together();
  ben.player.arrange('add', [song('owls')]);
  assert.deepEqual(ben.next, ['owls', 'two', 'three'], 'at once on the own computer');
  await pass(2);
  assert.deepEqual(ann.next, ['owls', 'two', 'three']);
  assert.deepEqual(ben.next, ['owls', 'two', 'three']);
  assert.ok(ann.told.includes('Ben added “owls”'));
  ben.player.arrange('addNext', Array.from({ length: 30 }, (_, i) => song(`many${i}`)));
  await pass(2);
  assert.equal(ann.player.queue.queued.length, 31);
  assert.equal(ann.next[29], 'many29');
  assert.ok(ann.told.includes('Ben added 30 songs'));
  ben.player.arrange('clearQueued');
  await pass(2);
  assert.deepEqual(ann.next, ['two', 'three']);
  const [two, three] = ben.player.queue.upcoming;
  ben.player.arrange('move', three.uid, two.uid);
  await pass(2);
  assert.deepEqual(ann.next, ['three', 'two']);
  ben.player.arrange('remove', two.uid);
  await pass(2);
  assert.deepEqual(ann.next, ['three']);
  assert.deepEqual(ben.next, ['three']);
  ben.player.arrange('add', ['owls', 'bats', 'mice'].map((id) => song(id)));
  await pass(2);
  const [owls, bats, mice, last] = ben.player.queue.upcoming;
  ben.player.arrange('move', [bats.uid, mice.uid], owls.uid);
  await pass(2);
  assert.deepEqual(ann.next, ['bats', 'mice', 'owls', 'three'], 'also several at once');
  ben.player.arrange('remove', [bats.uid, owls.uid, mice.uid]);
  await pass(2);
  for (const one of [ann, ben]) assert.deepEqual(one.next, ['three']);
  assert.equal(ann.player.queue.upcoming[0].uid, last.uid);
  ben.player.arrange('setRepeat', 'one');
  ben.player.changed();
  await pass(2);
  assert.equal(ann.player.queue.repeat, 'one');
  ben.player.arrange('setShuffle', true);
  await pass(2);
  assert.equal(ann.player.queue.shuffle, true);
});

test('the others know what comes next', async () => {
  const { ann, ben, pass } = await together();
  assert.deepEqual(ben.next, ['two', 'three']);
  ann.player.arrange('add', [song('owls')]);
  ann.player.changed();
  await pass(2);
  assert.deepEqual(ben.player.queue.upcoming.map((entry) => [entry.track.title, entry.from]), [['owls', 'queue'], ['two', 'context'], ['three', 'context']]);
});

test('one song that repeats does so for everybody', async () => {
  const { ann, ben, pass } = await together();
  ann.player.arrange('setRepeat', 'one');
  ann.player.changed();
  ann.player.seek(190);
  await pass(20);
  assert.equal(ann.player.track.id, ONE.id);
  assert.equal(ben.player.track.id, ONE.id);
  assert.ok(ann.at < 15);
  near(ann, ben);
  assert.deepEqual(ben.next, ['two', 'three']);
});

test('the video instead of the song, and another speed', async () => {
  const { ann, ben, pass } = await together();
  ben.player.speeds.music = 1.5; // when listening alone
  const video = { ...song('film', { kind: 'video', duration: 210 }), was: ONE.id, first: { kind: 'song', duration: 200 } };
  ben.player.become(video, 0);
  await pass(4);
  assert.equal(ann.player.track.id, video.id);
  assert.equal(ann.player.track.was, ONE.id);
  assert.equal(ben.player.track.id, video.id);
  assert.equal(loads(ben), 2);
  near(ann, ben);
  assert.equal(ben.player.speed, 1);
  ben.player.setSpeed(1.25);
  await pass(4);
  assert.equal(ann.player.speed, 1.25);
  assert.equal(ben.player.speed, 1.25);
  await pass(20);
  near(ann, ben, 'at another speed');
  await ben.party.leave();
  assert.equal(ben.player.speed, 1.5);
});

test('similar songs come from the one who leads', async () => {
  const { ann, ben, pass } = await together({ songs: [ONE] });
  ann.player.autoplay = ben.player.autoplay = true;
  ann.player.seek(190);
  await pass(20);
  assert.equal(ann.player.track.title, 'similar');
  assert.equal(ben.player.track.title, 'similar');
  assert.deepEqual(ben.asked, []);
});

// ---- when it doesn't go as planned

test('a version that is shorter waits for the others', async () => {
  const { ann, ben, pass } = await together({ ben: { lasts: { one: 180 } } });
  ann.player.seek(175);
  await pass(10);
  assert.equal(ann.player.track.id, ONE.id);
  assert.equal(ben.player.playing, false);
  await pass(26);
  assert.equal(ben.player.track.id, TWO.id);
  assert.equal(ben.player.status, 'playing');
  near(ann, ben);
  assert.equal(loads(ben), 2, 'it is not tried again and again');
});

test('a song that somebody can\'t hear leaves a gap for them alone', async () => {
  const { ann, ben, pass } = await together({ ben: { refuses: ['two'] } });
  ann.player.next();
  await pass(20);
  assert.equal(ann.player.track.id, TWO.id);
  assert.equal(ann.player.status, 'playing');
  assert.equal(ben.player.track.id, TWO.id);
  assert.equal(ben.player.playing, false);
  assert.equal(loads(ben), 2, 'it is not tried again and again');
  assert.ok(ben.told.includes('“two” can\'t be played here. The next song brings you back to the others.'));
  ann.player.next();
  await pass(5);
  assert.equal(ben.player.track.id, THREE.id);
  assert.equal(ben.player.status, 'playing');
  near(ann, ben);
});

test('a connection that comes back', async () => {
  const { ann, ben, pass } = await together();
  const { room } = ben.wire;
  ben.party.connected(false);
  ben.wire.room = null;
  ann.player.next();
  await pass(5);
  assert.equal(ben.player.track.id, ONE.id, 'not a word of it was heard');
  ben.wire.room = room;
  ben.party.connected(true);
  await pass(5);
  assert.equal(ben.player.track.id, TWO.id);
  near(ann, ben);
  assert.deepEqual(ann.told, ['Ben is listening along'], 'they were never gone');
});

test('without a connection, the music goes on for everybody', async () => {
  const { ann, ben, pass, service } = await together();
  service.down = true;
  ann.player.seek(190);
  await pass(5);
  ben.player.seek(192);
  await pass(20);
  assert.equal(ben.player.track.id, TWO.id);
  assert.equal(ben.player.status, 'playing');
  assert.ok(ben.told.includes(MISSED));
  service.down = false;
  await pass(8);
  near(ann, ben);
});

test('after the computer slept, everybody is together again', async () => {
  const { ann, ben, pass, clock } = await together({ songs: [song('long', { duration: 5000 })] });
  clock.now += 600_000;
  ben.engine.t.pos += 600; // his went on
  for (const { wire } of [ann, ben]) wire.dead = true; // the service hung up meanwhile, which nobody noticed
  await pass(6);
  near(ann, ben);
  assert.ok(ann.at < 60, 'the one who leads goes on where they were');
});

test('the same song twice in a row is heard twice by everybody', async () => {
  const { ann, ben, pass } = await together({ songs: [ONE, ONE, TWO] });
  ann.player.seek(190);
  await pass(5);
  ben.engine.t.pos = ann.at - 1; // so that he is still at the end when she begins again
  while (ann.at > 100) await pass(0.25);
  await pass(12);
  assert.equal(ann.player.track.id, ONE.id);
  assert.equal(ben.player.track.id, ONE.id);
  assert.equal(ben.player.playing, true);
  near(ann, ben);
  assert.deepEqual(ben.next, ['two']);
});

test('going back at the last moment brings everybody back', async () => {
  const { ann, ben, pass, service } = await together();
  ann.player.seek(190);
  await pass(5);
  service.takes = () => 1;
  while (ann.at < 199) await pass(0.25);
  ben.engine.t.pos = 199.8;
  ann.player.previous();
  await pass(0.5);
  assert.equal(ben.player.track.id, TWO.id, 'for him it was over');
  await pass(8);
  assert.equal(ben.player.track.id, ONE.id);
  near(ann, ben);
});

test('a song that ended here is picked up again if the others are in the middle of it', async () => {
  const { ann, ben, pass } = await together({ songs: [ONE] });
  await pass(20);
  ben.engine.t.pos = 199;
  await pass(8);
  assert.equal(ben.player.playing, true);
  near(ann, ben);
});

test('what stopped without the internet goes on when it is back', async () => {
  const { ann, ben, pass } = await together();
  ben.party.connected(false);
  ben.engine.sounds = false;
  ben.engine.on('error', { reason: 'offline' }, ben.engine.id);
  await pass(4);
  assert.equal(ben.player.playing, false);
  ben.party.connected(true);
  await pass(6);
  assert.equal(ben.player.playing, true);
  near(ann, ben);
});

test('however often it had to be moved, nobody stays far behind', async () => {
  const { ann, ben, pass } = await together({ songs: [song('long', { duration: 5000 })] });
  for (let i = 0; i < 9; i++) { ben.engine.t.pos -= 12; await pass(6); }
  ben.engine.t.pos -= 12;
  await pass(45);
  assert.ok(Math.abs(ann.at - ben.at) < 5, `${ann.at} and ${ben.at}`);
  assert.ok(jumps(ben) < 13, `${jumps(ben)} jumps`);
});

test('what the sleep timer ends goes on for the others', async () => {
  const { ann, ben, pass } = await together();
  ben.player.sleepIn(0.2);
  await pass(20);
  assert.equal(ben.player.status, 'paused');
  assert.equal(ann.player.status, 'playing');
  assert.equal(ben.party.apart, true);
  ann.player.sleepIn(0.2);
  await pass(20);
  assert.equal(ann.player.status, 'paused');
  assert.equal(ann.party.role, null, 'nobody wakes up whoever leads');
  assert.ok(ben.told.includes('Ann ended the party'));
});

test('what a listener does stays, however long the way to the others is', async () => {
  const { ann, ben, pass, service } = await together();
  service.takes = () => 0.9;
  const holds = async (seconds, what, check) => { for (let i = 0; i < seconds * 4; i++) { await pass(0.25); assert.ok(check(), `${what}, ${i / 4} seconds later`); } };
  ben.player.next();
  await holds(6, 'the next song', () => ben.player.track.id === TWO.id && ben.player.playing);
  assert.equal(loads(ben), 2);
  near(ann, ben);
  ben.player.pause();
  await holds(5, 'the pause', () => ben.player.status === 'paused');
  assert.equal(ann.player.status, 'paused');
  ben.player.play();
  await holds(5, 'the music', () => ben.player.playing);
  ben.player.seek(150);
  await holds(5, 'the jump', () => ben.at >= 150);
  near(ann, ben);
  ben.player.playList([song('x1'), song('x2')], 0);
  await holds(6, 'the new list', () => ben.player.track.title === 'x1');
  near(ann, ben);
  ben.player.arrange('add', [song('owls')]);
  await holds(4, 'the added song', () => ben.next.includes('owls'));
});

test('who comes during a pause waits like everybody else', async () => {
  const { ann, ben, pass, carl: comes } = await together();
  ann.player.pause();
  await pass(3);
  const carl = await comes();
  assert.equal(carl.player.track.id, ONE.id);
  assert.equal(carl.player.status, 'paused');
  near(ann, carl);
  carl.player.play();
  await pass(5);
  for (const one of [ann, ben]) { assert.equal(one.player.status, 'playing'); near(one, carl); }
  assert.ok(ann.told.includes('Carl pressed play') && ben.told.includes('Carl pressed play'));
});

// Numbers that look like chance, but are the same every time.
function dice(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const [FIRST_SEED, SEEDS] = [Number(process.env.SEED || 1), Number(process.env.SEEDS || 6)];
for (let seed = FIRST_SEED; seed < FIRST_SEED + SEEDS; seed++) {
  test(`whatever three people press, in the end they hear the same: ${seed}`, async () => {
    const chance = dice(seed);
    const any = (list) => list[Math.floor(chance() * list.length)];
    const how = () => ({ wrong: any([0, 0, 0.2, -40, 7000]), wait: any([0.25, 0.5, 1, 2]) });
    const { ann, ben, pass, service, person } = await together({ ann: how(), ben: how(), songs: Array.from({ length: 12 }, (_, i) => song(`list${i}`, { duration: 30 + i * 11 })) });
    const carl = person('Carl', how());
    await carl.party.join(ann.party.code, 'Carl');
    await pass(3);
    const slowness = any([0.1, 0.4, 1.2]);
    service.takes = () => chance() * slowness;
    const log = [];
    const lengths = Array.from({ length: 40 }, () => 20 + Math.floor(chance() * 200));
    const more = (n) => Array.from({ length: n }, () => { const i = Math.floor(chance() * 40); return song(`more${i}`, { duration: lengths[i] }); });
    const doings = {
      toggle: ({ player }) => player.toggle(), next: ({ player }) => player.next(), previous: ({ player }) => player.previous(),
      seek: ({ player }) => player.seek(chance() * 220), speed: ({ player }) => player.setSpeed(any([0.75, 1, 1, 1.5])),
      choose: ({ player }) => player.playList(more(1 + Math.floor(chance() * 30)), 0), add: ({ player }) => player.arrange('add', more(2)), addNext: ({ player }) => player.arrange('addNext', more(1)),
      remove: ({ player }) => { const entry = any(player.queue.upcoming); if (entry) player.arrange('remove', entry.uid); },
      jump: ({ player }) => { const entry = any(player.queue.upcoming); if (entry) player.jump(entry.uid); },
      move: ({ player }) => { const [one, other] = [any(player.queue.upcoming), any(player.queue.upcoming)]; if (one && one !== other) player.arrange('move', one.uid, other.uid); },
      clear: ({ player }) => player.arrange('clearQueued'), shuffle: ({ player }) => player.arrange('setShuffle', !player.queue.shuffle),
      repeat: ({ player }) => player.arrange('setRepeat', any(['off', 'all', 'one'])), wait: () => {}, down: () => { service.down = !service.down; },
    };
    for (let i = 0; i < 70; i++) {
      const [who, what] = [any([ann, ben, carl]), any(Object.keys(doings))];
      log.push(`${who.name} ${what}`);
      doings[what](who);
      await pass(any([0, 0.25, 0.5, 1, 3, 12]));
    }
    service.down = false;
    const quiet = () => ann.player.track && ann.at > 9 && (ann.player.track.duration - ann.at) / ann.player.speed > 5;
    await pass(16);
    if (!ann.player.playing) { ann.player.playList([song('last', { duration: 100 }), song('verylast')], 0); await pass(8); }
    for (let i = 0; i < 100 && !quiet(); i++) await pass(2);
    const said = `${log.slice(-12).join(', ')} — ${JSON.stringify([ann, ben, carl].map((one) => [one.name, one.party.role, one.player.track?.title, one.player.status, one.at, one.party.asking]))}`;
    for (const one of [ben, carl]) {
      assert.equal(one.party.role, 'guest', said);
      assert.equal(one.player.track?.id, ann.player.track.id, said);
      assert.equal(one.player.playing, ann.player.playing, said);
      assert.ok(Math.abs(one.at - ann.at) < 1.3 * 1.5 * 1.5, said);
      assert.equal(one.player.speed, ann.player.speed, said);
      assert.deepEqual([one.player.queue.shuffle, one.player.queue.repeat], [ann.player.queue.shuffle, ann.player.queue.repeat], said);
      const ahead = ann.party.look().next.map((entry) => entry.track.title); // at the end of a list that repeats, that is its first song
      assert.deepEqual(one.next.slice(0, 4), ahead.slice(0, 4), said);
    }
  });
}

// ---- coming and going

test('who leaves has their own music back', async () => {
  const w = world();
  const [ann, ben] = [w.person('Ann'), w.person('Ben')];
  ann.player.playList([ONE], 0);
  ben.player.playList([song('mine'), song('later')], 0, { context: { type: 'playlist', id: 'mine:1', title: 'Mine' } });
  await w.pass(30);
  await ann.party.start('Ann', { open: true });
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(4);
  assert.equal(ben.player.track.id, ONE.id);
  assert.equal(ben.player.save().queue.entries[0].track.title, 'mine', 'only the own music is remembered');
  await ben.party.leave();
  await w.pass(1);
  assert.equal(ben.player.track.title, 'mine');
  assert.equal(ben.player.status, 'paused');
  assert.equal(ben.player.context.title, 'Mine');
  assert.deepEqual(ben.next, ['later']);
  assert.ok(Math.abs(ben.at - 30) < 2);
  assert.equal(ben.party.role, null);
  ben.player.next();
  assert.equal(ben.player.track.title, 'later', 'the buttons are their own again');
  assert.deepEqual(names(ann), ['Ann']);
  assert.ok(ann.told.includes('Ben left'));
});

test('when the one who leads ends it, it is over for all', async () => {
  const { ann, ben, pass } = await together();
  await ann.party.leave();
  await pass(1);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes('Ann ended the party'));
  assert.equal(ann.player.status, 'playing', 'who leads goes on listening');
});

test('who leads can take somebody out', async () => {
  const { ann, ben, pass } = await together();
  const { me, number } = ben.party;
  const { key } = await keysOf(ann.party.code);
  ann.party.remove(me.id);
  await pass(1);
  assert.deepEqual(names(ann), ['Ann']);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes('Ann took you out of the party'));
  assert.ok(!ann.told.includes('Ben left'));
  ann.party.hear(await lock(key, { v: 1, is: 'hello', by: me.id, n: number + 1e6, name: 'Ben' }));
  await pass(1);
  assert.deepEqual(names(ann), ['Ann'], 'a greeting that was on its way changes nothing');
});

test('there is room for ten', async () => {
  const w = world();
  const ann = w.person('Ann');
  ann.player.playList([ONE], 0);
  await ann.party.start('Ann', { open: true });
  const guests = [];
  for (let i = 0; i < 10; i++) {
    const guest = w.person(`Guest ${i}`);
    guests.push(guest);
    await guest.party.join(ann.party.code, guest.name);
    await w.pass(0.5);
  }
  await w.pass(1);
  assert.equal(ann.party.people.length, 10);
  assert.deepEqual(guests.map((guest) => guest.party.role), [...Array(9).fill('guest'), null]);
  assert.ok(guests[9].told.includes('This party is full'));
});

test('a party can begin with nothing, and grow later', async () => {
  const w = world();
  const [ann, ben] = [w.person('Ann'), w.person('Ben')];
  await ann.party.start('Ann', { open: true });
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(2);
  assert.equal(ben.party.role, 'guest');
  assert.equal(ben.player.track, null);
  ben.player.playList([ONE, TWO], 0);
  await w.pass(4);
  assert.equal(ann.player.track.id, ONE.id);
  assert.equal(ann.player.status, 'playing');
  near(ann, ben);
});

test('whoever comes after a long time finds the right place', async () => {
  const w = world();
  const [ann, ben] = [w.person('Ann'), w.person('Ben')];
  ann.player.playList([song('long', { duration: 5000 })], 0);
  await ann.party.start('Ann', { open: true });
  await w.pass(100);
  ann.engine.sounds = false; // it stops for a while without a reason
  await w.pass(3);
  ann.engine.sounds = true;
  await w.pass(100);
  assert.deepEqual(w.service.passed, [], 'as long as nobody is there, nothing is said');
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(5);
  near(ann, ben);
  assert.equal(jumps(ann), 0);
});

test('a code that leads nowhere', async () => {
  const w = world();
  const ben = w.person('Ben');
  ben.player.playList([song('mine')], 0);
  await w.pass(3);
  await ben.party.join('K7PM-2QXD', 'Ben');
  assert.equal(ben.party.role, 'joining');
  await w.pass(12);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes('Nobody is in a party with that code'));
  assert.equal(ben.player.track.title, 'mine');
  assert.equal(ben.player.status, 'playing', 'nothing was changed');
});

test('a service that can\'t be reached', async () => {
  const w = world();
  w.service.down = true;
  const ben = w.person('Ben');
  await ben.party.join('K7PM-2QXD@notes.example.org', 'Ben');
  assert.equal(ben.wire.server, 'notes.example.org');
  await w.pass(12);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes("Can't reach notes.example.org. Check your internet connection."));
});

test('who is gone without a word is not counted for ever', async () => {
  const { ann, ben, pass } = await together({ songs: [song('long', { duration: 5000 })] });
  ben.wire.room = null;
  ben.party.tick = () => {};
  await pass(12 * 60);
  assert.deepEqual(names(ann), ['Ann']);
});

test('without the one who leads, it is over after a while', async () => {
  const { ann, ben, pass } = await together({ songs: [song('long', { duration: 5000 })] });
  ann.wire.room = null;
  ann.party.tick = ann.party.check = () => {};
  await pass(12 * 60);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes('Nothing was heard from Ann for a while, so the party is over'));
});

test('a quiet party stays together', async () => {
  const { ann, ben, pass, service } = await together({ songs: [song('long', { duration: 5000 })] });
  const before = service.passed.length;
  await pass(25 * 60);
  assert.equal(ben.party.role, 'guest');
  assert.equal(ann.party.people.length, 2);
  assert.ok(service.passed.length - before <= 14, `${service.passed.length - before} messages in 25 minutes`);
  near(ann, ben);
});

test('after an emergency exit, the last will is read', async () => {
  const { ann, ben, pass } = await together();
  assert.ok(ann.wire.will && ben.wire.will && ann.wire.will !== ben.wire.will);
  ann.party.hear(ben.wire.will);
  await pass(1);
  assert.deepEqual(names(ann), ['Ann']);
  ben.party.hear(ann.wire.will);
  await pass(1);
  assert.equal(ben.party.role, null);
});

test('a new page takes over the party', async () => {
  const { ann, ben, pass, person } = await together();
  for (const old of [ben, ann]) {
    const session = structuredClone(old.player.save());
    const saved = structuredClone(old.party.save());
    old.party.tick = old.party.check = old.party.hear = () => {};
    old.wire.room = null;
    const fresh = person(old.name);
    fresh.player.restore(session);
    await fresh.party.resume(saved);
    if (old === ann) fresh.player.play();
    await pass(6);
    old.fresh = fresh;
  }
  assert.deepEqual([ann.fresh.party.role, ben.fresh.party.role], ['host', 'guest']);
  assert.equal(ann.fresh.party.code, ann.party.code);
  assert.deepEqual(names(ann.fresh), ['Ann', 'Ben']);
  near(ann.fresh, ben.fresh);
  assert.ok(!ann.told.slice(1).includes('Ben is listening along'), 'they were never gone');
  assert.equal(loads(ben.fresh), 1);
});

// ---- what others say, and what they get to know

test('what others say is not trusted', async () => {
  const { ann, ben, pass, clock } = await together();
  const { key } = await keysOf(ann.party.code);
  const say = async (message) => { ben.party.hear(await lock(key, message)); await pass(1); };
  const { number } = ann.party;
  const state = {
    v: 1, is: 'state', by: ann.party.me.id, open: true, people: [{ id: ann.party.me.id, name: 'A'.repeat(500) }, { id: ben.party.me.id, name: 'Ben' }, 'nobody'],
    uid: 99, playing: true, pos: 1, at: clock.now, rate: 1, next: [{ uid: 100, track: TWO }, 'nothing', { uid: 101, track: { id: 7 } }], file: false, note: { by: 'x', what: 'constructor' }, done: 5,
  };
  await say({ ...state, n: number + 1e6, track: { ...ONE, id: '../../etc' } });
  assert.equal(ben.player.queue.current.uid, ann.player.queue.current.uid, 'a song without a proper id is none');
  await say({ ...state, n: number + 2e6, track: { ...TWO, title: { evil: 1 }, artists: 'Ann', thumb: 'https://example.org/spy.png', source: 'local', extra: 1 } });
  const { track } = ben.player;
  assert.equal(track.id, TWO.id);
  assert.equal(typeof track.title, 'string');
  assert.deepEqual(track.artists, []);
  assert.equal(track.thumb, null);
  assert.equal(track.source, undefined);
  assert.equal(track.extra, undefined);
  assert.ok(ben.party.people.every((person) => person.name.length <= 40));
  assert.deepEqual(ben.next, ['two']);
  await say({ is: 'nonsense' });
  await say('text');
  await say(null);
  await say({ v: 1, is: 'constructor', by: ann.party.me.id, n: number + 3e6 });
  assert.equal(ben.party.role, 'guest');
});

test('nonsense from a follower changes nothing', async () => {
  const { ann, ben, pass } = await together();
  const { key } = await keysOf(ann.party.code);
  let n = ben.party.number + 1e6;
  for (const wish of [{ what: 'seek', value: 'x' }, { what: 'speed', value: null }, { what: 'jump', value: {} }, { what: 'setRepeat', value: 'x' }, { what: 'move', value: 3 },
    { what: 'add', songs: 'x', more: 3 }, { what: 'choose', songs: [] }, { what: 'become', songs: [{}] }, { what: 'constructor' }, {}]) {
    ann.party.hear(await lock(key, { v: 1, is: 'do', by: ben.party.me.id, n: n++, of: ann.party.lead.uid, ...wish }));
    await pass(0.5);
  }
  assert.equal(ann.player.track.id, ONE.id);
  assert.deepEqual(ann.next, ['two', 'three']);
  assert.equal(ann.player.speed, 1);
  assert.equal(ann.player.queue.repeat, 'off');
  near(ann, ben);
});

test('files of one computer stay on it', async () => {
  const { ann, ben, pass } = await together();
  const file = song('demo', { id: 'local:abc', source: 'local', title: 'Secret demo' });
  ben.player.playList([file], 0);
  assert.equal(ben.player.track.id, ONE.id);
  assert.equal(ben.player.arrange('add', [file]), false);
  assert.deepEqual(ben.told, ["The others can't hear the music files on your computer"]);
  ann.player.engines.files = new Engine({ now: 0 }, 1);
  ann.player.engines.files.on = () => {};
  ann.player.playList([file, TWO], 0);
  await pass(3);
  assert.equal(ben.party.lead.file, true);
  assert.equal(ben.party.lead.track, null);
  assert.equal(ben.player.track.id, ONE.id, 'the last song waits');
  assert.equal(ben.player.playing, false);
  assert.deepEqual(ben.next, ['two']);
  ben.player.play();
  await pass(3);
  assert.equal(ben.player.playing, false);
  const heard = await Promise.all((await Promise.all([keysOf(ann.party.code)])).map(({ key }) => unlock(key, ben.last || '')));
  assert.deepEqual(heard, [null]);
  ben.player.next();
  await pass(4);
  for (const one of [ann, ben]) assert.equal(one.player.track.id, TWO.id);
  near(ann, ben);
});

test('who comes while the leader plays a file waits for the next song', async () => {
  const w = world();
  const [ann, ben] = [w.person('Ann'), w.person('Ben')];
  ann.player.engines.files = new Engine({ now: 0 }, 1);
  ann.player.engines.files.on = () => {};
  ann.player.playList([song('demo', { id: 'local:abc', source: 'local' }), TWO], 0);
  await ann.party.start('Ann');
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(4);
  assert.equal(ben.party.role, 'guest');
  assert.equal(ben.player.track, null);
  ann.player.next();
  await w.pass(4);
  assert.equal(ben.player.track.id, TWO.id);
  near(ann, ben);
});

test('whoever leads hears once that nothing gets through', async () => {
  const { ann, ben, service, pass } = await together();
  const said = () => ann.told.filter((text) => text === MISSED).length;
  service.down = true;
  ann.player.next();
  await pass(20);
  assert.equal(said(), 1);
  ann.player.next();
  await pass(5);
  assert.equal(said(), 1);
  service.down = false;
  await pass(8);
  assert.equal(ben.player.track.id, THREE.id);
  service.down = true;
  ann.player.seek(50);
  await pass(5);
  assert.equal(said(), 2);
});

test('nobody hears about the files, nor about own playlists', async () => {
  const w = world();
  const [ann, ben] = [w.person('Ann'), w.person('Ben')];
  const file = song('demo', { id: 'local:abc', source: 'local', title: 'Secret demo' });
  ann.player.playList([ONE, file, TWO], 0, { context: { type: 'playlist', id: 'mine:7', title: 'My secret playlist' } });
  await w.pass(2);
  await ann.party.start('Ann', { open: true });
  await ben.party.join(ann.party.code, 'Ben');
  await w.pass(3);
  const { key } = await keysOf(ann.party.code);
  const said = async () => JSON.stringify(await Promise.all(w.service.passed.map((text) => unlock(key, text))));
  assert.match(await said(), /"title":"one"/);
  assert.doesNotMatch(await said(), /secret/i);
  assert.deepEqual(ben.next, ['two']);
  ann.player.playList([TWO], 0, { context: { type: 'playlist', id: 'PLsecret', title: 'My secret playlist', mine: true } }); // in Ann's account
  await w.pass(2);
  assert.equal(ben.player.track.id, TWO.id);
  assert.doesNotMatch(await said(), /secret/i);
});

test('messages fit through', async () => {
  const wordy = Array.from({ length: 300 }, (_, i) => song(`s${i}`, {
    id: `s${i}`.padEnd(11, String(i * 7919)).slice(0, 11), title: `${i} ${'Ein sehr langer Titel für ein Lied 🎵 '.repeat(5)}`,
    thumb: `https://lh3.googleusercontent.com/${Array.from({ length: 90 }, (_none, k) => 'abcdefghijklmnopqrstuvwxyz0123456789'[(i * 31 + k * k * 7 + k) % 36]).join('')}=w120-h120`,
  }));
  const { ann, ben, pass, service } = await together({ songs: wordy });
  const longest = () => Math.max(...service.passed.map((text) => text.length));
  assert.ok(longest() <= 4096, String(longest()));
  assert.ok(ben.player.queue.upcoming.length >= 5, String(ben.player.queue.upcoming.length));
  ben.player.playList(wordy, 4);
  await pass(4);
  assert.ok(ann.player.track.title.startsWith('4 '));
  assert.ok(ann.player.queue.upcoming.length >= 150, String(ann.player.queue.upcoming.length));
  assert.ok(longest() <= 4096, String(longest()));
});

test('somebody with a newer version is not misunderstood', async () => {
  const { ann, ben, pass } = await together();
  const { key } = await keysOf(ann.party.code);
  ben.party.hear(await lock(key, { v: 2, is: 'state', by: ann.party.me.id, n: ann.party.number + 1e6 }));
  await pass(1);
  assert.equal(ben.party.role, null);
  assert.ok(ben.told.includes('This party needs a newer version of Musify. Update yours to listen along.'));
});

test('who is sent away while they still join does not know by whom', async () => {
  const { person, pass, settle } = world();
  const [ann, ben] = [person('Ann'), person('Ben')];
  ann.player.playList([ONE], 0);
  await pass(2);
  await ann.party.start('Ann', {});
  await settle();
  const code = ann.party.code;
  ann.wire.room = null; // she hears nothing any more
  await ben.party.join(code, 'Ben');
  const { key } = await keysOf(code);
  ben.party.hear(await lock(key, { v: 1, is: 'out', to: ben.party.me.id, by: ann.party.me.id, n: ann.party.number + 1 }));
  await settle();
  assert.equal(ben.party.role, null);
  assert.equal(ben.told.at(-1), 'The party is over');
});

test('a handful of quick jumps is one message', async () => {
  const { ann, ben, pass, service } = await together();
  const before = service.passed.length;
  for (let i = 1; i <= 8; i++) { ben.player.seek(ben.at + 5); await pass(0.25); }
  await pass(4);
  assert.ok(service.passed.length - before <= 7, `${service.passed.length - before} messages`);
  near(ann, ben);
  assert.ok(ben.at > 50);
});
