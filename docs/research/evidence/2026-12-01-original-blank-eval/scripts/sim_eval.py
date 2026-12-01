import json, math
from collections import Counter
G = {p['page']: p for p in json.load(open('gold.json'))}
S = {p: {k: [tuple(x) for x in xs] for k, xs in v.items()} for p, v in json.load(open('results/sim.json')).items()}
scans = {int(p): json.load(open(f'scan/{int(p):04d}.json')) for p in S}
def universe(page):
    s = scans[page]; cells = G[page]['cells']; W, H = s['width'], s['height']
    for pc in range(16):
        band, col = 7 - pc // 2, pc % 2
        L, T, R, B = s['bands'][band]; cw, ch = (R - L) / 2, (B - T) / 24
        for r in range(24):
            st = cells[pc][r][0]
            if st == 'L': continue
            x1, y1 = L + col * cw, T + r * ch; x2, y2 = x1 + cw, y1 + ch
            if not (0 <= x1 < x2 <= W and 0 <= y1 < y2 <= H): continue
            if math.floor(x2 - cw * .16) - math.ceil(x1 + cw * .16) < 4 or math.floor(y2 - ch * .16) - math.ceil(y1 + ch * .16) < 4: continue
            yield (band, col, r), st
variants = {
    'A 现状(prod)': lambda v: set(v['prod']),
    'B 原分辨率 去斑点(native_fil)': lambda v: set(v['native_fil']),
    'C 现状∪降采样(全页)': lambda v: set(v['prod']) | set(v['norm']),
    'D B∪降采样(全页)': lambda v: set(v['native_fil']) | set(v['norm']),
    'F 现状∪B∪降采样': lambda v: set(v['prod']) | set(v['native_fil']) | set(v['norm']),
    'E D∪降采样去斑点': lambda v: set(v['native_fil']) | set(v['norm']) | set(v['norm_fil']),
}
out = {}
for split in ['dev', 'test', 'all']:
    for name, f in variants.items():
        c = Counter()
        for p, v in S.items():
            page = int(p); dev = ((page - 312) // 100) % 2 == 0
            if split == 'dev' and not dev or split == 'test' and dev: continue
            pred = f(v)
            for key, st in universe(page):
                gb = st in 'ES'; sb = key in pred
                o = ('TP' if sb else 'FN') if gb else ('FP' if sb else 'TN'); c[o] += 1
                if st == 'S': c['S' + o] += 1
        tp, fp, fn, tn = c['TP'], c['FP'], c['FN'], c['TN']
        out[f'{split}|{name}'] = dict(c)
        print(f"{split:4s} {name:32s} TP{tp:6d} FP{fp:4d} FN{fn:5d} P{tp/(tp+fp):.4f} R{tp/(tp+fn):.4f} F1{2*tp/(2*tp+fp+fn):.4f} 星号R{c['STP']/(c['STP']+c['SFN']):.4f} 星号FN{c['SFN']}")
json.dump(out, open('results/sim_eval.json', 'w'), ensure_ascii=False, indent=1)
