// SPDX-License-Identifier: MIT
// The page on a phone that is used as a remote. It shows what Musify tells it, and says what was pressed; ui/phones.js is the
// other end of the line. Nothing is guessed here: a button looks pressed as soon as Musify says so.

// What Musify told last.
const told = {
  song: null, play: { on: false, going: false, at: 0, length: 0, speed: 1 }, sound: { volume: 1, muted: false }, order: { shuffle: false, repeat: 'off', more: false },
  from: '', next: { songs: [], rest: 0 }, note: null, looks: null,
};
let since = 0; // when it told where the song is

const watching = []; // [parts of the news, what they are for]

// Does something now, and again whenever there is news about one of the `parts`.
function follow(parts, react) {
  watching.push([parts, react]);
  react();
}

function hear({ say: text, list, ...news }) {
  if (text) toast(text);
  if (list) answered(list);
  if ('play' in news) since = performance.now();
  Object.assign(told, news);
  for (const [parts, react] of watching) if (parts.some((part) => part in news)) react();
  if ('song' in news) document.documentElement.dataset.ready = 'yes';
}

// ---- the line to Musify

const PAUSES = [300, 1000, 2000, 4000, 8000]; // milliseconds before the next try
const PATIENCE = 6000; // with a line that doesn't open
const ANSWERS_WITHIN = 2500;
const WORRIED_AFTER = 900;
const TOO_MANY = 1008; // the number that a line is closed with then
const GONE = 404;

const TROUBLE = {
  gone: [tr("Musify can't be reached"), tr('Is it running, and are this phone and the computer in the same network?')],
  old: [tr('This code is no longer valid'), tr('On your computer, open the menu of Musify, choose “Phone remote…”, and scan the new one.')],
  full: [tr('Too many phones are connected'), tr('Close this page on another one, then try again.')],
};

const line = {
  socket: null,
  tries: 0,
  next: 0, // the timer of the next try
  worry: 0, // and the one until the trouble is shown

  open() {
    line.drop();
    line.worry ||= setTimeout(() => showTrouble('gone'), WORRIED_AFTER);
    line.again(PATIENCE);
    const socket = new WebSocket(`ws://${location.host}${location.pathname}live`);
    line.socket = socket;
    socket.onopen = () => { for (const { wish } of asked.values()) line.say(wish); };
    socket.onmessage = ({ data }) => { line.settled(); hear(JSON.parse(data)); };
    socket.onclose = ({ code }) => { line.socket = null; line.lost(code); };
  },

  drop() {
    if (!line.socket) return;
    line.socket.onopen = line.socket.onmessage = line.socket.onclose = null;
    line.socket.close();
    line.socket = null;
  },

  again(pause) {
    clearTimeout(line.next);
    line.next = setTimeout(line.open, pause);
  },

  // It works.
  settled() {
    line.tries = 0;
    clearTimeout(line.next);
    clearTimeout(line.worry);
    line.worry = 0;
    showTrouble(null);
  },

  async lost(code) {
    line.worry ||= setTimeout(() => showTrouble('gone'), WORRIED_AFTER);
    line.again(PAUSES[Math.min(line.tries++, PAUSES.length - 1)]);
    const status = code === TOO_MANY ? null : await fetch(location.pathname, { cache: 'no-store' }).then((page) => page.status, () => null);
    const why = code === TOO_MANY ? 'full' : status === GONE ? 'old' : null;
    if (!why || line.socket?.readyState === WebSocket.OPEN) return;
    line.drop(); // trying again wouldn't help
    line.settled();
    showTrouble(why);
  },

  // Somebody looks at the page again. The line may have died while the phone slept.
  wake() {
    if (line.socket?.readyState !== WebSocket.OPEN) { line.retry(); return; }
    line.say({ do: 'look' });
    line.again(ANSWERS_WITHIN);
  },

  retry() {
    line.tries = 0;
    line.open();
  },

  say(wish) { if (line.socket?.readyState === WebSocket.OPEN) line.socket.send(JSON.stringify(wish)); },
};

document.addEventListener('visibilitychange', () => { if (!document.hidden) line.wake(); });
addEventListener('pageshow', (event) => { if (event.persisted) line.wake(); });
addEventListener('online', () => line.wake());

