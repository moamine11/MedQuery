// Calculator registry (SRS §06, CALC-01…05).
// Only deterministic, server-side arithmetic. No clinical dosing rule is invented here:
// the per-kg dose, maximums and dilutions always come from the protocol the clinician cites.
// Every approved tool carries reference cases; a tool that fails one is disabled at startup (fails closed).

const UNIT = { kg: 1, lb: 0.45359237, cm: 1, in: 2.54, 'mg/kg': 1, 'mcg/kg': 0.001, mg: 1, g: 1000, mcg: 0.001,
  'mg/h': 1, 'mg/min': 60, 'mcg/min': 0.06, 'mg/mL': 1, 'mcg/mL': 0.001 };

const T = (en, fr, ar) => ({ en, fr, ar });
const round = (x, d) => Math.round(x * 10 ** d) / 10 ** d;

const REGISTRY = [
  {
    id: 'weight-dose', status: 'approved', version: 'demo-1.0', icon: 'scale',
    name: T('Weight-based dose', 'Dose selon le poids', 'الجرعة حسب الوزن'),
    summary: T('Multiplies body weight by the per-kg dose written in the protocol.', 'Multiplie le poids par la dose par kg indiquée dans le protocole.', 'يضرب الوزن في الجرعة لكل كغ المذكورة في البروتوكول.'),
    inputs: [
      { id: 'weight', label: T('Body weight', 'Poids corporel', 'وزن الجسم'), base: 'kg', units: ['kg', 'lb'], min: 0.5, max: 300 },
      { id: 'per_kg', label: T('Dose per kg, from the protocol', 'Dose par kg, selon le protocole', 'الجرعة لكل كغ، حسب البروتوكول'), base: 'mg/kg', units: ['mg/kg', 'mcg/kg'], min: 0.001, max: 100 },
      { id: 'max', optional: true, label: T('Maximum single dose, from the protocol', 'Dose unitaire maximale, selon le protocole', 'الجرعة القصوى للمرة الواحدة، حسب البروتوكول'), base: 'mg', units: ['mg', 'g', 'mcg'], min: 0.001, max: 100000 },
    ],
    output: { unit: 'mg', decimals: 2 },
    compute: (v) => v.weight * v.per_kg,
    formula: T('Dose (mg) = weight (kg) × dose per kg (mg/kg)', 'Dose (mg) = poids (kg) × dose par kg (mg/kg)', 'الجرعة (ملغ) = الوزن (كغ) × الجرعة لكل كغ (ملغ/كغ)'),
    reference: T('Arithmetic only. The per-kg dose and any maximum must be taken from the cited protocol or the national formulary.', 'Calcul arithmétique uniquement. La dose par kg et la dose maximale proviennent du protocole cité ou du Formulaire national.', 'حساب حسابي فقط. تؤخذ الجرعة لكل كغ والجرعة القصوى من البروتوكول المرجعي أو السجل الوطني للأدوية.'),
    conditions: T('Uses the weight exactly as entered. No rounding to available strengths.', 'Utilise le poids tel que saisi. Aucun arrondi aux dosages disponibles.', 'يُستعمل الوزن كما أُدخل، دون تقريب إلى التراكيز المتوفرة.'),
    cautions: T('Check the result against the protocol maximum and the patient’s renal and hepatic function.', 'Vérifiez le résultat par rapport à la dose maximale du protocole et aux fonctions rénale et hépatique.', 'تحقق من النتيجة مقارنة بالحد الأقصى في البروتوكول ووظيفتي الكلى والكبد.'),
    tests: [
      { in: { weight: [20, 'kg'], per_kg: [15, 'mg/kg'] }, out: 300 },
      { in: { weight: [44, 'lb'], per_kg: [10, 'mg/kg'] }, out: 199.58 },
      { in: { weight: [70, 'kg'], per_kg: [500, 'mcg/kg'] }, out: 35 },
    ],
  },
  {
    id: 'bsa', status: 'approved', version: 'demo-1.0', icon: 'ruler',
    name: T('Body surface area (Mosteller)', 'Surface corporelle (Mosteller)', 'مساحة سطح الجسم (موستيلر)'),
    summary: T('Estimates body surface area from height and weight.', 'Estime la surface corporelle à partir de la taille et du poids.', 'يقدّر مساحة سطح الجسم من الطول والوزن.'),
    inputs: [
      { id: 'height', label: T('Height', 'Taille', 'الطول'), base: 'cm', units: ['cm', 'in'], min: 30, max: 250 },
      { id: 'weight', label: T('Body weight', 'Poids corporel', 'وزن الجسم'), base: 'kg', units: ['kg', 'lb'], min: 0.5, max: 300 },
    ],
    output: { unit: 'm²', decimals: 2 },
    compute: (v) => Math.sqrt((v.height * v.weight) / 3600),
    formula: T('BSA (m²) = √( height (cm) × weight (kg) / 3600 )', 'SC (m²) = √( taille (cm) × poids (kg) / 3600 )', 'المساحة (م²) = √( الطول (سم) × الوزن (كغ) / 3600 )'),
    reference: T('Mosteller RD. Simplified calculation of body-surface area. N Engl J Med. 1987;317(17):1098.', 'Mosteller RD. Simplified calculation of body-surface area. N Engl J Med. 1987;317(17):1098.', 'Mosteller RD. Simplified calculation of body-surface area. N Engl J Med. 1987;317(17):1098.'),
    conditions: T('Adults and children. Uses actual body weight.', 'Adultes et enfants. Utilise le poids réel.', 'للبالغين والأطفال. يُستعمل الوزن الفعلي.'),
    cautions: T('Several BSA formulas exist; use the one your protocol specifies.', 'Plusieurs formules existent ; utilisez celle prévue par votre protocole.', 'توجد عدة معادلات؛ استعمل المعادلة التي ينص عليها بروتوكولك.'),
    tests: [
      { in: { height: [170, 'cm'], weight: [70, 'kg'] }, out: 1.82 },
      { in: { height: [100, 'cm'], weight: [15, 'kg'] }, out: 0.65 },
      { in: { height: [72, 'in'], weight: [180, 'lb'] }, out: 2.04 },
    ],
  },
  {
    id: 'infusion-rate', status: 'approved', version: 'demo-1.0', icon: 'droplet',
    name: T('Infusion pump rate', 'Débit de perfusion', 'معدل التسريب'),
    summary: T('Converts a prescribed dose rate and concentration into mL/h.', 'Convertit un débit de dose et une concentration en mL/h.', 'يحوّل معدل الجرعة والتركيز إلى مل/ساعة.'),
    inputs: [
      { id: 'dose_rate', label: T('Prescribed dose rate', 'Débit de dose prescrit', 'معدل الجرعة الموصوف'), base: 'mg/h', units: ['mg/h', 'mg/min', 'mcg/min'], min: 0.001, max: 5000 },
      { id: 'conc', label: T('Concentration after dilution', 'Concentration après dilution', 'التركيز بعد التخفيف'), base: 'mg/mL', units: ['mg/mL', 'mcg/mL'], min: 0.001, max: 1000 },
    ],
    output: { unit: 'mL/h', decimals: 1, min: 0.1, max: 999 },
    compute: (v) => v.dose_rate / v.conc,
    formula: T('Rate (mL/h) = dose rate (mg/h) ÷ concentration (mg/mL)', 'Débit (mL/h) = débit de dose (mg/h) ÷ concentration (mg/mL)', 'المعدل (مل/سا) = معدل الجرعة (ملغ/سا) ÷ التركيز (ملغ/مل)'),
    reference: T('Arithmetic only. Dose rate and dilution must come from the protocol or the pharmacy preparation sheet.', 'Calcul arithmétique uniquement. Le débit de dose et la dilution proviennent du protocole ou de la fiche de préparation.', 'حساب حسابي فقط. يؤخذ معدل الجرعة والتخفيف من البروتوكول أو بطاقة التحضير الصيدلانية.'),
    conditions: T('Results outside 0.1–999 mL/h are blocked as implausible for a standard pump.', 'Les résultats hors 0,1–999 mL/h sont bloqués car non plausibles pour une pompe standard.', 'تُحجب النتائج خارج 0.1–999 مل/سا لعدم معقوليتها لمضخة عادية.'),
    cautions: T('Double-check units: 1 mg/h equals about 16.7 mcg/min.', 'Vérifiez les unités : 1 mg/h correspond à environ 16,7 mcg/min.', 'تحقق من الوحدات: 1 ملغ/سا يساوي تقريبًا 16.7 ميكروغرام/دقيقة.'),
    tests: [
      { in: { dose_rate: [5, 'mg/h'], conc: [1, 'mg/mL'] }, out: 5 },
      { in: { dose_rate: [400, 'mcg/min'], conc: [1.6, 'mg/mL'] }, out: 15 },
      { in: { dose_rate: [2, 'mg/min'], conc: [4, 'mg/mL'] }, out: 30 },
    ],
  },
  { id: 'crcl', status: 'pending_review', icon: 'flask', name: T('Creatinine clearance (Cockcroft–Gault)', 'Clairance de la créatinine (Cockcroft–Gault)', 'تصفية الكرياتينين (كوكروفت–غولت)'),
    summary: T('Waiting for sign-off on the equation, weight rule and units.', 'En attente de validation de l’équation, du poids retenu et des unités.', 'في انتظار اعتماد المعادلة وقاعدة الوزن والوحدات.') },
  { id: 'peds-antipyretic', status: 'pending_review', icon: 'baby', name: T('Paediatric antipyretic dose', 'Dose d’antipyrétique pédiatrique', 'جرعة خافض الحرارة للأطفال'),
    summary: T('Needs approved per-kg doses and age limits from the formulary.', 'Nécessite les doses par kg et limites d’âge validées du formulaire.', 'يحتاج إلى جرعات لكل كغ وحدود عمرية معتمدة من السجل.') },
  { id: 'insulin-correction', status: 'pending_review', icon: 'syringe', name: T('Insulin correction factor', 'Facteur de correction de l’insuline', 'معامل تصحيح الأنسولين'),
    summary: T('Rule set and test cases not yet supplied by clinical review.', 'Règles et cas tests non encore fournis par la revue clinique.', 'لم تُقدَّم القواعد وحالات الاختبار من المراجعة السريرية بعد.') },
];

