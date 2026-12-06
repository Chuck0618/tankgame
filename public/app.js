import { ArenaRenderer } from './renderer.js';
import { ArenaAudio } from './audio.js';

const $ = id => document.getElementById(id);
const renderer = new ArenaRenderer($('arena'));
const audio = new ArenaAudio();
let ws = null;
let mode = 'live';
let lastLive = null;
let replayData = null;
let replayIndex = 0;
let replayPlaying = false;
let replayStarted = 0;
let lastEventFrame = 0;
let toastTimer = 0;
let reconnectDelay = 400;
let connected = false;

function toast(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3000);
}

function sendControl(command) {
  if (ws?.readyState !== WebSocket.OPEN) {
    toast('The engine is not connected.');
    return;
  }
  ws.send(JSON.stringify({type: 'CONTROL', command}));
}

function tankName(snapshot, id) {
  return snapshot.tanks.find(tank => tank.id === id)?.name || id || 'unknown';
}

function eventText(snapshot, event) {
  if (event.type === 'SHOT') return `${tankName(snapshot, event.source)} fired at ${tankName(snapshot, event.target)}`;
  if (event.type === 'HIT') return `${tankName(snapshot, event.target)} was hit · ${event.hp} HP`;
  if (event.type === 'DESTROY') return `${tankName(snapshot, event.target)} destroyed by ${tankName(snapshot, event.source)}`;
  if (event.type === 'COLLISION') return `Collision: ${event.tanks.map(id => tankName(snapshot, id)).join(' + ')}`;
  if (event.type === 'WALL_HIT') return 'A bullet hit a wall';
  if (event.type === 'WALL_DAMAGE') return `${tankName(snapshot, event.target)} is taking wall damage · ${event.hp} HP`;
  if (event.type === 'MATCH_END') return `Winner: ${event.winner_name || 'none'}`;
  return event.type;
}

function processEvents(snapshot) {
  if (snapshot.frame_id < lastEventFrame) {
    lastEventFrame = 0;
    $('eventFeed').replaceChildren();
  }
  if (!snapshot.events?.length || snapshot.frame_id <= lastEventFrame) return;
  lastEventFrame = snapshot.frame_id;
  renderer.addEvents(snapshot.events);
  audio.play(snapshot.events);
  const feed = $('eventFeed');
  feed.querySelector('.empty-event')?.remove();
  for (const event of snapshot.events) {
    const item = document.createElement('li');
    if (['DESTROY', 'COLLISION', 'MATCH_END'].includes(event.type)) item.className = 'hot';
    const time = document.createElement('time');
    time.textContent = `FRAME ${snapshot.frame_id}`;
    item.append(time, document.createTextNode(eventText(snapshot, event)));
    feed.prepend(item);
  }
  while (feed.children.length > 16) feed.lastElementChild.remove();
}

function renderStandings(snapshot) {
  const standings = $('standings');
  standings.replaceChildren();
  const sorted = [...snapshot.tanks].sort((a, b) => Number(b.alive) - Number(a.alive) || b.kills - a.kills || b.hp - a.hp);
  for (const tank of sorted) {
    const row = document.createElement('div');
    row.className = 'standing' + (tank.alive ? '' : ' dead');
    const name = document.createElement('div');
    name.className = 'tank-name';
    const swatch = document.createElement('span');
    swatch.className = 'tank-swatch';
    const index = snapshot.tanks.indexOf(tank);
    swatch.style.setProperty('--tank-color', ['#ff8054', '#b7ec74', '#76a9ff', '#d99aff'][index % 4] || '#ffd166');
    swatch.style.background = 'var(--tank-color)';
    const copy = document.createElement('div');
    const strong = document.createElement('strong');
    strong.textContent = tank.name;
    const small = document.createElement('small');
    small.textContent = tank.alive ? `${tank.id} · ${tank.connected ? 'ONLINE' : 'OFFLINE'}` : 'DESTROYED';
    copy.append(strong, small); name.append(swatch, copy);
    const kills = document.createElement('span'); kills.className = 'kills'; kills.textContent = tank.kills;
    const hp = document.createElement('span'); hp.className = 'hp'; hp.textContent = `${tank.hp}`;
    const ammo = document.createElement('span'); ammo.className = 'ammo'; ammo.textContent = tank.ammo_infinite ? '∞' : String(tank.ammo);
    const action = document.createElement('span'); action.className = 'action'; action.textContent = tank.last_action;
    row.append(name, kills, hp, ammo, action); standings.append(row);
  }
  $('aliveCount').textContent = `${snapshot.tanks.filter(tank => tank.alive).length} alive`;
}

