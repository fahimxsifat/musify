// SPDX-License-Identifier: MIT
// Everything about one song, video or episode: its numbers, the part that is replayed most, who took part, what goes with it, and what people
// write. It comes bit by bit, and what nobody knows is left out.

const NAMES_AT_FIRST = 12;
const ARROW_STEP = 5; // seconds

VIEWS.song = async (page, id) => {
  const { signal } = page;
  const { track, file, related, mine } = await api.song(id);
  const like = heart(() => track, { size: 24 });
  store.addEventListener('liked', like.refresh, { signal });
  const episode = isEpisode(track);
  const kind = file ? tr('Song on this computer') : episode ? tr('Episode') : isVideo(track) ? tr('Video') : tr('Song');
  const facts = h('div.song-facts');
  const around = h('div');
  page.show(head(page, {
    item: track, kind, title: track.title,
    meta: [people(track.artists), track.album?.name && (track.album.id ? link(track.album.name, { name: 'album', id: track.album.id }) : track.album.name), episode ? howLong(track.duration) : clock(track.duration)],
    actions: [like, !file && !episode && iconButton(tr('Start radio'), 'radio', () => startRadio(track), { size: 24 }), moreButton(track)],
  }), facts, around);
  const yours = { [tr('Your plays')]: mine.times > 0 && [mine.times, tr('First played: {day}', { day: when(mine.first) })] };

  if (file) {
    refill(facts, numbers({
      [tr('Format')]: file.codec, [tr('Bit rate')]: !file.bits && file.bitrate && `${number(Math.round(file.bitrate / 1000))} kbps`,
      [tr('Quality')]: quality(file), [tr('Size')]: bytes(file.size), ...yours,
    }),
      h('section.box.file', h('h2', tr('File')), h('p.path', { dir: 'ltr' }, file.path), h('button.pill', { type: 'button', onclick: () => desk.showFile(track.id).catch(complain) }, tr('Show in Files'))));
    return;
  }

  const nearby = related ? api.related(related).catch(() => null) : null;
  const ask = async () => {
    refill(facts, outlines([h('i.o-box'), h('i.o-box.tall')]));
    const about = await api.aboutSong(id).catch(() => null);
    if (signal.aborted) return null;
    if (!about) {
      refill(facts, numbers(yours), h('p.quiet-text.missed', episode ? tr("The rest about this episode didn't arrive.") : tr("The rest about this song didn't arrive."), ' ', againButton(() => ask().then(talk), 'button.link')));
      return null;
    }
    const day = about.released || about.published;
    refill(facts,
      numbers({
        [isVideo(track) ? tr('Views') : tr('Plays')]: about.views && [short(about.views), number(about.views)],
        [tr('Likes')]: about.likes && [short(about.likes), number(about.likes)],
        [about.released ? tr('Released') : tr('On YouTube since')]: day && dayName(day, { year: 'numeric' }),
        ...yours,
      }),
      about.peak !== null && track.duration > 0 && replayed(track, about, signal),
      about.description && h('section.box.written', h('h2', tr('Description')), unfolding(about.description, track, { links: true })),
      about.credits.length > 0 && credits(track, about.credits),
      (about.rights || about.label) && h('p.quiet-text.rights', { dir: 'auto' }, about.rights || about.label));
    return about;
  };
  const talk = (about) => { if (about?.comments) page.element.append(talkAbout(track, about.comments, page)); };

  const about = await ask();
  const found = await nearby;
  if (signal.aborted) return;
  if (found) {
    refill(around, shelves(found.sections, signal),
      found.artist && h('section.about', h('h2', track.artists[0] ? tr('About {name}', { name: track.artists[0].name }) : tr('About')), unfolding(found.artist)));
  }
  talk(about);
};

// ---- the part that is replayed most

