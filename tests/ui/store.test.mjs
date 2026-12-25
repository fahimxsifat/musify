import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

// A clock that only moves when it is told to.
function clockwork() {
  const timers = [];
  let now = 0;
  return {
    setTimeout: (run, after) => { timers.push({ run, at: now + after }); return timers.at(-1); },
    clearTimeout: (timer) => { const i = timers.indexOf(timer); if (i >= 0) timers.splice(i, 1); },
    pass: (time) => {
      const end = now + time;
      for (;;) {
        const next = timers.filter(({ at }) => at <= end).sort((a, b) => a.at - b.at)[0];
        if (!next) break;
        now = next.at;
        timers.splice(timers.indexOf(next), 1);
        next.run();
      }
      now = end;
    },
  };
}

function setup({ episodes = {} } = {}) {
  const saved = [], clock = clockwork();
  const api = {
    startup: async () => ({ liked: ['b'], playlists: [], saved: [], searches: [], episodes: {}, account: { id: '2' } }),
    setSetting: (key, value) => { saved.push([key, value]); },
    reached: (...far) => { saved.push(far); },
    save: async (item, on) => (on ? [item] : []),
  };
  const { Store } = load(['format.js', 'store.js'], ['Store'], { ...clock, api });
  const store = new Store({ settings: { sound: 0, volume: 1 }, liked: [], playlists: [], saved: [], searches: [], episodes, account: { id: '1' } });
  const told = [];
  store.addEventListener('setting', ({ detail }) => told.push([detail, store.settings[detail]]));
  return { store, saved, told, clock };
}

test('everything anew, and whose account it is', async () => {
  const { store } = setup();
  const heard = [];
  for (const kind of ['library', 'liked', 'account']) store.addEventListener(kind, () => heard.push(kind));
  assert.equal(store.account.id, '1');
  await store.reload();
  assert.equal(store.account.id, '2');
  assert.ok(store.isLiked({ id: 'b' }));
  assert.deepEqual(heard.sort(), ['account', 'library', 'liked']);
});

test('a setting is told to everyone and saved', () => {
  const { store, saved, told } = setup();
  store.set('volume', 0.5);
  store.set('volume', 0.5);
  assert.deepEqual(told, [['volume', 0.5]]);
  assert.deepEqual(saved, [['volume', 0.5]]);
});

test('while something is dragged, everyone hears each step, and only some of them are saved', () => {
  const { store, saved, told, clock } = setup();
  for (let step = 1; step <= 60; step++) { store.set('sound', step, { dragged: true }); clock.pass(10); }
  assert.equal(told.length, 60);
  assert.ok(saved.length >= 4 && saved.length <= 7, `${saved.length} times`);
  assert.deepEqual(saved[0], ['sound', 1], 'the first at once');
  clock.pass(1000);
  assert.deepEqual(saved.at(-1), ['sound', 60], 'and the last in any case');
  const times = saved.length;
  clock.pass(5000);
  assert.equal(saved.length, times);
});

test('two settings that are dragged do not lose each other', () => {
  const { store, saved, clock } = setup();
  store.set('sound', 1, { dragged: true });
  store.set('volume', 0.1, { dragged: true });
  store.set('sound', 2, { dragged: true });
  store.set('volume', 0.2, { dragged: true });
  clock.pass(1000);
  for (const last of [['sound', 2], ['volume', 0.2]]) assert.deepEqual(saved.findLast(([key]) => key === last[0]), last);
});

test('what still waits is saved when the window closes', () => {
  const { store, saved, clock } = setup();
  store.set('sound', 1, { dragged: true });
  store.set('sound', 2, { dragged: true });
  store.saveNow();
  assert.deepEqual(saved, [['sound', 1], ['sound', 2]]);
  clock.pass(1000);
  assert.equal(saved.length, 2);
});

test('a change at once does not come out of order with one that waits', () => {
  const { store, saved, clock } = setup();
  store.set('sound', 1, { dragged: true });
  store.set('sound', 2, { dragged: true });
  store.set('sound', 3);
  clock.pass(1000);
  assert.equal(saved.at(-1)[1], 3);
  assert.deepEqual(saved.map(([, value]) => value), [1, 3]);
});

test('how far episodes were heard', () => {
  const { store, saved } = setup({ episodes: { a: [600, 3600, false], b: [3600, 3600, true] } });
  let told = 0;
  store.addEventListener('episodes', () => { told++; });
  assert.deepEqual(['a', 'b', 'c'].map((id) => store.leftAt({ id })), [600, 0, 0], 'one that was heard begins anew');
  store.reached({ id: 'c' }, 90, 3600, false);
  assert.equal(store.leftAt({ id: 'c' }), 90);
  assert.deepEqual(saved, [[{ id: 'c' }, 90, 3600, false]]);
  assert.equal(told, 1);
  store.reached({ id: 'c' }, 0, 3600, false);
  assert.ok(!store.episodes.has('c'), 'as if it had never been begun');
});

test('an episode that is saved changes the marks next to it, wherever it is shown', async () => {
  const { store } = setup();
  const told = [];
  for (const kind of ['library', 'liked']) store.addEventListener(kind, () => told.push(kind));
  await store.save({ type: 'podcast', id: 'MPSP1' }, true);
  assert.deepEqual(told.splice(0), ['library']);
  await store.save({ type: 'track', id: 'ep1', kind: 'episode' }, true);
  assert.deepEqual(told, ['library', 'liked']);
  assert.ok(store.isSaved('ep1'));
});
