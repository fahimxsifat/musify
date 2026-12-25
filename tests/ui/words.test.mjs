import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { load } from './load.mjs';

const WANTED = ['tr', 'trWith', 'plural', 'number', 'clock', 'howLong', 'count', 'when', 'short', 'hourName', 'dayName', 'leftOf', 'sortTracks', 'filterTracks', 'bytes',
  'bare', 'names', 'dotted', 'listed', 'finder', 'sentences'];
const speaking = (code, words = {}) => load(['format.js'], WANTED, { SPOKEN: { code, words, direction: ['he', 'fa'].includes(code) ? 'rtl' : 'ltr' } });

const kept = (name) => `\u2068${name}\u2069`; // with the invisible marks that keep it together

test('English stands in the code', () => {
  const { tr, plural } = speaking('en');
  assert.equal(tr('Play'), 'Play');
  assert.equal(tr('Added to {playlist}', { playlist: 'Road trip' }), 'Added to Road trip');
  assert.equal(plural(1, '{n} song', '{n} songs'), '1 song');
  assert.equal(plural(1234, '{n} song in {place}', '{n} songs in {place}', { place: 'here' }), '1,234 songs in here');
});

test('a translation takes its place', () => {
  const { tr } = speaking('de', { Play: 'Abspielen', 'Added to {playlist}': 'Zu {playlist} hinzugefügt' });
  assert.equal(tr('Play'), 'Abspielen');
  assert.equal(tr('Added to {playlist}', { playlist: 'Unterwegs' }), 'Zu Unterwegs hinzugefügt');
});

