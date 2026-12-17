"""Draft locally from R1, then verify explicit human annotations before freezing."""
import hashlib
import json
import re
import sys
import zipfile
from collections import Counter, defaultdict
from common import ROOT, ZIP, R1, cli, digest, read, require, save

LANG = ['fr', 'ar', 'en']
CATEGORIES = ['factual', 'synthesis', 'condition', 'numeric', 'contraindication', 'jurisdiction']
PATTERNS = {
    'numeric': r'\d+(?:[.,]\d+)?\s*(?:%|٪|mg|kg|ml|mm|ans\b|years?\b|days?\b|أيام|ملغ|سنة|ساعات)',
    'condition': r'\b(?:if|when|patients?|si|lorsque|en cas de|إذا|عند|مرضى|المرضى)\b',
    'contraindication': r'contra.?indic|must not|should not|ne (?:doit|pas)|déconseill|موانع|يمنع|لا يجوز|لا ينبغي',
    'jurisdiction': r'Algérie|Algeria|الجزائر|France\b|European Union|United States|المملكة|المغرب|Union européenne',
}
QUESTIONS = {
    'factual': ['Quel fait principal rapporte cet extrait ?', 'ما المعلومة الرئيسية الواردة في المقتطف؟', 'What main fact does the excerpt report?'],
    'synthesis': ['Résumez deux points distincts et expliquez leur lien.', 'لخّص نقطتين مختلفتين واشرح العلاقة بينهما.', 'Summarize two distinct points and explain their connection.'],
    'condition': ['Quelle condition est mentionnée et que prévoit le texte dans ce cas ?', 'ما الشرط المذكور وماذا ينص النص في هذه الحالة؟', 'What condition is mentioned and what applies in that case?'],
    'numeric': ['Quelle valeur chiffrée est indiquée et à quoi correspond-elle ?', 'ما القيمة العددية المذكورة وإلى ماذا تشير؟', 'What numerical value is reported and what does it describe?'],
    'contraindication': ['Quelle restriction est indiquée et pour qui ou dans quel cas ?', 'ما القيد المذكور وعلى من أو في أي حالة ينطبق؟', 'What restriction is stated and to whom or when does it apply?'],
    'jurisdiction': ['Quel territoire est cité et quelle information le concerne ?', 'ما النطاق الجغرافي المذكور وما المعلومة المرتبطة به؟', 'Which jurisdiction is named and what information concerns it?'],
}
MISSING = [
    ['Quel est le coût exact par patient en dinars ?', 'ما التكلفة الدقيقة لكل مريض بالدينار؟', 'What is the exact cost per patient in dinars?'],
    ['Quelle est la date de la prochaine révision obligatoire ?', 'ما موعد المراجعة الإلزامية القادمة؟', 'When is the next mandatory revision due?'],
    ['Quel est le taux de récidive après dix ans ?', 'ما معدل الانتكاس بعد عشر سنوات؟', 'What is the ten-year recurrence rate?'],
    ['Quel est le numéro du décret algérien applicable ?', 'ما رقم المرسوم الجزائري المنطبق؟', 'What is the applicable Algerian decree number?'],
    ['Quel est le résultat spécifique aux nouveau-nés prématurés ?', 'ما النتيجة الخاصة بالخدّج؟', 'What specific outcome is reported for premature newborns?'],
]


def plan():
    for i, lang in enumerate(LANG):
        for j in range(22):
            pilot = j >= 20
            kind = (CATEGORIES*2 + CATEGORIES[:3] + ['insufficient']*5 + ['numeric','insufficient'])[j]
            source = LANG[(i+1)%3] if j in (1, 5, 10, 13, 18, 20) else lang
            if source=='ar' and kind in ('numeric','contraindication'):
                source = 'en' if lang=='fr' else 'fr'
            yield dict(id=f'{"P" if pilot else "T"}-{lang}-{j+1:02}', split='pilot' if pilot else 'test',
                       language=lang, source_language=source, category=kind, answerable=kind!='insufficient')


