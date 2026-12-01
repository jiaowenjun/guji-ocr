"""Simulate blank-rule variants on final production geometry (bands + protected rows unchanged)."""
import json, sys, math
from pathlib import Path
import numpy as np, cv2
from PIL import Image
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import scan_source, ocr_scan
from ocr_scan import segmentation, _has_ink_stroke, _book_rule_mask
from original_layout import norm_band
HERE = Path(__file__).resolve().parents[1]

def blanks_v(gray, boxes, protected, fil_max=None):
    """detect_blank_cells with the ink-fraction test optionally replaced by speckle-filtered fraction."""
    H, W = gray.shape; out = set()
    for band, (left, top, right, bottom) in enumerate(boxes):
        cw, ch = (right - left) / 2, (bottom - top) / 24
        occ = set(protected[band]['large']) | set(protected[band]['centered'])
        for col in range(2):
            for row in range(24):
                if row in occ: continue
                x1, y1 = left + col * cw, top + row * ch; x2, y2 = x1 + cw, y1 + ch
                if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H): continue
                a, b, c, d = math.ceil(x1 + cw * .16), math.ceil(y1 + ch * .16), math.floor(x2 - cw * .16), math.floor(y2 - ch * .16)
                core = gray[b:d, a:c]
                if min(core.shape) < 4: continue
                thr = np.clip(np.percentile(core, 80) - 35, 70, segmentation.DARK_THR)
                ink = core < thr
                rule = _book_rule_mask(gray, (x1, y1, x2, y2), (a, b, c, d), thr) if ink.any() else np.zeros(core.shape, bool)
                ink &= ~rule
                if fil_max is None:
                    sparse = ink.mean() < .015
                else:
                    _, _, st, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
                    areas = st[1:, 4]
                    sparse = areas[areas >= max(4, ink.size * .002)].sum() / ink.size < fil_max
                if (sparse and not _has_ink_stroke((core < thr - 20) & ~rule)
                        and not _has_ink_stroke(ink, minimum_span=np.ceil(min(core.shape) * .25))):
                    out.add((band, col, row))
    return out

gold = {p['page']: p for p in json.loads((HERE / 'gold.json').read_text())}
res = {}
for page in sorted(gold):
    s = json.loads((HERE / 'scan' / f'{page:04d}.json').read_text())
    if not s.get('ok') or not any(c[0] in 'TLC' for col in gold[page]['cells'] for c in col): continue
    path, _ = scan_source.resolve_source(page)
    im = Image.open(path); gray = np.asarray(im.convert('L'))
    prot = [{'large': s['large_rows'][i], 'centered': s['centered_rows'][i]} for i in range(8)]
    v = {'prod': sorted((b['band'], b['col'], b['row']) for b in s['blank_cells']),
         'native': sorted(blanks_v(gray, s['bands'], prot)),
         'native_fil': sorted(blanks_v(gray, s['bands'], prot, .02))}
    nb, nbf = set(), set()
    for i, box in enumerate(s['bands']):
        a = norm_band(im, box)
        nb |= {(i, c, r) for _, c, r in blanks_v(a, [[0, 0, 120, 1560]], [prot[i]])}
        nbf |= {(i, c, r) for _, c, r in blanks_v(a, [[0, 0, 120, 1560]], [prot[i]], .02)}
    v['norm'] = sorted(nb); v['norm_fil'] = sorted(nbf)
    res[page] = v
    print(page, {k: len(x) for k, x in v.items()}, flush=True)
(HERE / 'results/sim.json').write_text(json.dumps(res))
