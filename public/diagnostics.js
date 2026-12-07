export class ArenaDiagnostics {
  constructor(onUpdate, expectedTps = 20) {
    this.onUpdate = onUpdate;
    this.expectedTps = expectedTps;
    this.ws = null;
    this.timer = null;
    this.lastSample = performance.now();
    this.renderFrames = 0;
    this.snapshotFrames = 0;
    this.rttSamples = [];
    this.lastPong = this.lastSample;
    this.ignoreBefore = this.lastSample;
    this.metrics = {fps: 0, streamTps: 0, rtt: null, jitter: null, quality: 'MEASURING'};
    document.addEventListener('visibilitychange', () => this.handleVisibility());
  }

  attach(ws) {
    this.ws = ws;
    if (this.timer) clearInterval(this.timer);
    const now = performance.now();
    this.lastPong = now;
    this.ignoreBefore = now;
    this.rttSamples = [];
    this.metrics.quality = 'MEASURING';
    this.ping();
    this.timer = window.setInterval(() => this.ping(), 2000);
  }

  setExpectedTps(value) {
    if (Number.isFinite(value) && value > 0) this.expectedTps = value;
  }

  handleVisibility() {
    const now = performance.now();
    // Background tabs suspend timers and queue old responses. They must not
    // contaminate RTT or TPS measurements on the next foreground session.
    this.ignoreBefore = now;
    this.lastPong = now;
    this.lastSample = now;
    this.rttSamples = [];
    this.renderFrames = 0;
    this.snapshotFrames = 0;
    this.metrics.fps = 0;
    this.metrics.streamTps = 0;
    this.metrics.rtt = null;
    this.metrics.jitter = null;
    this.metrics.quality = document.hidden ? 'BACKGROUND' : 'MEASURING';
    this.emit();
    if (!document.hidden) this.ping();
  }

  frame(now) {
    this.renderFrames += 1;
    this.sample(now);
  }

  snapshot() {
    this.snapshotFrames += 1;
    this.sample(performance.now());
  }

  ping() {
    if (document.hidden) { this.emit(); return; }
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({type: 'PING', client_time: performance.now()}));
    }
  }

  handleMessage(data) {
    if (data?.type !== 'PONG') return false;
    if (document.hidden) return true;
    const sent = Number(data.client_time);
    if (!Number.isFinite(sent) || sent < this.ignoreBefore) return true;  // Stale response.
    const now = performance.now();
    const rtt = Math.max(0, now - sent);
    this.lastPong = now;
    this.rttSamples.push(rtt);
    if (this.rttSamples.length > 6) this.rttSamples.shift();
    this.emit();
    return true;
  }

  close() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
    this.ws = null;
    this.rttSamples = [];
    this.ignoreBefore = performance.now();
    this.emit();
  }

  sample(now) {
    if (document.hidden) { this.lastSample = now; this.renderFrames = 0; this.snapshotFrames = 0; return; }
    const elapsed = now - this.lastSample;
    if (elapsed < 1000) return;
    const seconds = elapsed / 1000;
    this.metrics.fps = this.renderFrames / seconds;
    this.metrics.streamTps = this.snapshotFrames / seconds;
    this.renderFrames = 0;
    this.snapshotFrames = 0;
    this.lastSample = now;
    this.emit();
  }

  emit() {
    if (document.hidden) {
      this.onUpdate({...this.metrics, rtt: null, jitter: null, quality: 'BACKGROUND'});
      return;
    }
    const connected = this.ws?.readyState === WebSocket.OPEN;
    const sorted = [...this.rttSamples].sort((a, b) => a - b);
    const rtt = sorted.length
      ? sorted[Math.floor(sorted.length / 2)] : null;  // Median RTT, robust to stale outliers.
    const jitter = rtt === null ? null
      : sorted.map(value => Math.abs(value - rtt)).sort((a, b) => a - b)[Math.floor(sorted.length / 2)];
    let quality = 'MEASURING';
    if (!connected) quality = 'OFFLINE';
    else if (rtt === null && performance.now() - this.lastPong > 5000) quality = 'TIMEOUT';
    else if (rtt !== null && (rtt > 350 || this.metrics.streamTps < this.expectedTps * .5)) quality = 'POOR';
    else if (rtt !== null && (rtt > 150 || this.metrics.streamTps < this.expectedTps * .85)) quality = 'WARN';
    else if (rtt !== null) quality = 'GOOD';
    this.metrics.rtt = rtt;
    this.metrics.jitter = jitter;
    this.metrics.quality = quality;
    this.onUpdate({...this.metrics, rtt, jitter, quality});
  }
}
