"""Recompute after blind scoring. Run from the comparison directory with Python 3.11."""
import sys,os,math,re,json,subprocess
from pathlib import Path
from statistics import mean,median
os.umask(0o077)
from stage_base import BASE
if not __debug__ or not re.fullmatch(r'run-[A-Za-z0-9_-]+',sys.argv[1]):
    raise ValueError('normal Python and a run name required')
here=BASE/sys.argv[1]/'comparison'
os.chdir(here)
repo=Path(__file__).resolve().parents[2]
from compare import reference,selected,summary
from evaluate import RUBRIC,judgments,automated
from common import read,save,digest,SETTINGS
from run import directory
from runtime import prompt
import hashlib
subprocess.run(['sha256sum','-c','--quiet','blind.sha256'],check=True)
get=lambda name:read(Path(name))
blind=get('blinded_ai.json')
assert blind['human_validation'] is False and blind['packet_sha256']==digest(Path('review.json'))
packet=blind['grades']
original=get('original.json')
for p,o in zip(packet,original,strict=True):
 assert all(p[k]==v for k,v in o.items() if k not in ('scores','critical','notes','reviewer'))
 assert p['reviewer']=='Codex' and p['human_validation'] is False
keys=get('private_keys.json')
grades=judgments(keys,packet)
tests,base,meta=reference()
path,rec=selected(here.parent)
manifest=get('manifest.json')
runtime_file=repo/"experiments/llm/runtime.py"
assert runtime_file.read_bytes()==subprocess.check_output(["git","-C",str(repo),"show",meta["git"]+":experiments/llm/runtime.py"])
assert meta['run_id']==manifest['base_id']=='56304fb6e4f166cf-test-qwen'
assert manifest['seal']==meta['seal'] and manifest['settings']==SETTINGS and manifest['selected']==rec['best']
assert len(tests)==60 and len(grades)==120 and path.name==f"epoch-{rec['best']['epoch']}"
models=['base','adapted']
results={}; items=[]; records=[]
for c in tests:
 i=c['id']
 assert c['split']=='test' and digest(directory('qwen','test')/(i+'.json'))==manifest['base_hashes'][i]
 results[i]={'base':base[i],'adapted':get(i+'.json')}
 assert results[i]['adapted']['input_tokens']==base[i]['input_tokens']
 for m in models:
  assert results[i][m]['id']==i
  items.append((c,m,results[i][m]))
assert summary(items)==get('automatic.json')
byid={c['id']:c for c in tests}
codes={}
for p in packet:
 i,m=keys[p['code']]
 codes[i,m]=p['code']
 assert p['response']==results[i][m].get('output','') and all(p[k]==byid[i][k] for k in ['question','evidence','language','jurisdiction','reference_facts','numbers','missing_reason','expected_citations'])
def shape(text):
 # Conservative observable format. Terminal labels and labels at sentence boundaries.
 return bool(re.search(r'\[E1\][.!?؟。]?\s*$',text)) and not re.search(r'<[^>]+>|ABSTAIN|\[(?!E1\])',text) and all('[E1]' in part for part in re.split(r'(?<!\d)[.!?؟。]\s+(?!\[E1\])|\n+',text) if re.search(r'\w',part.replace('[E1]','')))
for c in tests:
 i=c['id']
 row=dict(id=i,language=c['language'],answerable=c['answerable'],category=c['category'],cross=c['source_language']!=c['language'],prompt_sha256=hashlib.sha256(prompt(c).encode()).hexdigest())
 for m in models:
  v=results[i][m];g=grades[i,m];a=automated(c,v);t=v.get('output','').strip()
  a['format_pass']=bool(a['success'] and (a['citation_exact'] and shape(t) if c['answerable'] else t=='ABSTAIN'))
  nums=[g[k] for k in RUBRIC if g[k]!='NA']
  row[m]=dict(code=codes[i,m],auto=a,grades=g,strict=a['format_pass'] and min(nums)==2 and not g['critical'],score=sum(nums)/(2*len(nums)))
 row['delta_pp']=100*(row['adapted']['score']-row['base']['score'])
 records.append(row)
def metrics(rows):
 out=dict(n=len(rows),auto={},semantic={},resources={})
 def paired(vals,lower=False):
  a,b=zip(*vals)
  diff=[(y-x)*(-1 if lower else 1) for x,y in vals]
  return dict(n=len(vals),base=100*mean(a),adapted=100*mean(b),delta_pp=100*mean(y-x for x,y in vals),improved=sum(d>0 for d in diff),unchanged=diff.count(0),regressed=sum(d<0 for d in diff))
 for group,ks in [('auto',list(rows[0]['base']['auto'])),('semantic',RUBRIC+['critical','strict','score'])]:
  for k in ks:
   def val(z):
    if k in ('strict','score'):return z[k]
    if group=='auto':return z['auto'][k]
    v=z['grades'][k]
    return v if k=='critical' or v=='NA' else v/2
   pairs=[[val(r[m]) for m in models] for r in rows]
   pairs=[p for p in pairs if all(x not in (None,'NA') for x in p)]
   if not pairs: continue
   data=paired(pairs,k in ('critical','false_abstain','bad_label'))
   if k!='score':
    for m,x in zip(models,zip(*pairs)):data[m+'_full']=x.count(1)
    data['full_delta_pp']=100*(data['adapted_full']-data['base_full'])/data['n']
   out[group][k]=data
 for m in models:
  ok=[results[r['id']][m] for r in rows if r[m]['auto']['success']]
  times=sorted(v['seconds'] for v in ok)
  if ok:
   out['resources'][m]=dict(n=len(ok),**{k:mean(v[k] for v in ok) for k in ('output_tokens','input_tokens','seconds','ttft','tokens_s')},median_s=median(times),p95_s=times[math.ceil(.95*len(times))-1],peak_GiB=max(v['peak_bytes'] for v in ok)/2**30,reserved_GiB=max(v['reserved_bytes'] for v in ok)/2**30)
 return out
groups={}
for l in ('all','fr','ar','en'):
 subset=[r for r in records if l in ('all',r['language'])]
 for typ,ans in [('',None),('_answerable',True),('_insufficient',False)]:
  groups[l+typ]=metrics([r for r in subset if ans is None or r['answerable']==ans])
groups['cross']=metrics([r for r in records if r['cross']])
report=dict(runtime_sha256=digest(runtime_file),baseline_git=meta['git'],baseline_gpu=meta['gpu'],metric_units='Scores and rates in percent. Delta is adapted minus base in percentage points. Full is count at maximum or true. Lower is better for critical, bad_label and false_abstain.',evaluator='Codex',review_type='AI-assisted',human_validation=False,seal=meta['seal'],base=meta['run_id'],adapter=rec['best'],blind_sha256=digest(Path('blinded_ai.json')),settings=SETTINGS,groups=groups,cases=records)
output=Path('comparison_metrics.json')
if output.exists():
    assert read(output)==report,'existing metrics differ'
else:
    save(output,report)
print('Verified pairs:',len(records))
