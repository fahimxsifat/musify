// SPDX-License-Identifier: MIT
// What plays next. Pure bookkeeping: no sound and no screen, so it can be tested on its own.
//
// `entries` is one list: what was played, the current song, songs the listener queued by hand,
// then the rest of the album or playlist (the "context") and any similar songs after it.
// `order` remembers a context song's natural place so that shuffle can be undone.

const KEEP_BEHIND = 100;
const KEEP_AHEAD = 900;

class Queue {
  constructor(random = Math.random) {
    this.random = random;
    this.shuffle = false;
    this.repeat = 'off'; // 'off' | 'all' | 'one'
    this.lastUid = 0;
    this.reached = new Set(); // the ids of all songs since the start, whatever list they were in
    this.clear();
  }

  clear() {
    this.entries = [];
    this.position = -1;
    this.lastOrder = 0;
  }

  entry(track, from) {
    if (track.description) track = (({ description, ...rest }) => rest)(track); // what an episode is about would only take room
    const entry = { uid: ++this.lastUid, track, from, heard: false };
    if (from !== 'queue') entry.order = ++this.lastOrder;
    return entry;
  }

  mix(list) {
    const mixed = [...list];
    for (let i = mixed.length - 1; i > 0; i--) {
      const j = Math.floor(this.random() * (i + 1));
      [mixed[i], mixed[j]] = [mixed[j], mixed[i]];
    }
    return mixed;
  }

  // ---- reading

  get current() { return this.entries[this.position] || null; }
  get past() { return this.entries.slice(0, this.position).filter((e) => e.heard); }
  get upcoming() { return this.entries.slice(this.position + 1); }
  get queued() { return this.upcoming.filter((e) => e.from === 'queue'); }
  get fromContext() { return this.upcoming.filter((e) => e.from !== 'queue'); }
  get hasNext() { return this.position + 1 < this.entries.length || (this.again !== 'off' && this.entries.length > 0); }
  get hasPrevious() { return this.position > 0; }

  // What is repeated. Nobody wants the same episode of a podcast again and again, whatever was chosen for the music.
  get again() {
    if (this.entries.every((e) => isEpisode(e.track))) return 'off';
    return this.repeat === 'one' && isEpisode(this.current?.track) ? 'off' : this.repeat;
  }

  // What comes when the current song has ended, as far as that is certain.
  get following() {
    if (this.again === 'one') return this.current;
    if (this.position + 1 < this.entries.length) return this.entries[this.position + 1];
    if (this.again === 'off' || this.shuffle) return null; // nothing, or everything mixed anew
    return this.entries.find((e) => e.from !== 'queue') || this.entries[0] || null;
  }

  // ---- starting something new

  anywhere(list) { return Math.min(list.length - 1, Math.floor(this.random() * list.length)); }

  // `start` is an index, or null to begin anywhere (only sensible with shuffle on).
  play(tracks, start = 0) {
    const waiting = this.queued;
    this.clear();
    const list = tracks.map((t) => this.entry(t, 'context'));
    if (!list.length) return null;
    if (this.shuffle) {
      const first = list[start ?? this.anywhere(list)];
      this.entries = [first, ...waiting, ...this.mix(list.filter((e) => e !== first))];
      return this.goTo(0);
    }
    const at = start ?? 0;
    this.entries = [...list.slice(0, at + 1), ...waiting, ...list.slice(at + 1)];
    return this.goTo(at);
  }

  goTo(position) {
    this.position = position;
    this.current.heard = true;
    this.reached.add(songId(this.current.track));
    return this.current;
  }

  // ---- moving along

  next({ ended = false } = {}) {
    if (!this.current) return null;
    if (ended && this.again === 'one') return this.current;
    if (this.position + 1 < this.entries.length) return this.goTo(this.position + 1);
    if (this.again === 'off') return null;
    const context = this.entries.filter((e) => e.from !== 'queue');
    const again = context.length ? context : this.entries;
    again.forEach((e) => { e.heard = false; });
    this.entries = this.shuffle ? this.mix(again) : again;
    return this.goTo(0);
  }

  previous() {
    if (!this.current) return null;
    return this.goTo(Math.max(0, this.position - 1));
  }

  jump(uid) {
    const at = this.entries.findIndex((e) => e.uid === uid);
    if (at < 0) return null;
    if (at <= this.position) return this.goTo(at);
    const target = this.entries[at];
    const skipped = this.entries.slice(this.position + 1, at);
    // Songs queued by hand are only passed over by choosing a later queued song.
    const waiting = target.from === 'queue' ? [] : skipped.filter((e) => e.from === 'queue');
    const passed = skipped.filter((e) => !waiting.includes(e));
    this.entries = [...this.entries.slice(0, this.position + 1), ...passed, target, ...waiting, ...this.entries.slice(at + 1)];
    return this.goTo(this.position + passed.length + 1);
  }

  // ---- changing what is coming up

  insert(at, entries) {
    this.entries.splice(at, 0, ...entries);
    if (!this.current && this.entries.length) this.goTo(0);
  }

  add(tracks) {
    this.insert(this.position + 1 + this.queued.length, tracks.map((t) => this.entry(t, 'queue')));
  }

  addNext(tracks) {
    this.insert(this.position + 1, tracks.map((t) => this.entry(t, 'queue')));
  }

