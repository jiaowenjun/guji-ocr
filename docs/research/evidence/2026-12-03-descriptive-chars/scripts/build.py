"""Generate evidence (tokens.json, images) for the descriptive-character survey from data."""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, os, re, shutil, sqlite3
sys.path.insert(0,WORK)
import idslib as L
from fontTools.unicodedata import block
from verdicts import V
from PIL import Image, ImageDraw, ImageFont
REPO='/Users/jwj/workspace/guji-ocr'
OUT=sys.argv[1]; os.makedirs(OUT, exist_ok=True)
grids={int(k):v for k,v in json.load(open(WORK+'/grids.json')).items()}
fb={(b['page'],b['k']):b for b in json.load(open(WORK+'/final_boxes.json'))}
site=json.load(open(WORK+'/site.json'))
site_by_pk={}
for s in site:
    k=site_by_pk.get((s['page'],'n'),0); site_by_pk[(s['page'],k)]=s; site_by_pk[(s['page'],'n')]=k+1
rows=[r for r in json.load(open(WORK+'/rows.json')) if r['status']=='draft']
tok_by_pk={}
for r in rows:
    k=tok_by_pk.get((r['page'],'n'),0); tok_by_pk[(r['page'],k)]=r; tok_by_pk[(r['page'],'n')]=k+1
U=L.unihan_table()
HAN=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 20)
HAN_S=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 16)
def han(s,font=HAN):
    # labels: BMP chars via Hiragino, others via project fonts (plane0/plane2)
    out=Image.new('RGB',(10,10));
    return s
def draw_text(d,xy,s,size=20,fill=(0,0,0)):
    x,y=xy
    for ch in s:
        f=None
        for path in ('/System/Library/Fonts/Hiragino Sans GB.ttc',L.FONTS['guji-plane0.ttf'],L.FONTS['guji-plane2.ttf'],L.FONTS['guji-planef.ttf'],L.FONTS['guji-large.ttf']):
            if ord(ch)<0x2E80 or os.path.basename(path).startswith('Hiragino'):
                f=ImageFont.truetype(path,size); break
            if ord(ch) in L.cmap(os.path.basename(path)):
                f=ImageFont.truetype(path,size); break
        if f is None: f=ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc',size)
        d.text((x,y),ch,font=f,fill=fill); x+=f.getlength(ch)
    return x
