// SPDX-License-Identifier: MIT
// The tab "Sound": the equaliser, and what else changes how the music plays. amplifier.py carries it out, except for
// the speed and the way from one song to the next, which belong to the player.

const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
const FADES = [0, 2, 4, 6, 8, 10, 12]; // seconds
const LEVELS = { quiet: tr('Quiet'), normal: tr('Normal'), loud: tr('Loud') }; // how loud every song can be
const ORIGINAL = { preset: 'flat', stereo: 100, voice: 100, balance: 0 }; // the music as it was made
const NEAR = 8; // so close to the middle, a slider goes there by itself
const COMPUTER = tr('Same as the computer');
const LAST_OF_GROUP = ['flat', 'voices', 'headphones', 'rock']; // in the menu with the curves

const share = (percent) => number(percent / 100, { style: 'percent' });
const speedName = (speed) => (speed === 1 ? tr('Normal') : `${number(speed)}×`);
const fadeName = (seconds) => (seconds ? inSeconds(seconds) : tr('Off'));
const stereoName = (percent) => ({ 0: tr('Mono'), 100: tr('Normal') }[percent] || share(percent));
const voiceName = (percent) => ({ 0: tr('Off'), 100: tr('Normal') }[percent] || share(percent));
const balanceName = (percent) => ({ '-100': tr('Left only'), 0: tr('Center'), 100: tr('Right only') }[percent]
  || (percent < 0 ? tr('Left {n}', { n: number(-percent) }) : tr('Right {n}', { n: number(percent) })));

const setSound = (change, dragged = false) => store.set('sound', { ...store.settings.sound, ...change }, { dragged });

let outputs = []; // what music can play on, when it was last looked at
async function findOutputs() { outputs = await api.outputs().catch(() => []); }

function outputName(id) {
  return id ? outputs.find((output) => output.id === id)?.name || tr('Not connected') : COMPUTER;
}

// Lines with a name on the left. This one has what is chosen on the right, and opens a menu with the choices.
function choiceLine(name, choices) {
  const chosen = h('span.chosen', { dir: 'auto' });
  const line = h('button.tune', { type: 'button', aria: { haspopup: 'menu' }, onclick: async () => openMenu(await choices(), line, { end: true }) }, h('span', name), chosen, icon('chevron-down', 16));
  line.show = (words) => { chosen.textContent = words; line.setAttribute('aria-label', `${name}: ${words}`); };
  return line;
}

// This one has a slider. There is always room for the longest words that it can say, so that it keeps its size while it is held.
function sliderLine(name, words, change, more) {
  const { min = 0, max } = more;
  const longest = Array.from({ length: (max - min) / 5 + 1 }, (_, i) => words(min + 5 * i)).reduce((a, b) => (b.length > a.length ? b : a));
  const says = h('output', { data: { longest } });
  const input = slider(name, { step: 5, ...more, oninput: () => {
    if (Math.abs(input.value - more.middle) <= NEAR) input.value = more.middle;
    change(Number(input.value));
  } });
  const line = h('div.tune', h('span', name), input, says);
  line.show = (value) => { input.show(value); says.textContent = words(value); input.setAttribute('aria-valuetext', words(value)); };
  return line;
}

class Tuning {
  constructor() {
    this.tools = iconButton(tr('Back to the original sound'), 'rotate-ccw', () => this.undo(), { size: 18 });
    this.curve = choiceLine(tr('Equalizer'), () => this.curves());
    this.equaliser = new Equaliser((band, level) => setSound(retuned(store.settings.sound, band, level), true));
    this.stereo = sliderLine(tr('Stereo'), stereoName, (stereo) => setSound({ stereo }, true), { max: 200, middle: 100 });
    this.voice = sliderLine(tr('Vocals'), voiceName, (voice) => setSound({ voice }, true), { max: 100 });
    this.balance = sliderLine(tr('Balance'), balanceName, (balance) => setSound({ balance }, true), { min: -100, max: 100, middle: 0, dir: 'ltr' }); // left is left
    this.levelling = choiceLine(tr('Same loudness for every song'), () => {
      const { levelling, level } = store.settings.sound;
      return [{ name: tr('Off'), checked: !levelling, run: () => setSound({ levelling: false }) },
        ...Object.entries(LEVELS).map(([key, name]) => ({ name, checked: levelling && level === key, run: () => setSound({ levelling: true, level: key }) }))];
    });
    this.speed = choiceLine(tr('Speed'), () => SPEEDS.map((speed) => ({ name: speedName(speed), checked: speed === player.speed, run: () => player.setSpeed(speed) })));
    this.fade = choiceLine(tr('Fade between songs'), () => FADES.map((fade) => ({ name: fadeName(fade), checked: fade === store.settings.sound.fade, run: () => setSound({ fade }) })));
    this.except = h('p.quiet-text', tr('Songs of the same album follow each other as they were recorded.'));
    this.output = choiceLine(tr('Play on'), () => this.places());
    this.element = h('div.sound.scroll', this.curve, this.equaliser.element, h('div.tunes', this.stereo, this.voice, this.balance),
      h('div.tunes', this.levelling, this.speed, this.fade, this.except, this.output));
    store.addEventListener('setting', ({ detail: key }) => { if (key === 'sound') this.refresh(); });
    store.addEventListener('player', () => this.refreshSpeed());
    this.refresh();
  }

  refresh() {
    const { sound } = store.settings;
    this.curve.show(tunedAs(sound));
    this.equaliser.show(levelsOf(sound));
    this.stereo.show(sound.stereo);
    this.voice.show(sound.voice);
    this.balance.show(sound.balance);
    this.levelling.show(sound.levelling ? LEVELS[sound.level] : tr('Off'));
    this.fade.show(fadeName(sound.fade));
    this.except.hidden = !sound.fade;
    this.output.show(outputName(sound.output));
    this.refreshSpeed();
  }

  refreshSpeed() {
    this.speed.show(speedName(player.speed));
    this.tools.hidden = player.speed === 1 && Object.entries(ORIGINAL).every(([key, value]) => store.settings.sound[key] === value);
  }

  // It came into view. What was plugged in or out since then changes the name of the output.
  async shown() {
    if (!store.settings.sound.output) return;
    await findOutputs();
    this.refresh();
  }

  curves() {
    const { preset, own } = store.settings.sound;
    const all = own.some(Boolean) ? [...PRESETS, OWN] : PRESETS;
    return all.flatMap(({ key, name }) => [{ name, checked: key === preset, run: () => setSound({ preset: key }) }, LAST_OF_GROUP.includes(key) && LINE]);
  }

  async places() {
    await findOutputs();
    const { output } = store.settings.sound;
    return [{ id: '', name: COMPUTER }, ...outputs].map(({ id, name }) => ({ name, checked: id === output, run: () => setSound({ output: id }) }));
  }

  undo() {
    const { sound: { preset, stereo, voice, balance } } = store.settings, { speed } = player;
    setSound(ORIGINAL);
    player.setSpeed(1);
    toast(tr('Back to the original sound'), { action: tr('Undo'), run: () => { setSound({ preset, stereo, voice, balance }); player.setSpeed(speed); } });
  }
}
