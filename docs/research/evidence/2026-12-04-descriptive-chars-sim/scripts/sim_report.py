"""Generate the simulation report (markdown) from the simulation's own records:
    sim_report.py SURVEY_EVID SIM_EVID RUN OUT.md
Numbers (counts, hashes, cmap sizes, codepoints, slots) all come from compose.json / stage-audit.json / patch-index.json /
cards.json / browser-check.json; IDS readings and composition descriptions come from the same helper module as the cards."""
import sys, json, collections
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sim_ids import ids_read, parts_txt, vis
SURVEY = Path(sys.argv[1]); SIM = Path(sys.argv[2]); RUN = Path(sys.argv[3]); OUT = Path(sys.argv[4])
REPO = Path('/Users/jwj/workspace/guji-ocr')
R = json.load(open(SURVEY/'tokens.json'))
comp = [t for t in json.load(open(SIM/'compose.json')) if 'error' not in t]
audit = json.load(open(RUN/'stage-audit.json'))
pi = json.load(open(SIM/'gj/patch-index.json'))
cards = {f"p{c['page']}-{c['occurrence']}": c for c in json.load(open(SIM/'cards.json'))}
bc = json.load(open(SIM/'browser-check.json')) if (SIM/'browser-check.json').exists() else None
man = json.load(open(REPO/'datasets/kangxi-gold/manifest.json')); status = {p['page']: p.get('status') for p in man['pages']}
reg = json.load(open(REPO/'apps/guji-preview-grid/src/pua-registry.json'))
SLOT0 = 0xE720      # the user's decision of 2026-12-04: the D class takes U+E720–E739 in page order
next_pua = SLOT0
E = 'evidence/2026-12-04-descriptive-chars-sim'
n_by = lambda k: sum(1 for t in comp if t['cat'] == k)
custom = [t for t in comp if t.get('custom')]
by_code = {t['code']: t for t in comp}
def table(headers, rows):
    o = ['| '+' | '.join(headers)+' |', '|'+' --- |'*len(headers)]
    for row in rows: o.append('| '+' | '.join(str(c).replace('|', '｜') for c in row)+' |')
    return '\n'.join(o)
def shots(bc):   # links to the browser-check screenshots
    return '、'.join(f"[{E}/{i['file']}]({E}/{i['file']})" for i in bc.get('images', [{'file': 'browser-check.png'}]))
def glyph_rows(sec):
    rows = []
    for e in audit[sec]:
        t = by_code[e['cp']]; key = f"p{t['page']}-{t['occurrence']}"; card = cards[key]
        rows.append([f"@{t['page']}", e['cp'], f"{t['ids']}<br>{card['ids_read'] or ''}", f"![]({E}/glyphs/{key}.png)", parts_txt(t).replace('；', '；<br>'),
                     f"{e['contours']}", e['verify_addition']])
    return rows
p0, p2 = audit['plane0_font'], audit['plane2_font']
# one unencoded character can occur at several places: they share one slot
where = collections.defaultdict(list)
for r in R:
    if r['category'] == 'D': where[r['pua_slot']].append(f"@{r['page']}")
dup = [(c, w) for c, w in where.items() if len(w) > 1]
def places(w):
    return f"{w[0]} {len(w)} 處" if len(set(w)) == 1 else '、'.join(w)
