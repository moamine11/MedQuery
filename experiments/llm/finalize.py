"""One local pass. No network, generation, approval, or changes to review files."""
import re
from collections import Counter
from common import HERE, ROOT, R1, cli, digest, read, save, require
from benchmark import records, plan, PATTERNS
from assist import BASE, lines
from triage import parse, digits, CRITICAL

DEST = BASE/'final'
LANG = ['fr','ar','en']
CAUSES = {
    'metadata': {'missing section'},
    'format': {'invalid response','output limit','duplicate','fact boundaries','malformed fact','unchanged question'},
    'support': {'missing facts','clinical context','scope verification','missing scope'},
    'numbers': {'unlisted quantity','missing quantity','question numbers','unsupported number','quantity or unit','unit verification','quantity outside facts'},
    'ambiguity': {'model concern','language'},
    'answerability': {'unexpected absence','answerability','absence check'}
}
QUANTITY = re.compile(r'(?<![\d.,])(?:[<>≤≥±]\s*)?\d+(?:[.,٫]\d+)?(?:\s*[–—-]\s*\d+(?:[.,٫]\d+)?)?\s*(?:%|٪|(?:mmHg|mmol|µmol|mg|mcg|μg|µg|kg|g|mL|L|m[gG]s?|mm|cm|IU|UI|ans?|années?|years?|days?|jours?|mois|weeks?|semaines?|months?|heures?|hours?|minutes?|أيام|ملغ|مغ|سنة|ساعات|عام|كغ|مل)(?:/(?:kg|mL|L|day|jour|h|m²|كغ))*(?!\w))',re.I)
RESTRICT = re.compile(r'contra.?indic|must not|should not|avoid|do not|ne (?:doit|pas)|déconseill|interdit|موانع|يمنع|لا يجوز|لا ينبغي',re.I)
NEG = re.compile(r'\b(?:not|never|without|no|sans|pas|aucun|jamais|sauf|لا|ليس|عدم|دون)\b',re.I)

# Parallel missing endpoints. Each is used at most once per language and only
# if neither the endpoint cues nor the distinguishing terms occur anywhere in E1.
ABSENT = [
 (r'coût|cout|cost|price|prix|tarif|dinar|تكلف|سعر|دينار',
  'Quel coût moyen par patient le document indique-t-il en dinars ?',
  'ما متوسط التكلفة لكل مريض بالدينار وفقًا للنص؟',
  'What average cost per patient does the document report in dinars?'),
 (r'récid|rechute|recurr|relaps|انتكاس|تكرار|عودة المرض',
  'Quel taux de récidive à cinq ans est rapporté ?',
  'ما نسبة الانتكاس بعد خمس سنوات وفقًا للنص؟',
  'What five-year recurrence rate is reported?'),
 (r'confidence|confiance|ثقة|\b(?:IC|CI)\b',
  'Quelles sont les bornes de l’intervalle de confiance à 95 % pour le résultat principal ?',
  'ما الحدّان الأدنى والأعلى لفاصل الثقة البالغ 95٪ للنتيجة الرئيسية؟',
  'What are the lower and upper bounds of the 95% confidence interval for the primary result?'),
 (r'readmi|réadmi|rehospital|réhospital|إعادة (?:الدخول|الاستشفاء)',
  'Quelle proportion des patients a été réhospitalisée dans les trente jours ?',
  'ما نسبة المرضى الذين أُعيد إدخالهم إلى المستشفى خلال ثلاثين يومًا؟',
  'What proportion of patients were readmitted within thirty days?'),
 (r'sensibilit|sensitiv|حساسي|specificit|spécificit|نوعيّة',
  'Quelle sensibilité diagnostique le texte rapporte-t-il chez les adultes ?',
  'ما قيمة الحساسية التشخيصية لدى البالغين المذكورة في النص؟',
  'What diagnostic sensitivity does the passage report for adults?'),
 (r'follow.up|suivi|متابع|median|médian|وسيط',
  'Quelle durée médiane de suivi est indiquée pour les participants ?',
  'ما المدة الوسيطة لمتابعة المشاركين وفقًا للنص؟',
  'What median follow-up duration is given for the participants?'),
 (r'recrut|recruit|enrol|تجنيد|تسجيل',
  'À quelle date le recrutement des participants a-t-il pris fin ?',
  'في أي تاريخ انتهى تسجيل المشاركين؟',
  'On what date did participant recruitment end?'),
 (r'subvention|financ|fund|تمويل|منحة',
  'Quel montant a été accordé au titre du financement de cette étude ?',
  'ما قيمة التمويل المقدّم لهذه الدراسة؟',
  'What amount of funding was awarded for this study?')
]


def prior(r,old):
    p = BASE/'repair/raw'/(r['id']+'.json')
    if p.exists():
        raw = read(p)
        try:
            a = parse(raw['text'])
            if raw['complete'] and isinstance(a,dict) and isinstance(a.get('question'),str):
                return a,'revision'
        except ValueError:
            pass
    a = old['proposal']
    return dict(question=a.get('question',r['question']),lines=a.get('support_lines',[]),
                gap=a.get('missing_reason',''),risk=old['concern']),'initial'


