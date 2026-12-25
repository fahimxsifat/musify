// SPDX-License-Identifier: MIT
// Lists of songs. Only the rows on screen exist, so a playlist of thousands stays quick.

const ROW = 56; // pixels, as in style.css

// Keeps the rows in view built. `build(i)` makes a row, `dress(row, i)` brings it up to date.
class Rows {
  // `above` is how much of what is in view something else covers. `nearest(i)` is the row that the keyboard can go to next to `i`.
  constructor({ scroller, signal, build, dress = () => {}, height = ROW, above = 0, nearest = (i) => i }) {
    Object.assign(this, { scroller, build, dress, height, above, nearest });
    this.element = h('div.rows', { style: { '--above': `${above}px` } });
    this.count = 0;
    this.active = null; // the row that the keyboard was in last
    this.built = new Map();
    this.element.addEventListener('focusin', (event) => {
      const i = this.indexOf(event.target);
      if (this.nearest(i) === i) this.active = i;
      this.draw();
    });
    const draw = () => this.draw();
    scroller.addEventListener('scroll', draw, { signal, passive: true });
    const sizes = new ResizeObserver(draw);
    sizes.observe(scroller);
    signal.addEventListener('abort', () => sizes.disconnect());
  }

  // The list changed; `before` and `after` are what its rows are called. The keyboard stays with the same row, or if that is
  // gone, with the one in its place.
  follow(before, after) {
    const { active } = this;
    const at = active === null ? -1 : after.indexOf(before[active] ?? {});
    this.set(after.length, at >= 0 ? at : active === null ? null : this.nearest(active));
  }

  // Starts over with `count` rows. `active` is the one that the keyboard was in last.
  set(count, active = this.active) {
    const held = this.element.contains(document.activeElement);
    this.count = count;
    this.active = active === null ? null : active < count ? active : held && count ? count - 1 : null;
    this.element.style.height = `${count * this.height}px`;
    for (const row of this.built.values()) row.remove();
    this.built.clear();
    this.draw();
    if (held) this.built.get(this.active)?.focus({ preventScroll: true });
  }

  draw() {
    if (!this.element.isConnected) return;
    const view = this.scroller.getBoundingClientRect();
    const top = this.element.getBoundingClientRect().top - view.top;
    const [first, last] = visibleRows({ scroll: 0, height: view.height, top, row: this.height, count: this.count });
    const wanted = new Set(Array.from({ length: last - first }, (_, i) => first + i));
    // Tab leads to one row of the list, and the arrows go on from there. That one stays built wherever it is.
    const stop = this.count ? this.nearest(this.active ?? 0) : null;
    for (const i of [this.active, stop]) if (i !== null) wanted.add(i);
    for (const [i, row] of this.built) if (!wanted.has(i)) { row.remove(); this.built.delete(i); }
    let next = null;
    for (const i of [...wanted].sort((a, b) => b - a)) {
      let row = this.built.get(i);
      if (!row) {
        row = this.build(i);
        row.dataset.i = i;
        row.style.transform = `translateY(${i * this.height}px)`;
        this.dress(row, i);
        this.built.set(i, row);
      }
      if (this.nearest(i) === i) row.tabIndex = i === stop ? 0 : -1;
      if (row.parentNode !== this.element || row.nextSibling !== next) this.element.insertBefore(row, next);
      next = row;
    }
  }

  refresh() { for (const [i, row] of this.built) this.dress(row, i); }

  get inView() { return Math.max(1, Math.floor(this.scroller.clientHeight / this.height) - 3); }

  indexOf(node) {
    const row = node.closest?.('[data-i]');
    return row && this.element.contains(row) ? Number(row.dataset.i) : null;
  }

  // Which gap between rows is nearest to a pointer: 0 is above the first row.
  gapAt(event) {
    return Math.max(0, Math.min(this.count, Math.round((event.clientY - this.element.getBoundingClientRect().top) / this.height)));
  }

  focus(i) {
    this.active = i;
    this.draw();
    const row = this.built.get(i);
    const [box, view] = [row.getBoundingClientRect(), this.scroller.getBoundingClientRect()];
    if (box.top < view.top + this.above) this.scroller.scrollTop -= view.top + this.above - box.top;
    else if (box.bottom > view.bottom - 8) this.scroller.scrollTop += box.bottom - view.bottom + 8;
    row.focus({ preventScroll: true });
  }
}

