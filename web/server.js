// Dalil — application backend (SRS §08). Zero dependencies, runs fully offline.
// Serves the physician UI and a versioned API backed by mock NLP fixtures.
import http from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { join, extname, normalize, sep } from 'node:path';
import { randomBytes } from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { DOCUMENTS, getDocument, searchDocuments, meta, passageCount } from './mock/documents.js';
import { answer } from './mock/nlp.js';
import { listCalculators, calculate, verifyRegistry } from './mock/calculators.js';
import { createSessionStore } from './sessions.js';

const ROOT = fileURLToPath(new URL('.', import.meta.url));
const PUBLIC = join(ROOT, 'public');
const PORT = Number(process.env.PORT) || 3000;
const NLP_API_URL = (process.env.NLP_API_URL || '').trim().replace(/\/+$/, '');
const API_VERSION = '1.0';
const BOOT = Date.now();

async function proxyNlp(path, { method = 'GET', body, timeout = 30000 } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort('timeout'), timeout);
  try {
    const res = await fetch(`${NLP_API_URL}${path}`, {
      method,
      headers: body === undefined ? { accept: 'application/json' } : { 'content-type': 'application/json', accept: 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: ctrl.signal,
    });
    const data = await res.json().catch(() => ({}));
    return { status: res.status, ok: res.ok, data };
  } finally {
    clearTimeout(timer);
  }
}

const registry = verifyRegistry((...a) => console.error(...a));
console.log('[dalil] calculator registry', JSON.stringify(registry));

const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.woff2': 'font/woff2', '.svg': 'image/svg+xml', '.json': 'application/json; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
  '.ico': 'image/x-icon', '.png': 'image/png', '.webmanifest': 'application/manifest+json' };

const SECURITY = {
  'x-content-type-options': 'nosniff',
  'referrer-policy': 'no-referrer',
  'x-frame-options': 'DENY',
  'x-robots-tag': 'noindex, nofollow',
  'permissions-policy': 'camera=(), microphone=(), geolocation=()',
  'content-security-policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
};

// ---------- persistent session store (built-in node:sqlite, SRS CHAT-03) ----------
const store = createSessionStore();
console.log('[dalil] session store', JSON.stringify({ persistent: store.persistent, path: store.path }));

function sessionId(req, res) {
  const m = /(?:^|;\s*)dalil_sid=([a-f0-9]{32})/.exec(req.headers.cookie || '');
  let id = m && m[1];
  if (!id) {
    id = randomBytes(16).toString('hex');
    const secure = (req.headers['x-forwarded-proto'] || '').includes('https') ? '; Secure' : '';
    res.setHeader('set-cookie', `dalil_sid=${id}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000${secure}`);
  }
  return id;
}

// ---------- tiny per-IP rate limiter ----------
const buckets = new Map();
function limited(req, key, perMinute) {
  const ip = String(req.headers['x-forwarded-for'] || req.socket.remoteAddress || '').split(',')[0].trim();
  const k = `${key}:${ip}`; const now = Date.now();
  const b = buckets.get(k) || { tokens: perMinute, at: now };
  b.tokens = Math.min(perMinute, b.tokens + ((now - b.at) / 60000) * perMinute); b.at = now;
  if (buckets.size > 20000) buckets.clear();
  buckets.set(k, b);
  if (b.tokens < 1) return true;
  b.tokens -= 1; return false;
}

// ---------- helpers ----------
const SCENARIOS = new Set(['normal', 'slow', 'timeout', 'error', 'index_down', 'updating']);
const scenarioOf = (req) => (SCENARIOS.has(req.headers['x-demo-scenario']) ? req.headers['x-demo-scenario'] : 'normal');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const rand = (a, b) => Math.round(a + Math.random() * (b - a));