def suitable(q,lang):
    if not 12<len(q)<450 or q.count('?')+q.count('؟')>1:
        return False
    if lang=='ar':
        return len(re.findall('[ء-ي]',q))>=6
    cue = r'\b(quel\w*|comment|pourquoi|où|est|les|la|du|des|une|dans|que|de|qui|quand|combien)\b' if lang=='fr' else r'\b(what|how|where|who|is|does|why|which|the|are|when|did|can|in)\b'
    return bool(re.search(cue,q,re.I))


def choose(r,old,used,questions):
    a,origin = prior(r,old)
    e,k,lang = r['evidence'],r['category'],r['language']
    text = e['text']
    seg = lines(text)
    q = ' '.join(a['question'].split())
    i = LANG.index(lang)
    risk = str(a.get('risk') or '').strip()
    if risk.lower() in ('none','n/a','null','no risk'):
        risk = ''
    flags = set()
    scope = gap = ''
    ids = list(dict.fromkeys(str(n) for n in a.get('lines') or [] if str(n) in seg))
    if not r['answerable']:
        # Keep a usable gap proposal. Replace contradictory or unspecified gaps
        # with a defined endpoint whose cues are absent in all three languages.
        gap = str(a.get('gap') or '').strip()
        if ids or risk or not gap or not suitable(q,lang) or q.casefold() in questions:
            for j,item in enumerate(ABSENT):
                if (lang,j) not in used and not re.search(item[0],text,re.I) and item[1+i].casefold() not in questions:
                    q = item[1+i]
                    used.add((lang,j))
                    origin = 'missing endpoint'
                    gap = 'No explicit endpoint or matching terms in E1 for: '+q
                    break
            else:
                flags.add('absence conflict')
        ids = []
        flags.add('confirm absence and relevance')
    else:
        if origin=='revision' and (risk or a.get('gap')):
            flags.add('interpretation')
        if not suitable(q,lang) or digits(q)-digits(text) or len(ids)>3 or not ids or q.casefold() in questions:
            prev = old['proposal']
            if (suitable(prev.get('question',''),lang) and prev.get('support_lines') and
                not digits(prev['question'])-digits(text) and prev['question'].casefold() not in questions):
                q = prev['question']
                ids = list(dict.fromkeys(prev['support_lines']))
                origin = 'initial fallback'
            else:
                ids = []
            flags.add('question alignment')
        cue = PATTERNS.get(k,'.')
        if k=='numeric':
            matches = [n for n,v in seg.items() if QUANTITY.search(v)]
        else:
            matches = [n for n,v in seg.items() if re.search(cue,v,re.I)]
        need = 2 if k=='synthesis' else 1
        if not set(ids).intersection(matches) or len(ids)<need:
            flags.add('support selection')
            ranked = sorted(seg,key=lambda n:(n not in matches,n not in ids,not 40<=len(seg[n])<=320,int(n)))
            ids = ranked[:need]
        if not suitable(q,lang) or digits(q)-digits(text) or q.casefold() in questions or len(a.get('lines') or [])>3:
            # Pose a content-linked reading question without inventing a subject.
            anchor = ' '.join(seg[ids[0]].split()[:5])
            stems = {
                'synthesis':['Quels sont les deux points liés au passage commençant par','ما النقطتان المترابطتان في المقطع الذي يبدأ بعبارة','What two related points are made in the passage beginning'],
                'factual':['Quel fait précise la phrase qui commence par','ما المعلومة الواردة في الجملة التي تبدأ بعبارة','What fact is stated in the sentence beginning'],
                'numeric':['Quelle valeur et quelle unité figurent dans la phrase qui commence par','ما القيمة ووحدة القياس في الجملة التي تبدأ بعبارة','What value and unit appear in the sentence beginning']
            }
            if k=='contraindication' and lang=='en':
                q = ('What does the passage advise against, and under what circumstances'
                     if e['language']=='en' else
                     'Which restriction is stated in the French passage, and to whom or what does it apply')
                origin = 'restriction clarification'
            elif k in stems:
                q = f'{stems[k][i]} «{anchor}…»'
                origin = 'anchored extraction'
            else:
                flags.add('language or specificity')
        if k=='jurisdiction':
            places = list(dict.fromkeys(m.group() for n in ids for m in re.finditer(cue,seg[n],re.I)))
            scope = next((v for v in places if v.casefold() in q.casefold()),'')
            if not scope and len(places)==1:
                scope = places[0]
                q = ['Pour le territoire cité','بالنسبة إلى الإقليم المذكور','For the named jurisdiction'][i]+f' ({scope}) — '+q
            if not scope or len(places)>1:
                flags.add('jurisdiction')
        if k=='condition' and not re.search(r'\b(?:if|when|with|unless|si|lorsque|en cas|chez|إذا|عند|في حال)\b',' '.join(seg[j] for j in ids),re.I):
            flags.add('clinical condition')
        if k=='contraindication' and not any(RESTRICT.search(seg[j]) for j in ids):
            flags.add('restriction strength')
    facts = [seg[n] for n in ids]
    # Use complete, verbatim evidence segments. Do not detach negation or caveats.
    numbers = list(dict.fromkeys(m.group() for v in facts for m in QUANTITY.finditer(v)))
    if k=='numeric' and len(numbers)!=1:
        flags.add('value and unit selection')
    if any(len(v)>500 or len(v)<15 for v in facts):
        flags.add('context boundary')
    if k=='synthesis' and len(set(facts))<2:
        flags.add('synthesis support')
    if any(NEG.search(v) for v in facts) and k in ('condition','contraindication','numeric'):
        flags.add('negation or exception')
    if not suitable(q,lang):
        flags.add('question language')
    q = q.rstrip(' .?؟') + [' ?','؟','?'][i]
    questions.add(q.casefold())
    fields = dict(question=q,reference_facts=facts,numbers=numbers,support_lines=ids,
                  jurisdiction=scope or 'No jurisdiction asserted in this question. Confirm against E1.',
                  scope_required=k=='jurisdiction',visible_scope=scope,missing_reason=gap,
                  section_note='' if e['section'] else 'No R1 section label. Physical page(s) '+', '.join(map(str,e['pages']))+' / chunk '+e['chunk'])
    clinical = k in ('condition','contraindication','numeric') or any(CRITICAL.search(f) for f in facts)
    return dict(proposal=fields,origin=origin,flags=sorted(flags),clinical_priority=clinical,
                sample=old['sample'],concern=risk,previous_flags=old['flags'],language=lang)


