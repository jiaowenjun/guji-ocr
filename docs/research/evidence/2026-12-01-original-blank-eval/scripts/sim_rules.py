"""Variant G: F plus masking of long straight rules (vertical ≥ 3 cell heights, horizontal ≥ band width),
evaluated on every cell still non-blank under F."""
import json, sys, math
from pathlib import Path
import numpy as np, cv2
from PIL import Image
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import scan_source
from ocr_scan import segmentation, _has_ink_stroke, _book_rule_mask
HERE = Path(__file__).resolve().parents[1]
G = {p['page']: p for p in json.load(open(HERE / 'gold.json'))}
S = json.load(open(HERE / 'results/sim.json'))
added = {}
for p, v in S.items():
    page = int(p); s = json.load(open(HERE / f'scan/{page:04d}.json'))
    F = {tuple(x) for x in v['prod']} | {tuple(x) for x in v['native_fil']} | {tuple(x) for x in v['norm']}
    path, _ = scan_source.resolve_source(page)
    gray = np.asarray(Image.open(path).convert('L')); H, W = gray.shape
    new = []
    for band, (left, top, right, bottom) in enumerate(s['bands']):
        cw, ch = (right - left) / 2, (bottom - top) / 24
        occ = set(s['large_rows'][band]) | set(s['centered_rows'][band])
        for col in range(2):
            for row in range(24):
                if row in occ or (band, col, row) in F: continue
                x1, y1 = left + col * cw, top + row * ch; x2, y2 = x1 + cw, y1 + ch
                if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H): continue
                a, b, c, d = math.ceil(x1 + cw * .16), math.ceil(y1 + ch * .16), math.floor(x2 - cw * .16), math.floor(y2 - ch * .16)
                core = gray[b:d, a:c]
                if min(core.shape) < 4: continue
                thr = np.clip(np.percentile(core, 80) - 35, 70, segmentation.DARK_THR)
                ink = core < thr
                rule = _book_rule_mask(gray, (x1, y1, x2, y2), (a, b, c, d), thr) if ink.any() else np.zeros(core.shape, bool)
                # long vertical rules: core columns dark over ±1.5 cells beyond the core (≥ 3.7 cell heights total)
                vt, vb = max(0, int(y1 - 1.5 * ch)), min(H, int(y2 + 1.5 * ch))
                vcol = (gray[vt:vb, a:c] < thr).mean(axis=0) > .9
                vcol = cv2.dilate(vcol.astype(np.uint8)[None], np.ones((1, 5), np.uint8))[0] > 0
                if vcol.mean() <= .25: rule[:, vcol] = True   # thin only
                # long horizontal rules: core rows dark across the whole band ±0.3 cell
                hl, hr = max(0, int(left - .3 * cw)), min(W, int(right + .3 * cw))
                hrow = (gray[b:d, hl:hr] < thr).mean(axis=1) > .9
                hrow = cv2.dilate(hrow.astype(np.uint8)[:, None], np.ones((5, 1), np.uint8))[:, 0] > 0
                if hrow.mean() <= .25: rule[hrow, :] = True
                ink &= ~rule
                _, _, st, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
                areas = st[1:, 4]
                fil = areas[areas >= max(4, ink.size * .002)].sum() / ink.size
                if (fil < .02 and not _has_ink_stroke((core < thr - 20) & ~rule)
                        and not _has_ink_stroke(ink, minimum_span=np.ceil(min(core.shape) * .25))):
                    new.append((band, col, row))
    added[page] = new
    if new: print(page, len(new), flush=True)
json.dump(added, open(HERE / 'results/sim_rules.json', 'w'))
