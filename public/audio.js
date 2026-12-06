export class ArenaAudio {
  constructor() {
    this.context = null;
    this.muted = this.readMuted();
  }

  readMuted() {
    try { return localStorage.getItem('tankArena.muted') === 'true'; }
    catch { return false; }
  }

  async unlock() {
    if (!this.context) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (AudioContext) this.context = new AudioContext();
    }
    if (this.context?.state === 'suspended') await this.context.resume();
  }

  toggle() {
    this.muted = !this.muted;
    try { localStorage.setItem('tankArena.muted', String(this.muted)); } catch { /* Optional storage. */ }
    return this.muted;
  }

  tone(frequency, duration, type = 'square', volume = .035, endFrequency = null) {
    if (this.muted || !this.context || this.context.state !== 'running') return;
    const now = this.context.currentTime;
    const oscillator = this.context.createOscillator();
    const gain = this.context.createGain();
    oscillator.type = type;
    oscillator.frequency.setValueAtTime(frequency, now);
    if (endFrequency) oscillator.frequency.exponentialRampToValueAtTime(endFrequency, now + duration);
    gain.gain.setValueAtTime(volume, now);
    gain.gain.exponentialRampToValueAtTime(.0001, now + duration);
    oscillator.connect(gain).connect(this.context.destination);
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
