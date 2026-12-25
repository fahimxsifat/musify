import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const FLAT = Array(10).fill(0), BASS = [6, 5.5, 4, 2, 0, 0, 0, 0, 0, 0];
const HANDED = {
  sound: {
    bands: [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000], limit: 12,
    presets: [{ key: 'flat', name: 'Flat', levels: FLAT }, { key: 'bass', name: 'More bass', levels: BASS }],
  },
};
const { softly, levelAt, levelsOf, retuned, tunedAs, decibels, hertz } = load(
  ['equaliser.js'], ['softly', 'levelAt', 'levelsOf', 'retuned', 'tunedAs', 'decibels', 'hertz'], { HANDED });

// The height of a line between two points, at a share of the way.
const along = ([a, b, c, d], t) => (1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t ** 2 * c + t ** 3 * d;

test('the curve goes through every point', () => {
  const levels = [3, -2, 5, 5, -12, 12, 0, 1, 1, -4];
  const parts = softly(levels);
  assert.equal(parts.length, 9);
  parts.forEach((part, i) => { assert.equal(part[0], levels[i]); assert.equal(part[3], levels[i + 1]); });
});

test('between two points it never goes further up or down than they are', () => {
  for (const levels of [[12, -12, 12, -12, 12, -12, 12, -12, 12, -12], BASS, [0, 0, 12, 0, 0, 1, 12, 12, 3, 0]]) {
    for (const part of softly(levels)) {
      const [low, high] = [Math.min(part[0], part[3]), Math.max(part[0], part[3])];
      for (let t = 0; t <= 1; t += 0.05) assert.ok(along(part, t) >= low - 1e-9 && along(part, t) <= high + 1e-9);
    }
  }
});

test('it has no corners', () => {
  const parts = softly([0, 2, 5, 9, 12, 7, 6, 1, -3, -4]);
  for (let i = 1; i < parts.length; i++) assert.ok(Math.abs((parts[i - 1][3] - parts[i - 1][2]) - (parts[i][1] - parts[i][0])) < 1e-9);
});

test('a flat curve is a straight line', () => {
  for (const part of softly(FLAT)) assert.deepEqual(part, [0, 0, 0, 0]);
});

test('where the mouse is, is a level in steps of half a decibel', () => {
  assert.equal(levelAt(0.5), 0);
  assert.equal(levelAt(0), 12);
  assert.equal(levelAt(1), -12);
  assert.equal(levelAt(-3), 12, 'also when it left the picture');
  assert.equal(levelAt(0.5 - 4 / 26), 4);
  assert.equal(levelAt(0.5 - 4.4 / 26), 4.5);
});

test('the middle is easy to find again', () => {
  assert.equal(levelAt(0.5 - 0.7 / 26), 0);
  assert.equal(levelAt(0.5 + 0.7 / 26), 0);
  assert.equal(levelAt(0.5 + 1.1 / 26), -1);
});

test('pulling at a preset makes a curve of your own out of it', () => {
  const sound = { preset: 'bass', own: FLAT };
  assert.deepEqual(levelsOf(sound), BASS);
  const own = [...BASS];
  own[9] = 3;
  assert.deepEqual(retuned(sound, 9, 3), { preset: 'own', own });
  assert.deepEqual(levelsOf(retuned(sound, 9, 3)), own);
  assert.deepEqual(BASS, [6, 5.5, 4, 2, 0, 0, 0, 0, 0, 0], 'the preset itself stays');
});

test('a curve that was pulled back to the middle is flat', () => {
  const almost = [0, 0, 0, 0, 2, 0, 0, 0, 0, 0];
  assert.deepEqual(retuned({ preset: 'own', own: almost }, 4, 0), { preset: 'flat', own: FLAT });
});

test('what the curve is called', () => {
  assert.equal(tunedAs({ preset: 'bass', own: FLAT }), 'More bass');
  assert.equal(tunedAs({ preset: 'own', own: BASS }), 'Your own');
});

test('levels and frequencies in words', () => {
  assert.deepEqual([4, -3.5, 0, 12].map(decibels), ['+4 dB', '−3.5 dB', '0 dB', '+12 dB']);
  assert.deepEqual([31, 500, 1000, 16000].map(hertz), ['31 Hz', '500 Hz', '1 kHz', '16 kHz']);
});