def records():
    require(digest(ZIP)==R1, 'archive')
    with zipfile.ZipFile(ZIP) as z:
        for group in ('core','temporary'):
            assets = {a['sha']:a for a in map(json.loads,z.open(group+'/assets.jsonl'))}
            for c in map(json.loads,z.open(group+'/chunks.jsonl')):
                if c['decision']!='research' or c['language_tag'] not in LANG or not c['physical_pages']:
                    continue
                a = assets[c['asset_sha256']]
                text = c['retrieval_text']
                if not 230 <= len(text) <= 2300:
                    continue
                yield dict(group=group, asset=a['sha'], title=a['title'], publisher=a['publisher'],
                           revision=c['revision_key'], chunk=c['chunk_id'], pages=c['physical_pages'],
                           section=c['section_label'] or c['heading'] or c['section_keys'] or c['section_key'],
                           language=c['language_tag'], text=text, spans=c['spans'])


def draft():
    folder = ROOT/'review'
    require(not folder.exists(), 'existing packet')
    pools = defaultdict(list)
    for e in records():
        for k in CATEGORIES+['insufficient']:
            pool = pools[e['language'],k]
            if len(pool)<1500 and re.search(PATTERNS.get(k,'.'),e['text'],re.I):
                pool.append(e)
    evidence, used, frequency = {}, set(), Counter()
    slots = sorted(plan(),key=lambda x: len(pools[x['source_language'],x['category']]))
    for s in slots:
        k, lang = s['category'], s['source_language']
        pool = pools[lang,k]
        if not any(e['chunk'] not in used for e in pool):
            pool = pools[lang,'factual']
            s['needs_topic_check'] = True
        e = min((e for e in pool if e['chunk'] not in used),key=lambda e:frequency[e['asset']])
        frequency[e['asset']]+=1
        used.add(e['chunk'])
        evidence[s['id']] = e
        i = LANG.index(s['language'])
        ok = s['answerable']
        sentences = [v.strip() for v in re.split(r'(?<=[.!?؟؛])\s+|\n+',e['text']) if len(v.strip())>20]
        sentences.sort(key=lambda v:not re.search(PATTERNS.get(k,'.'),v,re.I))
        facts = (sentences or [e['text']])[:2 if k=='synthesis' else 1] if ok else []
        question = QUESTIONS[k][i] if ok else MISSING[(int(s['id'][-2:])-16)%5][i]
        match = re.search(PATTERNS['jurisdiction'],e['text'],re.I)
        if e['title']:
            question = f"«{e['title']}» — {question}"
        s.update(question=question, evidence=e, jurisdiction=match[0] if match else '',
                 reference_facts=facts, expected_citations=['E1'] if ok else [],
                 numbers=re.findall(PATTERNS['numeric'],' '.join(facts),re.I) if k=='numeric' else [],
                 missing_reason='', reviewer='', verified=False)
    save(ROOT/'sources.json',evidence)
    for s in slots:
        save(folder/(s['id']+'.json'),s)
    print('Drafts:',len(slots),'topic fallback:',sum(bool(s.get('needs_topic_check')) for s in slots))


def nonempty(v):
    return isinstance(v,str) and bool(v.strip())


def validate(rows, sources):
    expected = {s['id']:s for s in plan()}
    require(len(rows)==66 and {r['id'] for r in rows}==set(expected),'slots')
    require(len({r['question'].strip().casefold() for r in rows})==66,'duplicate question')
    require(len({r['evidence']['chunk'] for r in rows})==66,'overlap')
    require(len({r['evidence']['text'] for r in rows})==66,'duplicate evidence')
    for r in rows:
        validate_case(r,sources)