test('every language can say every number of things', () => {
  const folder = new URL('../../musify/languages/', import.meta.url);
  for (const file of readdirSync(folder)) {
    const words = JSON.parse(readFileSync(new URL(file, folder), 'utf8')), { count } = speaking(file.replace('.json', ''), words);
    for (const noun of ['song', 'episode', 'artist', 'play']) {
      for (const n of [0, 1, 2, 3, 5, 11, 21, 22, 25, 100, 1000000]) assert.doesNotMatch(count(n, noun), /undefined|\{/, `${file}: ${n}`);
    }
  }
});

test('what a song is called stays as it is, even if it looks like a part of the text', () => {
  const { tr } = speaking('en');
  assert.equal(tr('“{song}” by {artist}', { song: '{artist} $& $1', artist: 'Ann' }), '“{artist} $& $1” by Ann');
});

test('a link can stand anywhere in a text', () => {
  const link = { its: 'a link' };
  assert.deepEqual(speaking('en').trWith('Next from {place}', { place: link }), ['Next from ', link]);
  assert.deepEqual(speaking('ja', { 'Next from {place}': '{place}の次の曲' }).trWith('Next from {place}', { place: link }), [link, 'の次の曲']);
  assert.deepEqual(speaking('en').trWith('Open {site}, a free website', { site: link }), ['Open ', link, ', a free website']);
});

test('a name that is written in the other direction keeps together', () => {
  assert.equal(speaking('en').tr('“{song}” by {artist}', { song: 'שיר (חי)', artist: 'Ann' }), `“${kept('שיר (חי)')}” by Ann`);
  const hebrew = speaking('he', { 'Added to {playlist}': 'נוסף אל {playlist}', '{n} songs': { one: 'שיר אחד', two: 'שני שירים', other: '{n} שירים' } });
  assert.equal(hebrew.tr('Added to {playlist}', { playlist: 'Road trip (2)' }), `נוסף אל ${kept('Road trip (2)')}`);
  assert.deepEqual(hebrew.trWith('Added to {playlist}', { playlist: 'Road trip' }), ['נוסף אל ', kept('Road trip')]);
  assert.equal(hebrew.plural(1234, '{n} song', '{n} songs'), '1,234 שירים', 'numbers fit in anywhere');
});

test('names that are kept or handed on have no invisible marks', () => {
  const { bare, tr } = speaking('he', { '{name} Radio': 'הרדיו של {name}' });
  assert.equal(bare(tr('{name} Radio', { name: 'Ann' })), 'הרדיו של Ann');
});

test('sentences follow each other as the language has it', () => {
  const english = speaking('en');
  assert.equal(english.sentences("“nas” doesn't answer", 'Its songs were skipped.'), "“nas” doesn't answer. Its songs were skipped.");
  assert.equal(english.sentences('Is it switched on?', 'Its songs were skipped.'), 'Is it switched on? Its songs were skipped.');
  assert.equal(speaking('ja').sentences('「nas」が応答しません', '次の曲へ進みます。'), '「nas」が応答しません。次の曲へ進みます。');
  assert.equal(speaking('zh-TW').sentences('電源開了嗎？', '已跳過。'), '電源開了嗎？已跳過。');
  assert.equal(speaking('hi').sentences('जवाब नहीं मिला', 'गाने छोड़ दिए गए।'), 'जवाब नहीं मिला। गाने छोड़ दिए गए।');
  assert.equal(speaking('th').sentences('ไม่ตอบสนอง', 'ข้ามเพลงแล้ว'), 'ไม่ตอบสนอง ข้ามเพลงแล้ว', 'Thai has no full stop');
});

test('facts in a line stand in the order of the interface', () => {
  const english = speaking('en');
  assert.equal(english.dotted('Album', 1995, 'Ann'), 'Album • 1995 • Ann');
  assert.equal(english.dotted(null, 'Ann', ''), 'Ann');
  assert.equal(english.dotted(), '');
  assert.equal(english.dotted('דנה', 1995), `\u200e${kept('דנה')} • 1995`, 'and not the other way because of the first name');
  assert.equal(speaking('he').dotted('Ann', 1995), `\u200f${kept('Ann')} • 1995`);
  assert.equal(speaking('he').dotted('Ann'), 'Ann', 'a name alone has its own direction');
  assert.equal(speaking('he').names([{ name: 'Ann' }, { name: 'דנה' }]), `${kept('Ann')}, ${kept('דנה')}`);
  assert.equal(english.names([{ name: 'Ann' }, { name: 'Ben' }]), 'Ann, Ben');
});

test('a list has the commas of the language', () => {
  assert.equal(speaking('en').listed(['2 songs', null, '7 min']), '2 songs, 7 min');
  assert.equal(speaking('en').listed([]), '');
  for (const [code, says] of [['de', 'A, B'], ['ja', 'A、B'], ['zh-TW', 'A、B'], ['ko', 'A, B'], ['fa', 'A، B']]) assert.equal(speaking(code).listed(['A', 'B']), says, code);
  assert.equal(speaking('ja').names([{ name: 'Ann' }, { name: 'Ben' }]), 'Ann、Ben');
});

test('invisible marks are not in the way of a search', () => {
  const { filterTracks } = speaking('fa');
  const songs = [{ title: 'می\u200cخواهم', artists: [{ name: 'Ann' }, { name: 'Ben' }] }];
  for (const text of ['میخواهم', 'می\u200cخواهم', 'ann, ben']) assert.equal(filterTracks(songs, text).length, 1, text);
});

test('several names in a line stand in the order of the interface', () => {
  const both = [{ name: 'Ann' }, { name: 'Ben' }];
  assert.equal(speaking('en').dotted(speaking('en').names(both), '4:03'), 'Ann, Ben • 4:03');
  const { dotted, names, tr } = speaking('he', { 'By {names}': 'מאת {names}' });
  const list = '\u2067\u2068Ann\u2069, \u2068Ben\u2069\u2069'; // the inner marks alone leave the outer ones without a letter to go by
  assert.equal(dotted(names(both), '4:03'), `\u200f${list} • 4:03`);
  assert.equal(tr('By {names}', { names: names(both) }), `מאת ${list}`);
  const english = speaking('en');
  assert.equal(english.dotted(english.names([{ name: 'דנה' }, { name: 'בן' }]), '4:03'), '\u200e\u2066\u2068דנה\u2069, \u2068בן\u2069\u2069 • 4:03');
});

test('what one types finds the things that have every word of it, in any order', () => {
  for (const code of ['en', 'ja', 'fa']) {
    const { finder } = speaking(code);
    const finds = (text) => finder(text)('Écoute', 'Ann Example, Ben', undefined, null);
    for (const text of ['', '  ', 'ecoute', 'ben ann', 'ann, ben', 'Ann、Ben', 'ann، ben', ',']) assert.ok(finds(text), `${code}: ${text}`);
    for (const text of ['ann cleo', 'null', 'undefined']) assert.ok(!finds(text), `${code}: ${text}`);
  }
});

test('what has no translation is said in English', () => {
  const { tr, plural } = speaking('de');
  assert.equal(tr('Something new'), 'Something new');
  assert.equal(plural(2, '{n} song', '{n} songs'), '2 songs');
});

test('every language has its own forms for numbers', () => {
  const russian = speaking('ru', { '{n} songs': { one: '{n} песня', few: '{n} песни', many: '{n} песен', other: '{n} песни' } });
  assert.deepEqual([1, 3, 5, 11, 21, 104].map((n) => russian.plural(n, '{n} song', '{n} songs')), ['1 песня', '3 песни', '5 песен', '11 песен', '21 песня', '104 песни']);
  const japanese = speaking('ja', { '{n} songs': '{n} 曲' });
  assert.deepEqual([1, 2500].map((n) => japanese.plural(n, '{n} song', '{n} songs')), ['1 曲', '2,500 曲']);
  const french = speaking('fr', { '{n} songs': { one: '{n} titre', other: '{n} titres' } });
  assert.deepEqual([0, 1, 2].map((n) => french.plural(n, '{n} song', '{n} songs')), ['0 titre', '1 titre', '2 titres']);
  assert.match(french.plural(1000000, '{n} song', '{n} songs'), /titres$/, 'a rare form that the translation leaves out');
});

test('numbers, lengths and days are written as in the language', () => {
  const german = speaking('de');
  assert.equal(german.number(12345), '12.345');
  assert.equal(german.howLong(3600 + 5 * 60), '1 Std. 5 Min.');
  assert.equal(german.short(1200000), '1,2\u00a0Mio.');
  assert.equal(german.dayName('2026-12-04'), '4. Dezember');
  assert.equal(german.hourName(17), '17 Uhr');
  assert.equal(german.bytes(2.5e9), '2,5\u00a0GB');
  assert.equal(speaking('ja').howLong(3600 + 5 * 60), '1 時間 5 分');
  assert.equal(speaking('ja').dayName('2026-12-04'), '12月4日');
});

test('how long ago something was', () => {
  const now = new Date(2026, 11, 23, 9, 0);
  const at = (...d) => new Date(...d).getTime() / 1000;
  const said = (code) => { const { when } = speaking(code); return [at(2026, 11, 23, 1), at(2026, 11, 22, 1), at(2026, 11, 19), at(2026, 2, 5), at(2025, 11, 5)].map((day) => when(day, now)); };
  assert.deepEqual(said('en'), ['Today', 'Yesterday', '4 days ago', 'Mar 5', 'Dec 5, 2025']);
  assert.deepEqual(said('de'), ['Heute', 'Gestern', 'Vor 4 Tagen', '5. März', '5. Dez. 2025']);
  assert.deepEqual(said('tr').slice(0, 3), ['Bugün', 'Dün', '4 gün önce']);
  assert.deepEqual(said('ja').slice(0, 3), ['今日', '昨日', '4 日前']);
});

test('Persian has its own digits, everywhere', () => {
  const { clock, number, tr, plural } = speaking('fa', { '{n} songs': '{n} آهنگ' });
  assert.equal(clock(3729), '۱:۰۲:۰۹');
  assert.equal(number(12), '۱۲');
  assert.equal(plural(12, '{n} song', '{n} songs'), '۱۲ آهنگ');
  assert.equal(tr('{name}', { name: 'U2' }), kept('U2'));
});

test('titles are put in the order of the language', () => {
  const songs = ['Zebra', 'Ärger', 'Apfel', 'Öl'].map((title, i) => ({ id: String(i), title }));
  const order = (code) => speaking(code).sortTracks(songs, 'title').map((song) => song.title);
  assert.deepEqual(order('de'), ['Apfel', 'Ärger', 'Öl', 'Zebra']);
  assert.deepEqual(order('sv'), ['Apfel', 'Zebra', 'Ärger', 'Öl'], 'in Swedish these letters come last');
});
