// SPDX-License-Identifier: MIT
// Finding music. The search box itself is in the title bar; this page shows what it finds.

const IDEAS_AFTER = 120; // milliseconds without typing
const RESULTS_AFTER = 380;
const SEARCH_TABS = { all: tr('All'), songs: tr('Songs'), videos: tr('Videos'), albums: tr('Albums'), artists: tr('Artists'), playlists: tr('Playlists'), podcasts: tr('Podcasts'), episodes: tr('Episodes') };

const NONE_OF_THEM = {
  songs: (text) => tr('No songs were found for “{text}”', { text }),
  videos: (text) => tr('No videos were found for “{text}”', { text }),
  albums: (text) => tr('No albums were found for “{text}”', { text }),
  artists: (text) => tr('No artists were found for “{text}”', { text }),
  playlists: (text) => tr('No playlists were found for “{text}”', { text }),
  podcasts: (text) => tr('No podcasts were found for “{text}”', { text }),
  episodes: (text) => tr('No episodes were found for “{text}”', { text }),
};

const pause = (milliseconds) => new Promise((done) => { setTimeout(done, milliseconds); });

VIEWS.search = async (page) => {
  const search = new SearchPage(page);
  page.search = (text, now) => search.look(text, now);
  page.fresh = () => desk.searchText(page.place.id || '');
  await search.look(page.place.id || '', page.place.now);
};

// What the listener has already: files, playlists and saved things.
async function yoursLike(text) {
  const looks = finder(text);
  const fits = (item) => looks(item.title, names(item.artists), item.album?.name);
  const files = await api.localTracks().catch(() => []);
  return [...store.playlists.filter(fits), ...store.saved.filter(fits).map(asSaved), ...files.filter(fits).slice(0, 20)];
}

class SearchPage {
  constructor(page) {
    this.page = page;
    this.text = null; // what is on the page, or on its way there
    this.known = false; // unless that failed
    this.tab = 'all';
    this.typed = 0; // counts what is typed, and the other what is asked for: a slow answer to an old question is dropped
    this.asked = 0;
    this.ideas = h('div.ideas-row.chips');
    this.kinds = tabs(SEARCH_TABS, this.tab, (key) => this.change(key));
    this.answer = h('div.answer');
    this.results = h('div.results', h('div.page-tabs', sideways(this.kinds, { arrows: true })), this.answer);
    // Whatever is opened or played from the results is remembered for next time.
    this.found = new Map();
    this.results.addEventListener('click', (event) => {
      const item = this.found.get(event.target.closest('[data-id]')?.dataset.id);
      if (item && !event.target.closest('.heart, [aria-haspopup]')) store.remember({ item });
    }, { capture: true });
  }

  note(items) { for (const item of items) this.found.set(item.id, item); return items; }

  // Called for every letter, and with `now` for Enter.
  async look(text, now = false) {
    text = text.trim();
    const { page } = this;
    const known = () => text === this.text && this.known;
    if (now && text && known() && this.results.isConnected) store.remember({ query: text });
    if (text === page.place.id && known()) return;
    page.place.id = text;
    const typed = ++this.typed;
    const current = () => typed === this.typed && !page.signal.aborted;
    if (!text) { if (!known()) await this.welcome(); return; }
    const link = /[./:]/.test(text) && await api.link(text).catch(() => null);
    if (!current()) return;
    if (link) { if (!known()) await this.follow(link, text); return; }
    if (!now) await pause(IDEAS_AFTER);
    if (!current()) return;
    if (!this.ideas.isConnected) {
      refill(this.ideas);
      refill(this.answer);
      page.show(this.ideas, this.results);
    }
    api.suggestions(text).then(({ queries }) => {
      const others = queries.filter((q) => plain(q) !== plain(text));
      if (current()) refill(this.ideas, others.slice(0, 7).map((q) => h('button.chip', { type: 'button', onclick: () => { desk.searchText(q); this.look(q, true); } }, q)));
    }, () => {});
    if (known()) return;
    if (!now) await pause(RESULTS_AFTER - IDEAS_AFTER);
    if (!current()) return;
    if (now) store.remember({ query: text });
    page.element.scrollTop = 0;
    await this.fill(text);
  }

  // From now on the page is about this. Says as long as that is true.
  begin(text) {
    const asked = ++this.asked;
    this.text = text;
    this.known = true;
    return () => asked === this.asked && !this.page.signal.aborted;
  }

  change(key) {
    if (key === this.tab) return;
    this.tab = key;
    this.kinds.choose(key);
    this.fill(this.text);
  }

  async fill(text) {
    const current = this.begin(text);
    const waiting = setTimeout(() => {
      if (!current()) return;
      if (this.answer.childElementCount) this.answer.classList.add('waiting');
      else refill(this.answer, outlines('results', tr('Searching')));
    }, 200);
    let draw;
    try {
      draw = this.tab === 'all' ? await this.everything(text) : await this.oneKind(text, this.tab);
    } catch (problem) { // what they have already is found all the same
      if (current()) this.known = false;
      const mine = this.tab === 'all' ? this.note(await yoursLike(text)) : [];
      draw = (signal) => [shelves([{ title: tr('Yours'), items: mine }], signal), this.page.problem(problem, () => this.fill(text))];
    }
    clearTimeout(waiting);
    if (!current()) return;
    this.answer.classList.remove('waiting');
    refill(this.answer, draw(this.page.anew('results')));
    this.after?.();
    this.after = null;
  }

  // ---- everything at once; like the one below, it asks first and gives back what draws the answer

