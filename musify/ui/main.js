// SPDX-License-Identifier: MIT
// Puts the interface together: the player and what listens to it, the keyboard, and the window
// around the page, which sends messages to `window.musify`.

const { startup } = HANDED;
const store = new Store(startup);

const filePlayer = (name) => new NativeEngine({ send: (...command) => { desk.native(name, ...command).catch(complain); } });

const player = new Player({
  engines: {
    yt: new YouTubeEngine({ open: stage.open }), files: filePlayer('files'), spare: filePlayer('spare'),
    screen: new ScreenEngine({ send: (command, values = {}) => { desk.tellTv(command, values).catch(complain); } }),
  },
  queue: new Queue(),
  api: {
    radio: (id) => api.radio(id),
    alternatives: (track) => api.alternatives(track),
    recordPlay: (track, context) => { api.recordPlay(original(track), context).catch(() => {}); if (context) store.playedFrom(context.id); },
    began: (track) => { api.began(original(track)).catch(() => {}); },
    heard: (track, since) => { api.heard(original(track), since).catch(() => {}); },
    leftAt: (episode) => store.leftAt(episode),
    reached: (...far) => { store.reached(...far).catch(() => {}); },
    episodesAfter: (episode) => api.episodesAfter(episode),
    onSameComputer: (id, others) => api.onSameComputer(id, others),
  },
  notify: (text) => { toast(text); phones.say(text); },
});

// ---- listening together

const party = new Party({
  player, find: (ids) => api.songs(ids), notify: (text, about) => { tellAboutParty(text, about); if (about !== 'people') phones.say(text); },
  wire: {
    open: ({ server, room, will }) => { desk.joinRoom(server || PARTY_SERVICE, room, will).catch((problem) => party.end(explain(problem))); },
    close: () => { desk.leaveRoom(); },
    again: () => { desk.rejoinRoom(); },
    send: ({ server, room }, text) => api.tellParty(server || PARTY_SERVICE, room, text),
  },
});
party.onChange = () => { store.tell('party'); tellSoon(); };

// ---- on a TV

const casting = new Casting({
  player, known: startup.tvs, keep: (tvs) => { api.saveTvs(tvs).catch(complain); }, notify: (text) => { toast(text); phones.say(text); },
  api: { link: (code) => api.linkTv(code), ready: (tvs) => api.readyTvs(tvs), find: () => api.findTvs(), wake: (devices) => api.wakeTv(devices) },
  wire: { open: (tv) => { desk.openTv(tv).catch(complain); }, close: () => { desk.closeTv().catch(complain); } },
});
casting.onChange = () => { store.tell('casting'); tellSoon(); };

// ---- telling everyone what the player does

const TICK = 250; // milliseconds
const KEEP_POSITION_EVERY = 10000;
const SETTLED_AFTER = 1200;

// The window shows it in the title, the desktop's media controls and notifications. The last lines are for playing every
// song equally loud, and for going on with a party when this page has to be loaded again.
let telling = 0;
const tellSoon = () => { telling ||= setTimeout(tellWindow, 30); };
function tellWindow() {
  telling = 0;
  phones.tell();
  const { track, status, queue } = player;
  const { pos, dur } = player.time();
  const next = queue.following?.track;
  desk.state({
    track: track && { ...original(track), duration: dur || track.duration }, status, pos, speed: player.speed,
    canNext: player.canSkip, canPrevious: !!track,
    shuffle: queue.shuffle, repeat: queue.repeat, volume: player.muted ? 0 : player.volume, liked: !!track && isKept(track),
    loudness: player.loudness, advert: !!player.engine?.advert, fading: player.fading, overlap: player.overlap,
    following: next?.source === 'local' ? next.id : null, party: party.save(),
  });
}

// The queue is written when it changed, or for the last time, and otherwise only the place in the song.
let kept = '';
let keeping = 0;
async function keepSession({ last = false } = {}) {
  clearTimeout(keeping);
  const session = player.save();
  const text = JSON.stringify([session.queue, session.context]);
  store.set('volume', player.ownSound.volume);
  store.set('muted', player.ownSound.muted);
  store.set('talkSpeed', player.speeds.talk);
  if (text === kept && !last) await api.savePosition(session.position);
  else { kept = text; await api.saveSession(session); }
}

player.onChange = () => {
  stage.lay();
  store.tell('player');
  party.check();
  tellSoon();
  clearTimeout(keeping);
  keeping = setTimeout(keepSession, SETTLED_AFTER);
};

let ticks = 0;
setInterval(() => {
  store.tell('time');
  if (++ticks % 2) player.tick();
  party.tick();
  phones.tell();
  if (player.status === 'playing' && !player.aside && ticks % (KEEP_POSITION_EVERY / TICK) === 0) api.savePosition(Math.floor(player.time().pos));
}, TICK);

