import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Selection, visibleRows, rowFor, lineAt, partsOf, rearranged, wholeRows, arranged, notedDown, withoutVideos, ranked } = load(['format.js', 'lists.js'], ['Selection', 'visibleRows', 'rowFor', 'lineAt', 'partsOf', 'rearranged', 'wholeRows', 'arranged', 'notedDown', 'withoutVideos', 'ranked']);

test('the same rows stay chosen when the list changes', () => {
  const s = new Selection();
  s.click(1);
  s.click(3, { ctrl: true });
  s.follow(['a', 'b', null, 'd'], ['b', null, 'd', 'e']);
  assert.deepEqual(s.list(), [0, 2]);
  s.click(3, { shift: true });
  assert.deepEqual(s.list(), [2, 3], 'and the next ones are counted from the same row');
  s.follow(['b', null, 'd', 'e'], [null, 'b']);
  assert.deepEqual(s.list(), []);
});

test('the keys that lead to another row', () => {
  const to = (key, held = {}) => rowFor({ key, ...held }, 4, 20, 6);
  assert.deepEqual(['ArrowDown', 'ArrowUp', 'PageDown', 'PageUp', 'Home', 'End', 'Enter'].map((key) => to(key)), [5, 3, 10, 0, 0, 19, null]);
  assert.equal(to('ArrowDown', { shiftKey: true }), 5);
  assert.equal(to('ArrowDown', { ctrlKey: true }), null, 'that is for the volume');
  assert.equal(to('Home', { altKey: true }), null);
  assert.equal(rowFor({ key: 'ArrowDown' }, 19, 20, 6), 19);
});

test('a click selects one song, ctrl adds or takes away', () => {
  const s = new Selection();
  s.click(3);
  s.click(5, { ctrl: true });
  assert.deepEqual(s.list(), [3, 5]);
  s.click(3, { ctrl: true });
  assert.deepEqual(s.list(), [5]);
  s.click(1);
  assert.deepEqual(s.list(), [1]);
});

test('shift selects everything in between, in both directions', () => {
  const s = new Selection();
  s.click(4);
  s.click(7, { shift: true });
  assert.deepEqual(s.list(), [4, 5, 6, 7]);
  s.click(2, { shift: true });
  assert.deepEqual(s.list(), [2, 3, 4]);
});

test('shift with nothing selected starts at the top', () => {
  const s = new Selection();
  s.click(2, { shift: true });
  assert.deepEqual(s.list(), [0, 1, 2]);
});

test('a right click keeps a selection it is part of and replaces any other', () => {
  const s = new Selection();
  s.click(1);
  s.click(3, { shift: true });
  s.touch(2);
  assert.deepEqual(s.list(), [1, 2, 3]);
  s.touch(8);
  assert.deepEqual(s.list(), [8]);
});

test('only the rows on screen are drawn, with a few to spare', () => {
  assert.deepEqual(visibleRows({ scroll: 0, height: 600, top: 300, row: 56, count: 5000 }), [0, 14]);
  assert.deepEqual(visibleRows({ scroll: 5900, height: 600, top: 300, row: 56, count: 5000 }), [92, 119]);
  assert.deepEqual(visibleRows({ scroll: 0, height: 600, top: 300, row: 56, count: 3 }), [0, 3]);
});

test('a list far above or below the screen draws nothing', () => {
  assert.deepEqual(visibleRows({ scroll: 0, height: 600, top: 9000, row: 56, count: 50 }), [0, 0]);
  assert.deepEqual(visibleRows({ scroll: 90000, height: 600, top: 0, row: 56, count: 50 }), [50, 50]);
});

test('the lyric line being sung', () => {
  const lines = [{ t: 10 }, { t: 15 }, { t: 15.5 }, { t: 30 }];
  assert.equal(lineAt(lines, 3), -1);
  assert.equal(lineAt(lines, 10), 0);
  assert.equal(lineAt(lines, 15.6), 2);
  assert.equal(lineAt(lines, 999), 3);
  assert.equal(lineAt([], 5), -1);
});

test('everything can be selected at once', () => {
  const s = new Selection();
  s.all(4);
  assert.deepEqual(s.list(), [0, 1, 2, 3]);
});

test('dropped songs land in the gap, whichever way they came from', () => {
  const list = ['a', 'b', 'c', 'd', 'e'];
  assert.deepEqual(rearranged(list, ['d'], 1), { list: ['a', 'd', 'b', 'c', 'e'], before: 'b' });
  assert.deepEqual(rearranged(list, ['a'], 3), { list: ['b', 'c', 'a', 'd', 'e'], before: 'd' });
  assert.deepEqual(rearranged(list, ['b'], 5), { list: ['a', 'c', 'd', 'e', 'b'], before: null });
  assert.deepEqual(rearranged(list, ['b', 'd'], 1), { list: ['a', 'b', 'd', 'c', 'e'], before: 'c' });
  assert.deepEqual(rearranged(list, ['c'], 2), { list, before: 'd' });
});

const some = (letter, n) => Array.from({ length: n }, (_, i) => `${letter}${i + 1}`);
const WAYS = some('way', 4);

