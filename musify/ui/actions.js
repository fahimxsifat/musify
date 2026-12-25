// SPDX-License-Identifier: MIT
// What a listener can do with a song, an album, a playlist, an artist or a podcast, wherever it is shown.

const WEB = 'https://music.youtube.com/';
const SOUNDS_THE_SAME = 3; // seconds between two versions that have the same sound
let latest = 0; // the newest wish to play something; older ones that are still loading give way

const LIKED = { type: 'liked', id: 'liked', title: tr('Liked Songs') };
const LOCAL = { type: 'local', id: 'local', title: tr('Your files') };

// The same as it is called now: it may have been written down when Musify spoke another language.
const asNow = (item) => [LIKED, LOCAL].find((own) => own.type === item?.type) || item;

// What is remembered about where music was played from.
function contextOf(item) {
  return Object.fromEntries(['type', 'id', 'title', 'thumb', 'covers', 'artists', 'author', 'subtitle', 'year', 'kind', 'mine']
    .filter((key) => item[key] != null && item[key] !== '').map((key) => [key, item[key]]));
}

// Whether one of the listener's own playlists lives in their account at YouTube Music, and not on this computer.
const isInAccount = (item) => item.type === 'playlist' && !!item.mine && !item.id.startsWith('mine:');
const hasAccount = () => !!store.account && !store.account.out;

// ---- playing

// Without `at`, songs begin at the beginning, and episodes where they were left.
function begin(tracks, start, context, at) {
  latest++;
  return player.playList(tracks, start, { context, at });
}

// The podcast of an episode, as what it is played from.
function showOf(track) {
  const [show] = track.artists || [];
  if (!isEpisode(track) || !show?.id) return null;
  return contextOf(store.saved.find((item) => item.id === show.id) || { type: 'podcast', id: show.id, title: show.name, thumb: track.thumb });
}

// One song, followed by songs like it, or one episode, followed by the newer ones.
const playSong = (track, at) => begin([track], 0, showOf(track), at);

// Plays a song from a moment on, or goes there if it is the one that plays.
function playFrom(track, at) {
  if (!isCurrent(track)) { playSong(track, at); return; }
  player.seek(at);
  if (!player.playing) player.play();
}

// The songs of something: the first page at once, the rest as they arrive.
async function* songsOf(item) {
  if (item.type === 'track') yield [item];
  else if (item.type === 'local') yield await api.localTracks();
  else if (item.type === 'playlist' && !item.mine) {
    let page = await api.playlist(item.id);
    if (page.type === 'podcast') { yield await api.tracksOf({ type: 'podcast', id: page.id }); return; }
    yield page.tracks;
    while (page.next) { page = await api.playlistMore(page.next); yield page.tracks; }
  } else yield await api.tracksOf({ type: item.type, id: item.id }); // of a podcast it is the episode to go on with
}

// `pages` are its songs, when they are known already, and `start` is the number of the one to begin with. `say` tells
// whoever asked for it what went wrong.
async function playItem(item, { shuffle = player.queue.shuffle, start, pages = songsOf(item), say = toast } = {}) {
  const mine = ++latest;
  const context = item.type === 'track' ? showOf(item) : contextOf(item);
  let started = false;
  try {
    for await (const tracks of pages) {
      if (started ? player.context !== context : mine !== latest) return;
      if (started) player.arrange('extend', tracks);
      else if (!tracks.length) { say(tr('There are no songs in here yet')); return; } else {
        if (shuffle && start === undefined && !player.queue.shuffle) player.arrange('setShuffle', true);
        if (!player.playList(tracks, start ?? (shuffle ? null : 0), { context })) return;
        started = true;
      }
    }
  } catch (problem) { if (!started) say(explain(problem)); }
}

async function startRadio(track) {
  const mine = ++latest;
  const context = { type: 'radio', id: songId(track), title: tr('{name} Radio', { name: track.title }), thumb: track.thumb };
  try {
    const { tracks } = await api.radio(context.id);
    if (mine !== latest) return;
    if (isCurrent(track) && player.playing ? player.follow(tracks, context) : begin(tracks, 0, context)) toast(tr('Playing songs like “{title}”', { title: track.title }));
  } catch (problem) { complain(problem); }
}

