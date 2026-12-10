import { ArenaRenderer } from './renderer.js';
import { ArenaAudio, MUSIC_TRACKS } from './audio.js';
import { ArenaDiagnostics } from './diagnostics.js';

const $ = id => document.getElementById(id);
const COLORS = ['#ff8054', '#b7ec74', '#76a9ff', '#d99aff', '#ffd166', '#5bd8cb', '#ff6e7a', '#a7b5c5'];
const renderer = new ArenaRenderer($('arena'));
const audio = new ArenaAudio();
const diagnostics = new ArenaDiagnostics(updateDiagnostics);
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
let standingsRenderKey = '';
let connectionRenderKey = '';
let playerConnectionKey = '';

function setText(id, value) {
  const element = $(id);
  const text = String(value);
  if (element.textContent !== text) element.textContent = text;
}

function updateDiagnostics(metrics) {
  setText('renderFps', `${metrics.fps.toFixed(0)} FPS`);
  setText('snapshotTps', `${metrics.streamTps.toFixed(1)} TPS`);
  setText('networkRtt', metrics.rtt === null ? '-- ms' : `${Math.round(metrics.rtt)} ms`);
  setText('networkJitter', metrics.jitter === null ? '-- ms' : `±${metrics.jitter.toFixed(1)} ms`);
  setText('networkQuality', metrics.quality);
  $('networkQuality').dataset.quality = metrics.quality;
}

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
  if (event.type === 'DESTROY') return event.source
    ? `${tankName(snapshot, event.target)} destroyed by ${tankName(snapshot, event.source)}`
    : `${tankName(snapshot, event.target)} destroyed by wall damage`;
  if (event.type === 'COLLISION') return `Collision: ${event.tanks.map(id => tankName(snapshot, id)).join(' + ')} · ${event.damage || 200} HP each`;
  if (event.type === 'WALL_HIT') return 'A bullet hit a wall';
  if (event.type === 'WALL_DAMAGE') return `${tankName(snapshot, event.target)} is taking wall damage · ${event.hp} HP`;
  if (event.type === 'MATCH_END') return event.winner_name ? `Winner: ${event.winner_name}` : 'Match drawn';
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
  const players = snapshot.tanks.filter(tank => !tank.fortress);
  const sorted = [...players].sort((a, b) => Number(b.alive) - Number(a.alive) || b.kills - a.kills || b.hp - a.hp);
  const fortress = snapshot.tanks.find(tank => tank.fortress);
  if (fortress) sorted.push(fortress);
  setText('aliveCount', `${players.filter(tank => tank.alive).length} players alive`);
  const renderKey = JSON.stringify(sorted.map(tank => {
    const record = rankingsData.players.find(player => player.name === tank.name);
    return [tank.id, tank.name, tank.alive, tank.fortress, tank.connected, tank.kills, tank.hp,
      tank.ammo, tank.ammo_infinite, tank.last_action, record?.wins, record?.win_rate];
  }));
  if (renderKey === standingsRenderKey) return;
  standingsRenderKey = renderKey;
  standings.replaceChildren();
  for (const tank of sorted) {
    const row = document.createElement('div');
    row.className = 'standing' + (tank.alive ? '' : ' dead') + (tank.fortress ? ' fortress-row' : '');
    row.dataset.player = tank.name;
    const record = tank.fortress ? null : rankingsData.players.find(player => player.name === tank.name);
    const winRate = record ? Number(record.win_rate) : 0;
    row.dataset.winRate = String(winRate);
    row.style.setProperty('--win-rate', `${Math.round(winRate * 1000) / 10}%`);
    row.title = tank.fortress ? 'Arena hazard · no player record' : `${record?.wins || 0} career wins · ${Math.round(winRate * 100)}% win rate`;
    const name = document.createElement('div');
    name.className = 'tank-name';
    const swatch = document.createElement('span');
    swatch.className = 'tank-swatch';
    const index = snapshot.tanks.indexOf(tank);
    const playerColor = tank.fortress ? '#050505' : COLORS[index % COLORS.length];
    swatch.style.background = playerColor;
    row.style.setProperty('--player-color', playerColor);
    const copy = document.createElement('div');
    const strong = document.createElement('strong');
    strong.textContent = tank.name;
    const small = document.createElement('small');
    small.textContent = !tank.alive ? 'DESTROYED' : tank.fortress ? `${tank.id} · ARENA HAZARD · NOT A PLAYER` : `${tank.id} · ${tank.connected ? 'ONLINE' : 'OFFLINE'}`;
    copy.append(strong, small); name.append(swatch, copy);
    const kills = document.createElement('span'); kills.className = 'kills'; kills.textContent = tank.fortress ? '—' : tank.kills;
    const hp = document.createElement('span'); hp.className = 'hp'; hp.textContent = `${tank.hp}`;
    const ammo = document.createElement('span'); ammo.className = 'ammo'; ammo.textContent = tank.ammo_infinite ? '∞' : String(tank.ammo);
    const action = document.createElement('span'); action.className = 'action'; action.textContent = tank.fortress ? 'ENGINE' : tank.last_action;
    row.append(name, kills, hp, ammo, action); standings.append(row);
  }
}

