"""planef same-form sweep for one token, for a token the first sweep did not cover or covered with a wrong crop:
    sweep_one.py EVIDENCE_DIR PAGE OCCURRENCE        (run from the repository root; about 200 s)
Cuts the query crop the way the first sweep did (the cell box shrunk by 6 px on every side, grey), runs
tools/fonts/guji_font_sweep.py on guji-planef.ttf (top 10) and writes
sweep/sweep-planef-<page>.json, sweep/queries/<name>.png and sweep/sweep-sheet-<page>.jpg (the query, then the ten
candidates at one height with codepoint and distance). A ranking only: the sheet still has to be looked at."""
import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
import sys, json, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
EVID = Path(sys.argv[1]); page, k = int(sys.argv[2]), int(sys.argv[3])
REPO = Path('/Users/jwj/workspace/guji-ocr'); FONT = 'apps/guji-preview-grid/public/fonts/guji-planef.ttf'
fb = next(b for b in json.load(open(EVID/'final_boxes.json')) if b['page'] == page and b['k'] == k)
grids = {int(p): g for p, g in json.load(open(EVID/'grids.json')).items()}; g = grids[page]
src = g['image']; src = src if src.startswith('/') else '/Volumes/WD-2T/guji-ocr/' + src
x0, y0, x1, y1 = [int(v) for v in fb['box']]
name = f'p{page}-{k}'; (EVID/'sweep/queries').mkdir(parents=True, exist_ok=True); (EVID/'sweep').mkdir(exist_ok=True)
query = EVID/'sweep/queries'/f'{name}.png'
Image.open(src).convert('L').crop((x0+6, y0+6, x1-6, y1-6)).save(query)
out = EVID/'sweep'/f'sweep-planef-{page}.json'
subprocess.run([sys.executable, 'tools/fonts/guji_font_sweep.py', str(query), '--font', FONT, '--top', '10', '--output', str(out)],
               cwd=REPO, check=True)
d = json.load(open(out)); top = d['fonts'][0]['top'][name]
# ---- review sheet: the query first, then the candidates five to a row ----
T = 200; cols = 5; lab = ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc', 15)
rows = (len(top)+cols-1)//cols; CW = T+50
sheet = Image.new('RGB', (CW*(cols+1), 40+rows*(T+40)), 'white'); dr = ImageDraw.Draw(sheet)
q = Image.open(query).convert('L'); q = q.resize((round(q.width*T/q.height), T), Image.Resampling.LANCZOS)
sheet.paste(q.convert('RGB'), (25, 40)); dr.text((25, 12), f'query {name} (print)', fill=(0, 0, 0), font=lab)
font = ImageFont.truetype(str(REPO/FONT), T)
for i, c in enumerate(top):
    x = 25+CW*(1+i % cols); y = 40+(i//cols)*(T+40)
    im = Image.new('L', (T*2, T*2), 255); ImageDraw.Draw(im).text((T//2, T//4), c['char'], font=font, fill=0)
    bb = im.point(lambda v: 255 if v < 200 else 0).getbbox()
    if bb:
        gl = im.crop(bb); gl = gl.resize((round(gl.width*T/gl.height), T), Image.Resampling.LANCZOS); sheet.paste(gl.convert('RGB'), (x, y))
    dr.text((x, y-20), f"{c['cp']} {c['score']:.4f}", fill=(0, 0, 170), font=lab)
sheet.save(EVID/'sweep'/f'sweep-sheet-{page}.jpg', quality=90)
print(name, 'box', [x0, y0, x1, y1], '|', ' | '.join(f"{c['cp']} {c['score']:.2f}" for c in top), '|', d['fonts'][0]['seconds'], 's')
