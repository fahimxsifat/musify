import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Casting } = load(['casting.js'], ['Casting'], { explain: (problem) => problem.message });
const LIVING = { id: 'screen-1', name: 'Living room TV', devices: [] };
const KITCHEN = { id: 'screen-2', name: 'Kitchen TV', devices: [] };
const ATTIC = { id: null, name: 'Attic', devices: ['dial:a', 'cast:a'] }; // found in the network
const OWN_ATTIC = { ...ATTIC, id: 'screen-3' }; // the same after it was used

// `log` is everything that happened to the player and to the connection, in its order.
function setup({ known = [], playing = true, ready = () => [], link = () => ({ id: LIVING.id, name: LIVING.name }), find = () => [], wake = () => ({ id: 'screen-3', name: 'Attic' }) } = {}) {
  const log = [];
  const player = {
    playing,
    goToTv() { log.push('go to the TV'); },
    comeHome(how) { log.push(`come home${how?.play === false ? ' and wait' : ''}`); if (how?.play === false) player.playing = false; },
    play() { log.push('play'); player.playing = true; },
    hearLevel: (volume, muted) => log.push(`level ${volume}${muted ? ' muted' : ''}`),
    engines: { screen: { hear: (news) => log.push(news) } },
  };
  const casting = new Casting({
    player, known, notify: (text) => log.push(`say ${text}`), keep: (tvs) => log.push(`keep ${tvs.map((tv) => tv.name).join(', ')}`),
    api: {
      link: async (code) => link(code), ready: async (tvs) => ready(tvs), find: async () => find(),
      wake: async (devices) => { log.push(`wake ${devices.join(', ')}`); return wake(devices); },
    },
    wire: { open: (tv) => log.push(`open ${tv.id}`), close: () => log.push('close') },
  });
  let changes = 0;
  casting.onChange = () => { changes += 1; };
  const told = () => log.splice(0);
  // The TV answers.
  const comes = (tv = LIVING, name = tv.name) => casting.hear({ on: true, tv: tv.id, name });
  const goes = (tv = LIVING, text = 'Gone') => casting.hear({ on: false, tv: tv.id, text });
  return { casting, player, told, comes, goes, changes: () => changes };
}

test('the music goes over as soon as the TV answers', () => {
  const { casting, told, comes, changes } = setup({ known: [LIVING] });
  casting.connect(LIVING);
  assert.deepEqual([casting.on, casting.calling, casting.name, changes()], [false, true, 'Living room TV', 1]);
  assert.deepEqual(told(), ['open screen-1']);
  comes();
  assert.deepEqual([casting.on, casting.calling, changes()], [true, false, 2]);
  assert.deepEqual(told(), ['go to the TV']);
  casting.connect(LIVING);
  assert.deepEqual(told(), [], 'it is there already');
});

test('a TV that does not answer changes nothing', () => {
  const { casting, told, goes } = setup();
  casting.connect(LIVING);
  told();
  goes();
  assert.deepEqual([casting.on, casting.calling, casting.name], [false, false, undefined]);
  assert.deepEqual(told(), ['say Gone']);
});

test('when the TV is lost, the music waits here', () => {
  const { casting, told, comes, goes } = setup();
  casting.connect(LIVING);
  comes();
  told();
  goes();
  assert.equal(casting.on, false);
  assert.deepEqual(told(), ['come home and wait', 'say Gone']);
});

test('back to this computer', () => {
  const { casting, told, comes } = setup();
  casting.leave();
  assert.deepEqual(told(), []);
  casting.connect(LIVING);
  comes();
  told();
  casting.leave();
  assert.deepEqual([casting.on, casting.name], [false, undefined]);
  assert.deepEqual(told(), ['come home', 'close'], 'the TV hears that it is to stop before the goodbye');
});

test('somebody changes their mind while the TV is called', () => {
  const { casting, told, comes } = setup();
  casting.connect(LIVING);
  casting.leave();
  assert.deepEqual(told(), ['open screen-1', 'close']);
  comes();
  assert.deepEqual([casting.on, told()], [false, []], 'its answer comes too late');
});

