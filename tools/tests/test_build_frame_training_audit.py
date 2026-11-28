import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/dataset'))
from build_frame_training_audit import DEFAULT_SOURCE, build


class BuildFrameTrainingAuditTests(unittest.TestCase):
    def test_batch_is_stratified_train_only_and_never_marked_for_training(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'batch'
            build(DEFAULT_SOURCE, output)
            package = json.loads((output / 'annotations.json').read_text())
        rows = package['pages']
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({row['page'] for row in rows}), 30)
        self.assertTrue(all(row['split'] == 'train' and row['training_allowed'] is False for row in rows))
        self.assertEqual(package['counts']['spine_side'], {'left': 15, 'right': 15})
        self.assertGreaterEqual(package['counts']['source_group'], 24)
        self.assertEqual(package['counts']['page_type']['section_opening'], 7)
        self.assertEqual(package['counts']['page_type']['index'], 2)
        self.assertTrue(any('rare_proposal_issue:proposal_failed' in row['sampling_reasons'] for row in rows))
        self.assertTrue(all(row['review_context'] == 'training_label_audit' for row in rows))

    def test_builder_does_not_overwrite_existing_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'batch'
            output.mkdir()
            with self.assertRaisesRegex(ValueError, 'already exists'):
                build(DEFAULT_SOURCE, output)


if __name__ == '__main__':
    unittest.main()