function renderConnectionRoster(snapshot) {
  const connectedCount = snapshot.tanks.filter(tank => tank.connected).length;
  $('connectionSummary').textContent = `${connectedCount} / ${snapshot.tanks.length} clients connected`;
  const roster = $('connectionRoster');
  roster.replaceChildren();
  for (const tank of snapshot.tanks) {
    const item = document.createElement('div');
    item.className = 'connection-item' + (tank.connected ? ' online' : '');
    const dot = document.createElement('span'); dot.className = 'dot';
    const name = document.createElement('strong'); name.textContent = tank.name;
    const state = document.createElement('small'); state.textContent = tank.connected ? 'CONNECTED' : 'WAITING';
    item.append(dot, name, state); roster.append(item);
  }
}

function updatePlayerConnections(snapshot) {
  for (const button of document.querySelectorAll('.player-tab[data-player]')) {
    const tank = snapshot.tanks.find(item => item.name === button.dataset.player);
    button.classList.toggle('online', Boolean(tank?.connected));
    button.title = tank?.connected ? 'Client connected' : 'Client not connected';
  }
}

function updateUI(snapshot) {
  $('timeLeft').textContent = snapshot.time_left.toFixed(1);
  $('frameId').textContent = snapshot.frame_id;
  renderStandings(snapshot);
  renderConnectionRoster(snapshot);
  updatePlayerConnections(snapshot);
  if (connected) {
    const online = snapshot.tanks.filter(tank => tank.connected).length;
    $('connectionText').textContent = `${online}/${snapshot.tanks.length} clients online`;
  }
  const status = snapshot.status;
  const preparing = ['waiting', 'preparing'].includes(status);
  $('pauseBtn').textContent = status === 'paused' ? 'Resume' : 'Pause';
  const replaying = mode === 'replay';
  $('connectionSummary').hidden = !preparing;
  $('connectionRoster').hidden = !preparing;
  $('startBtn').disabled = replaying || !preparing;
  $('pauseBtn').disabled = replaying || !['running', 'paused'].includes(status);
  $('restartBtn').disabled = replaying || preparing;
  $('replayBtn').disabled = replaying;
  $('replayControls').hidden = !replaying;
  $('replayBadge').hidden = !replaying;
  if (replaying) {
    $('overlay').hidden = true;
    $('statusLine').textContent = `Replay frame ${snapshot.frame_id} · ${replayIndex + 1}/${replayData.snapshots.length}`;
    return;
  }
  $('overlay').hidden = status === 'running' && connected;
  $('overlayStartBtn').hidden = !(preparing || status === 'ended') || !connected;
  if (!connected) {
    $('overlayKicker').textContent = 'TRANSPORT DISCONNECTED';
    $('overlayTitle').textContent = 'Reconnecting to the engine';
    $('overlayText').textContent = 'The latest received frame remains visible while the viewer reconnects.';
  } else if (preparing) {
    $('overlayKicker').textContent = 'PREPARATION PHASE';
    $('overlayTitle').textContent = 'Players are taking positions';
    $('overlayText').textContent = 'Each tank starts at a random safe position. Verify that every client is online, then start the match.';
    $('overlayStartBtn').textContent = 'Start match →';
  } else if (status === 'paused') {
    $('overlayKicker').textContent = 'SIMULATION PAUSED';
    $('overlayTitle').textContent = 'Physics can wait';
    $('overlayText').textContent = 'Use Resume or press Space to continue from the exact same frame.';
  } else if (status === 'ended') {
    $('overlayKicker').textContent = 'MATCH COMPLETE';
    $('overlayTitle').textContent = `${snapshot.result?.winner_name || 'No one'} wins`;
    $('overlayText').textContent = `The full replay is ready · ${snapshot.frame_id} authoritative frames recorded.`;
    $('overlayStartBtn').textContent = 'Restart match →';
  }
  if (connected) $('statusLine').textContent = `Authoritative engine: ${status.toUpperCase()} · all actions validated by frame`;
}

function acceptSnapshot(snapshot) {
  if (snapshot.type !== 'GAME_SNAPSHOT') return;
  lastLive = snapshot;
  if (mode === 'live') {
    renderer.setSnapshot(snapshot);
    updateUI(snapshot);
    processEvents(snapshot);
  }
  window.__ARENA_READY__ = true;
}

