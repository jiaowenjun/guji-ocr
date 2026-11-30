"""Secondary regression: circle locations on frozen original-only grids."""
import sys,json,time
import numpy as np
from PIL import Image
sys.path.insert(0,'/tmp/orig-routeb-v2-20261130')
from runner import O,OLD,GOLD,e
old=json.loads((OLD/'ring_results_scored.json').read_text())
pages=sorted({r['page'] for r in old}); out=[]
templates=e.ocr_scan.load_ring_labels()
for p in pages:
    gridrow=json.loads((O/'v2-grids'/f'{p:04d}.json').read_text())
    if not gridrow['accepted']:
        out.append({'page':p,'rejected':True,'error':gridrow['error']}); continue
    bands={b['id']:b for b in GOLD[p]['bands']}
    expected=[(bands[d['band_id']]['order'],(d['grid_bbox'][1]+d['grid_bbox'][3])/2)
              for d in GOLD[p]['decorations'] if d['kind']=='circle']
    gray=np.asarray(Image.open(gridrow['source_image']).convert('L')); t=time.perf_counter()
    rings=e.ocr_scan.detect_rings(gray,gridrow['grid']['bands'],templates)
    remaining=list(expected); tp=0
    for ring in rings:
        candidates=[v for v in remaining if v[0]==ring['band'] and abs(v[1]-ring['row'])<=.5]
        if candidates:
            match=min(candidates,key=lambda v:abs(v[1]-ring['row'])); remaining.remove(match);tp+=1
    r={'page':p,'tp':tp,'fp':len(rings)-tp,'fn':len(expected)-tp,'expected':expected,'rings':rings,'seconds':time.perf_counter()-t}
    out.append(r);print(json.dumps({k:v for k,v in r.items() if k not in ['rings','expected']},ensure_ascii=False),flush=True)
    (O/'ring_results.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
