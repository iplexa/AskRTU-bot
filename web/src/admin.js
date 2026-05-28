import './admin.css';

function aApi(path, options = {}) {
  return fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      'X-Max-Init-Data': window.WebApp?.initData || '',
      ...(options.headers || {}),
    },
  }).then(async res => {
    if (res.status === 204) return null;
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || res.statusText);
    return body;
  });
}

function esc(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

function fmt(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('ru-RU', { dateStyle: 'short', timeStyle: 'short' });
}

const ROLE_LABELS = {
  student: 'Студент', teacher: 'Преподаватель', moderator: 'Модератор', admin: 'Администратор',
};

const STATUS_LABELS = {
  new: 'Новый', in_progress: 'В работе',
  awaiting_clarification: 'Ожидает уточнения', assigned: 'Назначено', closed: 'Закрыт',
};

const TABS = [
  { id: 'dashboard', label: 'Дашборд',   icon: '📊' },
  { id: 'users',     label: 'Люди',      icon: '👥' },
  { id: 'tickets',   label: 'Тикеты',    icon: '🎫' },
  { id: 'teachers',  label: 'Учителя',   icon: '🎓' },
  { id: 'pending',   label: 'Очередь',   icon: '🔔' },
];

// ── Dashboard ─────────────────────────────────────────────────────────────────

async function renderDashboard(el) {
  el.innerHTML = '<div class="a-loading">Загрузка…</div>';
  try {
    const s = await aApi('/api/admin/stats');
    el.innerHTML = `
      <div class="a-cards">
        <div class="a-card a-card-blue">
          <div class="a-card-val">${s.users_total}</div>
          <div class="a-card-lbl">Пользователей</div>
        </div>
        <div class="a-card a-card-green">
          <div class="a-card-val">${s.tickets_total}</div>
          <div class="a-card-lbl">Тикетов всего</div>
        </div>
        <div class="a-card a-card-orange">
          <div class="a-card-val">${s.tickets_today}</div>
          <div class="a-card-lbl">Сегодня новых</div>
        </div>
        <div class="a-card a-card-red">
          <div class="a-card-val">${s.pending_notifications}</div>
          <div class="a-card-lbl">Ожид. уведомл.</div>
        </div>
      </div>
      <div class="a-section">
        <div class="a-section-title">Пользователи по ролям</div>
        ${Object.entries(ROLE_LABELS).map(([k, v]) => `
          <div class="a-stat-row">
            <span>${v}</span>
            <strong>${s.users_by_role[k] || 0}</strong>
          </div>
        `).join('')}
      </div>
      <div class="a-section">
        <div class="a-section-title">Тикеты по статусам</div>
        ${Object.entries(STATUS_LABELS).map(([k, v]) => {
          const n = s.tickets_by_status[k] || 0;
          return n ? `<div class="a-stat-row"><span>${v}</span><strong>${n}</strong></div>` : '';
        }).join('') || '<div class="a-empty-sm">Нет тикетов</div>'}
      </div>
    `;
  } catch (e) {
    el.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
  }
}

// ── Users ─────────────────────────────────────────────────────────────────────

let usersState = { search: '', role: '', page: 1 };

async function renderUsers(el) {
  usersState = { search: '', role: '', page: 1 };
  el.innerHTML = `
    <div class="a-filters">
      <input class="a-input" id="u-search" placeholder="Поиск по имени…">
      <select class="a-select" id="u-role">
        <option value="">Все роли</option>
        ${Object.entries(ROLE_LABELS).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}
      </select>
    </div>
    <div id="users-list"><div class="a-loading">Загрузка…</div></div>
  `;

  let timer;
  el.querySelector('#u-search').oninput = e => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      usersState = { ...usersState, search: e.target.value, page: 1 };
      loadUsers(el.querySelector('#users-list'));
    }, 400);
  };
  el.querySelector('#u-role').onchange = e => {
    usersState = { ...usersState, role: e.target.value, page: 1 };
    loadUsers(el.querySelector('#users-list'));
  };

  await loadUsers(el.querySelector('#users-list'));
}

