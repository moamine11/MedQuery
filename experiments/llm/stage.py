"""Network-only staging. No questions, passages, or generations sent to the Hub."""
import shutil
import sys
from common import ROOT, MODELS, cli, digest, require

STORE = ROOT/'checkpoint'


def verify_metadata(path,spec):
    for name,sha in spec['metadata_sha256'].items():
        require(digest(path/name)==sha,'metadata')


def verify(path,spec):
    for name,size in spec['weights'].items():
        f = path/name
        require(f.stat().st_size==size and digest(f)==spec['sha256'][name],'checkpoint')


def stage(key, weights=False):
    from huggingface_hub import snapshot_download
    spec = MODELS[key]
    files = list(spec['metadata_sha256'])
    base = ROOT/'templates'
    if weights:
        from benchmark import frozen
        frozen()
        base = STORE
        base.mkdir(exist_ok=True)
        require(all(p.name==key for p in base.iterdir()),'one checkpoint')
        missing = sum(size for n,size in spec['weights'].items() if not (base/key/n).exists())
        require(shutil.disk_usage(ROOT).free>missing+2**30,'space')
        files += list(spec['weights'])
    snapshot_download(spec['id'],revision=spec['revision'],allow_patterns=files,
                      local_dir=base/key,max_workers=1)
    verify_metadata(base/key,spec)
    if weights:
        verify(base/key,spec)


if __name__=='__main__':
    cli(lambda: stage(sys.argv[2],{'templates':False,'weights':True}[sys.argv[1]]))
