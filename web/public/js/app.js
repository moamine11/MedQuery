// Dalil app shell: navigation rail, top bar, service status, settings, routing.
import { t, getLang, setLang, LANGS, num } from './i18n.js';
import { $, $$, esc, icon, mark, reduced, confirmDialog, toast, relTime } from './dom.js';
import { api, scenario } from './api.js';
import { onRoute, navigate } from './router.js';
import { convos } from './store.js';
import * as chat from './chat.js';
import * as library from './library.js';
import * as viewer from './viewer.js';
import * as calc from './calc.js';

const ROUTES = [
  { re: /^\/chat(?:\/(c-[a-f0-9]{12}))?\/?$/, view: chat, nav: 'chat', title: 'nav.chat' },
  { re: /^\/library\/?$/, view: library, nav: 'library', title: 'nav.library' },
  { re: /^\/documents\/([\w-]{1,64})\/?$/, view: viewer, nav: 'library', title: 'nav.library' },
  { re: /^\/calculators(?:\/([\w-]{1,40}))?\/?$/, view: calc, nav: 'calculators', title: 'nav.calculators' },
];

let cleanup = null;
let current = null;

function resolve() {
  for (const r of ROUTES) { const m = r.re.exec(location.pathname); if (m) return { route: r, params: m.slice(1) }; }
  return null;
}

function render({ animate = true } = {}) {
  const hit = resolve();
  if (!hit) { history.replaceState(null, '', '/chat'); return render({ animate }); }
  const swap = () => {
    try { cleanup?.(); } catch { /* ignore */ }
    cleanup = null;
    const view = $('#view');
    view.className = `view view-${hit.route.nav}`;
    view.innerHTML = '';
    view.scrollTop = 0;
    cleanup = hit.route.view.mount(view, hit.params, new URLSearchParams(location.search)) || null;
    current = hit.route;
    document.title = `${t(hit.route.title)} · Dalil`;
    setActiveNav(hit.route.nav);
    closeDrawer();
  };
  if (animate && document.startViewTransition && !reduced()) document.startViewTransition(swap);
  else swap();
}
onRoute(render);