const toBase = (val, unit, input) => (val * UNIT[unit]) / UNIT[input.base];
const fromBase = (val, unit, input) => (val * UNIT[input.base]) / UNIT[unit];

function evaluate(calc, inputs) {
  const errors = []; const v = {};
  for (const inp of calc.inputs) {
    const raw = inputs?.[inp.id];
    const empty = raw == null || raw.value == null || String(raw.value).trim() === '';
    if (empty) { if (!inp.optional) errors.push({ field: inp.id, code: 'required' }); continue; }
    const unit = raw.unit || inp.base;
    if (!inp.units.includes(unit)) { errors.push({ field: inp.id, code: 'bad_unit' }); continue; }
    const num = typeof raw.value === 'number' ? raw.value : Number(String(raw.value).trim().replace(',', '.'));
    if (!Number.isFinite(num)) { errors.push({ field: inp.id, code: 'not_number' }); continue; }
    const base = toBase(num, unit, inp);
    if (base < inp.min || base > inp.max) {
      errors.push({ field: inp.id, code: 'out_of_range', unit, min: +fromBase(inp.min, unit, inp).toPrecision(6), max: +fromBase(inp.max, unit, inp).toPrecision(6) });
      continue;
    }
    v[inp.id] = base;
  }
  if (errors.length) return { ok: false, errors };
  const raw = calc.compute(v);
  if (!Number.isFinite(raw) || raw <= 0) return { ok: false, errors: [{ code: 'calc_failed' }] };
  const value = round(raw, calc.output.decimals);
  const o = calc.output;
  if ((o.min != null && value < o.min) || (o.max != null && value > o.max)) {
    return { ok: false, errors: [{ code: 'implausible', min: o.min, max: o.max, unit: o.unit }] };
  }
  const warnings = [];
  if (calc.id === 'weight-dose' && v.max != null && value > v.max) warnings.push({ code: 'exceeds_max', max: round(v.max, 3), unit: 'mg' });
  return { ok: true, value, unit: o.unit, normalized: v, warnings };
}

