// /calculators — dosage calculator framework (SRS §06: CALC-01…05, SAFE-03).
// The browser validates for fast feedback; the server re-validates and computes (deterministic, never LLM maths).
import { t, L, num } from './i18n.js';
import { $, $$, esc, icon, toast, copyText, countUp } from './dom.js';
import { api } from './api.js';

const UNIT = { kg: 1, lb: 0.45359237, cm: 1, in: 2.54, 'mg/kg': 1, 'mcg/kg': 0.001, mg: 1, g: 1000, mcg: 0.001,
  'mg/h': 1, 'mg/min': 60, 'mcg/min': 0.06, 'mg/mL': 1, 'mcg/mL': 0.001 };
const fromBase = (v, unit, inp) => (v * UNIT[inp.base]) / UNIT[unit];
const toBase = (v, unit, inp) => (v * UNIT[unit]) / UNIT[inp.base];
const fmt = (v) => num(+v.toPrecision(6), 4);

export function mount(root, [wanted]) {
  let alive = true; let list = []; let calc = null;

  root.innerHTML = `
    <section class="page calc">
      <header class="page-head">
        <p class="eyebrow">${icon('calc')}<span>${esc(t('nav.calculators'))}</span></p>
        <h1 class="page-title">${esc(t('calc.title'))}</h1>
        <p class="page-sub">${esc(t('calc.sub'))}</p>
      </header>
      <div class="calc-banner">${icon('info')}<span>${esc(t('calc.demo'))}</span></div>
      <div class="calc-grid" id="cgrid">
        <div class="tools skel-block"></div><div class="calc-main skel-block"></div><div class="calc-result skel-block"></div>
      </div>
      <p class="disclaimer disclaimer-page">${icon('shield')}<span>${esc(t('disclaimer'))}</span><button type="button" class="link" data-guide>${esc(t('disclaimer.more'))}</button></p>
    </section>`;

  load();

  async function load() {
    try {
      const r = await api('/calculators', { timeout: 8000 });
      if (!alive) return;
      list = r.calculators;
      render();
    } catch {
      if (!alive) return;
      $('#cgrid', root).innerHTML = `<div class="empty span-all"><span class="empty-ico">${icon('warn')}</span><h2>${esc(t('calc.loadFail'))}</h2>
        <button class="btn primary sm" type="button" data-retry>${icon('retry')}<span>${esc(t('common.retry'))}</span></button></div>`;
      $('[data-retry]', root).addEventListener('click', load);
    }
  }

  function render() {
    calc = list.find((c) => c.id === wanted) || (wanted ? null : list.find((c) => c.status === 'approved'));
    $('#cgrid', root).innerHTML = `
      <nav class="tools" aria-label="${esc(t('calc.tools'))}">
        <h2 class="panel-title">${esc(t('calc.tools'))}</h2>
        <ul>${list.map((c, i) => {
          const ok = c.status === 'approved';
          const active = calc && c.id === calc.id;
          return `<li style="--i:${i}"><a class="tool spot ${ok ? '' : 'is-locked'} ${active ? 'active' : ''}" data-link href="/calculators/${esc(c.id)}" ${active ? 'aria-current="page"' : ''}>
            <span class="tool-ico">${icon(c.icon)}</span>
            <span class="tool-text"><span class="tool-name">${esc(L(c.name))}</span>
              <span class="tool-meta ${ok ? 'ok' : ''}">${ok ? `${icon('check')}${esc(t('calc.verified', { p: c.verification.passed, t: c.verification.total }))}` : `${icon('lock')}${esc(t('calc.pending'))}`}</span>
            </span></a></li>`;
        }).join('')}</ul>
      </nav>
      <section class="calc-main" id="cmain"></section>
      <aside class="calc-result" id="cres" aria-live="polite"></aside>`;

    if (!calc) return locked(t('calc.notFound'), '');
    if (calc.status !== 'approved') return locked(t('calc.locked'), t('calc.lockedBody'));
    renderForm();
    result('empty');
  }

  function locked(title, body) {
    $('#cmain', root).innerHTML = `
      <div class="locked">
        <span class="locked-ico">${icon('lock')}</span>
        ${calc ? `<p class="eyebrow">${esc(L(calc.name))}</p>` : ''}
        <h2>${esc(title)}</h2>${body ? `<p>${esc(body)}</p>` : ''}
        ${calc?.summary ? `<p class="locked-why">${icon('info')}<span>${esc(L(calc.summary))}</span></p>` : ''}
      </div>`;
    result('locked');
  }

  function allowed(inp, unit) {
    return t('calc.allowed', { min: fmt(fromBase(inp.min, unit, inp)), max: fmt(fromBase(inp.max, unit, inp)), unit });
  }

  function renderForm() {
    const main = $('#cmain', root);
    main.innerHTML = `
      <form class="calc-form" id="cform" novalidate>
        <div class="cf-head">
          <span class="cf-ico">${icon(calc.icon)}</span>
          <div><h2>${esc(L(calc.name))}</h2><p>${esc(L(calc.summary))}</p></div>
          <span class="pill pill-ok">${icon('shield')}<span>${esc(calc.version)}</span></span>
        </div>
        ${calc.inputs.map((inp) => `
          <div class="field" data-field="${inp.id}">
            <label for="f-${inp.id}">${esc(L(inp.label))}${inp.optional ? ` <span class="opt-tag">${esc(t('calc.optional'))}</span>` : ''}</label>
            <div class="field-row">
              <input id="f-${inp.id}" name="${inp.id}" inputmode="decimal" autocomplete="off" dir="ltr" aria-describedby="h-${inp.id}" ${inp.optional ? '' : 'aria-required="true"'}>
              <select name="${inp.id}__unit" aria-label="${esc(t('calc.unit'))}">${inp.units.map((u) => `<option value="${u}">${u}</option>`).join('')}</select>
            </div>
            <p class="field-hint" id="h-${inp.id}">${esc(allowed(inp, inp.units[0]))}</p>
          </div>`).join('')}
        <div class="cf-actions">
          <button class="btn primary" type="submit">${icon('calc')}<span>${esc(t('calc.calculate'))}</span></button>
          <button class="btn ghost" type="reset">${esc(t('calc.reset'))}</button>
        </div>
        <details class="cf-formula"><summary>${esc(t('calc.formula'))}</summary><code dir="auto">${esc(L(calc.formula))}</code></details>
      </form>`;
    const form = $('#cform', main);
    form.addEventListener('change', (e) => {
      if (e.target.tagName === 'SELECT') {
        const inp = calc.inputs.find((i) => `${i.id}__unit` === e.target.name);
        clearErr(inp.id);
        $(`#h-${inp.id}`, form).textContent = allowed(inp, e.target.value);
      }
      markStale();
    });
    form.addEventListener('input', (e) => { clearErr(e.target.name); markStale(); });
    form.addEventListener('reset', () => setTimeout(() => {
      calc.inputs.forEach((i) => { clearErr(i.id); $(`#h-${i.id}`, form).textContent = allowed(i, i.units[0]); });
      result('empty');
    }));
    form.addEventListener('submit', (e) => { e.preventDefault(); run(form); });
  }

  function clearErr(id) {
    const f = root.querySelector(`.field[data-field="${id}"]`);
    if (!f || !f.classList.contains('invalid')) return;
    f.classList.remove('invalid');
    $('input', f).removeAttribute('aria-invalid');
    const inp = calc.inputs.find((i) => i.id === id);
    $(`#h-${id}`, root).textContent = allowed(inp, $('select', f).value);
  }
  const markStale = () => $('#cres .result-ok', root)?.classList.add('stale');

  function collect(form) {
    const inputs = {}; const errors = [];
    for (const inp of calc.inputs) {
      const value = form.elements[inp.id].value.trim();
      const unit = form.elements[`${inp.id}__unit`].value;
      inputs[inp.id] = { value, unit };
      if (!value) { if (!inp.optional) errors.push({ field: inp.id, code: 'required' }); continue; }
      const n = Number(value.replace(',', '.'));
      if (!Number.isFinite(n)) { errors.push({ field: inp.id, code: 'not_number' }); continue; }
      const b = toBase(n, unit, inp);
      if (b < inp.min || b > inp.max) errors.push({ field: inp.id, code: 'out_of_range', unit, min: fromBase(inp.min, unit, inp), max: fromBase(inp.max, unit, inp) });
    }
    return { inputs, errors };
  }

  function showErrors(errors) {
    for (const e of errors) {
      const f = root.querySelector(`.field[data-field="${e.field}"]`);
      if (!f) continue;
      f.classList.add('invalid');
      $('input', f).setAttribute('aria-invalid', 'true');
      $(`#h-${e.field}`, root).textContent = t(`err.${e.code}`, { min: e.min != null ? fmt(e.min) : '', max: e.max != null ? fmt(e.max) : '', unit: e.unit || '' });
    }
    root.querySelector('.field.invalid input')?.focus();
  }

  async function run(form) {
    calc.inputs.forEach((i) => clearErr(i.id));
    const { inputs, errors } = collect(form);
    if (errors.length) { showErrors(errors); return result('blocked'); }
    const btn = $('button[type=submit]', form);
    btn.disabled = true; btn.classList.add('is-busy');
    try {
      const r = await api(`/calculators/${encodeURIComponent(calc.id)}/calculate`, { method: 'POST', body: { inputs }, timeout: 8000 });
      if (!alive) return;
      result('ok', { r, inputs });
    } catch (err) {
      if (!alive) return;
      const errs = err.body?.errors || [];
      const fieldErrs = errs.filter((e) => e.field);
      if (fieldErrs.length) { showErrors(fieldErrs); result('blocked'); }
      else if (errs[0]?.code === 'implausible') result('implausible', errs[0]);
      else result('failed');
    } finally { btn.disabled = false; btn.classList.remove('is-busy'); }
  }

  function result(kind, data) {
    const box = $('#cres', root);
    if (kind === 'empty' || kind === 'locked') {
      box.innerHTML = `<div class="result result-empty ${kind === 'locked' ? 'is-locked' : ''}">
        <div class="orb" aria-hidden="true"><span></span></div>
        <p class="result-label">${esc(t('calc.result'))}</p>
        <p class="result-value muted">—</p>
        <p class="result-hint">${esc(kind === 'locked' ? t('calc.pending') : t('calc.empty'))}</p></div>`;
      return;
    }
    if (kind === 'blocked' || kind === 'failed' || kind === 'implausible') {
      const title = kind === 'blocked' ? t('calc.blocked') : t('calc.failed');
      const body = kind === 'blocked' ? t('calc.blockedBody') : kind === 'implausible'
        ? t('calc.implausible', { min: num(data.min), max: num(data.max), unit: data.unit }) : t('calc.failedBody');
      box.innerHTML = `<div class="result result-bad" role="alert"><span class="state-ico">${icon('warn')}</span>
        <h3>${esc(title)}</h3><p>${esc(body)}</p></div>`;
      return;
    }
    const { r, inputs } = data;
    const v = r.result.value; const unit = r.result.unit;
    const warn = r.warnings.find((w) => w.code === 'exceeds_max');
    box.innerHTML = `
      <div class="result result-ok">
        <div class="result-glow" aria-hidden="true"></div>
        <p class="result-label">${esc(t('calc.result'))}</p>
        <p class="result-value"><span class="rv-num" id="rv">0</span><span class="rv-unit">${esc(unit)}</span></p>
        ${warn ? `<p class="result-warn">${icon('warn')}<span>${esc(t('calc.exceeds', { max: num(warn.max) }))}</span></p>` : ''}
        <dl class="result-meta">
          <div><dt>${esc(t('calc.formula'))}</dt><dd><code dir="auto">${esc(L(calc.formula))}</code></dd></div>
          <div><dt>${esc(t('calc.reference'))}</dt><dd>${esc(L(calc.reference))}</dd></div>
          <div><dt>${esc(t('calc.conditions'))}</dt><dd>${esc(L(calc.conditions))}</dd></div>
          <div><dt>${esc(t('calc.cautions'))}</dt><dd>${esc(L(calc.cautions))}</dd></div>
        </dl>
        <button class="btn ghost sm" type="button" data-copy>${icon('copy')}<span>${esc(t('calc.copy'))}</span></button>
      </div>`;
    countUp($('#rv', box), v, String(v).split('.')[1]?.length || 0, (x) => num(x, 4));
    $('[data-copy]', box).addEventListener('click', async () => {
      const lines = [
        `${L(calc.name)} (${calc.version})`,
        ...calc.inputs.filter((i) => inputs[i.id].value).map((i) => `${L(i.label)}: ${inputs[i.id].value} ${inputs[i.id].unit}`),
        `${t('calc.result')}: ${v} ${unit}`,
        `${t('calc.formula')}: ${L(calc.formula)}`,
        `${t('calc.reference')}: ${L(calc.reference)}`,
        t('disclaimer'),
      ];
      if (await copyText(lines.join('\n'))) toast(t('calc.copied'));
    });
  }

  return () => { alive = false; };
}