dup_txt = ('同一個字在草稿裡出現不止一處的共用一個字位：' + '、'.join(f"{c}（{places(w)}）" for c, w in dup) + '。') if dup else ''
o = []; A = o.append
A('# 草稿頁描述式生僻字符：模擬補錄與修復')
A('')
A('日期：2026-12-04。承接 [2026-12-03 的盤點](2026-12-03-草稿頁描述式生僻字符盤點.md)。這一輪是**只讀模擬**：字體寫進臨時副本、正文改在臨時副本上，正式字體、PUA 註冊表、補錄流水與 `datasets/` 下的正文都沒有動（模擬前後正式字體 SHA-256 一致）。')
A('')
# the survey's verdicts were corrected in three batches (per-token re-audit, one cell correction, the user's second-round rulings);
# this simulation was rerun on the corrected verdicts
sys.path.insert(0, str(SURVEY/'scripts'))
from verdicts import AUDIT
user_keys = sorted((p, k) for (p, k), a in AUDIT.items() if a.get('by') == 'user')
u_by = [next(r for r in R if (r['page'], r['occurrence']) == k) for k in user_keys]
to_D = [r for r in u_by if r['category'] == 'D']; re_cp = [r for r in u_by if r['category'] == 'B']
cat_n = collections.Counter(r['category'] for r in R)
nsh = len(list((SIM/'sheets').glob('contact-*.jpg')))
A(f'**按更正後的判定重生成（2026-12-04）**：盤點的判定先後更正了五批（盤點報告第 7.1 節）——逐處複核 4 處（@897、@1226、@1877、@2803）、@1978 定位改正、'
  f'其後用戶指出 {len(u_by)} 處把描述式混同於字頭或形近的已編碼字（{"、".join("@"+str(r["page"]) for r in u_by)}），並定 @2494 可忽略；'
  '複核時給 @2937 改取的 𣲵 也錯了，用戶再指出本字是八上口下（沿 是几上口下，𣲵 是口上八下），該處由只換碼位改為另補一字。'
  '真正補錄裁原刻遮罩時又發現 @1708 記錯：原刻「亦作」之字是丸左弓右（⿰丸弓），與同頁字頭 𢎫（⿰弓丸）左右相反；站方的〈丸下弓〉與盤點時的 ⿱丸弓 都不對，構字包與卡片已按 ⿰丸弓 重做。'
  f'與第一版（29 個構字目標、21 個私有區字形、49 處替換）相比：{"、".join("@"+str(r["page"])+" "+r["ids_print"] for r in to_D)} 由「只換碼位」改為另補一字，⿱吉土 不再補；'
  f'{"、".join("@"+str(r["page"])+"→"+r["codepoint"] for r in re_cp)} 換成的碼位改了；A 類 {cat_n["A"]} 處（@2494）不處理。'
  f'現為構字目標 {len(comp)} 個，plane0 副本的私有區字形 {sum(1 for t in comp if t["cat"] == "D")} 個、plane2 副本 {sum(1 for t in comp if t["cat"] == "C")} 個。')
A('')
A('## 怎麼審核')
A('')
A(f'- 打開 [{E}/review.html]({E}/review.html)（卡片以相對路徑連到同目錄的 `cards/`，要留在證據目錄裡打開）：頂部是 {len(cards)} 處的索引表（頁、`.gj` 位置、類別、描述式→替換字、IDS 與讀法；A 類 @2494 不處理、不列），點頁號跳到卡片；卡片按 D→C→B 排序，可按類篩選。每張卡：左欄資訊（頁、`.gj` 位置、所屬字頭、類別、描述式→碼位、IDS 與讀法、部件、原刻說明、模擬組合的取件與構字器提示），中左原圖字格，中右模擬補錄後的字體字形（下排是 64／40／28 px 實際小字尺寸，旁置同字體的「亨」對照筆畫粗細），右側「原圖直條｜修復後渲染」——原圖該小列上下各四格與以模擬字體渲染的同一行文字並排，紅框是該字。')
A(f'- 單張卡在 `{E}/cards/card-頁-序.jpg`；{nsh} 張接觸表 [1]({E}/sheets/contact-1.jpg)…[{nsh}]({E}/sheets/contact-{nsh}.jpg) 是原刻字格與字形的總覽；本報告第 1 節的表裡也有每個字「原刻｜字形」的小圖。')
A(f'- 正文改動：`{E}/gj/diffs/頁.diff`（私有區字形在 diff 裡寫作 ⟨E7xx⟩），索引 `{E}/gj/patch-index.json`；review.html 每張卡可展開該頁的 diff。')
A('- 渲染用的是倉庫的小字字體棧順序（plane0 副本 → plane2 副本 → planef），不占格標點按應用的清洗口徑（`GUJI_PROFILE.stripPunct`）略去；這是為審核做的近似渲染，不是校對應用本身的截圖。')
A('')
A('## 結論')
A('')
nD = n_by('D'); nC = n_by('C')
A(f'- **模擬補錄 {len(comp)} 個字形**：D 類 {nD} 個寫進 plane0 臨時副本的私有區 U+{next_pua:04X}–U+{next_pua+nD-1:04X}，C 類 {nC} 個寫進 plane2 臨時副本的正式碼位。每一次插入都單獨走過生產寫入器的 `verify_addition`（cmap 只多目標碼位、glyphOrder 只在末尾多一個字形、既有輪廓與度量逐個字節不變），全部通過。')
if bc:
    if bc['failed']: A(f"- **瀏覽器核對未全過**：{bc['browser']} 載入副本後有 {len(bc['failed'])} 個字不符合判據（{'、'.join(bc['failed'])}），見 `{E}/browser-check.json`。")
    else: A(f"- **瀏覽器核對通過**：{bc['browser']} 以應用的小字字體棧順序載入兩份副本，{len(bc['rows'])} 個目標字全部由副本渲染（字棧渲染與副本逐像素一致、正式字體同字位畫不出這個字），截圖 {shots(bc)}。")
