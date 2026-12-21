"""Read-only draft checks, editable review and explicit accepted-only export."""
from pathlib import Path
from datetime import datetime,timezone
import argparse, json, re, os, tempfile
from scripts import task5_pilot as p
from common import digest, read, require

from stage_base import BASE
DRAFT=BASE.parent/'batch3-v1'
REVIEW=BASE/'TASK5_DATASET_REVIEW.md'
PIN='aba0a940e089577e233915c736853c497d38501f2863e88a76004b646dec0bbc'
PARTS=('train','validation')
PAT=re.compile(r'^Decision: (pending|accept|revise|reject)$',re.M)
def drafts():
    require(digest(DRAFT/'dataset_manifest.json')==PIN,'draft manifest')
    m=read(DRAFT/'dataset_manifest.json')
    require(digest(p.TASK4/'frozen.json')==p.FROZEN==m['frozen_digest'] and
            digest(p.TASK4/'seal.json')==p.SEAL,'Task 4 seal')
    require(digest(p.HOME/'evidence.jsonl')==m['evidence_digest'],'evidence pool')
    pool={r['chunk']:r for r in p.rows(p.HOME/'evidence.jsonl')}
    frozen=read(p.TASK4/'frozen.json')['rows']
    require(len(frozen)==66,'benchmark size')
    excluded=set(read(p.HOME/'pool.json')['protected_families'])
    exact=set(); sim=p.Similarity()
    questions={p.normalized(r['question']) for r in frozen}
    for j,r in enumerate(frozen):
        t=r['evidence']['text']
        sim.add(j,p.shingles(t)); exact.add(p.normalized(t))
    ids=set(); out={}
    for part,count in zip(PARTS,(158,42)):
        file=DRAFT/(part+'.jsonl')
        require(digest(file)==m['hashes'][file.name],'immutable source')
        out[part]=list(p.rows(file))
        require(len(out[part])==count,'split count')
        for row in out[part]:
            meta=row['metadata']; key=meta['id']
            require(key not in ids and meta['review_status']=='draft' and meta['split']==part,'id/split')
            ids.add(key)
            blocks=meta['evidence']
            if isinstance(blocks,dict): blocks=[blocks]
            user=row['messages'][1]['content']
            q=p.normalized(user.split('\n')[0].removeprefix('Question: '))
            require(q not in questions,'question collision')
            questions.add(q)
            for b in blocks:
                r=pool[b['chunk']]; t=r['text']
                require(r['family']==b['family'] and r['family'] not in excluded and
                        p.split(r['family'])==part==r['split'] and p.normalized(t) not in exact
                        and next(sim.search(p.shingles(t)),None) is None,'isolation')
                require(r['spans']==b['spans'] and r['asset']==b['asset'] and
                        r['text_hash']==b['text_hash']==p.sha(t.encode()) and
                        f"[{b['id']}]\n{t}" in user,'evidence')
    require(ids==set(m['prior_reviews'])|set(m['new_reviews']),'manifest ids')
    return out

def render(data):
    lines=['# Task 5 — Human review of 200 drafts',
        'Edit only the decision line in each section. Replace `pending` with `accept`, `revise` or `reject` in lowercase. Save as UTF-8 Markdown. Only explicit accepts can be exported.',
        'Check clinical scope, translation, qualifiers, citations and whether every block leaves an abstention unanswered. AI checks are separate. Acceptance of a validation item keeps it in validation.',
        '## Contents','[Training](#training) · [Validation](#validation)']
    for part,title in zip(PARTS,('Training','Validation')):
        lines.append('## '+title)
        for n,row in enumerate(data[part],1):
            m=row['metadata']; msgs=row['messages']
            blocks=m['evidence']
            if isinstance(blocks,dict): blocks=[blocks]
            lines.extend([f"### {part} {n:03} · {m['question_language']} · {m['task_type']} · `{m['id']}`",
                'Decision: pending',
                '**Sources**\n'+'\n'.join(f"- [{b['id']}] `{b['source']}` · PDF p. {', '.join(map(str,b['pages']))}" for b in blocks),
                '**Question and original evidence**\n\n```text\n'+msgs[1]['content']+'\n```',
                '**Expected answer**\n\n```text\n'+msgs[2]['content']+'\n```'])
    return '\n\n'.join(lines)+'\n'

