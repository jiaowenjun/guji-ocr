#!/usr/bin/env python3
"""Score a frozen frame model by silver-label tier, retaining unresolved coverage.

Supports re-scoring saved evaluation.json predictions or image-only inference.
Never selects a checkpoint, modifies labels, or treats pending labels as negatives.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from eval_frame_pilot import convex, geometry, summarize

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools/dataset'))
from finalize_frame_geometry import freeze


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_manifest(dataset, original):
    old={r['page']:r for r in original['pages'] if r['split'] in ('val','test')}
    rows=dataset['pages']
    if len(rows)!=len(old) or {r['page'] for r in rows}!=set(old):raise ValueError('Changed held-out scope')
    groups={};hashes={}
    train_groups={r['source_group'] for r in original['pages'] if r['split']=='train'}
    train_hashes={r['image_sha256'] for r in original['pages'] if r['split']=='train'}
    for r in rows:
        for k in ('image','image_sha256','width','height','split','source_group','page_type'):
            if r[k]!=old[r['page']][k]:raise ValueError('Changed source identity or split')
        if r['source_group'] in train_groups or r['image_sha256'] in train_hashes:raise ValueError('Training leakage')
        for registry,key in ((groups,r['source_group']),(hashes,r['image_sha256'])):
            if key in registry and registry[key]!=r['split']:raise ValueError('Split leakage')
            registry[key]=r['split']
        if r['tier'] not in ('core','challenge','pending'):raise ValueError('Invalid tier')
        if r.get('training_allowed') is not False:raise ValueError('Evaluation pages cannot enter training')
        if (r['tier']=='pending') != (r['body_quad'] is None):raise ValueError('Pending labels must not be scored')
        if r['tier']=='core' and (r['evidence_source']!='blind' or r['quality_flags']):raise ValueError('Unverified core label')
        if r['body_quad'] is not None:
            q=np.asarray(r['body_quad'],float)
            if not convex(q) or (q<0).any() or (q>=[r['width'],r['height']]).any():raise ValueError('Invalid reference geometry')
            if max(r['corner_threshold_spread_px'])>4:raise ValueError('Unstable accepted geometry')
        if r['original_reference_quad']!=old[r['page']]['body_quad']:raise ValueError('Original reference changed')
    if dataset['counts']!=dict(Counter(r['tier'] for r in rows)):raise ValueError('Counts changed')
    if dataset['counts_by_split']!={s:dict(Counter(r['tier'] for r in rows if r['split']==s)) for s in ('val','test')}:
        raise ValueError('Split counts changed')


def load_reviewed_dataset(annotations, original_path):
    """Verify the frozen coordinates, decisions and images actually reviewed."""
    base=annotations.parent
    dataset=json.loads(annotations.read_text());original=json.loads(original_path.read_text())
    if dataset['source_annotations_sha256']!=sha(original_path):raise ValueError('Original labels changed')
    validate_manifest(dataset,original)
    provenance=dataset['provenance']
    files={'primary':base/'evidence/blind/audit.json','assisted':base/'evidence/assisted/audit.json',
           'decisions':base/'review-decisions.json'}
    for name,path in files.items():
        if sha(path)!=provenance[name+'_sha256']:raise ValueError('Audit or decision evidence changed')
    primary,assisted,decisions=[json.loads(files[k].read_text()) for k in ('primary','assisted','decisions')]
    if (decisions['primary_audit_sha256']!=sha(files['primary']) or
        decisions['assisted_audit_sha256']!=sha(files['assisted']) or
        assisted['source_audit_sha256']!=sha(files['primary']) or
        any(a['source_annotations_sha256']!=sha(original_path) for a in (primary,assisted))):
        raise ValueError('Mixed audit revisions')
    frozen=freeze(primary,assisted,decisions)
    if any(dataset[k]!=v for k,v in frozen.items()):raise ValueError('Coordinates differ from reviewed evidence')
    final_review=json.loads((base/'spine-review.json').read_text())
    if final_review['annotations_sha256']!=sha(annotations):raise ValueError('Stale final review')
    accepted={r['page'] for r in dataset['pages'] if r['tier']!='pending'}
    if (set(final_review['reviewed_pages'])!=accepted or
        len(final_review['reviewed_pages'])!=len(accepted)):raise ValueError('Incomplete separator review')
    evidence={item['path']:item['sha256'] for item in dataset['evidence_files']}
    required={v for r in dataset['pages'] for v in r['review_evidence'].values()}
    for kind,payload in (('blind',primary),('assisted',assisted)):
        for sheet in payload['review_sheets']:
            path=f"evidence/{kind}/{Path(sheet['path']).name}"
            required.add(path)
            if evidence.get(path)!=sheet['sha256']:raise ValueError('Audit sheet binding changed')
    expected_spine={f'evidence/spine/spine-{i:02d}.jpg' for i in range((len(accepted)+7)//8)}
    if (set(final_review['reviewed_sheets'])!=expected_spine or
        len(final_review['reviewed_sheets'])!=len(expected_spine)):raise ValueError('Incomplete separator sheets')
    if set(evidence)!=required|expected_spine or len(evidence)!=len(dataset['evidence_files']):
        raise ValueError('Incomplete review evidence')
    for path,digest in evidence.items():
        if sha(base/path)!=digest:raise ValueError('Review evidence changed')
    return dataset


def tier_summary(items):
    if items:
        summary=summarize(items)
        summary['missing_penalized_corner_mean_px']=summary.pop('selection_score_px')
        return summary
    # Empty tiers must remain explicit, with no NaN or implied perfect score.
    summary={k:0 for k in ('body_pages','detected_valid','miss_or_invalid','pass4_pages','pass8_pages',
                           'negative_pages','negative_false_positives')}
    summary.update(corner_mean_px=None,corner_p95_px=None,missing_penalized_corner_mean_px=None)
    for key in ('corner_max_px','spine_endpoint_max_px','spine_edge_p95_px','iou',
                'body_removed_fraction','visible_spine_residual_fraction'):
        for suffix in ('mean','max'):summary[key+'_'+suffix]=None
    return summary


def score(rows, predictions):
    by_page={p['page']:p for p in predictions}
    if len(by_page)!=len(predictions):raise ValueError('Duplicate prediction page')
    scored=[];old_scored=[];pending=[]
    for row in rows:
        p=by_page.get(row['page'],{});q=p.get('pred_quad')
        for key in ('split','image_sha256'):
            if key in p and p[key]!=row[key]:raise ValueError('Prediction source identity changed')
        if row['tier']=='pending':
            pending.append({'page':row['page'],'split':row['split'],'prediction_present':q is not None,
                            'reason':row['review_note']})
            continue
        r={'page':row['page'],'split':row['split'],'tier':row['tier'],'spine_side':row['spine_side'],
           'gt_body':True,'pred_quad':q,'image_diagonal':float(np.hypot(row['width'],row['height'])),
           'geometry':geometry(q,row)}
        scored.append(r)
        old_scored.append({**r,'geometry':geometry(q,{**row,'body_quad':row['original_reference_quad']})})
    def grouped(items):
        return {tier:{split:tier_summary([r for r in items if r['tier']==tier and r['split']==split])
                      for split in ('val','test')} for tier in ('core','challenge')}
    return {'coverage':{'scope':len(rows),'reference_accepted':len(scored),'unresolved':len(pending),
                        'core':sum(r['tier']=='core' for r in rows),
                        'note':'Tier-specific metrics are conditional on reference quality; not full-corpus accuracy.'},
            'summaries':grouped(scored),'old_reference_same_pages':grouped(old_scored),
            'pages':scored,'unscored_pages':pending}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--annotations',type=Path,default=ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1/annotations.json')
    p.add_argument('--original',type=Path,default=ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json')
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--predictions',type=Path);g.add_argument('--weights',type=Path)
    p.add_argument('--device',default='mps');p.add_argument('--imgsz',type=int,default=960)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if a.output.exists():raise ValueError('Use a new report file')
    dataset=load_reviewed_dataset(a.annotations,a.original)
    if a.predictions:
        saved=json.loads(a.predictions.read_text())
        if saved.get('annotations_sha256') not in (sha(a.original),sha(a.annotations)):
            raise ValueError('Predictions must bind to the original or reviewed annotation hash')
        predictions=saved['pages'];model=saved.get('selected',saved.get('model',{}))
        origin={'path':str(a.predictions),'sha256':sha(a.predictions),'mode':'rescore_frozen_predictions',
                'inference_settings':{k:saved.get(k) for k in ('imgsz','device','nms')}}
    else:
        if not a.weights.is_file():raise ValueError('Local weights required; no automatic downloads')
        import torch
        from ultralytics import YOLO
        torch.set_num_threads(4)
        model={'path':str(a.weights),'sha256':sha(a.weights),'imgsz':a.imgsz,'device':a.device,'nms':False,'rect':True}
        net=YOLO(str(a.weights));predictions=[]
        manifest=ROOT/'datasets/kangxi-gold/manifest.json';images=(manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
        for r in dataset['pages']:
            path=images/r['image']
            if sha(path)!=r['image_sha256']:raise ValueError('Scan changed')
            output=net.predict(str(path),imgsz=a.imgsz,device=a.device,conf=.1,max_det=5,nms=False,rect=True,verbose=False)[0]
            q=None
            if len(output.boxes) and output.keypoints is not None:
                q=output.keypoints.xy[int(output.boxes.conf.argmax())].cpu().numpy().tolist()
            predictions.append({'page':r['page'],'pred_quad':q,'image_sha256':r['image_sha256']})
        origin={'mode':'image_only_inference'}
    report=score(dataset['pages'],predictions)
    report.update(annotations_sha256=sha(a.annotations),evaluator_sha256=sha(__file__),
                  geometry_module_sha256=sha(ROOT/'tools/eval/eval_frame_pilot.py'),
                  separator_review_sha256=sha(a.annotations.parent/'spine-review.json'),model=model,prediction_source=origin,
                  quality=dataset['quality'],threshold_sensitivity_note='Recorded radii are heuristics, not calibrated confidence intervals.',
                  evaluation_note='Already-exposed original held-out groups; re-annotation does not create a new independent test.')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('coverage','summaries')},indent=2))


if __name__=='__main__':main()
