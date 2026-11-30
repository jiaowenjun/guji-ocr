"""Diagnostic only: compare skipped crop interiors to gold layout slots, not pixel labels."""
import json
from pathlib import Path
O=Path('/tmp/orig-routeb-v2-20261130')
gold={r['page']:r for r in json.loads((O/'gold_layout.json').read_text())}
out=[]
for f in sorted((O/'v2-reads').glob('*.json')):
    r=json.loads(f.read_text()); p=r['page']; arm=r['arm']
    if p not in gold or gold[p].get('layout_error'): continue
    gf=O/'v2-grids'/f'{p:04d}.json' if arm=='v2' else O/'baselines'/f'{p:04d}-site.json'
    row=json.loads(gf.read_text()); bands=row['grid']['bands']; byid={b['id']:b for b in gold[p]['bands']}
    for c in r.get('skipped_chunks',[]):
        hits=[]; left,top,right,bottom=bands[c['band']]; box=c['bbox']
        for glyph in gold[p]['glyphs']:
            band=byid[glyph['band_id']]
            if band['order']!=c['band'] or not glyph['text'].strip(): continue
            a,b,d,e=glyph['grid_bbox']; x=left+((a+d)/2-band['grid_bbox'][0])*(right-left)/2; y=top+(b+e)/2*(bottom-top)/24
            if box[0]<x<box[2] and box[1]<y<box[3]: hits.append(glyph['text'])
        if hits:out.append({'page':p,'arm':arm,**c,'gold_slot_text':''.join(hits)})
(O/'skipped_crop_gold_slot_audit.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