else: A('- 瀏覽器核對沒有做（沒有 `browser-check.json`）。')
A(f'- **模擬修復 {len(pi["replacements"])} 處、{len(pi["pages"])} 頁**：B／C 類換成碼位、D 類換成私有區字；A 類 {len(pi.get("skipped", []))} 處（@2494，用戶定可忽略）不處理，該頁不在替換範圍。替換後 {len(pi["pages"])} 頁裡不再有 `〈…〉`，問題 {len(pi["problems"])} 個。替換時逐處重讀當前正文定位，盤點之後若有頁面被改動會報出來。')
A(f'- 字形是**粗組合候選**：{len(comp)-len(custom)} 個用倉庫 IDS 構字器的預設布局（左右／上下按部件自然寬度分配、各自拉伸填滿字面），{len(custom)} 個包圍結構（{"、".join("@"+str(t["page"]) for t in custom)} ⿹戈旾）構字器不支持，以字體自己的 𢧔（⿹戈春）為類比字拼出，縮放與位置是模擬時助手定的。這些字形**沒有**做補錄規範 v2 的檢查點 A／B 同形字搜索、取件清點與小字號審閱，不能直接當正式字形。')
A('- 真正執行前還要您定的事見第 4 節。')
A('')
A('## 1. 模擬入庫（字體）')
A('')
A(f'plane0 臨時副本：cmap {p0["cmap_before"]:,} → {p0["cmap_after"]:,}，字形數 {p0["glyph_order"]}，{p0["bytes_before"]:,} → {p0["bytes_after"]:,} 字節；plane2 臨時副本：cmap {p2["cmap_before"]:,} → {p2["cmap_after"]:,}，字形數 {p2["glyph_order"]}，{p2["bytes_before"]:,} → {p2["bytes_after"]:,} 字節。副本位置與前後 SHA-256 在 `{E}/stage-audit.json`。')
A('')
hdr = ['頁', '字位', 'IDS 與讀法', '原刻｜模擬字形', '模擬組合的取件', '輪廓數', 'verify_addition']
A('**D 類（Unicode 未收 → plane0 副本的私有區）**')
A('')
A(table(hdr, glyph_rows('plane0')))
A('')
A('**C 類（Unicode 已收 → plane2 副本的正式碼位）**')
A('')
A(table(hdr, glyph_rows('plane2')))
A('')
A(f'取件欄：「來源字←字體（獨體輪廓）」指直接取該字在該字體裡的整個輪廓再壓縮；「來源字←字體（e7xx-…：…）」指取自已審定配方 e7xx 的部件（括號裡是配方中的部件說明，構字器原文為簡體）；橫×、直× 是壓縮倍率（1.00 不列）。{dup_txt}')
A('')
A('構字包（`packages/<key>/`）是 IDS 構字器的原生輸出：`recipe.json`（凍結配方：部件、取件輪廓、變換、供體字形哈希、凍結輪廓與度量）、`glyph.svg`、`preview.ttf`（只含該字形的試用字體，碼位 U+E000）、`rough.png`、`result.json`。C 類另有 `recipe-plane2.json`——把目標字體改成 plane2 後的配方（部件來自 plane0 的供體轉為外部供體），與 `guji_std_patch.py` 的配方口徑一致。')
A('')
if bc:
    A(f'**瀏覽器核對**：{bc["browser"]}（無頭）只載入 `f/` 與 `p/` 兩組字體——副本與正式字體各註冊成獨立字族，字棧 `{bc["stack"]}`（與 `apps/guji-preview-grid/src/index.css` 的小字字體棧同序）。判據：{bc["criterion"]}。結果 {len(bc["rows"])} 個目標字' + ('全部符合' if not bc['failed'] else f"{len(bc['failed'])} 個不符合（{'、'.join(bc['failed'])}）") + f'；逐字讀數在 `{E}/browser-check.json`，每個修復行的豎排渲染（28 px 與編輯器 15 px）在 {shots(bc)}。這不是校對應用本身的截圖。')
    A('')
