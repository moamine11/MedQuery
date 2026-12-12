import json
from pathlib import Path
import socketserver
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pymupdf
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.engines import PageEngines
from ingestion.extraction.gpu_ocr import Handler
from ingestion.extraction.vlm_gpu import VLMService, evidence, parse_output
from ingestion.extraction.visual_routing import attach_visual_candidates

DATA = {'text_lines':['Step A','Step B'],'nodes':[{'id':'a','text':'Step A'},{'id':'b','text':'Step B'}],
        'edges':[{'source':'a','target':'b','label':''}],'uncertainties':[]}
RAW = json.dumps(DATA)

class VLMTests(unittest.TestCase):
    def test_schema_and_truncation(self):
        self.assertEqual(parse_output(RAW),(DATA,'parsed'))
        self.assertEqual(parse_output(RAW,True),(None,'truncated'))
        bad={**DATA,'edges':[{'source':'a','target':'z','label':''}]}
        self.assertEqual(parse_output(json.dumps(bad))[1],'invalid_json_or_schema')
        self.assertIsNone(parse_output('not json')[0])
        bad={**DATA,'nodes':[DATA['nodes'][0]]*2}
        self.assertIsNone(parse_output(json.dumps(bad))[0])

    def test_evidence_isolated(self):
        value=evidence(RAW,False,[10,20,90,180],100,200,'id','figure',(80,160))
        self.assertEqual(value['source_text'],'')
        self.assertEqual(value['flowchart_edges'],[])
        self.assertEqual(value['visual_candidate']['bbox'],[.1,.1,.9,.9])
        self.assertFalse(value['visual_candidate']['retrieval_eligible'])
        self.assertEqual(value['visual_candidate']['status'],'needs_review')
        self.assertEqual(value['visual_candidate']['parsed'],DATA)

    def test_dispatch_and_restricted_source(self):
        with tempfile.TemporaryDirectory() as d, patch('ingestion.extraction.vlm_gpu.describe_model',return_value={'fake':True}):
            root=Path(d)/'data'; root.mkdir()
            path=root/'snapshot.pdf'
            with pymupdf.open() as doc:
                doc.new_page(width=100,height=200)
                doc.save(path)
            service=VLMService(root,root)
            req={'op':'visual','identity':service.identity,'kind':'figure','path':str(path),'physical_page':1,
                 'dpi':144,'max_pixels':1000000,'region':[.1,.1,.9,.9]}
            with patch.object(service,'infer',return_value=(RAW,False)) as infer:
                self.assertEqual(service.dispatch(req)['visual_candidate']['bbox'],[.1,.1,.9,.9])
                self.assertEqual(infer.call_args.args[0].size,(160,320))
                for override in ({'identity':'wrong'},{'path':str(root)},{'region':[0,0,2,1]}):
                    with self.assertRaises(ValueError):
                        service.dispatch({**req,**override})
                self.assertEqual(infer.call_count,1)

    def test_required_service(self):
        with patch.dict('os.environ',{'MEDQUERY_VLM_SOCKET':''}):
            with self.assertRaisesRegex(ValueError,'VLM profile requires'):
                local_tools({**load_profile(),'vlm_required':True})

    def test_adapter_transport(self):
        with tempfile.TemporaryDirectory() as d:
            endpoint=str(Path(d)/'vlm.sock')
            with socketserver.UnixStreamServer(endpoint,Handler) as server:
                server.service=SimpleNamespace(dispatch=lambda req:req)
                t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
                try:
                    engine=PageEngines(Path('snapshot.pdf'),2,None,load_profile(),{'vlm_gpu':endpoint,'vlm_gpu_identity':'id'})
                    req=engine.extract('vlm_figure','fr',[.1,.1,.9,.9])
                    self.assertEqual((req['op'],req['kind'],req['identity']),('visual','figure','id'))
                    self.assertEqual(req['physical_page'],2)
                finally:
                    server.shutdown(); t.join()

    def test_routing_budget_and_no_promotion(self):
        def figure():
            return {'bbox':[.1,.1,.9,.9],'extent_uncertain':False,'status':'needs_review','edges':[],'diagnostics':[]}
        figures=[figure(),figure(),figure()]; candidates={}; issues=[]
        def attempt(name,lang,box,key):
            candidates[key]=evidence(RAW,False,[10,10,90,90],100,100,'id','figure',(80,80))
            return candidates[key]
        attach_visual_candidates(figures,[],'native',[],candidates,issues,load_profile(),attempt,'en')
        self.assertEqual(len(candidates),2)
        self.assertEqual(figures[2]['diagnostics'][0]['code'],'vlm_region_budget_deferred')
        self.assertTrue(all(f['status']=='needs_review' and not f['edges'] for f in figures))
        candidates.clear()
        attach_visual_candidates([],[],'native',[{'text':'normal'}],candidates,issues,load_profile(),attempt,'en')
        self.assertFalse(candidates)

    def test_failure_retained(self):
        issues=[]
        attach_visual_candidates([],[],'low_detail',[],{},issues,load_profile(),lambda *a,**k:None,'en')
        self.assertEqual(issues[0]['code'],'vlm_region_failed')
        self.assertEqual(issues[0]['severity'],'review')

    def test_page_record_retains_candidate_without_text_promotion(self):
        from ingestion.extraction.page import process_page
        from experiments.extraction.engines import result, word
        with pymupdf.open() as doc:
            page=doc.new_page()
            page.insert_text((70,100),'Synthetic native paragraph')
            native=result([[word('Synthetic native paragraph',[.1,.1,.8,.14])]])
            fig={'key':'X:1:figure:1','kind':'figure','bbox':[.1,.2,.8,.7],
                 'search_bbox':[.1,.2,.8,.7],'extent_uncertain':False,'status':'needs_review',
                 'relationship_status':'unverified','labels':[],'edges':[],'diagnostics':[]}
            def adapter(name,lang,region):
                if name=='vlm_figure':
                    return evidence(RAW,False,[10,20,80,70],100,100,'id','figure',(70,50))
                return native
            engine=SimpleNamespace(page=page,profile=load_profile(),tools={'vlm_gpu':'fake'},extract=adapter)
            with patch('ingestion.extraction.page.choose_page',return_value='native'), patch('ingestion.extraction.page.build_figures',return_value=[fig]):
                record=process_page(engine,{'asset_key':'X','asset_sha256':'a'*64,'physical_page':1,'language':'en'})
            self.assertEqual(record['figures'][0]['vlm_candidate_keys'],['vlm_figure_1'])
            self.assertEqual(record['candidates']['vlm_figure_1']['visual_candidate']['parsed'],DATA)
            self.assertNotIn('Step A',record['source_text'])
            self.assertEqual(record['status'],'needs_review')
            self.assertEqual(record['figures'][0]['edges'],[])
