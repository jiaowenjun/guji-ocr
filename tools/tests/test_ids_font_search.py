"""Same-form workflow contracts: evidence binding, full sweep, cache and review."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
from zipfile import ZipFile

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'fonts'))
from ids_font_compose import Composer, FONT_NAMES, file_hash, json_write
from ids_font_search import (atomic_json, export_job, prepare_queries, read_json, review_summary,
                             run_job, save_review, snapshot, verified_search)
from tools.tests.test_ids_font_compose import fixture_font


class ShapeWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.jobs = self.root/'var/font-authoring/search-jobs'
        self.jobs.mkdir(parents=True)
        fonts = self.root/'apps/guji-preview-grid/public/fonts'
        fonts.mkdir(parents=True)
        for name in FONT_NAMES:
            fixture_font(fonts/name, {ord(c): f'g{ord(c):X}' for c in '木火丁㐺'})
        reg = self.root/'apps/guji-preview-grid/src/pua-registry.json'
        reg.parent.mkdir(parents=True)
        json_write(reg, {'glyphs': []})
        self.composer = Composer(self.root)
        self.result = self.composer.compose({'ids': '⿰木火', 'use_recipe': False})
        self.b_request = {'checkpoint': 'B', 'composition': self.result['request'],
                          'expected_glyph': self.result['recipe']['approved_glyph']['compiled_sha256'],
                          'expected_fonts': self.result['source_fonts'],
                          'candidate_generated_at': self.result['generated_at']}
        image = Image.new('L', (48, 48), 255)
        for x in range(12, 36):
            for y in range(8, 40):
                image.putpixel((x, y), 0)
        raw = BytesIO(); image.save(raw, 'PNG')
        self.a_request = {'checkpoint': 'A', 'ids': '⿰木火', 'screenshot': base64.b64encode(raw.getvalue()).decode(), 'donors': '木火'}

    def tearDown(self):
        for font in self.composer.fonts.values(): font.close()
        self.tmp.cleanup()

    def job(self, request):
        p = self.jobs/str(uuid.uuid4()); p.mkdir()
        atomic_json(p/'request.json', request)
        run_job(p, root=self.root, parallel=False)
        return p

    def decision(self, job, candidate, decision='different', revision=0):
        return save_review(job, {'revision': revision, 'candidate': candidate, 'decision': decision,
                                'reviewer': '自动化测试', 'note': '测试夹具结构对照记录'}, self.root)

    def test_a_runs_only_planef_and_preserves_scan_and_each_donor(self):
        job = self.job(self.a_request)
        result = snapshot(job, self.root)
        self.assertEqual([f['font'] for f in result['search']['fonts']], ['guji-planef.ttf'])
        self.assertEqual([q['name'] for q in result['search']['queries']], ['scan', 'donor-U+6728', 'donor-U+706B'])
        self.assertEqual(result['search']['top_per_font_per_query'], 5)
        self.assertEqual(result['summary']['state'], 'incomplete')
        self.assertTrue(all(c['image_url'].startswith('data:image/png;base64,') for c in result['search']['candidates']))

    def test_b_sweeps_all_fonts_and_exports_bound_candidate_and_review(self):
        job = self.job(self.b_request)
        result = snapshot(job, self.root)
        self.assertEqual(len(result['search']['fonts']), 3)
        self.assertEqual(result['search']['checkpoint_a']['state'], 'missing')
        self.assertEqual(result['search']['top_per_font_per_query'], 20)
        key = result['search']['candidates'][0]['key']
        review = self.decision(job, key, 'same')
        self.assertEqual(review['summary']['state'], 'same-form-found')
        self.assertGreater(review['summary']['remaining'], 0)
        bundle = export_job(job, self.root)
        with ZipFile(BytesIO(base64.b64decode(bundle['archive']))) as z:
            self.assertIn('candidate/recipe.json', z.namelist())
            self.assertIn('search/reviews.json', z.namelist())
            self.assertEqual(json.loads(z.read('review-summary.json'))['review']['state'], 'same-form-found')
            from hashlib import sha256
            hashes = json.loads(z.read('evidence-manifest.json'))
            self.assertTrue(all(sha256(z.read(n)).hexdigest() == h for n, h in hashes.items()))

    def test_cached_rankings_do_not_reuse_review_decisions(self):
        first = self.job(self.b_request)
        search = verified_search(first, self.root)
        self.decision(first, search['candidates'][0]['key'], 'same')
        second = self.job(self.b_request)
        result = snapshot(second, self.root)
        self.assertEqual(set(result['search']['cache_hits']), set(FONT_NAMES))
        self.assertEqual(result['reviews']['decisions'], {})
        self.assertEqual(result['summary']['reviewed'], 0)

    def test_same_uncertain_incomplete_and_all_different_are_distinct(self):
        job = self.job(self.b_request)
        search = verified_search(job, self.root)
        revision = 0
        for candidate in search['candidates']:
            response = self.decision(job, candidate['key'], revision=revision)
            revision += 1
        self.assertEqual(response['summary']['state'], 'not-found-in-reviewed-candidates')
        response = self.decision(job, search['candidates'][0]['key'], 'uncertain', revision)
        self.assertEqual(response['summary']['state'], 'uncertain')
        self.assertEqual(len(response['reviews']['history']), revision+1)

    def test_review_requires_current_revision_candidate_and_notes(self):
        job = self.job(self.b_request)
        key = verified_search(job, self.root)['candidates'][0]['key']
        self.decision(job, key)
        with self.assertRaisesRegex(ValueError, '其他窗口'):
            self.decision(job, key)
        with self.assertRaisesRegex(ValueError, '不属于'):
            self.decision(job, 'invented', revision=1)
        with self.assertRaisesRegex(ValueError, '填写'):
            save_review(job, {'revision': 1, 'candidate': key, 'decision': 'same', 'note': '', 'reviewer': 'test'}, self.root)

    def test_changed_candidate_fonts_or_artifacts_are_rejected(self):
        folder = self.jobs/str(uuid.uuid4()); folder.mkdir()
        with self.assertRaisesRegex(ValueError, '轮廓已变化'):
            prepare_queries(folder, {**self.b_request, 'expected_glyph': '0'*64}, self.root)
        job = self.job(self.b_request)
        search = verified_search(job, self.root)
        image = job/search['candidates'][0]['image']
        original = image.read_bytes(); image.write_bytes(original+b'changed')
        with self.assertRaisesRegex(ValueError, '已被改动'):
            export_job(job, self.root)
        image.write_bytes(original)
        font = self.root/'apps/guji-preview-grid/public/fonts'/FONT_NAMES[0]
        font.write_bytes(font.read_bytes()+b'changed')
        with self.assertRaisesRegex(ValueError, '已过期'):
            snapshot(job, self.root)
        with self.assertRaisesRegex(ValueError, '已过期'):
            self.decision(job, search['candidates'][0]['key'])

    def test_linked_a_requires_identity_order_and_no_found_match(self):
        a = self.job(self.a_request)
        with self.assertRaisesRegex(ValueError, '晚于'):
            self.job({**self.b_request, 'checkpoint_a': a.name})
        from ids_font_search import stamp
        linked = {**self.b_request, 'checkpoint_a': a.name, 'candidate_generated_at': stamp()}
        b = self.job(linked)
        bundle = export_job(b, self.root)
        with ZipFile(BytesIO(base64.b64decode(bundle['archive']))) as z:
            self.assertIn('checkpoint-A/search.json', z.namelist())
        key = verified_search(a, self.root)['candidates'][0]['key']
        self.decision(a, key, 'same')
        with self.assertRaisesRegex(ValueError, '已发现同形字'):
            self.job(linked)
        # Export incorporates the latest A review; it does not freeze an obsolete all-clear.
        bundle = export_job(b, self.root)
        self.assertEqual(bundle['summary']['checkpoint_a']['state'], 'same-form-found')

    def test_blank_image_or_invalid_checkpoint_refuses(self):
        blank = BytesIO(); Image.new('L', (30, 30), 255).save(blank, 'PNG')
        for request in ({'checkpoint': 'C'}, {**self.a_request, 'screenshot': 'invalid'},
                        {**self.a_request, 'screenshot': base64.b64encode(blank.getvalue()).decode()}):
            folder = self.jobs/str(uuid.uuid4()); folder.mkdir()
            with self.assertRaises(ValueError):
                prepare_queries(folder, request, self.root)

    def test_screenshot_first_a_requires_exact_image_binding_for_b(self):
        a = self.job({**self.a_request, 'ids': ''})
        from ids_font_search import stamp
        request = {**self.b_request, 'checkpoint_a': a.name, 'candidate_generated_at': stamp()}
        for bad in (None, '0'*64):
            with self.assertRaisesRegex(ValueError, '不一致'):
                self.job({**request, 'expected_scan_sha256': bad})
        b = self.job({**request, 'expected_scan_sha256': file_hash(a/'source-image.bin')})
        self.assertEqual(verified_search(b, self.root)['checkpoint_a']['job_id'], a.name)


if __name__ == '__main__':
    unittest.main()