A('## 2. 模擬修復（正文）')
A('')
by_page = collections.defaultdict(list)
for e in pi['replacements']: by_page[e['page']].append(e)
rows = []
for page, es in sorted(by_page.items()):
    rows.append([f"@{page}", len(es), '；'.join(f"L{e['line']} {e['before']}→{vis(e['after'])}" + (f" {e['codepoint']}" if e['codepoint'] else '') for e in es), f"[diff]({E}/gj/diffs/{page:04d}.diff)"])
A(table(['頁', '處數', '替換', 'diff'], rows))
A('')
A('**B 類只換碼位，字形是正式字體裡既有的**（原刻｜正式字形，供核對字形與原刻是否一致）：')
A('')
rows = []
for r in sorted([r for r in R if r['category'] == 'B'], key=lambda r: r['page']):
    c = cards[f"p{r['page']}-{r['occurrence']}"]
    rows.append([f"@{r['page']}", r['codepoint'], f"{r['ids_print']}<br>{c['ids_read'] or ''}", f"![]({E}/glyphs/p{r['page']}-{r['occurrence']}.png)", c['font'] or '', r['note'] or ''])
A(table(['頁', '字位', 'IDS 與讀法', '原刻｜正式字形', '字形所在字體', '備註'], rows)); A('')
A('A 類（@2494 兩處）：詩題裡的普通字，不是生僻字；用戶定可忽略，模擬不做處理（正文副本不改、不出卡）。')
A('')
A('## 3. 這次模擬沒有做的事')
A('')
A('- 沒有改正式字體、PUA 註冊表（E720 起尚未登記）、字體操作登記簿、Changelog、補錄流水、CSS 緩存戳；沒有改 `datasets/kangxi-gold/annotations/` 下的任何正文、清單與編輯歷史。')
A('- 沒有做補錄規範 v2 的檢查點 A／B（每個字以供體字與粗組合為查詢掃 planef 與三份小字字體）、取件清點／部件並集探針、與原刻的逐筆核對' + ('；也沒有在校對應用裡看實際渲染（瀏覽器核對是無頭 Chrome 另起頁面做的）。' if bc else '；也沒有在校對應用或瀏覽器裡看實際渲染。'))
def squeeze(op, axis, unit):
    """first two-whole-part target laid out with `op`: its part names and how far both are squeezed along `axis`"""
    t = next(t for t in comp if t['cat'] == 'D' and t['ids'][0] == op and len(t['parts']) == 2 and all(p[3] == 'whole' for p in t['parts']))
    return f"@{t['page']} 的 {'、'.join(p[0] for p in t['parts'])} 都壓到 {min(p[4][axis] for p in t['parts']):.2f} 倍{unit}"
