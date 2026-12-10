import { ArenaRenderer } from './renderer.js';

const $ = id => document.getElementById(id);
const renderer = new ArenaRenderer($('arena'));
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
let historyData = [];
let replayData = null;
let currentReplayId = '';
let replayIndex = 0;
let replayPlaying = false;
let replayStarted = 0;
let replaySpeed = 1;
let toastTimer = 0;

function toast(message) {
  clearTimeout(toastTimer);
  $('toast').textContent = message;
  $('toast').hidden = false;
  toastTimer = setTimeout(() => { $('toast').hidden = true; }, 3000);
}

function historyTime(stamp) {
  const date = new Date(stamp);
  return Number.isNaN(date.getTime()) ? 'Unknown time' : date.toLocaleString();
}

function replayUrl(id) {
  const url = new URL('/history', location.origin);
  url.searchParams.set('id', String(id));
  return url;
}

function renderHistoryList() {
  const list = $('historyList');
  list.replaceChildren();
  if (!historyData.length) {
    const empty = document.createElement('p'); empty.className = 'history-empty';
    empty.textContent = 'No completed matches have been archived yet.'; list.append(empty); return;
  }
  for (const match of historyData) {
    const available = Boolean(match.replay_available && match.replay_id);
    const entry = document.createElement(available ? 'a' : 'div');
    entry.className = `history-entry${available ? '' : ' unavailable'}${String(match.replay_id) === currentReplayId ? ' active' : ''}`;
    if (available) {
      entry.href = replayUrl(match.replay_id);
      entry.dataset.replayId = String(match.replay_id);
      entry.setAttribute('aria-label', `Play match won by ${match.winner_name || 'draw'}, ${historyTime(match.ended_at)}`);
      entry.addEventListener('click', event => {
        event.preventDefault();
        loadReplay(String(match.replay_id), true);
      });
    }
    const top = document.createElement('div'); top.className = 'entry-top';
    const winner = document.createElement('strong'); winner.textContent = match.winner_name ? `${match.winner_name} won` : 'Draw';
    const play = document.createElement('span'); play.textContent = available ? 'PLAY ↗' : 'NO FILE';
    top.append(winner, play);
    const meta = document.createElement('small'); meta.textContent = `${historyTime(match.ended_at)} · ${match.reason} · ${match.frames} frames`;
    const players = document.createElement('small'); players.className = 'entry-players';
    players.textContent = (match.players || []).map(player => player.name).join(', ');
    entry.append(top, meta, players);
    list.append(entry);
  }
}

function renderStandings() {
  const body = $('replayStandings'); body.replaceChildren();
  const standings = replayData?.result?.standings || [];
  if (!standings.length) {
    const row = document.createElement('tr'); const cell = document.createElement('td');
    cell.colSpan = 6; cell.textContent = 'No settlement table is stored in this replay.'; row.append(cell); body.append(row); return;
  }
  for (const player of standings) {
    const row = document.createElement('tr');
    const values = [player.placement ?? '—', player.name, player.kills ?? 0, player.deaths ?? 0, player.hp ?? 0, player.points ?? 0];
    for (const value of values) { const cell = document.createElement('td'); cell.textContent = String(value); row.append(cell); }
    body.append(row);
  }
}

function renderResult() {
  if (!replayData) return;
  const result = replayData.result || {};
  $('matchReason').textContent = `${result.reason || 'complete'} · ${Number(replayData.snapshots[replayData.snapshots.length - 1]?.time_left ?? 0).toFixed(1)} s left`;
  $('replayWinner').textContent = result.winner_name ? `${result.winner_name} wins` : 'Match drawn';
  $('replayResultMeta').textContent = `${result.reason || 'complete'} · ${replayData.snapshots.length} saved frames · replay ${currentReplayId}`;
  renderStandings();
}

function processReplayEvents(snapshot, index) {
  if (index > 0 && snapshot.events?.length) renderer.addEvents(snapshot.events);
}

function setReplayIndex(index) {
  if (!replayData) return;
  const next = Math.max(0, Math.min(replayData.snapshots.length - 1, index));
  const jumped = Math.abs(next - replayIndex) > 1 || next < replayIndex;
  if (jumped) {
    renderer.previous = null;
    renderer.previousEntities = new Map();
    renderer.effects = [];
  }
  replayIndex = next;
  const snapshot = replayData.snapshots[replayIndex];
  renderer.setSnapshot(snapshot);
  processReplayEvents(snapshot, jumped ? 0 : replayIndex);
  $('replaySeek').value = String(replayIndex);
  $('replayFrame').textContent = `Frame ${snapshot.frame_id} · ${replayIndex + 1} / ${replayData.snapshots.length}`;
  $('replayProgress').textContent = `${Math.round(replayIndex / Math.max(1, replayData.snapshots.length - 1) * 100)}%`;
  $('replayComplete').hidden = replayIndex !== replayData.snapshots.length - 1;
}

function updatePlaybackState() {
  $('replayPlayBtn').textContent = replayPlaying ? 'Pause replay' : (replayIndex >= replayData?.snapshots.length - 1 ? 'Replay again' : 'Play replay');
  $('replayState').textContent = replayPlaying ? `PLAYING ${replaySpeed}×` : 'PAUSED';
}

function setPlaying(value) {
  if (!replayData) return;
  if (value && replayIndex >= replayData.snapshots.length - 1) setReplayIndex(0);
  replayPlaying = value;
  replayStarted = performance.now() - replayIndex * ((replayData.config.tick_ms || 50) / replaySpeed);
  updatePlaybackState();
}

