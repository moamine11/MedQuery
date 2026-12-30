// /library — clinical document library (SRS §04: LIB-01…05).
import { t } from './i18n.js';
import { $, $$, esc, icon } from './dom.js';
import { api } from './api.js';
import { setUrl } from './router.js';

const KEYS = ['category', 'specialty', 'language', 'country', 'year', 'status'];
const tr = (prefix, v) => {
  const k = `${prefix}.${v}`;
  const out = t(k);
  return out === k ? String(v || '').replace(/_/g, ' ') : out;
};
export const label = (key, v) => ({
  category: () => tr('cat', v), specialty: () => tr('sp', v), language: () => tr('lang', v),
  country: () => tr('country', v), status: () => tr('st', v), year: () => v,
}[key] || (() => v))();

export function docCard(d, i) {
  const old = d.status === 'superseded';
  return `
    <article class="doc-card spot ${old ? 'is-old' : ''}" style="--i:${i}">
      <div class="doc-top">
        <div class="doc-cats">${d.categories.map((c) => `<span class="cat cat-${c}">${esc(label('category', c))}</span>`).join('')}</div>
        <span class="badge ${old ? 'badge-warn' : 'badge-ok'}">${icon(old ? 'history' : 'check')}${esc(t(old ? 'lib.superseded' : 'lib.current'))}</span>${d.temporary ? `<span class="badge badge-warn">${esc(t('lib.temporary'))}</span>` : ''}
      </div>
      <h3 class="doc-title" dir="auto" lang="${esc(d.language)}"><a class="doc-link" data-link href="/documents/${esc(d.id)}">${esc(d.title)}</a></h3>
      <dl class="doc-meta">
        <div><dt>${esc(t('lib.issuer'))}</dt><dd dir="auto">${esc(d.publisher)}</dd></div>
        <div><dt>${esc(t('lib.edition'))}</dt><dd dir="auto">${esc(d.edition)}</dd></div>
        <div><dt>${esc(t('lib.language'))}</dt><dd>${esc(label('language', d.language))}</dd></div>
        <div><dt>${esc(t('lib.country'))}</dt><dd>${esc(label('country', d.country))}</dd></div>
      </dl>
      ${old && d.superseded_by ? `<p class="doc-note">${icon('arrow', 'flip')}<span>${esc(t('lib.replaced'))} <a data-link href="/documents/${esc(d.superseded_by)}" dir="auto">${esc(d.superseded_by_title)}</a></span></p>` : ''}
      <div class="doc-foot">
        <span class="avail ${d.asset.available ? 'yes' : 'no'}">${icon(d.asset.available ? 'file' : 'lock')}${esc(t(d.asset.available ? 'lib.available' : 'lib.restricted'))}</span>
        <span class="doc-open" aria-hidden="true">${esc(t(d.asset.available ? 'lib.open' : 'lib.details'))}${icon('arrow', 'flip')}</span>
      </div>
    </article>`;
}

