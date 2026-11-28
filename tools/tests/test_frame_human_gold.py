"""Test regression scoring must preserve the completed validation-only choice."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/eval'))
from eval_frame_human_gold import frozen_selection_record, sha, validate_experiment_reference


class FrozenHumanGoldEvaluationTests(unittest.TestCase):
    def test_incomplete_experiment_cannot_open_test_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            selection = root/'selection.json'
            selection.write_text(json.dumps({'selected':{'sha256':'old'}, 'test_used_for_selection':False}))
            with self.assertRaises(FileNotFoundError):
                frozen_selection_record(selection, root/'candidate.pt')

    def test_rejected_terminal_checkpoint_is_explicitly_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root/'candidate.pt'; candidate.write_bytes(b'candidate')
            selected = {'epoch':0, 'sha256':'old-model'}
            selection = root/'selection.json'
            selection.write_text(json.dumps({'selected':selected,'test_used_for_selection':False}))
            (root/'complete.json').write_text(json.dumps({'status':'complete','selected':selected,
                                                        'test_used_for_selection':False}))
            result = frozen_selection_record(selection, candidate)
            self.assertEqual(result['candidate_role'], 'diagnostic_only_not_selected')
            self.assertEqual(result['selection']['selected'], selected)
            self.assertEqual(result['selection_sha256'], sha(selection))

    def test_mismatched_or_test_driven_choice_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            candidate = root/'candidate.pt'; candidate.write_bytes(b'candidate')
            selected = {'epoch':5, 'sha256':sha(candidate)}
            selection = root/'selection.json'
            selection.write_text(json.dumps({'selected':selected,'test_used_for_selection':False}))
            complete = {'status':'complete','selected':selected,'test_used_for_selection':False}
            for updates in ({'status':'running'}, {'test_used_for_selection':True},
                            {'selected':{'epoch':0,'sha256':'other'}}):
                (root/'complete.json').write_text(json.dumps(dict(complete, **updates)))
                with self.assertRaises(ValueError):
                    frozen_selection_record(selection, candidate)

    def test_evaluation_cannot_substitute_modified_human_validation_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            protocol = root/'protocol.json'
            protocol.write_text(json.dumps({'reviewed_annotations_sha256':'source',
                                            'source_annotations_sha256':'original',
                                            'human_validation_record_hashes':{'0480.json':'confirmed'}}))
            record = {'selection':{'protocol_sha256':sha(protocol)}}
            validate_experiment_reference(root/'selection.json', record, {'0480.json':'confirmed'},
                                          'source', 'original')
            with self.assertRaisesRegex(ValueError, 'Human validation records changed'):
                validate_experiment_reference(root/'selection.json', record, {'0480.json':'edited'},
                                              'source', 'original')


if __name__ == '__main__':
    unittest.main()
