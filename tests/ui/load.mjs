// The interface's files share one scope in the app; this loads a few of them the same way. The words always come along, in English.
import { readFileSync } from 'node:fs';

export function load(files, names, globals = {}) {
  const source = ['words.js', ...files].map((f) => readFileSync(new URL(`../../musify/ui/${f}`, import.meta.url), 'utf8')).join('\n');
  const all = { SPOKEN: { code: 'en', words: {} }, ...globals };
  const keys = Object.keys(all);
  return new Function(...keys, `"use strict";\n${source}\nreturn {${names.join(',')}};`)(...keys.map((k) => all[k]));
}
