const COLORS = ['#ff8054', '#b7ec74', '#76a9ff', '#d99aff', '#ffd166', '#5bd8cb', '#ff6e7a', '#a7b5c5'];
const ANGLES = {N: -Math.PI / 2, NE: -Math.PI / 4, E: 0, SE: Math.PI / 4, S: Math.PI / 2, SW: 3 * Math.PI / 4, W: Math.PI, NW: -3 * Math.PI / 4, STAY: 0};
const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

export class ArenaRenderer {
  constructor(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.previous = null;
    this.current = null;
    this.receivedAt = 0;
    this.interval = 50;
    this.effects = [];
    this.mapLayer = null;
    this.mapLayerKey = '';
    this.previousEntities = new Map();
    this.seenEffects = new Set();
    this.reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.resize = this.resize.bind(this);
    this.observer = new ResizeObserver(this.resize);
    this.observer.observe(canvas.parentElement);
    this.resize();
  }

  resize() {
    const rect = this.canvas.parentElement.getBoundingClientRect();
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = Math.max(1, Math.round(rect.width * dpr));
    this.canvas.height = Math.max(1, Math.round(rect.height * dpr));
    this.dpr = dpr;
  }

  setSnapshot(snapshot) {
    const now = performance.now();
    if (this.current) {
      this.interval = clamp(now - this.receivedAt, 25, 200);
      this.previous = this.current;
      this.previousEntities = new Map([
        ...(this.previous.tanks || []), ...(this.previous.bullets || []),
        ...(this.previous.ghosts || []),
      ].map(entity => [entity.id, entity]));
    } else {
      this.previous = snapshot;
      this.previousEntities = new Map();
    }
    this.current = snapshot;
    this.receivedAt = now;
  }

  addEvents(events) {
    if (!this.current || this.reducedMotion) return;
    const now = performance.now();
    for (const event of events) {
      this.seenEffects.add(event.type);
      let x, y, color = event.type === 'WALL_HIT' ? '#a9c5d0' : event.type === 'GHOST_HIT' ? '#f4f8f8' : '#ff8054';
      // The engine supplies the actual collision point for wall impacts.
      if (Number.isFinite(event.x) && Number.isFinite(event.y)) {
        x = event.x; y = event.y;
      } else {
        // Muzzle particles belong to the shooter, not to the distant target.
        const anchor = event.type === 'SHOT' ? event.source : event.target;
        const tank = this.current.tanks.find(item => item.id === anchor);
        if (tank) {
          x = tank.x; y = tank.y;
          color = tank.fortress ? '#aeb8be' : COLORS[this.current.tanks.indexOf(tank) % COLORS.length];
        }
      }
      if (event.tanks) {
        const points = this.current.tanks.filter(item => event.tanks.includes(item.id));
        if (points.length) {
          x = points.reduce((sum, tank) => sum + tank.x, 0) / points.length;
          y = points.reduce((sum, tank) => sum + tank.y, 0) / points.length;
        }
      }
      if (x === undefined) continue;
      const count = event.type === 'SHOT' ? 5 : event.type === 'WALL_HIT' ? 16 : event.type === 'WALL_DAMAGE' ? 8 : 24;
      const duration = event.type === 'SHOT' ? 180 : event.type === 'WALL_HIT' ? 360 : 650;
      for (let i = 0; i < count; i++) {
        const angle = (i / count) * Math.PI * 2 + (event.target || event.source || '').length;
        const speed = (event.type === 'WALL_HIT' ? 45 : 25) + (i * 37 % 65);
        this.effects.push({x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed,
          start: now, duration, kind: event.type,
          color: i % 3 ? color : '#ffe0a3', size: event.type === 'WALL_HIT' ? 1 + i % 2 : 2 + i % 3});
      }
    }
    if (this.effects.length > 160) this.effects.splice(0, this.effects.length - 160);
  }

  entityAt(entities, id) {
    return (entities || []).find(item => item.id === id);
  }

  position(entity, alpha) {
    const old = this.previousEntities.get(entity.id);
    if (!old) return {x: entity.x, y: entity.y};
    return {x: old.x + (entity.x - old.x) * alpha, y: old.y + (entity.y - old.y) * alpha};
  }

