"""zoom2.py PAGE BAND COL R0 R1 OUT [PAGE2 BAND2 COL2 R02 R12] -> side-by-side zoom of column segments (2.2x) with row labels"""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json
from PIL import Image, ImageDraw, ImageFont
g=json.load(open(WORK+'/grids.json'))
def seg(page,bi,col,r0,r1):
    gg=g[str(page)]; l,t,r,b=gg['bands'][bi]; cw=(r-l)/2; ch=(b-t)/24
    im=Image.open(gg['image']).convert('RGB'); x0=l+col*cw
    c=im.crop((int(x0),int(t+r0*ch),int(x0+cw),int(t+r1*ch))); S=2.2
    c=c.resize((int(c.width*S),int(c.height*S)),Image.Resampling.LANCZOS)
    out=Image.new('RGB',(c.width+50,c.height),'white'); out.paste(c,(50,0)); d=ImageDraw.Draw(out)
    f=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',20)
    for rr in range(r0,r1):
        yy=(rr-r0)*ch*S; d.line([(50,yy),(out.width,yy)],fill=(60,120,255),width=1); d.text((4,yy+ch*S/2-12),str(rr),fill=(0,0,190),font=f)
    d.text((4,2),f'@{page} b{bi}{"LR"[col]}',fill=(0,0,0),font=f); return out
a=sys.argv[1:]
segs=[seg(int(a[i]),int(a[i+1]),int(a[i+2]),int(a[i+3]),int(a[i+4])) for i in range(0,len(a),5)]
W=sum(s.width for s in segs)+10*(len(segs)-1); H=max(s.height for s in segs)
out=Image.new('RGB',(W,H),'white'); x=0
for s in segs: out.paste(s,(x,0)); x+=s.width+10
out.save(sys.argv[0].replace('zoom2.py','')+'zoom2.png'); print(out.size)
