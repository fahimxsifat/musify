// SPDX-License-Identifier: MIT
// Phones that are used as a remote. A phone only shows what it is told here, and says what was pressed on it. Its own page
// is in the folder "phone", and the small web server in between is remote.py.

const NEXT_SHOWN = 40; // songs of the queue
const ROWS_AT_ONCE = 100;
const OFF_BY = 1; // seconds between where a phone thinks the song is and where it is
const MOST_KNOWN = 3000; // things that were shown on a phone, so that they can still be chosen
const MOST_OPENED = 20;
const LONGEST_SEARCH = 200;
const [LARGE_COVER, SMALL_COVER] = [544, 226];
const OWN_COVER = 'musify-art://cover/';

const isNumber = (value) => typeof value === 'number' && Number.isFinite(value);
const isFlag = (value) => typeof value === 'boolean';

// The buttons that a phone has, and which values make sense with them.
const PRESSES = {
  play: () => true, pause: () => true, next: () => true, previous: () => true, shuffle: isFlag, repeat: (way) => ['off', 'all', 'one'].includes(way),
  seek: (to) => isNumber(to) && to >= 0, volume: (to) => isNumber(to) && to >= 0 && to <= 1,
};

// The songs of something that was opened on a phone. They arrive page after page, when somebody wants to see or hear them.
class Opened {
  constructor(item, source) {
    this.item = item;
    this.source = source;
    this.tracks = [];
    this.title = '';
    this.groups = []; // what an artist has besides songs
    this.talk = false; // whether these are the episodes of a podcast
    this.more = true;
  }

  // Several may wait for the same page.
  fetch() {
    this.work ??= this.source.next().then(({ value: { tracks = [], title = '', groups = [], talk = false, more = false } = {} }) => {
      this.tracks.push(...tracks);
      this.title ||= title;
      this.groups.push(...groups);
      this.talk ||= talk;
      this.more = more;
    }).finally(() => { this.work = null; });
    return this.work;
  }

  async upTo(n) { while (this.more && this.tracks.length < n) await this.fetch(); }

  async* pages() {
    for (let n = 0; ; await this.fetch()) {
      if (this.tracks.length > n) yield this.tracks.slice(n);
      n = this.tracks.length;
      if (!this.more) return;
    }
  }
}

class Phones {
  // What it needs of the app: the `player`, whether a song is kept and `keep(track, on)`, what the buttons `run`, a `note`
  // for the listener, the `looks`, words that `describe(item)`, the `library()`, how to `find(text)`, what is `inside(item)`,
  // how to `play(item, how)` and `add(item, say)`, and `send(message, phone)`; without a phone it goes to all of them.
  constructor(app) {
    Object.assign(this, { now: () => performance.now(), ...app });
    this.here = new Set(); // the numbers of the phones
    this.told = {}; // what they know: the name of a part → it as text
    this.place = null; // where they think the song is
    this.known = new Map(); // id → what it stands for, the latest at the end
    this.opened = new Map(); // the same with lists
  }

  get count() { return this.here.size; }

  // ---- what they are told

  parts() {
    const { player } = this;
    const { track, queue: { upcoming, shuffle, repeat } } = player;
    const { pos, dur } = player.time();
    return {
      song: track && { ...this.row(track, LARGE_COVER), under: names(track.artists), kept: this.isKept(track) },
      play: {
        on: player.playing, going: player.status === 'playing' && !player.maybeAdvert && !player.engine?.advert,
        at: Math.round(pos * 10) / 10, length: Math.round(dur), speed: player.speed,
      },
      sound: { volume: player.volume, muted: player.muted },
      order: { shuffle, repeat, more: player.canSkip },
      from: player.context?.title || '',
      next: {
        songs: upcoming.slice(0, NEXT_SHOWN).map(({ uid, track: song, from }) => ({ uid, ...this.row(song), length: clock(song.duration), queued: from === 'queue' })),
        rest: Math.max(0, upcoming.length - NEXT_SHOWN),
      },
      note: this.note() || null,
      looks: this.looks(),
    };
  }

  // `of` is the list it is in.
  row(item, pixels = SMALL_COVER, of = null) {
    const track = item.type === 'track';
    return {
      id: track ? songId(item) : item.id, type: isEpisode(item) ? 'episode' : isVideo(item) ? 'video' : item.type, title: item.title, under: this.describe(item, of),
      covers: item.type === 'liked' ? [] : picturesOf(item).map((url) => (url.startsWith(OWN_COVER) ? `art/${pixels > SMALL_COVER ? '' : 'small/'}${url.slice(OWN_COVER.length)}` : sized(url, pixels))),
    };
  }

  // Tells all of them what is different from the last time.
  tell() {
    if (!this.count) return;
    const news = Object.entries(this.parts()).filter(([name, part]) => this.isNew(name, part));
    if (news.length) this.send(Object.fromEntries(news));
  }

  // While a song goes on, a phone knows by itself where it is.
  isNew(name, part) {
    const text = JSON.stringify(name === 'play' ? { ...part, at: null } : part);
    const { place } = this;
    const off = name === 'play' && place && Math.abs(part.at - place.at - (this.now() - place.since) / 1000 * place.pace) > OFF_BY;
    if (text === this.told[name] && !off) return false;
    this.told[name] = text;
    if (name === 'play') this.place = { at: part.at, since: this.now(), pace: part.going ? part.speed : 0 };
    return true;
  }

