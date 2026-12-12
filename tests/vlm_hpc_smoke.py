"""Real VLM adapter smoke, synthetic flowchart, no database writes."""
from pathlib import Path
import tempfile
import time
import pymupdf
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.engines import PageEngines


def main():
    profile=load_profile(Path('ingestion/extraction/profile_hpc_visual.json'))
    tools,versions=local_tools(profile)
    for key in ('paddle_gpu','surya_gpu','vlm_gpu'):
        assert tools[key+'_identity']==versions[key]['identity']
    print('PASS: All three service identities bound',flush=True)
    with tempfile.TemporaryDirectory(prefix='vlm-smoke-',dir=Path('data').resolve()) as d:
        path=Path(d)/'snapshot.pdf'
        with pymupdf.open() as doc:
            p=doc.new_page(width=600,height=500)
            for y,label in ((100,'Step A'),(270,'Step B')):
                p.draw_rect(pymupdf.Rect(170,y,430,y+70),color=(0,0,0),width=2)
                p.insert_text((220,y+45),label,fontsize=24)
            p.draw_line((300,170),(300,270),color=(0,0,0),width=3)
            p.draw_line((285,250),(300,270),color=(0,0,0),width=3)
            p.draw_line((315,250),(300,270),color=(0,0,0),width=3)
            doc.save(path)
        with pymupdf.open(path) as doc:
            engine=PageEngines(path,1,doc[0],profile,tools)
            start=time.monotonic()
            result=engine.extract('vlm_figure','en',[.2,.15,.8,.75])
            candidate=result['visual_candidate']
            print('Raw:',candidate['raw_output'],flush=True)
            print('Parse:',candidate['parse_status'],'Crop:',candidate['crop_pixels'],flush=True)
            assert candidate['model_identity']==tools['vlm_gpu_identity']
            assert not candidate['retrieval_eligible'] and candidate['status']=='needs_review'
            assert result['source_text']=='' and result['flowchart_edges']==[]
            assert candidate['parse_status']=='parsed',candidate['parse_status']
            data=candidate['parsed']
            labels={n['id']:n['text'] for n in data['nodes']}
            assert any('Step A' in labels[e['source']] and 'Step B' in labels[e['target']] for e in data['edges']),data
            print(f'PASS: Visual graph candidate and review barrier ({time.monotonic()-start:.2f}s)',flush=True)
    print('PASS: Three-service VLM smoke',flush=True)

if __name__=='__main__':
    main()
