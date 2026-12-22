// Mock NLP / retrieval service. Deterministic keyword routing over curated fixtures.
// It exists so the web team can exercise every contract state (SRS §08–09):
//   answered · no_context (incl. diagnostic requests) · follow-up within a conversation.
// The real RAG service replaces answer() behind the same response shape.
import { getDocument, fold } from './documents.js';

const cite = (n, document_id, section, page, anchor) => {
  const d = getDocument(document_id);
  return { n, document_id, title: d.title, edition: d.edition, publisher: d.publisher, language: d.language,
    section, page, highlight: anchor ? { anchor } : null };
};

const TOPICS = [
  {
    id: 'hypertension',
    keywords: ['hypertension', 'hypertens', 'blood pressure', 'pression arterielle', 'tension arterielle', '=hta', '=bp', 'ضغط الدم', 'ارتفاع الضغط', 'الضغط الدموي'],
    followup: ['follow', 'monitor', 'suivi', 'surveill', 'متابع', 'مراقب'],
    primary: {
      citations: [cite(1, 'doc-001', '2', 11, 'p11-b'), cite(2, 'doc-001', '3.1', 12, 'p12-b'), cite(3, 'doc-001', '3.2', 13, 'p13-a')],
      en: [
        'The national hypertension protocol states that a single raised reading is not enough to diagnose hypertension: values should be confirmed with repeated, standardised measurements, or with home or ambulatory monitoring where available [1].',
        'After confirmation, the initial assessment looks for associated cardiovascular risk factors, target-organ damage and signs of a secondary cause. The minimum baseline work-up listed is serum creatinine with eGFR, potassium, fasting glucose, a lipid profile, proteinuria testing and an ECG [2]. Lifestyle measures are recommended for every patient and continue alongside any drug treatment [3].',
      ],
      fr: [
        "Selon le protocole national, une mesure isolée élevée ne suffit pas à poser le diagnostic d'hypertension : les valeurs doivent être confirmées par des mesures répétées et standardisées, ou par automesure ou MAPA lorsqu'elles sont disponibles [1].",
        "Après confirmation, l'évaluation initiale recherche les facteurs de risque cardiovasculaire associés, une atteinte des organes cibles et une cause secondaire. Le bilan de base minimal comprend la créatininémie avec DFG estimé, la kaliémie, la glycémie à jeun, le bilan lipidique, la recherche de protéinurie et un ECG [2]. Les mesures hygiéno-diététiques sont recommandées pour tous et poursuivies avec tout traitement médicamenteux [3].",
      ],
      ar: [
        'وفق البروتوكول الوطني، لا يكفي قياس مرتفع واحد لتشخيص ارتفاع ضغط الدم: يجب تأكيد القيم بقياسات متكررة وموحّدة، أو بالقياس الذاتي في المنزل أو القياس المتنقل عند توفرهما [1].',
        'بعد التأكيد، يبحث التقييم الأولي عن عوامل الخطر القلبية الوعائية المصاحبة، وإصابة الأعضاء المستهدفة، وعلامات السبب الثانوي. ويشمل الفحص الأساسي الأدنى: الكرياتينين مع تقدير معدل الترشيح الكبيبي، والبوتاسيوم، وسكر الدم الصيامي، والدهون، والبحث عن البروتين في البول، وتخطيط القلب [2]. ويوصى بتدابير نمط الحياة لجميع المرضى وتستمر مع أي علاج دوائي [3].',
      ],
    },
    next: {
      // Page-level citation only (no anchor) → viewer must say "highlight unavailable" (SRS DOC-03 fallback).
      citations: [cite(1, 'doc-001', '4.1', 15, null)],
      en: ['For follow-up, the protocol aims to check the blood-pressure target, tolerance and adherence. Visits are scheduled closer together after any treatment change and spaced out once the target is reached, with periodic kidney function and potassium checks depending on the treatment [1].'],
      fr: ["Pour le suivi, le protocole vise à vérifier l'objectif tensionnel, la tolérance et l'observance. Les consultations sont rapprochées après toute modification thérapeutique puis espacées une fois l'objectif atteint, avec une surveillance périodique de la fonction rénale et de la kaliémie selon le traitement [1]."],
      ar: ['في المتابعة، يهدف البروتوكول إلى التحقق من بلوغ الهدف الضغطي والتحمّل والالتزام بالعلاج. تتقارب المواعيد بعد أي تعديل علاجي ثم تتباعد عند بلوغ الهدف، مع مراقبة دورية لوظيفة الكلى والبوتاسيوم حسب العلاج [1].'],
    },
  },
  {
    id: 'diabetes',
    keywords: ['diabet', 'hba1c', 'glycem', 'glycaem', '!metformin', 'السكري', 'سكري', 'السكر'],
    followup: ['follow', 'monitor', 'suivi', 'surveill', 'متابع', 'مراقب'],
    primary: {
      citations: [cite(1, 'doc-002', '3.1', 8, 'p8-a'), cite(2, 'doc-002', '3.2', 9, 'p9-b')],
      en: [
        'The national type 2 diabetes guide sets an individualised HbA1c target: around 7% suits most adults, while a less strict target may be chosen for frail older people or when the risk of hypoglycaemia is high [1].',
        'Lifestyle change — diet, physical activity and weight loss where needed — is the foundation of treatment. Metformin is the first-line drug unless contraindicated, notably in severe renal impairment [2].',
      ],
      fr: [
        "Le guide national fixe un objectif d'HbA1c individualisé : une cible autour de 7 % convient à la plupart des adultes, une cible moins stricte pouvant être retenue chez la personne âgée fragile ou en cas de risque d'hypoglycémie [1].",
        "La modification du mode de vie (alimentation, activité physique, perte de poids si nécessaire) est le socle du traitement. La metformine est le traitement de première intention en l'absence de contre-indication, notamment une insuffisance rénale sévère [2].",
      ],
      ar: [
        'يحدد الدليل الوطني هدفًا فرديًا للهيموغلوبين السكري (HbA1c): هدف في حدود 7% يناسب معظم البالغين، ويمكن اعتماد هدف أقل صرامة لدى المسنين الهشّين أو عند ارتفاع خطر نقص السكر [1].',
        'تغيير نمط الحياة (التغذية، النشاط البدني، وإنقاص الوزن عند الحاجة) هو أساس العلاج. والميتفورمين هو الدواء الأول ما لم يوجد مانع، خاصة القصور الكلوي الشديد [2].',
      ],
    },
    next: {
      citations: [cite(1, 'doc-002', '4', 10, 'p10-a')],
      en: ['For monitoring, the guide lists HbA1c every 3 months until the target is reached, then every 6 months, plus a yearly foot examination, retinal examination, kidney function and albuminuria check [1].'],
      fr: ["Pour la surveillance, le guide prévoit une HbA1c tous les 3 mois jusqu'à l'atteinte de l'objectif puis tous les 6 mois, ainsi qu'un examen annuel des pieds, un fond d'œil et un contrôle de la fonction rénale et de l'albuminurie [1]."],
      ar: ['للمراقبة، ينص الدليل على قياس HbA1c كل 3 أشهر حتى بلوغ الهدف ثم كل 6 أشهر، مع فحص سنوي للقدمين وقاع العين ووظيفة الكلى والألبومين في البول [1].'],
    },
  },
  {
    id: 'antenatal',
    keywords: ['antenatal', 'prenatal', 'pregnan', 'grossesse', 'enceinte', 'maternal', 'maternel', 'matern', 'الحمل', 'حامل', 'الولاده', 'الحوامل'],
    standalone: true,
    followup: ['nutrition', 'iron', 'folic', '=fer', 'folique', 'supplement', 'تغذي', 'حديد', 'فوليك'],
    primary: {
      citations: [cite(1, 'doc-003', '2.1', 4, 'p4-a'), cite(2, 'doc-009', '5.1', 21, 'p21-a'), cite(3, 'doc-009', '5.2', 22, 'p22-a')],
      en: [
        "The WHO antenatal care extract recommends a model with a minimum of eight antenatal care contacts, with the first contact in the first trimester, up to 12 weeks' gestation [1].",
        'The national maternal care protocol adds that the first visit should happen as early as possible and include history, clinical examination, blood-pressure measurement and the baseline antenatal tests [2]. Vaginal bleeding, severe headache, visual disturbance, sudden oedema, fever or reduced fetal movements require an urgent consultation [3].',
      ],
      fr: [
        "L'extrait OMS sur les soins prénatals recommande un modèle d'au moins huit contacts prénatals, le premier ayant lieu au premier trimestre, jusqu'à 12 semaines de grossesse [1].",
        "Le protocole national de soins maternels précise que la première consultation doit être réalisée le plus tôt possible et comprendre l'anamnèse, l'examen clinique, la mesure de la pression artérielle et le bilan prénatal de base [2]. Saignement vaginal, céphalées intenses, troubles visuels, œdèmes brutaux, fièvre ou diminution des mouvements fœtaux imposent une consultation en urgence [3].",
      ],
      ar: [
        'يوصي مستخلص منظمة الصحة العالمية حول رعاية ما قبل الولادة بنموذج يتضمن ثماني زيارات على الأقل، تكون أولاها خلال الثلث الأول من الحمل، حتى الأسبوع 12 [1].',
        'ويضيف البروتوكول الوطني لرعاية الأم أن الزيارة الأولى يجب أن تتم في أقرب وقت ممكن وتشمل السوابق والفحص السريري وقياس ضغط الدم والتحاليل الأساسية [2]. ويستوجب النزيف المهبلي أو الصداع الشديد أو اضطرابات الرؤية أو الوذمة المفاجئة أو الحمى أو نقص حركة الجنين استشارة عاجلة [3].',
      ],
    },
    next: {
      citations: [cite(1, 'doc-003', '2.3', 5, 'p5-a')],
      en: ['On nutrition, the WHO extract recommends daily oral iron and folic acid supplementation in pregnancy to prevent maternal anaemia, puerperal sepsis, low birth weight and preterm birth [1].'],
      fr: ["Sur le plan nutritionnel, l'extrait OMS recommande une supplémentation quotidienne orale en fer et en acide folique pendant la grossesse afin de prévenir l'anémie maternelle, le sepsis puerpéral, le faible poids de naissance et la prématurité [1]."],
      ar: ['في ما يخص التغذية، يوصي مستخلص المنظمة بمكمّلات يومية فموية من الحديد وحمض الفوليك أثناء الحمل للوقاية من فقر الدم لدى الأم وإنتان النفاس ونقص وزن المولود والولادة المبكرة [1].'],
    },
  },
  {
    id: 'malaria',
    keywords: ['malaria', 'paludisme', '=palu', 'plasmodium', 'falciparum', '!artemisinin', '!artemisinine', 'الملاريا', 'ملاريا', 'البرداء'],
    followup: ['report', 'surveillance', 'notif', 'record', 'reassess', 're-evaluat', 'تبليغ', 'ترصد'],
    primary: {
      citations: [cite(1, 'doc-005', '4.1', 18, 'p18-a'), cite(2, 'doc-005', '4.1', 18, 'p18-b'), cite(3, 'doc-005', '4.3', 19, 'p19-a')],
      en: [
        'The WHO malaria extract states that every suspected case should have a parasitological test — microscopy or a rapid diagnostic test — to confirm the diagnosis before treatment starts [1]. Treating on clinical suspicion alone should only be considered when testing is not accessible [2].',
        'Uncomplicated P. falciparum malaria is treated with an artemisinin-based combination therapy. Severe malaria is a medical emergency that requires parenteral treatment and referral [3].',
      ],
      fr: [
        "L'extrait OMS indique que tout cas suspect de paludisme doit faire l'objet d'un test parasitologique — microscopie ou test de diagnostic rapide — pour confirmer le diagnostic avant le début du traitement [1]. Le traitement sur simple suspicion clinique ne doit être envisagé que si le test n'est pas accessible [2].",
        'Le paludisme simple à P. falciparum est traité par une combinaison thérapeutique à base d’artémisinine. Le paludisme grave est une urgence médicale nécessitant un traitement parentéral et un transfert [3].',
      ],
      ar: [
        'ينص مستخلص منظمة الصحة العالمية على إخضاع كل حالة يُشتبه فيها بالملاريا لاختبار طفيلي — بالمجهر أو باختبار تشخيصي سريع — لتأكيد التشخيص قبل بدء العلاج [1]. ولا يُلجأ إلى العلاج على أساس الاشتباه السريري وحده إلا إذا تعذّر إجراء الاختبار [2].',
        'تُعالج الملاريا غير المعقدة بالمتصورة المنجلية بعلاج مركّب أساسه الأرتيميسينين. أما الملاريا الوخيمة فهي حالة طبية طارئة تستلزم علاجًا بالحقن وتحويل المريض [3].',
      ],
    },
    next: {
      citations: [cite(1, 'doc-005', '4.4', 19, 'p19-b')],
      en: ['The extract also asks that every confirmed case be recorded and notified through the surveillance system, and that patients who do not improve be re-evaluated [1].'],
      fr: ["L'extrait demande également que chaque cas confirmé soit enregistré et notifié au système de surveillance, et que les patients qui ne s'améliorent pas soient réévalués [1]."],
      ar: ['ويطلب المستخلص أيضًا تسجيل كل حالة مؤكدة والتبليغ عنها عبر نظام الترصد، وإعادة تقييم المرضى الذين لا تتحسن حالتهم [1].'],
    },
  },
  {
    id: 'coldchain',
    keywords: ['vaccin', 'cold chain', 'chaine du froid', 'fridge', 'refrigerat', 'immunis', 'immuniz', 'لقاح', 'اللقاحات', 'التبريد', 'التلقيح'],
    standalone: true,
    followup: ['power', 'outage', 'electric', 'coupure', 'courant', 'انقطاع', 'كهرب'],
    primary: {
      citations: [cite(1, 'doc-004', '2.1', 4, 'p4-a'), cite(2, 'doc-004', '2.2', 5, 'p5-a'), cite(3, 'doc-004', '2.3', 5, 'p5-b')],
      en: [
        'The national vaccine cold-chain guide states that most vaccines are stored between +2 °C and +8 °C in a refrigerator used only for vaccines [1].',
        'Temperature is recorded at least twice a day, morning and evening, and any deviation from the allowed range is reported immediately [2]. Freeze-sensitive vaccines must never be frozen; a shake test is used when freezing is suspected [3].',
      ],
      fr: [
        'Le guide national de la chaîne du froid indique que la plupart des vaccins sont conservés entre +2 °C et +8 °C dans un réfrigérateur exclusivement réservé aux vaccins [1].',
        'La température est relevée au moins deux fois par jour, matin et soir, et tout écart par rapport à la plage autorisée est signalé immédiatement [2]. Les vaccins sensibles au gel ne doivent jamais être congelés ; le test d’agitation est utilisé en cas de doute [3].',
      ],
      ar: [
        'ينص الدليل الوطني لسلسلة التبريد على حفظ أغلب اللقاحات في درجة حرارة بين +2 و+8 درجات مئوية داخل ثلاجة مخصصة للقاحات فقط [1].',
        'تُسجَّل درجة الحرارة مرتين يوميًا على الأقل، صباحًا ومساءً، ويُبلَّغ فورًا عن أي خروج عن المجال المسموح [2]. ولا يجوز تجميد اللقاحات الحساسة للتجميد، ويُستعمل اختبار الرجّ عند الشك [3].',
      ],
    },
    next: {
      citations: [cite(1, 'doc-004', '3', 6, 'p6-a')],
      en: ['During a power cut, the guide says to keep the refrigerator closed and to move vaccines into cold boxes if the outage lasts longer than the limit set in the emergency plan [1].'],
      fr: ['En cas de coupure de courant, le guide demande de garder le réfrigérateur fermé et de transférer les vaccins dans des glacières si la coupure dépasse la durée fixée par le plan d’urgence [1].'],
      ar: ['عند انقطاع التيار الكهربائي، يوصي الدليل بإبقاء الثلاجة مغلقة ونقل اللقاحات إلى صناديق مبرّدة إذا تجاوزت مدة الانقطاع الحد المحدد في خطة الطوارئ [1].'],
    },
  },
  {
    id: 'analgesics',
    keywords: ['analges', '!paracetamol', '!acetaminophen', 'douleur', 'antalg', '=pain', 'painkiller', '!=nsaid', '!=nsaids', '!=ains', '!ibuprofen', '!diclofenac', '!naproxen', 'anti-inflammatoire', 'المسكن', 'مسكن', '!الباراسيتامول', '!ايبوبروفين', 'الالم'],
    standalone: true,
    followup: ['opioid', 'opioide', 'morphin', 'stupefiant', 'افيون', 'الافيونات', 'مورفين'],
    primary: {
      citations: [cite(1, 'doc-006', '2.1', 31, 'p31-a'), cite(2, 'doc-006', '2.2', 32, 'p32-a')],
      en: [
        "The national formulary's analgesics chapter lists paracetamol as the first-choice analgesic for mild to moderate pain. Its maximum daily dose should be reduced in liver impairment, undernutrition or chronic alcohol use [1].",
        'NSAIDs are used at the lowest effective dose for the shortest possible time, and are not advised in renal impairment, with a history of peptic ulcer, or in the third trimester of pregnancy [2].',
      ],
      fr: [
        "Le chapitre analgésiques du Formulaire national place le paracétamol en premier recours pour la douleur légère à modérée. Sa dose journalière maximale doit être réduite en cas d'insuffisance hépatique, de dénutrition ou d'alcoolisme chronique [1].",
        "Les AINS sont utilisés à la dose minimale efficace et pour la durée la plus courte possible ; ils sont déconseillés en cas d'insuffisance rénale, d'antécédent d'ulcère gastroduodénal et au troisième trimestre de la grossesse [2].",
      ],
      ar: [
        'يضع فصل المسكنات في السجل الوطني للأدوية الباراسيتامول كخيار أول للألم الخفيف إلى المتوسط، مع تخفيض الجرعة اليومية القصوى في حالات القصور الكبدي وسوء التغذية والإدمان المزمن على الكحول [1].',
        'تُستعمل مضادات الالتهاب غير الستيرويدية بأدنى جرعة فعالة ولأقصر مدة ممكنة، ولا يُنصح بها في حالات القصور الكلوي وسوابق القرحة الهضمية والثلث الأخير من الحمل [2].',
      ],
    },
    next: {
      citations: [cite(1, 'doc-006', '2.4', 33, 'p33-a')],
      en: ['For opioids, the formulary notes that prescribing follows narcotics regulations, with regular reassessment of benefit, adverse effects and the need to continue [1].'],
      fr: ['Pour les opioïdes, le formulaire rappelle que la prescription relève de la réglementation des stupéfiants, avec une réévaluation régulière du bénéfice, des effets indésirables et de la nécessité de poursuivre [1].'],
      ar: ['بالنسبة للأفيونات، يذكّر السجل بأن وصفها يخضع لتنظيم المخدرات، مع إعادة تقييم منتظمة للفائدة والآثار الجانبية وضرورة الاستمرار [1].'],
    },
  },
];

