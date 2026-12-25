import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const read = (path) => readFileSync(new URL(`../../musify/${path}`, import.meta.url), 'utf8');

test('the files fit together in one scope', () => {
  const [, list] = read('page.py').match(/SCRIPTS = \[([^\]]*)\]/);
  const files = [...list.matchAll(/"([^"]+)"/g)].map(([, file]) => file);
  assert.ok(files.length > 20);
  new Function('HANDED', `"use strict";\n${files.map((file) => read(`ui/${file}`)).join('\n')}`); // complains about names used twice
});
