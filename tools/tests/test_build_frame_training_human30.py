import hashlib
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/dataset'))
from build_frame_training_human30_v2 import build


class BuildFrameTrainingHuman30Tests(unittest.TestCase):
    def test_confirmed_train_pages_create_isolated_updated_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root/'source.json'
            batch_path = root/'batch.json'
            review_dir = root/'reviews'; review_dir.mkdir()
            data_in = root/'data-in'
            (data_in/'images/train').mkdir(parents=True)
            (data_in/'labels/train').mkdir(parents=True)
            (data_in/'data.json').write_text('{"path":"."}\n')
            image_bytes = b'fixture-image'
            image_hash = hashlib.sha256(image_bytes).hexdigest()
            pages, samples = [], []
            for i in range(30):
                page = 100+i
                q = [[10,10],[90,10],[90,90],[10,90]]
                row = {'page':page, 'image':f'{page:04d}.jpg', 'image_sha256':image_hash,
                       'width':100, 'height':100, 'split':'train', 'source_group':f'g{i}',
                       'page_type':'body', 'boundary_policy':'coarse_inner_minus_spine_v1',
                       'body_quad':q, 'spine_side':'left',
                       'point_status':['inferred','visible','visible','inferred'], 'proposal_issues':[]}
                pages.append(row)
                row_digest = hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                                        separators=(',', ':')).encode()).hexdigest()
                samples.append({**row, 'tier':'training-audit', 'training_allowed':False,
                                'source_record_sha256':row_digest, 'review_context':'training_label_audit'})
                (data_in/'images/train'/row['image']).write_bytes(image_bytes)
                (data_in/'labels/train'/f'{page:04d}.txt').write_text('old label\n')
            source_payload = {'dataset_id':'test-v1', 'pages':pages}
            source_path.write_text(json.dumps(source_payload, ensure_ascii=False, indent=2)+'\n')
            source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
            batch_payload = {'review_context':'training_label_audit', 'source_annotations_sha256':source_hash,
                             'pages':samples}
            batch_path.write_text(json.dumps(batch_payload, ensure_ascii=False, indent=2)+'\n')
            batch_hash = hashlib.sha256(batch_path.read_bytes()).hexdigest()
            for i, row in enumerate(pages):
                adjusted = [[11,10],[90,10],[90,90],[10,90]]
                (review_dir/f'{row["page"]:04d}.json').write_text(json.dumps({
                    'page':row['page'], 'image':row['image'], 'image_sha256':row['image_sha256'],
                    'source_annotations_sha256':batch_hash, 'boundary_policy':row['boundary_policy'],
                    'split':'train', 'source_group':row['source_group'], 'training_allowed':False,
                    'revision':1, 'body_quad':adjusted, 'spine_side':'left',
                    'corner_confirmed':[True]*4, 'status':'confirmed', 'reviewer':'reviewer-1',
                    'note':'', 'history':[]}, ensure_ascii=False))
            annotations_out, data_out = root/'out-annotations.json', root/'out-data'
            with contextlib.redirect_stdout(io.StringIO()):
                build(source_path, batch_path, review_dir, data_in, annotations_out, data_out, 'test attestation')
            output = json.loads(annotations_out.read_text())
            changed = {row['page']:row for row in output['pages']}
            self.assertEqual(output['dataset_id'], 'kangxi-frame-full-human30-v2')
            self.assertEqual(len(output['human_review']['pages']), 30)
            self.assertEqual(changed[100]['body_quad'], [[11,10],[90,10],[90,90],[10,90]])
            self.assertTrue(changed[100]['human_review_status'] == 'confirmed')
            self.assertEqual(float((data_out/'labels/train/0100.txt').read_text().split()[0]), 0)
            self.assertEqual((data_in/'labels/train/0100.txt').read_text(), 'old label\n')
            self.assertEqual(json.loads(source_path.read_text()), source_payload)

    def test_snapshot_builder_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root/'annotations.json'; output.write_text('{}')
            with self.assertRaisesRegex(ValueError, 'already exists'):
                build(annotations_out=output, data_out=root/'data')


if __name__ == '__main__':
    unittest.main()
