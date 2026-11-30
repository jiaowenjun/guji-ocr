#!/usr/bin/env python3
"""Build traceable coarse-frame proposals from a frozen, bounded page allowlist.

No directory discovery, OCR, production grid output, or automatic gold promotion.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import time

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'datasets/kangxi-gold/frame-full-v1/source-manifest.json'
PILOT = ROOT/'datasets/kangxi-gold/frame-pilot-v1/annotations.json'
OUT = ROOT/'var/datasets/kangxi-frame-full-v1'
POLICY = 'coarse_inner_minus_spine_v1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def allowed_pages(path, expected_count):
    snapshot = json.loads(Path(path).read_text())
    rows = snapshot['pages']
    if len(rows) != expected_count or snapshot['expected_count'] != expected_count:
        raise ValueError('Allowlist count mismatch; refusing an expanded source scope.')
    if len({r['page'] for r in rows}) != len(rows):
        raise ValueError('Duplicate page IDs.')
    for row in rows:
        if row['status'] != 'first':
            raise ValueError('Only user-authorized first-proofread pages are allowed.')
        if row['image'] != f"{row['page']:04d}.jpg":
            raise ValueError('Image paths must match explicit numeric page IDs.')
    return rows


def runs(values):
    d = np.diff(np.r_[False, values, False].astype(np.int8))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def robust(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    if len(x) < 12:
        raise ValueError('Too few line samples.')
    use = np.ones(len(x), bool)
    for _ in range(6):
        if use.sum() < 10:
            raise ValueError('Insufficient line inliers.')
        slope, intercept = np.polyfit(x[use], y[use], 1)
        residual = y-(slope*x+intercept)
        mad = np.median(abs(residual[use]-np.median(residual[use])))
        use = abs(residual) < max(2.5, 3*1.4826*mad)
    return [float(slope), float(intercept)], {
        'p95_px': float(np.quantile(abs(residual[use]), .95)),
        'inlier_fraction': float(use.mean()), 'samples': len(x)}


def horizontal(g, top):
    h, w = g.shape
    lo, hi = (int(h*.04), int(h*.27)) if top else (int(h*.80), int(h*.97))
    xx, yy = [], []
    for x in range(int(w*.18), int(w*.82), 3):
        rs = [(a,b) for a,b in runs(g[lo:hi,x] < 110) if b-a >= 4]
        if rs:
            a,b = rs[0 if top else -1]
            xx.append(x); yy.append(lo+b-.5 if top else lo+a-.5)
    return robust(xx,yy)


def outer_vertical(g, side):
    h,w = g.shape
    lo,hi = (8,int(w*.19)) if side == 'left' else (int(w*.77),w-8)
    xx,yy,thickness = [],[],[]
    for y in range(int(h*.28),int(h*.78),3):
        rs=[(a,b) for a,b in runs(g[y,lo:hi] < 110) if b-a>=4]
        if rs:
            a,b=rs[0 if side=='left' else -1]
            yy.append(y);xx.append(lo+b-.5 if side=='left' else lo+a-.5)
            thickness.append(b-a)
    line,quality=robust(yy,xx)
    quality['median_thickness']=float(np.median(thickness))
    ys=np.arange(int(h*.22),int(h*.85))
    # The line is an inner edge: sample inside the coarse stroke.
    xs=np.rint(line[0]*ys+line[1]+(-2 if side=='left' else 2)).astype(int)
    quality['dark_support']=float((g[ys,np.clip(xs,0,w-1)]<140).mean())
    quality['score']=quality['dark_support']*quality['inlier_fraction']
    return line,quality


def separator(g, side):
    h,w=g.shape
    ys=np.arange(int(h*.18),int(h*.87),3)
    xs0=np.arange(round(w*20/1130),round(w*120/1130)) if side=='left' else np.arange(round(w*990/1130),round(w*1095/1130))
    candidates=[]
    for slope in np.linspace(-.035,.035,57):
        xs=np.rint(xs0[:,None]+slope*(ys-h/2)).astype(int)
        xs=np.clip(xs,0,w-1)
        fg=g[ys[None,:],xs]
        bg=(g[ys[None,:],np.clip(xs-7,0,w-1)].astype(float)+g[ys[None,:],np.clip(xs+7,0,w-1)].astype(float))/2
        score=np.clip(bg-fg,0,100).mean(axis=1)
        for i in np.argsort(score)[-3:]:
            candidates.append((float(score[i]),float(slope),float(xs0[i]-slope*h/2)))
    candidates.sort(reverse=True)
    score,slope,intercept=candidates[0]
    # Shift from the stroke centre to its body-facing edge.
    intercept += 1 if side=='left' else -1
    xs=np.rint(slope*ys+intercept).astype(int)
    local=np.stack([g[ys,np.clip(xs+d,0,w-1)] for d in [-2,-1,0,1,2]])
    supported=(local.min(axis=0)<140)
    return [slope,intercept],{'contrast':score,'support':float(supported.mean()),
                            'quarter_min_support':min(float(p.mean()) for p in np.array_split(supported,4))}


def intersection(horizontal_line, vertical_line):
    a,b=horizontal_line;c,d=vertical_line
    x=(c*b+d)/(1-c*a)
    return [round(x,2),round(a*x+b,2)]


def propose(g):
    top,tq=horizontal(g,True);bottom,bq=horizontal(g,False)
    outer={}
    for side in ['left','right']:
        try:outer[side]=outer_vertical(g,side)
        except ValueError:pass
    if not outer:raise ValueError('No coarse vertical edge.')
    outer_side=max(outer,key=lambda s:outer[s][1]['score'])
    spine='right' if outer_side=='left' else 'left'
    edge,eq=outer[outer_side];sep,sq=separator(g,spine)
    left,right=(sep,edge) if spine=='left' else (edge,sep)
    quad=[intersection(top,left),intersection(top,right),intersection(bottom,right),intersection(bottom,left)]
    h,w=g.shape;q=np.array(quad)
    issues=[]
    if not ((q>=0).all() and (q<[w,h]).all()):issues.append('out_of_image')
    if not (.76*w < np.mean(q[[1,2],0]-q[[0,3],0]) < .9*w):issues.append('body_width')
    if not (.70*h < np.mean(q[[2,3],1]-q[[1,0],1]) < .9*h):issues.append('body_height')
    for name,quality in [('top',tq),('bottom',bq),('outer',eq)]:
        if quality['inlier_fraction']<.65 or quality['p95_px']>3:issues.append(name+'_fit')
    if eq['dark_support']<.8:issues.append('outer_support')
    if sq['support']<.8 or sq['quarter_min_support']<.6 or sq['contrast']<25:issues.append('separator_support')
    alternative=outer.get(spine)
    if alternative and eq['score']-alternative[1]['score']<.1:issues.append('side_ambiguous')
    return {'body_quad':quad,'spine_side':spine,'guides':{'top':top,'bottom':bottom,'outer':edge,'separator':sep},
            'quality':{'top':tq,'bottom':bq,'outer':eq,'separator':sq,'outer_candidates':outer},'issues':issues}


def process(job):
    row,source=job
    path=(Path(source)/row['image']).resolve()
    if path.parent!=Path(source).resolve():raise ValueError('Image escaped allowlisted source root.')
    digest=sha(path)
    if digest!=row['sha256']:raise ValueError(f"Image hash changed: {row['page']}")
    with Image.open(path) as im:
        if im.size!=(row['width'],row['height']):raise ValueError('Image dimensions changed.')
        g=np.asarray(im.convert('L'))
    result={**row,'image_sha256':digest,'boundary_policy':POLICY,
            'source_group':f"pages-{row['page']//20*20:04d}-{row['page']//20*20+19:04d}",
            'review_status':'machine_proposed','human_review_status':'pending','annotation_source':'independent_pixel_lines_v2'}
    try:result.update(propose(g))
    except (ValueError,IndexError,np.linalg.LinAlgError) as error:
        result.update(body_quad=None,spine_side='unknown',issues=['proposal_failed'],error=str(error))
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=SOURCE)
    parser.add_argument('--expected-count',type=int,default=982)
    parser.add_argument('--output',type=Path,default=OUT)
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--pages',help='Explicit subset for development; still checked against allowlist.')
    args=parser.parse_args()
    rows=allowed_pages(args.source,args.expected_count)
    if args.pages:
        subset={int(p) for p in args.pages.split(',')}
        if subset-{r['page'] for r in rows}:raise ValueError('Requested pages outside allowlist.')
        rows=[r for r in rows if r['page'] in subset]
    manifest_path=ROOT/'datasets/kangxi-gold/manifest.json'
    source=(manifest_path.parent/json.loads(manifest_path.read_text())['images_dir']).resolve()
    args.output.mkdir(parents=True,exist_ok=True)
    started=time.time();results=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i,result in enumerate(pool.map(process,[(r,str(source)) for r in rows]),1):
            results.append(result)
            if i%50==0:print(json.dumps({'processed':i,'expected':len(rows),'elapsed_s':round(time.time()-started,1)}),flush=True)
    if len(results)!=len(rows):raise ValueError('Processed count mismatch.')
    payload={'source_manifest_sha256':sha(args.source),'expected_count':len(rows),'scope_count':args.expected_count,
             'builder_sha256':sha(Path(__file__)),'label_quality':'machine proposals; no automatic gold promotion','pages':results}
    target=args.output/('development-proposals.json' if args.pages else 'proposals.json')
    target.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'path':str(target),'pages':len(results),'passed_gates':sum(not r['issues'] for r in results),'elapsed_s':time.time()-started}))


if __name__=='__main__':main()
