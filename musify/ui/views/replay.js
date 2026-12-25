// SPDX-License-Identifier: MIT
// What somebody listened to: in charts, as a story of a few cards, and as a picture to share.

const ENOUGH_PLAYS = 10; // to speak of habits

// Songs only bring the covers of their albums along, so the faces of artists are asked for, one after the other.
async function findFaces(artists, signal, react) {
  for (const artist of artists.filter(({ id, face }) => !face && id?.startsWith('UC'))) {
    const thumb = await api.face(artist.id);
    if (signal.aborted) return;
    if (thumb) { Object.assign(artist, { thumb, face: true }); react(artist); }
  }
}

// ---- charts

// One column for each hour of the day. The fullest one is read out, or the one that is pointed at.
function dayChart(hours) {
  const most = hours.indexOf(Math.max(...hours));
  let at = most;
  const reading = h('div.reading', { aria: { live: 'polite' } });
  const columns = hours.map((songs, hour) => h('div.hour', { style: { '--share': songs / hours[most] }, onpointerenter: () => read(hour) }, h('i')));
  const read = (hour) => {
    columns[at].classList.remove('on');
    at = (hour + 24) % 24;
    columns[at].classList.add('on');
    reading.style.setProperty('--at', (at + 0.5) / 24);
    reading.style.setProperty('--share', hours[at] / hours[most]);
    refill(reading, h('b', hours[at] ? count(hours[at], 'song') : tr('No songs')), COMMA, tr('{from} to {to}', { from: hourName(at), to: hourName(at + 1) }));
  };
  read(most);
  return h('div.day-chart', {
    tabIndex: 0, role: 'group', aria: { label: tr('Songs by hour of the day') }, onpointerleave: () => read(most),
    onkeydown: (event) => {
      const way = { ArrowRight: ONWARD, ArrowLeft: -ONWARD }[event.key];
      if (!way || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      event.stopPropagation();
      read(at + way);
    },
  }, h('div.hours', columns, reading), h('div.clock', [0, 6, 12, 18].map((hour) => h('span', hourName(hour)))));
}

const genreBars = (genres) => h('ul.genres', genres.map(({ name, share }) => h('li', { style: { '--share': share / genres[0].share } },
  h('span', genreName(name)), h('i'), h('b', number(share, { style: 'percent' })))));

// Both next to each other. The genres may take a few seconds, and are left out when nobody knows them.
function habits(hours, coming, signal) {
  const genres = h('section', h('h2', tr('Genres')), h('p.quiet-text', tr('According to MusicBrainz')), h('ul.genres.waiting', several(4, () => h('li', h('span', ' '), h('i')))));
  coming.catch(() => []).then((found) => {
    if (signal.aborted) return;
    if (found.length) genres.lastChild.replaceWith(genreBars(found)); else genres.remove();
  });
  return h('div.habits', h('section', h('h2', tr('When you listen')), h('p.quiet-text', habitOf(hours).you), dayChart(hours)), genres);
}

// ---- the story

VIEWS.replay = async (page, id) => {
  const period = periodOf(id);
  const found = await api.listening(period.days, period.year);
  if (page.signal.aborted) return;
  const leave = () => { if (places.canBack) places.back(); else places.replace({ name: 'history', id: 'top' }); };
  if (found.plays < ENOUGH_PLAYS) {
    page.show(empty('history', tr('Your replay is not ready yet'), tr('Listen to a few more songs, and it will be here.'), h('button.pill', { type: 'button', onclick: leave }, tr('Back'))));
    return;
  }
  const { songs, artists } = found;
  const { signal } = page;
  let genres = [];
  const text = (strap, title, ...more) => h('div.story-words', h('p.strap', strap), headline(title), more);

  // The best one large, and those after it in a list.
  const best = (strap, [first, ...others], place, facts, play) => [
    h('div.story-cover', { data: { name: first.title } }, cover(first, 420), playButton(first, { size: 26, name: first.title, run: play, signal })),
    text(strap, place(first), h('p.story-facts', facts(first).map((fact) => h('span', fact))),
      h('ol.best-after', { start: 2 }, others.slice(0, 4).map((other, i) => h('li', { data: { name: other.title } },
        h('span.rank', number(i + 2)), cover(other, 48), h('div.lines', h('div.title', place(other)), h('div.under', facts(other).at(-1))))))),
  ];
  const toArtistPage = ({ id: artist, title }) => (artist?.startsWith('UC') ? link(title, { name: 'artist', id: artist }) : title);
  const byBestArtist = () => songs.filter((song) => plain(song.artists?.[0]?.name) === plain(artists[0].title));
  const different = found.songCount > 1 ? plural(found.songCount, '{n} different one', '{n} different ones') : tr('always the same one');
  const played = [plural(found.plays, '{n} song played', '{n} songs played'), different, plural(found.artistCount, 'by {n} artist', 'by {n} artists')];

  const cards = {
    opening: { make: () => [
      text(tr('Your replay'), period.name, h('div.fan', [...new Map(songs.map((song) => [song.thumb, song])).values()].slice(0, 5).map((song) => cover(song, 160))),
        h('p.story-sum', found.seconds > 0 && h('b', tr('{time} of music', { time: howLong(found.seconds) })), dotted(...played))),
    ] },
    song: { of: songs[0], make: () => best(tr('The song you played most'), songs, (song) => song.title, (song) => [people(song.artists), count(song.count, 'play')], () => begin(songs, 0, null)) },
    artist: artists.length ? { of: artists[0], make: () => best(tr('The artist you played most'), artists, toArtistPage, (artist) => [count(artist.count, 'play')], () => begin(byBestArtist(), 0, null)) } : null,
    hours: { make: () => [
      text(tr('When you listen'), habitOf(found.hours).you, dayChart(found.hours),
        h('p.story-sum', tr('Your biggest day was {day}, with {songs}.', {
          day: dayName(found.best.day, { weekday: 'long', ...(period.id === 'ever' ? { year: 'numeric' } : {}) }), songs: count(found.best.plays, 'song'),
        }))),
    ] },
    genres: null,
    share: { make: () => {
      const place = h('div.story-picture');
      replayPicture(period, found, genres).then((picture) => place.replaceChildren(picture), complain);
      const picture = () => place.querySelector('canvas');
      return [place, text(period.name, tr('Share your replay'), h('div.story-buttons',
        h('button.strong', { type: 'button', onclick: () => picture() && savePicture(picture(), period.mine) }, tr('Save the picture')),
        h('button.pill', { type: 'button', onclick: () => picture() && copyPicture(picture()) }, tr('Copy'))))];
    } },
  };

  const called = { opening: period.name, song: tr('Songs'), artist: tr('Artists'), hours: tr('When you listen'), genres: tr('Genres'), share: tr('Share your replay') };
  const all = () => Object.keys(cards).filter((key) => cards[key]);
  let shown = 'opening';
  const stage = h('div.story-stage');
  const marks = h('nav.story-marks', { aria: { label: tr('Cards') } });
  const back = iconButton(tr('Previous card'), 'chevron-left', () => step(-1), { size: 24 });
  const on = iconButton(tr('Next card'), 'chevron-right', () => step(1), { size: 24 });

  const draw = () => {
    const keys = all();
    const at = keys.indexOf(shown);
    refill(marks, keys.map((key, i) => h('button', {
      type: 'button', class: i <= at ? 'seen' : '', aria: { label: called[key], ...(i === at ? { current: 'step' } : {}) }, onclick: () => turnTo(key),
    })));
    back.hidden = !at;
    on.hidden = at === keys.length - 1;
  };
  const turnTo = (key) => {
    shown = key;
    draw();
    stage.replaceChildren(h('div.story-card.scroll', { onclick: (event) => { if (!onControl(event) && !event.target.closest('.day-chart, canvas')) step(1); } }, cards[key].make()));
    wash();
  };
  const step = (way) => {
    const keys = all();
    const next = keys[keys.indexOf(shown) + way];
    if (next) turnTo(next);
  };

  // Each card has the colour of its cover, or that of another song if it has none or looks too much like the one before.
  // The last card has the colour of the page, so that the picture stands out.
  const covers = [...new Set([...songs.slice(1, 8), songs[0]].map(({ thumb }) => thumb).filter(Boolean))];
  const known = new Map();
  const learn = (pictures) => Promise.all(pictures.filter(Boolean).map((url) => colourOf(url).then((colour) => known.set(url, colour), () => {})))
    .then(() => { if (!signal.aborted) wash(); });
  const wash = () => {
    const soft = (url) => known.get(url) && softened(known.get(url), isDark());
    let colour = null;
    for (const key of all()) {
      const before = colour;
      const looksNew = (other) => other && !(before && other.every((part, i) => Math.abs(part - before[i]) < 16));
      colour = key === 'share' ? null : [soft(cards[key].of?.thumb), ...covers.map(soft)].find(looksNew);
      if (key === shown) break;
    }
    if (colour) page.element.style.setProperty('--tint', `rgb(${colour})`); else page.element.style.removeProperty('--tint');
  };

  document.addEventListener('keydown', (event) => {
    if (pages.current !== page || large.shown || event.ctrlKey || event.shiftKey || event.altKey || event.metaKey) return;
    if (event.target.closest?.('input, textarea, dialog, .menu, [role=tab], #library, #now, #bar')) return;
    const act = { ArrowRight: () => step(ONWARD), ArrowLeft: () => step(-ONWARD), Escape: leave }[event.key];
    if (!act) return;
    event.preventDefault();
    act();
  }, { signal });
  store.addEventListener('theme', () => turnTo(shown), { signal }); // the picture has other colours then as well

  page.show(h('div.story', h('div.story-top', marks, iconButton(tr('Close'), 'x', leave, { size: 22 })), stage, h('div.story-turn', back, on)));
  turnTo('opening');
  learn([...covers, artists[0]?.thumb]);
  findFaces(artists.slice(0, 5), signal, (artist) => {
    if (artist === artists[0]) learn([artist.thumb]);
    if (shown !== 'artist') return;
    for (const place of stage.querySelectorAll(`[data-name="${CSS.escape(artist.title)}"] .cover`)) place.replaceWith(cover(artist, 420));
  }).catch(complain);
  genres = await api.genres(period.days, period.year).catch(() => []);
  if (signal.aborted || !genres.length) return;
  cards.genres = { make: () => [text(tr('The genre you played most'), genreName(genres[0].name), genreBars(genres))] };
  draw();
};

// ---- the picture

const SONG_STEP = 104; // pixels from one song to the next

async function replayPicture(period, found, genres) {
  const songs = found.songs.slice(0, 5);
  const artists = found.artists.slice(0, 5);
  const load = (items, pixels) => Promise.all(items.map(({ thumb }) => thumb && pictureOf(thumb, pixels).catch(() => null)));
  const [covers, faces, colour] = await Promise.all([load(songs, 226), load(artists, 226), songs[0].thumb && colourOf(songs[0].thumb).catch(() => null)]);
  const sheet = new Sheet(colour);
  const { ink } = sheet;
  const left = SHEET.edge;
  sheet.begin(1350);
  sheet.write(period.mine, left - 4, 172, { weight: 800, size: 84, colour: ink });
  sheet.write(listed([found.seconds && tr('{time} of music', { time: howLong(found.seconds) }), count(found.plays, 'song')]), left, 232, { size: 36 });
  songs.forEach((song, i) => {
    const y = 300 + i * SONG_STEP;
    sheet.place(covers[i], left, y, 84, 12);
    sheet.write(song.title, left + 112, y + 38, { weight: 700, size: 34, colour: ink });
    sheet.write(names(song.artists), left + 112, y + 76, { size: 28 });
  });
  const wide = (SHEET.width - 2 * left - 5 * 148) / 4 + 148;
  artists.forEach((artist, i) => {
    sheet.place(faces[i], left + i * wide, 860, 148, 74);
    sheet.write(artist.title, left + i * wide + 74, 1050, { weight: 600, size: 22, colour: ink, room: wide - 4, centred: true });
  });
  sheet.write(habitOf(found.hours).me, left, 1160, { weight: 700, size: 40, colour: ink });
  if (genres.length) sheet.write(listed(genres.slice(0, 3).map(({ name }) => genreName(name))), left, 1212, { size: 32 });
  sheet.write('Musify', left, 1290, { weight: 800, size: 30, colour: ink });
  sheet.canvas.role = 'img';
  sheet.canvas.ariaLabel = `${period.mine}: ${listed(songs.map(({ title }) => isolated(title)))}`;
  return sheet.canvas;
}
