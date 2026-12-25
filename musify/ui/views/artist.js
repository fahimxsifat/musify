// SPDX-License-Identifier: MIT
// An artist: their best known songs first, then everything else they made.

VIEWS.artist = async (page, id) => {
  const artist = await api.artist(id);
  const item = { type: 'artist', id, title: artist.title, thumb: artist.thumb };
  const songs = new SongList({
    scroller: page.element, signal: page.signal, context: () => contextOf(item),
    columns: ['number', 'title', 'plays', 'length'],
  });
  const talks = !artist.songs.length && artist.sections.some(({ items }) => items.some((one) => one.type === 'podcast' || isEpisode(one)));
  const everySong = artist.songsPlaylist && { name: 'playlist', id: artist.songsPlaylist };
  page.show(
    head(page, {
      item, kind: talks ? tr('Podcaster') : tr('Artist'), title: artist.title, meta: [artist.listeners], banner: wide(artist.thumb),
      actions: [!talks && shuffleButton(item), saveButton(page, item, FOLLOWING), moreButton(item)],
    }),
    artist.songs.length > 0 && h('section.popular', h('h2', everySong ? leading(tr('Popular'), everySong) : tr('Popular')), songs.element),
    shelves(artist.sections, page.signal, { of: id }),
    artist.description && h('section.about', h('h2', tr('About {name}', { name: artist.title })), h('p.description', { onclick: (event) => event.currentTarget.classList.toggle('whole') }, artist.description)),
  );
  songs.set(artist.songs);
};
