import './styles.css';

const WebApp = window.WebApp;
WebApp.ready();

const initData   = WebApp.initData || '';
const startParam = WebApp.initDataUnsafe?.start_param || '';

// ── API helper ───────────────────────────────────────────────────────────────

async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Max-Init-Data': initData,
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const err = new Error(body.detail || res.statusText);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

// ── Utilities ────────────────────────────────────────────────────────────────

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');
}

function formatDate(iso) {
  const d = new Date(iso);
  return d.toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
}

const STATUS_LABELS = {
  new:                    'Новый',
  in_progress:            'В работе',
  awaiting_clarification: 'Ожидает уточнения',
  assigned:               'Назначено',
  closed:                 'Закрыт',
};

const ACTION_LABELS = {
  created:        'Создано',
  status_changed: 'Статус изменён',
  answer:         'Ответ преподавателя',
  clarification_requested: 'Запрошено уточнение',
  clarification_answered: 'Ответ на уточнение',
  consultation_offered: 'Предложена консультация',
  consultation_chosen: 'Выбран слот консультации',
  reassigned: 'Переназначено',
  comment:        'Комментарий',
};

const OUTCOME_LABELS = {
  resolved: 'Решено',
  redirected: 'Перенаправлено',
  rejected: 'Отказано',
  consultation_scheduled: 'Консультация назначена',
};

const CLARIFICATION_TYPES = [
  ['repo_link', 'ссылка на репозиторий'],
  ['group_number', 'номер группы'],
  ['error_screenshot', 'скриншот ошибки'],
  ['lesson_topic', 'тема занятия'],
];

const CATEGORIES = [
  'Лабораторные работы',
  'Проект',
  'Доступы',
  'Оценивание',
  'Пересдача',
  'Прочее',
];

// Module-level current user id, set on bootstrap
let currentUserId = null;

// ── Context codec (mirrors presentation/context.py) ───────────────────────────

function encodeContext(screen, params = {}) {
  if (screen === 'ticket') return `ticket:${params.id}`;
  if (screen === 'list')   return `list:${params.role}:${params.tab}:${params.page ?? 0}`;
  return 'menu';
}

// tab index (0=queue,1=active,2=closed) → tab name
const TAB_NAMES = ['queue', 'active', 'closed'];

// ── "Вернуться в чат" helper ──────────────────────────────────────────────────

async function handoffToChat(context) {
  try {
    await api('/api/handoff/to-chat', {
      method: 'POST',
      body: JSON.stringify({ context }),
    });
    WebApp.close();
  } catch (e) {
    const msg = e.status === 503
      ? 'Запустите бота командой /start в чате, затем попробуйте снова.'
      : 'Не удалось переключиться в чат. Попробуйте позже.';
    // Show inline toast — no external dependency
    const toast = document.createElement('div');
    toast.className = 'toast-error';
    toast.textContent = msg;
    document.body.appendChild(toast);
    setTimeout(() => toast.remove(), 4000);
  }
}

function backToChatBtn(context) {
  return `<button class="btn btn-ghost btn-back-to-chat" data-ctx="${escapeHtml(context)}">← Вернуться в чат</button>`;
}

function bindBackToChat(el) {
  el.querySelectorAll('.btn-back-to-chat').forEach(btn => {
    btn.onclick = () => handoffToChat(btn.dataset.ctx);
  });
}

// ── Screen stack router ──────────────────────────────────────────────────────

class Router {
  constructor(rootEl) {
    this._el = rootEl;
    this._stack = [];
    WebApp.BackButton.onClick(() => this.pop());
  }

  push(name, params = {}) {
    this._stack.push({ name, params });
    this._render();
  }

  pop() {
    if (this._stack.length > 1) {
      this._stack.pop();
      this._render();
    }
  }

  replace(name, params = {}) {
    this._stack = [{ name, params }];
    this._render();
  }

  _render() {
    const { name, params } = this._stack[this._stack.length - 1];
    this._el.innerHTML = '';
    const fn = SCREENS[name];
    if (fn) fn(this._el, params, this);
    this._stack.length > 1 ? WebApp.BackButton.show() : WebApp.BackButton.hide();
  }
}

// ── Screens ──────────────────────────────────────────────────────────────────

function screenNeedsConsent(el, params = {}) {
  const title = params.title || 'Требуется согласие';
  const text = params.text || 'Вернитесь в чат с ботом, примите условия использования сервиса, затем снова откройте приложение.';
  el.innerHTML = `
    <div class="screen">
      <div class="info-icon">🔒</div>
      <div class="screen-title" style="text-align:center">${escapeHtml(title)}</div>
      <p class="info-text">
        ${escapeHtml(text)}
      </p>
    </div>
  `;
}

// ── Student home ─────────────────────────────────────────────────────────────

function screenStudentHome(el, _params, router) {
  const ctx = encodeContext('list', { role: 'student', tab: 'mine', page: 0 });
  el.innerHTML = `
    <div class="screen">
      <div class="screen-title">Мои обращения</div>
      <button class="btn" id="btn-create">+ Создать обращение</button>
      <button class="btn btn-ghost" id="btn-about">О сервисе</button>
      <button class="btn btn-ghost" id="btn-account-delete">Удалить мои данные</button>
      <div id="ticket-list"><div class="loading">Загрузка…</div></div>
      ${backToChatBtn(ctx)}
    </div>
  `;
  el.querySelector('#btn-create').onclick = () => router.push('create-ticket');
  el.querySelector('#btn-about').onclick = () => router.push('about');
  el.querySelector('#btn-account-delete').onclick = () => router.push('account-delete');
  bindBackToChat(el);

  api('/api/tickets/mine').then(tickets => {
    const listEl = el.querySelector('#ticket-list');
    if (!tickets.length) {
      listEl.innerHTML = '<p class="empty">У вас пока нет обращений</p>';
      return;
    }
    listEl.innerHTML = tickets.map(t => `
      <div class="card ticket-item" data-id="${t.id}">
        <div class="ticket-header">
          <span class="card-title">${escapeHtml(t.number)}${t.unread_count ? ` <span class="unread-badge">${t.unread_count}</span>` : ''}</span>
          <span class="status-badge status-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
        </div>
        <div class="card-meta">${escapeHtml(t.category)} · ${escapeHtml(t.teacher_name)}</div>
        <div class="card-meta">${formatDate(t.created_at)}</div>
      </div>
    `).join('');
    listEl.querySelectorAll('.ticket-item').forEach(card => {
      card.onclick = () => router.push('ticket-detail', { id: card.dataset.id });
    });
  }).catch(() => {
    const listEl = el.querySelector('#ticket-list');
    if (listEl) listEl.innerHTML = '<p class="error-box">Ошибка загрузки</p>';
  });
}