const press = (what, more = {}) => line.say({ do: what, ...more });

// ---- questions that take a moment. Those without an answer are asked again on the next line.

const asked = new Map(); // number → {wish, use}
let turns = 0;

function ask(wish, use) {
  const turn = ++turns;
  asked.set(turn, { wish: { ...wish, turn }, use });
  line.say({ ...wish, turn });
  return () => asked.delete(turn);
}

function answered({ turn, ...list }) {
  const question = asked.get(turn);
  asked.delete(turn);
  question?.use(list);
}

// ---- small parts

function knob(name, picture, run, { size = 22, ...more } = {}) {
  return h('button.icon-button', { type: 'button', onclick: run, ...more, aria: { label: name, ...more.aria } }, icon(picture, size));
}

function redraw(button, name, picture) {
  button.setAttribute('aria-label', name);
  const shown = button.querySelector('.icon');
  if (shown.dataset.icon !== picture) shown.replaceWith(icon(picture, shown.getAttribute('width')));
}

function cover({ type, covers }, size) {
  const box = h('div.cover', { class: type });
  const standIn = () => { box.classList.remove('four'); box.replaceChildren(icon(STAND_INS[type] || 'music', Math.round(size * 0.4))); };
  if (!covers.length) { standIn(); return box; }
  box.classList.toggle('four', covers.length === 4);
  return put(box, covers.map((src) => h('img', { loading: 'lazy', decoding: 'async', src, alt: '', draggable: false, onerror: standIn })));
}

const words = (title, under) => h('div.lines', h('div.title', title), h('div.under', under));

function toast(text) {
  const message = h('div.toast', text);
  refill(toasts, message);
  setTimeout(() => message.remove(), 3500);
}

const THUMB = 16; // pixels, as in phone.css
const SETTLES_WITHIN = 1500; // milliseconds until Musify does what a finger wanted
const NEAR = 0.02;

// A line to drag along. Phones differ in what a finger can do with their own sliders, so it is followed here, and the slider
// inside is for keyboards and screen readers. `moved` hears every step, and `done` the last one. It grows the `way` one reads.
function slide(name, { step, way = ONWARD, moved = () => {}, done = () => {} }) {
  const input = h('input', { type: 'range', min: 0, max: 1, step: 'any', aria: { label: name } });
  const box = h('div.slide', input);
  let held = false;
  let wanted = null; // [where a finger left it, and until when that counts more than what Musify says]
  const draw = (value) => { input.value = value; box.style.setProperty('--at', value); };
  const to = (value, last) => { wanted = [value, performance.now() + SETTLES_WITHIN]; draw(value); (last ? done : moved)(value); };
  const under = (event) => {
    const { left, right, width } = box.getBoundingClientRect();
    return Math.max(0, Math.min(1, ((way > 0 ? event.clientX - left : right - event.clientX) - THUMB / 2) / (width - THUMB)));
  };
  const hold = (on) => { held = on; box.classList.toggle('held', on); };
  box.addEventListener('pointerdown', (event) => {
    if (input.disabled || !event.isPrimary) return;
    if (event.isTrusted) box.setPointerCapture(event.pointerId);
    hold(true);
    to(under(event));
  });
  box.addEventListener('pointermove', (event) => { if (held) to(under(event)); });
  box.addEventListener('pointerup', (event) => { if (held) { hold(false); to(under(event), true); } });
  box.addEventListener('pointercancel', () => { hold(false); wanted = null; });
  input.addEventListener('keydown', (event) => {
    const by = { ArrowRight: way, ArrowUp: 1, ArrowLeft: -way, ArrowDown: -1 }[event.key];
    if (!by) return;
    event.preventDefault();
    to(Math.max(0, Math.min(1, Number(input.value) + by * step())), true);
  });
  input.addEventListener('input', () => to(Number(input.value), true)); // a screen reader moves it by itself
  box.show = (value, on = true) => {
    input.disabled = !on;
    if (held || (wanted && performance.now() < wanted[1] && Math.abs(value - wanted[0]) > NEAR)) return;
    wanted = null;
    draw(value);
  };
  Object.defineProperty(box, 'wish', { get: () => (held || (wanted && performance.now() < wanted[1]) ? Number(input.value) : null) });
  box.says = (text) => input.setAttribute('aria-valuetext', text);
  return box;
}

