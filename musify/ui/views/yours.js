// SPDX-License-Identifier: MIT
// The whole library, music on this computer, what was played before, and bringing playlists in from elsewhere.

// ---- the library as covers

VIEWS.library = (page) => {
  const cards = h('div.grid');
  const nothing = h('div.nothing-kept');
  const choice = new LibraryChoice(() => refresh());
  const show = (item, signal) => card(asSaved(item), signal);
  const draw = keepDrawn(cards, show, (item) => JSON.stringify([{ ...item, played: 0 }, describe(item)]), page.signal);
  const filter = filterField(choice, tr('Find in your library'));
  const refresh = () => {
    const { wanted, kept } = choice.look();
    filter.hidden = !kept;
    draw(wanted);
    refill(nothing, (!wanted.length || !kept) && choice.nothing());
  };
  page.show(simpleHead(tr('Your library'), filter), choice.filters, cards, nothing);
  refresh();
  store.addEventListener('library', refresh, { signal: page.signal });
  store.addEventListener('setting', ({ detail: key }) => { if (['pins', 'libraryOrder'].includes(key)) refresh(); }, { signal: page.signal });
};

// ---- the listener's own files

const SHOWN_EVERY = 5000; // milliseconds: how often a long search for music shows what it has found so far

VIEWS.local = async (page) => {
  let tab = 'songs';
  let drawn = null; // the tab that is on the page, or 'nothing'
  let shownAt = 0;
  const { signal } = page;
  const top = h('div.head-place');
  const away = h('div.away-folders', { role: 'status' });
  const body = h('div.local-body');
  const list = new SongList({ scroller: page.element, signal, context: () => LOCAL, usual: 'title', columns: ['number', 'title', 'album', 'added', 'length'] });
  const filter = filterField(list);
  const scanButton = iconButton(tr('Look for new files'), 'rotate-ccw', () => scan(true), { size: 22 });
  const adder = iconButton(tr('Add a music folder'), 'folder-plus', () => openMenu(FOLDERS, adder), { size: 22, aria: { haspopup: 'menu' } });
  const facts = h('span');
  const progress = h('span.scan-progress');

  // Only what is different is drawn again, because this also happens while somebody looks for a song in the list.
  const refresh = async () => {
    const asked = tab;
    shownAt = performance.now();
    const [tracks, albums] = await Promise.all([api.localTracks(), asked === 'albums' ? api.localAlbums() : []]);
    if (signal.aborted || asked !== tab) return;
    facts.textContent = songsAndTime(tracks.length, tracks);
    const wanted = tracks.length ? tab : 'nothing';
    if (wanted === 'nothing') {
      refill(top, simpleHead(LOCAL.title, progress, scanButton));
      refill(body, empty('hard-drive', tr('Your own music plays here too'), tr('Musify looks in your Music folder. Put songs there, or add the folder they are in. It can also be on a NAS, a server or in a cloud.'),
        h('div.choices', FOLDERS.map(({ run }, i) => h('button.pill', { type: 'button', onclick: run }, [tr('Add a folder'), tr('Add one on the network')][i])))));
    } else if (!drawn || drawn === 'nothing') {
      refill(top, head(page, {
        item: LOCAL, kind: tr('Music folders'), title: LOCAL.title, meta: [facts, progress], actions: [shuffleButton(LOCAL), scanButton, adder, filter], play: () => list.playAll(LOCAL),
      }));
    }
    filter.hidden = tab !== 'songs';
    if (wanted === 'albums' || wanted === 'songs' && drawn !== 'songs') {
      refill(body, h('div.page-tabs', tabs({ songs: tr('Songs'), albums: tr('Albums') }, tab, (key) => { tab = key; refresh(); })), tab === 'songs' ? list.element : albums.length ? grid(albums, page.anew('albums'))
        : empty('disc-3', tr('No albums among your files'), tr('An album shows up here when the name of the album is written in the files of its songs.')));
    }
    drawn = wanted;
    if (tab === 'songs') list.set(tracks);
  };

  const tellAway = () => refill(away, store.away.map(({ folder, name, text }) => {
    const button = h('button.pill', { type: 'button', onclick: () => { button.disabled = true; desk.connect(folder).catch(complain); } }, tr('Connect'));
    return h('div.away', icon('server-off', 20), h('div', h('strong', tr("Can't reach {place}", { place: name })), ' ', h('span', text)), button);
  }));

  const scan = async (asked) => {
    scanButton.disabled = true;
    progress.textContent = tr('Looking for music…');
    try {
      const { read, missing, away: lost } = await api.scan();
      store.setAway(lost);
      if (missing.length && asked) toast(tr("This folder can't be found: {folder}", { folder: missing[0] }));
      if (signal.aborted) return;
      if (read || asked) await refresh();
      if (asked && !read && !lost.length) toast(tr('Everything is up to date'));
    } catch (problem) { complain(problem); }
    scanButton.disabled = false;
    progress.textContent = '';
  };

  page.show(top, away, body);
  tellAway();
  await refresh();
  store.addEventListener('files', () => { progress.textContent = ''; refresh(); }, { signal });
  store.addEventListener('away', tellAway, { signal });
  store.addEventListener('scanning', ({ detail: { songs, read } }) => {
    progress.textContent = `${tr('Looking for music…')} ${count(songs, 'song')}`;
    if (read && performance.now() - shownAt > SHOWN_EVERY) refresh();
  }, { signal });
  scan(false);
};