async function loadUsers(listEl) {
  if (!listEl) return;
  listEl.innerHTML = '<div class="a-loading">Загрузка…</div>';
  const { search, role, page } = usersState;
  const qs = new URLSearchParams({ search, role, page, limit: 20 });
  try {
    const data = await aApi(`/api/admin/users?${qs}`);
    if (!data.items.length) {
      listEl.innerHTML = '<div class="a-empty">Пользователи не найдены</div>';
      return;
    }
    listEl.innerHTML = data.items.map(u => `
      <div class="a-row">
        <div class="a-row-main">
          <div class="a-row-title">${esc(u.display_name)}</div>
          <div class="a-row-sub">ID: ${u.user_id} · ${fmt(u.registered_at)} · ${u.tickets_count} тик.</div>
        </div>
        <select class="a-select a-select-sm role-sel" data-uid="${u.user_id}" data-orig="${u.role}">
          ${Object.entries(ROLE_LABELS).map(([k, v]) =>
            `<option value="${k}" ${u.role === k ? 'selected' : ''}>${v}</option>`
          ).join('')}
        </select>
      </div>
    `).join('') + (data.pages > 1 ? pager(data.page, data.pages) : '');

    listEl.querySelectorAll('.role-sel').forEach(sel => {
      sel.onchange = async e => {
        sel.disabled = true;
        try {
          await aApi(`/api/admin/users/${sel.dataset.uid}/role`, {
            method: 'PUT',
            body: JSON.stringify({ role: e.target.value }),
          });
          toast('Роль обновлена');
          sel.dataset.orig = e.target.value;
        } catch (err) {
          toast(err.message, 'error');
          sel.value = sel.dataset.orig;
        } finally {
          sel.disabled = false;
        }
      };
    });

    listEl.querySelectorAll('.a-pager-btn').forEach(btn => {
      btn.onclick = () => { usersState = { ...usersState, page: +btn.dataset.page }; loadUsers(listEl); };
    });
  } catch (e) {
    listEl.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
  }
}

// ── Tickets ───────────────────────────────────────────────────────────────────

let ticketsState = { status: '', teacher_dir_id: '', page: 1 };
let teachersCache = null;

async function renderTickets(el) {
  ticketsState = { status: '', teacher_dir_id: '', page: 1 };
  if (!teachersCache) {
    teachersCache = await aApi('/api/teachers').catch(() => []);
  }
  el.innerHTML = `
    <div class="a-filters">
      <select class="a-select" id="t-status">
        <option value="">Все статусы</option>
        ${Object.entries(STATUS_LABELS).map(([k, v]) => `<option value="${k}">${v}</option>`).join('')}
      </select>
      <select class="a-select" id="t-teacher">
        <option value="">Все преподаватели</option>
        ${(teachersCache || []).map(t => `<option value="${t.dir_id}">${esc(t.name)}</option>`).join('')}
      </select>
    </div>
    <div id="tickets-list"><div class="a-loading">Загрузка…</div></div>
  `;
  el.querySelector('#t-status').onchange = e => {
    ticketsState = { ...ticketsState, status: e.target.value, page: 1 };
    loadTickets(el.querySelector('#tickets-list'));
  };
  el.querySelector('#t-teacher').onchange = e => {
    ticketsState = { ...ticketsState, teacher_dir_id: e.target.value, page: 1 };
    loadTickets(el.querySelector('#tickets-list'));
  };
  await loadTickets(el.querySelector('#tickets-list'));
}