function renderConnectionRoster(snapshot) {
  const roster = snapshot.roster || [];
  const connectedCount = roster.filter(player => player.connected).length;
  const activeCount = roster.filter(player => player.active).length;
  setText('connectionSummary', `${connectedCount} / ${roster.length} clients connected · ${activeCount} entered`);
  const key = JSON.stringify(roster);
  if (key === connectionRenderKey) return;
  connectionRenderKey = key;
  const container = $('connectionRoster');
  container.replaceChildren();
  for (const player of roster) {
    const item = document.createElement('div');
    item.className = 'connection-item' + (player.connected ? ' online' : '') + (player.active ? ' active' : ' standby');
    const dot = document.createElement('span'); dot.className = 'dot';
    const name = document.createElement('strong'); name.textContent = player.name;
    const state = document.createElement('small');
    state.textContent = `${player.active ? (player.tank_id || 'ACTIVE') : 'STANDBY'} · ${player.connected ? 'ONLINE' : 'OFFLINE'}`;
    item.append(dot, name, state); container.append(item);
  }
}

function updatePlayerConnections(snapshot, force = false) {
  const key = JSON.stringify((snapshot.roster || []).map(player => [player.name, player.connected, player.active]));
  if (!force && key === playerConnectionKey) return;
  playerConnectionKey = key;
  for (const button of document.querySelectorAll('.player-tab[data-player]')) {
    const player = snapshot.roster?.find(item => item.name === button.dataset.player);
    button.classList.toggle('online', Boolean(player?.connected));
    button.classList.toggle('entered', Boolean(player?.active));
    button.title = `${player?.connected ? 'Client connected' : 'Client offline'} · ${player?.active ? 'current entrant' : 'standby'}`;
  }
}

let participantSelection = new Set();
let participantRosterKey = '';
let participantsDirty = false;

function updateParticipantCount() {
  setText('participantCount', `${participantSelection.size} selected`);
  $('applyPlayersBtn').disabled = participantSelection.size < 2 || participantSelection.size > 8;
}

function renderParticipantGrid(snapshot) {
  const grid = $('participantGrid');
  grid.replaceChildren();
  for (const player of snapshot.roster || []) {
    const label = document.createElement('label');
    label.className = 'participant-option' + (participantSelection.has(player.name) ? ' selected' : '');
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox'; checkbox.checked = participantSelection.has(player.name);
    checkbox.dataset.player = player.name;
    checkbox.setAttribute('aria-label', `Include ${player.name}`);
    checkbox.addEventListener('change', () => {
      if (checkbox.checked) participantSelection.add(player.name);
      else participantSelection.delete(player.name);
      participantsDirty = true;
      label.classList.toggle('selected', checkbox.checked);
      updateParticipantCount();
      $('participantStatus').textContent = 'Entry list edited. Apply it to restart with these participants.';
    });
    const copy = document.createElement('span');
    const name = document.createElement('strong'); name.textContent = player.name;
    const status = document.createElement('small');
    status.textContent = `${player.preset || 'custom'} · ${player.connected ? 'client online' : 'client offline'}`;
    copy.append(name, status); label.append(checkbox, copy); grid.append(label);
  }
  updateParticipantCount();
}

function syncParticipantSelection(snapshot) {
  const roster = snapshot.roster || [];
  if (!participantsDirty) participantSelection = new Set(roster.filter(player => player.active).map(player => player.name));
  const key = JSON.stringify(roster.map(player => [player.name, player.connected, player.active, player.preset]));
  if (key !== participantRosterKey) {
    participantRosterKey = key;
    renderParticipantGrid(snapshot);
  } else updateParticipantCount();
}

