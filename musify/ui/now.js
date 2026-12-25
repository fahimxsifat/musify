// SPDX-License-Identifier: MIT
// What is playing: the panel on the right, the list of what comes next, and the large view.

// What the songs come from, and the way there. A station has no page of its own.
const placeOf = (context) => (context.type === 'radio' ? h('b', { dir: 'auto' }, context.title)
  : h('button.link', { type: 'button', dir: 'auto', onclick: () => open(context) }, context.title));

// ---- what comes next

class UpNext {
  constructor() {
    this.lines = [];
    this.key = null;
    this.lookingBack = false; // whether the songs that played before are listed too
    this.selection = new Selection();
    this.back = iconButton('', 'history', () => this.lookBack(!this.lookingBack), { size: 18 });
    this.save = iconButton(tr('Save as a playlist'), 'list-plus', () => newPlaylist([player.track, ...player.queue.upcoming.map((entry) => entry.track)]), { size: 18 });
    this.tools = [this.back, this.save];
    this.element = h('div.up-next.scroll');
    this.rows = new Rows({ scroller: this.element, signal: new AbortController().signal, build: (i) => this.build(i), dress: (row, i) => this.dress(row, i), above: ROW, nearest: (i) => this.songAt(i) });
    this.mark = h('div.insert-line', { hidden: true });
    this.nothing = h('p.quiet-text', tr('What comes next will be listed here.'));
    this.element.append(h('div.rows-frame', { role: 'grid', aria: { label: TABS.queue, multiselectable: true } }, this.rows.element, this.mark), this.nothing);
    store.addEventListener('player', () => this.refresh());
    store.addEventListener('panel', () => this.rows.draw());
    this.listen();
    this.refresh();
  }

  refresh() {
    const { queue, context } = player;
    const past = queue.past;
    this.lookingBack &&= past.length > 0;
    this.back.hidden = !past.length;
    this.back.setAttribute('aria-pressed', this.lookingBack);
    redraw(this.back, this.lookingBack ? tr('Hide what played before') : tr('Show what played before'), 'history', 18);
    this.past = this.lookingBack ? past : [];
    const lines = this.lookingBack ? [{ heading: 'past' }, ...past] : [];
    this.ahead = lines.length; // where the list of what comes next begins
    let from = null;
    for (const entry of queue.upcoming) {
      if (entry.from !== from) { from = entry.from; lines.push({ heading: from, of: entry.track }); }
      lines.push(entry);
    }
    this.nothing.hidden = lines.length > 0;
    this.save.hidden = lines.length === this.ahead;
    const key = [context?.id, context?.title, ...lines.map((line) => line.uid || line.heading)].join();
    if (key === this.key) return;
    this.key = key;
    const [before, after] = [this.lines, lines].map((all) => all.map((line) => line.uid ?? null));
    this.lines = lines;
    this.selection.follow(before, after);
    this.rows.follow(before, after);
  }

  // The line of a song that is nearest to `i`; `way` is where to look first, as headings are lines too.
  songAt(i, way = 1) {
    for (const step of [way, -way]) for (let at = Math.min(i, this.lines.length - 1); this.lines[at]; at += step) if (this.lines[at].uid) return at;
    return null;
  }

  // The last few of them come into view.
  lookBack(on) {
    this.lookingBack = on;
    this.refresh();
    this.element.scrollTop = Math.max(0, this.ahead - 3) * ROW;
  }

  // `track` is the first one below it.
  heading(from, track) {
    const { context } = player;
    if (from === 'past') return h('div.queue-heading', h('h3', tr('Played before')));
    if (from === 'queue') {
      return h('div.queue-heading', h('h3', tr('Next in the queue')), h('button.link', { type: 'button', onclick: () => player.arrange('clearQueued') }, tr('Clear')));
    }
    if (from === 'radio' || !context) return h('div.queue-heading', h('h3', from !== 'radio' ? tr('Next') : isEpisode(track) ? tr('Newer episodes') : tr('Songs like these')));
    return h('div.queue-heading', h('h3.whence', trWith('Next from {place}', { place: placeOf(context) })));
  }

  build(i) {
    const line = this.lines[i];
    if (line.heading) return this.heading(line.heading, line.of);
    const { track, uid } = line;
    const { title } = track;
    const past = this.past.includes(line);
    const row = h('div.queue-row', { class: past ? 'past' : '', role: 'row', data: { id: track.id } },
      h('button.queue-cover', { type: 'button', tabIndex: -1, title: tr('Play {title}', { title }), aria: { label: tr('Play {title}', { title }) }, onclick: () => player.jump(uid) }, cover(track, 40), icon('play', 16)),
      h('div.lines', h('div.title', track.title), h('div.under', { dir: null }, people(track.artists, { tabIndex: -1 }))),
      h('div.queue-end', h('span.length', clock(track.duration)), !past && iconButton(tr('Remove {title} from the queue', { title }), 'x', () => this.remove([line]), { size: 16, tabIndex: -1 })));
    for (const cell of row.children) cell.setAttribute('role', 'gridcell');
    return row;
  }

