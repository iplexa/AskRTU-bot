"""Browser admin panel — auth via ADMIN_SECRET, uses /api/admin/* endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Form, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse

from config import settings

router = APIRouter()

_HTML = r"""<!DOCTYPE html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AskRTU Admin</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#f1f5f9;min-height:100vh;color:#0f172a}
/* Login */
#login{display:flex;align-items:center;justify-content:center;min-height:100vh;padding:20px}
.login-card{background:#fff;border-radius:16px;padding:32px 28px;width:100%;max-width:360px;box-shadow:0 4px 24px rgba(0,0,0,.1)}
.login-card h1{font-size:22px;font-weight:800;margin-bottom:4px}
.login-card p{font-size:13px;color:#64748b;margin-bottom:24px}
.lf label{display:block;font-size:12px;font-weight:600;color:#475569;text-transform:uppercase;letter-spacing:.4px;margin-bottom:6px}
.lf input{width:100%;padding:11px 13px;border:1.5px solid #e2e8f0;border-radius:10px;font-size:15px;outline:none;transition:border-color .15s}
.lf input:focus{border-color:#1e3a5f}
.lf button{width:100%;margin-top:16px;padding:13px;background:#1e3a5f;color:#fff;border:none;border-radius:10px;font-size:15px;font-weight:700;cursor:pointer}
.lf button:hover{background:#163154}
#lerr{margin-top:12px;padding:10px 12px;background:#fee2e2;color:#b91c1c;border-radius:8px;font-size:13px;display:none}
/* App */
#app{display:none;flex-direction:column;min-height:100vh}
.topbar{background:#1e3a5f;color:#fff;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;flex-shrink:0}
.topbar-title{font-size:17px;font-weight:800}
.topbar-right{display:flex;align-items:center;gap:12px}
.topbar-secret{font-size:11px;opacity:.6}
.topbar-logout{font-size:12px;padding:5px 12px;background:rgba(255,255,255,.15);border:none;color:#fff;border-radius:6px;cursor:pointer}
.topbar-logout:hover{background:rgba(255,255,255,.25)}
/* Nav */
.nav{background:#fff;display:flex;border-bottom:2px solid #e2e8f0;overflow-x:auto;scrollbar-width:none;flex-shrink:0}
.nav::-webkit-scrollbar{display:none}
.nav-tab{flex-shrink:0;padding:12px 18px;font-size:14px;border:none;background:none;color:#64748b;cursor:pointer;white-space:nowrap;border-bottom:2px solid transparent;margin-bottom:-2px;transition:all .15s;font-weight:500}
.nav-tab.active{color:#1e3a5f;border-bottom-color:#1e3a5f;font-weight:700}
.nav-tab:hover{color:#1e3a5f}
/* Content */
.content{flex:1;padding:20px;max-width:1000px;width:100%;margin:0 auto}
/* Cards */
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px;margin-bottom:20px}
.card{background:#fff;border-radius:12px;padding:16px;box-shadow:0 1px 4px rgba(0,0,0,.06);border-top:3px solid transparent}
.card-blue{border-top-color:#3b82f6}.card-green{border-top-color:#22c55e}
.card-orange{border-top-color:#f59e0b}.card-red{border-top-color:#ef4444}
.card-val{font-size:32px;font-weight:800;color:#0f172a;line-height:1.1}
.card-lbl{font-size:12px;color:#94a3b8;margin-top:4px}
/* Section */
.section{background:#fff;border-radius:12px;padding:16px;margin-bottom:16px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.section-title{font-size:12px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:.5px;margin-bottom:12px}
/* Stat row */
.stat-row{display:flex;justify-content:space-between;padding:7px 0;font-size:14px;border-bottom:1px solid #f1f5f9}
.stat-row:last-child{border:none}
.stat-row strong{color:#1e3a5f;font-weight:700}
/* Filters */
.filters{display:flex;gap:10px;margin-bottom:14px;flex-wrap:wrap;align-items:center}
.filters input,.filters select{padding:9px 12px;border:1.5px solid #e2e8f0;border-radius:9px;font-size:14px;outline:none;background:#fff;min-width:140px}
.filters input:focus,.filters select:focus{border-color:#1e3a5f}
.filters input{flex:1;min-width:200px}
/* Table */
.tbl{width:100%;border-collapse:collapse;font-size:14px}
.tbl th{text-align:left;padding:10px 12px;font-size:11px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:.4px;border-bottom:2px solid #e2e8f0;background:#f8fafc}
.tbl td{padding:11px 12px;border-bottom:1px solid #f1f5f9;vertical-align:middle}
.tbl tr:hover td{background:#f8fafc}
.tbl tr:last-child td{border:none}
/* Badges */
.badge{display:inline-flex;align-items:center;padding:3px 10px;border-radius:99px;font-size:11px;font-weight:700}
.s-new{background:#dbeafe;color:#1d4ed8}.s-in_progress{background:#fef3c7;color:#92400e}
.s-awaiting_clarification{background:#ede9fe;color:#5b21b6}.s-assigned{background:#e0f2fe;color:#0369a1}
.s-closed{background:#f1f5f9;color:#475569}
.r-student{background:#f0fdf4;color:#15803d}.r-teacher{background:#fef3c7;color:#92400e}
.r-moderator{background:#f3e8ff;color:#7e22ce}.r-admin{background:#fee2e2;color:#b91c1c}
/* Buttons */
.btn{padding:7px 14px;background:#1e3a5f;color:#fff;border:none;border-radius:8px;font-size:13px;font-weight:600;cursor:pointer}
.btn:hover{background:#163154}.btn:disabled{opacity:.5;cursor:not-allowed}
.btn-ghost{background:#f1f5f9;color:#475569}.btn-ghost:hover{background:#e2e8f0}
.btn-danger{background:#ef4444;color:#fff}.btn-danger:hover{background:#dc2626}
.btn-sm{padding:5px 10px;font-size:12px}
.role-sel{padding:5px 8px;border:1.5px solid #e2e8f0;border-radius:8px;font-size:13px;background:#fff;outline:none}
/* Pager */
.pager{display:flex;align-items:center;justify-content:space-between;margin-top:14px}
.pager span{font-size:13px;color:#64748b}
/* Modal */
.modal-bg{position:fixed;inset:0;background:rgba(15,23,42,.5);z-index:100;display:flex;align-items:center;justify-content:center;padding:20px}
.modal{background:#fff;border-radius:16px;width:100%;max-width:560px;max-height:90vh;overflow-y:auto;padding:24px}
.modal-title{font-size:18px;font-weight:800;margin-bottom:16px}
.modal-grid{display:grid;grid-template-columns:130px 1fr;gap:8px 14px;font-size:14px;margin-bottom:14px;align-items:start}
.modal-lbl{font-size:12px;color:#94a3b8;font-weight:600;text-transform:uppercase;letter-spacing:.3px;padding-top:2px}
.modal-text{background:#f8fafc;border-radius:8px;padding:12px;font-size:14px;white-space:pre-wrap;word-break:break-word;margin-bottom:14px;line-height:1.5}
.modal-sep{font-size:12px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:.4px;margin:16px 0 8px;padding-bottom:6px;border-bottom:1px solid #e2e8f0}
.hist-item{padding:8px 0;border-bottom:1px solid #f1f5f9;font-size:13px}
.hist-item:last-child{border:none}
.hist-act{font-weight:700;display:block}.hist-det{color:#334155;display:block;margin-top:2px;white-space:pre-wrap;word-break:break-word}
.hist-ts{font-size:11px;color:#94a3b8;display:block;margin-top:2px}
.modal-actions{display:flex;gap:8px;margin-top:16px;flex-wrap:wrap}
.modal-err{color:#ef4444;font-size:13px;margin-top:8px;min-height:0}
/* Teacher chips */
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}
.chip{font-size:11px;padding:2px 9px;border-radius:99px;font-weight:600}
.chip-new{background:#dbeafe;color:#1d4ed8}.chip-act{background:#fef3c7;color:#92400e}.chip-cls{background:#f1f5f9;color:#475569}
/* Toast */
.toast{position:fixed;bottom:28px;left:50%;transform:translateX(-50%);padding:10px 22px;border-radius:99px;font-size:14px;font-weight:600;z-index:300;pointer-events:none;animation:tin .18s ease}
.toast-ok{background:#1e3a5f;color:#fff}.toast-err{background:#ef4444;color:#fff}
@keyframes tin{from{opacity:0;transform:translateX(-50%) translateY(6px)}to{opacity:1;transform:translateX(-50%) translateY(0)}}
/* Utils */
.loading{text-align:center;padding:48px;color:#94a3b8}.empty{text-align:center;padding:40px;color:#94a3b8;font-size:14px}
.err-box{padding:12px;background:#fee2e2;color:#b91c1c;border-radius:8px;font-size:14px}
.warn{color:#d97706}
</style>
</head>
<body>

<div id="login">
  <div class="login-card">
    <h1>🔐 AskRTU Admin</h1>
    <p>Войдите с помощью секретного ключа</p>
    <div class="lf">
      <label>Admin Secret</label>
      <input type="password" id="secret-input" placeholder="Введите секрет…" autofocus>
      <button onclick="doLogin()">Войти →</button>
      <div id="lerr"></div>
    </div>
  </div>
</div>

<div id="app">
  <div class="topbar">
    <span class="topbar-title">AskRTU Admin</span>
    <div class="topbar-right">
      <span class="topbar-secret" id="secret-hint"></span>
      <button class="topbar-logout" onclick="doLogout()">Выйти</button>
    </div>
  </div>
  <nav class="nav" id="nav"></nav>
  <div class="content" id="content"></div>
</div>

<script>
const TABS=[
  {id:'dashboard',label:'Дашборд'},
  {id:'users',label:'Пользователи'},
  {id:'tickets',label:'Тикеты'},
  {id:'teachers',label:'Преподаватели'},
  {id:'pending',label:'Уведомления'},
];
const STATUS={new:'Новый',in_progress:'В работе',awaiting_clarification:'Ожидает уточнения',assigned:'Назначено',closed:'Закрыт'};
const ROLES={student:'Студент',teacher:'Преподаватель',moderator:'Модератор',admin:'Администратор'};

let S=''; // secret
let currentTab='dashboard';
let teachersCache=null;
let usersState={search:'',role:'',page:1};
let ticketsState={status:'',teacher_dir_id:'',page:1};

function esc(s){return String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')}
function fmt(iso){if(!iso)return'—';return new Date(iso).toLocaleString('ru-RU',{dateStyle:'short',timeStyle:'short'})}

function toast(msg,type='ok'){
  const t=document.createElement('div');t.className=`toast toast-${type}`;t.textContent=msg;
  document.body.appendChild(t);setTimeout(()=>t.remove(),2500);
}

async function api(path,opts={}){
  const r=await fetch(path,{...opts,headers:{'Content-Type':'application/json','X-Admin-Secret':S,...(opts.headers||{})}});
  if(r.status===204)return null;
  const b=await r.json().catch(()=>({}));
  if(!r.ok)throw new Error(b.detail||r.statusText);
  return b;
}

async function doLogin(){
  const val=document.getElementById('secret-input').value.trim();
  if(!val)return;
  const err=document.getElementById('lerr');
  err.style.display='none';
  S=val;
  try{
    await api('/api/admin/stats');
    sessionStorage.setItem('admin_secret',S);
    showApp();
  }catch(e){
    S='';
    err.textContent=e.message==='Admin only'||e.message==='Invalid admin secret'?'Неверный секрет':e.message;
    err.style.display='';
  }
}

function doLogout(){sessionStorage.removeItem('admin_secret');location.reload();}

function showApp(){
  document.getElementById('login').style.display='none';
  document.getElementById('app').style.display='flex';
  document.getElementById('secret-hint').textContent=S.slice(0,3)+'***';
  const nav=document.getElementById('nav');
  nav.innerHTML=TABS.map(t=>`<button class="nav-tab${t.id===currentTab?' active':''}" data-tab="${t.id}" onclick="go('${t.id}')">${t.label}</button>`).join('');
  loadTab(currentTab);
}

function go(id){
  currentTab=id;
  document.querySelectorAll('.nav-tab').forEach(b=>b.classList.toggle('active',b.dataset.tab===id));
  document.getElementById('content').innerHTML='<div class="loading">Загрузка…</div>';
  loadTab(id);
}

async function loadTab(id){
  const el=document.getElementById('content');
  try{
    if(id==='dashboard') await renderDashboard(el);
    else if(id==='users'){usersState={search:'',role:'',page:1};await renderUsers(el);}
    else if(id==='tickets'){ticketsState={status:'',teacher_dir_id:'',page:1};await renderTickets(el);}
    else if(id==='teachers') await renderTeachers(el);
    else if(id==='pending') await renderPending(el);
  }catch(e){el.innerHTML=`<div class="err-box">${esc(e.message)}</div>`;}
}

/* ── Dashboard ── */
async function renderDashboard(el){
  const s=await api('/api/admin/stats');
  el.innerHTML=`
    <div class="cards">
      <div class="card card-blue"><div class="card-val">${s.users_total}</div><div class="card-lbl">Пользователей</div></div>
      <div class="card card-green"><div class="card-val">${s.tickets_total}</div><div class="card-lbl">Тикетов всего</div></div>
      <div class="card card-orange"><div class="card-val">${s.tickets_today}</div><div class="card-lbl">Сегодня новых</div></div>
      <div class="card card-red"><div class="card-val">${s.pending_notifications}</div><div class="card-lbl">Ожид. уведомл.</div></div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;flex-wrap:wrap">
      <div class="section">
        <div class="section-title">Пользователи по ролям</div>
        ${Object.entries(ROLES).map(([k,v])=>`<div class="stat-row"><span>${v}</span><strong>${s.users_by_role[k]||0}</strong></div>`).join('')}
      </div>
      <div class="section">
        <div class="section-title">Тикеты по статусам</div>
        ${Object.entries(STATUS).map(([k,v])=>{const n=s.tickets_by_status[k]||0;return n?`<div class="stat-row"><span>${v}</span><strong>${n}</strong></div>`:''}).join('')||'<div class="empty" style="padding:12px">Нет тикетов</div>'}
      </div>
    </div>`;
}

/* ── Users ── */
async function renderUsers(el){
  el.innerHTML=`
    <div class="filters">
      <input id="u-search" placeholder="Поиск по имени или ID…">
      <select id="u-role"><option value="">Все роли</option>${Object.entries(ROLES).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
    </div>
    <div id="u-list"><div class="loading">Загрузка…</div></div>`;
  let timer;
  document.getElementById('u-search').oninput=e=>{clearTimeout(timer);timer=setTimeout(()=>{usersState={...usersState,search:e.target.value,page:1};loadUsers();},400);};
  document.getElementById('u-role').onchange=e=>{usersState={...usersState,role:e.target.value,page:1};loadUsers();};
  await loadUsers();
}

async function loadUsers(){
  const {search,role,page}=usersState;
  const list=document.getElementById('u-list');if(!list)return;
  list.innerHTML='<div class="loading">Загрузка…</div>';
  const d=await api(`/api/admin/users?${new URLSearchParams({search,role,page,limit:25})}`);
  if(!d.items.length){list.innerHTML='<div class="empty">Нет пользователей</div>';return;}
  list.innerHTML=`<div class="section" style="padding:0;overflow:hidden">
    <table class="tbl">
      <thead><tr><th>Имя</th><th>User ID</th><th>Регистрация</th><th>Тикетов</th><th>Роль</th></tr></thead>
      <tbody>${d.items.map(u=>`<tr>
        <td>${esc(u.full_name || u.display_name)}</td>
        <td><code style="font-size:12px">${u.user_id}</code></td>
        <td>${fmt(u.registered_at)}</td>
        <td>${u.tickets_count}</td>
        <td><select class="role-sel" data-uid="${u.user_id}" data-orig="${u.role}">
          ${Object.entries(ROLES).map(([k,v])=>`<option value="${k}"${u.role===k?' selected':''}>${v}</option>`).join('')}
        </select></td>
      </tr>`).join('')}</tbody>
    </table>
  </div>`+pager(d.page,d.pages,'users');
  list.querySelectorAll('.role-sel').forEach(sel=>{
    sel.onchange=async e=>{
      sel.disabled=true;
      try{await api(`/api/admin/users/${sel.dataset.uid}/role`,{method:'PUT',body:JSON.stringify({role:e.target.value})});toast('Роль обновлена');sel.dataset.orig=e.target.value;}
      catch(err){toast(err.message,'err');sel.value=sel.dataset.orig;}
      finally{sel.disabled=false;}
    };
  });
  list.querySelectorAll('.pager-btn').forEach(b=>{b.onclick=()=>{usersState={...usersState,page:+b.dataset.page};loadUsers();};});
}

/* ── Tickets ── */
async function renderTickets(el){
  if(!teachersCache)teachersCache=await api('/api/teachers').catch(()=>[]);
  el.innerHTML=`
    <div class="filters">
      <select id="t-status"><option value="">Все статусы</option>${Object.entries(STATUS).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
      <select id="t-teacher"><option value="">Все преподаватели</option>${(teachersCache||[]).map(t=>`<option value="${t.dir_id}">${esc(t.name)}</option>`).join('')}</select>
    </div>
    <div id="t-list"><div class="loading">Загрузка…</div></div>`;
  document.getElementById('t-status').onchange=e=>{ticketsState={...ticketsState,status:e.target.value,page:1};loadTickets();};
  document.getElementById('t-teacher').onchange=e=>{ticketsState={...ticketsState,teacher_dir_id:e.target.value,page:1};loadTickets();};
  await loadTickets();
}

async function loadTickets(){
  const {status,teacher_dir_id,page}=ticketsState;
  const list=document.getElementById('t-list');if(!list)return;
  list.innerHTML='<div class="loading">Загрузка…</div>';
  const d=await api(`/api/admin/tickets?${new URLSearchParams({status_filter:status,teacher_dir_id,page,limit:25})}`);
  if(!d.items.length){list.innerHTML='<div class="empty">Нет тикетов</div>';return;}
  list.innerHTML=`<div class="section" style="padding:0;overflow:hidden">
    <table class="tbl">
      <thead><tr><th>Номер</th><th>Статус</th><th>Студент</th><th>Преподаватель</th><th>Категория</th><th>Создан</th><th></th></tr></thead>
      <tbody>${d.items.map(t=>`<tr>
        <td><strong>${esc(t.number)}</strong></td>
        <td><span class="badge s-${t.status}">${STATUS[t.status]||t.status}</span></td>
        <td>${esc(t.student_name)}</td>
        <td>${esc(t.teacher_name)}</td>
        <td>${esc(t.category)}</td>
        <td>${fmt(t.created_at)}</td>
        <td><button class="btn btn-ghost btn-sm" onclick="openTicket(${t.id})">Открыть</button></td>
      </tr>`).join('')}</tbody>
    </table>
  </div>`+pager(d.page,d.pages,'tickets');
  list.querySelectorAll('.pager-btn').forEach(b=>{b.onclick=()=>{ticketsState={...ticketsState,page:+b.dataset.page};loadTickets();};});
}

async function openTicket(id){
  showModal('<div class="loading">Загрузка…</div>');
  const t=await api(`/api/admin/tickets/${id}`);
  const hist=t.history.map(h=>`<div class="hist-item"><span class="hist-act">${esc(h.action)}</span>${h.detail?`<span class="hist-det">${esc(h.detail)}</span>`:''}<span class="hist-ts">${fmt(h.ts)}</span></div>`).join('');
  const teachers=(teachersCache||[]).map(tc=>`<option value="${tc.dir_id}"${tc.dir_id===t.teacher_dir_id?' selected':''}>${esc(tc.name)}</option>`).join('');
  setModal(`
    <div class="modal-title">${esc(t.number)}</div>
    <div class="modal-grid">
      <span class="modal-lbl">Статус</span><span class="badge s-${t.status}">${STATUS[t.status]||t.status}</span>
      <span class="modal-lbl">Студент</span><span>${esc(t.student_name)} <small style="color:#94a3b8">(${t.student_id})</small></span>
      <span class="modal-lbl">Преподаватель</span><span>${esc(t.teacher_name)}</span>
      <span class="modal-lbl">Категория</span><span>${esc(t.category)}</span>
      <span class="modal-lbl">Создан</span><span>${fmt(t.created_at)}</span>
      ${t.closed_at?`<span class="modal-lbl">Закрыт</span><span>${fmt(t.closed_at)}</span>`:''}
    </div>
    <div class="modal-text">${esc(t.text)}</div>
    ${t.history.length?`<div class="modal-sep">История</div>${hist}`:''}
    ${t.status!=='closed'?`
      <div class="modal-sep">Действия</div>
      <div style="display:flex;gap:8px;align-items:center;margin-bottom:8px">
        <select id="m-teacher" style="flex:1;padding:9px 10px;border:1.5px solid #e2e8f0;border-radius:9px;font-size:13px;background:#fff">${teachers}</select>
        <button class="btn btn-sm" onclick="doReassign(${id})">Переназначить</button>
      </div>
      <button class="btn btn-danger btn-sm" onclick="doClose(${id})">Закрыть принудительно</button>
    `:''}
    <div class="modal-err" id="m-err"></div>
  `);
}

async function doReassign(id){
  const btn=event.target;btn.disabled=true;btn.textContent='…';
  try{await api(`/api/admin/tickets/${id}/reassign`,{method:'PUT',body:JSON.stringify({teacher_dir_id:document.getElementById('m-teacher').value})});toast('Переназначено');closeModal();loadTickets();}
  catch(e){btn.disabled=false;btn.textContent='Переназначить';document.getElementById('m-err').textContent=e.message;}
}

async function doClose(id){
  const btn=event.target;btn.disabled=true;btn.textContent='Закрытие…';
  try{await api(`/api/admin/tickets/${id}/close`,{method:'POST'});toast('Тикет закрыт');closeModal();loadTickets();}
  catch(e){btn.disabled=false;btn.textContent='Закрыть принудительно';document.getElementById('m-err').textContent=e.message;}
}

/* ── Teachers ── */
async function renderTeachers(el){
  const teachers=await api('/api/admin/teachers');
  el.innerHTML=`<div class="section" style="padding:0;overflow:hidden">
    <table class="tbl">
      <thead><tr><th>Имя</th><th>Кафедра</th><th>Max ID</th><th>Новых</th><th>Активных</th><th>Закрытых</th><th></th></tr></thead>
      <tbody>${teachers.map(t=>`<tr>
        <td><strong>${esc(t.name)}</strong></td>
        <td>${esc(t.department||'—')}</td>
        <td>${t.user_id?`<code style="font-size:12px">${t.user_id}</code>`:'<span class="warn">не привязан</span>'}</td>
        <td><span class="badge s-new">${t.tickets_new}</span></td>
        <td><span class="badge s-in_progress">${t.tickets_active}</span></td>
        <td><span class="badge s-closed">${t.tickets_closed}</span></td>
        <td><button class="btn btn-sm" style="font-size:12px;padding:4px 10px;background:#f1f5f9;border:1px solid #e2e8f0;border-radius:6px;cursor:pointer" onclick="openLinkModal('${t.dir_id}','${esc(t.name)}')">Привязать</button></td>
      </tr>`).join('')}</tbody>
    </table>
  </div>
  <div id="link-modal" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:1000;align-items:center;justify-content:center">
    <div style="background:#fff;border-radius:12px;padding:28px;width:380px;max-width:95vw">
      <h3 style="font-size:16px;margin-bottom:4px">Привязать преподавателя</h3>
      <p id="link-modal-name" style="font-size:13px;color:#64748b;margin-bottom:16px"></p>
      <label style="font-size:13px;font-weight:600;display:block;margin-bottom:6px">Max user_id (числовой ID)</label>
      <input id="link-uid" type="number" placeholder="123456789" style="width:100%;padding:9px 10px;border:1.5px solid #e2e8f0;border-radius:8px;font-size:14px;margin-bottom:12px">
      <div id="link-err" style="color:#991b1b;font-size:13px;margin-bottom:8px;display:none"></div>
      <div style="display:flex;gap:8px">
        <button class="btn btn-primary" onclick="doLinkTeacher()" style="flex:1">Привязать</button>
        <button class="btn" onclick="closeLinkModal()" style="background:#f1f5f9;border:none;border-radius:7px;padding:8px 16px;cursor:pointer">Отмена</button>
      </div>
    </div>
  </div>`;
}

let _linkDirId='';
function openLinkModal(dir_id,name){
  _linkDirId=dir_id;
  document.getElementById('link-modal-name').textContent=name;
  document.getElementById('link-uid').value='';
  document.getElementById('link-err').style.display='none';
  document.getElementById('link-modal').style.display='flex';
}
function closeLinkModal(){document.getElementById('link-modal').style.display='none';}
async function doLinkTeacher(){
  const uid=parseInt(document.getElementById('link-uid').value,10);
  const errEl=document.getElementById('link-err');
  if(!uid||isNaN(uid)){errEl.textContent='Введите корректный user_id';errEl.style.display='block';return;}
  try{
    await api(`/api/admin/teachers/${encodeURIComponent(_linkDirId)}/link-user`,{method:'PUT',body:JSON.stringify({user_id:uid})});
    closeLinkModal();
    toast('Привязано');
    // Reload teachers tab
    const el=document.querySelector('.tab-content');
    if(el)await renderTeachers(el);
  }catch(e){errEl.textContent=e.message||'Ошибка';errEl.style.display='block';}
}

/* ── Pending ── */
async function renderPending(el){
  const items=await api('/api/admin/pending');
  if(!items.length){el.innerHTML='<div class="empty">Очередь пуста</div>';return;}
  el.innerHTML=`<div class="section" style="padding:0;overflow:hidden">
    <table class="tbl">
      <thead><tr><th>ID</th><th>Пользователь</th><th>Создано</th><th>Превью</th><th></th></tr></thead>
      <tbody id="p-tbody">${items.map(p=>{let prev=p.payload;try{prev=JSON.parse(p.payload).text||p.payload;}catch{}return`<tr id="pr-${p.id}">
        <td>${p.id}</td><td>${p.target_user_id}</td><td>${fmt(p.created_at)}</td>
        <td style="max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(prev.slice(0,80))}</td>
        <td><button class="btn btn-danger btn-sm" onclick="delPending(${p.id},this)">Удалить</button></td>
      </tr>`;}).join('')}</tbody>
    </table>
  </div>`;
}

async function delPending(id,btn){
  btn.disabled=true;
  try{await api(`/api/admin/pending/${id}`,{method:'DELETE'});document.getElementById(`pr-${id}`)?.remove();toast('Удалено');}
  catch(e){btn.disabled=false;toast(e.message,'err');}
}

/* ── Pager ── */
function pager(page,pages,scope){
  if(pages<=1)return'';
  const p=page>1?`<button class="btn btn-ghost btn-sm pager-btn" data-scope="${scope}" data-page="${page-1}">← Назад</button>`:'<span></span>';
  const n=page<pages?`<button class="btn btn-ghost btn-sm pager-btn" data-scope="${scope}" data-page="${page+1}">Вперёд →</button>`:'<span></span>';
  return`<div class="pager" style="padding:12px 16px">${p}<span>стр. ${page} / ${pages}</span>${n}</div>`;
}

/* ── Modal ── */
let modalEl=null;
function showModal(html){
  if(!modalEl){
    modalEl=document.createElement('div');modalEl.className='modal-bg';
    modalEl.innerHTML='<div class="modal" id="modal-inner"><button style="float:right;background:none;border:none;font-size:20px;cursor:pointer;color:#64748b" onclick="closeModal()">✕</button><div id="modal-body"></div></div>';
    document.body.appendChild(modalEl);
    modalEl.onclick=e=>{if(e.target===modalEl)closeModal();};
  }
  document.getElementById('modal-body').innerHTML=html;
  modalEl.style.display='flex';
}
function setModal(html){document.getElementById('modal-body').innerHTML=html;}
function closeModal(){if(modalEl)modalEl.style.display='none';}

/* ── Boot ── */
document.getElementById('secret-input').onkeydown=e=>{if(e.key==='Enter')doLogin();};
const saved=sessionStorage.getItem('admin_secret');
if(saved){S=saved;api('/api/admin/stats').then(()=>showApp()).catch(()=>{S='';sessionStorage.removeItem('admin_secret');});}
</script>
</body>
</html>"""


@router.get("/admin", response_class=HTMLResponse)
async def admin_page():
    if not settings.ADMIN_SECRET:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            detail="Admin panel disabled. Set ADMIN_SECRET in .env to enable.",
        )
    return HTMLResponse(_HTML)


@router.post("/admin/set-role")
async def admin_set_role_legacy(
    user_id: int = Form(...),
    role: str = Form(...),
    secret: str = Form(...),
):
    """Legacy form endpoint kept for backwards compat."""
    from sqlalchemy import select as sa_select
    from db.engine import async_session_factory
    from db.models import User, UserRole

    valid_roles = {r.value for r in UserRole}
    if not settings.ADMIN_SECRET or secret != settings.ADMIN_SECRET:
        return HTMLResponse("<p>Неверный секрет</p>", status_code=403)
    if role not in valid_roles:
        return HTMLResponse("<p>Неверная роль</p>", status_code=422)

    async with async_session_factory() as session:
        async with session.begin():
            result = await session.execute(sa_select(User).where(User.user_id == user_id))
            user = result.scalar_one_or_none()
            if user is None:
                return HTMLResponse(f"<p>Пользователь {user_id} не найден</p>", status_code=404)
            user.role = UserRole(role)

    from fastapi.responses import RedirectResponse
    return RedirectResponse("/admin", status_code=303)