test('from one TV to another', () => {
  const { casting, player, told, comes, goes } = setup();
  casting.connect(LIVING);
  comes();
  told();
  casting.connect(KITCHEN);
  assert.deepEqual([casting.on, casting.name], [false, 'Kitchen TV']);
  assert.deepEqual(told(), ['come home and wait', 'open screen-2']);
  comes(LIVING);
  goes(LIVING);
  assert.deepEqual([casting.calling, told()], [true, []], 'news from the first one is old');
  comes(KITCHEN);
  assert.deepEqual(told(), ['keep Kitchen TV, Living room TV', 'go to the TV', 'play']);
  player.playing = false;
  casting.connect(LIVING);
  comes(LIVING);
  assert.deepEqual(told(), ['come home and wait', 'open screen-1', 'keep Living room TV, Kitchen TV', 'go to the TV'], 'what is paused stays so');
});

test('what the TV says goes to the player', () => {
  const { casting, told, comes } = setup();
  casting.hear({ kind: 'playing', id: 'a', pos: 1, dur: 200 });
  casting.connect(LIVING);
  told();
  casting.hear({ volume: 50, muted: false });
  assert.deepEqual(told(), []);
  comes();
  told();
  casting.hear({ kind: 'playing', id: 'a', pos: 1, dur: 200 });
  casting.hear({ advert: true, skip: false });
  casting.hear({ volume: 35, muted: true });
  assert.deepEqual(told(), [{ kind: 'playing', id: 'a', pos: 1, dur: 200 }, { advert: true, skip: false }, 'level 0.35 muted']);
});

test('a TV that cannot be reached for a moment', () => {
  const { casting, told, comes, changes } = setup();
  casting.connect(LIVING);
  comes();
  told();
  const before = changes();
  casting.hear({ missing: true });
  assert.deepEqual([casting.missing, casting.on, changes() - before], [true, true, 1]);
  casting.hear({ missing: false });
  assert.equal(casting.missing, false);
  assert.deepEqual(told(), [{ missing: true }, { missing: false }]);
  casting.hear({ missing: true });
  casting.leave();
  casting.connect(LIVING);
  assert.equal(casting.missing, false);
});

test('a code links a TV, which is remembered', async () => {
  const { casting, told } = setup({ known: [KITCHEN, { ...LIVING, name: 'An old name' }], link: (code) => (code === '123' ? LIVING : null) });
  assert.deepEqual(await casting.link('123'), LIVING);
  assert.deepEqual(casting.known, [LIVING, KITCHEN]);
  assert.deepEqual(told(), ['keep Living room TV, Kitchen TV']);
});

test('the one that played last comes first, under the name that it has now', () => {
  const { casting, told, comes } = setup({ known: [KITCHEN, LIVING] });
  casting.connect(LIVING);
  told();
  comes(LIVING, 'Big TV');
  assert.deepEqual(casting.known, [{ ...LIVING, name: 'Big TV' }, KITCHEN]);
  assert.equal(casting.name, 'Big TV');
  assert.deepEqual(told(), ['keep Big TV, Kitchen TV', 'go to the TV']);
  comes(LIVING, 'Big TV');
  assert.deepEqual(told(), [], 'and nothing is kept twice');
  comes(LIVING, 'Bigger TV');
  assert.deepEqual([casting.name, told()], ['Bigger TV', ['keep Bigger TV, Kitchen TV']]);
});

test('a TV can be forgotten', () => {
  const { casting, told, comes } = setup({ known: [LIVING, KITCHEN] });
  casting.forget(KITCHEN);
  assert.deepEqual([casting.known, told()], [[LIVING], ['keep Living room TV']]);
  casting.connect(LIVING);
  comes();
  told();
  casting.forget(LIVING);
  assert.deepEqual([casting.known, told()], [[], ['come home', 'close', 'keep ']]);
});

test('which TVs have YouTube open right now', async () => {
  let there = ['screen-1'];
  const { casting, changes } = setup({ known: [LIVING, KITCHEN], ready: (tvs) => { assert.deepEqual(tvs, [LIVING, KITCHEN]); return there; } });
  assert.deepEqual([casting.isOpen(LIVING), casting.isOpen(KITCHEN)], [null, null], 'nobody knows yet');
  await casting.look();
  assert.deepEqual([casting.isOpen(LIVING), casting.isOpen(KITCHEN)], [true, false]);
  assert.ok(changes());
  there = [];
  await casting.look();
  assert.equal(casting.isOpen(LIVING), false);
  await setup({ ready: () => assert.fail('without any TV there is nothing to ask') }).casting.look();
});

