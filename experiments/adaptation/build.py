"""Private cumulative batch. Run from a fresh copy with repository on PYTHONPATH."""
from scripts import task5_pilot as p
from scripts.task5_pilot import read,rows,digest,require,normalized,sha,Counter
from pathlib import Path
from difflib import SequenceMatcher
import re,json,random,os
os.umask(0o077)
out=Path(__file__).resolve().parent
old=p.HOME/'batch2-v1'
parts=('train','validation')
manifest=read(old/'dataset_manifest.json')
info=read(p.HOME/'pool.json')
pool=list(rows(p.HOME/'evidence.jsonl'))
idx={r['chunk']:i for i,r in enumerate(pool)}
require(len(idx)==len(pool)==272 and digest(p.HOME/'evidence.jsonl')==info['evidence']==manifest['evidence_digest'],'pool')
require(all(digest(old/k)==v for k,v in manifest['hashes'].items()),'batch 2 changed')
require(digest(p.TASK4/'frozen.json')==p.FROZEN and digest(p.TASK4/'seal.json')==p.SEAL,'frozen')
frozen=read(p.TASK4/'frozen.json')['rows']
require(len(frozen)==66,'frozen size')
prior={part:list(rows(old/(part+'.jsonl'))) for part in parts}
fresh={part:[] for part in parts}
review={}
seed=4103
rng=random.Random(seed)
task=dict(F='factual',C='condition',S='synthesis',I='insufficient')
anchor=(out/'anchors.txt').read_text().splitlines()
lines=(out/'authored.txt').read_text().splitlines()
require(len(lines)==75 and len(anchor)==60,'authored coverage')
def block(i,k):
    return dict({f:pool[i][f] for f in ('asset','family','chunk','revision','text_hash','pages','spans','source')},id=f'E{k}')
def messages(lang,q,indices):
    system,user=p.prompt(dict(language=lang,question=q,evidence=pool[indices[0]])).split('\n',1)
    if len(indices)>1:
        labels=' or '.join(f'[E{k+1}]' for k in range(len(indices)))
        system=system.replace('cite [E1] after each supported claim',
            f'cite the supporting evidence ({labels}) after each claim')
        for k,i in enumerate(indices[1:],2):
            user+=f"\n\n[E{k}]\n"+pool[i]['text']
    return system,user
for n,line in enumerate(lines,1):
    head,*items=line.split('|')
    lang,kind,indices,q=head.split(' ',3)
    indices=list(map(int,indices.split(',')))
    rng.shuffle(indices)
    refs=[]; claims=[]; excerpts=[]
    if kind!='I':
        for item,phrase in zip(items,anchor[n-1].split('|'),strict=True):
            i,claim=item.split(' ',1)
            i=int(i)
            require(normalized(phrase) in normalized(pool[i]['text']),'review anchor')
            refs.append(i)
            claims.append(f"{claim} [E{indices.index(i)+1}].")
            excerpts.append(phrase)
    require(len(set(indices))==len(indices) and (kind!='S' or len(set(refs))>=2),'synthesis')
    r=pool[indices[0]]
    part=r['split']
    d=dict(question_language=lang,question=q,claims=claims,task=task[kind])
    row=p.example(d,r)
    system,user=messages(lang,q,indices)
    row['messages'][0]['content']=system
    row['messages'][1]['content']=user
    m=row['metadata']
    if len(indices)>1:
        m['evidence']=[dict(block(i,k),language=pool[i]['language']) for k,i in enumerate(indices,1)]
        langs=set(b['language'] for b in m['evidence'])
        m['evidence_language']=next(iter(langs)) if len(langs)==1 else 'mixed'
        m['provenance']['template']='Task4 runtime.prompt with numbered evidence blocks v1'
        m['id']=sha(user.encode())[:24]
    review[m['id']]=dict(line=n,blocks=indices,claim_sources=refs,anchors=excerpts,
        missing=items[0] if kind=='I' else None,ai_review='reviewed',human_review='pending')
    fresh[part].append(row)
for part in parts:
    rng.shuffle(fresh[part])
def blocks(m):
    e=m['evidence']
    return e if isinstance(e,list) else [e]
def indices(m):
    return [idx[b['chunk']] for b in blocks(m)]
def question(row):
    return row['messages'][1]['content'].split('\n[E1]\n',1)[0].removeprefix('Question: ')
