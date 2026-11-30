#!/usr/bin/env python3
"""Evaluate frame geometry, selecting checkpoints on validation only.

No OCR, no pixel snapping, no use of test labels for model selection.
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parents[2]
ANNOTATIONS=ROOT/'datasets/kangxi-gold/frame-pilot-v1/annotations.json'
DATA=ROOT/'var/datasets/kangxi-frame-pilot-v1'
PREDICT_NMS=None


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def convex(q):
    if q.shape!=(4,2) or not np.isfinite(q).all():return False
    v=np.roll(q,-1,axis=0)-q;w=np.roll(v,-1,axis=0)
    return bool(np.all(v[:,0]*w[:,1]-v[:,1]*w[:,0]>0))


def point_segment(points,a,b):
    v=b-a;t=np.clip(((points-a)*v).sum(1)/max(float(v@v),1e-10),0,1)
    return np.linalg.norm(points-(a+t[:,None]*v),axis=1)


def mask(poly,size):
    im=Image.new('1',size);ImageDraw.Draw(im).polygon([tuple(x) for x in poly],fill=1)
    return np.asarray(im,dtype=bool)


def geometry(pred,row):
    gt=np.asarray(row['body_quad'],float)
    if pred is None or not convex(np.asarray(pred,float)):
        return {'valid':False,'corner_mean_px':None,'corner_max_px':None,'pass4':False,'pass8':False}
    q=np.asarray(pred,float)
    errs=np.linalg.norm(q-gt,axis=1)
    edge=[];t=np.linspace(0,1,101)[:,None]
    for j in range(4):
        k=(j+1)%4
        x=q[j]+t*(q[k]-q[j]);y=gt[j]+t*(gt[k]-gt[j])
        ds=np.r_[point_segment(x,gt[j],gt[k]),point_segment(y,q[j],q[k])]
        edge.append(float(np.quantile(ds,.95)))
    size=(row['width'],row['height']);a=mask(q,size);b=mask(gt,size)
    inter=int((a&b).sum());union=int((a|b).sum())
    # Visible spine strip extends from separator to the image boundary, bounded
    # by extrapolated coarse top/bottom edges. All pilot body pages are edge scans.
    def at_x(u,v,x):return [x,float(u[1]+(v[1]-u[1])*(x-u[0])/(v[0]-u[0]))]
    side=row['spine_side']
    if side=='left':sp=[at_x(gt[0],gt[1],0),gt[0],gt[3],at_x(gt[3],gt[2],0)];indices=[0,3];ei=3
    else:sp=[gt[1],at_x(gt[0],gt[1],size[0]-1),at_x(gt[3],gt[2],size[0]-1),gt[2]];indices=[1,2];ei=1
    s=mask(sp,size)&~b
    residue=float((a&s).sum()/s.sum()) if s.any() else None
    worst=max(float(errs.max()),max(edge))
    return {'valid':True,'corner_errors_px':errs.tolist(),'corner_mean_px':float(errs.mean()),
            'corner_max_px':float(errs.max()),'edge_p95_px':edge,'worst_geometry_px':worst,
            'spine_endpoint_max_px':float(errs[indices].max()),'spine_edge_p95_px':edge[ei],
            'iou':inter/union,'body_removed_fraction':1-inter/int(b.sum()),
            'visible_spine_residual_fraction':residue,'pass4':worst<=4,'pass8':worst<=8}


def summarize(results):
    body=[r for r in results if r['gt_body']]
    valid=[r for r in body if r['geometry']['valid']]
    corners=[e for r in valid for e in r['geometry']['corner_errors_px']]
    summary={'body_pages':len(body),'detected_valid':len(valid),'miss_or_invalid':len(body)-len(valid),
             'pass4_pages':sum(r['geometry']['pass4'] for r in body),'pass8_pages':sum(r['geometry']['pass8'] for r in body),
             'corner_mean_px':float(np.mean(corners)) if corners else None,'corner_p95_px':float(np.quantile(corners,.95)) if corners else None,
             'negative_pages':sum(not r['gt_body'] for r in results),
             'negative_false_positives':sum(not r['gt_body'] and r['pred_quad'] is not None for r in results)}
    for key in ['corner_max_px','spine_endpoint_max_px','spine_edge_p95_px','iou','body_removed_fraction','visible_spine_residual_fraction']:
        vals=[r['geometry'][key] for r in valid if r['geometry'][key] is not None]
        summary[key+'_mean']=float(np.mean(vals)) if vals else None
        summary[key+'_max']=float(np.max(vals)) if vals else None
    # Missing outputs cannot improve checkpoint score by avoiding difficult pages.
    summary['selection_score_px']=float(np.mean([r['geometry']['corner_mean_px'] if r['geometry']['valid'] else r['image_diagonal'] for r in body]))
    return summary


def evaluate(model,rows,imgsz,device):
    results=[]
    for row in rows:
        path=DATA/'images'/row['split']/f"{row['page']:04d}.jpg"
        start=time.perf_counter()
        r=model.predict(str(path),imgsz=imgsz,device=device,conf=.1,max_det=5,verbose=False,nms=PREDICT_NMS)[0]
        elapsed=time.perf_counter()-start
        q=None;conf=None
        if len(r.boxes):
            i=int(r.boxes.conf.argmax());conf=float(r.boxes.conf[i]);q=r.keypoints.xy[i].cpu().numpy().tolist()
        results.append({'page':row['page'],'split':row['split'],'spine_side':row['spine_side'],'gt_body':row['body_quad'] is not None,
                        'image_diagonal':float(np.hypot(row['width'],row['height'])),
                        'confidence':conf,'pred_quad':q,'detections':len(r.boxes),'wall_s':elapsed,
                        'geometry':geometry(q,row) if row['body_quad'] else None})
    return results


def render(rows,results,out):
    lookup={r['page']:r for r in rows}
    for split in ['val','test']:
        chosen=[r for r in results if r['split']==split]
        if not chosen:continue
        w=1320;h=730*int(np.ceil(len(chosen)/3))+70
        canvas=Image.new('RGB',(w,h),'#f0f2f5');d=ImageDraw.Draw(canvas)
        try:font=ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',20)
        except OSError:font=ImageFont.load_default()
        d.text((16,12),'Blue: reference  |  Red: model prediction  |  original-image pixels',font=font,fill='#213047')
        for i,r in enumerate(chosen):
            row=lookup[r['page']];im=Image.open(DATA/'images'/split/f"{r['page']:04d}.jpg").convert('RGB');pen=ImageDraw.Draw(im)
            for quad,color in [(row['body_quad'],'#008ed6'),(r['pred_quad'],'#f32437')]:
                if quad:pts=[tuple(p) for p in quad];pen.line(pts+[pts[0]],fill=color,width=4)
            im.thumbnail((420,650))
            x=10+(i%3)*440;y=60+(i//3)*730
            err=r['geometry'].get('corner_max_px');label=f"@{r['page']} {split} | max {err:.1f}px" if err is not None else f"@{r['page']} missing"
            d.text((x,y),label,font=font,fill='#213047');canvas.paste(im,(x,y+35))
        canvas.save(out/f'{split}-predictions.jpg',quality=92)


def main():
    global ANNOTATIONS, DATA, PREDICT_NMS
    p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--device',default='mps');p.add_argument('--imgsz',type=int,default=640)
    p.add_argument('--annotations',type=Path,default=ANNOTATIONS)
    p.add_argument('--data',type=Path,default=DATA)
    p.add_argument('--end2end',action='store_true',help='Explicit YOLO26 one-to-one inference (nms=False).')
    p.add_argument('--fit-check',action='store_true',help='Evaluate checkpoints on training images; never a held-out score.')
    p.add_argument('--select',action='store_true');p.add_argument('--evaluate',action='store_true');args=p.parse_args()
    ANNOTATIONS=args.annotations.resolve();DATA=args.data.resolve()
    PREDICT_NMS=False if args.end2end else None
    if args.fit_check and (args.select or args.evaluate):raise ValueError('Fit diagnostic is separate from held-out evaluation.')
    import torch
    from ultralytics import YOLO
    torch.set_num_threads(4)
    rows=json.loads(ANNOTATIONS.read_text())['pages'];out=args.run/'geometry';out.mkdir(exist_ok=True)
    for row in rows:
        path=DATA/'images'/row['split']/f"{row['page']:04d}.jpg"
        assert sha(path)==row['image_sha256'], f"Image changed: {row['page']}"
    if args.fit_check:
        scores=[]
        for checkpoint in sorted((args.run/'weights').glob('*.pt')):
            rs=evaluate(YOLO(str(checkpoint)),[r for r in rows if r['split']=='train'],args.imgsz,args.device)
            score={'checkpoint':str(checkpoint),'sha256':sha(checkpoint),'summary':summarize(rs)}
            scores.append(score);print(checkpoint.name,json.dumps(score['summary']),flush=True)
        (out/'fit-check.json').write_text(json.dumps({'purpose':'training-set fitting diagnostic, not held-out accuracy',
                                                     'annotation_sha256':sha(ANNOTATIONS),'nms':PREDICT_NMS,'candidates':scores},indent=2)+'\n')
    if (args.select or args.evaluate) and (out/'evaluation.json').exists():
        raise ValueError('Test report is frozen; use a separate run for a new experiment.')
    if args.select:
        candidates=sorted((args.run/'weights').glob('*.pt'))
        if not candidates:
            raise ValueError('No checkpoints in run/weights.')
        scores=[]
        predictions={}
        for checkpoint in candidates:
            model=YOLO(str(checkpoint));rs=evaluate(model,[r for r in rows if r['split']=='val'],args.imgsz,args.device)
            score=summarize(rs);scores.append({'checkpoint':str(checkpoint),'sha256':sha(checkpoint),'summary':score})
            predictions[str(checkpoint)]=rs
            print(checkpoint.name,json.dumps(score),flush=True)
            del model;torch.mps.empty_cache() if args.device=='mps' else None
        selected=min(scores,key=lambda x:x['summary']['selection_score_px'])
        selection={'created_at':datetime.now(timezone.utc).isoformat(),
                   'criterion':'mean validation corner Euclidean error; missing/invalid punished by image diagonal',
                   'annotation_sha256':sha(ANNOTATIONS),'imgsz':args.imgsz,'confidence_threshold':.1,'nms':PREDICT_NMS,
                   'selected':selected,'candidates':scores,'test_used_for_selection':False}
        (out/'selection.json').write_text(json.dumps(selection,indent=2)+'\n')
        (out/'validation-predictions.json').write_text(json.dumps(predictions[selected['checkpoint']],indent=2)+'\n')
        render(rows,predictions[selected['checkpoint']],out)
    if args.evaluate:
        selection=json.loads((out/'selection.json').read_text())
        assert selection['annotation_sha256']==sha(ANNOTATIONS), 'Annotations changed after selection.'
        assert selection['imgsz']==args.imgsz, 'Use the selection input resolution.'
        assert selection.get('nms')==PREDICT_NMS, 'Use the selected inference branch.'
        selected=selection['selected']
        assert sha(selected['checkpoint'])==selected['sha256']
        model=YOLO(selected['checkpoint']);rs=evaluate(model,rows,args.imgsz,args.device)
        mean=np.mean([np.array(r['body_quad'])/[r['width'],r['height']] for r in rows if r['split']=='train' and r['body_quad']],axis=0)
        side_means={side:np.mean([np.array(r['body_quad'])/[r['width'],r['height']] for r in rows if r['split']=='train' and r['body_quad'] and r['spine_side']==side],axis=0) for side in ['left','right']}
        baseline=[];side_baseline=[]
        for row in rows:
            if row['body_quad']:
                baseline.append({'page':row['page'],'split':row['split'],'gt_body':True,'pred_quad':(mean*[row['width'],row['height']]).tolist(),
                                 'image_diagonal':float(np.hypot(row['width'],row['height'])),
                                 'geometry':geometry(mean*[row['width'],row['height']],row)})
                q=side_means[row['spine_side']]*[row['width'],row['height']]
                side_baseline.append({**baseline[-1],'pred_quad':q.tolist(),'geometry':geometry(q,row)})
        report={'created_at':datetime.now(timezone.utc).isoformat(),
                'evaluator_sha256':sha(Path(__file__)),
                'selected':selected,'annotations_sha256':sha(ANNOTATIONS),'imgsz':args.imgsz,'device':args.device,'nms':PREDICT_NMS,
                'reference_quality':'See per-page annotations: machine candidates and/or agent review; not independently human verified',
                'latency_note':'wall times include decode and preprocessing; first call includes warmup; model kept loaded',
                'summaries':{s:summarize([r for r in rs if r['split']==s]) for s in ['train','val','test']},
                'static_train_mean_baseline':{s:summarize([r for r in baseline if r['split']==s]) for s in ['val','test']},
                'oracle_side_train_mean_baseline':{s:summarize([r for r in side_baseline if r['split']==s]) for s in ['val','test']},
                'oracle_side_note':'Uses ground-truth spine side; diagnostic prior, not deployable without a side classifier.',
                'pages':rs}
        (out/'evaluation.json').write_text(json.dumps(report,indent=2)+'\n');render(rows,rs,out)
        print(json.dumps(report['summaries'],indent=2))


if __name__=='__main__':main()