// ---- what plays

const place = () => {
  const { at, going, speed, length } = told.play;
  return Math.min(length || Infinity, at + (going ? (performance.now() - since) / 1000 * speed : 0));
};

const isTalk = () => told.song?.type === 'episode';
const seek = (to) => press('seek', { value: Math.max(0, to), id: told.song.id });

function seekBar() {
  const elapsed = h('span.elapsed');
  const total = h('span.total');
  const bar = slide(tr('Position in the song'), { way: 1, step: () => 5 / (told.play.length || 1), moved: () => refresh(), done: (share) => { seek(share * told.play.length); refresh(); } });
  const refresh = () => {
    const { length } = told.play;
    bar.show(length ? place() / length : 0, length > 0);
    const now = clock(Math.min(length, bar.wish === null ? place() : bar.wish * length));
    if (now === elapsed.textContent && total.textContent === clock(length)) return;
    elapsed.textContent = now;
    total.textContent = clock(length);
    bar.says(tr('{time} of {length}', { time: now, length: clock(length) }));
  };
  setInterval(refresh, 250);
  follow(['song', 'play'], refresh);
  return h('div.seek', { dir: 'ltr' }, bar, h('div.times', elapsed, total));
}

function jump(name, picture, by) {
  const button = knob(name, picture, () => seek(place() + by), { size: 32 });
  button.append(h('b', { aria: { hidden: true } }, number(Math.abs(by))));
  return button;
}

function transport() {
  const shuffle = knob(tr('Shuffle'), 'shuffle', () => press('shuffle', { value: !told.order.shuffle }));
  const repeat = knob(REPEAT.off[0], 'repeat', () => press('repeat', { value: REPEAT[told.order.repeat][2] }));
  const back = jump(backBy(BACK), 'rotate-ccw', -BACK);
  const ahead = jump(aheadBy(AHEAD), 'rotate-cw', AHEAD);
  const previous = knob(tr('Previous'), 'skip-back', () => press('previous'), { size: 28 });
  const next = knob(tr('Next'), 'skip-forward', () => press('next'), { size: 28 });
  const play = playButton(30);
  previous.classList.add('solid');
  next.classList.add('solid');
  follow(['song', 'order'], () => {
    const { shuffle: mixed, repeat: way, more } = told.order;
    shuffle.hidden = repeat.hidden = isTalk();
    back.hidden = ahead.hidden = !isTalk();
    next.disabled = !more;
    shuffle.setAttribute('aria-pressed', mixed);
    repeat.setAttribute('aria-pressed', way !== 'off');
    redraw(repeat, ...REPEAT[way]);
  });
  return h('div.transport', { dir: 'ltr' }, shuffle, previous, back, play, ahead, next, repeat);
}

function playButton(size) {
  const button = knob(tr('Play'), 'play', () => press(told.play.on ? 'pause' : 'play'), { size });
  button.classList.add('toggle');
  follow(['play'], () => redraw(button, ...(told.play.on ? [tr('Pause'), 'pause'] : [tr('Play'), 'play'])));
  return button;
}

const VOLUME_EVERY = 90; // milliseconds, while a finger moves

function volume() {
  let next = 0; // when it may be said again
  let waiting = 0;
  const say = (value) => { clearTimeout(waiting); next = performance.now() + VOLUME_EVERY; press('volume', { value }); };
  const saySoon = (value) => { clearTimeout(waiting); waiting = setTimeout(() => say(value), Math.max(0, next - performance.now())); };
  const bar = slide(tr('Volume'), { step: () => 0.05, moved: saySoon, done: say });
  const mute = knob(tr('Mute'), 'volume-2', () => press('mute', { value: !told.sound.muted }));
  follow(['sound'], () => {
    const { volume: loud, muted } = told.sound;
    const now = muted ? 0 : loud;
    bar.show(now);
    bar.says(number(Math.round(now * 100) / 100, { style: 'percent' }));
    redraw(mute, muted ? tr('Unmute') : tr('Mute'), now === 0 ? 'volume-x' : now < 0.5 ? 'volume-1' : 'volume-2');
  });
  return h('div.volume', mute, bar);
}