// ---- a song and its video

let turning = false; // whether the other one is being looked for

// Turns the current song into its video, or a video into the song.
async function turnOver() {
  const entry = player.queue.current;
  if (turning || !entry || entry.track.source === 'local' || isEpisode(entry.track)) return;
  const { track } = entry;
  const song = original(track);
  let other = isVideo(song) !== isVideo(track) && song;
  if (!other) {
    turning = true;
    store.tell('player');
    try {
      const found = await api.counterpart(song);
      other = found && playedAs(song, found);
      if (!other) toast(isVideo(track) ? tr('“{title}” is only there as a video', { title: track.title }) : tr("There's no video of “{title}”", { title: track.title }));
    } catch (problem) { complain(problem); }
    turning = false;
    store.tell('player');
    if (!other || player.queue.current !== entry || player.track !== track) return;
  }
  const alike = Math.abs(other.duration - track.duration) <= SOUNDS_THE_SAME;
  player.become(other, alike ? player.time().pos : 0);
}

// ---- captions of videos

function turnCaptions() {
  if (player.captions.length) store.set('captions', !store.settings.captions);
  else if (player.track) toast(byKind(player.track, tr('There are no captions for this song'), tr('There are no captions for this video'), tr('There are no captions for this episode')));
}

function captionMenu() {
  const { captions: on, captionLanguage } = store.settings;
  const shown = on && fitting(player.captions, captionLanguage);
  const choose = ({ code }) => { store.set('captionLanguage', code); store.set('captions', true); };
  return [
    { name: tr('Off'), checked: !on, run: () => store.set('captions', false) },
    ...player.captions.map((one) => ({ name: one.name, checked: one === shown, run: () => choose(one) })),
  ];
}

// ---- the queue

function queued(tracks, next) {
  const [{ title }] = tracks;
  const n = tracks.length;
  if (n === 1) return next ? tr('“{title}” will play next', { title }) : tr('“{title}” added to the queue', { title });
  if (tracks.every(isEpisode)) {
    return next ? plural(n, '{n} episode will play next', '{n} episodes will play next') : plural(n, '{n} episode added to the queue', '{n} episodes added to the queue');
  }
  return next ? plural(n, '{n} song will play next', '{n} songs will play next') : plural(n, '{n} song added to the queue', '{n} songs added to the queue');
}

// Gives whether it could be done.
function queueSongs(tracks, next = false, say = toast) {
  if (!tracks.length || !player.arrange(next ? 'addNext' : 'add', tracks)) return false;
  say(queued(tracks, next));
  return true;
}

async function queueItem(item, next, say = toast) {
  try {
    const tracks = [];
    for await (const part of songsOf(item)) tracks.push(...part);
    queueSongs(tracks, next, say);
  } catch (problem) { say(explain(problem)); }
}

// ---- the library

// Puts songs into Liked Songs and episodes on the list for later, or takes them out.
async function keep(tracks, on) {
  const songs = tracks.filter((track) => !isEpisode(track));
  if (songs.length) await likeSongs(songs, on);
  const episodes = tracks.filter(isEpisode);
  if (episodes.length) await saveEpisodes(episodes, on);
}

async function likeSongs(tracks, on) {
  try {
    await store.like(tracks, on);
    if (on) toast(tracks.length === 1 ? tr('Added to Liked Songs') : plural(tracks.length, 'Added {n} song to Liked Songs', 'Added {n} songs to Liked Songs'));
    else toast(tr('Removed from Liked Songs'), { action: tr('Undo'), run: () => store.like(tracks, true, { back: true }).catch(complain) });
  } catch (problem) { complain(problem); }
}

async function saveEpisodes(episodes, on) {
  const save = async (some, kept) => { for (const episode of some) await store.save(episode, kept); };
  try {
    await save(episodes, on);
    if (on) toast(tr('Saved for later'), { action: tr('Show'), run: () => places.go({ name: 'podcasts' }) });
    else toast(tr('Removed from saved episodes'), { action: tr('Undo'), run: () => save([...episodes].reverse(), true).catch(complain) });
  } catch (problem) { complain(problem); }
}