// ---------------- shell ----------------
function renderShell() {
  $('#rail').innerHTML = `
    <div class="rail-top">
      <a class="brand" href="/chat" data-link aria-label="Dalil">
        ${mark('mark-brand')}
        <span class="brand-text"><strong>Dalil</strong><small>${esc(t('brand.tag'))}</small></span>
      </a>
      <button class="icon-btn rail-close" id="railClose" type="button" aria-label="${esc(t('nav.close'))}">${icon('x')}</button>
    </div>
    <button class="new-chat" id="newChat" type="button"><span class="nc-ico">${icon('plus')}</span><span>${esc(t('nav.new'))}</span><kbd>⌘K</kbd></button>
    <nav class="nav" aria-label="Primary">
      ${[['chat', 'chat', '/chat'], ['library', 'library', '/library'], ['calculators', 'calc', '/calculators']].map(([k, ic, href]) =>
        `<a class="nav-item" data-link data-nav="${k}" href="${href}">${icon(ic)}<span>${esc(t(`nav.${k}`))}</span></a>`).join('')}
    </nav>
    <section class="history" aria-labelledby="histLabel">
      <h2 class="rail-label" id="histLabel">${icon('history')}<span>${esc(t('nav.recent'))}</span></h2>
      <ul class="hist-list" id="histList"></ul>
    </section>
    <div class="rail-foot">
      <button class="rail-btn" type="button" data-guide>${icon('info')}<span>${esc(t('nav.guide'))}</span></button>
      <button class="rail-btn" type="button" id="openSettings">${icon('sliders')}<span>${esc(t('nav.settings'))}</span></button>
      <p class="rail-note"><span class="rn-dot"></span>${esc(t('nav.local'))}</p>
    </div>`;

  const langs = Object.keys(LANGS);
  $('#topbar').innerHTML = `
    <button class="icon-btn menu-btn" id="menuBtn" type="button" aria-label="${esc(t('nav.menu'))}" aria-controls="rail" aria-expanded="false">${icon('menu')}</button>
    <a class="top-brand" href="/chat" data-link aria-label="Dalil">${mark('mark-sm')}<strong>Dalil</strong></a>
    <div class="top-spacer"></div>
    <button class="status-pill" id="statusPill" type="button" aria-haspopup="dialog" aria-expanded="false" aria-controls="statusPop">
      <span class="sp-dot" aria-hidden="true"></span><span class="sp-text" id="statusText">${esc(t('status.checking'))}</span>
    </button>
    <div class="seg" role="radiogroup" aria-label="${esc(t('set.lang'))}" style="--n:${langs.length};--idx:${langs.indexOf(getLang())}">
      <span class="seg-thumb" aria-hidden="true"></span>
      ${langs.map((l) => `<button type="button" role="radio" aria-checked="${l === getLang()}" data-lang="${l}" lang="${l}" title="${LANGS[l].name}">${LANGS[l].short}</button>`).join('')}
    </div>
    <button class="icon-btn" id="themeBtn" type="button" aria-label="${esc(t('set.theme'))}">${icon(document.documentElement.dataset.theme === 'light' ? 'moon' : 'sun')}</button>`;

  $('#newChat').addEventListener('click', () => { navigate('/chat'); });
  $('#railClose').addEventListener('click', closeDrawer);
  $('#menuBtn').addEventListener('click', openDrawer);
  $('#openSettings').addEventListener('click', openSettings);
  $('#themeBtn').addEventListener('click', () => setTheme(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light'));
  $('#statusPill').addEventListener('click', toggleStatus);
  $$('.seg [data-lang]').forEach((b) => b.addEventListener('click', () => setLang(b.dataset.lang)));
  renderHistory();
  renderStatus();
  if (current) setActiveNav(current.nav);
}

function setActiveNav(nav) {
  $$('.nav-item').forEach((a) => {
    const on = a.dataset.nav === nav;
    a.classList.toggle('active', on);
    if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
}

// ---------------- history sidebar ----------------
function renderHistory() {
  const ul = $('#histList');
  if (!ul) return;
  if (!convos.items.length) {
    ul.innerHTML = `<li class="hist-empty">${esc(t('nav.noHistory'))}</li>`;
    return;
  }
  ul.innerHTML = convos.items.map((c) => {
    const fresh = convos.loaded && !convos.seen.has(c.id);
    return `<li class="hist ${c.id === convos.active ? 'active' : ''} ${fresh ? 'fresh' : ''}">
      <a class="hist-link" data-link href="/chat/${c.id}" ${c.id === convos.active ? 'aria-current="page"' : ''}>
        <span class="hist-title" dir="auto">${esc(c.title)}</span><span class="hist-time">${esc(relTime(c.updated_at))}</span>
      </a>
      <button class="hist-del" type="button" data-del="${c.id}" aria-label="${esc(t('nav.delete'))}: ${esc(c.title)}">${icon('trash')}</button>
    </li>`;
  }).join('');
  convos.items.forEach((c) => convos.seen.add(c.id));
}
convos.subscribe(renderHistory);

document.addEventListener('click', async (e) => {
  const del = e.target.closest('[data-del]');
  if (!del) return;
  e.preventDefault();
  const id = del.dataset.del;
  const c = convos.items.find((x) => x.id === id);
  const ok = await confirmDialog({ title: t('chat.delTitle'), body: t('chat.delBody', { title: c?.title || '' }), confirm: t('common.delete') });
  if (!ok) return;
  try {
    await api(`/conversations/${id}`, { method: 'DELETE', timeout: 8000 });
  } catch (err) {
    if (err.kind !== 'notfound') { toast(t('chat.errTitle'), 'warn'); return; }
  }
  convos.remove(id);
  toast(t('chat.deleted'));
  if (convos.active === id) navigate('/chat', { replace: true });
});

// ---------------- drawer (narrow screens) ----------------
function openDrawer() {
  $('#app').classList.add('nav-open');
  $('#menuBtn')?.setAttribute('aria-expanded', 'true');
  setTimeout(() => $('#rail .nav-item.active, #rail .nav-item')?.focus(), 50);
}
function closeDrawer() {
  if (!$('#app').classList.contains('nav-open')) return;
  $('#app').classList.remove('nav-open');
  $('#menuBtn')?.setAttribute('aria-expanded', 'false');
}
$('#scrim').addEventListener('click', closeDrawer);

// ---------------- service status (SRS §09: ready / updating / unavailable / offline) ----------------
const service = { kind: 'checking', data: null };
let statusTimer = null;

async function pollStatus() {
  clearTimeout(statusTimer);
  if (!navigator.onLine) { service.kind = 'offline'; }
  else {
    try { service.data = await api('/status', { timeout: 6000 }); service.kind = service.data.index.state; }
    catch { service.kind = 'offline'; }
  }
  renderStatus();
  statusTimer = setTimeout(pollStatus, 20000);
}

function renderStatus() {
  const pill = $('#statusPill');
  if (!pill) return;
  const label = { ready: 'status.ready', updating: 'status.updating', unavailable: 'status.unavailable', offline: 'status.offline', checking: 'status.checking' }[service.kind];
  pill.dataset.state = service.kind;
  $('#statusText').textContent = t(label);
  pill.setAttribute('aria-label', t(label));
  const railNote = $('.rail-note');
  if (railNote && service.data) {
    railNote.innerHTML = `<span class="rn-dot"></span>${esc(t(service.data.mode === 'live' ? 'nav.live' : 'nav.local'))}`;
  }
  if (!$('#statusPop').hidden) fillStatusPop();
}

function fillStatusPop() {
  const d = service.data;
  const pop = $('#statusPop');
  const row = (k, v) => `<div class="kv"><dt>${esc(t(k))}</dt><dd>${v}</dd></div>`;
  pop.innerHTML = `
    <div class="pop-head"><span class="sp-dot" data-state="${service.kind}"></span><h2>${esc(t('status.title'))}</h2></div>
    ${service.kind === 'offline' || !d ? `<p class="pop-text">${esc(t('status.offlineBody'))}</p>` : `
    <dl class="kv-list">
      ${row('status.index', `<span class="state-tag" data-state="${d.index.state}">${esc(t(`status.${d.index.state}`))}</span>`)}
      ${row('status.nlp', `<span class="state-tag" data-state="${d.nlp.state === 'ok' ? 'ready' : d.nlp.state === 'degraded' ? 'updating' : 'unavailable'}">${esc(t(d.nlp.state === 'ok' ? 'status.ok' : d.nlp.state === 'degraded' ? 'status.degraded' : 'status.unavailable'))}</span>`)}
      ${row('status.mode', esc(t(d.mode === 'live' ? 'status.live' : 'status.mock')))}
      ${d.nlp?.retrieval_mode ? row('status.retrieval', `<code>${esc(d.nlp.retrieval_mode)}</code>`) : ''}
      ${d.nlp?.model ? row('status.model', `<code>${esc(d.nlp.model)}</code>`) : ''}
      ${row('status.docs', num(d.index.documents))}
      ${row('status.passages', num(d.index.passages))}
      ${row('status.version', `<code>${esc(d.index.version)}</code>`)}
      ${row('status.last', d.index.last_indexed ? esc(new Date(d.index.last_indexed).toLocaleString(LANGS[getLang()].locale, { dateStyle: 'medium', timeStyle: 'short' })) : '—')}
      ${row('status.api', `<code>v${esc(d.api_version)}</code>`)}
    </dl>`}
    <button class="btn ghost sm pop-btn" type="button" data-scn>${icon('sliders')}${esc(t('set.scenario'))}: ${esc(t(`sc.${scenario.get()}`))}</button>`;
  pop.querySelector('[data-scn]').addEventListener('click', () => { closeStatus(); openSettings(); });
}

function toggleStatus() {
  const pop = $('#statusPop');
  if (pop.hidden) {
    fillStatusPop();
    pop.hidden = false;
    $('#statusPill').setAttribute('aria-expanded', 'true');
    pollStatus();
  } else closeStatus();
}
function closeStatus() {
  $('#statusPop').hidden = true;
  $('#statusPill')?.setAttribute('aria-expanded', 'false');
}
document.addEventListener('click', (e) => {
  if (!$('#statusPop').hidden && !e.target.closest('#statusPop, #statusPill')) closeStatus();
});

// ---------------- theme, settings, guidance ----------------
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  localStorage.setItem('dalil.theme', theme);
  $('meta[name=theme-color]').content = theme === 'light' ? '#f6f7fb' : '#07090f';
  const b = $('#themeBtn'); if (b) b.innerHTML = icon(theme === 'light' ? 'moon' : 'sun');
}

function openSettings() {
  const dlg = $('#settingsDlg');
  const theme = document.documentElement.dataset.theme;
  const sc = scenario.get();
  const opt = (name, value, checked, label, ic) => `<label class="choice"><input type="radio" name="${name}" value="${value}" ${checked ? 'checked' : ''}><span class="choice-box">${ic ? icon(ic) : ''}<span>${esc(label)}</span></span></label>`;
  dlg.innerHTML = `<div class="modal-body">
    <div class="modal-head"><h2 class="modal-title">${esc(t('set.title'))}</h2><button class="icon-btn" type="button" data-close aria-label="${esc(t('common.close'))}">${icon('x')}</button></div>
    <fieldset class="set-group"><legend>${esc(t('set.theme'))}</legend><div class="choices c2">
      ${opt('theme', 'dark', theme !== 'light', t('set.dark'), 'moon')}${opt('theme', 'light', theme === 'light', t('set.light'), 'sun')}</div></fieldset>
    <fieldset class="set-group"><legend>${esc(t('set.lang'))}</legend><div class="choices c3">
      ${Object.entries(LANGS).map(([k, v]) => opt('lang', k, k === getLang(), v.name)).join('')}</div></fieldset>
    <fieldset class="set-group"><legend>${esc(t('set.scenario'))}</legend><p class="set-help">${esc(t('set.scenarioBody'))}</p><div class="choices c2">
      ${['normal', 'slow', 'timeout', 'error', 'index_down', 'updating'].map((k) => opt('scenario', k, k === sc, t(`sc.${k}`))).join('')}</div></fieldset>
  </div>`;
  dlg.querySelector('[data-close]').addEventListener('click', () => dlg.close());
  dlg.onchange = (e) => {
    const { name, value } = e.target;
    if (name === 'theme') setTheme(value);
    if (name === 'lang') { dlg.close(); setLang(value); }
    if (name === 'scenario') { scenario.set(value); toast(`${t('set.scenario')}: ${t(`sc.${value}`)}`); }
  };
  dlg.showModal();
}

function openGuide() {
  const dlg = $('#guideDlg');
  dlg.innerHTML = `<div class="modal-body">
    <div class="modal-head"><h2 class="modal-title">${mark('mark-sm')}${esc(t('guide.title'))}</h2><button class="icon-btn" type="button" data-close aria-label="${esc(t('common.close'))}">${icon('x')}</button></div>
    <p class="guide-disc">${icon('shield')}<strong>${esc(t('disclaimer'))}</strong></p>
    <div class="guide-grid">
      ${[['guide.h1', 'guide.p1', 'library'], ['guide.h2', 'guide.p2', 'warn'], ['guide.h3', 'guide.p3', 'quote'], ['guide.h4', 'guide.p4', 'lock']].map(([h, p, ic], i) =>
        `<section class="guide-item" style="--i:${i}"><span class="gi-ico">${icon(ic)}</span><h3>${esc(t(h))}</h3><p>${esc(t(p))}</p></section>`).join('')}
    </div></div>`;
  dlg.querySelector('[data-close]').addEventListener('click', () => dlg.close());
  dlg.showModal();
}

// ---------------- global listeners ----------------
document.addEventListener('click', (e) => {
  const a = e.target.closest('a[data-link]');
  if (a && !e.defaultPrevented && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey && !e.altKey) {
    e.preventDefault();
    navigate(a.getAttribute('href'));
    return;
  }
  if (e.target.closest('[data-guide]')) { e.preventDefault(); openGuide(); }
});

for (const dlg of [$('#settingsDlg'), $('#guideDlg')]) {
  dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); }); // backdrop click
}

document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { closeDrawer(); closeStatus(); }
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (location.pathname.startsWith('/library')) $('#libq')?.focus();
    else navigate('/chat');
  }
});

// Cursor spotlight on cards (.spot)
document.addEventListener('pointermove', (e) => {
  const c = e.target.closest?.('.spot');
  if (!c) return;
  const r = c.getBoundingClientRect();
  c.style.setProperty('--mx', `${e.clientX - r.left}px`);
  c.style.setProperty('--my', `${e.clientY - r.top}px`);
}, { passive: true });

window.addEventListener('popstate', () => render());
window.addEventListener('online', pollStatus);
window.addEventListener('offline', pollStatus);
window.addEventListener('dalil:scenario', pollStatus);
window.addEventListener('dalil:lang', () => { renderShell(); render({ animate: false }); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) pollStatus(); });

// ---------------- boot ----------------
setTheme(document.documentElement.dataset.theme || 'dark');
renderShell();
render({ animate: false });
pollStatus();
convos.refresh();
requestAnimationFrame(() => document.body.classList.add('ready'));