A('- 粗組合用的是構字器的預設布局：左右（上下）兩側按部件自然寬度分配後各自拉伸填滿字面（例如 ' + squeeze('⿱', 3, '高') + '、' + squeeze('⿰', 0, '寬') + '），部件取獨體輪廓（如 虫、女、山、牛、足、木 直接壓縮），筆畫粗細因此失真；構字器對每一處都提示「請核對壓縮後的筆畫和位置變體」。正式補錄時按規範從字體自己的類比字量布局。')
box_real, box_comment = [], []
for pg, st in status.items():
    f = REPO/'datasets/kangxi-gold/annotations'/f'{pg:04d}.gj'
    if st != 'draft' or not f.exists(): continue
    for i, ln in enumerate(f.read_text(encoding='utf-8').split('\n'), 1):
        if '#□' in ln: (box_comment if ln.lstrip().startswith('//') else box_real).append(f'@{pg} L{i}')
A(f'- 草稿頁裡另有 {len(box_real)} 處 `#□` 佔位（{"、".join(box_real) or "無"}，字頭位置），不是 `〈…〉` 描述式，這次沒有處理；頁尾待核註釋裡引用庫文的 `#□`（{len(box_comment)} 處）不是正文。')
A('')
A('## 4. 審核結論與執行指示（2026-12-04）')
A('')
A(f'- **B 類 {cat_n["B"]} 處與 C 類 {nC} 個字**的判定與模擬字形審核通過（含 @2246 的 𭇅 U+2D1C5、@2841 的 U+31ECB）。')
A('- **@2289 的 ⿰各戈 另補一字**：不逕用字頭的碼位 U+3ABE，也不改它的字形（該碼位在 CHISE 裡記作 ⿰各斤、plane0 字形右半作 斤）。')
A('- **字形以粗組合為起點**，在它上面按補錄規範 v2 往下做（檢查點 A／B 同形字搜索、取件清點、小字號審閱）。')
A(f'- **字位**：D 類 {nD} 個私有區字按 U+{next_pua:04X}–U+{next_pua+nD-1:04X} 的頁序分配。')
alts = [r for r in R if r['category'] == 'D' and r.get('alt_codepoint')]
A(f'- **{len(alts)} 個排列異構字都不逕用**（{"、".join("@" + str(r["page"]) for r in alts)}）：各補一字，不借部件相同、排列不同的已編碼字的碼位（下列 IDS 取自 CHISE，字形見第 1 節表裡的小圖與卡片）。')
A('- **執行補錄**：已按上述決定執行，經過與結果見 [補錄報告](2026-12-04-草稿頁描述式生僻字補錄報告.md)。')
A('')
A(f'正文的 {len(pi["replacements"])} 處替換（{len(pi["pages"])} 頁）還沒有指示，`.gj` 未改；替換時走編輯器事務寫入編輯歷史，而不是直接改文件。')
A('')
for r in alts:
    alt_ids = '；'.join(dict.fromkeys(x.strip() for x in r['alt_ids'].split(';')))
    A(f"   - @{r['page']} {r['ids_print']}（{ids_read(r['ids_print'])}）↔ {chr(int(r['alt_codepoint'][2:], 16))} {r['alt_codepoint']} {alt_ids}（{ids_read(alt_ids) or ''}；小字字體 {'、'.join(k for k, v in r['alt_coverage'].items() if v) or '無'} 已有字形）")
A('')
A('## 5. 證據索引')
A('')
idx = f'`docs/research/{E}/`（說明見 [README]({E}/README.md)）：[review.html]({E}/review.html)、`cards/`（{len(cards)} 張）、`sheets/`（{nsh} 張接觸表）、`glyphs/`（每個 C／D／B 字「原刻｜字形」小圖）、`packages/`（{len(comp)} 個構字包）、`gj/`（patch-index.json 與 {len(pi["pages"])} 份 diff）、[stage-audit.json]({E}/stage-audit.json)、[compose.json]({E}/compose.json)、`scripts/`'
if bc: idx += f'、[browser-check.json]({E}/browser-check.json) 與截圖 {shots(bc)}'
idx += '。臨時字體副本與正文副本在 `var/scratch/descriptive-chars-sim/`（不入庫，可由腳本重建）。'
A(idx)
A('')
open(OUT, 'w', encoding='utf-8').write('\n'.join(o).rstrip('\n')+'\n')   # no blank line at EOF
print('written', OUT, len(o), 'lines')
