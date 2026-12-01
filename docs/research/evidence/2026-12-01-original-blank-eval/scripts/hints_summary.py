import json
from collections import Counter
P = json.load(open('results/hints.json'))
dev = lambda pg: ((pg - 312) // 100) % 2 == 0
out = {}
for name, sel in [('all', P), ('dev', [p for p in P if dev(p['page'])]), ('test', [p for p in P if not dev(p['page'])])]:
    r = {}
    for gi, v in enumerate(['old', 'new']):
        base = [h for p in sel for h in p['base'][gi]]
        dels = [d[v] for p in sel for d in p['del']]
        c = Counter(dels); n = len(dels)
        r[v] = {'pages': len(sel), 'base_hints': len(base), 'base_certain': sum(h['certain'] for h in base),
                'base_pages_with_hint': sum(1 for p in sel if p['base'][gi]),
                'deleted_stars': n, 'exact': c['exact'], 'range': c['range'], 'miss': c['miss'],
                'exact_rate': round(c['exact'] / n, 4), 'found_rate': round((c['exact'] + c['range']) / n, 4),
                'mean_hints_after_delete': round(sum(d[v + 'N'] for p in sel for d in p['del']) / n, 3)}
    trans = Counter((d['old'], d['new']) for p in sel for d in p['del'])
    r['transitions'] = {f'{a}->{b}': v for (a, b), v in sorted(trans.items())}
    out[name] = r
    print(name, json.dumps(r, ensure_ascii=False))
json.dump(out, open('results/hints_summary.json', 'w'), ensure_ascii=False, indent=1)
# baseline hints listing (new) for review
for gi, v in enumerate(['old', 'new']):
    lst = [(p['page'], h['scan']['band'], h['scan']['col'], h['scan']['row'], h['certain'], h['count']) for p in P for h in p['base'][gi]]
    print(v, 'baseline hints pages', Counter(x[0] for x in lst).most_common(30))
