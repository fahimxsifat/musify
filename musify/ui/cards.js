// SPDX-License-Identifier: MIT
// Albums, playlists, artists, podcasts and videos as cards, and the shelves they stand on.

// `of` is the artist whose page this is on; there the name goes without saying.
function describe(item, of) {
  if (item.times) return dotted(count(item.times, 'play'), item.type === 'album' && names(item.artists));
  if (item.type === 'album') {
    const own = of && item.artists?.length === 1 && item.artists[0].id === of;
    return dotted(albumKind(item), item.year, !own && names(item.artists));
  }
  if (item.type === 'artist') return item.subtitle || tr('Artist');
  if (item.type === 'playlist') return item.mine ? dotted(isInAccount(item) && 'YouTube Music', count(item.count ?? 0, 'song')) : dotted(...(item.subtitle || item.author || tr('Playlist')).split(' • '));
  if (item.type === 'track') return names(item.artists);
  if (item.type === 'podcast') return names(item.artists) || tr('Podcast');
  if (item.type === 'liked') return count(store.liked.size, 'song');
  return item.type === 'local' ? tr('Music folders') : item.subtitle || '';
}

// How many listen or look was written down on the day when it was saved, and is long out of date.
const asSaved = (item) => (item.type === 'artist' || item.author ? { ...item, subtitle: null } : item);

// Its letter doesn't say which way the title goes.
const explicitMark = () => h('abbr.explicit', { title: tr('Explicit') }, h('bdi', 'E'));

function withMenu(element, items) {
  element.addEventListener('contextmenu', (event) => { event.preventDefault(); openMenu(items(), event); });
  element.addEventListener('keydown', (event) => {
    if (event.key !== 'ContextMenu' && !(event.key === 'F10' && event.shiftKey)) return;
    event.preventDefault();
    openMenu(items(), element);
  });
  return element;
}

function card(item, signal, of) {
  const element = h('div.card', {
    class: `${item.type}${isVideo(item) ? ' wide' : ''}`, role: 'link', tabIndex: 0, data: { id: item.id }, title: item.title,
    onclick: () => open(item),
    onkeydown: (event) => { if (event.key === 'Enter' && event.target === element) open(item); },
  }, h('div.card-cover', cover(item, isVideo(item) ? 300 : 190), item.type !== 'artist' || item.id.startsWith('UC') ? playButton(item, { name: item.title, signal, tabIndex: -1 }) : null),
  h('div.title', item.explicit && explicitMark(), item.title), h('div.under', describe(item, of)));
  if (item.type === 'track') {
    const refresh = () => element.classList.toggle('playing', isCurrent(item));
    refresh();
    store.addEventListener('player', refresh, { signal });
  }
  return withMenu(element, () => itemMenu(item));
}

// A song in a shelf: one click plays it, followed by songs like it. An episode also says how much of it is left.
function songTile(track, signal, play = () => playSong(track)) {
  const button = h('button.tile-play', { type: 'button', tabIndex: -1 }, h('span.dancing', h('i'), h('i'), h('i')));
  const go = () => { if (isCurrent(track)) player.toggle(); else play(); };
  const state = isEpisode(track) && h('span.state');
  const element = h('div.song-tile', {
    tabIndex: 0, role: 'button', data: { id: track.id },
    onclick: (event) => { if (!event.target.closest('.link, .icon-button')) go(); },
    onkeydown: (event) => { if (event.key === 'Enter' && event.target === element) go(); },
    onpointerdown: (event) => { if (!event.target.closest('.link, .icon-button')) mayDrag(event, () => ({ tracks: [track], label: track.title, from: null })); },
  }, h('div.tile-cover', cover(track, 48), button),
  h('div.lines', h('div.title', track.title), h('div.under', { dir: null }, track.explicit && explicitMark(), people(track.artists, { tabIndex: -1 }), state)),
  h('div.tile-end', heart(() => track, { tabIndex: -1 }),
    iconButton(tr('More options for {title}', { title: track.title }), 'ellipsis', (event) => openMenu(songMenu([track]), event.currentTarget), { size: 18, tabIndex: -1 })));
  const refresh = () => {
    const current = isCurrent(track), playing = current && player.playing;
    element.classList.toggle('playing', current);
    element.classList.toggle('still', current && !playing);
    redraw(button, playing ? tr('Pause {title}', { title: track.title }) : tr('Play {title}', { title: track.title }), playing ? 'pause' : 'play', 18);
    element.setAttribute('aria-label', button.getAttribute('aria-label'));
    element.querySelector('.heart').refresh();
    if (state) state.textContent = [track.artists.length ? ' ' : '', stateOf(track)].filter(Boolean).join('• ');
  };
  refresh();
  for (const news of ['player', 'liked', 'episodes']) store.addEventListener(news, refresh, { signal });
  return withMenu(element, () => songMenu([track]));
}

