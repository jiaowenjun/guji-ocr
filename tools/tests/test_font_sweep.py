"""The same-form search scores with the patcher's ruler, keeps to in-scope code points and
leads every review page with the query."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageFont
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
import guji_font_sweep as sweep
from guji_pua_patch import chamfer, norm_ink

CMAP = {0x2E80: 'box', 0x3000: 'blank', 0xE001: 'bar', 0xE002: 'tall', 0x100: 'box'}


def rectangle(pen, x0, y0, x1, y1):
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()


def tiny_font(path):
    """A box, a low bar, a tall bar and a blank; the box is mapped twice, once below MIN_CP."""
    shapes = {'box': [(0, 0, 600, 800)], 'bar': [(0, 300, 600, 500)], 'tall': [(200, -100, 400, 900)], 'blank': []}
    glyphs = {}
    for name, rects in shapes.items():
        pen = TTGlyphPen(None)
        for rect in rects:
            rectangle(pen, *rect)
        glyphs[name] = pen.glyph()
    font = FontBuilder(1000, isTTF=True)
    font.setupGlyphOrder(['.notdef'] + list(shapes))
    font.setupCharacterMap(CMAP)
    font.setupGlyf(dict(glyphs, **{'.notdef': glyphs['box']}))
    font.setupHorizontalMetrics({name: (1000, 0) for name in ['.notdef'] + list(shapes)})
    font.setupHorizontalHeader(ascent=880, descent=-120)
    font.setupNameTable({1: 'Tiny', 2: 'Regular', 4: 'Tiny', 6: 'Tiny-Regular'})
    font.setupOS2()
    font.setupPost()
    font.save(path)


class FontSweepTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.font = self.root / 'tiny.ttf'
        tiny_font(self.font)
        self.face = ImageFont.truetype(str(self.font), sweep.FONT_PX)

    def tearDown(self):
        self.tmp.cleanup()

    def query(self, name):
        """The rendering of one glyph of the tiny font, saved as a dark-on-white mask."""
        cp = next(cp for cp, glyph in CMAP.items() if glyph == name and cp >= sweep.MIN_CP)
        path = self.root / f'{name}.png'
        Image.fromarray(np.where(np.asarray(sweep.render(cp, self.face)) < 128, 0, 255).astype('uint8')).save(path)
        return path

    def test_scores_with_the_patchers_ruler_and_keeps_to_in_scope_codepoints(self):
        record, _ = sweep.image_query('box', self.query('box'))
        entry, kept = sweep.sweep_font(self.font, [record], 10)
        self.assertEqual(entry['swept'], 3)          # box, bar, tall; U+0100 is below the floor
        self.assertEqual(entry['blank'], 1)
        top = entry['top']['box']
        self.assertEqual(top[0]['cp'], 'U+2E80')
        self.assertEqual(top[0]['score'], 0.0)       # the query is that glyph's own rendering
        self.assertEqual({row['cp'] for row in top[1:]}, {'U+E001', 'U+E002'})
        # the listed number is the patcher's own measure of that glyph against the query
        second = int(top[1]['cp'][2:], 16)
        ink = np.asarray(sweep.render(second, self.face)) < 128
        self.assertEqual(top[1]['score'], round(chamfer(norm_ink(ink), record[1]), 4))

    def test_each_query_gets_its_own_ranking_and_a_donor_renders_from_the_given_fonts(self):
        box, _ = sweep.image_query('box', self.query('box'))
        tall, _ = sweep.donor_query(chr(0xE002), [self.font])
        self.assertEqual(tall[0], 'donor-U+E002')
        entry, kept = sweep.sweep_font(self.font, [box, tall], 2)
        self.assertEqual(list(entry['top']), ['box', 'donor-U+E002'])
        self.assertEqual([row['cp'] for row in kept[1]], [0xE002, 0x2E80])   # the donor is its own nearest glyph
        self.assertEqual(len(kept[0]), 2)                                    # only the requested number is kept
        with self.assertRaises(ValueError):
            sweep.donor_query('金', [self.font])

    def test_query_without_ink_is_refused(self):
        blank = self.root / 'blank.png'
        Image.new('L', (20, 20), 255).save(blank)
        with self.assertRaises(ValueError):
            sweep.image_query('blank', blank)

    def test_a_transparent_background_is_paper_and_a_small_query_keeps_a_white_margin(self):
        small = Image.new('RGBA', (40, 40), (0, 0, 0, 0))
        for x in range(15, 25):
            for y in range(16, 24):
                small.putpixel((x, y), (0, 0, 0, 255))
        path = self.root / 'small.png'
        small.save(path)
        record, image = sweep.image_query('small', path)
        self.assertEqual(record[2], [10, 8])        # only the opaque square counts as ink
        page = sweep.write_sheets(self.root / 'sheet', image, self.font, 'small', [{'cp': 0x2E80, 'score': 1.0}])
        with Image.open(page[0]) as sheet:
            self.assertEqual(sheet.getpixel((30, 50)), (255, 255, 255))   # the tile's corner is margin, not padding

    def test_review_pages_lead_with_the_query_and_are_recorded_with_the_ranking(self):
        query = self.query('box')
        record, image = sweep.image_query('box', query)
        pages = sweep.write_sheets(self.root / 'sweep', image, self.font, 'box', sweep.sweep_font(self.font, [record], 10)[1][0])
        self.assertEqual(len(pages), 1)              # three candidates fit one page
        with Image.open(pages[0]) as sheet:
            self.assertEqual(sheet.size[1], sweep.TILE + 70)
            self.assertGreater(sheet.size[0], 3 * sweep.TILE)   # the query and three candidates
        out = self.root / 'out.json'
        sweep.main([str(query), '--donor', chr(0xE002), '--output', str(out), '--font', str(self.font),
                    '--jobs', '1', '--top', '3', '--sheet', str(self.root / 'again')])
        result = json.loads(out.read_text())
        self.assertEqual([f['font'] for f in result['fonts']], ['tiny.ttf'])
        self.assertEqual(result['fonts'][0]['swept'], 3)
        self.assertEqual([q['name'] for q in result['queries']], ['box', 'donor-U+E002'])
        self.assertEqual(result['queries'][1]['char'], chr(0xE002))
        self.assertEqual([Path(p).name for p in result['review_sheets']],
                         ['again-tiny-box-1.png', 'again-tiny-donor-U+E002-1.png'])


if __name__ == '__main__':
    unittest.main()