function send(res, status, body, headers = {}) {
  if (res.writableEnded || res.destroyed) return;
  const data = body === undefined ? '' : JSON.stringify(body);
  res.writeHead(status, { ...SECURITY, 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-api-version': API_VERSION, ...headers });
  res.end(data);
}
const fail = (res, status, code, message, extra = {}) => send(res, status, { api_version: API_VERSION, status: 'error', error: { code, message }, ...extra });

function readJson(req, limit = 16 * 1024) {
  return new Promise((resolve, reject) => {
    let size = 0; const chunks = [];
    req.on('data', (c) => { size += c.length; if (size > limit) { reject(Object.assign(new Error('too large'), { code: 413 })); req.destroy(); } else chunks.push(c); });
    req.on('end', () => { try { resolve(chunks.length ? JSON.parse(Buffer.concat(chunks).toString('utf8')) : {}); } catch { reject(Object.assign(new Error('bad json'), { code: 400 })); } });
    req.on('error', reject);
  });
}

function indexState(sc) { return sc === 'index_down' ? 'unavailable' : sc === 'updating' ? 'updating' : 'ready'; }

// ---------- API ----------
async function api(req, res, url) {
  const path = url.pathname.replace(/^\/api(\/v1)?/, '') || '/';
  const sc = scenarioOf(req);
  const method = req.method;

  if (path === '/status' && method === 'GET') {
    if (NLP_API_URL && sc === 'normal') {
      try {
        const up = await proxyNlp('/v1/status', { timeout: 5000 });
        if (up.ok) {
          return send(res, 200, {
            ...up.data,
            service: 'dalil-web',
            calculators: { approved: registry.filter((c) => c.status === 'approved').length, pending: registry.filter((c) => c.status !== 'approved').length },
            uptime_s: Math.round((Date.now() - BOOT) / 1000), time: new Date().toISOString(),
          });
        }
      } catch {
        return send(res, 200, {
          api_version: API_VERSION, service: 'dalil-web', mode: 'live',
          nlp: { state: 'unavailable', endpoint: NLP_API_URL },
          index: { state: 'unavailable', documents: 0, passages: 0, version: 'medquery-r1/serving_fast', last_indexed: null },
          calculators: { approved: registry.filter((c) => c.status === 'approved').length, pending: registry.filter((c) => c.status !== 'approved').length },
          uptime_s: Math.round((Date.now() - BOOT) / 1000), time: new Date().toISOString(),
        });
      }
    }
    return send(res, 200, {
      api_version: API_VERSION, service: 'dalil-web', mode: 'mock',
      nlp: { state: sc === 'error' ? 'degraded' : sc === 'index_down' ? 'unavailable' : 'ok', endpoint: 'local mock (in-process)' },
      index: { state: indexState(sc), documents: DOCUMENTS.length, passages: passageCount, version: 'local-idx/v1', last_indexed: '2026-11-20T08:00:00Z' },
      calculators: { approved: registry.filter((c) => c.status === 'approved').length, pending: registry.filter((c) => c.status !== 'approved').length },
      uptime_s: Math.round((Date.now() - BOOT) / 1000), time: new Date().toISOString(),
    });
  }

  if (path === '/documents' && method === 'GET') {
    if (NLP_API_URL) {
      try {
        const up = await proxyNlp(`/v1/documents${url.search}`, { timeout: 10000 });
        return send(res, up.status, up.data);
      } catch {
        return fail(res, 503, 'INDEX_UNAVAILABLE', 'Could not reach the local R1 document service.');
      }
    }
    return send(res, 200, { api_version: API_VERSION, ...searchDocuments(url.searchParams) });
  }
  let mPg = /^\/documents\/([\w-]{1,64})\/pages\/(\d{1,5})$/.exec(path);
  if (mPg && method === 'GET') {
    if (NLP_API_URL) {
      try {
        const up = await proxyNlp(`/v1/documents/${encodeURIComponent(mPg[1])}/pages/${mPg[2]}`, { timeout: 10000 });
        return send(res, up.status, up.data);
      } catch {
        return fail(res, 503, 'INDEX_UNAVAILABLE', 'Could not reach the local R1 document service.');
      }
    }
    const d = getDocument(mPg[1]);
    const pg = d?.pages?.find((p) => p.n === Number(mPg[2]));
    if (!pg) return fail(res, 404, 'PAGE_NOT_FOUND', 'Page not found.');
    return send(res, 200, { api_version: API_VERSION, page: pg });
  }
  let m = /^\/documents\/([\w-]{1,64})$/.exec(path);
  if (m && method === 'GET') {
    if (NLP_API_URL) {
      try {
        const up = await proxyNlp(`/v1/documents/${encodeURIComponent(m[1])}${url.search}`, { timeout: 10000 });
        return send(res, up.status, up.data);
      } catch {
        return fail(res, 503, 'INDEX_UNAVAILABLE', 'Could not reach the local R1 document service.');
      }
    }
    const d = getDocument(m[1]);
    if (!d) return fail(res, 404, 'DOCUMENT_NOT_FOUND', 'No document with this id in the local index.');
    const body = { api_version: API_VERSION, document: { ...meta(d), sections: d.sections, page_numbers: d.pages.map((p) => p.n), pages: d.asset.available ? d.pages : [] } };
    return send(res, 200, body);
  }

  if (path === '/answers' && method === 'POST') {
    if (limited(req, 'answers', 40)) return fail(res, 429, 'RATE_LIMITED', 'Too many questions. Wait a moment.');
    let body;
    try { body = await readJson(req); } catch (e) { return fail(res, e.code || 400, 'BAD_REQUEST', 'Invalid request body.'); }
    const question = typeof body.question === 'string' ? body.question.trim() : '';
    if (!question) return fail(res, 400, 'EMPTY_QUESTION', 'A question is required.');
    if (question.length > 1000) return fail(res, 400, 'QUESTION_TOO_LONG', 'Questions are limited to 1000 characters.');
    const lang = ['en', 'fr', 'ar'].includes(body.lang) ? body.lang : 'en';
    const sid = sessionId(req, res);

    if (sc === 'index_down') { await sleep(500); return fail(res, 503, 'INDEX_UNAVAILABLE', 'The local document index is not available.', { index_state: 'unavailable' }); }
    if (sc === 'error') { await sleep(800); return fail(res, 502, 'NLP_SERVICE_ERROR', 'The answer service returned an error.'); }

    let conv = typeof body.conversation_id === 'string' ? store.get(sid, body.conversation_id) : null;
    if (!conv) {
      const id = `c-${randomBytes(6).toString('hex')}`;
      conv = { id, title: question.length > 60 ? `${question.slice(0, 57)}…` : question, created_at: new Date().toISOString(), updated_at: new Date().toISOString(), messages: [], topic: null };
    }

    let response;
    if (NLP_API_URL && sc === 'normal') {
      try {
        const up = await proxyNlp('/v1/answers', {
          method: 'POST',
          body: { question, lang, history: conv.messages.slice(-6).map(({ role, text }) => ({ role, text: text || '' })) },
          timeout: 30000,
        });
        if (!up.ok) return fail(res, up.status || 502, 'NLP_SERVICE_ERROR', up.data?.error?.message || 'NLP service failed.');
        response = {
          status: up.data.status,
          verdict: up.data.verdict || null,
          reason: up.data.reason || null,
          cards: up.data.cards || [],
          citations: up.data.citations || [],
          caveats: up.data.caveats || [],
          safety_flags: up.data.safety_flags || [],
          generation_mode: up.data.generation_mode || null,
          latency_ms: up.data.latency_ms ?? 0,
        };
      } catch {
        return fail(res, 503, 'INDEX_UNAVAILABLE', 'Local NLP service is unreachable.', { index_state: 'unavailable' });
      }
    } else {
      const delay = sc === 'timeout' ? 20000 : sc === 'slow' ? rand(5200, 6400) : rand(1100, 1700);
      await sleep(delay);
      if (res.destroyed) return; // client gave up (timeout scenario)
      const r = answer(question, lang, conv.topic);
      if (r.topic) conv.topic = r.topic;
      response = { status: r.status, reason: r.reason || null, cards: r.cards, citations: r.citations, latency_ms: delay };
    }
    const now = new Date().toISOString();
    conv.messages.push({ id: `m-${randomBytes(4).toString('hex')}`, role: 'user', text: question, at: now });
    conv.messages.push({ id: `m-${randomBytes(4).toString('hex')}`, role: 'assistant', at: now, response });
    conv.updated_at = now;
    store.save(sid, conv);
    return send(res, 200, { api_version: API_VERSION, conversation_id: conv.id, index_state: indexState(sc), ...response });
  }

  if (path === '/conversations' && method === 'GET') {
    const sid = sessionId(req, res);
    return send(res, 200, { api_version: API_VERSION, conversations: store.list(sid) });
  }
  m = /^\/conversations\/(c-[a-f0-9]{12})$/.exec(path);
  if (m) {
    const sid = sessionId(req, res);
    if (method === 'GET') {
      const conv = store.get(sid, m[1]);
      if (!conv) return fail(res, 404, 'CONVERSATION_NOT_FOUND', 'This conversation no longer exists in the session.');
      return send(res, 200, { api_version: API_VERSION, conversation: { id: conv.id, title: conv.title, created_at: conv.created_at, messages: conv.messages } });
    }
    if (method === 'DELETE') {
      if (!store.remove(sid, m[1])) return fail(res, 404, 'CONVERSATION_NOT_FOUND', 'This conversation no longer exists in the session.');
      return send(res, 200, { api_version: API_VERSION, deleted: m[1] });
    }
  }

  if (path === '/calculators' && method === 'GET') {
    return send(res, 200, { api_version: API_VERSION, registry: 'demo', calculators: listCalculators() });
  }
  m = /^\/calculators\/([\w-]{1,40})\/calculate$/.exec(path);
  if (m && method === 'POST') {
    if (limited(req, 'calc', 120)) return fail(res, 429, 'RATE_LIMITED', 'Too many calculations. Wait a moment.');
    let body;
    try { body = await readJson(req, 4096); } catch (e) { return fail(res, e.code || 400, 'BAD_REQUEST', 'Invalid request body.'); }
    const r = calculate(m[1], body.inputs);
    return send(res, r.http, { api_version: API_VERSION, ...r.body });
  }

  return fail(res, 404, 'NOT_FOUND', 'Unknown API route.');
}

// ---------- static files + SPA fallback ----------
async function serveFile(res, file, cache) {
  const data = await readFile(file);
  res.writeHead(200, { ...SECURITY, 'content-type': MIME[extname(file)] || 'application/octet-stream', 'cache-control': cache });
  res.end(data);
}

async function statics(req, res, url) {
  if (req.method !== 'GET' && req.method !== 'HEAD') return fail(res, 405, 'METHOD_NOT_ALLOWED', '');
  let rel;
  try { rel = normalize(decodeURIComponent(url.pathname)).replace(/^([/\\])+/, ''); } catch { return fail(res, 400, 'BAD_PATH', ''); }
  const file = join(PUBLIC, rel);
  if (rel && (file + sep).startsWith(PUBLIC + sep) && !rel.split(sep).some((p) => p.startsWith('.'))) {
    try {
      const st = await stat(file);
      if (st.isFile()) return serveFile(res, file, rel.startsWith('fonts/') ? 'public, max-age=31536000, immutable' : 'no-cache');
    } catch { /* fall through */ }
  }
  if (/\.[a-z0-9]{2,6}$/i.test(rel)) return fail(res, 404, 'NOT_FOUND', '');
  if (url.pathname === '/') { res.writeHead(302, { location: '/chat' }); return res.end(); }
  return serveFile(res, join(PUBLIC, 'index.html'), 'no-cache');
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, 'http://local');
  try {
    if (url.pathname === '/healthz') return send(res, 200, { ok: true });
    if (url.pathname.startsWith('/api/') || url.pathname === '/api') return await api(req, res, url);
    return await statics(req, res, url);
  } catch (e) {
    console.error('[dalil] unhandled', e);
    if (!res.headersSent) fail(res, 500, 'INTERNAL', 'Unexpected server error.');
  }
});
server.requestTimeout = 30000;
server.listen(PORT, () => console.log(`[dalil] listening on http://localhost:${PORT}`));
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => server.close(() => process.exit(0)));
