// SPDX-License-Identifier: MIT
// The remote on a phone, seen from here: the window that lets phones in, and the music that they can look through. What
// phones are told and may do is in phones.js.

// ---- what is found on a phone

// The words under a title. In a list of its own podcast, an episode doesn't say where it belongs.
function underOnPhone(item, of) {
  if (item.type !== 'track') return underInLibrary(item);
  if (!isEpisode(item)) return names(item.artists);
  return dotted(!of && names(item.artists), outOn(item.published), leftOf(store.episodes.get(songId(item))));
}

const libraryForPhones = async () => [{ items: [LIKED, LOCAL, ...ownMusic()] }];

async function findForPhones(text) {
  const link = /[./:]/.test(text) && await api.link(text).catch(() => null);
  if (link) return { groups: [{ title: tr('Behind that link'), items: [await behindLink(link)] }] };
  const [found, mine] = await Promise.all([api.search(text).catch((problem) => ({ problem })), yoursLike(text)]);
  if (found.problem) return { groups: [{ title: tr('Yours'), items: mine }], problem: found.problem };
  const { top, songs, videos, albums, artists, playlists, podcasts, episodes } = found;
  const talk = top?.type === 'podcast' || isEpisode(top);
  const [first, last] = talk ? [[tr('Episodes'), episodes], [tr('Songs'), songs]] : [[tr('Songs'), songs], [tr('Episodes'), episodes]];
  const groups = [first, [tr('Yours'), mine], [tr('Artists'), artists], [tr('Albums'), albums], [tr('Playlists'), playlists], [tr('Videos'), videos], [tr('Podcasts'), podcasts], last]
    .map(([title, items]) => ({ title, items: items.filter((item) => item.id !== top?.id) }));
  return { groups: [{ title: tr('Top result'), items: top ? [top] : [] }, ...groups] };
}

// A link that was copied in another app on the phone.
async function behindLink({ type, id }) {
  if (type === 'spotify') {
    if (!/^(track|album|artist)/.test(id)) throw new Problem(tr('Playlists from Spotify can be imported in Musify on the computer.'));
    return api.spotify(id);
  }
  const { track, ...page } = await (type === 'track' ? api.song(id) : api[type](id));
  return track || contextOf({ ...page, type: page.type || type, id: page.id || id });
}

// What an entry consists of, page after page; see `Opened` in phones.js.
async function* insideForPhones(item) {
  if (item.type === 'artist') {
    const { songs, sections } = await api.artist(item.id);
    yield { title: tr('Popular'), tracks: songs, groups: sections };
  } else if (item.type === 'podcast') yield* episodesOf(item.id);
  else if (item.type === 'playlist' && !item.mine) {
    let page = await api.playlist(item.id);
    if (page.type === 'podcast') { yield* episodesOf(page.id); return; }
    yield { tracks: page.tracks, more: !!page.next };
    while (page.next) { page = await api.playlistMore(page.next); yield { tracks: page.tracks, more: !!page.next }; }
  } else for await (const tracks of songsOf(item)) yield { tracks };
}

async function* episodesOf(id) {
  const { title: name, episodes, next: more } = await api.podcast(id);
  yield { talk: true, tracks: episodes, more: !!more };
  for (let next = more; next;) {
    const page = await api.podcastMore(next, { name, id });
    ({ next } = page);
    yield { tracks: page.episodes, more: !!next };
  }
}

// ---- its window

const CODE_EDGE = 4; // squares of white around it, as the standard wants

function codePicture(text) {
  const rows = qrCode(text);
  const size = rows.length + 2 * CODE_EDGE;
  const squares = rows.flatMap((row, y) => row.map((dark, x) => (dark ? `M${x} ${y}h1v1h-1z` : ''))).join('');
  const picture = shape('svg', { class: 'code', viewBox: `-${CODE_EDGE} -${CODE_EDGE} ${size} ${size}`, width: size * 6, height: size * 6, role: 'img', 'aria-label': tr('The code for your phone') });
  picture.append(shape('path', { d: squares }));
  return picture;
}

function phoneRemote() {
  const watch = new AbortController();
  openDialog(tr('Phone remote'), (dialog, close) => {
    const place = h('div');
    const answers = h('div.answers');
    const button = (kind, name, run) => h(`button.${kind}`, { type: 'button', onclick: run }, name);
    const ask = (...how) => desk.phoneRemote(...how).then(show, complain);
    const many = h('p.party-news', { role: 'status' });
    let shown = null;
    const show = ({ on, address }) => {
      const key = JSON.stringify([on, address]);
      many.textContent = phones.count ? plural(phones.count, '{n} phone is connected.', '{n} phones are connected.') : tr('No phone is connected yet.');
      if (key !== shown) {
        const held = shown !== null && document.activeElement.innerText;
        shown = key;
        refill(place, !on ? [
          h('p', tr('Choose the music, change the volume and see what comes next from your phone. It needs no app, only its browser.')),
          h('p', tr('Your phone has to be in the same network as this computer, such as your Wi-Fi.')),
        ] : address ? [
          h('p', tr('Scan this code with your phone, or enter the address below in its browser. Phone and computer have to be in the same network.')),
          codePicture(`http://${address}`), h('p.address', address), many,
          h('p.quiet-text', tr('Whoever has this code and is in your network can control the music.')),
        ] : [h('p', tr("This computer isn't connected to a network. When it is, the code for your phone will be here."))]);
        refill(answers, !on ? [button('quiet', tr('Not now'), () => close()), button('strong', tr('Turn on'), () => ask(true))]
          : [button('quiet', tr('Turn off'), () => ask(false)), address && button('quiet', tr('New code'), () => ask(true, true)), button('strong', tr('Done'), () => close())]);
        const stops = [...answers.children];
        (stops.find((one) => one.innerText === held) || stops.at(-1)).focus();
      }
      placeQuestion();
    };
    store.addEventListener('phones', () => ask(), { signal: watch.signal });
    dialog.tabIndex = -1;
    put(dialog, [h('h2', tr('Phone remote')), place, answers]);
    ask();
    return dialog;
  }).then(() => watch.abort());
}
