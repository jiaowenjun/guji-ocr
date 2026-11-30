from pathlib import Path
import sys,json,time,copy,hashlib,argparse
import numpy as np
from PIL import Image,ImageDraw
O=Path('/tmp/orig-routeb-v2-20261130');OLD=Path('/tmp/orig-routeb-20261130-eval');R=Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0,str(OLD));import evaluate as e
from frame_v2 import find_frame,Reject
from crop_gate import inputs as gated_inputs
import body_frame
GOLD={r['page']:r for r in json.load(open(O/'gold_layout.json'))};SEL=json.load(open(O/'selection.json'))
for d in ['v2-grids','v2-reads','overlays','baselines']:(O/d).mkdir(exist_ok=True)
# Existing source snapshots are loaded by evaluate; no detector source mutation or production cache.
def baseline(page,arm):
 dest=O/'baselines'/f'{page:04d}-{arm}.json'
 old=OLD/'grids'/f'{page:04d}-{arm}.json'
 if dest.exists():return json.loads(dest.read_text())
 if old.exists():r=json.loads(old.read_text())
 else:
  # Direct independent site/native call, local experiment output only.
  orig=e.O;gold=e.GOLD
  try:
   e.O=O/'baselines-work';e.O.mkdir(exist_ok=True)
   for sub in ['grids','normalized']:(e.O/sub).mkdir(exist_ok=True)
   e.GOLD={**gold,**GOLD,page:GOLD.get(page,{'layout_error':'no human text gold for this page'})}
   r=e.grid_for(page,arm)
  finally:e.O=orig;e.GOLD=gold
 dest.write_text(json.dumps(r,ensure_ascii=False,indent=2));return r

def base_original(page):
 r=baseline(page,'scaled4')
 return baseline(page,'norm') if 'error' in r else r

def expected_edges(quad,x):
 q=np.array(quad);t=q[0,1]+(q[1,1]-q[0,1])*(x-q[0,0])/(q[1,0]-q[0,0]);b=q[3,1]+(q[2,1]-q[3,1])*(x-q[3,0])/(q[2,0]-q[3,0]);return t,b

def measure_delta(g,quad):
 bands=g['bands'];q=np.array(quad);cw=np.mean(q[[1,2],0]-q[[0,3],0])/16;ch=np.mean(q[[3,2],1]-q[[0,1],1])/24
 dx=max(abs(bands[-1][0]-np.mean(q[[0,3],0])),abs(bands[0][2]-np.mean(q[[1,2],0])))/cw
 dy=max(max(abs(b[1]-expected_edges(quad,(b[0]+b[2])/2)[0]),abs(b[3]-expected_edges(quad,(b[0]+b[2])/2)[1])) for b in bands)/ch
 return float(dx),float(dy)

