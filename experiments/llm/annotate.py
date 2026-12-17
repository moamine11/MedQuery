"""Private local annotation status and explicit evidence replacement by R1 chunk ID."""
import sys
from collections import Counter
from benchmark import records, plan
from common import ROOT, cli, read, save, require


def audit():
    cases = [read(p) for p in sorted((ROOT/'review').glob('*.json'))]
    counts = Counter(r['question'].strip().casefold() for r in cases)
    checks = {
        'verification':lambda r:r['verified'] is not True or not r['reviewer'].strip(),
        'jurisdiction':lambda r:not r['jurisdiction'].strip(),
        'section':lambda r:not r['evidence']['section'] and not r.get('section_note','').strip(),
        'duplicate question':lambda r:counts[r['question'].strip().casefold()]>1,
        'absence rationale':lambda r:not r['answerable'] and not r['missing_reason'].strip(),
        'facts':lambda r:r['answerable'] and len(r['reference_facts'])<(2 if r['category']=='synthesis' else 1),
        'quantity':lambda r:r['category']=='numeric' and not r['numbers'],
    }
    issues = {name:[r['id'] for r in cases if test(r)] for name,test in checks.items()}
    save(ROOT/'issues.json',issues,replace=True)
    print('Cases',len(cases),{name:len(ids) for name,ids in issues.items()})


def replace():
    require(not (ROOT/'seal.json').exists(),'sealed')
    request = read(ROOT/'replacement.json')
    slot = next(s for s in plan() if s['id']==request['id'])
    source = next(r for r in records() if r['chunk']==request['chunk'])
    sources = read(ROOT/'sources.json')
    require(source['language']==slot['source_language'] and
            all(e['chunk']!=source['chunk'] for e in sources.values()),'invalid source')
    path = ROOT/'review'/(slot['id']+'.json')
    old = read(path)
    save(ROOT/'previous'/slot['id']/(str(len(list((ROOT/'previous'/slot['id']).glob('*.json'))))+'.json'),old)
    sources[slot['id']] = source
    save(ROOT/'sources.json',sources,replace=True)
    save(path,dict(**slot,evidence=source,question='',reference_facts=[],numbers=[],jurisdiction='',
                   expected_citations=['E1'] if slot['answerable'] else [],verified=False,
                   missing_reason='',reviewer=''),replace=True)


if __name__=='__main__':
    cli(lambda: {'audit':audit,'replace':replace}[sys.argv[1]]())
