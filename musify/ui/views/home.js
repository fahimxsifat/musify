// SPDX-License-Identifier: MIT
// The first page: where you left off and the ways into the catalogue, then music picked from what you
// play, then what is new.

const way = (title, picture, name) => ({ id: name, title, picture, place: { name } });
const WAYS = [way(tr('Charts'), 'audio-lines', 'charts'), way(tr('New releases'), 'disc-3', 'new'), way(tr('Moods & genres'), 'compass', 'moods'), way(tr('Podcasts'), 'podcast', 'podcasts')];
const IMPORT = way(tr('Playlist from Spotify'), 'import', 'import');
const LISTENING = way(tr('Your listening'), 'history', 'history');
const NEWS_MAY_TAKE = 1500; // milliseconds

function quickTile(item, signal) {
  const element = h('div.quick', {
    role: 'link', tabIndex: 0, data: { id: item.id }, title: item.title,
    onclick: () => { if (item.place) places.go(item.place); else open(item); },
    onkeydown: (event) => { if (event.key === 'Enter' && event.target === element) element.click(); },
  }, item.place ? h('div.cover.way', icon(item.picture, 24)) : h('div.tile-cover', cover(item, 64), playButton(item, { size: 20, name: item.title, signal, tabIndex: -1 })), h('div.title', item.title));
  return item.place ? element : withMenu(element, () => itemMenu(item));
}

// As many columns as the page has room for, in whole rows.
function quicks(page, own, others, signal) {
  const box = h('div.quicks');
  const built = new Map();
  const tile = (item) => { if (!built.has(item)) built.set(item, quickTile(item, signal)); return built.get(item); };
  let columns;
  const lay = () => {
    const room = box.isConnected ? getComputedStyle(box).gridTemplateColumns.split(' ').length : columns;
    if (room === columns) return;
    columns = room;
    refill(box, wholeRows(columns, own, WAYS, others).map(tile));
  };
  const sizes = new ResizeObserver(lay);
  sizes.observe(page.element); // the box itself grows with its rows
  signal.addEventListener('abort', () => sizes.disconnect());
  return box;
}

// A station for each favourite artist, started from the song of theirs that is played most.
function stations({ artists, rotation }) {
  return artists.flatMap((artist) => {
    const theirs = (by) => (by?.id && artist.id ? by.id === artist.id : by?.name === artist.name);
    const seed = rotation.find((t) => t.source !== 'local' && theirs(t.artists?.[0]));
    return seed ? [{ type: 'radio', id: seed.id, title: tr('{name} Radio', { name: artist.name }), thumb: seed.thumb, subtitle: tr('{name} and similar artists', { name: artist.name }) }] : [];
  });
}

// ---- what the page consists of, which the listener can arrange

const PARTS = {
  shortcuts: tr('Shortcuts'), begun: tr('Continue listening'), stations: tr('Stations for you'), repeat: tr('On repeat'),
  recent: tr('Played recently'), episodes: tr('New episodes'), catalogue: tr('From YouTube Music'),
};
const arrangement = () => arranged(store.settings.home, Object.keys(PARTS));