  dress(row, i) {
    if (!this.lines[i].uid) return;
    row.ariaSelected = this.selection.has(i);
    row.classList.toggle('selected', this.selection.has(i));
  }

  // ---- doing something with the chosen songs

  get chosen() { return this.selection.list().map((i) => this.lines[i]).filter((line) => line.uid); }
  toCome(entries) { return entries.filter((entry) => !this.past.includes(entry)); }

  remove(entries) {
    const uids = entries.map((entry) => entry.uid);
    const { upcoming } = player.queue;
    if (!uids.length || !player.arrange('remove', uids) || uids.length === 1) return;
    toast(plural(uids.length, 'Removed {n} song', 'Removed {n} songs'), party.role === 'guest' ? {} : { action: tr('Undo'), run: () => player.arrange('putBack', upcoming, uids) });
  }

  // Songs that are still to come only change their place when they are queued.
  menu() {
    const { chosen } = this;
    const ahead = this.toCome(chosen);
    const queue = (tracks, next) => { if (queueSongs(tracks, next) && ahead.length) player.arrange('remove', ahead.map((entry) => entry.uid)); };
    return songMenu(chosen.map((entry) => entry.track), [ahead.length > 0 && { name: tr('Remove from the queue'), icon: 'x', run: () => this.remove(ahead) }], queue);
  }

  // ---- mouse and keyboard

  listen() {
    const { element } = this.rows;
    let finger = false;
    // Which line of a song an event is about; buttons and links do their own thing.
    const songOf = (event, anywhere = false) => { const i = this.rows.indexOf(event.target); return i === null || !this.lines[i].uid || (!anywhere && onControl(event)) ? null : i; };
    const touch = (i) => { this.selection.touch(i); this.rows.refresh(); };
    element.addEventListener('pointerdown', (event) => {
      finger = event.pointerType === 'touch';
      const i = songOf(event);
      if (i === null) return;
      mayDrag(event, () => {
        touch(i);
        const { chosen } = this;
        const tracks = chosen.map((entry) => entry.track);
        return { tracks, label: tracks.length === 1 ? tracks[0].title : count(tracks.length, 'song'), from: this, uids: chosen.map((entry) => entry.uid), past: this.toCome(chosen).length < chosen.length };
      });
    });
    element.addEventListener('click', (event) => {
      const i = songOf(event);
      if (i === null) return;
      if (finger) { player.jump(this.lines[i].uid); return; }
      this.selection.click(i, { ctrl: event.ctrlKey, shift: event.shiftKey });
      this.rows.refresh();
      this.rows.focus(i);
    });
    element.addEventListener('dblclick', (event) => { const i = songOf(event); if (i !== null) player.jump(this.lines[i].uid); });
    element.addEventListener('contextmenu', (event) => {
      const i = songOf(event, true);
      if (i === null) return;
      event.preventDefault();
      touch(i);
      openMenu(this.menu(), event);
    });
    element.addEventListener('keydown', (event) => this.pressed(event));
    const moves = (load) => load.from === this && !load.past; // everything else is put into the queue
    landings.set(this.element, {
      over: (load, event) => {
        this.mark.hidden = !moves(load) || !this.lines.length;
        this.mark.style.transform = `translateY(${Math.max(this.ahead + 1, this.rows.gapAt(event)) * ROW}px)`;
        this.element.classList.toggle('landing', !moves(load));
        return true;
      },
      leave: () => { this.mark.hidden = true; this.element.classList.remove('landing'); },
      drop: (load, event) => {
        if (!moves(load)) { queueSongs(load.tracks); return; }
        const { uids } = load;
        const before = this.lines.slice(this.rows.gapAt(event)).find((line) => line.uid && !uids.includes(line.uid));
        player.arrange('move', uids, before?.uid ?? null);
      },
    });
  }

  pressed(event) {
    const i = this.rows.indexOf(event.target);
    if (i === null || !this.lines[i].uid || onControl(event)) return;
    const to = rowFor(event, i, this.lines.length, this.rows.inView);
    if (to !== null) {
      const next = this.songAt(to, to < i ? -1 : 1);
      this.selection.click(next, { shift: event.shiftKey });
      this.rows.focus(next);
    } else if (event.key === 'Enter') player.jump(this.lines[i].uid);
    else if (event.key === 'a' && event.ctrlKey) this.selection.all(this.lines.length);
    else if (event.key === 'Escape' && this.selection.list().length) this.selection.clear();
    else if (event.key === 'Delete') { this.selection.touch(i); this.remove(this.toCome(this.chosen)); }
    else if (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)) { this.selection.touch(i); openMenu(this.menu(), event.target); }
    else return;
    event.preventDefault();
    event.stopPropagation();
    this.rows.refresh();
  }
}

