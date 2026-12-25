// SPDX-License-Identifier: MIT
// Listening together: several people hear the same song at the same moment, each from their own player.
// One of them leads. What happens in their player is what counts, and the others follow it. What a
// follower does happens at once on their own computer and is passed on; the answer to it puts
// everything in its place. Nobody gets any music from anybody.
//
// What they tell each other goes through a public message service, which can't read it: the code of
// the party is also the key to it. A message is JSON, squeezed and encrypted:
//   {is: 'hello', name}       somebody comes, or wants to know where the music is
//   {is: 'here'}              a sign of life after a long silence
//   {is: 'do', what, …}       something a follower would like; see WISHES
//   {is: 'state', …}          what the one who leads plays, and since when; see `leadFrom`
//   {is: 'full' | 'out', to}  there is no room for somebody, or not any more
//   {is: 'bye'}               somebody leaves; if they lead, it is over
// Each has `by`, who says it, a number `n` that grows, and `v`, the version of all this.

const PARTY_SERVICE = 'ntfy.sh';
const PARTY_VERSION = 1;
const PARTY_SIZE = 10; // people
const MESSAGE_SIZE = 4096; // bytes
const CODE_LETTERS = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'; // none that look or sound like another
const CODE_ROUNDS = 600000; // so many that nobody can try all codes
const MOST_NEXT = 12; // songs that followers know in advance
const MOST_PASSED_ON = 300; // songs in one wish
const IN_FULL = 10; // so many come with their names, and of longer lists only the first few
const FIRST_FEW = 3;

const TOGETHER = 1.2; // seconds between two listeners that nobody minds
const LOOSEST = 5; // the same where jumping doesn't help
const SAME_PLACE = 10; // seconds between two places that are more than that apart
const TAKES = { song: 1, jump: 0.5, play: 0.3 }; // seconds until a new song, a jump, or going on after a pause can be heard
const TAKES_AT_MOST = 4; // longer than that isn't the player's fault, but an advert
const ENDING = 2.5; // seconds before the end of a song in which nobody is moved any more
const STEADY = 1000; // milliseconds that a song has to run before its place can be judged; longer after many jumps
const STILL = 1200; // milliseconds without progress after which it doesn't run
const PATIENT_AGAIN = 60000; // milliseconds after which an old jump is forgotten
const NOT_MORE_OFTEN = 1000; // milliseconds between two messages of the same kind
const ANSWER_TAKES = 4000;
const GREET_EVERY = 3000;
const LOOK_AGAIN_EVERY = 10000; // for the others, after a message that didn't reach them
const GIVE_UP_JOINING = 10000;
const HERE_EVERY = 300000;
const GONE_AFTER = 660000;
const SLEPT = 15000; // milliseconds between two ticks: the computer was asleep
const CLOCK_DOUBT = 300; // milliseconds that a clock may seem to be wrong
const LAST_WORD = Number.MAX_SAFE_INTEGER;

// ---- the code, and what is said

function newCode() {
  let letters = '';
  while (!/\d/.test(letters)) letters = Array.from(crypto.getRandomValues(new Uint8Array(8)), (n) => CODE_LETTERS[n % CODE_LETTERS.length]).join('');
  return `${letters.slice(0, 4)}-${letters.slice(4)}`;
}

// The code in what was typed or pasted, with the service it belongs to if that isn't the usual one.
// Every code has a digit, so that ordinary words aren't taken for one.
function codeIn(text) {
  const four = `[${CODE_LETTERS}]{4}`;
  for (const between of ['-', '', ' ']) {
    const looks = new RegExp(`(?<![\\w-])(${four})${between}(${four})(?![\\w-])(?:@([a-z\\d-]+(?:\\.[a-z\\d-]+)*(?::\\d+)?))?`, 'gi');
    for (const [, one, two, service] of text.matchAll(looks)) {
      if (/\d/.test(one + two)) return `${one}-${two}`.toUpperCase() + (service ? `@${service.toLowerCase()}` : '');
    }
  }
  return null;
}

const partyKeys = new Map(); // code → {room, key}, because they take a moment

function keysOf(code) {
  if (!partyKeys.has(code)) {
    partyKeys.set(code, (async () => {
      const bytes = new TextEncoder();
      const secret = await crypto.subtle.importKey('raw', bytes.encode(code), 'PBKDF2', false, ['deriveBits']);
      const made = await crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt: bytes.encode('listening together'), iterations: CODE_ROUNDS }, secret, 384);
      return {
        room: Array.from(new Uint8Array(made, 32), (byte) => byte.toString(16).padStart(2, '0')).join(''),
        key: await crypto.subtle.importKey('raw', made.slice(0, 32), 'AES-GCM', false, ['encrypt', 'decrypt']),
      };
    })());
  }
  return partyKeys.get(code);
}

const passThrough = async (bytes, change) => new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(change)).arrayBuffer());

async function lock(key, message) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const squeezed = await passThrough(new TextEncoder().encode(JSON.stringify(message)), new CompressionStream('deflate-raw'));
  const hidden = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, squeezed));
  return btoa(String.fromCharCode(...iv, ...hidden));
}

// null for whatever wasn't said with the same key.
async function unlock(key, text) {
  try {
    const bytes = Uint8Array.from(atob(text), (letter) => letter.charCodeAt(0));
    const squeezed = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.slice(0, 12) }, key, bytes.slice(12));
    return JSON.parse(new TextDecoder().decode(await passThrough(squeezed, new DecompressionStream('deflate-raw'))));
  } catch { return null; }
}

