import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { clock, howLong, count, when, greeting, names, sortTracks, filterTracks, plain, sized, wide, original, songId, periodOf, habitOf, hourName, dayName, genreName, short, momentsIn, addressesIn, bytes, quality, outOn, leftOf } =
  load(['format.js'], ['clock', 'howLong', 'count', 'when', 'greeting', 'names', 'sortTracks', 'filterTracks', 'plain',
    'sized', 'wide', 'original', 'songId', 'periodOf', 'habitOf', 'hourName', 'dayName', 'genreName', 'short', 'momentsIn', 'addressesIn', 'bytes', 'quality', 'outOn', 'leftOf']);

test('the kinds of albums have names in every language', () => {
  const words = { Album: 'Älbum', Single: 'Sïngle' };
  const { albumKind } = load(['format.js'], ['albumKind'], { SPOKEN: { code: 'de', words } });
  assert.deepEqual(['Album', 'Single', 'EP', 'Something new', null, undefined].map((kind) => albumKind({ kind })), ['Älbum', 'Sïngle', 'EP', 'Älbum', 'Älbum', 'Älbum']);
});

test('song lengths read like a clock', () => {
  assert.equal(clock(0), '0:00');
  assert.equal(clock(65.9), '1:05');
  assert.equal(clock(3729), '1:02:09');
});

test('an unknown length shows nothing rather than a wrong number', () => {
  for (const unknown of [null, undefined, NaN, Infinity, -3]) assert.equal(clock(unknown), '');
});

test('playlist lengths read like speech', () => {
  assert.equal(howLong(40), '40 sec');
  assert.equal(howLong(43 * 60 + 20), '43 min');
  assert.equal(howLong(3600 + 12 * 60), '1 hr 12 min');
  assert.equal(howLong(7200), '2 hr');
  assert.equal(howLong(0), '');
});

test('counts agree with their noun', () => {
  assert.equal(count(1, 'song'), '1 song');
  assert.equal(count(0, 'song'), '0 songs');
  assert.equal(count(12345, 'song'), '12,345 songs');
});

test('dates are close to how people say them', () => {
  const now = new Date(2026, 11, 23, 9, 0);
  const at = (...d) => new Date(...d).getTime() / 1000;
  assert.equal(when(at(2026, 11, 23, 0, 5), now), 'Today');
  assert.equal(when(at(2026, 11, 22, 23, 50), now), 'Yesterday');
  assert.equal(when(at(2026, 11, 19, 12), now), '4 days ago');
  assert.equal(when(at(2026, 2, 5, 12), now), 'Mar 5');
  assert.equal(when(at(2025, 11, 5, 12), now), 'Dec 5, 2025');
  for (const place of [1, 250, 5000]) assert.equal(when(place, now), '', 'what comes from an account has only its place in the order there');
});

test('greets by the time of day', () => {
  assert.equal(greeting(6), 'Good morning');
  assert.equal(greeting(12), 'Good afternoon');
  assert.equal(greeting(18), 'Good evening');
  assert.equal(greeting(2), 'Good evening');
});

test('artist names are listed', () => {
  assert.equal(names([{ name: 'A' }, { name: 'B' }]), 'A, B');
  assert.equal(names(undefined), '');
});

const song = (id, title, artist, { album = '', ...more } = {}) => ({ id, title, artists: [{ name: artist }], album: { name: album }, ...more });
const songs = [
  song('1', 'Écoute', 'Zaz', { duration: 200, added: 30 }),
  song('2', 'apple', 'Beta', { duration: 100, added: 10 }),
  song('3', 'Zebra 10', 'alpha', { duration: 300, added: 20 }),
  song('4', 'Zebra 9', 'alpha', { duration: 50, added: 40 }),
];
const ids = (list) => list.map((t) => t.id).join('');

test('songs sort the way a person would, ignoring case and accents', () => {
  assert.equal(ids(sortTracks(songs, 'title')), '2143');
  assert.equal(ids(sortTracks(songs, 'artist')), '3421');
  assert.equal(ids(sortTracks(songs, 'duration')), '4213');
  assert.equal(ids(sortTracks(songs, 'added', true)), '4132');
});

test('no sort order leaves the list alone', () => {
  assert.equal(sortTracks(songs, null), songs);
  assert.equal(ids(songs), '1234');
});

