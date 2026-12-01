import json
from collections import Counter, defaultdict
P = json.load(open('results/pages.json')); C = json.load(open('results/cells.json'))
G = {p['page']: p for p in json.load(open('gold.json'))}
nonempty = {pg for pg, g in G.items() if any(c[0] in 'TLC' for col in g['cells'] for c in col)}
print('first pages', len(P), 'empty-gold', len(set(G) - nonempty), sorted(set(G) - nonempty))
rej = [p for p in P if not p['ok'] and p['page'] in nonempty]
print('rejected non-empty', len(rej), 'gold blanks on them', sum(p['gold_blank'] for p in rej))
acc = [p for p in P if p['ok'] and p['page'] in nonempty]
def m(c):
    tp, fp, fn, tn = c['TP'], c['FP'], c['FN'], c['TN']
    return dict(TP=tp, FP=fp, FN=fn, TN=tn, precision=round(tp / (tp + fp), 4), recall=round(tp / (tp + fn), 4),
                f1=round(2 * tp / (2 * tp + fp + fn), 4), accuracy=round((tp + tn) / (tp + fp + fn + tn), 4),
                fpr=round(fp / (fp + tn), 5), fnr=round(fn / (tp + fn), 4))
res = {}
for name, sel in [('all', acc), ]:
    c = Counter()
    for p in sel:
        for k, v in p.items():
            if isinstance(v, int) and k != 'page': c[k] += v
    res[name] = {'pages': len(sel), **m(c)}
    res[name]['by_type'] = {t: {'TP': c['TP:' + t], 'FN': c['FN:' + t], 'recall': round(c['TP:' + t] / max(1, c['TP:' + t] + c['FN:' + t]), 4)}
                            for t in ['star', 'gap', 'col-tail', 'page-tail', 'empty-band']}
    res[name]['FP_by'] = {t: c['FP:' + t] for t in ['text', 'centred']}
    res[name]['gold_large_scan_blank'] = c['gold_large_scan_blank']
    print(name, json.dumps(res[name], ensure_ascii=False))
okp = {p['page'] for p in acc}
fn = [c for c in C if c['outcome'] == 'FN' and c['page'] in okp]
def cause(c):
    if c['protected']: return 'protected-' + c['protected']
    d = c['diag']
    if d['dark_stroke'] or d['long_stroke']: return 'stroke' + ('+frac' if not d['frac_ok'] else '')
    return 'frac-only' if not d['frac_ok'] else 'other'
cc = Counter(cause(c) for c in fn); print('FN cause', cc.most_common())
print('FN cause x type'); x = Counter((c['gtype'], cause(c)) for c in fn)
for k, v in sorted(x.items()): print('  ', k, v)
pp = Counter(c['page'] for c in fn); print('pages with FN', len(pp), 'of', len(acc), 'top', pp.most_common(15))
print('pages with star FN', len({c['page'] for c in fn if c['gtype'] == 'star'}))
fp = [c for c in C if c['outcome'] == 'FP' and c['page'] in okp]; print('FP list', [(c['page'], c['band'], c['col'], c['row'], c['ch'], c['gtype']) for c in fp])
json.dump(res, open('results/summary.json', 'w'), ensure_ascii=False, indent=1)