async function copyCurrentLink() {
  if (!currentReplayId) return;
  const link = replayUrl(currentReplayId).href;
  try {
    await navigator.clipboard.writeText(link);
  } catch (_) {
    const field = document.createElement('textarea'); field.value = link;
    field.style.position = 'fixed'; field.style.opacity = '0';
    document.body.appendChild(field); field.select();
    document.execCommand('copy'); field.remove();
  }
  toast('Replay link copied.');
}

async function loadReplay(id, push = false) {
  id = String(id);
  if (!/^\d{1,32}$/.test(id)) {
    $('replayErrorTitle').textContent = 'Invalid replay ID';
    $('replayErrorText').textContent = 'The link does not contain a valid archived match.';
    $('replayError').hidden = false;
    return;
  }
  $('replayLoading').hidden = false;
  $('replayError').hidden = true;
  $('replayComplete').hidden = true;
  setPlaying(false);
  try {
    const response = await fetch(`/api/replays/${id}`, {cache: 'no-store'});
    if (response.status === 404) throw new Error('This replay file could not be found. It may have been removed from the server.');
    if (!response.ok) throw new Error(`Replay request failed with HTTP ${response.status}.`);
    const data = await response.json();
    if (data.format !== 'tank-arena-replay-v1' || !Array.isArray(data.snapshots) || !data.snapshots.length) throw new Error('The replay data is invalid.');
    replayData = data;
    currentReplayId = id;
    replayIndex = 0;
    renderer.previous = null;
    renderer.current = null;
    renderer.previousEntities = new Map();
    renderer.effects = [];
    $('replaySeek').max = String(data.snapshots.length - 1);
    $('replaySeek').disabled = false;
    $('replaySpeed').disabled = false;
    $('replayPlayBtn').disabled = false;
    $('stepBackBtn').disabled = false;
    $('stepForwardBtn').disabled = false;
    $('copyLinkBtn').disabled = false;
    $('replayTitle').textContent = `${data.result?.winner_name ? `${data.result.winner_name} wins` : 'Match drawn'} · ${data.snapshots.length} frames`;
    $('replayId').textContent = `#${id}`;
    $('replayLoading').hidden = true;
    setReplayIndex(0);
    renderResult();
    renderHistoryList();
    const url = replayUrl(id);
    if (push) history.pushState({id}, '', url); else history.replaceState({id}, '', url);
    setPlaying(!reducedMotion);
    window.__ARENA_READY__ = true;
  } catch (error) {
    replayData = null;
    currentReplayId = '';
    $('replayLoading').hidden = true;
    $('replayErrorTitle').textContent = 'Replay unavailable';
    $('replayErrorText').textContent = `${error.message} Choose another archived match from the list.`;
    $('replayError').hidden = false;
    $('copyLinkBtn').disabled = true;
    renderHistoryList();
  }
}

async function loadHistory() {
  try {
    const response = await fetch('/api/history', {cache: 'no-store'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    historyData = Array.isArray(data.history) ? data.history : [];
    renderHistoryList();
    const params = new URLSearchParams(location.search);
    const requested = params.get('id') || '';
    if (/^\d{1,32}$/.test(requested)) {
      await loadReplay(requested, false);
    } else {
      const latest = historyData.find(match => match.replay_available && match.replay_id);
      if (latest) await loadReplay(String(latest.replay_id), false);
      else {
        $('replayLoading').hidden = true;
        $('replayErrorTitle').textContent = 'No replay is available yet';
        $('replayErrorText').textContent = 'Completed matches will appear here after the next settlement.';
        $('replayError').hidden = false;
      }
    }
  } catch (error) {
    $('replayLoading').hidden = true;
    $('replayErrorTitle').textContent = 'History could not be loaded';
    $('replayErrorText').textContent = `${error.message} Reload the page to try again.`;
    $('replayError').hidden = false;
  }
}

$('replayPlayBtn').addEventListener('click', () => setPlaying(!replayPlaying));
$('stepBackBtn').addEventListener('click', () => { setPlaying(false); setReplayIndex(replayIndex - 1); updatePlaybackState(); });
$('stepForwardBtn').addEventListener('click', () => { setPlaying(false); setReplayIndex(replayIndex + 1); updatePlaybackState(); });
$('replaySeek').addEventListener('input', event => { setPlaying(false); setReplayIndex(Number(event.target.value)); updatePlaybackState(); });
$('replaySpeed').addEventListener('change', event => {
  replaySpeed = Number(event.target.value) || 1;
  replayStarted = performance.now() - replayIndex * ((replayData?.config.tick_ms || 50) / replaySpeed);
  updatePlaybackState();
});
$('replayAgainBtn').addEventListener('click', () => setPlaying(true));
$('copyLinkBtn').addEventListener('click', copyCurrentLink);
window.addEventListener('popstate', () => {
  const id = new URLSearchParams(location.search).get('id') || '';
  if (/^\d{1,32}$/.test(id) && id !== currentReplayId) loadReplay(id, false);
});
document.addEventListener('visibilitychange', () => { if (document.hidden) setPlaying(false); });

function frame(now) {
  if (replayData && replayPlaying) {
    const tick = (replayData.config.tick_ms || 50) / replaySpeed;
    const index = Math.floor((now - replayStarted) / tick);
    if (index !== replayIndex) setReplayIndex(index);
    if (replayIndex >= replayData.snapshots.length - 1) setPlaying(false);
  }
  renderer.draw(now);
  requestAnimationFrame(frame);
}

window.__historyProbe = () => ({
  ready: Boolean(window.__ARENA_READY__), replayId: currentReplayId, replayIndex, replayPlaying,
  replaySpeed, historyCount: historyData.length, replayCount: replayData?.snapshots.length || 0,
  url: location.href, hasError: !$('replayError').hidden,
});

loadHistory();
requestAnimationFrame(frame);