// ── Create ticket wizard ──────────────────────────────────────────────────────

function screenCreateTicket(el, _params, router) {
  let step = 0;
  let selectedTeacher = null;
  let selectedCategory = null;
  let bodyText = '';
  let dedupKey = null;
  let teachersCache = null;

  function renderTeacher() {
    el.innerHTML = `
      <div class="screen">
        <div class="step-label">Шаг 1 из 3</div>
        <div class="screen-title">Выберите преподавателя</div>
        <div id="teacher-list"><div class="loading">Загрузка…</div></div>
      </div>
    `;

    const load = teachersCache
      ? Promise.resolve(teachersCache)
      : api('/api/teachers').then(t => { teachersCache = t; return t; });

    load.then(teachers => {
      const listEl = el.querySelector('#teacher-list');
      if (!listEl) return;
      listEl.innerHTML = teachers.map(t => `
        <div class="option-card ${selectedTeacher?.dir_id === t.dir_id ? 'selected' : ''}"
             data-dir_id="${escapeHtml(t.dir_id)}"
             data-name="${escapeHtml(t.name)}">
          <div class="option-title">${escapeHtml(t.name)}</div>
          <div class="option-meta">${escapeHtml(t.department)}</div>
        </div>
      `).join('');
      listEl.querySelectorAll('.option-card').forEach(card => {
        card.onclick = () => {
          selectedTeacher = { dir_id: card.dataset.dir_id, name: card.dataset.name };
          step = 1;
          render();
        };
      });
    }).catch(() => {
      const listEl = el.querySelector('#teacher-list');
      if (listEl) listEl.innerHTML = '<p class="error-box">Ошибка загрузки</p>';
    });
  }

  function renderCategory() {
    el.innerHTML = `
      <div class="screen">
        <div class="step-label">Шаг 2 из 3</div>
        <div class="screen-title">Выберите категорию</div>
        ${CATEGORIES.map(c => `
          <div class="option-card ${selectedCategory === c ? 'selected' : ''}" data-val="${escapeHtml(c)}">
            ${escapeHtml(c)}
          </div>
        `).join('')}
        <button class="btn btn-ghost" id="btn-back" style="margin-top:8px">← Назад</button>
      </div>
    `;
    el.querySelectorAll('.option-card').forEach(card => {
      card.onclick = () => {
        selectedCategory = card.dataset.val;
        step = 2;
        render();
      };
    });
    el.querySelector('#btn-back').onclick = () => { step = 0; render(); };
  }

  function renderText() {
    el.innerHTML = `
      <div class="screen">
        <div class="step-label">Шаг 3 из 3</div>
        <div class="screen-title">Текст обращения</div>
        <div class="warning-box">
          ⚠ Не указывайте лишние персональные данные. Можно приложить ссылку на репозиторий или упомянуть скриншот текстом.
        </div>
        <textarea id="ticket-text" class="textarea" rows="6" maxlength="2000"
          placeholder="Опишите ваш вопрос…">${escapeHtml(bodyText)}</textarea>
        <button class="btn" id="btn-next">Далее →</button>
        <button class="btn btn-ghost" id="btn-back">← Назад</button>
      </div>
    `;
    const ta = el.querySelector('#ticket-text');
    el.querySelector('#btn-back').onclick = () => { step = 1; render(); };
    el.querySelector('#btn-next').onclick = () => {
      const val = ta.value.trim();
      if (!val) {
        ta.classList.add('input-error');
        ta.focus();
        return;
      }
      bodyText = val;
      dedupKey = crypto.randomUUID();
      step = 3;
      render();
    };
  }

  function renderSummary() {
    el.innerHTML = `
      <div class="screen">
        <div class="screen-title">Подтверждение</div>
        <div class="summary-card">
          <div class="summary-row">
            <span class="summary-label">Преподаватель</span>
            <span>${escapeHtml(selectedTeacher.name)}</span>
          </div>
          <div class="summary-row">
            <span class="summary-label">Категория</span>
            <span>${escapeHtml(selectedCategory)}</span>
          </div>
          <div class="summary-row summary-text-row">
            <span class="summary-label">Обращение</span>
            <p class="summary-text-body">${escapeHtml(bodyText)}</p>
          </div>
        </div>
        <button class="btn" id="btn-submit">Отправить</button>
        <button class="btn btn-ghost" id="btn-back">← Назад</button>
        <div id="submit-error" class="error-box" style="display:none;margin-top:10px"></div>
      </div>
    `;
    el.querySelector('#btn-back').onclick = () => { step = 2; render(); };
    el.querySelector('#btn-submit').onclick = async () => {
      const btn = el.querySelector('#btn-submit');
      btn.disabled = true;
      btn.textContent = 'Отправка…';
      try {
        const ticket = await api('/api/tickets', {
          method: 'POST',
          body: JSON.stringify({
            teacher_dir_id: selectedTeacher.dir_id,
            category: selectedCategory,
            text: bodyText,
            dedup_key: dedupKey,
          }),
        });
        router.replace('ticket-success', { ticket });
      } catch (e) {
        btn.disabled = false;
        btn.textContent = 'Отправить';
        const errEl = el.querySelector('#submit-error');
        if (errEl) {
          errEl.textContent = e.message || 'Ошибка отправки';
          errEl.style.display = '';
        }
      }
    };
  }

  function render() {
    if (step === 0) renderTeacher();
    else if (step === 1) renderCategory();
    else if (step === 2) renderText();
    else if (step === 3) renderSummary();
  }

  render();
}

