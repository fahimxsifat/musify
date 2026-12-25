// SPDX-License-Identifier: MIT
// Pictures to share, drawn in the colours of a cover: some lines of a song, or what somebody listened to.

const MOST_LINES = 6;
const SHEET = { width: 1080, edge: 96, cover: 168 }; // pixels
const INK = { light: ['#241c17', '#62564d'], dark: ['#f6efe8', '#b8aca1'] };

// The chosen lines always follow one another. A click beside them adds a line, a click on the first or the last one
// takes it away, and a click anywhere else starts there.
class LinePicker {
  constructor(lyrics, first) {
    this.lyrics = lyrics;
    this.lines = [...lyrics.lines.querySelectorAll('.lyric, .lyric-plain')].filter((line) => line.dataset.text);
    this.go = h('button.pill.strong', { type: 'button', onclick: () => shareLines(lyrics.track, this.chosen()).then((done) => done && this.leave()) }, tr('Make the picture'));
    this.bar = h('div.picking', h('span', plural(MOST_LINES, 'Choose up to {n} line', 'Choose up to {n} lines')), h('button.pill', { type: 'button', onclick: () => this.leave() }, tr('Cancel')), this.go);
    this.signal = new AbortController();
    lyrics.element.prepend(this.bar);
    lyrics.element.classList.add('choosing');
    const listen = { signal: this.signal.signal, capture: true }; // before the lines lead to their place in the song
    lyrics.lines.addEventListener('click', (event) => this.click(event), listen);
    lyrics.lines.addEventListener('keydown', (event) => {
      if (event.target.matches('.lyric-plain') && ['Enter', ' '].includes(event.key)) this.click(event);
    }, listen);
    for (const line of this.lines) if (line.matches('.lyric-plain')) { line.tabIndex = 0; line.role = 'button'; }
    this.from = this.to = Math.max(0, this.lines.indexOf(first));
    this.draw();
  }

  click(event) {
    const at = this.lines.indexOf(event.target.closest('.lyric, .lyric-plain'));
    if (at < 0) return;
    event.preventDefault();
    event.stopPropagation();
    const room = this.to - this.from + 1 < MOST_LINES;
    if (at === this.from - 1 && room) this.from = at;
    else if (at === this.to + 1 && room) this.to = at;
    else if (at === this.from && at < this.to) this.from++;
    else if (at === this.to && at > this.from) this.to--;
    else this.from = this.to = at;
    this.draw();
  }

  chosen() { return this.lines.slice(this.from, this.to + 1).map((line) => line.dataset.text); }

  draw() {
    this.lines.forEach((line, i) => {
      line.ariaPressed = i >= this.from && i <= this.to;
      line.classList.toggle('picked', i >= this.from && i <= this.to);
    });
  }

  leave() {
    this.signal.abort();
    this.bar.remove();
    this.lyrics.element.classList.remove('choosing');
    for (const line of this.lines) {
      line.classList.remove('picked');
      line.ariaPressed = null;
      if (line.matches('.lyric-plain')) { line.removeAttribute('tabindex'); line.role = null; }
    }
    this.lyrics.picking = null;
  }
}

// As much of a text as there is room for.
function cutOff(pen, text, room) {
  if (pen.measureText(text).width <= room) return text;
  const signs = segments(text, 'grapheme');
  const part = () => `${signs.join('').trimEnd()}…`;
  while (signs.length > 1 && pen.measureText(part()).width > room) signs.pop();
  return part();
}

// Breaks a text into lines that fit, between words where that is possible.
function wrapped(pen, text, width) {
  const fits = (part) => pen.measureText(part.trimEnd()).width <= width;
  const lines = [''];
  const add = (part) => lines.push(lines.at(-1) && !fits(lines.at(-1) + part) ? part : lines.pop() + part);
  for (const word of segments(text, 'word')) {
    if (!fits(word) && lines.at(-1)) lines.push('');
    (fits(word) ? [word] : segments(word, 'grapheme')).forEach(add);
  }
  return lines.map((line) => line.trim());
}

const pictureOf = async (url, pixels) => {
  const picture = h('img', { crossOrigin: 'anonymous', src: sized(url, pixels) });
  await picture.decode();
  return picture;
};

