"""Authoring contracts: real outlines, no source writes, isolated cmap insertion."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'fonts'))
from ids_font_compose import (Composer, FONT_NAMES, ROOT, SCRATCH_CP, file_hash,
                              json_write, recording, scratch_font, stage_package,
                              validate_ids, write_package)
from guji_songti_components import bbox


def shape(polygons):
    pen = TTGlyphPen(None)
    for polygon in polygons:
        pen.moveTo(polygon[0])
        for p in polygon[1:]:
            pen.lineTo(p)
        pen.closePath()
    return pen.glyph()


def fixture_font(path, cmap):
    fb = FontBuilder(1024, isTTF=True)
    names = list(dict.fromkeys(cmap.values()))
    fb.setupGlyphOrder(['.notdef']+names)
    outer = [(50, -100), (950, -100), (950, 800), (50, 800)]
    hole = [(250, 100), (250, 600), (700, 600), (700, 100)]
    shapes = {'.notdef': shape([])}
    shapes.update({n: shape([outer, hole]) for n in names})
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(shapes)
    fb.setupHorizontalMetrics({n: (1024, 50) for n in shapes})
    fb.setupHorizontalHeader(ascent=1024, descent=-176)
    fb.setupVerticalMetrics({n: (1024, 70) for n in shapes})
    fb.setupVerticalHeader(ascent=870, descent=-154)
    fb.setupOS2(sTypoAscender=1024, sTypoDescender=-176, usWinAscent=1024, usWinDescent=176)
    fb.setupNameTable({'familyName': 'TestFont', 'styleName': 'Regular'})
    fb.setupPost()
    fb.setupMaxp()
    fb.save(path)


class AuthoringContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.fonts = self.root/'apps/guji-preview-grid/public/fonts'
        self.fonts.mkdir(parents=True)
        for name in FONT_NAMES:
            fixture_font(self.fonts/name, {ord(c): f'g{ord(c):X}' for c in '木火丁㐺'} | {0xE701: 'existing'})
        reg = self.root/'apps/guji-preview-grid/src/pua-registry.json'
        reg.parent.mkdir(parents=True)
        json_write(reg, {'glyphs': []})
        self.composer = Composer(self.root)
        self.hashes = {name: file_hash(self.fonts/name) for name in FONT_NAMES}

    def tearDown(self):
        for font in self.composer.fonts.values():
            font.close()
        self.tmp.cleanup()

    def test_reproducible_nested_outlines_preserve_holes_and_sources(self):
        req = {'ids': '⿰木⿱火丁', 'use_recipe': False}
        one = self.composer.compose(req)
        two = self.composer.compose(req)
        self.assertEqual(one['recipe']['approved_glyph'], two['recipe']['approved_glyph'])
        self.assertEqual(one['checks']['contours'], 6)
        self.assertEqual(len(one['nodes']), 3)
        self.assertNotIn('<text', one['svg'])
        self.assertFalse(one['checks']['production_ready'])
        self.assertEqual(self.hashes, {n: file_hash(self.fonts/n) for n in FONT_NAMES})
        for part in one['recipe']['components']:
            # The final transform must reconstruct the saved component exactly.
            from fontTools.misc.transform import Transform
            from guji_songti_components import moved
            source = recording(part['source_path'])
            pen1, pen2 = TTGlyphPen(None), TTGlyphPen(None)
            moved(source, Transform(*part['transform'])).replay(pen1)
            recording(part['path']).replay(pen2)
            glyf = self.composer.font(FONT_NAMES[0])['glyf']
            self.assertEqual(pen1.glyph().compile(glyf), pen2.glyph().compile(glyf))

    def test_ratio_gap_and_component_translation_have_effect(self):
        a = self.composer.compose({'ids': '⿰木火', 'use_recipe': False, 'ratio': .3, 'gap': 40})
        left, right = [bbox(recording(p['path'])) for p in a['recipe']['components']]
        self.assertAlmostEqual(right[0]-left[2], 40)
        self.assertLess(left[2]-left[0], right[2]-right[0])
        b = self.composer.compose({**a['request'], 'adjustments': {'0.0': {'dy': 50}}})
        shifted = bbox(recording(b['recipe']['components'][0]['path']))
        self.assertAlmostEqual(shifted[1]-left[1], 50)
        self.assertEqual(a['recipe']['components'][1]['path'], b['recipe']['components'][1]['path'])

    def test_no_invented_components_or_unsupported_layout(self):
        for ids in ('⿰木龘', '⿴木火', '⿻木火', '⿰木', '⿰木 火', '⿰木&missing;'):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.composer.compose({'ids': ids, 'use_recipe': False})

    def test_reject_bad_controls_and_stale_nodes(self):
        for params in ({'gap': float('nan')}, {'ratio': .99}, {'gap': True},
                       {'choices': {'0.9': 'whole-6728'}}, {'choices': {'0.0': 'other'}},
                       {'adjustments': {'9': {'dy': 1}}}, {'adjustments': {'0.0': {'sx': -1}}},
                       {'adjustments': {'0.1': {'dx': 256}}}):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.composer.compose({'ids': '⿰木火', 'use_recipe': False, **params})

    def test_production_patcher_rejects_unreviewed_candidate(self):
        import guji_pua_patch
        result = self.composer.compose({'ids': '⿰木火'})
        write_package(result, self.root/'package')
        reg = self.root/'registry.json'
        json_write(reg, {'glyphs': [{'cp': 'E720', 'version': 0, 'scheme': 'compose',
                    'source': 'package/recipe.json', 'verify_image': 'package/rough.png',
                    'fonts': ['apps/guji-preview-grid/public/fonts/guji-plane0.ttf']}]})
        with patch.object(guji_pua_patch, 'REPO', str(self.root)), patch.object(guji_pua_patch, 'REGISTRY', str(reg)), \
                patch.object(sys, 'argv', ['patch', '--cp', 'E720']):
            with self.assertRaisesRegex(SystemExit, '尚未审定'):
                guji_pua_patch.main()
        self.assertEqual(self.hashes, {n: file_hash(self.fonts/n) for n in FONT_NAMES})

    def test_source_change_is_rejected(self):
        self.composer.compose({'ids': '木'})
        path = self.fonts/FONT_NAMES[0]
        path.write_bytes(path.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError, '源字体发生变化'):
            self.composer.compose({'ids': '木'})

    def test_package_scratch_font_and_stage_do_not_modify_source(self):
        result = self.composer.compose({'ids': '⿰木火', 'use_recipe': False})
        package = write_package(result, self.root/'package')
        font_bytes = scratch_font(result)
        with TTFont(BytesIO(font_bytes)) as font:
            self.assertEqual(set(font.getBestCmap()), {SCRATCH_CP})
        image = Image.new('L', (160, 160), 255)
        ImageDraw.Draw(image).text((10, 10), chr(SCRATCH_CP), font=ImageFont.truetype(BytesIO(font_bytes), 100), fill=0)
        self.assertEqual(image.getextrema()[0], 0)
        audit = stage_package(package, 0xE720, self.root/'staged', self.root)
        self.assertTrue(audit['other_glyphs_and_metrics_unchanged'])
        self.assertEqual(audit['cmap_after'], audit['cmap_before']+1)
        self.assertFalse(audit['production_written'])
        self.assertEqual(self.hashes, {n: file_hash(self.fonts/n) for n in FONT_NAMES})
        with self.assertRaises(ValueError):
            write_package(result, package)
        with self.assertRaisesRegex(ValueError, '已存在'):
            stage_package(package, 0xE701, self.root/'collision', self.root)

    def test_tampered_package_and_font_baseline_cannot_stage(self):
        result = self.composer.compose({'ids': '⿰木火'})
        package = write_package(result, self.root/'package')
        recipe = package/'recipe.json'
        original = recipe.read_bytes()
        recipe.write_bytes(original+b' ')
        with self.assertRaisesRegex(ValueError, '已变化'):
            stage_package(package, 0xE720, self.root/'staged', self.root)
        recipe.write_bytes(original)
        target = self.fonts/FONT_NAMES[0]
        target.write_bytes(target.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError, '基线已变化'):
            stage_package(package, 0xE720, self.root/'staged', self.root)
        self.assertFalse((self.root/'staged').exists())


@unittest.skipUnless((ROOT/'apps/guji-preview-grid/public/fonts/guji-plane0.ttf').exists(), 'local licensed fonts unavailable')
class RealFontContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.composer = Composer()

    @classmethod
    def tearDownClass(cls):
        for font in cls.composer.fonts.values():
            font.close()

    def test_every_native_catalog_part_matches_its_donor(self):
        for option in self.composer.catalog:
            with self.subTest(component=option['id']):
                parts = self.composer.piece(option)
                self.assertTrue(parts)
                self.assertTrue(all(p['donor_sha256'] for p in parts))

    def test_all_current_ids_recipes_reproduce_production(self):
        for ids, cps in self.composer.exact.items():
            with self.subTest(ids=ids):
                result = self.composer.compose({'ids': ids})
                cp = int(cps[0], 16)
                font = self.composer.font(result['recipe']['font'])
                name = font.getBestCmap()[cp]
                actual = sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()
                self.assertEqual(result['recipe']['approved_glyph']['compiled_sha256'], actual)

    def test_wen_includes_dot_and_beisi_preserves_native_side_forms(self):
        option = next(p for p in self.composer.catalog if p['id'] == 'e719-inside')
        wen = self.composer.piece(option)
        self.assertEqual(wen[0]['contours'], [2, 7])
        self.assertEqual(sum(op == 'closePath' for op, _ in recording(wen[0]['path']).value), 2)
        bei = self.composer.compose({'ids': '⿰貝亨', 'use_recipe': False})
        self.assertEqual([p['source_char'] for p in bei['recipe']['components']], ['䝭', '悙'])
        self.assertEqual(bei['checks']['contours'], 11)


if __name__ == '__main__':
    unittest.main()