  buildMapLayer(snapshot) {
    const key = `${snapshot.map_width}x${snapshot.map_height}:${JSON.stringify(snapshot.walls || [])}`;
    if (key === this.mapLayerKey) return;
    this.mapLayerKey = key;
    const width = snapshot.map_width, height = snapshot.map_height;
    this.mapLayer = document.createElement('canvas');
    this.mapLayer.width = width; this.mapLayer.height = height;
    const ctx = this.mapLayer.getContext('2d');
    const background = ctx.createLinearGradient(0, 0, width, height);
    background.addColorStop(0, '#10242c'); background.addColorStop(1, '#0a171f');
    ctx.fillStyle = background; ctx.fillRect(0, 0, width, height);
    ctx.strokeStyle = 'rgba(115,155,165,.09)'; ctx.lineWidth = 1;
    for (let x = 0; x <= width; x += 40) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, height); ctx.stroke(); }
    for (let y = 0; y <= height; y += 40) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(width, y); ctx.stroke(); }
    ctx.strokeStyle = '#3e5965'; ctx.lineWidth = 3; ctx.strokeRect(1.5, 1.5, width - 3, height - 3);
    for (const wall of snapshot.walls || []) {
      ctx.fillStyle = '#263b46'; ctx.fillRect(wall.x, wall.y, wall.w, wall.h);
      ctx.fillStyle = '#38525d'; ctx.fillRect(wall.x + 2, wall.y + 2, wall.w - 4, 3);
      ctx.strokeStyle = '#111e25'; ctx.lineWidth = 2; ctx.strokeRect(wall.x + 1, wall.y + 1, wall.w - 2, wall.h - 2);
    }
  }

  draw(now) {
    if (!this.current) return;
    const snapshot = this.current;
    const ctx = this.ctx;
    const width = snapshot.map_width, height = snapshot.map_height;
    // Preserve the arena's 16:10 world geometry on every viewport. Narrow phone
    // containers get centered letterboxing instead of stretched tanks and walls.
    const scale = Math.min(this.canvas.width / width, this.canvas.height / height);
    const offsetX = (this.canvas.width - width * scale) / 2;
    const offsetY = (this.canvas.height - height * scale) / 2;
    const alpha = this.reducedMotion ? 1 : clamp((now - this.receivedAt) / this.interval, 0, 1);
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.fillStyle = '#0b171d';
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.setTransform(scale, 0, 0, scale, offsetX, offsetY);
    this.buildMapLayer(snapshot);
    ctx.drawImage(this.mapLayer, 0, 0);
    for (const bullet of snapshot.bullets || []) {
      const point = this.position(bullet, alpha);
      ctx.strokeStyle = 'rgba(255,207,117,.45)'; ctx.lineWidth = 3;
      ctx.beginPath(); ctx.moveTo(point.x - bullet.vx * .035, point.y - bullet.vy * .035); ctx.lineTo(point.x, point.y); ctx.stroke();
      ctx.fillStyle = '#ffe2a1'; ctx.beginPath(); ctx.arc(point.x, point.y, 4, 0, Math.PI * 2); ctx.fill();
    }
    snapshot.tanks.forEach((tank, index) => this.drawTank(tank, index, alpha));
    for (const ghost of snapshot.ghosts || []) this.drawGhost(ghost, alpha);
    this.effects = this.effects.filter(effect => now - effect.start < effect.duration);
    for (const effect of this.effects) {
      const t = (now - effect.start) / effect.duration;
      ctx.globalAlpha = 1 - t;
      ctx.fillStyle = effect.color;
      ctx.beginPath(); ctx.arc(effect.x + effect.vx * t, effect.y + effect.vy * t, effect.size * (1 - t * .4), 0, Math.PI * 2); ctx.fill();
    }
    ctx.globalAlpha = 1;
  }

  drawGhost(ghost, alpha) {
    if (!ghost.enabled || ghost.alpha <= 0.001) return;
    const ctx = this.ctx;
    const point = this.position(ghost, alpha);
    const opacity = Math.max(0, Math.min(1, ghost.alpha));
    ctx.save();
    ctx.globalAlpha = opacity;
    ctx.translate(point.x, point.y);
    ctx.shadowColor = 'rgba(240,250,255,.55)'; ctx.shadowBlur = 14;
    ctx.fillStyle = '#f4f8f8';
    ctx.beginPath(); ctx.arc(0, -5, 14, Math.PI, 0);
    ctx.lineTo(14, 11); ctx.lineTo(8, 7); ctx.lineTo(3, 14); ctx.lineTo(-3, 8);
    ctx.lineTo(-8, 13); ctx.lineTo(-14, 8); ctx.closePath(); ctx.fill();
    ctx.shadowBlur = 0;
    ctx.strokeStyle = '#c8d8df'; ctx.lineWidth = 1.1; ctx.stroke();
    ctx.fillStyle = '#26353e';
    ctx.beginPath(); ctx.arc(-5, -5, 2, 0, Math.PI * 2); ctx.arc(5, -5, 2, 0, Math.PI * 2); ctx.fill();
    ctx.globalAlpha = opacity * .85;
    ctx.textAlign = 'center'; ctx.font = '600 9px "Open Sans", sans-serif';
    ctx.fillStyle = '#f4f8f8'; ctx.fillText(`WHITE GHOST · ${ghost.phase.replace('_', ' ').toUpperCase()}`, 0, -27);
    ctx.restore();
    ctx.globalAlpha = 1;
  }

  aimAngle(tank, alpha) {
    const current = Number.isFinite(tank.turret_angle) ? tank.turret_angle : (ANGLES[tank.angle] ?? 0);
    const old = this.entityAt(this.previous?.tanks, tank.id);
    if (!old) return current;
    const previous = Number.isFinite(old.turret_angle) ? old.turret_angle : (ANGLES[old.angle] ?? current);
    const delta = Math.atan2(Math.sin(current - previous), Math.cos(current - previous));
    return previous + delta * alpha;
  }

  drawTank(tank, index, alpha) {
    const ctx = this.ctx;
    const point = this.position(tank, alpha);
    const color = tank.fortress ? '#050505' : COLORS[index % COLORS.length];
    const detailColor = tank.fortress ? '#c2cbd0' : color;
    ctx.save(); ctx.translate(point.x, point.y);
    if (!tank.alive) {
      ctx.globalAlpha = .48; ctx.strokeStyle = '#70808a'; ctx.lineWidth = 4;
      ctx.beginPath(); ctx.moveTo(-12, -12); ctx.lineTo(12, 12); ctx.moveTo(12, -12); ctx.lineTo(-12, 12); ctx.stroke();
      ctx.fillStyle = '#29353b'; ctx.fillRect(-14, -10, 28, 20);
      ctx.restore(); return;
    }
    // Exact authoritative aim; the legacy eight-way angle remains only a fallback
    // for old replay files recorded before turret_angle was introduced.
    ctx.rotate(this.aimAngle(tank, alpha));
    if (tank.fortress) ctx.scale(1.4, 1.4);
    ctx.fillStyle = '#081116'; ctx.fillRect(-18, -15, 36, 8); ctx.fillRect(-18, 7, 36, 8);
    ctx.fillStyle = color; ctx.fillRect(-15, -14, 29, 28);
    if (tank.fortress) {
      ctx.strokeStyle = detailColor; ctx.lineWidth = 1.2; ctx.strokeRect(-15, -14, 29, 28);
    }
    ctx.fillStyle = 'rgba(255,255,255,.22)'; ctx.fillRect(-12, -11, 23, 5);
    ctx.fillStyle = '#14232b'; ctx.beginPath(); ctx.arc(0, 0, 9, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = color;
    if (tank.fortress) {
      // Three visible barrels match the three authoritative spread angles.
      for (const spread of [-.13, 0, .13]) {
        ctx.save(); ctx.rotate(spread);
        ctx.lineWidth = 3.5; ctx.beginPath(); ctx.moveTo(5, 0); ctx.lineTo(27, 0); ctx.stroke();
        ctx.fillStyle = '#ffe0a3'; ctx.beginPath(); ctx.arc(27, 0, 2, 0, Math.PI * 2); ctx.fill();
        ctx.restore();
      }
    } else {
      ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(4, 0); ctx.lineTo(25, 0); ctx.stroke();
    }
    ctx.fillStyle = color; ctx.beginPath(); ctx.arc(0, 0, 4, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    const labelWidth = tank.fortress ? 112 : 78;
    const labelY = point.y - (tank.fortress ? 49 : 34);
    ctx.textAlign = 'center'; ctx.font = '600 11px "Open Sans", sans-serif';
    ctx.fillStyle = '#071217'; ctx.fillRect(point.x - labelWidth / 2, labelY, labelWidth, 17);
    ctx.fillStyle = detailColor; ctx.fillText(tank.name, point.x, labelY + 12);
    if (tank.wall_touching) {
      ctx.strokeStyle = '#ff6e5f'; ctx.lineWidth = 2;
      ctx.strokeRect(point.x - 23, point.y - 20, 46, 42);
    }
    const barWidth = tank.fortress ? 64 : 44;
    const barY = point.y + (tank.fortress ? 35 : 24);
    ctx.fillStyle = '#14262d'; ctx.fillRect(point.x - barWidth / 2, barY, barWidth, 5);
    ctx.fillStyle = tank.hp > 30 ? detailColor : '#ff5f56'; ctx.fillRect(point.x - barWidth / 2, barY, barWidth * tank.hp / tank.max_hp, 5);
  }
}
