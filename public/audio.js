export const MUSIC_TRACKS = [
  {id: 'pixel-sprint', label: 'Pixel Sprint', bpm: 152, root: 196, scale: [0, 2, 4, 5, 7, 9, 11, 12], pattern: [0, 2, 4, 7, 4, 2, 5, 7, 9, 7, 4, 2, 0, 2, 4, 7], bassPattern: [0, 0, 4, 0, 5, 0, 4, 0], lead: 'square', bassWave: 'square', percussion: 'kick'},
  {id: 'coin-dash', label: 'Coin Dash', bpm: 164, root: 220, scale: [0, 2, 4, 7, 9, 12, 14], pattern: [0, 4, 7, 4, 2, 4, 6, 4, 0, 2, 4, 7, 9, 7, 4, 2], bassPattern: [0, 0, 3, 0, 4, 3, 2, 0], lead: 'square', bassWave: 'square', percussion: 'hat'},
  {id: 'turbo-castle', label: 'Turbo Castle', bpm: 168, root: 164.814, scale: [0, 3, 5, 7, 10, 12, 15], pattern: [0, 1, 3, 5, 6, 5, 3, 1, 0, 3, 4, 6, 5, 4, 3, 2], bassPattern: [0, 3, 0, 4, 0, 5, 4, 3], lead: 'square', bassWave: 'square', percussion: 'snare'},
  {id: 'pulse', label: 'Pulse', bpm: 104},
  {id: 'ember', label: 'Ember', bpm: 96, root: 110, scale: [0, 3, 5, 7, 10, 12, 15], pattern: [0, 2, 3, 4, 2, 5, 4, 2, 0, 2, 4, 6, 5, 4, 3, 1], bassPattern: [0, 0, 3, 0, 4, 3, 2, 0], lead: 'triangle', percussion: 'kick'},
  {id: 'glacier', label: 'Glacier', bpm: 82, root: 146.832, scale: [0, 2, 4, 7, 9, 11, 12], pattern: [0, 2, 4, 6, 4, 2, 1, 2, 3, 4, 6, 5, 4, 3, 2, 1], bassPattern: [0, 0, 4, 0, 5, 0, 3, 0], lead: 'sine', percussion: 'none', sustain: 2.1},
  {id: 'neon-circuit', label: 'Neon Circuit', bpm: 122, root: 164.814, scale: [0, 3, 5, 7, 10, 12, 15], pattern: [0, 1, 3, 5, 6, 5, 3, 1, 0, 3, 4, 6, 5, 4, 3, 2], bassPattern: [0, 3, 0, 4, 0, 5, 4, 3], lead: 'square', bassWave: 'sawtooth', percussion: 'hat'},
  {id: 'orbital', label: 'Orbital', bpm: 92, root: 130.813, scale: [0, 2, 5, 7, 9, 12, 14], pattern: [0, 2, 4, 5, 3, 2, 6, 5, 4, 2, 1, 3, 5, 4, 2, 0], bassPattern: [0, 0, 3, 4, 2, 0, 5, 3], lead: 'sine', percussion: 'kick'},
  {id: 'forge', label: 'Forge', bpm: 112, root: 98, scale: [0, 3, 5, 6, 7, 10, 12], pattern: [0, 3, 4, 3, 5, 6, 4, 3, 0, 2, 4, 5, 3, 2, 1, 0], bassPattern: [0, 0, 2, 0, 4, 3, 2, 0], lead: 'square', percussion: 'snare'},
  {id: 'mirage', label: 'Mirage', bpm: 88, root: 138.591, scale: [0, 2, 3, 6, 7, 9, 12], pattern: [0, 3, 2, 5, 4, 2, 6, 5, 3, 1, 4, 2, 0, 2, 1, 3], bassPattern: [0, 3, 4, 0, 2, 5, 3, 0], lead: 'triangle', percussion: 'none', sustain: 2},
  {id: 'vanguard', label: 'Vanguard', bpm: 128, root: 123.471, scale: [0, 2, 3, 5, 7, 8, 10, 12], pattern: [0, 2, 4, 6, 4, 7, 6, 4, 0, 3, 5, 7, 6, 5, 4, 2], bassPattern: [0, 0, 3, 4, 0, 5, 4, 2], lead: 'sawtooth', percussion: 'kick'},
  {id: 'starlight', label: 'Starlight', bpm: 76, root: 174.614, scale: [0, 2, 4, 7, 9, 11, 12], pattern: [0, 4, 2, 5, 3, 6, 4, 2, 1, 3, 5, 6, 4, 3, 2, 0], bassPattern: [0, 0, 4, 0, 3, 0, 5, 0], lead: 'sine', percussion: 'none', sustain: 2.2},
  {id: 'quantum', label: 'Quantum', bpm: 116, root: 155.563, scale: [0, 2, 3, 6, 7, 8, 11, 12], pattern: [0, 3, 6, 4, 2, 7, 5, 3, 0, 4, 6, 7, 5, 4, 2, 1], bassPattern: [0, 3, 0, 4, 2, 5, 4, 3], lead: 'triangle', percussion: 'hat'},
];
const TRACK_BY_ID = Object.fromEntries(MUSIC_TRACKS.map(track => [track.id, track]));
const PULSE_BASS = [55, 55, 65.406, 55, 73.416, 65.406, 49, 51.913];
const PULSE_MELODY = [220, 261.626, 329.628, 293.665, 261.626, 196, 246.942, 293.665,
                      220, 329.628, 391.995, 329.628, 293.665, 261.626, 246.942, 196];