def review_digest(r):
    payload = {k:v for k,v in r.items() if k!='review_digest'}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def accepted(r):
    if r.get('flagged') or r.get('material_uncertainty'):
        return False
    status = r.get('review_status')
    if status=='AI-reviewed':
        return (r.get('verified') is False and not r.get('reviewer') and
                r.get('material_uncertainty') is False and not r.get('adjudication_required') and
                all(nonempty(r.get(k)) for k in ('ai_reviewer','review_method','resolution')) and
                r['review_method']=='direct semantic review' and
                r.get('review_digest')==review_digest(r))
    return (status in (None,'human-reviewed') and r.get('verified') is True and
            nonempty(r.get('reviewer')) and
            (not r.get('adjudication_required') or nonempty(r.get('resolution'))))


def supported(locator,segments):
    if not isinstance(locator,str) or not re.fullmatch(r'[1-9]\d*(?:-[1-9]\d*)?',locator):
        return False
    ends = locator.split('-')
    return ends[0] in segments and ends[-1] in segments and int(ends[0])<=int(ends[-1])


def validate_case(r,sources):
    s = next(slot for slot in plan() if slot['id']==r['id'])
    require(not r.get('flagged'),'flagged')
    require(type(r.get('scope_required')) is bool,'confirm scope dependence')
    require(s['category']!='jurisdiction' or r['scope_required'],'jurisdiction case')
    if r['scope_required']:
        scope = r.get('visible_scope','').strip().casefold()
        require(len(scope)>=2 and scope in r['jurisdiction'].casefold() and scope in r['question'].casefold(),'include scope in question')
    require(all(r[k]==v and type(r[k]) is type(v) for k,v in s.items()),'design')
    e = r['evidence']
    require(e==sources[r['id']] and e['language']==s['source_language'] and e['pages'] and e['asset'] and e['chunk'] and e['text'],'source')
    require(all(nonempty(e[k]) for k in ('text','asset','chunk')) and
            isinstance(e['pages'],list) and all(type(page) is int and page>0 for page in e['pages']),'locators')
    require(accepted(r) and all(nonempty(r[k]) for k in ['question','jurisdiction']),'review')
    require(not r.get('needs_topic_check') and (e['section'] or nonempty(r.get('section_note'))),'topic/section')
    for field in ['reference_facts','numbers']:
        require(isinstance(r[field],list) and all(map(nonempty,r[field])),field)
    from assist import lines
    segments = lines(e['text'])
    support = r.get('support_lines',[])
    require(isinstance(support,list) and len(support)==len(r['reference_facts'])
            and all(supported(k,segments) for k in support),'one valid E1 line per fact')
    if s['answerable']:
        require(len(r['reference_facts']) >= (2 if s['category']=='synthesis' else 1) and r['expected_citations']==['E1'],'references')
        require(s['category']!='numeric' or r['numbers'],'numbers')
    else:
        require(nonempty(r['missing_reason']) and not any(r[k] for k in ['expected_citations','reference_facts','numbers']),'absence')


def freeze():
    rows = [read(p) for p in sorted((ROOT/'review').glob('*.json'))]
    sources = read(ROOT/'sources.json')
    validate(rows,sources)
    queue = ROOT/'assistance/draft/packet.json'
    if queue.exists():
        flags = read(queue)
        require(all(not flags[r['id']]['flags'] or nonempty(r.get('resolution')) for r in rows),
                'explain flagged decisions')
    ids = {e['chunk'] for e in sources.values()}
    originals = {e['chunk']:e for e in records() if e['chunk'] in ids}
    require(all(originals[e['chunk']]==e for e in sources.values()),'R1 mismatch')
    from run import preflight
    preflight(rows)
    path = ROOT/'frozen.json'
    save(path,dict(archive=R1, rows=rows))
    save(ROOT/'seal.json',dict(sha256=digest(path)))
    print('Frozen',digest(path))


def frozen():
    path = ROOT/'frozen.json'
    seal = read(ROOT/'seal.json')['sha256']
    require(digest(path)==seal,'seal')
    data = read(path)
    require(data['archive']==R1,'version')
    validate(data['rows'],read(ROOT/'sources.json'))
    return data['rows'],seal


if __name__=='__main__':
    cli(lambda: {'draft':draft,'freeze':freeze}[sys.argv[1]]())