  say(text, phone) { if (this.count) this.send({ say: text }, phone); }

  // ---- what they say

  hear({ phone, on, wish }) {
    if (on) this.tellAll(phone);
    else if (on === false) this.here.delete(phone);
    else if (this.here.has(phone)) {
      this.grant(phone, wish);
      this.tell();
    }
  }

  // Everything, for one that is new or slept.
  tellAll(phone) {
    this.tell(); // what the others don't know yet
    const parts = this.parts();
    for (const name of Object.keys(parts)) this.isNew(name, parts[name]);
    this.here.add(phone);
    this.send(parts, phone);
  }

  // A press can come late. `id` is the song that the phone showed.
  grant(phone, { do: what, value, id, uid, turn, ...more }) {
    const { player } = this;
    const same = !!player.track && songId(player.track) === id;
    const isNext = player.queue.upcoming.some((entry) => entry.uid === uid);
    if (Object.hasOwn(PRESSES, what)) {
      if (PRESSES[what](value) && (what !== 'seek' || same)) this.run[what](value);
    } else if (what === 'mute') {
      if (isFlag(value) && player.muted !== value) player.toggleMute();
    } else if (what === 'keep') {
      if (isFlag(value) && same) this.keep(player.track, value);
    } else if (what === 'jump') {
      if (isNext) player.jump(uid);
    } else if (what === 'remove') {
      if (isNext) player.arrange('remove', uid);
    } else if (what === 'find') {
      if (typeof value === 'string') this.answer(phone, turn, () => this.search(value.trim().slice(0, LONGEST_SEARCH)));
    } else if (what === 'look') this.tellAll(phone);
    else if (what === 'open') this.answer(phone, turn, () => this.open(id, more));
    else if (what === 'pick') this.pick(phone, id, more);
    else if (what === 'add') this.withItem(phone, id, (item, say) => this.add(item, say));
  }

  // ---- music to choose from. Whatever was shown is remembered, also for a phone that slept and comes back.

  async answer(phone, turn, work) {
    let list;
    try { list = await work(); } catch (problem) { list = { wrong: explain(problem) }; }
    if (this.here.has(phone)) this.send({ list: { turn, ...list } }, phone);
  }

  remember(map, id, item, most) {
    map.delete(id);
    map.set(id, item);
    while (map.size > most) map.delete(map.keys().next().value);
  }

  // `from` is the place of the first one in the `list` that was opened.
  group(title, items, from, list) {
    const rows = items.map((item, i) => {
      const track = item.type === 'track';
      this.remember(this.known, track ? songId(item) : item.id, item, MOST_KNOWN);
      return { ...this.row(item, SMALL_COVER, list?.talk ? list.item : null), length: track ? clock(item.duration) : '', opens: !track, n: from === undefined ? undefined : from + i };
    });
    return { title, rows };
  }

  // `find` gives groups of music, and with them the `problem` if there would be more.
  async search(text) {
    const { groups, problem } = text ? await this.find(text) : { groups: await this.library() };
    const found = groups.filter(({ items }) => items.length).map(({ title = '', items }) => this.group(title, items));
    if (problem) return { groups: found, wrong: explain(problem) };
    return { groups: found };
  }

  async open(id, { from = 0 }) {
    const item = this.known.get(id);
    if (!item || item.type === 'track' || !Number.isInteger(from)) return { wrong: TOO_LONG_AGO };
    if (!from || !this.opened.has(id)) this.remember(this.opened, id, new Opened(item, this.inside(item)), MOST_OPENED);
    const list = this.opened.get(id);
    try { await list.upTo(from + ROWS_AT_ONCE); } catch (problem) { this.opened.delete(id); throw problem; } // the next try begins anew
    const tracks = list.tracks.slice(from, from + ROWS_AT_ONCE);
    return {
      of: this.row(item, LARGE_COVER), from, more: list.more || list.tracks.length > from + ROWS_AT_ONCE,
      groups: [
        ...(tracks.length ? [this.group(list.title, tracks, from, list)] : []),
        ...(from ? [] : list.groups.filter(({ items }) => items.length).map(({ title, items }) => this.group(title, items))),
      ],
    };
  }

  withItem(phone, id, run) {
    const say = (text) => this.say(text, phone);
    const item = this.known.get(id);
    if (item) run(item, say); else say(TOO_LONG_AGO);
  }

  // Plays something, or a list from its song number `n` on. Only episodes are followed by the newer ones.
  pick(phone, id, { of, n, shuffle }) {
    this.withItem(phone, id, (item, say) => {
      const list = this.opened.get(of);
      if (!list || list.talk) this.play(item, { ...(isFlag(shuffle) ? { shuffle } : {}), say });
      else if (list.tracks[n] && songId(list.tracks[n]) === id) this.play(list.item, { start: n, pages: list.pages(), say });
    });
  }
}

const TOO_LONG_AGO = tr('That was too long ago. Please look for it again.');