// How often each part is replayed, as a hill of one colour. The best part is read out, or the one that is pointed at. A click
// plays from there, and while the song plays, the hill fills up. The beginning is cut off, because everybody hears that.
function replayed(track, { peaks, peak, best }, signal) {
  const length = track.duration;
  const heights = peaks.map((height) => Math.min(1, height / peaks[peak]));
  const top = (peak + 0.5) / peaks.length * length;
  let at = top;
  const hill = (kind) => {
    const picture = shape('svg', { viewBox: `0 -1 ${heights.length} 1`, preserveAspectRatio: 'none', 'aria-hidden': true, class: kind });
    picture.append(shape('path', { d: `${pathOf(heights)}V0H0Z` }));
    return picture;
  };
  const reading = h('div.reading');
  const read = (seconds) => {
    at = Math.round(Math.max(0, Math.min(length - 1, seconds)) * 10) / 10;
    const share = at / length;
    element.style.setProperty('--at', share);
    element.style.setProperty('--share', heights[Math.min(heights.length - 1, Math.floor(share * heights.length))]);
    element.setAttribute('aria-valuenow', Math.floor(at));
    element.setAttribute('aria-valuetext', clock(at));
    refill(reading, h('b', clock(at)));
  };
  const pointed = (event) => { const box = element.getBoundingClientRect(); return (event.clientX - box.left) / box.width * length; };
  const element = h('div.peaks', {
    dir: 'ltr', role: 'slider', tabIndex: 0, aria: { label: tr('Most replayed'), valuemin: 0, valuemax: Math.floor(length) },
    onpointermove: (event) => read(pointed(event)), onpointerdown: (event) => read(pointed(event)), onpointerleave: () => read(top), onblur: () => read(top),
    onclick: () => playFrom(track, Math.floor(at)),
    onkeydown: (event) => {
      if (event.ctrlKey || event.shiftKey || event.altKey) return;
      const to = { ArrowRight: at + ARROW_STEP, ArrowLeft: at - ARROW_STEP, Home: 0, End: length }[event.key];
      if (to !== undefined) read(to);
      else if (event.key === 'Enter') playFrom(track, Math.floor(at));
      else return;
      event.preventDefault();
      event.stopPropagation();
    },
  }, hill('all'), hill('heard'), h('i.cursor'), reading);
  read(top);
  const follow = () => {
    const on = isCurrent(track);
    element.classList.toggle('playing', on);
    if (!on) return;
    const { pos, dur } = player.time();
    element.style.setProperty('--done', dur ? pos / dur : 0);
  };
  follow();
  for (const news of ['player', 'time']) store.addEventListener(news, follow, { signal });
  return h('section.box', h('div.box-top', h('h2', tr('Most replayed')), h('button.pill', { type: 'button', onclick: () => playFrom(track, best) }, tr('Play the best part'))),
    element, h('div.ends', { dir: 'ltr' }, h('span', clock(0)), h('span', clock(length))));
}

// ---- who took part

function credits(track, all) {
  const known = new Map(track.artists.filter((artist) => artist.id).map((artist) => [plain(artist.name), artist]));
  const list = h('ul.credits');
  const draw = (some) => refill(list, some.map(({ name, roles }) => {
    const artist = known.get(plain(name));
    return h('li', h('div.title', artist ? link(name, { name: 'artist', id: artist.id }) : name), h('div.under', { title: listed(roles) }, listed(roles)));
  }));
  draw(all.slice(0, NAMES_AT_FIRST));
  const more = all.length > NAMES_AT_FIRST && h('button.pill', { type: 'button', onclick: (event) => { event.currentTarget.remove(); draw(all); } }, plural(all.length, 'Show all {n}', 'Show all {n}'));
  return h('section.box', h('h2', tr('Credits')), list, more);
}

// ---- texts

// The moments of a song that a text speaks of can be played. With `links`, addresses can be opened too.
function withLinks(text, track, { links = false } = {}) {
  const parts = (links ? addressesIn(text) : [text]).flatMap((part) => (part.says || !track ? [part] : momentsIn(part, track.duration)));
  const lead = ({ address, at }) => (event) => {
    event.stopPropagation();
    if (address) desk.open(address).catch(complain); else playFrom(track, at);
  };
  return parts.map((part) => (part.says ? h('button.link', { type: 'button', onclick: lead(part) }, part.says) : part));
}

// Such a text, of which only the first lines are shown until it is clicked.
const unfolding = (text, track, more) => h('p.description', { onclick: (event) => event.currentTarget.classList.toggle('whole') }, withLinks(text, track, more));

// ---- what people write

// It is asked for when somebody comes near.
function talkAbout(track, first, page) {
  let next = first;
  const many = h('span');
  const list = h('div.talk');
  const foot = h('div.talk-end');
  const element = h('section.comments', h('h2', tr('Comments'), ' ', many), list, foot);
  const load = async () => {
    refill(foot, outlines(several(list.children.length ? 1 : 3, () => h('div.comment', h('i.cover.artist'), h('div', line('short'), line())))));
    try {
      const found = await api.comments(next);
      if (page.signal.aborted) return;
      next = found.next;
      if (found.count) many.textContent = number(found.count);
      list.append(...found.items.map((comment) => said(comment, track)));
      refill(foot, next && h('button.pill', { type: 'button', onclick: load }, tr('Show more')));
      if (!list.children.length) element.remove();
    } catch (problem) {
      if (!page.signal.aborted) refill(foot, h('p.quiet-text', explain(problem)), againButton(load));
    }
  };
  const once = new AbortController();
  whenNear(element, page.element, AbortSignal.any([page.signal, once.signal]), () => { once.abort(); load(); }, 400);
  return element;
}

const said = ({ by, picture, text, when: since, likes }, track) => h('article.comment', cover({ type: 'artist', thumb: picture }, 36),
  h('div', h('div.byline', h('b.by', { dir: 'auto' }, by), h('span', since)), unfolding(text, track), likes && h('span.likes', icon('thumbs-up', 14), likes)));
