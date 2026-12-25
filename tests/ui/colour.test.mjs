import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { mainColour, headerColour, softened, contrast } = load(['colour.js'], ['mainColour', 'headerColour', 'softened', 'contrast']);
const LOUD = [[255, 255, 0], [255, 255, 255], [0, 0, 0], [255, 0, 0], [0, 255, 0], [0, 0, 255], [127, 127, 127]];
const pixels = (...groups) => groups.flatMap(([n, r, g, b, a = 255]) => Array.from({ length: n }, () => [r, g, b, a]).flat());

test('the main colour of a cover is its strongest colour, not its background', () => {
  const [r, g, b] = mainColour(pixels([500, 12, 12, 12], [300, 250, 250, 250], [120, 200, 40, 30], [40, 30, 60, 190]));
  assert.ok(r > 150 && g < 90 && b < 90, `${r},${g},${b}`);
});

test('a black and white cover gives a neutral colour', () => {
  const [r, g, b] = mainColour(pixels([500, 20, 20, 20], [500, 230, 230, 230]));
  assert.ok(Math.max(r, g, b) - Math.min(r, g, b) < 12);
});

test('see-through pixels do not count', () => {
  const [r, , b] = mainColour(pixels([900, 255, 0, 0, 0], [50, 20, 40, 200]));
  assert.ok(b > r);
  assert.equal(mainColour(pixels([10, 0, 0, 0, 0])), null);
});

test('text stays readable on every header colour, in both themes', () => {
  for (const colour of LOUD) {
    assert.ok(contrast(headerColour(colour, true), [246, 239, 232]) >= 4.5, `dark ${colour}`);
    assert.ok(contrast(headerColour(colour, false), [36, 28, 23]) >= 4.5, `light ${colour}`);
  }
});

// Every hue there is, strong and weak, light and dark.
const HUES = [];
for (const high of [255, 140, 60]) for (const low of [0, 0.5, 0.75]) for (let hue = 0; hue < 360; hue += 10) {
  const part = (n) => { const k = (n + hue / 30) % 12; return high * (1 - (1 - low) * (0.5 + 0.5 * Math.max(-1, Math.min(k - 3, 9 - k, 1)))); };
  HUES.push([part(0), part(8), part(4)].map(Math.round));
}

test('on a softened colour even the quieter words can be read, in both themes', () => {
  for (const colour of [...LOUD, ...HUES]) {
    const [dark, light] = [softened(colour, true), softened(colour, false)];
    if (dark) assert.ok(contrast(dark, [184, 172, 161]) >= 4.5, `dark ${colour}`);
    if (light) assert.ok(contrast(light, [98, 86, 77]) >= 4.5, `light ${colour}`);
  }
});

test('a softened colour is still the same colour', () => {
  const [r, g, b] = softened([240, 60, 40], false);
  assert.ok(r > g * 1.12 && r > b * 1.12, `${r},${g},${b}`);
  const [r2, g2, b2] = softened([20, 90, 160], true);
  assert.ok(b2 > r2 * 1.5 && b2 > g2 * 1.2, `${r2},${g2},${b2}`);
});

test('softened colours are all equally light', () => {
  for (const dark of [true, false]) {
    const against = dark ? [246, 239, 232] : [36, 28, 23];
    const all = HUES.map((colour) => softened(colour, dark)).filter(Boolean).map((colour) => contrast(colour, against));
    assert.ok(all.length > 200 && Math.max(...all) / Math.min(...all) < 1.25, `${Math.min(...all)} to ${Math.max(...all)}`);
  }
});

test('grey, black and white have no colour to give', () => {
  for (const colour of [[0, 0, 0], [128, 128, 128], [255, 255, 255], [40, 41, 39]]) assert.equal(softened(colour, true), null);
});

test('a header keeps the hue of its cover', () => {
  const [r, g, b] = headerColour([240, 60, 40], true);
  assert.ok(r > g * 1.8 && r > b * 1.8, `${r},${g},${b}`);
});

test('contrast is measured the standard way', () => {
  assert.equal(Math.round(contrast([0, 0, 0], [255, 255, 255])), 21);
  assert.equal(contrast([9, 9, 9], [9, 9, 9]), 1);
});
