// SPDX-License-Identifier: MIT
// Shows the page that belongs to a place. The last few stay as they were, so going back is instant
// and lands on the same spot.

const KEEP_PAGES = 8;
const VIEWS = {}; // name → async (page, id) => fills the page; see the views folder

class Page {
  constructor(place) {
    this.place = place;
    this.control = new AbortController();
    this.signal = this.control.signal; // everything the page sets up ends with this
    this.parts = new Map();
    this.element = h('div.page.scroll', { data: { place: place.name } });
    this.fresh = () => {}; // called when the page comes back into view
    this.again = () => {}; // and this when somebody asks for the page that is in view
  }

  // The signal for a part of the page that is drawn again and again: it ends with the next drawing.
  anew(part) {
    this.parts.get(part)?.abort();
    this.parts.set(part, new AbortController());
    return AbortSignal.any([this.signal, this.parts.get(part).signal]);
  }

  async fill() {
    this.waiting = setTimeout(() => this.show(outlines(this.place.name)), 150);
    try {
      await VIEWS[this.place.name](this, this.place.id);
    } catch (problem) {
      if (!this.signal.aborted) this.show(this.problem(problem, () => this.fill()));
    } finally { clearTimeout(this.waiting); }
  }

  show(...children) {
    clearTimeout(this.waiting);
    if (!this.signal.aborted) refill(this.element, children);
  }

  problem(problem, again) {
    const text = explain(problem);
    const offline = text === tr("Can't reach YouTube Music"); // what ytmusic.py says then
    return empty(offline ? 'wifi-off' : 'triangle-alert', text, offline && tr('Songs on this computer and everything in your library are still here.'),
      againButton(again));
  }

  // A page that is taken away forgets how far its shelves were moved.
  pack() { this.shelves = [...this.element.querySelectorAll('.strip')].map((strip) => [strip, strip.scrollLeft]); }

  unpack(scroll) {
    this.element.scrollTop = scroll;
    for (const [strip, left] of this.shelves || []) strip.scrollLeft = left;
    this.element.dispatchEvent(new Event('scroll'));
  }

  end() { this.control.abort(); }
}

const pages = {
  main: h('main', { id: 'main', tabIndex: -1 }),
  kept: new Map(), // step → page, the one shown last at the end
  current: null,

  show(place, scroll, step) {
    let page = pages.kept.get(step);
    const known = !!page;
    page ||= new Page(place);
    pages.kept.delete(step);
    pages.kept.set(step, page);
    for (const [old, other] of pages.kept) {
      if (places.trail.includes(old) && pages.kept.size <= KEEP_PAGES) continue;
      if (other !== page) { other.end(); pages.kept.delete(old); }
    }
    leaveQuestion();
    pages.current?.pack();
    pages.current = page;
    menus.close();
    pages.main.replaceChildren(page.element);
    if (known) {
      page.unpack(scroll);
      page.fresh();
      askAgain(page.element);
    } else page.fill().then(() => { if (scroll && pages.current === page) page.unpack(scroll); });
    if (place.name !== 'search') desk.searchText('');
    store.tell('place');
    desk.places(places.canBack, places.canForward);
  },

  // Asks for everything anew, after another country was chosen.
  startOver() {
    for (const page of pages.kept.values()) page.end();
    pages.kept.clear();
    places.visit(places.at);
  },
};

// The large view would hide the page.
const places = new Places(pages.show, () => pages.current?.element.scrollTop ?? 0, () => large.toggle(false), () => pages.current.again());

// ---- the top of a page

const isDark = () => document.documentElement.dataset.theme === 'dark';
const colours = new Map(); // picture → its main colour

async function colourOf(url) {
  if (colours.has(url)) return colours.get(url);
  const picture = h('img', { crossOrigin: 'anonymous', src: sized(url, 96) });
  await picture.decode();
  const canvas = h('canvas', { width: 24, height: 24 });
  const pen = canvas.getContext('2d', { willReadFrequently: true });
  pen.drawImage(picture, 0, 0, 24, 24);
  const colour = mainColour(pen.getImageData(0, 0, 24, 24).data);
  colours.set(url, colour);
  return colour;
}

// Washes the top of the page in the cover's colour.
function tint(page, url, signal) {
  const paint = async () => {
    const colour = url && await colourOf(url).catch(() => null);
    if (signal.aborted) return;
    if (colour) page.element.style.setProperty('--tint', `rgb(${headerColour(colour, isDark())})`);
    else page.element.style.removeProperty('--tint');
  };
  paint();
  store.addEventListener('theme', paint, { signal });
}

const TOP_BAR = 60; // pixels, as in style.css

// A bar with the play button and the title that takes over once the real ones are scrolled away.
function topBar(page, title, item, buttons, signal) {
  const bar = h('div.top-bar', h('div.top-bar-inside', playButton(item, { size: 18, signal }), h('span', { dir: 'auto' }, title)));
  const watch = new IntersectionObserver(([seen]) => bar.classList.toggle('shown', !seen.isIntersecting && seen.boundingClientRect.top < seen.rootBounds?.top),
    { root: page.element, rootMargin: `-${TOP_BAR}px 0px 0px` });
  watch.observe(buttons);
  signal.addEventListener('abort', () => watch.disconnect());
  return bar;
}

