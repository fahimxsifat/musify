// SPDX-License-Identifier: MIT
// The arithmetic behind long lists: which rows are selected, on screen, or being sung.

class Selection {
  constructor() { this.clear(); }

  clear() { this.rows = new Set(); this.anchor = 0; }
  has(row) { return this.rows.has(row); }
  list() { return [...this.rows].sort((a, b) => a - b); }

  click(row, { ctrl = false, shift = false } = {}) {
    if (shift) {
      const [from, to] = [this.anchor, row].sort((a, b) => a - b);
      this.rows = new Set(Array.from({ length: to - from + 1 }, (_, i) => from + i));
      return;
    }
    if (!ctrl) this.rows = new Set([row]);
    else if (!this.rows.delete(row)) this.rows.add(row);
    this.anchor = row;
  }

  all(count) { this.rows = new Set(Array(count).keys()); }

  // For the context menu: acts on the whole selection when opened inside it.
  touch(row) { if (!this.has(row)) this.click(row); }

  // The list changes. `before` and `after` are what its rows are called, or null: the same ones stay chosen.
  follow(before, after) {
    const chosen = new Set(this.list().map((row) => before[row] ?? null));
    this.anchor = Math.max(0, after.indexOf(before[this.anchor]));
    this.rows = new Set(after.flatMap((name, row) => (name !== null && chosen.has(name) ? [row] : [])));
  }
}

// The row that a key leads to from row `i` of `count`, or null. `page` is how many are in view.
function rowFor({ key, altKey, ctrlKey }, i, count, page) {
  if (altKey || (ctrlKey && key.startsWith('Arrow'))) return null;
  const to = { ArrowDown: i + 1, ArrowUp: i - 1, PageDown: i + page, PageUp: i - page, Home: 0, End: count - 1 }[key];
  return to === undefined ? null : Math.max(0, Math.min(count - 1, to));
}

// Where songs dropped into a gap end up: the new list, and the song they now come before.
function rearranged(list, moving, gap) {
  const before = list.slice(gap).find((item) => !moving.includes(item)) ?? null;
  const rest = list.filter((item) => !moving.includes(item));
  rest.splice(before === null ? rest.length : rest.indexOf(before), 0, ...moving);
  return { list: rest, before };
}

const SPARE_ROWS = 8;

// `top` is where the list starts inside the scrolling page.
function visibleRows({ scroll, height, top, row, count }) {
  const within = (n) => Math.min(count, Math.max(0, n));
  const first = Math.floor((scroll - top) / row);
  const last = Math.ceil((scroll + height - top) / row);
  if (last < -SPARE_ROWS) return [0, 0];
  return [within(first - SPARE_ROWS), within(last + SPARE_ROWS)];
}

function lineAt(lines, time) {
  let [low, high] = [0, lines.length];
  while (low < high) {
    const middle = (low + high) >> 1;
    if (lines[middle].t <= time) low = middle + 1; else high = middle;
  }
  return low - 1;
}

// What lights up within a line, one after the other: its words when their times are known, and three dots while
// nobody sings. `next` is the line after it.
function partsOf(line, next) {
  const until = line.end ?? next?.t;
  if (!line.text) {
    const third = (until - line.t) / 3;
    return until === undefined ? [] : [0, 1, 2].map((i) => ({ text: '• ', start: line.t + i * third, lasts: third }));
  }
  return (line.words || []).map(([start, text], i, words) => {
    const end = words[i + 1]?.[0] ?? line.end ?? Math.min(start + 0.6, next?.t ?? Infinity);
    return { text, start, lasts: Math.max(0.08, Math.min(2, end - start)) };
  });
}

const TILES = 8; // about as many as this

// The tiles of the first page, in rows without a hole: first what is one's own, then the ways into the
// catalogue, which are always there. `others` only fill up.
function wholeRows(columns, own, ways, others) {
  const all = own.length + ways.length + others.length;
  const rows = Math.min(columns === 1 ? ways.length + 1 : Math.ceil(TILES / columns), Math.floor(all / columns));
  const count = rows ? rows * columns : all;
  const first = own.slice(0, Math.max(0, count - ways.length));
  return [...first, ...ways, ...others].slice(0, count);
}

// ---- the library in the order that was chosen. What is pinned comes first.

const LATEST = { changed: (item) => item.changed || item.added || 0, added: (item) => item.added || 0, played: (item) => item.played || 0 };

function ranked(items, order, pins) {
  const place = (item) => (pins.includes(item.id) ? pins.indexOf(item.id) : pins.length);
  const by = LATEST[order];
  const compare = by ? (a, b) => by(b) - by(a) : (a, b) => inWords.compare(plain(a.title), plain(b.title));
  return [...items].sort((a, b) => place(a) - place(b) || compare(a, b) || LATEST.added(b) - LATEST.added(a));
}

// ---- a page that the listener arranges

// Its parts as [id, whether it is shown]. `kept` has their ids in the order that was chosen, with a minus before those
// that are hidden. Parts that came later stand where they usually do.
function arranged(kept, parts) {
  const found = new Map();
  for (const entry of kept) {
    const id = entry.replace(/^-/, '');
    if (parts.includes(id) && !found.has(id)) found.set(id, id === entry);
  }
  const all = [...found];
  parts.forEach((id, i) => {
    if (!found.has(id)) all.splice(all.findIndex(([other]) => other === parts[i - 1]) + 1, 0, [id, true]);
  });
  return all;
}

function notedDown(all, parts) {
  const kept = all.map(([id, shown]) => (shown ? id : `-${id}`));
  return kept.join() === parts.join() ? [] : kept;
}

function withoutVideos(sections) {
  return sections.map((section) => ({ ...section, items: section.items.filter((item) => !isVideo(item)) })).filter(({ items }) => items.length);
}
