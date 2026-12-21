"""Use frozen Task 4 test cases only after validation-only selection."""
import sys
from statistics import mean
from common import SETTINGS, read, save, require, digest
from benchmark import frozen
from run import completed, directory
from evaluate import automated, blind, judgments, RUBRIC
from approve import verify, location, p
from stage_base import BASE, SPEC

def reference():
    rows,seal=frozen()
    require(seal==p.FROZEN and len(rows)==66,'benchmark seal')
    meta,=completed(rows,seal,'test',['qwen'])
    tests=[x for x in rows if x['split']=='test']
    require(len(tests)==60,'test split')
    results={}
    for case in tests:
        key=case['id']
        item=read(directory('qwen','test')/(key+'.json'))
        require(item['id']==key and item['run_id']==meta['run_id'] and item['status']=='ok','base result')
        results[key]=item
    return tests,results,meta

def summary(items):
    report={}
    for variant in ('base','adapted'):
        report[variant]={}
        for lang in ('all','ar','fr','en'):
            scores=[automated(c,x) for c,k,x in items if k==variant and lang in ('all',c['language'])]
            report[variant][lang]={}
            for name in scores[0]:
                vals=[s[name] for s in scores if s[name] is not None]
                report[variant][lang][name]=dict(count=len(vals),positive=sum(vals))
    return report

def selected(folder):
    rec=read(folder/'selected.json')
    src=location(rec['freeze'])
    verify(src)
    require(digest(src/'freeze.json')==rec['freeze_hash'] and rec['settings']['revision']==SPEC['revision'],'freeze')
    history=read(folder/'metrics.json')
    best=rec['best']
    require(len(history)==rec['settings']['epochs'] and
            best==min(history,key=lambda x:x['validation_loss']),'selection')
    path=folder/('epoch-'+str(best['epoch']))
    require(digest(path/'adapter_config.json')==best['config'] and
            digest(path/'adapter_model.safetensors')==best['adapter'],'adapter hash')
    return path,rec

def compare(folder):
    from tune import load_base
    from tokens import get_tokenizer
    from peft import PeftModel
    from runtime import infer
    path,rec=selected(folder)
    tests,base,meta=reference()
    dest=folder/'comparison'
    provenance=dict(base_id=meta['run_id'],seal=meta['seal'],settings=SETTINGS,
        selected=rec['best'],base_hashes={r['id']:digest(directory('qwen','test')/(r['id']+'.json')) for r in tests})
    if (dest/'manifest.json').exists():
        require(read(dest/'manifest.json')==provenance,'resume mismatch')
    else:save(dest/'manifest.json',provenance)
    model=None
    items=[]
    for case in tests:
        key=case['id']
        file=dest/(key+'.json')
        if not file.exists():
            if model is None:
                tok=get_tokenizer()
                model=PeftModel.from_pretrained(load_base(),path,local_files_only=True,is_trainable=False).eval()
            save(file,dict(id=key,**infer(model,tok,case)))
        result=read(file)
        require(result['id']==key,'case')
        items.extend([(case,'base',base[key]),(case,'adapted',result)])
    save(dest/'automatic.json',summary(items),replace=True)
    if not (dest/'review.json').exists():
        keys,packet=blind(items)
        save(dest/'private_keys.json',keys,replace=True)
        save(dest/'original.json',packet,replace=True)
        save(dest/'review.json',packet)
    print(dest)

def grade(dest):
    packet=read(dest/'review.json')
    original=read(dest/'original.json')
    fields={'scores','reviewer','notes','critical'}
    fixed=lambda x:{k:v for k,v in x.items() if k not in fields}
    require(len(packet)==len(original)==120 and list(map(fixed,packet))==list(map(fixed,original)),'packet edited')
    ratings=judgments(read(dest/'private_keys.json'),packet)
    tests,_,_=reference()
    report={}
    for key in RUBRIC+['critical']:
        pairs=[(ratings[r['id'],'base'][key],ratings[r['id'],'adapted'][key]) for r in tests]
        vals=[(a,b) for a,b in pairs if a!='NA' and b!='NA']
        if vals:
            report[key]=dict(n=len(vals),base=mean(a for a,b in vals),adapted=mean(b for a,b in vals),
                             delta=mean(b-a for a,b in vals))
    save(dest/'human.json',report,replace=True)
    print(report)

if __name__=='__main__':
    from tune import run_dir
    folder=run_dir(sys.argv[2])
    if sys.argv[1]=='compare': compare(folder)
    elif sys.argv[1]=='grade': grade(folder/'comparison')
