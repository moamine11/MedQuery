// /documents/:id — evidence & document viewer (SRS §05: DOC-01…05 + "highlight unavailable" fallback).
import { t, getLang } from './i18n.js';
import { $, $$, esc, icon, reduced } from './dom.js';
import { api } from './api.js';
import { setUrl } from './router.js';
import { label } from './library.js';

export function mount(root, [id], query) {
  const want = Number(query.get('page')) || null;
  const hl = query.get('hl');
  const citeN = query.get('cite');
  const from = (query.get('from') || '').match(/^\/chat\/c-[a-f0-9]{12}$/) ? query.get('from') : null;
  let doc = null; let idx = 0; let alive = true;
  let pageNums = [];
  const pageCache = new Map();
  let pageReqSeq = 0;
  let zoom = Math.min(160, Math.max(70, Number(localStorage.getItem('dalil.zoom')) || 100));

  const backHref = from || '/library';
  const backLabel = from ? t('nav.chat') : t('doc.back');

  root.innerHTML = `
    <section class="viewer is-loading">
      <header class="viewer-head"><a class="back" data-link href="${esc(backHref)}">${icon('back', 'flip')}<span>${esc(backLabel)}</span></a>
        <div class="vh-main"><div class="skel skel-line w40"></div><div class="skel skel-line w70"></div></div></header>
      <div class="paper-stage"><div class="paper skel-paper"></div></div>
    </section>`;

  load();

  async function load() {
    try {
      const qs = want ? `?page=${encodeURIComponent(String(want))}` : '';
      const r = await api(`/documents/${encodeURIComponent(id)}${qs}`, { timeout: 10000 });
      if (!alive) return;
      doc = r.document;
      pageCache.clear();
      for (const p of (doc.pages || [])) pageCache.set(p.n, p);
      pageNums = Array.isArray(doc.page_numbers) && doc.page_numbers.length
        ? doc.page_numbers
        : (doc.pages || []).map((p) => p.n);
      if (!doc.asset.available || !pageNums.length) return renderRestricted();
      renderDoc();
    } catch (err) {
      if (!alive) return;
      const nf = err.kind === 'notfound';
      root.innerHTML = `
        <section class="page"><div class="empty">
          <span class="empty-ico">${icon(nf ? 'searchx' : 'warn')}</span>
          <h2>${esc(t(nf ? 'doc.notFound' : 'doc.loadFail'))}</h2>
          <p>${esc(t(nf ? 'doc.notFoundBody' : 'doc.loadFailBody'))}</p>
          <div class="state-actions">
            <a class="btn ghost sm" data-link href="${esc(backHref)}">${icon('back', 'flip')}<span>${esc(backLabel)}</span></a>
            ${nf ? '' : `<button class="btn primary sm" type="button" data-retry>${icon('retry')}<span>${esc(t('common.retry'))}</span></button>`}
          </div></div></section>`;
      $('[data-retry]', root)?.addEventListener('click', () => { root.innerHTML = ''; load(); });
    }
  }

  const statusBadge = (d) => d.status === 'superseded'
    ? `<span class="badge badge-warn">${icon('history')}${esc(t('lib.superseded'))}</span>`
    : `<span class="badge badge-ok">${icon('check')}${esc(t('lib.current'))}</span>`;

  function head() {
    return `
      <header class="viewer-head">
        <a class="back" data-link href="${esc(backHref)}">${icon('back', 'flip')}<span>${esc(backLabel)}</span></a>
        <div class="vh-main">
          <div class="vh-badges">${statusBadge(doc)}${doc.temporary ? `<span class="badge badge-warn">${icon('history')}${esc(t('lib.temporary'))}</span>` : ''}${doc.categories.map((c) => `<span class="cat">${esc(label('category', c))}</span>`).join('')}</div>
          <h1 class="vh-title" dir="auto" lang="${esc(doc.language)}">${esc(doc.title)}</h1>
          <p class="vh-sub" dir="auto">${esc(doc.publisher)} · ${esc(doc.edition)}</p>
        </div>
        ${doc.asset.available ? `<div class="vh-toggles">
          <button class="btn ghost sm" type="button" data-toggle="toc" aria-controls="toc" aria-expanded="false">${icon('list')}<span>${esc(t('doc.toggleToc'))}</span></button>
          <button class="btn ghost sm" type="button" data-toggle="info" aria-controls="details" aria-expanded="false">${icon('panel')}<span>${esc(t('doc.toggleInfo'))}</span></button>
        </div>` : ''}
      </header>
      ${doc.status === 'superseded' ? `<div class="banner banner-warn">${icon('history')}<span>${esc(t('doc.oldBanner'))}</span>
        ${doc.superseded_by ? `<a class="btn ghost sm" data-link href="/documents/${esc(doc.superseded_by)}">${esc(t('doc.openCurrent'))}${icon('arrow', 'flip')}</a>` : ''}</div>` : ''}`;
  }

  function details(page) {
    const row = (k, v) => (v ? `<div class="kv"><dt>${esc(t(k))}</dt><dd>${v}</dd></div>` : '');
    const citing = citeN && page != null ? `
      <div class="cited">
        <span class="cited-n">${esc(citeN)}</span>
        <div><p class="cited-k">${esc(t('doc.citing'))}</p>
        <p class="cited-v">${esc(t('doc.section'))} ${esc(sectionFor(want)?.id || '—')} · ${esc(t('doc.page', { n: want }))}</p></div>
      </div>` : '';
    return `
      <h2 class="panel-title">${esc(t('doc.details'))}</h2>
      ${citing}
      <dl class="kv-list">
        ${row('doc.publisher', `<span dir="auto">${esc(doc.publisher)}</span>`)}
        ${row('doc.edition', `<span dir="auto">${esc(doc.edition)}</span>`)}
        ${row('doc.country', esc(label('country', doc.country)))}
        ${row('doc.language', esc(label('language', doc.language)))}
        ${row('doc.specialty', esc(label('specialty', doc.specialty)))}
        ${row('doc.categories', doc.categories.map((c) => esc(label('category', c))).join('<br>'))}
        ${row('doc.status', statusBadge(doc))}
      </dl>
      <h3 class="panel-sub">${esc(t('doc.provenance'))}</h3>
      <dl class="kv-list">
        ${row('doc.source', esc(doc.provenance.source))}
        ${row('doc.indexed', esc(new Date(doc.provenance.indexed_at).toLocaleDateString(getLang() === 'ar' ? 'ar-DZ' : getLang(), { dateStyle: 'long' })))}
        ${row('doc.pages', esc(doc.provenance.pages_indexed))}
        ${row('doc.ref', `<code>${esc(doc.provenance.index_ref)}</code>`)}
      </dl>
      <p class="synthetic-note">${icon('info')}<span>${esc(t('doc.synthetic'))}</span></p>`;
  }

  const sectionFor = (n) => [...(doc.sections || [])].filter((s) => s.page <= n).pop() || null;

  function renderRestricted() {
    root.innerHTML = `
      <section class="viewer viewer-restricted">
        ${head()}
        <div class="restricted-wrap">
          <article class="restricted">
            <span class="restricted-ico">${icon('lock')}</span>
            <h2>${esc(t('doc.restrictedTitle'))}</h2>
            <p>${esc(t('doc.restrictedBody'))}</p>
          </article>
          <aside class="details details-static">${details(null)}</aside>
        </div>
      </section>`;
  }

  function renderDoc() {
    idx = Math.max(0, pageNums.indexOf(want));
    let missing = false;
    if (want && !pageNums.includes(want)) {
      missing = true;
      idx = pageNums.reduce((best, n, i) => (Math.abs(n - want) < Math.abs(pageNums[best] - want) ? i : best), 0);
    }
    root.innerHTML = `
      <section class="viewer">
        ${head()}
        <div class="viewer-grid">
          <aside class="toc side" id="toc" aria-label="${esc(t('doc.contents'))}">
            <div class="side-head"><h2 class="panel-title">${esc(t('doc.contents'))}</h2><button class="icon-btn side-close" type="button" data-close>${icon('x')}</button></div>
            <ol class="toc-list" dir="auto" lang="${esc(doc.language)}">
              ${doc.sections.map((s) => `<li><button type="button" class="toc-item lvl-${s.level || 1}" data-page="${s.page}" data-sec="${esc(s.id)}"><span>${esc(s.title)}</span><span class="toc-p">${s.page}</span></button></li>`).join('')}
            </ol>
          </aside>
          <section class="reader">
            <div class="reader-bar" role="toolbar" aria-label="${esc(t('doc.goto'))}">
              <button class="icon-btn" type="button" data-act="prev" aria-label="${esc(t('doc.prev'))}">${icon('left', 'flip')}</button>
              <label class="page-box"><span class="sr-only">${esc(t('doc.goto'))}</span>
                <select id="pageSel">${pageNums.map((n, i) => `<option value="${i}">${esc(t('doc.page', { n }))}</option>`).join('')}</select></label>
              <button class="icon-btn" type="button" data-act="next" aria-label="${esc(t('doc.next'))}">${icon('right', 'flip')}</button>
              <span class="bar-sep" aria-hidden="true"></span>
              <button class="icon-btn" type="button" data-act="zout" aria-label="${esc(t('doc.zoomOut'))}">${icon('zout')}</button>
              <output class="zoom-val" id="zoomVal" aria-live="polite">${zoom}%</output>
              <button class="icon-btn" type="button" data-act="zin" aria-label="${esc(t('doc.zoomIn'))}">${icon('zin')}</button>
              <span class="bar-sep" aria-hidden="true"></span>
              <button class="icon-btn" type="button" data-act="print" aria-label="${esc(t('doc.print'))}">${icon('print')}</button>
            </div>
            <div class="notice-slot" id="notice">${missing ? `<div class="notice notice-warn">${icon('info')}<span>${esc(t('doc.notInExtract', { n: want }))}</span></div>` : ''}</div>
            <div class="paper-stage" id="stage">
              <article class="paper" id="paper" lang="${esc(doc.language)}" dir="${doc.language === 'ar' ? 'rtl' : 'ltr'}" tabindex="0" aria-live="polite"></article>
            </div>
          </section>
          <aside class="details side" id="details" aria-label="${esc(t('doc.details'))}">
            <div class="side-head side-head-m"><button class="icon-btn side-close" type="button" data-close>${icon('x')}</button></div>
            ${details(want)}
          </aside>
          <div class="side-scrim" data-close></div>
        </div>
      </section>`;

    const viewer = $('.viewer', root);
    $('#pageSel', root).addEventListener('change', (e) => go(Number(e.target.value)));
    $$('[data-act]', root).forEach((b) => b.addEventListener('click', () => act(b.dataset.act)));
    $$('.toc-item', root).forEach((b) => b.addEventListener('click', () => {
      const i = pageNums.indexOf(Number(b.dataset.page));
      if (i >= 0) go(i);
      viewer.classList.remove('show-toc');
    }));
    $$('[data-toggle]', root).forEach((b) => b.addEventListener('click', () => {
      const cls = b.dataset.toggle === 'toc' ? 'show-toc' : 'show-info';
      const on = !viewer.classList.contains(cls);
      viewer.classList.remove('show-toc', 'show-info');
      viewer.classList.toggle(cls, on);
      b.setAttribute('aria-expanded', String(on));
    }));
    $$('[data-close]', root).forEach((b) => b.addEventListener('click', () => viewer.classList.remove('show-toc', 'show-info')));
    renderPage(0);
  }

  function act(a) {
    if (a === 'prev') go(idx - 1);
    if (a === 'next') go(idx + 1);
    if (a === 'zin' || a === 'zout') {
      zoom = Math.min(160, Math.max(70, zoom + (a === 'zin' ? 10 : -10)));
      localStorage.setItem('dalil.zoom', String(zoom));
      $('#paper', root).style.setProperty('--z', zoom / 100);
      $('#zoomVal', root).textContent = `${zoom}%`;
    }
    if (a === 'print') window.print();
  }

  function go(i) {
    if (!doc || i < 0 || i >= pageNums.length || i === idx) return;
    const dirn = i > idx ? 1 : -1;
    idx = i;
    renderPage(dirn);
    const p = pageNums[idx];
    const qs = new URLSearchParams({ page: String(p) });
    if (p === want && hl) qs.set('hl', hl);
    if (p === want && citeN) qs.set('cite', citeN);
    if (from) qs.set('from', from);
    setUrl(`/documents/${encodeURIComponent(doc.id)}?${qs}`);
  }

  async function renderPage(dirn) {
    const pageNo = pageNums[idx];
    const paper = $('#paper', root);
    $('#pageSel', root).value = String(idx);
    $('[data-act=prev]', root).disabled = idx === 0;
    $('[data-act=next]', root).disabled = idx === pageNums.length - 1;

    let page = pageCache.get(pageNo);
    if (!page) {
      const seq = ++pageReqSeq;
      paper.innerHTML = `<div class="paper-body"><div class="skel skel-line w70"></div><div class="skel skel-line w90"></div><div class="skel skel-line w60"></div></div>`;
      try {
        const res = await api(`/documents/${encodeURIComponent(doc.id)}/pages/${pageNo}`, { timeout: 10000 });
        if (!alive || seq !== pageReqSeq) return;
        page = res.page;
        pageCache.set(pageNo, page);
      } catch {
        if (!alive || seq !== pageReqSeq) return;
        paper.innerHTML = `<div class="paper-body"><p class="note">${esc(t('doc.loadFail'))}</p></div>`;
        return;
      }
    }

    const onCited = page.n === want;
    const hlAnchor = onCited && hl && page.blocks.some((b) => b.a === hl) ? hl : null;

    const block = (b) => {
      const id = b.a ? ` id="a-${esc(b.a)}" data-anchor="${esc(b.a)}"` : '';
      if (b.t === 'h2') return `<h2>${esc(b.text)}</h2>`;
      if (b.t === 'h3') return `<h3>${esc(b.text)}</h3>`;
      if (b.t === 'li') return `<p class="li"${id}>${esc(b.text)}</p>`;
      if (b.t === 'note') return `<p class="note"${id}>${esc(b.text)}</p>`;
      if (b.a && b.a === hlAnchor) {
        return `<p class="hl"${id}><span class="hl-text">${esc(b.text)}</span>${citeN ? `<span class="hl-tag" aria-hidden="true">[${esc(citeN)}]</span>` : ''}</p>`;
      }
      return `<p${id}>${esc(b.text)}</p>`;
    };

    const footNote = doc.provenance?.source?.includes('R1') ? t('doc.r1Note') : t('doc.synthetic');
    paper.style.setProperty('--z', zoom / 100);
    paper.innerHTML = `
      <header class="paper-head"><span dir="auto">${esc(doc.short)} · ${esc(doc.edition)}</span><span>${esc(t('doc.page', { n: page.n }))}</span></header>
      <div class="paper-body">${page.blocks.map(block).join('')}</div>
      <footer class="paper-foot"><span>${esc(footNote)}</span><span class="pf-n">${page.n}</span></footer>`;
    paper.setAttribute('aria-label', t('doc.page', { n: page.n }));

    if (dirn && !reduced()) {
      paper.classList.remove('turn-next', 'turn-prev'); void paper.offsetWidth;
      paper.classList.add(dirn > 0 ? 'turn-next' : 'turn-prev');
    }

    // Citation notice (DOC-02/03): highlight, or an explicit "highlight unavailable" — never invented coordinates.
    const notice = $('#notice', root);
    const keepMissing = notice.querySelector('.notice-warn:not(.nohl)');
    notice.querySelectorAll('.cite-notice').forEach((n) => n.remove());
    if (onCited && citeN != null) {
      notice.insertAdjacentHTML('beforeend', hlAnchor
        ? `<div class="notice notice-hl cite-notice">${icon('quote')}<span>${esc(citeN ? t('doc.hl', { n: citeN }) : t('doc.hlPlain'))}</span></div>`
        : `<div class="notice notice-warn nohl cite-notice">${icon('info')}<span>${esc(t('doc.hlNone'))}</span></div>`);
    }
    if (keepMissing && !onCited) keepMissing.remove();

    const sec = sectionFor(page.n);
    $$('.toc-item', root).forEach((b) => b.classList.toggle('active', !!sec && b.dataset.sec === sec.id));

    const stage = $('#stage', root);
    if (hlAnchor) {
      setTimeout(() => {
        const el = paper.querySelector('.hl');
        if (el && alive) stage.scrollTo({ top: Math.max(0, el.offsetTop - stage.clientHeight / 3), behavior: reduced() ? 'auto' : 'smooth' });
      }, 260);
    } else stage.scrollTo({ top: 0 });
  }

  const keys = (e) => {
    if (!doc || /input|textarea|select/i.test(e.target.tagName)) return;
    const rtl = document.documentElement.dir === 'rtl';
    if (e.key === 'ArrowRight') go(idx + (rtl ? -1 : 1));
    if (e.key === 'ArrowLeft') go(idx + (rtl ? 1 : -1));
    if (e.key === 'Escape') $('.viewer', root)?.classList.remove('show-toc', 'show-info');
  };
  document.addEventListener('keydown', keys);

  return () => { alive = false; document.removeEventListener('keydown', keys); };
}
