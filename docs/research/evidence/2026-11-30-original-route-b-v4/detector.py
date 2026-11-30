"""Original-image adaptation using existing site detectors; no page IDs or gold input."""
import sys,copy
import numpy as np
import cv2
from PIL import Image
sys.path.insert(0,'/tmp/orig-routeb-v3-20261130')
import pipeline as backend
from refine import image_at_detection_scale,structure,supplemental_large
scan=backend.v2.e.ocr_scan

def small_evidence(im,g):
 features=[]
 for bi,(l,t,r,b) in enumerate(g['bands']):
  gray=np.asarray(im.crop((round(l),round(t),round(r),round(b))).convert('L').resize((120,1560),Image.Resampling.BICUBIC));box=[0,0,120,1560];pr=scan.protected_rows(gray,[box])[0]
  bg=cv2.GaussianBlur(gray.astype(np.float32),(0,0),15);ink=((gray<140)&(gray<bg-25)).astype(np.uint8)
  rules=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((143,1),np.uint8));rules=cv2.dilate(rules,np.ones((3,3),np.uint8));ink[rules>0]=0
  # Match site glyph scale; reject thin rule fragments using its stroke evidence.
  per=[[],[]];stats=[]
  for row in range(24):
   cells=[]
   for col in range(2):
    cell=ink[round((row+.12)*65):round((row+.88)*65),col*60+7:col*60+53]
    mid=ink[round((row+.12)*65):round((row+.88)*65),55:65].mean()
    evidence=bool(row not in pr['large'] and row not in pr['centered'] and cell.mean()>.055 and mid<cell.mean()*.45 and scan._has_ink_stroke(cell))
    per[col].append(evidence);cells.append((round(float(cell.mean()),3),round(float(mid),3),evidence))
   stats.append(cells)
  def longest(xs):
   best=run=0
   for x in xs:run=run+1 if x else 0;best=max(best,run)
   return best
  features.append({'band':bi,'small_cells':sum(map(sum,per)),'runs':list(map(longest,per)),'large':pr['large'],'centered':pr['centered'],'rows':stats})
 return features

def norm_band(im,box):
 l,t,r,b=box
 return np.asarray(im.crop((round(l),round(t),round(r),round(b))).convert('L').resize((120,1560),Image.Resampling.BICUBIC))

def active_bands(im,g):
 out=[]
 for i,b in enumerate(g['bands']):
  a=norm_band(im,b);bg=cv2.GaussianBlur(a.astype(np.float32),(0,0),15);ink=((a<140)&(a<bg-25)).astype(np.uint8)
  rules=cv2.morphologyEx(ink,cv2.MORPH_OPEN,np.ones((143,1),np.uint8));ink[cv2.dilate(rules,np.ones((3,3),np.uint8))>0]=0
  if ink.mean()>.018:out.append(i)
 return out

def refine(im,grid):
 g=copy.deepcopy(grid);active=active_bands(im,g);sparse=len(active)<=3;changes=[]
 fs=small_evidence(im,g)
 if sparse:
  for i in active:
   origin=fs[i];score=origin['small_cells']+2*max(origin['runs']);l,t,r,b=g['bands'][i];cw=(r-l)/2;options=[]
   for shift in [-.3,-.2,-.1,.1,.2,.3]:
    box=[l+shift*cw,t,r+shift*cw,b]
    if box[0]<0 or box[2]>im.width:continue
    f=small_evidence(im,{'bands':[box]})[0];sc=f['small_cells']+2*max(f['runs'])
    if f['small_cells']>=max(8,origin['small_cells']+5) and max(f['runs'])>=3 and sc>=max(12,score*1.5):options.append((sc,shift,box,f))
   if options:
    best=max(x[0] for x in options);sc,shift,box,f=min((x for x in options if x[0]>=best-2),key=lambda x:abs(x[1]));g['bands'][i]=box;fs[i]={**f,'band':i};changes.append({'band':i,'shift_cells':shift,'before_small_cells':origin['small_cells'],'after_small_cells':f['small_cells']})
  # Shifted bands must be redetected; old row labels no longer refer to same pixels.
  if changes:
   pr=scan.protected_rows(np.asarray(im.convert('L')),g['bands']);g['large_rows']=[x['large'] for x in pr];g['centered_rows']=[x['centered'] for x in pr]
   a,bs,_=image_at_detection_scale(im,g);g['large_rows'],_=supplemental_large(a,bs,g['large_rows'])
  # Only add whole, nonoverlapping two-row spans supported by the existing site detector.
  for i in active:
   native=set(g['large_rows'][i]);candidate=set(fs[i]['large']);extra=candidate-native
   for start in sorted(extra):
    if start+1 in extra and not native&{start,start+1}:native.update([start,start+1]);extra-={start,start+1}
   g['large_rows'][i]=sorted(native)
  prot=[{'large':g['large_rows'][i],'centered':g['centered_rows'][i]} for i in range(8)]
  native=scan.detect_blank_cells(np.asarray(im.convert('L')),g['bands'],prot);blank={(x['band'],x['col'],x['row']) for x in native}
  # Existing site blank detector sees rules at its usual slot aspect.
  for i,b in enumerate(g['bands']):
   for x in scan.detect_blank_cells(norm_band(im,b),[[0,0,120,1560]],[prot[i]]):blank.add((i,x['col'],x['row']))
  # Empty bands with only isolated flecks/rule remnants are not OCR crops.
  # Preserve two-cell fragments and any existing large/centred evidence.
  for i,f in enumerate(fs):
   if i not in active and f['small_cells']<=1 and not f['large'] and not f['centered']:
    protected=set(g['large_rows'][i])|set(g['centered_rows'][i])
    blank.update((i,c,r) for c in range(2) for r in range(24) if r not in protected)
  g['blank_cells']=[{'band':i,'col':c,'row':r} for i,c,r in sorted(blank)]
 a,bs,_=image_at_detection_scale(im,g);st=structure(a,bs)
 total=sum(f['small_cells'] for f in fs);run=max(max(f['runs']) for f in fs)
 reason=None
 if len(st['conflicting_boundaries'])>=2:reason='internal boundaries cross sustained ink with displaced clear valleys'
 elif total<6 or run<2:reason='no coherent small-text sequence after excluding large glyphs and page rules'
 return g,{'active_bands':active,'sparse':sparse,'shifts':changes,'small_cells':total,'longest_small_run':run,'features':fs,'internal_check':st,'reject_reason':reason}
