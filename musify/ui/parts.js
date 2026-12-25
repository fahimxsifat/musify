// SPDX-License-Identifier: MIT
// Small pieces that many places use: buttons, links, tabs, covers.

function iconButton(name, picture, run, { size = 20, aria = {}, ...more } = {}) {
  return h('button.icon-button', { type: 'button', title: name, onclick: run, ...more, aria: { label: name, ...aria } }, icon(picture, size));
}

// Gives a button another name and picture, touching the page only when something is different.
function redraw(button, name, picture, size = 20) {
  if (button.getAttribute('aria-label') !== name) { button.setAttribute('aria-label', name); button.title = name; }
  const shown = button.querySelector('.icon');
  if (shown?.dataset.icon === picture) return;
  if (shown) shown.replaceWith(icon(picture, size)); else button.prepend(icon(picture, size));
}

function link(text, place, more = {}) {
  return h('button.link', { type: 'button', dir: 'auto', ...more, onclick: (event) => { event.stopPropagation(); places.go(place); } }, text);
}

// What is drawn or measured on a canvas has the letters of the page.
const fontFor = (weight, size) => `${weight} ${size}px ${getComputedStyle(document.body).fontFamily}`;

// A large headline. Its letters are as large as the longest word allows, so that no word goes on in the next line.
const ruler = document.createElement('canvas').getContext('2d');
function inkOf(text) {
  ruler.font = fontFor(800, 100);
  const longest = Math.max(100, ...segments(text, 'word').map((word) => ruler.measureText(word).width));
  const { actualBoundingBoxAscent: up, actualBoundingBoxDescent: down } = ruler.measureText(text);
  return { '--word': longest / 100, '--rise': up / 100 + .02, '--drop': down / 100 + .02 };
}

const headline = (title, more) => h('div.headline', { ...more, style: inkOf(title.textContent ?? title) }, h('h1', { dir: 'auto' }, title)); // it can be a link

// An episode has its podcast in the place of an artist.
const pageOf = ({ id }) => ({ name: id.startsWith('MPSP') ? 'podcast' : 'artist', id });

// "Daft Punk, Pharrell Williams", each one leading to their page when there is one. The first one says which way they all go.
// The names are part of the text and not buttons in it, which would be left out as a whole where there is no room for all of one.
function people(artists, more) {
  if (!artists?.length) return null; // many files don't say who plays
  const link = (artist) => h('span.link', {
    role: 'link', tabIndex: 0, ...more, onclick: (event) => { event.stopPropagation(); places.go(pageOf(artist)); },
    onkeydown: (event) => { if (event.key === 'Enter') event.currentTarget.click(); },
  }, isolated(artist.name));
  return h('span.artists', artists.flatMap((a, i) => [i ? COMMA : '', a.id ? link(a) : isolated(a.name)]));
}

const onControl = (event) => event.target.closest('button, input, .link');

// Words to choose between, such as "Up next" and "Lyrics". `choices` is { key: name }.
function tabs(choices, chosen, choose) {
  const buttons = Object.entries(choices).map(([key, name]) => h('button', {
    type: 'button', role: 'tab', data: { key }, onclick: () => choose(key),
    onkeydown: (event) => {
      const way = { ArrowRight: ONWARD, ArrowLeft: -ONWARD }[event.key];
      if (!way) return;
      event.preventDefault();
      event.stopPropagation();
      const next = buttons[(buttons.indexOf(event.currentTarget) + way + buttons.length) % buttons.length];
      next.click();
      next.focus();
    },
  }, name));
  const bar = h('div.tabs', { role: 'tablist' }, buttons);
  bar.choose = (key) => buttons.forEach((b) => { const on = b.dataset.key === key; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; });
  bar.choose(chosen);
  return bar;
}

// ---- what didn't arrive

// Something with the class `lost` can be asked for once more. That happens by itself when the computer is back on the network,
// and when somebody comes back to its page.
function askAgain(where) { for (const one of where.querySelectorAll('.lost')) one.again(); }

const againButton = (again, kind = 'button.pill') => Object.assign(h(kind, { class: 'lost', type: 'button', onclick: () => again() }, tr('Try again')), { again });

// ---- covers

const arrived = new Set(); // pictures that were on the page before are there at once, the others come in gently

