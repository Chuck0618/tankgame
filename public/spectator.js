import { ArenaRenderer } from './renderer.js';
import { ArenaAudio, MUSIC_TRACKS } from './audio.js';
import { ArenaDiagnostics } from './diagnostics.js';

const $ = id => document.getElementById(id);
const COLORS = ['#ff8054', '#b7ec74', '#76a9ff', '#d99aff', '#ffd166', '#5bd8cb', '#ff6e7a', '#a7b5c5'];
const renderer = new ArenaRenderer($('arena'));
const audio = new ArenaAudio('tankArenaSpectator');
const diagnostics = new ArenaDiagnostics(updateDiagnostics);
let latest = null;
let delay = 400;
let lastEventFrame = 0;
let rankingsData = {players: [], history: []};
let historyRevision = null;
let standingsRenderKey = '';
let careerRenderKey = '';

function setText(id, value) {
  const element = $(id);
  const text = String(value);
  if (element.textContent !== text) element.textContent = text;
}

function updateDiagnostics(metrics) {
  setText('spectatorRenderFps', `${metrics.fps.toFixed(0)} FPS`);
  setText('spectatorSnapshotTps', `${metrics.streamTps.toFixed(1)} TPS`);
  setText('spectatorNetworkRtt', metrics.rtt === null ? '-- ms' : `${Math.round(metrics.rtt)} ms`);
  setText('spectatorNetworkJitter', metrics.jitter === null ? '-- ms' : `±${metrics.jitter.toFixed(1)} ms`);
  setText('spectatorNetworkQuality', metrics.quality);
  $('spectatorNetworkQuality').dataset.quality = metrics.quality;
}

function recordFor(name) {
  return rankingsData.players.find(player => player.name === name) || null;
}

function processVisualEvents(snapshot) {
  if (snapshot.frame_id < lastEventFrame) lastEventFrame = 0;
  if (!snapshot.events?.length || snapshot.frame_id <= lastEventFrame) return;
  lastEventFrame = snapshot.frame_id;
  renderer.addEvents(snapshot.events);
  audio.play(snapshot.events);
}

function renderStandings(snapshot) {
  const standings = $('standings');
  const players = snapshot.tanks.filter(tank => !tank.fortress);
  const sorted = [...players].sort((a, b) => Number(b.alive) - Number(a.alive) || b.kills - a.kills || b.hp - a.hp);
  const fortress = snapshot.tanks.find(tank => tank.fortress);
  if (fortress) sorted.push(fortress);
  setText('aliveCount', `${players.filter(tank => tank.alive).length} players alive`);
  const renderKey = JSON.stringify(sorted.map(tank => {
    const record = recordFor(tank.name);
    return [tank.id, tank.name, tank.alive, tank.fortress, tank.connected, tank.kills, tank.hp,
      tank.ammo, tank.ammo_infinite, record?.wins, record?.win_rate];
  }));
  if (renderKey === standingsRenderKey) return;
  standingsRenderKey = renderKey;
  standings.replaceChildren();
  for (const tank of sorted) {
    const row = document.createElement('div');
    row.className = 'standing' + (tank.alive ? '' : ' dead') + (tank.fortress ? ' fortress-row' : '');
    row.dataset.player = tank.name;
    const record = recordFor(tank.name);
    const winRate = record && !tank.fortress ? Number(record.win_rate) : 0;
    row.dataset.winRate = String(winRate);
    row.style.setProperty('--win-rate', `${Math.round(winRate * 1000) / 10}%`);
    const playerColor = tank.fortress ? '#050505' : COLORS[snapshot.tanks.indexOf(tank) % COLORS.length];
    row.style.setProperty('--player-color', playerColor);
    row.title = tank.fortress ? 'Arena hazard · no player record' : `${record?.wins || 0} career wins · ${Math.round(winRate * 100)}% win rate`;

    const name = document.createElement('div'); name.className = 'tank-name';
    const swatch = document.createElement('span'); swatch.className = 'tank-swatch'; swatch.style.background = playerColor;
    const copy = document.createElement('div');
    const strong = document.createElement('strong'); strong.textContent = tank.name;
    const small = document.createElement('small'); small.textContent = !tank.alive ? 'DESTROYED' : tank.fortress ? 'ARENA HAZARD · NOT A PLAYER' : `${tank.id} · ${tank.connected ? 'ONLINE' : 'OFFLINE'}`;
    copy.append(strong, small); name.append(swatch, copy);
    const kills = document.createElement('span'); kills.textContent = tank.fortress ? '—' : tank.kills;
    const hp = document.createElement('span'); hp.textContent = tank.hp;
    const ammo = document.createElement('span'); ammo.textContent = tank.ammo_infinite ? '∞' : tank.ammo;
    row.append(name, kills, hp, ammo); standings.append(row);
  }
}