def select(data,document):
    choices=PAT.findall(document)
    require(len(choices)==200 and PAT.sub('Decision: pending',document)==render(data),
            'only edit the 200 decision lines')
    decisions=iter(choices)
    approved={part:[row for row in data[part] if next(decisions)=='accept'] for part in PARTS}
    require(all(approved.values()),'need explicit human accepts in both splits')
    return approved

AI=dict(reviewer='Codex',review_type='AI-assisted',human_approval=False,
        clinical_validation=False,experimental=True)
AI_FILE=BASE/'ai-decisions-v1.json'

def select_ai(data,document):
    choices=json.loads(document)
    require(set(choices)=={r['metadata']['id'] for rows in data.values() for r in rows},'AI coverage')
    accepted={part:[] for part in PARTS}
    for part,rows in data.items():
        for row in rows:
            item=choices[row['metadata']['id']]
            require(item['split']==part and item['decision'] in ('accept','exclude'),'AI decision')
            if item['decision']=='accept':
                require(item['reason'] is None,'unresolved concern')
                accepted[part].append(row)
            else:
                require(isinstance(item['reason'],str) and item['reason'].strip(),'missing exclusion reason')
    require(all(accepted.values()),'empty experimental split')
    return accepted

def freeze(data,dest,reviewer,ai=False):
    if ai:
        require(reviewer==AI['reviewer'],'AI reviewer must be Codex')
    snapshot='decisions.json' if ai else 'decisions.md'

    require(reviewer.strip() and not dest.exists(),'supply reviewer and unused export name')
    document=(AI_FILE if ai else REVIEW).read_text()
    accepted=(select_ai if ai else select)(data,document)
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        tmp=Path(tmp)
        (tmp/snapshot).write_text(document)
        for part in PARTS:
            p.write(tmp/(part+'.jsonl'),accepted[part])
        record=dict(draft_manifest=PIN,reviewer=reviewer,created=datetime.now(timezone.utc).isoformat(),
            accepted={k:[r['metadata']['id'] for r in v] for k,v in accepted.items()},
            sha256={f.name:digest(f) for f in sorted(tmp.iterdir())})
        if ai: record.update(AI)
        (tmp/'freeze.json').write_text(json.dumps(record,indent=2)+'\n')
        files=sorted(tmp.iterdir())
        (tmp/'SHA256SUMS').write_text(''.join(f'{digest(f)}  {f.name}\n' for f in files))
        verify(tmp,data)
        for file in tmp.iterdir(): file.chmod(0o400)
        tmp.rename(dest)
        dest.chmod(0o500)
    print(dest,digest(dest/'freeze.json'))

def verify(dest,data=None):
    ai=(dest/'decisions.json').exists()
    snapshot='decisions.json' if ai else 'decisions.md'
    names=(snapshot,'freeze.json','train.jsonl','validation.jsonl')
    require((dest/'SHA256SUMS').read_text()==''.join(f'{digest(dest/name)}  {name}\n' for name in names),
            'frozen file checksums')
    record=read(dest/'freeze.json')
    require(record['draft_manifest']==PIN and record['reviewer'].strip(),'review record')
    if ai:
        require(all(record.get(k) is v if isinstance(v,bool) else record.get(k)==v
                    for k,v in AI.items()),'AI review metadata')
    else:
        require(not (set(AI)-{'reviewer'}) & record.keys(),'unexpected AI flags')
    expected=(select_ai if ai else select)(data or drafts(),(dest/snapshot).read_text())
    for name in ('train.jsonl','validation.jsonl',snapshot):
        require(digest(dest/name)==record['sha256'][name],'frozen checksum')
    for part in PARTS:
        require(list(p.rows(dest/(part+'.jsonl')))==expected[part] and
            record['accepted'][part]==[x['metadata']['id'] for x in expected[part]],'approval mismatch')
    return expected

def location(name):
    require(re.fullmatch(r'frozen-[a-zA-Z0-9_-]+',name or ''),'use frozen-NAME')
    return BASE/name

if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['review','freeze','verify'])
    parser.add_argument('name',nargs='?')
    parser.add_argument('--reviewer',default='')
    parser.add_argument('--ai-experimental',action='store_true')
    args=parser.parse_args()
    require(not args.ai_experimental or args.mode=='freeze','AI flag only for freeze')
    if args.mode=='review':
        text=render(drafts())
        with REVIEW.open('x') as file:file.write(text)
    elif args.mode=='freeze':freeze(drafts(),location(args.name),args.reviewer,args.ai_experimental)
    else:print({k:len(v) for k,v in verify(location(args.name)).items()})
