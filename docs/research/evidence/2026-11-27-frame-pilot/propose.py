import json,hashlib
from pathlib import Path
import numpy as np
from PIL import Image
ROOT=Path.cwd()
m=json.loads((ROOT/'kangxi-gold/manifest.json').read_text());base=Path(m['images_dir'])
TRAIN=[312,373,383,419,427,443,445,567,578,673,674,715,716,725,726,807,808,1005,1006,1011,1137,1138,1170,1211]
VAL=[900,901,902,903,904,905]
TEST=[502,503,1040,1041,1042,1043]
LEFT={312,578,674,716,726,808,1006,1138,1170,900,902,904,502,1040,1042}
# Side is selected by visual page review, not inferred from parity in code.
def runs(v):
    d=np.diff(np.r_[False,v,False].astype(int));return list(zip(np.where(d==1)[0],np.where(d==-1)[0]))
def robust(a,b):
    a=np.array(a);b=np.array(b);use=np.ones(len(a),bool)
    for _ in range(6):
        slope,intercept=np.polyfit(a[use],b[use],1)
        r=b-(slope*a+intercept);mad=np.median(abs(r[use]-np.median(r[use])))
        use=abs(r)<max(2.5,3*1.4826*mad)
    return [float(slope),float(intercept)],float(np.quantile(abs(r[use]),.95))
def coarse(g,side):
    h,w=g.shape
    edges={};res={}
    for name,lo,hi,reverse in [('top',int(h*.04),int(h*.27),False),('bottom',int(h*.82),int(h*.97),True)]:
        xx=[];yy=[]
        for x in range(int(w*.18),int(w*.82),3):
            rs=[(a,b) for a,b in runs(g[lo:hi,x]<100) if b-a>=4]
            if not rs:continue
            a,b=rs[-1 if reverse else 0];xx.append(x);yy.append(lo+a-.5 if reverse else lo+b-.5)
        edges[name],res[name]=robust(xx,yy)
    yy=[];xx=[]
    lo,hi=(0,int(w*.18)) if side=='right' else (int(w*.78),w)
    for y in range(int(h*.28),int(h*.78),3):
        rs=[(a,b) for a,b in runs(g[y,lo:hi]<100) if b-a>=4]
        if not rs:continue
        a,b=rs[0 if side=='right' else -1];yy.append(y);xx.append(lo+b-.5 if side=='right' else lo+a-.5)
    edges['outer'],res['outer']=robust(yy,xx)
    return edges,res

def separator(g,side,edges):
    h,w=g.shape
    ys=np.arange(int(h*.18),int(h*.87),2)
    # Narrow line support with contrast to nearby paper; only proposals for review.
    xs0=np.arange(20,115) if side=='left' else np.arange(995,1090)
    scores=[]
    for a in np.linspace(-.025,.025,41):
        xs=np.rint(xs0[:,None]+a*(ys-h/2)).astype(int)
        fg=g[ys[None,:],xs]
        bg=(g[ys[None,:],np.clip(xs-7,0,w-1)].astype(float)+g[ys[None,:],np.clip(xs+7,0,w-1)].astype(float))/2
        contrast=np.clip(bg-fg,0,100)
        score=np.mean(contrast,axis=1)
        for i in np.argsort(score)[-5:]: scores.append((float(score[i]),float(a),float(xs0[i]-a*h/2)))
    scores.sort(reverse=True)
    return list(scores[0][1:]),scores[:4]

def intersect(hline,vline):
    # y=a*x+b; x=c*y+d
    a,b=hline;c,d=vline
    x=(c*b+d)/(1-c*a);return [round(x,2),round(a*x+b,2)]
out=[]
for split,ps in [('train',TRAIN+[390]),('val',VAL),('test',TEST)]:
    for p in ps:
        entry=next(e for e in m['pages'] if e['page']==p)
        path=base/entry['image'];im=Image.open(path).convert('RGB');g=np.array(im.convert('L'))
        row={'page':p,'split':split,'source_group':f'pages-{p//20*20:04d}-{p//20*20+19:04d}',
             'image':entry['image'],'image_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'width':im.width,'height':im.height,
             'boundary_policy':'coarse_inner_minus_spine_v1','review_status':'proposed','annotation_source':'independent_pixel_guides_pending_visual_review'}
        if p==390:
            row.update(target_status='not_applicable',page_type='decorative',body_quad=None,spine_side='none');out.append(row);continue
        side='left' if p in LEFT else 'right'
        edges,res=coarse(g,side);s,candidates=separator(g,side,edges);edges['separator']=s
        left=edges['separator'] if side=='left' else edges['outer'];right=edges['outer'] if side=='left' else edges['separator']
        q=[intersect(edges['top'],left),intersect(edges['top'],right),intersect(edges['bottom'],right),intersect(edges['bottom'],left)]
        row.update(target_status='complete',page_type='body',body_quad=q,spine_side=side,
                   guides=edges,guide_p95=res,separator_candidates=candidates,point_status=['inferred']*4)
        out.append(row)
Path('var/frame-pilot/proposals.json').write_text(json.dumps({'schema_version':1,'pages':out},ensure_ascii=False,indent=2)+'\n')
for r in out:print(r['page'],r['split'],r['spine_side'],r['body_quad'])
