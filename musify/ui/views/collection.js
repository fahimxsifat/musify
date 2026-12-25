// SPDX-License-Identifier: MIT
// Albums, playlists and Liked Songs: a cover, a few buttons, and the songs.

const total = (tracks) => tracks.reduce((sum, t) => sum + (t.duration || 0), 0);
const songsAndTime = (n, tracks) => listed([count(n, 'song'), total(tracks) && tracks.length >= n && howLong(total(tracks))]);

VIEWS.album = async (page, id) => {
  const album = await api.album(id);
  const item = { ...album, type: 'album', id };
  delete item.tracks;
  delete item.sections;
  const online = isOnline(item);
  const plays = album.tracks.some((t) => t.plays);
  const list = new SongList({
    scroller: page.element, signal: page.signal, covers: false, context: () => contextOf(item),
    columns: ['number', 'title', ...(plays ? ['plays'] : []), 'length'],
  });
  page.show(
    head(page, {
      item, kind: albumKind(album), title: album.title,
      meta: [people(album.artists), album.year, songsAndTime(album.tracks.length, album.tracks)],
      actions: [shuffleButton(item), online && saveButton(page, item, IN_LIBRARY), moreButton(item)],
    }), list.element,
    album.description && h('section.about', h('p.description', { onclick: (event) => event.currentTarget.classList.toggle('whole') }, album.description)),
    shelves(album.sections || [], page.signal),
  );
  list.set(album.tracks);
};

VIEWS.playlist = async (page, id) => {
  const playlist = await api.playlist(id);
  if (playlist.type === 'podcast') places.replace({ name: 'podcast', id: playlist.id });
  else (playlist.mine ? ownPlaylist : publicPlaylist)(page, id, playlist);
};

// One of this computer, or of the account at YouTube Music. That one may be changed elsewhere too.
function ownPlaylist(page, id, playlist) {
  const { signal } = page;
  const there = isInAccount(playlist);
  const top = h('div.head-place');
  const list = new SongList({
    scroller: page.element, signal, own: id, context: () => contextOf(playlist), usual: tr('Your order'),
    columns: ['number', 'title', 'album', ...(there ? [] : ['added']), 'length'],
  });
  const filter = filterField(list);
  const nothing = empty('music', tr('This playlist is waiting for its first song'), tr('Search for something and choose “Add to playlist”, or drag songs onto its name on the left.'),
    h('button.pill', { type: 'button', onclick: () => desk.focusSearch() }, tr('Search for songs')));
  const ideas = suggestionsFor(page, () => playlist);
  const refresh = () => {
    refill(top, head(page, {
      item: playlist, kind: there ? tr('Your playlist on YouTube Music') : tr('Your playlist'), title: playlist.title, description: playlist.description,
      meta: [songsAndTime(playlist.count, playlist.tracks)],
      actions: [shuffleButton(playlist), moreButton(playlist), filter], play: () => list.playAll(playlist),
    }));
    const some = playlist.tracks.length > 0;
    list.element.hidden = filter.hidden = !some;
    nothing.hidden = some;
  };
  page.show(top, list.element, nothing, ideas.element);
  refresh();
  list.set(playlist.tracks);
  ideas.refresh();
  let asked = 0;
  const renew = async () => {
    const turn = ++asked;
    const fresh = await api.playlist(id).catch(() => null);
    if (!fresh || turn !== asked || signal.aborted) return;
    playlist = fresh;
    refresh();
    const order = (tracks) => tracks.map((t) => t.entry).join();
    if (order(list.all) !== order(playlist.tracks)) list.set(playlist.tracks);
    ideas.refresh();
  };
  const look = () => { if (there) api.renewPlaylist(id).then((news) => news && store.refresh(), () => {}); }; // without a connection it stays as it was last seen
  let known = store.has(id);
  store.addEventListener('library', () => {
    const now = store.playlists.find((one) => one.id === id);
    if (now && now.changed !== playlist.changed) { renew(); look(); }
    if (known && !now) places.forget((place) => place.name === 'playlist' && place.id === id);
    known = !!now;
  }, { signal });
  store.addEventListener('playlist', ({ detail }) => { if (detail === id) renew(); }, { signal });
  page.fresh = look;
  look();
}