const isHeard = (episode) => !!store.episodes.get(episode.id)?.[2];

function markHeard(episodes, on) {
  for (const episode of episodes) {
    const length = store.episodes.get(episode.id)?.[1] || episode.duration || 0;
    if (isCurrent(episode)) player.over = on; // it goes on, but not as something that was only begun
    store.reached(episode, on ? length : 0, length, on).catch(complain);
  }
}

// What didn't get into a playlist: songs that it had already, and files, which can't be at YouTube Music.
function leftOut({ skipped, files }) {
  const said = listed([
    skipped && plural(skipped, '{n} already there', '{n} already there'), files && plural(files, "{n} music file can't be there", "{n} music files can't be there"),
  ]);
  return said && ` (${said})`;
}

async function addToPlaylist(playlist, tracks) {
  try {
    const result = await store.addTo(playlist.id, tracks);
    const into = { playlist: playlist.title };
    const added = result.added === 1 && tracks.length === 1 ? tr('Added “{title}” to {playlist}', { ...into, title: tracks[0].title })
      : plural(result.added, 'Added {n} song to {playlist}', 'Added {n} songs to {playlist}', into);
    if (result.added) toast(added + leftOut(result));
    else toast(tr('Already in {playlist}', into), { action: tr('Add anyway'), run: () => store.addTo(playlist.id, tracks, true).catch(complain) });
  } catch (problem) { complain(problem); }
}

async function newPlaylist(tracks = [], name = '') {
  const choice = hasAccount() && !(tracks.length && tracks.every((track) => track.source === 'local'));
  const answer = await askFor({
    title: tr('New playlist'), button: tr('Create'),
    fields: [
      { key: 'title', name: tr('Name'), value: name, placeholder: tr('My playlist') }, { key: 'description', name: tr('Description'), placeholder: tr('Optional'), lines: 2, max: 500 },
      choice && { key: 'there', name: tr('Keep it in YouTube Music'), on: store.settings.playlistsThere },
    ],
  });
  if (!answer) return;
  if (choice) store.set('playlistsThere', answer.there);
  try {
    const made = await store.create(answer.title, tracks, answer.description, answer.there);
    if (tracks.length) toast(tr('Made {playlist}', { playlist: made.title }) + leftOut(made), { action: tr('Open'), run: () => places.go({ name: 'playlist', id: made.id }) });
    else places.go({ name: 'playlist', id: made.id });
  } catch (problem) { complain(problem); }
}

async function editPlaylist(playlist) {
  const answer = await askFor({
    title: tr('Edit details'), button: tr('Save'),
    fields: [{ key: 'title', name: tr('Name'), value: playlist.title }, { key: 'description', name: tr('Description'), value: playlist.description, lines: 3, max: 500 }],
  });
  if (answer) store.edit(playlist.id, answer.title || playlist.title, answer.description).catch(complain);
}

// One on this computer can come back.
async function deletePlaylist(playlist) {
  const forGood = isInAccount(playlist);
  if (forGood && !await askFor({
    title: tr('Delete {playlist}?', { playlist: playlist.title }), text: tr("It's deleted in your YouTube Music account too, and can't be brought back."), button: tr('Delete'), danger: true,
  })) return;
  try {
    await store.discard(playlist.id);
    places.forget((place) => place.name === 'playlist' && place.id === playlist.id);
    toast(tr('Deleted {playlist}', { playlist: playlist.title }), forGood ? {} : { action: tr('Undo'), run: () => store.restore(playlist.id).catch(complain) });
  } catch (problem) { complain(problem); }
}

// `there`: into the account.
async function copyPlaylist(playlist, there = false) {
  toast(tr('Copying {playlist}…', { playlist: playlist.title }));
  try {
    const made = await api.copyPlaylist(playlist.id, playlist.title, there);
    await store.refresh();
    const copied = there ? plural(made.count, 'Copied {n} song to YouTube Music', 'Copied {n} songs to YouTube Music')
      : store.account ? plural(made.count, 'Copied {n} song to this computer', 'Copied {n} songs to this computer')
        : plural(made.count, 'Copied {n} song to a playlist of your own', 'Copied {n} songs to a playlist of your own');
    toast(copied + leftOut(made), { action: tr('Open'), run: () => places.go({ name: 'playlist', id: made.id }) });
  } catch (problem) { complain(problem); }
}