// ---- things the listener should know about the player

const CUT_SHORT = tr("YouTube keeps stopping songs after the first minute. It does this when it doesn't trust the network you're on, often with a VPN, a proxy or a shared connection.");

// In words, with a `picture` and what can be done about it: `name` on a button, and `run`.
function playerNews() {
  const { trouble, track } = player;
  const here = { picture: 'cast', name: tr('Play here'), run: () => { casting.leave(); player.play(); } };
  if (trouble === 'cut short') return { text: CUT_SHORT, picture: 'triangle-alert', name: tr('Try again'), run: () => player.play() };
  if (trouble === 'away') return { text: player.why, picture: 'server-off', name: tr('Connect'), run: () => desk.connectSong(player.track.id).catch(complain) };
  if (trouble === 'taken') return { text: tr('Something else is playing on {tv} now.', { tv: casting.name }), ...here };
  if (trouble === 'only here') return { text: tr("Your own files can't play in the TV's YouTube app."), ...here };
  if (casting.missing) return { text: tr('Looking for {tv}…', { tv: casting.name }) };
  if (player.maybeAdvert && player.playing) {
    const text = isEpisode(track) ? tr('YouTube is playing an ad. Your episode follows.') : tr('YouTube is playing an ad. Your song follows.');
    return { text, ...(player.canSkipAdvert && { name: tr('Skip'), run: () => player.engines.screen.skipAdvert() }) };
  }
  const text = party.lead?.file && party.role === 'guest' && partyNews();
  return text ? { text } : null;
}

// They stand in the panel and in the large view. Without those, `#floating` shows them.
function notices() {
  const box = h('div.notices', { role: 'status' });
  let shown;
  const refresh = () => {
    const news = playerNews();
    const key = JSON.stringify(news);
    if (key === shown) return;
    shown = key;
    const { text, picture = 'info', name, run } = news || {};
    refill(box, news && h('div.notice', { class: name ? 'trouble' : '' }, icon(picture, 18),
      name ? h('div', h('span', text), h('button.pill', { type: 'button', onclick: run }, name)) : h('span', text)));
    document.body.classList.toggle('telling', !!news);
    stage.lay(); // a notice may have pushed the player aside
    placeMessages();
  };
  for (const news of ['player', 'party', 'casting']) store.addEventListener(news, refresh);
  return box;
}

// The title and the artists, and what can be done with the song.
function songDetails() {
  const like = heart(() => player.track, { size: 22 });
  const box = h('div.now-song', songWords(), like, songDots());
  withMenu(box, () => (player.track ? songMenu([player.track]) : []));
  const refresh = () => { box.classList.toggle('nothing', !player.track); like.refresh(); };
  for (const news of ['player', 'liked']) store.addEventListener(news, refresh);
  refresh();
  return box;
}

// What the songs come from: "Playing from Road trip", with the way there.
function comesFrom() {
  const box = h('span.now-from.whence', tr('Now playing'));
  let shown;
  store.addEventListener('player', () => {
    const { context } = player;
    const key = context && `${context.id} ${context.title}`;
    if (key === shown) return;
    shown = key;
    refill(box, context ? trWith('Playing from {place}', { place: placeOf(context) }) : tr('Now playing'));
  });
  return box;
}

// Where YouTube's player goes, with the cover for when it isn't needed.
function stageSlot(size) {
  const slot = h('div.stage-slot');
  const chip = onTvChip();
  let shown;
  const refresh = () => {
    const { track } = player;
    if (shown === track?.id) return;
    shown = track?.id;
    refill(slot, cover(track || { type: 'track' }, size), chip);
  };
  store.addEventListener('player', refresh);
  refresh();
  return slot;
}

// The tabs: their names, what can be done with the open one, and what they show. Where a song has its lyrics, an episode
// has what is written about it.
const TABS = { queue: tr('Up next'), lyrics: tr('Lyrics'), sound: tr('Sound') };

class Sides {
  constructor(choose, lyricsInView) {
    this.bodies = { queue: new UpNext(), lyrics: new Lyrics(lyricsInView), sound: new Tuning() };
    this.names = tabs(TABS, 'queue', choose);
    this.tools = Object.values(this.bodies).map((body) => h('div.tools', body.tools));
    this.elements = Object.values(this.bodies).map((body) => body.element);
    const second = this.names.querySelector('[data-key=lyrics]');
    store.addEventListener('player', () => {
      const name = isEpisode(player.track) ? tr('About') : TABS.lyrics;
      if (second.textContent !== name) second.textContent = name;
    });
  }

