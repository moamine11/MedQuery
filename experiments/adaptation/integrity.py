"""Check the shard headers and project inputs without materializing model tensors."""
import json, struct, importlib.metadata as packages
from collections import Counter
from common import require,digest,read,save
from stage_base import SPEC,BASE,MODEL,verify_metadata
from approve import DRAFT,PIN
from stage import verify
import sys

def headers():
    index=read(MODEL/'model.safetensors.index.json')
    seen={}; dtypes=Counter(); total=0
    for name,size in SPEC['weights'].items():
        path=MODEL/name
        require(path.stat().st_size==size,'shard size')
        with path.open('rb') as f:
            length=struct.unpack('<Q',f.read(8))[0]
            require(0<length<100_000_000,'header size')
            header=json.loads(f.read(length))
        header.pop('__metadata__',None)
        cursor=0
        for key,field in sorted(header.items(),key=lambda kv:kv[1]['data_offsets']):
            require(key not in seen,'repeated tensor')
            seen[key]=name
            start,end=field['data_offsets']
            require(cursor==start<=end,'noncontiguous tensor')
            cursor=end
            dtypes[field['dtype']]+=1
        require(cursor+8+length==size,'payload size')
        total+=cursor
    require(seen==index['weight_map'] and total==index['metadata']['total_size'],'index mismatch')
    return dict(tensors=len(seen),types=dtypes,weight_bytes=sum(SPEC['weights'].values()))

if __name__=='__main__':
    verify_metadata(MODEL,SPEC)
    if '--headers-only' not in sys.argv:verify(MODEL,SPEC)
    require(digest(DRAFT/'dataset_manifest.json')==PIN,'manifest')
    for name,h in read(DRAFT/'dataset_manifest.json')['hashes'].items():
        require(digest(DRAFT/name)==h,'batch3 file '+name)
    info=dict(model=SPEC['id'],revision=SPEC['revision'],sha256=SPEC['sha256'],**headers(),
        environment={n:packages.version(n) for n in ('torch','transformers','accelerate','peft','safetensors','huggingface-hub')})
    if not (BASE/'integrity.json').exists(): save(BASE/'integrity.json',info)
    print(info['tensors'],info['types'],info['weight_bytes'],info['environment'])