// `size` is how large it is shown, in pixels. Playlists of one's own show up to four covers.
function cover(item, size) {
  const box = h('div.cover', { class: item.type || 'track' });
  const standIn = () => { box.replaceChildren(icon(STAND_INS[isEpisode(item) ? 'episode' : item.type] || 'music', Math.max(18, Math.round(size * 0.4)))); };
  const pictures = picturesOf(item);
  if (!pictures.length || item.type === 'liked') { standIn(); return box; }
  const four = pictures.length === 4;
  const pixels = size * devicePixelRatio / (four ? 2 : 1);
  const look = (lost) => { box.classList.toggle('lost', lost); box.classList.toggle('four', four && !lost); };
  const onerror = ({ target }) => { if (box.contains(target)) { standIn(); look(true); } };
  box.again = () => {
    look(false);
    box.replaceChildren(...pictures.map((url) => {
      const src = sized(url, pixels);
      const onload = ({ target }) => { arrived.add(src); target.classList.add('in'); };
      return h('img', { src, class: arrived.has(src) ? 'in' : '', alt: '', loading: 'lazy', decoding: 'async', draggable: false, onload, onerror });
    }));
  };
  box.again();
  return box;
}

// A row that can be moved sideways, with the wheel too. Its ends fade where it goes on.
// On a page that scrolls the wheel belongs to the page, and the row has `arrows` instead.
function sideways(row, { arrows = false } = {}) {
  const look = () => {
    const gone = Math.abs(row.scrollLeft); // from right to left it counts below zero
    row.classList.toggle('before', gone > 4);
    row.classList.toggle('more', gone < row.scrollWidth - row.clientWidth - 4);
  };
  row.classList.add('sideways');
  row.addEventListener('scroll', look, { passive: true });
  row.addEventListener('click', ({ target }) => target.closest('.sideways > *')?.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: pace() }));
  if (!arrows) row.addEventListener('wheel', (event) => {
    if (event.deltaX || event.ctrlKey || row.scrollWidth <= row.clientWidth) return;
    event.preventDefault();
    row.scrollLeft += event.deltaY * ONWARD;
  });
  new ResizeObserver(look).observe(row);
  new MutationObserver(look).observe(row, { childList: true, attributes: true, subtree: true, attributeFilter: ['hidden'] });
  if (!arrows) return row;
  const arrow = (name, picture, way) => iconButton(name, picture, () => row.scrollBy({ left: way * ONWARD * Math.max(120, row.clientWidth - 160), behavior: pace() }), { size: 18, tabIndex: -1 });
  return h('div.with-arrows', row, arrow(tr('Scroll back'), 'chevron-left', -1), arrow(tr('Scroll on'), 'chevron-right', 1));
}

// ---- buttons that follow what is playing and what is kept

// Songs are kept in Liked Songs. Episodes are saved for later, and leave that list again.
const isKept = (track) => (isEpisode(track) ? store.isSaved(track.id) : store.isLiked(track));
const keepLabel = (track, kept = isKept(track)) => (isEpisode(track) ? [kept ? tr('Remove from saved episodes') : tr('Save for later'), 'bookmark'] : [kept ? tr('Remove from Liked Songs') : tr('Add to Liked Songs'), 'heart']);

function heart(track, { size = 18, ...more } = {}) {
  const button = iconButton('', 'heart', () => keep([track()], !isKept(track())), { size, ...more });
  button.classList.add('heart');
  button.refresh = () => {
    if (!track()) return;
    button.classList.toggle('on', isKept(track()));
    redraw(button, ...keepLabel(track()), size);
  };
  button.refresh();
  return button;
}

const otherVersion = (track) => (isVideo(track) ? { name: tr('Switch to the song'), picture: 'music' } : { name: tr('Switch to the video'), picture: 'clapperboard' });

// Turns the song that is playing into its video, and back.
function versionButton(size) {
  const button = iconButton('', 'clapperboard', turnOver, { size });
  button.classList.add('version');
  const refresh = () => {
    const { track } = player;
    button.hidden = !track || track.source === 'local' || isEpisode(track);
    button.classList.toggle('busy', turning);
    if (track) redraw(button, otherVersion(track).name, otherVersion(track).picture, size);
  };
  refresh();
  store.addEventListener('player', refresh);
  return button;
}

// Shows and hides the captions of a video that has some.
function captionButton(size) {
  const button = iconButton('', 'captions', turnCaptions, { size });
  button.classList.add('version');
  withMenu(button, captionMenu);
  const refresh = () => {
    const on = store.settings.captions;
    button.hidden = !player.captions.length;
    button.setAttribute('aria-pressed', on);
    redraw(button, on ? tr('Hide captions') : tr('Show captions'), 'captions', size);
  };
  refresh();
  for (const news of ['player', 'setting']) store.addEventListener(news, refresh);
  return button;
}