const COLUMN_NAMES = { number: '#', title: tr('Title'), artist: tr('Artist'), album: tr('Album'), plays: tr('Plays'), added: tr('Added'), played: tr('Played'), length: tr('Length') };
const SORTS = { title: 'title', album: 'album', added: 'added', length: 'duration', plays: 'plays' }; // what the columns are sorted by
const SORT_THEM = { title: tr('Sort by title'), album: tr('Sort by album'), added: tr('Sort by date added'), length: tr('Sort by length'), plays: tr('Sort by plays') };
const SONG_ORDERS = { title: tr('Title'), artist: tr('Artist'), album: tr('Album'), added: tr('Date added'), duration: tr('Length'), plays: tr('Most played') };
const MOST_FIRST = ['added', 'plays'];

class SongList {
  // `context()` says what is being played from; `own` is the id of a playlist that can be changed.
  // `usual` is how the list is ordered by itself: one of SONG_ORDERS, or the name of an order that only this list has.
  // Lists that have one can be sorted, and what was chosen is remembered.
  constructor({ scroller, signal, columns, context, own = null, covers = true, removable = null, usual = null }) {
    Object.assign(this, { scroller, context, own, covers, removable, usual });
    this.all = [];
    this.shown = [];
    this.usualColumns = columns;
    this.counts = null; // how often songs were played, once somebody wants to know
    const kept = usual && store.settings.sorts[context().id]?.match(/^(-?)(.+)$/);
    this.sort = kept && SONG_ORDERS[kept[2]] ? { key: kept[2], descending: !!kept[1] } : { key: null, descending: false };
    this.filter = '';
    this.selection = new Selection();
    this.rows = new Rows({ scroller, signal, build: (i) => this.build(i), dress: (row, i) => this.dress(row, i), above: 100 });
    this.line = h('div.insert-line', { hidden: true });
    this.rows.element.setAttribute('role', 'rowgroup');
    this.names = h('div.columns', { role: 'row', aria: { rowindex: 1 } });
    this.element = h('section.songs', { role: 'grid', aria: { label: tr('Songs'), multiselectable: true } }, this.names, h('div.rows-frame', this.rows.element, this.line));
    this.sorter = usual && iconButton(tr('Sort'), 'arrow-down-up', () => openMenu(this.orders(), this.sorter, { end: true }), { aria: { haspopup: 'menu' } });
    this.showColumns();
    this.listen(signal);
  }

  // Sorted by how often they were played, that is said in place of the date.
  showColumns() {
    const counted = this.sort.key === 'plays';
    const before = this.columns || [];
    this.columns = !counted ? this.usualColumns : this.usualColumns.includes('added') ? this.usualColumns.map((name) => (name === 'added' ? 'plays' : name))
      : [...this.usualColumns.slice(0, -1), 'plays', 'length'];
    if (before.join() !== this.columns.join()) {
      refill(this.names, this.columns.map((name) => this.columnName(name)));
      before.forEach((name) => this.element.classList.remove(`with-${name}`));
      this.element.classList.add(...this.columns.map((name) => `with-${name}`));
      if (this.usual) this.element.classList.toggle('most', counted);
    }
    this.columns.forEach((name, i) => { this.names.children[i].ariaSort = this.sort.key && SORTS[name] === this.sort.key ? (this.sort.descending ? 'descending' : 'ascending') : null; });
    this.sorter?.classList.toggle('on', !!this.sort.key);
  }

  columnName(name) {
    const about = { class: `c-${name}`, role: 'columnheader', aria: { label: name === 'number' ? tr('Number') : COLUMN_NAMES[name] } };
    if (!this.usual || !SORTS[name]) return h('div', about, name === 'length' ? icon('clock', 16) : COLUMN_NAMES[name]);
    return h('button', { ...about, type: 'button', title: SORT_THEM[name], onclick: () => this.sortBy(name) },
      name === 'length' ? icon('clock', 16) : COLUMN_NAMES[name], h('span.sort-mark', icon('chevron-down', 14)));
  }

  // ---- what is in it

  set(tracks) {
    this.all = tracks;
    this.element.classList.toggle('without-lengths', !tracks.some(({ duration }) => duration)); // YouTube Music doesn't always say it
    this.arrange();
  }

  add(tracks) { this.set([...this.all, ...tracks]); }

  arrange() {
    if (this.sort.key === 'plays' && !this.counts) { this.countPlays(); return; }
    const before = this.shown;
    this.shown = filterTracks(this.sorted, this.filter);
    // Songs stay chosen when others come, or when the list is sorted. A song that is in there twice isn't told apart by its id.
    const ids = [before, this.shown].map((tracks) => tracks.map((track) => track.entry ?? track.id));
    const [were, are] = ids.every((all) => new Set(all).size === all.length) ? ids : [before, this.shown];
    this.selection.follow(were, are);
    this.rows.follow(were, are);
    this.element.ariaRowCount = this.shown.length + 1; // the names of the columns are a row too
  }