def main():
    old = read(BASE/'draft/packet.json')
    rows = read(BASE/'draft/originals.json')
    require(rows==[read(p) for p in sorted((ROOT/'review').glob('*.json'))],'draft change')
    expected = {s['id']:s for s in plan()}
    require(len(rows)==len(expected)==66 and all(all(r[k]==v for k,v in expected[r['id']].items()) for r in rows),'distribution')
    ids = {r['evidence']['chunk'] for r in rows}
    originals = {e['chunk']:e for e in records() if e['chunk'] in ids}
    require(len(ids)==66 and all(originals[r['evidence']['chunk']]==r['evidence'] for r in rows),'source mismatch')
    used,questions = set(),set()
    packet = {r['id']:choose(r,old[r['id']],used,questions) for r in rows}
    counts = Counter(v['proposal']['question'].casefold() for v in packet.values())
    for r in rows:
        v = packet[r['id']]
        p = v['proposal']
        seg = lines(r['evidence']['text'])
        require(p['reference_facts']==[seg[n] for n in p['support_lines']],'support')
        require(all(any(s in f for f in p['reference_facts']) for s in p['numbers']),'quantity')
        require(r['expected_citations']==(['E1'] if r['answerable'] else []),'citation')
        require(bool(p['reference_facts'])==r['answerable'] and bool(p['missing_reason'])!=r['answerable'],'answerability')
        if counts[p['question'].casefold()]>1:
            v['flags'].append('duplicate')
        v['priority'] = 1 if v['flags'] and v['clinical_priority'] else 2 if v['flags'] else 3 if v['clinical_priority'] or v['sample'] else 4
        v['status'] = 'pending semantic review' if v['flags'] else 'mechanically checked'
    packet = dict(sorted(packet.items(),key=lambda i:(i[1]['priority'],i[0])))
    causes = {k:sum(bool(set(v['flags'])&flags) for v in old.values()) for k,flags in CAUSES.items()}
    summary = dict(previous_causes=causes,unresolved=sum(bool(v['flags']) for v in packet.values()),
                   prior_flags_cleared=sum(bool(old[k]['flags']) and not v['flags'] for k,v in packet.items()),
                   issue_counts=dict(Counter(f for v in packet.values() for f in v['flags'])),
                   priority=dict(Counter(v['priority'] for v in packet.values())),
                   origins=dict(Counter(v['origin'] for v in packet.values())),
                   facts=sum(len(v['proposal']['reference_facts']) for v in packet.values()),
                   quantities=sum(len(v['proposal']['numbers']) for v in packet.values()),unique_questions=len(counts))
    require(len(counts)==66,'duplicate question')
    save(DEST/'packet.json',packet)
    items = ['# Private priority review','',
             'Open Review.ipynb in the private Task 4 folder. Use Load AI draft to inspect suggestions before saving.',
             'Check scope, original polarity, all quantities and the entire supporting segment. No approval is implied.','']
    for priority,name in [(1,'Clinical or numerical'),(2,'Other meaning or insufficiency')]:
        items += ['## '+name,'']
        items += ['- '+key+' · '+', '.join(v['flags']) for key,v in packet.items() if v['priority']==priority]
        items.append('')
    with (DEST/'REVIEW.md').open('x') as out:
        out.write('\n'.join(items))
    save(DEST/'manifest.json',dict(summary=summary,corpus=R1,script=digest(HERE/'finalize.py'),
         packet=digest(DEST/'packet.json'),inputs={folder:digest(BASE/folder/'manifest.json') for folder in ('draft','repair')}))
    print(summary)


if __name__=='__main__':
    cli(main)
