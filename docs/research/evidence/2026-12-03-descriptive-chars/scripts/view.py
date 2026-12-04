"""view.py PAGE BAND R0 R1 [COL ROW]  -> <证据目录>/view.png  (COL 0=left small column, 1=right)"""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json
from PIL import Image, ImageDraw, ImageFont
page=int(sys.argv[1]); bi=int(sys.argv[2]); r0=int(sys.argv[3]); r1=int(sys.argv[4])
hl=(int(sys.argv[5]),int(sys.argv[6])) if len(sys.argv)>6 else None
g=json.load(open(WORK+'/grids.json'))[str(page)]
im=Image.open(g['image']).convert('RGB')
l,t,r,b=g['bands'][bi]; cw=(r-l)/2; ch=(b-t)/24
S=1.5
strip=im.crop((int(l),int(t+r0*ch),int(r),int(t+r1*ch)))
strip=strip.resize((int(strip.width*S),int(strip.height*S)),Image.Resampling.LANCZOS)
W=strip.width+56; H=strip.height
out=Image.new('RGB',(W,H),'white'); out.paste(strip,(56,0)); d=ImageDraw.Draw(out,'RGBA')
font=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 22)
for rr in range(r0,r1):
    yy=(rr-r0)*ch*S
    d.line([(56,yy),(W,yy)],fill=(60,120,255,110),width=1)
    d.text((4,yy+ch*S/2-12),f'{rr}',fill=(0,0,190),font=font)
d.line([(56+cw*S,0),(56+cw*S,H)],fill=(60,120,255,110),width=1)
if hl:
    c,y=hl; bx=56+c*cw*S; by=(y-r0)*ch*S
    d.rectangle([bx+3,by+3,bx+cw*S-3,by+ch*S-3],fill=(255,210,0,70),outline=(220,0,0,255),width=3)
out.save(WORK+'/view.png')
print(out.size, 'band', bi, [round(v) for v in (l,t,r,b)], 'cw',round(cw),'ch',round(ch))
