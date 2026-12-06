import { ArenaRenderer } from './renderer.js';

const $ = id => document.getElementById(id);
const renderer = new ArenaRenderer($('arena'));
let latest = null;
let delay = 400;
let lastEventFrame = 0;

function processVisualEvents(snapshot) {
  if (snapshot.frame_id < lastEventFrame) lastEventFrame = 0;
  if (!snapshot.events?.length || snapshot.frame_id <= lastEventFrame) return;
  lastEventFrame = snapshot.frame_id;
  renderer.addEvents(snapshot.events);
}

function render(snapshot) {
  latest = snapshot;
  renderer.setSnapshot(snapshot);
  processVisualEvents(snapshot);
  $('timeLeft').textContent = snapshot.time_left.toFixed(1);
  $('frameId').textContent = snapshot.frame_id;
  $('aliveCount').textContent = `${snapshot.tanks.filter(tank => tank.alive && !tank.fortress).length} players alive`;
  $('matchStatus').textContent = snapshot.status === 'ended'
    ? `Match complete · ${snapshot.result?.winner_name ? snapshot.result.winner_name + ' wins' : 'draw'} · next match in ${Number(snapshot.restart_in ?? 10).toFixed(1)}s`
    : snapshot.status === 'waiting' ? 'Waiting for selected clients · automatic start'
    : snapshot.status === 'paused' ? 'Match paused' : 'Live match';
  const standings = $('standings'); standings.replaceChildren();
  for (const tank of [...snapshot.tanks].sort((a, b) => Number(b.alive) - Number(a.alive) || b.kills - a.kills || b.hp - a.hp)) {
    const row = document.createElement('div'); row.className = 'standing' + (tank.alive ? '' : ' dead');
    const name = document.createElement('div'); name.className = 'tank-name';
    const copy = document.createElement('div');
    const strong = document.createElement('strong'); strong.textContent = tank.name;
    const small = document.createElement('small'); small.textContent = !tank.alive ? 'DESTROYED' : tank.fortress ? 'ARENA HAZARD · NOT A PLAYER' : `${tank.id} · ${tank.connected ? 'ONLINE' : 'OFFLINE'}`;
    copy.append(strong, small); name.append(copy);
    const kills = document.createElement('span'); kills.textContent = tank.kills;
    const hp = document.createElement('span'); hp.textContent = tank.hp;
    const ammo = document.createElement('span'); ammo.textContent = tank.ammo_infinite ? '∞' : tank.ammo;
    row.append(name, kills, hp, ammo); standings.append(row);
  }
  window.__ARENA_READY__ = true;
}

function connect() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/spectator`);
  ws.onopen = () => {
    $('connection').classList.add('online'); $('connectionText').textContent = 'Spectator online';
    $('statusLine').textContent = 'Read-only spectator channel · no control messages are accepted';
  };
  ws.onmessage = event => {
    try { const data = JSON.parse(event.data); if (data.type === 'GAME_SNAPSHOT') render(data); }
    catch { $('statusLine').textContent = 'Invalid snapshot received'; }
  };
  ws.onclose = () => {
    $('connection').classList.remove('online'); $('connectionText').textContent = 'Reconnecting';
    setTimeout(connect, delay); delay = Math.min(4000, delay * 1.7);
  };
}
window.__arenaProbe = () => ({ready: Boolean(window.__ARENA_READY__), status: latest?.status,
  tankCount: latest?.tanks.length || 0, frame: latest?.frame_id,
  effectCount: renderer.effects.length, seenEffects: [...renderer.seenEffects],
  activeEffects: [...new Set(renderer.effects.map(effect => effect.kind))],
  walls: latest?.walls || [], tanks: latest?.tanks || []});
function frame(now) { renderer.draw(now); requestAnimationFrame(frame); }
connect(); requestAnimationFrame(frame);
