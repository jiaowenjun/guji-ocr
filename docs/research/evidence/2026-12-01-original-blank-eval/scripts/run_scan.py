"""Batch-run the production original-image scan grid on first-proofread pages (isolated cache copy)."""
import json, sys, time, traceback
from pathlib import Path
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import scan_grid
OUT = Path(sys.argv[1]); CACHE = Path(sys.argv[2])
m = json.loads((ROOT / 'datasets/kangxi-gold/manifest.json').read_text())
pages = [p['page'] for p in m['pages'] if p['status'] == 'first']
if len(sys.argv) > 4:  # shard k of n
    pages = pages[int(sys.argv[3])::int(sys.argv[4])]
for i, page in enumerate(pages):
    out = OUT / f'{page:04d}.json'
    if out.exists():
        continue
    t = time.time()
    try:
        r = scan_grid.scan_grid({'page': page, 'source': 'original', 'rings': True}, cache=CACHE)
    except Exception as e:  # rejections are data
        r = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
    r['elapsed'] = round(time.time() - t, 2)
    out.write_text(json.dumps(r, ensure_ascii=False))
    print(i, page, r.get('ok'), r['elapsed'], r.get('error', ''), flush=True)
