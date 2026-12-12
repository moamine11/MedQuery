import unittest
from ingestion.extraction.cell_evidence import compare_grid


def grid():
    return {'bbox':[0,0,1,1],'cells':[{'cell_key':'0:0','text':'25MG','bbox':[0,0,.5,.5]},
                                     {'cell_key':'0:1','text':'TABLET','bbox':[.5,0,1,.5]}]}


def engine(text,bbox):
    return {'lines':[[{'text':text,'bbox':bbox}]]}


class CellEvidenceTests(unittest.TestCase):
    def test_two_agree_but_never_approve(self):
        c=compare_grid(grid(),{e:engine('25MG',[.1,.1,.2,.2]) for e in ('tesseract','paddle')})['cells'][0]
        self.assertEqual(c['comparison_status'],'two_pixel_engines_agree')
        self.assertFalse(c['retrieval_eligible'])
        self.assertEqual(c['relationship_status'],'unverified')
    def test_strength_disagreement(self):
        c=compare_grid(grid(),{'tesseract':engine('250MG',[.1,.1,.2,.2])})['cells'][0]
        self.assertEqual(c['comparison_status'],'pixel_conflict_or_ambiguity')
    def test_cross_boundary_abstains(self):
        r=compare_grid(grid(),{'tesseract':engine('25MG',[.4,.1,.6,.2])})
        self.assertEqual(r['cells'][0]['engine_evidence']['tesseract']['status'],'ambiguous_geometry')
        self.assertEqual(len(r['unassigned_words']['tesseract']),1)
    def test_native_only_not_pixel_agreement(self):
        c=compare_grid(grid(),{'native':engine('25MG',[.1,.1,.2,.2])})['cells'][0]
        self.assertEqual(c['comparison_status'],'no_pixel_evidence')
    def test_one_agrees_other_disagrees(self):
        c=compare_grid(grid(),{'tesseract':engine('25MG',[.1,.1,.2,.2]),'paddle':engine('25mG',[.1,.1,.2,.2])})['cells'][0]
        self.assertEqual(c['comparison_status'],'pixel_conflict_or_ambiguity')
