// SPDX-License-Identifier: MIT
// Turning numbers, dates and names into words, and putting songs in order.

// For comparing: without accents, and without marks that nobody can see.
function plain(text) {
  return (text || '').normalize('NFD').replace(/[\p{M}\p{Cf}]/gu, '').toLowerCase();
}

// The words or the signs of a text, whatever its script. A letter with its marks is one sign, and so is an emoji.
const segments = (text, granularity) => Array.from(new Intl.Segmenter(LANG, { granularity }).segment(text), ({ segment }) => segment);

// What one types to find something: `finder(text)(...texts)` says if every word of it stands there, in any order.
function finder(text) {
  const words = plain(text).split(/[\s,،、]+/).filter(Boolean);
  return (...texts) => { const all = plain(texts.join(' ')); return words.every((word) => all.includes(word)); };
}

function clock(seconds) {
  if (seconds == null || !(seconds >= 0) || seconds === Infinity) return '';
  const s = Math.floor(seconds);
  const two = (n) => String(n).padStart(2, '0');
  const minutes = Math.floor(s / 60) % 60;
  return inOwnDigits(s >= 3600 ? `${Math.floor(s / 3600)}:${two(minutes)}:${two(s % 60)}` : `${minutes}:${two(s % 60)}`);
}

// 3900 → '1 hr 5 min'
function howLong(seconds) {
  if (!seconds) return '';
  const said = (n, unit) => number(n, { style: 'unit', unit, unitDisplay: 'short' });
  if (seconds < 60) return said(Math.round(seconds), 'second');
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return said(minutes, 'minute');
  return [said(Math.floor(minutes / 60), 'hour'), minutes % 60 && said(minutes % 60, 'minute')].filter(Boolean).join(' ');
}

const COUNTED = {
  song: (n) => plural(n, '{n} song', '{n} songs'),
  episode: (n) => plural(n, '{n} episode', '{n} episodes'),
  artist: (n) => plural(n, '{n} artist', '{n} artists'),
  play: (n) => plural(n, '{n} play', '{n} plays'),
};
const count = (n, noun) => COUNTED[noun](n);

// 363198095 → '363M'
const short = (n) => number(n, { notation: 'compact' });

// 'Today', '3 days ago', 'Dec 12' or, in another year, 'Dec 12, 2025'
function ago(date, now) {
  const midnight = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.max(0, Math.round((midnight(now) - midnight(date)) / 86400000));
  if (days < 7) return capital(new Intl.RelativeTimeFormat(LANG, { numeric: 'auto' }).format(-days || 0, 'day'));
  return date.toLocaleDateString(LANG, { day: 'numeric', month: 'short', ...(date.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }) });
}

// What came from an account has a very small number, which only says how things stand there, and no date.
const NO_DATE = 1e8;
const when = (seconds, now = new Date()) => (seconds < NO_DATE ? '' : ago(new Date(seconds * 1000), now));

const inMinutes = (n) => new Intl.RelativeTimeFormat(LANG).format(n, 'minute'); // 'in 15 minutes'

const inSeconds = (n) => number(n, { style: 'unit', unit: 'second', unitDisplay: 'long' }); // '15 seconds'
const backBy = (seconds) => tr('Back {time}', { time: inSeconds(seconds) });
const aheadBy = (seconds) => tr('Forward {time}', { time: inSeconds(seconds) });

function greeting(hour) {
  if (hour >= 5 && hour < 12) return tr('Good morning');
  return hour >= 12 && hour < 18 ? tr('Good afternoon') : tr('Good evening');
}

function names(artists) {
  return listed((artists || []).map((a) => isolated(a.name)));
}

// 'Album • 1995 • Oasis', in the order of the interface also when a name in it goes the other way. A name alone has a direction of its own.
function dotted(...parts) {
  const facts = parts.filter(Boolean);
  if (facts.length < 2) return String(facts[0] ?? '');
  const text = facts.map(isolated).join(' • ');
  return ONWARD < 0 ? `\u200f${text}` : bare(text) === text ? text : `\u200e${text}`;
}

// ---- pictures: Google's servers give any size that is asked for

const PICTURE_SIZES = [96, 226, 544, 1200];