const lengthOf = (title) => (title.length > 60 ? 'tiny' : title.length > 34 ? 'small' : title.length > 18 ? 'medium' : 'large');

// `item` is what the play button plays. `kind` says what it is, and `meta` more about it: texts and links with dots in between.
// A `banner` is a wide picture behind the title, in place of the cover beside it.
function head(page, { item, kind, title, meta = [], description, actions = [], banner, play }) {
  const signal = page.anew('head');
  const facts = meta.filter(Boolean).map((fact) => h('span', isolated(fact)));
  const buttons = h('div.actions', playButton(item, { size: 24, signal, run: play }), actions);
  const words = description && h('p.description', { onclick: (event) => event.currentTarget.classList.toggle('whole') }, description);
  const across = isVideo(item) || isEpisode(item);
  const picture = () => { const made = cover(item, across ? 412 : 232); made.classList.toggle('wide', across); return made; };
  const top = h('div.head-top', !banner && picture(), h('div.head-words', kind && h('span.kind', kind), headline(title, { class: lengthOf(title) }), words, h('div.meta', facts)));
  const element = h('header.head', { class: banner ? 'banner' : '' }, top, buttons);
  if (banner) {
    const plain = (event) => { event.target.remove(); element.classList.remove('banner'); top.prepend(picture()); };
    element.prepend(h('img.backdrop', { src: banner, alt: '', draggable: false, onerror: plain }));
  }
  tint(page, item.covers?.[0] || item.thumb, signal);
  return [topBar(page, title, item, buttons, signal), element];
}

const simpleHead = (title, ...more) => h('header.simple-head', h('h1', { dir: 'auto' }, title), more);

function saveButton(page, item, [add, remove, off, on]) {
  const button = iconButton('', off, () => saveItem(item, !store.isSaved(item.id)), { size: 26 });
  const refresh = () => { const saved = store.isSaved(item.id); redraw(button, saved ? remove : add, saved ? on : off, 26); button.classList.toggle('on', saved); };
  refresh();
  store.addEventListener('library', refresh, { signal: page.signal });
  return button;
}

const IN_LIBRARY = [tr('Save to your library'), tr('Remove from your library'), 'circle-plus', 'circle-check'];
const FOLLOWING = [tr('Follow'), tr('Unfollow'), 'user-plus', 'user-check'];
const shuffleButton = (item, run = () => playItem(item, { shuffle: true })) => iconButton(tr('Shuffle'), 'shuffle', run, { size: 24 });

function moreButton(item) {
  return iconButton(tr('More options for {title}', { title: item.title }), 'ellipsis', (event) => openMenu(itemMenu(item), event.currentTarget), { size: 24, aria: { haspopup: 'menu' } });
}

// A field for searching inside a list, behind a small button until it is needed.
function filterField(list, placeholder = tr('Find a song in this list')) {
  const input = h('input.filter', { type: 'text', dir: 'auto', placeholder, spellcheck: false, hidden: true, aria: { label: tr('Filter this list') }, oninput: () => list.search(input.value) });
  const button = iconButton(tr('Filter'), 'search', () => { input.hidden = !input.hidden; if (input.hidden) clear(); else input.focus(); });
  const clear = () => { input.value = ''; list.search(''); };
  input.addEventListener('keydown', (event) => {
    event.stopPropagation();
    if (event.key === 'Escape') { clear(); input.hidden = true; button.focus(); }
  });
  return h('div.filter-box', button, input, list.sorter);
}

// The end of a list that is longer than what is there of it. The next part comes when somebody gets near: `load(token)` gives
// { items, next }, and `add` puts them into the list. If nobody moves for a few parts, for instance because hardly
// anything matches a filter, it waits for a click.
const PARTS_UNASKED = 6;

function theRest(page, next, load, add, signal = page.signal) {
  const end = h('div.end');
  let busy = false;
  let parts = 0;
  const more = async () => {
    if (busy || !next) return;
    if (parts++ >= PARTS_UNASKED) { refill(end, h('button.pill', { type: 'button', onclick: () => { parts = 0; more(); } }, tr('Show more'))); return; }
    busy = true;
    refill(end, h('div.spinner'));
    try {
      const part = await load(next);
      if (signal.aborted) return;
      next = part.next;
      add(part.items);
      refill(end);
      busy = false;
      again();
    } catch (problem) { // now it waits until somebody asks for another try
      if (!signal.aborted) refill(end, page.problem(problem, () => { busy = false; more(); }));
    }
  };
  const again = whenNear(end, page.element, signal, more);
  for (const kind of ['scroll', 'input']) page.element.addEventListener(kind, () => { parts = 0; }, { signal, passive: true });
  return end;
}

// Shelves for the parts of a catalogue page.
const shelves = (sections, signal, more) => sections.filter((s) => s.items.length).map((section) => shelf(section, signal, more));