export function verifyRegistry(log = console.log) {
  for (const c of REGISTRY) {
    if (c.status !== 'approved') continue;
    let passed = 0;
    for (const tc of c.tests) {
      const inputs = Object.fromEntries(Object.entries(tc.in).map(([k, [value, unit]]) => [k, { value, unit }]));
      const r = evaluate(c, inputs);
      if (r.ok && r.value === tc.out) passed++; else log(`[calc] ${c.id}: reference case failed`, tc, r);
    }
    c.verification = { passed, total: c.tests.length };
    if (passed !== c.tests.length) c.status = 'disabled';
  }
  return REGISTRY.map((c) => ({ id: c.id, status: c.status, verification: c.verification || null }));
}

export function listCalculators() {
  return REGISTRY.map(({ compute, tests, ...c }) => ({
    ...c,
    reference_cases: tests ? tests.map((t) => ({ inputs: t.in, expected: t.out })) : undefined,
  }));
}

export function calculate(id, inputs) {
  const c = REGISTRY.find((x) => x.id === id);
  if (!c) return { http: 404, body: { status: 'error', error: { code: 'CALCULATOR_NOT_FOUND' } } };
  if (c.status !== 'approved') return { http: 403, body: { status: 'error', error: { code: 'CALCULATOR_NOT_APPROVED' } } };
  try {
    const r = evaluate(c, inputs);
    if (!r.ok) return { http: 422, body: { status: 'error', errors: r.errors } };
    return { http: 200, body: { status: 'ok', calculator: c.id, version: c.version, result: { value: r.value, unit: r.unit }, normalized_inputs: r.normalized, warnings: r.warnings } };
  } catch {
    return { http: 500, body: { status: 'error', errors: [{ code: 'calc_failed' }] } };
  }
}
