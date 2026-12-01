"""Contact sheet of selected cells: band context ±2 rows, red = cell, blue = 16% core."""
import json, sys, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(ROOT / 'tools/dataset')); sys.path.insert(0, str(ROOT / 'tools'))
import scan_source
HERE = Path(__file__).resolve().parents[1]
rows = json.loads(Path(sys.argv[1]).read_text())
out = Path(sys.argv[2]); per = int(sys.argv[3]) if len(sys.argv) > 3 else 40
font = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 14)
TW, TH = 150, 300
images = {}
tiles = []
for r in rows[:per]:
    s = json.loads((HERE / 'scan' / f"{r['page']:04d}.json").read_text())
    if r['page'] not in images:
        images.clear(); p, _ = scan_source.resolve_source(r['page']); images[r['page']] = Image.open(p).convert('L')
    im = images[r['page']]
    L, T, R, B = s['bands'][r['band']]
    ch = (B - T) / 24; cw = (R - L) / 2
    x1, y1, x2, y2 = r['cell']
    box = (int(L - cw * .3), int(y1 - 2.5 * ch), int(R + cw * .3), int(y2 + 2.5 * ch))
    crop = im.crop(box).convert('RGB')
    d = ImageDraw.Draw(crop)
    d.rectangle([x1 - box[0], y1 - box[1], x2 - box[0], y2 - box[1]], outline=(230, 0, 0), width=3)
    d.rectangle([x1 + cw * .16 - box[0], y1 + ch * .16 - box[1], x2 - cw * .16 - box[0], y2 - ch * .16 - box[1]], outline=(0, 90, 255), width=1)
    crop.thumbnail((TW, TH - 34))
    tile = Image.new('RGB', (TW, TH), 'white'); tile.paste(crop, ((TW - crop.width) // 2, 34))
    td = ImageDraw.Draw(tile)
    dg = r.get('diag') or {}
    td.text((2, 0), f"{r['page']} b{r['band']}c{r['col']}r{r['row']} {r['gtype']}", fill='black', font=font)
    td.text((2, 16), (f"P:{r['protected']}" if r['protected'] else f"f{dg.get('frac',0):.3f} {'D' if dg.get('dark_stroke') else ''}{'S' if dg.get('long_stroke') else ''} {dg.get('edges','')}") + f" [{r['ch']}]", fill='black', font=font)
    tiles.append(tile)
cols = 10
sheet = Image.new('RGB', (cols * TW, math.ceil(len(tiles) / cols) * TH), 'gray')
for i, t in enumerate(tiles): sheet.paste(t, ((i % cols) * TW, (i // cols) * TH))
sheet.save(out, quality=85)
print(out, len(tiles))
