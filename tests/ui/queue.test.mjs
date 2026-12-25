import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Queue } = load(['format.js', 'queue.js'], ['Queue']);
const songs = (...ids) => ids.map((id) => ({ id, title: id }));
const ids = (list) => list.map((e) => e.track.id).join('');
// Fixed dice, so that a "shuffle" in these tests is the same every time.
const dice = () => 0;
const make = (letters = 'abcde', start = 0, options = {}) => {
  const q = new Queue(options.random || dice);
  q.play(songs(...letters), start, options);
  return q;
};

test('starts at the chosen song', () => {
  const q = make('abcde', 2);
  assert.equal(q.current.track.id, 'c');
  assert.equal(ids(q.upcoming), 'de');
});

test('next walks to the end and then stops', () => {
  const q = make('ab');
  assert.equal(q.next().track.id, 'b');
  assert.equal(q.next(), null);
  assert.equal(q.current.track.id, 'b');
});

test('previous goes back, and stays on the first song', () => {
  const q = make('abc', 2);
  assert.equal(q.previous().track.id, 'b');
  assert.equal(q.previous().track.id, 'a');
  assert.equal(q.previous().track.id, 'a');
});

test('songs before the starting point are still reachable backwards', () => {
  const q = make('abc', 1);
  assert.equal(q.previous().track.id, 'a');
});

test('repeat all wraps around', () => {
  const q = make('ab', 1);
  q.repeat = 'all';
  assert.equal(q.next().track.id, 'a');
});

test('repeat one replays when a song ends, but Next still moves on', () => {
  const q = make('ab');
  q.repeat = 'one';
  assert.equal(q.next({ ended: true }).track.id, 'a');
  assert.equal(q.next().track.id, 'b');
});

test('repeat one: Next at the end of the list goes round to the start', () => {
  const q = make('ab', 1);
  q.repeat = 'one';
  assert.equal(q.next().track.id, 'a');
});

test('queued songs play before the rest, in the order they were added', () => {
  const q = make('abc');
  q.add(songs('x'));
  q.add(songs('y'));
  assert.equal(ids(q.upcoming), 'xybc');
});

test('"play next" goes in front of songs queued earlier', () => {
  const q = make('abc');
  q.add(songs('x'));
  q.addNext(songs('y', 'z'));
  assert.equal(ids(q.upcoming), 'yzxbc');
});

test('adding to an empty queue makes the first song current', () => {
  const q = new Queue(dice);
  q.add(songs('x', 'y'));
  assert.equal(q.current.track.id, 'x');
  assert.equal(ids(q.upcoming), 'y');
});

test('the two parts of the queue are listed separately', () => {
  const q = make('abc');
  q.add(songs('x'));
  assert.equal(ids(q.queued), 'x');
  assert.equal(ids(q.fromContext), 'bc');
});

test('turning shuffle on keeps the current song and mixes the rest', () => {
  const q = make('abcde', 1);
  q.setShuffle(true);
  assert.equal(q.current.track.id, 'b');
  assert.equal(ids(q.upcoming).split('').sort().join(''), 'acde');
  assert.notEqual(ids(q.upcoming), 'acde');
});

test('turning shuffle off returns to the original order around the current song', () => {
  const q = make('abcde', 1);
  q.setShuffle(true);
  q.next();
  const now = q.current.track.id;
  q.setShuffle(false);
  assert.equal(q.current.track.id, now);
  const rest = 'abcde'.slice('abcde'.indexOf(now) + 1);
  assert.equal(ids(q.upcoming), rest);
});

test('shuffle leaves queued songs in front, in order', () => {
  const q = make('abcde');
  q.add(songs('x', 'y'));
  q.setShuffle(true);
  assert.equal(ids(q.upcoming).slice(0, 2), 'xy');
  q.setShuffle(false);
  assert.equal(ids(q.upcoming), 'xybcde');
});

test('starting shuffled plays every song once', () => {
  const q = new Queue(Math.random);
  q.shuffle = true;
  q.play(songs(...'abcdefgh'), 3);
  assert.equal(q.current.track.id, 'd');
  let heard = 'd';
  while (q.next()) heard += q.current.track.id;
  assert.equal(heard.split('').sort().join(''), 'abcdefgh');
});

test('shuffle play without a chosen song starts anywhere', () => {
  const q = new Queue(() => 0.999);
  q.shuffle = true;
  q.play(songs(...'abcd'), null);
  assert.equal(q.current.track.id, 'd');
});

