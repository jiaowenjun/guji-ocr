"""Per-token re-audit images (2026-12-04, after the user pointed out that @1226 is left-right):
    audit_gen.py SURVEY_EVIDENCE_DIR SIM_EVIDENCE_DIR OUT_DIR
blind/<page>-<occurrence>.png   for every token: strip with the cell boxed | cell enlarged | binarised cell.
                                The label carries page / position / .gj line / ink-gap hints only — not the earlier verdict — so the
                                structure can be read from the print first and compared afterwards.
pass2/<page>-<occurrence>.png   print cell | binarised cell with a centre cross | glyph of the recorded codepoint (B) or the simulated
                                candidate of the recorded structure (C, D), plus the same-components encoded character where one is listed.
pass2-N.jpg                     the pass-2 rows of all tokens, six per sheet.
corrected-<page>-<occurrence>.jpg  the tokens whose verdict changed, at full resolution.
pixel-2937.jpg, pixel-983.jpg   the two radicals that looked doubtful at high zoom, at scan-pixel resolution next to the same
                                radical printed elsewhere on the page (@2937: the right halves of the token, of the head character 𣲵
                                printed large in band 5, of the small 𣲵 of that entry and of the 沿 two rows below the token;
                                @983: the left radical against three 嚜 of the next column).
head-2937.jpg                  @2937, third round (2026-12-04): the same page's three different right halves — the 𣲵 entry's head
                                character and both small 𣲵 (口 over 八), the token (八 over 口), the 沿 two rows below (几 over 口).
user-<page>.jpg                the seven tokens the user ruled had been conflated with the head character or with a look-alike encoded
                                character (2026-12-04, second round): print cell | the print form it was conflated with (where it is on the
                                page) | the font glyph it had been mapped to and the one used now.
position-1978.jpg, compare-1978.jpg   @1978 after its cell was corrected (2026-12-04): the band with the token's cell and the cell the
                                earlier evidence had cropped (the next entry's head character 戠), then both cells at scan-pixel
                                resolution beside the head character 𢧔, 戠, 𢦟 and the simulated glyph. compare-1978.jpg
                                replaces audit/compare-1978.jpg, which had been cut from the wrong cell.
corrected-1708-arrangement.jpg  @1708, fifth round (2026-12-04, found while cutting the verify crops for the real replenishment): the
                                token is 丸 left, 弓 right — not 丸 over 弓 as the site and the survey had it — beside the page's head
                                character 𢎫 (弓 left, 丸 right), the font glyphs 𢎫／丸／弓 and the simulated glyph.
The centre cross is only a reading aid: a left-right structure leaves the vertical line blank, a top-bottom one the horizontal line.
The ink-gap hints (smallest column / row ink sum in the central band) are a reference only — a left-right structure whose parts leave
their own gap reads 0 too (@1877)."""
import sys, json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from fontTools.ttLib import TTFont
REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID, SIM, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
(OUT/'blind').mkdir(parents=True, exist_ok=True); (OUT/'pass2').mkdir(exist_ok=True)
R = json.load(open(EVID/'tokens.json')); fb = {(b['page'], b['k']): b for b in json.load(open(EVID/'final_boxes.json'))}
grids = {int(k): v for k, v in json.load(open(EVID/'grids.json')).items()}
sys.path.insert(0, str(EVID/'scripts'))
from verdicts import AUDIT
PROD = REPO/'apps/guji-preview-grid/public/fonts'; NAMES = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
CM = [(PROD/n, TTFont(str(PROD/n), lazy=True, fontNumber=0).getBestCmap()) for n in NAMES]
HAN = '/System/Library/Fonts/Hiragino Sans GB.ttc'
def page_image(page):
    g = grids[page]; p = g['image']; p = p if p.startswith('/') else '/Volumes/WD-2T/guji-ocr/' + p
    return Image.open(p).convert('L'), g
def cell_box(g, band, col, row):
    l, t, r, b = g['bands'][band]; cw = (r-l)/2; ch = (b-t)/24
    return [l+col*cw, t+row*ch, l+(col+1)*cw, t+(row+1)*ch]
F = {}; FC = {}
def han(size):
    if size not in F: F[size] = ImageFont.truetype(HAN, size)
    return F[size]
