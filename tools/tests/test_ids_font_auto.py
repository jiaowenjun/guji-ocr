"""Unattended workflow must produce honest machine evidence and isolated fonts."""
import base64
from hashlib import sha256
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
from ids_font_auto import (LocalRecognizer, auto_review, build_archive, image_digest,
                          reserve_trial_cp, run_auto, render_outline, verify_renders)
from ids_font_compose import Composer, FONT_NAMES, ROOT, file_hash, json_write, write_package
from ids_font_search import atomic_json, fonts_snapshot, read_json, run_job
from tools.tests.test_ids_font_compose import fixture_font


class AutoWorkflow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        font_dir = self.root/'apps/guji-preview-grid/public/fonts'; font_dir.mkdir(parents=True)
        for name in FONT_NAMES:
            fixture_font(font_dir/name, {ord(c): f'g{ord(c):X}' for c in '木火丁㐺'})
        registry = self.root/'apps/guji-preview-grid/src/pua-registry.json'; registry.parent.mkdir(parents=True)
        json_write(registry, {'glyphs': []})
        self.composer = Composer(self.root)
        self.composed = self.composer.compose({'ids': '⿰木火', 'use_recipe': False})
        image = render_outline(self.composed['outline'])
        raw = BytesIO(); image.save(raw, 'PNG')
        self.request = {'screenshot': base64.b64encode(raw.getvalue()).decode(), 'ids': '⿰木火'}
        self.fonts = fonts_snapshot(self.root)

    def tearDown(self):
        for font in self.composer.fonts.values(): font.close()
        self.tmp.cleanup()

    def job(self, request=None):
        job = self.root/'var/font-authoring/auto-jobs'/str(uuid.uuid4()); job.mkdir(parents=True)
        atomic_json(job/'request.json', self.request if request is None else request)
        return job

    def runner(self, job, root):
        return run_job(job, root=root, parallel=False)

    def test_new_glyph_runs_all_steps_without_manual_reviews_and_protects_source(self):
        job = self.job()
        result = run_auto(job, self.root, self.runner)
        self.assertEqual(result['outcome'], 'trial-font-created')
        self.assertEqual(self.fonts, fonts_snapshot(self.root))
        self.assertTrue((job/'font/guji-plane0.ttf').exists())
        self.assertTrue(result['trial']['other_glyphs_and_metrics_unchanged'])
        self.assertFalse(result['production_written'])
        self.assertEqual(result['identity_status'], 'machine-proposed')
        for checkpoint in result['searches'].values():
            folder = job/'searches'/checkpoint
            self.assertFalse((folder/'reviews.json').exists())
            self.assertEqual(read_json(folder/'machine-review.json')['human_reviewed'], 0)
        with ZipFile(job/'bundle.zip') as z:
            manifest = json.loads(z.read('manifest.json'))['files']
            self.assertTrue(all(sha256(z.read(n)).hexdigest() == digest for n,digest in manifest.items()))
            self.assertIn('candidate/request.json', manifest)
            self.assertIn('font/verification.json', manifest)
        with self.assertRaisesRegex(ValueError, '已完成'):
            run_auto(job, self.root, self.runner)

    def test_screenshot_first_links_a_with_uploaded_bytes_and_never_forges_ids(self):
        request = {**self.request, 'ids': ''}
        hypothesis = {'method': 'local-template-beam', 'hypotheses': [
            {'ids': '⿰木火', 'origin': 'local-template-beam', 'request': {'ids': '⿰木火', 'use_recipe': False}}]}
        job = self.job(request)
        with patch.object(LocalRecognizer, 'decode', return_value=hypothesis):
            result = run_auto(job, self.root, self.runner)
        a = read_json(job/'searches'/result['searches']['A']/'search.json')
        b = read_json(job/'searches'/result['searches']['B']/'search.json')
        self.assertEqual(a['ids'], '')
        self.assertEqual(b['checkpoint_a']['job_id'], result['searches']['A'])
        self.assertEqual(b['expected_scan_sha256'], file_hash(job/'searches'/result['searches']['A']/'source-image.bin'))

    def test_unknown_structure_finishes_with_diagnostic_and_no_font(self):
        job = self.job({**self.request, 'ids': ''})
        with patch.object(LocalRecognizer, 'decode', return_value={'method': 'local-template-beam', 'hypotheses': []}):
            result = run_auto(job, self.root, self.runner)
        self.assertEqual(result['outcome'], 'abstained')
        self.assertEqual(read_json(job/'status.json')['state'], 'complete')
        self.assertTrue((job/'bundle.zip').exists())
        self.assertFalse((job/'font').exists())

    def test_close_but_insufficient_machine_evidence_keeps_candidates_without_inserting(self):
        job = self.job({**self.request, 'ids': ''})
        proposed = {'method': 'local-template-beam', 'hypotheses': [
            {'ids': '⿰木火', 'origin': 'local-template-beam', 'request': {'ids': '⿰木火', 'use_recipe': False}}]}
        with patch.object(LocalRecognizer, 'decode', return_value=proposed), patch('ids_font_auto.chamfer', return_value=.75):
            result = run_auto(job, self.root, self.runner)
        self.assertEqual(result['outcome'], 'abstained')
        self.assertFalse(result['recognition']['acceptance']['trial_output_allowed'])
        self.assertFalse((job/'font').exists())
        with ZipFile(job/'bundle.zip') as z:
            self.assertIn('diagnostics/candidate-1/request.json', z.namelist())
            manifest = json.loads(z.read('manifest.json'))['files']
            self.assertTrue(all(sha256(z.read(n)).hexdigest() == digest for n,digest in manifest.items()))

    def test_pua_reservations_are_stable_and_avoid_collisions(self):
        a = reserve_trial_cp(self.root, 'a', 'first')
        self.assertEqual(a, reserve_trial_cp(self.root, 'a', 'second'))
        b = reserve_trial_cp(self.root, 'b', 'third')
        self.assertNotEqual(a, b)
        self.assertEqual(self.fonts, fonts_snapshot(self.root))

    def test_machine_observation_only_calls_identical_outlines_exact(self):
        job = self.job()
        atomic_json(job/'request.json', {'checkpoint': 'A', 'ids': '木', 'screenshot': self.request['screenshot']})
        self.runner(job, self.root)
        font = self.composer.font(FONT_NAMES[-1]); gn = font.getBestCmap()[ord('木')]
        digest = sha256(font['glyf'][gn].compile(font['glyf'])).hexdigest()
        result = auto_review(job, self.root, digest)
        self.assertTrue(all(r['observation']=='exact-outline-match' for r in result['records']))
        self.assertTrue(all(not r['semantic_identity_verified'] for r in result['records']))
        self.assertFalse(result['absence_proven'])

    def test_input_validation_rejects_empty_ink_and_unknown_parameters(self):
        buf = BytesIO(); Image.new('L',(20,20),255).save(buf,'PNG')
        for request in ({**self.request, 'screenshot':base64.b64encode(buf.getvalue()).decode()},
                        {**self.request, 'production_path':'/tmp/unwanted'}):
            with self.assertRaises(ValueError): run_auto(self.job(request),self.root,self.runner)
        self.assertEqual(self.fonts, fonts_snapshot(self.root))

    def test_exact_source_hash_keeps_small_pixel_changes_distinct(self):
        a=Image.new('L',(20,20),255); b=a.copy(); b.putpixel((10,10),0)
        self.assertNotEqual(image_digest(a), image_digest(b))

    def test_small_sizes_render_without_clipping(self):
        checks=verify_renders(self.composed)
        self.assertEqual([r['size'] for r in checks['renders']],[16,24,32,48])
        self.assertFalse(checks['semantic_quality_verified'])

    def test_composition_font_evidence_is_independent_of_template_cache_history(self):
        one = self.composer.compose({'ids': '⿰木火', 'use_recipe': False})
        for name in FONT_NAMES:
            self.composer.font(name)
        two = self.composer.compose({'ids': '⿰木火', 'use_recipe': False})
        self.assertEqual(one['source_fonts'], two['source_fonts'])
        self.assertEqual(set(one['source_fonts']), set(FONT_NAMES))


@unittest.skipUnless((ROOT/'apps/guji-preview-grid/public/fonts/guji-plane0.ttf').exists(), 'real fonts unavailable')
class RealRecognizer(unittest.TestCase):
    def test_archived_scan_replays_existing_design_and_new_combinations_decode(self):
        composer=Composer()
        try:
            with Image.open(ROOT/'tools/fonts/sources/e716-scan-original.png') as image:
                replay=LocalRecognizer(composer).decode(image)
            self.assertEqual(replay['method'],'archived-source-replay')
            self.assertEqual(replay['hypotheses'][0]['ids'],'⿱丷丁')
            composed=composer.compose({'ids':'⿰貝亨','use_recipe':False})
            recognition=LocalRecognizer(composer).decode(render_outline(composed['outline']))
            self.assertEqual(recognition['method'],'local-template-beam')
            self.assertEqual(recognition['hypotheses'][0]['ids'],'⿰貝亨')
            self.assertFalse(recognition['general_ocr'])
        finally:
            for font in composer.fonts.values(): font.close()


if __name__=='__main__': unittest.main()
