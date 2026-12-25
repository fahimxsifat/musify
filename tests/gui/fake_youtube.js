// Stands in for YouTube's player script. It answers the way the real one was recorded to answer:
// state changes arrive a moment later, and until then it still talks about the old video.
(() => {
  if (location.hostname !== 'app.musify.musify') return;
  const [UNSTARTED, ENDED, PLAYING, PAUSED, BUFFERING, CUED] = [-1, 0, 1, 2, 3, 5];
  // `captions` are known for some videos: {id: {all: […], usual}}. `captioned` is what somebody would see.
  const world = window.FakeYouTube = { speed: 1, length: 200, refuse: [], stall: false, opened: 0, log: [], player: null, captions: {}, captioned: null };
  class Player {
    constructor(place, options) {
      world.opened++;
      world.player = this;
      const element = typeof place === 'string' ? document.getElementById(place) : place;
      this.frame = document.createElement('div');
      this.frame.id = element.id;
      this.frame.className = 'fake-youtube';
      element.replaceWith(this.frame);
      this.options = options;
      this.state = UNSTARTED;
      this.volume = 100;
      this.at = 0;
      this.id = options.videoId;
      this.rate = 1;
      setTimeout(() => {
        if (this.gone) return;
        options.events.onReady({ target: this });
        if (options.playerVars.autoplay) this.begin(options.videoId, options.playerVars.start || 0, true);
        else this.begin(options.videoId, options.playerVars.start || 0, false);
      }, 20);
    }
    become(state) {
      if (this.gone || this.state === state) return;
      this.at = this.getCurrentTime();
      this.since = performance.now();
      this.state = state;
      this.options.events.onStateChange({ target: this, data: state });
    }
    begin(id, start, play) {
      this.rate = 1; // as the real one does it with every song
      clearTimeout(this.timer);
      world.log.push(`${play ? 'load' : 'cue'} ${id}@${start}`);
      this.loading = play;
      this.takeOver = () => { [this.id, this.state, this.at, this.since] = [id, null, start, performance.now()]; };
      this.timer = setTimeout(() => {
        this.takeOver();
        if (!play) { this.become(CUED); return; }
        if (world.refuse.includes(id)) { this.loading = false; this.become(UNSTARTED); this.options.events.onError({ target: this, data: 150 }); return; }
        this.learn();
        this.become(BUFFERING);
        if (!world.stall) this.timer = setTimeout(() => { this.loading = false; this.become(PLAYING); }, 20);
      }, 20);
    }
    loadVideoById({ videoId, startSeconds }) { this.begin(videoId, startSeconds || 0, true); }
    cueVideoById({ videoId, startSeconds }) { this.begin(videoId, startSeconds || 0, false); }
    playVideo() { if (!this.loading && this.state !== PLAYING) this.become(PLAYING); }
    pauseVideo() {
      if (!this.loading) { this.become(PAUSED); return; }
      clearTimeout(this.timer); // it stops loading and waits where the song was to start
      this.loading = false;
      this.takeOver();
      this.become(UNSTARTED);
    }
    stopVideo() { clearTimeout(this.timer); this.loading = false; this.become(CUED); }
    seekTo(seconds) { if (!this.loading) [this.at, this.since] = [seconds, performance.now()]; } // or else it is lost
    getCurrentTime() {
      const now = this.state === PLAYING ? this.at + (performance.now() - this.since) / 1000 * world.speed * this.rate : this.at;
      if (now >= world.length && this.state === PLAYING) { this.at = world.length; this.since = performance.now(); setTimeout(() => this.become(ENDED)); }
      return Math.min(now, world.length);
    }
    getDuration() { return this.state === CUED ? 0 : world.length; }
    getPlayerState() { return this.state; }
    getVideoUrl() { return `https://www.youtube.com/watch?v=${this.id}`; }
    // It shows captions without being asked. Once they are off, they stay off with the next video.
    learn() {
      const { all, usual = all?.[0] } = world.captions[this.id] || {};
      this.known = { tracklist: all, track: usual };
      this.show(this.off ? {} : usual);
      if (all) { this.options.events.onApiChange?.({ target: this }); this.options.events.onApiChange?.({ target: this }); }
    }
    show(track) { world.captioned = track?.languageCode ? [track.languageCode, track.kind].filter(Boolean).join(' ') : null; }
    getOption(part, what) { return part === 'captions' ? this.known?.[what] : undefined; }
    setOption(part, what, track) { if (part === 'captions' && what === 'track') { this.off = !track.languageCode; this.show(track); } }
    setVolume(volume) { this.volume = volume; }
    getPlaybackRate() { return this.rate; }
    setPlaybackRate(rate) { [this.at, this.since] = [this.getCurrentTime(), performance.now()]; this.rate = rate; }
    getIframe() { return this.frame; }
    destroy() { this.gone = true; clearTimeout(this.timer); this.frame.remove(); }
  }
  window.YT = { Player };
})();