test('when nobody can say which TVs are open, that is what the listener reads', async () => {
  let wrong = true;
  const { casting } = setup({ known: [LIVING], ready: () => { if (wrong) throw new Error('no net'); return ['screen-1']; } });
  await casting.look();
  assert.deepEqual([casting.isOpen(LIVING), casting.problem.message], [null, 'no net']);
  wrong = false;
  await casting.look();
  assert.deepEqual([casting.isOpen(LIVING), casting.problem], [true, null]);
});

test('after the page had to be loaded again, it goes on there', () => {
  const { casting, told, comes } = setup({ playing: false });
  casting.resume(LIVING, true);
  assert.deepEqual([casting.calling, told()], [true, ['open screen-1']]);
  comes();
  assert.deepEqual(told(), ['keep Living room TV', 'go to the TV', 'play']);
  const paused = setup({ playing: false });
  paused.casting.resume(LIVING, false);
  paused.comes();
  assert.ok(!paused.told().includes('play'));
});

// A promise that is kept when somebody says so.
function later() {
  const promise = {};
  promise.then = new Promise((keep, fail) => Object.assign(promise, { keep, fail }));
  return promise;
}

const names = (casting) => casting.tvs.map((tv) => tv.name);

test('TVs in the network turn up one after the other', async () => {
  const search = later();
  const { casting, changes } = setup({ known: [LIVING], find: () => search.then });
  const looked = casting.look();
  assert.deepEqual([casting.looking, names(casting)], [true, ['Living room TV']]);
  const before = changes();
  casting.meet([ATTIC]);
  assert.deepEqual([names(casting), changes() - before], [['Living room TV', 'Attic'], 1]);
  search.keep([{ id: null, name: 'Aardvark', devices: ['dial:z'] }, ATTIC]);
  await looked;
  assert.deepEqual([casting.looking, names(casting)], [false, ['Living room TV', 'Attic', 'Aardvark']], 'nothing jumps away from under the pointer');
});

test('one that does not answer any more is gone after the search', async () => {
  const { casting } = setup({ find: () => answers.shift() });
  const answers = [[ATTIC, { id: null, name: 'Bedroom', devices: ['dial:b'] }], [{ id: null, name: 'Bedroom', devices: ['dial:b'] }]];
  await casting.look();
  assert.deepEqual(names(casting), ['Attic', 'Bedroom']);
  await casting.look();
  assert.deepEqual(names(casting), ['Bedroom']);
});

test('there is one search at a time', async () => {
  let searches = 0;
  const { casting } = setup({ find: () => { searches += 1; return []; } });
  await Promise.all([casting.look(), casting.look()]);
  assert.equal(searches, 1);
  await casting.look();
  assert.equal(searches, 2);
});

test('a search that fails finds nobody', async () => {
  const { casting } = setup({ known: [LIVING], find: () => { throw new Error('no network'); } });
  await casting.look();
  assert.deepEqual([casting.looking, names(casting), casting.problem], [false, ['Living room TV'], null]);
});

test('a TV with two ways to it is one TV, also when they turn up one after the other', async () => {
  const { casting } = setup();
  casting.meet([{ id: null, name: 'Attic TV', devices: ['cast:a'] }]);
  casting.meet([ATTIC]);
  assert.deepEqual(casting.tvs, [ATTIC]);
});

test('a known TV that is found is one TV, with the name that it has in the network', async () => {
  for (const known of [{ ...OWN_ATTIC, name: 'Old name' }, { ...OWN_ATTIC, name: 'YouTube on TV', devices: [] }]) {
    const { casting } = setup({ known: [LIVING, known] });
    casting.meet([known.devices.length ? ATTIC : OWN_ATTIC]);
    assert.deepEqual(casting.tvs, [LIVING, OWN_ATTIC]);
  }
});

test('whether a known TV is there', async () => {
  const search = later();
  const { casting } = setup({ known: [LIVING, OWN_ATTIC], find: () => search.then, ready: () => ['screen-1'] });
  assert.deepEqual([LIVING, OWN_ATTIC].map((tv) => casting.isThere(tv)), [null, null]);
  const looked = casting.look();
  await new Promise(setImmediate);
  assert.deepEqual([LIVING, OWN_ATTIC].map((tv) => casting.isThere(tv)), [true, null], 'it may still answer');
  search.keep([]);
  await looked;
  assert.deepEqual([LIVING, KITCHEN, OWN_ATTIC].map((tv) => casting.isThere(tv)), [true, false, false]);
  casting.meet([ATTIC]);
  assert.equal(casting.isThere(OWN_ATTIC), true);
});

