#!/usr/bin/env python3
"""Freeze reviewed geometry without changing training labels or split membership."""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
import shutil

import numpy as np
from PIL import Image, ImageDraw

from audit_frame_geometry import ROOT, POLICY, sha


def validate_decisions(primary, assisted, decisions):
    pages={r['page']:r for r in primary['pages']}
    extra={r['page']:r for r in assisted['pages']}
    result={}
    for group in decisions['groups']:
        for page in group['pages']:
            if page in result or page not in pages:raise ValueError('Duplicate or unknown reviewed page')
            if group['tier'] not in ('core','challenge','pending'):raise ValueError('Unknown quality tier')
            if group['source'] not in ('blind','assisted'):raise ValueError('Unknown proposal source')
            row=(pages if group['source']=='blind' else extra).get(page)
            if row is None:raise ValueError('Missing reviewed source')
            if group['tier']!='pending':
                if 'audit' not in row:raise ValueError('Cannot accept missing geometry')
                a=row['audit'];q=np.asarray(a['body_quad'])
                edges=np.roll(q,-1,axis=0)-q;other=np.roll(edges,-1,axis=0)
                if q.shape!=(4,2) or not np.isfinite(q).all() or (q<0).any() or (q>=[row['width'],row['height']]).any():
                    raise ValueError('Invalid geometry')
                if not (edges[:,0]*other[:,1]-edges[:,1]*other[:,0]>0).all():raise ValueError('Nonconvex geometry')
                if max(a['corner_threshold_spread_px'])>4:raise ValueError('Unstable geometry must remain pending')
                if group['tier']=='core' and (group['source']!='blind' or a['flags']):
                    raise ValueError('Core requires independent stable pixel evidence')
            if not group.get('note'):raise ValueError('Missing visual review note')
            result[page]={**group,'page':page}
    if set(result)!=set(pages):raise ValueError('Review must cover the full fixed audit scope')
    if any(r['split'] not in ('val','test') for r in pages.values()):raise ValueError('Training leakage into holdout')
    return result


def freeze(primary, assisted, decisions):
    reviewed=validate_decisions(primary,assisted,decisions)
    extra={r['page']:r for r in assisted['pages']};rows=[]
    for row in primary['pages']:
        page=row['page'];d=reviewed[page]
        measured=row if d['source']=='blind' else extra[page]
        a=measured.get('audit');accepted=d['tier']!='pending'
        new={k:row[k] for k in ('page','image','image_sha256','width','height','split','source_group','page_type')}
        new.update(tier=d['tier'],body_quad=a['body_quad'] if accepted else None,
                   spine_side=a['spine_side'] if a else None,boundary_policy=POLICY,
                   review_status='codex_visual_reviewed',human_review_status='pending',
                   label_quality='agent_reviewed_silver' if accepted else 'unresolved',
                   review_note=d['note'],evidence_source=d['source'],training_allowed=False,
                   original_reference_quad=row['original_reference_quad'],
                   review_evidence={'blind_sheet':f"evidence/blind/review-{primary['pages'].index(row)//4:02d}.jpg"})
        if d['source']=='assisted':new['review_evidence']['assisted_sheet']=f"evidence/assisted/review-{assisted['pages'].index(measured)//4:02d}.jpg"
        if a:
            new['candidate_quad']=a['body_quad']
            new['corner_threshold_spread_px']=a['corner_threshold_spread_px']
            new['quality_flags']=a['flags']
            new['edge_chord_residual_p95_px']=a.get('edge_chord_residual_p95_px')
            side=a['spine_side'];new['point_status']=['inferred','visible','visible','inferred'] if side=='left' else ['visible','inferred','inferred','visible']
            # A sensitivity range, not a calibrated confidence interval or a
            # declaration that physical ground truth lies within these bounds.
            new['corner_sensitivity_radius_px']=[round(max(2.,v+1),3) for v in a['corner_threshold_spread_px']]
        else:new['quality_flags']=[measured['error']]
        rows.append(new)
    return {'schema_version':1,'dataset_id':'kangxi-frame-geometry-eval-v1','boundary_policy':POLICY,
            'point_order':['TL','TR','BR','BL'],'quality':'Agent-reviewed silver; not independent human gold.',
            'usage':'Model development regression only; no training. Original train/val/test grouping retained.',
            'counts':dict(Counter(r['tier'] for r in rows)),
            'counts_by_split':{s:dict(Counter(r['tier'] for r in rows if r['split']==s)) for s in ('val','test')},
            'source_annotations_sha256':primary['source_annotations_sha256'],'pages':rows}


