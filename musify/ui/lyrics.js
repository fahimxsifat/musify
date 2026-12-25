// SPDX-License-Identifier: MIT
// The words of the song that is playing. When their times are known they follow the music, word by word where possible.
// Episodes of podcasts have what is written about them instead.

const HANDS_OFF = 4000; // milliseconds without scrolling before the lyrics follow the song again
const EARLY = 0.25; // seconds; a line that lights up a touch early reads better than one that is late
const STEP = 0.5; // seconds
const FURTHEST = 30;
const SCRIPTS_WITH_SOUNDS = ['Hang', 'Hira', 'Kana', 'Han', 'Cyrl', 'Grek', 'Deva', 'Beng', 'Guru', 'Gujr', 'Taml', 'Telu', 'Knda', 'Mlym', 'Geor', 'Armn'];
const OTHER_LETTERS = new RegExp(`[${SCRIPTS_WITH_SOUNDS.map((name) => `\\p{sc=${name}}`).join('')}]`, 'u'); // those that latin.py can read
const LANGUAGES = new Intl.DisplayNames([LANG], { type: 'language' });
const languageName = (code) => LANGUAGES.of({ zh: 'zh-Hans', zh_hant: 'zh-Hant' }[code] || code);
const HOW_WELL = { words: tr('Word by word'), lines: tr('Line by line'), text: tr('Without times'), instrumental: tr('Instrumental') };

class Lyrics {
  // `inView()` says whether anyone can see them; until then nothing is looked up.
  constructor(inView) {
    this.inView = inView;
    this.lines = h('div.lyric-lines');
    this.tools = iconButton(tr('Lyrics options'), 'sliders-horizontal', () => openMenu(this.options(), this.tools), { size: 18, hidden: true, aria: { haspopup: 'menu' } });
    this.fetching = h('div.fetching', { hidden: true, role: 'status' }); // a language that has to be downloaded
    this.element = h('div.lyrics.scroll', { tabIndex: 0, aria: { label: tr('Lyrics') } }, this.buildTiming(), this.fetching, this.lines);
    this.song = null;
    this.found = null;
    this.synced = [];
    this.parts = []; // for each line, the words that light up one after the other
    this.shift = 0; // seconds that the words come too early
    this.at = -2;
    this.touched = -Infinity;
    for (const kind of ['wheel', 'pointerdown', 'keydown']) this.element.addEventListener(kind, () => { this.touched = performance.now(); }, { passive: true });
    this.lines.addEventListener('contextmenu', (event) => {
      const line = event.target.closest('.lyric, .lyric-plain');
      if (line?.dataset.text && !this.picking) openMenu(this.lineOptions(line), event);
    });
    store.addEventListener('player', () => { this.refresh(); this.follow(); });
    store.addEventListener('panel', () => { this.refresh(); this.follow(); });
    store.addEventListener('time', () => this.follow());
    store.addEventListener('timing', ({ detail }) => { if (detail.song === this.song) this.setShift(detail.shift); });
    store.addEventListener('lyrics', ({ detail: song }) => { if (song === this.song) this.lookAgain(); });
    store.addEventListener('translator', ({ detail: part }) => { if (this.arriving) this.arriving.textContent = `${tr('Downloading…')} ${number(Math.floor(part * 100) / 100, { style: 'percent' })}`; });
    store.addEventListener('translated', () => { if (!this.fetching.hidden) this.addTranslation(); }); // the other view got the language
    store.addEventListener('setting', ({ detail: key }) => {
      if (!this.found) return;
      if (key === 'latin') this.addLatin();
      if (key === 'translation') this.addTranslation();
    });
  }

  lookAgain() { this.song = null; this.refresh(); }