// ── Ticket success ────────────────────────────────────────────────────────────

function screenTicketSuccess(el, { ticket }, router) {
  el.innerHTML = `
    <div class="screen" style="text-align:center">
      <div class="success-icon">✓</div>
      <div class="screen-title">Обращение создано</div>
      <div class="card" style="margin-bottom:16px">
        <div class="card-title" style="font-size:20px">${escapeHtml(ticket.number)}</div>
        <div class="card-meta">${STATUS_LABELS[ticket.status] || ticket.status}</div>
      </div>
      <p class="info-text">
        Преподаватель получит уведомление.<br>
        Следите за статусом в «Мои обращения».
      </p>
      <button class="btn" id="btn-home">Мои обращения</button>
      ${backToChatBtn(encodeContext('ticket', { id: ticket.id }))}
    </div>
  `;
  el.querySelector('#btn-home').onclick = () => router.replace('student-home');
  bindBackToChat(el);
}

// ── Ticket detail ─────────────────────────────────────────────────────────────

function screenTicketDetail(el, { id, role = 'student' }, router) {
  const isTeacher = role === 'teacher';

  function load() {
    el.innerHTML = '<div class="loading">Загрузка…</div>';
    api(`/api/tickets/${id}`).then(render).catch(e => {
      el.innerHTML = `<div class="screen"><div class="error-box">${escapeHtml(e.message || 'Ошибка загрузки')}</div></div>`;
    });
  }

  function render(ticket) {
    const ctx = encodeContext('ticket', { id: ticket.id });
    el.innerHTML = `
      <div class="screen">
        <div class="screen-title">${escapeHtml(ticket.number)}</div>
        <div class="summary-card">
          ${!isTeacher ? `
          <div class="summary-row">
            <span class="summary-label">Преподаватель</span>
            <span>${escapeHtml(ticket.teacher_name)}</span>
          </div>` : ''}
          <div class="summary-row">
            <span class="summary-label">Категория</span>
            <span>${escapeHtml(ticket.category)}</span>
          </div>
          <div class="summary-row">
            <span class="summary-label">Статус</span>
            <span class="status-badge status-${ticket.status}">${STATUS_LABELS[ticket.status] || ticket.status}</span>
          </div>
          ${ticket.outcome ? `
          <div class="summary-row">
            <span class="summary-label">Итог</span>
            <span>${escapeHtml(OUTCOME_LABELS[ticket.outcome] || ticket.outcome)}</span>
          </div>` : ''}
          ${ticket.rating ? `
          <div class="summary-row">
            <span class="summary-label">Оценка</span>
            <span>${ticket.rating === 'helpful' ? '✅ Полезно' : '❌ Не полезно'}</span>
          </div>` : ''}
          <div class="summary-row">
            <span class="summary-label">Создано</span>
            <span>${formatDate(ticket.created_at)}</span>
          </div>
        </div>
        <div class="card" style="white-space:pre-wrap;word-break:break-word">${escapeHtml(ticket.text)}</div>
        ${ticket.consultation ? `
          <div class="history-title">Консультация</div>
          <div class="summary-card">
            <div class="summary-row summary-text-row">
              <span class="summary-label">Слоты</span>
              <p class="summary-text-body">${ticket.consultation.slots.map(escapeHtml).join('<br>')}</p>
            </div>
            ${ticket.consultation.chosen_slot ? `
              <div class="summary-row">
                <span class="summary-label">Выбрано</span>
                <span>${escapeHtml(ticket.consultation.chosen_slot)}</span>
              </div>` : ''}
          </div>
        ` : ''}
        ${ticket.clarifications?.length ? `
          <div class="history-title">Уточнения</div>
          ${ticket.clarifications.map(c => `
            <div class="history-item">
              <div class="history-action">${escapeHtml(c.type_labels.join(', '))}</div>
              ${c.comment ? `<div class="history-detail">${escapeHtml(c.comment)}</div>` : ''}
              ${c.answer_text ? `<div class="history-detail">Ответ: ${escapeHtml(c.answer_text)}</div>` : ''}
              <div class="history-ts">${formatDate(c.asked_at)}</div>
            </div>
          `).join('')}
        ` : ''}
        ${ticket.history.length ? `
          <div class="history-title">История</div>
          ${ticket.history.map(h => `
            <div class="history-item">
              <div class="history-action">${escapeHtml(ACTION_LABELS[h.action] || h.action)}</div>
              ${h.detail ? `<div class="history-detail">${escapeHtml(h.detail)}</div>` : ''}
              <div class="history-ts">${formatDate(h.ts)}</div>
            </div>
          `).join('')}
        ` : ''}
        ${ticket.actions?.length ? `<div id="actions"></div>` : ''}
        <div class="chat-section">
          <div class="history-title">💬 Чат</div>
          <div id="chat-msgs" class="chat-msgs"></div>
          ${ticket.status !== 'closed' ? `
          <div class="chat-input-row">
            <textarea id="chat-ta" class="chat-ta" rows="2" maxlength="2000" placeholder="Сообщение…"></textarea>
            <button class="btn chat-send-btn" id="chat-send">→</button>
          </div>` : `<div class="chat-closed-note">Обращение закрыто — отправка сообщений недоступна</div>`}
        </div>
        ${backToChatBtn(ctx)}
      </div>
    `;

    if (ticket.actions?.length) {
      renderActions(el.querySelector('#actions'), ticket);
    }
    bindBackToChat(el);
    initChat(el, ticket.id, ticket.status !== 'closed');
  }

  function renderActions(actionsEl, ticket) {
    function setLoading(btn, text) { btn.disabled = true; btn.textContent = text; }
    function resetBtn(btn, text)   { btn.disabled = false; btn.textContent = text; }
    function showErr(msg) {
      const e = actionsEl.querySelector('#act-err');
      if (e) { e.textContent = msg || 'Ошибка'; e.style.display = ''; }
    }

    actionsEl.innerHTML = `
      <div class="actions-divider">Действия</div>
      <div id="action-buttons"></div>
      <div id="action-form"></div>
      <div id="act-err" class="error-box" style="display:none;margin-top:8px"></div>
    `;
    const buttonsEl = actionsEl.querySelector('#action-buttons');
    const formEl = actionsEl.querySelector('#action-form');

    if (ticket.actions.includes('accept')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn" id="btn-accept">Принять в работу</button>');
      actionsEl.querySelector('#btn-accept').onclick = async () => {
        const btn = actionsEl.querySelector('#btn-accept');
        setLoading(btn, 'Принятие…');
        try {
          await api(`/api/tickets/${id}/accept`, { method: 'POST' });
          load();
        } catch (e) { resetBtn(btn, 'Принять в работу'); showErr(e.message); }
      };
    }

    if (ticket.actions.includes('answer')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn btn-ghost" id="btn-answer-toggle">Ответить</button>');
      const toggleBtn = actionsEl.querySelector('#btn-answer-toggle');

      toggleBtn.onclick = () => {
        formEl.innerHTML = `
          <textarea class="textarea" id="answer-text" rows="4" maxlength="2000" placeholder="Ваш ответ…"></textarea>
          <div class="answer-form-btns">
            <button class="btn" id="btn-answer-send">Отправить</button>
            <button class="btn btn-ghost" id="btn-answer-cancel">Отмена</button>
          </div>
        `;
        actionsEl.querySelector('#answer-text').focus();
        actionsEl.querySelector('#btn-answer-cancel').onclick = () => { formEl.innerHTML = ''; };
        actionsEl.querySelector('#btn-answer-send').onclick = async () => {
          const ta = actionsEl.querySelector('#answer-text');
          const text = ta.value.trim();
          if (!text) { ta.classList.add('input-error'); ta.focus(); return; }
          const btn = actionsEl.querySelector('#btn-answer-send');
          setLoading(btn, 'Отправка…');
          try {
            await api(`/api/tickets/${id}/answer`, { method: 'POST', body: JSON.stringify({ text }) });
            load();
          } catch (e) { resetBtn(btn, 'Отправить'); showErr(e.message); }
        };
      };
    }

    if (ticket.actions.includes('clarify')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn btn-ghost" id="btn-clarify">Запросить уточнение</button>');
      actionsEl.querySelector('#btn-clarify').onclick = () => {
        formEl.innerHTML = `
          <div class="form-panel">
            ${CLARIFICATION_TYPES.map(([value, label]) => `
              <label class="check-row">
                <input type="checkbox" value="${value}">
                <span>${escapeHtml(label)}</span>
              </label>
            `).join('')}
            <input class="text-input" id="clarify-comment" maxlength="300" placeholder="Комментарий, необязательно">
            <div class="answer-form-btns">
              <button class="btn" id="btn-clarify-send">Отправить</button>
              <button class="btn btn-ghost" id="btn-clarify-cancel">Отмена</button>
            </div>
          </div>
        `;
        actionsEl.querySelector('#btn-clarify-cancel').onclick = () => { formEl.innerHTML = ''; };
        actionsEl.querySelector('#btn-clarify-send').onclick = async () => {
          const types = [...actionsEl.querySelectorAll('.check-row input:checked')].map(x => x.value);
          const comment = actionsEl.querySelector('#clarify-comment').value.trim() || null;
          if (!types.length) { showErr('Выберите хотя бы один тип уточнения'); return; }
          const btn = actionsEl.querySelector('#btn-clarify-send');
          setLoading(btn, 'Отправка…');
          try {
            await api(`/api/tickets/${id}/clarify`, {
              method: 'POST',
              body: JSON.stringify({ types, comment }),
            });
            load();
          } catch (e) { resetBtn(btn, 'Отправить'); showErr(e.message); }
        };
      };
    }

    if (ticket.actions.includes('clarify_answer')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn" id="btn-clarify-answer">Ответить на уточнение</button>');
      actionsEl.querySelector('#btn-clarify-answer').onclick = () => {
        formEl.innerHTML = `
          <textarea class="textarea" id="clarify-answer-text" rows="4" maxlength="2000" placeholder="Ваше уточнение…"></textarea>
          <div class="answer-form-btns">
            <button class="btn" id="btn-clarify-answer-send">Отправить</button>
            <button class="btn btn-ghost" id="btn-clarify-answer-cancel">Отмена</button>
          </div>
        `;
        actionsEl.querySelector('#clarify-answer-text').focus();
        actionsEl.querySelector('#btn-clarify-answer-cancel').onclick = () => { formEl.innerHTML = ''; };
        actionsEl.querySelector('#btn-clarify-answer-send').onclick = async () => {
          const ta = actionsEl.querySelector('#clarify-answer-text');
          const text = ta.value.trim();
          if (!text) { ta.classList.add('input-error'); ta.focus(); return; }
          const btn = actionsEl.querySelector('#btn-clarify-answer-send');
          setLoading(btn, 'Отправка…');
          try {
            await api(`/api/tickets/${id}/clarify/answer`, { method: 'POST', body: JSON.stringify({ text }) });
            load();
          } catch (e) { resetBtn(btn, 'Отправить'); showErr(e.message); }
        };
      };
    }

    if (ticket.actions.includes('consultation_offer')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn btn-ghost" id="btn-consult-offer">Предложить консультацию</button>');
      actionsEl.querySelector('#btn-consult-offer').onclick = () => {
        let slots = [];
        function renderOfferForm() {
          formEl.innerHTML = `
            <div class="form-panel">
              <input class="text-input" id="consult-slot" type="datetime-local">
              ${slots.length ? `<div class="history-detail">${slots.map(escapeHtml).join('<br>')}</div>` : ''}
              <div class="answer-form-btns">
                <button class="btn btn-ghost" id="btn-consult-add">Добавить</button>
                <button class="btn" id="btn-consult-send" ${slots.length ? '' : 'disabled'}>Отправить</button>
              </div>
            </div>
          `;
          actionsEl.querySelector('#btn-consult-add').onclick = () => {
            const val = actionsEl.querySelector('#consult-slot').value;
            if (!val) { showErr('Укажите дату и время'); return; }
            slots.push(val);
            renderOfferForm();
          };
          actionsEl.querySelector('#btn-consult-send').onclick = async () => {
            const btn = actionsEl.querySelector('#btn-consult-send');
            setLoading(btn, 'Отправка…');
            try {
              await api(`/api/tickets/${id}/consultation/offer`, {
                method: 'POST',
                body: JSON.stringify({ slots }),
              });
              load();
            } catch (e) { resetBtn(btn, 'Отправить'); showErr(e.message); }
          };
        }
        renderOfferForm();
      };
    }

    if (ticket.actions.includes('consultation_choose') && ticket.consultation?.slots?.length) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn" id="btn-consult-choose">Выбрать слот</button>');
      actionsEl.querySelector('#btn-consult-choose').onclick = () => {
        formEl.innerHTML = `
          <div class="form-panel">
            ${ticket.consultation.slots.map((slot, i) => `
              <button class="btn btn-ghost btn-slot" data-i="${i}">${escapeHtml(slot)}</button>
            `).join('')}
          </div>
        `;
        actionsEl.querySelectorAll('.btn-slot').forEach(btn => {
          btn.onclick = async () => {
            const slot = ticket.consultation.slots[Number(btn.dataset.i)];
            setLoading(btn, 'Выбор…');
            try {
              await api(`/api/tickets/${id}/consultation/choose`, {
                method: 'POST',
                body: JSON.stringify({ slot }),
              });
              load();
            } catch (e) { resetBtn(btn, slot); showErr(e.message); }
          };
        });
      };
    }

    if (ticket.actions.includes('consultation_close_now')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn btn-ghost" id="btn-consult-close">Закрыть консультацию сейчас</button>');
      actionsEl.querySelector('#btn-consult-close').onclick = async () => {
        const btn = actionsEl.querySelector('#btn-consult-close');
        setLoading(btn, 'Закрытие…');
        try {
          await api(`/api/tickets/${id}/consultation/close-now`, { method: 'POST' });
          load();
        } catch (e) { resetBtn(btn, 'Закрыть консультацию сейчас'); showErr(e.message); }
      };
    }

    if (ticket.actions.includes('close')) {
      buttonsEl.insertAdjacentHTML('beforeend', '<button class="btn btn-destructive" id="btn-close">Закрыть обращение</button>');
      actionsEl.querySelector('#btn-close').onclick = async () => {
        formEl.innerHTML = `
          <div class="form-panel">
            <select class="text-input" id="close-outcome">
              ${Object.entries(OUTCOME_LABELS).map(([value, label]) => `<option value="${value}">${escapeHtml(label)}</option>`).join('')}
            </select>
            <textarea class="textarea" id="close-reason" rows="3" maxlength="500" placeholder="Причина для отказа"></textarea>
            <button class="btn btn-destructive" id="btn-close-send">Закрыть</button>
          </div>
        `;
        const outcomeEl = actionsEl.querySelector('#close-outcome');
        const reasonEl = actionsEl.querySelector('#close-reason');
        function syncReason() {
          reasonEl.style.display = outcomeEl.value === 'rejected' ? '' : 'none';
        }
        outcomeEl.onchange = syncReason;
        syncReason();
        actionsEl.querySelector('#btn-close-send').onclick = async () => {
          const outcome = outcomeEl.value;
          const reason = reasonEl.value.trim();
          if (outcome === 'rejected' && !reason) { reasonEl.classList.add('input-error'); reasonEl.focus(); return; }
          const btn = actionsEl.querySelector('#btn-close-send');
          setLoading(btn, 'Закрытие…');
          try {
            await api(`/api/tickets/${id}/close`, {
              method: 'POST',
              body: JSON.stringify({ outcome, reason: reason || null }),
            });
            load();
          } catch (e) { resetBtn(btn, 'Закрыть'); showErr(e.message); }
        };
      };
    }

    if (ticket.actions.includes('rate_helpful') || ticket.actions.includes('rate_not_helpful')) {
      const goodLabel = (ticket.rating === 'helpful' ? '✅ ' : '') + 'Полезно';
      const badLabel  = (ticket.rating === 'not_helpful' ? '✅ ' : '') + 'Не полезно';
      buttonsEl.insertAdjacentHTML('beforeend', `
        <div class="answer-form-btns">
          <button class="btn${ticket.rating === 'helpful' ? ' btn-selected' : ''}" id="btn-rate-good">${goodLabel}</button>
          <button class="btn btn-ghost${ticket.rating === 'not_helpful' ? ' btn-selected' : ''}" id="btn-rate-bad">${badLabel}</button>
        </div>
      `);
      actionsEl.querySelector('#btn-rate-good').onclick = () => sendRating('helpful');
      actionsEl.querySelector('#btn-rate-bad').onclick  = () => sendRating('not_helpful');
    }

    async function sendRating(value) {
      try {
        await api(`/api/tickets/${id}/rating`, { method: 'POST', body: JSON.stringify({ value }) });
        load();
      } catch (e) { showErr(e.message); }
    }
  }

  load();
}