function sized(url, pixels) {
  if (!url) return null;
  const size = PICTURE_SIZES.find((s) => s >= pixels) || PICTURE_SIZES.at(-1);
  return url.replace(/=w\d+-h\d+/, `=w${size}-h${size}`).replace(/=s\d+(?=-|$)/, `=s${size}`);
}

// One picture, or four for a playlist of one's own that has as many.
function picturesOf(item) {
  const all = [...new Set((item.covers?.length ? item.covers : [item.thumb]).filter(Boolean))];
  return all.slice(0, all.length >= 4 ? 4 : 1);
}

// Where there is no picture.
const STAND_INS = { track: 'music', album: 'disc-3', artist: 'user', playlist: 'list-music', radio: 'radio', liked: 'heart', local: 'hard-drive', podcast: 'podcast', episode: 'podcast' };

// An artist's picture as a banner, where it comes from a server that can cut it to shape.
function wide(url) {
  return /=w\d+-h\d+/.test(url || '') ? url.replace(/=w\d+-h\d+(-p)?/, '=w1600-h640-p') : null;
}

// ---- a song in detail

const A_MOMENT = /(?<![\d:.])(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)(?![\d:])/g;

// Splits a text at the moments of a song that it speaks of: 'Drums at 1:30' → ['Drums at ', { at: 90, says: '1:30' }]
function momentsIn(text, length) {
  const parts = [];
  let done = 0;
  for (const { 0: says, 1: hours = 0, 2: minutes, 3: seconds, index } of text.matchAll(A_MOMENT)) {
    const at = hours * 3600 + minutes * 60 + Number(seconds);
    if (at >= length) continue;
    parts.push(text.slice(done, index), { at, says });
    done = index + says.length;
  }
  return [...parts, text.slice(done)].filter(Boolean);
}

