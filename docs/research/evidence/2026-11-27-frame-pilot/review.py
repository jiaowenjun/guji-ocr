import json,math
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np
m=json.loads(Path('kangxi-gold/manifest.json').read_text());base=Path(m['images_dir'])
r=json.loads(Path('var/frame-pilot/proposals.json').read_text())
f=lambda n:ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf',n)
outdir=Path('var/frame-pilot/review');outdir.mkdir(exist_ok=True)
for idx in range(0,len(r['pages']),3):
    can=Image.new('RGB',(1240,1440),'#eee');d=ImageDraw.Draw(can)
    for k,row in enumerate(r['pages'][idx:idx+3]):
        y=k*480;p=row['page'];im=Image.open(base/row['image']).convert('RGB');q=row['body_quad']
        d.text((12,y+8),f"@{p} | {row['split']} | spine={row['spine_side']} | corners TL TR BR BL",font=f(22),fill='black')
        thumb=im.copy();td=ImageDraw.Draw(thumb)
        if q:td.line([tuple(x) for x in q]+[tuple(q[0])],fill='#00aaff',width=4)
        thumb.thumbnail((265,420));can.paste(thumb,(12,y+43))
        if not q:continue
        points=q[:]
        side=0 if row['spine_side']=='left' else 1
        a,b=(q[0],q[3]) if side==0 else (q[1],q[2])
        points += [[a[0]*.67+b[0]*.33,a[1]*.67+b[1]*.33],[a[0]*.33+b[0]*.67,a[1]*.33+b[1]*.67]]
        for j,point in enumerate(points):
            cx,cy=point;box=(math.floor(cx)-45,math.floor(cy)-45,math.floor(cx)+45,math.floor(cy)+45)
            patch=im.crop(box).resize((180,180),Image.Resampling.NEAREST)
            pd=ImageDraw.Draw(patch);px,py=(cx-box[0])*2,(cy-box[1])*2
            # Red cross with clear centre, cyan edge projection.
            for dx,dy in [(-1,0),(1,0),(0,-1),(0,1)]:pd.line((px+dx*6,py+dy*6,px+dx*19,py+dy*19),fill='red',width=1)
            px0=300+(j%3)*300;py0=y+66+(j//3)*205
            name=['TL','TR','BR','BL','S 1/3','S 2/3'][j]
            d.text((px0,py0-24),f'{name} ({cx:.1f},{cy:.1f})',font=f(18),fill='black')
            can.paste(patch,(px0,py0))
    can.save(outdir/f'review-{idx//3:02}.jpg',quality=95)