test('YouTube opens on a TV that was found, and then the music goes over', async () => {
  const waking = later();
  const { casting, told, comes } = setup({ wake: () => waking.then });
  casting.meet([ATTIC]);
  const connected = casting.connect(ATTIC);
  assert.deepEqual([casting.calling, casting.name], [true, 'Attic']);
  assert.deepEqual(told(), ['close', 'wake dial:a, cast:a']);
  casting.connect(ATTIC);
  assert.deepEqual(told(), [], 'it is being called already');
  waking.keep({ id: 'screen-3', name: 'Attic' });
  await connected;
  assert.deepEqual(told(), ['open screen-3']);
  comes(OWN_ATTIC, 'YouTube on TV');
  assert.deepEqual([casting.on, casting.name, casting.known], [true, 'Attic', [OWN_ATTIC]], 'the network knows its name better');
  assert.deepEqual(told(), ['keep Attic', 'go to the TV']);
  assert.deepEqual(casting.tvs, [OWN_ATTIC]);
});

test('a known TV that has YouTube open is not woken up', async () => {
  const { casting, told } = setup({ known: [OWN_ATTIC], ready: () => ['screen-3'] });
  await casting.look();
  casting.connect(casting.tvs[0]);
  assert.deepEqual(told(), ['open screen-3']);
});

test('a TV where YouTube does not open', async () => {
  const { casting, told } = setup({ wake: () => { throw new Error('It does not want to'); } });
  await casting.connect(ATTIC);
  assert.deepEqual([casting.calling, casting.on, told()], [false, false, ['close', 'wake dial:a, cast:a', 'say It does not want to']]);
});

test('somebody changes their mind while a TV wakes up', async () => {
  for (const ends of ['keep', 'fail']) {
    const waking = later();
    const { casting, told, comes } = setup({ wake: () => waking.then });
    const connected = casting.connect(ATTIC);
    if (ends === 'keep') casting.leave(); else { casting.connect(LIVING); comes(); }
    told();
    waking[ends](ends === 'keep' ? { id: 'screen-3', name: 'Attic' } : new Error('It does not want to'));
    await connected;
    assert.deepEqual([casting.name, told()], [ends === 'keep' ? undefined : 'Living room TV', []]);
  }
});

test('from one TV to one that sleeps', async () => {
  const { casting, told, comes } = setup();
  casting.connect(LIVING);
  comes();
  told();
  await casting.connect(ATTIC);
  comes(OWN_ATTIC);
  assert.deepEqual(told(), ['come home and wait', 'close', 'wake dial:a, cast:a', 'open screen-3', 'keep Attic, Living room TV', 'go to the TV', 'play']);
});

test('a TV that is another screen today stays one TV', async () => {
  const { casting, comes } = setup({ known: [OWN_ATTIC, LIVING], wake: () => ({ id: 'screen-9', name: 'Attic' }) });
  await casting.connect(casting.tvs[0]);
  comes({ ...OWN_ATTIC, id: 'screen-9' });
  assert.deepEqual(casting.known, [{ ...OWN_ATTIC, id: 'screen-9' }, LIVING]);
});

test('the ways to a TV are not forgotten when it is linked with a code or the page is loaded again', async () => {
  const { casting, told } = setup({ known: [LIVING, OWN_ATTIC], link: () => ({ id: 'screen-3', name: 'YouTube on TV' }) });
  assert.deepEqual(await casting.link('123'), OWN_ATTIC);
  assert.deepEqual(casting.known, [OWN_ATTIC, LIVING]);
  told();
  casting.resume({ id: 'screen-3', name: 'YouTube on TV' }, true);
  assert.deepEqual([casting.tv, told()], [OWN_ATTIC, ['open screen-3']], 'it is awake');
  casting.leave();
  told();
  casting.connect(OWN_ATTIC, true);
  assert.deepEqual(told(), ['open screen-3'], 'who sees the code there has opened YouTube');
});

test('one that was found is forgotten as well, and turns up again', () => {
  const { casting, told } = setup({ known: [OWN_ATTIC] });
  casting.meet([ATTIC]);
  casting.forget(casting.tvs[0]);
  assert.deepEqual([casting.known, casting.tvs, told()], [[], [ATTIC], ['keep ']]);
});
