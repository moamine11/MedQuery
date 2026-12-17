"""One offline checkpoint per process, one resumable run per split and model."""
import contextlib
import fcntl
import subprocess
import sys
from common import HERE, ROOT, MODELS, SETTINGS, R1, cli, digest, read, require, save
from benchmark import frozen
from runtime import encode, infer, load, tokenizer
from stage import STORE, verify, verify_metadata


def preflight(rows):
    for key in MODELS:
        verify_metadata(ROOT/'templates'/key,MODELS[key])
        tok = tokenizer(ROOT/'templates'/key)
        lengths = [len(encode(tok,r)) for r in rows]
        print(key,len(rows),'max tokens',max(lengths),'over limit',sum(n>SETTINGS['max_input'] for n in lengths))
        require(max(lengths)<=SETTINGS['max_input'],'overlength')


def git(*args):
    return subprocess.check_output(['git','-C',str(HERE),*args],text=True).strip()


def metadata(key,split,seal):
    import torch
    import importlib.metadata as packages
    lock = HERE/'configs/environment.lock'
    for row in lock.read_text().splitlines():
        name,version = row.split('==')
        require(packages.version(name)==version,'environment')
    require(not git('status','--porcelain','--','.'),'dirty code')
    return dict(run_id=f'{seal[:16]}-{split}-{key}',git=git('rev-parse','HEAD'),corpus=R1,
                seal=seal,model=MODELS[key],settings=SETTINGS,environment=digest(lock),
                gpu=torch.cuda.get_device_name(),cuda=torch.version.cuda,
                gpu_bytes=torch.cuda.get_device_properties(0).total_memory,split=split)


def directory(key,split):
    return ROOT/'runs'/split/key


def completed(rows,seal,split):
    manifests = []
    for k in MODELS:
        d = directory(k,split)
        meta = read(d/'manifest.json')
        require(meta['seal']==seal and meta['model']==MODELS[k] and meta['settings']==SETTINGS
                and meta['split']==split,'manifest mismatch')
        require(all((d/(r['id']+'.json')).is_file() for r in rows if r['split']==split),'incomplete')
        manifests.append(meta)
    require(len({(m['git'],m['environment']) for m in manifests})==1,'mixed runs')
    return manifests


def checkpointed(d,meta,rows,generate):
    manifest = d/'manifest.json'
    if manifest.exists():
        require(read(manifest)==meta,'resume mismatch')
    else:
        save(manifest,meta)
    for case in rows:
        path = d/(case['id']+'.json')
        if path.exists():
            require(read(path)['run_id']==meta['run_id'],'different run')
            continue
        try:
            result = generate(case)
        except Exception as exc:
            result = dict(status='failure',error=type(exc).__name__)
        save(path,dict(run_id=meta['run_id'],id=case['id'],**result))
        if result['status']=='failure':
            # Stop on a possibly unhealthy CUDA context. Resume with a fresh process.
            raise RuntimeError('generation failed')


def accept_pilot(rows,seal):
    manifests = completed(rows,seal,'pilot')
    for k in MODELS:
        for r in rows:
            if r['split']=='pilot':
                require(read(directory(k,'pilot')/(r['id']+'.json'))['status']=='ok','pilot failed')
    save(ROOT/'pilot-accepted.json',manifests)


def execute(key,split):
    rows,seal = frozen()
    require(split in ('pilot','test'),'split')
    if split=='test':
        require(read(ROOT/'pilot-accepted.json')==completed(rows,seal,'pilot'),'pilot gate')
    meta = metadata(key,split,seal)
    for k in MODELS:
        m = directory(k,split)/'manifest.json'
        if m.exists():
            require(read(m)['git']==meta['git'],'mixed commits')
    path = STORE/key
    verify_metadata(path,MODELS[key])
    verify(path,MODELS[key])
    tok = tokenizer(path)
    model = load(path,MODELS[key])
    cases = [r for r in rows if r['split']==split]
    checkpointed(directory(key,split),meta,cases,lambda r:infer(model,tok,r))


def main():
    with (ROOT/'run.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1]=='check':
            preflight([read(p) for p in sorted((ROOT/'review').glob('*.json'))])
        elif sys.argv[1]=='accept-pilot':
            accept_pilot(*frozen())
        else:
            with (ROOT/'runtime.log').open('a') as log, contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
                execute(sys.argv[2],sys.argv[1])
            print('Run complete')


if __name__=='__main__':
    cli(main)