const KEEP = { song: [tr('Add to Liked Songs'), tr('Remove from Liked Songs'), 'heart'], episode: [tr('Save for later'), tr('Remove from saved episodes'), 'bookmark'] };

function heart() {
  const button = knob(KEEP.song[0], 'heart', () => press('keep', { value: !told.song.kept, id: told.song.id }), { size: 26 });
  follow(['song'], () => {
    if (!told.song) return;
    const [add, remove, picture] = KEEP[isTalk() ? 'episode' : 'song'];
    redraw(button, told.song.kept ? remove : add, picture);
    button.classList.toggle('on', told.song.kept);
  });
  return button;
}

function comingUp() {
  const list = h('ol.rows');
  const rest = h('p.rest');
  const element = h('section', { id: 'next' }, h('h2', tr('Up next')), list, rest);
  follow(['next'], () => {
    const { songs, rest: more } = told.next;
    element.hidden = !songs.length;
    refill(list, songs.map((song) => rowOf(song, () => press('jump', { uid: song.uid }), song.queued && knob(tr('Remove {title} from the queue', { title: song.title }), 'x', () => press('remove', { uid: song.uid }), { size: 18 }))));
    rest.textContent = more ? plural(more, 'and {n} more', 'and {n} more') : '';
  });
  return element;
}

function buildPlayer() {
  const from = h('p.from');
  const picture = h('div.picture');
  const title = h('h1.title');
  const under = h('p.under');
  const note = h('p.note', { role: 'status' });
  const choose = () => go({ find: '' });
  const top = h('header', knob(tr('Your library'), 'library', choose), from, knob(tr('Search'), 'search', () => { choose(); shown.field.focus(); }));
  const nothing = h('div.nothing', h('h1', tr('Nothing is playing')), h('p', tr('Choose something here or on your computer.')), h('button.strong', { type: 'button', onclick: choose }, tr('Choose some music')));
  const now = h('div.now', top, picture, h('div.about', h('div.lines', title, under), heart()), note, seekBar(), transport(), volume());
  const element = h('main', { id: 'player', tabIndex: -1 }, nothing, now, comingUp());
  let covers = null;
  follow(['song', 'from', 'note'], () => {
    const { song, from: source, note: news } = told;
    nothing.hidden = !!song;
    now.hidden = !song;
    document.title = song ? bare(`${song.title} – ${song.under}`) : 'Musify';
    note.hidden = !news;
    refill(note, news && [icon('info', 18), h('span', news)]);
    refill(from, source && [h('span', tr('Playing from')), h('b', { dir: 'auto' }, source)]);
    if (!song) return;
    title.textContent = song.title;
    under.textContent = song.under;
    const key = JSON.stringify([song.type, song.covers]);
    if (key !== covers) refill(picture, cover(song, 200));
    covers = key;
  });
  return element;
}

// ---- lists of music

function rowOf({ title, under, length, ...row }, run, end, number) {
  const element = h('li.row', { data: { id: row.id } }, h('button.go', { type: 'button', onclick: run },
    number === undefined ? cover(row, 48) : h('span.number', number), words(title, dotted(under, length))), end);
  return element;
}

const TYPED_OUT = 450; // milliseconds without typing
const SLOW = 250; // until it shows that it is on its way

