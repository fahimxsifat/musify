import test from 'node:test';
import assert from 'node:assert/strict';
import { load } from './load.mjs';

const { Places } = load(['places.js'], ['Places']);
const page = (name, id) => ({ name, id });

test('going somewhere and back again', () => {
  const seen = [];
  const places = new Places((place) => seen.push(place.name));
  places.go(page('home'));
  places.go(page('album', 'a'));
  assert.equal(places.canBack, true);
  places.back();
  assert.equal(places.current.name, 'home');
  assert.equal(places.canForward, true);
  places.forward();
  assert.deepEqual(seen, ['home', 'album', 'home', 'album']);
});

test('opening the page you are on does not add another step', () => {
  const places = new Places(() => {});
  places.go(page('album', 'a'));
  places.go(page('album', 'a'));
  assert.equal(places.canBack, false);
});

test('going to the page you are on is told, so that it can show its beginning', () => {
  const told = [];
  const places = new Places(() => {}, () => 0, () => {}, () => told.push(places.current.name));
  places.go(page('home'));
  assert.deepEqual(told, []);
  places.go(page('home'));
  assert.deepEqual(told, ['home']);
});

test('a new page after going back drops the pages ahead', () => {
  const places = new Places(() => {});
  ['a', 'b', 'c'].forEach((id) => places.go(page('album', id)));
  places.back();
  places.go(page('album', 'd'));
  assert.equal(places.canForward, false);
  places.back();
  assert.equal(places.current.id, 'b');
});

test('typing a search does not leave a trail of half-typed words', () => {
  const places = new Places(() => {});
  places.go(page('home'));
  places.go({ name: 'search', id: 'da' });
  places.replace({ name: 'search', id: 'daft punk' });
  places.back();
  assert.equal(places.current.name, 'home');
  places.forward();
  assert.equal(places.current.id, 'daft punk');
});

test('coming back returns to the same spot on the page', () => {
  const visits = [];
  let scrolled = 0;
  const places = new Places((place, scroll) => { visits.push([place.name, scroll]); scrolled = scroll; }, () => scrolled);
  places.go(page('home'));
  scrolled = 840;
  places.go(page('album', 'a'));
  scrolled = 120;
  places.back();
  places.forward();
  assert.deepEqual(visits, [['home', 0], ['album', 0], ['home', 840], ['album', 120]]);
});

test('a page that takes the place of another starts at its top', () => {
  const visits = [];
  const places = new Places((place, scroll) => visits.push([place.id, scroll]), () => 300);
  places.go(page('search', 'da'));
  places.replace(page('search', 'daft'));
  assert.deepEqual(visits, [['da', 0], ['daft', 0]]);
});

test('at either end nothing happens', () => {
  let moves = 0;
  const places = new Places(() => moves++);
  places.go(page('home'));
  places.back();
  places.forward();
  assert.equal(moves, 1);
});

test('a page that no longer exists is taken out of the trail', () => {
  const places = new Places(() => {});
  places.go(page('home'));
  places.go(page('playlist', 'mine:1'));
  places.go(page('album', 'a'));
  places.go(page('playlist', 'mine:1'));
  places.forget((place) => place.id === 'mine:1');
  assert.equal(places.current.id, 'a');
  places.back();
  assert.equal(places.current.name, 'home');
  assert.equal(places.canBack, false);
});

test('forgetting everything leads home', () => {
  const places = new Places(() => {});
  places.go(page('playlist', 'mine:1'));
  places.forget(() => true);
  assert.equal(places.current.name, 'home');
});

test('coming back gives the very same step, so its page can be kept', () => {
  const steps = [];
  const places = new Places((place, scroll, step) => steps.push(step));
  places.go(page('home'));
  places.go(page('album', 'a'));
  places.back();
  assert.equal(steps[2], steps[0]);
  assert.notEqual(steps[1], steps[0]);
  assert.ok(places.trail.includes(steps[1]));
});

test('a wish to go somewhere is announced, even to where somebody is already', () => {
  const heard = [];
  const places = new Places((place) => heard.push(place.name), () => 0, () => heard.push('wish'));
  places.go(page('home'));
  places.go(page('home'));
  places.go(page('album', 'a'));
  places.back();
  places.forward();
  places.replace(page('album', 'b'));
  assert.deepEqual(heard, ['wish', 'home', 'wish', 'wish', 'album', 'home', 'album', 'album']);
});
