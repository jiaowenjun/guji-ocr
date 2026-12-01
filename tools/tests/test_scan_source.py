"""scan_source：plain 开只对本地存的那一面给原始图，另一面保留站点图、不拿对面顶替。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dataset'))
import scan_source
from crawl.kangxi_page_map import ORIGINAL_DIR, PLAIN_HALF, build_spreads, plain_half

# 第 805–809 开：两对正文页夹着寅集中/下分卷处的一对 plain 开（站点 1613–1616），末尾一个表里没有的 plain 开
TEST_SPREADS = [
    {'vol_dir': '03.寅集', 'vol': '03', 'page': 156, 'kind': 'pair', 'L': '03_0156_L.jpg', 'R': '03_0156_R.jpg', 'plain': None},
    {'vol_dir': '03.寅集', 'vol': '03', 'page': 157, 'kind': 'plain', 'L': None, 'R': None, 'plain': '03_0157.jpg'},
    {'vol_dir': '03.寅集', 'vol': '03', 'page': 158, 'kind': 'plain', 'L': None, 'R': None, 'plain': '03_0158.jpg'},
    {'vol_dir': '03.寅集', 'vol': '03', 'page': 159, 'kind': 'pair', 'L': '03_0159_L.jpg', 'R': '03_0159_R.jpg', 'plain': None},
    {'vol_dir': '99.测试', 'vol': '99', 'page': 1, 'kind': 'plain', 'L': None, 'R': None, 'plain': '99_0001.jpg'},
]
SITE = {'requested': 'original', 'kind': 'site', 'fallback_reason': 'plain-spread'}
ORIGINAL = {'requested': 'original', 'kind': 'original', 'fallback_reason': None}


class ResolvePlainSpreadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.site = root / 'site'
        self.site.mkdir()
        pages = list(range(1611, 1621))
        for n in pages:
            (self.site / f'{n:04d}.jpg').write_bytes(b'site')
        (root / 'manifest.json').write_text(json.dumps({
            'images_dir': 'site', 'pages': [{'page': n, 'image': f'{n:04d}.jpg'} for n in pages],
        }), encoding='utf-8')
        self.manifest = root / 'manifest.json'
        original = root / 'pages_original'
        files = {}
        for s in TEST_SPREADS:
            (original / s['vol_dir']).mkdir(parents=True, exist_ok=True)
            for key in ('L', 'R', 'plain'):
                if s[key]:
                    (original / s['vol_dir'] / s[key]).write_bytes(b'original')
                    files[s[key]] = original / s['vol_dir'] / s[key]
        spreads = [None] * 805 + [dict(s, **{k: files.get(s[k]) for k in ('L', 'R', 'plain') if s[k]}) for s in TEST_SPREADS]
        patcher = patch.object(scan_source, 'original_spreads', return_value=spreads)
        patcher.start()
        self.addCleanup(patcher.stop)

    def resolve(self, page, **kwargs):
        image, source = scan_source.resolve_source(page, self.manifest, **kwargs)
        return image.name, source

    def test_plain_leaf_is_served_from_the_original_for_the_face_it_holds(self):
        self.assertEqual(self.resolve(1613), ('03_0157.jpg', ORIGINAL))  # 第 807 开右半：无题签书衣
        self.assertEqual(self.resolve(1616), ('03_0158.jpg', ORIGINAL))  # 第 808 开左半：题签书衣

    def test_the_other_face_keeps_the_site_image(self):
        # 站点 1614/1615 是御製扉页，原始集没有：各给各的站点图，不拿 03_0157/03_0158 顶替
        self.assertEqual(self.resolve(1614), ('1614.jpg', SITE))
        self.assertEqual(self.resolve(1615), ('1615.jpg', SITE))

    def test_plain_leaf_missing_from_the_table_keeps_both_site_images(self):
        self.assertEqual(self.resolve(1619), ('1619.jpg', SITE))
        self.assertEqual(self.resolve(1620), ('1620.jpg', SITE))

    def test_pair_spreads_and_explicit_site_requests_are_unchanged(self):
        self.assertEqual(self.resolve(1611), ('03_0156_R.jpg', ORIGINAL))
        self.assertEqual(self.resolve(1612), ('03_0156_L.jpg', ORIGINAL))
        self.assertEqual(self.resolve(1617), ('03_0159_R.jpg', ORIGINAL))
        self.assertEqual(self.resolve(1613, source='site'), ('1613.jpg', {'requested': 'site', 'kind': 'site', 'fallback_reason': None}))

    def test_a_missing_original_file_is_still_refused(self):
        scan_source.original_spreads()[806]['plain'].unlink()
        with self.assertRaisesRegex(ValueError, '扫描图不存在'):
            self.resolve(1613)


class PlainHalfTableTest(unittest.TestCase):
    def test_lookup(self):
        self.assertEqual(plain_half('03', 157), 'R')
        self.assertEqual(plain_half('03', 158), 'L')
        self.assertIsNone(plain_half('03', 156))  # 正文开不在表里
        self.assertIsNone(plain_half('99', 1))  # 表里没有的卷

    def test_each_volume_alternates_cover_faces_starting_with_the_front_cover(self):
        # 卷首书衣是左面（偶数页），之后右、左交替，卷末是右面：卷内第 k 个 plain 开（0 基）k 偶 → L、k 奇 → R
        self.assertEqual(len(PLAIN_HALF), 14)
        for vol, pages in PLAIN_HALF.items():
            halves = [pages[p] for p in sorted(pages)]
            self.assertEqual(halves, list('LR' * len(halves))[:len(halves)], vol)
        self.assertEqual(sum(len(pages) for pages in PLAIN_HALF.values()), 80)

    def test_table_lists_exactly_the_plain_leaves_on_disk(self):
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        on_disk = {(s['vol'], s['page']) for s in build_spreads() if s['kind'] == 'plain'}
        listed = {(vol, page) for vol, pages in PLAIN_HALF.items() for page in pages}
        self.assertEqual(on_disk, listed)

    def test_real_leaves_resolve_the_way_the_table_says(self):
        if not ORIGINAL_DIR.is_dir():
            self.skipTest('原始扫描图目录未挂载')
        scan_source.original_spreads.cache_clear()
        with tempfile.TemporaryDirectory() as tmp:
            # 临时清单只借真实站点图目录；页号不在清单里也能解析
            manifest = Path(tmp) / 'manifest.json'
            manifest.write_text(json.dumps({'images_dir': str(scan_source.paths.RAW_KANGXI_PAGES), 'pages': []}), encoding='utf-8')
            for page, name in ((1613, '03_0157.jpg'), (1616, '03_0158.jpg')):
                image, source = scan_source.resolve_source(page, manifest, allow_unlisted=True)
                self.assertEqual((image.name, source), (name, ORIGINAL))
            for page in (1614, 1615):
                image, source = scan_source.resolve_source(page, manifest, allow_unlisted=True)
                self.assertEqual((image.name, source), (f'{page:04d}.jpg', SITE))


if __name__ == '__main__':
    unittest.main()
