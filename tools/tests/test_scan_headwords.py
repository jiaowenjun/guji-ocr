"""Headword slots that are not one connected wide stroke: left-right characters broken at the
band axis (the 刂 section), judged from their blocks. Real crops are grayscale pixels of @655."""
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
from ocr_scan import _scan_large_rows

PAPER, INK = 220, 40
# One band 120 wide and 1440 tall: a cell is 60 px, the axis is x = 60, the strip x = 6..114.
BAND = (0, 0, 120, 1440)
FIXTURES = Path(__file__).parent / 'fixtures'
# (fixture, band box within the crop, rows the headwords occupy)
CROPS = {
    # 𠝄: a wide left block and 刂, neither qualifying alone
    'kangxi-0655-split-pair.png': ([2.0, 12.5, 121.0, 1404.0], [6, 7]),
    # 㓯: a small but dense left half and 刂
    'kangxi-0655-small-left.png': ([3.6, -1109.5, 120.8, 274.8], [22, 23]),
    # 㓱: a left half in fragments and 刂
    'kangxi-0655-sparse-left.png': ([4.4, -285.0, 117.0, 1113.7], [6, 7]),
    # 𠝃: in the band's last cell
    'kangxi-0655-last-cell.png': ([2.0, -1185.0, 121.0, 199.3], [22, 23]),
}


def page():
    image = Image.new('L', (120, 1440), PAPER)
    return image, ImageDraw.Draw(image)


def left_block(draw, top=372, height=60, left=7, right=66):
    """A wide short block in the left column: a headword's left half (0.98 cells wide)."""
    draw.rectangle([left, top, right, top + height], fill=INK)


def knife(draw, top=372, height=96, left=84, right=106):
    """A tall narrow block right of the axis: 刂, 1.6 rows tall and 0.37 cells wide."""
    draw.rectangle([left, top, right, top + height], fill=INK)


class SplitHeadwordTests(unittest.TestCase):
    def test_a_headword_broken_at_the_axis_is_judged_as_a_whole(self):
        image, draw = page()
        right = [80, 372, 112, 468]                       # 0.53 cells wide: no knife, only tall
        left_block(draw); draw.rectangle(right, fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {6, 7})
        for alone in ('left', 'right'):                   # neither block is a headword by itself
            image, draw = page()
            if alone == 'left':
                left_block(draw)
            else:
                draw.rectangle(right, fill=INK)
            self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set(), alone)

    def test_a_tall_narrow_block_is_a_headword_however_small_its_other_half(self):
        image, draw = page()
        draw.rectangle([36, 380, 60, 424], fill=INK)      # the other half: not a block
        knife(draw)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {6, 7})

    def test_small_text_is_never_judged_as_a_headword(self):
        image, draw = page()                              # two small glyphs side by side
        for box in ([12, 376, 54, 420], [66, 376, 108, 420]):
            draw.rectangle(box, fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())

    def test_blocks_apart_or_a_thin_rule_do_not_make_a_headword(self):
        image, draw = page()                              # on opposite sides but two rows apart
        left_block(draw); knife(draw, top=492, left=80, right=112)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())
        image, draw = page()                              # a label frame's thin side is no half
        left_block(draw); draw.rectangle([70, 372, 76, 468], fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())

    def test_a_block_clipped_by_the_strip_edge_is_a_neighbouring_column_not_a_headword(self):
        image, draw = page()
        knife(draw, left=6, right=28)                     # touches the strip's left edge
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())
        image, draw = page()                              # one pixel inside, it is 刂
        knife(draw, left=7, right=29)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {6, 7})

    def test_a_block_taller_than_its_two_rows_is_stacked_small_text(self):
        image, draw = page()
        left_block(draw, top=360, height=120)             # 2.0 rows
        knife(draw, left=80, right=112)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())

    def test_a_sparse_block_is_not_a_headwords_half(self):
        image, draw = page()                              # a hollow frame: 6% of a cell
        draw.rectangle([7, 372, 66, 420], outline=INK, width=2)
        knife(draw, left=80, right=112)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())

    def test_between_the_band_edge_and_the_page_rule_is_margin(self):
        image, draw = page()                              # blocks above the rule at row 2
        left_block(draw, top=12, height=60); knife(draw, top=6, height=102, left=80, right=112)
        draw.rectangle([0, 120, 119, 124], fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())
        image, draw = page()                              # the same blocks below the rule are text
        left_block(draw, top=132, height=60); knife(draw, top=126, height=102, left=80, right=112)
        draw.rectangle([0, 120, 119, 124], fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {2, 3})

    def test_a_candidate_cutting_across_a_recognised_cell_is_not_another_headword(self):
        image, draw = page()
        knife(draw, top=420)                              # rows 7-8.6 on its own: a headword
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {7, 8})
        image, draw = page()                              # beside a wide headword in rows 6-7
        draw.rectangle([7, 372, 112, 428], fill=INK)
        knife(draw, top=434)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {6, 7})

    def test_a_short_stroke_a_thin_stroke_or_two_fragments_on_one_side_are_not_a_half(self):
        right = [80, 372, 112, 468]                       # a wide block on the right, no knife
        image, draw = page()                              # a wide stroke less than half a row tall
        left_block(draw, top=402, height=24); draw.rectangle(right, fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())
        image, draw = page()                              # a thin diagonal with a wide bounding box
        draw.line([9, 372, 64, 484], fill=INK, width=4); draw.rectangle(right, fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())
        image, draw = page()                              # the left half in two pieces, nothing on the right
        left_block(draw, top=372, height=34); left_block(draw, top=410, height=34)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), set())

    def test_a_pair_straddling_a_row_boundary_belongs_to_the_rows_it_fills_most(self):
        image, draw = page()                              # rows 6.9–7.4 on the left, 7.5–8.1 on the right
        left_block(draw, top=413, height=29, left=7, right=62)
        draw.rectangle([56, 449, 113, 486], fill=INK)
        self.assertEqual(_scan_large_rows(np.asarray(image), BAND), {7, 8})

    def test_headwords_of_the_knife_section_on_the_scan(self):
        for name, (box, rows) in CROPS.items():
            with self.subTest(fixture=name), Image.open(FIXTURES / name) as image:
                gray = np.asarray(image.convert('L'))
                self.assertEqual(_scan_large_rows(gray, box), set(rows))


if __name__ == '__main__':
    unittest.main()
