// SPDX-License-Identifier: MIT
// Draws a short text, such as an address, as a QR code (ISO/IEC 18004) that a phone's camera can read,
// even if a seventh of it is hidden or dirty.

// By size, from 21 squares on a side in steps of 4: how many blocks the code consists of, and how many bytes each of them has
// for the text and for repairing it. (The correction level "M", up to the version that needs no more than this.)
const QR_BLOCKS = [[1, 16, 10], [1, 28, 16], [1, 44, 26], [2, 32, 18], [2, 43, 24], [4, 27, 16]];

// The pattern that is laid over the code so that it has no large areas in one colour.
const QR_MASKS = [
  (y, x) => (y + x) % 2, (y) => y % 2, (y, x) => x % 3, (y, x) => (y + x) % 3, (y, x) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2,
  (y, x) => (y * x) % 2 + (y * x) % 3, (y, x) => ((y * x) % 2 + (y * x) % 3) % 2, (y, x) => ((y + x) % 2 + (y * x) % 3) % 2,
]; // where it is 0, dark and light change places

// Rows of squares; true is dark. Around them has to be room of four squares.
function qrCode(text, mask = null) {
  const bytes = [...new TextEncoder().encode(text)];
  const version = 1 + QR_BLOCKS.findIndex(([blocks, room]) => bytes.length + 2 <= blocks * room);
  if (!version) throw new RangeError(tr('This is too long for a QR code'));
  const { squares, isFixed } = qrFrame(version);
  const size = squares.length;
  const written = qrBytes(bytes, ...QR_BLOCKS[version - 1]);

  // The bits go up and down in columns of two, from the right, around everything that is fixed.
  let n = 0;
  for (let right = size - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right--;
    for (let i = 0; i < size; i++) {
      const y = up ? size - 1 - i : i;
      for (const x of [right, right - 1]) {
        if (isFixed(y, x)) continue;
        squares[y][x] = (written[n >> 3] >> (7 - n % 8) & 1) === 1;
        n++;
      }
    }
  }

  const masked = (way) => {
    const rows = squares.map((row, y) => row.map((dark, x) => (isFixed(y, x) ? dark : dark !== (QR_MASKS[way](y, x) === 0))));
    signQr(rows, way);
    return rows;
  };
  if (mask !== null) return masked(mask);
  return QR_MASKS.map((_, way) => masked(way)).map((rows) => [qrTrouble(rows), rows]).sort((a, b) => a[0] - b[0])[0][1];
}

// What every code of this size has: the three large marks, a small one, and the dotted lines between them.
function qrFrame(version) {
  const size = 17 + 4 * version;
  const squares = Array.from({ length: size }, () => Array(size).fill(false));
  const fixed = Array.from({ length: size }, () => Array(size).fill(false));
  const set = (y, x, dark) => { if (y >= 0 && x >= 0 && y < size && x < size) { squares[y][x] = dark; fixed[y][x] = true; } };
  const mark = (y, x, reach, dark) => {
    for (let i = -reach; i <= reach; i++) for (let j = -reach; j <= reach; j++) set(y + i, x + j, dark(Math.max(Math.abs(i), Math.abs(j))));
  };
  for (let i = 0; i < size; i++) { set(6, i, i % 2 === 0); set(i, 6, i % 2 === 0); }
  for (const [y, x] of [[3, 3], [3, size - 4], [size - 4, 3]]) mark(y, x, 4, (ring) => ring < 2 || ring === 3);
  if (version > 1) mark(size - 7, size - 7, 2, (ring) => ring !== 1);
  signQr(squares, 0, (y, x) => { fixed[y][x] = true; });
  return { squares, isFixed: (y, x) => fixed[y][x] };
}

// Two times the same line of 15 squares next to the marks, which says how to read the rest.
function signQr(rows, mask, at = () => {}) {
  const size = rows.length;
  let rest = mask << 10;
  for (let bit = 14; bit >= 10; bit--) if (rest >> bit & 1) rest ^= 0x537 << (bit - 10);
  const line = (mask << 10 | rest) ^ 0x5412;
  for (let i = 0; i < 15; i++) {
    const dark = (line >> i & 1) === 1;
    const [y, x] = i < 8 ? [i < 6 ? i : i + 1, 8] : [8, i === 8 ? 7 : 14 - i];
    const [y2, x2] = i < 8 ? [8, size - 1 - i] : [size - 15 + i, 8];
    for (const [a, b] of [[y, x], [y2, x2]]) { rows[a][b] = dark; at(a, b); }
  }
  rows[size - 8][8] = true;
  at(size - 8, 8);
}

// ---- the text, and what repairs it

function qrBytes(bytes, blocks, room, repair) {
  // Every byte comes four bits late, because the kind of text is written with only four.
  const all = [4, bytes.length, ...bytes, 0].map((byte, i, list) => (i ? (list[i - 1] << 4 | byte >> 4) & 255 : 0)).slice(1);
  for (let i = 0; all.length < blocks * room; i++) all.push(i % 2 ? 17 : 236);
  const parts = Array.from({ length: blocks }, (_, i) => all.slice(i * room, (i + 1) * room));
  const mixed = (lists) => lists[0].flatMap((_, i) => lists.map((list) => list[i]));
  return [...mixed(parts), ...mixed(parts.map((part) => qrRepair(part, repair)))];
}

// Reed and Solomon's way: what is left when the bytes, as a polynomial, are divided by one that has the first powers of 2
// as its zeros. All of it in the field of 256 numbers.
const qrPowers = [1];
for (let i = 1; i < 255; i++) qrPowers.push(qrPowers[i - 1] << 1 ^ (qrPowers[i - 1] >> 7) * 285);
const qrTimes = (a, b) => (a && b ? qrPowers[(qrPowers.indexOf(a) + qrPowers.indexOf(b)) % 255] : 0);

function qrRepair(bytes, length) {
  let divisor = [1];
  for (let i = 0; i < length; i++) divisor = [...divisor, 0].map((n, k) => n ^ qrTimes(divisor[k - 1] || 0, qrPowers[i]));
  const rest = [...bytes, ...Array(length).fill(0)];
  for (let i = 0; i < bytes.length; i++) {
    const first = rest[i];
    divisor.forEach((n, k) => { rest[i + k] ^= qrTimes(n, first); });
  }
  return rest.slice(bytes.length);
}

// ---- how hard it is to read, by the rules of the standard

function qrTrouble(rows) {
  const size = rows.length;
  const columns = rows.map((_, x) => rows.map((row) => row[x]));
  let trouble = 0;
  for (const line of [...rows, ...columns]) {
    const text = line.map(Number).join('');
    for (const [run] of text.matchAll(/0{5,}|1{5,}/g)) trouble += run.length - 2;
    for (let i = 0; i + 11 <= size; i++) if (/^(10111010000|00001011101)/.test(text.slice(i, i + 11))) trouble += 40; // like a mark
  }
  let dark = 0;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      dark += rows[y][x];
      if (y && x && new Set([rows[y][x], rows[y - 1][x], rows[y][x - 1], rows[y - 1][x - 1]]).size === 1) trouble += 3;
    }
  }
  return trouble + 10 * Math.floor(Math.abs(dark / size ** 2 - 0.5) * 20);
}
