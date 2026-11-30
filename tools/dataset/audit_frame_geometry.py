#!/usr/bin/env python3
"""Independent pixel evidence for frame-label review, not automatic gold labels.

The locator receives only an image. Directional morphology finds long ink strokes;
local cross-sections measure their body-facing edges at three thresholds. Existing
annotations are read only by the audit CLI, AFTER localization, for comparison.
No model output, OCR, production grid or original label generator is imported.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
THRESHOLDS = (90, 120, 150)
POLICY = 'coarse_inner_minus_spine_v1'
CHALLENGE = (312, 363, 383, 557, 558, 578, 699, 715, 764, 955, 1042, 1137)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fit_line(points):
    """Fit dependent coordinate against running coordinate, rejecting isolated ink."""
    points = np.asarray(points, float)
    if len(points) < 12:
        raise ValueError('insufficient edge samples')
    keep = np.ones(len(points), bool)
    for _ in range(5):
        a, b = np.polyfit(points[keep, 0], points[keep, 1], 1)
        residual = points[:, 1] - (a * points[:, 0] + b)
        med = np.median(residual[keep])
        mad = np.median(abs(residual[keep] - med))
        keep = abs(residual - med) <= max(1.5, 3 * 1.4826 * mad)
        if keep.sum() < 12:
            raise ValueError('insufficient consistent edge samples')
    return [float(a), float(b)], {
        'samples': len(points), 'inliers': int(keep.sum()),
        'inlier_fraction': float(keep.mean()),
        'residual_p95_px': float(np.quantile(abs(residual[keep]), .95)),
    }


def line_at(line, t):
    return line[0] * np.asarray(t) + line[1]


def intersection(horizontal, vertical):
    a, b = horizontal
    c, d = vertical
    if abs(1 - a * c) < .1:
        raise ValueError('parallel corner edges')
    x = (c * b + d) / (1 - a * c)
    return np.array([x, a * x + b])


def directional_candidates(gray, axis):
    """Long stroke components after directional opening; no fixed page coordinates."""
    oriented = gray if axis == 'horizontal' else gray.T
    h, w = oriented.shape
    binary = (oriented < 120).astype('uint8')
    # Short gap closing precedes opening. A 55px kernel tolerates mild slope,
    # unlike a full-page horizontal kernel, while suppressing most glyphs.
    closed = cv2.morphologyEx(binary, cv2.MORPH_CLOSE, np.ones((1, 9), np.uint8))
    opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, np.ones((1, max(35, w//28)), np.uint8))
    connected = cv2.morphologyEx(opened, cv2.MORPH_CLOSE, np.ones((1, 25), np.uint8))
    # Scanner-edge ink can connect an otherwise horizontal stroke to header or
    # footer. Ignore the short ends for candidate discovery, not edge sampling.
    connected[:, :int(w*.04)] = 0
    connected[:, int(w*.96):] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(connected, 8)
    candidates = []
    for idx in range(1, count):
        x, y, width, height, area = stats[idx]
        if width < .45 * w or height > .09 * h:
            continue
        yy, xx = np.where(labels == idx)
        ts = np.unique(xx)
        pts = [[t, float(np.median(yy[xx == t]))] for t in ts[::3]]
        try:
            line, quality = fit_line(pts)
        except ValueError:
            continue
        thickness = float(np.median([np.count_nonzero(xx == t) for t in ts[::5]]))
        candidates.append({'line': line, 'span': [int(ts[0]), int(ts[-1])],
                           'length': int(width), 'thickness': thickness, 'quality': quality})
    return candidates


def choose_horizontal(candidates, width, height):
    # Relative page regions only constrain the task's top/bottom frame strokes.
    top = [c for c in candidates if .02*height < line_at(c['line'], width/2) < .35*height and c['thickness'] >= 3]
    bottom = [c for c in candidates if .65*height < line_at(c['line'], width/2) < .99*height and c['thickness'] >= 3]
    if not top or not bottom:
        raise ValueError('no supported coarse horizontal pair')
    score = lambda c: c['length'] * min(c['thickness'], 20)
    return max(top, key=score), max(bottom, key=score)


def cross_sections(gray, axis, line, span, inward, threshold, radius=18):
    """Measure the half-pixel ink/background transition on the body-facing side."""
    oriented = gray if axis == 'horizontal' else gray.T
    points, widths = [], []
    attempted = 0
    for t in range(max(0, int(span[0])), min(oriented.shape[1], int(span[1])), 2):
        attempted += 1
        center = float(line_at(line, t))
        lo, hi = max(0, int(center)-radius), min(oriented.shape[0], int(center)+radius+1)
        dark = oriented[lo:hi, t] < threshold
        transitions = np.diff(np.r_[False, dark, False].astype(int))
        starts, ends = np.flatnonzero(transitions == 1), np.flatnonzero(transitions == -1)
        runs = [(lo+a, lo+b) for a, b in zip(starts, ends) if b-a >= 1]
        if not runs:
            continue
        a, b = min(runs, key=lambda ab: abs((ab[0]+ab[1]-1)/2-center))
        if abs((a+b-1)/2-center) > 8 or b-a > 30 or a == lo or b == hi:
            continue
        points.append([t, b-.5 if inward > 0 else a-.5])
        widths.append(b-a)
    return points, {'attempted': attempted, 'supported': len(points),
                    'support': len(points)/max(attempted, 1),
                    'median_ink_width_px': float(np.median(widths)) if widths else None}


def edge_measure(gray, axis, candidate, span, inward):
    measurements = []
    for threshold in THRESHOLDS:
        pts, support = cross_sections(gray, axis, candidate['line'], span, inward, threshold)
        line, quality = fit_line(pts)
        # Local endpoint fits avoid forcing a bent long stroke through its middle.
        near = max(60, (span[1]-span[0])*.16)
        endpoints = []
        for end in span:
            local = [p for p in pts if abs(p[0]-end) <= near]
            local_line, local_quality = fit_line(local)
            endpoints.append({'line': local_line, **local_quality})
        samples = []
        for start in np.linspace(span[0], span[1], 17):
            local = [p for p in pts if abs(p[0]-start) <= 20]
            if local:
                samples.append([float(start), float(np.median([p[1]-line_at(line, p[0]) for p in local])+line_at(line,start))])
        measurements.append({'threshold': threshold, 'line': line, 'endpoints': endpoints,
                             'sample_trace': samples, **quality, **support})
    middle = measurements[1]
    return {'axis': axis, 'span': list(map(float, span)), 'inward': inward,
            'candidate': candidate, 'variants': measurements, 'nominal': middle}


def locate(gray):
    """Image-only location; return independent corner estimates plus uncertainty evidence."""
    height, width = gray.shape
    hc = directional_candidates(gray, 'horizontal')
    vc = directional_candidates(gray, 'vertical')
    top, bottom = choose_horizontal(hc, width, height)
    y0, y1 = float(line_at(top['line'],width/2)), float(line_at(bottom['line'],width/2))
    vertical = [c for c in vc if c['length'] > .55*(y1-y0) and
                (line_at(c['line'],(y0+y1)/2) < .2*width or line_at(c['line'],(y0+y1)/2) > .8*width)]
    thick = [c for c in vertical if c['thickness'] >= 4
             and c['span'][0] >= y0-40 and c['span'][1] <= y1+40]
    if not thick:
        raise ValueError('no supported coarse vertical edge')
    outer = max(thick, key=lambda c: c['length']*min(c['thickness'],20))
    outer_left = line_at(outer['line'],(y0+y1)/2) < width/2
    opposite = [c for c in vertical if (line_at(c['line'],(y0+y1)/2) > .8*width if outer_left else line_at(c['line'],(y0+y1)/2) < .2*width)]
    # The fish-tail separator is the outermost long thin rule opposite the
    # coarse vertical side. Inner column rules are further toward the body.
    opposite = [c for c in opposite if c['thickness'] < max(4, outer['thickness']*.7)
                and .012*width < line_at(c['line'],(y0+y1)/2) < .988*width]
    if not opposite:
        raise ValueError('no supported fish-tail separator')
    separator = (max if outer_left else min)(opposite, key=lambda c: line_at(c['line'],(y0+y1)/2))
    left, right = (outer,separator) if outer_left else (separator,outer)
    x0, x1 = float(line_at(left['line'],(y0+y1)/2)), float(line_at(right['line'],(y0+y1)/2))
    if not (.65*width < x1-x0 < .98*width):
        raise ValueError('unsupported body width')
    edges = {'top': edge_measure(gray,'horizontal',top,(x0+20,x1-20),1),
             'bottom': edge_measure(gray,'horizontal',bottom,(x0+20,x1-20),-1),
             'left': edge_measure(gray,'vertical',left,(y0+35,y1-35),1),
             'right': edge_measure(gray,'vertical',right,(y0+35,y1-35),-1)}
    quads = []
    for v in range(len(THRESHOLDS)):
        e = {name: value['variants'][v]['endpoints'] for name,value in edges.items()}
        quads.append([intersection(e['top'][0]['line'], e['left'][0]['line']),
                      intersection(e['top'][1]['line'], e['right'][0]['line']),
                      intersection(e['bottom'][1]['line'], e['right'][1]['line']),
                      intersection(e['bottom'][0]['line'], e['left'][1]['line'])])
    quads = np.asarray(quads)
    quad = quads[1]
    if not np.isfinite(quad).all() or (quad < 0).any() or (quad >= [width,height]).any():
        raise ValueError('inferred corners outside image')
    spread = np.linalg.norm(quads-quad,axis=2).max(axis=0)
    # Difference between local endpoint geometry and a full-length line is
    # representation bias, distinct from threshold stability.
    gaps = {}
    pairs = {'top':(0,1),'right':(1,2),'bottom':(3,2),'left':(0,3)}
    for name,(a,b) in pairs.items():
        edge = edges[name]; axis=0 if edge['axis']=='horizontal' else 1
        samples = np.array(edge['nominal']['sample_trace'])
        chord = np.polyfit(quad[[a,b],axis],quad[[a,b],1-axis],1)
        gaps[name] = float(np.quantile(abs(samples[:,1]-line_at(chord,samples[:,0])),.95))
    flags = []
    if spread.max() > 2: flags.append('threshold_instability')
    if max(gaps.values()) > 3: flags.append('curved_edge_not_represented_by_quad')
    for name,edge in edges.items():
        if edge['nominal']['support'] < .8: flags.append(name+'_weak_support')
        if min(e['inlier_fraction'] for e in edge['nominal']['endpoints']) < .7: flags.append(name+'_endpoint_noise')
    return {'body_quad': np.round(quad,3).tolist(), 'spine_side':'right' if outer_left else 'left',
            'corner_threshold_spread_px': np.round(spread,3).tolist(),
            'edge_chord_residual_p95_px': gaps, 'flags': flags, 'edges': edges,
            'horizontal_candidates': hc, 'vertical_candidates': vc}


def render(rows, images, output):
    """Review originals, independent estimates and magnified raw/marked corners."""
    output.mkdir(parents=True,exist_ok=True)
    paths = []
    for start in range(0,len(rows),4):
        sheet=Image.new('RGB',(1800,1480),'#f3f1ed');d=ImageDraw.Draw(sheet)
        for i,row in enumerate(rows[start:start+4]):
            x=i*450; im=Image.open(images/row['image']).convert('RGB')
            q=row.get('audit',{}).get('body_quad'); preview=im.copy()
            if q:
                pts=[tuple(p) for p in q];ImageDraw.Draw(preview).line(pts+[pts[0]],fill='#008ed6',width=2)
            preview.thumbnail((438,650));sheet.paste(preview,(x+6,65))
            flags=', '.join(row.get('audit',{}).get('flags',[])) or row.get('error','stable')
            d.text((x+8,8),f"@{row['page']} {row['split']} | {row.get('audit',{}).get('spine_side','?')}",fill='black',font_size=19)
            d.text((x+8,34),flags[:47],fill='#992b22',font_size=13)
            if q:
                for j,(cx,cy) in enumerate(q):
                    box=(round(cx)-36,round(cy)-36,round(cx)+36,round(cy)+36)
                    raw=im.crop(box).resize((144,144),Image.Resampling.NEAREST)
                    marked=raw.copy();p=ImageDraw.Draw(marked)
                    px,py=(cx-box[0])*2,(cy-box[1])*2
                    p.line((px-10,py,px+10,py),fill='#ff253e',width=1)
                    p.line((px,py-10,px,py+10),fill='#ff253e',width=1)
                    y=740+j*180
                    d.text((x+8,y),f"{'TL TR BR BL'.split()[j]}  ({cx:.1f}, {cy:.1f})  dT={row['audit']['corner_threshold_spread_px'][j]:.1f}",fill='black',font_size=15)
                    sheet.paste(raw,(x+10,y+24));sheet.paste(marked,(x+164,y+24))
        path=output/f'review-{start//4:02d}.jpg';sheet.save(path,quality=95);paths.append(path.name)
    return paths


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--annotations',type=Path,default=ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json')
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--scope',choices=('challenge','holdout'),required=True)
    args=p.parse_args()
    if args.output.exists():raise ValueError('Use a new audit output directory')
    data=json.loads(args.annotations.read_text())
    rows=[r for r in data['pages'] if (r['page'] in CHALLENGE if args.scope=='challenge' else r['split'] in ('val','test'))]
    if args.scope=='challenge' and any(r['split']!='train' for r in rows):raise ValueError('Development must use training pages only')
    manifest=ROOT/'datasets/kangxi-gold/manifest.json';images=(manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
    output=[]
    for r in rows:
        path=images/r['image']
        if sha(path)!=r['image_sha256']:raise ValueError('Changed source image')
        gray=np.asarray(Image.open(path).convert('L'))
        row={k:r[k] for k in ('page','image','image_sha256','width','height','split','source_group','page_type')}
        row['original_reference_quad']=r['body_quad']
        try:
            row['audit']=locate(gray)
            row['old_reference_corner_distances_px']=np.linalg.norm(np.array(row['audit']['body_quad'])-np.array(r['body_quad']),axis=1).tolist()
            row['old_reference_side_agrees']=row['audit']['spine_side']==r['spine_side']
        except ValueError as error:row['error']=str(error)
        output.append(row)
        print(json.dumps({'page':r['page'],'flags':row.get('audit',{}).get('flags'),
                          'delta':round(max(row.get('old_reference_corner_distances_px',[0])),2),'error':row.get('error')}),flush=True)
    args.output.mkdir(parents=True)
    payload={'schema_version':1,'scope':args.scope,'source_annotations_sha256':sha(args.annotations),
             'auditor_sha256':sha(__file__),'boundary_policy':POLICY,'thresholds':THRESHOLDS,
             'runtime':{'numpy':np.__version__,'opencv':cv2.__version__},
             'quality':'independent algorithm proposals; NOT visually reviewed or human gold',
             'pages':output,'counts':dict(Counter('failed' if 'error' in r else 'flagged' if r['audit']['flags'] else 'stable' for r in output))}
    sheets=render(output,images,args.output/'review')
    payload['review_sheets']=[{'path':'review/'+s,'sha256':sha(args.output/'review'/s)} for s in sheets]
    (args.output/'audit.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(payload['counts']))


if __name__=='__main__':main()