async function loadTickets(listEl) {
  if (!listEl) return;
  listEl.innerHTML = '<div class="a-loading">Загрузка…</div>';
  const { status, teacher_dir_id, page } = ticketsState;
  const qs = new URLSearchParams({ status_filter: status, teacher_dir_id, page, limit: 20 });
  try {
    const data = await aApi(`/api/admin/tickets?${qs}`);
    if (!data.items.length) {
      listEl.innerHTML = '<div class="a-empty">Тикеты не найдены</div>';
      return;
    }
    listEl.innerHTML = data.items.map(t => `
      <div class="a-row a-row-tap" data-id="${t.id}">
        <div class="a-row-main">
          <div class="a-row-title">
            ${esc(t.number)}
            <span class="a-badge a-s-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
          </div>
          <div class="a-row-sub">${esc(t.student_name)} → ${esc(t.teacher_name)}</div>
          <div class="a-row-sub">${esc(t.category)} · ${fmt(t.created_at)}</div>
        </div>
        <span class="a-arrow">›</span>
      </div>
    `).join('') + (data.pages > 1 ? pager(data.page, data.pages) : '');

    listEl.querySelectorAll('.a-row-tap').forEach(row => {
      row.onclick = () => openTicket(row.dataset.id, listEl);
    });
    listEl.querySelectorAll('.a-pager-btn').forEach(btn => {
      btn.onclick = () => { ticketsState = { ...ticketsState, page: +btn.dataset.page }; loadTickets(listEl); };
    });
  } catch (e) {
    listEl.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
  }
}

async function openTicket(id, listEl) {
  modal('<div class="a-loading">Загрузка…</div>');
  try {
    const t = await aApi(`/api/admin/tickets/${id}`);
    const hist = t.history.map(h => `
      <div class="a-hi">
        <span class="a-hi-act">${esc(h.action)}</span>
        ${h.detail ? `<span class="a-hi-det">${esc(h.detail)}</span>` : ''}
        <span class="a-hi-ts">${fmt(h.ts)}</span>
      </div>
    `).join('');

    modalBody(`
      <div class="a-modal-title">${esc(t.number)}</div>
      <div class="a-grid">
        <span class="a-lbl">Статус</span>
        <span class="a-badge a-s-${t.status}">${STATUS_LABELS[t.status] || t.status}</span>
        <span class="a-lbl">Студент</span>
        <span>${esc(t.student_name)} <small>(${t.student_id})</small></span>
        <span class="a-lbl">Преподаватель</span>
        <span>${esc(t.teacher_name)}</span>
        <span class="a-lbl">Категория</span>
        <span>${esc(t.category)}</span>
        <span class="a-lbl">Создано</span>
        <span>${fmt(t.created_at)}</span>
        ${t.closed_at ? `<span class="a-lbl">Закрыто</span><span>${fmt(t.closed_at)}</span>` : ''}
      </div>
      <div class="a-body-text">${esc(t.text)}</div>
      ${t.history.length ? `<div class="a-sep">История</div>${hist}` : ''}
      ${t.status !== 'closed' ? `
        <div class="a-sep">Переназначить</div>
        <div class="a-reassign">
          <select class="a-select" id="m-teacher">
            ${(teachersCache || []).map(tc =>
              `<option value="${tc.dir_id}" ${tc.dir_id === t.teacher_dir_id ? 'selected' : ''}>${esc(tc.name)}</option>`
            ).join('')}
          </select>
          <button class="a-btn-sm" id="m-reassign">Сохранить</button>
        </div>
        <div class="a-sep"></div>
        <button class="a-btn-dest" id="m-close">Закрыть принудительно</button>
      ` : ''}
      <div class="a-merr" id="m-err"></div>
    `);

    if (t.status !== 'closed') {
      document.getElementById('m-reassign').onclick = async () => {
        const btn = document.getElementById('m-reassign');
        const dirId = document.getElementById('m-teacher').value;
        btn.disabled = true; btn.textContent = '…';
        try {
          await aApi(`/api/admin/tickets/${id}/reassign`, {
            method: 'PUT', body: JSON.stringify({ teacher_dir_id: dirId }),
          });
          toast('Переназначено');
          closeModal();
          loadTickets(listEl);
        } catch (err) {
          btn.disabled = false; btn.textContent = 'Сохранить';
          document.getElementById('m-err').textContent = err.message;
        }
      };

      document.getElementById('m-close').onclick = async () => {
        const btn = document.getElementById('m-close');
        btn.disabled = true; btn.textContent = 'Закрытие…';
        try {
          await aApi(`/api/admin/tickets/${id}/close`, { method: 'POST' });
          toast('Тикет закрыт');
          closeModal();
          loadTickets(listEl);
        } catch (err) {
          btn.disabled = false; btn.textContent = 'Закрыть принудительно';
          document.getElementById('m-err').textContent = err.message;
        }
      };
    }
  } catch (e) {
    modalBody(`<div class="a-error">${esc(e.message)}</div>`);
  }
}