  async refresh() {
    const { track } = player;
    if (!track || !this.inView() || this.song === songId(track)) return;
    const song = this.song = songId(track);
    this.track = original(track);
    const talk = isEpisode(track);
    this.element.setAttribute('aria-label', talk ? tr('About this episode') : tr('Lyrics'));
    this.show(null, outlines([70, 92, 56, 84, 64, 88, 48].map((width) => h('i.line', { style: { width: `${width}%` } }))));
    this.tools.hidden = true;
    let found;
    try { found = await (talk ? api.aboutSong(song) : api.lyrics(this.track)); } catch (problem) {
      if (this.song === song) this.show(null, h('p.quiet-text', explain(problem)), againButton(() => this.lookAgain()));
      return;
    }
    if (this.song !== song) return;
    if (talk) {
      this.show(null, found.description ? h('p.show-notes', { dir: 'auto' }, withLinks(found.description, this.track, { links: true })) : h('p.quiet-text', tr('Nothing is written about this episode.')));
      return;
    }
    this.tools.hidden = false;
    if (found?.instrumental) this.show(null, h('p.quiet-text', tr('This one has no words. Enjoy the music.')));
    else if (found?.synced?.length || found?.plain) this.show(found);
    else this.show(null, h('p.quiet-text', tr('No lyrics were found for this song.')), h('button.pill', { type: 'button', onclick: () => this.lookForOthers() }, tr('Look for others')));
  }

  // `found` is what came from the lyrics service; `instead` is shown when there is nothing.
  show(found, ...instead) {
    this.found = found;
    this.picking?.leave();
    this.synced = found?.synced || [];
    this.parts = [];
    this.at = -2;
    this.element.scrollTop = 0;
    if (!this.synced.length) this.timing.hidden = true;
    this.fetching.hidden = true;
    refill(this.lines, instead,
      this.synced.length ? this.synced.map((line, i) => this.timedLine(line, i)) : found?.plain?.split('\n').map((text) => h('p.lyric-plain', { dir: 'auto', data: { text } }, text || ' ')),
      found && creditOf(found));
    this.setShift(found?.shift || 0);
    if (found && store.settings.latin) this.addLatin();
    if (found && store.settings.translation) this.addTranslation();
  }

  timedLine(line, i) {
    const parts = partsOf(line, this.synced[i + 1]).map((part) => ({ ...part, span: h('span.word', { style: { '--lasts': `${part.lasts}s` } }, part.text) }));
    this.parts.push(parts);
    return h('button.lyric', {
      type: 'button', dir: 'auto', class: line.text ? '' : 'pause', hidden: !line.text && !parts.length, data: { text: line.text },
      aria: line.text ? {} : { label: tr('Nobody sings for a while') }, onclick: () => this.jump(line.t),
    }, parts.length ? parts.map((part) => part.span) : line.text);
  }

  jump(t) {
    this.touched = -Infinity;
    player.seek(Math.max(0, t + this.shift));
    player.play();
  }

  // ---- in time with the music

  follow() {
    clearTimeout(this.soon);
    if (!this.synced.length || !this.inView()) return;
    const pos = player.time().pos - this.shift;
    const at = lineAt(this.synced, pos + EARLY);
    if (at !== this.at) this.moveTo(at);
    const next = Math.min(this.light(pos), (this.synced[at + 1]?.t ?? Infinity) - EARLY);
    // The news of the time comes too seldom for single words.
    if (player.playing && next > pos && next - pos < 2) this.soon = setTimeout(() => this.follow(), (next - pos) * 1000);
  }

  moveTo(at) {
    const buttons = this.lines.children;
    buttons[this.at]?.classList.remove('now');
    buttons[at]?.classList.add('now');
    for (let i = Math.max(0, Math.min(this.at, at)); i <= Math.max(this.at, at); i++) buttons[i]?.classList.toggle('sung', i < at);
    const first = this.at === -2;
    this.at = at;
    if (at < 0 || this.picking || performance.now() - this.touched < HANDS_OFF) return;
    const line = buttons[at];
    if (!line.hidden) this.element.scrollTo({ top: line.offsetTop - this.element.clientHeight * 0.35, behavior: first ? 'instant' : pace() });
  }

  // Lights the words up to `pos`, and says when the next one follows.
  light(pos) {
    const parts = this.parts[this.at] || [];
    for (const { start, lasts, span } of parts) {
      span.classList.toggle('on', start <= pos);
      span.classList.toggle('done', start + lasts <= pos);
    }
    return parts.find(({ start }) => start > pos)?.start ?? Infinity;
  }

  // ---- what can be done with them