def font_for(ch, size):
    for p, cm in CM:
        if ord(ch) in cm:
            if (p, size) not in FC: FC[(p, size)] = ImageFont.truetype(str(p), size)
            return FC[(p, size)]
    return han(size)
def draw(d, xy, s, size=20, fill=(0, 0, 0)):
    x, y = xy
    for ch in s:
        if ch == '\n': x, y = xy[0], y + size + 8; continue
        f = font_for(ch, size); d.text((x, y), ch, font=f, fill=fill); x += f.getlength(ch)
    return y
def prod_font_for(cp):
    for p, cm in CM:
        if cp in cm: return p, cp
    return None
def glyph_source(r):
    """(font path, codepoint, label) of the glyph shown beside the print, or None"""
    if r['category'] == 'B':
        pf = prod_font_for(int(r['codepoint'][2:], 16))
        return (pf[0], pf[1], f"{r['codepoint']} 字形") if pf else None
    if r['category'] == 'D':      # one package per distinct D character, named after its first occurrence
        first = next(x for x in R if x['category'] == 'D' and x['pua_slot'] == r['pua_slot']); key = f"p{first['page']}-{first['occurrence']}"
    else: key = f"p{r['page']}-{r['occurrence']}"
    pkg = SIM/'packages'/key/'preview.ttf'          # the composer's preview font holds the candidate at U+E000
    return (pkg, 0xE000, f"模擬字形 {r['ids_print']}") if pkg.exists() else None
_cmaps = {}
def has(p, cp):
    if p not in _cmaps: _cmaps[p] = TTFont(str(p), lazy=True).getBestCmap()
    return cp in _cmaps[p]
def glyph_panel(label, fpath, cp, H, pad=44):
    if not has(fpath, cp): return Image.new('RGB', (int(H*1.1), H+pad), (255, 235, 235))
    f = ImageFont.truetype(str(fpath), H)
    im = Image.new('L', (int(H*1.5), int(H*1.5)), 255); ImageDraw.Draw(im).text((H*.2, H*.1), chr(cp), font=f, fill=0)
    bb = im.point(lambda v: 255 if v < 128 else 0).getbbox(); im = im.crop((bb[0]-24, bb[1]-24, bb[2]+24, bb[3]+24))
    im = im.resize((int(im.width*H/im.height), H), Image.LANCZOS)
    pan = Image.new('RGB', (im.width+16, H+pad), 'white'); pan.paste(im.convert('RGB'), (8, 0))
    draw(ImageDraw.Draw(pan), (8, H+10), label, 18, (0, 0, 120))
    return pan