function connect() {
  const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
  ws = new WebSocket(`${protocol}://${location.host}/ws/viewer`);
  ws.onopen = () => {
    connected = true;
    reconnectDelay = 400;
    $('connection').classList.add('online');
    $('connectionText').textContent = 'Engine online';
    if (lastLive) updateUI(lastLive);
  };
  ws.onmessage = event => {
    try { acceptSnapshot(JSON.parse(event.data)); }
    catch { toast('Received an invalid engine message.'); }
  };
  ws.onclose = () => {
    connected = false;
    $('connection').classList.remove('online');
    $('connectionText').textContent = 'Reconnecting';
    if (lastLive && mode === 'live') updateUI(lastLive);
    setTimeout(connect, reconnectDelay);
    reconnectDelay = Math.min(4000, reconnectDelay * 1.7);
  };
  ws.onerror = () => { $('connectionText').textContent = 'Connection error'; };
}

async function loadReplay() {
  try {
    const response = await fetch('/api/replays/latest', {cache: 'no-store'});
    if (response.status === 404) { toast('No completed replay is available yet.'); return; }
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (data.format !== 'tank-arena-replay-v1' || !Array.isArray(data.snapshots) || !data.snapshots.length) {
      throw new Error('Invalid replay data');
    }
    replayData = data;
    mode = 'replay';
    replayIndex = 0;
    replayPlaying = true;
    replayStarted = performance.now();
    renderer.previous = null;
    renderer.current = null;
    setReplayIndex(0);
    $('replaySeek').max = String(data.snapshots.length - 1);
    $('replayPlayBtn').textContent = 'Pause replay';
    toast(`Loaded ${data.snapshots.length} replay frames.`);
  } catch (error) {
    toast(`Replay failed: ${error.message}`);
  }
}

function setReplayIndex(index) {
  if (!replayData) return;
  replayIndex = Math.max(0, Math.min(replayData.snapshots.length - 1, index));
  const snapshot = replayData.snapshots[replayIndex];
  renderer.setSnapshot(snapshot);
  updateUI(snapshot);
  $('replaySeek').value = String(replayIndex);
}

function exitReplay() {
  mode = 'live';
  replayData = null;
  renderer.previous = null;
  renderer.current = null;
  if (lastLive) { renderer.setSnapshot(lastLive); updateUI(lastLive); }
}

function updateAudio() {
  $('muteBtn').textContent = audio.muted ? 'Sound off' : 'Sound on';
  $('muteBtn').setAttribute('aria-pressed', String(audio.muted));
  $('muteBtn').setAttribute('aria-label', audio.muted ? 'Enable sound' : 'Mute sound');
}

$('startBtn').addEventListener('click', () => sendControl('start'));
$('overlayStartBtn').addEventListener('click', () => sendControl(lastLive?.status === 'ended' ? 'restart' : 'start'));
$('pauseBtn').addEventListener('click', () => sendControl('pause'));
$('restartBtn').addEventListener('click', () => sendControl('restart'));
$('replayBtn').addEventListener('click', loadReplay);
$('exitReplayBtn').addEventListener('click', exitReplay);
$('replayPlayBtn').addEventListener('click', () => {
  if (!replayData) return;
  if (replayIndex >= replayData.snapshots.length - 1) setReplayIndex(0);
  replayPlaying = !replayPlaying;
  replayStarted = performance.now() - replayIndex * (replayData.config.tick_ms || 50);
  $('replayPlayBtn').textContent = replayPlaying ? 'Pause replay' : 'Play replay';
});
$('replaySeek').addEventListener('input', event => {
  setReplayIndex(Number(event.target.value));
  replayStarted = performance.now() - replayIndex * (replayData?.config.tick_ms || 50);
});
$('muteBtn').addEventListener('click', async () => {
  await audio.unlock();
  audio.toggle();
  updateAudio();
  if (!audio.muted) audio.tone(520, .08, 'triangle', .035, 760);
});
document.addEventListener('pointerdown', () => { audio.unlock(); }, {once: true});
document.addEventListener('keydown', event => {
  if (event.code !== 'Space' || ['INPUT', 'BUTTON'].includes(document.activeElement?.tagName)) return;
  event.preventDefault();
  if (mode === 'replay') $('replayPlayBtn').click();
  else if (['running', 'paused'].includes(lastLive?.status)) sendControl('pause');
});