// ---- what was listened to

// The sides of one page: 'top' has what was played most, 'all' everything that was played here, and 'there' what was played on
// all devices with the account at YouTube Music, the latest first.
VIEWS.history = async (page, id) => {
  const { signal } = page;
  const names = { top: tr('Most played'), all: tr('History'), ...(store.account && { there: 'YouTube Music' }) };
  let tab = names[id] ? id : 'all';
  let period = periodOf('28');
  const body = h('div');
  const listOf = (column) => new SongList({ scroller: page.element, signal, context: () => null, columns: ['number', 'title', 'album', column, 'length'] });
  const most = listOf('plays');
  const all = listOf('played');
  const there = listOf('played');
  most.element.classList.add('most'); // here the number of plays matters more than the album
  const nothing = () => empty('history', tr('Nothing played yet'), tr('Songs you listen to will be listed here. This list stays on your computer.'));

  const clear = h('button.pill', {
    type: 'button',
    onclick: async () => {
      const answer = await askFor({ title: tr('Clear your listening history?'), text: tr('Your replay, and the stations and shortcuts on the start page, are based on it and will begin anew. How far you got in podcasts will be forgotten too.'), fields: [], button: tr('Clear') });
      if (!answer) return;
      await api.clearHistory();
      await store.reload();
      refresh();
    },
  }, tr('Clear history'));

  const story = h('button.strong', { type: 'button', onclick: () => places.go({ name: 'replay', id: period.id }) }, tr('Open your replay'));

  const mostPlayed = async () => {
    const asked = period;
    const found = await api.listening(asked.days, asked.year);
    if (signal.aborted || tab !== 'top' || asked !== period) return;
    const songs = found.songs.map((track) => ({ ...track, plays: number(track.count) }));
    const enough = found.plays >= ENOUGH_PLAYS;
    const facts = {
      [tr('Songs played')]: found.plays, [tr('Time')]: howLong(found.seconds), [tr('Different songs')]: found.songCount, [tr('Artists')]: found.artistCount,
      [tr('Biggest day')]: enough && dayName(found.best.day, asked.id === 'ever' ? { year: 'numeric' } : {}),
    };
    const cards = (items) => items.map((item) => ({ ...item, times: item.count }));
    const drawing = page.anew('shelves');
    const choices = ['7', '28', '182', ...found.years.slice(0, 3).map(String), 'ever'];
    story.hidden = !enough;
    refill(body,
      h('div.chips.periods', choices.map((id) => h('button.chip', { type: 'button', aria: { pressed: id === asked.id }, onclick: () => { period = periodOf(id); refresh(); } }, periodOf(id).name))),
      !found.plays ? nothing() : [
        numbers(facts),
        enough && habits(found.hours, api.genres(asked.days, asked.year), drawing),
        shelves([{ title: tr('Artists'), items: cards(found.artists.filter((artist) => artist.id)) }, { title: tr('Albums'), items: cards(found.albums) }], drawing),
        h('section.most-played', h('div.shelf-top', h('h2', tr('Songs')),
          h('button.pill', { type: 'button', onclick: () => begin(songs, 0, null) }, tr('Play')),
          h('button.pill', { type: 'button', onclick: () => newPlaylist(songs, asked.most) }, tr('Save as a playlist'))), most.element),
      ]);
    most.set(songs);
    findFaces(found.artists, drawing, (artist) => body.querySelector(`.card.artist[data-id="${CSS.escape(artist.id)}"] .cover`)?.replaceWith(cover(artist, 190))).catch(complain);
  };

  const everything = async () => {
    const tracks = await api.history();
    if (signal.aborted || tab !== 'all') return;
    clear.hidden = !tracks.length;
    refill(body, tracks.length ? all.element : nothing());
    all.set(tracks);
  };

  const everywhere = async () => {
    refill(body, there.all.length ? there.element : outlines([ROWS()]));
    const [tracks, problem] = await api.historyThere().then((found) => [found], (trouble) => [[], trouble]);
    if (signal.aborted || tab !== 'there') return;
    refill(body, problem ? page.problem(problem, refresh) : tracks.length ? there.element
      : empty('history', tr('Nothing here yet'), tr('What you play in YouTube Music, on all your devices, will be listed here.')));
    there.set(tracks);
  };

  const refresh = () => {
    clear.hidden = story.hidden = true;
    return { top: mostPlayed, all: everything, there: everywhere }[tab]().catch(complain);
  };
  const sides = tabs(names, tab, (key) => {
    tab = key;
    page.place.id = key === 'all' ? undefined : key;
    sides.choose(key);
    refresh();
  });
  page.show(simpleHead(tr('Your listening'), story, clear), h('div.page-tabs', sides), body);
  page.fresh = refresh;
  await refresh();
};

