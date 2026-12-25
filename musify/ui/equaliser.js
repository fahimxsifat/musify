// SPDX-License-Identifier: MIT
// The equaliser: a curve with ten points that can be pulled up and down. What it does to the music is in sound.py.

const { bands: BANDS, limit: LIMIT, presets: PRESETS } = HANDED.sound;
const REACH = LIMIT + 1; // decibels that the picture shows, up and down
const OWN = { key: 'own', name: tr('Your own') };
const GRIP = 10; // pixels around a point in which it can be taken without moving it
const GLIDE = 220; // milliseconds in which one curve turns into another

const within = (level) => Math.max(-LIMIT, Math.min(LIMIT, level));

// A soft line through the levels that never goes further up or down than they do. Between each two of them, it is
// given by four heights, like every curve that is drawn on a page.
function softly(levels) {
  const steps = levels.slice(1).map((level, i) => level - levels[i]);
  const slopes = levels.map((_, i) => {
    const [before, after] = [steps[i - 1], steps[i]];
    return before * after > 0 ? 2 * before * after / (before + after) : 0;
  });
  return steps.map((_, i) => [levels[i], levels[i] + slopes[i] / 3, levels[i + 1] - slopes[i + 1] / 3, levels[i + 1]]);
}

// The same as a path in a drawing: each level has a column that is 1 wide, and the line goes through the middle of them.
function pathOf(levels) {
  const curve = softly(levels).map(([, b, c, d], i) => `C${i + 5 / 6},${-b} ${i + 7 / 6},${-c} ${i + 1.5},${-d}`).join('');
  return `M0,${-levels[0]}H.5${curve}H${levels.length}`;
}

// The level at a share of the height of the picture, from the top. The middle holds on to what comes near it.
function levelAt(share) {
  const level = Math.round(within(REACH * (1 - 2 * share)) * 2) / 2;
  return Math.abs(level) < 1 ? 0 : level;
}

const levelsOf = ({ preset, own }) => (preset === OWN.key ? own : PRESETS.find(({ key }) => key === preset).levels);
const tunedAs = ({ preset }) => [...PRESETS, OWN].find(({ key }) => key === preset).name;

// Another level for one of the bands. That makes a curve of one's own out of a ready-made one.
function retuned(sound, band, level) {
  const own = levelsOf(sound).map((before, i) => (i === band ? level : before));
  return { preset: own.some(Boolean) ? OWN.key : 'flat', own };
}

const decibels = (level) => `${level > 0 ? '+' : level < 0 ? '−' : ''}${number(Math.abs(level))} dB`;
const hertz = (band) => (band < 1000 ? `${number(band)} Hz` : `${number(band / 1000)} kHz`);

class Equaliser {
  // `tune(band, level)` is what the listener does with it.
  constructor(tune) {
    this.tune = tune;
    this.levels = BANDS.map(() => 0);
    this.drawn = this.levels; // on their way to `levels`
    this.marked = null; // the band that is pointed at
    this.held = false;
    const picture = shape('svg', { viewBox: `0 ${-REACH} ${BANDS.length} ${2 * REACH}`, preserveAspectRatio: 'none', 'aria-hidden': true });
    this.area = shape('path');
    this.line = shape('path');
    picture.append(this.area, this.line);
    this.points = BANDS.map((band, i) => h('i.band', {
      role: 'slider', tabIndex: i ? -1 : 0, style: { left: this.along(i) },
      aria: { label: hertz(band), orientation: 'vertical', valuemin: -LIMIT, valuemax: LIMIT },
      onfocus: () => { this.points.forEach((point, n) => { point.tabIndex = n === i ? 0 : -1; }); this.mark(i); },
      onblur: () => { if (!this.held) this.mark(null); },
      onkeydown: (event) => this.key(event, i),
    }));
    this.column = h('i.column', { hidden: true });
    this.plot = h('div.plot', { dir: 'ltr', role: 'group', aria: { label: tr('Equalizer') } }, this.column, picture, this.points);
    this.says = h('b', { hidden: true });
    this.element = h('div.equaliser', this.plot, h('div.scale', { dir: 'ltr' }, [tr('Bass'), tr('Middle'), tr('Treble')].map((name) => h('span', name)), this.says));
    this.listen();
    this.draw(this.levels);
  }

