// Somebody else who listens along: the player and the party of the app, over a loudspeaker that only counts.

class Loudspeaker {
  constructor() { this.speed = 1; this.place = 0; this.since = null; this.length = 0; }
  get at() { return this.since === null ? this.place : Math.min(this.length, this.place + (Date.now() - this.since) / 1000 * this.speed); }
  move(to, runs = this.since !== null) { this.place = to; this.since = runs ? Date.now() : null; }
  load(track, { start, play }) { this.id = track.id; this.length = track.duration; this.move(start, false); if (play) this.play(); }
  play() { const { id } = this; setTimeout(() => { if (this.id === id && this.since === null) { this.move(this.place, true); this.on('playing', null, id); } }, 50); }
  pause() { this.move(this.at, false); }
  stop() { this.id = null; this.move(0, false); }
  seek(to) { this.move(to); }
  setSpeed(speed) { this.move(this.at); this.speed = speed; }
  time() { return { pos: this.at, dur: this.length }; }
  look() { if (this.since !== null && this.at >= this.length) { this.move(this.length, false); this.on('ended', null, this.id); } }
  waiting() { return false; }
  nudge() {} setVolume() {} fade() {} hold() {} follow() {}
}

const tell = async (...wish) => JSON.parse(await webkit.messageHandlers.wire.postMessage(JSON.stringify(wish)));
const catalogue = new Map(SONGS.map((song) => [song.id, song]));
const engine = new Loudspeaker();
const player = new Player({
  engines: { yt: engine }, queue: new Queue(),
  api: { alternatives: async () => [], radio: async () => ({ tracks: [] }), episodesAfter: async () => [], leftAt: () => 0, reached() {}, recordPlay() {}, began() {}, heard() {} },
  notify: (text) => friend.told.push(text),
});
const party = new Party({
  player, find: async (ids) => ids.map((id) => catalogue.get(id)).filter(Boolean), notify: (text) => friend.told.push(text),
  wire: {
    open: ({ server, room, will }) => tell('open', server || PARTY_SERVICE, room, will), close: () => tell('close'),
    send: ({ server, room }, text) => tell('say', server || PARTY_SERVICE, room, text),
  },
});
player.autoplay = false;
player.onChange = () => party.check();
setInterval(() => { engine.look(); player.tick(); party.tick(); }, 250);

window.friend = {
  player, party, told: [], problems: [],
  hears({ on, text }) { if (text === undefined) party.connected(on); else party.hear(text); },
  get names() { return party.people.map((person) => person.name); },
  get next() { return player.queue.upcoming.map((entry) => entry.track.title); },
};
addEventListener('error', (event) => friend.problems.push(event.message));
addEventListener('unhandledrejection', (event) => friend.problems.push(String(event.reason)));