function arrangeSheet(button) {
  const rows = h('div.arranged');
  const videos = switchLine(tr('Music videos'), (on) => { store.set('homeVideos', on); refresh(); });
  const reset = h('button.quiet', { type: 'button', onclick: () => { store.set('home', []); store.set('homeVideos', true); fill(); } }, tr('Reset'));
  const refresh = () => {
    videos.show(store.settings.homeVideos);
    reset.disabled = !store.settings.home.length && store.settings.homeVideos;
  };
  const save = () => {
    const all = [...rows.children].map((row) => [row.dataset.part, row.lastChild.getAttribute('aria-checked') === 'true']);
    store.set('home', notedDown(all, Object.keys(PARTS)));
    refresh();
  };
  // The others make room for the row that is moved, which keeps the keyboard this way.
  const move = (row, to) => {
    const at = () => [...rows.children].indexOf(row);
    while (at() < to && row.nextSibling) rows.insertBefore(row.nextSibling, row);
    while (at() > to && row.previousSibling) row.after(row.previousSibling);
  };
  const hold = (press, row) => {
    if (press.button !== 0) return;
    press.preventDefault();
    const held = new AbortController();
    const { signal } = held;
    row.classList.add('held');
    addEventListener('pointermove', (event) => {
      const { top, height } = rows.getBoundingClientRect();
      const { length } = rows.children;
      move(row, Math.max(0, Math.min(length - 1, Math.floor((event.clientY - top) / height * length))));
    }, { signal });
    for (const end of ['pointerup', 'pointercancel']) addEventListener(end, () => { held.abort(); row.classList.remove('held'); save(); }, { signal });
  };
  const rowOf = ([id, shown]) => {
    const line = switchLine(PARTS[id], (on) => { line.show(on); save(); });
    line.show(shown);
    const grip = iconButton(tr('Move {name}', { name: PARTS[id] }), 'grip-vertical', () => {}, {
      size: 16, onpointerdown: (event) => hold(event, row),
      onkeydown: (event) => {
        const by = { ArrowUp: -1, ArrowDown: 1 }[event.key];
        if (!by) return;
        event.preventDefault();
        move(row, [...rows.children].indexOf(row) + by);
        save();
      },
    });
    const row = h('div.arranged-row', { data: { part: id } }, grip, line);
    return row;
  };
  const fill = () => { refill(rows, arrangement().map(rowOf)); refresh(); };
  fill();
  openSheet(tr('Arrange this page'), button, { end: true }, h('h3', tr('This page shows')), rows, h('hr'), videos, reset);
}

// ---- what YouTube Music has for its start page

// Its shelves have no end: more of them come when somebody gets near it. `ask(next)` gives { sections, next }. The first lot
// goes into `first`, everything else into `rest`.
function unending(page, signal, ask, first, rest = first) {
  const end = h('div.end');
  const found = [];
  let drawing;
  let next;
  let busy = false;
  let again = () => {};
  const draw = (from = 0) => {
    if (!from) { drawing?.abort(); drawing = new AbortController(); refill(first); refill(rest); }
    const until = AbortSignal.any([signal, drawing.signal]);
    found.slice(from).forEach((sections, i) => put(from + i ? rest : first, shelves(store.settings.homeVideos ? sections : withoutVideos(sections), until)));
  };
  const load = async () => {
    if (busy || next === null) return;
    busy = true;
    refill(end, outlines('shelf'));
    try {
      const part = await ask(next);
      if (signal.aborted) return;
      next = part.next || null;
      found.push(part.sections);
      draw(found.length - 1);
      refill(end);
      busy = false;
      again();
    } catch (problem) { // now it waits until somebody asks for another try
      if (!signal.aborted) refill(end, page.problem(problem, () => { busy = false; load(); }));
    }
  };
  return {
    end, load,
    start() { again = whenNear(end, page.element, signal, load); },
    look: () => again(),
    refresh() { draw(); again(); },
  };
}

// A button for each of its moods, one of which can be on. `turned(mood)` is told which, or null.
class MoodChips {
  constructor(turned) {
    this.row = h('div.chips.mood-chips');
    this.element = sideways(this.row, { arrows: true });
    this.turned = turned;
    this.on = null;
    this.draw();
  }

  // As long as nobody knows them, there is only the room for them.
  draw() {
    const { moods } = store;
    refill(this.row, moods.length ? moods.map((mood) => h('button.chip', { type: 'button', onclick: () => this.turn(mood.title === this.on ? null : mood) }, mood.title)) : several(9, () => h('i.chip')));
    this.mark();
  }

  mark() { store.moods.forEach(({ title }, i) => this.row.children[i].setAttribute('aria-pressed', title === this.on)); }

  turn(mood) {
    this.on = mood?.title ?? null;
    this.mark();
    this.turned(mood);
  }

  learn(moods) {
    const known = store.moods.map(({ title }) => title).join();
    store.moods = moods;
    if (moods.map(({ title }) => title).join() !== known) this.draw();
  }
}

