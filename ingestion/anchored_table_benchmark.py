"""Read-only test of labelled recommendation rows on Phase A evidence."""
import argparse
import json
from collections import Counter
from pathlib import Path
from ingestion.extraction.anchored_tables import reconstruct_rows


def run(source, output):
    output.mkdir(parents=True,exist_ok=False)
    detail=[]
    seen=set()
    with source.open(encoding='utf-8') as stream, (output/'row_candidates.jsonl').open('x',encoding='utf-8') as out:
        for raw in stream:
            item=json.loads(raw)
            key=(item['asset_sha256'],item['physical_page'])
            if key in seen:
                raise ValueError(f'Duplicate source page: {key}')
            seen.add(key)
            result=reconstruct_rows(item['candidate'])
            rows=result['rows'] if result else []
            row={k:item[k] for k in ('asset_key','asset_sha256','physical_page','test_group')}
            row.update(rows=len(rows),labels=[r['row_label'] for r in rows],
                       assigned_characters=result['assigned_characters'] if result else 0,
                       rejected=len(result['rejected']) if result else 0,
                       header_pairs=len(result['header_pairs']) if result else 0)
            detail.append(row)
            out.write(json.dumps({**row,'result':result,'orientation_evidence':item['candidate']},ensure_ascii=False,allow_nan=False)+'\n')
    counts=Counter()
    for row in detail:
        counts[row['test_group']]+=row['rows']
    summary={'purpose':'Unverified row candidate coverage only; no accuracy or clinical approval',
             'pages':len(detail),'pages_with_rows':sum(r['rows']>0 for r in detail),
             'rows':sum(r['rows'] for r in detail),'rows_by_group':dict(counts),
             'assigned_characters':sum(r['assigned_characters'] for r in detail),
             'pages_detail':detail}
    (output/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    print(json.dumps({k:v for k,v in summary.items() if k!='pages_detail'},indent=2))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();run(a.source,a.output)
