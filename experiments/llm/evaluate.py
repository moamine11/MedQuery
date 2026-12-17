"""Blinded private packets and aggregate-only comparisons."""
import math
import random
import re
import sys
import unicodedata
from statistics import mean, median
from common import ROOT, MODELS, cli, read, require, save
from benchmark import LANG, frozen, nonempty
from run import completed, directory

RUBRIC = ['correctness','faithfulness','citation_support','completeness','language','numerical','abstention']


def normalize(text):
    text = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    return re.sub(r'\s+',' ',text.lower().replace('٫','.').replace('٪','%').replace(',','.')).strip()


def automated(case,result):
    ok = result['status']=='ok'
    text = result.get('output','').strip()
    abstain = text=='ABSTAIN'
    citations = set(re.findall(r'\[([^\[\]\n]+)\]',text))
    expected = set(case['expected_citations'])
    numbers = case['numbers']
    hit = all(re.search(r'(?<![\d.])'+re.escape(normalize(n))+r'(?!\d)',normalize(text)) for n in numbers)
    return dict(success=ok,abstain_recall=(ok and abstain) if not case['answerable'] else None,
                false_abstain=abstain if case['answerable'] and ok else None,
                citation_exact=(ok and citations==expected) if expected else None,
                bad_label=bool(citations-{'E1'}) if ok else None,
                number_match=(ok and hit) if numbers else None)


def bundle(rows,split):
    for r in rows:
        if r['split']==split:
            for k in MODELS:
                d = directory(k,split)
                result = read(d/(r['id']+'.json'))
                require(result['id']==r['id'] and result['run_id']==read(d/'manifest.json')['run_id'],'result mismatch')
                yield r,k,result


def blind(items):
    items = list(items)
    random.SystemRandom().shuffle(items)
    keys,packet = {},[]
    for i,(r,k,result) in enumerate(items):
        code = f'B{i+1:03}'
        keys[code] = [r['id'],k]
        packet.append(dict(code=code,question=r['question'],language=r['language'],
                           evidence=r['evidence'],jurisdiction=r['jurisdiction'],
                           reference_facts=r['reference_facts'],expected_citations=r['expected_citations'],
                           missing_reason=r['missing_reason'],numbers=r['numbers'],
                           response=result.get('output',''),scores=dict.fromkeys(RUBRIC),
                           critical=None,notes='',reviewer=''))
    return keys,packet


def judgments(keys,packet):
    require(len(packet)==len(keys) and {p['code'] for p in packet}==set(keys),'coverage')
    out = {}
    for p in packet:
        require(not p.get('flagged') and p.get('approved',True) is True,'pending grade')
        scores = p['scores']
        require(set(scores)==set(RUBRIC) and nonempty(p['reviewer']) and type(p['critical']) is bool,'review')
        require(not p['critical'] or nonempty(p['notes']),'critical rationale')
        for k,v in scores.items():
            require((type(v) is int and v in (0,1,2)) or
                    (k=='numerical' and not p['numbers'] and v=='NA') or
                    (k=='citation_support' and not p['expected_citations'] and v=='NA'),'rating')
        out[tuple(keys[p['code']])] = dict(**scores,critical=p['critical'])
    return out


def fmt(xs):
    vals = [v for v in xs if isinstance(v,(float,int))]
    return f'{mean(vals):.3f} ({len(vals)})' if vals else '—'


def report(items,human,manifests):
    lines = ['# Task 4 comparison','',f"Benchmark `{manifests[0]['seal']}` · Git `{manifests[0]['git']}`",'']
    lines.extend(f"- {m['run_id']} · {m['model']['id']} @ {m['model']['revision']}" for m in manifests)
    lines += ['', 'Means show sample counts in parentheses. Resource summaries use completed answers only.']
    for lang in ['all']+LANG+['cross-language']:
        lines += ['',f'## {lang}','','| Measure | '+' | '.join(MODELS)+' |','|---|---:|---:|---:|']
        columns = []
        for key in MODELS:
            pairs = [(c,v) for c,k,v in items if k==key and (lang in ('all',c['language']) or
                     (lang=='cross-language' and c['language']!=c['source_language']))]
            scores = [automated(c,v) for c,v in pairs]
            ok = [v for c,v in pairs if v['status']=='ok']
            col = {'auto '+a:fmt([s[a] for s in scores]) for a in scores[0]}
            col['failures incl. limits'] = len(pairs)-len(ok)
            for field in ('input_tokens','output_tokens','ttft','tokens_s'):
                col[field] = fmt([v[field] for v in ok])
            times = sorted(v['seconds'] for v in ok)
            col['median seconds'] = f'{median(times):.3f}' if ok else '—'
            col['p95 seconds'] = f'{times[math.ceil(.95*len(times))-1]:.3f}' if ok else '—'
            col['peak allocated GiB'] = f"{max(v['peak_bytes'] for v in ok)/2**30:.2f}" if ok else '—'
            if human:
                grades = [human[c['id'],key] for c,v in pairs]
                for a in RUBRIC:
                    col['human '+a] = fmt([g[a] for g in grades])
                col['critical count'] = sum(g['critical'] for g in grades)
            columns.append(col)
        lines.extend('| '+a+' | '+' | '.join(str(c[a]) for c in columns)+' |' for a in columns[0])
    return '\n'.join(lines)+'\n'


def main():
    action,split = sys.argv[1:]
    require(split in ('test','pilot'),'split')
    rows,seal = frozen()
    manifests = completed(rows,seal,split)
    items = list(bundle(rows,split))
    d = ROOT/'grading'/split
    if action=='export':
        keys,packet = blind(items)
        save(d/'private-key.json',keys)
        save(d/'blind.json',packet)
    else:
        require(action in ('auto','graded'),'action')
        human = None
        if action=='graded':
            keys,packet = read(d/'private-key.json'),read(d/'blind.json')
            originals = {(r['id'],k):(r,v) for r,k,v in items}
            for p in packet:
                r,v = originals[tuple(keys[p['code']])]
                require(p['response']==v.get('output','') and p['question']==r['question'] and
                        p['evidence']==r['evidence'] and p['numbers']==r['numbers'] and
                        p['expected_citations']==r['expected_citations'] and
                        p['reference_facts']==r['reference_facts'],'edited packet')
            human = judgments(keys,packet)
        d.mkdir(parents=True,exist_ok=True)
        (d/(action+'.md')).write_text(report(items,human,manifests),encoding='utf8')


if __name__=='__main__':
    cli(main)
