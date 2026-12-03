"""Stored scan-grid results: served again for the same scan under the same detector, never else."""
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
import scan_grid as module

# 真实的指纹输入，在 setUp 换掉之前取。
REAL_SOURCES, REAL_LIBRARIES = module.SOURCES, module.LIBRARIES
# 产出检测结果的三份源码与标签模板
DETECTORS = (module, module.ocr_scan, module.ocr_scan.segmentation, module.ocr_scan.RING_LABEL_FILE)
FIXTURE = Path(__file__).parent / 'fixtures' / 'kangxi-0578.jpg'
GRID = ('band_boxes', 'protected_rows', 'detect_blank_cells')   # 字格与空格的三步
BOXES = [[100 - i * 120, 168 + i, 220 - i * 120, 1564 + i] for i in range(8)]
RINGS = [{'band': 0, 'x': 160, 'y': 200, 'r': 22.5, 'row': 2.0, 'label': '增'}]
EXPECTED = {'ok': True, 'width': 64, 'height': 64, 'bands': BOXES,
            'blank_cells': [{'band': 0, 'col': 1, 'row': 3}],
            'large_rows': [[0, 1]] * 8, 'centered_rows': [[]] * 8, 'rings': RINGS}
PLAIN = {key: value for key, value in EXPECTED.items() if key != 'rings'}


class ScanGridCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cache = self.root / 'cache'
        self.scan = self.root / 'scan.png'
        self.paint(200)
        self.manifest = self.root / 'manifest.json'
        self.manifest.write_text(json.dumps({'images_dir': '.', 'pages': [{'page': 578, 'image': 'scan.png'}]}))
        # 指纹只取这个临时文件和一个固定的版本串。别的会话此刻也许正改着真的检测源码——那会让缓存
        # 正当地失效，却不该让这些测试时灵时不灵。
        self.source = self.root / 'detector.py'
        self.source.write_text('threshold = 1', encoding='utf-8')
        for name, value in (('SOURCES', (self.source,)), ('LIBRARIES', 'numpy 0 / Pillow 0')):
            pinned = patch.object(module, name, value)
            pinned.start()
            self.addCleanup(pinned.stop)

    def paint(self, tone):
        Image.new('L', (64, 64), tone).save(self.scan)

    def stand_ins(self):
        """Stand-ins for the four measurement steps: they only count their calls. Returns the count."""
        calls = []
        for name, value in (('band_boxes', BOXES),
                            ('protected_rows', [{'large': rows, 'centered': []} for rows in EXPECTED['large_rows']]),
                            ('detect_blank_cells', EXPECTED['blank_cells']), ('detect_rings', RINGS)):
            stub = patch.object(module, name, side_effect=lambda *args, name=name, value=value, **kwargs:
                                calls.append(name) or copy.deepcopy(value))
            stub.start()
            self.addCleanup(stub.stop)
        return calls

    def read(self):
        return json.loads((self.cache / '0578.json').read_text(encoding='utf-8'))

    def test_every_detector_source_and_the_templates_are_fingerprinted(self):
        self.assertEqual(set(REAL_SOURCES), {Path(m.__file__).resolve() for m in DETECTORS[:3]} | {DETECTORS[3], Path(module.body_frame.__file__).resolve()})
        with patch.object(module, 'SOURCES', REAL_SOURCES), patch.object(module, 'LIBRARIES', REAL_LIBRARIES):
            digest, real = module.algorithm_digest(), module._file_digest
            for source in REAL_SOURCES:
                if not source.is_file():
                    continue
                with self.subTest(source=source.name), patch.object(
                        module, '_file_digest',
                        lambda path, source=source: 'changed' if Path(path) == source else real(path)):
                    self.assertNotEqual(module.algorithm_digest(), digest)

    def test_the_digest_follows_the_sources_the_templates_and_the_libraries(self):
        source, templates = self.root / 'ocr_scan.py', self.root / 'ring-labels.json'
        source.write_text('one', encoding='utf-8')
        with patch.object(module, 'SOURCES', (source, templates)):
            one = module.algorithm_digest()                 # 没有模板文件
            templates.write_text('{}', encoding='utf-8')
            two = module.algorithm_digest()
            source.write_text('two', encoding='utf-8')
            three = module.algorithm_digest()
            templates.unlink()
            four = module.algorithm_digest()
            with patch.object(module, 'LIBRARIES', 'numpy 9 / Pillow 9'):
                five = module.algorithm_digest()
            self.assertEqual(len({one, two, three, four, five}), 5)
            source.write_text('one', encoding='utf-8')
            self.assertEqual(module.algorithm_digest(), one)   # 回到最初的状态：最初的指纹

    def test_the_same_scan_is_measured_once_and_served_again(self):
        calls = self.stand_ins()
        first = module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        self.assertEqual(first, EXPECTED)
        self.assertEqual(calls, [*GRID, 'detect_rings'])
        self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache), first)
        self.assertEqual(calls, [*GRID, 'detect_rings'])
        # 不带圈注的请求：同一份结果去掉圈注
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)
        self.assertEqual(calls, [*GRID, 'detect_rings'])
        self.assertEqual([p.name for p in self.cache.iterdir()], ['0578.json'])
        self.assertEqual(self.read()['result'], EXPECTED)

    def test_rings_asked_for_later_cost_only_their_own_step(self):
        calls = self.stand_ins()
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)
        self.assertEqual(calls, list(GRID))
        self.assertEqual(self.read()['result'], PLAIN)
        # 圈注按存下的同一份大列框检测，字格与空格不再重测
        self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache), EXPECTED)
        self.assertEqual(calls, [*GRID, 'detect_rings'])
        self.assertEqual(self.read()['result'], EXPECTED)
        self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache), EXPECTED)
        self.assertEqual(calls, [*GRID, 'detect_rings'])

    def test_a_changed_scan_is_measured_again(self):
        calls = self.stand_ins()
        module.scan_grid({'page': 578}, self.manifest, self.cache)
        self.paint(90)                                     # 同一个文件名，别的图
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)
        self.assertEqual(calls, [*GRID, *GRID])
        module.scan_grid({'page': 578}, self.manifest, self.cache)
        self.assertEqual(calls, [*GRID, *GRID])

    def test_a_changed_detector_invalidates_every_stored_result(self):
        calls = self.stand_ins()
        module.scan_grid({'page': 578}, self.manifest, self.cache)
        self.source.write_text('threshold = 2', encoding='utf-8')     # 检测源码改了一处
        module.scan_grid({'page': 578}, self.manifest, self.cache)    # 旧结果不作数，重测
        module.scan_grid({'page': 578}, self.manifest, self.cache)    # 新检测的结果留下
        self.assertEqual(calls, [*GRID] * 2)
        with patch.object(module, 'LIBRARIES', 'numpy 2.0 / Pillow 12.0'):
            self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)   # 升级数值库同样重测
        self.assertEqual(calls, [*GRID] * 3)

    def test_a_damaged_or_foreign_entry_is_measured_again_and_replaced(self):
        calls = self.stand_ins()
        good = {'page': 578, 'sha256': module._file_digest(self.scan),
                'algorithm': module.algorithm_digest(), 'result': PLAIN}
        for name, content in (
                ('truncated', '{"page": 578, "result": {'), ('not an object', '[]'),
                ('another page', json.dumps({**good, 'page': 577})),
                ('another scan', json.dumps({**good, 'sha256': '0' * 64})),
                ('another detector', json.dumps({**good, 'algorithm': '0' * 64})),
                ('half a result', json.dumps({**good, 'result': {'ok': True}})),
                ('rings not a list', json.dumps({**good, 'result': {**PLAIN, 'rings': {}}})),
                ('no rings key', json.dumps({**good, 'result': PLAIN}))):
            with self.subTest(name=name):
                self.cache.mkdir(exist_ok=True)
                (self.cache / '0578.json').write_text(content, encoding='utf-8')
                self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache), EXPECTED)
        # 前六种整个重测；圈注残缺的两种字格与空格照用，只补圈注
        self.assertEqual(calls.count('band_boxes'), 6)
        self.assertEqual(calls.count('detect_rings'), 8)
        self.assertEqual(self.read(), {**good, 'result': EXPECTED})
        module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        self.assertEqual(len(calls), 6 * 3 + 8)

    def test_a_cache_that_cannot_be_written_costs_only_the_next_measurement(self):
        calls = self.stand_ins()
        blocked = self.root / 'occupied'
        blocked.write_text('', encoding='utf-8')             # 该路径上是一个文件，建不了目录
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, blocked), PLAIN)
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, blocked), PLAIN)
        self.assertEqual(calls, [*GRID, *GRID])
        with patch('os.replace', side_effect=OSError('disk full')):
            self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)
        self.assertEqual(list(self.cache.iterdir()), [])      # 不留半截文件
        self.assertEqual(module.scan_grid({'page': 578}, self.manifest, self.cache), PLAIN)
        self.assertEqual(calls, [*GRID] * 4)

    def test_a_failed_measurement_stores_nothing(self):
        self.stand_ins()
        self.cache.mkdir()
        with patch.object(module, 'band_boxes', side_effect=ValueError('No scan frame/grid evidence')):
            with self.assertRaises(ValueError):
                module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        with patch.object(module, 'detect_rings', side_effect=ValueError('unreadable')):
            with self.assertRaises(ValueError):
                module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        self.assertEqual(list(self.cache.iterdir()), [])
        # 字格与空格已经存下的结果，不因圈注检测失败而丢失
        module.scan_grid({'page': 578}, self.manifest, self.cache)
        before = (self.cache / '0578.json').read_bytes()
        with patch.object(module, 'detect_rings', side_effect=ValueError('unreadable')):
            with self.assertRaises(ValueError):
                module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        self.assertEqual((self.cache / '0578.json').read_bytes(), before)
        # 页码无效：既不碰图也不碰缓存
        with self.assertRaises(ValueError):
            module.scan_grid({'page': 0}, Path('/missing'), self.root / 'never')
        self.assertFalse((self.root / 'never').exists())

    def test_without_a_cache_nothing_is_stored_or_served(self):
        calls = self.stand_ins()
        stored = module.scan_grid({'page': 578, 'rings': True}, self.manifest, self.cache)
        before = (self.cache / '0578.json').read_bytes()
        # 库函数逐次检测：换了检测器的实验不会被缓存里的结果顶掉
        self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest), stored)
        with patch.object(module, 'detect_rings', return_value=[]):
            self.assertEqual(module.scan_grid({'page': 578, 'rings': True}, self.manifest)['rings'], [])
        self.assertEqual(calls, [*GRID, 'detect_rings'] * 2 + list(GRID))
        self.assertEqual((self.cache / '0578.json').read_bytes(), before)

    def test_a_page_without_small_text_is_stored_and_served_like_a_grid(self):
        # 原图路径：空白页、衬纸、封面、部封面没有小字可对齐，scan_original 不抛错而是报 kind。
        # 这份结果进缓存，再次请求不必重算；CLI 以 0 退出、原样输出。真正的失败照旧什么都不存。
        import original_grid, scan_source
        source = {'requested': 'original', 'kind': 'original', 'fallback_reason': None}
        request = {'page': 578, 'source': 'original', 'rings': True}
        found = original_grid.no_small_text(Image.new('L', (64, 64)), 'no frame: blank')
        with patch.object(scan_source, 'resolve_source', return_value=(self.scan, source)), \
                patch.object(original_grid, 'scan_original', return_value=found) as measuring:
            first = module.scan_grid(request, self.manifest, self.cache)
            self.assertEqual(module.scan_grid(request, self.manifest, self.cache), first)
            self.assertEqual(measuring.call_count, 1)
            self.assertEqual(first, {**found, 'source': source})
            self.assertEqual(json.loads((self.cache / 'original' / '0578.json').read_text(encoding='utf-8'))['result'], first)
            self.assertEqual(module.scan_grid({**request, 'rings': False}, self.manifest, self.cache),
                             {key: value for key, value in first.items() if key != 'rings'})
            out = io.StringIO()
            with patch.object(module, 'MANIFEST', self.manifest), \
                    patch.object(module.paths, 'SCAN_GRID_CACHE_DIR', self.cache), \
                    patch('sys.stdin', io.StringIO(json.dumps(request))), contextlib.redirect_stdout(out):
                code = module.main()
            self.assertEqual(code, 0)
            self.assertEqual(out.getvalue(), json.dumps(first, ensure_ascii=False) + '\n')
            self.assertEqual(measuring.call_count, 1)
            with patch.object(original_grid, 'scan_original', side_effect=original_grid.Reject('版框相持不下')), \
                    self.assertRaises(original_grid.Reject):
                module.scan_grid(request, self.manifest, self.root / 'never')
        self.assertFalse((self.root / 'never').exists())

    def test_the_cli_serves_the_stored_result_byte_for_byte(self):
        self.manifest.write_text(json.dumps({'images_dir': str(FIXTURE.parent.resolve()),
                                             'pages': [{'page': 578, 'image': FIXTURE.name}]}))

        def run(body, cache=None):
            out = io.StringIO()
            with patch.object(module, 'MANIFEST', self.manifest), \
                    patch.object(module.paths, 'SCAN_GRID_CACHE_DIR', cache or self.cache), \
                    patch('sys.stdin', io.StringIO(body)), contextlib.redirect_stdout(out):
                code = module.main()
            return code, out.getvalue()

        with patch.object(module, 'band_boxes', wraps=module.band_boxes) as measuring:
            code, measured = run(json.dumps({'page': 578, 'rings': True}))
            self.assertEqual(code, 0)
            self.assertEqual(run(json.dumps({'page': 578, 'rings': True})), (0, measured))
            self.assertEqual(measuring.call_count, 1)
            self.assertEqual(sorted(p.name for p in self.cache.iterdir()), ['0578.json'])
            # 与不带缓存的逐次检测逐字节一致；只请求字格和空格时同样来自这一份
            fresh = json.dumps(module.scan_grid({'page': 578, 'rings': True}, self.manifest), ensure_ascii=False) + '\n'
            self.assertEqual(measured, fresh)
            self.assertEqual(run(json.dumps({'page': 578})),
                             (0, json.dumps(module.scan_grid({'page': 578}, self.manifest), ensure_ascii=False) + '\n'))
            self.assertEqual(measuring.call_count, 3)
        self.assertEqual(run(json.dumps({'page': 0}), self.root / 'never'),
                         (1, json.dumps({'ok': False, 'error': '原图字格页码无效'}, ensure_ascii=False) + '\n'))
        self.assertFalse((self.root / 'never').exists())


if __name__ == '__main__':
    unittest.main()