// ---- when YouTube's player hangs, only a new web process brings it back

const REVIVE_AT_MOST_EVERY = 120000;

player.revive = () => {
  if (Date.now() - (HANDED.revivedAt || 0) < REVIVE_AT_MOST_EVERY) return false;
  desk.revive(player.save());
  return true;
};

// ---- settings

const applySetting = {
  autoplay: (on) => { player.autoplay = on; player.changed(); },
  accent: (name) => { document.documentElement.dataset.accent = name; },
  region: () => pages.startOver(),
  sound: ({ fade }) => { if (fade !== player.blend) { player.blend = fade; player.changed(); } },
  captions: () => player.engines.yt.setCaptions(store.settings.captions ? store.settings.captionLanguage : null),
  captionLanguage: () => applySetting.captions(),
};

store.addEventListener('setting', ({ detail: key }) => applySetting[key]?.(store.settings[key]));

// ---- the keyboard

const louder = (by) => player.setVolume(player.volume + by);
const forSongs = (act) => () => { if (!isEpisode(player.track)) act(); };

const KEYS = {
  ' ': () => player.toggle(), m: () => player.toggleMute(), s: forSongs(() => setShuffle(!player.queue.shuffle)),
  r: forSongs(() => setRepeat(REPEAT[player.queue.repeat][2])), n: () => large.toggle(), q: () => now.toggle('queue'), y: () => now.toggle('lyrics'), e: () => now.toggle('sound'), v: turnOver, c: turnCaptions, t: listenTogether, p: () => playOn(),
  l: () => { if (player.track) keep([player.track], !isKept(player.track)); }, '/': () => desk.focusSearch(),
};
const KEYS_WITH_CTRL = { ArrowRight: () => player.next(), ArrowLeft: goBack, ArrowUp: () => louder(0.05), ArrowDown: () => louder(-0.05) };
const KEYS_WITH_SHIFT = { ArrowRight: () => later(10), ArrowLeft: () => later(-10) };

document.addEventListener('keydown', (event) => {
  const { target } = event;
  if (event.altKey || event.metaKey || target.closest?.('input:not([type=range]), textarea, dialog, .menu')) return;
  if (event.key === 'Escape' && large.shown) { if (large.full) desk.fullScreen(false); else large.toggle(false); return; }
  // Space presses the button that the keyboard is on, and otherwise means play and pause.
  if (event.key === ' ' && target.closest?.('button, [role=button]')?.matches(':focus-visible')) return;
  const keys = event.ctrlKey ? KEYS_WITH_CTRL : event.shiftKey ? KEYS_WITH_SHIFT : KEYS;
  const act = keys[event.key.length === 1 ? event.key.toLowerCase() : event.key];
  if (!act) return;
  event.preventDefault();
  if (!event.repeat || event.ctrlKey || event.shiftKey) act();
});

// ---- messages from the window

const COMMANDS = {
  next: () => player.next(), previous: goBack, toggle: () => player.toggle(), play: () => player.play(), pause: () => player.pause(),
  seek: (seconds) => player.seek(seconds), volume: (volume) => player.setVolume(volume), shuffle: setShuffle, repeat: setRepeat,
  speed: (speed) => player.setSpeed(speed),
};

const DESKTOP_ACCENT = ['--desktop-accent', '--desktop-accent-high', '--desktop-on-accent'];

// Phones that are used as a remote.
const phones = new Phones({
  player, run: COMMANDS, isKept, keep: (track, on) => keep([track], on), describe: underOnPhone,
  library: libraryForPhones, find: findForPhones, inside: insideForPhones, play: playItem, add: (item, say) => queueItem(item, false, say),
  note: () => playerNews()?.text,
  looks: () => {
    const { dataset: { theme, accent }, style } = document.documentElement;
    return { theme, accent, desktop: DESKTOP_ACCENT.map((name) => style.getPropertyValue(name)), song: ambience.colour };
  },
  send: (message, phone = null) => { desk.tellPhones(JSON.stringify(message), phone); },
});

let reader = store.account?.id; // for whom the pages were made