// Pre-fold keywords. "=word" means whole-word match; Latin stems must start a word; Arabic matches anywhere.
const compile = (list) => list.map((raw) => {
  const weight = raw.startsWith('!') ? 2 : 1;
  const k = raw.replace(/^!/, '');
  const whole = k.startsWith('=');
  const w = fold(whole ? k.slice(1) : k);
  const arabic = /[\u0600-\u06ff]/.test(w);
  const esc = w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const rx = arabic ? new RegExp(esc) : new RegExp(`(^|[^a-z0-9])${esc}${whole ? '($|[^a-z0-9])' : ''}`);
  rx.weight = weight;
  return rx;
});
for (const t of TOPICS) { t.kw = compile(t.keywords); t.fu = compile(t.followup); }
const GENERIC_FOLLOWUP = compile(['what about', 'tell me more', 'more detail', 'and for', '=also', 'et pour', 'et le', 'et la', 'plus de detail', '=aussi', 'ماذا عن', 'المزيد', 'ايضا', 'وماذا']);
const DIAGNOSTIC = compile(['diagnose my', 'what disease', 'what condition', 'does my patient have', 'does he have', 'does she have', 'quelle maladie', 'mon patient a', 'diagnostic de mon', 'ما المرض', 'شخص حالة', 'تشخيص حالة']);

