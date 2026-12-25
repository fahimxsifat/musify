// SPDX-License-Identifier: MIT
// Back and forward. A place is {name, id}; `arrive(place, scroll, step)` shows it. The step is the
// same one when coming back, so its page can be kept. `scrolled()` tells how far down the page is.
// `wished()` is called when somebody wants to go somewhere, even if they are there already, and
// then `again()` too.

class Places {
  constructor(arrive, scrolled = () => 0, wished = () => {}, again = () => {}) {
    this.arrive = arrive;
    this.scrolled = scrolled;
    this.wished = wished;
    this.again = again;
    this.trail = [];
    this.at = -1;
  }

  static same(a, b) { return a.name === b.name && (a.id ?? null) === (b.id ?? null); }

  get current() { return this.trail[this.at]?.place || null; }
  get canBack() { return this.at > 0; }
  get canForward() { return this.at < this.trail.length - 1; }

  // Remembers the spot on a page that is about to be left.
  leave() { if (this.current) this.trail[this.at].scroll = this.scrolled(); }

  go(place) {
    this.wished();
    if (this.current && Places.same(this.current, place)) { this.again(); return; }
    this.leave();
    this.trail.length = this.at + 1;
    this.trail.push({ place, scroll: 0 });
    this.visit(this.trail.length - 1);
  }

  // Changes the page being shown without adding a step.
  replace(place) {
    if (!this.current) { this.go(place); return; }
    this.trail[this.at] = { place, scroll: 0 };
    this.visit(this.at);
  }

  back() { if (this.canBack) this.move(-1); }
  forward() { if (this.canForward) this.move(1); }

  move(steps) {
    this.leave();
    this.visit(this.at + steps);
  }

  visit(at) {
    this.at = at;
    this.arrive(this.current, this.trail[at].scroll, this.trail[at]);
  }

  // Removes places that are gone, such as a deleted playlist.
  forget(gone) {
    const here = this.trail[this.at];
    const kept = this.trail.filter((step) => !gone(step.place));
    const before = this.trail.slice(0, this.at + 1).filter((step) => !gone(step.place)).length;
    this.trail = kept.filter((step, i) => i === 0 || !Places.same(step.place, kept[i - 1].place));
    if (this.trail.includes(here)) { this.at = this.trail.indexOf(here); return; }
    this.at = Math.min(before, this.trail.length) - 1;
    if (this.at < 0) { this.trail = []; this.go({ name: 'home' }); } else this.visit(this.at);
  }
}