export function mount(root, _params, query) {
  const state = {
    q: query.get('q') || '',
    f: Object.fromEntries(KEYS.map((k) => [k, new Set((query.get(k) || '').split(',').filter(Boolean))])),
  };
  let alive = true; let seq = 0; let debounce = null; let filtersBuilt = false; let openKey = null;

  root.innerHTML = `
    <section class="page lib">
      <header class="page-head">
        <p class="eyebrow">${icon('library')}<span>${esc(t('nav.library'))}</span></p>
        <h1 class="page-title">${esc(t('lib.title'))}</h1>
        <p class="page-sub">${esc(t('lib.sub'))}</p>
      </header>
      <div class="lib-search">
        <span class="ls-ico">${icon('search')}</span>
        <label class="sr-only" for="libq">${esc(t('lib.search'))}</label>
        <input id="libq" type="search" dir="auto" autocomplete="off" spellcheck="false" value="${esc(state.q)}" placeholder="${esc(t('lib.search'))}">
        <kbd aria-hidden="true">/</kbd>
      </div>
      <div class="filters" id="filters" role="group" aria-label="Filters"></div>
      <div class="lib-meta">
        <p class="lib-count" id="libCount" role="status" aria-live="polite"></p>
        <div class="chips" id="chips"></div>
      </div>
      <div class="doc-grid is-loading" id="grid">${Array.from({ length: 6 }, (_, i) => `<div class="doc-skel" style="--i:${i}"></div>`).join('')}</div>
    </section>`;

  const input = $('#libq', root);
  const grid = $('#grid', root);

  input.addEventListener('input', () => { state.q = input.value; clearTimeout(debounce); debounce = setTimeout(load, 180); });
  input.addEventListener('keydown', (e) => { if (e.key === 'Escape' && input.value) { e.stopPropagation(); input.value = ''; state.q = ''; load(); } });
  const slash = (e) => {
    if (e.key === '/' && !/input|textarea|select/i.test(document.activeElement?.tagName || '')) { e.preventDefault(); input.focus(); }
  };
  document.addEventListener('keydown', slash);
  const outside = (e) => { if (openKey && !e.target.closest('.filter')) closePop(); };
  document.addEventListener('click', outside);

  function params() {
    const p = new URLSearchParams();
    if (state.q.trim()) p.set('q', state.q.trim());
    for (const k of KEYS) if (state.f[k].size) p.set(k, [...state.f[k]].join(','));
    return p;
  }

  async function load() {
    const id = ++seq;
    const p = params();
    setUrl(`/library${p.toString() ? `?${p}` : ''}`);
    grid.classList.add('is-loading');
    try {
      const r = await api(`/documents?${p}`, { timeout: 8000 });
      if (!alive || id !== seq) return;
      buildFilters(r.facets);
      renderChips();
      $('#libCount', root).textContent = r.total === 1 ? t('lib.count1') : t('lib.count', { n: r.total });
      grid.classList.remove('is-loading');
      grid.innerHTML = r.documents.length ? r.documents.map(docCard).join('') : `
        <div class="empty">
          <span class="empty-ico">${icon('searchx')}</span>
          <h2>${esc(t('lib.none'))}</h2><p>${esc(t('lib.noneBody'))}</p>
          <button class="btn ghost sm" type="button" data-clear>${icon('x')}<span>${esc(t('lib.clear'))}</span></button>
        </div>`;
      $('[data-clear]', grid)?.addEventListener('click', clearAll);
    } catch {
      if (!alive || id !== seq) return;
      grid.classList.remove('is-loading');
      grid.innerHTML = `<div class="empty"><span class="empty-ico">${icon('warn')}</span><h2>${esc(t('lib.loadFail'))}</h2>
        <button class="btn primary sm" type="button" data-retry>${icon('retry')}<span>${esc(t('common.retry'))}</span></button></div>`;
      $('[data-retry]', grid).addEventListener('click', load);
    }
  }

  function buildFilters(facets) {
    const host = $('#filters', root);
    if (!filtersBuilt) {
      host.innerHTML = KEYS.map((k) => `
        <div class="filter" data-key="${k}">
          <button class="filter-btn" type="button" aria-expanded="false" aria-controls="fp-${k}">
            <span>${esc(t(`f.${k}`))}</span><span class="fcount" hidden></span>${icon('down', 'chev')}
          </button>
          <div class="filter-pop" id="fp-${k}" hidden>
            <fieldset><legend class="sr-only">${esc(t(`f.${k}`))}</legend>
              ${facets[k].map((o) => `
                <label class="opt">
                  <input type="checkbox" value="${esc(o.value)}" ${state.f[k].has(o.value) ? 'checked' : ''}>
                  <span class="opt-box">${icon('check')}</span>
                  <span class="opt-label">${esc(label(k, o.value))}</span>
                  <span class="opt-n" data-n="${esc(o.value)}">${o.count}</span>
                </label>`).join('')}
            </fieldset>
          </div>
        </div>`).join('');
      $$('.filter', host).forEach((f) => {
        const k = f.dataset.key;
        $('.filter-btn', f).addEventListener('click', () => (openKey === k ? closePop() : openPop(k)));
        f.addEventListener('change', (e) => {
          const v = e.target.value;
          if (e.target.checked) state.f[k].add(v); else state.f[k].delete(v);
          load();
        });
        f.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); closePop(true); } });
      });
      filtersBuilt = true;
    }
    for (const k of KEYS) {
      const f = $(`.filter[data-key="${k}"]`, host);
      const n = state.f[k].size;
      f.classList.toggle('on', n > 0);
      const fc = $('.fcount', f); fc.hidden = !n; fc.textContent = n;
      for (const o of facets[k]) {
        const span = f.querySelector(`[data-n="${CSS.escape(o.value)}"]`);
        if (span) { span.textContent = o.count; span.closest('.opt').classList.toggle('zero', o.count === 0 && !state.f[k].has(o.value)); }
      }
    }
  }

  function openPop(k) {
    closePop();
    const f = $(`.filter[data-key="${k}"]`, root);
    $('.filter-pop', f).hidden = false;
    $('.filter-btn', f).setAttribute('aria-expanded', 'true');
    openKey = k;
    $('input', f)?.focus({ preventScroll: true });
  }
  function closePop(focus = false) {
    if (!openKey) return;
    const f = $(`.filter[data-key="${openKey}"]`, root);
    if (f) { $('.filter-pop', f).hidden = true; $('.filter-btn', f).setAttribute('aria-expanded', 'false'); if (focus) $('.filter-btn', f).focus(); }
    openKey = null;
  }

  function renderChips() {
    const chips = [];
    for (const k of KEYS) for (const v of state.f[k]) chips.push(`<button class="chip" type="button" data-k="${k}" data-v="${esc(v)}"><span class="chip-k">${esc(t(`f.${k}`))}</span>${esc(label(k, v))}${icon('x')}</button>`);
    const host = $('#chips', root);
    host.innerHTML = chips.length ? `${chips.join('')}<button class="link clear-all" type="button">${esc(t('lib.clear'))}</button>` : '';
    $$('.chip', host).forEach((c) => c.addEventListener('click', () => {
      state.f[c.dataset.k].delete(c.dataset.v);
      const box = root.querySelector(`.filter[data-key="${c.dataset.k}"] input[value="${CSS.escape(c.dataset.v)}"]`);
      if (box) box.checked = false;
      load();
    }));
    $('.clear-all', host)?.addEventListener('click', clearAll);
  }

  function clearAll() {
    for (const k of KEYS) state.f[k].clear();
    $$('.filter input', root).forEach((i) => { i.checked = false; });
    state.q = ''; input.value = '';
    load();
  }

  load();
  return () => { alive = false; clearTimeout(debounce); document.removeEventListener('keydown', slash); document.removeEventListener('click', outside); };
}