// ── Teachers ──────────────────────────────────────────────────────────────────

function defaultInviteExpiry() {
  const d = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000);
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}

async function renderTeachers(el) {
  el.innerHTML = '<div class="a-loading">Загрузка…</div>';
  try {
    const [teachers, invites] = await Promise.all([
      aApi('/api/admin/teachers'),
      aApi('/api/admin/teacher-invites'),
    ]);
    el.innerHTML = `
      <div class="a-section">
        <div class="a-section-title">Пригласить преподавателя</div>
        <div class="a-form">
          <input class="a-input" id="inv-name" placeholder="ФИО преподавателя">
          <input class="a-input" id="inv-max" placeholder="MAX ID, если известен" inputmode="numeric">
          <input class="a-input" id="inv-exp" type="datetime-local" value="${defaultInviteExpiry()}">
          <input class="a-input" id="inv-comment" placeholder="Комментарий">
          <button class="a-btn-sm" id="inv-create">Создать ссылку</button>
        </div>
        <div class="a-merr" id="inv-err"></div>
      </div>
      <div class="a-section">
        <div class="a-section-title">Приглашения</div>
        <div id="inv-list">
          ${renderInviteList(invites)}
        </div>
      </div>
      <div class="a-section">
        <div class="a-section-title">Преподаватели</div>
        ${teachers.map(t => `
          <div class="a-row">
            <div class="a-row-main">
              <div class="a-row-title">${esc(t.name)}</div>
              <div class="a-row-sub">${esc(t.department)}</div>
              <div class="a-row-sub ${t.user_id ? '' : 'a-warn'}">
                ${t.user_id ? `Max ID: ${t.user_id}` : 'Не привязан к аккаунту Max'}
              </div>
              <div class="a-chips">
                <span class="a-chip a-chip-new">Новых: ${t.tickets_new}</span>
                <span class="a-chip a-chip-act">Активных: ${t.tickets_active}</span>
                <span class="a-chip a-chip-cls">Закрытых: ${t.tickets_closed}</span>
              </div>
            </div>
            <button class="a-btn-sm t-link" data-dir-id="${esc(t.dir_id)}">Привязать</button>
          </div>
        `).join('') || '<div class="a-empty">Нет преподавателей</div>'}
      </div>
    `;
    el.querySelector('#inv-create').onclick = async () => {
      const btn = el.querySelector('#inv-create');
      const err = el.querySelector('#inv-err');
      const name = el.querySelector('#inv-name').value.trim();
      const maxIdRaw = el.querySelector('#inv-max').value.trim();
      const expiresAt = el.querySelector('#inv-exp').value;
      const comment = el.querySelector('#inv-comment').value.trim();
      btn.disabled = true;
      err.textContent = '';
      try {
        await aApi('/api/admin/teacher-invites', {
          method: 'POST',
          body: JSON.stringify({
            teacher_full_name: name,
            target_max_id: maxIdRaw ? Number(maxIdRaw) : null,
            expires_at: expiresAt,
            comment: comment || null,
          }),
        });
        toast('Ссылка создана');
        renderTeachers(el);
      } catch (createErr) {
        err.textContent = createErr.message;
      } finally {
        btn.disabled = false;
      }
    };
    el.querySelectorAll('.inv-revoke').forEach(btn => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await aApi(`/api/admin/teacher-invites/${btn.dataset.id}/revoke`, { method: 'POST' });
          toast('Ссылка отозвана');
          renderTeachers(el);
        } catch (err) {
          btn.disabled = false;
          toast(err.message, 'error');
        }
      };
    });
    el.querySelectorAll('.t-link').forEach(btn => {
      btn.onclick = () => {
        const dirId = btn.dataset.dirId;
        modal(`
          <div class="a-modal-title">Привязать Max ID</div>
          <input class="a-input" id="link-max-id" placeholder="MAX ID пользователя" inputmode="numeric">
          <button class="a-btn-sm" id="link-submit" style="margin-top:8px">Привязать</button>
          <div class="a-merr" id="link-err"></div>
        `);
        document.getElementById('link-submit').onclick = async () => {
          const submitBtn = document.getElementById('link-submit');
          const errEl = document.getElementById('link-err');
          const userId = Number(document.getElementById('link-max-id').value.trim());
          if (!userId) { errEl.textContent = 'Введите MAX ID'; return; }
          submitBtn.disabled = true;
          try {
            await aApi(`/api/admin/teachers/${dirId}/link-user`, {
              method: 'PUT',
              body: JSON.stringify({ user_id: userId }),
            });
            toast('MAX ID привязан');
            closeModal();
            renderTeachers(el);
          } catch (linkErr) {
            errEl.textContent = linkErr.message;
            submitBtn.disabled = false;
          }
        };
      };
    });
  } catch (e) {
    el.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
  }
}

