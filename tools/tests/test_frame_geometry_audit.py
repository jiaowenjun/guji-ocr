"""Geometry evidence must follow coarse ink's inner edge and exclude the spine."""
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'dataset'))
from audit_frame_geometry import locate, cross_sections


class IndependentFrameAuditTests(unittest.TestCase):
    def image(self, mirror=False):
        im=Image.new('L',(1000,1500),220);p=ImageDraw.Draw(im)
        p.rectangle((0,0,8,1499),fill=20)  # Scanner edge, not a body frame.
        p.rectangle((20,144,932,155),fill=35)
        p.rectangle((20,1344,932,1355),fill=35)
        p.rectangle((921,144,932,1355),fill=35)
        p.rectangle((59,165,60,1340),fill=40)  # Fish-tail separator.
        p.line((60,166,906,166),fill=55,width=2)  # Fine inner frame.
        p.line((60,1332,906,1332),fill=55,width=2)
        p.line((906,166,906,1332),fill=55,width=2)
        for x in range(160,900,105):p.line((x,166,x,1332),fill=55,width=2)
        # Fish-tail ornament and title block outside the body.
        p.polygon([(10,440),(58,470),(10,500)],fill=30)
        arr=np.asarray(im)
        return arr[:,::-1].copy() if mirror else arr

    def test_inner_coarse_corners_and_separator_both_sides(self):
        expected=np.array([[60.5,155.5],[920.5,155.5],[920.5,1343.5],[60.5,1343.5]])
        for mirror in (False,True):
            with self.subTest(mirror=mirror):
                result=locate(self.image(mirror))
                q=expected.copy()
                if mirror:
                    q[:,0]=999-q[:,0];q=q[[1,0,3,2]]
                np.testing.assert_allclose(result['body_quad'],q,atol=1)
                self.assertEqual(result['spine_side'],'right' if mirror else 'left')
                self.assertLess(max(result['corner_threshold_spread_px']),.1)

    def test_blank_page_is_not_a_valid_frame(self):
        with self.assertRaisesRegex(ValueError,'horizontal'):
            locate(np.full((1500,1000),220,dtype=np.uint8))

    def test_half_pixel_edges_are_body_facing(self):
        g=np.full((80,100),220,dtype=np.uint8);g[20:30,:]=30
        for direction,expected in ((1,29.5),(-1,19.5)):
            points,quality=cross_sections(g,'horizontal',[0,25],(10,90),direction,120)
            self.assertEqual(quality['support'],1)
            self.assertTrue(all(p[1]==expected for p in points))


if __name__=='__main__':unittest.main()