// A page of music: the library or what was found with { find: 'words' }, or what is inside an entry with { open: its id }.
class Listing {
  constructor(place) {
    this.place = place;
    this.scrolled = 0;
    this.groups = h('div.groups');
    this.end = h('div.end');
    const back = knob(tr('Back'), 'chevron-left', () => history.back(), { size: 26 });
    if ('find' in place) {
      this.field = h('input', {
        type: 'search', dir: 'auto', value: place.find, placeholder: tr('What do you want to play?'), maxLength: 200, autocomplete: 'off', autocapitalize: 'off', spellcheck: false, enterKeyHint: 'search',
        aria: { label: tr('Search') }, oninput: () => this.typed(), onkeydown: (event) => { if (event.key === 'Enter') { this.typed(0); this.field.blur(); } },
      });
      this.clear = knob(tr('Clear'), 'x', () => { this.field.value = ''; this.field.focus(); this.typed(0); }, { size: 18, hidden: !place.find });
      this.top = h('header', back, h('div.field', this.field, this.clear));
    } else {
      this.name = h('b', { dir: 'auto' });
      this.top = h('header', back, this.name);
      this.head = h('div.head');
    }
    const start = h('div.start');
    this.element = h('main', { id: 'music', tabIndex: -1 }, start, this.top, this.head, this.groups, this.end);
    this.sight = new IntersectionObserver(([{ isIntersecting }]) => { if (isIntersecting) this.goOn?.(); }, { rootMargin: '800px' });
    this.sight.observe(this.end);
    this.edge = new IntersectionObserver(([{ isIntersecting }]) => this.top.classList.toggle('scrolled', !isIntersecting));
    this.edge.observe(start);
    this.load();
  }

  get wish() { return 'find' in this.place ? { do: 'find', value: this.place.find } : { do: 'open', id: this.place.open }; }

  typed(pause = TYPED_OUT) {
    clearTimeout(this.typing);
    this.clear.hidden = !this.field.value;
    this.typing = setTimeout(() => {
      const text = this.field.value.trim();
      if (text === this.place.find) return;
      this.place.find = text;
      if (shown === this) history.replaceState({ path: [...pathNow().slice(0, -1), this.place] }, '');
      this.load();
    }, pause);
  }

  // Everything new, or what follows after the first `from` rows.
  load(from = 0) {
    this.forget?.();
    this.goOn = null;
    const slow = setTimeout(() => {
      if (from) refill(this.end, h('div.spinner')); else if (this.groups.childElementCount) this.groups.classList.add('waiting'); else refill(this.groups, h('div.spinner'));
    }, SLOW);
    const forget = ask({ ...this.wish, ...(from ? { from } : {}) }, (list) => {
      clearTimeout(slow);
      this.show(list, from);
    });
    this.forget = () => { clearTimeout(slow); forget(); };
  }

  show({ wrong, groups = [], of, more }, from) {
    refill(this.end);
    this.groups.classList.remove('waiting');
    if (wrong) {
      const again = h('button.pill', { type: 'button', onclick: () => this.load(from) }, tr('Try again'));
      refill(from || groups.length ? this.end : this.groups, h('div.nothing', h('p', wrong), again));
      if (!groups.length) return;
    }
    if (of && !from) this.showHead(of);
    const sections = groups.map(({ title, rows }) => {
      const list = h('ol.rows', rows.map((row) => this.row(row, of)));
      return title && !from ? h('section', h('h2', title), list) : h('section', list);
    });
    if (from) this.groups.querySelector('.rows').append(...sections.flatMap((section) => [...section.querySelectorAll('.row')]));
    else refill(this.groups, sections.length ? sections : h('div.nothing', h('p', this.place.find ? tr('Nothing was found for “{text}”', { text: this.place.find }) : tr('There is nothing in here yet.'))));
    if (!from && this.found) scrollTo(0, 0);
    this.found = true;
    this.mark();
    this.goOn = more ? () => this.load(this.groups.querySelectorAll('.rows:first-of-type > .row').length) : null;
    if (more) { this.sight.unobserve(this.end); this.sight.observe(this.end); } // it may be in sight all the time
  }

  showHead(of) {
    const pick = (more) => press('pick', { id: of.id, ...more });
    const title = h('h1', { dir: 'auto' }, of.title);
    refill(this.head, cover(of, 140), h('div.lines', title, h('p.under', of.under)), h('div.buttons',
      h('button.strong', { type: 'button', onclick: () => pick({ shuffle: false }) }, icon('play', 18), tr('Play')),
      of.type !== 'podcast' && h('button.pill', { type: 'button', onclick: () => pick({ shuffle: true }) }, icon('shuffle', 18), tr('Shuffle'))));
    this.name.textContent = of.title;
    new IntersectionObserver(([{ isIntersecting }]) => this.top.classList.toggle('past', !isIntersecting), { rootMargin: '-56px 0px 0px' }).observe(title);
  }

