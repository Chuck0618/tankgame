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
    this.metrics = {fps: 0, streamTps: 0, rtt: null, jitter: null, quality: 'MEASURING'};
  }

  attach(ws) {
    this.ws = ws;
    if (this.timer) clearInterval(this.timer);
    this.lastPong = performance.now();
    this.ping();
    this.timer = window.setInterval(() => this.ping(), 2000);
  }

  setExpectedTps(value) {
    if (Number.isFinite(value) && value > 0) this.expectedTps = value;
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
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({type: 'PING', client_time: performance.now()}));
    }
  }

  handleMessage(data) {
    if (data?.type !== 'PONG') return false;
    const now = performance.now();
    const rtt = Math.max(0, now - Number(data.client_time));
    if (!Number.isFinite(rtt)) return true;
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
    this.emit();
  }

  sample(now) {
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
    const connected = this.ws?.readyState === WebSocket.OPEN;
    const rtt = this.rttSamples.length
      ? this.rttSamples.reduce((sum, value) => sum + value, 0) / this.rttSamples.length : null;
    const jitter = rtt === null ? null : Math.sqrt(this.rttSamples.reduce((sum, value) => sum + (value - rtt) ** 2, 0) / this.rttSamples.length);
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
