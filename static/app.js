const state = { roomId: null, playerKey: null, poller: null, room: null };

const $ = (id) => document.getElementById(id);

function cookieName(roomId) { return `ludo_player_key_${roomId}`; }

function readCookie(name) {
  return document.cookie.split('; ').find((row) => row.startsWith(`${name}=`))?.split('=')[1] || '';
}

function writeCookie(name, value) {
  document.cookie = `${name}=${value}; max-age=${6 * 60 * 60}; path=/; SameSite=Lax`;
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || '请求失败');
  return data;
}

function saveSession(roomId, playerKey) {
  state.roomId = roomId;
  state.playerKey = playerKey;
  writeCookie(cookieName(roomId), playerKey);
  window.location.hash = roomId;
}

function pieceLabel(position) {
  if (position < 0) return '停机坪';
  if (position === 57) return '已到达';
  return `第 ${position} 步`;
}

function render(room) {
  state.room = room;
  $('game').classList.remove('hidden');
  $('roomId').textContent = room.room_id;
  $('die').textContent = room.die ? `🎲 ${room.die}` : '';

  const yourTurn = room.viewer && room.current_turn === room.viewer && !room.winner;
  $('rollDie').disabled = !yourTurn || !!room.die || !room.started;

  if (room.winner) {
    $('status').textContent = `${room.winner} 获胜！`;
  } else if (!room.started) {
    $('status').textContent = '等待第二位玩家加入，把房间号发给朋友吧。';
  } else {
    $('status').textContent = `当前回合：${room.current_turn}${yourTurn ? '（你）' : ''}`;
  }

  $('players').innerHTML = room.players.map((player) => {
    const movable = player.you && yourTurn && room.die;
    const pieces = player.pieces.map((piece, index) => {
      const canStart = piece < 0 && room.die === 6;
      const canAdvance = piece >= 0 && piece < 57 && piece + room.die <= 57;
      const canMove = movable && (canStart || canAdvance);
      return `<button class="piece ${canMove ? 'ready' : ''}" ${canMove ? '' : 'disabled'} data-piece="${index}">棋子 ${index + 1}<br>${pieceLabel(piece)}</button>`;
    }).join('');
    return `<article class="player ${player.color}"><h2>${player.color}${player.you ? '（你）' : ''}</h2><div class="pieces">${pieces}</div></article>`;
  }).join('');
}

async function refresh() {
  if (!state.roomId) return;
  const data = await api(`/api/rooms/${state.roomId}?player_key=${encodeURIComponent(state.playerKey || '')}`);
  render(data.room);
}

function startPolling() {
  clearInterval(state.poller);
  state.poller = setInterval(() => refresh().catch(console.warn), 1500);
}

$('createRoom').addEventListener('click', async () => {
  try {
    const data = await api('/api/rooms', { method: 'POST' });
    saveSession(data.room.room_id, data.player_key);
    render(data.room);
    startPolling();
  } catch (error) { alert(error.message); }
});

$('joinForm').addEventListener('submit', async (event) => {
  event.preventDefault();
  const roomId = $('roomInput').value.trim().toUpperCase();
  if (!roomId) return;
  try {
    const playerKey = readCookie(cookieName(roomId));
    const data = await api(`/api/rooms/${roomId}/join`, {
      method: 'POST',
      body: JSON.stringify({ player_key: playerKey }),
    });
    saveSession(data.room.room_id, data.player_key);
    render(data.room);
    startPolling();
  } catch (error) { alert(error.message); }
});

$('rollDie').addEventListener('click', async () => {
  try {
    const data = await api(`/api/rooms/${state.roomId}/roll`, {
      method: 'POST',
      body: JSON.stringify({ player_key: state.playerKey }),
    });
    render(data.room);
  } catch (error) { alert(error.message); }
});

$('players').addEventListener('click', async (event) => {
  const button = event.target.closest('[data-piece]');
  if (!button) return;
  try {
    const data = await api(`/api/rooms/${state.roomId}/move`, {
      method: 'POST',
      body: JSON.stringify({ player_key: state.playerKey, piece: Number(button.dataset.piece) }),
    });
    render(data.room);
  } catch (error) { alert(error.message); }
});

$('copyRoom').addEventListener('click', async () => {
  await navigator.clipboard.writeText(state.roomId);
});

window.addEventListener('load', async () => {
  const roomId = window.location.hash.replace('#', '').toUpperCase();
  if (!roomId) return;
  $('roomInput').value = roomId;
  const playerKey = readCookie(cookieName(roomId));
  if (!playerKey) return;
  state.roomId = roomId;
  state.playerKey = playerKey;
  try { await refresh(); startPolling(); } catch (error) { console.warn(error); }
});
