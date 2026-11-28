"""Human review persistence must not contaminate frozen labels or lose edits."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'dataset'))
from frame_review import Conflict, ReviewService, pixel_lines, valid_quad


class FrameReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.data = self.base/'data'
        self.data.mkdir()
        row = {'page': 483, 'width': 100, 'height': 160, 'image': '0483.jpg',
               'image_sha256': 'image-hash', 'tier': 'pending', 'split': 'val',
               'source_group': 'group-1', 'review_note': 'uncertain',
               'body_quad': None, 'candidate_quad': [[10,20],[90,20],[90,140],[10,140]],
               'original_reference_quad': [[11,21],[91,21],[91,141],[11,141]],
               'spine_side': None, 'evidence_source': 'assisted'}
        self.source = json.dumps({'dataset_id': 'test', 'boundary_policy': 'coarse_inner_minus_spine_v1', 'pages': [row]})
        (self.data/'annotations.json').write_text(self.source)
        for kind in ('blind', 'assisted'):
            p = self.data/f'evidence/{kind}'
            p.mkdir(parents=True)
            (p/'audit.json').write_text('{"pages":[]}')
        self.service = ReviewService(self.data, self.base/'human', self.base/'images')
        self.service.image = lambda row: np.full((160,100), 220, np.uint8)
        self.request = {'page': 483, 'source_annotations_sha256': self.service.annotation_hash,
                        'image_sha256': 'image-hash', 'base_revision': 0, 'status': 'draft',
                        'body_quad': row['candidate_quad'], 'corner_confirmed': [False]*4,
                        'spine_side': 'right', 'reviewer': '', 'note': ''}

    def test_draft_and_confirmation_are_distinct_and_versioned(self):
        draft = self.service.save(self.request)['review']
        self.assertEqual(draft['status'], 'draft')
        self.assertEqual(draft['revision'], 1)
        with self.assertRaisesRegex(ValueError, '逐角确认'):
            self.service.save({**self.request, 'base_revision': 1, 'status': 'confirmed'})
        confirmed = self.service.save({**self.request, 'base_revision': 1, 'status': 'confirmed',
                                       'corner_confirmed': [True]*4})['review']
        self.assertEqual([r['status'] for r in confirmed['history']], ['draft', 'confirmed'])
        self.assertFalse(confirmed['training_allowed'])
        self.assertEqual((self.data/'annotations.json').read_text(), self.source)
        self.assertEqual(self.service.detail(483)['review']['status'], 'confirmed')

    def test_stale_tab_and_changed_source_rejected(self):
        self.service.save(self.request)
        with self.assertRaisesRegex(Conflict, '另一窗口'):
            self.service.save(self.request)
        with self.assertRaisesRegex(Conflict, '版本'):
            self.service.save({**self.request, 'source_annotations_sha256': 'wrong'})
        with self.assertRaisesRegex(Conflict, '版本'):
            self.service.save({**self.request, 'image_sha256': 'wrong'})
        self.assertEqual(self.service.saved(483)['revision'], 1)

    def test_invalid_geometry_and_scope_rejected(self):
        for q in ([[10,20],[90,140],[90,20],[10,140]], [[-1,20],[90,20],[90,140],[10,140]], [[float('nan'),20],[90,20],[90,140],[10,140]]):
            with self.assertRaises(ValueError):
                valid_quad(q, 100, 160)
        with self.assertRaises(ValueError):
            self.service.save({**self.request, 'page': 999})
        deferred = self.service.save({**self.request, 'status': 'deferred'})['review']
        self.assertEqual(deferred['status'], 'deferred')

    def test_pixel_aids_keep_observed_segment_extents_and_parallel_edges(self):
        image = np.full((300,300), 230, np.uint8)
        image[70:82,30:270] = 20
        image[30:270,215:228] = 20
        lines = pixel_lines(image, [220,80])
        horizontal = [l for l in lines if l['axis']=='horizontal']
        vertical = [l for l in lines if l['axis']=='vertical']
        self.assertGreaterEqual(len(horizontal), 2)
        self.assertGreaterEqual(len(vertical), 2)
        self.assertTrue(all(l['source']=='pixels' for l in lines))
        self.assertTrue(all(0 <= v < 300 for l in lines for p in (l['a'],l['b']) for v in p))
        self.assertEqual(pixel_lines(np.full((300,300),230,np.uint8), [150,150]), [])

    def test_rejected_blind_proposal_is_not_reintroduced(self):
        self.service.audits['blind'][483] = {'body_quad': [[60,20],[90,20],[90,140],[60,140]]}
        # This rejected proposal deliberately has no edges. It must not be used.
        detail = self.service.detail(483)
        self.assertEqual(len(detail['aids']), 4)
        self.assertTrue(all(len(a['points']) == 2 for a in detail['aids']))

    def test_training_audit_scope_uses_separate_reviews_and_stays_out_of_training(self):
        row = self.service.rows[483]
        row.update(review_context='training_label_audit', split='train', body_quad=[[10,20],[90,20],[90,140],[10,140]],
                   original_reference_quad=[[10,20],[90,20],[90,140],[10,140]])
        self.service.dataset['review_context'] = 'training_label_audit'
        detail = self.service.detail(483)
        self.assertEqual(detail['aids'][0]['points'][0]['label'], '当前训练标签')
        review = self.service.save({**self.request, 'status': 'confirmed',
                                    'corner_confirmed': [True]*4})['review']
        saved = json.loads((self.base/'human/pages/0483.json').read_text())
        self.assertEqual(saved['split'], 'train')
        self.assertFalse(saved['training_allowed'])
        self.assertEqual(review['reviewer'], '')
        self.assertEqual((self.data/'annotations.json').read_text(), self.source)


if __name__ == '__main__':
    unittest.main()
