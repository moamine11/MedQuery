"""Fetch only pinned Phi metadata and shards, without running any remote code."""
import os
import shutil
import requests
from common import ROOT, HERE, read, require, digest

SPEC = read(HERE/'configs/annotator.json')
PATH = ROOT/'annotator-model'


def stage():
    os.umask(0o077)
    require(not (ROOT/'checkpoint').exists() or not any((ROOT/'checkpoint').iterdir()),'candidate staged')
    PATH.mkdir(exist_ok=True)
    for name,f in SPEC['files'].items():
        p = PATH/name
        if not p.exists():
            require(shutil.disk_usage(PATH).free>f['bytes']+2**30,'space')
            tmp = PATH/(name+'.part')
            url = f"https://huggingface.co/{SPEC['id']}/resolve/{SPEC['revision']}/{name}"
            with requests.get(url,stream=True,timeout=180) as response:
                require(response.ok,'download status '+str(response.status_code))
                with tmp.open('wb') as out:
                    for chunk in response.iter_content(2**20):
                        out.write(chunk)
            require(tmp.stat().st_size==f['bytes'] and digest(tmp)==f['sha256'],'download integrity')
            tmp.replace(p)
        require(digest(p)==f['sha256'],'integrity')
    print('Verified checkpoint')


if __name__=='__main__':
    stage()