// ---- bringing playlists in

const EXPORTIFY = 'https://exportify.net';

VIEWS.import = async (page, link) => {
  if (!link) {
    page.show(h('div.import', simpleHead(tr('Bring a playlist from Spotify')),
      h('p', tr("Spotify's songs can't be played outside Spotify, but its playlists can come along. Musify finds the same songs for you.")),
      linkField(),
      h('p.quiet-text', tr('In Spotify, that is under Share. A link to a playlist on YouTube or YouTube Music works too.')),
      fileSteps(), importNews(page.signal)));
    return;
  }
  try {
    page.show(playlistOnSpotify(link, await api.spotify(link), page.signal));
  } catch (problem) { page.show(page.problem(problem, () => page.fill()), h('div.import', fileSteps())); }
};

function linkField() {
  const field = h('input', { type: 'text', dir: 'auto', placeholder: tr('Paste the link here'), spellcheck: false, aria: { label: tr('Link to a playlist') } });
  const follow = (event) => { event.preventDefault(); if (field.value.trim()) places.go({ name: 'search', id: field.value.trim() }); };
  return h('form.link-line', { onsubmit: follow }, h('label.field', icon('link', 16), field), h('button.strong', tr('Continue')));
}

const fileSteps = () => [
  h('h2', tr('Private, or longer than 100 songs?')),
  h('ol', h('li', trWith('Open {site}, a free website, and sign in with your Spotify account. It saves a playlist as a file (CSV).', {
    site: h('button.link', { type: 'button', onclick: () => desk.open(EXPORTIFY).catch(complain) }, 'exportify.net'),
  })),
    h('li', tr('Choose that file here. M3U playlists and CSV files from other apps work too.'))),
  h('div.answers', h('button.pill', { type: 'button', onclick: () => desk.importFile().catch(complain) }, tr('Choose a file'))),
];

// A playlist before it is brought in.
function playlistOnSpotify(link, { title, by, songs, cut }, signal) {
  const bring = h('button.strong', { type: 'button', onclick: () => desk.importLink(link).catch(complain) }, tr('Add to your library'));
  const answers = h('div.answers', bring);
  const refresh = () => {
    const state = importing.state?.link === link ? importing.state : null;
    answers.hidden = !!state?.playlist && store.has(state.playlist.id);
    bring.disabled = !!state && !state.playlist && !state.problem;
  };
  store.addEventListener('import', refresh, { signal });
  refresh();
  return h('div.import', simpleHead(title),
    h('p.quiet-text', dotted(by && tr('By {name} on Spotify', { name: by }), count(songs.length, 'song'))),
    h('p', tr("Spotify's songs can't be played outside Spotify, so Musify looks for the same ones on YouTube Music.")),
    cut && h('p', tr('Spotify only shows the first 100 songs of a longer playlist here.'), ' ', h('button.link', { type: 'button', onclick: () => places.go({ name: 'import' }) }, tr('Bring all of them with a file'))),
    answers, importNews(signal, link),
    h('ol.on-spotify', songs.map((song) => h('li', h('span.title', song.title), h('span.under', song.artist), h('span', song.duration && clock(song.duration))))));
}

// Shows how the import is going, wherever it was started, or only that of `link`.
const importing = { state: null };

function importNews(signal, link) {
  const box = h('div.import-news', { role: 'status' });
  const refresh = () => {
    const { state } = importing;
    if (!state || (link && state.link !== link) || (state.playlist && !store.has(state.playlist.id))) { refill(box); return; }
    const { problem, done, total, playlist, missing } = state;
    if (problem) refill(box, h('div.news', icon('triangle-alert', 20), h('span', problem)));
    else if (!playlist) {
      const reading = state.link ? tr('Asking Spotify') : tr('Reading the file');
      refill(box, h('div.news', h('div.spinner'), h('div.lines', h('div', total ? tr('Finding song {done} of {total}', { done: number(done), total: number(total) }) : reading), h('div.progress', h('i', { style: { width: `${total ? (done / total) * 100 : 0}%` } })))));
    } else {
      const says = listed([plural(playlist.count, '{n} song found', '{n} songs found'), missing.length && plural(missing.length, '{n} not found', '{n} not found')]);
      refill(box, h('div.news', cover(playlist, 72), h('div.lines', h('div.title', playlist.title), h('div.under', says)),
        h('button.strong', { type: 'button', onclick: () => places.go({ name: 'playlist', id: playlist.id }) }, tr('Open the playlist'))),
      missing.length > 0 && h('details', { open: missing.length < 12 }, h('summary', tr('Songs that were not found')), h('ul', missing.map((m) => h('li', isolated(m))))));
    }
  };
  store.addEventListener('import', refresh, { signal });
  refresh();
  return box;
}