function updateUI(snapshot) {
  const connectionSnapshot = snapshot.roster ? snapshot : (lastLive || snapshot);
  setText('timeLeft', snapshot.time_left.toFixed(1));
  setText('frameId', snapshot.frame_id);
  renderStandings(snapshot);
  renderConnectionRoster(connectionSnapshot);
  updatePlayerConnections(connectionSnapshot);
  syncParticipantSelection(connectionSnapshot);
  if (connected) {
    const roster = connectionSnapshot.roster || [];
    setText('connectionText', `${roster.filter(player => player.connected).length}/${roster.length} hosted clients online`);
  }
  const status = snapshot.status;
  const replaying = mode === 'replay';
  const roster = connectionSnapshot.roster || [];
  const active = roster.filter(player => player.active);
  const ready = active.length >= 2 && active.every(player => player.connected);
  setText('pauseBtn', status === 'paused' ? 'Resume' : 'Pause');
  $('startBtn').disabled = replaying || status !== 'waiting' || !ready;
  $('pauseBtn').disabled = replaying || !['running', 'paused'].includes(status);
  $('restartBtn').disabled = replaying;
  $('replayBtn').disabled = replaying;
  $('replayControls').hidden = !replaying;
  $('replayBadge').hidden = !replaying;
  $('overlay').classList.toggle('settled', status === 'ended' && !replaying);
  $('winnerShowcase').hidden = status !== 'ended' || !snapshot.result?.winner_id || replaying;
  $('settlementHistory').hidden = status !== 'ended' || replaying;
  $('restartCountdown').hidden = status !== 'ended' || replaying;
  if (status === 'ended') {
    const winnerId = snapshot.result?.winner_id;
    const winnerTank = snapshot.tanks.find(tank => tank.id === winnerId);
    const winnerIndex = snapshot.tanks.indexOf(winnerTank);
    const color = COLORS[Math.max(0, winnerIndex) % COLORS.length];
    $('winnerShowcase').style.setProperty('--winner-color', color);
    $('winnerName').textContent = snapshot.result?.winner_name || 'No winner';
    $('winnerVehicle').setAttribute('aria-label', `Winning tank: ${snapshot.result?.winner_name || 'none'}`);
    $('restartSeconds').textContent = Number(snapshot.restart_in ?? 10).toFixed(1);
    renderSettlementHistory(snapshot);
  }
  if (replaying) {
    $('overlay').hidden = true;
    $('statusLine').textContent = `Replay frame ${snapshot.frame_id} · ${replayIndex + 1}/${replayData.snapshots.length}`;
    return;
  }
  $('overlay').hidden = status === 'running' && connected;
  $('overlayStartBtn').hidden = !['waiting', 'ended'].includes(status) || !connected;
  $('overlayStartBtn').disabled = status === 'waiting' && !ready;
  if (!connected) {
    $('overlayKicker').textContent = 'TRANSPORT DISCONNECTED';
    $('overlayTitle').textContent = 'Reconnecting to the engine';
    $('overlayText').textContent = 'The latest received frame remains visible while the viewer reconnects.';
  } else if (status === 'waiting') {
    const online = active.filter(player => player.connected).length;
    $('overlayKicker').textContent = 'AUTOMATIC START';
    $('overlayTitle').textContent = 'Waiting for selected clients';
    $('overlayText').textContent = `${online} / ${active.length} selected clients are online. No preparation click is needed; the match starts as soon as all are connected.`;
    $('overlayStartBtn').textContent = 'Start now →';
  } else if (status === 'paused') {
    $('overlayKicker').textContent = 'SIMULATION PAUSED';
    $('overlayTitle').textContent = 'Physics can wait';
    $('overlayText').textContent = 'Use Resume or press Space to continue from the exact same frame.';
  } else if (status === 'ended') {
    $('overlayKicker').textContent = 'MATCH COMPLETE · PERMANENT HISTORY UPDATED';
    $('overlayTitle').textContent = snapshot.result?.winner_name ? `${snapshot.result.winner_name} wins` : 'Match drawn';
    $('overlayText').textContent = `${snapshot.frame_id} authoritative frames · replay saved · career records and recent settlements below.`;
    $('overlayStartBtn').textContent = 'Restart now →';
  }
  if (connected) setText('statusLine', status === 'ended'
    ? `Settlement saved · automatic restart in ${Number(snapshot.restart_in ?? 10).toFixed(1)} seconds`
    : `Authoritative engine: ${status.toUpperCase()} · all actions validated by frame`);
}