const moreId = ({ browseId, params }) => (params ? `${browseId} ${params}` : browseId);

// A heading that leads to a page with all there is.
const leading = (title, place) => h('button.link.leading', { type: 'button', onclick: () => places.go(place) }, isolated(title), icon('chevron-right', 18));

// One row of cards, or columns of songs, that can be moved sideways. Its heading leads to all of it:
// to a `place` in the app, or to `more` of the catalogue.
function shelf({ title, strap, items, layout = 'cards', more, place = more && { name: 'more', id: moreId(more), title } }, signal, { play, of } = {}) {
  const strip = h('div.strip', { class: layout, style: { '--count': items.length } }, items.map((item) => (layout === 'tracks' && item.type === 'track' ? songTile(item, signal, play && (() => play(item))) : card(item, signal, of))));
  const back = iconButton(tr('Scroll back'), 'chevron-left', () => glide(-1), { size: 20, tabIndex: -1 });
  const on = iconButton(tr('Scroll on'), 'chevron-right', () => glide(1), { size: 20, tabIndex: -1 });
  const glide = (way) => strip.scrollBy({ left: way * ONWARD * Math.max(200, strip.clientWidth - 120), behavior: pace() });
  const arrows = () => {
    const room = strip.scrollWidth - strip.clientWidth;
    const gone = Math.abs(strip.scrollLeft);
    back.disabled = gone < 4;
    on.disabled = gone > room - 4;
    element.classList.toggle('fits', room < 4);
  };
  const element = h('section.shelf', { class: title ? '' : 'untitled', aria: { label: title || tr('Music') } },
    h('div.shelf-top', h('div.lines', strap && h('div.strap', isolated(strap)), title && h('h2', place ? leading(title, place) : isolated(title))), h('div.arrows', back, on)), strip);
  strip.addEventListener('scroll', arrows, { signal, passive: true });
  const sizes = new ResizeObserver(arrows);
  sizes.observe(strip);
  signal.addEventListener('abort', () => sizes.disconnect());
  return element;
}

// Shows things in `list`. When they change, only what looks different is drawn again, so no cover flickers and the
// keyboard stays where it is. `build(item, signal)` makes the element for one, `shows(item)` says what can be seen of it.
// Everything ends with `signal`.
function keepDrawn(list, build, shows, signal) {
  const built = new Map(); // id → what its element shows, the element, and its end
  signal?.addEventListener('abort', () => { for (const { end } of built.values()) end.abort(); });
  const elementOf = (item) => {
    const now = shows(item);
    const before = built.get(item.id);
    if (before?.now === now) return before.element;
    before?.end.abort();
    const end = new AbortController();
    const element = build(item, end.signal);
    built.set(item.id, { now, element, end });
    return element;
  };
  return (items) => {
    const focused = list.contains(document.activeElement) && document.activeElement.closest('[data-id]')?.dataset.id;
    const elements = items.map(elementOf);
    const present = new Set(items.map((item) => item.id));
    for (const [id, { end }] of built) if (!present.has(id)) { end.abort(); built.delete(id); }
    for (const old of [...list.children]) if (!elements.includes(old)) old.remove();
    elements.forEach((element, i) => { if (list.children[i] !== element) list.insertBefore(element, list.children[i] || null); });
    if (focused && !list.contains(document.activeElement)) built.get(focused)?.element.focus({ preventScroll: true });
  };
}

const grid = (items, signal) => h('div.grid', items.map((item) => card(item, signal)));
