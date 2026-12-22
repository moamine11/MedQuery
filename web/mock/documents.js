// Mock document index. SYNTHETIC demonstration content written for UI testing.
// The NLP team owns the real corpus, classification and metadata (SRS §04).
// Shapes follow the agreed contract: stable document ids, printed page numbers,
// paragraph anchors ("a") that citations can point at for highlighting.

export const CATEGORIES = ['moh', 'treatment', 'therapeutic', 'formulary', 'who'];

export const DOCUMENTS = [
  {
    id: 'doc-001',
    title: "Protocole national — Prise en charge de l'hypertension artérielle de l'adulte",
    short: 'HTA de l’adulte',
    publisher: 'Ministère de la Santé (démo)',
    country: 'DZ', language: 'fr', year: 2025, edition: '3e édition · 2025',
    categories: ['moh', 'treatment'], specialty: 'cardiology',
    status: 'current', superseded_by: null,
    keywords: ['hypertension', 'tension artérielle', 'pression artérielle', 'HTA', 'blood pressure', 'ضغط الدم'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'Ministry of Health document portal (demo mirror)', indexed_at: '2026-11-20', index_ref: 'local-idx/v1/doc-001', pages_indexed: '11–16' },
    sections: [
      { id: '2', title: '2. Définition et mesure', page: 11 },
      { id: '3', title: '3. Prise en charge initiale', page: 12 },
      { id: '3.1', title: '3.1 Évaluation initiale', page: 12, level: 2 },
      { id: '3.2', title: '3.2 Mesures hygiéno-diététiques', page: 13, level: 2 },
      { id: '3.3', title: '3.3 Traitement médicamenteux', page: 14, level: 2 },
      { id: '4.1', title: '4.1 Suivi', page: 15 },
      { id: '5', title: '5. Références', page: 16 },
    ],
    pages: [
      { n: 11, blocks: [
        { t: 'h2', text: '2. Définition et mesure de la pression artérielle' },
        { t: 'p', a: 'p11-a', text: "Le diagnostic d'hypertension repose sur des mesures répétées et standardisées, réalisées au repos, en position assise, avec un brassard adapté au tour de bras du patient." },
        { t: 'p', a: 'p11-b', text: "Une mesure isolée élevée ne suffit pas à poser le diagnostic. Les valeurs doivent être confirmées lors de consultations distinctes, ou par automesure tensionnelle ou mesure ambulatoire (MAPA) lorsque celles-ci sont disponibles." },
        { t: 'p', a: 'p11-c', text: "Les conditions de mesure (heure, bras, position, appareil) sont consignées dans le dossier afin de permettre la comparaison des valeurs dans le temps." },
      ] },
      { n: 12, blocks: [
        { t: 'h2', text: '3. Prise en charge initiale' },
        { t: 'h3', text: '3.1 Évaluation initiale' },
        { t: 'p', a: 'p12-a', text: "Après la confirmation d'une pression artérielle élevée, l'évaluation initiale comprend la recherche des facteurs de risque cardiovasculaire associés, d'une atteinte des organes cibles et des signes évocateurs d'une cause secondaire." },
        { t: 'p', a: 'p12-b', text: "Le bilan de base recommandé comprend au minimum : la créatininémie avec estimation du débit de filtration glomérulaire, la kaliémie, la glycémie à jeun, le bilan lipidique, la recherche de protéinurie et un électrocardiogramme." },
        { t: 'p', a: 'p12-c', text: "Les résultats orientent l'estimation du risque cardiovasculaire global et le choix de la stratégie thérapeutique." },
      ] },
      { n: 13, blocks: [
        { t: 'h3', text: '3.2 Mesures hygiéno-diététiques' },
        { t: 'p', a: 'p13-a', text: "Les mesures hygiéno-diététiques sont recommandées pour tous les patients : réduction des apports en sel, activité physique régulière, contrôle du poids, limitation de la consommation d'alcool et arrêt du tabac." },
        { t: 'p', a: 'p13-b', text: "Elles sont poursuivies même lorsqu'un traitement médicamenteux est instauré, et leur mise en œuvre est réévaluée à chaque consultation." },
      ] },
      { n: 14, blocks: [
        { t: 'h3', text: '3.3 Instauration du traitement médicamenteux' },
        { t: 'p', a: 'p14-a', text: "La décision d'instaurer un traitement médicamenteux tient compte du niveau tensionnel confirmé et du risque cardiovasculaire global. Le choix de la classe thérapeutique est individualisé selon les comorbidités et les contre-indications." },
        { t: 'note', a: 'p14-b', text: 'Les posologies figurent dans le Formulaire national des médicaments ; le présent protocole ne s’y substitue pas.' },
      ] },
      { n: 15, blocks: [
        { t: 'h2', text: '4. Suivi' },
        { t: 'h3', text: '4.1 Objectifs et rythme du suivi' },
        { t: 'p', a: 'p15-a', text: "Le suivi vise à vérifier l'atteinte de l'objectif tensionnel, la tolérance et l'observance. Les consultations sont rapprochées après toute modification thérapeutique, puis espacées une fois l'objectif atteint." },
        { t: 'p', a: 'p15-b', text: 'Une surveillance biologique périodique, notamment de la fonction rénale et de la kaliémie, est recommandée selon le traitement prescrit.' },
      ] },
      { n: 16, blocks: [
        { t: 'h2', text: '5. Références' },
        { t: 'li', text: 'Comité national d’experts — document de travail (démo), 2025.' },
        { t: 'li', text: 'Édition précédente : protocole national HTA, 2018 (remplacée).' },
      ] },
    ],
  },
  {
    id: 'doc-002',
    title: 'Guide thérapeutique — Diabète de type 2 de l’adulte',
    short: 'Diabète de type 2',
    publisher: 'Ministère de la Santé — Comité national (démo)',
    country: 'DZ', language: 'fr', year: 2026, edition: 'Édition 2026',
    categories: ['therapeutic'], specialty: 'endocrinology',
    status: 'current', superseded_by: null,
    keywords: ['diabète', 'diabetes', 'HbA1c', 'glycémie', 'metformine', 'السكري'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'National guideline repository (demo mirror)', indexed_at: '2026-11-19', index_ref: 'local-idx/v1/doc-002', pages_indexed: '7–10' },
    sections: [
      { id: '2.1', title: '2.1 Diagnostic', page: 7 },
      { id: '3.1', title: '3.1 Objectifs glycémiques', page: 8 },
      { id: '3.2', title: '3.2 Traitement de première intention', page: 9 },
      { id: '4', title: '4. Surveillance', page: 10 },
    ],
    pages: [
      { n: 7, blocks: [
        { t: 'h2', text: '2.1 Diagnostic' },
        { t: 'p', a: 'p7-a', text: 'Le diagnostic repose sur des critères biologiques confirmés : glycémie à jeun ≥ 1,26 g/L à deux reprises, ou HbA1c ≥ 6,5 % mesurée par une méthode standardisée.' },
        { t: 'p', a: 'p7-b', text: 'En présence de symptômes francs, une glycémie aléatoire ≥ 2 g/L suffit à retenir le diagnostic.' },
      ] },
      { n: 8, blocks: [
        { t: 'h2', text: '3. Traitement' },
        { t: 'h3', text: '3.1 Objectifs glycémiques' },
        { t: 'p', a: 'p8-a', text: "L'objectif d'HbA1c est individualisé. Une cible autour de 7 % convient à la plupart des adultes ; une cible moins stricte peut être retenue chez les personnes âgées fragiles ou en cas de risque élevé d'hypoglycémie." },
      ] },
      { n: 9, blocks: [
        { t: 'h3', text: '3.2 Traitement de première intention' },
        { t: 'p', a: 'p9-a', text: "La modification du mode de vie — alimentation, activité physique, perte de poids si nécessaire — constitue le socle du traitement à toutes les étapes." },
        { t: 'p', a: 'p9-b', text: "La metformine est le traitement médicamenteux de première intention en l'absence de contre-indication, notamment une insuffisance rénale sévère." },
      ] },
      { n: 10, blocks: [
        { t: 'h2', text: '4. Surveillance' },
        { t: 'p', a: 'p10-a', text: "L'HbA1c est contrôlée tous les 3 mois jusqu'à l'atteinte de l'objectif, puis tous les 6 mois. Un examen annuel des pieds, un fond d'œil, la fonction rénale et l'albuminurie complètent la surveillance." },
      ] },
    ],
  },
  {
    id: 'doc-003',
    title: 'Antenatal care — core recommendations (demo extract)',
    short: 'Antenatal care',
    publisher: 'World Health Organization (demo extract)',
    country: 'INT', language: 'en', year: 2016, edition: '2016 · reprinted 2024',
    categories: ['who'], specialty: 'obstetrics',
    status: 'current', superseded_by: null,
    keywords: ['antenatal', 'pregnancy', 'prenatal', 'maternal', 'grossesse', 'الحمل'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'WHO publications (demo extract for UI testing)', indexed_at: '2026-11-18', index_ref: 'local-idx/v1/doc-003', pages_indexed: '3–5' },
    sections: [
      { id: '1', title: '1. Scope', page: 3 },
      { id: '2.1', title: '2.1 Contact schedule', page: 4 },
      { id: '2.3', title: '2.3 Nutritional interventions', page: 5 },
    ],
    pages: [
      { n: 3, blocks: [
        { t: 'h2', text: '1. Scope' },
        { t: 'p', a: 'p3-a', text: 'These recommendations cover routine antenatal care for pregnant women and adolescent girls, with the aim of a positive pregnancy experience.' },
      ] },
      { n: 4, blocks: [
        { t: 'h2', text: '2. Recommendations' },
        { t: 'h3', text: '2.1 Contact schedule' },
        { t: 'p', a: 'p4-a', text: "A model with a minimum of eight antenatal care contacts is recommended to reduce perinatal mortality and improve women's experience of care. The first contact should take place in the first trimester, up to 12 weeks' gestation." },
        { t: 'p', a: 'p4-b', text: 'Subsequent contacts are scheduled through the second and third trimesters, with more frequent contacts towards term.' },
      ] },
      { n: 5, blocks: [
        { t: 'h3', text: '2.3 Nutritional interventions' },
        { t: 'p', a: 'p5-a', text: 'Daily oral iron and folic acid supplementation is recommended for pregnant women to prevent maternal anaemia, puerperal sepsis, low birth weight and preterm birth.' },
        { t: 'p', a: 'p5-b', text: 'Counselling about healthy eating and keeping physically active during pregnancy is recommended.' },
      ] },
    ],
  },
  {
    id: 'doc-004',
    title: 'الدليل الوطني لتسيير سلسلة التبريد للقاحات',
    short: 'سلسلة التبريد',
    publisher: 'وزارة الصحة (نسخة تجريبية)',
    country: 'DZ', language: 'ar', year: 2025, edition: 'طبعة 2025',
    categories: ['moh'], specialty: 'public_health',
    status: 'current', superseded_by: null,
    keywords: ['vaccine', 'cold chain', 'vaccin', 'chaîne du froid', 'لقاح', 'التبريد'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'Ministry of Health — immunisation programme (demo mirror)', indexed_at: '2026-11-20', index_ref: 'local-idx/v1/doc-004', pages_indexed: '4–6' },
    sections: [
      { id: '2.1', title: '2.1 درجة حرارة الحفظ', page: 4 },
      { id: '2.2', title: '2.2 مراقبة درجة الحرارة', page: 5 },
      { id: '2.3', title: '2.3 الحماية من التجميد', page: 5 },
      { id: '3', title: '3. انقطاع التيار الكهربائي', page: 6 },
    ],
    pages: [
      { n: 4, blocks: [
        { t: 'h2', text: '2. حفظ اللقاحات' },
        { t: 'h3', text: '2.1 درجة حرارة الحفظ' },
        { t: 'p', a: 'p4-a', text: 'تُحفظ أغلب اللقاحات في درجة حرارة تتراوح بين +2 و+8 درجات مئوية داخل ثلاجة مخصصة للقاحات فقط، ولا يُخزَّن فيها أي طعام أو دواء آخر.' },
        { t: 'p', a: 'p4-b', text: 'تُرتَّب العلب بحيث يدور الهواء بينها، ولا توضع اللقاحات على باب الثلاجة.' },
      ] },
      { n: 5, blocks: [
        { t: 'h3', text: '2.2 مراقبة درجة الحرارة' },
        { t: 'p', a: 'p5-a', text: 'تُسجَّل درجة الحرارة مرتين يوميًا على الأقل في سجل المراقبة، صباحًا ومساءً، ويُبلَّغ فورًا عن أي خروج عن المجال المسموح.' },
        { t: 'h3', text: '2.3 الحماية من التجميد' },
        { t: 'p', a: 'p5-b', text: 'يجب عدم تجميد اللقاحات الحساسة للتجميد، ويُستعمل اختبار الرجّ عند الشك في تعرّضها للتجميد.' },
      ] },
      { n: 6, blocks: [
        { t: 'h2', text: '3. انقطاع التيار الكهربائي' },
        { t: 'p', a: 'p6-a', text: 'عند انقطاع التيار الكهربائي تبقى الثلاجة مغلقة، وتُنقل اللقاحات إلى صناديق مبرّدة إذا تجاوزت مدة الانقطاع الحد المحدد في خطة الطوارئ.' },
      ] },
    ],
  },
  {
    id: 'doc-005',
    title: 'Malaria — test before treat (demo guideline extract)',
    short: 'Malaria',
    publisher: 'World Health Organization (demo extract)',
    country: 'INT', language: 'en', year: 2025, edition: '2025 update',
    categories: ['who', 'treatment'], specialty: 'infectious',
    status: 'current', superseded_by: null,
    keywords: ['malaria', 'paludisme', 'RDT', 'ACT', 'الملاريا'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'WHO guidelines (demo extract for UI testing)', indexed_at: '2026-11-18', index_ref: 'local-idx/v1/doc-005', pages_indexed: '18–19' },
    sections: [
      { id: '4.1', title: '4.1 Parasitological confirmation', page: 18 },
      { id: '4.3', title: '4.3 Treatment principles', page: 19 },
      { id: '4.4', title: '4.4 Recording and follow-up', page: 19 },
    ],
    pages: [
      { n: 18, blocks: [
        { t: 'h2', text: '4. Diagnosis and treatment' },
        { t: 'h3', text: '4.1 Parasitological confirmation' },
        { t: 'p', a: 'p18-a', text: 'All cases of suspected malaria should have a parasitological test — microscopy or a rapid diagnostic test — to confirm the diagnosis before treatment is started.' },
        { t: 'p', a: 'p18-b', text: 'Treatment solely on the basis of clinical suspicion should only be considered when a parasitological test is not accessible.' },
      ] },
      { n: 19, blocks: [
        { t: 'h3', text: '4.3 Treatment principles' },
        { t: 'p', a: 'p19-a', text: 'Uncomplicated P. falciparum malaria is treated with an artemisinin-based combination therapy (ACT). Severe malaria is a medical emergency requiring parenteral treatment and referral.' },
        { t: 'h3', text: '4.4 Recording and follow-up' },
        { t: 'p', a: 'p19-b', text: 'Each confirmed case is recorded and notified through the national surveillance system. Patients whose condition does not improve within the expected time should be re-evaluated.' },
      ] },
    ],
  },
  {
    id: 'doc-006',
    title: 'Formulaire national des médicaments — Chapitre 2 : Analgésiques',
    short: 'Formulaire — analgésiques',
    publisher: 'Ministère de la Santé — Direction de la pharmacie (démo)',
    country: 'DZ', language: 'fr', year: 2026, edition: 'Édition 2026',
    categories: ['formulary'], specialty: 'pharmacy',
    status: 'current', superseded_by: null,
    keywords: ['analgésique', 'douleur', 'paracétamol', 'AINS', 'opioïde', 'pain', 'المسكنات'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'National drug formulary (demo mirror)', indexed_at: '2026-11-19', index_ref: 'local-idx/v1/doc-006', pages_indexed: '31–33' },
    sections: [
      { id: '2.1', title: '2.1 Paracétamol', page: 31 },
      { id: '2.2', title: '2.2 Anti-inflammatoires non stéroïdiens', page: 32 },
      { id: '2.4', title: '2.4 Opioïdes', page: 33 },
    ],
    pages: [
      { n: 31, blocks: [
        { t: 'h2', text: '2. Analgésiques' },
        { t: 'h3', text: '2.1 Paracétamol' },
        { t: 'p', a: 'p31-a', text: "Le paracétamol est l'antalgique de premier recours pour la douleur légère à modérée. La dose journalière maximale doit être réduite en cas d'insuffisance hépatique, de dénutrition ou d'alcoolisme chronique." },
        { t: 'note', a: 'p31-b', text: 'Les posologies par âge et par poids figurent dans la monographie 2.1.3.' },
      ] },
      { n: 32, blocks: [
        { t: 'h3', text: '2.2 Anti-inflammatoires non stéroïdiens (AINS)' },
        { t: 'p', a: 'p32-a', text: "Les AINS sont utilisés à la dose minimale efficace et pour la durée la plus courte possible. Ils sont déconseillés en cas d'insuffisance rénale, d'antécédent d'ulcère gastroduodénal et au cours du troisième trimestre de la grossesse." },
      ] },
      { n: 33, blocks: [
        { t: 'h3', text: '2.4 Opioïdes' },
        { t: 'p', a: 'p33-a', text: 'La prescription des opioïdes est soumise à la réglementation des stupéfiants. Le bénéfice, les effets indésirables et la nécessité de poursuivre le traitement sont réévalués régulièrement.' },
      ] },
    ],
  },
  {
    id: 'doc-007',
    title: "Protocole national — Hypertension artérielle de l'adulte (2e édition)",
    short: 'HTA — édition 2018',
    publisher: 'Ministère de la Santé (démo)',
    country: 'DZ', language: 'fr', year: 2018, edition: '2e édition · 2018',
    categories: ['moh', 'treatment'], specialty: 'cardiology',
    status: 'superseded', superseded_by: 'doc-001',
    keywords: ['hypertension', 'HTA', 'archive'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'Ministry of Health archive (demo mirror)', indexed_at: '2026-11-20', index_ref: 'local-idx/v1/doc-007', pages_indexed: '10' },
    sections: [{ id: '2.1', title: '2.1 Mesure', page: 10 }],
    pages: [
      { n: 10, blocks: [
        { t: 'h2', text: '2.1 Mesure de la pression artérielle' },
        { t: 'p', a: 'p10-a', text: "Le diagnostic d'HTA est retenu après trois consultations successives sur une période de trois à six mois." },
        { t: 'note', text: 'Édition historique conservée pour traçabilité. Se référer à l’édition en vigueur.' },
      ] },
    ],
  },
  {
    id: 'doc-008',
    title: 'Guide thérapeutique — Cancers du sein : traitements systémiques',
    short: 'Oncologie — sein',
    publisher: 'Plan national cancer (démo)',
    country: 'DZ', language: 'fr', year: 2026, edition: 'Édition 2026',
    categories: ['therapeutic'], specialty: 'oncology',
    status: 'current', superseded_by: null,
    keywords: ['oncologie', 'cancer', 'sein', 'oncology', 'breast'],
    asset: { available: false, reason: 'restricted' },
    provenance: { source: 'National cancer plan (restricted)', indexed_at: '2026-11-17', index_ref: 'local-idx/v1/doc-008', pages_indexed: 'metadata only' },
    sections: [],
    pages: [],
  },
  {
    id: 'doc-009',
    title: 'Protocole clinique — Suivi de la grossesse et soins maternels',
    short: 'Soins maternels',
    publisher: 'Ministère de la Santé (démo)',
    country: 'DZ', language: 'fr', year: 2024, edition: 'Édition 2024',
    categories: ['moh', 'treatment'], specialty: 'obstetrics',
    status: 'current', superseded_by: null,
    keywords: ['grossesse', 'prénatal', 'maternel', 'pregnancy', 'maternal', 'الحمل'],
    asset: { available: true, kind: 'read-only' },
    provenance: { source: 'Ministry of Health document portal (demo mirror)', indexed_at: '2026-11-20', index_ref: 'local-idx/v1/doc-009', pages_indexed: '21–22' },
    sections: [
      { id: '5.1', title: '5.1 Première consultation prénatale', page: 21 },
      { id: '5.2', title: '5.2 Signes d’alerte', page: 22 },
    ],
    pages: [
      { n: 21, blocks: [
        { t: 'h2', text: '5. Consultations prénatales' },
        { t: 'h3', text: '5.1 Première consultation prénatale' },
        { t: 'p', a: 'p21-a', text: "La première consultation prénatale doit être réalisée le plus tôt possible, idéalement au premier trimestre. Elle comprend l'anamnèse, l'examen clinique, la mesure de la pression artérielle et la prescription du bilan prénatal de base." },
      ] },
      { n: 22, blocks: [
        { t: 'h3', text: '5.2 Signes d’alerte' },
        { t: 'p', a: 'p22-a', text: 'Tout saignement vaginal, céphalées intenses, troubles visuels, œdèmes d’apparition brutale, fièvre ou diminution des mouvements fœtaux impose une consultation en urgence.' },
      ] },
    ],
  },
];

