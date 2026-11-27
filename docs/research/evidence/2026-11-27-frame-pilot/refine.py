import json,copy
from pathlib import Path
import numpy as np
from PIL import Image
base=Path(json.load(open('kangxi-gold/manifest.json'))['images_dir'])
r=json.load(open('var/frame-pilot/proposals.json'))
def runs(v):
 d=np.diff(np.r_[False,v,False].astype(int));return list(zip(np.where(d==1)[0],np.where(d==-1)[0]))
for row in r['pages']:
 if not row['body_quad']:continue
 g=np.array(Image.open(base/row['image']).convert('L'));h,w=g.shape
 old=copy.deepcopy(row['body_quad']);q=row['body_quad'];left=row['spine_side']=='left'
 # Independent visual review identified curved separator fits on these pages.
 if row['page']==1137:q[1][0],q[2][0]=1063.5,1059.0
 if row['page']==1138:q[0][0],q[3][0]=59.5,69.0
 for j,(x,y) in enumerate(q):
  top=j<2;outer=j in ([1,2] if left else [0,3])
  if not outer and row['page'] not in [1137,1138]:x+=1 if left else -1
  # Sample the selected thick stroke locally, avoiding the vertical corner junction.
  candidates=[]
  offsets=range(-28,-8) if outer and left else range(8,28) if outer else range(-12,13)
  for dx in offsets:
   xx=int(round(x+dx));lo=max(0,int(y)-18);hi=min(h,int(y)+19)
   rs=[(a,b) for a,b in runs(g[lo:hi,xx]<110) if b-a>=4]
   values=[lo+b-.5 if top else lo+a-.5 for a,b in rs]
   if values:candidates.append(min(values,key=lambda v:abs(v-y)))
  if candidates:y=float(np.median(candidates))
  if outer:
   candidates=[]
   for dy in (range(12,35) if top else range(-35,-12)):
    yy=int(round(y+dy));lo=max(0,int(x)-15);hi=min(w,int(x)+16)
    rs=[(a,b) for a,b in runs(g[yy,lo:hi]<110) if b-a>=4]
    vals=[lo+a-.5 if left else lo+b-.5 for a,b in rs]
    if vals:candidates.append(min(vals,key=lambda v:abs(v-x)))
   if candidates:x=float(np.median(candidates))
  q[j]=[round(x,2),round(y,2)]
 row['initial_quad']=old
 row['review_adjustment_px']=(np.array(q)-np.array(old)).round(2).tolist()
 row['review_status']='refined_pending_second_visual_review'
 if row['page']==1137:row['review_note']='Separator is curved: global straight-line proposal missed upper endpoint. Visually corrected endpoints; intermediate deviations about 6 px remain outside four-corner representation.'
 elif row['page']==1138:row['review_note']='Separator proposal was spuriously vertical; visually corrected upper/lower endpoints using enlarged raw strips.'
 else:row['review_note']='Whole page, four enlarged corners and two separator samples checked; coarse stroke inner edges locally refined, separator shifted to body side.'
Path('var/frame-pilot/proposals.json').write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n')
print('refined',len(r['pages']))
