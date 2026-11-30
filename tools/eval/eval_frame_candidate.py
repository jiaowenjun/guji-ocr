#!/usr/bin/env python3
"""Evaluate a completed, validation-selected experiment once; never reselect.

Uses the already selected checkpoint on all original pages to diagnose training
fit, plus the reviewed silver tiers for held-out geometry. No deployment occurs.
"""
import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'tools/train'))
from finetune_frame import sha, write, predict
from eval_frame_geometry import load_reviewed_dataset, score
from eval_frame_pilot import geometry, summarize


def compare_reports(current, previous):
    out = {}
    for tier in ('core','challenge'):
        out[tier] = {}
        for split in ('val','test'):
            a,b = previous['summaries'][tier][split], current['summaries'][tier][split]
            keys = ('corner_mean_px','corner_p95_px','pass4_pages','pass8_pages','miss_or_invalid',
                    'spine_edge_p95_px_mean','body_removed_fraction_mean','visible_spine_residual_fraction_mean')
            out[tier][split] = {'pages':b['body_pages'], 'baseline':{k:a[k] for k in keys},
                               'candidate':{k:b[k] for k in keys},
                               'delta':{k:b[k]-a[k] if a[k] is not None and b[k] is not None else None for k in keys}}
    return out


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--experiment',type=Path,required=True)
    p.add_argument('--weights',type=Path,required=True)
    p.add_argument('--data',type=Path,default=ROOT/'var/datasets/kangxi-frame-full-v1')
    p.add_argument('--original',type=Path,default=ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json')
    p.add_argument('--reviewed',type=Path,default=ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json')
    p.add_argument('--baseline',type=Path,default=ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/baseline-yolo60.json')
    p.add_argument('--device',default='mps')
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():raise ValueError('Use a new evaluation directory')
    protocol=json.loads((a.experiment/'protocol.json').read_text())
    selected=json.loads((a.experiment/'selection.json').read_text())
    completed=json.loads((a.experiment/'complete.json').read_text())
    if completed['status']!='complete' or selected['test_used_for_selection'] is not False:
        raise ValueError('Only a completed validation-only selection may be evaluated')
    if selected['protocol_sha256']!=sha(a.experiment/'protocol.json') or completed['selected']!=selected['selected']:
        raise ValueError('Selection provenance changed')
    if sha(a.weights)!=selected['selected']['sha256'] or sha(a.original)!=protocol['source_annotations_sha256']:
        raise ValueError('Selected checkpoint or original data changed')
    if sha(a.reviewed)!=protocol['reviewed_annotations_sha256']:
        raise ValueError('Reviewed reference changed after the experiment started')
    reviewed=load_reviewed_dataset(a.reviewed,a.original)
    original=json.loads(a.original.read_text())
    for row in original['pages']:
        if sha(a.data/'images'/row['split']/row['image'])!=row['image_sha256']:
            raise ValueError('Source image changed')
    import torch
    torch.set_num_threads(4)
    start=time.time()
    predictions=predict(a.weights,original['pages'],a.data,a.device,protocol['imgsz'])
    meta={'selected':selected['selected'],'model_sha256':sha(a.weights),'imgsz':protocol['imgsz'],
          'device':a.device,'nms':False,'rect':True,'protocol_sha256':sha(a.experiment/'protocol.json'),
          'evaluator_sha256':sha(__file__),'geometry_module_sha256':sha(ROOT/'tools/eval/eval_frame_pilot.py'),
          'prediction_module_sha256':sha(ROOT/'tools/train/finetune_frame.py'),
          'elapsed_s':round(time.time()-start,2),'test_used_for_selection':False}
    by_page={r['page']:r for r in predictions}
    full=[]
    for row in original['pages']:
        pred=by_page[row['page']]
        full.append({**pred,'gt_body':True,'spine_side':row['spine_side'],
                     'image_diagonal':float(np.hypot(row['width'],row['height'])),'geometry':geometry(pred['pred_quad'],row)})
    old={'annotations_sha256':sha(a.original),**meta,'pages':full,
         'summaries':{s:summarize([r for r in full if r['split']==s]) for s in ('train','val','test')},
         'note':'Original machine/agent labels; train scores diagnose fit, not independent accuracy.'}
    new={**score(reviewed['pages'],predictions),**meta,'annotations_sha256':sha(a.reviewed),
         'quality':reviewed['quality'],'note':'Previously exposed held-out groups; re-annotation is not a fresh blind test.'}
    baseline=json.loads(a.baseline.read_text())
    if baseline['annotations_sha256']!=new['annotations_sha256'] or baseline['model']['sha256']!=protocol['initial_weights_sha256']:
        raise ValueError('Baseline does not bind to the same references and initial model')
    comparison={'baseline_sha256':sha(a.baseline),'candidate_weights_sha256':sha(a.weights),
                'tiers':compare_reports(new,baseline), 'original_train_fit':old['summaries']['train'],
                'coverage':new['coverage'],'selected_epoch':selected['selected']['epoch'],
                'epochs_completed':completed['epochs_completed'],'automatic_release':False}
    write(a.output/'original-reference.json',old)
    write(a.output/'reviewed-reference.json',new)
    write(a.output/'comparison.json',comparison)
    print(json.dumps(comparison,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
