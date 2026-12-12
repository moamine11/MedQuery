import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import socketserver
import threading

import pymupdf
from ingestion.extraction.surya_gpu import crop_pixels, map_bbox, table_output, ocr_output, SuryaService
from ingestion.extraction.gpu_ocr import Handler
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.engines import PageEngines
from ingestion.extraction.page import process_page
from ingestion.extraction.quality import assess_block


class Box(SimpleNamespace):
    def model_dump(self, **kwargs):
        return vars(self).copy()


class SuryaTests(unittest.TestCase):
    def test_crop_and_table_coordinates(self):
        crop = crop_pixels([.2,.25,.8,.75], 1000,800)
        self.assertEqual(crop,[200,200,800,600])
        cell = Box(bbox=[60,40,300,200], cell_id=0, row_id=0, col_id=0, colspan=1,
                   rowspan=1, polygon=[[60,40],[300,40],[300,200],[60,200]])
        grid = table_output(SimpleNamespace(cells=[cell], unmerged_cells=[cell], rows=[], cols=[]),crop,1000,800)
        self.assertEqual(grid['cells'][0]['bbox'],[.26,.3,.5,.5])
        self.assertEqual(grid['cells'][0]['crop_bbox'],[60,40,300,200])
        self.assertFalse(grid['retrieval_eligible'])
        self.assertEqual(grid['relationship_status'],'unverified')
        with self.assertRaises(ValueError):
            map_bbox([0,0,700,400],crop,1000,800)
        with self.assertRaises(ValueError):
            crop_pixels([0,0,2,1],100,100)

    def test_ocr_and_critical_review(self):
        raw = ocr_output(SimpleNamespace(text_lines=[Box(text='5 mg',bbox=[10,20,90,40],confidence=.99)]),100,200)
        self.assertEqual(raw['lines'][0][0]['bbox'],[.1,.1,.9,.2])
        block = {'bbox':[.1,.1,.9,.2],'text':'5 mg','lines':[{'vertical':False}], 'kind':'paragraph'}
        assess_block(block,alternatives={},arabic=False,ambiguous=False,page_ocr=True,confidence=99,
                     structures=[],profile=load_profile())
        self.assertEqual(block['status'],'needs_review')

    def test_required_service_fails_closed(self):
        with patch.dict('os.environ',{'MEDQUERY_SURYA_SOCKET':''}):
            with self.assertRaisesRegex(ValueError,'Surya profile requires'):
                local_tools({**load_profile(),'surya_required':True})

    def test_adapter_transport(self):
        with tempfile.TemporaryDirectory() as d:
            endpoint = str(Path(d)/'surya.sock')
            fake = SimpleNamespace(dispatch=lambda req: req)
            with socketserver.UnixStreamServer(endpoint,Handler) as server:
                server.service = fake
                thread = threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    engine = PageEngines(Path('snapshot.pdf'),2,None,load_profile(),
                                         {'surya_gpu':endpoint,'surya_gpu_identity':'identity'})
                    self.assertEqual(engine.extract('surya','fr')['op'],'ocr')
                    request = engine.extract('surya_tables','fr',[.1,.2,.7,.8])
                    self.assertEqual(request['region'],[.1,.2,.7,.8])
                    self.assertEqual(request['identity'],'identity')
                finally:
                    server.shutdown()
                    thread.join()

    def test_identity_rejected_before_inference(self):
        with tempfile.TemporaryDirectory() as d, patch('ingestion.extraction.surya_gpu.describe_models',return_value={'fake':True}):
            service = SuryaService(Path(d),Path(d))
            with self.assertRaises(ValueError):
                service.dispatch({'op':'ocr','identity':'wrong'})

    def test_selective_fallback_keeps_critical_review(self):
        from experiments.extraction.engines import result, word
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((70,100),'Test')
            calls=[]
            def adapter(name,lang,region):
                calls.append(name)
                if name == 'surya':
                    return ocr_output(SimpleNamespace(text_lines=[Box(text='5 mg',bbox=[10,20,90,40],confidence=.99)]),100,200)
                return result([])
            engine = SimpleNamespace(page=page,profile=load_profile(),tools={'surya_gpu':'fake','paddle_gpu':'fake'},extract=adapter)
            with patch('ingestion.extraction.page.choose_page',return_value='weak_native'):
                record=process_page(engine,{'asset_key':'X','asset_sha256':'a'*64,'physical_page':1,'language':'en'})
            self.assertIn('surya',calls)
            self.assertEqual(record['selected_candidate'],'surya')
            self.assertTrue(all(b['status']=='needs_review' for b in record['blocks']))

    def test_table_candidate_does_not_clear_review(self):
        from experiments.extraction.engines import result, word
        with pymupdf.open() as pdf:
            page=pdf.new_page()
            page.insert_text((70,100),'Table 1: synthetic label 5 mg')
            native=result([[word('Table 1: synthetic label 5 mg',[.1,.1,.8,.14])]])
            def adapter(name,lang,region):
                if name=='surya_tables':
                    grid={'bbox':region,'cells':[{'cell_id':0,'bbox':region}],
                          'relationship_status':'unverified','retrieval_eligible':False}
                    return {'table_candidate':grid,'diagnostics':{'model_identity':'test'}}
                return native
            engine=SimpleNamespace(page=page,profile=load_profile(),tools={'surya_gpu':'fake'},extract=adapter)
            with patch('ingestion.extraction.page.choose_page',return_value='native'), patch(
                    'ingestion.extraction.page.build_tables',return_value=[{
                        'key':'X:1:table:1','kind':'table','bbox':[.1,.1,.8,.3], 'search_bbox':[.1,.1,.8,.7],
                        'extent_uncertain':True,'status':'needs_review','relationship_status':'unverified',
                        'grid':{'candidates':[]},'footnote_candidates':[],'diagnostics':[]} ]):
                record=process_page(engine,{'asset_key':'X','asset_sha256':'a'*64,'physical_page':1,'language':'en'})
            table=record['tables'][0]
            self.assertTrue(table['extent_uncertain'])
            self.assertEqual(table['status'],'needs_review')
            self.assertFalse(table['grid']['candidates'][0]['retrieval_eligible'])
            self.assertEqual(record['status'],'needs_review')


if __name__=='__main__':
    unittest.main()