// ---- nothing that others say is taken as it is

const SONG_ID = /^[\w-]{11}$/;
const OTHER_ID = /^[\w-]{1,100}$/;
const PICTURES_FROM = /^https:\/\/([\w-]+\.)*(googleusercontent|ggpht|ytimg)\.com\/[^\s"'<>\\]{1,600}$/;
const SHARED_CONTEXTS = ['album', 'playlist', 'artist', 'podcast', 'radio'];

const someWords = (value, most = 200) => (typeof value === 'string' ? Array.from(value.replace(/\s+/g, ' ').trim()).slice(0, most).join('') : '');
const someNumber = (value, least, most, instead) => (Number.isFinite(value) ? Math.min(most, Math.max(least, value)) : instead);
const someId = (value, looks = OTHER_ID) => (typeof value === 'string' && looks.test(value) ? value : null);
const someList = (value, most) => (Array.isArray(value) ? value.slice(0, most) : []);
const somePlace = (value, instead = 0) => someNumber(value, 0, 360000, instead); // seconds

// A song with nothing in it but what belongs there; null if it isn't one from the catalogue. Songs are sent like this too.
function songFrom(said) {
  const id = someId(said?.id, SONG_ID);
  if (!id) return null;
  const kindFrom = (value) => (['video', 'episode'].includes(value) ? value : 'song');
  const was = someId(said.was, SONG_ID);
  const album = someWords(said.album?.name);
  return {
    type: 'track', id, title: someWords(said.title) || tr('Untitled'),
    artists: someList(said.artists, 10).map((artist) => ({ name: someWords(artist?.name), id: someId(artist?.id) })).filter((artist) => artist.name),
    album: album ? { name: album, id: someId(said.album.id) } : null, duration: Math.round(somePlace(said.duration)),
    thumb: someId(said.thumb, PICTURES_FROM), explicit: said.explicit === true, kind: kindFrom(said.kind),
    ...(was && { was, first: { kind: kindFrom(said.first?.kind), duration: Math.round(somePlace(said.first?.duration)) } }),
  };
}

// What songs are played from, if others can open it too, which they can't with somebody's own playlists.
function contextFrom(said) {
  const id = someId(said?.id);
  if (!id || said.mine || !SHARED_CONTEXTS.includes(said.type)) return null;
  return { type: said.type, id, title: someWords(said.title), thumb: someId(said.thumb, PICTURES_FROM) };
}

const personFrom = (said) => (someId(said?.id) ? { id: said.id, name: someWords(said.name, 40) || tr('Somebody') } : null);

// What the one who leads plays: `track` was, or will be, at `pos` seconds at the time `at`. null if that makes no sense.
function leadFrom(said) {
  const track = said.track ? songFrom(said.track) : null;
  if ((said.track && !track) || !Number.isFinite(said.at)) return null;
  const { by, at, note } = said;
  const uidFrom = (value) => someNumber(value, 0, LAST_WORD, null);
  return {
    by, at, track, uid: uidFrom(said.uid), file: said.file === true, playing: said.playing === true, pos: somePlace(said.pos),
    rate: someNumber(said.rate, SLOWEST, FASTEST, 1), open: said.open === true, more: said.more === true, context: contextFrom(said.context),
    shuffle: said.shuffle === true, repeat: ['all', 'one'].includes(said.repeat) ? said.repeat : 'off', again: said.again === true,
    next: someList(said.next, 50).map((entry) => ({ uid: uidFrom(entry?.uid), from: ['queue', 'radio'].includes(entry?.from) ? entry.from : 'context', track: songFrom(entry?.track) }))
      .filter((entry) => entry.uid !== null && entry.track),
    people: someList(said.people, PARTY_SIZE).map(personFrom).filter(Boolean),
    note: note ? { by: note.by, what: note.what, title: someWords(note.title), many: someNumber(note.many, 0, 1e6, 0), to: somePlace(note.to) } : null,
    done: said.done instanceof Object ? said.done : {},
  };
}

// What everybody is told about what somebody did.
const NOTES = new Map(Object.entries({
  play: ({ name }) => tr('{name} pressed play', { name }), pause: ({ name }) => tr('{name} paused the music', { name }),
  next: ({ name }) => tr('{name} went to the next song', { name }), previous: ({ name }) => tr('{name} went back', { name }),
  seek: ({ name, to }) => tr('{name} jumped to {time}', { name, time: clock(to) }),
  choose: ({ name, title }) => title && tr('{name} chose “{title}”', { name, title }), jump: ({ name, title }) => title && tr('{name} chose “{title}”', { name, title }),
  add: ({ name, title, many }) => (many > 1 ? plural(many, '{name} added {n} song', '{name} added {n} songs', { name }) : title && tr('{name} added “{title}”', { name, title })),
  follow: ({ name }) => tr('{name} chose songs like this one', { name }),
}));

// ---- the list of whoever leads, as a follower sees it

class Mirror extends Queue {
  constructor() {
    super();
    this.same = false; // whether the current song will be repeated
  }

  // What the follower puts in here has a number below 0 until it comes back from the one who leads.
  entry(track, from) {
    const entry = super.entry(track, from);
    entry.uid = -entry.uid;
    return entry;
  }

  get again() { return this.same ? 'one' : 'off'; }
  get hasNext() { return this.position + 1 < this.entries.length; }

  next({ ended = false } = {}) {
    if (ended && this.same) return this.current;
    return this.hasNext ? this.goTo(this.position + 1) : null;
  }

  // The new order comes from the one who leads.
  setShuffle(on) { this.shuffle = on; }

  setRepeat(repeat) {
    this.repeat = repeat;
    this.same = repeat === 'one';
  }

  // Another song, and what comes after it.
  turnTo(entry, coming) {
    this.entries = [...this.entries.slice(0, this.position + 1).filter((e) => e.heard && e.uid !== entry.uid), { ...entry }];
    this.goTo(this.entries.length - 1);
    this.coming(coming);
  }

  // What comes after the current song. In a list that repeats, those may be songs that were heard.
  coming(entries) {
    const { current } = this;
    const ahead = new Set(entries.map((e) => e.uid));
    const past = this.entries.slice(0, this.position).filter((e) => !ahead.has(e.uid));
    this.entries = [...past, current, ...entries.filter((e) => e.uid !== current.uid).map((e) => ({ ...e, heard: false }))];
    this.position = past.length;
  }
}

// ---- what a follower would like. It happens in the player of the one who leads.

const ABOUT_THIS_SONG = ['next', 'previous', 'seek', 'become']; // they mean nothing when another song plays by then

// `songs` are the first of those that were chosen, and `rest()` finds the others.
const WISHES = new Map(Object.entries({
  play: ({ player }) => player.play(),
  pause: ({ player }) => player.pause(),
  next: ({ player }) => player.next(),
  previous: ({ player }) => player.previous(),
  jump: ({ player, value }) => { if (Number.isFinite(value)) player.jump(value); },
  seek: ({ player, value }) => { if (Number.isFinite(value)) player.seek(value); },
  speed: ({ player, value }) => { if (Number.isFinite(value)) player.setSpeed(value); },
  become: ({ player, value, songs: [track] }) => { if (track) player.become(track, somePlace(value)); },
  choose({ player, value, songs, rest }) {
    player.playList(songs, 0, { context: contextFrom(value?.context), at: somePlace(value?.at, undefined) });
    whenFound(player, rest);
  },
  follow({ player, value, songs, rest }) {
    player.follow(songs, contextFrom(value?.context));
    whenFound(player, rest);
  },
  extend({ player, songs, rest }) {
    player.arrange('extend', songs);
    whenFound(player, rest);
  },
  add: (wish) => putInto(wish, 'add'),
  addNext: (wish) => putInto(wish, 'addNext'),
  remove: ({ player, value }) => { if (Number.isFinite(value)) player.arrange('remove', value); },
  move: ({ player, value }) => { if (Array.isArray(value)) player.arrange('move', value[0], value[1] ?? null); },
  clearQueued: ({ player }) => player.arrange('clearQueued'),
  setShuffle: ({ player, value }) => player.arrange('setShuffle', value === true),
  setRepeat: ({ player, value }) => { if (['off', 'all', 'one'].includes(value)) player.arrange('setRepeat', value); },
}));

// A long list begins at once, and grows when the rest is found, unless something else was chosen by then.
function whenFound(player, rest) {
  const { current } = player.queue;
  rest((tracks) => { if (player.queue.entries.includes(current)) player.arrange('extend', tracks); });
}

// Songs for the queue stay together, so they wait for each other.
const putInto = ({ player, songs, rest }, how) => rest((tracks) => { if (songs.length) player.arrange(how, [...songs, ...tracks]); });

// ----

class Party {
  // `wire` is the way to the service: `open({server, room, will})`, `close()`, `again()` for a new connection, and
  // `send({server, room}, text)`, which gives the service's time in seconds. It reports back with `connected(on)` and `hear(text)`.
  // `find(ids)` looks songs up in the catalogue. `notify(text, about)` is for the listener; what is about 'people' can be
  // seen in the list of them too.
  constructor({ player, wire, find, now = () => Date.now(), notify = () => {} }) {
    Object.assign(this, { player, wire, find, now, notify });
    this.onChange = () => {}; // somebody came or went, or there is something else to show
    this.hearing = this.saying = Promise.resolve(); // everything is heard and said in its order
    this.clear();
  }

  clear() {
    this.role = null; // null | 'joining' | 'guest' | 'host'
    this.code = null;
    this.place = null; // {server, room}
    this.key = null;
    this.me = null; // {id, name}
    this.people = []; // {id, name, seen}; whoever leads comes first
    this.lead = null; // what is played, and since when; see `leadFrom`
    this.online = false; // whether the others can be heard
    this.mute = false; // whether the last message didn't reach them, and the listener knows
    this.number = 0; // of the last message
    this.newest = new Map(); // the same for everybody else
    this.off = { low: -Infinity, high: Infinity }; // how far this clock is behind the service's, in milliseconds
    this.steering = false; // whether it is the party that uses the player, and not the listener

    // For those who follow:
    this.apart = false; // whether the listener paused only for themselves
    this.lost = false; // whether they went on alone because they couldn't reach the others
    this.asking = null; // {n, until}: a wish that wasn't answered yet
    this.later = null; // the last of many jumps in a row, which goes out when it is time
    this.seekAgainAt = -Infinity;
    this.fresh = false; // whether there is news about the lead that wasn't followed yet
    this.heard = null; // {uid, to}: the song that was heard with the others last, and how far
    this.version = null; // which version of the song the others hear
    this.leftAlone = null; // where the player stopped by itself, which isn't tried again
    this.refusedAt = -Infinity;

    // For whoever leads:
    this.moved = null; // {to, takes}: the song was started or moved
    this.did = null; // what the listener did just now, for `NOTES`
    this.doer = null; // the follower who wished for it
    this.note = null; // what the others will read about it
    this.done = {}; // id → the number of the last wish that was heard
    this.due = null; // when the others are told what is new
    this.toldAt = -Infinity;
    this.sentAway = new Set(); // ids

    // For keeping the same place:
    this.takes = { ...TAKES }; // the same as it really is here
    this.aimed = null; // the last of them: {what, to, at}
    this.last = { pos: 0, at: 0 }; // where the song was, and when it last moved
    this.moving = null; // since when it has been running without a break
    this.jumps = 0;
    this.jumpedAt = -Infinity;
  }

  get leader() { return this.people[0] || null; }
  get service() { return this.place?.server || PARTY_SERVICE; }
  get mayChoose() { return this.role !== 'guest' || this.lead.open; }

  // ---- beginning and ending

  // `server` is another message service than the usual one.
  async start(name, { open = true, server = null } = {}) {
    if (await this.enter(newCode() + (server ? `@${server}` : ''), { name }, 'host')) this.takeLead({ open });
  }

  // `others` and the place in the song are known if this only goes on.
  takeLead({ open, others = [], pos = this.player.time().pos, at = this.clock() }) {
    this.people = [{ ...this.me, seen: Infinity }, ...others.map((person) => ({ ...person, seen: this.now() }))];
    this.lead = { by: this.me.id, open, ...this.look(), pos, at };
    this.player.party = this;
    this.onChange();
  }

  async join(code, name) { await this.enter(code, { name }, 'joining'); }

  async enter(code, { id = Array.from(crypto.getRandomValues(new Uint8Array(8)), (n) => n.toString(36)).join(''), name }, role) {
    await this.leave();
    const [letters, server = null] = code.split('@');
    const now = this.now();
    Object.assign(this, { code, role, me: { id, name: someWords(name, 40) || tr('Somebody') }, since: now, ticked: now, said: now, heardAt: now, greetedAt: now });
    this.onChange();
    const { room, key } = await keysOf(letters);
    if (this.code !== code) return false; // it was left meanwhile
    const will = await lock(key, { v: PARTY_VERSION, is: 'bye', by: id, n: LAST_WORD }); // for the case that the app ends
    if (this.code !== code) return false;
    Object.assign(this, { key, place: { server, room } });
    this.wire.open({ server, room, will });
    return true;
  }

  // It is over for this listener, and `text` says why.
  end(text) {
    const { role, player } = this;
    this.wire.close();
    this.clear();
    player.party = null;
    if (role === 'guest') player.bringBack();
    if (text) this.notify(text);
    this.onChange();
  }

  async leave() {
    if (!this.role) return;
    const goodbye = this.lead && this.say(() => ({ is: 'bye' }), { last: true }).catch(() => {});
    this.end();
    await goodbye;
  }

  // The sleep timer ends the music. That is only for this listener, but nobody can follow someone who sleeps.
  rest() {
    if (this.role === 'guest') { this.apart = true; this.onChange(); } else this.leave();
  }

  // What the next page needs when this one has to be loaded again.
  save() {
    const { code, me, role, people, lead } = this;
    if (!role) return null;
    return { code, me, role, ...(role === 'host' && lead && { open: lead.open, pos: lead.pos, at: lead.at, others: people.slice(1).map(personFrom) }) };
  }

  async resume({ code, me, role, ...before }) {
    if (!await this.enter(code, me, role === 'host' ? 'host' : 'joining') || role !== 'host') return;
    this.takeLead(before);
    this.tell();
  }

  // ---- the way to the others

  connected(on) {
    if (!this.role) return;
    this.online = on;
    if (on && this.role === 'host') this.tell();
    else if (on) {
      this.since = this.now();
      this.leftAlone = null; // perhaps it only stopped because there was no internet
      this.greet();
    }
    this.onChange();
  }

  greet() {
    this.greetedAt = this.now();
    this.say(() => ({ is: 'hello', name: this.me.name })).catch(() => {});
  }

  // The listener hears about it once, until something gets through again.
  missed({ message }) {
    if (!this.mute) this.notify(message);
    this.mute = true;
  }

  // `make(songs)` is asked for less until the message is small enough.
  say(make, { songs = 0, n = this.nextNumber(), last = false } = {}) {
    const { key, place, me } = this;
    this.said = this.now();
    const saying = this.saying.then(async () => {
      if (key !== this.key && !last) return;
      let text;
      do {
        text = await lock(key, { v: PARTY_VERSION, by: me.id, n, ...make(songs) });
        songs = Math.floor(songs * 0.75);
      } while (text.length > MESSAGE_SIZE && songs);
      const before = this.now();
      const seconds = await this.wire.send(place, text);
      if (key !== this.key) return;
      this.mute = false;
      this.compareClocks(seconds * 1000, before, this.now());
    });
    this.saying = saying.catch(() => {});
    return saying;
  }

  nextNumber() { return (this.number = Math.max(this.number + 1, this.now())); } // it goes on growing after a restart

  hear(text) {
    const { key } = this;
    this.hearing = this.hearing.then(async () => {
      if (this.role === 'joining') await this.saying; // the answer to it tells the time
      const message = key && await unlock(key, text);
      if (message instanceof Object && key === this.key) this.take(message);
    }).catch((problem) => { setTimeout(() => { throw problem; }); }); // a mistake in here must not make it deaf
  }

  take(message) {
    const { is, by, n, v, to } = message;
    if (!someId(by) || by === this.me.id || !(n > (this.newest.get(by) || 0))) return;
    this.newest.set(by, n);
    if (this.role === 'host') this.hearFollower(message);
    else if (this.role === 'guest' ? by !== this.lead.by : is !== 'state' && to !== this.me.id) return;
    else if (v > PARTY_VERSION) this.end(tr('This party needs a newer version of Musify. Update yours to listen along.'));
    else this.hearLeader(message);
  }

  // The time that everybody goes by. Most clocks are right, and one that isn't shows when the service answers.
  clock() {
    const { low, high } = this.off;
    return this.now() + (low > CLOCK_DOUBT || high < -CLOCK_DOUBT ? (low + high) / 2 : 0);
  }

  compareClocks(theirs, before, after) {
    if (!Number.isFinite(theirs)) return;
    const was = this.clock() - this.now();
    let low = Math.max(this.off.low, theirs - after); // it only says whole seconds
    let high = Math.min(this.off.high, theirs + 1000 - before);
    if (low > high) [low, high] = [theirs - after, theirs + 1000 - before]; // one of the clocks was set
    this.off = { low, high };
    const change = this.clock() - this.now() - was;
    if (this.role !== 'host' || !this.lead || Math.abs(change) < 1) return;
    this.lead.at += change;
    this.tell();
  }

  // ---- time passes; called a few times a second

  tick() {
    if (!this.role || !this.key) return;
    const now = this.now();
    const slept = now - this.ticked > SLEPT;
    this.ticked = now;
    if (this.role === 'joining') {
      if (now - this.since > GIVE_UP_JOINING) this.end(this.online ? tr('Nobody is in a party with that code') : tr("Can't reach {service}. Check your internet connection.", { service: this.service }));
      else if (this.online && now - this.greetedAt > GREET_EVERY) this.greet();
      return;
    }
    if (!this.lead) return;
    if (slept) this.wakeUp();
    if (this.role === 'host') {
      for (const person of this.people.filter((other) => now - other.seen > GONE_AFTER)) this.goodbye(person);
      if (now - this.said > HERE_EVERY) this.tell();
      this.speak();
    } else {
      if (now - this.heardAt > GONE_AFTER) { this.end(tr('Nothing was heard from {name} for a while, so the party is over', { name: this.leader.name })); return; }
      if (this.lost && now - this.greetedAt > LOOK_AGAIN_EVERY) this.greet();
      if (now - this.said > HERE_EVERY) this.say(() => ({ is: 'here' })).catch(() => {});
      if (this.later !== null && now >= this.seekAgainAt) this.passOn('seek', this.later);
      if (this.asking && now > this.asking.until) this.asking = null; // nobody heard it, so back to the others
      if (this.fresh && !this.asking) this.follow();
    }
    this.keepUp();
  }

  // Nobody is gone because this computer was asleep, and whoever leads goes on where they were.
  wakeUp() {
    const now = this.now();
    this.heardAt = now;
    this.wire.again(); // the service may have hung up, which nobody noticed
    if (this.role === 'guest') return;
    for (const person of this.people.slice(1)) person.seen = now;
    this.settle();
    this.tell();
  }

  // ---- whoever leads

  // What this player does, as the others get to know it. Files of this computer stay on it.
  look() {
    const { player } = this;
    const { queue } = player;
    const { current, following, upcoming } = queue;
    const file = player.isLocal();
    const next = upcoming.length || !following || following === current ? upcoming : [following];
    return {
      uid: current?.uid ?? null, track: current && !file ? songFrom(current.track) : null, file, playing: player.playing, rate: player.speed,
      shuffle: queue.shuffle, repeat: queue.repeat, again: !!current && following === current, more: player.canSkip, context: contextFrom(player.context),
      next: next.slice(0, MOST_NEXT * 2).map(({ uid, from, track }) => ({ uid, from, track: track.source === 'local' ? null : songFrom(track) }))
        .filter((entry) => entry.track).slice(0, MOST_NEXT),
    };
  }

  // Something in the player has changed.
  check() {
    if (!this.lead || this.steering) return;
    const { player, lead, moved, did } = this;
    if (this.role === 'guest') {
      if (!player.engine && lead.playing) this.leftAlone = this.moment; // it was over, or doesn't play here
      return;
    }
    this.moved = this.did = null;
    const is = this.look();
    let { pos, at } = lead;
    const from = (to, takes) => { pos = to; at = this.clock() + takes * 1000; };
    if (moved) from(moved.to, is.playing ? moved.takes : 0);
    else if (is.playing !== lead.playing) from(player.time().pos, is.playing ? TAKES.play : 0);
    else if (is.rate !== lead.rate) from(this.placeNow(), 0);
    const essence = ({ track, next, ...rest }) => JSON.stringify([rest, track?.id, next.map((entry) => [entry.uid, entry.from])]);
    const now = { ...lead, ...is, pos, at };
    const same = essence(now) === essence(lead);
    this.lead = now;
    if (did) {
      this.note = { by: (this.doer || this.me).id, ...did };
      this.tellNote(this.note);
    }
    if (!same || did) this.tell();
  }

  // Where the player is moved to. Called by the player, whoever caused it.
  begins(at) { this.goes('song', at); }
  moves(to) { this.goes('jump', to); }

  goes(what, to) {
    if (!this.lead) return;
    this.aimed = { what, to, at: this.clock() };
    this.last = { pos: to, at: this.clock() };
    this.moving = null;
    if (this.steering) return;
    this.jumps = 0;
    this.moved = { to, takes: TAKES[what] };
  }

  // The others soon get to know what is new. Several changes in a row are one message.
  tell() {
    if (this.role !== 'host') return;
    this.due ??= Math.max(this.now(), this.toldAt + NOT_MORE_OFTEN);
    queueMicrotask(() => this.speak());
  }

  speak() {
    const now = this.now();
    if (this.role !== 'host' || !this.lead || !this.online || this.due === null || now < this.due) return;
    this.due = null;
    const { note, done } = this;
    this.note = null;
    if (this.people.length < 2) return;
    this.done = {};
    this.toldAt = now;
    const people = this.people.map(personFrom);
    this.say((songs) => ({ is: 'state', ...this.lead, next: this.lead.next.slice(0, songs), people, note, done }), { songs: MOST_NEXT }).catch((problem) => {
      if (this.role !== 'host') return;
      this.missed(problem);
      this.done = { ...done, ...this.done };
      this.due ??= this.now() + ANSWER_TAKES;
    });
  }

  // The song is wherever it is, as long as nobody listens along.
  settle() { Object.assign(this.lead, { pos: this.player.time().pos, at: this.clock() }); }

  hearFollower(message) {
    const { is, by, name } = message;
    const person = this.people.find((other) => other.id === by);
    if (person) person.seen = this.now();
    if (is === 'bye' && person) this.goodbye(person);
    else if (is === 'do' && person) this.fulfil(person, message);
    else if (is === 'hello' && this.sentAway.has(by)) this.say(() => ({ is: 'out', to: by })).catch(() => {});
    else if (is === 'hello' && !person && this.people.length >= PARTY_SIZE) this.say(() => ({ is: 'full', to: by })).catch(() => {});
    else if (is === 'hello') {
      if (!person) this.welcome({ ...personFrom({ id: by, name }), seen: this.now() });
      this.tell();
    }
  }

  welcome(person) {
    this.people.push(person);
    this.notify(tr('{name} is listening along', { name: person.name }), 'people');
    this.onChange();
  }

  goodbye(person) {
    this.people = this.people.filter((other) => other !== person);
    this.notify(tr('{name} left', { name: person.name }), 'people');
    this.tell();
    this.onChange();
  }

  fulfil(person, { n, what, value, of, songs, more }) {
    const { key, player } = this;
    const act = (work) => {
      this.doer = person;
      try { work(); } finally { this.doer = null; }
    };
    const finished = () => { this.done[person.id] = Math.max(n, this.done[person.id] || 0); this.tell(); };
    const ids = someList(more, MOST_PASSED_ON).filter((id) => someId(id, SONG_ID));
    let waits = false;
    const rest = (work) => {
      waits = ids.length > 0;
      if (!waits) { work([]); return; }
      this.find(ids).catch(() => []).then((found) => { if (key === this.key) { act(() => work(found)); finished(); } });
    };
    const wish = { player, value, songs: someList(songs, IN_FULL).map(songFrom).filter(Boolean), rest };
    const { uid, open } = this.lead;
    const outdated = ABOUT_THIS_SONG.includes(what) && Number.isFinite(of) && of !== uid;
    if (open && !outdated) act(() => WISHES.get(what)?.(wish));
    if (!waits || this.lead.uid !== uid) finished();
  }

  remove(id) {
    this.sentAway.add(id);
    this.say(() => ({ is: 'out', to: id })).catch(() => {});
    this.people = this.people.filter((person) => person.id !== id);
    this.tell();
    this.onChange();
  }

  setOpen(open) {
    this.lead.open = open;
    this.note = { by: this.me.id, what: open ? 'open' : 'closed' };
    this.tell();
    this.onChange();
  }

  // ---- whoever follows

  hearLeader(said) {
    const name = this.leader?.name;
    this.heardAt = this.now();
    if (said.is === 'bye') this.end(tr('{name} ended the party', { name }));
    else if (said.is === 'full' && said.to === this.me.id) this.end(tr('This party is full'));
    else if (said.is === 'out' && said.to === this.me.id) this.end(name ? tr('{name} took you out of the party', { name }) : tr('The party is over'));
    const lead = said.is === 'state' ? leadFrom(said) : null;
    if (!lead) return;
    const among = lead.people.some((person) => person.id === this.me.id);
    if (this.role === 'joining') {
      if (!among) return;
      this.role = 'guest';
      this.player.setAside(new Mirror());
      this.player.party = this;
    } else if (!among && this.now() - this.greetedAt > GREET_EVERY) this.greet(); // they think that nobody is here
    this.lead = lead;
    this.people = lead.people;
    this.fresh = true;
    this.lost = false;
    this.tellNote(lead.note);
    if (this.asking && lead.done[this.me.id] >= this.asking.n) this.asking = null;
    if (!this.asking) this.follow();
    this.keepUp();
    this.onChange();
  }

  tellNote(note) {
    if (!note || note.by === this.me.id) return;
    const name = this.people.find((person) => person.id === note.by)?.name;
    const text = name && NOTES.get(note.what)?.({ ...note, name });
    if (note.what === 'open') this.notify(tr('Now everybody can choose the music'));
    else if (note.what === 'closed') this.notify(tr('Now only {name} chooses the music', { name: this.leader.name }));
    else if (text) this.notify(text);
  }

  // The listener wants something. False if it isn't for them to decide, or if it happens in another way.
  asks(what, value) {
    if (this.steering || !this.lead) return true;
    if (this.role === 'host') { this.did = this.describe(what, value); return true; }
    if (what === 'play' && (this.apart || this.lead.playing)) return this.comeBack();
    if (this.lead.open) return this.passOn(what, value);
    if (what === 'pause') { this.apart = true; this.onChange(); return true; }
    return this.refuse(tr('Only {name} chooses the music in this party', { name: this.leader.name }));
  }

  describe(what, value) {
    if (what === 'seek') return { what, to: value };
    if (what === 'choose') return { what, title: value.tracks[value.start].title };
    if (what === 'jump') return { what, title: this.player.queue.entries.find((entry) => entry.uid === value)?.track.title };
    if (what === 'add' || what === 'addNext') return { what: 'add', title: value[0].title, many: value.length };
    return NOTES.has(what) ? { what } : null;
  }

  // After a pause that was only for this listener, or when the song didn't play here.
  comeBack() {
    this.apart = false;
    this.leftAlone = null;
    this.follow();
    this.keepUp();
    this.onChange();
    return false;
  }

  // Said once, however often a button is pressed.
  refuse(text) {
    if (this.now() - this.refusedAt > ANSWER_TAKES) this.notify(text);
    this.refusedAt = this.now();
    return false;
  }

  passOn(what, value) {
    // Several songs are taken out or moved one after the other: there are never many of them, and every version understands that.
    if (what === 'remove' && Array.isArray(value)) return value.every((uid) => this.passOn(what, uid));
    if (what === 'move' && Array.isArray(value[0])) return value[0].every((uid) => this.passOn(what, [uid, value[1]]));
    const now = this.now();
    const n = this.nextNumber();
    if (what === 'seek' && now < this.seekAgainAt) { // the last of many jumps is enough
      this.later = value;
      this.asking = { n, until: this.seekAgainAt + ANSWER_TAKES };
      return true;
    }
    const { later } = this;
    this.later = null;
    if (what === 'seek') this.seekAgainAt = now + NOT_MORE_OFTEN;
    else if (later !== null) this.passOn('seek', later);
    let songs = [];
    if (what === 'become') [songs, value] = [[value.track], value.at];
    else if (what === 'follow') [songs, value] = [value.tracks, { context: contextFrom(value.context) }];
    else if (what === 'choose') {
      const { tracks, start, context, at } = value;
      const others = this.player.queue.shuffle ? tracks.filter((_track, i) => i !== start) : tracks.slice(start + 1);
      songs = tracks[start].source === 'local' ? [] : [tracks[start], ...others];
      value = { context: contextFrom(context), at };
    } else if (['add', 'addNext', 'extend'].includes(what)) [songs, value] = [value, undefined];
    if (songs.length || ['choose', 'add', 'addNext', 'extend', 'follow'].includes(what)) {
      songs = songs.filter((track) => track.source !== 'local');
      if (!songs.length) return this.refuse(tr("The others can't hear the music files on your computer"));
    }
    const full = songs.length > IN_FULL ? FIRST_FEW : songs.length;
    const { uid } = this.lead.file ? this.lead : this.player.queue.current || {}; // below 0, only this listener knows it
    this.heard = null;
    this.asking = { n, until: now + ANSWER_TAKES };
    this.say((most) => ({ is: 'do', what, value, of: uid > 0 ? uid : null, songs: songs.slice(0, Math.min(full, most)).map(songFrom), more: songs.slice(full, most).map((track) => track.id) }),
      { songs: Math.min(songs.length, MOST_PASSED_ON), n }).catch((problem) => {
      if (this.role !== 'guest') return;
      this.lost = true;
      this.missed(problem);
    });
    return true;
  }

  // Takes over what the one who leads says about their list, and which song it is.
  follow() {
    const { player, lead, version } = this;
    const { queue } = player;
    this.fresh = false;
    this.version = { uid: lead.uid, id: lead.track?.id };
    this.steer(() => {
      Object.assign(queue, { shuffle: lead.shuffle, repeat: lead.repeat, same: lead.again });
      if (!lead.context || player.context?.id !== lead.context.id) player.context = lead.context;
      player.setPace(lead.rate);
      const { current } = queue;
      // What this listener chose has a number now. Others have one too when whoever leads had to start their app again.
      if (current && lead.track && current.track.id === lead.track.id && (current.uid < 0 || Math.abs(player.time().pos - this.placeNow()) < SAME_PLACE)) current.uid = lead.uid;
      const list = [{ uid: lead.uid, from: 'context', track: lead.track }, ...lead.next];
      const at = lead.track && current ? list.findIndex((entry) => entry.uid === current.uid) : -1;
      if (at >= 0) queue.coming(list.slice(at + 1));
      else if (current && lead.file) queue.coming(lead.next);
      else if (current && lead.track && this.nearlyOver()) queue.coming(list);
      player.changed();
    });
    // The same song, but its video instead, or the other way round.
    if (version?.uid === lead.uid && version.id !== lead.track?.id && lead.track && player.track?.id !== lead.track.id && !this.apart) this.load();
  }

  nearlyOver() { return this.player.status === 'playing' && this.player.left() < ENDING; }

  steer(work) {
    this.steering = true;
    try { work(); } finally { this.steering = false; }
  }

  // ---- the same place at the same time

  get moment() { const { uid, pos, at } = this.lead; return `${uid} ${pos} ${at}`; }

  // Where the song should be at a time.
  placeAt(time) {
    const { pos, at, rate, playing } = this.lead;
    return playing ? Math.max(pos, pos + (time - at) / 1000 * rate) : pos;
  }

  placeNow() { return this.placeAt(this.clock()); }

  // Seconds until the others have heard this song.
  leftForOthers() { return (this.lead.track.duration - this.placeNow()) / this.lead.rate; }

  // Whether the song was over here before it is for the others, because this is another version of it.
  get early() { return this.role === 'guest' && !this.asking && !this.lost && this.lead.playing && !!this.lead.track && this.leftForOthers() > ENDING; }

  // Where to begin, so that it is the right place as soon as it can be heard. Where everybody begins, if that is near enough.
  ahead(what) {
    const to = this.placeAt(this.clock() + this.takes[what] * 1000);
    return to - this.lead.pos < TOGETHER ? this.lead.pos : to;
  }

  load() {
    const { player, lead } = this;
    const at = this.ahead('song');
    this.leftAlone = null;
    this.heard = { uid: lead.uid, to: at };
    this.steer(() => {
      const same = player.queue.current?.uid === lead.uid;
      player.queue.turnTo({ uid: lead.uid, from: 'context', track: lead.track }, lead.next);
      player.startSong({ at, play: lead.playing, same });
    });
  }

  // Whether the others are at a place of their song that was over here already. In another version of it that may be
  // long before its end.
  get wasOver() { return this.heard?.uid === this.lead.uid && this.placeNow() > this.heard.to - ENDING - this.tolerance; }

  // The player of a follower gets the right song, and plays or waits like the others'. True if only its place can be wrong.
  inStep() {
    const { player, lead } = this;
    const { queue } = player;
    if (this.asking || this.apart || this.lost) return false;
    if (lead.file) { // only whoever leads can hear it
      if (player.playing) this.steer(() => player.pause());
      return false;
    }
    if (!lead.track) {
      if (player.track) this.steer(() => { queue.clear(); player.halt(); });
      return false;
    }
    if (queue.current?.uid !== lead.uid) {
      if (!this.wasOver) { if (!this.nearlyOver() || queue.following?.uid !== lead.uid) this.load(); }
      else if (lead.playing && !player.playing && player.engine && this.leftForOthers() < 0) this.steer(() => player.play()); // no news, so on it goes
      return false;
    }
    if (player.engine) this.heard = { uid: lead.uid, to: player.time().pos };
    if (!lead.playing) {
      if (player.playing) this.steer(() => player.pause());
      if (player.engine && Math.abs(player.time().pos - lead.pos) > TOGETHER) this.steer(() => player.place(lead.pos));
      return false;
    }
    if (player.playing) return true;
    if (!player.engine) { if (this.leftAlone !== this.moment || !this.wasOver) this.load(); return false; }
    const at = this.ahead('play');
    this.steer(() => { if (Math.abs(player.time().pos - at) > TOGETHER) player.place(at); player.play(); });
    this.goes('play', player.time().pos);
    return false;
  }

  // The first jump shows how long one takes, so the second is a good one. Where that isn't enough, more is tolerated.
  get tolerance() { return Math.min(LOOSEST, TOGETHER * 1.5 ** Math.max(0, this.jumps - 1)); }

  // Small differences don't matter, and every jump makes a gap. So there are few of them, and none for the last seconds of a song.
  keepUp() {
    const { player, lead } = this;
    if (this.role === 'guest' && !this.inStep()) return;
    const now = this.clock();
    const { pos, dur } = player.time();
    const step = pos - this.last.pos;
    if (player.status !== 'playing' || now - this.last.at > STILL) this.moving = null;
    if (step) {
      this.moving = step > 0 && step < 3 && player.status === 'playing' ? this.moving ?? now : null;
      this.last = { pos, at: now };
    }
    const ran = this.moving === null ? 0 : now - this.moving;
    if (ran < STEADY) return;
    if (this.role === 'host' && this.people.length < 2) { this.settle(); return; }
    if (this.aimed) {
      const { what, to, at } = this.aimed;
      const took = (now - at) / 1000 - (pos - to) / lead.rate;
      if (took <= TAKES_AT_MOST) this.takes[what] = Math.max(0, took);
      this.aimed = null;
    }
    if (now - this.jumpedAt > PATIENT_AGAIN) this.jumps = 0;
    if (ran < STEADY * 2 ** Math.min(5, Math.max(0, this.jumps - 2))) return;
    const place = this.placeNow();
    const apart = Math.abs(pos - place);
    if (apart <= this.tolerance || (dur && (place > dur - ENDING || (pos > dur - ENDING && apart < SAME_PLACE)))) return;
    this.jumps++;
    this.jumpedAt = now;
    this.steer(() => player.place(this.placeAt(now + this.takes.jump * 1000)));
  }
}