// ── Teacher home ──────────────────────────────────────────────────────────────

function screenTeacherHome(el, params, router) {
  const TABS = [
    { label: 'Очередь',  endpoint: '/api/queue',          tab: 'queue'  },
    { label: 'Активные', endpoint: '/api/tickets/active', tab: 'active' },
    { label: 'Закрытые', endpoint: '/api/tickets/closed', tab: 'closed' },
  ];
  // Support params.tab (0/1/2 or name) for deeplink navigation
  let active = 0;
  if (params?.tab !== undefined) {
    const t = params.tab;
    if (typeof t === 'number') {
      active = Math.max(0, Math.min(t, TABS.length - 1));
    } else {
      const idx = TABS.findIndex(x => x.tab === t);
      if (idx >= 0) active = idx;
    }
  }

  function renderFrame() {
    const ctx = encodeContext('list', { role: 'teacher', tab: TABS[active].tab, page: 0 });
    el.innerHTML = `
      <div class="screen">
        <div class="screen-title">Обращения</div>
        <div class="tabs">
          ${TABS.map((t, i) => `
            <button class="tab ${i === active ? 'active' : ''}" data-i="${i}">${t.label}</button>
          `).join('')}
        </div>
        <button class="btn btn-ghost" id="btn-about">О сервисе</button>
        <button class="btn btn-ghost" id="btn-diagnostics">Диагностика</button>
        <button class="btn btn-ghost" id="btn-account-delete">Удалить мои данные</button>
        <div id="tab-content"><div class="loading">Загрузка…</div></div>
        ${backToChatBtn(ctx)}
      </div>
    `;
    el.querySelectorAll('.tab').forEach(btn => {
      btn.onclick = () => { active = +btn.dataset.i; renderFrame(); };
    });
    el.querySelector('#btn-about').onclick = () => router.push('about');
    el.querySelector('#btn-diagnostics').onclick = () => router.push('diagnostics');
    el.querySelector('#btn-account-delete').onclick = () => router.push('account-delete');
    bindBackToChat(el);

    api(TABS[active].endpoint).then(tickets => {
      const content = el.querySelector('#tab-content');
      if (!content) return;
      if (!tickets.length) {
        content.innerHTML = '<p class="empty">Нет обращений</p>';
        return;
      }
      content.innerHTML = tickets.map(t => `
        <div class="card ticket-item" data-id="${t.id}">
          <div class="ticket-header">
            <span class="card-title">${escapeHtml(t.number)}${t.unread_count ? ` <span class="unread-badge">${t.unread_count}</span>` : ''}</span>
            <span class="status-badge status-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
          </div>
          <div class="card-meta">${escapeHtml(t.category)}</div>
          <div class="card-meta">${formatDate(t.created_at)}</div>
        </div>
      `).join('');
      content.querySelectorAll('.ticket-item').forEach(card => {
        card.onclick = () => router.push('ticket-detail', { id: card.dataset.id, role: 'teacher' });
      });
    }).catch(() => {
      const content = el.querySelector('#tab-content');
      if (content) content.innerHTML = '<p class="error-box">Ошибка загрузки</p>';
    });
  }

  renderFrame();
}

