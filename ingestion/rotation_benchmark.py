"""Read-only orientation benchmark against hash-pinned original PDFs."""
import argparse
import hashlib
import json
from pathlib import Path
from collections import Counter

import pymupdf
from ingestion.extraction.rotation import orientation_evidence


def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for part in iter(lambda:stream.read(1024*1024),b''):
            h.update(part)
    return h.hexdigest()


def run(benchmark, raw_root, output):
    manifest=json.loads(benchmark.read_text())
    root=raw_root.resolve(strict=True)
    output.mkdir(parents=True,exist_ok=False)
    summary=[]
    with (output/'orientation_candidates.jsonl').open('x',encoding='utf-8') as stream:
        for item in manifest['samples']:
            source=(root/item['source_path']).resolve(strict=True)
            if not source.is_relative_to(root) or digest(source)!=item['asset_sha256']:
                raise ValueError(f"Source path/hash mismatch: {item['source_path']}")
            number=item['physical_page']
            with pymupdf.open(source) as doc:
                if not doc.is_pdf or doc.needs_pass or not 1<=number<=len(doc):
                    raise ValueError(f'Invalid physical page: {number}')
                candidate=orientation_evidence(doc[number-1])
            diag=candidate['diagnostics'] if candidate else {}
            row={k:item[k] for k in ('asset_key','asset_sha256','physical_page','test_group')}
            row.update(clockwise_correction=diag.get('clockwise_correction'),
                       aligned_characters=diag.get('aligned_characters',0),
                       dominant_fraction=diag.get('dominant_fraction'),
                       baseline_normalized_characters=item['baseline']['normalized_characters'])
            summary.append(row)
            stream.write(json.dumps({**row,'candidate':candidate},ensure_ascii=False,allow_nan=False)+'\n')
    result={'purpose':'Orientation candidate coverage only; no accuracy or clinical approval',
            'pages':len(summary),'candidates':sum(r['clockwise_correction'] is not None for r in summary),
            'candidates_by_group':dict(Counter(r['test_group'] for r in summary if r['clockwise_correction'] is not None)),
            'pages_detail':summary}
    (output/'summary.json').write_text(json.dumps(result,indent=2,allow_nan=False))
    print(json.dumps({k:v for k,v in result.items() if k!='pages_detail'},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('benchmark','raw-root','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args()
    run(args.benchmark,args.raw_root,args.output)