function renderCareer(snapshot) {
  const key = JSON.stringify([snapshot.frame_id, snapshot.result, rankingsData.players]);
  if (key === careerRenderKey) return;
  careerRenderKey = key;
  const career = $('spectatorCareer'); career.replaceChildren();
  for (const tank of snapshot.tanks.filter(tank => !tank.fortress)) {
    const record = recordFor(tank.name);
    const item = document.createElement('div'); item.className = 'settlement-record';
    const strong = document.createElement('strong'); strong.textContent = tank.name;
    const small = document.createElement('small');
    const standing = snapshot.result?.standings?.find(item => item.name === tank.name);
    const award = standing ? ` · +${standing.points} pts${standing.placement ? ` (#${standing.placement})` : ''}` : '';
    small.textContent = record
      ? `${record.points || 0} career pts · ${record.wins} wins · ${Math.round(record.win_rate * 100)}% · ${record.matches} matches${award}`
      : 'No settled matches yet';
    item.append(strong, small); career.append(item);
  }
}

function renderSettlement(snapshot) {
  const ended = snapshot.status === 'ended';
  $('spectatorSettlement').hidden = !ended;
  if (!ended) return;
  const winnerName = snapshot.result?.winner_name;
  setText('spectatorResultTitle', winnerName ? `${winnerName} wins` : 'Match drawn');
  setText('spectatorResultMeta', `${snapshot.result?.reason || 'complete'} · ${snapshot.frame_id} authoritative frames · permanent records`);
  setText('spectatorRestartSeconds', Number(snapshot.restart_in ?? 10).toFixed(1));
  $('spectatorWinnerShowcase').hidden = !snapshot.result?.winner_id;
  if (snapshot.result?.winner_id) {
    const winner = snapshot.tanks.find(tank => tank.id === snapshot.result.winner_id);
    const color = COLORS[Math.max(0, snapshot.tanks.indexOf(winner)) % COLORS.length];
    $('spectatorWinnerShowcase').style.setProperty('--winner-color', color);
    setText('spectatorWinnerName', winnerName);
    $('spectatorWinnerVehicle').setAttribute('aria-label', `Winning tank: ${winnerName}`);
  }
  renderCareer(snapshot);
}

function historyTime(stamp) {
  const date = new Date(stamp);
  return Number.isNaN(date.getTime()) ? 'Unknown time' : date.toLocaleString();
}

function renderArchive() {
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
}

async function loadRankings() {
  try {
    const response = await fetch('/api/rankings', {cache: 'no-store'});
    if (!response.ok) return;
    rankingsData = await response.json();
    if (!Array.isArray(rankingsData.history)) rankingsData.history = [];
    renderArchive();
    if (latest) { renderStandings(latest); renderSettlement(latest); }
  } catch { /* The live match remains usable if the archive is temporarily unavailable. */ }
}

function render(snapshot) {
  diagnostics.snapshot();
  const previousStatus = latest?.status;
  latest = snapshot;
  if (snapshot.history_revision !== undefined && snapshot.history_revision !== historyRevision) {
    historyRevision = snapshot.history_revision;
    loadRankings();
  }
  renderer.setSnapshot(snapshot);
  processVisualEvents(snapshot);
  setText('timeLeft', snapshot.time_left.toFixed(1));
  setText('frameId', snapshot.frame_id);
  setText('matchStatus', snapshot.status === 'ended'
    ? `Match complete · ${snapshot.result?.winner_name ? snapshot.result.winner_name + ' wins' : 'draw'} · next match in ${Number(snapshot.restart_in ?? 10).toFixed(1)}s`
    : snapshot.status === 'waiting' ? 'Waiting for selected clients · automatic start'
    : snapshot.status === 'paused' ? 'Match paused' : 'Live match');
  renderStandings(snapshot);
  renderSettlement(snapshot);
  if (snapshot.status === 'ended' && previousStatus !== 'ended') loadRankings();
  window.__ARENA_READY__ = true;
}

function populateMusicOptions() {
  const select = $('spectatorMusicTrack');
  for (const track of MUSIC_TRACKS) {
    const option = document.createElement('option');
    option.value = track.id; option.textContent = `${track.label} · ${track.bpm} BPM`;
    select.append(option);
  }
}

function updateAudio() {
  $('spectatorMuteBtn').textContent = audio.muted ? 'Audio off' : 'Audio on';
  $('spectatorMuteBtn').setAttribute('aria-pressed', String(audio.muted));
  $('spectatorMuteBtn').setAttribute('aria-label', audio.muted ? 'Enable spectator music and effects' : 'Mute spectator music and effects');
  $('spectatorMusicTrack').value = audio.track;
  for (const channel of ['music', 'effects']) {
    const value = Math.round(audio[`${channel}Volume`] * 100);
    $(`spectator${channel[0].toUpperCase()}${channel.slice(1)}Volume`).value = String(value);
    $(`spectator${channel[0].toUpperCase()}${channel.slice(1)}VolumeValue`).textContent = `${value}%`;
  }
}

$('spectatorMuteBtn').addEventListener('click', async () => {
  await audio.unlock();
  audio.toggle();
  updateAudio();
  if (!audio.muted) audio.tone(520, .08, 'triangle', .035, 760);
});
$('spectatorMusicTrack').addEventListener('change', async event => {
  await audio.unlock();
  audio.setTrack(event.target.value);
  updateAudio();
});
for (const channel of ['music', 'effects']) {
  const suffix = `${channel[0].toUpperCase()}${channel.slice(1)}Volume`;
  $(`spectator${suffix}`).addEventListener('input', event => {
    const value = Number(event.target.value);
    audio.setVolume(channel, value / 100);
    $(`spectator${suffix}Value`).textContent = `${value}%`;
  });
}
document.addEventListener('pointerdown', () => { audio.unlock(); }, {once: true});

function connect() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/spectator`);
  ws.onopen = () => {
    diagnostics.attach(ws);
    $('connection').classList.add('online'); $('connectionText').textContent = 'Spectator online';
    $('statusLine').textContent = 'Read-only spectator channel · no control messages are accepted';
  };
  ws.onmessage = event => {
    try {
      const data = JSON.parse(event.data);
      if (diagnostics.handleMessage(data)) return;
      if (data.type === 'GAME_SNAPSHOT') render(data);
    }
    catch { $('statusLine').textContent = 'Invalid snapshot received'; }
  };
  ws.onclose = () => {
    diagnostics.close();
    $('connection').classList.remove('online'); $('connectionText').textContent = 'Reconnecting';
    setTimeout(connect, delay); delay = Math.min(4000, reconnectDelay(delay));
  };
}

function reconnectDelay(current) { return Math.min(4000, current * 1.7); }

window.__arenaProbe = () => ({ready: Boolean(window.__ARENA_READY__), status: latest?.status,
  tankCount: latest?.tanks.length || 0, frame: latest?.frame_id,
  effectCount: renderer.effects.length, seenEffects: [...renderer.seenEffects],
  activeEffects: [...new Set(renderer.effects.map(effect => effect.kind))],
  walls: latest?.walls || [], tanks: latest?.tanks || [], rankings: rankingsData.players,
  result: latest?.result || null,
  ghosts: latest?.ghosts || [],
  history: rankingsData.history || [],
  muted: audio.muted, musicPlaying: audio.isMusicPlaying(), musicStep: audio.step,
  musicVolume: audio.musicVolume, effectsVolume: audio.effectsVolume,
  musicTrack: audio.track, musicTrackCount: MUSIC_TRACKS.length,
  settlementVisible: Boolean(latest?.status === 'ended' && !$('spectatorSettlement').hidden),
  diagnostics: diagnostics.metrics});
function frame(now) { diagnostics.frame(now); renderer.draw(now); requestAnimationFrame(frame); }
populateMusicOptions(); updateAudio(); loadRankings(); connect(); requestAnimationFrame(frame);
fetch('/api/settings').then(response => response.json()).then(settings => diagnostics.setExpectedTps(1000 / settings.tick_ms)).catch(() => {});
// Spectators also default to sound on, with a gesture fallback when required.
audio.unlock().catch(() => {});