  options() {
    const { found } = this;
    const latin = store.settings.latin;
    return [
      this.synced.length && { name: tr('Too early or late?'), icon: 'timer', run: () => { this.timing.hidden = false; } },
      found && OTHER_LETTERS.test(found.plain) && { name: tr('In Latin letters too'), icon: 'type', checked: latin, run: () => store.set('latin', !latin) },
      found && { name: tr('Translation'), icon: 'languages', sub: () => this.languages() },
      LINE,
      found && { name: tr('Copy'), icon: 'copy', run: () => copyWords(found.plain, tr('Lyrics copied')) },
      found && { name: tr('Share as a picture'), icon: 'image', run: () => this.pick(this.lines.children[Math.max(0, this.at)]) },
      LINE,
      { name: tr('Other lyrics'), icon: 'search', run: () => this.lookForOthers() },
    ];
  }

  lineOptions(line) {
    return [
      { name: tr('Copy this line'), icon: 'copy', run: () => copyWords(line.dataset.text, tr('Line copied')) },
      { name: tr('Share as a picture'), icon: 'image', run: () => this.pick(line) },
    ];
  }

  // Puts something small under each line: the same in Latin letters, or its meaning.
  annotate(kind, said) {
    [...this.lines.querySelectorAll('.lyric, .lyric-plain')].forEach((line, i) => {
      line.querySelector(`.${kind}`)?.remove();
      if (said?.[i]) line.insertBefore(h(`span.${kind}`, { dir: 'auto' }, said[i]), kind === 'latin' ? line.querySelector('.meaning') : null);
    });
  }

  texts() { return [...this.lines.querySelectorAll('.lyric, .lyric-plain')].map((line) => line.dataset.text); }

  async addLatin() {
    const { found } = this;
    this.annotate('latin', null);
    if (!store.settings.latin || !OTHER_LETTERS.test(found.plain)) return;
    const said = await api.latin(this.texts()).catch(complain);
    if (this.found === found && store.settings.latin) this.annotate('latin', said);
  }

  languages() {
    const now = store.settings.translation;
    const choose = (code) => () => { this.chosen = code; store.set('translation', code); };
    const entry = (code) => ({ name: capital(languageName(code)), checked: code === now, run: choose(code) });
    const others = HANDED.targets.filter((code) => !HANDED.languages.includes(code)).sort((a, b) => inWords.compare(languageName(a), languageName(b)));
    return [{ name: tr('Off'), checked: !now, run: choose('') }, ...HANDED.languages.map(entry), LINE, ...others.map(entry)];
  }

  async addTranslation(fetch = false) {
    const { found, song } = this;
    const to = store.settings.translation;
    this.annotate('meaning', null);
    this.fetching.hidden = true;
    if (!to) return;
    const asked = this.chosen === to; // just now, in the menu
    this.chosen = null;
    let said;
    try { said = await api.translation(song, this.texts(), to, fetch); } catch (problem) { complain(problem); }
    this.arriving = null;
    const mine = this.found === found && store.settings.translation === to;
    if (mine) this.fetching.hidden = true;
    if (fetch) store.tell('translated');
    if (!mine) return;
    if (said?.lines) this.annotate('meaning', said.lines);
    else if (said) this.offerLanguage(said);
    else if (said === null && asked) toast(tr("This song is in {language} already, or in a language that can't be translated", { language: languageName(to) }));
  }

  // Each language is downloaded once; after that, songs are translated on this computer.
  offerLanguage({ from, needs }) {
    const get = () => {
      this.arriving = h('span', tr('Downloading…'));
      refill(this.fetching, this.arriving);
      this.addTranslation(true);
      this.fetching.hidden = false;
    };
    refill(this.fetching, h('span', tr('Translating from {language} needs a download of {size}, once.', { language: languageName(from), size: bytes(needs, 0) })),
      h('button.quiet', { type: 'button', onclick: () => { this.fetching.hidden = true; store.set('translation', ''); } }, tr('Not now')),
      h('button.pill', { type: 'button', onclick: get }, tr('Download')));
    this.fetching.hidden = false;
  }

  // Some lines become a picture to share. While they are chosen, clicking a line doesn't lead to its place in the song.
  pick(first) {
    this.picking?.leave();
    this.picking = new LinePicker(this, first);
  }

  lookForOthers() {
    this.show(null);
    this.lines.append(new OtherLyrics(this).element);
  }

  // ---- words that come too early or too late

