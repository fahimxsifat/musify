// SPDX-License-Identifier: MIT
// Which TV plays instead of this computer, and how the music gets there and back. Its window is in playon.js, and what
// the TV does with the songs is up to ScreenEngine in engines.js.
//
// A TV is { id, name, devices }: the id of its screen at YouTube, as soon as somebody knows it, and the ways to it in the
// home network, if there are any.

const sameTv = (one, other) => !!one && !!other && (!!one.id && one.id === other.id || one.devices.some((device) => other.devices.includes(device)));

class Casting {
  // `known` are the TVs that were used before, and `keep(known)` remembers them. `api` has link(code), ready(tvs) that gives
  // the ids of those that have YouTube open, find() that gives the TVs in the network, and wake(devices) that opens YouTube
  // on one of them; `wire` has open(tv) and close().
  constructor(app) {
    Object.assign(this, app);
    this.tv = null; // the one that plays, or that is called
    this.on = false; // whether it has answered
    this.missing = false; // whether it can't be reached for a moment
    this.playThere = false; // whether the music begins although nothing plays here
    this.found = []; // those in the network
    this.looking = false; // whether that may become more
    this.looked = null; // the look that isn't over yet
    this.searched = false; // whether anybody has looked for them at all
    this.open = null; // the ids of those that have YouTube open, if somebody could say
    this.problem = null; // why nobody could
    this.onChange = () => {};
  }

  get calling() { return !!this.tv && !this.on; }
  get name() { return this.tv?.name; }

  // `open` is whether YouTube is open there already.
  connect(tv, open = this.isOpen(tv)) {
    if (sameTv(tv, this.tv)) return null;
    const playThere = this.on ? this.player.playing : this.playThere;
    return tv.devices.length && !open ? this.wake(tv, playThere) : this.call(tv, playThere);
  }

  // The page was loaded again, and the TV plays on or waits.
  resume(tv, playing) { this.call(this.known.find(({ id }) => id === tv.id) ?? { devices: [], ...tv }, playing); }

  call(tv, playThere) {
    this.expect(tv, playThere);
    this.wire.open(tv);
    this.onChange();
  }

  // YouTube has to be opened there first.
  async wake(tv, playThere) {
    this.expect(tv, playThere);
    this.wire.close();
    this.onChange();
    try {
      const { id } = await this.api.wake(tv.devices);
      if (this.tv !== tv) return; // somebody changed their mind
      this.tv = { ...tv, id };
      this.wire.open(this.tv);
    } catch (problem) {
      if (this.tv === tv) this.end(explain(problem));
    }
  }

  expect(tv, playThere) {
    if (this.on) this.player.comeHome({ play: false });
    Object.assign(this, { tv, playThere, on: false, missing: false });
  }

  // Back to this computer.
  leave() {
    if (!this.tv) return;
    const { on } = this;
    this.rest();
    if (on) this.player.comeHome();
    this.wire.close();
    this.onChange();
  }

  rest() { Object.assign(this, { tv: null, playThere: false, on: false, missing: false }); }

  // ---- what the TV says

  hear(news) {
    if ('on' in news) {
      if (news.tv !== this.tv?.id) return; // too late
      if (news.on) this.begin(news.name); else this.end(news.text);
    } else if (!this.on) { // whatever it does is not our music yet
    } else if ('volume' in news) this.player.hearLevel(news.volume / 100, news.muted);
    else {
      this.player.engines.screen.hear(news);
      if ('missing' in news) { this.missing = news.missing; this.onChange(); }
    }
  }

  // Its own name for itself counts only if it has none in the network, because there it is the one that its owner gave it.
  begin(name) {
    const { tv, on, playThere } = this;
    this.tv = tv.devices.length ? tv : { ...tv, name };
    this.remember(this.tv);
    if (on) { this.onChange(); return; }
    Object.assign(this, { on: true, playThere: false });
    this.player.goToTv();
    if (playThere && !this.player.playing) this.player.play();
    this.onChange();
  }

  end(text) {
    const { on } = this;
    this.rest();
    if (on) this.player.comeHome({ play: false }); // nobody wants to be startled by the loudspeakers here
    this.notify(text);
    this.onChange();
  }

  // ---- the TVs of the listener

  // Their own ones first, and then the others in the network.
  get tvs() {
    const own = this.known.map((tv) => {
      const near = this.found.find((other) => sameTv(tv, other));
      return near ? { ...near, id: tv.id } : tv;
    });
    return [...own, ...this.found.filter((tv) => !this.known.some((other) => sameTv(tv, other)))];
  }

  async link(code) {
    const linked = await this.api.link(code);
    const before = this.tvs.find(({ id }) => id === linked.id);
    const tv = before?.devices.length ? before : { ...linked, devices: [] };
    this.remember(tv);
    return tv;
  }

  // The latest comes first.
  remember(tv) {
    const [first] = this.known;
    if (first?.id === tv.id && first.name === tv.name && `${first.devices}` === `${tv.devices}`) return;
    this.known = [tv, ...this.known.filter((other) => !sameTv(tv, other))];
    this.keep(this.known);
  }

  forget(tv) {
    if (sameTv(tv, this.tv)) this.leave();
    this.known = this.known.filter((other) => !sameTv(tv, other));
    this.keep(this.known);
    this.onChange();
  }

  // Which of them are there? One look at a time.
  look() {
    this.looked ??= Promise.all([this.ask(), this.search()]).finally(() => { this.looked = null; });
    return this.looked;
  }

  async ask() {
    if (!this.known.length) return;
    try {
      this.open = new Set(await this.api.ready(this.known));
      this.problem = null;
    } catch (problem) {
      this.open = null;
      this.problem = problem;
    }
    this.onChange();
  }

  async search() {
    this.looking = true;
    this.onChange();
    try {
      const tvs = await this.api.find();
      this.meet(tvs);
      this.found = this.found.filter((tv) => tvs.includes(tv));
    } catch { /* there are still the ones that are known */ }
    Object.assign(this, { looking: false, searched: true });
    this.onChange();
  }

  // Those that have answered so far. Who is in the list already stays at that place, because somebody may be about to choose it.
  meet(tvs) {
    const before = this.found.map((tv) => tvs.find((other) => sameTv(tv, other)) ?? tv);
    this.found = [...new Set([...before, ...tvs])];
    this.onChange();
  }

  // null if nobody knows.
  isOpen(tv) { return this.open && this.open.has(tv.id); }

  isThere(tv) {
    if (this.isOpen(tv) || this.found.some((other) => sameTv(tv, other))) return true;
    if (!tv.devices.length) return this.isOpen(tv);
    return this.looking || !this.searched ? null : false;
  }
}