function degreeFrequency(root, scale, degree) {
  const octave = Math.floor(degree / scale.length);
  const index = ((degree % scale.length) + scale.length) % scale.length;
  return root * Math.pow(2, scale[index] / 12 + octave);
}

function sequences(track) {
  if (track.id === 'pulse') return {bass: PULSE_BASS, melody: PULSE_MELODY};
  return {
    bass: track.bassPattern.map(degree => degreeFrequency(track.root / 2, track.scale, degree)),
    melody: track.pattern.map(degree => degreeFrequency(track.root, track.scale, degree)),
  };
}

export class ArenaAudio {
  constructor(storagePrefix = 'tankArena') {
    this.storagePrefix = storagePrefix;
    this.context = null;
    this.master = null;
    this.musicBus = null;
    this.effectsBus = null;
    this.musicTimer = null;
    this.nextNoteTime = 0;
    this.step = 0;
    this.muted = this.readMuted();
    this.track = this.readTrack();
    this.musicVolume = this.readVolume('music', .85);
    this.effectsVolume = this.readVolume('effects', 1);
  }

  readMuted() {
    try { return localStorage.getItem(`${this.storagePrefix}.muted`) === 'true'; }
    catch { return false; }
  }

  readTrack() {
    try {
      const stored = localStorage.getItem(`${this.storagePrefix}.musicTrack`);
      return TRACK_BY_ID[stored] ? stored : 'pixel-sprint';
    } catch { return 'pixel-sprint'; }
  }

  readVolume(channel, fallback) {
    try {
      const stored = localStorage.getItem(`${this.storagePrefix}.${channel}Volume`);
      if (stored === null) return fallback;
      const value = Number(stored);
      return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : fallback;
    } catch { return fallback; }
  }

  trackLabel() { return TRACK_BY_ID[this.track].label; }

  setTrack(id) {
    if (!TRACK_BY_ID[id]) return false;
    this.track = id;
    try { localStorage.setItem(`${this.storagePrefix}.musicTrack`, id); } catch { /* Optional storage. */ }
    this.step = 0;
    if (this.context) this.nextNoteTime = this.context.currentTime + .06;
    return true;
  }