  async everything(text) {
    const [found, mine] = await Promise.all([api.search(text), yoursLike(text)]);
    const { top, songs, videos, albums, artists, playlists, podcasts, episodes } = found;
    this.note([top, ...songs, ...videos, ...albums, ...artists, ...playlists, ...podcasts, ...episodes, ...mine].filter(Boolean));
    if (!top && ![songs, videos, albums, artists, playlists, podcasts, episodes, mine].some((list) => list.length)) {
      return () => empty('search', tr('Nothing was found for “{text}”', { text }), tr('Check the spelling, or try fewer words.'));
    }
    // The best match has songs next to it, or episodes if it is about talking.
    const others = (items) => items.filter((item) => item.id !== top?.id);
    const talk = top?.type === 'podcast' || isEpisode(top);
    const [title, best] = talk ? [tr('Episodes'), others(episodes).slice(0, 4)] : [tr('Songs'), others(songs).slice(0, 4)];
    const rest = [
      { title: tr('Artists'), items: artists }, { title: tr('Albums'), items: albums }, { title: tr('Playlists'), items: playlists },
      { title: tr('Videos'), items: videos }, { title: tr('Podcasts'), items: others(podcasts) },
    ];
    return (signal) => [
      h('div.best', top && h('section', h('h2', tr('Top result')), topResult(top, signal)), best.length > 0 && h('section', h('h2', title), h('div.song-lines', best.map((s) => songTile(s, signal))))),
      shelves([
        { title: tr('Yours'), items: mine },
        ...(talk ? [{ title: tr('Songs'), items: songs, layout: 'tracks' }, ...rest] : [...rest, { title: tr('Episodes'), items: episodes, layout: 'tracks' }]),
      ], signal),
    ];
  }

  // ---- one kind, as far as it goes

  async oneKind(text, kind) {
    const { page } = this;
    const first = await api.searchKind(text, kind);
    this.note(first.items);
    if (!first.items.length) return () => empty('search', NONE_OF_THEM[kind](text), tr('Try fewer or other words.'));
    const load = async (token) => { const part = await api.searchKind(text, kind, token); this.note(part.items); return part; };
    return (signal) => {
      if (!['songs', 'episodes'].includes(kind)) return endlessCards(page, first.items, first.next, load, signal);
      const list = kind === 'episodes' ? new EpisodeList({ scroller: page.element, signal, shows: true })
        : new SongList({ scroller: page.element, signal, context: () => null, columns: ['number', 'title', 'album', 'plays', 'length'] });
      this.after = () => list.set(first.items);
      return [list.element, theRest(page, first.next, load, (items) => list.add(items), signal)];
    };
  }

  // ---- before anything is typed

  async welcome() {
    const { page } = this;
    const current = this.begin('');
    const groups = await api.moods().catch(() => null);
    if (!current()) return;
    this.known = !!groups;
    const recent = h('div');
    const refresh = () => {
      const { searches } = store;
      refill(recent, searches.length > 0 && h('section.recent-searches',
        h('div.shelf-top', h('h2', tr('Recent searches')), h('button.link', { type: 'button', onclick: () => store.forgetSearch(null) }, tr('Clear'))),
        h('div.chips', searches.map((search) => this.recent(search)))));
    };
    refresh();
    store.addEventListener('searches', refresh, { signal: page.anew('results') });
    const nothing = Object.assign(empty('search', tr('What do you want to play?'), tr('Type a song, an artist, an album or a playlist above.')), { again: () => this.welcome() });
    nothing.classList.toggle('lost', !groups);
    page.show(recent, groups?.length ? moodGroups(groups) : nothing);
  }

  recent(search) {
    const { query, item } = search;
    const name = query || item.title;
    const go = () => { if (item) open(item); else { desk.searchText(query); this.look(query, true); } };
    return h('div.chip.recent', { class: item ? 'with-cover' : '' },
      h('button.go', { type: 'button', onclick: go }, item ? cover(item, 32) : icon('history', 16), h('span', name)),
      iconButton(tr('Forget {name}', { name }), 'x', () => store.forgetSearch(search), { size: 14 }));
  }

  // ---- pasted addresses

  async follow(link, text) {
    const { page } = this;
    const { type, id } = link;
    const current = this.begin(text);
    const there = type === 'spotify';
    if (there && !/^(track|album|artist)/.test(id)) { places.replace({ name: 'import', id: id || undefined }); return; }
    if (!there && type !== 'track') { places.replace({ name: type, id }); return; }
    page.show(outlines('playlist'));
    try {
      const song = there ? await api.spotify(id) : (await api.song(id)).track;
      if (!current()) return;
      if (song && song.type !== 'track') { places.replace({ name: song.type, id: song.id }); return; }
      page.show(song ? h('div.results', h('div.best', h('section', h('h2', byKind(song, tr('The song behind that link'), tr('The video behind that link'), tr('The episode behind that link'))), topResult(song, page.anew('results'))))) : empty('link', tr('That link leads nowhere'), tr('The song may have been removed.')));
    } catch (problem) {
      if (!current()) return;
      this.known = false;
      page.show(page.problem(problem, () => this.follow(link, text)));
    }
  }
}

function topResult(item, signal) {
  const kind = item.type === 'track' ? byKind(item, tr('Song'), tr('Video'), tr('Episode')) : { playlist: tr('Playlist'), podcast: tr('Podcast') }[item.type];
  const element = h('div.top-result', {
    tabIndex: 0, role: 'link', data: { id: item.id }, onclick: () => open(item),
    onkeydown: (event) => { if (event.key === 'Enter' && event.target === element) open(item); },
  }, cover(item, 112), h('div.lines', { style: inkOf(item.title) }, h('div.title', item.title), h('div.under', dotted(kind, describe(item)))),
  playButton(item, { size: 24, name: item.title, signal }));
  return withMenu(element, () => itemMenu(item));
}
