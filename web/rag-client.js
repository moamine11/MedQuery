// Server-side Node client. Never expose the Python RAG URL or token to browser code.
const base = (process.env.RAG_API_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

function headers() {
  const value = { 'content-type': 'application/json', accept: 'application/json' };
  if (process.env.RAG_API_TOKEN) value.authorization = `Bearer ${process.env.RAG_API_TOKEN}`;
  return value;
}

export async function health() {
  try {
    const response = await fetch(`${base}/healthz`, { headers: headers(), signal: AbortSignal.timeout(2000) });
    if (!response.ok) return { ok: false };
    return await response.json();
  } catch {
    return { ok: false };
  }
}

export async function answer(question, lang) {
  let response;
  try {
    response = await fetch(`${base}/answer`, {
      method: 'POST',
      headers: headers(),
      body: JSON.stringify({ question, lang }),
      signal: AbortSignal.timeout(270000),
    });
  } catch {
    const error = new Error('The Python RAG service is unreachable.');
    error.code = 'RAG_UNREACHABLE';
    throw error;
  }
  let payload;
  try { payload = await response.json(); } catch { payload = null; }
  if (!response.ok) {
    const error = new Error(payload?.error?.message || 'The RAG service failed.');
    error.code = payload?.error?.code || 'RAG_HTTP_ERROR';
    error.status = response.status;
    throw error;
  }
  if (!payload || !Array.isArray(payload.cards) || !Array.isArray(payload.citations)) {
    throw new Error('The RAG service returned an invalid answer contract.');
  }
  return payload;
}