test('filtering looks at title, artist and album, in any word order', () => {
  assert.equal(ids(filterTracks(songs, 'ecoute')), '1');
  assert.equal(ids(filterTracks(songs, 'alpha zebra')), '34');
  assert.equal(ids(filterTracks([song('9', 'X', 'Y', { album: 'Discovery' })], 'disco')), '9');
  assert.equal(ids(filterTracks(songs, '  ')), '1234');
});

test('plain text drops case and accents', () => {
  assert.equal(plain('Beyoncé – HALO'), 'beyonce – halo');
  assert.equal(plain(null), '');
});

const COVER = 'https://yt3.googleusercontent.com/abc=w544-h544-l90-rj';

test('covers are asked for about as large as they are shown', () => {
  assert.equal(sized(COVER, 48), 'https://yt3.googleusercontent.com/abc=w96-h96-l90-rj');
  assert.equal(sized(COVER, 180), 'https://yt3.googleusercontent.com/abc=w226-h226-l90-rj');
  assert.equal(sized(COVER, 400), COVER);
  assert.equal(sized(COVER, 5000), 'https://yt3.googleusercontent.com/abc=w1200-h1200-l90-rj');
  assert.equal(sized('https://yt3.ggpht.com/x=s88-c-k-c0x00ffffff', 180), 'https://yt3.ggpht.com/x=s226-c-k-c0x00ffffff');
});

test('pictures from elsewhere are left as they are', () => {
  for (const url of ['https://i.ytimg.com/vi/a/hqdefault.jpg', 'musify-art://cover/abc']) assert.equal(sized(url, 48), url);
  assert.equal(sized(null, 48), null);
});

test('an artist picture can be asked for as a wide banner', () => {
  assert.equal(wide('https://lh3.googleusercontent.com/x=w544-h544-p-l90-rj'), 'https://lh3.googleusercontent.com/x=w1600-h640-p-l90-rj');
  assert.equal(wide('https://lh3.googleusercontent.com/x=w544-h544-l90-rj'), 'https://lh3.googleusercontent.com/x=w1600-h640-p-l90-rj');
  assert.equal(wide('https://i.ytimg.com/vi/a/hqdefault.jpg'), null);
  assert.equal(wide(null), null);
});

test('a stand-in recording counts as the song it stands for', () => {
  const standIn = { id: 'other', was: 'real', title: 'T' };
  assert.equal(songId(standIn), 'real');
  assert.deepEqual(original(standIn), { id: 'real', title: 'T' });
  assert.equal(songId({ id: 'a' }), 'a');
  const video = { id: 'clip', was: 'real', title: 'T', kind: 'video', duration: 300, first: { kind: 'song', duration: 200 } };
  assert.deepEqual(original(video), { id: 'real', title: 'T', kind: 'song', duration: 200 });
  const plainSong = { id: 'a' };
  assert.equal(original(plainSong), plainSong);
});

// ---- what somebody listens to

test('periods have a name, for the page, for a picture that is shared and for a playlist', () => {
  assert.deepEqual(periodOf('28'), { id: '28', days: 28, year: null, name: 'Last 4 weeks', mine: 'My last 4 weeks', most: 'Most played, last 4 weeks' });
  assert.deepEqual(periodOf('2026'), { id: '2026', days: null, year: 2026, name: '2026', mine: 'My 2026', most: 'Most played, 2026' });
  assert.deepEqual(periodOf('ever'), { id: 'ever', days: null, year: null, name: 'All time', mine: 'My music of all time', most: 'Most played, all time' });
  assert.equal(periodOf(undefined).id, '28');
  assert.equal(periodOf('nonsense').id, '28');
});

const plays = (counts) => Array.from({ length: 24 }, (_, hour) => counts[hour] || 0);

test('the hours of a day say something about a listener', () => {
  assert.deepEqual(habitOf(plays({ 6: 3, 8: 5, 20: 2 })), { you: "You're an early bird", me: "I'm an early bird" });
  assert.equal(habitOf(plays({ 12: 3, 15: 5, 20: 2 })).you, 'You listen through the day');
  assert.equal(habitOf(plays({ 17: 3, 21: 5, 9: 2 })).you, 'Evenings are your time');
  assert.equal(habitOf(plays({ 22: 3, 0: 5, 4: 1, 9: 2 })).me, "I'm a night owl");
});

test('nobody has a habit who listens at any time', () => {
  assert.equal(habitOf(Array(24).fill(3)).you, 'You listen around the clock');
  assert.equal(habitOf(plays({ 7: 3, 13: 3, 19: 3 })).me, 'I listen around the clock');
});

