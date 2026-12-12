"""Compare existing OCR evidence on the pharmaceutical development sample."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
from ingestion.extraction.cell_evidence import compare_grid, valid


def run(benchmark, archives, output):
    spec = json.loads(benchmark.read_text(encoding='utf-8'))
    expected = {(s['asset_sha256'],s['physical_page']):s for s in spec['samples']
                if s['test_group']=='pharmaceutical_ocr_table'}
    digests = {r['filename']:r['sha256'] for r in spec['baseline_archives']}
    seen = set(); result = []; totals = Counter(); by_engine = Counter()
    for path in archives:
        with path.open('rb') as f:
            digest = hashlib.file_digest(f,'sha256').hexdigest()
        if digest != digests.get(path.name):
            raise ValueError(f'Archive does not match frozen benchmark: {path}')
        with ZipFile(path) as archive, archive.open('extract/pages.jsonl') as stream:
            for raw in stream:
                p = json.loads(raw)
                key = (p['asset_sha256'],p['physical_page'])
                if key not in expected: continue
                if key in seen or p['asset_key'] != expected[key]['asset_key'] or p['source_path'] != expected[key]['source_path']:
                    raise ValueError(f'Duplicate or mismatched page: {key}')
                seen.add(key)
                tables=[]; counts=Counter()
                for t in p['tables']:
                    for grid in t['grid']['candidates']:
                        if grid['engine']!='docling' or not valid(grid['bbox']): continue
                        compare=compare_grid(grid,p['candidates'])
                        for c in compare['cells']:
                            counts[c['comparison_status']]+=1
                            for name, ev in c['engine_evidence'].items():
                                by_engine[f'{name}:{ev["status"]}']+=1
                        tables.append({'table_key':t['key'],'grid_bbox':grid['bbox'],
                            'row_count':grid.get('row_count'),'col_count':grid.get('col_count'),**compare})
                totals.update(counts)
                result.append({'asset_sha256':key[0],'physical_page':key[1],'asset_key':p['asset_key'],
                    'source_path':p['source_path'],'counts':dict(counts),'tables':tables})
    if seen!=set(expected): raise ValueError(f'Missing benchmark pages: {set(expected)-seen}')
    output.mkdir(parents=True,exist_ok=False)
    with (output/'cell_candidates.jsonl').open('x',encoding='utf-8') as stream:
        for item in result: stream.write(json.dumps(item,ensure_ascii=False,allow_nan=False)+'\n')
    summary={'purpose':'Geometry and exact-text agreement only; no ground truth or clinical approval',
        'pages':len(result),'cells':sum(totals.values()),'counts':dict(totals),'per_engine':dict(by_engine),
        'per_page':[{k:v for k,v in item.items() if k!='tables'} for item in result]}
    (output/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(summary,indent=2,ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--benchmark',type=Path,required=True)
    parser.add_argument('--archive',type=Path,action='append',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();run(args.benchmark,args.archive,args.output)
