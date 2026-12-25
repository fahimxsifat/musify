// SPDX-License-Identifier: MIT
// YouTube's player on the page. Moving it to another parent would restart it, so it stays put and is
// laid over whichever `.stage-slot` is in view. YouTube asks that it is always visible, at least
// 200 by 200 pixels, with nothing on top; the style sheet and the window tests keep to that.

const SCRIPT_TAKES_AT_MOST = 12000; // milliseconds

const stage = {
  element: h('div', { id: 'stage', hidden: true }),
  script: null,

  // Loads YouTube's own script the first time it is needed.
  prepare() {
    if (window.YT?.Player) return Promise.resolve();
    stage.script ||= new Promise((done, failed) => {
      const script = h('script', { src: 'https://www.youtube.com/iframe_api' });
      const giveUp = () => { stage.script = null; script.remove(); failed(new Error('unreachable')); };
      const timer = setTimeout(giveUp, SCRIPT_TAKES_AT_MOST);
      window.onYouTubeIframeAPIReady = () => { clearTimeout(timer); done(); };
      script.addEventListener('error', () => { clearTimeout(timer); giveUp(); });
      document.head.append(script);
    });
    return stage.script;
  },

  async open(id, { start, autoplay }, events) {
    await stage.prepare();
    const place = h('div');
    stage.element.replaceChildren(place);
    return new YT.Player(place, {
      width: '100%', height: '100%', videoId: id, events,
      playerVars: {
        autoplay: autoplay ? 1 : 0, start: Math.floor(start), controls: 0, disablekb: 1, fs: 0, rel: 0, iv_load_policy: 3,
        playsinline: 1, origin: location.origin, hl: HANDED.youtubeLanguage,
      },
    });
  },

  lay() {
    const { yt } = player.engines;
    const inUse = player.engine === yt || player.leaving === yt;
    document.body.classList.toggle('video', inUse);
    const slot = inUse ? [...document.querySelectorAll('.stage-slot')].find((s) => s.checkVisibility({ visibilityProperty: true })) : null;
    stage.element.hidden = !slot;
    const box = slot?.getBoundingClientRect();
    const where = box && ['left', 'top', 'width', 'height'].map((side) => [side, `${Math.round(box[side])}px`]);
    if (where) Object.assign(stage.element.style, Object.fromEntries(where));
    if (String(where) === stage.where) return;
    stage.where = String(where);
    store.tell('stage'); // what is open over the page keeps clear of it
  },
};
