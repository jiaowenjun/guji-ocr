"""Read-only analysis of the frozen experiment; no detector parameters are changed."""
import json, statistics
from pathlib import Path

O = Path('/tmp/orig-routeb-v2-20261130')
OLD = Path('/tmp/orig-routeb-20261130-eval')
SEL = json.loads((O / 'selection.json').read_text())

def read(path):
    return json.loads(path.read_text()) if path.exists() else {}

def lev(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        nxt = [i]
        for j, y in enumerate(b, 1):
            nxt.append(min(nxt[-1] + 1, row[j] + 1, row[j-1] + (x != y)))
        row = nxt
    return row[-1]

def metrics(rows):
    if not rows:
        return {'n': 0}
    n = sum(r['gold_chars'] for r in rows)
    errors = sum(r['edit_distance'] for r in rows)
    return {'n': len(rows), 'gold_chars': n, 'errors': errors,
            'pooled_cer': errors / n, 'mean_cer': statistics.mean(r['cer'] for r in rows),
            'median_cer': statistics.median(r['cer'] for r in rows)}

def collect(group, pages):
    rows = []
    for p in pages:
        grid = read(O / 'v2-grids' / f'{p:04d}.json')
        orig = read(O / 'v2-reads' / f'{p:04d}-v2.json')
        site = read(O / 'v2-reads' / f'{p:04d}-site.json')
        if not site:
            candidate = read(O / 'baselines' / f'{p:04d}-site.json')
            if 'error' in candidate:
                site = candidate
        old = read(OLD / f'batch-{p:04d}.json')
        rows.append({'page': p, 'grid': grid, 'v2': orig, 'site': site,
                     'v1': old.get('route_b', {}), 'site_prior': old.get('site', {})})
    paired = [r for r in rows if all('cer' in r[a] and not r[a].get('layout_error') for a in ['v2','site'])]
    oldpaired = [r for r in rows if all('cer' in r[a] and not r[a].get('layout_error') for a in ['v2','v1','site_prior'])]
    result = {'sample_n': len(pages), 'grids_done': sum(bool(r['grid']) for r in rows),
              'accepted_n': sum(bool(r['grid'].get('accepted')) for r in rows),
              'rejected': [{'page':r['page'], 'reason':r['grid'].get('error')} for r in rows if r['grid'].get('accepted') is False],
              'repairs': [{'page':r['page'],'axes':r['grid']['repair_axes'],'before_delta_cells':r['grid'].get('baseline_delta_cells')}
                          for r in rows if r['grid'].get('repair_axes')],
              'ocr_done': {a:sum('prediction' in r[a] for r in rows) for a in ['v2','site']},
              'excluded_layout': [{'page':r['page'],'reason':r['v2'].get('layout_error') or r['site'].get('layout_error')}
                                  for r in rows if r['v2'].get('layout_error') or r['site'].get('layout_error')],
              'paired_metrics': {a:metrics([r[a] for r in paired]) for a in ['site','v2']},
              'prior_common_subset': {a:metrics([r[a] for r in oldpaired]) for a in ['site_prior','v1','v2']},
              'worse_than_site_2pp': [{'page':r['page'],'site':r['site']['cer'],'v2':r['v2']['cer']}
                                     for r in paired if r['v2']['cer'] > r['site']['cer'] + .02],
              'within_site_2pp': sum(r['v2']['cer'] <= r['site']['cer'] + .02 for r in paired)}
    result['per_page'] = []
    for r in rows:
        x = {'page':r['page'], 'accepted':r['grid'].get('accepted'), 'repair_axes':r['grid'].get('repair_axes')}
        x['error'] = r['grid'].get('error')
        for a in ['site','v2','v1','site_prior']:
            x[a] = {k:r[a][k] for k in ['cer','edit_distance','gold_chars','layout_error','n_chunks','recognition_seconds','error'] if k in r[a]}
        x['crop_skips'] = {a:{reason:sum(c['reason']==reason for c in r[a].get('skipped_chunks',[]))
                             for reason in ['all cells detected blank','no glyph-sized ink after rule removal']} for a in ['site','v2']}
        if group == 'later_volumes' and all('prediction' in r[a] for a in ['site','v2']):
            a,b = r['site']['prediction'],r['v2']['prediction']; d = lev(a,b)
            x['disagreement'] = {'edit_distance':d,'site_chars':len(a),'v2_chars':len(b),
                                  'denominator':max(len(a),len(b),1),
                                  'normalized_edit_disagreement':d/max(len(a),len(b),1)}
        result['per_page'].append(x)
    ds = [x['disagreement'] for x in result['per_page'] if 'disagreement' in x]
    if ds:
        result['disagreement'] = {'n':len(ds),'pooled':sum(d['edit_distance'] for d in ds)/sum(d['denominator'] for d in ds),
                                  'median':statistics.median(d['normalized_edit_disagreement'] for d in ds),
                                  'max':max(d['normalized_edit_disagreement'] for d in ds)}
    return result

def main():
    results = {g:collect(g,ids) for g,ids in SEL.items()}
    results['new_gold_all'] = collect('new_gold_all', SEL['new_gold_dense'] + SEL['new_gold_sparse'])
    (O/'summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print(json.dumps({g:{k:v for k,v in r.items() if k not in ['per_page']} for g,r in results.items()},ensure_ascii=False,indent=2))

if __name__ == '__main__':
    main()
