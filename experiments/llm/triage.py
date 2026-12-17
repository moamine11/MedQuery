"""Deterministic evidence checks and private queues, never an approval path."""
import json
import re
import sys
from collections import Counter
from common import cli, read, require, save, digest, HERE
from assist import BASE, lines
from evaluate import normalize, RUBRIC
from benchmark import PATTERNS

CRITICAL = re.compile(r'contraind|pregnan|grossesse|حامل|الحمل|pédiatr|infant|رضيع|dose|dosage|جرعة|allerg|toxici|نزيف|mortali|death|fatal|renal|rénal',re.I)


def digits(text):
    return set(re.findall(r'\d+(?:\.\d+)?',normalize(text)))


def parse(text):
    text = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$','',text,flags=re.I)
    return json.loads(text.strip())


def annotate(row,a,flags):
    require(isinstance(a['question'],str) and a['question'].strip(),'question')
    q = a['question'].strip()
    if a['answerable'] is not row['answerable']:
        flags.add('answerability')
    if row['language']=='ar' and len(re.findall('[ء-ي]',q))<4:
        flags.add('language')
    if row['language']!='ar' and len(re.findall('[ء-ي]',q))>len(re.findall('[A-Za-z]',q)):
        flags.add('language')
    if row['language']=='en' and not re.search(r"\b(what|how|where|who|is|does|why|which|the|are|when|did|can)\b",q,re.I):
        flags.add('language')
    if row['language']=='fr' and not re.search(r"\b(quel\w*|comment|pourquoi|où|est|les|la|du|des|une|dans|que|de)\b",q,re.I):
        flags.add('language')
    text = row['evidence']['text']
    if q.casefold()==row['question'].strip().casefold():
        flags.add('unchanged question')
    if digits(q)-digits(text):
        flags.add('question numbers')
    segments = lines(text)
    facts,ids,quotes = [],[],[]
    require(isinstance(a['facts'],list),'facts')
    for pair in a['facts']:
        if not isinstance(pair,dict) or not isinstance(pair.get('fact'),str) or 'line' not in pair:
            flags.add('malformed fact')
            continue
        fact = pair['fact'].strip()
        key = str(pair['line'])
        if not fact or key not in segments:
            flags.add('support')
            continue
        quote = segments[key]
        units = r'(?<![a-z])(?:mg|mcg|µg|kg|ml|mmol|mmhg|mg/dl|g|l|ملغ|مل|كغ|٪|%)(?![a-z])'
        if set(re.findall(units,normalize(fact))) - set(re.findall(units,normalize(quote))):
            flags.add('unit verification')
        if digits(fact)-digits(quote):
            flags.add('unsupported number')
            continue
        facts.append(fact)
        ids.append(key)
        quotes.append(quote)
    if row['answerable'] and len(set(facts))<(2 if row['category']=='synthesis' else 1):
        flags.add('missing facts')
    scope = a['scope'].strip()
    if row['category']=='jurisdiction' and not scope:
        flags.add('missing scope')
    if scope and (scope.casefold() not in q.casefold() or scope.casefold() not in text.casefold()):
        flags.add('scope verification')
    reason = a['missing_reason'].strip()
    numbers = a['numbers']
    require(isinstance(numbers,list) and all(isinstance(n,str) for n in numbers),'numbers')
    if not row['answerable'] and (a['facts'] or numbers or not reason):
        flags.add('absence check')
    if row['answerable'] and reason:
        flags.add('unexpected absence')
    if row['category']=='numeric' and not numbers:
        flags.add('missing quantity')
    if any(not digits(n) or not any(normalize(n) in normalize(v) for v in quotes) for n in numbers):
        flags.add('quantity or unit')
    if digits(' '.join(facts))-digits(' '.join(numbers)):
        flags.add('unlisted quantity')
    if digits(' '.join(numbers))-digits(' '.join(facts)):
        flags.add('quantity outside facts')
    if row['answerable'] and (len(set(facts))!=len(facts) or any('\n' in f for f in facts)):
        flags.add('fact boundaries')
    if row['category'] in ('condition','contraindication') and not re.search(PATTERNS[row['category']],' '.join(quotes),re.I):
        flags.add('clinical context')
    return dict(question=q,reference_facts=facts,support_lines=ids,numbers=numbers,
                visible_scope=scope,scope_required=bool(scope) or row['category']=='jurisdiction',
                missing_reason=reason),quotes


