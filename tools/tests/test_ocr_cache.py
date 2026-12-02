"""Original ONNX cache: source isolation, fingerprints, blanks and read-only consumers."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eval'))
import kangxi_page_tool as kpt
import original_ocr as original
from prefetch_ocr import cache_valid

TEXT = '天地玄黃宇宙洪荒日月盈昃辰宿列張寒來暑往秋收冬藏'
SOURCE = {'requested': 'original', 'kind': 'original', 'fallback_reason': None}


class OcrCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / 'scan.jpg'
        self.image.write_bytes(b'image')
        self.store = Mock()
        self.store.get_page.return_value = {'scan_sha256': 'site-sha', 'scan_file': str(self.image)}
        for p in [patch.object(kpt.paths, 'OCR_CACHE_DIR', self.root / 'cache'),
                  patch.object(original, 'image_for', return_value=(self.image, SOURCE)),
                  patch.object(original, 'signature', return_value='algorithm')]:
            p.start(); self.addCleanup(p.stop)
        kpt.paths.OCR_CACHE_DIR.mkdir()

    def write(self, md=TEXT, **overrides):
        result = {'ok': True, 'page': 367, 'source': SOURCE, 'sha256': original.digest(self.image),
                  'algorithm': original.signature(), 'model': original.MODEL_ID,
                  'markdown': md, 'fetched_at': '2026-11-30', 'columns': {'majors': []}, **overrides}
        kpt._atomic_json(original.cache_path(367), result)
        return result

    def test_status_reader_and_prefetch_agree_and_ignore_site_cache(self):
        self.assertTrue(kpt.ocr_cache_write(367, self.store, TEXT))  # legacy import
        self.assertIsNone(kpt._ocr_cache_read(367, self.store))
        for md in [TEXT, '寧', '']:
            self.write(md)
            self.assertTrue(cache_valid(367, self.store))
            self.assertEqual(kpt._ocr_cache_read(367, self.store), md)
        self.write(model='paddle')
        self.assertFalse(cache_valid(367, self.store))
        self.write(source={**SOURCE, 'kind': 'site'})
        self.assertFalse(cache_valid(367, self.store))
        original.cache_path(367).write_text('broken')
        self.assertEqual(kpt._ocr_cache_meta(367, '')['state'], 'stale')

    def test_failure_retries_then_cache_is_used_and_image_changes_invalidate(self):
        def success(*args, **kwargs):
            return self.write()
        with patch.object(kpt, '_original_call', return_value={'ok': False}) as submit:
            self.assertIsNone(kpt.page_ocr(367, store=self.store))
            self.assertFalse(original.cache_path(367).exists())
            submit.side_effect = success
            self.assertEqual(kpt.page_ocr(367, store=self.store), TEXT)
            self.assertEqual(kpt.page_ocr(367, store=self.store), TEXT)
            self.assertEqual(submit.call_count, 2)
            self.image.write_bytes(b'new-image')
            self.assertEqual(kpt.page_ocr(367, store=self.store), TEXT)
            self.assertEqual(submit.call_count, 3)
            with patch.object(original, 'signature', return_value='new-algorithm'):
                self.assertEqual(kpt.page_ocr(367, store=self.store), TEXT)
            self.assertEqual(submit.call_count, 4)

    def write_verdict(self, **overrides):
        """版框检测的定论（空页、封面）在缓存里的样子：识别子进程写下，加页与预取读到。"""
        result = {'ok': False, 'failed': 'reject', 'error': 'no narrow horizontal frame strokes', 'page': 367,
                  'source': SOURCE, 'sha256': original.digest(self.image), 'algorithm': original.signature(),
                  'model': original.MODEL_ID, 'fetched_at': '2026-12-02', **overrides}
        kpt._atomic_json(original.cache_path(367), result)
        return result

    def test_settled_no_result_page_costs_no_subprocess(self):
        """空页、封面以前每次加页、每一轮预取都重测一遍（2–3 秒）才换回同一句拒绝。"""
        self.write_verdict()
        with patch.object(kpt, '_original_call', side_effect=AssertionError('又起了子进程')) as submit:
            self.assertIsNone(kpt.page_ocr(367, store=self.store))
            self.assertEqual(kpt.page_columns(367, source='original'),
                             {'page': 367, 'error': '原图版框／字格检测无结果：no narrow horizontal frame strokes'})
            self.assertEqual(kpt._ocr_cache_meta(367, '')['state'], 'failed')
            self.assertFalse(cache_valid(367, self.store))
            self.assertIsNone(kpt._ocr_cache_read(367, self.store))
        submit.assert_not_called()

    def test_settled_page_is_measured_again_once_the_algorithm_changes(self):
        self.write_verdict()
        with patch.object(original, 'signature', return_value='next-algorithm'):
            self.assertEqual(kpt._ocr_cache_meta(367, '')['state'], 'stale')
            with patch.object(kpt, '_original_call', return_value={'ok': False}) as submit:
                self.assertIsNone(kpt.page_ocr(367, store=self.store))
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(submit.call_args.args, ('ocr', 367))

    def test_columns_come_from_the_cache_or_the_subprocess(self):
        self.write()
        self.assertEqual(kpt.page_columns(367, source='original'), {'majors': []})
        original.cache_path(367).unlink()
        with patch.object(kpt, '_original_call', return_value={'ok': True, 'majors': [1]}) as call:
            self.assertEqual(kpt.page_columns(367, source='original'), {'ok': True, 'majors': [1]})
        call.assert_called_once_with('columns', 367)

    def test_legacy_write_never_overwrites_original_result(self):
        self.write('')
        self.assertTrue(kpt.ocr_cache_write(367, self.store, TEXT))
        self.assertEqual(kpt._ocr_cache_read(367, self.store), '')

    def test_alignment_reads_cache_without_starting_inference(self):
        with patch.object(kpt, '_original_call', side_effect=AssertionError('read submitted OCR')):
            end, _, _ = kpt.ocr_page_cut(367, TEXT, self.store)
            self.assertIsNone(end)
            bands = [[TEXT]]
            self.assertEqual(kpt.ocr_fold_page_lines(367, bands, self.store)[0], bands)
            self.assertFalse(original.cache_path(367).exists())
