"use strict";
// Keep short-loop audio on the audio clock while the video element seeks to zero.
class SeamlessPreviewAudio {
  constructor(player, options = {}) {
    this.player = player;
    this.Context = options.Context || globalThis.AudioContext || globalThis.webkitAudioContext;
    this.fetcher = options.fetcher || ((...args) => fetch(...args));
    this.generation = 0;
    this.previousTime = 0;
    this.manualSeek = false;
    this.wrap = false;
    player.addEventListener("playing", () => this.start());
    player.addEventListener("pause", () => this.stop());
    player.addEventListener("ended", () => this.stop());
    player.addEventListener("volumechange", () => this.volume());
    player.addEventListener("ratechange", () => { this.stop(); this.start(); });
    player.addEventListener("pointerdown", () => { this.manualSeek = true; });
    player.addEventListener("pointerup", () => { this.manualSeek = false; });
    player.addEventListener("pointercancel", () => { this.manualSeek = false; });
    player.addEventListener("keydown", event => { if (["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) this.manualSeek = true; });
    player.addEventListener("keyup", () => { this.manualSeek = false; });
    player.addEventListener("timeupdate", () => { this.previousTime = player.currentTime; });
    player.addEventListener("seeking", () => {
      this.wrap = !this.manualSeek && player.loop && player.currentTime < .25
        && this.previousTime > player.duration - .5;
      if (!this.wrap) this.stop();
    });
    player.addEventListener("seeked", () => {
      if (!this.wrap) this.start();
      this.wrap = false;
      this.manualSeek = false;
    });
  }
  unlock() {
    if (!this.Context) return false;
    try {
      if (!this.context) {
        this.context = new this.Context();
        this.gain = this.context.createGain();
        this.gain.connect(this.context.destination);
      }
      this.context.resume().then(() => this.start()).catch(() => {});
      return true;
    } catch {
      return false;
    }
  }
  async load(url) {
    this.clear();
    const generation = this.generation;
    if (!this.unlock()) return;
    this.controller = new AbortController();
    this.player.dataset.audioLoop = "loading";
    try {
      const response = await this.fetcher(url, {credentials:"same-origin", signal:this.controller.signal});
      if (!response.ok) throw new Error("Audio unavailable");
      const encoded = await response.arrayBuffer();
      if (encoded.byteLength > 24 * 1024 * 1024) throw new Error("Audio preview too large");
      const buffer = await this.context.decodeAudioData(encoded);
      if (generation !== this.generation) return;
      if (!(buffer.duration > 0 && buffer.duration <= 120.01)) throw new Error("Audio preview duration");
      this.buffer = buffer;
      this.previousTime = this.player.currentTime;
      this.player.dataset.audioLoop = "ready";
      this.volume();
      this.start();
    } catch {
      if (generation === this.generation) this.clear();
    }
  }
  volume() {
    if (this.gain) this.gain.gain.value = this.player.muted ? 0 : this.player.volume;
  }
  start() {
    if (!this.buffer || this.source || this.player.paused || this.player.ended || this.context.state !== "running") return;
    if (!this.nativeSource) {
      this.nativeGain = this.context.createGain();
      this.nativeGain.connect(this.context.destination);
      this.nativeSource = this.context.createMediaElementSource(this.player);
      this.nativeSource.connect(this.nativeGain);
    }
    const source = this.context.createBufferSource();
    source.buffer = this.buffer;
    source.loop = true;
    source.loopStart = 0;
    source.loopEnd = this.buffer.duration;
    source.playbackRate.value = this.player.playbackRate;
    source.connect(this.gain);
    source.start(0, this.player.currentTime % this.buffer.duration);
    this.source = source;
    this.player.dataset.audioLoop = "seamless";
    this.player.dataset.audioLoopStarts = String(Number(this.player.dataset.audioLoopStarts || 0) + 1);
    // The ordinary track stays available as a fallback, without doubling audio.
    this.nativeGain.gain.value = 0;
  }
  stop() {
    if (this.source) {
      this.source.stop();
      this.source.disconnect();
      this.source = null;
    }
  }
  clear() {
    ++this.generation;
    this.controller?.abort();
    this.controller = null;
    this.stop();
    this.buffer = null;
    this.previousTime = 0;
    this.manualSeek = false;
    this.wrap = false;
    if (this.nativeGain) this.nativeGain.gain.value = 1;
    this.player.dataset.audioLoop = "native";
    this.player.dataset.audioLoopStarts = "0";
  }
}
if (typeof module !== "undefined") module.exports = {SeamlessPreviewAudio};
