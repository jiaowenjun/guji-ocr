"""Simulated repair, step 4: review material.
Per placeholder: a card with [labels | original print cell | simulated glyph | original column strip | rendered column strip],
then contact sheets, per-target print|glyph pairs and review.html (index table, filter by class, diffs shown with visible U+E7xx marks;
it links the cards relatively, so it has to stay in the evidence folder).
Rendered strips use the DISPOSABLE font copies (sim plane0 with PUA glyphs, sim plane2 with standard codepoints) plus the
production planef font, in the same stack order the preview app uses for small text (GujiPlane0, GujiPlane2, GujiPlaneF)."""
import sys, json, html, re
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = Path(sys.argv[1]); RUN = Path(sys.argv[2]); SIM = Path(sys.argv[3]); OUT = Path(sys.argv[4])
(OUT/'cards').mkdir(parents=True, exist_ok=True); (OUT/'sheets').mkdir(exist_ok=True); (OUT/'glyphs').mkdir(exist_ok=True)
R = json.load(open(EVID/'tokens.json'))
PI = json.load(open(SIM/'patch-index.json'))
compose = {t['key']: t for t in json.load(open(RUN/'compose.json'))}
fb = {(b['page'], b['k']): b for b in json.load(open(EVID/'final_boxes.json'))}
grids = {int(k): v for k, v in json.load(open(EVID/'grids.json')).items()}
PROD = REPO/'apps/guji-preview-grid/public/fonts'
# small-text stack of the preview app (apps/guji-preview-grid/src/index.css: GujiPlane0, GujiPlane2, GujiPlaneF); large is only for labels
STACK = [('plane0 模擬副本', SIM/'fonts/guji-plane0.ttf'), ('plane2 模擬副本', SIM/'fonts/guji-plane2.ttf'), ('planef 正式', PROD/'guji-planef.ttf')]
LABEL = STACK + [('large 正式', PROD/'guji-large.ttf')]
_cmaps = {}
def cmap(path):
    if path not in _cmaps: _cmaps[path] = TTFont(str(path), lazy=True, fontNumber=0).getBestCmap()
    return _cmaps[path]
HAN_PATH = Path('/System/Library/Fonts/Hiragino Sans GB.ttc'); HAN_CMAP = cmap(HAN_PATH)
_fonts = {}
def font_at(path, size):
    if (path, size) not in _fonts: _fonts[(path, size)] = ImageFont.truetype(str(path), size)
    return _fonts[(path, size)]
def inv(im): return Image.eval(im, lambda v: 255-v)
def render_char(ch, size, stack=STACK):
    """-> (L-mode glyph image on white, cropped with a margin, font label) or None"""
    for name, path in stack:
        if ord(ch) in cmap(path):
            f = font_at(path, size); im = Image.new('L', (size*2, size*2), 255)
            ImageDraw.Draw(im).text((size, size), ch, font=f, fill=0, anchor='mm')
            bb = im.point(lambda v: 255 if v < 200 else 0).getbbox()
            if bb is None: return None
            return im.crop((max(0, bb[0]-4), max(0, bb[1]-4), min(im.width, bb[2]+4), min(im.height, bb[3]+4))), name
    return None
