// SPDX-License-Identifier: MIT
// Lists of podcast episodes. Each one says when it came out, how much of it is left, and what it is about.

const EPISODE_ROW = 112; // pixels, as in style.css

// The day and the length of an episode or, once it was begun, what is left of it.
const factsOf = (episode) => dotted(outOn(episode.published), leftOf(store.episodes.get(episode.id)) || howLong(episode.duration));

// In few words, for small places.
const stateOf = (episode) => leftOf(store.episodes.get(episode.id)) || outOn(episode.published) || howLong(episode.duration);

class EpisodeList {
  // On the page of a podcast it goes without saying where the episodes belong. Elsewhere they say it, with `shows`.
  constructor({ scroller, signal, shows = false }) {
    Object.assign(this, { scroller, shows });
    this.all = [];
    this.shown = [];
    this.text = '';
    this.rows = new Rows({ scroller, signal, height: EPISODE_ROW, build: (i) => this.build(i), dress: (row, i) => this.dress(row, i), above: 70 });
    this.rows.element.setAttribute('role', 'list');
    this.nothing = h('p.quiet-text', { hidden: true }, tr('No episode matches that.'));
    this.element = h('section.episodes', { aria: { label: tr('Episodes') } }, this.rows.element, this.nothing);
    for (const news of ['player', 'episodes', 'liked']) store.addEventListener(news, () => this.rows.refresh(), { signal });
    this.listen();
  }

  set(episodes) {
    this.all = episodes;
    this.arrange();
  }

  add(episodes) { this.set([...this.all, ...episodes]); }

  arrange() {
    const fits = finder(this.text);
    const before = this.shown;
    this.shown = this.all.filter((episode) => fits(episode.title, episode.description));
    this.rows.follow(...[before, this.shown].map((episodes) => episodes.map(({ id }) => id)));
    this.nothing.hidden = this.shown.length > 0 || !this.text;
  }

  search(text) {
    this.text = text.trim();
    this.arrange();
  }

  build(i) {
    const episode = this.shown[i];
    const about = { name: 'song', id: songId(episode) };
    return withMenu(h('article.episode', { role: 'listitem', data: { id: episode.id }, aria: { label: episode.title } },
      h('div.tile-cover', cover(episode, 128), h('button.tile-play', { type: 'button', tabIndex: -1, onclick: () => this.playOrPause(i) }, icon('play', 22), h('span.dancing', h('i'), h('i'), h('i')))),
      h('div.lines', link(episode.title, about, { class: 'title', tabIndex: -1 }),
        h('div.how-far', h('span.facts-line'), h('i.far'), this.shows && episode.artists?.length > 0 && [h('i.dot', { aria: { hidden: true } }, ' • '), people(episode.artists, { tabIndex: -1 })]),
        episode.description && h('p.about-it', { dir: 'auto' }, episode.description)),
      heart(() => episode, { tabIndex: -1 }),
      iconButton(tr('More options for {title}', { title: episode.title }), 'ellipsis', (event) => openMenu(songMenu([episode]), event.currentTarget), { size: 18, tabIndex: -1 })), () => songMenu([episode]));
  }

  dress(row, i) {
    const episode = this.shown[i];
    const current = isCurrent(episode);
    const playing = current && player.playing;
    const [position, duration, finished] = store.episodes.get(episode.id) || [];
    row.classList.toggle('playing', current);
    row.classList.toggle('still', current && !playing);
    row.classList.toggle('heard', !!finished);
    const { title } = episode;
    redraw(row.querySelector('.tile-play'), playing ? tr('Pause {title}', { title }) : tr('Play {title}', { title }), playing ? 'pause' : 'play', 22);
    row.querySelector('.facts-line').textContent = factsOf(episode);
    const far = row.querySelector('.far');
    far.hidden = !position || finished || !duration;
    far.style.setProperty('--share', far.hidden ? 0 : position / duration);
    row.querySelector('.heart').refresh();
  }

  playOrPause(i) {
    if (isCurrent(this.shown[i])) player.toggle(); else playSong(this.shown[i]);
  }

  // A click anywhere plays, except on the title, which leads to everything about the episode.
  listen() {
    const { element } = this.rows;
    element.addEventListener('click', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i !== null && !onControl(event)) this.playOrPause(i);
    });
    element.addEventListener('pointerdown', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i !== null && !onControl(event)) mayDrag(event, () => ({ tracks: [this.shown[i]], label: this.shown[i].title, from: null }));
    });
    element.addEventListener('keydown', (event) => {
      const i = this.rows.indexOf(event.target);
      if (i === null || onControl(event) || event.ctrlKey || event.shiftKey || event.altKey) return;
      const to = rowFor(event, i, this.shown.length, this.rows.inView);
      if (to !== null) this.rows.focus(to);
      else if (event.key === 'Enter') this.playOrPause(i);
      else return;
      event.preventDefault();
      event.stopPropagation();
    });
  }
}
