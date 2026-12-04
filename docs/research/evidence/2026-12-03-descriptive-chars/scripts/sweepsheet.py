import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import json, sys
sys.path.insert(0,WORK)
from PIL import Image, ImageDraw, ImageFont
import idslib as L
from PIL import ImageFont as IF, ImageDraw as ID
_pf={}
def render(cp,size=150):
    f=_pf.get(size) or IF.truetype(L.FONTS['guji-planef.ttf'],size); _pf[size]=f
    im=Image.new('L',(size*2,size*2),255); ID.Draw(im).text((size//2,size//3),chr(cp),font=f,fill=0)
    bb=im.point(lambda v:255 if v<200 else 0).getbbox()
    return im.crop(bb) if bb else None
d=json.load(open(WORK+'/sweep-planef.json'))
f=d['fonts'][0]
lab=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 18)
T=150; cols=8
names=list(f['top'].keys())
rows=[]
for n in names:
    q=Image.open(f'{WORK}/q/{n}.png').convert('L'); s=T/q.height; q=q.resize((int(q.width*s),T),Image.Resampling.LANCZOS)
    rows.append((n,q,f['top'][n][:cols]))
W=120+(cols+1)*(T+12); RH=T+28
sheet=Image.new('RGB',(W,len(rows)*RH),'white'); dr=ImageDraw.Draw(sheet)
for i,(n,q,tiles) in enumerate(rows):
    y=i*RH+4
    dr.text((4,y+40),n,fill=(0,0,0),font=lab)
    sheet.paste(q.convert('RGB'),(120,y))
    for j,c in enumerate(tiles):
        cp=ord(c['char']); x=120+(j+1)*(T+12)
        g=render(cp)
        if g is not None: sheet.paste(g.convert('RGB'),(x,y))
        dr.text((x,y+T+2),f"{L.ustr(cp)} {c.get('score'):.2f}",fill=(0,0,170),font=lab)
half=(len(rows)+1)//2
sheet.crop((0,0,W,half*RH)).save(WORK+'/sweep-sheet-1.png')
sheet.crop((0,half*RH,W,len(rows)*RH)).save(WORK+'/sweep-sheet-2.png')
print(sheet.size, len(rows), 'rows')
json.dump({n:[(ord(c['char']),c.get('score')) for c in f['top'][n]] for n in names},open(WORK+'/sweep-top.json','w'))
