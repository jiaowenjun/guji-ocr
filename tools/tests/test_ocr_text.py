"""OCR 文本归一（tools/dataset/ocr_text.py）：与前端 ocr-support.ts 同口径；临时缓存，无网络。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
import kangxi_page_tool as kpt
import ocr_text

TEXT = '天地玄黃宇宙洪荒日月盈昃辰宿列張寒來暑往秋收冬藏'


def column(markdown, index):
    return {'index': index, 'x1': 100 * index, 'x2': 100 * index + 50, 'markdown': markdown}


COLUMNS = {'model': 'paddle', 'columns': [
    column('<table><tr><td style="text-align: center;">字</td></tr></table> ab 12', 1),
    *[column(f'第{i}列・韻', i + 2) for i in range(7)]]}


class OcrTextTest(unittest.TestCase):
    def test_whole_drops_side_title_groups_at_the_end_only(self):
        self.assertEqual(ocr_text.whole_text({'markdown': f'{TEXT}\n\n子集上\n\n康熙字典'}), TEXT)
        # 第三个题签组不剔；正文里的「康熙字典」因为组长而不剔
        long = TEXT + '康熙字典者古今韻書之總匯也凡五萬餘字'
        self.assertEqual(ocr_text.whole_text({'markdown': f'{TEXT}\n\n子集上\n\n丑集中\n\n寅集下'}), TEXT + '子集上')
        self.assertEqual(ocr_text.whole_text({'markdown': long}), long)

    def test_whole_rejects_short_foreign_or_malformed(self):
        self.assertIsNone(ocr_text.whole_text({'markdown': '甲乙丙'}))
        self.assertIsNone(ocr_text.whole_text({'markdown': TEXT, 'model': 'other'}))
        self.assertIsNone(ocr_text.whole_text({'markdown': 42}))
        self.assertIsNone(ocr_text.whole_text(None))
        self.assertEqual(ocr_text.whole_text({'markdown': f'{TEXT}\n\n乙，丙。*'}), TEXT + '乙丙')

    def test_whole_ignores_both_book_bracket_spellings(self):
        """OCR 会把黑框读成 〔〕；与 【】 同为书名框，两种写法都不计入正文。"""
        self.assertEqual(ocr_text.whole_text({'markdown': f'{TEXT}〔乙〕【丙】'}), TEXT + '乙丙')

    def test_columns_need_all_eight_and_keep_han_only(self):
        self.assertEqual(ocr_text.columns_text(COLUMNS), '字' + '第列韻' * 7)
        missing = [dict(c, markdown=None) if c['index'] == 4 else c for c in COLUMNS['columns']]
        self.assertIsNone(ocr_text.columns_text(dict(COLUMNS, columns=missing)))
        self.assertIsNone(ocr_text.columns_text(dict(COLUMNS, columns=COLUMNS['columns'][1:])))
        self.assertIsNone(ocr_text.columns_text({'columns': COLUMNS['columns']}))
        self.assertIsNone(ocr_text.columns_text(None))

    def test_page_reads_the_cache_files_the_front_end_serves(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(kpt.paths, 'OCR_CACHE_DIR', Path(tmp)):
            (Path(tmp) / 'columns').mkdir()
            (Path(tmp) / '0593.json').write_text(json.dumps({'markdown': TEXT}, ensure_ascii=False), encoding='utf-8')
            (Path(tmp) / 'columns' / '0593.json').write_text(json.dumps(COLUMNS, ensure_ascii=False), encoding='utf-8')
            self.assertEqual(ocr_text.page_ocr_text(593), {'page': 593, 'whole': TEXT, 'columns': '字' + '第列韻' * 7})
            # 分列缓存有一列没有结果 → 只有整页一路；整页也没有 → 两路都没有
            (Path(tmp) / 'columns' / '0593.json').write_text(json.dumps(
                dict(COLUMNS, columns=[dict(COLUMNS['columns'][0], markdown=None)] + COLUMNS['columns'][1:]), ensure_ascii=False), encoding='utf-8')
            self.assertEqual(ocr_text.page_ocr_text(593), {'page': 593, 'whole': TEXT, 'columns': None})
            self.assertEqual(ocr_text.page_ocr_text(594), {'page': 594, 'whole': None, 'columns': None})


if __name__ == '__main__':
    unittest.main()
