// SPDX-License-Identifier: MIT
// The library on the left: Liked Songs, playlists, and everything that was saved.

const KINDS = { playlist: tr('Playlists'), album: tr('Albums'), artist: tr('Artists'), podcast: tr('Podcasts') };
const LIBRARY_ORDERS = { changed: tr('Recently changed'), played: tr('Recently played'), added: tr('Recently added'), title: tr('A to Z') };

const addFolder = () => desk.chooseFolders().catch(complain);
const FOLDERS = [
  { name: tr('Add a folder on this computer'), icon: 'folder', run: addFolder },
  { name: tr('Add a folder on the network'), icon: 'server', run: () => desk.addShare().catch(complain) },
];

// Everything besides Liked Songs and the files, in the order that was chosen.
const ownMusic = () => ranked([...store.playlists, ...store.saved.filter((item) => item.type !== 'track')], store.settings.libraryOrder, store.settings.pins);

// The words under an entry.
function underInLibrary(item) {
  if (item.type === 'liked') return count(store.liked.size, 'song');
  if (item.type === 'playlist') return dotted(isInAccount(item) ? 'YouTube Music' : tr('Playlist'), item.mine ? count(item.count, 'song') : item.author);
  if (item.type === 'album') return dotted(albumKind(item), names(item.artists));
  if (item.type === 'podcast') return dotted(tr('Podcast'), names(item.artists));
  return item.type === 'artist' ? tr('Artist') : tr('Music folders');
}

// What it consists of, and which part of that is looked for. Episodes for later are on the page of podcasts.
class LibraryChoice {
  constructor(refresh) {
    this.kind = null;
    this.text = '';
    this.sorter = iconButton(tr('Sort your library'), 'arrow-down-up', () => openMenu(Object.entries(LIBRARY_ORDERS).map(([key, name]) => ({
      name, checked: key === store.settings.libraryOrder, run: () => store.set('libraryOrder', key),
    })), this.sorter, { end: true }), { size: 18, aria: { haspopup: 'menu' } });
    this.chips = Object.fromEntries(Object.entries(KINDS).map(([key, name]) => [key, h('button.chip', { type: 'button', onclick: () => { this.kind = this.kind === key ? null : key; refresh(); } }, name)]));
    this.filters = sideways(h('div.chips', Object.values(this.chips)));
    this.search = (text) => { this.text = text.trim(); refresh(); };
  }

  // What is to be shown now; `kept` is how much there is besides Liked Songs and the files.
  look() {
    const own = ownMusic();
    const present = Object.keys(KINDS).filter((kind) => own.some((item) => item.type === kind));
    if (!present.includes(this.kind)) this.kind = null;
    if (!own.length) this.text = '';
    this.filters.hidden = present.length < 2;
    for (const [key, chip] of Object.entries(this.chips)) {
      chip.hidden = !present.includes(key);
      chip.setAttribute('aria-pressed', this.kind === key);
    }
    const fits = finder(this.text);
    const wanted = [LIKED, LOCAL, ...own].filter((item) => (!this.kind || item.type === this.kind) && fits(item.title, names(item.artists), item.author));
    return { wanted, kept: own.length };
  }

  nothing() {
    if (this.text) return h('p.quiet-text', tr('Nothing in your library matches that.'));
    return h('div.hint', h('p.quiet-text', tr('Playlists you make and music you save will be here.')),
      h('button.pill', { type: 'button', onclick: () => places.go({ name: 'import' }) }, tr('Bring a playlist from Spotify')));
  }
}

function buildSidebar() {
  const list = h('div.items.scroll', { role: 'list' });
  const choice = new LibraryChoice(() => refresh());
  const field = h('input.filter', { type: 'text', dir: 'auto', placeholder: tr('Find in your library'), spellcheck: false, aria: { label: tr('Find in your library') }, oninput: () => choice.search(field.value) });
  field.addEventListener('keydown', (event) => {
    event.stopPropagation();
    if (event.key === 'Escape') { field.value = ''; choice.search(''); }
    if (event.key === 'ArrowDown') { event.preventDefault(); list.querySelector('.item')?.focus(); }
  });
  const tools = h('div.library-tools', field, choice.sorter);

  const title = h('button.library-title', { type: 'button', aria: { label: tr('Your library') }, title: tr('Your library as covers'), onclick: () => places.go({ name: 'library' }) }, icon('library', 22), h('h2', tr('Your library')));
  const add = iconButton(tr('Add to your library'), 'plus', () => openMenu([
    { name: tr('New playlist'), icon: 'list-plus', run: () => newPlaylist() },
    { name: tr('Import a playlist from a file'), icon: 'import', run: () => desk.importFile().catch(complain) },
    ...FOLDERS,
    ...(hasAccount() ? [] : [LINE, { name: tr('Connect YouTube Music'), icon: 'cloud', run: () => desk.accounts(true) }]),
  ], add), { aria: { haspopup: 'menu' } });

  // ---- what is in it

  const row = (item) => {
    const element = h('div.item', {
      role: 'listitem', tabIndex: 0, data: { id: item.id }, title: item.title,
      onclick: () => open(item), ondblclick: () => playItem(item),
      onkeydown: (event) => {
        if (event.key === 'Enter') open(item);
        else if (event.key === 'ArrowDown') element.nextElementSibling?.focus();
        else if (event.key === 'ArrowUp') element.previousElementSibling?.focus();
        else return;
        if (event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        event.stopPropagation();
      },
    }, cover(item, 48), h('div.lines', h('div.title', item.title), h('div.under', underInLibrary(item))),
    store.settings.pins.includes(item.id) && h('span.pinned', { title: tr('Pinned') }, icon('pin', 14)), h('span.speaker', icon('volume-2', 16)));
    withMenu(element, () => itemMenu(item));
    if (item.mine || item.type === 'liked') {
      landings.set(element, {
        over: () => { element.classList.add('landing'); return true; },
        leave: () => element.classList.remove('landing'),
        drop: (load) => (item.mine ? addToPlaylist(item, load.tracks) : keep(load.tracks, true)),
      });
    }
    return element;
  };

  const arrange = keepDrawn(list, row, (item) => JSON.stringify([{ ...item, played: 0 }, underInLibrary(item), store.settings.pins.includes(item.id)]));

  const mark = () => {
    const here = places.current;
    title.classList.toggle('here', here?.name === 'library');
    for (const element of list.children) {
      const { id } = element.dataset;
      element.classList.toggle('here', here?.id === id || here?.name === id);
      element.classList.toggle('playing', !!player.track && player.context?.id === id);
      element.classList.toggle('still', !player.playing);
    }
  };

  const refresh = () => {
    const { wanted, kept } = choice.look();
    tools.hidden = !kept; // there is nothing to look for yet
    if (!kept) field.value = '';
    arrange(wanted);
    put(list, (!wanted.length || !kept) && choice.nothing());
    mark();
  };

  store.addEventListener('library', refresh);
  store.addEventListener('setting', ({ detail: key }) => { if (['pins', 'libraryOrder'].includes(key)) refresh(); });
  store.addEventListener('player', mark);
  store.addEventListener('place', mark);
  refresh();
  return h('nav', { id: 'library', aria: { label: tr('Your library') } }, h('header', title, add), choice.filters, tools, list);
}
