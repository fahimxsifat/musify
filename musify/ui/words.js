// SPDX-License-Identifier: MIT
// What the interface says, in the listener's language. The code has it in English, and SPOKEN.words has the translations, by the English text.

const LANG = SPOKEN.code;
const FORMS = new Intl.PluralRules(LANG);
const NUMBERS = new Intl.NumberFormat(LANG);

const number = (n, how) => (how ? n.toLocaleString(LANG, how) : NUMBERS.format(n));

// Persian, for example, has digits of its own.
const OWN_DIGITS = [...Array(10).keys()].map((digit) => NUMBERS.format(digit));
const inOwnDigits = (text) => (OWN_DIGITS[0] === '0' ? text : text.replace(/[0-9]/g, (digit) => OWN_DIGITS[digit]));

const capital = (text) => text.replace(/^./u, (letter) => letter.toLocaleUpperCase(LANG));

// What stands between the things of a list: listed(['2 songs', '7 min']) → '2 songs, 7 min'. Nothing is said of what is missing.
const COMMA = { fa: '، ', ja: '、', zh: '、', 'zh-TW': '、', 'zh-HK': '、' }[LANG] || ', ';
const listed = (things) => things.filter(Boolean).join(COMMA);

// One sentence after the other. The first may come without its full stop, as problems do that are also told alone.
const STOP = { hi: '।', th: '', ja: '。', zh: '。', 'zh-TW': '。', 'zh-HK': '。' }[LANG] ?? '.';
const sentences = (first, second) => `${first}${/[.?!…。？！।]$/.test(first) ? '' : STOP}${STOP === '。' ? '' : ' '}${second}`;

// ---- from right to left

const ONWARD = SPOKEN.direction === 'rtl' ? -1 : 1; // the way one reads: +1 to the right, -1 to the left

// A name that is written in the other direction would mix up the sentence that it stands in. Between two invisible marks it
// keeps together, and with it what follows. Numbers fit in anywhere. Several names, which have such marks of their own, stand in
// the order of the interface; one alone goes by its first letter.
const LEFTWARD = '\\u0590-\\u08ff\\ufb1d-\\ufdff\\ufe70-\\ufefc'; // Hebrew, Arabic and their relatives
const LEFTWARDS = new RegExp(`[${LEFTWARD}]`, 'u');
const OTHER_WAY = ONWARD > 0 ? LEFTWARDS : /[^\p{N}\p{P}\p{Z}]/u;
const MARK_OF_SEVERAL = ONWARD > 0 ? '\u2066' : '\u2067';
const isolated = (name) => (typeof name === 'string' && OTHER_WAY.test(name) ? `${name.includes('\u2068') ? MARK_OF_SEVERAL : '\u2068'}${name}\u2069` : name);

// The way that a text goes by itself: its first letter says it.
function wayOf(text) {
  const [letter] = text.match(/\p{L}/u) || [];
  return letter ? LEFTWARDS.test(letter) ? -1 : 1 : ONWARD;
}

// Without those marks: for what other programs get.
const bare = (text) => text.replace(/[\u200e\u200f\u2066-\u2069]/g, '');

// ---- texts

const filled = (text, values) => (values ? text.replace(/\{(\w+)\}/g, (whole, name) => isolated(values[name]) ?? whole) : text);

// tr('Added to {playlist}', { playlist: 'Road trip' }) → 'Added to Road trip'
const tr = (text, values) => filled(SPOKEN.words[text] ?? text, values);

// The same with links or other elements inside: a list for h().
const trWith = (text, parts) => (SPOKEN.words[text] ?? text).split(/\{(\w+)\}/).map((piece, i) => (i % 2 ? isolated(parts[piece]) : piece)).filter(Boolean);

// plural(3, '{n} song', '{n} songs') → '3 songs'. A translation has a text for each form that its language has.
function plural(n, one, many, values) {
  const forms = SPOKEN.words[many] ?? { one, other: many };
  const form = typeof forms === 'string' ? forms : forms[FORMS.select(n)] ?? forms.other ?? many;
  return filled(form, { n: number(n), ...values });
}
