"""Per-cell ink features for every comparable cell (non-protected, gold not large), to tune a blank rule.
Reproduces detect_blank_cells' core/threshold/rule masking exactly, then adds speckle-robust features."""
import json, sys, math
from pathlib import Path
import numpy as np, cv2
from PIL import Image
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import scan_source
from ocr_scan import segmentation, _has_ink_stroke, _book_rule_mask
HERE = Path(__file__).resolve().parents[1]
gold = {p['page']: p for p in json.loads((HERE / 'gold.json').read_text())}
out = []
for page in sorted(gold):
    s = json.loads((HERE / 'scan' / f'{page:04d}.json').read_text())
    cells = gold[page]['cells']
    if not s.get('ok') or not any(c[0] in 'TLC' for col in cells for c in col): continue
    path, src = scan_source.resolve_source(page)
    with Image.open(path) as im: gray = np.asarray(im.convert('L'))
    H, W = gray.shape
    blanks = {(b['band'], b['col'], b['row']) for b in s['blank_cells']}
    paper = float(np.percentile(gray[int(H*.3):int(H*.7), int(W*.3):int(W*.7)], 90))
    for pc in range(16):
        band, col = 7 - pc // 2, pc % 2
        L, T, R, B = s['bands'][band]; cw, ch = (R - L) / 2, (B - T) / 24
        prot = set(s['large_rows'][band]) | set(s['centered_rows'][band])
        for r in range(24):
            st = cells[pc][r][0]
            if st == 'L' or r in prot: continue
            x1, y1 = L + col * cw, T + r * ch; x2, y2 = x1 + cw, y1 + ch
            a, b, c, d = math.ceil(x1 + cw * .16), math.ceil(y1 + ch * .16), math.floor(x2 - cw * .16), math.floor(y2 - ch * .16)
            if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H) or c - a < 4 or d - b < 4: continue
            core = gray[b:d, a:c]
            thr = float(np.clip(np.percentile(core, 80) - 35, 70, segmentation.DARK_THR))
            ink = core < thr
            rule = _book_rule_mask(gray, (x1, y1, x2, y2), (a, b, c, d), thr) if ink.any() else np.zeros(core.shape, bool)
            ink &= ~rule
            n = ink.size
            frac = ink.mean()
            dark = _has_ink_stroke((core < thr - 20) & ~rule)
            long_ = _has_ink_stroke(ink, minimum_span=np.ceil(min(core.shape) * .25))
            _, _, stats, _ = cv2.connectedComponentsWithStats(ink.astype(np.uint8), connectivity=8)
            areas = np.sort(stats[1:, 4])[::-1]
            big = int(areas[0]) if len(areas) else 0
            spans = (np.maximum(stats[1:, 2], stats[1:, 3]) if len(areas) else np.array([0]))
            # speckle-filtered ink: components at least 0.2% of core
            minA = max(4, n * .002)
            fil = float(areas[areas >= minA].sum()) / n if len(areas) else 0.
            # ink relative to page paper tone, blurred (texture-robust)
            blur = cv2.GaussianBlur(core, (0, 0), max(1., cw / 60))
            frac_pg = float((blur < min(paper - 45, segmentation.DARK_THR)).mean())
            out.append([page, band, col, r, st, int((band, col, r) in blanks), round(float(frac), 4), int(dark), int(long_),
                        big / n, round(fil, 4), round(frac_pg, 4), int(spans.max()) / min(core.shape), round(thr, 1),
                        round(float(np.percentile(core, 80)), 1), paper, src['kind'], n])
    print(page, len(out), flush=True)
cols = ['page', 'band', 'col', 'row', 'gold', 'scan_blank', 'frac', 'dark', 'long', 'big', 'fil', 'frac_pg', 'span', 'thr', 'p80', 'paper', 'kind', 'n']
(HERE / 'results/features.json').write_text(json.dumps({'cols': cols, 'rows': out}))