  async countPlays() {
    this.counts = await api.playCounts().catch(() => ({}));
    this.arrange();
  }

  get sorted() {
    const { key, descending } = this.sort;
    const times = (track) => this.counts?.[songId(track)] || 0;
    const all = key === 'plays' ? this.all.map((track) => ({ ...track, count: times(track), plays: times(track) ? String(times(track)) : '' })) : this.all;
    return sortTracks(all, key, descending);
  }

  // How it is sorted now, also if that is how it always is.
  get order() {
    if (this.sort.key) return this.sort;
    return SONG_ORDERS[this.usual] ? { key: this.usual, descending: MOST_FIRST.includes(this.usual) } : { key: null, descending: false };
  }

  // The name of a column turns the order around, and then goes back to how the list was.
  sortBy(name) {
    const key = SORTS[name], { order } = this;
    if (order.key !== key) this.sortAs(key);
    else if (order.descending === MOST_FIRST.includes(key)) this.sortAs(key, !order.descending);
    else this.sortAs(null);
  }

  sortAs(key, descending = MOST_FIRST.includes(key)) {
    if (key === this.usual && descending === MOST_FIRST.includes(key)) key = null;
    this.sort = { key, descending: !!key && descending };
    const { id } = this.context();
    const { [id]: before, ...others } = store.settings.sorts;
    store.set('sorts', key ? { ...others, [id]: `${descending ? '-' : ''}${key}` } : others);
    this.counts = null; // they may have changed
    this.showColumns();
    this.arrange();
  }

  orders() {
    const { key, descending } = this.order;
    const names = Object.entries(SONG_ORDERS).filter(([one]) => one !== 'added' || this.usualColumns.includes('added'));
    return [
      !SONG_ORDERS[this.usual] && { name: this.usual, checked: !key, run: () => this.sortAs(null) },
      ...names.map(([one, name]) => ({ name, checked: one === key, run: () => this.sortAs(one) })),
      LINE, key && { name: tr('Reverse order'), checked: descending !== MOST_FIRST.includes(key), run: () => this.sortAs(key, !descending) },
    ];
  }

  search(text) {
    this.filter = text;
    this.arrange();
  }

  get inOrder() { return !this.sort.key && !this.filter; }

  // ---- rows

  build(i) {
    const track = this.shown[i];
    const cells = {
      number: () => h('div.c-number', h('span.number', track.number ?? i + 1), h('span.dancing', h('i'), h('i'), h('i')),
        h('button.row-play', { type: 'button', tabIndex: -1, onclick: () => this.playOrPause(i) }, icon('play', 16))),
      title: () => h('div.c-title', this.covers && cover(track, 40), h('div.lines', h('div.title', track.title),
        h('div.under', { dir: null }, track.explicit && explicitMark(), people(track.artists, { tabIndex: -1 })))),
      album: () => h('div.c-album', track.album?.id ? link(track.album.name, { name: 'album', id: track.album.id }, { tabIndex: -1 }) : track.album?.name),
      plays: () => h('div.c-plays', track.plays),
      added: () => h('div.c-added', track.added ? when(track.added) : ''),
      played: () => h('div.c-played', track.day || (track.played ? when(track.played) : '')),
      length: () => h('div.c-length', heart(() => track, { tabIndex: -1 }), h('span.length', clock(track.duration)),
        iconButton(tr('More options for {title}', { title: track.title }), 'ellipsis', (event) => { this.selection.touch(i); this.rows.refresh(); openMenu(this.menu(), event.currentTarget); }, { size: 18, tabIndex: -1 })),
    };
    const row = h('div.row', { role: 'row', aria: { rowindex: i + 2 }, data: { id: track.id } }, this.columns.map((name) => cells[name]()));
    for (const cell of row.children) cell.setAttribute('role', 'gridcell');
    return row;
  }

  dress(row, i) {
    const track = this.shown[i];
    const current = isCurrent(track);
    const playing = current && player.playing;
    row.classList.toggle('playing', current);
    row.classList.toggle('still', current && !playing);
    row.classList.toggle('selected', this.selection.has(i));
    row.ariaSelected = this.selection.has(i);
    const button = row.querySelector('.row-play');
    if (button) redraw(button, playing ? tr('Pause {title}', { title: track.title }) : tr('Play {title}', { title: track.title }), playing ? 'pause' : 'play', 16);
    row.querySelector('.heart')?.refresh();
  }