def canonical(q):
    return ' '.join(re.findall(r'\w+',normalized(q)))
questions=[canonical(x['question']) for x in frozen]
ids=set(); answers=set(); used=set(); family={}; maxratio=0
def check(row,part):
    global maxratio
    m=row['metadata']
    key=m['id']
    js=indices(m)
    q=question(row)
    lang=m['question_language']
    answer=row['messages'][2]['content']
    require(set(row)=={'metadata','messages'} and [x['role'] for x in row['messages']]==['system','user','assistant'] and
        m['review_status']=='draft' and lang in ('fr','en','ar') and part==m['split'] and
        1<=len(js)<=3 and m['provenance']['archive_sha256']==p.R1,'schema')
    require(tuple(msg['content'] for msg in row['messages'][:2])==messages(lang,q,js),'prompt')
    require(key not in ids and canonical(q) not in questions,'duplicate')
    ids.add(key)
    for other in questions:
        ratio=SequenceMatcher(None,canonical(q),other).ratio()
        maxratio=max(maxratio,ratio)
        require(ratio<.82,'near question')
    questions.append(canonical(q))
    for k,(b,i) in enumerate(zip(blocks(m),js),1):
        r=pool[i]; h=r['family']
        expected=block(i,k)
        if len(js)>1: expected['language']=r['language']
        require(b==expected and r['text_hash']==sha(r['text'].encode()) and r['spans'] and
            set(r['pages'])=={s['physical_page'] for s in r['spans']} and
            all(s['char_start']<s['char_end'] and s['source_anchor'] and len(s['bbox'])==4 for s in r['spans']),'block')
        require(h not in info['protected_families'] and family.setdefault(h,part)==part==p.split(h)==r['split'],'family')
        used.add(i)
    languages={pool[i]['language'] for i in js}
    require(m['evidence_language']==(next(iter(languages)) if len(languages)==1 else 'mixed'),'source language')
    require(m['answerable']==(m['task_type']!='insufficient')==(answer!='ABSTAIN'),'abstain')
    refs=[]
    if answer!='ABSTAIN':
        require(normalized(answer) not in answers,'duplicate answer')
        answers.add(normalized(answer))
        pairs=re.findall(r'([^\[\]]+?) \[E([123])\]\.',answer)
        require(pairs and ' '.join(f'{s.strip()} [E{k}].' for s,k in pairs)==answer,'claim syntax')
        for s,k in pairs:
            require(int(k)<=len(js) and not re.search(r'\d',s),'claim label')
            refs.append(js[int(k)-1])
            require(bool(re.search('[ء-ي]',s))==(lang=='ar'),'answer script')
    require(bool(re.search('[ء-ي]',q))==(lang=='ar'),'question script')
    if key in review or key in manifest['new_reviews']:
        rec=review.get(key) or manifest['new_reviews'][key]
        require(all(normalized(a) in normalized(pool[i]['text']) for a,i in zip(rec['anchors'],refs,strict=True)), 'anchor check')
        require(refs==rec['claim_sources'] and js==rec['blocks'],'attribution')
        if m['task_type']=='synthesis':require(len(set(refs))>=2,'coverage')
    else:
        require(key in manifest['prior_reviews'] and js==[manifest['prior_reviews'][key]['pool_index']],'legacy')
for part in parts:
    for row in prior[part]+fresh[part]:check(row,part)
require(len(ids)==200 and len(review)==75,'coverage')
exact=set(); sim=p.Similarity()
for j,x in enumerate(frozen):
    t=x['evidence']['text'];exact.add(normalized(t));sim.add(j,p.shingles(t))
for i in sorted(used):
    t=pool[i]['text'];g=p.shingles(t)
    require(normalized(t) not in exact and next(sim.search(g),None) is None,'text overlap')
    exact.add(normalized(t));sim.add(100+i,g)
pending={pool[i]['chunk']:pool[i] for i in used}
with p.ZipFile(p.ZIP) as z:
    for line in z.open('core/chunks.jsonl'):
        c=json.loads(p.VECTOR.sub(b'"vector":null',line,count=1))
        r=pending.pop(c['chunk_id'],None)
        if r:require(c['decision']=='research' and all(c[k]==r[v] for k,v in [
            ('asset_sha256','asset'),('spans','spans'),('retrieval_text','text'),('physical_pages','pages'),
            ('language_tag','language'),('revision_key','revision'),('text_hash','text_hash')]),'source')