VIEWS.home = async (page) => {
  const { signal } = page;
  const hello = h('h1');
  const parts = Object.fromEntries(Object.keys(PARTS).map((id) => [id, h('div', { data: { part: id }, hidden: true })]));
  const box = h('div');
  const rest = h('div'); // only the beginning of the catalogue stands among the other parts
  const arrange = iconButton(tr('Arrange this page'), 'sliders-horizontal', () => arrangeSheet(arrange), { aria: { haspopup: 'dialog' } });
  let looked = null;
  const catalogue = unending(page, signal, async (next) => {
    const part = await api.home(next).catch((problem) => { chips.element.hidden = !store.moods.length; throw problem; });
    await looked;
    if (part.moods?.length) { chips.learn(part.moods); chips.element.hidden = parts.catalogue.hidden; }
    return part;
  }, parts.catalogue, rest);

  // What there is for a mood takes the place of everything else, until the same button is pressed again.
  const usual = h('div', box, rest, catalogue.end);
  const instead = h('div');
  let ofMood = null;
  const chips = new MoodChips((mood) => {
    const until = page.anew('mood');
    const first = h('div');
    ofMood = mood && unending(page, until, (next) => api.home(next, mood.params), first);
    usual.hidden = !!mood;
    arrange.style.visibility = mood ? 'hidden' : ''; // it keeps its room, so that the moods stay where they are
    refill(instead, mood && [first, ofMood.end]);
    ofMood?.start();
  });
  page.again = () => { if (chips.on) chips.turn(null); page.element.scrollTop = 0; };
  page.show(h('header.simple-head', hello, arrange), chips.element, usual, instead);

  // Whether a part is shown now that wasn't before.
  const lay = () => {
    let more = false;
    arrangement().forEach(([id, on], i) => {
      const part = parts[id];
      more ||= on && part.hidden;
      part.hidden = !on;
      if (box.children[i] !== part) box.insertBefore(part, box.children[i] || null);
    });
    chips.element.hidden = rest.hidden = catalogue.end.hidden = parts.catalogue.hidden;
    return more;
  };

  let known;
  const personal = async () => {
    const you = await api.forYou();
    const recent = you.recent.map((c) => (c.mine ? store.playlists.find((p) => p.id === c.id) : asNow(c))).filter(Boolean);
    const own = [...recent, store.liked.size && LIKED].filter((item, i, all) => item && all.findIndex((other) => other.id === item.id) === i);
    const shown = Object.keys(PARTS).filter((id) => !parts[id].hidden);
    const now = JSON.stringify([you, own, shown]);
    hello.textContent = greeting(new Date().getHours());
    if (signal.aborted || now === known) return;
    known = now;
    const drawing = page.anew('mine');
    const others = [IMPORT, LOCAL, LIKED, LISTENING].filter((item) => !own.some((other) => other.id === item.id));
    const repeats = you.rotation.filter((t) => t.count > 1);
    const fill = (id, shelf) => refill(parts[id], shown.includes(id) && shelves([{ title: PARTS[id], ...shelf }], drawing));
    refill(parts.shortcuts, shown.includes('shortcuts') && quicks(page, own, others, drawing));
    fill('begun', { items: you.unfinished, layout: 'tracks', place: { name: 'podcasts' } });
    fill('stations', { items: stations(you) });
    fill('repeat', { items: repeats.length > 3 ? repeats : [], layout: 'tracks', place: { name: 'history', id: 'top' } });
    fill('recent', { items: you.songs, layout: 'tracks', place: { name: 'history' } });
  };

  let latest;
  const lookForEpisodes = async () => {
    if (parts.episodes.hidden) return;
    const episodes = await newEpisodes();
    const now = episodes.map((episode) => episode.id).join();
    if (signal.aborted || now === latest) return;
    latest = now;
    refill(parts.episodes, shelves([{ title: PARTS.episodes, items: episodes, layout: 'tracks', place: { name: 'podcasts' } }], page.anew('episodes')));
  };

  store.addEventListener('setting', ({ detail: key }) => {
    if (key === 'homeVideos') { catalogue.refresh(); ofMood?.refresh(); }
    if (key === 'home' && lay()) { page.fresh(); catalogue.look(); }
  }, { signal });
  page.fresh = () => { personal().catch(() => {}); lookForEpisodes(); };
  lay();
  await personal();
  // New episodes usually stand above the catalogue, which waits for them a moment, so that nothing moves once it is there.
  looked = Promise.race([lookForEpisodes(), pause(NEWS_MAY_TAKE)]);
  catalogue.start();
  if (!store.moods.length && !parts.catalogue.hidden) catalogue.load();
};