_fonts={}
def glyph(cp,size):
    for name in ('guji-plane0.ttf','guji-plane2.ttf','guji-large.ttf','guji-planef.ttf'):
        if cp in L.cmap(name):
            f=_fonts.get((name,size)) or ImageFont.truetype(L.FONTS[name],size); _fonts[(name,size)]=f
            im=Image.new('L',(size*2,size*2),255); ImageDraw.Draw(im).text((size//2,size//3),chr(cp),font=f,fill=0)
            bb=im.point(lambda v:255 if v<200 else 0).getbbox()
            return im.crop(bb), name.replace('guji-','').replace('.ttf','')
    return None,None
def pos_name(page,k):
    b=fb[(page,k)]
    bi=b['band']; col={1:'右',0:'左'}[b['col']]
    r=b['row']
    if isinstance(r,list): rs=f"行{r[0]+1}–{r[1]+1}（一大字格）" if V[(page,k)]['cat']!='A' else f"行{r[0]+1}–{r[1]+1}（{r[1]-r[0]+1}格）"
    else: rs=f"行{r+1}"
    return f"第{bi+1}帶{col}小列{rs}"
records=[]
pua=0xE720
for (page,k),v in sorted(V.items()):
    r=tok_by_pk[(page,k)]; b=fb[(page,k)]; s=site_by_pk[(page,k)]
    g=grids[page]
    rec=dict(page=page,occurrence=k,line=r['line'],column=r['col'],token=r['token'],line_text=r['text'],category=v['cat'],ids_print=v['ids'],note=v['note'],
             position=pos_name(page,k),band=b['band']+1,small_column={1:'右',0:'左'}[b['col']],
             row=(b['row'] if isinstance(b['row'],list) else b['row']),pixel_box=[round(v) for v in b['box']],image=os.path.relpath(g['image'],'/Volumes/WD-2T/guji-ocr'),
             headword=s.get('head'),head_char=s.get('head_char'),head_line=s.get('head_line'),head_page=s.get('head_page'),
             site_unicode=s.get('unicode'),site_kangxi_page=s.get('kx_page'),site_pua_other=s.get('pua_other'),site_match=s.get('site_match'),site_para=s.get('site_para'))
    if v['cp'] is not None:
        cp=v['cp']; u=U.get(cp,{})
        blk=block(chr(cp)) if cp>0xFFFF else 'BMP'
        rec.update(codepoint=f'U+{cp:04X}' if cp<=0xFFFF else f'U+{cp:05X}',plane=blk,block=blk,
                   coverage=dict(plane0=cp in L.cmap('guji-plane0.ttf'),plane2=cp in L.cmap('guji-plane2.ttf'),planef=cp in L.cmap('guji-planef.ttf'),large=cp in L.cmap('guji-large.ttf')),
                   kRSUnicode=u.get('kRSUnicode'),kKangXi=u.get('kKangXi'),kIRG_GSource=u.get('kIRG_GSource'),kTotalStrokes=u.get('kTotalStrokes'))
    if v['ids']:
        t=L.parse_ids(v['ids']); comps=L.leaves(t)
        FORM={'水':'氵','心':'忄','手':'扌'}  # IDS 规范形 -> 刻本里实际写的偏旁形（只在该形确实出现在描述串里时替换）
        comps=[FORM.get(c,c) if FORM.get(c,c)!=c and FORM[c] in r['token'] else c for c in comps]
        rec['components']=[dict(char=c,codepoint=f'U+{ord(c):04X}' if ord(c)<=0xFFFF else f'U+{ord(c):05X}',font=next((n for n in ('guji-plane0.ttf','guji-plane2.ttf') if ord(c) in L.cmap(n)),None)) for c in comps]
    if v.get('glyph_diff'): rec['glyph_arrangement_diff']=True
    if v.get('alt') is not None:
        ac=v['alt']; au=U.get(ac,{})
        rec['alt_codepoint']=f'U+{ac:04X}' if ac<=0xFFFF else f'U+{ac:05X}'
        rec['alt_ids']=' ; '.join(L.show(t) for t in L.IDS.get(ac,[]))
        rec['alt_coverage']=dict(plane0=ac in L.cmap('guji-plane0.ttf'),plane2=ac in L.cmap('guji-plane2.ttf'),planef=ac in L.cmap('guji-planef.ttf'),large=ac in L.cmap('guji-large.ttf'))
        rec['alt_kKangXi']=au.get('kKangXi')
    if v['cat']=='D':
        prev=[x for x in records if x['category']=='D' and x['ids_print']==v['ids']]
        if prev: rec['pua_slot']=prev[0]['pua_slot']
        else: rec['pua_slot']=f'U+{pua:04X}'; pua+=1
    records.append(rec)
json.dump(records,open(OUT+'/tokens.json','w'),ensure_ascii=False,indent=1)
# ---------- cell sheets ----------
def cell_img(page,k,pad=8):
    x0,y0,x1,y1=fb[(page,k)]['box']; im=Image.open(grids[page]['image']).convert('RGB')
    return im.crop((int(x0-pad),int(y0-pad),int(x1+pad),int(y1+pad)))
chars=[x for x in records if x['category']!='A']
CW,CH=300,400
for si in range(0,len(chars),12):
    chunk=chars[si:si+12]
    sheet=Image.new('RGB',(4*(CW+30),3*CH),'white'); d=ImageDraw.Draw(sheet)
    for i,x in enumerate(chunk):
        cx=(i%4)*(CW+30)+10; cy=(i//4)*CH+10
        c=cell_img(x['page'],x['occurrence']); s=(CH-150)/c.height; c=c.resize((int(c.width*s),CH-150),Image.Resampling.LANCZOS)
        sheet.paste(c,(cx,cy+40))
        short=x['position'].replace('（一大字格）','').replace('小列','')
        draw_text(d,(cx,cy),f"@{x['page']} {short} .gj L{x['line']}",20,(0,0,0))
        draw_text(d,(cx,cy+CH-105),f"{x['token']} → {x['ids_print'] or '普通文字'}",20,(0,0,160))
        tag={'B':'已收·字體有','C':'已收·字體缺','D':'未編碼'}.get(x['category'])
        draw_text(d,(cx,cy+CH-75),f"{x['category']}  {tag}  {x.get('codepoint','')}",20,(170,0,0) if x['category']!='B' else (0,120,0))
    sheet.save(f'{OUT}/cells-{si//12+1}.png')
# ---------- context strips ----------
strips=[x for x in records]
ST=130
for si in range(0,len(strips),7):
    chunk=strips[si:si+7]
    def strip_h(x):
        g=grids[x['page']]; bi=x['band']-1; l,t,r,b=g['bands'][bi]; ch=(b-t)/24
        y0=x['row'][0] if isinstance(x['row'],list) else x['row']; y1=(x['row'][1] if isinstance(x['row'],list) else x['row'])
        return (min(24,y1+7)-max(0,y0-6))*ST*0.92
    W=len(chunk)*(ST*2+70)+20; H=100+max(strip_h(x) for x in chunk)+190
    sheet=Image.new('RGB',(int(W),int(H)),'white'); d=ImageDraw.Draw(sheet)
    for i,x in enumerate(chunk):
        g=grids[x['page']]; bi=x['band']-1; l,t,r,b=g['bands'][bi]; cw=(r-l)/2; ch=(b-t)/24
        im=Image.open(g['image']).convert('RGB')
        y0=x['row'][0] if isinstance(x['row'],list) else x['row']; y1=(x['row'][1] if isinstance(x['row'],list) else x['row'])
        r0=max(0,y0-6); r1=min(24,y1+7)
        c=im.crop((int(l),int(t+r0*ch),int(r),int(t+r1*ch)))
        sc=ST*0.92/ch; c=c.resize((int(c.width*sc),int(c.height*sc)),Image.Resampling.LANCZOS)
        bx=20+i*(c.width+70); sheet.paste(c,(bx,100))
        dd=ImageDraw.Draw(sheet)
        half=c.width/2
        colx=bx+(0 if x['small_column']=='左' else 1)*half; cw_=half
        dd.rectangle([colx+2,100+(y0-r0)*ST*0.92+2,colx+cw_-2,100+(y1-r0+1)*ST*0.92-2],outline=(220,0,0),width=4)
        for lab,yy in (('前',y0-1),('後',y1+1)):
            if 0<=yy<24: dd.text((bx-2,100+(yy-r0)*ST*0.92+40),lab,font=HAN_S,fill=(0,0,200))
        draw_text(dd,(bx,6),f"@{x['page']} L{x['line']}",18)
        draw_text(dd,(bx,32),x['token'],18,(0,0,160))
        draw_text(dd,(bx,58),x['position'].replace('第','帶').replace('帶','帶 ',1),15,(120,0,0))
        draw_text(dd,(bx,c.height+108),x['category']+' '+(x.get('codepoint') or x.get('pua_slot') or ''),18,(170,0,0))
        # the .gj text around this occurrence: the cells above / below the token in reading order should show these characters
        same=[y for y in records if y['page']==x['page'] and y['line']==x['line']]; t=x['line_text']; i=-1
        for _ in range(same.index(x)+1): i=t.find(x['token'],i+1)
        before,after=t[max(0,i-9):i],t[i+len(x['token']):i+len(x['token'])+9]
        draw_text(dd,(bx,c.height+136),'前 '+'…'*(i>9)+before,17,(120,0,0))
        draw_text(dd,(bx,c.height+160),'後 '+after+('…' if i+len(x['token'])+9<len(t) else ''),17,(120,0,0))
    sheet.save(f'{OUT}/context-{si//7+1}.jpg',quality=90,optimize=True)
print('records',len(records),'pua next',hex(pua))