// What a picture is drawn on, in a quiet version of a cover's colour. `way` is 1 if it goes from left to right, and -1 from
// right to left. Its x begins where one begins to read.
class Sheet {
  constructor(colour, way = ONWARD) {
    this.way = way;
    const dark = isDark();
    const soft = colour && softened(colour, dark);
    [this.ink, this.quiet] = INK[dark ? 'dark' : 'light'];
    this.ground = soft ? `rgb(${soft})` : dark ? '#1e1916' : '#fcfaf7';
    this.canvas = h('canvas', { width: SHEET.width, height: 10 });
    this.pen = this.canvas.getContext('2d');
  }

  font(weight, size) { this.pen.font = fontFor(weight, size); }

  // Until then it can only be measured on.
  begin(height) {
    this.canvas.height = Math.round(height);
    this.pen.fillStyle = this.ground;
    this.pen.fillRect(0, 0, this.canvas.width, this.canvas.height);
  }

  // One line of text, cut off where it would leave its `room`.
  write(words, x, y, { weight = 500, size = 34, colour = this.quiet, room = SHEET.width - SHEET.edge - x, centred = false } = {}) {
    this.font(weight, size);
    this.pen.fillStyle = colour;
    const text = cutOff(this.pen, words, room);
    this.put(text, centred ? x - this.pen.measureText(text).width / 2 : x, y);
  }

  put(text, x, y) {
    this.pen.direction = wayOf(text) > 0 ? 'ltr' : 'rtl';
    this.pen.textAlign = this.way > 0 ? 'left' : 'right';
    this.pen.fillText(text, this.way > 0 ? x : SHEET.width - x, y);
  }

  // A cover, or nothing but its outline if there is none.
  place(picture, from, y, side, round) {
    const { pen } = this;
    const x = this.way > 0 ? from : SHEET.width - from - side;
    pen.save();
    pen.beginPath();
    pen.roundRect(x, y, side, side, round);
    pen.clip();
    pen.fillStyle = this.ink;
    pen.globalAlpha = 0.12;
    pen.fillRect(x, y, side, side);
    pen.globalAlpha = 1;
    if (picture) {
      const part = Math.min(picture.naturalWidth, picture.naturalHeight);
      pen.drawImage(picture, (picture.naturalWidth - part) / 2, (picture.naturalHeight - part) / 2, part, part, x, y, side, side);
    }
    pen.restore();
  }
}

async function lineCard(track, lines) {
  const sheet = new Sheet(track.thumb && await colourOf(track.thumb).catch(() => null), wayOf(lines.join(' ')));
  const { pen, ink } = sheet;
  const picture = track.thumb && await pictureOf(track.thumb, 2 * SHEET.cover).catch(() => null);
  const size = lines.join('').length > 160 ? 52 : 64;
  sheet.font(800, size);
  const text = lines.map((words) => wrapped(pen, words, SHEET.width - 2 * SHEET.edge));
  const [step, gap] = [size * 1.28, size * 0.42];
  sheet.begin(SHEET.edge * 2 + SHEET.cover + 84 + text.flat().length * step + (text.length - 1) * gap);
  if (picture) sheet.place(picture, SHEET.edge, SHEET.edge, SHEET.cover, 20);
  const left = SHEET.edge + (picture ? SHEET.cover + 36 : 0);
  sheet.write(track.title, left, SHEET.edge + SHEET.cover / 2 - 6, { weight: 700, size: 44, colour: ink });
  sheet.write(names(track.artists), left, SHEET.edge + SHEET.cover / 2 + 46);
  pen.fillStyle = ink;
  sheet.font(800, size);
  let y = SHEET.edge + SHEET.cover + 84 + size * 0.8;
  for (const words of text) {
    for (const part of words) { sheet.put(part, SHEET.edge, y); y += step; }
    y += gap;
  }
  return sheet.canvas;
}

const asPng = (canvas) => canvas.toDataURL('image/png').split(',')[1];
const savePicture = (canvas, name) => desk.savePicture(asPng(canvas), `${name}.png`).catch(complain);
const copyPicture = (canvas) => desk.copyPicture(asPng(canvas)).then(() => toast(tr('Picture copied')), complain);

// Shows the picture, and saves or copies it. Says whether something was done with it.
async function shareLines(track, lines) {
  const canvas = await lineCard(track, lines);
  const answer = await askFor({ title: tr('Share these lines'), picture: canvas, fields: [], button: tr('Save'), other: tr('Copy') });
  if (!answer) return false;
  await (answer.other ? copyPicture(canvas) : savePicture(canvas, track.title));
  return true;
}