const isFollowed = (item) => ['artist', 'podcast'].includes(item.type); // and not only saved

async function saveItem(item, on) {
  try {
    await store.save(contextOf(item), on);
    if (on) toast(isFollowed(item) ? tr('Following {name}', { name: item.title }) : tr('Added to your library'));
    else toast(isFollowed(item) ? tr('No longer following {name}', { name: item.title }) : tr('Removed from your library'), { action: tr('Undo'), run: () => store.save(contextOf(item), true).catch(complain) });
  } catch (problem) { complain(problem); }
}

// The newest pin goes to the very top. Pins of things that are gone are dropped on the way.
function pin(item, on) {
  const others = store.settings.pins.filter((id) => id !== item.id && store.has(id));
  store.set('pins', on ? [item.id, ...others] : others);
}

// ---- going places

function open(item) {
  if (item.type === 'track' || item.type === 'radio') playItem(item);
  else places.go(['album', 'artist', 'playlist', 'podcast'].includes(item.type) ? { name: item.type, id: item.id } : { name: item.type });
}

function addressOf(item) {
  if (item.type === 'track') return `${WEB}watch?v=${item.id}`;
  if (item.type === 'artist') return `${WEB}channel/${item.id}`;
  return item.type === 'album' ? `${WEB}browse/${item.id}` : `${WEB}playlist?list=${item.id.replace(/^MPSP/, '')}`; // a podcast is a playlist too
}

function copyLink(item) {
  desk.copy(addressOf(item)).then(() => toast(tr('Link copied')), complain);
}

const isOnline = (item) => item.source !== 'local' && !item.mine && item.type !== 'liked' && item.type !== 'local' && !/^(local|local-album|mine):/.test(item.id);

// ---- menus

const LINE = 'line';

function toArtist(artists) {
  const known = (artists || []).filter((a) => a.id);
  if (!known.length) return null;
  const go = (a) => places.go(pageOf(a));
  const show = pageOf(known[0]).name === 'podcast';
  const entry = { name: show ? tr('Go to podcast') : known[0].channel ? tr('Go to channel') : tr('Go to artist'), icon: show ? 'podcast' : 'user' };
  if (known.length === 1) return { ...entry, run: () => go(known[0]) };
  return { ...entry, sub: () => known.map((a) => ({ name: a.name, icon: 'user', run: () => go(a) })) };
}

function toPlaylist(tracks) {
  return {
    name: tr('Add to playlist'), icon: 'list-plus',
    sub: () => [{ name: tr('New playlist'), icon: 'plus', run: async () => newPlaylist(await tracks()) }, LINE,
      ...store.playlists.map((p) => ({ name: p.title, icon: isInAccount(p) ? 'cloud' : 'list-music', run: async () => addToPlaylist(p, await tracks()) }))],
  };
}

function toCopy(playlist) {
  const to = (there) => ({ run: () => copyPlaylist(playlist, there) });
  if (isInAccount(playlist)) return { name: tr('Copy to this computer'), icon: 'copy', ...to(false) };
  if (playlist.mine) return hasAccount() && { name: tr('Copy to YouTube Music'), icon: 'copy', ...to(true) };
  return { name: tr('Make my own copy'), icon: 'copy', ...(hasAccount() ? { sub: () => [{ name: tr('In YouTube Music'), icon: 'cloud', ...to(true) }, { name: tr('On this computer'), icon: 'list-music', ...to(false) }] } : to(false)) };
}

// Others may not be allowed to see the listener's own playlists, so there is no link to those.
function onTheWeb(item) {
  const visit = { name: tr('Open in YouTube Music'), icon: 'external-link', run: () => desk.open(addressOf(item)).catch(complain) };
  return isOnline(item) ? [LINE, { name: tr('Copy link'), icon: 'link', run: () => copyLink(item) }, visit] : isInAccount(item) ? [LINE, visit] : [];
}