  row(row, of) {
    if (row.opens) return rowOf(row, () => go({ open: row.id }), icon('chevron-right', 20));
    const run = () => press('pick', { id: row.id, ...(row.n === undefined ? {} : { of: of.id, n: row.n }) });
    return rowOf(row, run, knob(tr('Add {title} to the queue', { title: row.title }), 'plus', () => press('add', { id: row.id })), of?.type === 'album' && row.n !== undefined ? row.n + 1 : undefined);
  }

  // Which of them is playing.
  mark() {
    for (const row of this.groups.querySelectorAll('.row')) row.classList.toggle('current', row.dataset.id === told.song?.id);
  }

  close() {
    clearTimeout(this.typing);
    this.forget?.();
    this.sight.disconnect();
    this.edge.disconnect();
  }
}

// Below the lists: what plays, and the way back to it.
function buildMini() {
  const go = h('button.go', { type: 'button', aria: { label: tr('What is playing') }, onclick: () => history.go(-pathNow().length) });
  const element = h('div', { id: 'mini' }, go, playButton(22));
  follow(['song'], () => { element.hidden = !told.song; if (told.song) refill(go, cover(told.song, 44), words(told.song.title, told.song.under)); });
  return element;
}

// ---- going from one page to the next. The browser remembers the way, so the phone's own way back works too.

const pathNow = () => history.state?.path || [];
const listings = []; // those on the way, as they were left
let shown = null; // the one on show, or none while the player is

function go(place) {
  history.pushState({ path: [...pathNow(), place] }, '');
  show();
}

function show() {
  const path = pathNow();
  (shown || player).scrolled = scrollY;
  const same = path.findIndex((place, i) => JSON.stringify(listings[i]?.place) !== JSON.stringify(place));
  for (const old of listings.splice(same < 0 ? path.length : same)) old.close();
  for (const place of path.slice(listings.length)) listings.push(new Listing(place));
  shown = listings.at(-1) || null;
  document.body.classList.toggle('looking', !!shown);
  shown?.mark();
  const { element = player, scrolled = 0 } = shown || player;
  page.replaceChildren(element);
  scrollTo(0, scrolled);
  element.focus({ preventScroll: true });
}

// ---- all of it

function showTrouble(why) {
  everything.inert = !!why;
  if (!why) { trouble.hidden = true; return; }
  const [title, text] = TROUBLE[why];
  trouble.hidden = false;
  refill(trouble, h('h2', title), h('p', text), why === 'gone' ? h('div.spinner') : h('button.strong', { type: 'button', onclick: () => { showTrouble('gone'); line.retry(); } }, tr('Try again')));
}

const colour = document.head.appendChild(h('meta', { name: 'theme-color' }));
const toasts = h('div', { id: 'toasts', role: 'status' });
const trouble = h('div', { id: 'trouble', role: 'alert', hidden: true });
const page = h('div', { id: 'page' });
const player = buildPlayer();
const everything = h('div', { id: 'everything' }, page, buildMini());

follow(['looks'], () => {
  if (!told.looks) return;
  const { theme, accent, desktop, song } = told.looks;
  const { dataset, style } = document.documentElement;
  Object.assign(dataset, { theme, accent });
  ['accent', 'accent-high', 'on-accent'].forEach((name, i) => style.setProperty(`--desktop-${name}`, desktop[i]));
  style.setProperty('--song', song);
});
follow(['song'], () => shown?.mark());

const showColour = () => { colour.content = getComputedStyle(document.body).backgroundColor; }; // the browser's own bars take it on
document.body.addEventListener('transitionend', (event) => { if (event.target === document.body) showColour(); });
follow(['looks'], () => requestAnimationFrame(showColour));

history.scrollRestoration = 'manual';
addEventListener('popstate', show);
followTheDesktop();
document.documentElement.dataset.theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; // until Musify says
document.documentElement.dataset.accent = 'ember';
document.body.append(everything, trouble, toasts);
show();
line.open();
