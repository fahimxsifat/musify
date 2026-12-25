// The expected patterns were drawn by python3-qrcode 8.0.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { load } from './load.mjs';

const { qrCode } = load(['qr.js'], ['qrCode']);
const drawn = (rows) => rows.map((row) => row.map((dark) => (dark ? '#' : '.')).join('')).join('\n');
const print = (text) => createHash('sha256').update(text).digest('hex').slice(0, 12);

test('a short text is drawn as the standard says', () => {
  assert.equal(drawn(qrCode('Musify', 0)), `
#######..#..#.#######
#.....#.##....#.....#
#.###.#...###.#.###.#
#.###.#....##.#.###.#
#.###.#.#####.#.###.#
#.....#...##..#.....#
#######.#.#.#.#######
.........##..........
#.#.#.#...#.#...#..#.
#.####....##.#.#....#
...####..###.###.####
.#..#..##.####.##....
..#.#.#.#.##.###.#.#.
........##....##.#.#.
#######..#..#...##.##
#.....#..#....#....##
#.###.#.#...#.#....##
#.###.#..###.#..####.
#.###.#.#.##.######.#
#.....#..#####.##..#.
#######.####.####..##`.trim());
});

const LONGER = [
  ['http://10.0.0.2:6874/k7pm2-qxd9a', 29, ['db79b724e074', 'f16eb2e857c8', 'a28212fa012b', 'a48c80a6b573', 'ad73ab985a76', '2900387216f0', '6842dee3caa8', '0c40898ddfdb']],
  ['http://192.168.178.123:6874/k7pm2-qxd9a', 29, ['569d132ce596', '634a4a0f19b0', 'f518391dd061', 'f05015018145', '16380e16fb65', 'ddee81a9ae01', 'bc2e182b47ec', '81b823e686c3']],
  ['http://192.168.178.123:6874/k7pm2-qxd9a/and-more', 33, ['e9070b196ce8', '87f4bfef83f2', 'a6c1490242f6', '0dc5f53f16e2', '392c80ee0f9c', 'cc9b0e507033', '9f41ec1b4f7f', 'd21da4329463']],
  ['x'.repeat(84), 37, ['58570b2e1f9f', '922fb4c36177', '439492c0a67d', '167969bdc506', 'd58d91ef2903', '520a470760b9', '3ebb7c13397f', '88b19e9f7545']],
  ['Ä'.repeat(53), 41, ['bb56c2c89d80', 'c577ee7f11ef', 'fec58b1b13a6', '4da6e0d0c724', '83e051c30726', '7ef3fd5feb38', '8c5f9a87c772', 'ede524e7fb07']],
];

for (const [text, size, prints] of LONGER) {
  test(`every way to draw it is right: ${text.slice(0, 50)}`, () => {
    assert.equal(qrCode(text, 0).length, size);
    assert.deepEqual(prints.map((_, mask) => print(drawn(qrCode(text, mask)))), prints);
  });
}

test('it takes the way that is easiest to read', () => {
  const text = 'http://192.168.178.123:6874/k7pm2-qxd9a';
  const best = drawn(qrCode(text));
  const ways = Array.from({ length: 8 }, (_, mask) => drawn(qrCode(text, mask)));
  assert.ok(ways.includes(best));
  const share = [...best].filter((c) => c === '#').length / 29 ** 2;
  assert.ok(share > 0.45 && share < 0.55, `${share} of it is dark`);
});

test('what is too long is refused', () => {
  assert.throws(() => qrCode('x'.repeat(107)), /too long/);
  assert.equal(qrCode('x'.repeat(106)).length, 41);
});
