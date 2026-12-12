"""One real GPU adapter smoke; synthetic content only, no database writes."""
from pathlib import Path
import tempfile
import time

import pymupdf
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.engines import PageEngines
from ingestion.extraction.layout import valid_box


def main():
    profile = load_profile(Path('ingestion/extraction/profile_hpc_hybrid.json'))
    tools, versions = local_tools(profile)
    assert tools['surya_gpu_identity'] == versions['surya_gpu']['identity']
    print('PASS: Both service identities bound', flush=True)
    with tempfile.TemporaryDirectory(prefix='surya-smoke-', dir=Path('data').resolve()) as d:
        path = Path(d)/'snapshot.pdf'
        with pymupdf.open() as doc:
            p = doc.new_page(width=600,height=800)
            p.insert_text((70,80),'Synthetic integration test: 5 mg',fontsize=18)
            for y in (200,240,280,320):
                p.draw_line((100,y),(500,y),color=(0,0,0))
            for x in (100,300,500):
                p.draw_line((x,200),(x,320),color=(0,0,0))
            for y, a,b in ((225,'Label','Value'),(265,'Alpha','5 mg'),(305,'Beta','10 mg')):
                p.insert_text((120,y),a,fontsize=15)
                p.insert_text((320,y),b,fontsize=15)
            doc.save(path)
        with pymupdf.open(path) as doc:
            engine = PageEngines(path,1,doc[0],profile,tools)
            start=time.monotonic()
            ocr=engine.extract('surya','en')
            print('OCR:',ocr['source_text'],flush=True)
            assert ocr['diagnostics']['model_identity']==tools['surya_gpu_identity']
            assert '5 mg' in ocr['source_text'] and ocr['lines']
            assert all(valid_box(w['bbox']) for line in ocr['lines'] for w in line)
            print(f'PASS: Surya OCR ({time.monotonic()-start:.2f}s)',flush=True)
            start=time.monotonic()
            result=engine.extract('surya_tables','en',[.15,.24,.85,.41])
            grid=result['table_candidate']
            assert result['diagnostics']['model_identity']==tools['surya_gpu_identity']
            assert grid['cells'] and not grid['retrieval_eligible']
            assert grid['relationship_status']=='unverified'
            for cell in grid['cells']:
                b=cell['bbox']; c=grid['bbox']
                assert valid_box(b) and c[0]<=b[0]<b[2]<=c[2] and c[1]<=b[1]<b[3]<=c[3]
            print('Crop:',grid['crop_pixels'],'Raster:',grid['raster_size'],flush=True)
            print('Cells:',len(grid['cells']),'Rows:',len(grid['rows']),'Cols:',len(grid['cols']),flush=True)
            print(f'PASS: Surya table mapping ({time.monotonic()-start:.2f}s)',flush=True)
    print('PASS: Surya GPU integration smoke',flush=True)

if __name__=='__main__':
    main()