def spine_sheets(rows,images,out):
    out.mkdir(parents=True,exist_ok=True);accepted=[r for r in rows if r['body_quad']]
    for start in range(0,len(accepted),8):
        canvas=Image.new('RGB',(1600,1040),'#f3f1ed');d=ImageDraw.Draw(canvas)
        for i,r in enumerate(accepted[start:start+8]):
            x=(i%4)*400;y=(i//4)*520
            im=Image.open(images/r['image']).convert('RGB');q=np.array(r['body_quad'])
            u,v=(q[0],q[3]) if r['spine_side']=='left' else (q[1],q[2])
            d.text((x+8,y+4),f"@{r['page']} {r['tier']} {r['spine_side']}",fill='black',font_size=17)
            for j,t in enumerate((.2,.5,.8)):
                cx,cy=u+t*(v-u);box=(round(cx)-30,round(cy)-35,round(cx)+30,round(cy)+35)
                tile=im.crop(box).resize((180,210),Image.Resampling.NEAREST)
                pen=ImageDraw.Draw(tile);px=(cx-box[0])*3;py=(cy-box[1])*3
                # Short tick at the right: raw line remains visible.
                pen.line((px-8,py,px+8,py),fill='#f1264c',width=1)
                tx=x+6+(j%2)*194;ty=y+32+(j//2)*240
                canvas.paste(tile,(tx,ty));d.text((tx,ty+212),f"y={cy:.0f} x={cx:.1f}",fill='black',font_size=12)
        canvas.save(out/f'spine-{start//8:02d}.jpg',quality=92)


def main():
    p=argparse.ArgumentParser();p.add_argument('--primary',type=Path,required=True)
    p.add_argument('--assisted',type=Path,required=True);p.add_argument('--decisions',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    if (a.output/'annotations.json').exists():raise ValueError('Frozen dataset exists; create a new version')
    primary=json.loads(a.primary.read_text());assisted=json.loads(a.assisted.read_text());decisions=json.loads(a.decisions.read_text())
    if decisions['primary_audit_sha256']!=sha(a.primary) or decisions['assisted_audit_sha256']!=sha(a.assisted):raise ValueError('Stale visual review')
    if assisted['source_audit_sha256']!=sha(a.primary):raise ValueError('Assisted audit source changed')
    if primary['source_annotations_sha256']!=assisted['source_annotations_sha256']:raise ValueError('Mixed label revisions')
    manifest=ROOT/'datasets/kangxi-gold/manifest.json';images=(manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
    for r in primary['pages']:
        if sha(images/r['image'])!=r['image_sha256']:raise ValueError('Image changed after review')
    dataset=freeze(primary,assisted,decisions)
    a.output.mkdir(parents=True,exist_ok=True)
    evidence=[]
    for kind,path,payload in [('blind',a.primary,primary),('assisted',a.assisted,assisted)]:
        dest=a.output/'evidence'/kind;dest.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,dest/'audit.json')
        for sheet in payload['review_sheets']:
            src=path.parent/sheet['path']
            if sha(src)!=sheet['sha256']:raise ValueError('Review sheet changed')
            target=dest/Path(sheet['path']).name;shutil.copy2(src,target)
            evidence.append({'path':str(target.relative_to(a.output)),'sha256':sha(target)})
    dataset['provenance']={'primary_sha256':sha(a.primary),'assisted_sha256':sha(a.assisted),
                           'decisions_sha256':sha(a.decisions),'finalizer_sha256':sha(__file__),'image_hashes_checked':len(dataset['pages'])}
    dataset['evidence_files']=evidence
    spine_sheets(dataset['pages'],images,a.output/'evidence/spine')
    for f in sorted((a.output/'evidence/spine').glob('*.jpg')):
        dataset['evidence_files'].append({'path':str(f.relative_to(a.output)),'sha256':sha(f)})
    (a.output/'annotations.json').write_text(json.dumps(dataset,ensure_ascii=False,indent=2)+'\n')
    cards=[]
    for r in dataset['pages']:
        links=' '.join(f'<a href="{escape(v)}">{escape(k)}</a>' for k,v in r['review_evidence'].items())
        cards.append(f"<tr><td>@{r['page']}</td><td>{r['split']}</td><td>{r['tier']}</td><td>{escape(r['review_note'])}</td><td>{links}</td></tr>")
    html='<!doctype html><meta charset="utf-8"><title>正文版框几何评测集</title><style>body{font:16px system-ui;margin:32px;line-height:1.6}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:8px}a{color:#0759a6}</style><h1>正文版框几何评测集 v1</h1><p>Codex 视觉复核银标；没有独立人工金标。核心集、挑战集分别评分；待定页不参与精度分母，必须报告覆盖率。禁止训练使用。</p><table><tr><th>页面</th><th>原划分</th><th>分层</th><th>复核记录</th><th>原图证据</th></tr>'+''.join(cards)+'</table>'
    (a.output/'review.html').write_text(html)
    print(json.dumps({'counts':dataset['counts'],'splits':dataset['counts_by_split']},ensure_ascii=False))


if __name__=='__main__':main()