  playOrPause(i) {
    if (isCurrent(this.shown[i])) player.toggle(); else this.play(i);
  }

  play(i) { begin(this.shown, i, this.context()); }

  // All of it, in the order it has here.
  playAll(item) {
    if (!this.sort.key) return playItem(item);
    begin(this.sorted, player.queue.shuffle ? null : 0, this.context());
  }

  // ---- doing something with the selected songs

  get chosen() { return this.selection.list().map((i) => this.shown[i]); }

  menu() {
    const tracks = this.chosen;
    const extra = this.removable ? [this.removable(tracks)] : this.own ? [{ name: tr('Remove from this playlist'), icon: 'trash-2', run: () => this.remove(tracks) }] : [];
    return songMenu(tracks, extra);
  }

  async remove(tracks) {
    const id = this.own;
    const gone = tracks.map((track) => track.entry);
    this.set(this.all.filter((track) => !gone.includes(track.entry)));
    try {
      const removed = await store.takeOut(id, gone);
      toast(tracks.length === 1 ? tr('Removed “{title}”', { title: tracks[0].title }) : plural(tracks.length, 'Removed {n} song', 'Removed {n} songs'), { action: tr('Undo'), run: () => store.putBack(id, removed).catch(complain) });
    } catch (problem) { this.takeBack(problem); }
  }

  // It couldn't be changed, so it is shown as it is.
  takeBack(problem) {
    complain(problem);
    store.tell('playlist', this.own);
  }

  // ---- mouse and keyboard

  listen(signal) {
    const { element } = this.rows;
    const refresh = () => this.rows.refresh();
    store.addEventListener('player', refresh, { signal });
    store.addEventListener('liked', refresh, { signal });
    let finger = false;

    element.addEventListener('pointerdown', (event) => {
      finger = event.pointerType === 'touch';
      const i = this.rows.indexOf(event.target);
      if (i === null || onControl(event)) return;
      mayDrag(event, () => {
        this.selection.touch(i);
        refresh();
        const tracks = this.chosen;
        return { tracks, from: this, label: tracks.length === 1 ? tracks[0].title : count(tracks.length, 'song') };
      });
    });
    element.addEventListener('click', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i === null || onControl(event)) return;
      if (finger) { this.play(i); return; }
      this.selection.click(i, { ctrl: event.ctrlKey, shift: event.shiftKey });
      this.rows.focus(i);
      refresh();
    });
    element.addEventListener('dblclick', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i !== null && !onControl(event)) this.play(i);
    });
    element.addEventListener('contextmenu', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i === null) return;
      event.preventDefault();
      this.selection.touch(i);
      refresh();
      openMenu(this.menu(), event);
    });
    element.addEventListener('keydown', (event) => this.key(event));
    this.acceptDrops();
  }

  key(event) {
    const i = this.rows.indexOf(event.target);
    if (i === null || onControl(event)) return;
    const to = rowFor(event, i, this.shown.length, this.rows.inView);
    if (to !== null) {
      this.selection.click(to, { shift: event.shiftKey });
      this.rows.focus(to);
    } else if (event.key === 'Enter') this.play(i);
    else if (event.key === 'a' && event.ctrlKey) this.selection.all(this.shown.length);
    else if (event.key === 'Escape' && this.selection.list().length) this.selection.clear();
    else if (event.key === 'Delete' && this.own) { this.selection.touch(i); this.remove(this.chosen); }
    else if (event.key === 'ContextMenu' || (event.key === 'F10' && event.shiftKey)) { this.selection.touch(i); openMenu(this.menu(), event.target); }
    else return;
    event.preventDefault();
    event.stopPropagation();
    this.rows.refresh();
  }

  acceptDrops() {
    landings.set(this.rows.element, {
      over: (load, event) => {
        if (!this.own || !this.inOrder || load.from !== this) return false;
        this.line.hidden = false;
        this.line.style.transform = `translateY(${this.rows.gapAt(event) * ROW}px)`;
        return true;
      },
      leave: () => { this.line.hidden = true; },
      drop: (load, event) => {
        const { list, before } = rearranged(this.shown, load.tracks, this.rows.gapAt(event));
        this.set(list);
        store.move(this.own, load.tracks.map((t) => t.entry), before?.entry ?? null).catch((problem) => this.takeBack(problem));
      },
    });
  }
}
