// SPDX-License-Identifier: MIT
// Things that open over the page: menus, short questions, and messages that go away by themselves.
// None of them may cover YouTube's player; it is stacked above them, and they keep out of its way.

function playerBox() {
  const stage = document.getElementById('stage');
  return stage && !stage.hidden ? stage.getBoundingClientRect() : null;
}

// Moves `element` near (x, y), inside the window and beside the player. Where it is too high, it scrolls.
// `other` is where it may go instead when there is no room for it at x. `around` is what it keeps clear of, and it stays
// above `floor` if it can.
function settle(element, x, y, { other = null, around = playerBox(), floor = innerHeight } = {}) {
  element.style.maxHeight = '';
  const { width, height } = element.getBoundingClientRect();
  if (other !== null && (x < MARGIN || x + width > innerWidth - MARGIN)) x = other;
  const above = (bottom) => roomFor({ x, y, width, height }, { width: innerWidth, height: bottom }, around);
  const first = above(floor);
  const spot = first.height < height ? above(innerHeight) : first;
  const pixels = (value) => `${Math.floor(value)}px`;
  Object.assign(element.style, { left: pixels(spot.x), top: pixels(spot.y), right: 'auto', margin: 0, maxHeight: spot.height < height ? pixels(spot.height) : '' });
}

// ---- menus

const menus = {
  open: [], // the menu, and the smaller menu that opened from it
  shut: null, // the button whose menu was closed by pressing it again
  close(from = 0) {
    const closing = menus.open.splice(from);
    for (const { element, by } of closing) { element.remove(); by?.setAttribute('aria-expanded', 'false'); }
    if (from === 0 && closing.length) {
      menus.watch.abort();
      if (closing[0].focus?.isConnected) closing[0].focus.focus({ preventScroll: true });
    }
  },
};

// `items`: { name, icon, run, sub, checked, off, danger }, or LINE between groups. Empty ones are left out.
// `at` is a mouse event, or the button that the menu belongs to. They begin at the same side, or with `end` they end there.
function openMenu(items, at, more) {
  const element = buildMenu(items, 0);
  if (!openAt(element, at, more)) return;
  const keyboard = at instanceof Element || (at.clientX === 0 && at.clientY === 0);
  if (keyboard) menuEntries(element)[0]?.focus(); else element.focus();
}

// A small window with anything in it, which stays open until there is a click somewhere else. Gives `closed`, a signal, and
// `settle()` for when what is in it has changed; or null if the button has closed it.
function openSheet(name, at, more, ...children) {
  const element = h('div.sheet', {
    role: 'dialog', tabIndex: -1, aria: { label: name },
    onkeydown: (event) => { if (event.key === 'Escape') { event.preventDefault(); menus.close(); } event.stopPropagation(); },
  }, children);
  if (!openAt(element, at, more)) return null;
  element.focus();
  return { closed: menus.watch.signal, settle: () => { if (element.isConnected) settleAt(element, at, more); } };
}

// Where something goes that opens next to what lies between `left` and `right`: first the way one reads, then the other way.
function onwards(element, left, right) {
  const ways = [right + 2, left - 2 - element.offsetWidth];
  return ONWARD > 0 ? ways : ways.reverse();
}

function settleAt(element, at, { end = false } = {}) {
  if (!(at instanceof Element)) { settle(element, onwards(element, at.clientX, at.clientX)[0], at.clientY + 2); return; }
  element.style.maxHeight = '';
  const box = at.getBoundingClientRect();
  const below = box.bottom + 4 + element.offsetHeight < innerHeight;
  const toTheRight = end === ONWARD > 0;
  settle(element, toTheRight ? box.right - element.offsetWidth : box.left, below ? box.bottom + 4 : box.top - 4 - element.offsetHeight);
}

function openAt(element, at, more) {
  menus.close();
  if (menus.shut === at) { menus.shut = null; return false; }
  document.body.append(element);
  const entry = { element, focus: document.activeElement };
  settleAt(element, at, more);
  if (at instanceof Element) {
    at.setAttribute('aria-expanded', 'true');
    entry.by = at;
  }
  menus.open.push(entry);
  menus.watch = new AbortController();
  const { signal } = menus.watch;
  const outside = (event) => !event.target.closest?.('.menu, .sheet');
  addEventListener('pointerdown', (event) => {
    if (!outside(event)) return;
    menus.close();
    if (!entry.by?.contains(event.target)) return;
    menus.shut = entry.by; // the click that follows doesn't open it again
    addEventListener('pointerdown', () => { menus.shut = null; }, { capture: true, once: true });
  }, { signal, capture: true });
  addEventListener('blur', () => menus.close(), { signal });
  addEventListener('wheel', (event) => { if (outside(event)) menus.close(); }, { signal, passive: true });
  return true;
}