// ── Account deletion ─────────────────────────────────────────────────────────

function screenAbout(el) {
  el.innerHTML = `
    <div class="screen">
      <div class="screen-title">О сервисе</div>
      <div id="about-content"><div class="loading">Загрузка…</div></div>
    </div>
  `;
  api('/api/about').then(info => {
    el.querySelector('#about-content').innerHTML = `
      <div class="summary-card">
        <div class="summary-row summary-text-row">
          <span class="summary-label">Сервис</span>
          <span>${escapeHtml(info.title)}</span>
        </div>
        <div class="summary-row summary-text-row">
          <span class="summary-label">Разработчик</span>
          <span>${escapeHtml(info.developer)}</span>
        </div>
        <div class="summary-row summary-text-row">
          <span class="summary-label">Версия согласия</span>
          <span>${escapeHtml(info.docs_version)}</span>
        </div>
      </div>
      <div class="warning-box">${escapeHtml(info.disclaimer)}</div>
      <p class="info-text">${escapeHtml(info.description)}</p>
      <button class="btn btn-ghost" id="btn-terms">Правила использования</button>
      <button class="btn btn-ghost" id="btn-privacy">Обработка данных</button>
    `;
    el.querySelector('#btn-terms').onclick = () => { window.location.href = info.terms_url; };
    el.querySelector('#btn-privacy').onclick = () => { window.location.href = info.privacy_url; };
  }).catch(e => {
    el.querySelector('#about-content').innerHTML = `<div class="error-box">${escapeHtml(e.message || 'Ошибка загрузки')}</div>`;
  });
}

