// SPDX-License-Identifier: MIT
// What the listener owns, as the interface sees it. A change shows at once, is saved behind the
// scenes, and is announced as 'liked', 'library', 'episodes', 'account', 'away' or 'setting'. 'playlist' (with its id) says that
// a change to one came to nothing.
// The player's news passes through here too, as 'player' and 'time'.

const SAVE_EVERY = 120; // milliseconds, while something is dragged

class Store extends EventTarget {
  constructor({ settings, liked, playlists, saved, searches, episodes, account, away = [], moods = [] }) {
    super();
    this.settings = settings;
    this.liked = new Set(liked);
    this.playlists = playlists;
    this.saved = saved;
    this.searches = searches;
    this.episodes = new Map(Object.entries(episodes)); // id → how far it was heard: [seconds, its length, whether that was all of it]
    this.account = account; // at YouTube Music, or null
    this.away = away; // music folders on other computers that can't be reached now
    this.moods = moods; // of YouTube Music's start page, as far as they are known
    this.unsaved = new Set(); // settings that changed
    this.pause = 0; // until it is over, they wait
  }

  tell(kind, detail) { this.dispatchEvent(new CustomEvent(kind, { detail })); }

  // `dragged`: there is more to come in a moment, and not every step has to be saved.
  set(key, value, { dragged = false } = {}) {
    if (this.settings[key] === value) return;
    this.settings[key] = value;
    this.tell('setting', key);
    this.unsaved.add(key);
    if (dragged && this.pause) return;
    this.saveNow();
    if (dragged) this.waitToSave();
  }

  saveNow() {
    clearTimeout(this.pause);
    this.pause = 0;
    for (const key of this.unsaved) api.setSetting(key, this.settings[key]);
    this.unsaved.clear();
  }

  waitToSave() {
    this.pause = setTimeout(() => {
      this.pause = 0;
      if (!this.unsaved.size) return;
      this.saveNow();
      this.waitToSave();
    }, SAVE_EVERY);
  }

  setAway(away) {
    this.away = away;
    this.tell('away');
  }

  // Everything again, after it was changed from outside.
  async reload() {
    const { liked, playlists, saved, searches, episodes, account } = await api.startup();
    Object.assign(this, { liked: new Set(liked), playlists, saved, searches, episodes: new Map(Object.entries(episodes)), account });
    for (const kind of ['library', 'searches', 'episodes', 'account']) this.tell(kind);
    this.tell('liked', { songs: [], on: true });
  }

  // ---- likes

  isLiked(track) { return this.liked.has(songId(track)); }

  // `back` gives songs their old place in the list again.
  async like(tracks, on, { back = false } = {}) {
    const songs = tracks.map(original).filter((song) => this.liked.has(song.id) !== on);
    for (const song of songs) this.liked[on ? 'add' : 'delete'](song.id);
    this.tell('liked', { songs, on });
    // The newest like comes first in the list, so the first song has to be liked last.
    for (const song of songs.reverse()) await api.like(song, on, back ? song.added ?? null : null);
    this.tell('library');
  }

  // ---- playlists

  async refresh() {
    this.playlists = await api.playlists();
    this.tell('library');
  }

  // `there`: in the listener's account at YouTube Music.
  async create(title, tracks = [], description = '', there = false) {
    const made = await api.createPlaylist(title, tracks.map(original), description, there);
    await this.refresh();
    return made;
  }

  async addTo(id, tracks, repeats = false) {
    const result = await api.addToPlaylist(id, tracks.map(original), repeats);
    await this.refresh();
    return result;
  }

  async takeOut(id, entries) {
    const removed = await api.removeFromPlaylist(id, entries);
    await this.refresh();
    return removed;
  }

  async putBack(id, removed) { await api.putBack(id, removed); await this.refresh(); }
  async move(id, entries, before) { await api.moveInPlaylist(id, entries, before); await this.refresh(); }
  async edit(id, title, description) { await api.editPlaylist(id, title, description); await this.refresh(); }
  async discard(id) { await api.deletePlaylist(id); await this.refresh(); }
  async restore(id) { await api.restorePlaylist(id); await this.refresh(); }

  // ---- albums, artists, podcasts, other people's playlists, and episodes for later

  isSaved(id) { return this.saved.some((item) => item.id === id); }
  has(id) { return this.isSaved(id) || this.playlists.some((item) => item.id === id); }

  async save(item, on) {
    this.saved = await api.save(item, on);
    this.tell('library');
    if (item.type === 'track') this.tell('liked', { songs: [], on });
  }

  // Music from there was just heard.
  playedFrom(id) {
    const item = [...this.playlists, ...this.saved].find((one) => one.id === id);
    if (!item) return;
    item.played = Date.now() / 1000;
    this.tell('library');
  }

  // ---- how far episodes were heard

  // Where one goes on. One that was heard to its end begins anew.
  leftAt(episode) {
    const [position, , finished] = this.episodes.get(episode.id) || [0];
    return finished ? 0 : position;
  }

  reached(episode, position, duration, finished) {
    if (position || finished) this.episodes.set(episode.id, [position, duration, finished]); else this.episodes.delete(episode.id);
    this.tell('episodes');
    return api.reached(episode, position, duration, finished);
  }

  // ---- searches

  remember(search) {
    const same = (other) => other.query ? other.query === search.query : other.item?.id === search.item?.id && !!search.item;
    this.searches = [search, ...this.searches.filter((s) => !same(s))].slice(0, 12);
    api.saveSearches(this.searches);
    this.tell('searches');
  }

  forgetSearch(search) {
    this.searches = search ? this.searches.filter((s) => s !== search) : [];
    api.saveSearches(this.searches);
    this.tell('searches');
  }
}