function menuEntries(menu) { return [...menu.querySelectorAll('[role^=menuitem]:not([aria-disabled=true])')]; }

function buildMenu(items, depth) {
  const menu = h(`div.menu${depth ? '.sub' : ''}`, { role: 'menu', tabIndex: -1, onkeydown: (event) => menuKey(event, menu, depth) });
  const wanted = items.filter(Boolean);
  for (const [i, item] of wanted.entries()) {
    if (item === LINE) {
      if (i && wanted[i - 1] !== LINE && wanted.slice(i).some((other) => other !== LINE)) menu.append(h('hr'));
      continue;
    }
    const entry = h('button', {
      type: 'button', role: item.checked === undefined ? 'menuitem' : 'menuitemradio', tabIndex: -1,
      class: item.danger ? 'danger' : '', aria: { ...(item.checked === undefined ? {} : { checked: item.checked }), ...(item.off ? { disabled: true } : {}), ...(item.sub ? { haspopup: 'menu' } : {}) },
      onclick: (event) => {
        if (item.off) return;
        if (item.sub) { openSub(item, entry, depth, event.detail === 0); return; } // 0: with the keyboard
        menus.close();
        item.run();
      },
    }, icon(item.checked ? 'check' : item.icon || 'x', 18), h('span', { dir: 'auto' }, item.name), item.sub && icon('chevron-right', 16));
    if (!item.icon && !item.checked) entry.firstChild.style.visibility = 'hidden';
    entry.addEventListener('pointerenter', () => {
      if (!item.off) entry.focus({ preventScroll: true }); // so that only one entry is highlighted
      clearTimeout(menus.soon);
      menus.soon = setTimeout(() => { if (item.sub && !item.off) openSub(item, entry, depth); else menus.close(depth + 1); }, 140);
    });
    menu.append(entry);
  }
  return menu;
}

// `enter`: the keyboard goes on inside it.
function openSub(item, entry, depth, enter = false) {
  if (menus.open[depth + 1]?.by === entry) {
    if (enter) menuEntries(menus.open[depth + 1].element)[0]?.focus();
    return;
  }
  menus.close(depth + 1);
  if (!entry.isConnected) return;
  const element = buildMenu(item.sub(), depth + 1);
  document.body.append(element);
  const box = entry.getBoundingClientRect();
  const [x, other] = onwards(element, box.left, box.right);
  settle(element, x, box.top - 6, { other });
  entry.setAttribute('aria-expanded', 'true');
  menus.open.push({ element, by: entry });
  if (enter) menuEntries(element)[0]?.focus();
}

const isTab = (event) => event.key === 'Tab' || event.keyCode === 9; // together with Shift, WebKitGTK gives it no name

function menuKey(event, menu, depth) {
  const entries = menuEntries(menu);
  const at = entries.indexOf(document.activeElement);
  const to = { ArrowDown: at + 1, ArrowUp: at < 0 ? entries.length - 1 : at - 1, Home: 0, End: entries.length - 1 }[event.key];
  const [inwards, outwards] = ONWARD > 0 ? ['ArrowRight', 'ArrowLeft'] : ['ArrowLeft', 'ArrowRight'];
  if (to !== undefined) entries[(to + entries.length) % entries.length]?.focus();
  else if (event.key === 'Escape' || isTab(event)) menus.close();
  else if (event.key === outwards && depth) { const { by } = menus.open[depth]; menus.close(depth); by.focus(); }
  else if (event.key === inwards) entries[at]?.getAttribute('aria-haspopup') && entries[at].click();
  else return;
  event.preventDefault();
  event.stopPropagation();
}

// ---- a window in the middle that everything else waits for

let question = null; // closes the one that is open
const leaveQuestion = () => question?.();