def paste_glyph(canvas, gi, cx, cy):
    canvas.paste(gi[0].convert('RGB'), (cx-gi[0].width//2, cy-gi[0].height//2), inv(gi[0]))
HAN = ImageFont.truetype(str(HAN_PATH), 22); HAN_S = ImageFont.truetype(str(HAN_PATH), 18); HAN_T = ImageFont.truetype(str(HAN_PATH), 26)
GREY = (70, 70, 70); LIGHT = (120, 120, 120); RED = (170, 0, 0); GREEN = (0, 110, 0); BLUE = (0, 0, 160); AMBER = (160, 90, 0)
def draw_text(d, xy, s, font=HAN, fill=(0, 0, 0)):
    """per-character font fallback: Hiragino first, then the project stack (so PUA / Ext glyphs show)"""
    x, y = xy
    for ch in s:
        f = font
        if 0x2E80 <= ord(ch) < 0x3000 or ord(ch) > 0xFFFF or 0xE000 <= ord(ch) <= 0xF8FF or ord(ch) not in HAN_CMAP:   # IDS operators, Ext / PUA: project fonts first
            for name, path in LABEL:
                if ord(ch) in cmap(path): f = font_at(path, font.size); break
        d.text((x, y), ch, font=f, fill=fill); x += f.getlength(ch)
    return x
def wrap(s, n):
    """fill lines up to n display units (CJK 1, ASCII 0.55) without splitting ASCII runs"""
    toks = re.findall(r'[A-Za-z0-9+._:/\-]+|.', s); lines, cur, w = [], '', 0.0
    for tk in toks:
        tw = sum(0.55 if ord(c) < 0x2000 else 1 for c in tk)
        if w+tw > n and cur: lines.append(cur); cur, w = '', 0.0
        cur += tk; w += tw
    return lines+[cur] if cur else lines
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sim_ids import ids_read, parts_txt, vis
CAT_TXT = {'A': 'A 不是生僻字 → 改回普通文字', 'B': 'B Unicode 已收 → 只換碼位（正式字體已有字形）',
           'C': 'C Unicode 已收 → 模擬補錄進 plane2 副本', 'D': 'D Unicode 未收 → 模擬補錄進 plane0 副本（私有區）'}
tokens = []
for r in R:
    if r['category'] == 'A': continue      # user's ruling (2026-12-04): @2494 holds no rare character — left untouched, nothing to review
    cands = [e for e in PI['replacements'] if e['page'] == r['page'] and e['before'] == r['token']]
    tokens.append((r, cands[r['occurrence']] if r['occurrence'] < len(cands) else cands[0]))
CS = 60; K = 4
def render_cell(dr, rend, c, W, y, size=None):
    if c in '* ': return
    gi = render_char(c, size or int(CS*0.92))
    if gi: paste_glyph(rend, gi, W//2, y+CS//2)
    else: dr.text((W//2, y+CS//2), '?', font=HAN, fill=(180, 0, 0), anchor='mm')
STRIP = set('。，；·":：、《》─')          # GUJI_PROFILE.stripPunct: 不占格的标点（应用清洗口径，apps/guji-preview-grid/src/ir/types.ts）
LW = 660; BW = 300; GW = 396; SZS = (64, 40, 28); WRAP = 34
# Second-round rulings (2026-12-04): the described form and the encoded character with the same parts are two different characters —
# never merged; the thumbnail of that character is shown for comparison only. The other such characters are still the user's call.
RULED = {762: '用戶已定是另一個字，不混同', 775: '用戶已定是另一個字，不混同', 2289: '用戶已定是左右式，不取半包圍的 㦴，另補一字', 2937: '用戶已定不是 𣲵：本字八上口下，𣲵 口上八下'}
cards = []
for r, e in tokens:
    page = r['page']; b = fb[(page, r['occurrence'])]; g = grids[page]
    im = Image.open(g['image']).convert('RGB')
    l, t_, rr, bb_ = g['bands'][b['band']]; cw = (rr-l)/2; chh = (bb_-t_)/24
    x0, y0, x1, y1 = b['box']
    crop = im.crop((int(x0-6), int(y0-6), int(x1+6), int(y1+6)))
    rows = r['row'] if isinstance(r['row'], list) else [r['row'], r['row']]
    col = 0 if r['small_column'] == '左' else 1
    ncells = rows[1]-rows[0]+1
    r0 = max(0, rows[0]-K); r1 = min(24, rows[1]+1+K)
    sx0 = l + col*cw; sx1 = l + (col+1)*cw
    strip = im.crop((int(sx0), int(t_+r0*chh), int(sx1), int(t_+r1*chh)))
    sc = CS/strip.width
    strip = strip.resize((int(strip.width*sc), int(strip.height*sc)), Image.LANCZOS)
    d0 = ImageDraw.Draw(strip)
    d0.rectangle([(x0-sx0)*sc-2, (y0-(t_+r0*chh))*sc-2, (x1-sx0)*sc+2, (y1-(t_+r0*chh))*sc+2], outline=(220, 0, 0), width=4)
    # rendered strip from the patched line
    lines = (SIM/'annotations'/f'{page:04d}.gj').read_text(encoding='utf-8').split('\n')
    ln = lines[e['line']-1]; a = e['column']-1; new = e['after']
    pre = ln[max(0, a-K):a]; post = ln[a+len(new):a+len(new)+K]
    cut = post.find('//')
    if cut >= 0: post = post[:cut]
    pre = re.sub(r'//.*$', '', pre)
    pre = ''.join(c for c in pre if c not in STRIP); post = ''.join(c for c in post if c not in STRIP)
    W = CS
    top_pad = max(0, (rows[0]-r0) - len(pre))           # same offset from the top as in the original strip
    H = CS*(top_pad+len(pre)+ncells+len(post))
    rend = Image.new('RGB', (W, H), (250, 246, 236)); dr = ImageDraw.Draw(rend); y = CS*top_pad
    for c in pre: render_cell(dr, rend, c, W, y); y += CS
    yb = y
    for c in new: render_cell(dr, rend, c, W, y); y += CS
    dr.rectangle([2, yb+2, W-2, y-2], outline=(220, 0, 0), width=4)
    for c in post: render_cell(dr, rend, c, W, y); y += CS
    # ---- card ----
    CH_ = max(700, 26+max(H, strip.height)+34)
    CW = LW+(BW+20)+GW+20+strip.width+24+rend.width+20
    card = Image.new('RGB', (CW, CH_), 'white'); d = ImageDraw.Draw(card)
    x1b, x2b = LW, LW+(BW+20); xs = x2b+GW+20
    y = 14
    pos = r['position'].replace('（一大字格）', '')
    draw_text(d, (16, y), f"@{page}  {pos}", HAN_T); y += 40
    draw_text(d, (16, y), f".gj L{r['line']} 第 {r['column']} 字　所屬字頭 {r.get('head_char') or ''}（@{r.get('head_page')}）", HAN_S, GREY); y += 30
    draw_text(d, (16, y), CAT_TXT[e['category']], HAN, RED if e['category'] in ('C', 'D') else GREEN); y += 34
    if e['category'] == 'D': rep = f"{r['token']} → 建議私有區 {e['codepoint']}（字位待定）"
    elif e['category'] == 'A': rep = f"{r['token']} → {e['after']}（去掉括號）"
    else: rep = f"{r['token']} → {e['after']} {e['codepoint']}"
    draw_text(d, (16, y), rep, HAN_T, BLUE); y += 40
    reading = ids_read(r['ids_print'] or '')
    draw_text(d, (16, y), f"IDS  {r['ids_print'] or '—'}" + (f"　{reading}" if reading else ''), HAN); y += 30
    comps = '　'.join(f"{c['char']} {c['codepoint']}（{c['font'].replace('guji-','').replace('.ttf','') if c['font'] else '無'}）" for c in r.get('components', []))
    for w in wrap('部件  ' + comps if comps else '', WRAP): draw_text(d, (16, y), w, HAN_S, GREY); y += 26
    for w in wrap('原刻  ' + (r['note'] or '—'), WRAP): draw_text(d, (16, y), w, HAN_S, GREY); y += 26
    t = next((t for t in compose.values() if t['code'] == e['codepoint']), None)
    if t:
        for w in wrap('模擬組合  ' + parts_txt(t), WRAP): draw_text(d, (16, y), w, HAN_S, GREY); y += 26
        for w in wrap('構字器提示  ' + ('；'.join(t['warnings']) or '無'), WRAP): draw_text(d, (16, y), w, HAN_S, AMBER); y += 26
    draw_text(d, (16, CH_-28), '左：資訊　中左：原圖字格　中右：模擬補錄後的字體字形（下排為 64／40／28 px，旁置同字體的「亨」對照）　右：原圖直條｜修復後渲染', HAN_S, LIGHT)
    sc = BW/crop.height; c2 = crop.resize((int(crop.width*sc), BW), Image.LANCZOS); card.paste(c2, (x1b+(BW-c2.width)//2, 20))
    d.rectangle([x1b, 20, x1b+BW, 20+BW], outline=(200, 200, 200)); draw_text(d, (x1b, 326), '原圖字格', HAN_S, GREY)
    d.rectangle([x2b, 20, x2b+BW, 20+BW], outline=(200, 200, 200))
    gi = None
    if e['category'] == 'A':
        yy = 20+(BW-100*len(new))//2
        for c in new:
            g3 = render_char(c, 100)
            if g3:
                g3 = g3[0].resize((100, 100), Image.LANCZOS); card.paste(g3.convert('RGB'), (x2b+(BW-100)//2, yy), inv(g3))
            yy += 100
        draw_text(d, (x2b, 326), '普通文字：不需字形', HAN_S, LIGHT)
    else:
        gi = render_char(new, 240)
        if gi:
            g2 = gi[0]; sc = BW/max(g2.size); g2 = g2.resize((int(g2.width*sc), int(g2.height*sc)), Image.LANCZOS)
            card.paste(g2.convert('RGB'), (x2b+(BW-g2.width)//2, 20+(BW-g2.height)//2))
            draw_text(d, (x2b, 326), (f"正式字體的字形（未改；{gi[1].replace(' 模擬副本', '')}）" if e['category'] == 'B' else f"模擬字形（{gi[1]}）"), HAN_S, GREY)
            xx = x2b
            for sz in SZS:
                g4 = render_char(new, sz); ref = render_char('亨', sz)
                if g4 and ref:
                    paste_glyph(card, g4, xx+sz//2+2, 20+BW+30+35); paste_glyph(card, ref, xx+sz+14+sz//2+2, 20+BW+30+35)
                    d.line([(xx+2*sz+28, 20+BW+26), (xx+2*sz+28, 20+BW+104)], fill=(225, 225, 225))
                xx += 2*sz+44
        else:
            draw_text(d, (x2b, 160), '（字體副本裡沒有這個字形）', HAN_S, (180, 0, 0))
    alt = None
    if e['category'] == 'D' and r.get('alt_codepoint'):
        alt = chr(int(r['alt_codepoint'][2:], 16)); ga = render_char(alt, 100)
        if ga: paste_glyph(card, ga, x2b+52, 20+BW+150+52)
        alt_ids = '；'.join(dict.fromkeys(x.strip() for x in (r.get('alt_ids') or '').split(';')))   # the survey data repeats an identical IDS
        alt_read = ids_read(alt_ids) or alt_ids
        cov = '、'.join(k for k, v in (r.get('alt_coverage') or {}).items() if v) or '無'
        d.rectangle([x2b+2, 20+BW+150+2, x2b+102, 20+BW+150+102], outline=(200, 200, 200))
        yy = 20+BW+150
        draw_text(d, (x2b+116, yy), '排列不同的已編碼字', HAN, GREY); yy += 28
        draw_text(d, (x2b+116, yy), f"{alt} {r['alt_codepoint']}", HAN, GREY); yy += 28
        for w in wrap(alt_read + f"（小字字體已有字形：{cov}）", 15): draw_text(d, (x2b+116, yy), w, HAN_S, GREY); yy += 24
        draw_text(d, (x2b+116, yy), 'IDS 取自 CHISE，字形以縮圖為準', HAN_S, LIGHT); yy += 24
        for w in wrap(RULED[page] + '；縮圖只作對照' if page in RULED else '逕用則不必補錄', 15): draw_text(d, (x2b+116, yy), w, HAN_S, LIGHT); yy += 24
    draw_text(d, (xs, 2), '原圖直條', HAN_S, GREY); draw_text(d, (xs+strip.width+24, 2), '修復後渲染', HAN_S, GREY)
    card.paste(strip, (xs, 26)); card.paste(rend, (xs+strip.width+24, 26))
    if e['category'] != 'A' and gi:      # print cell | glyph pair for the report table
        S2 = 150; pair = Image.new('RGB', (2*S2+10, S2), 'white')
        c3 = crop.copy(); sc = S2/max(c3.size); c3 = c3.resize((int(c3.width*sc), int(c3.height*sc)), Image.LANCZOS); pair.paste(c3, ((S2-c3.width)//2, (S2-c3.height)//2))
        g5 = render_char(new, 200)[0]; sc = S2/max(g5.size); g5 = g5.resize((int(g5.width*sc), int(g5.height*sc)), Image.LANCZOS)
        pair.paste(g5.convert('RGB'), (S2+10+(S2-g5.width)//2, (S2-g5.height)//2), inv(g5)); pair.save(OUT/'glyphs'/f"p{page}-{r['occurrence']}.png")
    name = f"card-{page:04d}-{r['occurrence']}.jpg"
    card.save(OUT/'cards'/name, quality=93, subsampling=0)      # Song hairlines break up with chroma subsampling
    cards.append(dict(name=name, page=page, occurrence=r['occurrence'], category=e['category'], token=r['token'], after=e['after'], codepoint=e['codepoint'], ids=r['ids_print'],
                      ids_read=reading, position=r['position'], line=r['line'], column=e['column'], note=r['note'], head=r.get('head_char'), head_page=r.get('head_page'),
                      font=(gi[1].replace(' 模擬副本', ' 正式（未改）') if gi and e['category'] == 'B' else (gi[1] if gi else None)),
                      alt=(None if not alt else dict(char=alt, codepoint=r['alt_codepoint'], ids=alt_ids, read=alt_read, coverage=cov, ruling=RULED.get(page)))))
json.dump(cards, open(OUT/'cards.json', 'w'), ensure_ascii=False, indent=1)
# ---- contact sheets: crop | glyph, 5 per row ----
S = 240
for si in range(0, len(tokens), 15):
    chunk = tokens[si:si+15]; cols = 5; rows_ = (len(chunk)+cols-1)//cols
    sheet = Image.new('RGB', (cols*(2*S+40), rows_*(S+80)), 'white'); d = ImageDraw.Draw(sheet)
    for i, (r, e) in enumerate(chunk):
        cx = (i % cols)*(2*S+40)+10; cy = (i//cols)*(S+80)+10
        b = fb[(r['page'], r['occurrence'])]; im = Image.open(grids[r['page']]['image']).convert('RGB'); x0, y0, x1, y1 = b['box']
        crop = im.crop((int(x0-6), int(y0-6), int(x1+6), int(y1+6))); sc = S/max(crop.size); crop = crop.resize((int(crop.width*sc), int(crop.height*sc)), Image.LANCZOS)
        sheet.paste(crop, (cx+(S-crop.width)//2, cy+50+(S-crop.height)//2))
        gi = render_char(e['after'], 300) if e['category'] != 'A' else None
        if gi:
            g2 = gi[0]; sc = S/max(g2.size); g2 = g2.resize((int(g2.width*sc), int(g2.height*sc)), Image.LANCZOS); sheet.paste(g2.convert('RGB'), (cx+S+20+(S-g2.width)//2, cy+50+(S-g2.height)//2), inv(g2))
        draw_text(d, (cx, cy), f"@{r['page']}  {r['token']} → {vis(e['after'])}", HAN)
        draw_text(d, (cx, cy+26), f"{e['category']}  {e['codepoint'] or '普通文字'}  {r['ids_print'] or ''}", HAN, RED if e['category'] in ('C', 'D') else GREEN)
        d.line([(cx+S+10, cy+40), (cx+S+10, cy+50+S)], fill=(200, 200, 200))
    sheet.save(OUT/'sheets'/f'contact-{si//15+1}.jpg', quality=93, subsampling=0)
# ---- self-contained review page ----
order = {'D': 0, 'C': 1, 'B': 2, 'A': 3}
n = {k: sum(1 for c in cards if c['category'] == k) for k in 'DCBA'}
def alt_txt(c):
    if not c['alt']: return ''
    return f"<br><span class=\"note\">排列不同的已編碼字 <code>{c['alt']['char']}</code> <code>{c['alt']['codepoint']}</code> IDS <code class=\"ids\">{html.escape(c['alt']['ids'] or '')}</code>（{html.escape(c['alt']['read'] or '')}；小字字體已有字形：{html.escape(c['alt']['coverage'])}）——{(html.escape(c['alt']['ruling']) + '；縮圖只作對照') if c['alt'].get('ruling') else '逕用則不必補錄'}。IDS 取自 CHISE，字形以卡片縮圖為準。</span>"
index_rows, cards_html = [], []
for c in sorted(cards, key=lambda c: (order[c['category']], c['page'], c['occurrence'])):
    cid = f"p{c['page']}-{c['occurrence']}"
    dp = SIM/'diffs'/f"{c['page']:04d}.diff"; diff = '\n'.join(l.rstrip() for l in vis(dp.read_text(encoding='utf-8')).split('\n')) if dp.exists() else ''   # context lines of an empty .gj line are a lone space
    index_rows.append(f"<tr><td><a href=\"#{cid}\">@{c['page']}</a></td><td>L{c['line']} 第 {c['column']} 字</td><td class=\"cat {c['category']}\">{c['category']}</td>"
                      f"<td><code>{html.escape(c['token'])}</code></td><td><code>{html.escape(vis(c['after']))}</code> <code>{c['codepoint'] or '普通文字'}</code></td>"
                      f"<td class=\"ids\">{html.escape(c['ids'] or '—')}</td><td>{html.escape(c['ids_read'] or '')}</td><td>{html.escape(c['head'] or '')}</td></tr>")
    cards_html.append(f'''<section class="card" id="{cid}" data-cat="{c['category']}"><img loading="lazy" src="cards/{c['name']}" alt="@{c['page']}">
<div class="meta"><b>@{c['page']}</b> L{c['line']} 第 {c['column']} 字 · {html.escape(c['position'])} · 字頭 {html.escape(c['head'] or '')}（@{c['head_page']}）<br>
<span class="cat {c['category']}">{CAT_TXT[c['category']]}</span> · 字形取自 {html.escape(c['font'] or '—')}<br>
<code>{html.escape(c['token'])}</code> → <code>{html.escape(vis(c['after']))}</code> <code>{html.escape(c['codepoint'] or '')}</code> · IDS <code class="ids">{html.escape(c['ids'] or '')}</code>{('　' + html.escape(c['ids_read'])) if c['ids_read'] else ''}<br>
<span class="note">{html.escape(c['note'] or '')}</span>{alt_txt(c)}</div>
<details><summary>.gj 改動（{c['page']:04d}.diff，私有區字形寫作 ⟨E7xx⟩）</summary><pre>{html.escape(diff)}</pre></details></section>''')
page = f'''<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>草稿頁描述式生僻字：模擬補錄與修復審核</title>
<style>body{{font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;margin:0;background:#f4f2ee;color:#222}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:10px 18px;z-index:2;font-size:14px}}
button{{margin-right:8px;padding:6px 12px;border:1px solid #bbb;background:#fff;border-radius:6px;cursor:pointer}} button.on{{background:#333;color:#fff}}
.note-block{{font-size:13px;color:#444;background:#fbf8ee;border:1px solid #e6dcc0;border-radius:6px;padding:8px 12px;margin:10px 18px 0;line-height:1.6}}
table{{border-collapse:collapse;background:#fff;margin:12px 18px;font-size:13px}} th,td{{border:1px solid #ddd;padding:3px 8px;text-align:left;white-space:nowrap}} th{{background:#f3f1ec}}
.card{{background:#fff;margin:14px 18px;padding:10px;border-radius:8px;box-shadow:0 1px 4px rgba(0,0,0,.08);scroll-margin-top:96px}} .card img{{width:100%;max-width:1500px;display:block}}
.meta{{font-size:14px;line-height:1.7;margin-top:6px}} .cat{{font-weight:600}} .cat.D,.cat.C{{color:#a00}} .cat.B{{color:#080}} .cat.A{{color:#555}}
code{{background:#f1efe9;padding:1px 5px;border-radius:4px}} .ids{{font-size:17px}} .note{{color:#666}} pre{{font-size:12px;background:#f7f7f7;padding:8px;overflow:auto}}
.hidden{{display:none}}</style></head><body>
<header><b>模擬補錄與修復審核</b>（只讀模擬：未改正式字體、PUA 註冊表與正文）<br><br>
<button class="on" data-f="all">全部 {len(cards)}</button><button data-f="D">D 未收→私有區 {n['D']}</button>
<button data-f="C">C 已收→plane2 {n['C']}</button><button data-f="B">B 只換碼位 {n['B']}</button></header>
<div class="note-block"><b>每張卡</b>：左＝資訊；中左＝原圖字格；中右＝模擬補錄後的字體字形（下排是 64／40／28 px 的實際小字尺寸，旁置同字體的「亨」對照筆畫粗細）；右＝原圖該小列（上下各四格）｜修復後以模擬字體渲染的同一行，紅框是該字。<br>
<b>D／C 的字形是粗組合候選</b>：IDS 構字器的預設布局（@1978 的包圍結構以字體自己的 𢧔 為類比字拼出），沒有做補錄規範 v2 的檢查點 A／B、取件清點與小字號審閱，只供核對結構與修復位置，不是正式字形。<b>私有區字位 E720 起是建議</b>，待您定。</div>
<table><tr><th>頁</th><th>.gj 位置</th><th>類</th><th>描述式</th><th>替換為</th><th>IDS</th><th>讀法</th><th>字頭</th></tr>{''.join(index_rows)}</table>
{''.join(cards_html)}
<script>document.querySelectorAll('button[data-f]').forEach(b=>b.onclick=()=>{{document.querySelectorAll('button').forEach(x=>x.classList.remove('on'));b.classList.add('on');
document.querySelectorAll('.card').forEach(c=>c.classList.toggle('hidden',b.dataset.f!=='all'&&c.dataset.cat!==b.dataset.f));}});</script></body></html>'''
(OUT/'review.html').write_text(page, encoding='utf-8')
print(len(cards), 'cards;', len(list((OUT/'sheets').glob('*.jpg'))), 'contact sheets; review.html', (OUT/'review.html').stat().st_size//1024, 'KB')