function screenDiagnostics(el) {
  el.innerHTML = `
    <div class="screen">
      <div class="screen-title">Диагностика</div>
      <div id="diag-content"><div class="loading">Загрузка…</div></div>
    </div>
  `;
  api('/api/diagnostics').then(diag => {
    const counts = Object.entries(diag.ticket_counts || {});
    el.querySelector('#diag-content').innerHTML = `
      <div class="summary-card">
        <div class="summary-row">
          <span class="summary-label">Время сервера UTC</span>
          <span>${escapeHtml(diag.server_time)}</span>
        </div>
        <div class="summary-row">
          <span class="summary-label">X-Max-Init-Data</span>
          <span>${diag.init_data_valid ? 'валиден' : 'ошибка'}</span>
        </div>
        <div class="summary-row">
          <span class="summary-label">Версия БД</span>
          <span>${escapeHtml(diag.db_revision || 'не определена')}</span>
        </div>
      </div>
      <div class="history-title">Тикеты по статусам</div>
      ${counts.map(([status, count]) => `
        <div class="summary-row">
          <span class="summary-label">${escapeHtml(STATUS_LABELS[status] || status)}</span>
          <span>${count}</span>
        </div>
      `).join('')}
    `;
  }).catch(e => {
    el.querySelector('#diag-content').innerHTML = `<div class="error-box">${escapeHtml(e.message || 'Нет доступа')}</div>`;
  });
}

