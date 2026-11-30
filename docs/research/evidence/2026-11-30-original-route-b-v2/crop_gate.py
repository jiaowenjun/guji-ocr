"""Reject fully masked or non-glyph-sized small-text crops before recognition.
Large glyph crops are never rejected here. Records every rejection for inspection.
"""
import cv2,numpy as np
from PIL import Image,ImageDraw

def inputs(row,segments,chunk_rows=6):
 g=row['grid'];rgb=Image.open(row['source_image']).convert('RGB');gray=np.asarray(rgb.convert('L'));s=rgb.width/1130
 background=cv2.GaussianBlur(gray.astype(np.float32),(0,0),15*s)
 ink=((gray<background-30)&(gray<160)).astype(np.uint8)*255;# Remove continuous rules globally before blank masks can break them into letter-like fragments.
 ch=np.median([(b[3]-b[1])/24 for b in g['bands']]);cw=np.median([(b[2]-b[0])/2 for b in g['bands']])
 vertical=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((max(3,round(ch*2.2)),1),np.uint8))
 horizontal=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((1,max(3,round(cw*2.5))),np.uint8))
 rules=cv2.dilate(vertical|horizontal,np.ones((3,3),np.uint8));ink[rules>0]=0
 inkim=Image.fromarray(ink)
 segs=segments(g['bands'],g['blank_cells'],g['large_rows']);crops=[];owners=[];skipped=[]
 for si,(bi,kind,rect,masks,n) in enumerate(segs):
  x1,y1,x2,y2=rect;coords=(int(np.floor(x1)),int(np.floor(y1)),int(np.ceil(x2)),int(np.ceil(y2)))
  box=rgb.crop(coords);ib=inkim.crop(coords);dr=ImageDraw.Draw(box);di=ImageDraw.Draw(ib)
  for m in masks:
   xy=[m[0]-x1,m[1]-y1,m[2]-x1,m[3]-y1];dr.rectangle(xy,fill='white');di.rectangle(xy,fill=0)
  ch=(y2-y1)/n;cw=x2-x1
  for c0 in range(0,n,chunk_rows):
   count=min(chunk_rows,n-c0);ya=round(c0*box.height/n);yb=min(box.height,round((c0+count)*box.height/n));piece=box.crop((0,ya,box.width,yb))
   if min(piece.size)<8:continue
   reason=None;largest=0
   if kind!='large':
    ylo=y1+c0*ch;yhi=y1+(c0+count)*ch
    masked=sum(max(0,min(m[3],yhi)-max(m[1],ylo)) for m in masks)
    if masked>=(yhi-ylo)*.999:reason='all cells detected blank'
    else:
     binary=np.asarray(ib.crop((0,ya,box.width,yb)));_,_,stats,_=cv2.connectedComponentsWithStats(binary,8)
     valid=[]
     for x,y,w,h,area in stats[1:]:
      if h>ch*1.5 and w<cw*.13:continue
      if w>cw*.85 and h<ch*.12 and (y<ch*.15 or y+h>binary.shape[0]-ch*.15):continue
      largest=max(largest,int(area))
      if area>=cw*ch*.012 and (w>=cw*.3 or h>=ch*.35):valid.append(area)
     if not valid:reason='no glyph-sized ink after rule removal'
   if reason:
    skipped.append({'band':bi,'kind':kind,'bbox':[x1,y1+c0*ch,x2,y1+(c0+count)*ch],'reason':reason,'largest_component_area':largest});continue
   crops.append(np.asarray(piece)[:,:,::-1].copy());owners.append(si)
 return rgb,segs,crops,owners,skipped