  // More of the same album or playlist, as further pages arrive.
  extend(tracks) {
    const more = tracks.map((t) => this.entry(t, 'context'));
    if (!this.shuffle) { this.insert(this.entries.length, more); return; }
    const head = this.position + 1 + this.queued.length;
    this.entries = [...this.entries.slice(0, head), ...this.mix([...this.entries.slice(head), ...more])];
  }

  // Keeps the current song and what was queued by hand; everything after that becomes `tracks`.
  follow(tracks) {
    const playing = this.current?.track.id;
    this.entries = [...this.entries.slice(0, this.position + 1), ...this.queued];
    this.insert(this.entries.length, tracks.filter((t) => t.id !== playing).map((t) => this.entry(t, 'context')));
  }

  addSimilar(tracks) {
    const known = new Set(this.entries.slice(-200).map((e) => e.track.id));
    const fresh = tracks.filter((t) => !known.has(t.id) && known.add(t.id));
    const unheard = fresh.filter((t) => !this.reached.has(songId(t)));
    const chosen = unheard.length ? unheard : fresh;
    this.insert(this.entries.length, chosen.map((t) => this.entry(t, 'radio')));
    return chosen.length;
  }

  // `uids` is one of them, or several.
  remove(uids) {
    const gone = [uids].flat();
    const { current } = this;
    this.entries = this.entries.filter((e) => e === current || !gone.includes(e.uid));
    this.position = this.entries.indexOf(current);
  }

  // Undoes that. `before` is what came next until then. Songs whose place the music has passed by now come next.
  putBack(before, uids) {
    let at = this.entries.length;
    for (const entry of before.toReversed()) {
      const here = this.entries.findIndex((e) => e.uid === entry.uid);
      if (here >= 0) at = Math.max(here, this.position + 1);
      else if (uids.includes(entry.uid)) this.entries.splice(at, 0, entry);
    }
  }

  // Puts upcoming songs, one or several, just before another one, or last when `beforeUid` is null.
  move(uids, beforeUid) { for (const uid of [uids].flat()) this.moveOne(uid, beforeUid); }

  moveOne(uid, beforeUid) {
    const from = this.entries.findIndex((e) => e.uid === uid);
    if (from <= this.position || uid === beforeUid) return;
    const [entry] = this.entries.splice(from, 1);
    let to = beforeUid == null ? this.entries.length : this.entries.findIndex((e) => e.uid === beforeUid);
    if (to <= this.position) to = this.position + 1;
    this.entries.splice(to, 0, entry);
    const before = this.entries[to - 1];
    const after = this.entries[to + 1];
    if (after?.from === 'queue') {
      entry.from = 'queue';
      delete entry.order;
    } else if (entry.from === 'queue' && to - 1 > this.position && before.from !== 'queue') {
      entry.from = 'context';
    }
    if (entry.from !== 'queue' && (!this.shuffle || entry.order === undefined)) {
      const low = before?.order ?? this.anchor();
      const high = after?.order ?? this.lastOrder + 1;
      entry.order = !this.shuffle && high > low ? (low + high) / 2 : low + 0.5;
      this.lastOrder = Math.max(this.lastOrder, Math.ceil(entry.order));
    }
  }

  clearQueued() {
    const waiting = new Set(this.queued);
    this.entries = this.entries.filter((e) => !waiting.has(e));
  }

  replaceCurrent(track) {
    if (this.current) this.current.track = track;
  }

  setRepeat(repeat) { this.repeat = repeat; }

  // ---- shuffle

  // The natural place of the last context song that was reached.
  anchor() {
    for (let i = this.position; i >= 0; i--) if (this.entries[i].order !== undefined) return this.entries[i].order;
    return 0;
  }

  setShuffle(on) {
    if (this.shuffle === on) return;
    this.shuffle = on;
    const now = this.current;
    if (!now) return;
    const waiting = this.queued;
    const context = this.entries.filter((e) => e !== now && e.order !== undefined);
    if (on) {
      const heard = this.entries.slice(0, this.position).filter((e) => e.heard);
      const rest = context.filter((e) => !heard.includes(e));
      this.entries = [...heard, now, ...waiting, ...this.mix(rest)];
    } else {
      const place = this.anchor();
      context.sort((a, b) => a.order - b.order);
      this.entries = [...context.filter((e) => e.order <= place), now, ...waiting, ...context.filter((e) => e.order > place)];
    }
    this.position = this.entries.indexOf(now);
  }

  // ---- remembering between runs

  save() {
    const first = Math.max(0, this.position - KEEP_BEHIND + 1);
    const entries = this.entries.slice(first, this.position + KEEP_AHEAD);
    return {
      entries: entries.map(({ track, from, order, heard }) => ({ track, from, order, heard })),
      position: this.position - first, shuffle: this.shuffle, repeat: this.repeat,
    };
  }

  load(saved) {
    this.clear();
    if (!saved || !Array.isArray(saved.entries)) return;
    this.shuffle = !!saved.shuffle;
    this.repeat = ['all', 'one'].includes(saved.repeat) ? saved.repeat : 'off';
    this.entries = saved.entries.filter((e) => e && e.track && e.track.id).map((e) => {
      const entry = { uid: ++this.lastUid, track: e.track, from: e.from, heard: !!e.heard };
      if (typeof e.order === 'number') entry.order = e.order;
      return entry;
    });
    this.lastOrder = Math.ceil(Math.max(0, ...this.entries.map((e) => e.order || 0)));
    this.position = Math.min(Math.max(0, saved.position | 0), this.entries.length - 1);
  }
}
