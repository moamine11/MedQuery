import json
from pathlib import Path
import socketserver
import tempfile
import threading
import types
import unittest
from unittest.mock import patch, Mock

import pymupdf

from ingestion.extraction.gpu_ocr import PaddleService, Handler, call, normalize_output
from ingestion.extraction.config import load_profile, local_tools
from ingestion.extraction.engines import PageEngines
from ingestion.extraction.page import select_candidate
from ingestion.extraction.quality import assess_block


class GPUServiceTests(unittest.TestCase):
    def test_line_geometry_and_confidence(self):
        output = normalize_output({'rec_texts': ['Text 5 mg'], 'rec_polys': [[[10,20],[90,20],[90,40],[10,40]]],
                                   'rec_scores': [.92]}, 100, 200)
        self.assertEqual(output['lines'][0][0]['bbox'], [.1,.1,.9,.2])
        self.assertEqual(output['diagnostics']['ocr_mean_line_confidence'], .92)
        with self.assertRaises(ValueError):
            normalize_output({'rec_texts':['x'], 'rec_polys':[], 'rec_scores':[.5]}, 100, 100)

    def test_persistent_model_and_verified_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'snapshot.pdf'
            with pymupdf.open() as pdf:
                pdf.new_page(width=200, height=200)
                pdf.save(path)
            with patch('ingestion.extraction.gpu_ocr.describe_models', return_value={'test': True}):
                service = PaddleService(root, root)
            fake = Mock()
            fake.predict.return_value = [{'rec_texts':['text'], 'rec_polys': [[[1,1],[50,1],[50,20],[1,20]]], 'rec_scores':[.9]}]
            factory = Mock(return_value=fake)
            with patch.dict('sys.modules', {'paddleocr':types.SimpleNamespace(PaddleOCR=factory)}):
                request = {'op':'ocr','identity':service.identity,'path':str(path),'physical_page':1,
                           'dpi':144,'max_pixels':1000000,'language':'fr'}
                service.dispatch(request)
                service.dispatch({**request,'language':'es'})
                self.assertEqual(factory.call_count,1)
                self.assertEqual(fake.predict.call_count,2)
                service.dispatch({**request,'language':'ar'})
                self.assertEqual(factory.call_count,2)
                with self.assertRaises(ValueError):
                    service.dispatch({**request,'identity':'wrong'})
                with self.assertRaises(ValueError):
                    service.dispatch({**request,'physical_page':2})
                other = root / 'other.pdf'
                other.write_bytes(path.read_bytes())
                with self.assertRaises(ValueError):
                    service.dispatch({**request,'path':str(other)})

    def test_private_socket_transport_and_page_adapter(self):
        with tempfile.TemporaryDirectory() as directory:
            endpoint = str(Path(directory) / 'ocr.sock')
            fake = Mock()
            fake.dispatch.side_effect = lambda req: {'received':req}
            with socketserver.UnixStreamServer(endpoint, Handler) as server:
                server.service = fake
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    engine = PageEngines(Path('snapshot.pdf'), 2, None, load_profile(),
                                         {'paddle_gpu':endpoint,'paddle_gpu_identity':'identity'})
                    result = engine.extract('paddle','en')
                    self.assertEqual(result['received']['physical_page'],2)
                    self.assertEqual(result['received']['identity'],'identity')
                finally:
                    server.shutdown()
                    thread.join()

    def test_gpu_required_fails_closed_at_start(self):
        with patch.dict('os.environ', {'MEDQUERY_GPU_OCR_SOCKET':''}):
            with self.assertRaisesRegex(ValueError,'GPU OCR profile requires'):
                local_tools({**load_profile(),'gpu_ocr_required':True})

    def test_gpu_selection_preserves_critical_review(self):
        raw = normalize_output({'rec_texts':['5 mg'], 'rec_polys':[[[10,20],[90,20],[90,40],[10,40]]],
                                'rec_scores':[.99]},100,200)
        profile=load_profile()
        self.assertEqual(select_candidate({'paddle':raw},'weak_native',{'language':'en'},profile),'paddle')
        block={'text':'5 mg','bbox':[.1,.1,.9,.2],'kind':'paragraph','lines':[{'vertical':False}]}
        assess_block(block, alternatives={}, arabic=False, ambiguous=False,page_ocr=True,
                     confidence=99,structures=[],profile=profile)
        self.assertEqual(block['status'],'needs_review')


if __name__ == '__main__':
    unittest.main()