// Where one song can lead.
function aboutSong(track) {
  const talk = isEpisode(track);
  return [
    isOnline(track) && !talk && { name: tr('Start radio'), icon: 'radio', run: () => startRadio(track) },
    toArtist(track.artists),
    track.album?.id && { name: tr('Go to album'), icon: 'disc-3', run: () => places.go({ name: 'album', id: track.album.id }) },
    isCurrent(track) && isOnline(track) && !talk && { name: otherVersion(player.track).name, icon: otherVersion(player.track).picture, run: turnOver },
    isCurrent(track) && player.captions.length > 0 && { name: tr('Captions'), icon: 'captions', sub: captionMenu },
    !Places.same(places.current, { name: 'song', id: songId(track) })
      && { name: byKind(track, tr('About this song'), tr('About this video'), tr('About this episode')), icon: 'info', run: () => places.go({ name: 'song', id: songId(track) }) },
    track.source === 'local' && { name: tr('Show in Files'), icon: 'folder', run: () => desk.showFile(track.id).catch(complain) },
    ...onTheWeb(original(track)),
  ];
}

function songMenu(tracks, extra = [], queue = queueSongs) {
  const kept = tracks.every(isKept);
  const [name, picture] = keepLabel(tracks.find((track) => !isEpisode(track)) || tracks[0], kept);
  const heard = tracks.every(isHeard);
  return [
    { name: tr('Play next'), icon: 'list-start', run: () => queue(tracks, true) },
    { name: tr('Add to queue'), icon: 'list-end', run: () => queue(tracks, false) },
    LINE,
    toPlaylist(() => tracks),
    { name, icon: picture, run: () => keep(tracks, !kept) },
    tracks.every(isEpisode) && { name: heard ? tr('Mark as not played') : tr('Mark as played'), icon: heard ? 'rotate-ccw' : 'check', run: () => markHeard(tracks, !heard) },
    ...extra,
    LINE,
    ...(tracks.length === 1 ? aboutSong(tracks[0]) : []),
  ];
}

function itemMenu(item) {
  if (item.type === 'track') return songMenu([item]);
  if (item.type === 'local') return [{ name: tr('Play'), icon: 'play', run: () => playItem(item) }, LINE, ...FOLDERS];
  const all = async () => { const tracks = []; for await (const part of songsOf(item)) tracks.push(...part); return tracks; };
  const saved = store.isSaved(item.id);
  const talk = item.type === 'podcast';
  const mayBeSaved = ['album', 'artist', 'playlist', 'podcast'].includes(item.type) && isOnline(item);
  const keepIt = isFollowed(item) ? { name: saved ? tr('Unfollow') : tr('Follow'), icon: saved ? 'user-check' : 'user-plus' } : { name: saved ? tr('Remove from your library') : tr('Save to your library'), icon: 'bookmark' };
  const pinned = store.settings.pins.includes(item.id);
  return [
    { name: tr('Play'), icon: 'play', run: () => playItem(item, { shuffle: false }) },
    !talk && { name: tr('Shuffle'), icon: 'shuffle', run: () => playItem(item, { shuffle: true }) },
    { name: tr('Play next'), icon: 'list-start', run: () => queueItem(item, true) },
    { name: tr('Add to queue'), icon: 'list-end', run: () => queueItem(item, false) },
    LINE,
    !isFollowed(item) && toPlaylist(all),
    mayBeSaved && { ...keepIt, run: () => saveItem(item, !saved) },
    store.has(item.id) && { name: pinned ? tr('Unpin') : tr('Pin to the top'), icon: pinned ? 'pin-off' : 'pin', run: () => pin(item, !pinned) },
    item.type === 'playlist' && toCopy(item),
    (item.type === 'album' || talk) && toArtist(item.artists),
    item.mine && { name: tr('Edit details'), icon: 'pencil', run: () => editPlaylist(item) },
    item.mine && { name: tr('Delete'), icon: 'trash-2', danger: true, run: () => deletePlaylist(item) },
    ...onTheWeb(item),
  ];
}
