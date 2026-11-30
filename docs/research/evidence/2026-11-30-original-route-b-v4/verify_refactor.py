from pathlib import Path
import json,sys,hashlib,time
P=Path('/tmp/orig-routeb-v4-20261130');sys.path.insert(0,str(P));from detector import refine
from PIL import Image
S=json.loads((P/'selection.json').read_text());V=Path('/tmp/orig-routeb-v3-20261130');out=[]
for n in sum(S.values(),[]):
 final=json.loads((P/'grids'/f'{n:04d}.json').read_text());src=V/'grids'/f'{n:04d}.json'
 if not src.exists():src=P/'v3-controls/grids'/f'{n:04d}.json'
 baseline=json.loads(src.read_text());g=baseline.get('grid') or baseline.get('diagnostic_grid')
 if not g:out.append({'page':n,'same':True,'reason':'inherited no-grid outcome; no adaptation called'});continue
 actual,ev=refine(Image.open(baseline['source_image']),g);expected=final.get('grid') or final.get('diagnostic_grid');same=(json.loads(json.dumps(actual))==expected and json.loads(json.dumps(ev))==final['adaptation']);out.append({'page':n,'same':same});print(n,same,flush=True)
(P/'refactor-verification.json').write_text(json.dumps({'pages':len(out),'all_equal':all(x['same'] for x in out),'per_page':out},indent=2))
assert all(x['same'] for x in out)
