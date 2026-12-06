export class ArenaAudio {
  constructor() {
    this.context = null;
    this.master = null;
    this.musicBus = null;
    this.musicTimer = null;
    this.nextNoteTime = 0;
    this.step = 0;
    this.muted = this.readMuted();
  }

  readMuted() {
    try { return localStorage.getItem('tankArena.muted') === 'true'; }
    catch { return false; }
  }

  async unlock() {
    if (!this.context) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (!AudioContext) return;
      this.context = new AudioContext();
      this.master = this.context.createGain();
      this.master.gain.value = this.muted ? 0 : .9;
      this.master.connect(this.context.destination);
      this.musicBus = this.context.createGain();
      this.musicBus.gain.value = .7;
      this.musicBus.connect(this.master);
    }
    if (this.context.state === 'suspended') await this.context.resume();
    this.syncMusic();
  }

  toggle() {
    this.muted = !this.muted;
    try { localStorage.setItem('tankArena.muted', String(this.muted)); } catch { /* Optional storage. */ }
    if (this.master && this.context) {
      this.master.gain.setTargetAtTime(this.muted ? 0 : .9, this.context.currentTime, .025);
    }
    this.syncMusic();
    return this.muted;
  }

  isMusicPlaying() {
    return Boolean(this.musicTimer && !this.muted && this.context?.state === 'running');
  }

  syncMusic() {
    if (this.muted || !this.context || this.context.state !== 'running') {
      this.stopMusic();
      return;
    }
    if (this.musicTimer) return;
    this.nextNoteTime = this.context.currentTime + .06;
    this.musicTimer = window.setInterval(() => this.scheduleMusic(), 80);
    this.scheduleMusic();
  }

  stopMusic() {
    if (this.musicTimer) window.clearInterval(this.musicTimer);
    this.musicTimer = null;
  }

  scheduleMusic() {
    if (!this.isMusicPlaying()) return;
    // A quiet, deterministic 16-step synth loop at 104 BPM. Notes are scheduled
    // ahead on the audio clock, so rendering and network jitter do not stop it.
    const bass = [55, 55, 65.406, 55, 73.416, 65.406, 49, 51.913];
    const melody = [220, 261.626, 329.628, 293.665, 261.626, 196, 246.942, 293.665,
                    220, 329.628, 391.995, 329.628, 293.665, 261.626, 246.942, 196];
    const eighth = 60 / 104 / 2;
    while (this.nextNoteTime < this.context.currentTime + .3) {
      const index = this.step % melody.length;
      if (this.step % 2 === 0) {
        this.musicNote(bass[(this.step / 2) % bass.length], this.nextNoteTime, eighth * 1.65, .065, 'triangle');
      }
      this.musicNote(melody[index], this.nextNoteTime, eighth * .72, .026, index % 4 === 0 ? 'sine' : 'triangle');
      if (index % 4 === 2) {
        this.musicNote(melody[index] * 2, this.nextNoteTime + eighth * .45, eighth * .35, .012, 'sine');
      }
      this.nextNoteTime += eighth;
      this.step += 1;
    }
  }

  musicNote(frequency, start, duration, volume, type) {
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, start);
    gain.gain.setValueAtTime(.0001, start);
    gain.gain.exponentialRampToValueAtTime(volume, start + .025);
    gain.gain.exponentialRampToValueAtTime(.0001, start + duration);
    oscillator.connect(gain).connect(this.musicBus);
    oscillator.start(start);
    oscillator.stop(start + duration + .02);
  }

  tone(frequency, duration, type = 'square', volume = .035, endFrequency = null) {
    if (this.muted || !this.context || this.context.state !== 'running' || !this.master) return;
    const now = this.context.currentTime;
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, now);
    if (endFrequency) oscillator.frequency.exponentialRampToValueAtTime(endFrequency, now + duration);
    gain.gain.setValueAtTime(volume, now);
    gain.gain.exponentialRampToValueAtTime(.0001, now + duration);
    oscillator.connect(gain).connect(this.master);
    oscillator.start(now); oscillator.stop(now + duration);
  }

  play(events) {
    for (const event of events) {
      if (event.type === 'SHOT') this.tone(180, .07, 'square', .022, 90);
      else if (event.type === 'HIT') this.tone(95, .14, 'sawtooth', .045, 45);
      else if (event.type === 'DESTROY' || event.type === 'COLLISION') this.tone(130, .45, 'sawtooth', .06, 28);
      else if (event.type === 'MATCH_END') this.tone(440, .5, 'triangle', .045, 880);
    }
  }
}
