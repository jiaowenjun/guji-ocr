"""Circled labels come from the scan: thin circles on the band axis, with paper outside and one glyph inside."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
from ocr_scan import _unit, detect_rings, load_ring_labels, ring_label, ring_label_vector
from scan_grid import scan_grid

PAPER, INK = 214, 40
# One band 120 wide and 1200 tall: a cell is 55 px and a label circle about 44 px in radius.
BAND, SIZE = (70, 50, 190, 1250), (260, 1300)


def page():
    image = Image.new('L', SIZE, PAPER)
    return image, ImageDraw.Draw(image)


def label(draw, cx, cy, radius=44):
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], outline=INK, width=2)
    draw.line([cx - 18, cy, cx + 18, cy], fill=INK, width=4)
    draw.line([cx, cy - 18, cx, cy + 18], fill=INK, width=4)


def scribble(draw, rows):
    """Dense strokes in both small columns: thin circles through them are well covered too."""
    for x in (100, 160):
        for k in range(rows):
            y = 75 + k * 50
            draw.line([x - 16, y - 16, x + 16, y + 16], fill=INK, width=3)
            draw.line([x - 16, y + 16, x + 16, y - 16], fill=INK, width=3)
            draw.rectangle([x - 16, y - 20, x + 16, y + 20], outline=INK, width=2)


def broken_label(draw, cx, cy, share, radius=44):
    """A ring whose stroke is broken in four places: the arcs together cover ``share`` of the circle."""
    box = [cx - radius, cy - radius, cx + radius, cy + radius]
    for k in range(4):
        draw.arc(box, k * 90, k * 90 + 90 * share, fill=INK, width=2)
    draw.line([cx - 18, cy, cx + 18, cy], fill=INK, width=4)
    draw.line([cx, cy - 18, cx, cy + 18], fill=INK, width=4)


class RingTests(unittest.TestCase):
    def test_label_centred_in_a_two_row_cell_is_found_with_its_row(self):
        image, draw = page()
        label(draw, 130, 150)                     # centre on the boundary of rows 1 and 2
        rings = detect_rings(np.asarray(image), [BAND])
        self.assertEqual(len(rings), 1)
        self.assertAlmostEqual(rings[0]['x'], 130, delta=3)
        self.assertAlmostEqual(rings[0]['y'], 150, delta=3)
        self.assertAlmostEqual(rings[0]['row'], 2, delta=.2)
        self.assertAlmostEqual(rings[0]['r'] / 55, .8, delta=.1)
        self.assertIsNone(rings[0]['label'])

    def test_stacked_labels_are_separate_and_come_top_down(self):
        image, draw = page()
        label(draw, 130, 100)
        label(draw, 130, 200)
        label(draw, 130, 600)
        rings = detect_rings(np.asarray(image), [BAND])
        self.assertEqual([round(ring['row']) for ring in rings], [1, 3, 11])

    def test_dense_text_is_not_a_label_however_well_a_circle_is_covered(self):
        image, draw = page()
        scribble(draw, 23)
        self.assertEqual(detect_rings(np.asarray(image), [BAND]), [])

    def test_ink_that_is_not_one_centred_glyph_inside_a_circle_is_not_a_label(self):
        # A circle around a centred cross, with more ink to one side: not one label glyph.
        for box in ([94, 120, 120, 180], [138, 135, 158, 165]):
            image, draw = page()
            label(draw, 130, 150)
            draw.rectangle(box, fill=INK)
            self.assertEqual(detect_rings(np.asarray(image), [BAND]), [], box)

    def test_a_dense_glyph_may_come_close_to_its_circle(self):
        image, draw = page()
        label(draw, 130, 150)
        draw.line([130 - 36, 150, 130 + 36, 150], fill=INK, width=4)       # 增 has strokes near the circle
        draw.rectangle([130 - 22, 150 - 30, 130 + 22, 150 + 32], outline=INK, width=3)
        self.assertEqual(len(detect_rings(np.asarray(image), [BAND])), 1)

    def test_past_the_inner_margin_the_glyph_itself_must_be_a_known_label(self):
        image, draw = page()
        label(draw, 130, 150)
        for x0, x1 in ((94, 120), (140, 166)):                             # ink fills both sides, up to the circle
            draw.rectangle([x0, 114, x1, 186], fill=INK)
        gray = np.asarray(image)
        self.assertEqual(detect_rings(gray, [BAND]), [])
        self.assertEqual(detect_rings(gray, [BAND], load_ring_labels()), [])   # this glyph is no known label
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ring-labels.json'
            encoded = ''.join(f'{int(round(v * 15 / 255)):x}' for v in
                              ring_label_vector(gray, {'x': 130, 'y': 150, 'r': 44}).ravel())
            path.write_text(json.dumps({'labels': [['增', encoded]]}, ensure_ascii=False), encoding='utf-8')
            found = detect_rings(gray, [BAND], load_ring_labels(path))
        self.assertEqual([(ring['label'], round(ring['row'])) for ring in found], [('增', 2)])

    def test_a_circle_on_the_frame_edge_is_not_a_label(self):
        image, draw = page()
        label(draw, 130, 1230)                    # row 23.6: its two-row cell would run past the frame
        self.assertEqual(detect_rings(np.asarray(image), [BAND]), [])

    def test_unread_or_unknown_labels_stay_none(self):
        image, draw = page()
        label(draw, 130, 150)
        gray = np.asarray(image)
        ring = detect_rings(gray, [BAND])[0]
        self.assertIsNone(ring_label(gray, ring, {'labels': ['增'], 'vectors': np.zeros((1, 256))}))
        vector = _unit(ring_label_vector(gray, ring))
        templates = {'labels': ['增', '九'], 'vectors': np.stack([np.roll(vector, 40), vector])}
        self.assertEqual(ring_label(gray, ring, templates), '九')
        self.assertIsNone(ring_label(gray, ring, load_ring_labels(Path('/nonexistent'))))

    def test_a_faint_ring_is_a_label_while_more_is_stroke_than_gap(self):
        # Printed thin and broken (康熙字典 @602 「十八」: ring coverage .77) is still a label; a
        # circle that is mostly gaps is not one.
        image, draw = page()
        broken_label(draw, 130, 150, .70)         # ring coverage .78
        rings = detect_rings(np.asarray(image), [BAND])
        self.assertEqual(len(rings), 1)
        self.assertAlmostEqual(rings[0]['x'], 130, delta=3)
        self.assertAlmostEqual(rings[0]['row'], 2, delta=.2)
        image, draw = page()
        broken_label(draw, 130, 150, .64)         # ring coverage .73
        self.assertEqual(detect_rings(np.asarray(image), [BAND]), [])

    def test_an_unread_label_reports_how_alike_every_known_label_is(self):
        image, draw = page()
        label(draw, 130, 150)
        gray = np.asarray(image)
        vector = _unit(ring_label_vector(gray, detect_rings(gray, [BAND])[0]))
        alike = {'labels': ['增', '九'], 'vectors': np.stack([np.roll(vector, 40), np.roll(vector, 80)])}
        unread = detect_rings(gray, [BAND], alike)[0]
        self.assertIsNone(unread['label'])
        self.assertEqual(unread['scores'], {'增': round(float(np.roll(vector, 40) @ vector), 3), '九': round(float(np.roll(vector, 80) @ vector), 3)})
        read = detect_rings(gray, [BAND], {**alike, 'labels': alike['labels'] + ['增'], 'vectors': np.vstack([alike['vectors'], vector])})[0]
        self.assertEqual(read['label'], '增')                     # the same glyph with a template of its own: read
        self.assertNotIn('scores', read)

    def test_an_oval_ring_is_sought_from_the_mean_of_its_points(self):
        # Grayscale pixels of @571: this ring is oval, and its strongest point lies a dozen pixels
        # off its centre, too far for the refinement. The mean of the points leads to the circle.
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0571-oval-ring.png'
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
        rings = detect_rings(gray, [(12.0, -574.5, 129.0, 798.8)])
        self.assertEqual([round(ring['row'], 1) for ring in rings], [14.1])

    def test_a_ring_resting_in_the_corner_of_the_page_rule_is_still_found(self):
        # Grayscale pixels of @625: its last label sits on the frame's corner. The coarse points of
        # the ring merge with the rules and their mean is pulled off the ring; the strongest point
        # still leads to the circle.
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0625-corner.png'
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
        rings = detect_rings(gray, [(20.0, -1170.5, 141.0, 258.9)])
        self.assertEqual([round(ring['row'], 1) for ring in rings], [20.9, 22.9])

    def test_templates_round_trip_through_the_file_and_the_cli_opt_in(self):
        image, draw = page()
        label(draw, 130, 150)
        gray = np.asarray(image)
        ring = detect_rings(gray, [BAND])[0]
        with tempfile.TemporaryDirectory() as temp:
            encoded = ''.join(f'{int(round(v * 15 / 255)):x}' for v in ring_label_vector(gray, ring).ravel())
            path = Path(temp) / 'ring-labels.json'
            path.write_text(json.dumps({'labels': [['增', encoded]]}, ensure_ascii=False), encoding='utf-8')
            self.assertEqual(ring_label(gray, ring, load_ring_labels(path)), '增')

            fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0578.jpg'
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 578, 'image': fixture.name}]}))
            plain = scan_grid({'page': 578}, manifest)
            self.assertNotIn('rings', plain)
            self.assertNotIn('rings', scan_grid({'page': 578, 'rings': False}, manifest))
            with_ring = scan_grid({'page': 578, 'rings': True}, manifest)
        # 十二 / 增 and 十五 / 增 sit above their headwords in the two bands with text; the sparse
        # rest of this page has no label.
        self.assertEqual([ring['band'] for ring in with_ring['rings']], [0, 0, 1, 1])
        self.assertEqual([round(ring['row']) for ring in with_ring['rings']], [12, 14, 1, 3])
        self.assertEqual({key: value for key, value in with_ring.items() if key != 'rings'}, plain)


if __name__ == '__main__':
    unittest.main()
