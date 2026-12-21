"""Create a separate blinded score file without loading any mapping."""
from pathlib import Path
import json,hashlib,os
os.umask(0o077)
import re,sys
from stage_base import BASE
if not __debug__ or not re.fullmatch(r'run-[A-Za-z0-9_-]+',sys.argv[1]):
    raise ValueError('normal Python and a run name required')
root=BASE/sys.argv[1]/'comparison'
def sha(name):return hashlib.sha256((root/name).read_bytes()).hexdigest()
assert sha('review.json')==sha('original.json')
packet=json.loads((root/'review.json').read_text())
rubric='correctness faithfulness citation_support completeness language numerical abstention'.split()
notes={}
for line in (root/'ratings.txt').read_text().splitlines():
 n,rating,note=line.split(' ',2)
 assert int(n) not in notes
 notes[int(n)]=(rating,note)
assert len(notes)==len(packet)==120
for i,p in enumerate(packet,1):
 assert p['code']==f'B{i:03}' and p['critical'] is None
 rating,note=notes[i]
 critical=rating.endswith('!')
 rating=rating.rstrip('!')
 assert len(rating)==7
 scores={k:('NA' if x=='-' else int(x)) for k,x in zip(rubric,rating)}
 for k,v in scores.items():
  assert (v=='NA' if (k=='numerical' and not p['numbers']) or (k=='citation_support' and not p['expected_citations']) else v in (0,1,2)),(i,k,v)
 p.update(scores=scores,reviewer='Codex',critical=critical,notes=note,locator='E1',human_validation=False,review_type='AI-assisted')
result=dict(evaluator='Codex',review_type='AI-assisted',human_validation=False,packet_sha256=sha('review.json'),ratings_sha256=sha('ratings.txt'),grades=packet)
with (root/'seal_ai.py').open('xb') as copy:
    copy.write(Path(__file__).read_bytes())
with (root/'blinded_ai.json').open('x') as f:json.dump(result,f,indent=2,ensure_ascii=False)
with (root/'blind.sha256').open('x') as f:
 for name in ['blinded_ai.json','ratings.txt','review.json','original.json','seal_ai.py']:
  f.write(sha(name)+'  '+name+'\n')
for name in ('ratings.txt','blinded_ai.json','blind.sha256'): (root/name).chmod(0o400)
print('Sealed',len(packet),sha('blinded_ai.json'))
