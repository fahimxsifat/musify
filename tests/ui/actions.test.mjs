import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { isOnline, isInAccount, LIKED, LOCAL } = load(['format.js', 'actions.js'], ['isOnline', 'isInAccount', 'LIKED', 'LOCAL'], { player: {}, store: {} });

test('only what the catalogue has can be shared', () => {
  assert.ok(isOnline({ type: 'album', id: 'MPREb_1' }));
  for (const mine of [LIKED, LOCAL, { type: 'playlist', id: 'mine:1', mine: true }, { type: 'track', id: 'local:0011', source: 'local' }, { type: 'album', id: 'local-album:00' }]) {
    assert.ok(!isOnline(mine), mine.id);
  }
});

test("the listener's own playlists are on this computer or in their account", () => {
  const there = { type: 'playlist', id: 'PLtrip', mine: true };
  assert.ok(isInAccount(there) && !isOnline(there), 'which others may not be allowed to see');
  assert.ok(!isInAccount({ type: 'playlist', id: 'mine:1', mine: true }));
  assert.ok(!isInAccount({ type: 'playlist', id: 'PLabc' }) && isOnline({ type: 'playlist', id: 'PLabc' }));
});

test("a song is not taken for a file because of how its address begins", () => {
  for (const id of ['mineCrAft01', 'localHero_1', 'likedThis_1']) assert.ok(isOnline({ type: 'track', id }), id);
});