let strategyPlayers = {};
let strategyDefinitions = [];
let strategyDefaultCode = '';
let selectedPlayer = '';

async function strategyRequest(body) {
  const options = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  const response = await fetch('/api/strategies', options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function renderPlayerTabs() {
  const tabs = $('playerTabs');
  tabs.replaceChildren();
  for (const name of Object.keys(strategyPlayers)) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'player-tab'; button.textContent = name;
    button.setAttribute('aria-pressed', String(name === selectedPlayer));
    button.dataset.player = name;
    button.addEventListener('click', () => { selectedPlayer = name; renderPlayerTabs(); renderStrategyEditor(); });
    tabs.append(button);
  }
}

function renderStrategyEditor() {
  const config = strategyPlayers[selectedPlayer];
  if (!config) return;
  $('strategyEnabled').checked = config.enabled !== false;
  $('strategyFire').checked = config.fire !== false;
  const codeMode = config.mode === 'code';
  $('strategyMode').value = codeMode ? 'code' : 'tree';
  $('strategyNodeHead').hidden = codeMode;
  $('strategyNodes').hidden = codeMode;
  $('strategyCodeWrap').hidden = !codeMode;
  if (codeMode) $('strategyCode').value = config.code || strategyDefaultCode;
  const active = Array.isArray(config.nodes) ? config.nodes : [];
  const activeSet = new Set(active);
  const definitions = [
    ...active.map(id => strategyDefinitions.find(item => item.id === id)).filter(Boolean),
    ...strategyDefinitions.filter(item => !activeSet.has(item.id)),
  ];
  const container = $('strategyNodes'); container.replaceChildren();
  definitions.forEach((definition, index) => {
    const row = document.createElement('div');
    row.className = 'strategy-node' + (activeSet.has(definition.id) ? '' : ' off');
    row.dataset.id = definition.id;
    const priority = document.createElement('span'); priority.className = 'strategy-priority';
    priority.textContent = activeSet.has(definition.id) ? String(active.indexOf(definition.id) + 1).padStart(2, '0') : 'OFF';
    const copy = document.createElement('label'); copy.className = 'strategy-node-copy';
    const checkbox = document.createElement('input'); checkbox.type = 'checkbox'; checkbox.checked = activeSet.has(definition.id);
    checkbox.setAttribute('aria-label', `Enable ${definition.label}`);
    checkbox.addEventListener('change', () => { row.classList.toggle('off', !checkbox.checked); });
    const text = document.createElement('span');
    const strong = document.createElement('strong'); strong.textContent = definition.label;
    const small = document.createElement('small'); small.textContent = definition.description;
    text.append(strong, small); copy.append(checkbox, text);
    const buttons = document.createElement('div'); buttons.className = 'node-buttons';
    for (const [label, direction] of [['↑', -1], ['↓', 1]]) {
      const button = document.createElement('button'); button.type = 'button'; button.className = 'button'; button.textContent = label;
      button.setAttribute('aria-label', `${definition.label}: move ${direction < 0 ? 'up' : 'down'}`);
      button.disabled = (direction < 0 && index === 0) || (direction > 0 && index === definitions.length - 1);
      button.addEventListener('click', () => {
        const sibling = direction < 0 ? row.previousElementSibling : row.nextElementSibling;
        if (!sibling) return;
        if (direction < 0) container.insertBefore(row, sibling); else container.insertBefore(sibling, row);
      });
      buttons.append(button);
    }
    row.append(priority, copy, buttons); container.append(row);
  });
  $('strategyStatus').textContent = 'Ready · changes apply to the live client after saving.';
}

async function loadStrategies() {
  try {
    const data = await strategyRequest();
    strategyPlayers = data.players || {};
    strategyDefinitions = data.definitions || [];
    strategyDefaultCode = data.default_code || '';
    if (!strategyPlayers[selectedPlayer]) selectedPlayer = Object.keys(strategyPlayers)[0] || '';
    renderPlayerTabs(); renderStrategyEditor();
  } catch (error) {
    $('strategyStatus').textContent = `Strategy load failed: ${error.message}`;
  }
}

$('strategyMode').addEventListener('change', () => {
  const codeMode = $('strategyMode').value === 'code';
  $('strategyNodeHead').hidden = codeMode;
  $('strategyNodes').hidden = codeMode;
  $('strategyCodeWrap').hidden = !codeMode;
  if (codeMode && !$('strategyCode').value.trim()) $('strategyCode').value = strategyDefaultCode;
  $('strategyStatus').textContent = codeMode ? 'Python code will become the client\'s main strategy after saving.' : 'Behavior-tree mode selected.';
});

$('saveStrategyBtn').addEventListener('click', async () => {
  if (!selectedPlayer) return;
  const button = $('saveStrategyBtn'); button.disabled = true;
  const rows = [...$('strategyNodes').children];
  const config = {
    mode: $('strategyMode').value,
    enabled: $('strategyEnabled').checked,
    fire: $('strategyFire').checked,
    nodes: rows.filter(row => row.querySelector('input').checked).map(row => row.dataset.id),
  };
  if (config.mode === 'code') config.code = $('strategyCode').value;
  try {
    const data = await strategyRequest({player: selectedPlayer, config});
    strategyPlayers = data.players;
    renderStrategyEditor();
    $('strategyStatus').textContent = `Saved ${selectedPlayer} · live update sent.`;
    toast(`${selectedPlayer} strategy updated.`);
  } catch (error) {
    $('strategyStatus').textContent = `Save failed: ${error.message}`;
  } finally { button.disabled = false; }
});

$('resetStrategyBtn').addEventListener('click', async () => {
  if (!selectedPlayer) return;
  try {
    const data = await strategyRequest({player: selectedPlayer, reset: true});
    strategyPlayers = data.players;
    renderStrategyEditor();
    $('strategyStatus').textContent = `${selectedPlayer} restored to the default tree.`;
  } catch (error) { $('strategyStatus').textContent = `Reset failed: ${error.message}`; }
});

let matchSettings = {};

function renderMatchSettings() {
  $('ammoLimit').value = matchSettings.ammo_limit ?? 30;
  $('ammoInfinite').checked = Boolean(matchSettings.ammo_infinite);
  $('wallDamageRate').value = matchSettings.wall_damage_rate ?? 5;
  $('ammoLimit').disabled = Boolean(matchSettings.ammo_infinite);
}

async function loadMatchSettings() {
  try {
    const response = await fetch('/api/settings');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    matchSettings = await response.json(); renderMatchSettings();
  } catch (error) { $('settingsStatus').textContent = `Rules load failed: ${error.message}`; }
}

$('ammoInfinite').addEventListener('change', () => { $('ammoLimit').disabled = $('ammoInfinite').checked; });
$('saveSettingsBtn').addEventListener('click', async () => {
  const button = $('saveSettingsBtn'); button.disabled = true;
  const body = {ammo_limit: Number($('ammoLimit').value), ammo_infinite: $('ammoInfinite').checked,
                wall_damage_rate: Number($('wallDamageRate').value)};
  try {
    const response = await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    matchSettings = data; renderMatchSettings();
    $('settingsStatus').textContent = 'Rules applied to the live engine.';
    toast('Match rules updated.');
  } catch (error) { $('settingsStatus').textContent = `Apply failed: ${error.message}`; }
  finally { button.disabled = false; }
});

window.__arenaProbe = () => ({
  ready: Boolean(window.__ARENA_READY__), connected, mode,
  status: (replayData ? replayData.snapshots[replayIndex] : lastLive)?.status,
  frame: (replayData ? replayData.snapshots[replayIndex] : lastLive)?.frame_id,
  muted: audio.muted, replayIndex, replayPlaying,
  tankCount: lastLive?.tanks.length || 0,
  effectCount: renderer.effects.length,
  selectedPlayer, strategy: selectedPlayer ? strategyPlayers[selectedPlayer] : null,
  connectedClients: lastLive?.tanks.filter(tank => tank.connected).length || 0,
  positions: lastLive ? Object.fromEntries(lastLive.tanks.map(tank => [tank.name, [tank.x, tank.y]])) : {},
  settings: matchSettings,
});

function frame(now) {
  if (mode === 'replay' && replayData && replayPlaying) {
    const tick = replayData.config.tick_ms || 50;
    const index = Math.floor((now - replayStarted) / tick);
    if (index !== replayIndex) setReplayIndex(index);
    if (replayIndex >= replayData.snapshots.length - 1) {
      replayPlaying = false;
      $('replayPlayBtn').textContent = 'Play replay';
    }
  }
  renderer.draw(now);
  requestAnimationFrame(frame);
}

updateAudio();
loadStrategies();
loadMatchSettings();
connect();
requestAnimationFrame(frame);
