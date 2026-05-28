"""Browser teacher cabinet — HTML pages."""
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()

_CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f8fafc;color:#0f172a;font-size:15px;line-height:1.5}
a{color:#1e3a5f;text-decoration:none}
button{cursor:pointer}
.wrap{max-width:960px;margin:0 auto;padding:16px}
/* Header */
.header{background:#1e3a5f;color:#fff;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;margin-bottom:20px;border-radius:10px}
.header h1{font-size:18px;font-weight:700}
.header .user-info{font-size:13px;opacity:.8}
.btn-logout{background:rgba(255,255,255,.15);border:none;color:#fff;padding:6px 14px;border-radius:6px;font-size:13px}
.btn-logout:hover{background:rgba(255,255,255,.25)}
/* Tabs */
.tabs{display:flex;gap:8px;margin-bottom:16px}
.tab{padding:8px 18px;border-radius:8px;border:1px solid #e2e8f0;background:#fff;font-size:14px;font-weight:500;color:#475569}
.tab:hover,.tab.active{background:#1e3a5f;color:#fff;border-color:#1e3a5f}
/* List */
.ticket-list{display:flex;flex-direction:column;gap:8px}
.ticket-item{background:#fff;border:1px solid #e2e8f0;border-radius:8px;padding:14px 16px;cursor:pointer;display:flex;justify-content:space-between;align-items:center}
.ticket-item:hover{border-color:#1e3a5f}
.ticket-item .num{font-weight:700;font-size:13px;color:#1e3a5f;min-width:80px}
.ticket-item .cat{flex:1;padding:0 12px;color:#334155}
.ticket-item .badge{font-size:12px;padding:3px 8px;border-radius:12px;font-weight:600}
.badge-new{background:#dbeafe;color:#1d4ed8}
.badge-in_progress{background:#dcfce7;color:#15803d}
.badge-awaiting_clarification{background:#fef9c3;color:#92400e}
.badge-assigned{background:#ede9fe;color:#5b21b6}
.badge-closed{background:#f1f5f9;color:#64748b}
/* Detail */
.detail{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:20px}
.detail h2{font-size:17px;font-weight:700;margin-bottom:4px}
.detail .meta{font-size:13px;color:#64748b;margin-bottom:16px}
.detail .body{background:#f8fafc;border-radius:6px;padding:12px;margin-bottom:16px;white-space:pre-wrap;font-size:14px}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:16px}
.btn{padding:8px 16px;border-radius:7px;border:none;font-size:14px;font-weight:500}
.btn-primary{background:#1e3a5f;color:#fff}
.btn-primary:hover{background:#16305a}
.btn-secondary{background:#e2e8f0;color:#334155}
.btn-secondary:hover{background:#cbd5e1}
.btn-danger{background:#fee2e2;color:#991b1b}
.btn-danger:hover{background:#fecaca}
.btn-back{background:none;border:none;color:#64748b;font-size:13px;padding:0;margin-bottom:12px}
.btn-back:hover{color:#1e3a5f}
/* History */
.history{margin-top:16px}
.history h3{font-size:14px;font-weight:600;color:#475569;margin-bottom:8px}
.history-item{font-size:13px;color:#475569;padding:6px 0;border-bottom:1px solid #f1f5f9}
/* Input panel */
.input-panel{margin-top:16px;background:#f8fafc;border-radius:8px;padding:14px}
.input-panel label{font-size:13px;font-weight:600;color:#334155;display:block;margin-bottom:6px}
.input-panel textarea{width:100%;padding:8px;border:1px solid #e2e8f0;border-radius:6px;font-size:14px;font-family:inherit;resize:vertical;min-height:80px}
.input-panel select{width:100%;padding:8px;border:1px solid #e2e8f0;border-radius:6px;font-size:14px;font-family:inherit;margin-bottom:8px}
.input-panel .row{display:flex;gap:8px;margin-top:8px}
.empty{text-align:center;color:#94a3b8;padding:40px;font-size:14px}
.error{background:#fee2e2;color:#991b1b;padding:10px 14px;border-radius:7px;font-size:14px;margin-bottom:12px}
.loading{text-align:center;color:#94a3b8;padding:40px}
/* Chat */
.chat-panel{margin-top:20px;border-top:1px solid #e2e8f0;padding-top:16px}
.chat-panel h3{font-size:14px;font-weight:600;color:#475569;margin-bottom:8px}
.chat-msgs{max-height:280px;overflow-y:auto;display:flex;flex-direction:column;gap:8px;padding:4px 0;margin-bottom:10px}
.chat-msg{padding:8px 12px;border-radius:10px;max-width:80%;word-break:break-word;font-size:13px}
.chat-msg-mine{background:#1e3a5f;color:#fff;align-self:flex-end;border-bottom-right-radius:3px}
.chat-msg-other{background:#f1f5f9;color:#0f172a;align-self:flex-start;border-bottom-left-radius:3px}
.chat-msg-meta{font-size:11px;opacity:.65;margin-bottom:2px}
.chat-msg-text{line-height:1.4;white-space:pre-wrap}
.chat-input-row{display:flex;gap:8px;align-items:flex-end}
.chat-input-row textarea{flex:1;padding:8px;border:1px solid #e2e8f0;border-radius:6px;font-size:13px;font-family:inherit;resize:none}
.chat-input-row button{padding:8px 14px;white-space:nowrap}
.chat-empty{font-size:13px;color:#94a3b8;text-align:center;padding:12px 0}
.chat-closed{font-size:13px;color:#94a3b8;padding:4px 0}
/* Login page */
.login-wrap{max-width:380px;margin:80px auto;padding:20px}
.login-card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:32px}
.login-card h1{font-size:20px;font-weight:700;color:#1e3a5f;margin-bottom:6px}
.login-card .sub{font-size:14px;color:#64748b;margin-bottom:24px}
.login-card input{width:100%;padding:10px 12px;border:1px solid #e2e8f0;border-radius:7px;font-size:15px;font-family:inherit;margin-bottom:12px}
.login-card input:focus{outline:none;border-color:#1e3a5f}
.btn-full{width:100%;padding:11px;border-radius:7px;border:none;background:#1e3a5f;color:#fff;font-size:15px;font-weight:600}
.btn-full:hover{background:#16305a}
.btn-full:disabled{opacity:.5;cursor:not-allowed}
.waiting{text-align:center;padding:16px 0}
.waiting .spinner{font-size:28px;display:block;margin-bottom:12px}
.waiting p{font-size:14px;color:#475569}
"""

_LOGIN_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Вход — AskRTU</title>
<style>{css}</style>
</head>
<body>
<div class="login-wrap">
  <div class="login-card">
    <h1>Кабинет преподавателя</h1>
    <p class="sub">Введите номер телефона, привязанный к вашему аккаунту Max. Вы получите запрос подтверждения в боте.</p>

    <div id="error" class="error" style="display:none"></div>

    <div id="form-section">
      <input type="tel" id="phone" placeholder="+7 999 123-45-67" autocomplete="tel">
      <button class="btn-full" id="submit-btn" onclick="startLogin()">Запросить вход</button>
    </div>

    <div id="waiting-section" class="waiting" style="display:none">
      <span class="spinner">⏳</span>
      <p><strong>Ожидание подтверждения</strong></p>
      <p>Откройте бот AskRTU и нажмите «Подтвердить вход».</p>
      <br>
      <button class="btn btn-secondary" onclick="cancelWaiting()">Отмена</button>
    </div>
  </div>
</div>

<script>
let pollInterval = null;
let loginToken = null;

async function startLogin() {
  const phone = document.getElementById('phone').value.trim();
  if (!phone) { showError('Введите номер телефона'); return; }

  const btn = document.getElementById('submit-btn');
  btn.disabled = true;
  hideError();

  try {
    const r = await fetch('/api/teacher-browser-auth/start', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({phone}),
    });
    if (r.status === 429) { showError('Слишком много попыток. Попробуйте позже.'); btn.disabled = false; return; }
    if (!r.ok) { showError('Ошибка сервера. Попробуйте позже.'); btn.disabled = false; return; }
    const data = await r.json();
    loginToken = data.token;
    document.getElementById('form-section').style.display = 'none';
    document.getElementById('waiting-section').style.display = 'block';
    pollInterval = setInterval(pollStatus, 2000);
  } catch(e) {
    showError('Ошибка соединения. Попробуйте позже.');
    btn.disabled = false;
  }
}

async function pollStatus() {
  if (!loginToken) return;
  try {
    const r = await fetch('/api/teacher-browser-auth/status?token=' + encodeURIComponent(loginToken));
    if (!r.ok) return;
    const data = await r.json();
    if (data.status === 'confirmed') {
      clearInterval(pollInterval);
      window.location.href = '/teacher';
    } else if (data.status === 'declined') {
      clearInterval(pollInterval);
      cancelWaiting();
      showError('Вход отклонён в боте.');
    } else if (data.status === 'expired') {
      clearInterval(pollInterval);
      cancelWaiting();
      showError('Время ожидания истекло. Попробуйте ещё раз.');
    }
  } catch(e) {}
}

function cancelWaiting() {
  if (pollInterval) { clearInterval(pollInterval); pollInterval = null; }
  loginToken = null;
  document.getElementById('form-section').style.display = 'block';
  document.getElementById('submit-btn').disabled = false;
  document.getElementById('waiting-section').style.display = 'none';
}

function showError(msg) { const e = document.getElementById('error'); e.textContent = msg; e.style.display = 'block'; }
function hideError() { document.getElementById('error').style.display = 'none'; }

document.getElementById('phone').addEventListener('keydown', e => { if (e.key === 'Enter') startLogin(); });
</script>
</body>
</html>
""".replace("{css}", _CSS)


_CABINET_HTML = """<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Кабинет преподавателя — AskRTU</title>
<style>{css}</style>
</head>
<body>
<div class="wrap">
  <div class="header">
    <h1>AskRTU — Кабинет преподавателя</h1>
    <div style="display:flex;align-items:center;gap:12px">
      <span class="user-info" id="user-name"></span>
      <button class="btn-logout" onclick="logout()">Выйти</button>
    </div>
  </div>

  <div id="main">
    <div class="tabs">
      <button class="tab active" onclick="switchTab('queue',this)">📥 Очередь</button>
      <button class="tab" onclick="switchTab('active',this)">🔄 Активные</button>
      <button class="tab" onclick="switchTab('closed',this)">✅ Закрытые</button>
    </div>

    <div id="list-view">
      <div id="ticket-list" class="ticket-list">
        <div class="loading">Загрузка...</div>
      </div>
    </div>

    <div id="detail-view" style="display:none">
      <button class="btn-back" onclick="backToList()">← Назад к списку</button>
      <div class="detail" id="detail-content"></div>
    </div>
  </div>
</div>

<script>
const STATUS_LABELS = {
  new: 'Новый', in_progress: 'В работе',
  awaiting_clarification: 'Ожидает уточнения',
  assigned: 'Назначено', closed: 'Закрыт'
};
const OUTCOME_LABELS = {
  resolved: 'Решено', redirected: 'Перенаправлено',
  rejected: 'Отказано', consultation_scheduled: 'Консультация назначена'
};
const ACTION_LABELS = {
  accept: 'Принять в работу',
  answer: 'Ответить',
  clarify: 'Запросить уточнение',
  close: 'Закрыть',
  consultation_offer: 'Предложить консультацию',
  consultation_close_now: 'Закрыть консультацию',
};
const CLARIFICATION_TYPES = {
  description: 'Описание проблемы', files: 'Файлы/скриншоты',
  credentials: 'Учётные данные', timing: 'Сроки', other: 'Другое'
};

let currentTab = 'queue';
let currentTicketId = null;
let inputMode = null; // 'answer' | 'clarify' | 'close' | 'consult'

async function api(path, opts) {
  const r = await fetch(path, {credentials:'include', ...opts});
  if (r.status === 401) { window.location.href = '/teacher/login'; throw new Error('auth'); }
  return r;
}

async function init() {
  try {
    // Verify auth by fetching queue; on 401 redirected automatically
    await loadTab('queue');
  } catch(e) {
    if (e.message !== 'auth') console.error(e);
  }
}

async function loadTab(tab) {
  currentTab = tab;
  const endpoints = {queue:'/api/queue', active:'/api/tickets/active', closed:'/api/tickets/closed'};
  const listEl = document.getElementById('ticket-list');
  listEl.innerHTML = '<div class="loading">Загрузка...</div>';

  const r = await api(endpoints[tab]);
  const tickets = await r.json();
  renderList(tickets);
}

function renderList(tickets) {
  const el = document.getElementById('ticket-list');
  if (!tickets.length) { el.innerHTML = '<div class="empty">Нет обращений</div>'; return; }
  el.innerHTML = tickets.map(t => `
    <div class="ticket-item" onclick="openTicket(${t.id})">
      <span class="num">${t.number}</span>
      <span class="cat">${esc(t.category)} — ${esc(t.teacher_name || '')}</span>
      <span class="badge badge-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
    </div>`).join('');
}

async function openTicket(id) {
  currentTicketId = id;
  inputMode = null;
  document.getElementById('list-view').style.display = 'none';
  document.getElementById('detail-view').style.display = 'block';
  document.getElementById('detail-content').innerHTML = '<div class="loading">Загрузка...</div>';

  const r = await api('/api/tickets/' + id);
  const t = await r.json();
  renderDetail(t);
}

function renderDetail(t) {
  const actions = (t.actions || []).filter(a => ACTION_LABELS[a]);
  const actionBtns = actions.map(a => {
    let cls = 'btn btn-primary';
    if (a === 'close' || a === 'consultation_close_now') cls = 'btn btn-danger';
    return `<button class="${cls}" onclick="handleAction('${a}',${t.id})">${ACTION_LABELS[a]}</button>`;
  }).join('');

  const historyHtml = (t.history || []).slice(-5).map(h =>
    `<div class="history-item">${formatTs(h.ts)} — ${esc(h.action)}${h.detail ? ': '+esc(h.detail) : ''}</div>`
  ).join('');

  const clarHtml = (t.clarifications || []).map(c => {
    const types = c.type_labels.join(', ');
    const ans = c.answer_text ? `<br><em>Ответ: ${esc(c.answer_text)}</em>` : '';
    return `<div class="history-item">Уточнение [${esc(types)}]${c.comment ? ': '+esc(c.comment) : ''}${ans}</div>`;
  }).join('');

  const consultHtml = t.consultation ? `
    <div style="margin-top:12px;padding:10px;background:#ede9fe;border-radius:7px;font-size:13px">
      <strong>Консультация:</strong> ${t.consultation.status}
      ${t.consultation.chosen_slot ? ' — ' + esc(t.consultation.chosen_slot) : ''}
      ${t.consultation.slots ? '<br>Слоты: ' + t.consultation.slots.map(esc).join(', ') : ''}
    </div>` : '';

  document.getElementById('detail-content').innerHTML = `
    <h2>${esc(t.number)} — ${esc(t.category)}</h2>
    <div class="meta">Статус: ${STATUS_LABELS[t.status] || t.status}${t.outcome ? ' · '+OUTCOME_LABELS[t.outcome] : ''} · ${formatTs(t.created_at)}</div>
    <div class="body">${esc(t.text)}</div>
    ${consultHtml}
    <div id="error-detail" class="error" style="display:none"></div>
    <div class="actions">${actionBtns}</div>
    <div id="input-area"></div>
    ${clarHtml || historyHtml ? `
    <div class="history">
      <h3>История</h3>
      ${clarHtml}${historyHtml}
    </div>` : ''}
    <div class="chat-panel">
      <h3>💬 Чат</h3>
      <div class="chat-msgs" id="chat-msgs"></div>
      ${t.status !== 'closed' ? `
      <div class="chat-input-row">
        <textarea id="chat-ta" rows="2" placeholder="Напишите сообщение…"></textarea>
        <button class="btn btn-primary" id="chat-send-btn">→</button>
      </div>` : '<div class="chat-closed">Обращение закрыто — отправка сообщений недоступна</div>'}
    </div>
  `;
  startChat(t.id, t.status !== 'closed');
}

async function handleAction(action, id) {
  inputMode = action;
  const area = document.getElementById('input-area');

  if (action === 'accept') {
    await doAction(id, 'accept', null);
  } else if (action === 'answer') {
    area.innerHTML = `
      <div class="input-panel">
        <label>Ответ студенту</label>
        <textarea id="action-text" placeholder="Введите ответ..."></textarea>
        <div class="row">
          <button class="btn btn-primary" onclick="submitAnswer(${id})">Отправить</button>
          <button class="btn btn-secondary" onclick="cancelInput()">Отмена</button>
        </div>
      </div>`;
  } else if (action === 'clarify') {
    const types = Object.entries(CLARIFICATION_TYPES).map(([k,v]) =>
      `<label style="display:flex;align-items:center;gap:6px;font-size:14px;margin-bottom:4px">
        <input type="checkbox" name="ctype" value="${k}"> ${v}</label>`).join('');
    area.innerHTML = `
      <div class="input-panel">
        <label>Что уточнить?</label>
        ${types}
        <label style="margin-top:8px">Комментарий (необязательно)</label>
        <textarea id="action-text" placeholder="Дополнительные детали..."></textarea>
        <div class="row">
          <button class="btn btn-primary" onclick="submitClarify(${id})">Запросить</button>
          <button class="btn btn-secondary" onclick="cancelInput()">Отмена</button>
        </div>
      </div>`;
  } else if (action === 'close') {
    area.innerHTML = `
      <div class="input-panel">
        <label>Итог закрытия</label>
        <select id="outcome-select">
          <option value="resolved">Решено</option>
          <option value="redirected">Перенаправлено</option>
          <option value="rejected">Отказано</option>
          <option value="consultation_scheduled">Консультация назначена</option>
        </select>
        <label>Причина/комментарий (необязательно)</label>
        <textarea id="action-text" placeholder="Добавьте пояснение..."></textarea>
        <div class="row">
          <button class="btn btn-danger" onclick="submitClose(${id})">Закрыть обращение</button>
          <button class="btn btn-secondary" onclick="cancelInput()">Отмена</button>
        </div>
      </div>`;
  } else if (action === 'consultation_offer') {
    area.innerHTML = `
      <div class="input-panel">
        <label>Предложите слоты для консультации (по одному на строку)</label>
        <textarea id="action-text" placeholder="Пятница 16:00&#10;Суббота 11:00"></textarea>
        <div class="row">
          <button class="btn btn-primary" onclick="submitConsult(${id})">Предложить</button>
          <button class="btn btn-secondary" onclick="cancelInput()">Отмена</button>
        </div>
      </div>`;
  } else if (action === 'consultation_close_now') {
    await doAction(id, 'consultation/close-now', null);
  }
}

async function submitAnswer(id) {
  const text = document.getElementById('action-text').value.trim();
  if (!text) return;
  await doAction(id, 'answer', {text});
}

async function submitClarify(id) {
  const checked = [...document.querySelectorAll('input[name=ctype]:checked')].map(el => el.value);
  if (!checked.length) { showDetailError('Выберите хотя бы один тип уточнения'); return; }
  const comment = document.getElementById('action-text').value.trim() || null;
  await doAction(id, 'clarify', {types: checked, comment});
}

async function submitClose(id) {
  const outcome = document.getElementById('outcome-select').value;
  const reason = document.getElementById('action-text').value.trim() || null;
  await doAction(id, 'close', {outcome, reason});
}

async function submitConsult(id) {
  const raw = document.getElementById('action-text').value.trim();
  if (!raw) return;
  const slots = raw.split('\\n').map(s => s.trim()).filter(Boolean);
  await doAction(id, 'consultation/offer', {slots});
}

async function doAction(id, action, body) {
  hideDetailError();
  try {
    const opts = {method:'POST', credentials:'include',
      headers: body ? {'Content-Type':'application/json'} : {},
      body: body ? JSON.stringify(body) : undefined};
    const r = await api('/api/tickets/' + id + '/' + action, opts);
    if (!r.ok) {
      const err = await r.json().catch(() => ({detail: 'Ошибка'}));
      showDetailError(err.detail || 'Ошибка');
      return;
    }
    const t = await r.json();
    renderDetail(t);
  } catch(e) {
    if (e.message !== 'auth') showDetailError('Ошибка соединения');
  }
}

function cancelInput() { document.getElementById('input-area').innerHTML = ''; }
function showDetailError(msg) { const e = document.getElementById('error-detail'); if(e){e.textContent=msg;e.style.display='block';} }
function hideDetailError() { const e = document.getElementById('error-detail'); if(e) e.style.display='none'; }

function backToList() {
  document.getElementById('detail-view').style.display = 'none';
  document.getElementById('list-view').style.display = 'block';
  loadTab(currentTab);
}

function switchTab(tab, el) {
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  el.classList.add('active');
  loadTab(tab);
}

async function logout() {
  await fetch('/api/teacher-browser-auth/logout', {method:'POST', credentials:'include'});
  window.location.href = '/teacher/login';
}

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}
function formatTs(iso) {
  if (!iso) return '';
  try { return new Date(iso).toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}); }
  catch { return iso; }
}

// ── Chat ────────────────────────────────────────────────────────────
let chatTicketId = null;
let chatLastId = null;
let chatSending = false;
let chatPollTimeout = null;
let chatMyId = null;

async function loadMyId() {
  try {
    const r = await api('/api/me');
    const me = await r.json();
    chatMyId = me.user_id;
  } catch(e) {}
}
loadMyId();

function chatMsgHtml(msg) {
  const isMine = msg.sender_user_id === chatMyId;
  const author = isMine ? 'Вы' : 'Студент';
  const ts = formatTs(msg.created_at);
  return `<div class="chat-msg ${isMine ? 'chat-msg-mine' : 'chat-msg-other'}">
    <div class="chat-msg-meta">${esc(author)} · ${ts}</div>
    <div class="chat-msg-text">${esc(msg.text)}</div>
  </div>`;
}

function startChat(ticketId, canWrite) {
  chatTicketId = ticketId;
  chatLastId = null;
  if (chatPollTimeout) { clearTimeout(chatPollTimeout); chatPollTimeout = null; }

  const msgsEl = document.getElementById('chat-msgs');
  if (!msgsEl) return;
  msgsEl.innerHTML = '<div class="chat-empty">Загрузка…</div>';

  function appendMsgs(msgs) {
    const emptyEl = msgsEl.querySelector('.chat-empty');
    if (emptyEl) emptyEl.remove();
    for (const m of msgs) {
      msgsEl.insertAdjacentHTML('beforeend', chatMsgHtml(m));
      chatLastId = m.id;
    }
    msgsEl.scrollTop = msgsEl.scrollHeight;
  }

  function schedulePoll() {
    chatPollTimeout = setTimeout(async () => {
      if (chatTicketId !== ticketId) return;
      try {
        const url = '/api/tickets/' + ticketId + '/messages?limit=20' + (chatLastId ? '&since_id=' + chatLastId : '');
        const r = await api(url);
        if (!r.ok || chatTicketId !== ticketId) return;
        const data = await r.json();
        if (data.messages.length) appendMsgs(data.messages);
      } catch(e) {}
      if (chatTicketId === ticketId) schedulePoll();
    }, 4000);
  }

  api('/api/tickets/' + ticketId + '/messages?limit=30').then(async r => {
    if (!r.ok || chatTicketId !== ticketId) return;
    const data = await r.json();
    const el = document.getElementById('chat-msgs');
    if (!el) return;
    el.innerHTML = '';
    if (!data.messages.length) {
      el.innerHTML = '<div class="chat-empty">Сообщений пока нет</div>';
    } else {
      appendMsgs(data.messages);
    }
    schedulePoll();
  }).catch(() => {
    const el = document.getElementById('chat-msgs');
    if (el) el.innerHTML = '<div class="chat-empty">Не удалось загрузить чат</div>';
  });

  if (canWrite) {
    const sendBtn = document.getElementById('chat-send-btn');
    const ta = document.getElementById('chat-ta');
    if (sendBtn && ta) {
      const doSend = async () => {
        const text = ta.value.trim();
        if (!text || chatSending) return;
        chatSending = true;
        sendBtn.disabled = true;
        const clientId = Math.random().toString(36).slice(2);
        try {
          const r = await api('/api/tickets/' + ticketId + '/messages', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({ text, client_message_id: clientId }),
          });
          if (!r.ok) { const err = await r.json().catch(()=>({detail:'Ошибка'})); showDetailError(err.detail || 'Ошибка'); return; }
          const msg = await r.json();
          ta.value = '';
          const msgsEl2 = document.getElementById('chat-msgs');
          if (msgsEl2) {
            const emptyEl = msgsEl2.querySelector('.chat-empty');
            if (emptyEl) emptyEl.remove();
            msgsEl2.insertAdjacentHTML('beforeend', chatMsgHtml(msg));
            chatLastId = msg.id;
            msgsEl2.scrollTop = msgsEl2.scrollHeight;
          }
        } catch(e) {
          if (e.message !== 'auth') showDetailError('Ошибка отправки сообщения');
        } finally {
          chatSending = false;
          sendBtn.disabled = false;
        }
      };
      sendBtn.onclick = doSend;
      ta.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); doSend(); } });
    }
  }
}

init();
</script>
</body>
</html>
""".replace("{css}", _CSS)


@router.get("/teacher/login", response_class=HTMLResponse, include_in_schema=False)
async def teacher_login_page() -> HTMLResponse:
    return HTMLResponse(_LOGIN_HTML)


@router.get("/teacher", response_class=HTMLResponse, include_in_schema=False)
async def teacher_cabinet_page() -> HTMLResponse:
    return HTMLResponse(_CABINET_HTML)
