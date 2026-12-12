import unittest
from ingestion.extraction.anchored_tables import reconstruct_rows


def evidence(items):
    return {'diagnostics':{'corrected_size_pt':[600,600], 'line_evidence':[
        {'text':text,'aligned_with_dominant':True,
         'corrected_bbox':[x/600,y/600,x1/600,(y+9)/600],
         'bbox':[x/600,y/600,x1/600,(y+9)/600]} for text,x,y,x1 in items]}}


class AnchoredTableTests(unittest.TestCase):
    def fixture(self):
        return [('Intervention',40,50,100),('Recommendation',240,50,350),
                ('Unlabelled prefix',240,63,380),
                ('I-A. Intervention X',40,80,150),('Recommendation X',240,80,400),
                ('Detail',240,92,360),('I-B. Intervention Y',40,110,150),
                ('Recommendation Y',240,110,400),('Abbreviations:',40,140,120)]

    def test_rows_preserve_source_and_prefix(self):
        result=reconstruct_rows(evidence(self.fixture()))
        self.assertEqual([r['row_label'] for r in result['rows']],['I-A','I-B'])
        self.assertEqual(result['rows'][0]['right_line_ids'],[4,5])
        self.assertEqual(result['unassigned_line_ids'],[0,1,2,8])
        self.assertFalse(result['retrieval_eligible'])
        self.assertTrue(all(not r['retrieval_eligible'] for r in result['rows']))

    def test_cross_column_abstains(self):
        items=self.fixture();items[5]=('Ambiguous crossing',200,92,360)
        result=reconstruct_rows(evidence(items))
        self.assertEqual([r['row_label'] for r in result['rows']],['I-B'])
        self.assertIn(5,result['unassigned_line_ids'])
        self.assertEqual(len(result['rejected']),1)

    def test_no_terminal_boundary_abstains(self):
        result=reconstruct_rows(evidence(self.fixture()[:-1]))
        self.assertEqual(result['rows'],[])
        self.assertEqual(result['rejected'][0]['reason'],'missing_explicit_end')

    def test_no_header_abstains(self):
        result=reconstruct_rows(evidence(self.fixture()[2:]))
        self.assertEqual(result['rows'],[])
        self.assertIsNone(reconstruct_rows(None))

if __name__=='__main__':
    unittest.main()
