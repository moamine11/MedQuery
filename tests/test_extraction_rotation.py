import unittest
import pymupdf
from ingestion.extraction.rotation import orientation_evidence, rotate_box


class RotationEvidenceTests(unittest.TestCase):
    def page(self, doc, rotate, metadata=0):
        page=doc.new_page(width=500,height=500)
        for y in (120,150,180,210):
            page.insert_text((250,y), 'Clinical source text, 12 mg and 0.5 mL', fontsize=8, rotate=rotate)
        page.set_rotation(metadata)
        return page

    def test_cardinal_and_metadata(self):
        for text_rotation, metadata, expected in [(90,0,90),(270,0,270),(180,0,180),(90,90,None),(0,90,270)]:
            with self.subTest(text_rotation=text_rotation,metadata=metadata), pymupdf.open() as doc:
                page=self.page(doc,text_rotation,metadata)
                got=orientation_evidence(page)
                if expected is None:
                    self.assertIsNone(got)
                    continue
                diag=got['diagnostics']
                self.assertEqual(diag['clockwise_correction'],expected)
                self.assertFalse(diag['retrieval_eligible'])
                self.assertFalse(diag['cell_relationships_verified'])
                self.assertIn('12 mg and 0.5 mL',got['source_text'])
                self.assertEqual(got['tables'],[])
                for line in diag['line_evidence']:
                    inverse=rotate_box(line['corrected_bbox'],(-expected)%360)
                    for x,y in zip(inverse,line['bbox']): self.assertAlmostEqual(x,y)
                self.assertEqual(page.rotation,metadata)

    def test_upright_and_empty_abstain(self):
        with pymupdf.open() as doc:
            self.assertIsNone(orientation_evidence(doc.new_page()))
            self.assertIsNone(orientation_evidence(self.page(doc,0)))

    def test_mixed_abstains(self):
        with pymupdf.open() as doc:
            page=self.page(doc,90)
            for y in (300,320,340,360):
                page.insert_text((20,y),'Clinical source text, 12 mg and 0.5 mL',fontsize=8)
            self.assertIsNone(orientation_evidence(page))


if __name__=='__main__': unittest.main()
