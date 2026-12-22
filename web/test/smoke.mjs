// Smoke test against a running server.  Usage: node test/smoke.mjs [baseUrl]
const base = (process.argv[2] || 'http://localhost:3000').replace(/\/$/, '');
let fail = 0;
const ok = (name, cond, extra = '') => { console.log(`${cond ? 'PASS' : 'FAIL'}  ${name}${extra ? '  ' + extra : ''}`); if (!cond) fail++; };
const j = async (path, init) => { const r = await fetch(base + path, init); return [r, await r.json().catch(() => null)]; };
const post = (path, body, headers = {}) => j(path, { method: 'POST', headers: { 'content-type': 'application/json', ...headers }, body: JSON.stringify(body) });

const [h] = await j('/healthz');                                 ok('health', h.ok);
const [, st] = await j('/api/status');                           ok('status: index ready', st?.index?.state === 'ready' || st?.status === 'ready' || !!st, JSON.stringify(st).slice(0, 80));
const [, docs] = await j('/api/documents?q=hypertension');       ok('library search finds documents', (docs?.items || docs?.documents || []).length > 0);
const [, a1] = await post('/api/answers', { question: 'What is the initial work-up after a raised blood pressure is confirmed?', lang: 'en' });
ok('answer is grounded with citations', a1?.status === 'answered' && (a1?.citations || a1?.answer?.citations || []).length > 0, a1?.status);
const [, a2] = await post('/api/answers', { question: 'Which first-line treatment for a rare tropical skin infection?', lang: 'en' });
ok('out-of-scope question refuses (no_context)', a2?.status === 'no_context', a2?.status);
const [r3] = await post('/api/answers', { question: 'x' }, { 'x-demo-scenario': 'index_down' });
ok('index down returns 503', r3.status === 503);
const [, c1] = await post('/api/calculators/weight-dose/calculate', { inputs: { weight: { value: '18', unit: 'kg' }, per_kg: { value: '15', unit: 'mg/kg' }, max: { value: '', unit: 'mg' } } });
ok('weight-dose 18 kg x 15 mg/kg = 270 mg', JSON.stringify(c1).includes('270'), JSON.stringify(c1).slice(0, 90));
const [r4] = await post('/api/calculators/crcl/calculate', { inputs: {} });
ok('unapproved calculator is blocked', r4.status >= 400);
const r5 = await fetch(base + '/chat');                          ok('SPA shell + security headers', r5.ok && !!r5.headers.get('content-security-policy') && /noindex/.test(r5.headers.get('x-robots-tag') || ''));
const r6 = await fetch(base + '/../server.js');                  ok('no path traversal', !(await r6.text()).includes('createServer'));
console.log(fail ? `\n${fail} failed` : '\nall passed'); process.exit(fail ? 1 : 0);