const hits = (rxs, q) => rxs.reduce((n, rx) => n + (rx.test(q) ? rx.weight : 0), 0);

/** @returns {{status:'answered'|'no_context', topic:string|null, reason?:string, cards:{text:string}[], citations:object[]}} */
export function answer(question, lang, prevTopicId) {
  const q = ` ${fold(question)} `;
  const L = ['en', 'fr', 'ar'].includes(lang) ? lang : 'en';
  let best = null; let score = 0;
  for (const t of TOPICS) { const s = hits(t.kw, q); if (s > score) { best = t; score = s; } }
  const prev = TOPICS.find((t) => t.id === prevTopicId) || null;

  const build = (t, which) => ({ status: 'answered', topic: t.id, kind: which,
    cards: t[which][L].map((text) => ({ text })), citations: t[which].citations });

  if (best) return build(best, hits(best.fu, q) ? 'next' : 'primary');
  if (prev && (hits(prev.fu, q) || hits(GENERIC_FOLLOWUP, q))) return build(prev, 'next');
  const direct = TOPICS.find((t) => t.standalone && hits(t.fu, q));
  if (direct) return build(direct, 'next');
  return { status: 'no_context', topic: null, reason: hits(DIAGNOSTIC, q) ? 'diagnostic_request' : 'no_matching_evidence', cards: [], citations: [] };
}
