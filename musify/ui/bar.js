// SPDX-License-Identifier: MIT
// The bar along the bottom: what is playing, the buttons, and where the song is.

const THUMB = 12; // pixels, as in style.css

// The line is filled from the `middle` to where the thumb is.
function slider(name, { middle = 0, ...more }) {
  const input = h('input.slider', { type: 'range', min: 0, step: 'any', aria: { label: name }, ...more });
  const share = (value) => ((value - input.min) / (input.max - input.min || 1)) * 100;
  const paint = () => ['--from', '--fill'].forEach((end, i) => input.style.setProperty(end, `${share([Math.min, Math.max][i](middle, input.value))}%`));
  input.addEventListener('input', paint);
  input.show = (value, max = input.max) => {
    if (input.held) return;
    input.max = max;
    input.value = value;
    paint();
  };
  input.addEventListener('pointerdown', () => { input.held = true; });
  for (const kind of ['pointerup', 'pointercancel', 'change', 'blur']) input.addEventListener(kind, () => { setTimeout(() => { input.held = false; }); });
  return input;
}

// Where the song is: a line between two times.
function seekBar() {
  const elapsed = h('span.elapsed');
  const total = h('span.total');
  const input = slider(tr('Position in the song'), { onchange: () => player.seek(Number(input.value)), oninput: () => { elapsed.textContent = clock(input.value); } });
  // The arrows move by five seconds instead of a hair's breadth.
  input.addEventListener('keydown', (event) => {
    const step = { ArrowLeft: -5, ArrowDown: -5, ArrowRight: 5, ArrowUp: 5, PageUp: 30, PageDown: -30 }[event.key];
    if (!step || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    event.stopPropagation();
    player.seek(player.time().pos + step);
  });
  // Where the mouse is, the line says which time that would be.
  const there = h('span.there', { hidden: true });
  input.addEventListener('pointermove', (event) => {
    const { dur } = player.time();
    const box = input.getBoundingClientRect();
    const share = Math.max(0, Math.min(1, (event.clientX - box.left - THUMB / 2) / (box.width - THUMB)));
    there.hidden = !dur;
    there.textContent = clock(share * dur);
    there.style.left = `${Math.max(30, Math.min(box.width - 30, event.clientX - box.left))}px`;
  });
  input.addEventListener('pointerleave', () => { there.hidden = true; });
  const refresh = () => {
    const { pos, dur } = player.time();
    input.disabled = !player.track;
    input.show(pos, dur || 1);
    input.setAttribute('aria-valuetext', tr('{time} of {length}', { time: clock(pos), length: clock(dur) }));
    if (!input.held) elapsed.textContent = player.track ? clock(pos) : '';
    total.textContent = player.track ? clock(dur) : '';
  };
  store.addEventListener('time', refresh);
  store.addEventListener('player', refresh);
  return h('div.seek', { dir: 'ltr' }, elapsed, h('div.along', input, there), total);
}

const setShuffle = (on) => player.arrange('setShuffle', on);
const setRepeat = (repeat) => player.arrange('setRepeat', repeat);

// ---- moving inside a song or an episode

const later = (by) => player.seek(player.time().pos + by);
const FAR_IN = 60; // seconds

// To the song before, or first to the beginning of this one. In the middle of an episode that may have been a mistake.
function goBack() {
  const { track } = player;
  const { pos } = player.time();
  player.previous();
  if (!isEpisode(track) || player.track !== track || pos < FAR_IN) return;
  toast(tr('Back at the beginning'), { action: tr('Undo'), run: () => { if (player.track === track) player.seek(pos); } });
}

function jumpButton(name, picture, seconds) {
  const button = iconButton(name, picture, () => later(seconds), { size: 25 });
  button.classList.add('jump');
  button.append(h('b', { aria: { hidden: true } }, number(Math.abs(seconds))));
  return button;
}

// Songs have shuffle and repeat at the sides. For episodes there are small jumps next to the play button instead.
// Music runs from left to right in every language, and so do its buttons.
function transport() {
  const shuffle = iconButton(tr('Shuffle'), 'shuffle', () => setShuffle(!player.queue.shuffle), { size: 19 });
  const previous = iconButton(tr('Previous'), 'skip-back', goBack);
  const back = jumpButton(backBy(BACK), 'rotate-ccw', -BACK);
  const play = iconButton(tr('Play'), 'play', () => player.toggle(), { size: 22 });
  const ahead = jumpButton(aheadBy(AHEAD), 'rotate-cw', AHEAD);
  const next = iconButton(tr('Next'), 'skip-forward', () => player.next());
  const repeat = iconButton('', 'repeat', () => setRepeat(REPEAT[player.queue.repeat][2]), { size: 19 });
  play.classList.add('toggle');
  previous.classList.add('solid');
  next.classList.add('solid');
  for (const button of [shuffle, repeat]) button.classList.add('aside');
  const element = h('div.transport', { dir: 'ltr' }, shuffle, previous, back, play, ahead, next, repeat);
  const refresh = () => {
    const nothing = !player.track;
    const talk = isEpisode(player.track);
    element.classList.toggle('talk', talk);
    shuffle.hidden = repeat.hidden = talk;
    back.hidden = ahead.hidden = !talk;
    redraw(play, player.playing ? tr('Pause') : tr('Play'), player.playing ? 'pause' : 'play', 22);
    play.classList.toggle('waiting', player.status === 'loading');
    play.disabled = previous.disabled = nothing;
    next.disabled = nothing || !player.canSkip;
    shuffle.setAttribute('aria-pressed', player.queue.shuffle);
    repeat.setAttribute('aria-pressed', player.queue.repeat !== 'off');
    redraw(repeat, ...REPEAT[player.queue.repeat].slice(0, 2), 19);
  };
  store.addEventListener('player', refresh);
  refresh();
  return element;
}

function volumeControl() {
  const mute = iconButton(tr('Mute'), 'volume-2', () => player.toggleMute());
  const input = slider(tr('Volume'), { max: 100, oninput: () => player.setVolume(input.value / 100) });
  const refresh = () => {
    const volume = player.muted ? 0 : player.volume;
    mute.disabled = input.disabled = !player.knowsVolume;
    input.show(volume * 100);
    redraw(mute, player.muted ? tr('Unmute') : tr('Mute'), volume === 0 ? 'volume-x' : volume < 0.5 ? 'volume-1' : 'volume-2');
  };
  store.addEventListener('player', refresh);
  refresh();
  const box = h('div.volume', mute, input);
  box.addEventListener('wheel', (event) => { event.preventDefault(); player.setVolume(player.volume - Math.sign(event.deltaY) * 0.05); });
  return box;
}

const SLEEP = [15, 30, 45, 60, 90];

function sleepIn(when) {
  player.sleepIn(when);
  if (when === null) toast(tr('Sleep timer turned off'));
  else if (when !== 'track') toast(tr('Musify will pause {when}', { when: inMinutes(when) }));
  else toast(isEpisode(player.track) ? tr('Musify will stop after this episode') : tr('Musify will stop after this song'));
}

const sleepMenu = () => [
  ...SLEEP.map((minutes) => ({ name: capital(inMinutes(minutes)), icon: 'clock', run: () => sleepIn(minutes) })),
  isEpisode(player.track) ? { name: tr('When this episode ends'), icon: 'podcast', run: () => sleepIn('track') } : { name: tr('When this song ends'), icon: 'music', run: () => sleepIn('track') },
  LINE,
  player.sleep && { name: tr('Turn the timer off'), icon: 'x', run: () => sleepIn(null) },
];

// In a narrow window most buttons of the bar make way for this menu.
function barMenu() {
  const { track, queue } = player;
  const kept = isKept(track);
  const [name, picture] = keepLabel(track, kept);
  const talk = isEpisode(track);
  const once = (name, repeat) => ({ name, checked: queue.repeat === repeat, run: () => setRepeat(repeat) });
  return [
    { name: tr('Up next'), icon: 'list-music', run: () => now.toggle('queue') },
    !talk && { name: tr('Lyrics'), icon: 'mic-vocal', run: () => now.toggle('lyrics') },
    { name: tr('Sound'), icon: 'sliders-vertical', run: () => now.toggle('sound') },
    ...(talk ? [{ name: tr('Previous'), icon: 'skip-back', run: goBack }, { name: tr('Next'), icon: 'skip-forward', run: () => player.next() }] : [
      { name: tr('Shuffle'), icon: 'shuffle', checked: queue.shuffle, run: () => setShuffle(!queue.shuffle) },
      { name: tr('Repeat'), icon: 'repeat', sub: () => [once(tr('Off'), 'off'), once(tr('All songs'), 'all'), once(tr('One song'), 'one')] }]),
    LINE,
    { name, icon: picture, run: () => keep([track], !kept) },
    toPlaylist(() => [track]),
    ...aboutSong(track),
    LINE,
    { name: tr('Sleep timer'), icon: 'moon', sub: sleepMenu },
    { name: tr('Play on a TV…'), icon: 'cast', run: () => playOn() },
    { name: tr('Listen together…'), icon: 'users', run: listenTogether },
    { name: large.shown ? tr('Close the large view') : tr('Large view'), icon: large.shown ? 'minimize-2' : 'maximize-2', run: () => large.toggle() },
    { name: large.full ? tr('Leave full screen') : tr('Full screen'), icon: large.full ? 'minimize' : 'maximize', run: () => desk.fullScreen(!large.full) },
  ];
}

// The title and the artists of the song that is playing, each leading to their page.
function songWords() {
  const title = h('button.link.title', {
    type: 'button',
    onclick: () => {
      const { track, context } = player;
      if (isEpisode(track)) places.go({ name: 'song', id: songId(track) });
      else if (track.album?.id) places.go({ name: 'album', id: track.album.id });
      else if (context && context.type !== 'radio') open(context);
    },
  });
  const artists = h('div.under', { dir: null });
  let shown = null;
  const refresh = () => {
    const { track } = player;
    if (track === shown) return;
    shown = track;
    refill(title, track?.title);
    refill(artists, track && people(track.artists));
  };
  store.addEventListener('player', refresh);
  refresh();
  return h('div.lines', title, artists);
}

const songDots = () => {
  const says = () => (isEpisode(player.track) ? tr('More options for this episode') : tr('More options for this song'));
  const dots = iconButton(says(), 'ellipsis', () => openMenu(songMenu([player.track]), dots), { aria: { haspopup: 'menu' } });
  store.addEventListener('player', () => redraw(dots, says(), 'ellipsis'));
  return dots;
};

function buildBar() {
  const picture = h('div.bar-cover', { title: tr('Large view'), aria: { hidden: true }, onclick: () => large.toggle() });
  const like = heart(() => player.track, { size: 20 });
  const dots = songDots();
  const song = h('div.bar-song', picture, songWords(), like, dots);
  withMenu(song, () => (player.track ? songMenu([player.track]) : []));

  const lyrics = iconButton(tr('Lyrics'), 'mic-vocal', () => now.toggle('lyrics'));
  const upNext = iconButton(tr('Up next'), 'list-music', () => now.toggle('queue'));
  const moon = iconButton(tr('Sleep timer'), 'moon', () => openMenu(sleepMenu(), moon), { aria: { haspopup: 'menu' } });
  const panel = iconButton(tr('Now playing panel'), 'panel-right', () => { if (large.shown) { large.toggle(false); now.show(true); } else now.show(!now.shown); });
  const larger = iconButton(tr('Large view'), 'maximize-2', () => large.toggle(), { size: 18 });
  const more = iconButton(tr('More options'), 'ellipsis', () => openMenu(barMenu(), more), { aria: { haspopup: 'menu' } });
  panel.classList.add('to-panel');
  more.classList.add('more');

  let shown = null;
  const refresh = () => {
    const { track } = player;
    song.classList.toggle('nothing', !track);
    if (track && (track.thumb !== shown?.thumb || track.id !== shown?.id)) refill(picture, cover(track, 56), icon('maximize-2', 18));
    shown = track;
    like.refresh();
    dots.hidden = now.inView; // the panel has them
    const pressed = [[lyrics, now.isAt('lyrics')], [upNext, now.isAt('queue')], [moon, !!player.sleep], [panel, now.inView && !large.shown], [larger, large.shown]];
    for (const [button, on] of pressed) button.setAttribute('aria-pressed', on);
    redraw(lyrics, ...(isEpisode(track) ? [tr('About this episode'), 'info'] : [tr('Lyrics'), 'mic-vocal']));
    for (const button of [lyrics, upNext, panel, larger, more]) button.disabled = !track;
  };
  for (const news of ['player', 'liked', 'panel']) store.addEventListener(news, refresh);
  refresh();
  return h('footer', { id: 'bar', aria: { label: tr('Player') } }, song, h('div.bar-middle', transport(), seekBar()),
    h('div.bar-side', partyButton(), lyrics, upNext, moon, castButton(), volumeControl(), panel, larger, more));
}