function screenAccountDelete(el, _params, router) {
  el.innerHTML = `
    <div class="screen">
      <div class="screen-title">Удаление данных</div>
      <div id="delete-content"><div class="loading">Загрузка…</div></div>
    </div>
  `;
  api('/api/account/delete/preview').then(preview => {
    const content = el.querySelector('#delete-content');
    content.innerHTML = `
      <div class="summary-card">
        ${preview.items.map(item => `
          <div class="summary-row summary-text-row">
            <span>${escapeHtml(item)}</span>
          </div>
        `).join('')}
      </div>
      <div class="card">
        <div class="card-meta">Созданных вами тикетов: ${preview.student_tickets}</div>
        <div class="card-meta">Назначенных тикетов с удалением привязки: ${preview.assigned_tickets_unlinked}</div>
        <div class="card-meta">Согласий: ${preview.consents}</div>
        <div class="card-meta">Отложенных уведомлений: ${preview.pending_notifications}</div>
      </div>
      <div class="warning-box">${escapeHtml(preview.stats_note)}</div>
      <button class="btn btn-destructive" id="btn-delete-confirm">Подтверждаю удаление</button>
      <button class="btn btn-ghost" id="btn-delete-cancel">Отмена</button>
      <div id="delete-error" class="error-box" style="display:none"></div>
    `;
    content.querySelector('#btn-delete-cancel').onclick = () => router.pop();
    content.querySelector('#btn-delete-confirm').onclick = async () => {
      const btn = content.querySelector('#btn-delete-confirm');
      btn.disabled = true;
      btn.textContent = 'Удаление…';
      try {
        await api('/api/account/delete', { method: 'POST' });
        el.innerHTML = '<div class="screen"><div class="screen-title">Данные удалены</div></div>';
      } catch (e) {
        btn.disabled = false;
        btn.textContent = 'Подтверждаю удаление';
        const err = content.querySelector('#delete-error');
        err.textContent = e.message || 'Ошибка удаления';
        err.style.display = '';
      }
    };
  }).catch(e => {
    el.querySelector('#delete-content').innerHTML = `<div class="error-box">${escapeHtml(e.message || 'Ошибка загрузки')}</div>`;
  });
}

// ── Moderator home ────────────────────────────────────────────────────────────

function screenModeratorHome(el, _params, router) {
  el.innerHTML = `
    <div class="screen">
      <div class="screen-title">Переназначение</div>
      <button class="btn btn-ghost" id="btn-about">О сервисе</button>
      <button class="btn btn-ghost" id="btn-diagnostics">Диагностика</button>
      <button class="btn btn-ghost" id="btn-account-delete">Удалить мои данные</button>
      <div id="mod-list"><div class="loading">Загрузка…</div></div>
    </div>
  `;
  el.querySelector('#btn-about').onclick = () => router.push('about');
  el.querySelector('#btn-diagnostics').onclick = () => router.push('diagnostics');
  el.querySelector('#btn-account-delete').onclick = () => router.push('account-delete');
  load();

  function load() {
    api('/api/moderation/queue').then(tickets => {
      const list = el.querySelector('#mod-list');
      if (!tickets.length) {
        list.innerHTML = '<p class="empty">Нет тикетов для переназначения</p>';
        return;
      }
      list.innerHTML = tickets.map(t => `
        <div class="card mod-ticket" data-id="${t.id}">
          <div class="ticket-header">
            <span class="card-title">${escapeHtml(t.number)}</span>
            <span class="status-badge status-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
          </div>
          <div class="card-meta">${escapeHtml(t.category)} · ${escapeHtml(t.teacher_name)}</div>
        </div>
      `).join('');
      list.querySelectorAll('.mod-ticket').forEach(card => {
        card.onclick = () => renderReassign(card.dataset.id, tickets.find(t => String(t.id) === card.dataset.id));
      });
    }).catch(e => {
      el.querySelector('#mod-list').innerHTML = `<div class="error-box">${escapeHtml(e.message || 'Ошибка загрузки')}</div>`;
    });
  }

  function renderReassign(id, ticket) {
    el.innerHTML = `
      <div class="screen">
        <div class="screen-title">${escapeHtml(ticket.number)}</div>
        <div class="summary-card">
          <div class="summary-row"><span class="summary-label">Категория</span><span>${escapeHtml(ticket.category)}</span></div>
          <div class="summary-row"><span class="summary-label">Текущий</span><span>${escapeHtml(ticket.teacher_name)}</span></div>
        </div>
        <div id="teachers"><div class="loading">Загрузка…</div></div>
      </div>
    `;
    api('/api/teachers').then(teachers => {
      const box = el.querySelector('#teachers');
      box.innerHTML = teachers.map((t, i) => `
        <button class="btn btn-ghost mod-teacher" data-i="${i}">${escapeHtml(t.name)}</button>
      `).join('') + '<button class="btn btn-ghost" id="mod-back">Назад</button>';
      box.querySelector('#mod-back').onclick = () => screenModeratorHome(el, {}, router);
      box.querySelectorAll('.mod-teacher').forEach(btn => {
        btn.onclick = async () => {
          const teacher = teachers[Number(btn.dataset.i)];
          btn.disabled = true;
          try {
            await api(`/api/tickets/${id}/reassign`, {
              method: 'POST',
              body: JSON.stringify({ teacher_dir_id: teacher.dir_id }),
            });
            screenModeratorHome(el, {}, router);
          } catch (e) {
            btn.disabled = false;
            box.insertAdjacentHTML('beforeend', `<div class="error-box">${escapeHtml(e.message || 'Ошибка')}</div>`);
          }
        };
      });
    });
  }
}

// ── Chat panel ────────────────────────────────────────────────────────────────

function _chatMsgHtml(msg, myId) {
  const isMine = msg.sender_user_id === myId;
  const author = isMine ? 'Вы' : (msg.sender_role === 'teacher' ? 'Преподаватель' : 'Студент');
  const ts = formatDate(msg.created_at);
  return `<div class="chat-msg ${isMine ? 'chat-msg-mine' : 'chat-msg-other'}">
    <div class="chat-msg-meta">${escapeHtml(author)} · ${ts}</div>
    <div class="chat-msg-text">${escapeHtml(msg.text)}</div>
  </div>`;
}