const HEARD = {
  theme({ theme, desktop }) {
    const { dataset, style } = document.documentElement;
    dataset.theme = theme;
    DESKTOP_ACCENT.forEach((name, i) => style.setProperty(name, desktop[i]));
    store.tell('theme');
  },
  advert({ on }) { player.engines.yt.advert = on; if (on || player.maybeAdvert) player.changed(); },
  native({ player: name, kind, data, id }) { player.engines[name].hear(kind, data, id); },
  command({ name, value }) { COMMANDS[name]?.(value); },
  go({ place }) { places.go(place); },
  back() { if (large.shown) large.toggle(false); else places.back(); },
  forward() { places.forward(); },
  fullScreen({ on }) { large.fill(on); },
  search({ text, now: at }) {
    if (large.shown) large.toggle(false);
    if (places.current?.name !== 'search') places.go({ name: 'search', id: text, now: at });
    else pages.current.search?.(text, at);
  },
  leaveSearch() { if (places.current?.name === 'search') { if (places.canBack) places.back(); else places.go({ name: 'home' }); } },
  results() { document.querySelector('#main .top-result, #main .row, #main .card, #main .chip button')?.focus(); },
  setting({ key, value }) { store.settings[key] = value; store.tell('setting', key); },
  library() { store.reload().then(() => pages.startOver(), complain); }, // it changed from outside: a backup, or the history cleared
  synced() { store.reload().catch(complain); }, // the same, but only a little: something came from the listener's account
  account({ account }) {
    player.engines.yt.renew();
    store.account = account;
    store.tell('account');
    if (account?.id === reader) return;
    reader = account?.id;
    HEARD.library(); // YouTube Music has other pages for them
  },
  newPlaylist() { if (large.shown) large.toggle(false); newPlaylist(); },
  sound() { now.toggle('sound', true); },
  together() { listenTogether(); },
  party({ on, text }) { if (text === undefined) party.connected(on); else party.hear(text); },
  tv(news) { casting.hear(news); },
  nearby({ tvs }) { casting.meet(tvs); },
  remote() { phoneRemote(); },
  phone(news) { phones.hear(news); if (news.on !== undefined) store.tell('phones'); },
  network() { store.tell('phones'); }, // this computer may have another address now
  online() { askAgain(document); },
  leaveQuestion() { leaveQuestion(); },
  files({ tracks }) { begin(tracks, 0, null); },
  scanning({ songs, read }) { store.tell('scanning', { songs, read }); },
  scanned({ away }) { store.setAway(away); store.tell('files'); },
  away({ away }) { store.setAway(away); },
  connected({ song }) { player.found(song); },
  lyrics({ song }) { store.tell('lyrics', song); }, // others were chosen for this song
  translator({ done, total }) { store.tell('translator', done / total); },
  toast({ text, account }) { toast(text, account ? { action: tr('Connect again'), run: () => desk.accounts(account === 'music') } : {}); },
  async import({ type, begun, ...news }) {
    const state = { link: importing.state?.link, ...news };
    const { link, playlist, problem, missing } = state;
    if (playlist) await store.refresh(); // the library shows it before anybody is told
    importing.state = state;
    store.tell('import');
    if (begun) HEARD.go({ place: { name: 'import', id: link || undefined } });
    const { name, id } = places.current;
    if (name === 'import' && (!id || id === link) && !large.shown) { // the page itself tells how it is going
      if (playlist && id && !missing.length) places.replace({ name: 'playlist', id: playlist.id });
    } else if (playlist) toast(tr('“{title}” is here, with {songs}', { title: playlist.title, songs: count(playlist.count, 'song') }), { action: tr('Open'), run: () => HEARD.go({ place: { name: 'playlist', id: playlist.id } }) });
    else if (problem) toast(problem);
  },
  save() { player.keepPlace(); store.saveNow(); keepSession({ last: true }).finally(() => desk.saved()); },
};

window.musify = (message) => HEARD[message.type]?.(message);

// ---- the page

followTheDesktop();
HEARD.theme(HANDED);
applySetting.accent(store.settings.accent);
applySetting.captions();
const { volume, muted, autoplay, sound, talkSpeed } = store.settings;
Object.assign(player, { volume, muted, autoplay, blend: sound.fade });
player.speeds.talk = talkSpeed;
player.applyVolume();

document.body.append(
  buildSidebar(), pages.main, now.build(), buildBar(), now.floating, large.build(), stage.element,
  h('div', { id: 'toasts', role: 'status' }),
);
addEventListener('resize', () => { stage.lay(); store.tell('panel'); });
for (const news of ['panel', 'stage']) store.addEventListener(news, makeRoom);
store.addEventListener('away', () => { if (!store.away.length) player.reachable(); });
addEventListener('contextmenu', (event) => { if (!event.target.closest('input:not([type=range]), textarea')) event.preventDefault(); });

player.restore(startup.session && { ...startup.session, context: asNow(startup.session.context) });
places.go(HANDED.place || { name: 'home' });
if (HANDED.tv) casting.resume(HANDED.tv, HANDED.resume);
else if (HANDED.resume && HANDED.party?.role !== 'guest') player.play();
if (HANDED.party) party.resume(HANDED.party);
for (const phone of HANDED.phones) HEARD.phone({ phone, on: true });
setTimeout(() => desk.lookForMusic().catch(complain), 5000);
document.documentElement.dataset.ready = 'yes';
desk.ready();