// A handful of songs that would go with what is in the playlist already.
function suggestionsFor(page, playlist) {
  const rows = h('div.ideas');
  const element = h('section.suggested', { hidden: true }, h('div.shelf-top', h('h2', tr('Songs that would fit')), iconButton(tr('Show others'), 'rotate-ccw', () => load(), { size: 16 })), rows);
  let pool = [];
  let seed = null;
  const draw = () => {
    const present = new Set(playlist().tracks.map(songId));
    const shown = pool.filter((t) => !present.has(t.id)).slice(0, 5);
    const signal = page.anew('ideas');
    element.hidden = !shown.length;
    refill(rows, shown.map((track) => h('div.idea', songTile(track, signal), h('button.pill', {
      type: 'button', 'aria-label': tr('Add {title}', { title: track.title }), onclick: () => addToPlaylist(playlist(), [track]),
    }, tr('Add')))));
    return shown.length;
  };
  const load = async () => {
    const online = playlist().tracks.filter((t) => t.source !== 'local' && !isEpisode(t));
    if (!online.length) { pool = []; draw(); return; }
    seed = online[Math.floor(Math.random() * online.length)];
    const { tracks: similar } = await api.radio(songId(seed)).catch(() => ({ tracks: [] }));
    pool = similar;
    if (!page.signal.aborted) draw();
  };
  return { element, refresh: () => { if (!seed || draw() < 3) load(); } };
}

function publicPlaylist(page, id, playlist) {
  const item = { type: 'playlist', id, title: playlist.title, thumb: playlist.thumb, author: playlist.author };
  let next = playlist.next;
  const list = new SongList({ scroller: page.element, signal: page.signal, context: () => contextOf(item), usual: tr('Playlist order'), columns: ['number', 'title', 'album', 'length'] });
  const facts = h('span', playlist.details || count(playlist.count || playlist.tracks.length, 'song'));
  // Songs that arrive later join the queue when this playlist is what is playing.
  const inQueue = () => player.context?.id === id && list.inOrder;
  const begun = list.play.bind(list);
  let follow = false;
  let whole = null; // once every song is there
  list.play = (i) => { begun(i); follow = !!next; };
  const playAll = async () => {
    if (list.sort.key) await whole;
    if (page.signal.aborted) return;
    follow = false;
    await list.playAll(item);
  };
  page.show(head(page, {
    item, kind: tr('Playlist'), title: playlist.title, description: playlist.description, meta: [playlist.author, facts],
    actions: [shuffleButton(item), saveButton(page, item, IN_LIBRARY), moreButton(item), filterField(list)], play: playAll,
  }), list.element, playlist.tracks.length ? null : empty('list-music', tr('Nothing to play here'), tr('This playlist is empty or its songs are not available in your region.')));
  list.element.hidden = !playlist.tracks.length;
  list.set(playlist.tracks);
  whole = (async () => {
    while (next && !page.signal.aborted) {
      const part = await api.playlistMore(next).catch(() => null);
      if (!part || page.signal.aborted) return;
      next = part.next;
      if (follow && inQueue()) player.arrange('extend', part.tracks);
      list.add(part.tracks);
    }
  })();
}

VIEWS.liked = async (page) => {
  let tracks = await api.liked();
  const top = h('div.head-place');
  const list = new SongList({ scroller: page.element, signal: page.signal, context: () => LIKED, usual: 'added', columns: ['number', 'title', 'album', 'added', 'length'] });
  const filter = filterField(list);
  const nothing = empty('heart', tr('Songs you like will be here'), tr('Press the heart next to any song to keep it.'), h('button.pill', { type: 'button', onclick: () => places.go({ name: 'home' }) }, tr('Find something to like')));
  const refresh = () => {
    refill(top, head(page, { item: LIKED, kind: tr('Your collection'), title: LIKED.title, meta: [songsAndTime(tracks.length, tracks)], actions: [shuffleButton(LIKED), filter], play: () => list.playAll(LIKED) }));
    list.element.hidden = filter.hidden = !tracks.length;
    nothing.hidden = tracks.length > 0;
  };
  page.show(top, list.element, nothing);
  refresh();
  list.set(tracks);
  const show = (now) => { tracks = now; refresh(); list.set(tracks); };
  store.addEventListener('liked', ({ detail }) => { if (!detail.on) { const gone = new Set(detail.songs.map((s) => s.id)); show(tracks.filter((t) => !gone.has(t.id))); } }, { signal: page.signal });
  store.addEventListener('library', async () => {
    if (store.liked.size === tracks.length) return;
    const fresh = await api.liked();
    if (!page.signal.aborted) show(fresh);
  }, { signal: page.signal });
};
