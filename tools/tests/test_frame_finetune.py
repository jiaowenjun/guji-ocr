"""The bounded experiment may select only on val and may keep the old model."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/train'))
from finetune_frame import advance, confirmed_validation_row, eligible, score_validation, validate_validation, sha


def report(core=8.3, challenge=8.2, missing=0, passes=0):
    return {'summaries': {
        'core': {'selection_score_px':core,'miss_or_invalid':missing,'pass8_pages':passes},
        'challenge': {'selection_score_px':challenge,'miss_or_invalid':0,'pass8_pages':2},
    }}


class FrameFinetuneTests(unittest.TestCase):
    def setUp(self):
        self.protocol = {'min_delta_px':.2, 'patience_epochs':20, 'challenge_margin_px':.5}
        self.baseline = report()
        self.state = {'baseline':self.baseline,'best_score_px':8.3,'anchor_score_px':8.3,
                      'best_epoch':0,'last_improvement_epoch':0,'last_epoch':0,'stop':False}

    def test_no_improvement_keeps_baseline_and_stops_at_budgeted_patience(self):
        for epoch in (5,10,15,20):
            self.state,new,ok = advance(self.state, report(8.4), epoch, self.protocol)
            self.assertFalse(new)
            self.assertTrue(ok)
        self.assertTrue(self.state['stop'])
        self.assertEqual(self.state['best_epoch'],0)

    def test_small_fluctuations_do_not_reset_patience_but_accumulated_gain_does(self):
        self.state,new,_ = advance(self.state, report(8.25),5,self.protocol)
        self.assertTrue(new)
        self.assertEqual(self.state['last_improvement_epoch'],0)
        self.state,_,_ = advance(self.state, report(8.0),10,self.protocol)
        self.assertEqual(self.state['last_improvement_epoch'],10)
        self.state,_,_ = advance(self.state, report(8.01),25,self.protocol)
        self.assertFalse(self.state['stop'])
        self.state,_,_ = advance(self.state, report(8.01),30,self.protocol)
        self.assertTrue(self.state['stop'])

    def test_challenge_regression_and_missing_outputs_cannot_win(self):
        for candidate in (report(5,9.0),report(5,8.0,missing=1)):
            state,new,ok = advance(self.state,candidate,5,self.protocol)
            self.assertFalse(ok)
            self.assertFalse(new)
            self.assertEqual(state['best_epoch'],0)
        candidate = report(5,8.0)
        candidate['summaries']['challenge']['pass8_pages'] = 1
        self.assertFalse(eligible(candidate,self.baseline,.5))

    def test_test_and_training_pages_are_rejected_by_selection_scorer(self):
        data = json.loads((ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json').read_text())
        rows = [r for r in data['pages'] if r['split']=='val']
        validate_validation(rows)
        for split in ('test','train'):
            wrong = copy.deepcopy(rows);wrong[0]['split']=split
            with self.assertRaisesRegex(ValueError,'Only held-out validation'):
                score_validation(wrong,[])
        result = score_validation(rows,[])
        self.assertEqual(result['pending_pages'],[483,623,630])
        self.assertEqual(result['summaries']['core']['miss_or_invalid'],14)
        self.assertEqual(result['summaries']['challenge']['miss_or_invalid'],21)
        self.assertGreater(result['summaries']['core']['selection_score_px'],1000)

    def test_all_confirmed_human_validation_pages_are_scored_including_old_pending(self):
        source = ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json'
        rows = [r for r in json.loads(source.read_text())['pages'] if r['split']=='val']
        confirmed = []
        for row in rows:
            record = dict(row, source_annotations_sha256=sha(source), status='confirmed',
                          corner_confirmed=[True]*4, training_allowed=False,
                          body_quad=[[10,10],[90,10],[90,90],[10,90]])
            confirmed.append(confirmed_validation_row(row, record, 'fixture-record-hash', sha(source)))
        result = score_validation(confirmed, [])
        self.assertEqual(result['pending_pages'], [])
        self.assertEqual(len(result['pages']), 38)
        self.assertEqual(result['summaries']['core']['body_pages'], 14)
        self.assertEqual(result['summaries']['challenge']['body_pages'], 24)
        self.assertEqual([r['page'] for r in confirmed if r['prior_review_tier']=='pending'], [483,623,630])

    def test_human_validation_rejects_stale_or_invalid_geometry(self):
        row = {'page':1,'image':'0001.jpg','image_sha256':'image','source_group':'group','split':'val',
               'boundary_policy':'coarse_inner_minus_spine_v1','width':100,'height':100,'tier':'pending'}
        record = dict(row, source_annotations_sha256='source',status='confirmed',corner_confirmed=[True]*4,
                      training_allowed=False,spine_side='left',body_quad=[[10,10],[90,10],[90,90],[10,90]])
        for updates in ({'source_annotations_sha256':'stale'}, {'split':'test'}, {'status':'draft'},
                        {'body_quad':[[10,10],[90,90],[90,10],[10,90]]},
                        {'body_quad':[[10,10],[100,10],[90,90],[10,90]]}):
            with self.assertRaises(ValueError):
                confirmed_validation_row(row, dict(record, **updates), 'record-hash', 'source')


if __name__=='__main__':unittest.main()
