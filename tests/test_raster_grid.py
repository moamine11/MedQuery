import unittest
import cv2
import numpy as np
from ingestion.extraction.raster_grid import grid, NLME_COLUMNS

class RasterGridTests(unittest.TestCase):
    def setUp(self):
        cv2.setNumThreads(1)
    def test_blank_abstains(self):
        self.assertEqual(grid(np.full((1000,800,3),255,np.uint8))['status'],'abstained')
    def test_ruled_grid_preserves_geometry(self):
        h,w=1000,800
        rgb=np.full((h,w,3),255,np.uint8)
        xs=[round(x*w) for x in NLME_COLUMNS]
        ys=list(range(60,941,80))
        for y in ys:cv2.line(rgb,(xs[0],y),(xs[-1],y),(0,0,0),2)
        for x in xs:cv2.line(rgb,(x,ys[0]),(x,ys[-1]),(0,0,0),2)
        result=grid(rgb)
        self.assertEqual(result['status'],'unverified_grid_candidate')
        self.assertEqual(len(result['rows']),len(ys)-1)
        self.assertEqual(len(result['column_boundaries']),6)
        for row in result['rows']:
            for cell in row['cells']:
                self.assertEqual(cell['relationship_status'],'unverified')
                self.assertFalse(cell['retrieval_eligible'])
                self.assertEqual(len(cell['source_polygon']),4)
    def test_missing_column_abstains(self):
        h,w=1000,800
        rgb=np.full((h,w,3),255,np.uint8)
        xs=[round(x*w) for x in NLME_COLUMNS]
        ys=list(range(60,941,80))
        for y in ys:cv2.line(rgb,(xs[0],y),(xs[-1],y),(0,0,0),2)
        for x in xs[:3]+xs[4:]:cv2.line(rgb,(x,ys[0]),(x,ys[-1]),(0,0,0),2)
        self.assertEqual(grid(rgb)['status'],'abstained')

if __name__=='__main__':unittest.main()
