// /chat — medical assistant chat (SRS §03: CHAT-01…05, SAFE-01…03, SAFE-05).
import { t, getLang, num } from './i18n.js';
import { $, esc, icon, mark, reduced, toast, copyText } from './dom.js';
import { api } from './api.js';
import { setUrl } from './router.js';
import { convos } from './store.js';

// SAFE-05: block obvious identifiers (long digit runs, e-mails, phone numbers, full dates of birth).
const PHI = /(\d[\d\s.-]{8,}\d)|([\w.+-]+@[\w-]+\.[\w.]{2,})|(\b\d{1,2}[/.-]\d{1,2}[/.-](19|20)\d{2}\b)/;
const SUGGESTIONS = [['s1', 'heart'], ['s2', 'baby'], ['s3', 'thermo'], ['s4', 'question']];

const citeHref = (c, convId) => {
  const p = new URLSearchParams({ page: String(c.page), cite: String(c.n) });
  if (c.highlight?.anchor) p.set('hl', c.highlight.anchor);
  if (convId) p.set('from', `/chat/${convId}`);
  return `/documents/${encodeURIComponent(c.document_id)}?${p}`;
};

export function mount(root, [convId]) {
  const conv = { id: convId || null };
  let pending = false;
  let alive = true;
  let ctrl = null;
  let stepTimer = null;
  convos.setActive(conv.id);

  root.innerHTML = `
    <section class="chat ${conv.id ? '' : 'is-empty'}" id="chat">
      <div class="aurora" aria-hidden="true"><i class="a1"></i><i class="a2"></i><i class="a3"></i></div>
      <div class="chat-scroll" id="scroll">
        <div class="thread" id="thread"></div>
      </div>
      <div class="dock">
        <form class="composer" id="composer" novalidate>
          <label for="q" class="sr-only">${esc(t('chat.placeholder'))}</label>
          <textarea id="q" rows="1" maxlength="1000" dir="auto" autocomplete="off" enterkeyhint="send"
            placeholder="${esc(t(conv.id ? 'chat.placeholderFollow' : 'chat.placeholder'))}"></textarea>
          <div class="composer-row">
            <p class="composer-hint" id="hint" role="status" aria-live="polite"></p>
            <span class="composer-count" id="count" aria-hidden="true"></span>
            <button class="send" id="send" type="submit" aria-label="${esc(t('chat.send'))}" disabled>${icon('up')}</button>
          </div>
        </form>
        <p class="disclaimer">${icon('shield')}<span>${esc(t('disclaimer'))}</span><button type="button" class="link" data-guide>${esc(t('disclaimer.more'))}</button></p>
      </div>
    </section>`;

  const chatEl = $('#chat', root);
  const thread = $('#thread', root);
  const scroller = $('#scroll', root);
  const form = $('#composer', root);
  const input = $('#q', root);
  const send = $('#send', root);
  const hint = $('#hint', root);
  const count = $('#count', root);

  // ---------- composer ----------
  const autosize = () => { input.style.height = 'auto'; input.style.height = `${Math.min(input.scrollHeight, 200)}px`; };
  const syncSend = () => { send.disabled = pending || !input.value.trim(); };
  const setHint = (key, kind = '') => { hint.textContent = key ? t(key) : ''; hint.className = `composer-hint ${kind}`; };
  input.addEventListener('input', () => {
    autosize(); syncSend();
    const n = input.value.length;
    count.textContent = n > 800 ? t('chat.count', { n }) : '';
    if (hint.textContent) setHint('');
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); }
  });
  form.addEventListener('submit', (e) => { e.preventDefault(); submit(); });

  function submit() {
    const q = input.value.trim();
    if (pending) return;
    if (!q) { setHint('chat.empty', 'warn'); shake(); return; }
    if (PHI.test(q)) { setHint('chat.phi', 'warn'); shake(); return; }
    ask(q);
  }
  function shake() {
    if (reduced()) return;
    form.classList.remove('shake'); void form.offsetWidth; form.classList.add('shake');
  }
  const scrollEnd = (smooth = true) => scroller.scrollTo({ top: scroller.scrollHeight, behavior: smooth && !reduced() ? 'smooth' : 'auto' });

  // ---------- greeting ----------
  function renderHello() {
    thread.innerHTML = `
      <div class="hello">
        <div class="hello-mark">${mark('mark-xl')}</div>
        <h1 class="hello-title"><span>${esc(t('chat.hello'))}</span></h1>
        <p class="hello-sub">${esc(t('chat.sub'))}</p>
        <div class="suggest">
          ${SUGGESTIONS.map(([k, ic], i) => `
            <button type="button" class="suggestion spot" style="--i:${i}" data-q="${esc(t(`chat.${k}`))}">
              <span class="sg-ico">${icon(ic)}</span>
              <span class="sg-text" dir="auto">${esc(t(`chat.${k}`))}</span>
              <span class="sg-tag">${esc(t(`chat.${k}t`))}</span>
            </button>`).join('')}
        </div>
      </div>`;
    thread.querySelectorAll('.suggestion').forEach((b) => b.addEventListener('click', () => ask(b.dataset.q)));
  }

  async function leaveHello() {
    const hello = $('.hello', thread);
    if (!hello) return;
    if (!reduced()) { hello.classList.add('leaving'); await new Promise((r) => setTimeout(r, 280)); }
    thread.innerHTML = '';
    chatEl.classList.remove('is-empty');
  }

  // ---------- blocks ----------
  const userBlock = (text) => {
    const el = document.createElement('div');
    el.className = 'msg msg-user';
    el.innerHTML = `<div class="bubble" dir="auto"><span class="sr-only">${esc(t('chat.you'))}: </span>${esc(text)}</div>`;
    return el;
  };

  function thinkingBlock() {
    const el = document.createElement('div');
    el.className = 'msg msg-ai thinking';
    el.setAttribute('role', 'status');
    el.innerHTML = `
      <div class="msg-head">${mark('mark-sm is-thinking')}<span class="think-step" id="step">${esc(t('chat.step1'))}</span></div>
      <div class="shimmer" aria-hidden="true"><i></i><i></i><i></i></div>
      <p class="think-slow" hidden>${icon('clock')}<span>${esc(t('chat.slow'))}</span></p>`;
    const steps = ['chat.step1', 'chat.step2', 'chat.step3'];
    let i = 0; const started = Date.now();
    stepTimer = setInterval(() => {
      const s = $('.think-step', el);
      if (!s) return;
      i = Math.min(i + 1, steps.length - 1);
      s.classList.add('swap');
      setTimeout(() => { s.textContent = t(steps[i]); s.classList.remove('swap'); }, 180);
      if (Date.now() - started > 4200) $('.think-slow', el).hidden = false;
    }, 1300);
    return el;
  }
  const stopSteps = () => { clearInterval(stepTimer); stepTimer = null; };

  function tokens(text, cits, counter) {
    return esc(text).split(/(\s+)/).map((tok) => {
      if (!tok || /^\s+$/.test(tok)) return tok;
      const html = tok.replace(/\[(\d+)\]/g, (m, d) => {
        const c = cits.find((x) => String(x.n) === d);
        return c ? `<a class="cite" data-link href="${esc(citeHref(c, conv.id))}" aria-label="${esc(t('chat.cite', { n: d }))}">${d}</a>` : m;
      });
      return `<span class="w" style="--w:${counter.n++}">${html}</span>`;
    }).join('');
  }

  function answerBlock(r, animate, question) {
    const el = document.createElement('div');
    el.className = `msg msg-ai ${animate && !reduced() ? 'stream' : ''}`;

    if (r.status === 'no_context') {
      const diag = r.reason === 'diagnostic_request';
      el.innerHTML = `
        <div class="msg-head">${mark('mark-sm is-muted')}<span class="msg-label">${esc(t('chat.noLabel'))}</span></div>
        <article class="state-card state-nc">
          <span class="state-ico">${icon(diag ? 'shield' : 'searchx')}</span>
          <div class="state-body">
            <h3>${esc(t(diag ? 'chat.diagTitle' : 'chat.noTitle'))}</h3>
            <p>${esc(t(diag ? 'chat.diagBody' : 'chat.noBody'))}</p>
            <div class="state-actions">
              <a class="btn ghost sm" data-link href="/library">${icon('library')}<span>${esc(t('chat.browse'))}</span></a>
              <button class="btn ghost sm" type="button" data-rephrase>${icon('retry')}<span>${esc(t('chat.rephrase'))}</span></button>
            </div>
          </div>
        </article>`;
      $('[data-rephrase]', el).addEventListener('click', () => { input.value = question || ''; autosize(); syncSend(); input.focus(); });
      return el;
    }

    const counter = { n: 0 };
    const cards = r.cards.map((c) => `<article class="answer-card"><p dir="auto">${tokens(c.text, r.citations, counter)}</p></article>`).join('');
    const flagsHtml = Array.isArray(r.safety_flags) && r.safety_flags.length
      ? r.safety_flags.map((f) => {
          const fk = `flag.${f}`;
          const fl = t(fk) === fk ? f.replace(/_/g, ' ') : t(fk);
          return `<span class="pill badge-warn">${icon('info')}<span>${esc(fl)}</span></span>`;
        }).join('')
      : '';
    const caveatsHtml = Array.isArray(r.caveats) && r.caveats.length
      ? `<div class="banner banner-warn">${icon('info')}<span>${r.caveats.map((c) => esc(c)).join(' · ')}</span></div>`
      : '';
    const uiLang = getLang();
    const n = r.citations.length;
    el.innerHTML = `
      <div class="msg-head">
        ${mark('mark-sm')}<span class="msg-label">${esc(t('chat.label'))}</span>
        <span class="pill ${r.verdict === 'qualified' ? 'badge-warn' : 'pill-ok'}">${icon('shield')}<span>${esc(n === 1 ? t('chat.grounded1') : t('chat.grounded', { n }))}</span></span>
        ${flagsHtml}
      </div>
      ${caveatsHtml}
      <div class="answer-cards">${cards}</div>
      <section class="sources" style="--d:${counter.n}" aria-label="${esc(t('chat.sources'))}">
        <h3 class="sources-title">${esc(t('chat.sources'))}</h3>
        <ol class="source-list">
          ${r.citations.map((c, i) => `
            <li style="--s:${i}">
              <a class="source spot" data-link href="${esc(citeHref(c, conv.id))}">
                <span class="source-n">${c.n}</span>
                <span class="source-body">
                  <span class="source-title" dir="auto" lang="${esc(c.language)}">${esc(c.title)}</span>
                  <span class="source-meta"><span dir="auto">${esc(c.publisher)}</span> · ${esc(c.edition)} · §${esc(c.section)} · p.&nbsp;${c.page}${c.language && c.language !== uiLang ? ` · <em>${esc(t('chat.crossLang'))} (${esc(c.language.toUpperCase())})</em>` : ''}${c.highlight ? '' : ` · <em>${esc(t('chat.pageOnly'))}</em>`}</span>
                </span>
                <span class="source-go">${icon('arrow', 'flip')}</span>
              </a>
            </li>`).join('')}
        </ol>
      </section>
      <div class="msg-foot" style="--d:${counter.n}">
        <span class="latency">${icon('clock')}<span>${esc(t('chat.latency', { ms: num(r.latency_ms) }))}</span></span>
        <button class="chip-btn" type="button" data-copy>${icon('copy')}<span>${esc(t('chat.copy'))}</span></button>
        <button class="chip-btn" type="button" data-guide>${icon('info')}<span>${esc(t('disclaimer.more'))}</span></button>
      </div>`;
    $('[data-copy]', el).addEventListener('click', async () => {
      const text = `${r.cards.map((c) => c.text).join('\n\n')}\n\n${t('chat.sources')}:\n${r.citations.map((c) => `[${c.n}] ${c.title} — ${c.edition}, §${c.section}, p. ${c.page}`).join('\n')}\n\n${t('disclaimer')}`;
      if (await copyText(text)) toast(t('chat.copied'));
    });
    return el;
  }

  function errorBlock(err, retry) {
    const map = {
      timeout: ['clock', 'chat.toTitle', 'chat.toBody'],
      index: ['layers', 'chat.idxTitle', 'chat.idxBody'],
      network: ['offline', 'chat.netTitle', 'chat.netBody'],
      limit: ['clock', 'chat.limitTitle', 'chat.limitBody'],
    };
    const [ic, title, body] = map[err.kind] || ['warn', 'chat.errTitle', 'chat.errBody'];
    const code = err.body?.error?.code;
    const el = document.createElement('div');
    el.className = 'msg msg-ai';
    el.innerHTML = `
      <article class="state-card state-err" role="alert">
        <span class="state-ico">${icon(ic)}</span>
        <div class="state-body">
          <h3>${esc(t(title))}</h3>
          <p>${esc(t(body))}${code ? ` <code>${esc(code)}</code>` : ''}</p>
          <div class="state-actions"><button class="btn primary sm" type="button" data-retry>${icon('retry')}<span>${esc(t('chat.retry'))}</span></button></div>
        </div>
      </article>`;
    $('[data-retry]', el).addEventListener('click', () => { el.remove(); retry(); });
    return el;
  }

  // ---------- ask (CHAT-01) ----------
  async function ask(text, { retry = false } = {}) {
    if (pending) return;
    const q = text.trim();
    if (!q) return;
    setHint('');
    if (chatEl.classList.contains('is-empty')) await leaveHello();
    if (!alive) return;
    if (!retry) {
      thread.append(userBlock(q));
      input.value = ''; autosize(); count.textContent = '';
    }
    const thinking = thinkingBlock();
    thread.append(thinking);
    scrollEnd();
    pending = true; syncSend(); form.classList.add('busy'); chatEl.classList.add('is-busy');
    ctrl = new AbortController();
    try {
      const r = await api('/answers', { method: 'POST', body: { question: q, conversation_id: conv.id, lang: getLang() }, timeout: 35000, signal: ctrl.signal });
      if (!alive) return;
      const first = !conv.id;
      conv.id = r.conversation_id;
      if (first) {
        setUrl(`/chat/${conv.id}`);
        convos.setActive(conv.id);
        input.placeholder = t('chat.placeholderFollow');
      }
      const block = answerBlock(r, true, q);
      thinking.replaceWith(block);
      const top = block.offsetTop - 16;
      if (block.offsetHeight > scroller.clientHeight * 0.7) scroller.scrollTo({ top, behavior: reduced() ? 'auto' : 'smooth' });
      else scrollEnd();
      convos.refresh();
    } catch (err) {
      if (!alive || err.kind === 'cancel') return;
      thinking.replaceWith(errorBlock(err, () => ask(q, { retry: true })));
      scrollEnd();
    } finally {
      stopSteps();
      pending = false;
      if (alive) {
        syncSend(); form.classList.remove('busy'); chatEl.classList.remove('is-busy');
        if (matchMedia('(pointer: fine)').matches) input.focus({ preventScroll: true });
      }
    }
  }

  // ---------- reopen (CHAT-03) ----------
  async function load() {
    thread.innerHTML = `<div class="msg msg-ai"><div class="shimmer" aria-hidden="true"><i></i><i></i><i></i></div></div>`;
    try {
      const { conversation } = await api(`/conversations/${conv.id}`, { timeout: 8000 });
      if (!alive) return;
      thread.innerHTML = '';
      let lastQ = '';
      for (const m of conversation.messages) {
        if (m.role === 'user') { lastQ = m.text; thread.append(userBlock(m.text)); }
        else thread.append(answerBlock(m.response, false, lastQ));
      }
      requestAnimationFrame(() => scrollEnd(false));
    } catch (err) {
      if (!alive) return;
      const nf = err.kind === 'notfound';
      thread.innerHTML = `
        <div class="empty">
          <span class="empty-ico">${icon(nf ? 'history' : 'warn')}</span>
          <h2>${esc(t(nf ? 'chat.notFound' : 'chat.loadFail'))}</h2>
          <div class="state-actions">
            <a class="btn primary sm" data-link href="/chat">${icon('plus')}<span>${esc(t('nav.new'))}</span></a>
            ${nf ? '' : `<button class="btn ghost sm" type="button" data-reload>${icon('retry')}<span>${esc(t('common.retry'))}</span></button>`}
          </div>
        </div>`;
      $('[data-reload]', thread)?.addEventListener('click', load);
      if (nf) convos.refresh();
    }
  }

  if (conv.id) load(); else renderHello();
  if (matchMedia('(pointer: fine)').matches) setTimeout(() => input.focus({ preventScroll: true }), 60);

  return () => { alive = false; ctrl?.abort(); stopSteps(); };
}