function isCurrent(track) {
  const now = player.track;
  if (!now || songId(now) !== songId(track)) return false;
  return !(now.entry && track.entry) || now.entry === track.entry; // the same song may be in a list twice
}

const playingFrom = (item) => (item.type === 'track' ? isCurrent(item) : !!player.track && player.context?.id === item.id);

// The round play button. `name` is spoken on cards, where there are many of them.
function playButton(item, { size = 22, name = '', run = () => playItem(item), signal, tabIndex = 0 }) {
  const button = iconButton('', 'play', async (event) => {
    event.stopPropagation();
    if (playingFrom(item)) { player.toggle(); return; }
    button.classList.add('busy');
    try { await run(); } finally { button.classList.remove('busy'); }
  }, { size, tabIndex });
  button.classList.add('play');
  const refresh = () => {
    const on = playingFrom(item) && player.playing;
    button.classList.toggle('on', on);
    const says = on ? (name ? tr('Pause {title}', { title: name }) : tr('Pause')) : name ? tr('Play {title}', { title: name }) : tr('Play');
    redraw(button, says, on ? 'pause' : 'play', size);
  };
  refresh();
  store.addEventListener('player', refresh, { signal });
  return button;
}

// ---- numbers

// `facts` is { what it is: number or text }. In place of one there can be [what is shown, what it is in full].
function numbers(facts) {
  const known = Object.entries(facts).filter(([, value]) => value);
  return known.length > 0 && h('div.facts', known.map(([label, value]) => {
    const [says, inFull = ''] = [value].flat();
    return h('div.fact', h('div.value', { title: inFull }, typeof says === 'number' ? number(says) : says), h('div.label', label));
  }));
}

// A line with a name and a switch.
function switchLine(name, change) {
  const line = h('button.tune', { type: 'button', role: 'switch', onclick: () => change(line.getAttribute('aria-checked') !== 'true') }, h('span', name), h('i.switch'));
  line.show = (on) => line.setAttribute('aria-checked', on);
  return line;
}

// ---- while a page is on its way: the outlines of its parts, where they will be

const several = (n, make) => Array.from({ length: n }, (_, i) => make(i));
const line = (...kinds) => h(`i.${['line', ...kinds].join('.')}`);
const TITLED = () => [h('div.o-head', h('i.cover'), h('div', line('short'), line('large'), line())), h('i.o-play')];
const ROWS = (n = 8) => h('div.list', several(n, () => h('div', h('i.cover'), h('div', line(), line('short')))));
const PLAIN_ROWS = () => h('div.list', several(10, () => h('div', line())));
const CARDS = () => h('div.cards', several(11, () => h('div', h('i.cover'), line(), line('short'))));
const EPISODES = () => h('div.list.tall', several(6, () => h('div', h('i.cover'), h('div', line('short'), line(), line()))));
const NAMED = () => line('name');
const OUTLINES = {
  album: [TITLED, PLAIN_ROWS], playlist: [TITLED, ROWS], liked: [TITLED, ROWS],
  artist: [() => h('div.o-banner', line('large'), line()), () => h('i.o-play'), ROWS],
  local: [NAMED, ROWS], history: [NAMED, ROWS],
  shelf: [CARDS], results: [() => h('div.o-best', h('i'), ROWS(4)), CARDS],
  moods: [NAMED, () => h('div.tiles', several(24, () => h('i')))],
  song: [TITLED, () => h('i.o-box'), () => h('i.o-box.tall')],
  podcast: [TITLED, EPISODES], podcasts: [NAMED, CARDS, CARDS],
  charts: [NAMED, CARDS, CARDS], new: [NAMED, CARDS, CARDS], mood: [NAMED, CARDS, CARDS], more: [NAMED, CARDS, CARDS],
};

// `what` is one of the above, or parts of one's own.
const outlines = (what, says = tr('Loading')) => h('div.outlines', { role: 'status', aria: { label: says } }, typeof what === 'string' ? OUTLINES[what]?.map((part) => part()) : what);

// ---- when there is nothing to show

function empty(picture, title, text, ...more) {
  return h('div.empty', icon(picture, 40), h('h2', title), text && h('p', text), more);
}

// Calls `react` when `element` comes near the bottom edge of what is in view.
function whenNear(element, scroller, signal, react, near = 900) {
  const watch = new IntersectionObserver((seen) => { if (seen.some((s) => s.isIntersecting)) react(); }, { root: scroller, rootMargin: `${near}px` });
  watch.observe(element);
  signal.addEventListener('abort', () => watch.disconnect());
  return () => { watch.unobserve(element); watch.observe(element); };
}