  show(tab) {
    this.names.choose(tab);
    Object.keys(TABS).forEach((key, i) => { this.tools[i].hidden = this.elements[i].hidden = key !== tab; });
    this.bodies[tab].shown?.();
  }
}

// ---- the panel on the right

const NARROW = 980; // pixels; below this there is no room for the panel, as in style.css

const now = {
  shown: true, // as chosen; without a song there is nothing to show
  tab: 'queue',
  playing: false,
  get open() { return now.shown && now.playing; },
  get inView() { return now.open && innerWidth >= NARROW; },
  isAt: (tab) => (large.shown ? large.tab === tab : now.inView && now.tab === tab),

  build() {
    now.shown = store.settings.panel;
    now.sides = new Sides((tab) => now.toggle(tab, true), () => now.open && now.tab === 'lyrics' && !large.shown);
    now.floating = h('div', { id: 'floating' }, notices(), stageSlot(356));
    now.element = h('aside', { id: 'now', aria: { label: tr('Now playing') } },
      h('header', comesFrom(), captionButton(18), versionButton(18), iconButton(tr('Hide this panel'), 'x', () => now.show(false), { size: 18 })),
      stageSlot(356), songDetails(), notices(), h('div.now-tabs', now.sides.names, now.sides.tools), now.sides.elements);
    store.addEventListener('player', () => {
      if (now.playing === !!player.track) return;
      now.playing = !!player.track;
      now.refresh();
    });
    now.refresh();
    return now.element;
  },

  refresh() {
    now.sides.show(now.tab);
    document.body.classList.toggle('with-panel', now.open);
    stage.lay();
    store.tell('panel');
  },

  show(on) {
    now.shown = on;
    store.set('panel', on);
    now.refresh();
  },

  // The buttons in the bar: open the panel at this tab, or close it when it is there already.
  toggle(tab, stay = false) {
    if (large.shown && large.tab === tab && !stay) { large.toggle(false); return; }
    if (large.shown || innerWidth < NARROW) { large.choose(tab); large.toggle(true); return; }
    if (now.shown && now.tab === tab && !stay) { now.show(false); return; }
    now.tab = tab;
    now.show(true);
  },
};

// ---- the song brings its colour

// A quiet version of the cover's colour washes the panel. In the large view the whole window has it.
const ambience = {
  of: null, // which picture, in which theme
  colour: '',
  ground: '', // what the title bar was told

  async refresh() {
    const url = player.track?.thumb;
    const of = `${url} ${isDark()}`;
    if (of !== ambience.of) {
      ambience.of = of;
      const colour = url && await colourOf(url).catch(() => null);
      if (of !== ambience.of) return; // another song came in between
      const soft = colour && softened(colour, isDark());
      ambience.colour = soft ? `rgb(${soft})` : '';
      document.body.style.setProperty('--song', ambience.colour);
    }
    const ground = large.shown ? ambience.colour : '';
    if (ground === ambience.ground) return;
    ambience.ground = ground;
    desk.ground(ground);
  },
};

// ---- the large view, in the window or on the whole screen

const large = {
  shown: false,
  full: false, // the window has all of the screen
  tab: 'lyrics',

  build() {
    large.sides = new Sides((tab) => large.choose(tab), () => large.shown && large.tab === 'lyrics');
    large.screen = iconButton(tr('Full screen'), 'maximize', () => desk.fullScreen(!large.full), { size: 18 });
    large.screen.classList.add('screen');
    large.element = h('section', { id: 'large', aria: { label: tr('Large view') } },
      h('div.large-left', stageSlot(800), songDetails(), notices()),
      h('div.large-right', h('header', large.sides.names, h('div.large-tools', large.sides.tools, captionButton(18), versionButton(18), large.screen,
        iconButton(tr('Close the large view'), 'minimize-2', () => large.toggle(false), { size: 18 }))),
        large.sides.elements));
    for (const news of ['player', 'panel', 'theme']) store.addEventListener(news, ambience.refresh);
    large.refresh();
    return large.element;
  },

  refresh() {
    large.sides.show(large.tab);
    redraw(large.screen, large.full ? tr('Leave full screen') : tr('Full screen'), large.full ? 'minimize' : 'maximize', 18);
    document.body.classList.toggle('large', large.shown);
    document.body.classList.toggle('full', large.full);
    stage.lay();
    store.tell('panel');
  },

  choose(tab) { large.tab = tab; large.refresh(); },

  toggle(on = !large.shown) {
    if (on === large.shown || (on && !player.track)) return;
    large.shown = on;
    desk.large(on);
    large.refresh();
  },

  // The whole screen is for the large view. It goes with it, unless it was open before.
  fill(on) {
    if (on === large.full) return;
    large.full = on;
    if (on) {
      large.before = large.shown;
      large.toggle(true);
    } else if (!large.before) large.toggle(false);
    large.refresh();
  },
};
