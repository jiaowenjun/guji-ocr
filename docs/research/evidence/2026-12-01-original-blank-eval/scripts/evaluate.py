"""Blank-cell (空格) evaluation of the original-image detector against first-proofread gold.
Positive class = blank small cell. Universe = compareBlankCells: gold large cells skipped,
cells outside the image / degenerate cores skipped."""
import json, sys, math, os
from pathlib import Path
from collections import Counter, defaultdict
import numpy as np
from PIL import Image
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import ocr_scan, scan_source
from ocr_scan import segmentation, _has_ink_stroke, _book_rule_mask, _ink_components

HERE = Path(__file__).resolve().parents[1]
SCAN = HERE / os.environ.get('SCAN_DIR', 'scan')
RES = HERE / os.environ.get('RESULTS_DIR', 'results')
gold = {p['page']: p for p in json.loads((HERE / 'gold.json').read_text())}
diagnose = '--no-diag' not in sys.argv

def core_diag(gray, cell):
    """Re-run detect_blank_cells' per-cell tests and say which one fired."""
    x1, y1, x2, y2 = cell
    cw, ch = x2 - x1, y2 - y1
    a, b, c, d = (math.ceil(x1 + cw * .16), math.ceil(y1 + ch * .16), math.floor(x2 - cw * .16), math.floor(y2 - ch * .16))
    core = gray[b:d, a:c]
    thr = float(np.clip(np.percentile(core, 80) - 35, 70, segmentation.DARK_THR))
    ink = core < thr
    rule = _book_rule_mask(gray, cell, (a, b, c, d), thr) if ink.any() else np.zeros(core.shape, bool)
    ink &= ~rule
    frac = float(ink.mean())
    dark = bool(_has_ink_stroke((core < thr - 20) & ~rule))
    long_ = bool(_has_ink_stroke(ink, minimum_span=np.ceil(min(core.shape) * .25)))
    # where is the ink: touching which core edges, largest component
    comps = _ink_components(ink)
    big = max(comps, key=lambda t: t[4]) if comps else None
    edges = ''
    if big:
        bx1, by1, bx2, by2, area = big
        H, W = ink.shape
        edges = ('T' if by1 == 0 else '') + ('B' if by2 == H else '') + ('L' if bx1 == 0 else '') + ('R' if bx2 == W else '')
    # ink in the 16% margin ring (outside core) — evidence of neighbour glyph overflow
    full = gray[int(y1):int(y2), int(x1):int(x2)] < thr
    return {'frac': round(frac, 4), 'frac_ok': frac < .015, 'dark_stroke': dark, 'long_stroke': long_,
            'n_comp': len(comps), 'big_area': int(big[4]) if big else 0,
            'big_box': [int(v) for v in big[:4]] if big else None, 'core_shape': list(ink.shape),
            'edges': edges, 'thr': thr, 'paper80': float(np.percentile(core, 80)),
            'min': int(core.min()), 'cell_ink': round(float(full.mean()), 4), 'rule_px': int(rule.sum())}

def valid(cell, W, H):
    x1, y1, x2, y2 = cell
    cw, ch = x2 - x1, y2 - y1
    if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H): return False
    return (math.floor(x2 - cw * .16) - math.ceil(x1 + cw * .16) >= 4 and math.floor(y2 - ch * .16) - math.ceil(y1 + ch * .16) >= 4)

rows_out, pages_out = [], []
for page in sorted(gold):
    g = gold[page]
    sp = SCAN / f'{page:04d}.json'
    if not sp.exists(): continue
    s = json.loads(sp.read_text())
    info = {'page': page, 'ok': bool(s.get('ok')), 'error': s.get('error'), 'kind': (s.get('source') or {}).get('kind')}
    cells = g['cells']
    # gold blank typing: E cells after the last text of the page (tail) vs inside
    order = [(7 - band) * 2 + col for band in range(8) for col in (1, 0)]  # reading order: band right→left, col right→left
    last_text = None
    for bi, band in enumerate(range(8)):
        for col in (1, 0):
            pc = (7 - band) * 2 + col
            for r in range(24):
                if cells[pc][r][0] in 'TLC': last_text = (band, col, r)
    band_has_text = [any(cells[(7 - b) * 2 + c][r][0] in 'TLC' for c in (0, 1) for r in range(24)) for b in range(8)]
    def gtype(pc, r):
        st = cells[pc][r][0]
        if st == 'S': return 'star'
        band, col = 7 - pc // 2, pc % 2
        if not band_has_text[band]: return 'empty-band'
        if last_text and (band, -col, r) > (last_text[0], -last_text[1], last_text[2]): return 'page-tail'
        # end of a column within band: everything below in the same column is blank too
        if all(cells[pc][rr][0] in 'ES' for rr in range(r, 24)): return 'col-tail'
        return 'gap'
    if not s.get('ok'):
        nb = sum(1 for pc in range(16) for r in range(24) if cells[pc][r][0] in 'ES')
        info.update(gold_blank=nb)
        pages_out.append(info); continue
    W, H = s['width'], s['height']
    blanks = {(b['band'], b['col'], b['row']) for b in s['blank_cells']}
    gray = None
    if diagnose:
        path, _ = scan_source.resolve_source(page)
        with Image.open(path) as im: gray = np.asarray(im.convert('L'))
    cnt = Counter()
    for pc in range(16):
        band, col = 7 - pc // 2, pc % 2
        L, T, R, B = s['bands'][band]
        cw, ch = (R - L) / 2, (B - T) / 24
        large = set(s.get('large_rows', [[]] * 8)[band]); cent = set(s.get('centered_rows', [[]] * 8)[band])
        for r in range(24):
            st, chx = cells[pc][r][0], cells[pc][r][1:]
            scan_blank = (band, col, r) in blanks
            cell = (L + col * cw, T + r * ch, L + (col + 1) * cw, T + (r + 1) * ch)
            if st == 'L':
                if scan_blank: cnt['gold_large_scan_blank'] += 1
                continue
            if not valid(cell, W, H): cnt['invalid'] += 1; continue
            gb = st in 'ES'
            key = ('TP' if scan_blank else 'FN') if gb else ('FP' if scan_blank else 'TN')
            cnt[key] += 1
            row = {'page': page, 'band': band, 'col': col, 'row': r, 'pc': pc, 'gold': st, 'ch': chx, 'outcome': key,
                   'gtype': gtype(pc, r) if gb else ('centred' if st == 'C' else 'text'),
                   'protected': 'large' if r in large else 'centred' if r in cent else '', 'cell': [round(v, 1) for v in cell]}
            cnt[key + ':' + row['gtype']] += 1
            if key in ('FN', 'FP') or (key == 'TP' and st == 'S'):
                if diagnose and not row['protected']: row['diag'] = core_diag(gray, cell)
                rows_out.append(row)
    info.update(cnt)
    pages_out.append(info)
    print(page, dict((k, v) for k, v in cnt.items() if ':' not in k), flush=True)
RES.mkdir(exist_ok=True)
(RES / 'pages.json').write_text(json.dumps(pages_out, ensure_ascii=False))
(RES / 'cells.json').write_text(json.dumps(rows_out, ensure_ascii=False))