function acceptSnapshot(snapshot) {
  if (snapshot.type !== 'GAME_SNAPSHOT') return;
  diagnostics.snapshot();
  const newlySettled = snapshot.status === 'ended' && lastLive?.status !== 'ended';
  lastLive = snapshot;
  if (newlySettled) loadRankings();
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
    diagnostics.attach(ws);
    if (lastLive) updateUI(lastLive);
  };
  ws.onmessage = event => {
    try {
      const data = JSON.parse(event.data);
      if (diagnostics.handleMessage(data)) return;
      acceptSnapshot(data);
    }
    catch { toast('Received an invalid engine message.'); }
  };
  ws.onclose = () => {
    diagnostics.close();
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

function populateMusicOptions() {
  const select = $('musicTrack');
  for (const track of MUSIC_TRACKS) {
    const option = document.createElement('option');
    option.value = track.id; option.textContent = `${track.label} · ${track.bpm} BPM`;
    select.append(option);
  }
}

function updateAudio() {
  $('muteBtn').textContent = audio.muted ? 'Audio off' : 'Audio on';
  $('muteBtn').setAttribute('aria-pressed', String(audio.muted));
  $('muteBtn').setAttribute('aria-label', audio.muted ? 'Enable music and effects' : 'Mute music and effects');
  $('musicTrack').value = audio.track;
  for (const channel of ['music', 'effects']) {
    const value = Math.round(audio[`${channel}Volume`] * 100);
    $(`${channel}Volume`).value = String(value);
    $(`${channel}VolumeValue`).textContent = `${value}%`;
  }
}

$('startBtn').addEventListener('click', () => sendControl('start'));
$('overlayStartBtn').addEventListener('click', () => sendControl(lastLive?.status === 'ended' ? 'restart' : 'start'));
$('pauseBtn').addEventListener('click', () => sendControl('pause'));
$('restartBtn').addEventListener('click', () => sendControl('restart'));
$('musicTrack').addEventListener('change', async event => {
  await audio.unlock();
  audio.setTrack(event.target.value);
  updateAudio();
});
for (const channel of ['music', 'effects']) {
  $(`${channel}Volume`).addEventListener('input', event => {
    const value = Number(event.target.value);
    audio.setVolume(channel, value / 100);
    $(`${channel}VolumeValue`).textContent = `${value}%`;
  });
}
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
  if (event.code !== 'Space' || ['INPUT', 'BUTTON', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  event.preventDefault();
  if (mode === 'replay') $('replayPlayBtn').click();
  else if (['running', 'paused'].includes(lastLive?.status)) sendControl('pause');
});

async function applyRoster(body) {
  const response = await fetch('/api/roster', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  participantsDirty = false;
  participantSelection = new Set(data.active || []);
  participantRosterKey = '';
  $('participantStatus').textContent = `${data.active.length} entrants applied. Their clients received fresh tank assignments.`;
  toast(`Match restarted with ${data.active.join(', ')}.`);
  return data;
}

$('applyPlayersBtn').addEventListener('click', async () => {
  const button = $('applyPlayersBtn'); button.disabled = true;
  try { await applyRoster({active: [...participantSelection]}); }
  catch (error) { $('participantStatus').textContent = `Participant update failed: ${error.message}`; }
  finally { updateParticipantCount(); }
});
$('resetPlayersBtn').addEventListener('click', () => {
  const names = (lastLive?.roster || []).map(player => player.name);
  participantSelection = new Set(names.slice(0, 4));
  participantsDirty = true;
  participantRosterKey = '';
  if (lastLive) renderParticipantGrid(lastLive);
  $('participantStatus').textContent = 'First four selected locally. Press Apply players & restart to confirm.';
});

let strategyPlayers = {};
let strategyPresets = [];
let selectedPlayer = '';

async function strategyRequest(body) {
  const options = body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {};
  const response = await fetch('/api/strategies', options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function renderPlayerTabs() {
  const tabs = $('playerTabs'); tabs.replaceChildren();
  for (const name of Object.keys(strategyPlayers)) {
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'player-tab'; button.textContent = name;
    button.dataset.player = name;
    button.setAttribute('aria-pressed', String(name === selectedPlayer));
    button.addEventListener('click', () => { selectedPlayer = name; renderPlayerTabs(); renderStrategyEditor(); if (lastLive) updatePlayerConnections(lastLive); });
    tabs.append(button);
  }
  if (lastLive) updatePlayerConnections(lastLive, true);
}

function renderStrategyEditor() {
  const config = strategyPlayers[selectedPlayer];
  if (!config) return;
  $('strategyCode').value = config.code || '';
  $('playerNameInput').value = selectedPlayer;
  if (config.preset && [...$('strategyPreset').options].some(option => option.value === config.preset)) {
    $('strategyPreset').value = config.preset;
  }
  const preset = strategyPresets.find(item => item.id === config.preset);
  $('newPresetName').placeholder = `${selectedPlayer} ${preset?.label || 'Custom'} copy`;
  $('strategyStatus').textContent = `${preset?.label || config.preset || 'Custom'} · ${preset?.description || 'Custom Python decide(state) is active on this client.'}`;
}

function renderPresetOptions(preferred = '') {
  const select = $('strategyPreset');
  const current = preferred || select.value;
  select.replaceChildren();
  const builtIn = document.createElement('optgroup'); builtIn.label = 'Built-in presets';
  const custom = document.createElement('optgroup'); custom.label = 'Custom presets';
  for (const preset of strategyPresets) {
    const option = document.createElement('option'); option.value = preset.id;
    option.textContent = preset.custom ? `${preset.label} · ${preset.id}` : preset.label;
    option.title = preset.description;
    (preset.custom ? custom : builtIn).append(option);
  }
  if (builtIn.children.length) select.append(builtIn);
  if (custom.children.length) select.append(custom);
  if ([...select.options].some(option => option.value === current)) select.value = current;
}

async function loadStrategies() {
  try {
    const data = await strategyRequest();
    strategyPlayers = data.players || {};
    strategyPresets = data.presets || [];
    renderPresetOptions(strategyPlayers[selectedPlayer]?.preset || '');
    if (!strategyPlayers[selectedPlayer]) selectedPlayer = Object.keys(strategyPlayers)[0] || '';
    renderPlayerTabs(); renderStrategyEditor();
  } catch (error) {
    $('strategyStatus').textContent = `Strategy load failed: ${error.message}`;
  }
}

$('loadPresetBtn').addEventListener('click', () => {
  const preset = strategyPresets.find(item => item.id === $('strategyPreset').value);
  if (!preset) return;
  $('strategyCode').value = preset.code;
  $('strategyStatus').textContent = `${preset.label}: ${preset.description} Save to apply this source to the client.`;
});

$('saveStrategyBtn').addEventListener('click', async () => {
  if (!selectedPlayer) return;
  const button = $('saveStrategyBtn'); button.disabled = true;
  const config = {
    enabled: true,
    fire: true,
    code: $('strategyCode').value,
    preset: $('strategyPreset').value,
  };
  try {
    const data = await strategyRequest({player: selectedPlayer, config});
    strategyPlayers = data.players; renderStrategyEditor();
    $('strategyStatus').textContent = `Saved ${selectedPlayer} · Python code sent to the client.`;
    toast(`${selectedPlayer} code updated.`);
  } catch (error) {
    $('strategyStatus').textContent = `Save failed: ${error.message}`;
  } finally { button.disabled = false; }
});

$('saveAsPresetBtn').addEventListener('click', async () => {
  const basePreset = strategyPresets.find(item => item.id === $('strategyPreset').value);
  const label = $('newPresetName').value.trim() || `${selectedPlayer} ${basePreset?.label || 'Custom'} copy`;
  if (!label) { $('strategyStatus').textContent = 'Enter a name before saving this code as a preset.'; return; }
  const button = $('saveAsPresetBtn'); button.disabled = true;
  try {
    const response = await fetch('/api/presets', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({label, description: `Custom strategy saved from ${selectedPlayer}`, code: $('strategyCode').value})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    strategyPresets = data.presets || [];
    renderPresetOptions(data.preset_id);
    $('newPresetName').value = '';
    $('strategyStatus').textContent = `Saved custom preset ${data.preset_id}. It remains available after reload; apply it only when ready.`;
    toast(`Preset ${data.preset_id} saved.`);
  } catch (error) { $('strategyStatus').textContent = `Preset save failed: ${error.message}`; }
  finally { button.disabled = false; }
});

$('resetStrategyBtn').addEventListener('click', async () => {
  if (!selectedPlayer) return;
  try {
    const data = await strategyRequest({player: selectedPlayer, reset: true});
    strategyPlayers = data.players; renderStrategyEditor();
    $('strategyStatus').textContent = `${selectedPlayer} restored to its distinctive slot preset: ${strategyPlayers[selectedPlayer].preset}.`;
  } catch (error) { $('strategyStatus').textContent = `Reset failed: ${error.message}`; }
});

$('renamePlayerBtn').addEventListener('click', async () => {
  if (!selectedPlayer) return;
  const name = $('playerNameInput').value.trim();
  if (!name) { $('strategyStatus').textContent = 'Player name cannot be empty.'; return; }
  try {
    const response = await fetch('/api/players/rename', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({player: selectedPlayer, name})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    selectedPlayer = name; strategyPlayers = data.players;
    participantsDirty = false; participantRosterKey = '';
    renderPlayerTabs(); renderStrategyEditor();
    $('strategyStatus').textContent = `Renamed to ${name}; strategies and permanent history were transferred.`;
    toast(`Player renamed to ${name}.`);
  } catch (error) { $('strategyStatus').textContent = `Rename failed: ${error.message}`; }
});

let rankingsData = {players: [], history: []};
let settlementKey = '';

function historyTime(stamp) {
  const date = new Date(stamp);
  return Number.isNaN(date.getTime()) ? 'Unknown time' : date.toLocaleString();
}

function renderSettlementHistory(snapshot) {
  const names = snapshot.tanks.filter(tank => !tank.fortress).map(tank => tank.name);
  const key = JSON.stringify([names, rankingsData.players.map(player => [player.name, player.matches, player.wins]), rankingsData.history[0]?.id]);
  if (key === settlementKey) return;
  settlementKey = key;
  const records = $('settlementRecords'); records.replaceChildren();
  for (const name of names) {
    const player = rankingsData.players.find(item => item.name === name);
    const item = document.createElement('div'); item.className = 'settlement-record';
    const strong = document.createElement('strong'); strong.textContent = name;
    const small = document.createElement('small');
    const standing = snapshot.result?.standings?.find(item => item.name === name);
    const award = standing ? ` · +${standing.points} pts${standing.placement ? ` (#${standing.placement})` : ''}` : '';
    small.textContent = player
      ? `${player.points || 0} career pts · ${player.matches} matches · ${Math.round(player.win_rate * 100)}% wins · ${player.wins}W / ${player.losses}L · ${player.kills} K${award}`
      : 'No settled matches yet';
    item.append(strong, small); records.append(item);
  }
  const matches = $('matchHistory'); matches.replaceChildren();
  const history = rankingsData.history || [];
  if (!history.length) {
    const item = document.createElement('li'); item.textContent = 'This is the first recorded settlement.'; matches.append(item);
  }
  for (const match of history.slice(0, 4)) {
    const item = document.createElement('li');
    const entry = document.createElement(match.replay_available && match.replay_id ? 'a' : 'div');
    if (match.replay_available && match.replay_id) entry.href = `/history?id=${encodeURIComponent(match.replay_id)}`;
    const strong = document.createElement('strong'); strong.textContent = match.winner_name ? `${match.winner_name} won` : 'Draw';
    const small = document.createElement('small');
    small.textContent = `${historyTime(match.ended_at)} · ${match.reason} · ${match.frames} frames`;
    item.title = (match.players || []).map(player => player.name).join(', ');
    entry.append(strong, small); item.append(entry); matches.append(item);
  }
}

function renderRankingsData() {
  const body = $('rankingsBody'); body.replaceChildren();
  for (const [index, player] of (rankingsData.players || []).entries()) {
    const row = document.createElement('tr');
    for (const value of [index + 1, player.name, player.matches,
      `${Math.round(player.win_rate * 100)}%`, player.points || 0, player.wins, player.losses, player.kills, player.deaths]) {
      const cell = document.createElement('td'); cell.textContent = String(value); row.append(cell);
    }
    body.append(row);
  }
  const historyBody = $('historyBody'); historyBody.replaceChildren();
  if (!rankingsData.history?.length) {
    const row = document.createElement('tr');
    const cell = document.createElement('td'); cell.colSpan = 8; cell.textContent = 'No completed matches have been archived yet.'; row.append(cell); historyBody.append(row);
  }
  for (const match of rankingsData.history || []) {
    const row = document.createElement('tr');
    const players = match.players || [];
    const awards = players.filter(player => player.points > 0)
      .map(player => `${player.name} +${player.points} (#${player.placement})`).join(', ') || '—';
    const values = [historyTime(match.ended_at), match.winner_name || 'Draw', match.reason,
      `${players.length}: ${players.map(player => player.name).join(', ')}`, awards, match.frames, `${Number(match.duration_seconds).toFixed(1)}s`];
    for (const value of values) { const cell = document.createElement('td'); cell.textContent = String(value); row.append(cell); }
    const replayCell = document.createElement('td');
    if (match.replay_available && match.replay_id) {
      const link = document.createElement('a'); link.className = 'history-entry-link';
      link.href = `/history?id=${encodeURIComponent(match.replay_id)}`; link.textContent = 'Play ↗';
      link.setAttribute('aria-label', `Play replay: ${match.winner_name || 'draw'}, ${historyTime(match.ended_at)}`);
      replayCell.append(link);
    } else replayCell.textContent = '—';
    row.append(replayCell);
    historyBody.append(row);
  }
  settlementKey = '';
  if (lastLive?.status === 'ended') renderSettlementHistory(lastLive);
}

async function loadRankings() {
  try {
    const response = await fetch('/api/rankings', {cache: 'no-store'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    rankingsData = await response.json();
    if (!Array.isArray(rankingsData.history)) rankingsData.history = [];
    renderRankingsData();
  } catch (error) { $('settingsStatus').textContent = `Rankings load failed: ${error.message}`; }
}

$('clearHistoryBtn').addEventListener('click', async () => {
  if (!window.confirm('Clear all permanent rankings and recent match history? Replay files will be kept.')) return;
  const button = $('clearHistoryBtn'); button.disabled = true;
  try {
    const response = await fetch('/api/history/clear', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({confirm: 'CLEAR'})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
    rankingsData = data;
    renderRankingsData();
    if (lastLive) { renderStandings(lastLive); renderSettlementHistory(lastLive); }
    $('historyStatus').textContent = 'Rankings and match history cleared; replays were kept.';
    toast('History cleared.');
  } catch (error) { $('historyStatus').textContent = `Clear failed: ${error.message}`; }
  finally { button.disabled = false; }
});

let matchSettings = {};
let baselineSettings = {};
const parameterFields = {
  matchSeconds: 'match_seconds', tickMs: 'tick_ms', maxHp: 'max_hp',
  tankSpeed: 'tank_speed', bulletSpeed: 'bullet_speed', bulletCooldown: 'bullet_cooldown',
  bulletDamage: 'bullet_damage', collisionDamage: 'collision_damage', bulletKnockback: 'bullet_knockback',
  ammoLimit: 'ammo_limit', wallDamageRate: 'wall_damage_rate',
  wallDamageRange: 'wall_damage_range', fortressHp: 'fortress_hp', fortressCooldown: 'fortress_cooldown',
  fortressFinalCooldown: 'fortress_final_cooldown',
  fortressTurnRate: 'fortress_turn_rate',
  ghostCount: 'ghost_count', ghostSpeed: 'ghost_speed', ghostDamage: 'ghost_damage',
  ghostFadeSeconds: 'ghost_fade_seconds', ghostSolidSeconds: 'ghost_solid_seconds',
  ghostHiddenMinSeconds: 'ghost_hidden_min_seconds', ghostHiddenMaxSeconds: 'ghost_hidden_max_seconds',
  ghostCollisionRange: 'ghost_collision_range', ghostHitCooldown: 'ghost_hit_cooldown',
};

function renderMatchSettings() {
  for (const [id, key] of Object.entries(parameterFields)) {
    if (matchSettings[key] !== undefined) $(id).value = matchSettings[key];
  }
  $('ammoInfinite').checked = Boolean(matchSettings.ammo_infinite);
  $('fortressEnabled').checked = Boolean(matchSettings.fortress_enabled);
  $('ammoLimit').disabled = Boolean(matchSettings.ammo_infinite);
  $('engineRate').textContent = `${Math.round(1000 / (matchSettings.tick_ms || 50))} TPS`;
  $('resetSettingsBtn').disabled = !Object.keys(baselineSettings).length;
  diagnostics.setExpectedTps(1000 / (matchSettings.tick_ms || 50));
}

async function loadMatchSettings() {
  try {
    const response = await fetch('/api/settings');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    matchSettings = await response.json();
    baselineSettings = {...matchSettings};
    renderMatchSettings();
  } catch (error) { $('settingsStatus').textContent = `Parameter load failed: ${error.message}`; }
}

async function applyMatchSettings(body) {
  const response = await fetch('/api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  matchSettings = data; renderMatchSettings();
  $('settingsStatus').textContent = 'Parameters applied to the live C++ engine.';
}

$('ammoInfinite').addEventListener('change', () => { $('ammoLimit').disabled = $('ammoInfinite').checked; });
$('saveSettingsBtn').addEventListener('click', async () => {
  const button = $('saveSettingsBtn'); button.disabled = true;
  const body = {ammo_infinite: $('ammoInfinite').checked, fortress_enabled: $('fortressEnabled').checked,
    ghost_count: Number($('ghostCount').value)};
  for (const [id, key] of Object.entries(parameterFields)) body[key] = Number($(id).value);
  try { await applyMatchSettings(body); toast('Match parameters updated.'); }
  catch (error) { $('settingsStatus').textContent = `Apply failed: ${error.message}`; }
  finally { button.disabled = false; }
});
$('resetSettingsBtn').addEventListener('click', async () => {
  if (!Object.keys(baselineSettings).length) return;
  try { await applyMatchSettings({...baselineSettings}); toast('Current server defaults restored.'); }
  catch (error) { $('settingsStatus').textContent = `Reset failed: ${error.message}`; }
});

window.__arenaProbe = () => ({
  ready: Boolean(window.__ARENA_READY__), connected, mode,
  status: (replayData ? replayData.snapshots[replayIndex] : lastLive)?.status,
  frame: (replayData ? replayData.snapshots[replayIndex] : lastLive)?.frame_id,
  muted: audio.muted, musicPlaying: audio.isMusicPlaying(), musicStep: audio.step,
  musicVolume: audio.musicVolume, effectsVolume: audio.effectsVolume,
  musicTrack: audio.track, musicTrackCount: MUSIC_TRACKS.length,
  replayIndex, replayPlaying,
  tankCount: lastLive?.tanks.length || 0,
  effectCount: renderer.effects.length,
  seenEffects: [...renderer.seenEffects],
  activeEffects: [...new Set(renderer.effects.map(effect => effect.kind))],
  selectedPlayer, strategy: selectedPlayer ? strategyPlayers[selectedPlayer] : null,
  presetCount: strategyPresets.length,
  roster: lastLive?.roster || [],
  activePlayers: lastLive?.active_players || [],
  participantSelection: [...participantSelection],
  connectedClients: lastLive?.roster.filter(player => player.connected).length || 0,
  activeConnected: lastLive?.roster.filter(player => player.active && player.connected).length || 0,
  restartIn: lastLive?.restart_in,
  positions: lastLive ? Object.fromEntries(lastLive.tanks.map(tank => [tank.name, [tank.x, tank.y]])) : {},
  tanks: lastLive?.tanks || [], walls: lastLive?.walls || [], settings: matchSettings,
  result: lastLive?.result || null,
  ghosts: lastLive?.ghosts || [],
  defaults: baselineSettings,
  diagnostics: diagnostics.metrics,
  rankingCount: rankingsData.players.length, rankings: rankingsData.players,
  history: rankingsData.history || [],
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
  diagnostics.frame(now);
  renderer.draw(now);
  requestAnimationFrame(frame);
}

populateMusicOptions();
updateAudio();
loadStrategies();
loadMatchSettings();
loadRankings();
connect();
requestAnimationFrame(frame);
// Default is sound on. Start immediately where autoplay is allowed; otherwise
// the existing first-pointer listener unlocks the same default audio state.
audio.unlock().catch(() => {});