def v2(page):
 dest=O/'v2-grids'/f'{page:04d}.json'
 if dest.exists():return json.loads(dest.read_text())
 p=e.site_to_original(page,e.SPREADS);rgb=Image.open(p).convert('RGB');w,h=rgb.size;nh=round(h*1130/w);sx=w/1130;sy=h/nh
 gray=np.asarray(rgb.convert('L'));normalized=np.asarray(rgb.resize((1130,nh),Image.Resampling.BICUBIC).convert('L'));start=time.perf_counter()
 row={'page':page,'arm':'v2','source_image':str(p),'source_size':[w,h],'normalization':[1,1]}
 try:
  original=base_original(page)
  hint=None
  if 'error' not in original:
   bb=original['grid']['bands'];hint=[bb[-1][0]/sx,float(np.mean([b[1] for b in bb]))/sy,bb[0][2]/sx,float(np.mean([b[3] for b in bb]))/sy]
  frame=find_frame(normalized,hint);quad=[[x*sx,y*sy] for x,y in frame['quad']];frame['quad']=quad;row['frame_evidence']=frame
  row['previous_error']=original.get('error');row['previous_arm']=original['arm']
  if 'error' in original:dx=dy=float('inf')
  else:dx,dy=measure_delta(original['grid'],quad)
  repair_x=dx>.55;repair_y=dy>.55
  q=np.array(quad);xlo=max(0,round(q[[0,3],0].mean()));xhi=min(w,round(q[[1,2],0].mean()));ylo=max(0,round(q[:2,1].mean()+h*.07));yhi=min(h,round(q[2:,1].mean()-h*.07))
  crop=gray[ylo:yhi,xlo:xhi];col_ink=(crop<140).mean(axis=0) if crop.size else np.array([])
  ink_coverage=float((np.convolve(col_ink,np.ones(max(3,round(w/1130*11)))/max(3,round(w/1130*11)),mode='same')>.05).mean()) if len(col_ink) else 0
  row['ink_coverage']=ink_coverage
  if 'error' not in original and repair_x and ink_coverage>.5:raise Reject('dense-page horizontal disagreement exceeds half a small column')
  row['baseline_delta_cells']=[dx if np.isfinite(dx) else None,dy if np.isfinite(dy) else None];row['repair_axes']=('x' if repair_x else '')+('y' if repair_y else '')
  if repair_x or repair_y:
   e.restore();s=w/1130;e.SEG.PITCH_RANGE=tuple(v*s for v in e.BASE[0]);e.SEG.SMOOTH_K=round(e.BASE[1]*s);e.SEG.SNAP_TOL=e.BASE[2]*s
   bf=body_frame.BodyFrame(quad,'experimental-original-rules','inner-rule',diagnostics={k:v for k,v in frame.items() if k!='quad'})
   try:g=e.scan_grid.scan_grid({'page':page},image=p,cache=None,frame_result=bf)
   finally:e.restore()
   if 'error' not in original:
    for i,b in enumerate(g['bands']):
     for j in ([0,2] if not repair_x else []):b[j]=original['grid']['bands'][i][j]
     for j in ([1,3] if not repair_y else []):b[j]=original['grid']['bands'][i][j]
   prot=e.ocr_scan.protected_rows(gray,g['bands']);g['large_rows']=[r['large'] for r in prot];g['centered_rows']=[r['centered'] for r in prot];g['blank_cells']=e.ocr_scan.detect_blank_cells(gray,g['bands'],prot)
  else:g=copy.deepcopy(original['grid'])
  final_dx,final_dy=measure_delta(g,quad)
  if final_dx>.65 or final_dy>.65:raise Reject(f'grid does not cover independently measured frame ({final_dx:.2f}, {final_dy:.2f} cells)')
  if len(g['bands'])!=8:raise Reject('not an eight-band body')
  row.update(grid=g,accepted=True,geometry_eval=e.geometry_eval(g,GOLD[page]) if page in GOLD else None,final_delta_cells=[final_dx,final_dy])
 except (Reject,body_frame.FrameUnavailable,ValueError) as ex:row.update(accepted=False,error=str(ex))
 row['scan_seconds']=time.perf_counter()-start;dest.write_text(json.dumps(row,ensure_ascii=False,indent=2));return row

def recognize(row,rec):
 if 'error' in row:return {k:v for k,v in row.items() if k!='grid'}
 dest=O/'v2-reads'/f"{row['page']:04d}-{row['arm']}.json"
 if dest.exists():return json.loads(dest.read_text())
 rgb,segs,crops,owners,skipped=gated_inputs(row,e.segments);start=time.perf_counter();pred=rec(crops) if crops else [];text=e.flat(''.join(t for t,_ in pred));r={k:v for k,v in row.items() if k!='grid'};r.update(prediction=text,recognition_seconds=time.perf_counter()-start,n_chunks=len(crops),skipped_chunks=skipped,mean_confidence=float(np.mean([c for _,c in pred])) if pred else 0)
 if row['page'] in GOLD:
  gold=e.flat(GOLD[row['page']]['text']);ed=e.lev(gold,text);r.update(gold=gold,edit_distance=ed,gold_chars=len(gold),cer=ed/max(1,len(gold)),layout_error=GOLD[row['page']].get('layout_error'))
 dest.write_text(json.dumps(r,ensure_ascii=False,indent=2))
 old=e.O;e.O=O
 try:e.overlay(row,rgb,segs)
 finally:e.O=old
 return r

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--groups',nargs='+',default=['development']);ap.add_argument('--pages',nargs='+',type=int);ap.add_argument('--ocr',action='store_true');ap.add_argument('--site',action='store_true');a=ap.parse_args();ps=a.pages or sum([SEL[g] for g in a.groups],[]);rec=None
 if a.ocr:
  from ultralytics.solutions.ocr import TextRecognizer
  rec=TextRecognizer(str(R/'var/scratch/PP-OCRv6_medium_rec.onnx'),None);rec([np.full((200,40,3),255,np.uint8)])
 for p in ps:
  r=v2(p)
  if rec:r=recognize(r,rec)
  print(json.dumps({k:v for k,v in r.items() if k in ['page','arm','error','accepted','repair_axes','baseline_delta_cells','cer','geometry_eval','scan_seconds']},ensure_ascii=False),flush=True)
  if a.site and rec:
   b=recognize(baseline(p,'site'),rec);print(json.dumps({'page':p,'arm':'site','cer':b.get('cer'),'error':b.get('error')},ensure_ascii=False),flush=True)
if __name__=='__main__':main()
