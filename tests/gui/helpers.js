// What a person would look for and do, for the tests that drive the real window.
(() => {
  if (!['app.musify.musify', '127.0.0.1'].includes(location.hostname)) return; // the app, or the page on a phone
  const seen = (e) => {
    const box = e.getBoundingClientRect();
    return box.width > 0 && box.height > 0 && getComputedStyle(e).visibility !== 'hidden';
  };
  const read = (text) => text.replace(/[\u200e\u200f\u2066-\u2069]/g, '').replace(/\s+/g, ' ').trim(); // without marks that nobody can see
  const words = (e) => read(e.getAttribute('aria-label') || e.innerText || '');
  const place = (where) => (typeof where === 'string' ? T.one(where) : where || document); // null when it isn't there
  const T = window.T = {
    all: (selector, where) => [...(place(where)?.querySelectorAll(selector) || [])].filter(seen),
    one: (selector, where) => T.all(selector, where)[0] || null,
    texts: (selector, where) => T.all(selector, where).map((e) => read(e.innerText)),
    // A button, link or menu entry by its name.
    named: (name, where) => T.all('button,a,[role=link],[role^=menuitem],[role=tab],[role=slider],input,textarea', where)
      .find((e) => words(e) === name) || null,
    press: (name, where) => {
      const e = T.named(name, where);
      if (!e) throw new Error(`nothing called “${name}”; there is: ${T.all('button,a,[role^=menuitem],[role=tab]', where).map(words).join(' | ')}`);
      e.click();
      return true;
    },
    pointer: (e, type, more = {}) => {
      const box = e.getBoundingClientRect();
      const at = { clientX: box.x + box.width / 2, clientY: box.y + box.height / 2, ...more };
      const target = more.on || e;
      delete at.on;
      return target.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, composed: true, pointerId: 1, isPrimary: true, button: 0, buttons: 1, ...at }));
    },
    tap: (e, more = {}) => {
      for (const type of ['pointerdown', 'pointerup']) T.pointer(e, type, more);
      e.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: 1, ...more }));
    },
    twice: (e) => {
      T.tap(e); T.tap(e);
      e.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, cancelable: true, detail: 2 }));
    },
    menu: (e) => {
      const box = e.getBoundingClientRect();
      e.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, button: 2, clientX: box.x + 20, clientY: box.y + 10 }));
    },
    key: (key, more = {}, target) => (target || document.activeElement || document.body)
      .dispatchEvent(new KeyboardEvent('keydown', { key, code: more.code || key, bubbles: true, cancelable: true, ...more })),
    // Drags one thing to a spot on another: 0 is its top edge, 1 its bottom.
    drag: async (from, to, spot = 0.5) => {
      const a = from.getBoundingClientRect(), b = to.getBoundingClientRect();
      const start = { clientX: a.x + 40, clientY: a.y + a.height / 2 }, end = { clientX: b.x + 40, clientY: b.y + b.height * spot };
      T.pointer(from, 'pointerdown', start);
      for (let i = 1; i <= 6; i++) {
        const at = { clientX: start.clientX + (end.clientX - start.clientX) * i / 6, clientY: start.clientY + (end.clientY - start.clientY) * i / 6 };
        const over = document.elementFromPoint(at.clientX, at.clientY) || document.body;
        T.pointer(from, 'pointermove', { ...at, on: over });
        await new Promise((r) => setTimeout(r, 16));
      }
      T.pointer(from, 'pointerup', { ...end, on: document.elementFromPoint(end.clientX, end.clientY) || document.body, buttons: 0 });
    },
    type: (e, text) => {
      const set = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e), 'value').set;
      e.focus();
      set.call(e, text);
      e.dispatchEvent(new Event('input', { bubbles: true }));
    },
    // Which of these texts have no room where they are: something is cut off, or a word goes on in the next line.
    cramped: (texts, within = document.body) => {
      const wanted = new Set(texts), found = new Set();
      const pen = document.createElement('canvas').getContext('2d');
      // What slides in goes on doing so between two looks at it, so it is brought to its place.
      for (const one of document.getAnimations()) if (Number.isFinite(one.effect.getComputedTiming().endTime)) one.finish();
      // From where to where the ink of a text goes, with the marks above its first line and below its last one.
      const inkOf = (node) => {
        const signs = [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(node.data)].map(({ segment, index }) => {
          const sign = document.createRange();
          sign.setStart(node, index); sign.setEnd(node, index + segment.length);
          return { segment, box: sign.getBoundingClientRect() };
        }).filter(({ box }) => box.width);
        pen.font = getComputedStyle(node.parentElement).font.replace(/([\d.]+)px/, (_, size) => `${size * 10}px`); // small ones are rounded
        const [first, last] = [signs[0].box, signs.at(-1).box];
        const reach = (line) => pen.measureText(signs.filter(({ box }) => Math.abs(box.top - line.top) < line.height / 2).map(({ segment }) => segment).join(''));
        const [above, below] = [reach(first), reach(last)];
        const foot = (line, { fontBoundingBoxAscent: up, fontBoundingBoxDescent: down }) => (line.top + line.bottom + (up - down) / 10) / 2;
        return { top: foot(first, above) - above.actualBoundingBoxAscent / 10, bottom: foot(last, below) + below.actualBoundingBoxDescent / 10 };
      };
      const walk = document.createTreeWalker(within, NodeFilter.SHOW_TEXT);
      while (walk.nextNode()) {
        const { currentNode: node } = walk, text = read(node.data), all = document.createRange();
        if (!wanted.has(text) || !node.parentElement.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) continue;
        all.selectNodeContents(node);
        const box = all.getBoundingClientRect(), line = all.getClientRects()[0]?.height || 0;
        if (!box.width) continue;
        const ink = inkOf(node);
        // What lies around it: the first that cuts things off counts, unless one can scroll there.
        let across = true, down = true;
        for (let at = node.parentElement; at && (across || down); at = at.parentElement) {
          const { display, overflowX, overflowY, position } = getComputedStyle(at), room = at.getBoundingClientRect();
          if (display === 'inline' || display === 'contents') continue;
          if (across && overflowX !== 'visible') {
            across = false;
            if (!['auto', 'scroll'].includes(overflowX) && Math.max(room.left - box.left, box.right - room.right) > 1) found.add(text);
          }
          if (down && overflowY !== 'visible') {
            down = false;
            if (!['auto', 'scroll'].includes(overflowY) && Math.max(room.top - ink.top, ink.bottom - room.bottom) > .75) found.add(text);
          }
          if (position === 'fixed') break;
        }
        if (box.height < line * 1.5) continue;
        for (const { 0: word, index } of node.data.matchAll(/[^\s\-\u2010-\u2015/\u00ad.:()\u0e00-\u0e7f\u3000-\u9fff\uff00-\uffef]{2,}/g)) { // not in scripts without spaces
          const part = document.createRange();
          part.setStart(node, index); part.setEnd(node, index + word.length);
          const pieces = [...part.getClientRects()].filter((piece) => piece.width); // an empty one can stand at the end of the line before
          if (pieces.some((piece) => piece.top > pieces[0].top + line / 2)) found.add(text);
        }
      }
      for (const field of within.querySelectorAll('input[placeholder], textarea[placeholder]')) {
        const text = read(field.placeholder), { font, paddingLeft, paddingRight } = getComputedStyle(field);
        pen.font = font;
        if (wanted.has(text) && !field.value && field.checkVisibility() && pen.measureText(text).width > field.clientWidth - parseFloat(paddingLeft) - parseFloat(paddingRight) + 1) found.add(text);
      }
      return [...found];
    },
    // The buttons in there that lie on another one, or stick out.
    crowded: (where) => {
      const { left, right } = T.one(where).getBoundingClientRect();
      const all = T.all('button', where).map((button) => [button.ariaLabel || button.innerText, button.getBoundingClientRect()]);
      const meet = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 1 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 1;
      return all.filter(([, is], i) => is.left < left - 1 || is.right > right + 1 || all.some(([, other], j) => j < i && meet(is, other))).map(([name]) => name);
    },
    // How well the text of an element can be read on what is behind it: 21 is black on white, 4.5 is enough.
    contrast: (e, behind) => {
      const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
      const paint = (colour) => { pen.fillStyle = colour; pen.fillRect(0, 0, 1, 1); };
      const grounds = [];
      for (let at = behind || e; at; at = at.parentElement) grounds.unshift(getComputedStyle(at).backgroundColor);
      grounds.forEach(paint);
      const light = () => {
        const [r, g, b] = [...pen.getImageData(0, 0, 1, 1).data].map((v) => { const c = v / 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const ground = light();
      paint(getComputedStyle(e).color);
      const [low, high] = [ground, light()].sort((a, b) => a - b);
      return (high + 0.05) / (low + 0.05);
    },
    problems: [],
    // How many things listen to what the app keeps track of.
    listening: () => listening.size,
  };

  const listening = new Set();
  const { addEventListener: listen } = EventTarget.prototype;
  EventTarget.prototype.addEventListener = function (kind, react, options) {
    const target = this ?? window;
    if (target.constructor.name === 'Store' && !options?.signal?.aborted) {
      const one = {};
      listening.add(one);
      if (options?.signal) listen.call(options.signal, 'abort', () => listening.delete(one));
    }
    return listen.call(target, kind, react, options);
  };
  addEventListener('error', (e) => T.problems.push(`${e.message} (${e.filename}:${e.lineno})`));
  addEventListener('unhandledrejection', (e) => T.problems.push(`unhandled: ${e.reason?.message || e.reason}\n${e.reason?.stack || ''}`));
  addEventListener('securitypolicyviolation', (e) => T.problems.push(`blocked by policy: ${e.violatedDirective} ${e.blockedURI}`));
})();
