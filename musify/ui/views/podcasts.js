// SPDX-License-Identifier: MIT
// Podcasts: the page of one of them, and the page where they all begin.

VIEWS.podcast = async (page, id) => {
  const show = await api.podcast(id);
  const item = { type: 'podcast', id, title: show.title, thumb: show.thumb, artists: show.artists };
  const list = new EpisodeList({ scroller: page.element, signal: page.signal });
  const load = async (token) => {
    const { episodes, next } = await api.podcastMore(token, { name: show.title, id });
    return { items: episodes, next };
  };
  page.show(head(page, {
    item, kind: tr('Podcast'), title: show.title, description: show.description, meta: [people(show.artists)],
    actions: [saveButton(page, item, FOLLOWING), moreButton(item), filterField(list, tr('Find an episode'))],
  }), list.element, theRest(page, show.next, load, (episodes) => list.add(episodes)),
  !show.episodes.length && empty('podcast', tr('No episodes yet'), tr('When there are some, they will be here.')));
  list.set(show.episodes);
};

// What came out lately in the podcasts that are followed. Without the internet, there is nothing new.
const newEpisodes = () => (store.saved.some((item) => item.type === 'podcast') ? api.newEpisodes().catch(() => []) : Promise.resolve([]));

VIEWS.podcasts = async (page) => {
  const { signal } = page;
  const mine = h('div');
  const catalogue = h('div');
  let fresh = [];
  let known;
  const personal = async () => {
    const begun = await api.unfinished();
    const sections = [
      { title: tr('Continue listening'), items: begun, layout: 'tracks' },
      { title: tr('New episodes'), items: fresh.filter((episode) => !store.episodes.has(episode.id)), layout: 'tracks' },
      { title: tr('Saved episodes'), items: store.saved.filter(isEpisode), layout: 'tracks' },
      { title: tr('Your podcasts'), items: store.saved.filter((item) => item.type === 'podcast') },
    ];
    const now = JSON.stringify(sections.map(({ items }) => items.map((item) => item.id)));
    if (signal.aborted || now === known) return;
    known = now;
    refill(mine, shelves(sections, page.anew('mine')));
  };
  const lookAgain = async () => {
    await personal();
    fresh = await newEpisodes();
    await personal();
  };
  const load = async () => {
    refill(catalogue, outlines([CARDS(), CARDS()]));
    try {
      const { sections } = await api.podcasts();
      if (!signal.aborted) refill(catalogue, shelves(sections, signal));
    } catch (problem) { if (!signal.aborted) refill(catalogue, page.problem(problem, load)); }
  };
  await personal();
  page.show(simpleHead(tr('Podcasts')), mine, catalogue);
  page.fresh = () => lookAgain().catch(() => {});
  store.addEventListener('library', page.fresh, { signal });
  page.fresh();
  await load();
};
