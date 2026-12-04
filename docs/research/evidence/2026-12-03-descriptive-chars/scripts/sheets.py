import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import json, os, sys
sys.path.insert(0,WORK)
from final_pos import FINAL, CENTRE
from PIL import Image, ImageDraw, ImageFont
import importlib, final_pos; importlib.reload(final_pos); FINAL=final_pos.FINAL; CENTRE=final_pos.CENTRE
OUT=WORK+'/sheets'; os.makedirs(OUT,exist_ok=True)
placed=json.load(open(WORK+'/placed.json'))
grids={int(k):v for k,v in json.load(open(WORK+'/grids.json')).items()}
rows=json.load(open(WORK+'/rows.json'))
toks={}
for r in rows:
    if r['status']=='draft':
        i=len([1 for (p,_),x in toks.items() if p==r['page']]); toks[(r['page'],i)]=r
FB=['/System/Library/Fonts/Hiragino Sans GB.ttc','/Users/jwj/workspace/guji-ocr/apps/guji-preview-grid/public/fonts/guji-plane0.ttf','/Users/jwj/workspace/guji-ocr/apps/guji-preview-grid/public/fonts/guji-plane2.ttf','/Users/jwj/workspace/guji-ocr/apps/guji-preview-grid/public/fonts/guji-planef.ttf','/System/Library/Fonts/STHeiti Light.ttc']
_fonts={}
def _f(path,size):
    if (path,size) not in _fonts: _fonts[(path,size)]=ImageFont.truetype(path,size)
    return _fonts[(path,size)]
def draw_fb(d,xy,text,size,fill=(0,0,0)):
    x,y=xy
    for ch in text:
        for p in FB:
            f=_f(p,size)
            try:
                if f.getmask(ch).getbbox() and ord(ch) in getattr(f,'_cmap',{}) or False: pass
            except Exception: pass
            # use fontTools cmap check via font.getmask nonzero is unreliable; use font.font.getsize
            break
        f=_f(FB[0],size); d.text((x,y),ch,fill=fill,font=f); x+=f.getlength(ch)
fontL=None
def cell_box(g,bi,col,row):
    l,t,r,b=g['bands'][bi]; cw=(r-l)/2; ch=(b-t)/24
    x0=l+col*cw
    return [x0, t+row*ch, x0+cw, t+(row+1)*ch]
items=[]
for page,lst in sorted(FINAL.items()):
    g=grids[page]; im=Image.open(g['image']).convert('RGB')
    for (k,bi,col,row) in lst:
        if k in CENTRE.get(page,{}):
            w=CENTRE[page][k]; a,b_=(row if isinstance(row,tuple) else (row,row)); l,t,r,b=g['bands'][bi]; cw=(r-l)/2; ch=(b-t)/24
            mid=l+cw; box=[mid-w/2*cw, t+a*ch, mid+w/2*cw, t+(b_+1)*ch]; col='mid'
        elif isinstance(row,tuple):
            a,b_=row; box=cell_box(g,bi,col,a); box2=cell_box(g,bi,col,b_); box=[box[0],box[1],box[2],box2[3]]  # 首末行都含
        else:
            box=cell_box(g,bi,col,row)
        m=8
        c=im.crop((int(box[0]-m),int(box[1]-m),int(box[2]+m),int(box[3]+m)))
        items.append(dict(page=page,k=k,band=bi,col=col,row=row,box=[round(v,1) for v in box],img=c))
json.dump([{k:v for k,v in it.items() if k!='img'} for it in items],open(WORK+'/final_boxes.json','w'),ensure_ascii=False,indent=1)
# contact sheets: 4 cols x 3 rows, each cell 300 wide (cell img + context column of the two cells above at same scale/2)
CW=300
per=12
for s in range(0,len(items),per):
    chunk=items[s:s+per]
    sheet=Image.new('RGB',(4*420,3*380),'white'); d=ImageDraw.Draw(sheet)
    for i,it in enumerate(chunk):
        x=(i%4)*420; y=(i//4)*380
        im=it['img']; sc=300/im.height
        im=im.resize((int(im.width*sc),300),Image.Resampling.LANCZOS)
        sheet.paste(im,(x+10,y+50))
        r=toks[(it['page'],it['k'])]
        draw_fb(d,(x+10,y+4),f"@{it['page']} b{it['band']}{it['col'] if isinstance(it['col'],str) else 'LR'[it['col']]}r{it['row']} L{r['line']}",22)
        draw_fb(d,(x+10,y+352),r['token']+'  '+r['text'][:16],22,(0,0,160))
    sheet.save(f'{OUT}/sheet-{s//per}.png')
print(len(items),'items')
