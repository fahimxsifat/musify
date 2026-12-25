// SPDX-License-Identifier: MIT
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { cutOff, wrapped } = load(['format.js', 'share.js'], ['cutOff', 'wrapped']);
const signs = (text) => Array.from(new Intl.Segmenter('en', { granularity: 'grapheme' }).segment(text), ({ segment }) => segment);
const pen = { measureText: (text) => ({ width: signs(text).reduce((sum, sign) => sum + (sign.isWellFormed() ? 10 : 5), 0) }) }; // half an emoji is a narrow box

test('a text that fits stays as it is', () => {
  assert.equal(cutOff(pen, 'Road trip', 90), 'Road trip');
});

test('a longer one ends in dots, without a space before them', () => {
  assert.equal(cutOff(pen, 'Road trip', 80), 'Road tr…');
  assert.equal(cutOff(pen, 'Road trip', 60), 'Road…');
});

test('a sign that is made of several is never cut in two', () => {
  assert.equal(cutOff(pen, 'Us 👨‍👩‍👧 forever', 60), 'Us 👨‍👩‍👧…');
  assert.equal(cutOff(pen, 'Us 👨‍👩‍👧 forever', 45), 'Us…');
  assert.equal(cutOff(pen, 'Us 😀 forever', 45), 'Us…');
  assert.equal(cutOff(pen, 'गाने 🎧🎶', 40), 'गाने…');
});

test('at least one sign is left', () => {
  assert.equal(cutOff(pen, 'Road trip', 5), 'R…');
});

test('lines are broken between words, and long words where they have to be', () => {
  assert.deepEqual(wrapped(pen, 'one two three', 70), ['one two', 'three']);
  assert.deepEqual(wrapped(pen, 'a songwriter', 60), ['a', 'songwr', 'iter']);
  assert.deepEqual(wrapped(pen, 'songwriters', 60), ['songwr', 'iters']);
  assert.deepEqual(wrapped(pen, '', 60), ['']);
});