// `fill(dialog, close)` puts something in it, and gives what the keyboard is on at first. The answer is what `close` was
// given, or null.
function openDialog(name, fill) {
  menus.close();
  leaveQuestion();
  return new Promise((answer) => {
    const close = (value = null) => {
      if (question !== close) return;
      question = null;
      dialog.remove();
      desk.asking(false);
      before?.focus?.({ preventScroll: true });
      answer(value);
    };
    const before = document.activeElement;
    const dialog = h('dialog.ask', { aria: { label: name } });
    const first = fill(dialog, close);
    dialog.addEventListener('keydown', (event) => {
      event.stopPropagation();
      if (event.key === 'Escape') { event.preventDefault(); close(); }
      if (!isTab(event)) return;
      const stops = [...dialog.querySelectorAll('input, textarea, button')];
      const next = stops[(stops.indexOf(document.activeElement) + (event.shiftKey ? -1 : 1) + stops.length) % stops.length];
      event.preventDefault();
      next.focus();
    });
    document.body.append(dialog);
    dialog.show();
    question = close;
    desk.asking(true);
    placeQuestion();
    first.focus();
    first.select?.();
  });
}

// Part of a question: what is to be seen of it, and its answer. `on` makes it a switch.
function fieldOf({ name, value = '', placeholder = '', max = 150, lines, on }) {
  if (on !== undefined) {
    const line = switchLine(name, (now) => line.show(now));
    line.show(on);
    return { shown: line, input: line, answer: () => line.getAttribute('aria-checked') === 'true' };
  }
  const input = h(lines ? 'textarea' : 'input', { value: value || '', dir: 'auto', placeholder, maxLength: max, rows: lines, spellcheck: false, aria: { label: name } });
  return { shown: h('label', h('span', name), input), input, answer: () => input.value.trim() };
}

// A short question, answered with the fields' values, or null when it is closed. `other` is one more button; the answer is
// then { other: true }. With `danger` nothing happens when Enter is pressed too often.
function askFor({ title, text, picture, fields = [], button: confirm, other, danger = false }) {
  return openDialog(title, (dialog, close) => {
    const parts = fields.filter(Boolean).map((field) => [field.key, fieldOf(field)]);
    const no = h('button.quiet', { type: 'button', onclick: () => close() }, tr('Cancel'));
    const yes = h('button.strong', { class: danger ? 'danger' : '', type: 'submit' }, confirm);
    dialog.append(h('form', {
      onsubmit: (event) => {
        event.preventDefault();
        close(Object.fromEntries(parts.map(([key, part]) => [key, part.answer()])));
      },
    }, h('h2', title), text && h('p', text), picture, parts.map(([, part]) => part.shown),
    h('div.answers', no, other && h('button.quiet', { type: 'button', onclick: () => close({ other: true }) }, other), yes)));
    return parts[0]?.[1].input || (danger ? no : yes);
  });
}

// Where the style sheet puts it, or beside YouTube's player.
function placeQuestion() {
  const dialog = document.querySelector('dialog.ask');
  if (!dialog) return;
  dialog.removeAttribute('style');
  const box = dialog.getBoundingClientRect();
  settle(dialog, box.left, box.top);
}

// ---- messages

// In the middle, just above the bar, or wherever YouTube's player leaves room, and what is told about it.
function placeMessages() {
  const holder = document.getElementById('toasts');
  if (!holder?.children.length) return;
  const bottom = document.getElementById('bar').getBoundingClientRect().top || innerHeight;
  const card = document.getElementById('floating');
  const around = card.checkVisibility() ? card.getBoundingClientRect() : playerBox();
  settle(holder, (innerWidth - holder.offsetWidth) / 2, bottom - 20 - holder.offsetHeight, { around, floor: bottom });
}

function toast(text, { action, run } = {}) {
  const holder = document.getElementById('toasts');
  const message = h('div.toast', h('span', text));
  const leave = () => { message.classList.add('leaving'); setTimeout(() => message.remove(), 200); };
  if (action) message.append(h('button', { type: 'button', onclick: () => { leave(); run(); } }, action));
  [...holder.children].filter((other) => other.firstChild.textContent === text).forEach((other) => other.remove());
  holder.append(message);
  while (holder.children.length > 3) holder.firstChild.remove();
  placeMessages();
  let timer = setTimeout(leave, action ? 7000 : 4000);
  message.addEventListener('pointerenter', () => clearTimeout(timer));
  message.addEventListener('pointerleave', () => { timer = setTimeout(leave, 2500); });
}

const complain = (problem) => toast(explain(problem));

// For when the window, the panel, the large view or YouTube's player changed.
function makeRoom() {
  menus.close();
  placeQuestion();
  placeMessages();
}
