// SPDX-License-Identifier: MIT
// Making things on the page. Text always goes in as text, never as markup.

// Names, and what other people wrote, go the way of their own language, whichever way the interface goes. Where such a line
// begins stays the same (style.css). `dir: null` is for a line that has more in it than text.
const OWN_WAY = ['title', 'under', 'artists', 'description'];

// h('button.play.big', { onclick: go, aria: { label: 'Play' } }, icon('play'), 'Play')
function h(kind, options, ...children) {
  if (options instanceof Node || typeof options !== 'object' || Array.isArray(options) || options === null) {
    children.unshift(options);
    options = {};
  }
  const [tag, ...classes] = kind.split('.');
  const element = document.createElement(tag || 'div');
  if (classes.length) element.className = classes.join(' ');
  if (options.dir === undefined && classes.some((name) => OWN_WAY.includes(name))) element.dir = 'auto';
  for (const [name, value] of Object.entries(options)) {
    if (value === undefined || value === null) continue;
    if (name.startsWith('on')) element.addEventListener(name.slice(2), value);
    else if (name === 'class') element.classList.add(...String(value).split(' ').filter(Boolean));
    else if (name === 'style') for (const [k, v] of Object.entries(value)) element.style.setProperty(k, v ?? '');
    else if (name === 'data') Object.assign(element.dataset, value);
    else if (name === 'aria') for (const [k, v] of Object.entries(value)) element.setAttribute(`aria-${k}`, v);
    else if (name in element) element[name] = value;
    else element.setAttribute(name, value);
  }
  put(element, children);
  return element;
}

function put(element, children) {
  for (const child of [children].flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    element.append(child instanceof Node ? child : String(child));
  }
  return element;
}

function refill(element, ...children) {
  element.replaceChildren();
  return put(element, children);
}

const drawn = {};

// What this computer or phone was asked for: more contrast, and less motion. The styles go by these marks and don't ask for
// themselves, because WebKitGTK keeps the styles it has when somebody changes such a setting, and only tells the scripts.
const ASKED_FOR = { contrast: '(prefers-contrast: more)', calm: '(prefers-reduced-motion: reduce)' };
function followTheDesktop() {
  for (const [name, question] of Object.entries(ASKED_FOR)) {
    const asked = matchMedia(question);
    const mark = () => document.documentElement.toggleAttribute(`data-${name}`, asked.matches);
    asked.addEventListener('change', mark);
    mark();
  }
}
const isCalm = () => 'calm' in document.documentElement.dataset;
const pace = () => (isCalm() ? 'instant' : 'smooth'); // how something moves into view

// A part of a drawing.
function shape(kind, more = {}) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', kind);
  for (const [name, value] of Object.entries(more)) element.setAttribute(name, value);
  return element;
}

function icon(name, size = 20) {
  if (!drawn[name]) {
    const sheet = document.createElement('template');
    sheet.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
    drawn[name] = sheet.content.firstChild;
  }
  const svg = drawn[name].cloneNode(true);
  svg.setAttribute('width', size);
  svg.setAttribute('height', size);
  svg.dataset.icon = name;
  return svg;
}
