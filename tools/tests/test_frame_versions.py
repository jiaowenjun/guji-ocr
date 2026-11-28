"""Saved comparisons must never mix different page sets or rule pipelines."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/eval'))
from compare_frame_versions import compare_versions, version_names


class FrameVersionTests(unittest.TestCase):
    def test_version_labels_are_unambiguous(self):
        self.assertEqual(version_names({'only_rules': [1], 'yolo_failures': [2]}),
                         {'only_baseline': [1], 'candidate_failures': [2]})

    def test_changed_pipeline_or_source_cannot_be_reported_as_model_gain(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp)/'old', Path(tmp)/'new'
            old.mkdir(); new.mkdir()
            summary = {'annotation_sha256': 'annotations', 'pipeline_sha256': 'pipeline',
                       'script_sha256': 'helper', 'frame_spec': {'type': 'yolo'},
                       'page_index': [{'page': 483, 'split': 'val', 'image_sha256': 'image'}]}
            (old/'summary.json').write_text(json.dumps(summary))
            helper = SimpleNamespace(__file__='helper.py', sha=lambda path: 'helper')
            for changed, message in [
                ({**summary, 'pipeline_sha256': 'other'}, 'provenance'),
                ({**summary, 'page_index': []}, 'pages'),
                ({**summary, 'page_index': [{'page': 483, 'split': 'val', 'image_sha256': 'other'}]}, 'Source'),
            ]:
                (new/'summary.json').write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, message):
                    compare_versions(old, new, helper)
            (new/'summary.json').write_text(json.dumps(summary))
            for folder, value in [(old, {'ok': True, 'bands': [1], 'wall_s': 1}),
                                  (new, {'ok': True, 'bands': [2], 'wall_s': 2})]:
                (folder/'rules').mkdir()
                (folder/'rules/0483.json').write_text(json.dumps(value))
            with self.assertRaisesRegex(ValueError, 'Rule result changed'):
                compare_versions(old, new, helper)


if __name__ == '__main__':
    unittest.main()