test('tiles fill whole rows, whatever there is and however wide the page', () => {
  for (const columns of [1, 2, 3, 4, 5, 6]) {
    for (const own of [0, 1, 2, 3, 5, 9, 20]) {
      for (const others of [2, 4]) {
        const tiles = wholeRows(columns, some('own', own), WAYS, some('other', others));
        const enough = own + WAYS.length + others >= columns;
        assert.ok(!enough || tiles.length % columns === 0, `${columns} columns, ${own} own, ${others} others: ${tiles}`);
        assert.ok(WAYS.every((way) => tiles.includes(way)), 'the ways into the catalogue are always there');
        assert.ok(tiles.length <= 12);
      }
    }
  }
});

test('what was played last comes first, and other tiles only fill gaps', () => {
  assert.deepEqual(wholeRows(4, some('own', 9), WAYS, some('other', 3)), [...some('own', 4), ...WAYS]);
  assert.deepEqual(wholeRows(4, some('own', 2), WAYS, some('other', 3)), [...some('own', 2), ...WAYS, ...some('other', 2)]);
  assert.deepEqual(wholeRows(5, some('own', 1), WAYS, some('other', 2)), ['own1', ...WAYS]);
  assert.deepEqual(wholeRows(4, [], WAYS, some('other', 4)), [...WAYS, ...some('other', 4)]);
  assert.deepEqual(wholeRows(6, [], WAYS, some('other', 2)), [...WAYS, 'other1', 'other2']);
  assert.deepEqual(wholeRows(1, some('own', 9), WAYS, some('other', 2)), ['own1', ...WAYS]);
});

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`);

test('each word of a line lasts until the next one, and the last until the line ends', () => {
  const parts = partsOf({ t: 9.9, text: 'Get lucky now', words: [[10, 'Get '], [10.5, 'lucky '], [11.5, 'now']], end: 13 }, { t: 20 });
  assert.deepEqual(parts.map((p) => [p.text, p.start, p.lasts]), [['Get ', 10, 0.5], ['lucky ', 10.5, 1], ['now', 11.5, 1.5]]);
});

test('a last word without an end is short, and no word takes forever or no time at all', () => {
  const last = (line, next) => partsOf(line, next).at(-1).lasts;
  near(last({ t: 1, text: 'a', words: [[1, 'a']] }, { t: 30 }), 0.6);
  near(last({ t: 1, text: 'a', words: [[1, 'a']] }, { t: 1.2 }), 0.2);
  near(last({ t: 1, text: 'a', words: [[1, 'a']] }, undefined), 0.6);
  near(last({ t: 1, text: 'a', words: [[1, 'a']], end: 50 }), 2);
  near(partsOf({ t: 1, text: 'a b', words: [[1, 'a '], [1, 'b']] })[0].lasts, 0.08);
});

test('a line without times for its words has no parts', () => {
  assert.deepEqual(partsOf({ t: 1, text: 'la la' }, { t: 3 }), []);
});

test('while nobody sings, three dots pass the time', () => {
  const dots = partsOf({ t: 10, text: '' }, { t: 25 });
  assert.deepEqual(dots.map((d) => [d.start, d.lasts]), [[10, 5], [15, 5], [20, 5]]);
  assert.deepEqual(partsOf({ t: 10, text: '' }, undefined), [], 'after the last line nothing follows');
});

test('the parts of a page in the order the listener chose', () => {
  const parts = ['a', 'b', 'c', 'd'];
  const says = (kept) => arranged(kept, parts).map(([id, shown]) => (shown ? id : `-${id}`)).join(' ');
  assert.equal(says([]), 'a b c d');
  assert.equal(says(['d', '-b', 'a', 'c']), 'd -b a c');
  assert.equal(says(['c', '-a']), 'c d -a b', 'what came later stands where it usually does');
  assert.equal(says(['b', 'gone', '-gone too', 'b', '-b']), 'a b c d', 'what is not known any more does no harm');
});

test('how that is written down', () => {
  const parts = ['a', 'b', 'c'];
  assert.deepEqual(notedDown([['c', true], ['a', false], ['b', true]], parts), ['c', '-a', 'b']);
  assert.deepEqual(notedDown([['a', true], ['b', true], ['c', true]], parts), [], 'nothing if it is as usual');
});

test('a page without music videos', () => {
  const song = { type: 'track', id: 's', kind: 'song' }, video = { type: 'track', id: 'v', kind: 'video' }, album = { type: 'album', id: 'x' };
  const sections = [{ title: 'Mixed', items: [song, video, album] }, { title: 'Videos', items: [video, video] }, { title: 'Songs', items: [song] }];
  assert.deepEqual(withoutVideos(sections), [{ title: 'Mixed', items: [song, album] }, { title: 'Songs', items: [song] }]);
});

test('the library in different orders', () => {
  const trip = { id: 'trip', title: 'road trip', added: 1, changed: 9, played: 2 };
  const album = { id: 'album', title: 'Élan', added: 7 };
  const artist = { id: 'artist', title: 'Zoë 2', added: 5, played: 8 };
  const other = { id: 'other', title: 'Zoë 10', added: 3, changed: 4 };
  const says = (order, pins = []) => ranked([other, artist, trip, album], order, pins).map((item) => item.id).join(' ');
  assert.equal(says('changed'), 'trip album artist other');
  assert.equal(says('added'), 'album artist other trip');
  assert.equal(says('played'), 'artist trip album other', 'what was never played comes last, the newest first');
  assert.equal(says('title'), 'album trip artist other');
  assert.equal(says('title', ['other', 'trip']), 'other trip album artist', 'pinned things stay at the top, in the order they were pinned');
});