function initChat(el, ticketId, canWrite) {
  const msgsEl = el.querySelector('#chat-msgs');
  if (!msgsEl) return;

  const myId = currentUserId;
  let lastId = null;
  let sending = false;

  function appendMsgs(msgs) {
    for (const m of msgs) {
      msgsEl.insertAdjacentHTML('beforeend', _chatMsgHtml(m, myId));
      lastId = m.id;
    }
    msgsEl.scrollTop = msgsEl.scrollHeight;
  }

  function loadInitial() {
    msgsEl.innerHTML = '<div class="chat-loading">Загрузка…</div>';
    api(`/api/tickets/${ticketId}/messages?limit=30`).then(data => {
      if (!document.body.contains(msgsEl)) return;
      msgsEl.innerHTML = '';
      if (!data.messages.length) {
        msgsEl.innerHTML = '<div class="chat-empty">Сообщений пока нет</div>';
      } else {
        appendMsgs(data.messages);
      }
      schedulePoll();
    }).catch(() => {
      if (document.body.contains(msgsEl)) msgsEl.innerHTML = '<div class="chat-empty">Не удалось загрузить чат</div>';
    });
  }

  function schedulePoll() {
    setTimeout(() => {
      if (!document.body.contains(msgsEl)) return;
      const url = `/api/tickets/${ticketId}/messages?limit=20` + (lastId ? `&since_id=${lastId}` : '');
      api(url).then(data => {
        if (!document.body.contains(msgsEl)) return;
        if (data.messages.length) {
          const emptyEl = msgsEl.querySelector('.chat-empty');
          if (emptyEl) emptyEl.remove();
          appendMsgs(data.messages);
        }
        schedulePoll();
      }).catch(() => {
        if (document.body.contains(msgsEl)) schedulePoll();
      });
    }, 4000);
  }

  if (canWrite) {
    const ta = el.querySelector('#chat-ta');
    const sendBtn = el.querySelector('#chat-send');
    if (ta && sendBtn) {
      const doSend = async () => {
        const text = ta.value.trim();
        if (!text || sending) return;
        sending = true;
        sendBtn.disabled = true;
        const clientId = crypto.randomUUID();
        try {
          const msg = await api(`/api/tickets/${ticketId}/messages`, {
            method: 'POST',
            body: JSON.stringify({ text, client_message_id: clientId }),
          });
          ta.value = '';
          const emptyEl = msgsEl.querySelector('.chat-empty');
          if (emptyEl) emptyEl.remove();
          msgsEl.insertAdjacentHTML('beforeend', _chatMsgHtml(msg, myId));
          lastId = msg.id;
          msgsEl.scrollTop = msgsEl.scrollHeight;
        } catch (e) {
          const errDiv = document.createElement('div');
          errDiv.className = 'error-box';
          errDiv.style.margin = '4px 0';
          errDiv.textContent = e.message || 'Ошибка отправки';
          msgsEl.insertAdjacentElement('afterend', errDiv);
          setTimeout(() => errDiv.remove(), 3000);
        } finally {
          sending = false;
          sendBtn.disabled = false;
        }
      };
      sendBtn.onclick = doSend;
      ta.addEventListener('keydown', e => {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); doSend(); }
      });
    }
  }

  loadInitial();
}

const SCREENS = {
  'needs-consent':   screenNeedsConsent,
  'student-home':    screenStudentHome,
  'create-ticket':   screenCreateTicket,
  'ticket-success':  screenTicketSuccess,
  'ticket-detail':   screenTicketDetail,
  'teacher-home':    screenTeacherHome,
  'moderator-home':  screenModeratorHome,
  'account-delete':  screenAccountDelete,
  'about':           screenAbout,
  'diagnostics':     screenDiagnostics,
};

const HOME_SCREEN = {
  student:   'student-home',
  teacher:   'teacher-home',
  moderator: 'moderator-home',
};

// ── Deeplink decoder (mirrors presentation/context.py) ───────────────────────

function decodeStartParam(param, role) {
  if (!param || param === 'menu' || param === 'home') return null; // go to default home

  // Dash format (OpenAppButton payloads — no colons allowed by Max API)
  if (param.startsWith('ticket-')) {
    const id = param.slice('ticket-'.length);
    return { screen: 'ticket-detail', params: { id, role } };
  }

  if (param.startsWith('list-')) {
    const tab = param.slice('list-'.length); // mine / queue / active / closed
    if (role === 'teacher') {
      const tabIdx = ['queue', 'active', 'closed'].indexOf(tab);
      return { screen: 'teacher-home', params: { tab: tabIdx >= 0 ? tabIdx : 0 } };
    }
    return { screen: 'student-home', params: {} };
  }

  if (param === 'admin-panel') return null; // handled separately

  return null;
}

// ── Bootstrap ─────────────────────────────────────────────────────────────────

async function init() {
  const app = document.getElementById('app');
  app.innerHTML = '<div class="loading">Загрузка…</div>';
  const router = new Router(app);

  try {
    const me = await api('/api/me');
    currentUserId = me.user_id;

    if (!me.registration_complete) {
      router.replace('needs-consent', {
        title: 'Завершите регистрацию',
        text: 'Откройте чат с ботом и завершите обязательные шаги регистрации. После этого мини-приложение станет доступно.',
      });
      return;
    }

    if (me.role === 'admin') {
      const { mountAdminApp } = await import('./admin.js');
      mountAdminApp(app, me);
      return;
    }

    const home = HOME_SCREEN[me.role] ?? 'student-home';
    router.replace(home, me);

    // Deeplink: navigate to the context encoded in startParam
    const deeplink = decodeStartParam(startParam, me.role);
    if (deeplink) {
      router.push(deeplink.screen, deeplink.params);
    }
  } catch (e) {
    const detail = e.message && e.message !== e.statusText ? ` (${e.message})` : '';
    const msg = e.status === 401
      ? `Откройте приложение через чат с ботом.${detail}`
      : `Ошибка загрузки. Попробуйте ещё раз.${detail}`;
    app.innerHTML = `<div class="screen"><div class="error-box">${escapeHtml(msg)}</div></div>`;
  }
}

init();