def assess(row,raw):
    flags = set()
    draft = 'id' in row
    packet = dict(language=row['language'],proposal={},support=[],concern='',ai_reviewed=False)
    critical = bool(CRITICAL.search(row['evidence']['text']) or row['numbers'] or
                    row.get('category') in ('condition','contraindication','numeric','jurisdiction'))
    if not raw['complete']:
        flags.add('output limit')
    try:
        a = parse(raw['text'])
        if draft:
            for field in ('scope','concern','missing_reason'):
                if a.get(field) is None or str(a[field]).strip().casefold().rstrip('.') in (
                    'none','n/a','not applicable','null','no concern','no concerns'):
                    a[field] = ''
            for field in ('numbers','facts'):
                if a.get(field) is None:
                    a[field] = []
            if a['concern']:
                flags.add('model concern')
                packet['concern'] = a['concern']
            packet['proposal'],packet['support'] = annotate(row,a,flags)
        else:
            scores = a['scores']
            require(set(scores)==set(RUBRIC) and type(a['critical']) is bool and
                    type(a['uncertain']) is bool and isinstance(a['notes'],str),'grade')
            for k,v in scores.items():
                require((type(v) is int and v in (0,1,2)) or
                        (v=='NA' and ((k=='numerical' and not row['numbers']) or
                        (k=='citation_support' and not row['expected_citations']))),'score')
            if a['critical'] or a['uncertain'] or 0 in scores.values():
                flags.add('critical or uncertain grade')
            critical |= a['critical']
            packet['proposal'] = dict(scores=scores,critical=a['critical'],notes=a['notes'])
        packet['ai_reviewed'] = bool(raw['complete'])
    except (ValueError,KeyError,TypeError,AttributeError):
        flags.add('invalid response')
    packet.update(flags=sorted(flags),clinical_priority=critical)
    return packet


def build(mode):
    require(mode in ('draft','pilot','test'),'mode')
    d = BASE/mode
    meta = read(d/'manifest.json')
    require(digest(d/'originals.json')==meta['input_sha256'],'snapshot')
    rows = read(d/'originals.json')
    packets,hashes = {},{}
    for row in rows:
        key = row.get('id') or row['code']
        p = d/'raw'/(key+'.json')
        raw = read(p)
        require(raw['run_id']==meta['run_id'],'run')
        hashes[key] = digest(p)
        packets[key] = assess(row,raw)
    qs = Counter(x['proposal'].get('question','').casefold() for x in packets.values())
    samples = set()
    for r in rows:
        key = r.get('id') or r['code']
        a = packets[key]
        if mode=='draft' and qs[a['proposal'].get('question','').casefold()]>1:
            a['flags'].append('duplicate')
        bucket = (r['language'],bool(r['expected_citations']),r['language']!=r['evidence']['language'])
        if not r['evidence'].get('section') and mode=='draft' and not r.get('section_note'):
            a['flags'].append('missing section')
        a['sample'] = bucket not in samples
        samples.add(bucket)
        a['status'] = 'unresolved' if a['flags'] else 'AI-reviewed'
        a['priority'] = 1 if a['clinical_priority'] else 2 if a['flags'] else 3 if a['sample'] else 4
    ordered = dict(sorted(packets.items(),key=lambda kv:(kv[1]['priority'],not kv[1]['sample'],kv[0])))
    save(d/'packet.json',ordered)
    save(d/'checks.json',dict(run_id=meta['run_id'],raw_sha256=hashes,validator=digest(HERE/'triage.py'),
                              packet_sha256=digest(d/'packet.json')))
    print('Statuses',dict(Counter(a['status'] for a in ordered.values())))
    print('Priority',dict(Counter(a['priority'] for a in ordered.values())))


if __name__=='__main__':
    cli(lambda:build(sys.argv[1]))