test('hours are named as in English', () => {
  assert.deepEqual([0, 1, 11, 12, 13, 23, 24].map(hourName), ['12 AM', '1 AM', '11 AM', '12 PM', '1 PM', '11 PM', '12 AM']);
});

test('days are named with as much as is needed', () => {
  assert.equal(dayName('2026-12-04'), 'December 4');
  assert.equal(dayName('2026-12-04', { weekday: 'long' }), 'Friday, December 4');
  assert.equal(dayName('2026-12-04', { year: 'numeric' }), 'December 4, 2026');
});

test('genres are written the way people write them', () => {
  assert.deepEqual(['hip hop', 'contemporary r&b', 'k-pop', 'uk garage', 'edm', 'hi-nrg', 'suomirock'].map(genreName),
    ['Hip hop', 'Contemporary R&B', 'K-pop', 'UK garage', 'EDM', 'Hi-NRG', 'Suomirock']);
});

test('large numbers are short', () => {
  for (const [n, says] of [[0, '0'], [999, '999'], [1204, '1.2K'], [12345, '12K'], [3378383, '3.4M'], [363198095, '363M'], [1240000000, '1.2B']]) assert.equal(short(n), says);
});

test('the moments of a song that somebody writes about', () => {
  assert.deepEqual(momentsIn('0:00 Intro\n1:30 Drums', 200), [{ at: 0, says: '0:00' }, ' Intro\n', { at: 90, says: '1:30' }, ' Drums']);
  assert.deepEqual(momentsIn('the end, 1:02:03!', 4000), ['the end, ', { at: 3723, says: '1:02:03' }, '!']);
});

test('what only looks like a moment', () => {
  for (const text of ['nothing here', 'at 9:59', 'ratio 16:9', '2:75', '1:2:3', '12:34:56:78', '110:30', '']) assert.deepEqual(momentsIn(text, 200), text ? [text] : []);
});

test('the size and the quality of a file', () => {
  assert.equal(bytes(28412345), '28.4 MB');
  assert.equal(bytes(1500000000), '1.5 GB');
  assert.equal(bytes(82326), '0.1 MB');
  assert.equal(bytes(24312345, 0), '24 MB', 'nobody needs the decimals of a download');
  assert.equal(quality({ rate: 44100, bits: 16, channels: 2 }), '44.1 kHz, 16 bit, stereo');
  assert.equal(quality({ rate: 48000, bits: null, channels: 1 }), '48 kHz, mono');
  assert.equal(quality({ rate: 96000, bits: 24, channels: 6 }), '96 kHz, 24 bit, 6 channels');
});

test('the addresses in a text', () => {
  assert.deepEqual(addressesIn('Out now: https://example.org/a?b=1. Bye'), ['Out now: ', { address: 'https://example.org/a?b=1', says: 'https://example.org/a?b=1' }, '. Bye']);
  assert.deepEqual(addressesIn('(http://example.org)'), ['(', { address: 'http://example.org', says: 'http://example.org' }, ')']);
  for (const text of ['no address', 'https://example.org/this-one-is-sho...', 'https://example.org/also-cut…', 'ftp://example.org', 'https://']) assert.deepEqual(addressesIn(text), [text]);
});

test('the day an episode came out', () => {
  const now = new Date(2026, 11, 24, 12);
  assert.equal(outOn('2026-12-24', now), 'Today');
  assert.equal(outOn('2026-12-25', now), 'Today', 'on the other side of the world it is tomorrow already');
  assert.equal(outOn('2026-12-23', now), 'Yesterday');
  assert.equal(outOn('2026-12-20', now), '4 days ago');
  assert.equal(outOn('2026-12-12', now), 'Dec 12');
  assert.equal(outOn('2025-12-12', now), 'Dec 12, 2025');
  assert.equal(outOn(null, now), '');
});

test('how much of an episode is left', () => {
  assert.equal(leftOf(undefined), '');
  assert.equal(leftOf([600, 2640, false]), '34 min left');
  assert.equal(leftOf([60, 5460, false]), '1 hr 30 min left');
  assert.equal(leftOf([2630, 2640, false]), '1 min left');
  assert.equal(leftOf([60, 0, false]), 'Begun', 'nobody knows how long it is');
  assert.equal(leftOf([2640, 2640, true]), 'Played');
});