def name(r): return f"{r['page']}-{r['occurrence']}"
hints = {}
for r in R:                                                  # ---- blind images ----
    page = r['page']; b = fb[(page, r['occurrence'])]; im, g = page_image(page)
    l, t_, rr, bb_ = g['bands'][b['band']]; cw = (rr-l)/2; chh = (bb_-t_)/24
    x0, y0, x1, y1 = b['box']
    rows = r['row'] if isinstance(r['row'], list) else [r['row'], r['row']]
    col = 0 if r['small_column'] == '左' else 1
    K = 3; r0 = max(0, rows[0]-K); r1 = min(24, rows[1]+1+K)
    sx0 = l + col*cw; sx1 = l + (col+1)*cw
    strip = im.crop((int(sx0), int(t_+r0*chh), int(sx1), int(t_+r1*chh)))
    sc = 1000/strip.height; strip = strip.resize((int(strip.width*sc), 1000), Image.LANCZOS).convert('RGB')
    ImageDraw.Draw(strip).rectangle([(x0-sx0)*sc, (y0-(t_+r0*chh))*sc, (x1-sx0)*sc, (y1-(t_+r0*chh))*sc], outline=(220, 0, 0), width=5)
    m = 10
    cell = im.crop((int(x0-m), int(y0-m), int(x1+m), int(y1+m)))
    cell = ImageOps.autocontrast(cell, cutoff=1).convert('RGB')
    k = 620/max(cell.size); cell = cell.resize((int(cell.width*k), int(cell.height*k)), Image.LANCZOS)
    core = np.asarray(ImageOps.autocontrast(im.crop((int(x0), int(y0), int(x1), int(y1))), cutoff=1), dtype=float)
    ink = (core < 150).astype(float)
    h, w = ink.shape; ink = ink[int(h*.06):int(h*.94), int(w*.06):int(w*.94)]      # trim 6% margins so neighbouring cells never count
    cs = ink.sum(0)/max(1, ink.sum(0).max()); rs = ink.sum(1)/max(1, ink.sum(1).max()); n = len(cs)
    LR = float(cs[int(n*.3):int(n*.7)].min()); TB = float(rs[int(len(rs)*.3):int(len(rs)*.7)].min())
    hints[name(r)] = dict(LR=round(LR, 2), TB=round(TB, 2), ink=int(ink.sum()))
    bw = Image.fromarray(((1-ink)*255).astype('uint8')).convert('RGB'); bw = bw.resize((620, int(620*bw.height/bw.width)), Image.LANCZOS)
    W = strip.width + 40 + 620 + 40 + 620 + 30; Hc = 1000 + 150
    card = Image.new('RGB', (W, Hc), 'white'); d = ImageDraw.Draw(card)
    card.paste(strip, (20, 20)); card.paste(cell, (strip.width+40, 20 + (620-cell.height)//2)); card.paste(bw, (strip.width+40+620+40, 20 + (620-bw.height)//2))
    y = 1040
    y = draw(d, (20, y), f"@{page}  {r['position']}  （.gj L{r['line']} 第 {r['column']} 字；紅框＝該字格）", 20, (120, 0, 0))
    y = draw(d, (20, y+34), r['line_text'][:46], 20)
    draw(d, (strip.width+40, y+34), f"墨跡提示：中縱縫最小 {LR:.2f}（越小越像左右）／中橫縫最小 {TB:.2f}（越小越像上下）", 20, (90, 90, 90))
    card.save(OUT/'blind'/f"t-{page:04d}-{r['occurrence']}.png")
json.dump(hints, open(OUT/'hints.json', 'w'), indent=1)

H = 680; rows_img = []                                      # ---- pass-2 images ----
for r in sorted(R, key=lambda x: (x['category'] == 'A', x['page'], x['occurrence'])):
    if r['category'] == 'A': continue
    page = r['page']; b = fb[(page, r['occurrence'])]; im, g = page_image(page)
    x0, y0, x1, y1 = b['box']; w, h = x1-x0, y1-y0; m = .08
    crop = ImageOps.autocontrast(im.crop((int(x0-w*m), int(y0-h*m), int(x1+w*m)+1, int(y1+h*m)+1)), cutoff=1)
    S = H/crop.height; raw = crop.convert('RGB').resize((int(crop.width*S), H), Image.LANCZOS)
    bw = Image.fromarray(np.where(np.asarray(crop, dtype=float) < 150, 0, 255).astype('uint8')).convert('RGB').resize(raw.size, Image.LANCZOS)
    fx0, fy0 = (raw.width-1)*m/(1+2*m), (raw.height-1)*m/(1+2*m); fx1, fy1 = raw.width-1-fx0, raw.height-1-fy0      # cell frame in crop coordinates
    cx, cy = (raw.width-1)*(.5+m)/(1+2*m), (raw.height-1)*(.5+m)/(1+2*m)                                              # cell centre
    d = ImageDraw.Draw(bw); d.rectangle([fx0, fy0, fx1, fy1], outline=(120, 120, 120), width=2)
    d.line([(cx, fy0), (cx, fy1)], fill=(220, 0, 0), width=2); d.line([(fx0, cy), (fx1, cy)], fill=(220, 0, 0), width=2)
    d2 = ImageDraw.Draw(raw); d2.rectangle([fx0, fy0, fx1, fy1], outline=(120, 120, 120), width=2)
    src = glyph_source(r)
    panels = []
    if src: panels.append(glyph_panel(src[2], src[0], src[1], H))
    if r.get('alt_codepoint'):
        acp = int(r['alt_codepoint'][2:], 16); pf = prod_font_for(acp)
        if pf: panels.append(glyph_panel(f"部件相同的已編碼字 {r['alt_codepoint']}", pf[0], acp, H))
    W = 20 + raw.width + 20 + bw.width + 20 + sum(p.width+10 for p in panels) + 20
    card = Image.new('RGB', (W, H+90), 'white'); d = ImageDraw.Draw(card)
    x = 20; card.paste(raw, (x, 20)); x += raw.width+20; card.paste(bw, (x, 20)); x += bw.width+20
    for p in panels: card.paste(p, (x, 20)); x += p.width+10
    draw(d, (20, H+34), f"@{page}{'-'+str(r['occurrence']) if r['occurrence'] else ''}   站方 {r['token']}   記錄 {r['ids_print']}   類別 {r['category']}   （左：原刻字格｜中：二值化＋中心十字｜右：參考字形）", 30, (120, 0, 0))
    card.save(OUT/'pass2'/f"r-{name(r)}.png"); rows_img.append(card)

# ---- sheets: six pass-2 rows each, every row at the same scale (so cells keep one size across rows) ----
SCALE_W = 1300; s = SCALE_W/max(c.width for c in rows_img)
scaled = [c.resize((int(c.width*s), int(c.height*s)), Image.LANCZOS) for c in rows_img]
for i in range(0, len(scaled), 6):
    chunk = scaled[i:i+6]
    sheet = Image.new('RGB', (SCALE_W, sum(c.height+12 for c in chunk)+12), 'white'); y = 12
    for c in chunk: sheet.paste(c, (0, y)); y += c.height+12
    sheet.save(OUT/f'pass2-{i//6+1}.jpg', quality=85, subsampling=0)
# the tokens whose verdict changed, at full resolution
for (page, k) in sorted(AUDIT):
    Image.open(OUT/'pass2'/f"r-{page}-{k}.png").convert('RGB').save(OUT/f'corrected-{page}-{k}.jpg', quality=92, subsampling=0)

# ---- pixel-level checks of the two doubtful radicals ----
def zcrop(page, X0, Y0, X1, Y1, S, label, grid=True):
    """a rectangle of the original image at S screen pixels per scan pixel (nearest neighbour), optionally with a 5-px grid"""
    im, g = page_image(page); X0, Y0, X1, Y1 = round(X0), round(Y0), round(X1), round(Y1)
    crop = ImageOps.autocontrast(im.crop((X0, Y0, X1, Y1)), cutoff=0)
    crop = crop.resize((crop.width*S, crop.height*S), Image.NEAREST).convert('RGB')
    if grid:
        d = ImageDraw.Draw(crop)
        for x in range(X0, X1):
            if x % 5 == 0: d.line([((x-X0)*S, 0), ((x-X0)*S, crop.height)], fill=(255, 170, 170), width=1)
        for y in range(Y0, Y1):
            if y % 5 == 0: d.line([(0, (y-Y0)*S), (crop.width, (y-Y0)*S)], fill=(255, 170, 170), width=1)
    lines = label.count('\n')+1; pan = Image.new('RGB', (crop.width, crop.height+12+28*lines), 'white'); pan.paste(crop, (0, 0))
    draw(ImageDraw.Draw(pan), (4, crop.height+6), label, 20, (120, 0, 0))
    return pan
def zcell(page, band, col, row, sub, S=20, label=''):
    g = grids[page]; l, t, r, b = g['bands'][band]; cw = (r-l)/2; ch = (b-t)/24
    return zcrop(page, l+col*cw+sub[0]*cw, t+row*ch+sub[2]*ch, l+col*cw+sub[1]*cw, t+row*ch+sub[3]*ch, S,
                 f'@{page} 第{band+1}帶{"左右"[col]}小列第{row+1}行 {label}  ×{S}，網格＝原圖 5 像素')
def row_of(panels, out, quality=90):
    W = sum(p.width+16 for p in panels)+16; Hc = max(p.height for p in panels)+16
    card = Image.new('RGB', (W, Hc), 'white'); x = 16
    for p in panels: card.paste(p, (x, 16)); x += p.width+16
    card.save(out, quality=quality, subsampling=0)
# @2937: four right halves on the same page. The token is 八 over 口 (a short 撇 and a separate 捺 with a pressed foot); the head
# character 𣲵 of the entry two bands on (large, on the midline of band 5) and the small 𣲵 of that entry are 口 over 八; the 沿 two
# rows below the token is 几 over 口 (the second stroke starts with a horizontal and ends in a hook). Three different characters.
HEAD2937 = (746, 2206, 935, 2451)        # the large 𣲵 on the band-5 midline, measured from its ink (not a small-column cell)
row_of([zcell(2937, 3, 0, 21, [.3, 1.0, 0.0, 1.0], 11, '本字右半：八上口下'),
       zcrop(2937, HEAD2937[0]+84, HEAD2937[1], HEAD2937[2], HEAD2937[3], 5, '@2937 同頁 𣲵 條的字頭（大字，第 5 帶中線行 18–19）右半：口上八下  ×5，網格＝原圖 5 像素'),
       zcell(2937, 5, 0, 6, [.3, 1.0, 0.0, 1.0], 11, '𣲵 條小字「𣲵音枳」右半：口上八下'),
       zcell(2937, 3, 0, 23, [.3, 1.0, 0.0, 1.0], 11, '兩行下的「沿」右半：几上口下')], OUT/'pixel-2937.jpg')
# @983: the left radical of both tokens (口 or 日?) against three 嚜 of the next column, whose 口 is the same radical
row_of([zcell(983, 2, 0, 10, [0, 1, 0, 1], 9, '第 1 處'), zcell(983, 2, 0, 11, [0, 1, 0, 1], 9, '第 2 處'),
       zcell(983, 2, 1, 0, [0, 1, 0, 1], 9, '鄰欄「嚜」'), zcell(983, 2, 1, 1, [0, 1, 0, 1], 9, '鄰欄「嚜」'), zcell(983, 2, 1, 11, [0, 1, 0, 1], 9, '鄰欄「嚜」')], OUT/'pixel-983.jpg')

# ---- @1978: the corrected cell against the cell the earlier evidence had cropped (the next entry's head character 戠) ----
was1978 = next(a['was'] for (p, k), a in AUDIT.items() if p == 1978)
x0, y0, x1, y1 = fb[(1978, 0)]['box']; ox0, oy0, ox1, oy1 = was1978['pixel_box']; g = grids[1978]
l, t_, rr, bb_ = g['bands'][fb[(1978, 0)]['band']]
im, _ = page_image(1978); Hs = 1100
strip = im.crop((round(l)-6, round(t_), round(rr)+6, round(bb_))); S = Hs/strip.height; strip = strip.resize((round(strip.width*S), Hs), Image.LANCZOS).convert('RGB')
ds = ImageDraw.Draw(strip); sx, sy = round(l)-6, t_
ds.rectangle([(x0-sx)*S, (y0-sy)*S, (x1-sx)*S, (y1-sy)*S], outline=(220, 0, 0), width=5)
ds.rectangle([(ox0-sx)*S, (oy0-sy)*S, (ox1-sx)*S, (oy1-sy)*S], outline=(0, 60, 220), width=5)
band = Image.new('RGB', (strip.width+760, Hs+60), 'white'); band.paste(strip, (380, 20)); db = ImageDraw.Draw(band)
ry = 20+(y0+y1-sy-sy)/2*S; by = 20+(oy0+oy1-sy-sy)/2*S
db.line([(strip.width+380, ry), (strip.width+420, ry)], fill=(220, 0, 0), width=3)
draw(db, (strip.width+430, ry-44), f"@1978 第 {fb[(1978,0)]['band']+1} 帶（整帶，兩小列）\n本字：左小列第 {fb[(1978,0)]['row']+1} 行（紅框）", 20, (200, 0, 0))
db.line([(380, by), (340, by)], fill=(0, 60, 220), width=3)
draw(db, (20, by-74), "先前證據誤框的字格（藍框）：\n同帶中線行 14–15 的大字，\n是下一條的字頭 戠（U+6200），\n形近 ⿹戈旾（戈在上、包住旾）\n而被當成本字", 20, (0, 0, 180))
band.save(OUT/'position-1978.jpg', quality=90, subsampling=0)
pkg = SIM/'packages'/'p1978-0'/'preview.ttf'
row_of([zcrop(1978, x0-6, y0-6, x1+6, y1+6, 4, '本字：第 6 帶左小列第 5 行\n（原圖像素 ×4，網格＝5 像素）'),
       zcrop(1978, ox0-6, oy0-6, ox1+6, oy1+6, 2, '先前誤框的字格：同帶中線行 14–15 的大字\n＝下一條的字頭 戠，不是本字（×2）'),
       glyph_panel('字頭 𢧔 U+229D4\n（plane2，帶頂的大字）', PROD/'guji-plane2.ttf', 0x229D4, 470, 70),
       glyph_panel('戠 U+6200\n（plane0，下一條的字頭）', PROD/'guji-plane0.ttf', 0x6200, 470, 70),
       glyph_panel('𢦟 U+2299F\n（plane2，第一輪的候選）', PROD/'guji-plane2.ttf', 0x2299F, 470, 70),
       glyph_panel('模擬字形 ⿹戈旾\n（U+304AB 候選，項目字體都沒有此碼位）', pkg, 0xE000, 470, 70)], OUT/'compare-1978.jpg', 92)

# ---- second user correction: each ruled token beside the print form / font glyph it had been conflated with ----
UH = 520
def ref(page, band, x0, x1, y0, y1, label, H=UH):
    g = grids[page]; l, t, r, b = g['bands'][band]; ch = (b-t)/24; im, _ = page_image(page)
    c = ImageOps.autocontrast(im.crop((round(l+x0*(r-l)), round(t+y0*ch), round(l+x1*(r-l)), round(t+y1*ch))), cutoff=0).convert('RGB')
    S = H/c.height; c = c.resize((round(c.width*S), H), Image.LANCZOS)
    lines = label.count('\n')+1; pan = Image.new('RGB', (c.width+16, H+10+26*lines), 'white'); pan.paste(c, (8, 0))
    draw(ImageDraw.Draw(pan), (8, H+6), label, 19, (120, 0, 0)); return pan
def tok(page, S=6):
    x0, y0, x1, y1 = fb[(page, 0)]['box']; return zcrop(page, x0-5, y0-5, x1+5, y1+5, S, f'@{page} 原刻本字\n（×{S}，網格＝5 像素）')
P2, P0 = PROD/'guji-plane2.ttf', PROD/'guji-plane0.ttf'
g1937 = grids[2937]; l_, t_, r_, b_ = g1937['bands'][3]; cw_, ch_ = (r_-l_)/2, (b_-t_)/24
row_of([tok(762), glyph_panel('被混同的字頭 𠫠 U+20AE0\n（plane2 字形：𠘭 上、几 下）', P2, 0x20AE0, UH, 70)], OUT/'user-762.jpg')
row_of([tok(775), glyph_panel('被混同的字頭 𠭴 U+20B74\n（plane2 字形：叕 左、出 右）', P2, 0x20B74, UH, 70)], OUT/'user-775.jpg')
row_of([tok(1917), glyph_panel('被混同的 懚 U+61DA\n（⿰忄㥯：心只在右下）', P0, 0x61DA, UH, 70), glyph_panel('字頭 憊 U+618A\n（⿱備心，與本字同式）', P0, 0x618A, UH, 70),
       glyph_panel('上部 𢞎 U+2278E（plane2）', P2, 0x2278E, UH, 70)], OUT/'user-1917.jpg')
row_of([tok(1947), ref(1947, 5, 0.25, 0.95, 6.6, 9.3, '原刻字頭 懻\n（右半 冀：北 字頭）'), glyph_panel('被混同的字頭 懻 U+61FB', P0, 0x61FB, UH, 70),
       glyph_panel('右半 兾 U+517E\n（丷 字頭，與原刻相合）', P0, 0x517E, UH, 70), glyph_panel('冀 U+5180（北 字頭）', P0, 0x5180, UH, 70)], OUT/'user-1947.jpg')
row_of([tok(2246), glyph_panel('改用的 𭇅 U+2D1C5（plane2）\n右半是 攴，與原刻相合', P2, 0x2D1C5, UH, 70), glyph_panel('被混同的 呚 U+545A\n右半是 攵', P0, 0x545A, UH, 70)], OUT/'user-2246.jpg')
row_of([tok(2289), ref(2289, 1, 0.28, 0.92, 9.0, 11.5, '原刻字頭 㪾\n（戈的橫筆貫滿全寬）'), glyph_panel('被混同的 㦴 U+39B4\n（⿹戈各）', P0, 0x39B4, UH, 70),
       glyph_panel('字頭的碼位 㪾 U+3ABE\n（plane0 字形右半作 斤）', P0, 0x3ABE, UH, 70)], OUT/'user-2289.jpg')
# @2937, third round: the token is 八 over 口. The first round took it for 沿, the re-check for 𣲵 U+23CB5 — both wrong: 沿 is 几 over
# 口 and 𣲵 is 口 over 八, as the page itself shows (the 𣲵 entry's head character one band on and both small 𣲵 of that entry).
pkg2937 = SIM/'packages'/'p2937-0'/'preview.ttf'; tb = fb[(2937, 0)]['box']
row_of([tok(2937),
       zcrop(2937, *HEAD2937, 3, '同頁 𣲵 條的字頭（大字，第 5 帶中線行 18–19）\n右半：口上八下（×3）', grid=False),
       zcrop(2937, l_, t_+23*ch_, l_+cw_, t_+24*ch_, 6, '@2937 兩行下的「沿」\n（×6，網格＝5 像素）'),
       glyph_panel('𣲵 U+23CB5（plane2）\n口上八下——複核時誤當成本字', P2, 0x23CB5, UH, 70),
       glyph_panel('沿 U+6CBF（plane0）\n右半几上口下——第一輪誤當成本字', P0, 0x6CBF, UH, 70)]
      + ([glyph_panel('模擬字形 ⿰氵⿱八口\n（Unicode 未收，另補一字）', pkg2937, 0xE000, UH, 70)] if pkg2937.exists() else []), OUT/'user-2937.jpg', 92)
row_of([zcrop(2937, *HEAD2937, 3, '同頁 𣲵 條的字頭（大字）\n右半：口上八下（×3）', grid=False),
       zcrop(2937, 550, 818, 660, 921, 5, '𣲵 條小字「𣲵水出焉」\n（第 6 帶左小列第 2 行）口上八下（×5）', grid=False),
       zcrop(2937, 550, 1273, 660, 1376, 5, '𣲵 條小字「𣲵音枳」\n（第 6 帶左小列第 7 行）口上八下（×5）', grid=False),
       zcrop(2937, tb[0]-5, tb[1]-5, tb[2]+5, tb[3]+5, 5, '本字 〈氵㕣〉\n（第 4 帶左小列第 22 行）右半：八上口下（×5）', grid=False),
       zcrop(2937, l_, t_+23*ch_, l_+cw_, t_+24*ch_, 5, '沿（本字兩行下）\n右半：几上口下（×5）', grid=False)], OUT/'head-2937.jpg', 92)
# @1708, fifth round (found while cutting the verify crops for the real replenishment): the token is 丸 left, 弓 right. The survey had
# recorded the site's 〈丸下弓〉 as ⿱丸弓 and read the head character as 丸 left, 弓 right. The page shows the head character (large,
# on the midline of band 7) as 弓 left, 丸 right — the mirror image of the token, and what the project font draws for U+223AB.
pkg1708 = SIM/'packages'/'p1708-0'/'preview.ttf'
row_of([tok(1708, 7),
       ref(1708, 6, 0.0, 1.0, 7.7, 10.3, '原刻字頭 𢎫\n（大字，第 7 帶中線行 9–10）：弓左丸右'),
       glyph_panel('𢎫 U+223AB（plane2）\n⿰弓丸——同原刻字頭', P2, 0x223AB, UH, 70),
       glyph_panel('丸 U+4E38（plane0）', P0, 0x4E38, UH, 70), glyph_panel('弓 U+5F13（plane0）', P0, 0x5F13, UH, 70)]
      + ([glyph_panel('模擬字形 ⿰丸弓\n（Unicode 未收，另補一字）', pkg1708, 0xE000, UH, 70)] if pkg1708.exists() else []), OUT/'corrected-1708-arrangement.jpg', 92)
print(len(R), 'blind images,', len(rows_img), 'pass-2 images,', len(AUDIT), 'corrected,', 7, 'user-round figures, head-2937.jpg, corrected-1708-arrangement.jpg')