test('shuffle is fair: every song is equally likely in every place', () => {
  const rounds = 6000;
  const count = {};
  for (let i = 0; i < rounds; i++) {
    const q = new Queue(Math.random);
    q.shuffle = true;
    q.play(songs(...'xabcd'), 0);
    [...ids(q.upcoming)].forEach((id, place) => { count[id + place] = (count[id + place] || 0) + 1; });
  }
  for (const id of 'abcd') for (const place of [0, 1, 2, 3]) {
    const share = count[id + place] / rounds;
    assert.ok(share > 0.21 && share < 0.29, `${id} in place ${place}: ${share}`);
  }
});

test('removing an upcoming song', () => {
  const q = make('abc');
  q.remove(q.upcoming[0].uid);
  assert.equal(ids(q.upcoming), 'c');
});

test('the current song cannot be removed', () => {
  const q = make('abc');
  q.remove(q.current.uid);
  assert.equal(q.current.track.id, 'a');
});

test('the same song twice: only the chosen copy is removed', () => {
  const q = make('aba');
  q.remove(q.upcoming[1].uid);
  assert.equal(ids(q.upcoming), 'b');
});

test('dragging a song to another place', () => {
  const q = make('abcd');
  const [b, , d] = q.upcoming;
  q.move(d.uid, b.uid);
  assert.equal(ids(q.upcoming), 'dbc');
  q.move(d.uid, null);
  assert.equal(ids(q.upcoming), 'bcd');
});

const uidsOf = (q, letters) => q.upcoming.filter((e) => letters.includes(e.track.id)).map((e) => e.uid);

test('several songs are dragged together and keep their order', () => {
  const q = make('abcdef');
  q.move(uidsOf(q, 'de'), uidsOf(q, 'b')[0]);
  assert.equal(ids(q.upcoming), 'debcf');
  q.move(uidsOf(q, 'db'), null);
  assert.equal(ids(q.upcoming), 'ecfdb');
});

test('several songs are removed at once, and come back to where they were', () => {
  const q = make('abcdefg');
  q.add(songs('x'));
  const [before, uids] = [q.upcoming, uidsOf(q, 'xcdg')];
  q.remove(uids);
  assert.equal(ids(q.upcoming), 'bef');
  q.putBack(before, uids);
  assert.equal(ids(q.upcoming), 'xbcdefg');
  assert.equal(ids(q.queued), 'x');
  q.putBack(before, uids);
  assert.equal(ids(q.upcoming), 'xbcdefg', 'and only once');
});

test('a song comes back to its neighbours, also if some of them are gone by then', () => {
  const q = make('abcdef');
  const [before, uids] = [q.upcoming, uidsOf(q, 'c')];
  q.remove(uids);
  q.remove(uidsOf(q, 'd'));
  q.putBack(before, uids);
  assert.equal(ids(q.upcoming), 'bcef');
});

test('removed songs come next if the music went past their place before they come back', () => {
  const q = make('abcde');
  const [before, uids] = [q.upcoming, uidsOf(q, 'bc')];
  q.remove(uids);
  q.next();
  q.next();
  q.putBack(before, uids);
  assert.equal(q.current.track.id, 'e');
  assert.equal(ids(q.upcoming), 'bc');
});

test('songs that played before can be among those that are removed', () => {
  const q = make('abcd', 2);
  q.remove([q.entries[0].uid, q.current.uid, q.upcoming[0].uid]);
  assert.equal(q.current.track.id, 'c');
  assert.equal(q.previous().track.id, 'b');
  assert.equal(ids(q.upcoming), 'c');
});

test('a context song dragged among queued songs becomes a queued song', () => {
  const q = make('abc');
  q.add(songs('x', 'y'));
  const c = q.upcoming[3];
  q.move(c.uid, q.upcoming[1].uid);
  assert.equal(ids(q.queued), 'xcy');
  assert.equal(ids(q.fromContext), 'b');
});

test('jumping ahead skips the songs in between', () => {
  const q = make('abcd');
  q.jump(q.upcoming[1].uid);
  assert.equal(q.current.track.id, 'c');
  assert.equal(ids(q.upcoming), 'd');
  assert.equal(q.previous().track.id, 'b');
});

test('jumping past queued songs keeps them for later', () => {
  const q = make('abcd');
  q.add(songs('x'));
  q.jump(q.fromContext[1].uid);
  assert.equal(q.current.track.id, 'c');
  assert.equal(ids(q.upcoming), 'xd');
});

test('clearing the queue keeps the current song and the album', () => {
  const q = make('abc');
  q.add(songs('x', 'y'));
  q.clearQueued();
  assert.equal(ids(q.upcoming), 'bc');
});

