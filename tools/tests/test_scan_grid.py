"""Grid preview uses scan evidence without producing or writing text proposals."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
from scan_grid import scan_grid
from ocr_scan import (_scan_centered_rows, detect_blank_cells, detect_grid, exclude_sparse_spine_crops, protected_rows,
                      select_body_grid, segmentation, slanted_body_candidates,
                      slanted_horizontal_border, slanted_right_body_boundary)


class ScanGridTests(unittest.TestCase):
    def test_p1435_recovers_faded_body_rule_after_all_ordinary_fits_fail(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1435.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # The thin rule near x=1055 has less than 80% corridor support. Both
        # measured right frames are outside the fishtail and cannot be used.
        with patch('ocr_scan._faint_rule_center', return_value=None):
            with self.assertRaisesRegex(ValueError, 'No scan frame/grid evidence'):
                detect_grid(dark)
        detected = detect_grid(dark)
        self.assertEqual(detected['block'][0], 96)
        self.assertAlmostEqual(detected['block'][2], 1055, delta=2)
        self.assertLess(detected['block'][2], detected['fishtail_x'] - 12)
        self.assertEqual(detected['lines_evidence'], '11/17')
        self.assertAlmostEqual(detected['pitch'], 58.8, delta=.3)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1435, 'image': fixture.name}]}))
            result = scan_grid({'page': 1435, 'frame': 'rules'}, manifest)
        self.assertTrue(result['ok'])
        self.assertEqual(result['frame']['provider'], 'rules')
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1048, delta=2)
        self.assertAlmostEqual(result['bands'][-1][0], 108, delta=2)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 125)
        blanks = {(c['band'], c['col'], c['row']) for c in result['blank_cells']}
        self.assertIn((1, 1, 9), blanks)
        self.assertIn((7, 0, 11), blanks)
        self.assertNotIn((0, 0, 0), blanks)

    def test_faint_rule_recovery_requires_a_sustained_narrow_path(self):
        box = (96, 130, 1116, 1540)
        fit = {'lines': [61], 'pitch': 59}
        for variant in ('faded', 'disconnected', 'alternating', 'missing-quarter', 'distant'):
            with self.subTest(variant=variant):
                dark = np.zeros((1660, 1130))
                for y in range(332, 1328):
                    # Uneven fading leaves an 87 px intact section, unlike
                    # dense text strokes repeated on every 59 px text row.
                    keep = (y - 332) % 100 < (87 if y < 830 else 65)
                    if variant == 'disconnected':
                        keep = (y - 332) % 59 < 48
                    if not keep or (variant == 'missing-quarter' and y >= 1079):
                        continue
                    x = round(1056 - 3 * (y - 332) / 995)
                    if variant == 'alternating':
                        x = 1050 + (y // 8 % 2) * 10
                    if variant == 'distant':
                        x -= 150
                    dark[y, x] = 1
                candidates = slanted_body_candidates(dark, box, fit, faint=True)
                if variant == 'faded':
                    self.assertEqual(len(candidates), 1)
                    self.assertAlmostEqual(candidates[0][2], 1055, delta=2)
                    self.assertEqual(slanted_body_candidates(dark, box, fit), [])
                    self.assertEqual(slanted_body_candidates(
                        dark, (1, 130, 1116, 1540), fit, faint=True), [])
                    self.assertEqual(slanted_body_candidates(
                        dark, box, {'lines': [15], 'pitch': 59}, faint=True), [])
                else:
                    self.assertEqual(candidates, [])

    def test_p1211_recovers_body_rule_less_than_half_a_slot_beyond_text(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1211.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # Dense text at x=1030 used to block the thin body rule at x=1055:
        # their 25 px gap is below half a slot, despite much stronger valleys.
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            unrecovered = detect_grid(dark)
        self.assertEqual(unrecovered['block'][2], 1030)
        detected = detect_grid(dark)
        self.assertEqual(detected['block'][2], 1055)
        self.assertEqual(detected['lines_evidence'], '15/17')
        self.assertAlmostEqual(detected['pitch'], 58.6, delta=1)
        self.assertEqual(detected['majors'][-1]['x1'], unrecovered['majors'][-1]['x1'])
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1211, 'image': fixture.name}]}))
            result = scan_grid({'page': 1211}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1048, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 934, delta=3)
        self.assertAlmostEqual(result['bands'][-1][0], 115, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(105 < right - left < 130)

    def test_sparse_spine_crop_exclusion_requires_two_nearby_complete_rules(self):
        for variant in ('complete', 'dense', 'missing-left', 'missing-right', 'partial',
                        'clipped-left', 'clipped-right', 'narrow', 'distant-left', 'distant-right'):
            with self.subTest(variant=variant):
                left, right = 50, 1004
                crop_right, coverage = 929, .3
                if variant == 'dense':
                    coverage = .8
                elif variant == 'clipped-left':
                    left = 1
                elif variant == 'clipped-right':
                    right = 1125
                elif variant == 'narrow':
                    right = 780
                elif variant == 'distant-left':
                    left, right = 150, 1104
                elif variant == 'distant-right':
                    crop_right = 800
                dark = np.zeros((1680, 1130))
                dark[120:1561, left] = dark[120:1561, right] = 1
                if variant == 'missing-left':
                    dark[:, left] = 0
                elif variant == 'missing-right':
                    dark[:, right] = 0
                elif variant == 'partial':
                    dark[1100:, left] = 0
                full = ((left, 120, right, 1560), {'ink_coverage': coverage})
                crops = [((1, 120, r, 1560), {'ink_coverage': .6}) for r in (crop_right, 1004)]
                # Check both a right edge inside the text and the same right
                # edge as the full frame. No suitable complete frame: keep both.
                expected = [full] if variant == 'complete' else [full, *crops]
                if variant == 'distant-right':
                    expected = [full, crops[0]]
                self.assertEqual(exclude_sparse_spine_crops(dark, [full, *crops]), expected)

    def test_p1170_left_spine_cannot_displace_a_complete_sparse_body(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1170.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # The x=1 scan edge and a text column at x=929 used to beat the
        # complete x=50..1004 body, including the left spine in the grid.
        detected = detect_grid(dark)
        self.assertAlmostEqual(detected['block'][0], 50, delta=3)
        self.assertAlmostEqual(detected['block'][2], 1004, delta=3)
        self.assertAlmostEqual(detected['pitch'], 58.4, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1170, 'image': fixture.name}]}))
            result = scan_grid({'page': 1170}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 991, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 874, delta=3)
        self.assertAlmostEqual(result['bands'][-1][0], 57, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 125)

    def test_p1137_recovered_right_rule_checks_the_outer_double_left_frame(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1137.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # The thin right rule is found at x=1065, but pairing it only with
        # x=126 compresses the sparse page and fails the left-edge check.
        # The measured outer left rule at x=109 restores all sixteen slots.
        detected = detect_grid(dark)
        self.assertAlmostEqual(detected['block'][0], 109, delta=3)
        self.assertAlmostEqual(detected['block'][2], 1065, delta=3)
        self.assertAlmostEqual(detected['pitch'], 58.4, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1137, 'image': fixture.name}]}))
            result = scan_grid({'page': 1137}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1057, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 940, delta=3)
        self.assertAlmostEqual(result['bands'][4][2], 589, delta=3)
        self.assertAlmostEqual(result['bands'][-1][0], 123, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 125)

    def test_p1011_recovers_rightmost_column_despite_a_fitting_text_candidate(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1011.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # A text column at x=996 can fit 16 compressed slots without escaping
        # the left frame. It must not prevent recovery from the outer spine.
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            unrecovered = detect_grid(dark)
        self.assertAlmostEqual(unrecovered['block'][2], 996, delta=3)
        detected = detect_grid(dark)
        self.assertAlmostEqual(detected['block'][2], 1055, delta=3)
        self.assertLess(detected['block'][2], detected['fishtail_x'] - 12)
        self.assertAlmostEqual(detected['pitch'], 58.6, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1011, 'image': fixture.name}]}))
            result = scan_grid({'page': 1011}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1048, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 931, delta=4)
        self.assertAlmostEqual(result['bands'][-1][0], 109, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 130)

    def test_p1005_narrow_text_candidate_does_not_block_body_rule_recovery(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-1005.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        # The fishtail excludes the outer frame. A dense text column at x=791
        # used to survive as the sole candidate, pushing the grid to x=-18..785
        # and preventing recovery of the thin body rule near x=1057.
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'No scan frame/grid evidence'):
                detect_grid(dark)
        detected = detect_grid(dark)
        self.assertAlmostEqual(detected['block'][2], 1057, delta=3)
        self.assertLess(detected['block'][2], detected['fishtail_x'] - 12)
        self.assertAlmostEqual(detected['pitch'], 58.8, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 1005, 'image': fixture.name}]}))
            result = scan_grid({'page': 1005}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1050, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 932, delta=3)
        self.assertAlmostEqual(result['bands'][-1][0], 112, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 130)

    def test_p807_dense_text_does_not_shrink_the_correct_body_frame(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0807.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # The correct x=1058 body frame was selected, then dense text near
        # x=1030 impersonated a slanted rule and pulled the grid to x=1016.
        self.assertAlmostEqual(detected['block'][2], 1058, delta=3)
        self.assertAlmostEqual(detected['pitch'], 60, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 807, 'image': fixture.name}]}))
            result = scan_grid({'page': 807}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1051, delta=3)
        self.assertAlmostEqual(result['bands'][0][0], 934, delta=3)
        self.assertAlmostEqual(result['bands'][-1][0], 93, delta=3)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 130)

    def test_inward_right_recovery_requires_ink_along_one_slanted_rule(self):
        for variant in ('rule', 'dense-rule', 'alternating', 'disconnected', 'partial'):
            with self.subTest(variant=variant):
                dark = np.zeros((1680, 1130))
                for y in range(336, 1344):
                    x = round(1060 + 12 * (y - 336) / 1007)
                    if variant == 'alternating':
                        # The wide corridor has ink on every row, but these
                        # separate glyph strokes do not form a straight rule.
                        x = 1060 + (y // 8 % 2) * 10
                    if variant == 'disconnected' and y % 60 > 48:
                        continue
                    if variant == 'partial' and y > 1100:
                        continue
                    dark[y, x:x + 2] = 1
                if variant == 'dense-rule':
                    for col in range(16):
                        for row in range(24):
                            dark[145 + row * 58:172 + row * 58, 103 + col * 58:130 + col * 58] = 1
                fit = {'pitch': 64.2, 'lines': [1027, 0], 'bx0': 86}
                boundary = slanted_right_body_boundary(dark, (80, 120, 1120, 1560), fit)
                if variant in ('rule', 'dense-rule'):
                    self.assertAlmostEqual(boundary, 1061, delta=3)
                else:
                    self.assertIsNone(boundary)

    def test_p725_text_column_cannot_rescue_the_fishtail_frame(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0725.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # The body frame at 91..1059 was detected, but pairing the spine's
        # x=1122 with a dense text column at x=165 bypassed spine exclusion.
        self.assertAlmostEqual(detected['block'][0], 91, delta=3)
        self.assertAlmostEqual(detected['block'][2], 1059, delta=3)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 725, 'image': fixture.name}]}))
            result = scan_grid({'page': 725}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][0], 934, delta=4)
        self.assertAlmostEqual(result['bands'][0][2], 1052, delta=4)
        self.assertAlmostEqual(result['bands'][-1][0], 111, delta=4)
        for left, _, right, _ in result['bands']:
            self.assertTrue(110 < right - left < 130)

    def test_p715_valley_free_body_keeps_the_measured_left_frame(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0715.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # No column valleys survive in the sparse body. Dropping that frame
        # let the spine win and compressed the grid to x=310..1110, pitch=50.
        self.assertAlmostEqual(detected['block'][0], 98, delta=3)
        self.assertAlmostEqual(detected['block'][2], 1066, delta=3)
        self.assertAlmostEqual(detected['pitch'], 59.7, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 715, 'image': fixture.name}]}))
            result = scan_grid({'page': 715}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][-1][0], 104, delta=4)
        self.assertAlmostEqual(result['bands'][0][2], 1059, delta=4)
        # Both printed text columns belong to the first band (roughly 940..1060).
        self.assertAlmostEqual(result['bands'][0][0], 940, delta=4)
        for left, _, right, _ in result['bands']:
            self.assertAlmostEqual(right - left, 119.4, delta=1)

    def test_valley_free_fallback_requires_sparse_measured_unclipped_frame(self):
        box = (80, 120, 1040, 1560)
        dark = np.zeros((1680, 1130))
        dark[120:1561, 80] = dark[120:1561, 1040] = 1
        fitted = segmentation._fit_for_block(dark, box, segmentation.PITCH_RANGE, frame_bounds=True)
        self.assertIsNotNone(fitted)
        self.assertEqual(fitted['n_ev'], 0)
        self.assertEqual(len(fitted['lines']), 17)
        self.assertIsNone(segmentation._fit_for_block(dark, box, segmentation.PITCH_RANGE))
        for variant in ('missing-left', 'missing-right', 'clipped-left', 'clipped-right', 'narrow', 'dense'):
            with self.subTest(variant=variant):
                sample, bounds = dark.copy(), box
                if variant == 'missing-left':
                    sample[:, 80] = 0
                elif variant == 'missing-right':
                    sample[:, 1040] = 0
                elif variant == 'clipped-left':
                    sample, bounds = sample[:, 80:], (0, 120, 960, 1560)
                elif variant == 'clipped-right':
                    sample = sample[:, :1044]
                elif variant == 'narrow':
                    sample[:, 740] = 1
                    bounds = (80, 120, 740, 1560)
                else:
                    sample[:] = 1
                self.assertIsNone(segmentation._fit_for_block(
                    sample, bounds, segmentation.PITCH_RANGE, frame_bounds=True))

    def test_p673_empty_left_band_does_not_compress_dense_body(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0673.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # The measured left frame is correct, but the empty first band used
        # to be dropped (x=201) while dense text defeated the sparse-page prior.
        self.assertAlmostEqual(detected['block'][0], 112, delta=3)
        self.assertAlmostEqual(detected['pitch'], 59, delta=1)
        self.assertAlmostEqual(detected['majors'][-1]['x1'], 121, delta=4)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 673, 'image': fixture.name}]}))
            result = scan_grid({'page': 673}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1065, delta=4)
        self.assertAlmostEqual(result['bands'][-1][0], 121, delta=4)
        self.assertAlmostEqual(result['bands'][-1][2], 239, delta=4)
        # The last band is wholly blank; 解/也 belongs to the preceding band.
        blanks = {(c['band'], c['col'], c['row']) for c in result['blank_cells']}
        for col in (0, 1):
            for row in range(24):
                self.assertIn((7, col, row), blanks)
        self.assertNotIn((6, 1, 0), blanks)

    def test_p383_sparse_page_prefers_measured_body_frame_to_spine(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0383.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # The body rule is already detected at x=1073. The outer spine at
        # x=1125 used to win 2:0 on valleys in this almost empty page.
        self.assertAlmostEqual(detected['block'][2], 1073, delta=3)
        self.assertAlmostEqual(detected['pitch'], 58.8, delta=1)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 383, 'image': fixture.name}]}))
            result = scan_grid({'page': 383}, manifest)
        self.assertEqual(len(result['bands']), 8)
        self.assertAlmostEqual(result['bands'][0][2], 1058, delta=4)
        self.assertAlmostEqual(result['bands'][-1][0], 117, delta=4)
        for left, _, right, _ in result['bands']:
            self.assertAlmostEqual(right - left, 117.6, delta=1)

    def test_sparse_frame_selection_requires_measured_close_body_edges(self):
        for coverage, left, right, start, expected in (
                (.15, 110, 1073, 117.2, 1073),
                (.9, 110, 1073, 117.2, 1125),
                (.15, 1, 1073, 117.2, 1125),
                (.15, 110, 809, -229, 1125),
                (.15, 110, 940, 117.2, 1125)):
            with self.subTest(coverage=coverage, left=left, right=right):
                fits = [((left, 133, right, 1552), {
                    'bx0': left + 6, 'lines': [start - left - 6],
                    'pitch': 58.8, 'n_ev': 0, 'ink_coverage': coverage,
                }), ((110, 133, 1125, 1552), {
                    'bx0': 116, 'lines': [22.8], 'pitch': 61.2,
                    'n_ev': 2, 'ink_coverage': coverage,
                })]
                for ordered in (fits, list(reversed(fits))):
                    self.assertEqual(select_body_grid(ordered)[0][2], expected)

    def test_p373_slanted_right_frame_does_not_pull_grid_into_spine(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0373.jpg'
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
            width, height = image.size
        dark = (gray < segmentation.DARK_THR).astype(float)
        detected = detect_grid(dark)
        # The measured right edge sits on the slanted thin rule (ink at x 1070–1074), far from
        # the spine near 1127. Its exact pixel follows last-bit float ties in valley detection
        # (numpy 1: 1064, numpy 2: 1072); the final grid below is pinned tightly either way.
        self.assertTrue(1062 <= detected['block'][2] <= 1076, detected['block'])
        self.assertAlmostEqual(detected['pitch'], 59.4, delta=1)
        self.assertEqual(len(detected['majors']), 8)

        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 373, 'image': fixture.name}]}))
            result = scan_grid({'page': 373}, manifest)
        self.assertEqual((result['width'], result['height']), (width, height))
        self.assertAlmostEqual(result['bands'][0][2], 1064, delta=4)
        self.assertAlmostEqual(result['bands'][-1][0], 114, delta=4)
        for left, _, right, _ in result['bands']:
            self.assertAlmostEqual(right - left, 2 * detected['pitch'], delta=1)

    def _original_frame(self, page):
        import original_frame
        fixture = Path(__file__).parent / 'fixtures' / f'kangxi-original-{page}-frame.jpg'
        with Image.open(fixture) as image:  # pages_original resized to the detector's width 1130
            frame = original_frame.find_frame(np.asarray(image.convert('L')))
        return frame['mask_mode'], np.asarray(frame['quad'])

    def test_original_1519_broken_inner_bottom_rule_is_vouched_by_its_outer_partner(self):
        # The thin inner bottom rule (y≈1797) breaks under 嶙; the thick outer rule 18px
        # below is solid. The frame must stay on the inner rule, in contrast mode, not
        # fall to an absolute-mode frame that crosses the text.
        mode, quad = self._original_frame(1519)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[2:, 1].mean(), 1794, delta=4)
        self.assertAlmostEqual(quad[1:3, 0].mean(), 1052, delta=4)

    def test_original_1531_right_rule_faint_in_one_quarter_still_counts(self):
        # The right inner rule beside the 版心 fades into dashes over its lowest quarter.
        mode, quad = self._original_frame(1531)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[1:3, 0].mean(), 1066, delta=4)
        self.assertAlmostEqual(quad[[0, 3], 0].mean(), 129, delta=4)
        self.assertAlmostEqual(quad[2:, 1].mean(), 1783, delta=6)

    def test_original_1710_bowed_left_rule_beside_spine_is_not_replaced_by_the_spine(self):
        # The dashed inner left rule (x≈66) bows ~3px over its worn lower stretch, so no
        # straight path keeps 0.65 core coverage. Without it the absolute-mode fallback
        # took the 版心's outer edge (x≈20), 0.74 small column outside the body.
        mode, quad = self._original_frame(1710)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[[0, 3], 0].mean(), 69, delta=4)
        self.assertAlmostEqual(quad[1:3, 0].mean(), 971, delta=4)
        self.assertAlmostEqual(quad[2:, 1].mean(), 1721, delta=6)

    def test_original_1716_left_rule_with_one_sparse_dashed_quarter_keeps_the_bottom(self):
        # The left inner rule's dashes thin out over its top quarter (coverage ~0.27).
        # With no left rule, the absolute-mode frame took a bottom edge ~2867px (full
        # scale) and the vertical repair pulled the grid's lower edge up into the text.
        mode, quad = self._original_frame(1716)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[[0, 3], 0].mean(), 69, delta=4)
        self.assertAlmostEqual(quad[2:, 1].mean(), 1732, delta=6)

    def test_original_1934_rule_beside_the_brain_is_only_in_the_absolute_mask(self):
        # The dashed column boundary at x≈109 is the one left rule the contrast mask has: the rule
        # beside the 版心 (x≈53) sits in the spine's shadow and shows in the absolute mask only.
        # The frame one small column wider exists only when both masks' side rules are enumerated.
        import original_frame
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-original-1934-frame.jpg'
        with Image.open(fixture) as image:  # pages_original resized to the detector's width 1130
            gray = np.asarray(image.convert('L'))
        detail = {}
        frame = original_frame.find_frame(gray, None, detail)
        quad = np.asarray(frame['quad'])
        left, right = quad[[0, 3], 0].mean(), quad[[1, 2], 0].mean()
        pitch = (right - left) / 16
        self.assertAlmostEqual(left, 112, delta=4)
        wider = [
            f for f in original_frame.alternate_frames(gray, detail)
            if 0.5 <= (left - np.asarray(f['quad'])[[0, 3], 0].mean()) / pitch <= 1.5
            and abs(np.asarray(f['quad'])[[1, 2], 0].mean() - right) < 0.2 * pitch
        ]
        self.assertEqual(len(wider), 1)
        self.assertAlmostEqual(np.asarray(wider[0]['quad'])[[0, 3], 0].mean(), 56, delta=4)
        self.assertGreater(wider[0]['left']['support'], frame['vertical_support'][0])

    def test_original_alternate_frames_cover_the_rules_find_frame_could_use(self):
        # @1710's left rule bows ~3px and is found with the relaxed tolerance only. Frames that keep
        # the chosen top and bottom must enumerate that tolerance too, or the chosen frame (69, 971)
        # would not be among them and a re-selection could never fall back to it.
        import original_frame
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-original-1710-frame.jpg'
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
        detail = {}
        frame = original_frame.find_frame(gray, None, detail)
        chosen = np.asarray(frame['quad'])
        sides = [
            (round(np.asarray(f['quad'])[[0, 3], 0].mean()), round(np.asarray(f['quad'])[[1, 2], 0].mean()))
            for f in original_frame.alternate_frames(gray, detail)
        ]
        self.assertEqual((round(chosen[[0, 3], 0].mean()), round(chosen[[1, 2], 0].mean())), (69, 971))
        self.assertIn((69, 971), sides)

    def _scan_original_with(self, baseline_bottom, frame_x=(236, 1787), baseline_x=(268, 1757),
                            repaired_x=(268, 1785), baseline_lines=None, frame_lines=0, lattice_x=None,
                            reselect=None, text=0.0, alternates=(), alt_lines=None, structure_test=None,
                            detail_best=False, small=(200, 12), large_rows=None, inked=False,
                            dense=False, no_frame=False, no_baseline=False, tilt=0.0, extents=None,
                            rule_scores=(1.0, 1.0), lattice_test=None, baseline_top=690):
        # Defaults are 1717's geometry: legacy baseline columns 268–1757 (rightmost 0.33
        # small column short of the rule); frame-guided columns reach 1785.
        # baseline_lines / frame_lines: lines on ink valleys of the legacy baseline and of the fit
        # inside the measured frame, whose columns span lattice_x (the frame itself by default).
        # alternates: other frames on the same top and bottom rules, (left, right, top, bottom) in
        # page pixels; alt_lines: their lines on valleys by (left rule, right rule) in normalized
        # x, or (lines, reaches) when the fit stops short of a rule. structure_test decides whether
        # a grid's internal boundaries cross the text, or gives the structure reading outright
        # (paired_rows). detail_best: find_frame reports the chosen frame. small: small cells and
        # longest run the grid meets; large_rows: the large rows of its eight bands; inked: a page
        # with ink in most columns (coverage above one half).
        # dense: a page dense with small strokes whatever the page shows (stands in for
        # dense_small_text); no_frame: no frame in either mask; no_baseline: the legacy fit finds
        # no columns. extents: (top, bottom) ridge run lengths of the frame reported with
        # detail_best; at most nine is a thin rule, and only a frame resting on thin rules lends its rows.
        # rule_scores: the ridge scores of that frame's top and bottom rule; below 0.6 one is no printed
        # rule (@3075: a line of text), and a frame kept from the columns lends no rows either.
        # lattice_test(left, right): lines on valleys in any frame by its rules in normalized x, read
        # before alt_lines (the sweep for a side rule missing from the scan). baseline_top: where the
        # legacy rows begin (690 by default).
        import original_grid, original_frame
        width, height = 1893, 3280
        sx = width / 1130
        # tilt: the left rule's slope; its bottom corner moves left by tilt times the frame's height.
        quad = [[frame_x[0], 682], [frame_x[1], 682], [frame_x[1], 2918], [frame_x[0] - tilt * (2918 - 682), 2918]]
        page = Image.new('L', (width, height), 255)
        if inked:
            ImageDraw.Draw(page).rectangle([frame_x[0], 700, frame_x[1], 2900], fill=90)

        def bands(left, right, bottom):
            edges = np.linspace(right, left, 9)
            return [[edges[i + 1], baseline_top, edges[i], bottom] for i in range(8)]

        def frame_of(left, right, top, bottom):
            rule = lambda x: {'a': 0.0, 'b': x / sx, 'x': x / sx, 'support': 1.0, 'score': 1.0}
            return {'left': rule(left), 'right': rule(right),
                    'top': {'a': 0.0, 'b': top / sx, 'score': rule_scores[0], **({'extent': extents[0]} if extents else {})},
                    'bottom': {'a': 0.0, 'b': bottom / sx, 'score': rule_scores[1], **({'extent': extents[1]} if extents else {})},
                    'score': 1.0, 'aspect': 1.5,
                    'horizontal_support': [1.0, 1.0], 'top_bundle': [{'y': top / sx}],
                    'bottom_bundle': [{'y': bottom / sx}]}

        calls, located = [], []

        def band_boxes(gray, w, h, prepared=None, frame_out=None, **_):
            calls.append(prepared)
            if prepared is None and no_baseline:
                raise ValueError('no columns')
            if frame_out is not None and baseline_lines is not None:
                frame_out['diagnostics'] = {'lines_evidence': f'{baseline_lines}/17'}
            if prepared is None:
                return bands(*baseline_x, baseline_bottom)
            q = np.asarray(prepared.quad)
            if reselect is not None and np.allclose(q, reselect):
                return bands(*repaired_x, 2916)
            left, right = q[[0, 3], 0].mean(), q[[1, 2], 0].mean()
            if abs(left - frame_x[0]) < 6 and abs(right - frame_x[1]) < 6:
                return bands(*repaired_x, 2916)
            return bands(left, right, 2916)

        def find_frame(gray, hint, detail=None):
            if no_frame:
                raise original_frame.Reject(self.NO_FRAME)
            if detail is not None and detail_best:
                detail.update(best=frame_of(*frame_x, 682, 2918), mask_mode='absolute')
            return {'quad': [[x / sx, y / sx] for x, y in quad], 'candidates': 1}

        def frame_lattice(dark, measured, ratio):
            left, right = measured[0][0], measured[1][0]
            if lattice_test is not None:
                return bands(left, right, 2916), lattice_test(left / sx, right / sx)
            # An alternate frame is known by its rules, the corners' 3px inset undone.
            found = (alt_lines or {}).get((round(left / sx - 3), round(right / sx + 3)))
            if found is None:
                return bands(*(lattice_x or frame_x), 2916), frame_lines
            reach = True
            if isinstance(found, tuple):
                found, reach = found
            pitch = (right - left) / 16
            return bands(left + (0 if reach else 0.3) * pitch, right - (0 if reach else 0.3) * pitch, 2916), found

        def structure(scaled, bands_):
            outcome = structure_test(bands_) if structure_test is not None else None
            if isinstance(outcome, dict):
                return {'reject_reason': outcome.get('reject_reason'), 'paired_rows': outcome.get('paired_rows', 80)}
            return {'reject_reason': outcome, 'paired_rows': 2 if outcome else 80}

        def refine(image, grid):
            return grid, {'reject_reason': structure(None, grid['bands'])['reject_reason'], 'shifts': []}

        def boundary_structure(image, boxes):
            return {'reject_reason': None, 'paired_rows': 80}

        def cells(gray, boxes, lattice=None):
            # the real one locates large glyphs on `lattice` when the bands carry the rules' rows
            rows = large_rows if large_rows is not None else [[] for _ in boxes]
            located.append([round(box[1]) for box in lattice or boxes])
            return {'ok': True, 'width': width, 'height': height, 'bands': boxes,
                    'large_rows': [list(rows_) for rows_ in rows], 'centered_rows': [[] for _ in boxes]}

        def small_evidence(image, grid):
            return [{'small_cells': small[0], 'runs': [small[1], 0]}] + [{'small_cells': 0, 'runs': [0, 0]} for _ in range(7)]

        def frame_evidence(frame, mask_mode, candidates):
            # The real one reads the rule records; corners() is the real geometry.
            return {'quad': original_grid.original_frame.corners(frame), 'score': frame['score'],
                    'candidates': candidates, 'mask_mode': mask_mode}

        with patch('scan_grid.band_boxes', band_boxes), \
                patch.object(original_grid, 'cells', cells), \
                patch.object(original_grid, 'find_frame', find_frame), \
                patch.object(original_grid, 'frame_lattice', frame_lattice), \
                patch.object(original_grid, 'boundary_structure', boundary_structure), \
                patch.object(original_grid.original_frame, 'alternate_frames',
                             lambda gray, detail: [frame_of(*a) for a in alternates]), \
                patch.object(original_grid.original_frame, 'frame_evidence', frame_evidence), \
                patch.object(original_grid, 'reselect_frame', lambda *args: reselect), \
                patch.object(original_grid, 'text_beyond_grid', lambda dark, bands, quad: text), \
                patch.object(original_grid, 'small_evidence', small_evidence), \
                patch.object(original_grid, 'dense_small_text', lambda gray: dense), \
                patch.object(original_grid, 'unframed_page', lambda gray: None), \
                patch.object(original_grid, 'image_at_detection_scale', lambda image, grid: (None, grid['bands'], (1, 1))), \
                patch.object(original_grid, 'structure', structure), \
                patch.object(original_grid, 'supplemental_large', lambda scaled, bands, large: (large, [])), \
                patch.object(original_grid, 'refine', refine):
            grid = original_grid.scan_original(page)
        self.located = located   # the rows each cells() call located the glyphs on
        return grid, calls

    def test_original_1717_vertically_wrong_baseline_also_repairs_a_smaller_horizontal_gap(self):
        grid, calls = self._scan_original_with(baseline_bottom=3150)  # 2.7 rows below the rule
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'xy')
        self.assertAlmostEqual(grid['bands'][0][2], 1785)
        self.assertAlmostEqual(grid['bands'][0][3], 2916)

    def test_original_vertically_sound_baseline_keeps_its_columns_within_half_a_column(self):
        grid, calls = self._scan_original_with(baseline_bottom=2916)
        self.assertEqual(calls, [None])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
        self.assertAlmostEqual(grid['bands'][0][2], 1757)

    def test_original_1813_columns_reaching_past_the_side_rule_are_repaired(self):
        # Rule x 251–1772; the baseline's rightmost column ends at 1811, 0.40 small column
        # into the margin beside the 版心, though the overall gap stays under 0.55.
        grid, calls = self._scan_original_with(2916, (251, 1772), (240, 1811), (252, 1772))
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertAlmostEqual(grid['bands'][0][2], 1772)

    def test_original_columns_slightly_past_the_rule_are_kept(self):
        grid, calls = self._scan_original_with(2916, (251, 1772), (240, 1795), (252, 1772))
        self.assertEqual(calls, [None])
        self.assertAlmostEqual(grid['bands'][0][2], 1795)

    def test_original_1933_inset_baseline_yields_to_a_frame_fit_that_reaches_the_rules_with_more_support(self):
        # The legacy fit ends 0.33 small column inside both rules with 9 of its 17 lines on valleys;
        # the fit inside the measured frame reaches both rules with 13. @1933: the right rule tilts
        # 11px and was invisible to the legacy frame finder, so every line drifted left of its column.
        grid, calls = self._scan_original_with(2916, repaired_x=(236, 1787), baseline_lines=9, frame_lines=13)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertEqual(grid['frame']['diagnostics']['lattice'], {'inset': 0.33, 'valley_lines': [9, 13]})
        self.assertAlmostEqual(grid['bands'][0][2], 1787)

    def test_original_inset_baseline_is_kept_unless_the_frame_fit_clearly_outsupports_it(self):
        # Three more lines is not clear (@1933 is the narrowest case with four). A fit that stops
        # short of a rule sits on a thick outer rule's frame, where the baseline is already right.
        # A baseline within 0.2 small column of the rules is not inset at all.
        for kwargs in ({'baseline_lines': 10, 'frame_lines': 13},
                       {'baseline_lines': 9, 'frame_lines': 13, 'lattice_x': (250, 1772)},
                       {'baseline_x': (245, 1770), 'baseline_lines': 5, 'frame_lines': 12}):
            grid, calls = self._scan_original_with(2916, repaired_x=(236, 1787), **kwargs)
            self.assertEqual(calls, [None], kwargs)
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
            self.assertNotIn('lattice', grid['frame']['diagnostics'], kwargs)
            self.assertAlmostEqual(grid['bands'][0][2], kwargs.get('baseline_x', (268, 1757))[1])

    def test_original_reselected_frame_rebuilds_the_columns_even_when_the_baseline_matches_it(self):
        # @1934's baseline columns happen to span the re-selected frame, so every ordinary gap check
        # passes; those were passed against the frame just replaced, and the new frame's fit is the
        # lattice that found the support.
        reselected = [[268, 682], [1757, 682], [1757, 2918], [268, 2918]]
        grid, calls = self._scan_original_with(2916, reselect=reselected, repaired_x=(268, 1785))
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertAlmostEqual(grid['bands'][0][2], 1785)

    def _reselect_with(self, moves, found=12, paired=103, reach=True, default_lines=6, default_paired=60, reject=None):
        # @1934 at the detector's width: side rules 112/959 (pitch 52.9). Each move is (left, right)
        # in small columns outward; the default fit finds default_lines lines and default_paired rows.
        import original_grid, original_frame
        pitch = (959 - 112) / 16
        top, bottom = 407.5, 1722.5

        def quad_for(move):
            left, right = 112 - move[0] * pitch, 959 + move[1] * pitch
            return [[left, top], [right, top], [right, bottom], [left, bottom]]

        frames = [{'quad': quad_for(move), 'aspect': 1.45, 'score': 3.2, 'horizontal_support': [0.95, 0.77],
                   'left': {'support': 0.87}, 'right': {'support': 0.98}} for move in moves]
        native = lambda q: [[x * 1.685, y * 1.685] for x, y in q]

        def spanning(quad, inset=0):
            edges = np.linspace(quad[1][0], quad[0][0] + inset, 9)
            return [[edges[i + 1], quad[0][1], edges[i], quad[2][1]] for i in range(8)]

        default = spanning(native(quad_for((0, 0))))

        def boundary_structure(image, boxes):
            if boxes is default:
                return {'reject_reason': None, 'paired_rows': default_paired}
            return {'reject_reason': reject, 'paired_rows': paired}

        evidence = {'aspect': 1.551, 'score': 3.15}
        with patch.object(original_frame, 'alternate_frames', lambda gray, detail: frames), \
                patch.object(original_grid, 'frame_lattice', lambda dark, quad, ratio: (spanning(quad, 0 if reach else 20), found)), \
                patch.object(original_grid, 'boundary_structure', boundary_structure):
            moved = original_grid.reselect_frame(
                Image.new('L', (1904, 3283), 255), np.zeros((3283, 1904), np.uint8), None,
                native(quad_for((0, 0))), evidence, {'mask_mode': 'contrast'}, default, default_lines, 1.685, 1.685)
        return moved, evidence, quad_for

    def test_original_1934_weak_frame_takes_the_rule_one_small_column_out(self):
        moved, evidence, quad_for = self._reselect_with([(1.06, 0), (0.59, 0)])
        self.assertAlmostEqual(moved[0][0], quad_for((1.06, 0))[0][0] * 1.685, delta=0.5)
        self.assertAlmostEqual(moved[1][0], 959 * 1.685, delta=0.5)
        self.assertEqual(evidence['vertical_support'], [0.87, 0.98])
        self.assertEqual(evidence['reselected']['valley_lines'], [6, 12])
        self.assertEqual(evidence['reselected']['side_rules'][0], [112 * 1.685, 959 * 1.685])

    def test_original_weak_frame_can_move_inward_from_a_shadow_and_outer_rule(self):
        moved, evidence, quad_for = self._reselect_with([(-0.42, -0.26)])
        self.assertAlmostEqual(moved[0][0], quad_for((-0.42, -0.26))[0][0] * 1.685)
        self.assertAlmostEqual(moved[1][0], quad_for((-0.42, -0.26))[1][0] * 1.685)
        self.assertEqual(evidence['reselected']['valley_lines'], [6, 12])
        cases = [((-0.2, 0), {}), ((-0.8, 0), {}), ((-0.42, -0.4), {}),
                 ((-0.42, -0.26), {'found': 10}), ((-0.42, -0.26), {'reach': False}),
                 ((-0.42, -0.26), {'paired': 70}),
                 ((-0.42, -0.26), {'reject': 'internal boundaries cross ink'})]
        for move, kwargs in cases:
            with self.subTest(move=move, kwargs=kwargs):
                moved, evidence, _ = self._reselect_with([move], **kwargs)
                self.assertIsNone(moved)
                self.assertNotIn('reselected', evidence)

    def test_original_4576_left_edge_follows_the_rule_beside_the_spine(self):
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(4576, allow_unlisted=True)
        with Image.open(path) as image:
            grid = original_grid.scan_original(image.convert('RGB'))
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual(diagnostics['reselected']['valley_lines'], [4, 9])
        self.assertEqual(diagnostics['repaired_axes'], 'x')
        self.assertAlmostEqual(grid['bands'][-1][0], 98, delta=6)
        self.assertAlmostEqual(grid['bands'][0][2], 1609, delta=6)
        self.assertEqual(len(grid['bands']), 8)

    def test_original_weak_frame_is_kept_unless_one_wider_frame_clearly_outsupports_it(self):
        # Too small or too wide a move, both sides moving, four more lines only, lines that do not
        # reach the new rules, ten more paired rows only, a boundary conflict, or a frame that is
        # not weak to begin with: each leaves the frame alone.
        cases = [((0.3, 0), {}), ((2, 0), {}), ((1.06, 1), {}), ((1.06, 0), {'found': 10}), ((1.06, 0), {'reach': False}),
                 ((1.06, 0), {'paired': 70}), ((1.06, 0), {'reject': 'internal boundaries cross ink'}),
                 ((1.06, 0), {'default_lines': 7})]
        for moves, kwargs in cases:
            moved, evidence, _ = self._reselect_with([moves], **kwargs)
            self.assertIsNone(moved, (moves, kwargs))
            self.assertNotIn('reselected', evidence, (moves, kwargs))

    def test_original_1933_and_1934_keep_every_column_on_the_original_pages(self):
        # @1933: the legacy lattice stopped 0.22 small column inside the right rule; @1934: the
        # frame's left rule was a broken line one column inside the text, leaving column 1 cellless.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right in ((1933, 283.5, 1802), (1934, 94.5, 1615)):
            path, _ = scan_source.resolve_source(page, allow_unlisted=True)
            with Image.open(path) as image:
                grid = original_grid.scan_original(image.convert('RGB'))
            xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x', page)
            self.assertAlmostEqual(xs[0], left, delta=6, msg=page)
            self.assertAlmostEqual(xs[-1], right, delta=6, msg=page)

    def test_original_2169_faint_right_rule_in_the_spine_shadow_is_a_dense_dashed_trace(self):
        # The right inner rule beside the 版心 is 1–2px of gray 90–130 on the spine's shadow (141): in
        # the contrast mask it is a dense dashed trace, longest run 81px against the 84 a rule needs,
        # and the absolute mask is the whole shadow. Only the retry for a side without any rule takes it.
        mode, quad = self._original_frame(2169)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[[0, 3], 0].mean(), 153, delta=4)
        self.assertAlmostEqual(quad[1:3, 0].mean(), 1061, delta=4)

    def test_original_dense_dashed_trace_counts_as_a_rule_only_when_asked(self):
        # A trace with every sixth sample missing (0.83 per quarter, longest run 15px where 50 are
        # required) is a rule only with dense=True. One covered 0.70, or with a quarter at 0.40, is
        # not: that is the edge of a shadow, not a rule. Solid rules are unaffected.
        import original_frame
        rows = np.arange(600)
        solid = np.zeros((600, 200), np.uint8)
        solid[50:550, 175] = 1
        thin = solid.copy()
        thin[rows[(rows // 3) % 6 == 5], 22] = 0
        thin[rows[(rows // 3) % 6 != 5], 22] = 1
        sparser = solid.copy()
        sparser[rows[(rows // 3) % 10 < 7], 30] = 1
        s = np.arange(200)
        on = np.ones(200, bool)
        on[:50] = s[:50] % 5 < 2
        on[50:] = s[50:] % 16 != 7
        lopsided = solid.copy()  # 0.40 in the first quarter, 0.94 elsewhere: 0.805 altogether
        lopsided[rows[on[rows // 3]], 38] = 1
        x = lambda lines: sorted(round(l['a'] * 298.5 + l['b']) for l in lines)
        self.assertEqual(x(original_frame.ridge_lines(thin, 0, 600, True)), [175])
        self.assertEqual(x(original_frame.ridge_lines(thin, 0, 600, True, dense=True)), [22, 175])
        dashed = [l for l in original_frame.ridge_lines(thin, 0, 600, True, dense=True) if abs(l['b'] - 22) < 2]
        self.assertAlmostEqual(dashed[0]['support'], 0.83, delta=0.05)
        self.assertEqual(x(original_frame.ridge_lines(sparser, 0, 600, True, dense=True)), [175])
        self.assertEqual(x(original_frame.ridge_lines(lopsided, 0, 600, True, dense=True)), [175])

    def test_original_2160_competing_frames_go_to_the_caller_when_no_grid_can_arbitrate(self):
        # The rule beside the 版心 (x≈89) and the column separator one small column in (x≈144) each
        # make a frame, scores within 0.12. Without a hint, or with the downsampled baseline's bottom
        # two rows low, no frame can be chosen: the candidates are handed to the caller instead.
        import original_frame
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-original-2160-frame.jpg'
        with Image.open(fixture) as image:  # pages_original resized to the detector's width 1130
            gray = np.asarray(image.convert('L'))
        detail = {}
        with self.assertRaisesRegex(original_frame.Reject, 'competing frames disagree'):
            original_frame._find_frame(gray, None, 'contrast', detail)
        sides = {(round(f['left']['x']), round(f['right']['x'])) for f in detail['competing']}
        self.assertEqual(sides, {(89, 980), (89, 996), (144, 980), (144, 996)})
        self.assertEqual(detail['mask_mode'], 'contrast')
        detail = {}
        with self.assertRaisesRegex(original_frame.Reject, 'ambiguous independent frames'):
            original_frame.find_frame(gray, [88, 374, 984, 1802], detail)
        self.assertIn('competing', detail)
        detail = {}
        frame = original_frame.find_frame(gray, [88, 374, 984, 1690], detail)
        self.assertNotIn('competing', detail)
        self.assertAlmostEqual(np.asarray(frame['quad'])[[0, 3], 0].mean(), 92, delta=4)

    def _settle_with(self, found=(11, 3), clear=(True, True), reach=(True, True), competing=True):
        # @2160 at the detector's width: frames (89, 980) and (144, 980), tops 378, bottoms 1689.
        # found: lines on ink valleys of the fit in each frame; clear: no boundary conflict; reach:
        # the fitted outer lines reach the frame's rules.
        import original_grid, original_frame
        frames = [
            {'left': {'x': left, 'a': 0.0, 'b': left, 'support': 0.8}, 'right': {'x': 980, 'a': 0.0, 'b': 980, 'support': 0.96},
             'top': {'y': 378, 'a': 0.0, 'b': 378}, 'bottom': {'y': 1689, 'a': 0.0, 'b': 1689},
             'aspect': 1.47, 'score': 3.5, 'horizontal_support': [0.97, 0.88], 'top_bundle': [], 'bottom_bundle': []}
            for left in (89, 144)
        ]
        sx = 1.723
        quads = [[[x * sx, y * sx] for x, y in original_frame.corners(f)] for f in frames]

        def spanning(quad, inset=0):
            edges = np.linspace(quad[1][0], quad[0][0] + inset, 9)
            return [[edges[i + 1], quad[0][1], edges[i], quad[2][1]] for i in range(8)]

        def lattice(dark, quad, ratio):
            i = min(range(2), key=lambda i: abs(quads[i][0][0] - quad[0][0]))  # both share the right rule
            return spanning(quad, 0 if reach[i] else 30), found[i]

        def boundary_structure(image, boxes):
            i = min(range(2), key=lambda i: abs(quads[i][0][0] - boxes[-1][0]))
            return {'reject_reason': None if clear[i] else 'internal boundaries cross ink', 'paired_rows': 80}

        detail = {'competing': frames[::-1], 'mask_mode': 'contrast'} if competing else {}  # lower score first
        error = original_frame.Reject('competing frames disagree')
        with patch.object(original_grid, 'frame_lattice', lattice), \
                patch.object(original_grid, 'boundary_structure', boundary_structure):
            evidence = original_grid.settle_competing(
                None, np.zeros((3280, 1893)), detail, sx, sx, error)
        return evidence, detail

    def test_original_2160_competing_frames_are_settled_by_their_column_lines(self):
        evidence, detail = self._settle_with((11, 3))
        self.assertEqual(evidence['settled'], {'valley_lines': [[89, 980, 11, True], [144, 980, 3, True]]})
        self.assertEqual(evidence['mask_mode'], 'contrast')
        self.assertAlmostEqual(np.asarray(evidence['quad'])[0][0], 92, delta=0.5)  # detector's width
        self.assertEqual(detail['best']['left']['x'], 89)

    def test_original_competing_frames_stay_rejected_unless_one_clearly_outfits_the_others(self):
        # Three more lines, fewer than ten, a winner that does not reach its rules or crosses ink,
        # or no candidates at all: the detector's rejection stands.
        import original_frame
        for kwargs in ({'found': (11, 8)}, {'found': (9, 3)}, {'clear': (False, True)},
                       {'reach': (False, True)}, {'competing': False}):
            with self.assertRaisesRegex(original_frame.Reject, 'competing frames disagree', msg=kwargs):
                self._settle_with(**kwargs)

    def test_original_2160_and_2169_find_their_frames_on_the_original_pages(self):
        # @2160: two frames used to compete for it and went to the caller, settled by column lines (11
        # against 5); the gap one text row above its bottom rule (a run of 46 positions) is no thin
        # rule, the frame rests on the thick one, and the downsampled baseline's columns are kept.
        # @2169: the faint right rule found by the dashed retry; its rows are the rules'.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right, frame_rows in ((2160, 151.6, 1695.4, None), (2169, 259.4, 1794.0, list(range(8)))):
            path, _ = scan_source.resolve_source(page, allow_unlisted=True)
            with Image.open(path) as image:
                grid = original_grid.scan_original(image.convert('RGB'))
            xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
            diagnostics = grid['frame']['diagnostics']
            self.assertEqual(diagnostics['repaired_axes'], 'y', page)
            self.assertAlmostEqual(xs[0], left, delta=6, msg=page)
            self.assertAlmostEqual(xs[-1], right, delta=6, msg=page)
            self.assertNotIn('settled', diagnostics, page)
            self.assertEqual(diagnostics.get('frame_rows'), frame_rows, page)

    def test_original_2459_faint_rule_beside_the_brain_shows_at_a_lower_contrast(self):
        # The right rule (x≈1056) is gray 132 on 150: covered 0.75 at the mask's 18 levels, too little
        # for the dashed retry (0.8), continuous at 12. Without it the absolute mask took the middle of
        # the dense last text column (x≈1028) for the rule and the frame fell 0.4 small column short.
        mode, quad = self._original_frame(2459)
        self.assertEqual(mode, 'contrast')
        self.assertAlmostEqual(quad[1:3, 0].mean(), 1053, delta=4)
        self.assertAlmostEqual(quad[[0, 3], 0].mean(), 139, delta=4)

    def test_original_text_beyond_grid_counts_text_not_rules(self):
        # The strip between an inset baseline's right line (1672) and the rule (1700): a thick rule, a
        # thin separator and a tall thin stroke are not text; text in most rows is; text in a few rows
        # is not; a baseline reaching both rules has no strip at all.
        import original_grid
        dark = np.zeros((3280, 1893))
        quad = [[200, 700], [1700, 700], [1700, 2900], [200, 2900]]
        edges = np.linspace(1672, 200, 9)
        inset = [[edges[i + 1], 700, edges[i], 2900] for i in range(8)]
        reaching = [[e - 28, 700, e, 2900] for e in np.linspace(1700, 387.5, 8)]
        measure = lambda bands: original_grid.text_beyond_grid(dark, bands, quad)
        dark[854:2746, 1694:1700] = 1
        dark[854:2746, 1686:1689] = 1
        dark[1200:1300, 1691:1694] = 1
        self.assertEqual(measure(inset), 0.0)
        for k, y in enumerate(range(860, 2740, 40)):
            dark[y : y + 30, 1676 + (k % 2) : 1684 + (k % 2)] = 1
        self.assertGreaterEqual(measure(inset), 0.08)
        self.assertEqual(measure(reaching), 0.0)
        dark[854:2746, 1676:1700] = 0
        dark[1000:1030, 1677:1685] = 1
        self.assertEqual(measure(inset), 0.0)

    def test_original_2459_text_beyond_an_inset_baseline_yields_to_the_frame_fit(self):
        # Dense columns: 7 of 17 lines on valleys either way, so the valley count cannot prefer the fit
        # inside the measured frame; the baseline's right line cuts 0.33 small column into the last
        # column, and the rest of that column lies between it and the rule.
        grid, calls = self._scan_original_with(2916, repaired_x=(236, 1787), baseline_lines=7, frame_lines=7, text=0.33)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertEqual(grid['frame']['diagnostics']['lattice'], {'inset': 0.33, 'valley_lines': [7, 7], 'text': 0.33})
        self.assertAlmostEqual(grid['bands'][0][2], 1787)

    def test_original_text_beyond_an_inset_baseline_needs_a_fit_no_weaker_than_the_baseline(self):
        # A blank margin (cached pages whose frame is the thick outer rule beside the thin inner one the
        # baseline reaches), a fit three lines weaker than the baseline, or one that stops short of the
        # rules: the baseline stays.
        for kwargs in ({'text': 0.03}, {'text': 0.33, 'frame_lines': 4}, {'text': 0.33, 'lattice_x': (250, 1772)}):
            grid, calls = self._scan_original_with(2916, repaired_x=(236, 1787), baseline_lines=7, **kwargs)
            self.assertEqual(calls, [None], kwargs)
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '', kwargs)
            self.assertNotIn('lattice', grid['frame']['diagnostics'], kwargs)

    def test_original_2459_keeps_the_whole_last_column_on_the_original_page(self):
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(2459, allow_unlisted=True)
        with Image.open(path) as image:
            grid = original_grid.scan_original(image.convert('RGB'))
        xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual(diagnostics['repaired_axes'], 'x')
        self.assertEqual(diagnostics['mask_mode'], 'contrast')
        self.assertAlmostEqual(xs[0], 231.2, delta=6)
        self.assertAlmostEqual(xs[-1], 1747.0, delta=6)
        self.assertEqual(diagnostics['lattice']['valley_lines'], [7, 7])
        self.assertGreaterEqual(diagnostics['lattice']['text'], 0.08)

    CROSS = 'internal boundaries cross sustained ink with displaced clear valleys'
    NO_FRAME = 'contrast: no narrow horizontal frame strokes; absolute: no narrow horizontal frame strokes'

    def _crossing_frame_guided_columns(self, right):
        # The grid refitted inside the wrong frame crosses the text; the baseline's columns do not.
        return lambda bands: self.CROSS if abs(bands[0][2] - right) < 1 else None

    def test_original_522_keeps_a_well_supported_baseline_when_the_frame_finds_no_column_lines(self):
        # @522: the rule beside the 版心 is lost in the spine's shadow and the absolute mask offers
        # the shadow's edge instead, 0.78 small column outside the baseline's columns, which are
        # right (14 of 17 lines on valleys; 0 inside the frame). Refitting them inside that frame
        # crosses the text: the baseline's columns stay and the frame's verdict is void.
        grid, calls = self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700), baseline_lines=14,
                                               structure_test=self._crossing_frame_guided_columns(1700))
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'kept_baseline': [0, 14], 'frame_gap': 0.78})
        self.assertAlmostEqual(grid['bands'][0][2], 1646)
        self.assertAlmostEqual(grid['bands'][-1][0], 120)

    def test_original_the_baseline_is_kept_by_its_lines_only_when_the_frame_finds_few_of_its_own(self):
        # A baseline with few lines of its own, or a frame whose fit finds some, is not kept on that
        # evidence. The refit inside the wrong frame still crosses the text, so the baseline's columns
        # stand alone all the same: as the last resort, not as kept by evidence.
        for kwargs in ({'baseline_lines': 6}, {'baseline_lines': 14, 'frame_lines': 7}):
            with self.subTest(**kwargs):
                grid, calls = self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700),
                                                       structure_test=self._crossing_frame_guided_columns(1700), **kwargs)
                self.assertEqual(grid['frame']['diagnostics']['rescued'],
                                 {'baseline_only': kwargs['baseline_lines'], 'frame_rejected': self.CROSS})
                self.assertAlmostEqual(grid['bands'][0][2], 1646)

    def test_original_2052_baseline_slightly_outside_the_rules_yields_to_a_clearly_better_frame_fit(self):
        # @2052: the legacy lattice ends 0.24 small column outside both rules (into the 版心 and the
        # margin) with 9 of its 17 lines on valleys; the fit inside the measured frame reaches the rules
        # with 12. Under 0.3 small column that evidence moves the columns, not the gap alone.
        grid, calls = self._scan_original_with(2916, (251, 1772), (240, 1795), (252, 1772), baseline_lines=9, frame_lines=12)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertEqual(grid['frame']['diagnostics']['lattice'], {'overhang': 0.242, 'valley_lines': [9, 12]})
        self.assertEqual(grid['bands'][0][1:], [690, 1772, 2916])   # columns repaired, rows the legacy ones

    def test_original_baseline_slightly_outside_the_rules_stays_on_weaker_evidence(self):
        # Two more lines only, no line count of its own to compare with, or a fit that stops short of a
        # rule (it sits on a thick outer rule's frame, where the baseline may already be right).
        for kwargs in ({'baseline_lines': 10, 'frame_lines': 12}, {'frame_lines': 12},
                       {'baseline_lines': 9, 'frame_lines': 12, 'lattice_x': (300, 1700)}):
            grid, calls = self._scan_original_with(2916, (251, 1772), (240, 1795), (252, 1772), **kwargs)
            self.assertEqual(calls, [None], kwargs)
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '', kwargs)
            self.assertNotIn('lattice', grid['frame']['diagnostics'], kwargs)
            self.assertAlmostEqual(grid['bands'][0][2], 1795, msg=kwargs)

    def test_a_frame_on_thin_rules_lends_its_rows_to_a_repaired_grid(self):
        # The row lattice runs rule to rule (@540: so divided, its 24 lines fall on the gaps between the
        # text rows). @2052's legacy rows end 13px under the top rule at the right end of a page leaning
        # 43px; fitted to the ink they shrink from both rules, whose ink is no row boundary (@513: tops
        # 12-15px inside). Only a frame resting on thin rules lends its rows: on a thick one they would
        # lie outside the printed frame, and the legacy rows stay.
        for extents, top, bottom, rows in (((4, 5), 682, 2918, list(range(8))), (None, 690, 2950, None), ((4, 15), 690, 2950, None)):
            with self.subTest(extents=extents):
                grid, calls = self._scan_original_with(2950, (251, 1772), (240, 1811), (252, 1772), detail_best=True, extents=extents)
                self.assertEqual([call is None for call in calls], [True, False])
                self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
                self.assertEqual(grid['bands'][0][2], 1772)
                self.assertAlmostEqual(grid['bands'][0][1], top, delta=0.5)
                self.assertAlmostEqual(grid['bands'][-1][3], bottom, delta=0.5)
                self.assertEqual(grid['frame']['diagnostics'].get('frame_rows'), rows)
                # the glyphs are located on the rows the rules replace (the baseline's here), not on the rules'
                self.assertEqual(self.located[-1], [690] * 8)

    def test_a_blank_band_of_an_unrepaired_grid_takes_the_rows_of_a_thin_frame(self):
        # A band without text has no rows of its own to keep (@2686's blank bands at the end of a 集 kept
        # the legacy frame's bottom, 0.5 row below the rule, under the thick one). Where one band takes
        # the rules' rows, all do (@341: the two blank bands on the rule, a neighbour's bottom 17px
        # above it).
        import original_grid
        grid, calls = self._scan_original_with(2950, baseline_x=(252, 1772), repaired_x=(252, 1772), detail_best=True, extents=(4, 5))
        self.assertEqual(calls, [None])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
        self.assertAlmostEqual(grid['bands'][0][1], 682, delta=0.5)
        self.assertAlmostEqual(grid['bands'][-1][3], 2918, delta=0.5)
        self.assertEqual(grid['frame']['diagnostics']['frame_rows'], list(range(8)))   # a blank page: every band
        seen = []
        def one_blank(dark, box):
            seen.append(box)
            return 0.0 if len(seen) == 4 else 10 * original_grid.BLANK_BAND
        with patch.object(original_grid, 'band_text', one_blank):
            grid, calls = self._scan_original_with(2950, baseline_x=(252, 1772), repaired_x=(252, 1772), detail_best=True, extents=(4, 5))
        self.assertEqual(calls, [None])
        self.assertEqual(len(seen), 8)
        self.assertEqual(grid['frame']['diagnostics']['frame_rows'], list(range(8)))
        self.assertAlmostEqual(grid['bands'][0][1], 682, delta=0.5)
        with patch.object(original_grid, 'band_text', lambda dark, box: 10 * original_grid.BLANK_BAND):
            grid, calls = self._scan_original_with(2950, baseline_x=(252, 1772), repaired_x=(252, 1772), detail_best=True, extents=(4, 5))
        self.assertEqual(grid['bands'][0][1:], [690, 1772, 2950])   # text in every band: the legacy rows stay
        self.assertNotIn('frame_rows', grid['frame']['diagnostics'])
        grid, calls = self._scan_original_with(2950, baseline_x=(252, 1772), repaired_x=(252, 1772))
        self.assertEqual(grid['bands'][0][1:], [690, 1772, 2950])
        self.assertNotIn('frame_rows', grid['frame']['diagnostics'])

    def test_frame_rules_and_rule_rows(self):
        import original_grid
        top, bottom = original_grid.frame_rules({'top': {'extent': 4, 'score': 0.9}, 'bottom': {'extent': 9, 'score': 1.0}})
        self.assertEqual((top['extent'], bottom['extent']), (4, 9))
        text_line = {'top': {'extent': 6, 'score': 0.83}, 'bottom': {'extent': 38, 'score': 0.52}}   # @3075
        for frame in ({'top': {'extent': 4, 'score': 0.9}, 'bottom': {'extent': 15, 'score': 1.2}},
                      {'top': {'extent': 13, 'score': 1.2}, 'bottom': {'extent': 3, 'score': 0.9}},
                      None, {'top': {}, 'bottom': {}}, text_line):
            self.assertIsNone(original_grid.frame_rules(frame), frame)
        # Printed rules, thin or thick, still lend the lattice fitted inside the frame.
        thick = {'top': {'extent': 15, 'score': 1.2}, 'bottom': {'extent': 12, 'score': 1.2}}
        self.assertEqual(original_grid.printed_rules(thick), (thick['top'], thick['bottom']))
        # a weak but narrow line is a rule worn faint (@2160, one position, 0.44): its frame still competes
        faint = {'top': {'extent': 4, 'score': 0.9}, 'bottom': {'extent': 1, 'score': 0.44}}
        self.assertEqual(original_grid.printed_rules(faint), (faint['top'], faint['bottom']))
        for frame in (text_line, {'top': {'extent': 4, 'score': 0.9}, 'bottom': {'extent': 43, 'score': 0.51}}, None):
            self.assertIsNone(original_grid.printed_rules(frame), frame)
        rules = ({'a': 0.01, 'b': 400.0}, {'a': -0.005, 'b': 1700.0})
        for rule in rules: rule['extent'] = 4
        top, bottom = original_grid.rule_rows(rules, [200.0, 0, 600.0, 0], 1.7, 1.75)   # at the band's centre
        self.assertAlmostEqual(top, (0.01 * 400 / 1.7 + 400) * 1.75)
        self.assertAlmostEqual(bottom, (-0.005 * 400 / 1.7 + 1700) * 1.75)

    def test_crops_of_a_band_on_the_rules_begin_at_the_rules_inner_edge(self):
        # A band with the rules' rows begins and ends on a rule's centre line: its first and last crop
        # would carry half the rule to the recognizer (@2055: 菝 read 拔). The crops of such bands begin
        # and end at the rule's inner edge, 3px of the normalized page in; other bands are as they are.
        import original_crops
        page = Image.new('RGB', (2260, 2400), (235, 225, 200))
        draw = ImageDraw.Draw(page)
        for y in (200, 2196):   # the top and bottom rule, four pixels thick
            draw.rectangle([100, y, 2259, y + 3], fill=(40, 35, 30))
        draw.rectangle([1300, 240, 1340, 290], fill=(40, 35, 30))   # a glyph in band 0's first chunk
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'page.png'
            page.save(path)
            grid = {'bands': [[1160.0, 200.0, 2260.0, 2200.0], [0.0, 215.0, 1100.0, 2185.0]], 'blank_cells': [],
                    'large_rows': [[], []], 'frame': {'diagnostics': {'frame_rows': [0]}}}
            rgb, segs, crops, owners, skipped = original_crops.recognition_inputs(path, grid)
            self.assertEqual([seg[2] for seg in segs[:2]], [(1710.0, 206.0, 2260.0, 2194.0), (1160.0, 206.0, 1710.0, 2194.0)])
            self.assertEqual([seg[2] for seg in segs[2:]], [(550.0, 215.0, 1100.0, 2185.0), (0.0, 215.0, 550.0, 2185.0)])
            (crop,) = crops   # the chunk with the glyph, nothing of the rule in it
            self.assertGreater(float(np.asarray(crop)[:4].mean()), 200)
            grid['frame']['diagnostics']['frame_rows'] = []
            _, segs, _, _, _ = original_crops.recognition_inputs(path, grid)
            self.assertEqual(segs[0][2], (1710.0, 200.0, 2260.0, 2200.0))

    def test_band_text_ignores_rules_and_specks(self):
        import original_grid
        dark = np.zeros((300, 200))
        box = [10, 10, 190, 290]
        self.assertEqual(original_grid.band_text(dark, box), 0.0)
        dark[12:288, 100:103] = 1   # a rule running the height of the band
        dark[100:102, 50:52] = 1    # a speck
        dark[12:19, 20:180] = 1     # a fragment of a horizontal rule at the band's top edge
        self.assertEqual(original_grid.band_text(dark, box), 0.0)
        dark[100:130, 50:80] = 1    # a glyph
        self.assertGreater(original_grid.band_text(dark, box), original_grid.BLANK_BAND)

    def test_valleys_inside_a_measured_frame_need_ink_on_both_sides(self):
        # @764: in the blank bands left of the two that carry text the smoothed profile is zero between
        # the rules and has a local minimum every few dozen pixels; fitted as column lines they squeezed
        # the lattice to pitch 186 for a frame of 192. A valley between two columns of ink counts, one
        # beside a lone printed rule or out in the open does not.
        import original_grid, ocr_scan
        find = ocr_scan.segmentation.find_valleys
        prof = np.zeros(400)
        prof[95:105] = 0.12
        prof[200:212] = 0.2
        prof[216:228] = 0.2
        every = find(prof, 0.1)
        self.assertGreater(len(every), 5)
        self.assertEqual(original_grid.ink_flanked_valleys(find, 50)(prof, 0.1), [i for i in every if 212 <= i <= 215])
        with original_grid.detection_scale(1.7, frame_search=False):
            self.assertIsNot(ocr_scan.segmentation.find_valleys, find)
        self.assertIs(ocr_scan.segmentation.find_valleys, find)
        with original_grid.detection_scale(1.7):
            self.assertIs(ocr_scan.segmentation.find_valleys, find)

    def test_ridge_peaks_split_two_rules_joined_by_steep_paths(self):
        # @1794's bottom in the contrast mask: the thin rule (1.14), paths hopping across the paper
        # between (0.59-0.75) and the thick rule's flat top (1.19) form one run of ridge positions. Each
        # rule is a peak of its own and a thick rule's flat top is one; a bump lower than the valley next
        # to a higher neighbour is not a line.
        import original_frame
        best = np.full(30, -10.0)
        best[5:10] = [0.89, 1.13, 1.14, 1.03, 0.69]
        best[11:13] = [0.59, 0.59]
        best[14:17] = [0.72, 0.75, 0.74]
        best[17:30] = [0.97, 1.16, 1.17, 1.18, 1.18, 1.18, 1.18, 1.19, 1.18, 1.18, 1.16, 1.08, 0.81]
        run = [5, 6, 7, 8, 9, 11, 12, 14, 15, 16] + list(range(17, 30))
        self.assertEqual(original_frame.ridge_peaks(run, best), [7, 24])
        self.assertEqual(original_frame.ridge_peaks(run[11:], best), [24])
        self.assertEqual(original_frame.ridge_peaks(run[:5], best), [7])
        best[6:8] = [1.19, 1.19]   # two rules of one weight: the plateau counts once
        self.assertEqual(original_frame.ridge_peaks(run, best), [6, 24])
        # A lesser maximum counts only beside a stronger one, as a double rule's thin line beside its
        # thick one (@481: a faint crease in the paper 54px under the thick rule).
        far = np.full(70, -10.0)
        far[5:10] = [0.7, 1.0, 0.7, 0.1, 0.1]
        far[21:26] = [0.1, 0.5, 0.6, 0.5, 0.1]
        far[60:65] = [0.1, 0.5, 0.6, 0.5, 0.1]
        self.assertEqual(original_frame.ridge_peaks(list(range(5, 65)), far), [6, 23])

    def test_ridge_lines_take_no_path_steeper_than_any_printed_rule(self):
        # @1134: in the absolute mask a path at slope -0.08 hops across the thick bottom rule with core
        # 0.65 (the thin rule above it has 0.96); taken for a rule it became the frame's bottom, 1.1 rows
        # below the thin one. The steepest printed rule of every third page leans 0.05; the search
        # limit itself (0.08) is where such paths live.
        import original_frame
        for slope, found in ((0.05, True), (0.06, True), (0.08, False)):
            mask = np.zeros((600, 1130), np.uint8)
            xs = np.arange(200, 975)
            mask[np.rint(150 - slope * (xs - 587)).astype(int), xs] = 1
            lines = original_frame.ridge_lines(mask, 1130 * 0.18, 1130 * 0.86, False)
            self.assertEqual(bool(lines), found, slope)

    def test_a_bundle_is_a_double_rule(self):
        # @481's bottom in the absolute mask: two short steep paths (0.46, 0.35), the thin rule (0.81)
        # and the thick one (0.92). Ordered inner line first, a weak line chained into the bundle would
        # have been the frame's own rule (@522: a path leaning 100px across the page). A bundle is its
        # strongest line and the strongest of those a thin rule's distance inside it.
        import original_frame
        def line(y, score, extent=4):
            return {'a': 0.0, 'b': y, 'support': 0.9, 'flanks': [0.1, 0.0], 'score': score, 'extent': extent}
        lines = [line(1699.7, 0.46), line(1706.5, 0.35), line(1726.2, 0.81), line(1741.9, 0.92), line(1798.3, 0.47),
                 line(418.9, 1.18), line(435.9, 0.79), line(410.0, 0.5)]
        with patch.object(original_frame, 'ridge_lines', lambda mask, lo, hi, vertical, **tolerance: lines):
            tops, bottoms = original_frame.horizontal_bundles(np.zeros((1937, 1130), np.uint8), 1937, 1130)
        self.assertEqual([[l['y'] for l in b] for b in tops], [[435.9, 418.9]])
        self.assertEqual([[l['y'] for l in b] for b in bottoms], [[1726.2, 1741.9], [1798.3]])
        # the two maxima of one thick rule (@764: 1.19 three px apart) are one rule
        thick = [line(1738.0, 1.19, 3), line(1741.0, 1.19, 12), line(1724.0, 1.0)]
        with patch.object(original_frame, 'ridge_lines', lambda mask, lo, hi, vertical, **tolerance: thick):
            self.assertEqual([[l['y'] for l in b] for b in original_frame.horizontal_bundles(np.zeros((1937, 1130), np.uint8), 1937, 1130)[1]],
                             [[1724.0, 1738.0]])
        # the inner line is thin: the gap between the last two rows of text lies a thin rule's distance
        # inside the bottom rule (@3400: 0.49, a run of 13), so does a text row's gap above the thick
        # rule on @2160 (0.71, a run of 46); neither is the rule
        gap = [line(1669.9, 0.49, 13), line(1692.8, 0.86, 8), line(1695.8, 0.55, 13), line(1709.9, 0.85, 29),
               line(1731.9, 0.53, 6), line(1740.8, 0.52, 34)]
        with patch.object(original_frame, 'ridge_lines', lambda mask, lo, hi, vertical, **tolerance: gap):
            self.assertEqual([[l['y'] for l in b] for b in original_frame.horizontal_bundles(np.zeros((1937, 1130), np.uint8), 1937, 1130)[1]],
                             [[1692.8]])
        above = [line(1684.0, 0.71, 46), line(1704.0, 1.19, 11)]
        with patch.object(original_frame, 'ridge_lines', lambda mask, lo, hi, vertical, **tolerance: above):
            self.assertEqual([[l['y'] for l in b] for b in original_frame.horizontal_bundles(np.zeros((1937, 1130), np.uint8), 1937, 1130)[1]],
                             [[1704.0]])

    def test_side_rules_are_searched_over_the_span_the_frame_s_bundles_lend(self):
        # @1212: a cropped page's worn left rule holds together over the full height of the frame, thick
        # rules included, and comes apart between the thin ones (126px of unbroken trace against the 86
        # required there, 81 against 84). The span is each bundle's inner line, or the thick rule's own
        # run where that line is a lesser maximum of it (@1212); a bundle of thin rules of their own
        # (@2459, the faint rule beside the 版心) keeps the inner lines. The rules given bound the
        # search unless a span is passed.
        import original_frame
        seen = []
        def rules(mask, lo, hi, vertical, **tolerance):
            seen.append((lo, hi))
            return [{'a': 0.0, 'b': 180.0, 'support': 1.0, 'score': 1.0, 'flanks': [0.0, 0.0], 'extent': 4}]
        bottom = [{'y': 1726.2, 'score': 0.8, 'lesser': False}, {'y': 1741.9, 'score': 1.2, 'lesser': False}]
        tops = ([{'y': 435.9, 'score': 0.79, 'lesser': False}, {'y': 418.9, 'score': 1.18, 'lesser': False}],
                [{'y': 435.9, 'score': 0.79, 'lesser': True}, {'y': 418.9, 'score': 1.18, 'lesser': False}])
        self.assertEqual(original_frame.search_span(tops[0], bottom), (435.9, 1726.2))
        self.assertEqual(original_frame.search_span(tops[1], bottom), (418.9, 1726.2))
        mask = np.zeros((1937, 1130), np.uint8)
        with patch.object(original_frame, 'ridge_lines', rules):
            lefts, rights = original_frame.side_rules(mask, tops[1][0], bottom[0], span=original_frame.search_span(tops[1], bottom))
            self.assertEqual((len(lefts), len(rights)), (1, 0))
            self.assertAlmostEqual(lefts[0]['x'], 180.0)   # taken at the inner rules' mid-height
            original_frame.side_rules(mask, tops[0][0], bottom[0])
        self.assertEqual(len(seen), 2)
        self.assertAlmostEqual(seen[0][0], 418.9 + 1307.3 * 0.12)
        self.assertAlmostEqual(seen[0][1], 1726.2 - 1307.3 * 0.12)
        self.assertAlmostEqual(seen[1][0], 435.9 + 1290.3 * 0.12)

    def test_original_1134_764_2052_and_2686_keep_their_outer_frame_on_the_rules(self):
        # @1134: the two right bands' rows were refitted under a bottom rule 1.1 rows low and the last
        # row fell outside the grid; @764: valleys of the blank bands squeezed the lattice (left edge
        # 44px inside the rule); @2052: the baseline's outer lines lay 0.24 small column into the 版心,
        # its rows 13px under the top rule at the right end; @2686: the blank bands kept the legacy
        # frame's rows, 0.5 row below the rule.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right, axes, first_bottom, last_bottom in ((1134, 115.4, 1650, '', 2916, 2922),
                                                                  (764, 110, 1632, 'x', 2931, 2924),
                                                                  (2052, 122, 1632, 'x', 2934, 2911),
                                                                  (2686, 92, 1625, 'x', 2939, 2910)):
            path, _ = scan_source.resolve_source(page, allow_unlisted=True)
            with Image.open(path) as image:
                grid = original_grid.scan_original(image.convert('RGB'))
            xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], axes, page)
            self.assertAlmostEqual(xs[0], left, delta=6, msg=page)
            self.assertAlmostEqual(xs[-1], right, delta=6, msg=page)
            self.assertAlmostEqual(grid['bands'][0][3], first_bottom, delta=8, msg=page)
            self.assertAlmostEqual(grid['bands'][-1][3], last_bottom, delta=8, msg=page)
            self.assertEqual(grid['frame']['diagnostics'].get('frame_rows'), None if page == 1134 else list(range(8)), page)

    def test_original_1134_1794_and_1212_rest_their_frame_on_the_thin_rules(self):
        # @1134: the contrast mask has no left rule, and the absolute mask's bottom bundle began with a
        # path hopping across the thick rule; the thin rule was lost in the thick one's run.
        # @1794: steep paths join the thin rule to the thick one 11px below; the higher one alone was
        # kept and the frame dropped to the thick rule. @1212: a cropped page whose worn left rule is
        # found over the frame's whole height only.
        import original_frame, scan_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, right_corner, left_corner, left_x in ((1134, 2917, 2906, 123), (1794, 2884, 2908, 85), (1212, 2922, 2904, 108)):
            path, _ = scan_source.resolve_source(page, allow_unlisted=True)
            with Image.open(path) as image:
                width, height = image.size
                normalized = image.convert('RGB').resize((1130, round(height * 1130 / width)), Image.Resampling.BICUBIC)
                gray = np.asarray(normalized.convert('L'))
            sx, sy = width / gray.shape[1], height / gray.shape[0]
            # the hint is the legacy frame, as the scan passes it
            legacy = scan_grid.band_boxes(gray, gray.shape[1], gray.shape[0])
            hint = [legacy[-1][0], np.mean([b[1] for b in legacy]), legacy[0][2], np.mean([b[3] for b in legacy])]
            detail = {}
            frame = original_frame.find_frame(gray, hint, detail)
            self.assertLessEqual(detail['best']['bottom']['extent'], 9, page)
            quad = np.asarray(frame['quad'])
            bottom = quad[2:, 1] * sy
            self.assertAlmostEqual(bottom[0], right_corner, delta=6, msg=page)
            self.assertAlmostEqual(bottom[1], left_corner, delta=6, msg=page)
            self.assertAlmostEqual(quad[[0, 3], 0].mean() * sx, left_x, delta=6, msg=page)   # the left rule's mean x

    def test_original_1794_title_leaf_is_a_page_without_small_text(self):
        # 卯集上's title leaf had its bottom on the thick rule, 24px under the thin one, and passed
        # for a page with small text by the strokes of its seals: six cells in its two right bands, a
        # run of four (the OCR read the stamps as "10", "HOE", "国"). With its rows on the thin rules
        # the same strokes leave three cells in no run of two, and the title's own are large glyphs:
        # no small text, as @792 is. The detector keeps no rule for seals; a page with one is tagged by
        # hand. The leaf's frame itself is still found on the thin rules (the test above).
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(1794, allow_unlisted=True)
        with Image.open(path) as image:
            grid = original_grid.scan_original(image.convert('RGB'))
        self.assertEqual(grid['kind'], 'no_small_text')
        self.assertEqual(grid['bands'], [])

    def test_original_3190_and_3400_rest_their_frame_on_printed_rules(self):
        # @3190: the shade along the lower edge of the page (0.51) makes a frame a little taller than
        # the thin rules' own, so nearer the expected aspect, and it scored above it; the rows refitted
        # under it ended 1.9 rows low. A frame on lines weaker than any printed rule stands only when
        # no other does. @3400: the gap between the last two rows of text (0.49, a run of 13 positions)
        # is no thin rule inside the bottom rule. Both keep the legacy rows.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, last_bottom in ((3190, 2909.2), (3400, 2896.2)):
            path, _ = scan_source.resolve_source(page, allow_unlisted=True)
            with Image.open(path) as image:
                grid = original_grid.scan_original(image.convert('RGB'))
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '', page)
            self.assertNotIn('frame_rows', grid['frame']['diagnostics'], page)
            self.assertAlmostEqual(grid['bands'][-1][3], last_bottom, delta=1, msg=page)

    def test_rule_tilt_is_the_difference_between_the_side_rules_slopes(self):
        # Paper tilt moves both rules together and perspective by like amounts either way: no tilt. One
        # rule leaning on its own counts, whichever side and direction; @2958's frame leans 0.0335.
        import original_grid
        rect = [[100, 600], [1700, 600], [1700, 3000], [100, 3000]]
        self.assertEqual(original_grid.rule_tilt(rect), 0.0)
        self.assertAlmostEqual(original_grid.rule_tilt([[160, 600], [1810, 600], [1790, 3000], [140, 3000]]), 0.0)  # both lean alike
        self.assertAlmostEqual(original_grid.rule_tilt([[150, 600], [1750, 600], [1726, 3000], [174, 3000]]), 0.02)  # keystone
        self.assertAlmostEqual(original_grid.rule_tilt([[100, 600], [1700, 600], [1700, 3000], [52, 3000]]), 0.02)
        self.assertAlmostEqual(original_grid.rule_tilt([[100, 600], [1700, 600], [1748, 3000], [100, 3000]]), 0.02)
        self.assertAlmostEqual(original_grid.rule_tilt([[86.4, 627.8], [1625.6, 620.1], [1624.4, 2926.0], [9.1, 2926.8]]), 0.0331, places=4)

    def test_original_2958_keeps_the_columns_when_the_frame_s_side_rules_are_not_parallel(self):
        # @2958's geometry: the left rule leans 0.037 (the page's leans 0.0335) while the right one
        # stands, and the frame lies 0.56 small column outside the baseline's columns, whose bottom is
        # 2 rows low (12 of 17 lines on valleys; 0 inside the frame, though that reading is not what
        # decides). The grid refitted inside the frame would pass the ink check: the tilt voids the
        # frame's verdict before that, and the caller keeps the columns. Rows are still repaired.
        frame_x, baseline_x, tilt = (91, 1708), (108, 1704), 82 / (2918 - 682)
        gap = round((baseline_x[0] - (frame_x[0] - 41)) / (((frame_x[1]) - (frame_x[0] - 41)) / 16), 3)
        grid, calls = self._scan_original_with(3150, frame_x, baseline_x, frame_x, tilt=tilt, baseline_lines=12, frame_lines=0)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'y')
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'kept_baseline': [0, 12], 'frame_gap': gap,
                                                                  'rule_tilt': round(tilt, 4)})
        self.assertAlmostEqual(grid['bands'][0][2], 1704)
        self.assertAlmostEqual(grid['bands'][-1][0], 108)
        self.assertAlmostEqual(grid['bands'][0][3], 2916)
        # The tilt alone decides: the same frame is kept out of the columns when the baseline's own lines
        # are few, or when the fit inside it finds some (the readings are not what the rule stands on).
        for kwargs, kept in (({'baseline_lines': 9}, 9), ({'baseline_lines': 12, 'frame_lines': 7}, 12)):
            grid, calls = self._scan_original_with(3150, frame_x, baseline_x, frame_x, tilt=tilt, **kwargs)
            self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'y', kwargs)
            self.assertEqual(grid['frame']['diagnostics']['rescued']['kept_baseline'][1], kept, kwargs)
            self.assertAlmostEqual(grid['bands'][-1][0], 108, msg=kwargs)

    def test_original_a_kept_baseline_keeps_its_rows_from_a_frame_on_no_printed_rule(self):
        # @3075: the frame found in the spine's shadow leans (0.035), so the baseline's columns stay;
        # its bottom is a line of text 1.7 small rows above the rule, so its rows stay as well (the
        # frame's took the bottom of the page with them). On printed rules the rows are still repaired:
        # from thin rules rule to rule, from thick ones by the lattice fitted inside the frame.
        frame_x, baseline_x, tilt = (91, 1708), (108, 1704), 82 / (2918 - 682)
        for kwargs, axes, bottom, frame_rows, prepared in (
                ({'rule_scores': (1.0, 0.52)}, '', 3150, None, [True]),
                ({'extents': (3, 3)}, 'y', 2918, list(range(8)), [True, False]),
                ({}, 'y', 2916, None, [True, False])):
            with self.subTest(**kwargs):
                grid, calls = self._scan_original_with(3150, frame_x, baseline_x, frame_x, tilt=tilt, baseline_lines=12,
                                                       frame_lines=0, detail_best=True, **kwargs)
                self.assertEqual([call is None for call in calls], prepared)
                self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], axes)
                self.assertEqual(grid['frame']['diagnostics'].get('frame_rows'), frame_rows)
                self.assertAlmostEqual(grid['bands'][0][3], bottom, delta=0.5)
                self.assertAlmostEqual(grid['bands'][-1][0], 108)

    def test_frame_off_rules_reads_a_frame_against_the_nearest_measured_pair(self):
        # In small rows, the farther of the frame's top and bottom; the nearest pair counts; none
        # without a pair.
        import original_grid
        line = lambda y: {'a': 0.0, 'b': y}
        pair = lambda top, bottom: ([line(top)], [line(bottom)])
        frame = {'top': line(100.0), 'bottom': line(1300.0)}
        self.assertEqual(original_grid.frame_off_rules(frame, [pair(100.0, 1300.0)], 500.0), 0.0)
        self.assertAlmostEqual(original_grid.frame_off_rules({'top': line(100.0), 'bottom': line(1200.0)}, [pair(100.0, 1300.0)], 500.0), 2.0)
        self.assertAlmostEqual(original_grid.frame_off_rules({'top': line(200.0), 'bottom': line(1300.0)}, [pair(100.0, 1300.0)], 500.0), 2.0)
        self.assertAlmostEqual(original_grid.frame_off_rules(frame, [pair(104.0, 1335.0), pair(300.0, 1200.0)], 500.0), 35 / (1231 / 24))
        self.assertIsNone(original_grid.frame_off_rules(frame, [], 500.0))

    def test_original_a_kept_baseline_takes_no_rows_from_a_frame_off_the_page_s_rules(self):
        # @3512: the frame's columns are not the printed ones (kept by the baseline's lines), and its
        # bottom is a line of text 1.6 small rows above the rule, narrow enough to pass for a thin
        # one. Printed alone it lent its rows, and the bottom of the page moved up with them; where
        # the contrast mask measures the page's rules, a frame more than half a row off them is not
        # resting on them and lends none: the baseline's rows stand. Within half a row it lends as before.
        sx = 1893 / 1130
        line = lambda y: {'a': 0.0, 'b': y / sx, 'y': y / sx, 'support': 1.0, 'score': 1.0, 'extent': 3, 'lesser': False}
        frame_x, baseline_x, tilt = (91, 1708), (108, 1704), 82 / (2918 - 682)
        for name, bottom_y, axes, bottom, frame_rows in (
                ('1.7 rows above the bottom rule', 2766, '', 3150, None),
                ('within half a row of the rules', 2900, 'y', 2918, list(range(8)))):
            with self.subTest(name=name):
                import original_frame
                zeros = np.zeros((int(3280 / sx), 1130), np.uint8)
                with patch.object(original_frame, 'ink_mask', lambda gray, mode, delta=18: zeros), \
                        patch.object(original_frame, 'horizontal_bundles',
                                     lambda mask, H, W: ([[line(682)]], [[line(bottom_y)]])):
                    grid, calls = self._scan_original_with(3150, frame_x, baseline_x, frame_x, tilt=tilt, baseline_lines=12,
                                                           frame_lines=0, detail_best=True, extents=(3, 3))
                diagnostics = grid['frame']['diagnostics']
                self.assertEqual(diagnostics['rescued']['kept_baseline'], [0, 12])
                self.assertEqual(diagnostics['repaired_axes'], axes)
                self.assertEqual(diagnostics.get('frame_rows'), frame_rows)
                self.assertAlmostEqual(grid['bands'][0][3], bottom, delta=0.5)
                if frame_rows is None:
                    self.assertGreater(diagnostics['rescued']['frame_off_rules'], 1)
                else:
                    self.assertNotIn('frame_off_rules', diagnostics['rescued'])

    def test_original_3512_keeps_the_baseline_s_rows_when_the_frame_is_off_the_page_s_rules(self):
        # The frame is found in the 版心's shadow: its left rule lies in the first column (the
        # baseline's columns are kept by their lines, 10 of 17 on valleys) and its bottom is a line of
        # text 1.6 small rows above the bottom rule, narrow enough to pass for a thin one. Its rows
        # took the bottom of the page up with them (a row of 87px to the rules' 94). The contrast mask
        # measures the page's rules 1.7 rows below the frame's bottom: the frame lends no rows, and
        # the baseline's rows stand.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(3512, allow_unlisted=True)
        with Image.open(path) as image:
            image = image.convert('RGB')
            grid = original_grid.scan_original(image)
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual(diagnostics['rescued']['kept_baseline'], [0, 10])
        self.assertGreater(diagnostics['rescued']['frame_off_rules'], 1)
        self.assertEqual((diagnostics['repaired_axes'], diagnostics.get('frame_rows')), ('', None))
        # the baseline's own rows: on the rules at the middle, 8px under the bottom rule at the right
        self.assertAlmostEqual(np.mean([band[1] for band in grid['bands']]), 648, delta=5)
        self.assertAlmostEqual(np.mean([band[3] for band in grid['bands']]), 2907, delta=5)
        xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
        self.assertAlmostEqual(xs[0], 87, delta=4)
        self.assertAlmostEqual(xs[-1], 1598, delta=4)

    def test_original_3520_keeps_the_baseline_s_rows_when_the_frame_is_off_the_page_s_rules(self):
        # The same page as @3512: the frame leans (0.033), so the baseline's columns stay, and its
        # bottom is 0.8 small row above the bottom rule; printed and thin, it lent its rows (a row of
        # 90px to the rules' 93) and the bottom of the page moved up with them.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(3520, allow_unlisted=True)
        with Image.open(path) as image:
            image = image.convert('RGB')
            grid = original_grid.scan_original(image)
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual(diagnostics['rescued']['kept_baseline'], [2, 14])
        self.assertTrue(0.5 < diagnostics['rescued']['frame_off_rules'] < 1)
        self.assertEqual((diagnostics['repaired_axes'], diagnostics.get('frame_rows')), ('', None))
        self.assertAlmostEqual(np.mean([band[1] for band in grid['bands']]), 666, delta=6)
        self.assertAlmostEqual(np.mean([band[3] for band in grid['bands']]), 2903, delta=6)
        xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
        self.assertAlmostEqual(xs[0], 108.5, delta=4)
        self.assertAlmostEqual(xs[-1], 1645, delta=4)

    def test_original_a_parallel_frame_still_moves_the_columns_however_few_lines_its_fit_finds(self):
        # @616: the frame is right and its fit reads 0 of 17 lines on valleys (the valley fit inside
        # it lands more than half a pitch from the rules, is discarded, and the frame is divided
        # evenly, which happens to be right), the baseline reads 11 and lies 0.32 small column outside
        # the frame: the columns follow the frame. Nor does a baseline that agrees with a tilting frame
        # need rescuing, and a frame just re-selected by column-line evidence keeps its verdict.
        frame_x, baseline_x, tilt = (91, 1708), (108, 1704), 82 / (2918 - 682)
        grid, calls = self._scan_original_with(2916, (236, 1787), (204, 1818), (236, 1787), baseline_lines=11)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertAlmostEqual(grid['bands'][-1][0], 236)
        grid, calls = self._scan_original_with(3150, frame_x, baseline_x, frame_x, tilt=0.005, baseline_lines=12)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'xy', 'a keystone within 0.02')
        self.assertNotIn('rescued', grid['frame']['diagnostics'])
        self.assertAlmostEqual(grid['bands'][-1][0], 91)
        grid, calls = self._scan_original_with(2916, frame_x, (60, 1700), frame_x, tilt=tilt, baseline_lines=12)
        self.assertEqual(calls, [None], 'a baseline within half a column of the rules')
        self.assertNotIn('rescued', grid['frame']['diagnostics'])
        reselected = [[91, 682], [1708, 682], [1708, 2918], [9, 2918]]
        grid, calls = self._scan_original_with(2916, frame_x, baseline_x, repaired_x=(50, 1708), reselect=reselected)
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertNotIn('rescued', grid['frame']['diagnostics'])

    def test_original_481_takes_a_decisive_alternative_frame_when_the_grid_inside_the_chosen_one_fails(self):
        # @481: the right rule lies in the shadow at the paper's edge and the chosen frame ends
        # 0.76 small column past the baseline's columns. Of the other frames on the same top and
        # bottom rules, the one ending at the inner rule reaches both rules with 13 of 17 lines on
        # valleys and clear boundaries; one more has 14 lines but stops short of the left rule, the
        # rest are weak. The chosen frame is among them (12 lines here) and never runs against itself.
        import original_frame
        alternates = [(276, 1853, 682, 2918), (244, 1778, 682, 2918), (271, 1782, 682, 2918), (244, 1853, 682, 2918)]
        alt_lines = {(165, 1106): 12, (146, 1061): (14, False), (162, 1064): 13, (146, 1106): 0}
        grid, calls = self._scan_original_with(2916, (276, 1853), (283, 1777), (276, 1853), baseline_lines=14,
                                               alternates=alternates, alt_lines=alt_lines, detail_best=True,
                                               structure_test=self._crossing_frame_guided_columns(1853))
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'valley_lines': [[162, 1064, 13, True],
                                                                                     [146, 1106, 0, True], [146, 1061, 14, False]]})
        self.assertAlmostEqual(grid['frame']['quad'][1][0], 1782 - 3 * 1893 / 1130, delta=1)
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
        self.assertAlmostEqual(grid['bands'][0][2], 1777)

    def test_original_an_alternative_frame_must_be_decisive(self):
        # @522: the frame on the inner rules has 10 lines against 7 for the one keeping the outer
        # rule: not decisive, so no frame replaces the chosen one; nine lines with no rival are too
        # few. With a weak baseline as well the page stays rejected; a sound one stands alone.
        import original_frame
        for alt_lines in ({(66, 983): 10, (66, 1015): 7}, {(66, 983): 9}):
            kwargs = dict(baseline_lines=5, detail_best=True, alternates=[(110, 1646, 682, 2918), (110, 1700, 682, 2918)],
                          alt_lines=alt_lines, structure_test=self._crossing_frame_guided_columns(1700))
            with self.subTest(alt_lines=alt_lines):
                grid, calls = self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700), **kwargs)
                self.assertEqual(grid['frame']['diagnostics']['rescued'], {'baseline_only': 5, 'frame_rejected': self.CROSS})
                self.assertEqual(grid['frame']['diagnostics']['mask_mode'], 'baseline')
                self.assertAlmostEqual(grid['bands'][0][2], 1646)
                with self.assertRaisesRegex(original_frame.Reject, self.CROSS):
                    self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700), no_baseline=True, **kwargs)

    def test_original_the_rescued_frame_s_fit_decides_whether_the_baseline_yields(self):
        # After the rescue the baseline is judged against the new frame by the new frame's fit: an
        # inset baseline with 9 lines gives way to a fit with 13 that reaches the rescued rules.
        import original_frame
        alternates = [(271, 1782, 682, 2918)]
        grid, calls = self._scan_original_with(2916, (276, 1853), (300, 1740), (276, 1853), baseline_lines=9, alternates=alternates,
                                               alt_lines={(162, 1064): 13}, detail_best=True,
                                               structure_test=self._crossing_frame_guided_columns(1853))
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertEqual(grid['frame']['diagnostics']['lattice']['valley_lines'], [9, 13])
        self.assertAlmostEqual(grid['bands'][0][2], 1782 - 3 * 1893 / 1130, delta=1)
        self.assertAlmostEqual(grid['bands'][-1][0], 271 + 3 * 1893 / 1130, delta=1)

    def test_original_the_columns_are_rebuilt_inside_a_rescued_frame_after_a_reselection(self):
        # The frame was re-selected, its grid still crossed the text, and a decisive alternative frame
        # took over: the baseline's horizontal verdict was passed against frames it never saw, so the
        # columns are rebuilt inside the rescued one whatever the gap, as before the fallback existed.
        reselected = [[236, 682], [1787, 682], [1787, 2918], [236, 2918]]
        grid, calls = self._scan_original_with(2916, reselect=reselected, repaired_x=(268, 1785), baseline_lines=10,
                                               alternates=[(271, 1782, 682, 2918)], alt_lines={(162, 1064): 13}, detail_best=True,
                                               structure_test=self._crossing_frame_guided_columns(1785))
        self.assertEqual([call is None for call in calls], [True, False, False])
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], 'x')
        self.assertEqual(grid['frame']['diagnostics']['rescued']['valley_lines'], [[162, 1064, 13, True]])
        self.assertAlmostEqual(grid['bands'][0][2], 1782 - 3 * 1893 / 1130, delta=2)
        self.assertNotAlmostEqual(grid['bands'][0][2], 1757, delta=5)

    def test_original_522_1434_481_follow_the_text_when_the_frame_sits_on_a_shadow_edge(self):
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right, kind in ((522, 99.6, 1647.0, 'kept_baseline'), (1434, 102.0, 1652.0, 'kept_baseline'),
                                        (481, 286.0, 1799.0, 'valley_lines')):
            with self.subTest(page=page):
                path, _ = scan_source.resolve_source(page, allow_unlisted=True)
                with Image.open(path) as image:
                    grid = original_grid.scan_original(image.convert('RGB'))
                xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
                self.assertIn(kind, grid['frame']['diagnostics']['rescued'])
                self.assertAlmostEqual(xs[0], left, delta=6)
                self.assertAlmostEqual(xs[-1], right, delta=6)

    def test_original_2958_and_616_follow_the_parallel_rules_on_the_original_pages(self):
        # @2958: the left rule beside the 版心 is a dashed line fainter than every contrast mask (it
        # shows at 10 levels only); the absolute mask takes the shadow's edge for it, a line tilting
        # 77px over the page. The baseline's columns are right and stay; the rows are fitted inside the
        # frame's top and bottom rules. @616: a parallel frame whose fit reads no valley is still right.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right, repaired, rescued in (
                (2958, 103.0, 1622.0, 'y', {'kept_baseline': [0, 12], 'frame_gap': 0.561, 'rule_tilt': 0.0331}),
                (616, 99.0, 1619.0, 'x', None)):
            with self.subTest(page=page):
                path, _ = scan_source.resolve_source(page, allow_unlisted=True)
                with Image.open(path) as image:
                    grid = original_grid.scan_original(image.convert('RGB'))
                xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
                diagnostics = grid['frame']['diagnostics']
                self.assertEqual(diagnostics['repaired_axes'], repaired)
                self.assertEqual(diagnostics.get('rescued'), rescued)
                self.assertAlmostEqual(xs[0], left, delta=2)
                self.assertAlmostEqual(xs[-1], right, delta=2)

    NO_TEXT = 'no coherent small-text sequence after excluding large glyphs and page rules'

    def test_original_page_without_small_text_is_reported_not_rejected(self):
        # A blank leaf, an endpaper or a 部封面 has nothing to align: the final gate's reading (three
        # small cells, @363; or seven in no run of two) is reported as a page without small text
        # instead of a failure.
        for small in ((3, 2), (7, 1)):
            with self.subTest(small=small):
                grid, calls = self._scan_original_with(2916, structure_test=lambda bands: self.NO_TEXT, small=small)
                self.assertEqual((grid['kind'], grid['reason']), ('no_small_text', self.NO_TEXT))
                self.assertEqual((grid['bands'], grid['blank_cells'], grid['large_rows'], grid['rings']), ([], [], [], []))
                self.assertEqual((grid['width'], grid['height']), (1893, 3280))

    def test_original_page_without_small_text_is_reported_whatever_check_stops_it(self):
        # Refitted columns that stop short of the measured frame (@556's check): no small text, so
        # the page is reported rather than failed; with text the check still rejects where there is
        # no baseline to stand in (with one, its columns do cover the frame and are used).
        import original_frame
        grid, calls = self._scan_original_with(2916, (236, 1787), (300, 1757), (300, 1500), small=(3, 2))
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertTrue(grid['kind'] == 'no_small_text' and grid['reason'].startswith('字格未覆盖实测版框'), grid)
        with self.assertRaisesRegex(original_frame.Reject, '字格未覆盖实测版框'):
            self._scan_original_with(2916, (236, 1787), (300, 1757), (300, 1500), small=(73, 8), no_baseline=True)
        grid, calls = self._scan_original_with(2916, (236, 1787), (300, 1757), (300, 1500), small=(73, 8))
        self.assertEqual(grid['frame']['diagnostics']['rescued']['frame_rejected'][:9], '字格未覆盖实测版框')
        self.assertAlmostEqual(grid['bands'][0][2], 1757)

    def test_original_page_with_small_text_still_fails_when_its_grid_crosses_the_text(self):
        # The refit inside the wrong frame and the baseline's own columns both cross: no grid holds,
        # dense page or not.
        import original_frame
        for dense in (False, True):
            with self.subTest(dense=dense), self.assertRaisesRegex(original_frame.Reject, self.CROSS):
                self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700),
                                         structure_test=lambda bands: self.CROSS, small=(73, 8), dense=dense)

    def test_original_title_page_stopped_before_the_final_gate_is_reported_by_its_large_rows(self):
        # @1154: strokes of the title read as twelve small cells in runs of five, so the gate's own
        # measure would pass them; stopped earlier for a repair without parallel small-text columns,
        # the page is known by large rows in six of its eight bands beside a dozen small cells.
        large = ([0, 1] * 6, [0, 1] * 6, [0, 1] * 4, [], [0, 1], [0, 1], [], [])
        stopped = lambda bands: {'reject_reason': None, 'paired_rows': 2}
        grid, calls = self._scan_original_with(2916, (236, 1787), (300, 1757), (236, 1787), small=(12, 5), large_rows=large,
                                               structure_test=stopped, inked=True)
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['kind'], 'no_small_text')
        self.assertEqual(grid['reason'], '版框横向修正缺少平行小字列支持')

    def test_original_a_page_with_a_dozen_small_cells_is_a_title_page_only_with_large_rows_across_the_page(self):
        # Text is present, or the large rows sit in fewer than three bands (a short page: its text
        # and its headwords share the first column or two, @1406): not a page without small text.
        # The refit without parallel small-text columns is dropped for the baseline's, which pass the
        # ink check; when those cross the text as well, the rejection stands.
        import original_frame
        large = ([0, 1] * 6, [0, 1] * 6, [0, 1] * 4, [], [0, 1], [0, 1], [], [])
        for kwargs in ({'small': (73, 8), 'large_rows': large}, {'small': (12, 5), 'large_rows': None},
                       {'small': (20, 7), 'large_rows': ([0, 1] * 7, [0, 1] * 7, [], [], [], [], [], [])}):
            with self.subTest(**kwargs):
                grid, calls = self._scan_original_with(2916, (236, 1787), (300, 1757), (236, 1787),
                                                       structure_test=lambda bands: {'reject_reason': None, 'paired_rows': 2},
                                                       inked=True, **kwargs)
                self.assertIsNone(grid.get('kind'))
                self.assertTrue(grid['frame']['diagnostics']['rescued']['frame_rejected'].startswith('版框横向修正缺少平行小字列支持'))
                self.assertAlmostEqual(grid['bands'][0][2], 1757)
                with self.assertRaisesRegex(original_frame.Reject, self.CROSS):
                    self._scan_original_with(2916, (236, 1787), (300, 1757), (236, 1787),
                                             structure_test=lambda bands: self.CROSS if abs(bands[0][2] - 1757) < 1
                                             else {'reject_reason': None, 'paired_rows': 2}, inked=True, **kwargs)

    def test_original_a_page_dense_with_small_text_is_never_one_without(self):
        # @3072: the frame's left rule stands inside the first column, 0.61 small column outside the
        # baseline's columns, and the refit inside it crosses the text. The grid there shows thirteen
        # small cells in runs beside large rows in six bands and reads as a 部封面, though the page
        # carries 1929 strokes of small text: with text present the rejection stands, and the
        # baseline's twelve lines keep their columns as on @522. Three small cells in no run of two
        # (a blank leaf's reading) are not taken for a blank leaf either.
        for small, rows in (((13, 5), ([0, 1] * 6, [0, 1] * 6, [0, 1] * 4, [], [0, 1], [0, 1], [], [])), ((3, 2), None)):
            with self.subTest(small=small):
                kwargs = dict(small=small, large_rows=rows, baseline_lines=12, structure_test=self._crossing_frame_guided_columns(1785))
                grid, calls = self._scan_original_with(2916, (236, 1787), (200, 1757), (268, 1785), dense=True, **kwargs)
                self.assertEqual(grid['frame']['diagnostics']['rescued'], {'kept_baseline': [0, 12], 'frame_gap': 0.371})
                self.assertAlmostEqual(grid['bands'][0][2], 1757)
                self.assertAlmostEqual(grid['bands'][-1][0], 200)
                grid, calls = self._scan_original_with(2916, (236, 1787), (200, 1757), (268, 1785), **kwargs)
                self.assertEqual((grid['kind'], grid['reason']), ('no_small_text', self.CROSS))

    def test_original_dense_small_text_is_judged_by_the_strokes_in_the_centre_of_the_page(self):
        # A 部封面 has at most a few hundred pieces of ink the size of a small character's stroke
        # (@1460: 326), a text page a thousand and more (@2995: 1398); 700 lies between. Strokes of
        # large characters and ink in the margins do not count.
        import original_grid
        page = np.full((1957, 1130), 255, np.uint8)

        def strokes(count, top, left, height=8, width=4, pitch=14):
            for i in range(count):
                x, y = left + (i % 100) * 9, top + (i // 100) * pitch
                page[y:y + height, x:x + width] = 60

        strokes(650, 200, 100)
        self.assertFalse(original_grid.dense_small_text(page))
        strokes(100, 400, 100)
        self.assertTrue(original_grid.dense_small_text(page))
        page[:] = 255
        strokes(800, 0, 100)   # the top five per cent only
        self.assertFalse(original_grid.dense_small_text(page))
        page[:] = 255
        strokes(900, 200, 100, width=1)   # one-pixel specks
        self.assertFalse(original_grid.dense_small_text(page))
        page[:] = 255
        strokes(900, 200, 100, height=60, pitch=70)   # nine rows of large characters
        self.assertFalse(original_grid.dense_small_text(page))

    def test_original_without_a_deciding_frame_the_baseline_s_columns_stand_alone(self):
        # @3080, @3088, @3118: the chosen frame's fit finds no valley to stand on, no other frame is
        # decisive, and the baseline's own lines are too few to keep it by evidence (8, 6 and 9). The
        # refit inside the wrong frame crosses the text; the baseline's columns pass the same ink and
        # small-text checks on their own and are used, marked as the last resort.
        import original_frame
        grid, calls = self._scan_original_with(2916, (39, 1700), (120, 1646), (39, 1700), baseline_lines=8,
                                               structure_test=self._crossing_frame_guided_columns(1700))
        self.assertEqual([call is None for call in calls], [True, False])
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'baseline_only': 8, 'frame_rejected': self.CROSS})
        self.assertEqual(grid['frame']['diagnostics']['mask_mode'], 'baseline')
        self.assertAlmostEqual(grid['bands'][0][2], 1646)
        self.assertAlmostEqual(grid['bands'][-1][0], 120)

    def test_original_page_without_any_frame_grids_by_the_baseline_s_columns(self):
        # @3075: no frame in either mask, and neither an endpaper nor a cover. The baseline's columns
        # stand alone; without them the page stays rejected.
        import original_frame
        grid, calls = self._scan_original_with(2916, no_frame=True)
        self.assertEqual(calls, [None])
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'baseline_only': None, 'frame_rejected': self.NO_FRAME})
        self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
        self.assertAlmostEqual(grid['bands'][0][2], 1757)
        with self.assertRaisesRegex(original_frame.Reject, 'no narrow horizontal frame strokes'):
            self._scan_original_with(2916, no_frame=True, no_baseline=True)

    def test_original_3072_3075_3080_3088_and_3118_grid_by_the_baseline_s_columns_on_the_original_pages(self):
        # 06_巳集: the rule beside the 版心 is lost or wrong and no other frame is decisive. @3072
        # reads as a 部封面 inside the wrong frame (thirteen small cells beside large rows in six
        # bands) though 1929 strokes of small text cover the page; its baseline's twelve lines keep
        # their columns, and the frame now found agrees with them. @3075's frame is found in the
        # spine's shadow: its side rules lean, its bottom is a line of text; the baseline's columns
        # and rows stay. On @3080 the baseline's own lines are too few to keep it by evidence and its
        # columns stand alone; on @3088 and @3118 the frame agrees with the baseline.
        import original_grid, original_frame, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, left, right, rescued in ((3072, 93.0, 1653.0, None), (3075, 229.8, 1773.0, 'kept_baseline'),
                                           (3080, 103.2, 1623.0, 'baseline_only'), (3088, 79.9, 1635.0, None),
                                           (3118, 114.3, 1633.0, None)):
            with self.subTest(page=page):
                path, _ = scan_source.resolve_source(page, allow_unlisted=True)
                with Image.open(path) as image:
                    grid = original_grid.scan_original(image.convert('RGB'))
                if rescued:
                    self.assertIn(rescued, grid['frame']['diagnostics']['rescued'], grid.get('reason'))
                else:
                    self.assertNotIn('rescued', grid['frame']['diagnostics'])
                self.assertEqual(grid['frame']['diagnostics']['repaired_axes'], '')
                self.assertNotIn('frame_rows', grid['frame']['diagnostics'])
                xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
                self.assertAlmostEqual(xs[0], left, delta=6)
                self.assertAlmostEqual(xs[-1], right, delta=6)
    def _completion_page(self, left, separators, implausible=False, unprinted=False, bottom_y=2918):
        """The contrast mask's top and bottom rules, and the side rules either mask finds, for a page
        whose rule beside the 版心 is not in the scan: left rules and right separators as (x, score) in
        page pixels. implausible: no frame of these rules has a plausible width. unprinted: the top rule
        is neither narrow nor strong. bottom_y: where the bottom rule lies."""
        from contextlib import ExitStack
        import original_frame
        sx = 1893 / 1130
        line = lambda y: {'a': 0.0, 'b': y / sx, 'y': y / sx, 'support': 1.0, 'score': 1.0, 'extent': 3, 'lesser': False}
        rule = lambda x, score: {'a': 0.0, 'b': x / sx, 'x': x / sx, 'support': score, 'flanks': [0.0, 0.0],
                                 'score': score, 'extent': 3}
        top, bottom = line(682), line(bottom_y)
        if unprinted:
            top = {**top, 'extent': 40, 'score': 0.3}
        bundles = ([[top]], [[bottom]])

        def candidate_frame(l, r, top_bundle, bottom_bundle, mask, support_mask, H, W):
            if implausible:
                return None
            return {'top': top_bundle[0], 'bottom': bottom_bundle[0], 'left': l, 'right': r, 'aspect': 1.4, 'score': 3.0,
                    'horizontal_support': [1.0, 1.0], 'partner': False, 'height': bottom['y'] - top['y'],
                    'width': r['x'] - l['x'], 'top_bundle': top_bundle, 'bottom_bundle': bottom_bundle}

        stack = ExitStack()
        for name, value in (('ink_mask', lambda gray, mode, delta=18: np.zeros(gray.shape, np.uint8)),
                            ('horizontal_bundles', lambda mask, H, W: bundles),
                            ('side_rules', lambda ink, top_, bottom_, span=None, **_: ([rule(*v) for v in left], [rule(*v) for v in separators])),
                            ('candidate_frame', candidate_frame)):
            stack.enter_context(patch.object(original_frame, name, value))
        return stack

    def test_original_a_frame_is_completed_where_its_missing_side_rule_stood(self):
        # @2995: the right inner rule is not in the scan. No baseline; the frame found pairs the true top
        # and bottom rules with the column separator 1.5 small columns inside the text, and the grid
        # refitted there crosses it. The side is swept over every plausible width from the left rule: at
        # one position clearly the most of the 17 lines sit on ink valleys (15 against 5 elsewhere), and
        # the frame completed there is assembled under every check, its rows on the rules.
        sx = 1893 / 1130
        right, other = 1787 / sx - 3, 1750 / sx - 3      # completed positions less the corners' inset

        def lattice(left, r):
            # the left rule's own completion, and a lesser one for a separator taken for a left rule
            peak, x = (15, right) if abs(left - (236 / sx + 3)) < 1 else (13, other)
            return peak if abs(r - x) <= 8 else 5

        with self._completion_page(((236, 1.0), (300, 0.8)), ((1646, 0.9),)):
            grid, calls = self._scan_original_with(
                2916, no_baseline=True, lattice_test=lattice,
                structure_test=lambda bands: self.CROSS if abs(bands[0][2] - 1785) < 1 else None)
        diagnostics = grid['frame']['diagnostics']
        completed = diagnostics['rescued']['completed']
        self.assertEqual((completed['side'], completed['valley_lines'], completed['elsewhere']), ('right', 15, 5))
        self.assertAlmostEqual(completed['x'], 1787 / sx, delta=12)
        self.assertEqual((diagnostics['mask_mode'], diagnostics['repaired_axes']), ('contrast', 'xy'))
        self.assertEqual(diagnostics['frame_rows'], list(range(8)))
        self.assertAlmostEqual(grid['bands'][0][2] / sx, completed['x'], delta=6)
        self.assertAlmostEqual(grid['bands'][-1][0] / sx, 236 / sx, delta=6)

    def test_original_a_frame_is_completed_only_where_the_column_lines_clearly_decide(self):
        # No contrast rules to stand on, a peak short of ten lines, one with a rival half a small column
        # away, a completed frame of implausible width, rules of a height no frame of this page has, or
        # an unprinted rule: nothing is completed, and the page reports what stopped it (no frame). A
        # completed frame whose refitted grid crosses the text is rejected for that.
        import original_frame
        sx = 1893 / 1130
        right = 1787 / sx - 3
        with self.subTest(name='no contrast rules'):
            with self.assertRaisesRegex(original_frame.Reject, self.NO_FRAME):
                self._scan_original_with(2916, no_baseline=True, no_frame=True)
        for name, lattice, implausible, unprinted, bottom_y in (
                ('nine lines', lambda l, r: 9 if abs(r - right) <= 8 else 5, False, False, 2918),
                ('a rival half a small column away', lambda l, r: 15 if abs(r - right) <= 8 else 12, False, False, 2918),
                ('implausible width', lambda l, r: 15 if abs(r - right) <= 8 else 5, True, False, 2918),
                # a decisive peak inside the sweep's range for the short pair: only the height stops it
                ('rules of an implausible height', lambda l, r: 15 if abs(r - (236 / sx + 584)) <= 8 else 5, False, False, 2100),
                ('an unprinted top rule', lambda l, r: 15 if abs(r - right) <= 8 else 5, False, True, 2918)):
            with self.subTest(name=name):
                with self._completion_page(((236, 1.0),), ((1646, 0.9),), implausible=implausible, unprinted=unprinted,
                                           bottom_y=bottom_y):
                    with self.assertRaisesRegex(original_frame.Reject, self.NO_FRAME):
                        self._scan_original_with(2916, no_baseline=True, no_frame=True, lattice_test=lattice)
        with self.subTest(name='the completed grid crosses the text'):
            with self._completion_page(((236, 1.0),), ((1646, 0.9),)):
                with self.assertRaisesRegex(original_frame.Reject, self.CROSS):
                    self._scan_original_with(
                        2916, no_baseline=True, no_frame=True, lattice_test=lambda l, r: 15 if abs(r - right) <= 8 else 5,
                        structure_test=lambda bands: self.CROSS)

    def test_original_a_left_rule_missing_from_the_scan_is_completed_from_the_right_one(self):
        # A left page whose rule beside the 版心 (its left one) is not in the scan: the sweep runs
        # from the right rule leftwards and stands the missing rule where the column lines sit on
        # valleys (15 against 5 elsewhere).
        sx = 1893 / 1130
        left = 236 / sx + 3
        with self._completion_page((), ((1787, 0.9),)):
            grid, calls = self._scan_original_with(
                2916, no_baseline=True, no_frame=True, lattice_test=lambda l, r: 15 if abs(l - left) <= 8 else 5)
        completed = grid['frame']['diagnostics']['rescued']['completed']
        self.assertEqual((completed['side'], completed['valley_lines'], completed['elsewhere']), ('left', 15, 5))
        self.assertAlmostEqual(completed['x'], 236 / sx, delta=12)

    def test_original_a_sound_baseline_stands_before_a_frame_is_completed(self):
        # With a baseline whose columns pass the ink check, they stand: the completion is for pages
        # that have no baseline, or none that holds (@2995 has none).
        sx = 1893 / 1130
        right = 1787 / sx - 3
        with self._completion_page(((236, 1.0),), ((1646, 0.9),)):
            grid, calls = self._scan_original_with(
                2916, (236, 1787), (200, 1757), (268, 1785), lattice_test=lambda l, r: 15 if abs(r - right) <= 8 else 5,
                structure_test=lambda bands: self.CROSS if abs(bands[0][2] - 1785) < 1 else None)
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'baseline_only': None, 'frame_rejected': self.CROSS})
        self.assertAlmostEqual(grid['bands'][0][2], 1757)

    def test_original_2995_is_gridded_by_its_completed_frame_on_the_original_page(self):
        # The right inner rule is not in the scan at all: between the last column and the 版心 the paper
        # is bare. The contrast mask has the top and bottom rules and no right rule to pair them with;
        # the absolute mask pairs them with the column separator behind the first two columns and a
        # line of text three rows above the bottom rule, and the grid refitted in that frame stops short
        # of it. No baseline either. The side is swept from the left rule: at one position fifteen of
        # the seventeen lines sit on valleys (five at most elsewhere), and the frame completed there
        # carries the whole page, rows on the rules.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(2995, allow_unlisted=True)
        with Image.open(path) as image:
            image = image.convert('RGB')
            grid = original_grid.scan_original(image)
            small = sum(f['small_cells'] for f in original_grid.small_evidence(image, grid))
        diagnostics = grid['frame']['diagnostics']
        completed = diagnostics['rescued']['completed']
        self.assertEqual(completed['side'], 'right')
        self.assertGreaterEqual(completed['valley_lines'], 10)
        self.assertLessEqual(completed['elsewhere'] + 4, completed['valley_lines'])
        self.assertEqual((diagnostics['mask_mode'], diagnostics['repaired_axes']), ('contrast', 'xy'))
        self.assertEqual(diagnostics['frame_rows'], list(range(8)))
        xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
        self.assertAlmostEqual(xs[0], 240.0, delta=6)
        self.assertAlmostEqual(xs[-1], 1776.0, delta=6)
        self.assertGreaterEqual(small, 250)

    def test_original_a_baseline_whose_rows_are_off_the_page_s_rules_yields_to_the_completed_frame(self):
        # @3027: the rule beside the 版心 is not in the scan, and the legacy fit, finding no bottom,
        # ran two rows past the bottom rule. A grid on its columns alone passes every check with every
        # row two rows low, so the baseline does not stand first: more than half a row off the page's
        # own top and bottom rules, it yields to a completed frame.
        sx = 1893 / 1130
        right = 1787 / sx - 3
        with self._completion_page(((236, 1.0),), ((1646, 0.9),)):
            for name, bottom, top in (('two rows under the bottom rule', 3100, 690), ('two rows under the top rule', 2916, 876)):
                with self.subTest(name=name):
                    grid, calls = self._scan_original_with(
                        bottom, no_frame=True, baseline_top=top, lattice_test=lambda l, r: 15 if abs(r - right) <= 8 else 5)
                    diagnostics = grid['frame']['diagnostics']
                    completed = diagnostics['rescued']['completed']
                    self.assertEqual((completed['side'], completed['valley_lines'], completed['elsewhere']), ('right', 15, 5))
                    self.assertEqual((diagnostics['mask_mode'], diagnostics['repaired_axes']), ('contrast', 'xy'))
                    self.assertEqual(diagnostics['frame_rows'], list(range(8)))
                    self.assertAlmostEqual(grid['bands'][0][1], 682, delta=0.5)
                    self.assertAlmostEqual(grid['bands'][0][3], 2918, delta=0.5)

    def test_original_without_a_completion_the_page_s_rules_lend_their_rows_to_the_baseline_s_columns(self):
        # The same page where no position of the missing rule clearly decides: the columns stay the
        # baseline's, the rows are the rules'. The sweep decides from ten lines on valleys and four more
        # than anywhere half a small column away: nine lines, a rival two lines short of the peak, and
        # nothing anywhere are none.
        sx = 1893 / 1130
        right = 1787 / sx - 3
        for name, lattice in (
                ('nine lines at the peak', lambda l, r: 9 if abs(r - right) <= 8 else 5),
                ('a rival two lines short of the peak', lambda l, r: 15 if abs(r - right) <= 8 else 12),
                ('nothing anywhere', lambda l, r: 4)):
            with self.subTest(name=name):
                with self._completion_page(((236, 1.0),), ((1646, 0.9),)):
                    grid, calls = self._scan_original_with(3100, no_frame=True, inked=True, lattice_test=lattice)
                diagnostics = grid['frame']['diagnostics']
                self.assertEqual(diagnostics['mask_mode'], 'baseline')
                self.assertEqual(diagnostics['rescued'], {'baseline_only': None, 'frame_rejected': self.NO_FRAME, 'rows': 'rules'})
                self.assertEqual((diagnostics['repaired_axes'], diagnostics['frame_rows']), ('y', list(range(8))))
                self.assertEqual((calls[0] is None, calls[1] is not None), (True, True))
                self.assertAlmostEqual(grid['bands'][0][2], 1757)
                self.assertAlmostEqual(grid['bands'][-1][0], 268)
                self.assertAlmostEqual(grid['bands'][0][1], 682, delta=0.5)
                self.assertAlmostEqual(grid['bands'][0][3], 2918, delta=0.5)

    def test_original_a_baseline_within_half_a_row_of_the_rules_stands_before_any_completion(self):
        # Rows on the rules: the baseline's columns stand as before, and nothing is completed.
        sx = 1893 / 1130
        right = 1787 / sx - 3
        with self._completion_page(((236, 1.0),), ((1646, 0.9),)):
            grid, calls = self._scan_original_with(
                2916, no_frame=True, lattice_test=lambda l, r: 15 if abs(r - right) <= 8 else 5)
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual((diagnostics['mask_mode'], diagnostics['repaired_axes']), ('baseline', ''))
        self.assertEqual(diagnostics['rescued'], {'baseline_only': None, 'frame_rejected': self.NO_FRAME})
        self.assertEqual(calls, [None])
        self.assertAlmostEqual(grid['bands'][0][3], 2916)

    def test_original_rules_of_another_row_than_the_columns_are_no_frame_for_the_baseline(self):
        # Rules whose row is a fifth shorter than the grid's small column belong to no frame of it
        # (a table's inner rules): the baseline stands as before, two rows low or not.
        with self._completion_page(((236, 1.0),), ((1646, 0.9),), bottom_y=2450):
            grid, calls = self._scan_original_with(
                3100, no_frame=True, lattice_test=lambda l, r: 15 if abs(r - 1787 / (1893 / 1130) + 3) <= 8 else 5)
        self.assertEqual(grid['frame']['diagnostics']['rescued'], {'baseline_only': None, 'frame_rejected': self.NO_FRAME})
        self.assertEqual(calls, [None])
        self.assertAlmostEqual(grid['bands'][0][3], 3100)

    def test_original_3027_takes_its_rows_from_the_completed_frame_on_the_original_page(self):
        # The right inner rule is not in the scan, as on @2995, but there is a baseline: the legacy
        # fit, finding no bottom, ran two small rows past the bottom rule (a row of 103px to the
        # rules' 95), and a grid on its columns alone passed every check with every row two rows low.
        # More than half a row off the page's own rules, the baseline yields: the frame completed
        # where fourteen of the seventeen column lines sit on valleys carries the page, rows on the
        # rules.
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        path, _ = scan_source.resolve_source(3027, allow_unlisted=True)
        with Image.open(path) as image:
            image = image.convert('RGB')
            grid = original_grid.scan_original(image)
        diagnostics = grid['frame']['diagnostics']
        self.assertEqual(diagnostics['rescued']['completed']['side'], 'right')
        self.assertEqual((diagnostics['mask_mode'], diagnostics['repaired_axes']), ('contrast', 'xy'))
        self.assertEqual(diagnostics['frame_rows'], list(range(8)))
        self.assertAlmostEqual(np.mean([band[1] for band in grid['bands']]), 645, delta=6)
        self.assertAlmostEqual(np.mean([band[3] for band in grid['bands']]), 2920, delta=6)
        xs = sorted({round(v, 1) for band in grid['bands'] for v in (band[0], band[2])})
        self.assertAlmostEqual(xs[0], 242, delta=6)
        self.assertAlmostEqual(xs[-1], 1761, delta=6)

    def test_original_unframed_page_is_an_endpaper_or_a_cover_by_the_centre_of_the_page(self):
        import original_grid
        paper = np.full((3280, 1893), 200, np.uint8)
        self.assertEqual(original_grid.unframed_page(paper), 'blank')
        self.assertEqual(original_grid.unframed_page(np.full((3280, 1893), 90, np.uint8)), 'cover')
        text = paper.copy()
        for row in range(600, 2900, 40):   # glyphs eight pixels wide on a 40 by 30 grid: four per cent ink
            for col in range(200, 1700, 30):
                text[row:row + 20, col:col + 8] = 40
        self.assertIsNone(original_grid.unframed_page(text))
        edged = paper.copy()
        edged[:190] = 40   # a dark band confined to the top margin does not count
        self.assertEqual(original_grid.unframed_page(edged), 'blank')

    def test_original_page_without_a_frame_is_reported_only_when_it_is_an_endpaper_or_a_cover(self):
        import original_grid, original_frame
        blank = np.full((3280, 1893), 200, np.uint8)
        with patch.object(original_grid, 'find_frame', side_effect=original_frame.Reject('contrast: no narrow horizontal frame strokes')), \
                patch.object(original_grid, 'unframed_page', lambda gray: 'blank' if gray[0, 0] == 200 else None):
            grid = original_grid.scan_original(Image.fromarray(blank))
            self.assertEqual((grid['kind'], grid['reason']), ('no_small_text', 'no frame: blank'))
            with self.assertRaisesRegex(original_frame.Reject, 'no narrow horizontal frame strokes'):
                original_grid.scan_original(Image.fromarray(np.full((3280, 1893), 150, np.uint8)))

    def test_original_792_1154_1399_1460_and_363_are_pages_without_small_text(self):
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page in (792, 1154, 1399, 1460, 363):
            with self.subTest(page=page):
                path, _ = scan_source.resolve_source(page, allow_unlisted=True)
                with Image.open(path) as image:
                    grid = original_grid.scan_original(image.convert('RGB'))
                self.assertEqual(grid['kind'], 'no_small_text', grid.get('reason'))
                self.assertEqual(grid['bands'], [])

    def test_original_endpaper_and_cover_are_pages_without_small_text(self):
        import original_grid, scan_source
        from crawl.kangxi_page_map import ORIGINAL_DIR
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        for page, why in ((2216, 'no frame: blank'), (392, 'no frame: cover')):
            with self.subTest(page=page):
                path, _ = scan_source.resolve_source(page, allow_unlisted=True)
                with Image.open(path) as image:
                    grid = original_grid.scan_original(image.convert('RGB'))
                self.assertEqual((grid['kind'], grid['reason']), ('no_small_text', why))

    def test_p578_sparse_text_keeps_the_full_page_width(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0578.jpg'
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 578, 'image': fixture.name}]}))
            result = scan_grid({'page': 578}, manifest)
        self.assertEqual(len(result['bands']), 8)
        # Only the two rightmost bands contain text. Book rules in the blank
        # area used to shrink the small-column pitch to 50 px and put the
        # left edge at x=224, instead of the measured body rule near x=55.
        self.assertAlmostEqual(result['bands'][-1][0], 61, delta=4)
        self.assertAlmostEqual(result['bands'][0][2], 1018, delta=4)
        self.assertAlmostEqual(result['bands'][0][0], 898, delta=4)
        self.assertAlmostEqual(result['bands'][1][0], 778, delta=4)
        for left, _, right, _ in result['bands']:
            self.assertTrue(116 < right - left < 123)
        # 十五 / 增 / the large head are in the second band, not split
        # across its left boundary as in the compressed grid.
        self.assertEqual(result['large_rows'][1], list(range(6)))
        blanks = {(c['band'], c['col'], c['row']) for c in result['blank_cells']}
        self.assertTrue(all((1, col, row) not in blanks for col in (0, 1) for row in range(6)))

    def test_frame_prior_does_not_expand_clipped_edges(self):
        for page, bounds in ((578, (55, 165, 1031, 1587)),
                             (673, (112, 152, 1072, 1670))):
            fixture = Path(__file__).parent / 'fixtures' / f'kangxi-{page:04}.jpg'
            with Image.open(fixture) as image:
                dark = (np.asarray(image.convert('L')) < 140).astype(float)
            left, top, right, bottom = bounds
            for cropped, box in ((dark[:, left:], (0, top, right - left, bottom)),
                                 (dark[:, :right + 4], bounds)):
                with self.subTest(page=page, box=box):
                    original = segmentation._fit_for_block(cropped, box, segmentation.PITCH_RANGE)
                    bounded = segmentation._fit_for_block(cropped, box, segmentation.PITCH_RANGE, frame_bounds=True)
                    self.assertIsNotNone(original)
                    self.assertEqual(bounded['lines'], original['lines'])
                    self.assertEqual(bounded['pitch'], original['pitch'])

    def test_p567_trapezoid_uses_independent_top_and_bottom_edges(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0567.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < 140).astype(float)
        # The original fixed-row check cannot see this long sloping top rule.
        self.assertLess(dark[83:419, 104:1030].mean(axis=1).max(), .5)
        detected = detect_grid(dark)
        right, left = detected['majors'][0], detected['majors'][-1]
        self.assertAlmostEqual(right['y1'] - left['y1'], 32.8, delta=2)
        self.assertAlmostEqual(right['y2'] - left['y2'], 11.5, delta=2)
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 567, 'image': fixture.name}]}))
            result = scan_grid({'page': 567}, manifest)
        self.assertTrue(result['ok'])
        self.assertEqual(len(result['bands']), 8)
        right, left = result['bands'][0], result['bands'][-1]
        self.assertGreater(right[1] - left[1], 25)
        self.assertGreater((left[3] - left[1]) - (right[3] - right[1]), 10)
        # Measured glyph rows at the two extremes remain inside their cells.
        self.assertTrue(180 < right[1] < 195 and 1540 < right[3] < 1560)
        self.assertTrue(145 < left[1] < 165 and 1520 < left[3] < 1545)

    def test_trapezoid_without_any_fixed_row_frame_evidence(self):
        for direction in (-1, 1):
            with self.subTest(direction=direction):
                image = Image.new('L', (1130, 1679), 255)
                draw = ImageDraw.Draw(image)
                left, right = 80, 1040
                top = lambda x: 155 + direction * (x - 560) * .05
                bottom = lambda x: 1550 - direction * (x - 560) * .03
                draw.line([(left, top(left)), (right, top(right)),
                           (right, bottom(right)), (left, bottom(left)),
                           (left, top(left))], fill=0, width=6)
                for col in range(16):
                    x = 100 + col * 59
                    for row in range(24):
                        y = top(x) + 12 + row * (bottom(x) - top(x) - 24) / 24
                        draw.rectangle((x, y, x + 20, y + 16), fill=0)
                dark = (np.asarray(image) < 140).astype(float)
                self.assertEqual(segmentation.frame_candidates(dark), [])
                detected = detect_grid(dark)
                self.assertEqual(len(detected['majors']), 8)
                for major in detected['majors']:
                    center = (major['x1'] + major['x2']) / 2
                    self.assertAlmostEqual(major['y1'], top(center) + 5, delta=3)
                    self.assertAlmostEqual(major['y2'], bottom(center) - 5, delta=3)

    def test_slanted_border_requires_ink_across_the_full_width(self):
        for variant in ('absent', 'half-rule', 'disconnected'):
            with self.subTest(variant=variant):
                dark = np.zeros((500, 1000))
                for x in range(80, 920):
                    if variant == 'absent' or (variant == 'half-rule' and x > 500):
                        continue
                    if variant == 'disconnected' and x % 60 >= 35:
                        continue
                    y = round(150 + .05 * x)
                    dark[y:y + 6, x] = 1
                self.assertIsNone(slanted_horizontal_border(dark, 80, 920, 80, 250, True))

    def test_p445_centered_small_text_does_not_create_a_corner_space(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0445.jpg'
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 445, 'image': fixture.name}]}))
            result = scan_grid({'page': 445}, manifest)
        found = {(c['band'], c['col'], c['row']) for c in result['blank_cells']}
        # The false right-hand corner of 文 is the only removed candidate;
        # every existing space elsewhere on the scan remains available.
        self.assertEqual(found, {
            (0, 0, 9), (0, 0, 21), (0, 1, 2), (1, 0, 10), (1, 0, 19),
            (2, 0, 3), (3, 0, 0), (3, 0, 21), (3, 1, 7),
            (5, 0, 11), (5, 1, 7), (7, 1, 17),
        })
        # Do not "fix" this by moving the grid back to the draft-based fit.
        self.assertAlmostEqual(result['bands'][4][1], 178.5)
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
        for band, rows in ((4, {0, 1}), (5, {14, 15})):
            for shift in (-6, -3, 0, 3, 6):
                with self.subTest(band=band, shift=shift):
                    left, top, right, bottom = result['bands'][band]
                    box = [left, top + shift, right, bottom + shift]
                    self.assertEqual(_scan_centered_rows(gray, box), rows)
                    cells = detect_blank_cells(gray, [box])
                    self.assertFalse(any(c['row'] in rows for c in cells))

    def test_other_scanned_centered_runs_keep_their_whole_character_slots(self):
        fixtures = Path(__file__).parent / 'fixtures'
        for case in json.loads((fixtures / 'kangxi-centered-runs.json').read_text()):
            with self.subTest(page=case['page']):
                with Image.open(fixtures / case['image']) as image:
                    gray = np.asarray(image.convert('L'))
                self.assertEqual(_scan_centered_rows(gray, case['box']), set(case['rows']))
                self.assertEqual(detect_blank_cells(gray, [case['box']]), [])

    def test_centered_run_keeps_adjacent_empty_rows_and_requires_neighbour_evidence(self):
        gray = np.full((1440, 120), 220, dtype=np.uint8)
        # Two small characters straddle the middle. Each has disconnected
        # upper and lower strokes, so no single component describes its slot.
        for row in (2, 3):
            y = row * 60
            gray[y + 10:y + 13, 40:80] = 40
            gray[y + 5:y + 22, 58:62] = 40
            gray[y + 25:y + 45, 45:49] = 40
            gray[y + 25:y + 45, 73:77] = 40
            gray[y + 25:y + 29, 45:77] = 40
            gray[y + 41:y + 45, 45:77] = 40
        box = [0, 0, 120, 1440]
        self.assertEqual(_scan_centered_rows(gray, box), {2, 3})
        found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [box])}
        for col in (0, 1):
            for row in (2, 3):
                self.assertNotIn((col, row), found)
            for row in (1, 4):
                self.assertIn((col, row), found)
        gray[180:240] = 220
        self.assertEqual(_scan_centered_rows(gray, box), set())

    def test_centered_protection_rejects_normal_columns_radicals_and_rules(self):
        for variant in ('single-column', 'two-columns', 'detached-radical', 'thin-strokes', 'rule'):
            for mirror in (False, True):
                with self.subTest(variant=variant, mirror=mirror):
                    gray = np.full((1440, 120), 220, dtype=np.uint8)
                    for row in (2, 3):
                        y = row * 60
                        if variant in ('single-column', 'two-columns', 'detached-radical'):
                            gray[y + 10:y + 45, 15:20] = 40
                            gray[y + 10:y + 14, 15:50] = 40
                            gray[y + 40:y + 45, 15:50] = 40
                        if variant == 'two-columns':
                            gray[y + 10:y + 45, 75:80] = 40
                            gray[y + 10:y + 14, 75:110] = 40
                        if variant == 'detached-radical':
                            gray[y + 20:y + 38, 55:66] = 40
                        if variant == 'thin-strokes':
                            gray[y + 10:y + 45, 59:61] = 40
                    if variant == 'rule':
                        gray[110:250, 59:61] = 40
                        gray[110:113, 40:61] = 40
                    if mirror:
                        gray = gray[:, ::-1].copy()
                    self.assertEqual(_scan_centered_rows(gray, [0, 0, 120, 1440]), set())
                    if variant == 'single-column':
                        found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [[0, 0, 120, 1440]])}
                        empty_col = 0 if mirror else 1
                        for row in (2, 3):
                            self.assertIn((empty_col, row), found)

    def test_p443_recovers_body_when_fishtail_excludes_every_frame(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0443.jpg'
        with Image.open(fixture) as image:
            dark = (np.asarray(image.convert('L')) < 140).astype(float)
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'No scan frame/grid evidence'):
                detect_grid(dark)
        detected = detect_grid(dark)
        self.assertAlmostEqual(detected['block'][2], 1036, delta=3)
        self.assertLess(detected['block'][2], detected['fishtail_x'] - 12)
        self.assertEqual(len(detected['majors']), 8)
        self.assertAlmostEqual(detected['majors'][0]['x2'], 1029, delta=3)
        self.assertAlmostEqual(detected['majors'][-1]['x1'], 53, delta=3)
        for major in detected['majors']:
            self.assertTrue(110 < major['x2'] - major['x1'] < 130)

    def test_fishtail_recovery_requires_a_body_rule_left_of_the_tail(self):
        for body_rule, tail_left in ((True, 1052), (False, 1052), (True, 1025)):
            with self.subTest(body_rule=body_rule, tail_left=tail_left):
                image = Image.new('L', (1130, 1665), 255)
                draw = ImageDraw.Draw(image)
                for line in ((78, 116, 78, 1540), (1108, 116, 1108, 1540),
                             (78, 116, 1108, 116), (78, 1540, 1108, 1540)):
                    draw.line(line, fill=0, width=8)
                if body_rule:
                    draw.line((1026, 120, 1040, 1536), fill=0, width=2)
                for col in range(17):
                    for row in range(24):
                        x, y = 108 + 58 * col, 138 + 58 * row
                        draw.rectangle((x, y, x + 25, y + 12), fill=0)
                draw.rectangle((tail_left, 180, 1094, 520), fill=0)
                dark = (np.asarray(image) < 140).astype(float)
                if body_rule and tail_left == 1052:
                    result = detect_grid(dark)
                    self.assertAlmostEqual(result['block'][2], 1034, delta=3)
                    self.assertEqual(len(result['majors']), 8)
                else:
                    # Neither the original spine frame nor a recovered rule
                    # on the wrong side of the fishtail is a usable body frame.
                    with self.assertRaisesRegex(ValueError, 'No scan frame/grid evidence'):
                        detect_grid(dark)

    def test_slanted_body_rule_recovers_grid_from_spine_frame(self):
        # @405: the thin body rule slopes across x=1026..1040, so no fixed
        # column reaches 50% ink. Only the outer spine frame was detected.
        image = Image.new('L', (1130, 1665), 255)
        draw = ImageDraw.Draw(image)
        for line in ((78, 116, 78, 1540), (1108, 116, 1108, 1540),
                     (78, 116, 1108, 116), (78, 1540, 1108, 1540)):
            draw.line(line, fill=0, width=8)
        draw.line((1026, 120, 1040, 1536), fill=0, width=2)
        # Sixteen text columns plus ink in the spine; no OCR/text prior.
        for col in range(17):
            for row in range(24):
                x, y = 108 + 58 * col, 138 + 58 * row
                draw.rectangle((x, y, x + 25, y + 12), fill=0)
        dark = (np.asarray(image) < 140).astype(float)
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            before = detect_grid(dark)
        after = detect_grid(dark)
        self.assertEqual(before['block'][2], 1108)
        self.assertAlmostEqual(after['block'][2], 1034, delta=3)
        self.assertLess(after['majors'][-1]['x1'], 110)
        self.assertLess(after['majors'][0]['x2'], 1040)
        self.assertGreater(before['majors'][-1]['x1'] - after['majors'][-1]['x1'], 29)
        self.assertEqual(len(after['majors']), 8)

    def test_slanted_rule_recovery_rejects_unsupported_or_distant_edges(self):
        box = (78, 116, 1108, 1646)
        fit = {'lines': [72], 'pitch': 58.6}
        dark = np.zeros((1665, 1130))
        for y in range(120, 1536):
            x = round(1026 + (y - 120) * 14 / 1416)
            dark[y, x:x + 2] = 1
        self.assertEqual(len(slanted_body_candidates(dark, box, fit)), 1)
        self.assertEqual(slanted_body_candidates(dark, (1, 116, 1108, 1646), fit), [])
        self.assertEqual(slanted_body_candidates(dark, box, {'lines': [15], 'pitch': 58.6}), [])
        # A distant rule must not shrink a sparse page to an unrelated frame.
        self.assertEqual(slanted_body_candidates(
            np.roll(dark, -153, axis=1), (53, 136, 1012, 1554), {'lines': [90], 'pitch': 53}), [])
        dark[::2] = 0  # Disconnected glyph strokes cannot stand in for a rule.
        self.assertEqual(slanted_body_candidates(dark, box, fit), [])

    def test_partly_faded_body_rule_recovers_grid_from_spine_frame(self):
        # @419: a long thin body rule survives above a faded section, but the
        # whole corridor has only about 80% ink support. The spine still has
        # enough valleys to attract the grid one small column to the right.
        image = Image.new('L', (1130, 1665), 255)
        draw = ImageDraw.Draw(image)
        for line in ((56, 156, 56, 1540), (1104, 156, 1104, 1540),
                     (56, 156, 1104, 156), (56, 1540, 1104, 1540)):
            draw.line(line, fill=0, width=8)
        draw.line((1028, 160, 1042, 1536), fill=0, width=2)
        draw.rectangle((1020, 990, 1050, 1190), fill=255)
        for col in range(17):
            for row in range(24):
                x, y = 85 + 60 * col, 176 + 55 * row
                draw.rectangle((x, y, x + 25, y + 12), fill=0)
        dark = (np.asarray(image) < 140).astype(float)
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            before = detect_grid(dark)
        after = detect_grid(dark)
        self.assertEqual(before['block'][2], 1104)
        self.assertAlmostEqual(after['block'][2], 1035, delta=3)
        self.assertLess(after['majors'][-1]['x1'], 90)
        self.assertLess(after['majors'][0]['x2'], 1040)
        self.assertGreater(before['majors'][-1]['x1'] - after['majors'][-1]['x1'], 30)

    def test_dense_disconnected_strokes_do_not_replace_a_faded_rule(self):
        dark = np.zeros((1665, 1130))
        for y in range(120, 1536):
            if y % 58 < 48:  # >80% total support, without a sustained rule.
                x = round(1026 + (y - 120) * 14 / 1416)
                dark[y, x:x + 2] = 1
        self.assertEqual(slanted_body_candidates(
            dark, (56, 156, 1104, 1646), {'lines': [66], 'pitch': 60.4}), [])

    def test_uniformly_faint_body_rule_recovers_grid_from_spine_frame(self):
        # @481: the pale body rule leaves about 83% whole-band support and 87%
        # in its strongest half, while the darker spine frame shifts the fit.
        image = Image.new('L', (1130, 1671), 255)
        draw = ImageDraw.Draw(image)
        for line in ((98, 183, 98, 1550), (1125, 183, 1125, 1550),
                     (98, 183, 1125, 183), (98, 1550, 1125, 1550)):
            draw.line(line, fill=0, width=8)
        for y in range(335, 1337):
            keep = y % 100 < (87 if y < 836 else 79)
            if keep:
                x = round(1053 + (y - 335) * 12 / 1002)
                draw.point((x, y), fill=0)
        for col in range(17):
            for row in range(24):
                x, y = 122 + 58 * col, 205 + 55 * row
                draw.rectangle((x, y, x + 24, y + 12), fill=0)
        dark = (np.asarray(image) < 140).astype(float)
        with patch('ocr_scan.slanted_body_candidates', return_value=[]):
            before = detect_grid(dark)
        after = detect_grid(dark)
        self.assertEqual(before['block'][2], 1125)
        self.assertAlmostEqual(after['block'][2], 1059, delta=3)
        self.assertLess(after['majors'][-1]['x1'], 135)
        self.assertLess(after['majors'][0]['x2'], 1060)

    def test_spine_valleys_cannot_displace_leftmost_body_column(self):
        # Measured @313 and @323 candidates. The spine's extra valleys used to
        # win 13:10 / 13:11 even though the leftmost small column was omitted.
        for left, candidates, expected_right in [
            (85, [(1048, 107, 58.4, 10), (1108, 168, 58.6, 12), (1123, 156.4, 59.6, 13)], 1048),
            (57, [(1023, 79, 58.8, 11), (1087, 130, 59.4, 11), (1096, 130, 60, 13), (1117, 119.6, 61.4, 7)], 1023),
        ]:
            fits = [((left, 150, right, 1560), {'bx0': left + 6,
                     'lines': [start - left - 6], 'pitch': pitch, 'n_ev': support})
                    for right, start, pitch, support in candidates]
            for ordered in (fits, list(reversed(fits))):
                with self.subTest(left=left):
                    box, _ = select_body_grid(ordered)
                    self.assertEqual(box[2], expected_right)

    def test_cropped_left_edge_and_nearby_double_frame_remain_valid(self):
        # @312/@330 need the outer candidate with a different/cropped left edge.
        for candidates, expected in [
            ([(51, 1014, 58.2, 58.8, 5), (51, 997, 57.8, 58.2, 9), (1, 1014, 49.6, 59.4, 10)], (1, 1014)),
            ([(60, 1026, 68.6, 57.4, 5), (60, 1041, 67, 60, 6), (4, 1041, 59.6, 60.4, 13)], (4, 1041)),
            ([(53, 1010, 60.6, 58.4, 9), (1, 937, 7.4, 57.6, 7), (1, 1010, 48.8, 59.2, 15)], (1, 1010)),
            # A too-narrow region whose fit escapes the frame cannot veto it.
            ([(110, 1073, 117.2, 58.8, 0), (110, 1125, 138.8, 61.2, 2), (110, 809, -229, 50, 0)], (110, 1125)),
            # @411's two measured left rules must not rescue the spine frame.
            ([(97, 1055, 104, 59, 9), (97, 1127, 154, 60.2, 15), (81, 1127, 154, 60.4, 14)], (97, 1055)),
        ]:
            fits = [((left, 150, right, 1560), {'bx0': left + 6,
                     'lines': [start - left - 6], 'pitch': pitch, 'n_ev': support})
                    for left, right, start, pitch, support in candidates]
            box, _ = select_body_grid(fits)
            self.assertEqual((box[0], box[2]), expected)

    def test_rejected_spine_cannot_be_paired_with_an_inward_left_edge(self):
        # The paired text column has more valley evidence than the full body.
        # Outward left-edge alternatives still need independent consideration.
        for alternate_left, expected in ((165, (91, 1059)), (4, (4, 1122))):
            candidates = [(91, 1059, 111, 58.8, 11),
                          (91, 1122, 171, 59, 14),
                          (alternate_left, 1122, 173.2, 58.8, 13)]
            fits = [((left, 137, right, 1650), {
                'bx0': left + 6, 'lines': [start - left - 6],
                'pitch': pitch, 'n_ev': support,
            }) for left, right, start, pitch, support in candidates]
            for ordered in (fits, list(reversed(fits))):
                with self.subTest(alternate_left=alternate_left):
                    box, _ = select_body_grid(ordered)
                    self.assertEqual((box[0], box[2]), expected)

    def test_empty_bands_keep_detected_frame_and_full_height(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            Image.new('L', (1130, 1679), 255).save(root / '0312.png')
            manifest = root / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': '.', 'pages': [{'page': 312, 'image': '0312.png'}]}))
            detected = {'block': [40, 160, 1000, 1560], 'majors': [
                {'x1': 880 - i * 120, 'x2': 1000 - i * 120} for i in range(8)]}
            with patch('scan_grid.detect_grid', return_value=detected):
                result = scan_grid({'page': 312}, manifest)
            self.assertEqual(result['bands'], [[880 - i * 120, 160, 1000 - i * 120, 1560] for i in range(8)])
            self.assertEqual(len(result['blank_cells']), 8 * 2 * 24)
            self.assertEqual(set(result), {'ok', 'width', 'height', 'bands', 'blank_cells',
                                           'large_rows', 'centered_rows'})
            self.assertEqual(result['large_rows'], [[] for _ in range(8)])
            self.assertEqual(result['centered_rows'], [[] for _ in range(8)])
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['0312.png', 'manifest.json'])

    def test_invalid_pages_are_rejected_before_image_access(self):
        for page in (0, 7739, -1, 1.5, True, '427', None):
            with self.subTest(page=page), self.assertRaises(ValueError):
                scan_grid({'page': page}, Path('/missing'))

    def test_blank_detection_uses_pixels_and_preserves_thin_strokes(self):
        gray = np.full((1440, 120), 220, dtype=np.uint8)
        gray[145, 20:40] = 40  # A thin 一 below the total ink-fraction threshold.
        gray[201:205, 25:28] = 40  # Small but connected 丶.
        gray[265:267, 25:27] = 40  # Tiny paper fleck.
        gray[300:305, :] = 40  # Frame/book rule at a cell edge.
        gray[360:420, :60] = 166
        gray[361:420:4, 3:60:4] = 135  # Dark paper grain, not printed strokes.
        gray[420:480, :60] = 0  # Solid ink must never become "blank" by local thresholding.
        # A scanned large 一 bridges both columns; no transcription is provided.
        gray[55:65, 10:110] = 40
        cells = detect_blank_cells(gray, [[0, 0, 120, 1440]])
        found = {(c['col'], c['row']) for c in cells}
        self.assertTrue(all(row >= 2 for _, row in found))
        for row in (2, 3, 7):
            self.assertNotIn((0, row), found)
        for row in (4, 5, 6):
            self.assertIn((0, row), found)
        self.assertIn((1, 2), found)  # Empty image cell with no source-space requirement.
        # The same glyph rows are reported as anchors and are exactly the protected ones.
        self.assertEqual(protected_rows(gray, [[0, 0, 120, 1440]]), [{'large': [0, 1], 'centered': []}])
        self.assertEqual(detect_blank_cells(gray, [[0, 0, 120, 1440]], [{'large': [0, 1], 'centered': []}]), cells)

    def test_clipped_cells_are_unknown_not_blank(self):
        gray = np.full((1440, 120), 220, dtype=np.uint8)
        cells = detect_blank_cells(gray, [[-60, 0, 60, 1440]])
        self.assertEqual(len(cells), 24)
        self.assertTrue(all(c['col'] == 1 for c in cells))

    def test_p415_leading_space_with_paper_fleck(self):
        # Original grayscale pixels from @415: the top three rows of band 6.
        # The speck before 又 must be blank; 女/王/充 and 又/集 remain ink.
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0415-leading-space.png'
        with Image.open(fixture) as image:
            gray = np.asarray(image.convert('L'))
        cells = detect_blank_cells(gray, [[0, .5, 118, 1405.46]])
        self.assertEqual(cells, [{'band': 0, 'col': 1, 'row': 0}])

    # Original-scan scale: 96px cells. No protected rows, so only the per-cell tests decide.
    NATIVE_BOX, NO_ROWS = [[0, 0, 192, 2304]], [{'large': [], 'centered': []}]

    def test_native_paper_flecks_are_blank_only_with_speckle_filter(self):
        gray = np.full((2304, 192), 200, dtype=np.uint8)
        gray[16:80:6, 16:80:6] = 110      # Isolated dark specks: ~3% of the core, none stroke-sized.
        gray[96 + 30:96 + 34, 20:76] = 60  # A real glyph: crossing strokes in row 1.
        gray[96 + 20:96 + 76, 46:50] = 60
        gray[192 + 40:192 + 46, 40:46] = 60  # A compact dark 丶 in row 2.
        plain = {(c['col'], c['row']) for c in detect_blank_cells(gray, self.NATIVE_BOX, self.NO_ROWS)}
        found = {(c['col'], c['row']) for c in detect_blank_cells(gray, self.NATIVE_BOX, self.NO_ROWS, speckle=True)}
        self.assertNotIn((0, 0), plain)
        self.assertIn((0, 0), found)
        self.assertNotIn((0, 1), found)
        self.assertNotIn((0, 2), found)
        self.assertLessEqual(plain, found)  # The filter only adds blanks.

    def test_native_long_rules_are_masked_but_single_cell_strokes_are_not(self):
        gray = np.full((2304, 192), 200, dtype=np.uint8)
        gray[:, 40:42] = 60                    # Band divider crossing column 0's cores, top to bottom.
        gray[5 * 96 + 47:5 * 96 + 49, :] = 60  # Frame line across the band through row 5.
        gray[10 * 96 + 20:10 * 96 + 76, 142:146] = 60  # A 丨 confined to column 1, row 10.
        plain = {(c['col'], c['row']) for c in detect_blank_cells(gray, self.NATIVE_BOX, self.NO_ROWS)}
        found = {(c['col'], c['row']) for c in detect_blank_cells(gray, self.NATIVE_BOX, self.NO_ROWS, long_rules=True)}
        for row in (0, 12, 23):
            self.assertNotIn((0, row), plain)
            self.assertIn((0, row), found)
        self.assertNotIn((1, 5), plain)
        self.assertIn((1, 5), found)
        self.assertNotIn((1, 10), found)
        self.assertLessEqual(plain, found)

    def test_sparse_faint_line_and_dark_dot_remain_ink(self):
        gray = np.full((1440, 120), 220, dtype=np.uint8)
        gray[25, 20:40] = 130  # Pale, one-pixel 一 below the ink-density cutoff.
        gray[85:89, 25:28] = 110  # Small coherent 丶 still counts as ink.
        gray[145:150, 20:40] = 130  # A pale glyph body uses the softer threshold.
        cells = detect_blank_cells(gray, [[0, 0, 120, 1440]])
        found = {(c['col'], c['row']) for c in cells}
        for row in range(3):
            self.assertNotIn((0, row), found)
            self.assertIn((1, row), found)

    def test_book_rule_requires_continuation_and_outward_corner(self):
        # A rule entering the left edge of the right small column. Its lower
        # corner turns back toward the title in the neighbouring column.
        for side in ('left', 'right'):
            for variant in ('frame', 'broken-frame', 'single-stroke', 'no-corner', 'disconnected', 'inward-corner'):
                with self.subTest(side=side, variant=variant):
                    gray = np.full((1440, 120), 220, dtype=np.uint8)
                    gray[65:174, 72:74] = 100
                    if variant == 'single-stroke':
                        gray[65:130, 72:74] = 220
                    elif variant == 'disconnected':
                        gray[108:132, 72:74] = 220
                    if variant not in ('no-corner', 'single-stroke', 'disconnected'):
                        if variant == 'inward-corner':
                            gray[172:175, 72:96] = 100
                        else:
                            gray[172:175, 48:74] = 100
                    if variant == 'broken-frame':
                        for y in (84, 102, 130, 145, 160):
                            gray[y:y + 4, 72:74] = 220
                    col = 1
                    if side == 'right':
                        gray = gray[:, ::-1].copy()
                        col = 0
                    found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [[0, 0, 120, 1440]])}
                    self.assertEqual((col, 2) in found, variant in ('frame', 'broken-frame'))

    def test_rule_removal_keeps_nearby_glyph_ink(self):
        for stroke in ('thin-horizontal', 'thin-vertical', 'dot', 'faint-radical'):
            with self.subTest(stroke=stroke):
                gray = np.full((1440, 120), 220, dtype=np.uint8)
                gray[65:174, 72:74] = 100
                gray[172:175, 48:74] = 100
                if stroke == 'thin-horizontal':
                    gray[146, 72:98] = 130
                elif stroke == 'thin-vertical':
                    gray[135:161, 78] = 130
                elif stroke == 'dot':
                    gray[143:147, 78:81] = 100
                else:
                    gray[138:160, 78:80] = 130
                    gray[143, 77:86] = 130
                found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [[0, 0, 120, 1440]])}
                self.assertNotIn((1, 2), found)

    def test_large_strokes_are_located_from_scan_and_leave_adjacent_gaps(self):
        for shape in ('horizontal', 'vertical', 'ding', 'bu'):
            with self.subTest(shape=shape):
                gray = np.full((1440, 120), 220, dtype=np.uint8)
                if shape in ('horizontal', 'ding'):
                    gray[175:185, 10:110] = 40
                if shape in ('vertical', 'ding', 'bu'):
                    gray[130:230, 55:65] = 40
                if shape == 'bu':
                    gray[155:165, 55:92] = 40
                found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [[0, 0, 120, 1440]])}
                for col in range(2):
                    for row in (2, 3):
                        self.assertNotIn((col, row), found)
                    for row in (1, 4):
                        self.assertIn((col, row), found)

    def test_bottom_frame_joined_to_ordinary_glyphs_does_not_hide_previous_blank(self):
        gray = np.full((1440, 120), 220, dtype=np.uint8)
        # As on @466, the bottom rule touches ordinary glyphs in both small
        # columns. Their combined component spans the major band but remains
        # a single small-text row, so row 22 must not become a protected large
        # slot. A large interior 一 is covered by the preceding test.
        gray[1437:1440, :] = 40
        for x in (15, 75):
            gray[1390:1438, x:x + 5] = 40
            gray[1390:1395, x:x + 35] = 40
        found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [[0, 0, 120, 1440]])}
        for col in (0, 1):
            self.assertIn((col, 22), found)
            self.assertNotIn((col, 23), found)

    def test_p427_scan_is_independent_of_draft_and_recovers_all_reported_gaps(self):
        fixture = Path(__file__).parent / 'fixtures' / 'kangxi-0427.jpg'
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(fixture.parent.resolve()),
                                            'pages': [{'page': 427, 'image': fixture.name}]}))
            result = scan_grid({'page': 427}, manifest)
            # Legacy clients may still send an uncalibrated draft. Neither
            # its large rows nor their movement can change image results.
            for rows in ([[5, 7], [11, 13], [17, 19]], [[6, 8], [12, 14], [18, 20]]):
                self.assertEqual(scan_grid({'page': 427, 'spans': [rows] * 8}, manifest), result)
        found = {(c['band'], c['col'], c['row']) for c in result['blank_cells']}
        self.assertEqual(found, {
            (0, 0, 3), (0, 0, 17), (0, 1, 0), (0, 1, 10), (0, 1, 20),
            (1, 0, 5), (1, 0, 11), (1, 0, 17), (2, 1, 20),
            (3, 0, 15), (3, 1, 1), (4, 0, 9), (4, 0, 19), (4, 1, 2), (4, 1, 5),
            (6, 0, 13), (6, 1, 7), (7, 0, 4), (7, 0, 8),
        })

    def test_scanned_large_heads_preserve_the_blank_above_them(self):
        fixtures = Path(__file__).parent / 'fixtures'
        cases = json.loads((fixtures / 'kangxi-scan-large-gaps.json').read_text())
        for case in cases:
            with self.subTest(page=case['page']):
                with Image.open(fixtures / case['image']) as image:
                    gray = np.asarray(image.convert('L'))
                found = {(c['col'], c['row']) for c in detect_blank_cells(gray, [case['band_box']])}
                for cell in case['blank']:
                    self.assertIn(tuple(cell), found)
                for cell in case['occupied']:
                    self.assertNotIn(tuple(cell), found)


if __name__ == '__main__':
    unittest.main()
