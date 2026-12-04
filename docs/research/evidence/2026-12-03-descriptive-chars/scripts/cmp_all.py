"""Print crop | glyph of the verdict codepoint | glyph of the site headword, for every token (audit sheets)."""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, os
sys.path.insert(0,WORK)
import idslib as L
from verdicts import V
from PIL import Image, ImageDraw, ImageFont
OUT=sys.argv[1]; os.makedirs(OUT,exist_ok=True)
grids={int(k):v for k,v in json.load(open(WORK+'/grids.json')).items()}
fb={(b['page'],b['k']):b for b in json.load(open(WORK+'/final_boxes.json'))}
site=json.load(open(WORK+'/site.json'))
tok={}
rows=[r for r in json.load(open(WORK+'/rows.json')) if r['status']=='draft']
for r in rows:
    k=tok.get((r['page'],'n'),0); tok[(r['page'],k)]=r; tok[(r['page'],'n')]=k+1
site_by={}
for i,s in enumerate(site):
    pass
# site.json is in rows order (draft rows)
site_by={}
for r,s in zip(rows,site):
    k=site_by.get((r['page'],'n'),0); site_by[(r['page'],k)]=s; site_by[(r['page'],'n')]=k+1
LAB=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',22)
def glyph_img(cp,size=300):
    for name in ('guji-plane0.ttf','guji-plane2.ttf','guji-planef.ttf','guji-large.ttf'):
        if cp in L.cmap(name):
            f=ImageFont.truetype(L.FONTS[name],int(size*0.9))
            m=Image.new('L',(size,size),255); ImageDraw.Draw(m).text((size//2,size//2),chr(cp),font=f,fill=0,anchor='mm'); return m.convert('RGB'),name.replace('guji-','').replace('.ttf','')
    return None,None
items=[]
for (page,k),v in sorted(V.items()):
    b=fb[(page,k)]; x0,y0,x1,y1=b['box']; im=Image.open(grids[page]['image']).convert('RGB')
    crop=im.crop((int(x0-6),int(y0-6),int(x1+6),int(y1+6)))
    r=tok[(page,k)]; s=site_by[(page,k)]
    items.append((page,k,v,crop,s))
W=300; per=6
for si in range(0,len(items),per):
    chunk=items[si:si+per]
    H=W+120
    sheet=Image.new('RGB',(3*W+40,len(chunk)*H+10),'white'); d=ImageDraw.Draw(sheet)
    for i,(page,k,v,crop,s) in enumerate(chunk):
        y=10+i*H
        sc=min(W/crop.width, W/crop.height); c=crop.resize((int(crop.width*sc),int(crop.height*sc)),Image.Resampling.LANCZOS)
        sheet.paste(c,(10,y+64))
        cps=('U+%04X'%v['cp']) if v['cp'] and v['cp']<=0xFFFF else (('U+%05X'%v['cp']) if v['cp'] else '')
        d.text((10,y),f"@{page}{'/'+str(k) if k else ''} .gj L{tok[(page,k)]['line']}  {tok[(page,k)]['token']}  ->  {v['cat']} {cps}  {v['ids'] or ''}",font=LAB,fill=(0,0,0))
        d.text((10,y+32),v['note'][:44],font=LAB,fill=(90,90,90))
        if v['cp']:
            gi,name=glyph_img(v['cp'])
            if gi is None: d.text((W+30,y+64),'(四份项目字体都没有这个码位)',font=LAB,fill=(200,0,0))
            else: sheet.paste(gi,(W+30,y+64)); d.text((W+30,y+W+66),f"字体字形 {cps} {name}",font=LAB,fill=(0,0,160))
        hc=s.get('head_char')
        if hc and ord(hc)!=v['cp']:
            gi,name=glyph_img(ord(hc))
            if gi is not None: sheet.paste(gi,(2*W+50,y+64)); d.text((2*W+50,y+W+66),f"字头 {cps and ''}U+{'%04X'%ord(hc) if ord(hc)<=0xFFFF else '%05X'%ord(hc)} {name}",font=LAB,fill=(0,120,0))
    sheet.save(f'{OUT}/audit-{si//per+1}.jpg',quality=88)
print(len(items),'items')
