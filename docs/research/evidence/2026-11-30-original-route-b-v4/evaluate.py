"""Proofread-only isolated v4 evaluation, frozen inputs, no production writes."""
from pathlib import Path
from detector import *
v3=backend
import json,time,argparse
O=Path('/tmp/orig-routeb-v4-20261130');V=Path('/tmp/orig-routeb-v3-20261130');V2=Path('/tmp/orig-routeb-v2-20261130')
S=json.loads((O/'selection.json').read_text());G={x['page']:x for x in json.loads((O/'gold_layout.json').read_text())};ELIG=set(json.loads((O/'eligible.json').read_text()));v3.GOLD=G;v3.v2.GOLD=G
for d in ['grids','reads','rings','v3-controls/grids','v3-controls/baseline-v2/v2-grids','v3-controls/baseline-v2/baselines','overlays']:(O/d).mkdir(parents=True,exist_ok=True)
def read(f):return json.loads(f.read_text()) if f.exists() else None
def checked(n):
 if n not in ELIG or n not in G:raise ValueError('Only selected first/final pages allowed')
def baseline(n):
 checked(n);old=read(V/'grids'/f'{n:04d}.json')
 if old:return old
 hold=v3.O;v3.O=O/'v3-controls'
 try:return v3.grid(n)
 finally:v3.O=hold

def grid(n):
 checked(n);d=O/'grids'/f'{n:04d}.json'
 if d.exists():return read(d)
 row=baseline(n);g=row.get('grid') or row.get('diagnostic_grid')
 if not g:r={**row,'arm':'v4','inherited_v2_rejection':True}
 else:
  im=Image.open(row['source_image']);new,ev=refine(im,g);r={k:v for k,v in row.items() if k not in ['grid','diagnostic_grid','error','geometry_eval']};r.update(arm='v4',accepted=not ev['reject_reason'],adaptation=ev)
  if r['accepted']:r.update(grid=new,geometry_eval=v3.v2.e.geometry_eval(new,G[n]),grid_identical_to_v3=(new==row.get('grid')))
  else:r.update(error=ev['reject_reason'],diagnostic_grid=new)
 d.write_text(json.dumps(r,ensure_ascii=False,indent=2));return r

def site(n):
 checked(n);old=read(V/'baseline-v2/baselines'/f'{n:04d}-site.json') or read(V2/'baselines'/f'{n:04d}-site.json')
 if old:return old
 hold=v3.O;v3.O=O/'v3-controls'
 try:return v3.base(n,'site')
 finally:v3.O=hold

def recognize(row,rec):
 n=row['page'];checked(n);arm=row['arm'];d=O/'reads'/f'{n:04d}-{arm}.json'
 if d.exists():return read(d)
 if row.get('error'):return row
 previous=read(V/'reads'/f"{n:04d}-{'v3' if arm=='v4' else arm}.json")
 if previous and (arm in ['site','v3'] or row.get('grid_identical_to_v3')):
  out={k:v for k,v in previous.items() if k not in ['grid','gold','cer','gold_chars','edit_distance','layout_error']};out.update(arm=arm,reused_prediction=True)
 else:
  rgb,segs,crops,owners,skipped=v3.v2.gated_inputs(row,v3.v2.e.segments);start=time.perf_counter();pred=rec(crops) if crops else [];text=v3.v2.e.flat(''.join(t for t,_ in pred));out={k:v for k,v in row.items() if k not in ['grid','adaptation','structure']};out.update(prediction=text,n_chunks=len(crops),skipped_chunks=skipped,recognition_seconds=time.perf_counter()-start,mean_confidence=float(np.mean([c for _,c in pred])) if pred else 0)
 gold=v3.v2.e.flat(G[n]['text']);ed=v3.v2.e.lev(gold,out['prediction']);out.update(gold=gold,gold_chars=len(gold),edit_distance=ed,cer=ed/len(gold) if gold else None,source_sha256=G[n].get('source_sha256'))
 d.write_text(json.dumps(out,ensure_ascii=False,indent=2));return out

def rings(row):
 n=row['page'];checked(n);dest=O/'rings'/f'{n:04d}.json'
 if dest.exists():return read(dest)
 if not row.get('accepted'):return {'page':n,'rejected':True}
 hold=v3.O;v3.O=O
 try:return v3.rings(row)
 finally:v3.O=hold

def main():
 p=argparse.ArgumentParser();p.add_argument('--groups',nargs='+',default=['development']);p.add_argument('--pages',nargs='+',type=int);p.add_argument('--ocr',action='store_true');p.add_argument('--rings',action='store_true');a=p.parse_args();ids=a.pages or sum([S[k] for k in a.groups],[]);rec=None
 if a.ocr:
  from ultralytics.solutions.ocr import TextRecognizer
  rec=TextRecognizer('/Users/jwj/workspace/guji-ocr/var/scratch/PP-OCRv6_medium_rec.onnx',None);rec([np.full((100,50,3),255,np.uint8)])
 for n in ids:
  r=grid(n);print(json.dumps({'page':n,'accepted':r['accepted'],'error':r.get('error'),'shifts':r.get('adaptation',{}).get('shifts')},ensure_ascii=False),flush=True)
  if rec:
   for rr in [r,baseline(n),site(n)]:
    x=recognize(rr,rec);print(json.dumps({'page':n,'arm':rr['arm'],'cer':x.get('cer'),'error':x.get('error')},ensure_ascii=False),flush=True)
  if a.rings:
   x=rings(r);print(json.dumps({k:v for k,v in x.items() if k!='rings'},ensure_ascii=False),flush=True)
if __name__=='__main__':main()