  buildTiming() {
    this.said = h('span', { role: 'status' });
    this.undo = iconButton(tr('In time again'), 'undo-2', () => this.correct(-this.shift), { size: 16 });
    this.timing = h('div.timing', { hidden: true }, iconButton(tr('Show the lyrics earlier'), 'minus', () => this.correct(-STEP), { size: 16 }), this.said,
      iconButton(tr('Show the lyrics later'), 'plus', () => this.correct(STEP), { size: 16 }), this.undo,
      h('button.pill', { type: 'button', onclick: () => { this.timing.hidden = true; } }, tr('Done')));
    return this.timing;
  }

  correct(by) {
    const shift = Math.max(-FURTHEST, Math.min(FURTHEST, this.shift + by));
    store.tell('timing', { song: this.song, shift });
    api.shiftLyrics(this.song, shift).catch(complain);
  }

  setShift(shift) {
    this.shift = shift;
    const time = number(Math.abs(shift), { style: 'unit', unit: 'second', unitDisplay: 'narrow' });
    this.said.textContent = !shift ? tr('In time') : shift > 0 ? tr('{time} later', { time }) : tr('{time} earlier', { time });
    this.undo.disabled = !shift;
    this.follow();
  }
}

const copyWords = (text, said) => desk.copy(text).then(() => toast(said), complain);

function creditOf({ source }) {
  if (source === 'file') return h('p.quiet-text', tr('Lyrics from a file'));
  if (source && source !== 'LRCLIB') return h('p.quiet-text', source === 'YouTube Music' ? tr('Lyrics from {source}', { source }) : tr('Lyrics from {source}, by way of YouTube Music', { source }));
  return h('p.quiet-text', trWith('Lyrics from {source}', { source: h('button.link', { type: 'button', onclick: () => desk.open('https://lrclib.net').catch(complain) }, 'LRCLIB') }));
}

// ---- other words for the same song

class OtherLyrics {
  constructor(lyrics) {
    this.track = lyrics.track;
    this.song = songId(this.track);
    this.field = h('input', { type: 'text', dir: 'auto', value: [this.track.title, this.track.artists?.[0]?.name].filter(Boolean).join(' '), maxLength: 150, spellcheck: false, aria: { label: tr('Look for lyrics') } });
    this.offers = h('div.offers', { role: 'status' });
    const again = { name: tr('Use what Musify finds by itself'), run: () => this.take(null) };
    this.element = h('div.other-lyrics',
      h('form', { onsubmit: (event) => { event.preventDefault(); this.look(); } },
        iconButton(tr('Back to the lyrics'), 'chevron-left', () => lyrics.lookAgain(), { size: 18 }), h('div.field', icon('search', 16), this.field)),
      this.offers,
      h('div.pills', h('button.pill', { type: 'button', onclick: again.run }, again.name),
        h('button.pill', { type: 'button', onclick: () => desk.chooseLyrics(this.song).catch(complain) }, tr('Open a file'))));
    this.begin();
  }

  // Others may know the artist by another name than the one that is shown here.
  async begin() {
    const shown = this.field.value;
    const { title, artists } = await api.knownAs(this.track).catch(() => this.track);
    if (this.field.value === shown) this.field.value = [title, artists?.[0]?.name].filter(Boolean).join(' ');
    this.look();
  }

  async look() {
    const wanted = this.field.value.trim();
    if (!wanted) return;
    refill(this.offers, outlines([80, 64, 72].map((width) => h('i.line', { style: { width: `${width}%` } }))));
    let offers;
    try { offers = await api.searchLyrics(wanted); } catch (problem) { offers = explain(problem); }
    if (wanted !== this.field.value.trim()) return;
    if (typeof offers === 'string') refill(this.offers, h('p.quiet-text', offers));
    else refill(this.offers, offers.length ? offers.map((offer) => this.offer(offer)) : h('p.quiet-text', tr('Nothing was found. Fewer words may help.')));
  }

  offer({ id, title, artist, album, duration, kind }) {
    const from = dotted(artist, album, duration && clock(duration));
    return h('button.offer', { type: 'button', onclick: () => this.take(id) }, h('span.title', title), h('span.under', from), h('span.kind', HOW_WELL[kind]));
  }

  async take(id) {
    try { await api.chooseLyrics(this.track, id); store.tell('lyrics', this.song); } catch (problem) { complain(problem); }
  }
}