require(not pending,'missing source')
def stats(rr):
    mm=[x['metadata'] for x in rr]
    keys=[i for m in mm for i in indices(m)]
    return dict(n=len(rr),languages=Counter(m['question_language'] for m in mm),
        tasks=Counter(m['task_type'] for m in mm),widths=Counter(len(indices(m)) for m in mm),
        cross_any=sum(any(pool[i]['language']!=m['question_language'] for i in indices(m)) for m in mm),
        cross_all=sum(all(pool[i]['language']!=m['question_language'] for i in indices(m)) for m in mm),
        mixed=sum(m['evidence_language']=='mixed' for m in mm),
        distinct=len(set(keys)),families=len({pool[i]['family'] for i in keys}),
        blocks=len(keys),spans=sum(len(pool[i]['spans']) for i in keys),
        claims=sum(row['messages'][2]['content'].count('[E') for row in rr),
        abstain=Counter(m['question_language'] for m in mm if not m['answerable']))
def summary(groups):
    return {k:stats(v) for k,v in dict(groups,total=groups['train']+groups['validation']).items()}
cumulative={k:prior[k]+fresh[k] for k in parts}
counts=dict(new=summary(fresh),cumulative=summary(cumulative))
doc=['# Task 5 — Batch 3 private review','New drafts only. Check the source, every cited claim and its translation. For ABSTAIN, verify that the requested information is absent from all blocks. Human approval is pending.']
for part in parts:
    file=out/(part+'.jsonl')
    p.write(file,cumulative[part])
    require(list(rows(file))==cumulative[part] and file.read_bytes().startswith((old/file.name).read_bytes()),'round trip')
    doc.append('## '+part.title())
    for n,row in enumerate(fresh[part],1):
        m=row['metadata']
        doc.extend([f"### {part.upper()} {n:02} · {m['task_type']} · {m['question_language']} · `{m['id']}`",
                    '**Question** '+question(row)])
        for k,i in enumerate(indices(m),1):
            r=pool[i]
            doc.append(f"**[E{k}]** · {r['language']} · `{r['source']}` · PDF p. {', '.join(map(str,r['pages']))}\n\n```text\n{r['text']}\n```")
        doc.append('**Expected answer** '+row['messages'][2]['content'])
        missing=review[m['id']]['missing']
        if missing:doc.append('**Missing information** — '+missing)
        doc.append('**Human review** ☐ Accept   ☐ Revise   ☐ Reject')
(out/'TASK5_BATCH3_EXAMPLES.md').write_text('\n\n'.join(doc)+'\n')
remaining=Counter(r['split']+'_'+r['language'] for i,r in enumerate(pool) if i not in used)
previous={i for part in parts for row in prior[part] for i in indices(row['metadata'])}
current={i for v in review.values() for i in v['blocks']}
shortlist=manifest['shortlist_indices']
require(set(shortlist)<={i for v in review.values() for i in v['claim_sources']},'shortlist')
coverage=Counter()
for rec in review.values():
    pos={rec['blocks'].index(i)+1 for i in rec['claim_sources']}
    if len(rec['blocks'])>1:
        coverage['multi']+=1
        if not pos:coverage['insufficient']+=1
        elif len(pos)>1:coverage['combined']+=1
        else:
            coverage['distractor']+=1
            coverage['only_E'+str(next(iter(pos)))]+=1
payload=dict(version='batch3-v1',model=manifest['model'],author='Codex',status='draft',
    human_approved=0,prior_manifest_sha256=digest(old/'dataset_manifest.json'),
    prior_reviews={**manifest['prior_reviews'],**manifest['new_reviews']},new_reviews=review,statistics=counts,multi=coverage,
    remaining=remaining,used_shortlist=shortlist,first_use_indices=sorted(current-previous),shuffle_seed=seed,family_seed=p.SEED,
    evidence_digest=info['evidence'],frozen_digest=p.FROZEN,excluded_frozen=len(frozen),
    max_question_similarity=maxratio,hashes={f:digest(out/f) for f in [
    'train.jsonl','validation.jsonl','TASK5_BATCH3_EXAMPLES.md','authored.txt','anchors.txt','build.py']})
(out/'dataset_manifest.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
print(coverage,remaining,maxratio)