function renderInviteList(invites) {
  if (!invites.length) return '<div class="a-empty-sm">Приглашений нет</div>';
  const labels = { active: 'Активна', expired: 'Истекла', used: 'Использована', revoked: 'Отозвана' };
  return invites.map(inv => `
    <div class="a-row">
      <div class="a-row-main">
        <div class="a-row-title">
          ${esc(inv.teacher_full_name)}
          <span class="a-badge a-inv-${inv.status}">${labels[inv.status] || inv.status}</span>
        </div>
        <div class="a-row-sub">До ${fmt(inv.expires_at)}${inv.target_max_id ? ` · MAX ID: ${inv.target_max_id}` : ''}</div>
        <div class="a-preview">${esc(inv.invite_url)}</div>
        ${inv.comment ? `<div class="a-preview">${esc(inv.comment)}</div>` : ''}
      </div>
      ${inv.status === 'active' ? `<button class="a-del inv-revoke" data-id="${inv.id}">Отозвать</button>` : ''}
    </div>
  `).join('');
}

// ── Pending ───────────────────────────────────────────────────────────────────

async function renderPending(el) {
  el.innerHTML = '<div class="a-loading">Загрузка…</div>';
  await loadPending(el);
}

async function loadPending(el) {
  try {
    const items = await aApi('/api/admin/pending');
    if (!items.length) {
      el.innerHTML = '<div class="a-empty">Очередь пуста</div>';
      return;
    }
    el.innerHTML = items.map(p => {
      let preview = p.payload;
      try { preview = JSON.parse(p.payload).text || p.payload; } catch {}
      return `
        <div class="a-row">
          <div class="a-row-main">
            <div class="a-row-title">→ пользователь ${p.target_user_id}</div>
            <div class="a-row-sub">${fmt(p.created_at)}</div>
            <div class="a-preview">${esc(preview.slice(0, 100))}${preview.length > 100 ? '…' : ''}</div>
          </div>
          <button class="a-del" data-pid="${p.id}">✕</button>
        </div>
      `;
    }).join('');

    el.querySelectorAll('.a-del').forEach(btn => {
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          await aApi(`/api/admin/pending/${btn.dataset.pid}`, { method: 'DELETE' });
          btn.closest('.a-row').remove();
          toast('Удалено');
          if (!el.querySelector('.a-row')) el.innerHTML = '<div class="a-empty">Очередь пуста</div>';
        } catch (e) {
          btn.disabled = false;
          toast(e.message, 'error');
        }
      };
    });
  } catch (e) {
    el.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
  }
}

