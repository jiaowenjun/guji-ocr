import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, time
from pathlib import Path
REPO = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(REPO / 'tools')); sys.path.insert(0, str(REPO / 'tools' / 'dataset'))
import paths
from PIL import Image
import scan_source, original_grid
pages = [int(x) for x in sys.argv[1:]]
out = {}
for p in pages:
    t0 = time.time()
    try:
        image, source = scan_source.resolve_source(p)
        with Image.open(image) as im:
            g = original_grid.scan_original(im)
        out[p] = {'ok': True, 'image': str(image), 'source': source, 'width': g.get('width'), 'height': g.get('height'),
                  'bands': g.get('bands'), 'large_rows': g.get('large_rows'), 'centered_rows': g.get('centered_rows'),
                  'kind': g.get('kind'), 'reason': g.get('reason'), 'frame': g.get('frame')}
        print(p, 'ok', g.get('width'), g.get('height'), len(g.get('bands') or []), 'large', [len(r) for r in (g.get('large_rows') or [])], f'{time.time()-t0:.1f}s', flush=True)
    except Exception as e:
        out[p] = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
        print(p, 'ERR', type(e).__name__, e, flush=True)
json.dump(out, open(WORK+'/grids-x.json', 'w'), ensure_ascii=False, indent=0)