const byId = new Map(DOCUMENTS.map((d) => [d.id, d]));
export const getDocument = (id) => byId.get(id) || null;

export function meta(d) {
  const { pages, sections, ...rest } = d;
  const sup = d.superseded_by ? byId.get(d.superseded_by) : null;
  return { ...rest, page_count: pages.length, superseded_by_title: sup ? sup.title : null };
}

export const fold = (s) => String(s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f\u064b-\u0652\u0670]/g, '')
  .replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي');

const FILTER_KEYS = ['category', 'specialty', 'language', 'country', 'year', 'status'];
const value = (d, k) => (k === 'category' ? d.categories : [String(k === 'year' ? d.year : d[k])]);

export function searchDocuments(params) {
  const q = fold(params.get('q') || '').trim();
  const terms = q.split(/\s+/).filter(Boolean);
  const filters = Object.fromEntries(FILTER_KEYS.map((k) => [k, (params.get(k) || '').split(',').filter(Boolean)]));
  const matches = (d, skip) => {
    if (terms.length) {
      const hay = fold([d.title, d.short, d.publisher, d.specialty, d.edition, ...d.keywords, ...d.categories,
        ...d.pages.flatMap((p) => p.blocks.map((b) => b.text))].join(' '));
      if (!terms.every((t) => hay.includes(t))) return false;
    }
    return FILTER_KEYS.every((k) => k === skip || !filters[k].length || value(d, k).some((v) => filters[k].includes(v)));
  };
  const results = DOCUMENTS.filter((d) => matches(d));
  // Facet counts: for each key, count with every *other* filter applied (standard faceting).
  const facets = {};
  for (const k of FILTER_KEYS) {
    const counts = {};
    for (const d of DOCUMENTS) for (const v of value(d, k)) counts[v] = (counts[v] || 0) + (matches(d, k) ? 1 : 0);
    facets[k] = Object.entries(counts).map(([v, n]) => ({ value: v, count: n }))
      .sort((a, b) => (k === 'year' ? b.value - a.value : k === 'category' ? CATEGORIES.indexOf(a.value) - CATEGORIES.indexOf(b.value) : a.value.localeCompare(b.value)));
  }
  results.sort((a, b) => (a.status === b.status ? b.year - a.year : a.status === 'current' ? -1 : 1));
  return { total: results.length, documents: results.map(meta), facets };
}

export const passageCount = DOCUMENTS.reduce((n, d) => n + d.pages.reduce((m, p) => m + p.blocks.filter((b) => b.a).length, 0), 0);