// ── Pager ─────────────────────────────────────────────────────────────────────

function pager(page, pages) {
  const prev = page > 1 ? `<button class="a-pager-btn" data-page="${page - 1}">← Назад</button>` : '<span></span>';
  const next = page < pages ? `<button class="a-pager-btn" data-page="${page + 1}">Вперёд →</button>` : '<span></span>';
  return `<div class="a-pager">${prev}<span>${page} / ${pages}</span>${next}</div>`;
}

// ── Modal ─────────────────────────────────────────────────────────────────────

function modal(html) {
  let ov = document.getElementById('a-ov');
  if (!ov) {
    ov = document.createElement('div');
    ov.id = 'a-ov';
    ov.className = 'a-ov';
    ov.innerHTML = `
      <div class="a-modal" id="a-modal">
        <button class="a-mc" id="a-mc">✕</button>
        <div class="a-mb" id="a-mb"></div>
      </div>
    `;
    document.body.appendChild(ov);
    ov.onclick = e => { if (e.target === ov) closeModal(); };
    document.getElementById('a-mc').onclick = closeModal;
  }
  document.getElementById('a-mb').innerHTML = html;
  ov.style.display = 'flex';
}

function modalBody(html) {
  const mb = document.getElementById('a-mb');
  if (mb) mb.innerHTML = html;
  else modal(html);
}

function closeModal() {
  const ov = document.getElementById('a-ov');
  if (ov) ov.style.display = 'none';
}

// ── Toast ─────────────────────────────────────────────────────────────────────

function toast(msg, type = 'ok') {
  const t = document.createElement('div');
  t.className = `a-toast a-toast-${type}`;
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), 2500);
}

// ── Mount ─────────────────────────────────────────────────────────────────────

export function mountAdminApp(rootEl, me) {
  let tab = 'dashboard';

  rootEl.innerHTML = `
    <div class="a-app">
      <div class="a-top">
        <span class="a-top-title">AskRTU Админ</span>
        <span class="a-top-user">${esc(me.display_name ?? '')}</span>
      </div>
      <div class="a-content" id="a-content">
        <div class="a-loading">Загрузка…</div>
      </div>
      <nav class="a-nav" id="a-nav">
        ${TABS.map(t => `
          <button class="a-tab ${t.id === tab ? 'active' : ''}" data-tab="${t.id}">
            <span class="a-tab-icon">${t.icon}</span>
            <span class="a-tab-lbl">${t.label}</span>
          </button>
        `).join('')}
      </nav>
    </div>
  `;

  function go(id) {
    tab = id;
    rootEl.querySelectorAll('.a-tab').forEach(b => b.classList.toggle('active', b.dataset.tab === id));
    const el = document.getElementById('a-content');
    el.scrollTop = 0;
    el.innerHTML = '<div class="a-loading">Загрузка…</div>';
    run(id, el);
  }

  async function run(id, el) {
    try {
      if (id === 'dashboard') await renderDashboard(el);
      else if (id === 'users')    await renderUsers(el);
      else if (id === 'tickets')  await renderTickets(el);
      else if (id === 'teachers') await renderTeachers(el);
      else if (id === 'pending')  await renderPending(el);
    } catch (e) {
      el.innerHTML = `<div class="a-error">${esc(e.message)}</div>`;
    }
  }

  rootEl.querySelectorAll('.a-tab').forEach(b => { b.onclick = () => go(b.dataset.tab); });

  run(tab, document.getElementById('a-content'));
}
