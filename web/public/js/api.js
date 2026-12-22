// API client for the local application backend (SRS §08). Same-origin only; no secrets in the browser.
import { getLang } from './i18n.js';

export const scenario = {
  get: () => localStorage.getItem('dalil.scenario') || 'normal',
  set: (v) => { localStorage.setItem('dalil.scenario', v); window.dispatchEvent(new CustomEvent('dalil:scenario')); },
};

export class ApiError extends Error {
  /** kind: timeout | network | index | http | cancel | limit | notfound */
  constructor(kind, status = 0, body = null) { super(kind); this.kind = kind; this.status = status; this.body = body; }
}

export async function api(path, { method = 'GET', body, timeout = 12000, signal } = {}) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort('timeout'), timeout);
  signal?.addEventListener('abort', () => ctrl.abort('cancel'), { once: true });
  try {
    const res = await fetch(`/api${path}`, {
      method,
      headers: { 'content-type': 'application/json', accept: 'application/json', 'x-demo-scenario': scenario.get(), 'accept-language': getLang() },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
      signal: ctrl.signal,
    });
    let data = null;
    try { data = await res.json(); } catch { /* empty body */ }
    if (!res.ok) {
      const code = data?.error?.code;
      const kind = code === 'INDEX_UNAVAILABLE' ? 'index' : res.status === 429 ? 'limit' : res.status === 404 ? 'notfound' : 'http';
      throw new ApiError(kind, res.status, data);
    }
    return data;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if (ctrl.signal.aborted) throw new ApiError(ctrl.signal.reason === 'timeout' ? 'timeout' : 'cancel');
    throw new ApiError('network');
  } finally {
    clearTimeout(timer);
  }
}
