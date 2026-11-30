#!/usr/bin/env python3
"""Label-seeded pixel audit for cases the blind locator cannot resolve.

This is conditional verification, NOT independent detection: the old label fixes
the search region and spine side. Visual review is required before acceptance.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from audit_frame_geometry import ROOT, sha, fit_line, cross_sections, intersection, line_at, render


def measure(gray, reference, spine_side):
    q=np.asarray(reference,float)
    edges={}
    pairs={'top':(0,1),'right':(1,2),'bottom':(3,2),'left':(0,3)}
    for name,(a,b) in pairs.items():
        horizontal=name in ('top','bottom');axis=0 if horizontal else 1
        inward=1 if name in ('top','left') else -1
        thin=name==spine_side
        line=np.polyfit(q[[a,b],axis],q[[a,b],1-axis],1).tolist()
        line[1]-=inward*(1 if thin else 5)
        span=(float(q[a,axis]+25),float(q[b,axis]-25))
        variants=[]
        thresholds=(110,140,170) if thin else (90,120,150)
        for threshold in thresholds:
            pts,support=cross_sections(gray,'horizontal' if horizontal else 'vertical',line,span,inward,threshold,radius=12)
            fitted,quality=fit_line(pts)
            endpoints=[]
            for end in span:
                near=max(65,(span[1]-span[0])*.12)
                local=[p for p in pts if abs(p[0]-end)<=near]
                try:
                    local_line,local_quality=fit_line(local)
                except ValueError:
                    # A faint separator may end far from the coarse stroke.
                    # Preserve the weaker extrapolation explicitly for review.
                    if not thin:raise
                    local_line,local_quality=fitted,{**quality,'global_fallback':True}
                endpoints.append({'line':local_line,**local_quality})
            variants.append({'threshold':threshold,'line':fitted,'endpoints':endpoints,**quality,**support})
        edges[name]={'axis':'horizontal' if horizontal else 'vertical','span':span,'nominal':variants[1],'variants':variants}
    quads=[]
    for v in range(3):
        e={name:value['variants'][v]['endpoints'] for name,value in edges.items()}
        quads.append([intersection(e['top'][0]['line'],e['left'][0]['line']),
                      intersection(e['top'][1]['line'],e['right'][0]['line']),
                      intersection(e['bottom'][1]['line'],e['right'][1]['line']),
                      intersection(e['bottom'][0]['line'],e['left'][1]['line'])])
    quads=np.asarray(quads);nominal=quads[1]
    spread=np.linalg.norm(quads-nominal,axis=2).max(axis=0)
    flags=['label_seeded_conditional_check']
    if spread.max()>2:flags.append('threshold_instability')
    for name,edge in edges.items():
        if edge['nominal']['support']<.8:flags.append(name+'_weak_support')
        if min(e['inlier_fraction'] for e in edge['nominal']['endpoints'])<.7:flags.append(name+'_endpoint_noise')
        if any(e.get('global_fallback') for v in edge['variants'] for e in v['endpoints']):flags.append(name+'_global_extrapolation')
    return {'body_quad':np.round(nominal,3).tolist(),'spine_side':spine_side,
            'corner_threshold_spread_px':np.round(spread,3).tolist(),
            'flags':flags,'edges':edges,'seed_quad':reference,'seed_spine_side':spine_side,
            'seed_dependency':'Old labels restrict the search; agreement is not independent confirmation.'}


def main():
    p=argparse.ArgumentParser();p.add_argument('--audit',type=Path,required=True)
    p.add_argument('--annotations',type=Path,default=ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--pages',required=True)
    a=p.parse_args()
    if a.output.exists():raise ValueError('Use a new output directory')
    primary=json.loads(a.audit.read_text());source=json.loads(a.annotations.read_text())
    if primary['source_annotations_sha256']!=sha(a.annotations):raise ValueError('Stale source')
    old={r['page']:r for r in source['pages']};lookup={r['page']:r for r in primary['pages']}
    pages=[int(x) for x in a.pages.split(',')]
    if len(pages)!=len(set(pages)) or set(pages)-set(lookup):raise ValueError('Invalid explicit pages')
    manifest=ROOT/'datasets/kangxi-gold/manifest.json';images=(manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
    rows=[]
    for page in pages:
        r=lookup[page];path=images/r['image']
        if sha(path)!=r['image_sha256']:raise ValueError('Image changed')
        result={k:r[k] for k in ('page','image','image_sha256','width','height','split','source_group','page_type')}
        try:
            result['audit']=measure(np.asarray(Image.open(path).convert('L')),old[page]['body_quad'],old[page]['spine_side'])
        except ValueError as error:result['error']=str(error)
        rows.append(result)
        print(json.dumps({'page':page,'flags':result.get('audit',{}).get('flags'),'error':result.get('error'),
                          'spread':result.get('audit',{}).get('corner_threshold_spread_px')}),flush=True)
    a.output.mkdir(parents=True)
    sheets=render(rows,images,a.output/'review')
    payload={'schema_version':1,'source_audit_sha256':sha(a.audit),'source_annotations_sha256':sha(a.annotations),
             'script_sha256':sha(__file__),'measurement_module_sha256':sha(ROOT/'tools/dataset/audit_frame_geometry.py'),
             'quality':'label-seeded conditional pixel verification; visual review still required','pages':rows,
             'review_sheets':[{'path':'review/'+s,'sha256':sha(a.output/'review'/s)} for s in sheets]}
    (a.output/'audit.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':main()