  setVolume(channel, value) {
    if (!['music', 'effects'].includes(channel)) return;
    const volume = Math.max(0, Math.min(1, Number(value) || 0));
    this[`${channel}Volume`] = volume;
    try { localStorage.setItem(`${this.storagePrefix}.${channel}Volume`, String(volume)); } catch { /* Optional storage. */ }
    const bus = channel === 'music' ? this.musicBus : this.effectsBus;
    if (bus && this.context) bus.gain.setTargetAtTime(volume, this.context.currentTime, .025);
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
      this.musicBus.gain.value = this.musicVolume;
      this.musicBus.connect(this.master);
      this.effectsBus = this.context.createGain();
      this.effectsBus.gain.value = this.effectsVolume;
      this.effectsBus.connect(this.master);
    }
    if (this.context.state === 'suspended') {
      try { await this.context.resume(); }
      catch { return; }  // Browser autoplay policy; the first pointer interaction retries.
    }
    this.syncMusic();
  }

  toggle() {
    this.muted = !this.muted;
    try { localStorage.setItem(`${this.storagePrefix}.muted`, String(this.muted)); } catch { /* Optional storage. */ }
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
    const track = TRACK_BY_ID[this.track];
    const {bass, melody} = sequences(track);
    const eighth = 60 / track.bpm / 2;
    while (this.nextNoteTime < this.context.currentTime + .3) {
      const index = this.step % melody.length;
      if (this.step % 2 === 0) {
        this.musicNote(bass[(this.step / 2) % bass.length], this.nextNoteTime,
          eighth * (track.sustain || 1.65), .065, track.bassWave || 'triangle');
      }
      this.musicNote(melody[index], this.nextNoteTime, eighth * .72, .026,
        track.lead || (index % 4 === 0 ? 'sine' : 'triangle'));
      if (index % 4 === 2) this.musicNote(melody[index] * 2, this.nextNoteTime + eighth * .45, eighth * .35, .012, 'sine');
      if (track.percussion === 'kick' && index % 4 === 0) this.musicNote(100, this.nextNoteTime, .12, .055, 'sine', 45);
      if (track.percussion === 'snare' && index % 4 === 2) this.musicNote(175, this.nextNoteTime, .09, .022, 'sawtooth', 90);
      if (track.percussion === 'hat' && index % 2 === 1) this.musicNote(1200, this.nextNoteTime, .035, .006, 'square');
      this.nextNoteTime += eighth;
      this.step += 1;
    }
  }

  musicNote(frequency, start, duration, volume, type, endFrequency = null) {
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, start);
    if (endFrequency) oscillator.frequency.exponentialRampToValueAtTime(endFrequency, start + duration);
    gain.gain.setValueAtTime(.0001, start);
    gain.gain.exponentialRampToValueAtTime(volume, start + .025);
    gain.gain.exponentialRampToValueAtTime(.0001, start + duration);
    oscillator.connect(gain).connect(this.musicBus);
    oscillator.start(start);
    oscillator.stop(start + duration + .02);
  }

  tone(frequency, duration, type = 'square', volume = .035, endFrequency = null) {
    if (this.muted || !this.context || this.context.state !== 'running' || !this.effectsBus) return;
    const now = this.context.currentTime;
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, now);
    if (endFrequency) oscillator.frequency.exponentialRampToValueAtTime(endFrequency, now + duration);
    gain.gain.setValueAtTime(volume, now);
    gain.gain.exponentialRampToValueAtTime(.0001, now + duration);
    oscillator.connect(gain).connect(this.effectsBus);
    oscillator.start(now); oscillator.stop(now + duration);
  }

  play(events) {
    for (const event of events) {
      if (event.type === 'SHOT') this.tone(180, .07, 'square', .022, 90);
      else if (event.type === 'HIT') this.tone(95, .14, 'sawtooth', .045, 45);
      else if (event.type === 'GHOST_HIT') this.tone(165, .28, 'sine', .055, 48);
      else if (event.type === 'DESTROY' || event.type === 'COLLISION') this.tone(130, .45, 'sawtooth', .06, 28);
      else if (event.type === 'MATCH_END') this.tone(440, .5, 'triangle', .045, 880);
    }
  }
}