  along(band) { return `${((band + 0.5) / BANDS.length) * 100}%`; }

  // ---- drawing

  // Brings the curve to these levels, within a moment when nobody is holding it.
  show(levels) {
    if (levels.every((level, i) => level === this.levels[i])) return;
    this.levels = levels;
    this.points.forEach((point, i) => { point.setAttribute('aria-valuenow', levels[i]); point.setAttribute('aria-valuetext', decibels(levels[i])); });
    if (this.marked !== null) this.mark(this.marked);
    cancelAnimationFrame(this.frame);
    const from = this.drawn, start = performance.now();
    const takes = this.held || isCalm() ? 0 : GLIDE;
    const step = () => {
      const left = takes && Math.max(0, 1 - (performance.now() - start) / takes) ** 3;
      this.draw(levels.map((level, i) => level + (from[i] - level) * left));
      if (left) this.frame = requestAnimationFrame(step);
    };
    step();
  }

  draw(levels) {
    this.drawn = levels;
    const path = pathOf(levels);
    this.line.setAttribute('d', path);
    this.area.setAttribute('d', `${path}V0H0Z`);
    this.points.forEach((point, i) => point.style.setProperty('top', `${(0.5 - levels[i] / REACH / 2) * 100}%`));
    this.plot.classList.toggle('flat', !levels.some(Boolean));
  }

  // Says below the picture which band this is and how loud.
  mark(band) {
    this.marked = band;
    this.points.forEach((point, i) => point.classList.toggle('on', i === band));
    this.column.hidden = this.says.hidden = band === null;
    if (band === null) return;
    this.column.style.left = this.along(band);
    this.says.textContent = `${hertz(BANDS[band])} ${decibels(this.levels[band])}`;
    const room = this.plot.clientWidth, half = this.says.offsetWidth / 2;
    this.says.style.left = `${Math.max(half, Math.min(room - half, ((band + 0.5) / BANDS.length) * room))}px`;
  }

  // ---- the mouse and the keyboard

  change(band, level) { if (level !== this.levels[band]) this.tune(band, level); }

  listen() {
    const { plot } = this;
    const shares = ({ clientX, clientY }) => { const box = plot.getBoundingClientRect(); return [(clientX - box.left) / box.width, (clientY - box.top - this.grip) / box.height, box]; };
    const bandAt = (event) => Math.max(0, Math.min(BANDS.length - 1, Math.floor(shares(event)[0] * BANDS.length)));
    const pull = (event) => this.change(this.marked, levelAt(shares(event)[1]));
    this.grip = 0; // how far from the middle of the point it was taken
    plot.addEventListener('pointerdown', (event) => {
      if (event.button) return;
      event.preventDefault();
      if (event.isTrusted) plot.setPointerCapture(event.pointerId); // it may leave the picture on the way
      const band = bandAt(event);
      this.points[band].focus({ preventScroll: true });
      this.mark(band);
      this.held = true;
      const [, share, box] = shares(event);
      const off = (share - 0.5 + this.levels[band] / REACH / 2) * box.height;
      if (Math.abs(off) <= GRIP) this.grip = off; else pull(event);
    });
    plot.addEventListener('pointermove', (event) => { if (this.held) pull(event); else this.mark(bandAt(event)); });
    for (const kind of ['pointerup', 'pointercancel', 'lostpointercapture']) plot.addEventListener(kind, () => { this.held = false; this.grip = 0; });
    plot.addEventListener('pointerleave', () => { if (!this.held) this.mark(null); });
    plot.addEventListener('dblclick', (event) => this.change(bandAt(event), 0));
  }

  key(event, band) {
    if (event.ctrlKey || event.shiftKey || event.altKey) return;
    const level = this.levels[band];
    const to = { ArrowUp: level + 1, ArrowDown: level - 1, PageUp: level + 3, PageDown: level - 3, End: LIMIT, Home: -LIMIT, Delete: 0, Backspace: 0 }[event.key];
    const next = { ArrowRight: band + 1, ArrowLeft: band - 1 }[event.key];
    if (to !== undefined) this.change(band, within(to));
    else if (next !== undefined) this.points[next]?.focus();
    else return;
    event.preventDefault();
    event.stopPropagation();
  }
}
