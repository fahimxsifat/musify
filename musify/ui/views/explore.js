// SPDX-License-Identifier: MIT
// Browsing the catalogue: moods and genres, charts, new releases, and the pages that shelves lead to.

function mood({ title, params, color }) {
  const colour = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  const [light, dark] = [false, true].map((theme) => softened(colour, theme)).map((soft) => soft && `rgb(${soft})`); // none for grey
  return h('button.mood', { type: 'button', style: { '--on-light': light || undefined, '--on-dark': dark || undefined }, onclick: () => places.go({ name: 'mood', id: params, title }) }, title);
}

const moodGroups = (groups) => groups.map((group) => h('section.moods', h('h2', group.title), h('div.mood-grid', group.items.map(mood))));

VIEWS.moods = async (page) => page.show(simpleHead(tr('Moods & genres')), moodGroups(await api.moods()));

// Cards that keep coming while the page is scrolled down. `load(token)` gives { items, next }.
function endlessCards(page, items, next, load, signal = page.signal) {
  const cards = grid(items, signal);
  return [cards, theRest(page, next, load, (more) => put(cards, more.map((item) => card(item, signal))), signal)];
}

function sectionsPage(title, load) {
  return async (page, id) => {
    const found = await load(id);
    const sections = Array.isArray(found) ? found : found.sections;
    const [only] = sections;
    const heading = simpleHead(page.place.title || found.title || title);
    // A single section fills the page; several are shelves.
    if (sections.length !== 1) { page.show(heading, shelves(sections, page.signal)); return; }
    if (only.layout !== 'tracks') { page.show(heading, endlessCards(page, only.items, found.next, (token) => api.moreRest(token))); return; }
    const list = only.items.every(isEpisode) ? new EpisodeList({ scroller: page.element, signal: page.signal, shows: true })
      : new SongList({ scroller: page.element, signal: page.signal, context: () => null, columns: ['number', 'title', 'album', 'plays', 'length'] });
    page.show(heading, list.element, theRest(page, found.next, (token) => api.moreRest(token), (items) => list.add(items)));
    list.set(only.items);
  };
}

VIEWS.mood = sectionsPage(tr('Moods & genres'), (id) => api.mood(id));
VIEWS.charts = sectionsPage(tr('Charts'), () => api.charts());
VIEWS.new = sectionsPage(tr('New releases'), () => api.newReleases());
VIEWS.more = sectionsPage(tr('Music'), (id) => api.more(...id.split(' ')));