test('songs loaded later join the end, or the shuffle', () => {
  const q = make('ab');
  q.extend(songs('c', 'd'));
  assert.equal(ids(q.upcoming), 'bcd');
  q.setShuffle(true);
  q.extend(songs('e'));
  assert.ok(ids(q.upcoming).includes('e'));
  q.setShuffle(false);
  assert.equal(ids(q.upcoming), 'bcde');
});

test('similar songs added at the end are marked and skip repeats', () => {
  const q = make('ab', 1);
  q.addSimilar(songs('b', 'a', 'z'));
  assert.equal(ids(q.upcoming), 'z');
  assert.equal(q.upcoming[0].from, 'radio');
});

test('similar songs are rather ones that did not play since the start', () => {
  const q = make('ab');
  q.next();
  q.play(songs('m'));
  q.addSimilar(songs('a', 'y', 'b', 'z'));
  assert.equal(ids(q.upcoming), 'yz');
  q.play(songs('n'));
  q.addSimilar(songs('a', 'b'));
  assert.equal(ids(q.upcoming), 'ab', 'better those again than silence');
});

test('what was heard before the current song', () => {
  const q = make('abcde', 2);
  assert.equal(ids(q.past), '', 'the songs above the first one were not');
  q.next();
  q.jump(q.entries[4].uid);
  assert.equal(ids(q.past), 'cd');
  q.previous();
  assert.equal(ids(q.past), 'c');
});

test('replacing the current song keeps its place', () => {
  const q = make('abc', 1);
  q.replaceCurrent({ id: 'B' });
  assert.equal(q.current.track.id, 'B');
  assert.equal(ids(q.upcoming), 'c');
});

test('the queue survives a restart', () => {
  const q = make('abcd', 1);
  q.add(songs('x'));
  q.setShuffle(true);
  q.repeat = 'all';
  const again = new Queue(dice);
  again.load(JSON.parse(JSON.stringify(q.save())));
  assert.equal(again.current.track.id, 'b');
  assert.equal(ids(again.upcoming), ids(q.upcoming));
  assert.equal(again.repeat, 'all');
  again.setShuffle(false);
  assert.equal(ids(again.upcoming), 'xcd');
  again.add(songs('n'));
  assert.equal(new Set(again.entries.map((e) => e.uid)).size, again.entries.length);
});

test('a very long queue is saved without the distant past', () => {
  const q = new Queue(dice);
  q.play(Array.from({ length: 3000 }, (_, n) => ({ id: `s${n}` })), 1500);
  const saved = q.save();
  assert.ok(saved.entries.length <= 1000);
  const again = new Queue(dice);
  again.load(saved);
  assert.equal(again.current.track.id, 's1500');
});

test('damaged saved data gives an empty queue', () => {
  const q = new Queue(dice);
  q.load({ entries: 'nonsense', position: 4 });
  assert.equal(q.current, null);
  q.load(null);
  assert.equal(q.current, null);
});

test('a radio can follow the song that is playing without touching it', () => {
  const q = new Queue(() => 0);
  q.play(['a', 'b', 'c'].map((id) => ({ id })), 1);
  q.add([{ id: 'mine' }]);
  const now = q.current;
  q.follow(['x', 'b', 'y'].map((id) => ({ id })));
  assert.equal(q.current, now);
  assert.deepEqual(q.upcoming.map((e) => e.track.id), ['mine', 'x', 'y']);
  q.previous();
  assert.equal(q.current.track.id, 'a');
});

test('knows what follows when a song ends', () => {
  const q = make('abc');
  assert.equal(q.following.track.id, 'b');
  q.repeat = 'one';
  assert.equal(q.following.track.id, 'a');
  q.repeat = 'off';
  q.jump(q.entries[2].uid);
  assert.equal(q.following, null);
  q.repeat = 'all';
  assert.equal(q.following.track.id, 'a');
  q.shuffle = true;
  assert.equal(q.following, null, 'everything will be mixed anew');
  assert.equal(new Queue().following, null);
});

test('what an episode is about is not kept with the queue', () => {
  const q = new Queue();
  q.play([{ id: 'a', kind: 'episode', title: 'A', description: 'long' }]);
  assert.deepEqual(q.current.track, { id: 'a', kind: 'episode', title: 'A' });
});

test('what is repeated can be set', () => {
  const q = new Queue();
  q.play(songs('a', 'b'));
  q.setRepeat('one');
  assert.equal(q.following.track.id, 'a');
  q.setRepeat('off');
  assert.equal(q.following.track.id, 'b');
});