// The same with addresses, except for those that YouTube shortened.
function addressesIn(text) {
  const parts = [];
  let done = 0;
  for (const { 0: found, index } of text.matchAll(/https?:\/\/[^\s<>"]+/g)) {
    const address = found.replace(/[.,;:!?)\]']+$/, '');
    if (/(\.\.\.|…)$/.test(found) || !URL.canParse(address)) continue;
    parts.push(text.slice(done, index), { address, says: address });
    done = index + address.length;
  }
  return [...parts, text.slice(done)].filter(Boolean);
}

// 2500000 → '2.5 MB'
function bytes(n, decimals = 1) {
  const [size, unit] = n >= 1e9 ? [n / 1e9, 'gigabyte'] : [Math.max(0.1, n / 1e6), 'megabyte'];
  return number(size, { style: 'unit', unit, unitDisplay: 'short', minimumFractionDigits: decimals, maximumFractionDigits: decimals });
}

function quality({ rate, bits, channels }) {
  return listed([rate && `${number(rate / 1000)} kHz`, bits && tr('{n} bit', { n: number(bits) }), { 1: tr('mono'), 2: tr('stereo') }[channels] || (channels && plural(channels, '{n} channel', '{n} channels'))]);
}

const ALBUM_KINDS = { Album: tr('Album'), Single: tr('Single'), EP: tr('EP') };
const albumKind = (album) => ALBUM_KINDS[album.kind] || ALBUM_KINDS.Album;

// ---- the ways to repeat: the name and the picture of each, and which one comes after it

const REPEAT = { off: [tr('Repeat: off'), 'repeat', 'all'], all: [tr('Repeat: all'), 'repeat', 'one'], one: [tr('Repeat: one song'), 'repeat-1', 'off'] };

// ---- videos, and episodes of podcasts

const BACK = 15; // seconds that one jumps in an episode
const AHEAD = 30;

const isVideo = (item) => item.type === 'track' && item.kind === 'video';
const isEpisode = (item) => item?.kind === 'episode';
const byKind = (item, song, video, episode) => (isEpisode(item) ? episode : isVideo(item) ? video : song);

// Whether so little is left that it was heard.
const heardOut = (pos, dur) => dur > 0 && dur - pos < Math.min(60, dur / 10);

// The day it came out: '2026-12-12' → 'Dec 12'
const outOn = (day, now = new Date()) => (day ? ago(new Date(`${day}T12:00:00`), now) : '');

// `far` says how far it was heard, if it was: [seconds, its length, whether that was all of it].
function leftOf(far) {
  if (!far) return '';
  const [position, duration, finished] = far;
  if (finished) return tr('Played');
  return duration ? tr('{time} left', { time: howLong(Math.max(60, duration - position)) }) : tr('Begun');
}

// ---- when one recording won't play, another stands in for it

function songId(track) { return track.was || track.id; }

function original(track) {
  if (!track.was) return track;
  const { was, first, ...rest } = track;
  return { ...rest, ...first, id: was };
}

// The song with the sound of another recording: what it is called stays, and it still counts as itself.
function playedAs(track, other) {
  const song = original(track);
  const { kind, duration } = song;
  return { ...song, id: other.id, was: song.id, kind: other.kind, duration: other.duration || duration, first: { kind, duration } };
}

// ---- lists of songs

const SORT_BY = {
  title: (t) => t.title,
  artist: (t) => names(t.artists),
  album: (t) => t.album?.name || '',
  duration: (t) => t.duration || 0,
  added: (t) => t.added || t.played || 0,
  plays: (t) => t.count || 0,
};
const inWords = new Intl.Collator(LANG, { numeric: true });

function sortTracks(tracks, key, descending = false) {
  const read = SORT_BY[key];
  if (!read) return tracks;
  const compare = (a, b) => (typeof a === 'number' ? a - b : inWords.compare(a, b));
  const way = descending ? -1 : 1;
  return tracks.map((track, i) => ({ track, i, by: read(track) }))
    .sort((a, b) => way * compare(a.by, b.by) || a.i - b.i).map((x) => x.track);
}

function filterTracks(tracks, text) {
  const fits = finder(text);
  return text.trim() ? tracks.filter((track) => fits(track.title, names(track.artists), track.album?.name)) : tracks;
}

// ---- what somebody listens to

const PERIODS = { // by the number of days: what they are called, the music of that time, and a list of what was played most
  7: [tr('Last 7 days'), tr('My last 7 days'), tr('Most played, last 7 days')],
  28: [tr('Last 4 weeks'), tr('My last 4 weeks'), tr('Most played, last 4 weeks')],
  182: [tr('Last 6 months'), tr('My last 6 months'), tr('Most played, last 6 months')],
  ever: [tr('All time'), tr('My music of all time'), tr('Most played, all time')],
};

function periodOf(id) {
  if (/^\d{4}$/.test(id)) {
    const year = inOwnDigits(id);
    return { id, days: null, year: Number(id), name: year, mine: tr('My {year}', { year }), most: tr('Most played, {year}', { year }) };
  }
  const known = PERIODS[id] ? id : '28';
  const [name, mine, most] = PERIODS[known];
  return { id: known, days: known === 'ever' ? null : Number(known), year: null, name, mine, most };
}

const PARTS_OF_A_DAY = [
  [5, 11, { you: tr("You're an early bird"), me: tr("I'm an early bird") }],
  [11, 17, { you: tr('You listen through the day'), me: tr('I listen through the day') }],
  [17, 22, { you: tr('Evenings are your time'), me: tr('Evenings are my time') }],
  [22, 29, { you: tr("You're a night owl"), me: tr("I'm a night owl") }],
];
const NO_HABIT = { you: tr('You listen around the clock'), me: tr('I listen around the clock') };
const A_HABIT = 0.4; // of all songs

// `hours` has the number of songs for each hour of the day.
function habitOf(hours) {
  const all = hours.reduce((a, b) => a + b, 0);
  const shares = PARTS_OF_A_DAY.map(([from, to, says]) => {
    let songs = 0;
    for (let hour = from; hour < to; hour++) songs += hours[hour % 24];
    return [songs / all, says];
  });
  const [share, says] = shares.sort((a, b) => b[0] - a[0])[0];
  return share > A_HABIT ? says : NO_HABIT;
}

// 17 → '5 PM'
const hourName = (hour) => new Date(2026, 0, 1, hour % 24).toLocaleTimeString(LANG, { hour: 'numeric' });

// '2026-12-04' → 'December 4'
const dayName = (day, more = {}) => new Date(`${day}T12:00:00`).toLocaleDateString(LANG, { month: 'long', day: 'numeric', ...more });

function genreName(genre) {
  const name = genre.replace(/\b(r&b|edm|idm|ebm|uk|us|aor|mpb|opm|nrg|asmr|tbm)\b/g, (short) => short.toUpperCase());
  return name[0].toUpperCase() + name.slice(1);
}
