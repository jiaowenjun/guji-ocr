"""Simulated replenishment, step 1: compose candidate glyphs for the C/D targets with the repo's IDS composer.
Writes one package per target (recipe/result/svg/preview font) under RUN/pkgs/<key>. Never touches production fonts."""
import sys, json, os, shutil
from pathlib import Path
REPO = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(REPO/'tools/fonts'))
import ids_font_compose as C

EVID = Path(sys.argv[1]); RUN = Path(sys.argv[2]); OVERRIDES = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
R = json.load(open(EVID/'tokens.json'))
# one entry per distinct target char: category C or D
targets = []
for r in R:
    if r['category'] not in ('C', 'D'): continue
    key = f"p{r['page']}-{r['occurrence']}" if r['category'] == 'C' else None
    if r['category'] == 'D':
        first = next(x for x in R if x['category'] == 'D' and x['pua_slot'] == r['pua_slot'])
        key = f"p{first['page']}-{first['occurrence']}"
    if any(t['key'] == key for t in targets): continue
    code = r['codepoint'] if r['category'] == 'C' else r['pua_slot']
    targets.append(dict(key=key, page=r['page'], occurrence=r['occurrence'], cat=r['category'], ids=r['ids_print'], code=code,
                        token=r['token'], note=r['note']))
comp = C.Composer()
out = []
for t in targets:
    req = {'ids': t['ids'], 'use_recipe': False}
    req.update(OVERRIDES.get(t['key'], {}))
    pkg = RUN/'pkgs'/t['key']
    try:
        if pkg.exists(): shutil.rmtree(pkg)
        res = comp.compose(req)
        C.write_package(res, pkg)
        parts = [(p['source_char'], p['source_font'].replace('guji-', '').replace('.ttf', ''), p['role'], p.get('catalog_id', 'whole'),
                  [round(v, 3) for v in p['transform']]) for p in res['recipe']['components']]
        out.append(dict(t, request=req, mode=res['mode'], warnings=res['warnings'], bounds=res['bounds'], parts=parts,
                        contours=res['checks']['contours'], points=res['checks']['points']))
        print('ok ', t['key'], t['ids'], t['code'], 'warn=', len(res['warnings']))
    except Exception as e:
        out.append(dict(t, request=req, error=str(e)))
        print('ERR', t['key'], t['ids'], t['code'], '->', e)
# enclosing structures have no composer layout: use the dedicated analog-based builder
import subprocess
for t in out:
    if 'error' in t and t['ids'][0] in '⿸⿹⿺' and t['key'] == 'p1978-0':
        pkg = RUN/'pkgs'/t['key']
        r = subprocess.run([sys.executable, str(Path(__file__).resolve().parent/'sim_compose_1978.py'), str(pkg)], capture_output=True, text=True)
        if r.returncode != 0: print('custom ERR', r.stderr[-300:]); continue
        res = json.load(open(pkg/'result.json'))
        t.pop('error'); t.update(mode=res['mode'], warnings=res['warnings'], bounds=res['bounds'], custom='sim_compose_1978',
                                 parts=[(p['source_char'], p['source_font'].replace('guji-', '').replace('.ttf', ''), p['role'], p['contours'] if p['contours'] != 'all' else 'whole', [round(v, 3) for v in p['transform']]) for p in res['recipe']['components']])
        print('ok ', t['key'], t['ids'], t['code'], '(custom: analog 𢧔)')
json.dump(out, open(RUN/'compose.json', 'w'), ensure_ascii=False, indent=1)
print(len(out), 'targets,', sum(1 for o in out if 'error' in o), 'errors')
