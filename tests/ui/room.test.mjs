import assert from 'node:assert/strict';
import test from 'node:test';
import { load } from './load.mjs';

const { roomFor } = load(['room.js'], ['roomFor']);
const WINDOW = { width: 1000, height: 700 };
const box = (left, top, width, height) => ({ left, top, right: left + width, bottom: top + height });
const FLOATING = box(620, 390, 356, 200);

test('it goes where it was asked for when nothing is in the way', () => {
  assert.deepEqual(roomFor({ x: 300, y: 200, width: 220, height: 300 }, WINDOW, null), { x: 300, y: 200, height: 300 });
  assert.deepEqual(roomFor({ x: 300, y: 200, width: 220, height: 300 }, WINDOW, FLOATING), { x: 300, y: 200, height: 300 });
});

test('it stays inside the window', () => {
  assert.deepEqual(roomFor({ x: 950, y: 650, width: 220, height: 300 }, WINDOW, null), { x: 772, y: 392, height: 300 });
  assert.deepEqual(roomFor({ x: -40, y: -9, width: 220, height: 300 }, WINDOW, null), { x: 8, y: 8, height: 300 });
});

test('it moves to the nearest side of the player', () => {
  assert.deepEqual(roomFor({ x: 600, y: 450, width: 220, height: 200 }, WINDOW, FLOATING), { x: 392, y: 450, height: 200 });
  assert.deepEqual(roomFor({ x: 700, y: 200, width: 220, height: 200 }, WINDOW, FLOATING), { x: 700, y: 182, height: 200 });
  const above = box(40, 60, 500, 280);
  assert.deepEqual(roomFor({ x: 450, y: 100, width: 220, height: 400 }, WINDOW, above), { x: 548, y: 100, height: 400 });
  assert.deepEqual(roomFor({ x: 200, y: 300, width: 220, height: 200 }, WINDOW, above), { x: 200, y: 348, height: 200 });
});

test('where nothing is high enough it gets the roomiest place and is made lower', () => {
  const small = { width: 360, height: 434 };
  assert.deepEqual(roomFor({ x: 330, y: 0, width: 236, height: 418 }, small, box(0, 0, 360, 200)), { x: 116, y: 208, height: 218 });
  assert.deepEqual(roomFor({ x: 330, y: 0, width: 236, height: 418 }, small, box(12, 126, 336, 200)), { x: 116, y: 8, height: 110 });
});
