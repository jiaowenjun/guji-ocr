"""Generate the survey report (markdown) from the evidence folder:
    report.py EVIDENCE_DIR OUT.md
All counts, codepoints, block names, font coverage and PUA slots come from tokens.json / rows.json / the registry."""
import sys, json, os, collections, zipfile
EVID=sys.argv[1]; OUT=sys.argv[2]
REPO='/Users/jwj/workspace/guji-ocr'
sys.path.insert(0, EVID+'/scripts')
import idslib as L
from verdicts import AUDIT, V
R=json.load(open(EVID+'/tokens.json'))
ROWS=json.load(open(EVID+'/rows.json'))
man=json.load(open(REPO+'/datasets/kangxi-gold/manifest.json'))
reg=json.load(open(REPO+'/apps/guji-preview-grid/src/pua-registry.json'))
next_pua=max(int(g['cp'],16) for g in reg['glyphs'])+1
SLOT0=0xE720        # the user's decision of 2026-12-04: the D class takes U+E720–E739 in page order
status=collections.Counter(p.get('status') for p in man['pages'])
if os.path.exists(EVID+'/scan-meta.json'):     # snapshot of the manifest the scan ran against; the live manifest keeps growing
    meta=json.load(open(EVID+'/scan-meta.json')); n_pages=meta['manifest_pages']; status['draft']=meta['draft_pages']
else: n_pages=len(man['pages'])
tok_draft=[r for r in ROWS if r['status']=='draft']
tok_first=[r for r in ROWS if r['status']!='draft']
first_pages=sorted({r['page'] for r in tok_first})
kinds=collections.Counter(r['kind'] for r in ROWS)
pages_with={r['page'] for r in tok_draft}
cat=collections.Counter(r['category'] for r in R)
mix=collections.Counter(tuple(sorted({x['category'] for x in R if x['page']==p})) for p in pages_with)
D_distinct=[]
for r in R:
    if r['category']=='D' and r['pua_slot'] not in [d['pua_slot'] for d in D_distinct]: D_distinct.append(r)
D_with_alt=[d for d in D_distinct if d.get('alt_codepoint')]
C_distinct={r['codepoint']:r for r in R if r['category']=='C'}
B_rev=[r for r in R if r['category']=='B' and r.get('glyph_arrangement_diff')]
font_sizes={n:len(L.cmap(n)) for n in ('guji-plane0.ttf','guji-plane2.ttf','guji-planef.ttf','guji-large.ttf')}
uh=[i for i in zipfile.ZipFile(REPO+'/var/unihan/Unihan.zip').infolist() if i.filename=='Unihan_IRGSources.txt'][0].date_time
E='evidence/2026-12-03-descriptive-chars'

def cov(c):
    if not c: return '—'
    f=lambda k:'✓' if c[k] else '✗'
    return f"{f('plane0')} {f('plane2')} {f('planef')} / {f('large')}"
def head(r):
    h=r.get('head_char')
    if not h: return '—'
    cp=r.get('site_unicode') or f"U+{ord(h):04X}"
    pg=f"（@{r['head_page']}）" if r.get('head_page') and r['head_page']!=r['page'] else ''
    return f"{h} {cp}{pg}"
def gj(r):
    o=f"，第 {r['occurrence']+1} 處" if r['occurrence'] else ''
    return f"L{r['line']} 第 {r['column']} 字{o}"
def comps(r):
    out=[]
    for c in r.get('components',[]):
        out.append(f"{c['char']}（{c['font'].replace('guji-','').replace('.ttf','')}）" if c['font'] else c['char'])
    return '＋'.join(out)
def unihan(r):
    parts=[]
    if r.get('kRSUnicode'): parts.append(f"RS {r['kRSUnicode']}")
    if r.get('kTotalStrokes'): parts.append(f"{r['kTotalStrokes']} 畫")
    if r.get('kKangXi'): parts.append(f"康熙 {r['kKangXi']}")
    if r.get('kIRG_GSource'): parts.append(r['kIRG_GSource'])
    return '；'.join(parts) or '—'
def blk(r): return r.get('block','').replace('CJK Unified Ideographs Extension ','擴展 ').replace('CJK Unified Ideographs','基本區')
def ctx(r,n=14):
    t=r['line_text']; i=t.find(r['token'])
    a=max(0,i-n); b=min(len(t),i+len(r['token'])+n)
    return ('…' if a>0 else '')+t[a:i]+'**'+r['token']+'**'+t[i+len(r['token']):b]+('…' if b<len(t) else '')
def esc(s): return str(s).replace('|','｜').replace('\n',' ')
def table(headers,rows):
    out=['| '+' | '.join(headers)+' |','|'+' --- |'*len(headers)]
    for row in rows: out.append('| '+' | '.join(esc(c) for c in row)+' |')
    return '\n'.join(out)
def pages(lst): return '、'.join(f"@{p}" for p in sorted({r['page'] for r in lst}))

# ---- site description vs print (generated from token text + print IDS) ----
xia_lr=[r for r in R if r['category']!='A' and '下' in r['token'][1:-1] and r['ids_print'][0]=='⿰']
noxia_tb=[r for r in R if r['category']!='A' and '下' not in r['token'][1:-1] and r['ids_print'][0] in '⿱⿸⿹⿺⿳']
# ---- planef sweep ----
sw=json.load(open(EVID+'/sweep/sweep-planef.json'))
sw_q=len(sw['queries']); sw_font=sw['fonts'][0]
top1=[q[0]['score'] for q in sw_font['top'].values() if q]
sw1978=json.load(open(EVID+'/sweep/sweep-planef-1978.json')) if os.path.exists(EVID+'/sweep/sweep-planef-1978.json') else None

n_pos=[(p,k) for (p,k),a in AUDIT.items() if a['was'].get('position')]            # cell corrections: verdict stood, the crop on the original was wrong
n_user=[(p,k) for (p,k),a in AUDIT.items() if a.get('by')=='user']                # second round: conflated with the head character / a look-alike
n_crop=[(p,k) for (p,k),a in AUDIT.items() if a.get('by')=='crop']                # fifth: found while cutting the verify crops for the real replenishment
n_fix=[(p,k) for (p,k) in AUDIT if (p,k) not in n_pos and (p,k) not in n_user and (p,k) not in n_crop]    # first round: structures misread
def tok(key): return next(x for x in R if (x['page'],x['occurrence'])==key)

o=[]; A=o.append
A('# 草稿頁描述式生僻字符盤點')
A('')
A(f'盤點日期：2026-12-03。範圍：`datasets/kangxi-gold/manifest.json` 當時的 {n_pages} 頁裡狀態為「草稿」的 {status["draft"]} 頁。'
  '本報告只做盤點與評估：沒有改任何 `.gj`、字體、PUA 註冊表或緩存戳。')
A(f'**2026-12-04 更正**：按用戶指出的 @1226 重審全部 {len(R)} 處，自查更正 {len(n_fix)} 處判定（{pages([tok(k) for k in n_fix])}）；用戶指出 @1978 的原圖截圖框錯，該處定位已改正（構形與碼位不變）；'
  f'其後用戶按頁序逐條審閱，再指出 {len(n_user)} 處把描述式混同於字頭或形近的已編碼字（{pages([tok(k) for k in n_user])}），並定 @2494 可忽略；'
  '複核 @2937 時改取的 𣲵 也錯了，用戶再指出本字是八上口下、𣲵 是口上八下，該處由 B 改判 D；'
  f'真正補錄裁原刻遮罩時又發現 {len(n_crop)} 處（{pages([tok(k) for k in n_crop])}）：原刻是丸左弓右，不是上下式。'
  '本報告與證據已按更正後的結果重生成；更正紀錄見第 7.1 節。'
  '**用戶已定（2026-12-04）**：B 類與 C 類審核通過；D 類的私有區字位按 U+E720–E739 的頁序分配，8 個排列異構字都不逕用、各補一字；字形以模擬的粗組合為起點。'
  '補錄的經過見 [補錄報告](2026-12-04-草稿頁描述式生僻字補錄報告.md)。')
A('')
A('## 結論')
A('')
A(f'- 草稿頁裡的描述式寫法共 **{len(tok_draft)} 處、分佈在 {len(pages_with)} 頁**，全部是站方的 `〈A下B〉`／`〈AB〉` 形式；'
  f'`<…>` 形式全庫 **{kinds.get("<>",0)} 處**。另有 {len(tok_first)} 處出現在已初校頁 {pages(tok_first)} 的 `//` 註釋行裡（E717 補錄時留下的說明），不是待處理項。')
A(f'- 按處分類：**A 不是生僻字 {cat["A"]} 處；B Unicode 已收、項目字體有字形 {cat["B"]} 處；C Unicode 已收、四份項目字體都沒有 {cat["C"]} 處；D Unicode 未收 {cat["D"]} 處**（D 的 {cat["D"]} 處是 {len(D_distinct)} 個不同的字）。')
mixtxt='、'.join(f"{'＋'.join(k)} {v} 頁" for k,v in sorted(mix.items(), key=lambda kv:(-kv[1],kv[0])))
A(f'- 按頁分類（{len(pages_with)} 頁）：{mixtxt}。')
A(f'- B 類只改 `.gj`（把描述式換成碼位）就能往下校，不動字體。' + (f'其中 {len(B_rev)} 處（{pages(B_rev)}）項目字體的字形與原刻左右相反，換碼位前要先定接受字形還是另修。' if B_rev else ''))
A('- A 類 2 處（@2494）是詩題裡的普通字，不是生僻字；用戶定可忽略，不處理。')
A(f'- C 類 {len(C_distinct)} 個標準碼位要補進小字字體（plane2，U+313BC 先例）；部件全部已在 plane0／plane2 裡，只有 @2841 的字形本機無處可比、待核。')
D_alt_settled=list(D_with_alt)      # the user ruled (2026-12-04) that none of the arrangement variants is merged with the encoded character
D_alt_open=[d for d in D_with_alt if d not in D_alt_settled]
A(f'- D 類 {len(D_distinct)} 個字走項目 PUA，字位按 U+{SLOT0:04X}–U+{SLOT0+len(D_distinct)-1:04X} 的頁序分配（**用戶已定，2026-12-04**）；'
  f'其中 **{len(D_with_alt)} 個有「部件相同、排列不同」的已編碼字**（{pages(D_with_alt)}），**用戶已定都不逕用、各補一字**。')
A(f'- **更正（2026-12-04）**：{len(R)} 處裡先後更正 {len(n_fix)+len(n_user)+len(n_crop)} 處判定——複核時自查 {len(n_fix)} 處（{pages([tok(k) for k in n_fix])}，目視誤讀原刻），'
  f'用戶指出 {len(n_user)} 處（{pages([tok(k) for k in n_user])}，把描述式混同於字頭或形近的已編碼字），補錄裁片時又發現 {len(n_crop)} 處（{pages([tok(k) for k in n_crop])}，照站方的〈丸下弓〉記成上下式，原刻是左右式）；另 {len(n_pos)} 處（{pages([tok(k) for k in n_pos])}）原圖字格框錯、定位已改正；'
  f'其餘 {len(R)-len(AUDIT)} 處與原記錄一致。{len(R)} 處的原圖位置都按「框上下兩格的字＝`.gj` 前後文」逐處核對過（上下文條 `context-*.jpg` 下印有前後文）。')
A('- 站方描述式的結構記法（〈A下B〉＝上下、〈AB〉＝左右）與部件次序，在這 49 處裡只有 @1708 一處出錯（站方〈丸下弓〉，原刻丸左弓右），其餘描述式所指的字也與原刻一致。不能直接照搬的還有部件的寫法（@1624 支／攴）'
  '與包圍結構也寫作「下」（@744、@1978）；描述式常是與字頭不同的異體字（@762、@775、@1917、@1947、@2289），不能當成字頭本身。第 7 節逐類列出。')
A('')
A('## 1. 分類口徑')
A('')
A('| 類 | 定義 | 處置 |')
A('| --- | --- | --- |')
A('| A | 括號裡是普通文字（詩題），不是生僻字 | 不處理（用戶定可忽略） |')
A('| B | Unicode 已收，且 plane0／plane2／大字字體至少一份有字形 | `.gj` 裡把描述式換成碼位；不動字體 |')
A('| C | Unicode 已收，但項目四份字體都沒有 | 標準碼位補錄進 plane2（`tools/fonts/guji_std_patch.py`） |')
A('| D | Unicode 未收（IDS 全索引裡沒有這個結構） | 項目 PUA 補錄進 plane0；按補錄規範 v2 先做同形字搜索，碼位由用戶定 |')
A('')
A(f'「原刻結構」一律按原書刻形讀（⿰左右、⿱上下、⿸⿹⿺包圍）；身份按外形定——描述式所指的字與字頭、與形近的已編碼字只要外形不同，就是不同的字（2026-12-04 用戶定）。每處都以[審計圖]({E}/audit/)（原刻裁片｜判定碼位的字體字形｜所屬字頭的字體字形並排）過目為準。'
  f'小字字體＝`guji-plane0.ttf`（BMP，{font_sizes["guji-plane0.ttf"]:,} 碼位）、`guji-plane2.ttf`（擴展區，{font_sizes["guji-plane2.ttf"]:,}）、'
  f'`guji-planef.ttf`（廠商 PUA，{font_sizes["guji-planef.ttf"]:,}）；大字字體＝`guji-large.ttf`（{font_sizes["guji-large.ttf"]:,}）。')
A('')
A(f'## 2. 總表（{len(R)} 處）')
A('')
rows=[]
for i,r in enumerate(R,1):
    rows.append([i, f"@{r['page']}", gj(r), head(r), r['token'], r['ids_print'] or '普通文字', r['position']+' '+str(r['pixel_box']),
                 r['category'], r.get('codepoint') or r.get('pua_slot') or '—', cov(r.get('coverage')), r['note'] or ''])
A(table(['#','頁','.gj 位置','所屬字頭','描述式','原刻結構','原圖位置／像素框','類','碼位／建議字位','字體 plane0 plane2 planef／大字','備註'],rows))
A('')
A('像素框＝原圖（`pages_original`，約 1900×3300 像素）上的 `[左, 上, 右, 下]`；「第 N 帶」自右向左數，小列「左／右」以讀者視角為準；原圖文件路徑見 `tokens.json` 的 `image` 字段。')
A('')
A(f'## 3. B 類：Unicode 已收、項目字體有字形（{cat["B"]} 處）')
A('')
A('直接換碼位即可，不動字體。' + (f'其中 {len(B_rev)} 處（{pages(B_rev)}）項目字體的字形與原刻左右相反：換碼位前先定「接受字體字形」還是「另修字形」。' if B_rev else '')
  + f'B 類 {cat["B"]} 處的判定已經用戶審核通過（2026-12-04）。')
A('')
rows=[]
for r in [x for x in R if x['category']=='B']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['ids_print'], r['position'], f"{chr(int(r['codepoint'][2:],16))} {r['codepoint']}", blk(r), unihan(r), cov(r['coverage']), ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原刻結構','原圖位置','碼位','區塊','Unihan','字體 plane0 plane2 planef／大字','上下文','備註'],rows))
A('')
A(f'## 4. C 類：Unicode 已收、項目字體沒有（{cat["C"]} 處，{len(C_distinct)} 個字）')
A('')
A('走標準碼位補錄進 plane2（U+313BC 先例），不入 PUA 註冊表；字形以字體風格為準、不貼合木刻截圖（2026-11-26 用戶規則）。部件一欄括號裡是該部件所在的項目字體。'
  f'C 類 {len(C_distinct)} 個字的判定與模擬字形已經用戶審核通過（2026-12-04），字形以模擬的粗組合為起點。')
A('')
rows=[]
for r in [x for x in R if x['category']=='C']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['ids_print'], r['position'], f"{chr(int(r['codepoint'][2:],16))} {r['codepoint']}", blk(r), r.get('kIRG_GSource') or '—', f"{r.get('kTotalStrokes') or '—'} 畫", comps(r), ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原刻結構','原圖位置','碼位','區塊','G 源','筆畫','部件（字體）','上下文','備註'],rows))
A('')
A(f'## 5. D 類：Unicode 未收（{cat["D"]} 處，{len(D_distinct)} 個字）')
A('')
A(f'每個字一個項目 PUA 字位，下表自 U+{SLOT0:04X} 起按頁序分配（**用戶已定，2026-12-04**）。補錄走 `docs/font-replenishment-spec.md` v2，字形以模擬的粗組合為起點（2026-12-04 用戶定）：'
  '檢查點 A（只掃 planef，供體字＋截圖為查詢）與檢查點 B（粗組合出來後掃三份小字字體），發現同形字就停下報碼位。')
A('')
rows=[]
for d in D_distinct:
    occ=[x for x in R if x['category']=='D' and x['pua_slot']==d['pua_slot']]
    occ_txt='；'.join(f"@{x['page']} L{x['line']} {x['position']}" for x in occ)
    alt='—'
    if d.get('alt_codepoint'):
        ac=d['alt_coverage']; alts='／'.join(k for k in ('plane0','plane2','large') if ac[k])
        ids=list(dict.fromkeys(d['alt_ids'].split(' ; '))); alt=f"{chr(int(d['alt_codepoint'][2:],16))} {d['alt_codepoint']}（{'；'.join(ids)}；{alts}）"
    rows.append([d['pua_slot'], d['ids_print'], occ_txt, comps(d), alt, occ[0]['note'] or '—'])
A(table(['字位','原刻結構','出現處','部件（字體）','部件相同的已編碼字','備註'],rows))
A('')
A(f'「部件相同的已編碼字」欄有值的 {len(D_with_alt)} 個字，原刻與該編碼字只差部件排列（上下對左右、左右對調）。'
  f'{len(D_alt_settled)} 個**用戶已定都不與該編碼字混同、各補一字**（2026-12-04），該欄只作對照。')
A('')
A(f'## 6. A 類：不是生僻字（{cat["A"]} 處）')
A('')
A('括號裡是三個普通字各佔一格，站方把詩題也包進了〈〉。**用戶定（2026-12-04）：這一頁沒有生僻字，可忽略，不處理**——`.gj` 不改，模擬修復也不碰這一頁。')
A('')
rows=[]
for r in [x for x in R if x['category']=='A']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['position'], ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原圖位置','上下文','備註'],rows))
A('')
A('## 7. 站方描述與原刻的出入')
A('')
A('站方描述式的結構記法（〈A下B〉＝上下、〈AB〉＝左右）與部件次序，在這 49 處裡只有 @1708 一處出錯：站方寫〈丸下弓〉，原刻「亦作」之字是丸左弓右（⿰丸弓），與同頁字頭 𢎫（⿰弓丸）左右相反。'
  '不能直接照搬的還有下面幾類。補錄取件時一律以原刻裁片為準。')
A('')
# every token the site writes as 〈A下B〉 is top-bottom or enclosing on the print, and every 〈AB〉 is left-right, except @1708
assert [r['page'] for r in xia_lr]==[1708] and not noxia_tb, ([(r['page'],r['ids_print']) for r in xia_lr],[(r['page'],r['ids_print']) for r in noxia_tb])
A('**描述式是與字頭不同的異體字，不能當成字頭本身**：「亦作」「別作」「俗作」後面的描述式與字頭部件相同或相近，但外形不同，是另一個字——'
  '@762 ⿰𠘭几（字頭 𠫠 是 𠘭 上几下的上下式）、@775 ⿰出叕（字頭 𠭴 是 叕左出右）、@1917 ⿱𢞎心（與字頭 憊 ⿱備心 同式）、'
  '@1947 ⿰忄兾（字頭 懻 的右半是 北 字頭的 冀）、@2289 ⿰各戈（字頭的原刻字形是戈的橫筆貫滿全寬）。'
  '此前寫的「描述式就是字頭本身」「站方寫的是裡層結構」「@1947 原刻右半是 冀」三條是助手把異體字混同於字頭，已撤回。')
A('')
A('**形近而已編碼的字不能代替**：@2246 的右半是 攴，不是攵旁的 呚；@2937 〈氵㕣〉的右半是八上口下（八 是分筆的短撇與捺），與兩行下的「沿」（几上口下）、'
  '同頁 𣲵 條的字頭 𣲵 U+23CB5（口上八下）都不同，是第三個字，Unicode 未收；@1708 的 ⿰丸弓 與字頭 𢎫 U+223AB（⿰弓丸）左右相反，是另一個字。')
A('')
A('**包圍結構寫成「下」**：@744 ⿸厂巾、@1978 ⿹戈旾——斜筆沿左側下垂的包圍結構，站方的「下」不算錯，但補錄取件時要按包圍擺。')
A('')
A('**部件寫法不同**：@1624 站方〈盾支〉，原刻右半是 攴（Unicode 只有 ⿰盾攴）。')
A('')
A('**詩題被包進括號**：@2494 兩處是三個普通字各佔一格，不是生僻字；用戶定可忽略，不處理。')
A('')
A('**站方詞條庫對不上的兩條**：@1776 的字頭 𢖉、@2741 的字頭 𧆒 在站方詞條庫裡各只有另一條同形條目（武英殿 1778／5122 頁），本頁這條站方無釋文可對。')
A('')
A('### 7.1 更正紀錄（2026-12-04）')
A('')
A(f'更正先後五批。**逐處複核**：用戶指出 @1226 〈土吉〉按原刻是左右結構後，{len(R)} 處逐個重審——每處裁原刻字格放大，配二值化與中心十字線，先不看舊判定重讀結構，'
  '再與舊判定、站方描述、字體字形（D 類為模擬字形）並排比對；拿不準的兩處（@2937 右下、@983 左旁）另與同頁同類偏旁逐像素比對。'
  f'**定位改正**：用戶指出 @1978 的原圖截圖框錯。'
  f'**用戶裁定**：其後用戶按頁序逐條審閱，指出 {len(n_user)} 處把描述式混同於字頭或形近的已編碼字，並定 @2494 可忽略；這 {len(n_user)} 處逐一到原圖上以 ×8–×18 放大核對'
  '（`audit2/user-頁.jpg`：原刻字格｜字頭或鄰字的刻形｜候選字形），都與用戶所說一致，IDS 索引按新構形重查（`ids-search/search5-user.txt`）。'
  '**@2937 再更正**：複核時把這一處由沿改取 𣲵 U+23CB5，仍然錯了——把 八 的捺腳讀成連筆的 𠂊，又把字體裡 𣲵（口上八下）的字形看反。'
  '用戶指出本字是八上口下、𣲵 是口上八下；到原圖核對，同頁 𣲵 條的大字字頭與兩處小字 𣲵 都是口上八下（`audit2/head-2937.jpg`、`audit2/user-2937.jpg`），'
  'IDS 索引裡沒有 ⿰氵⿱八口 的已編碼字（同部件的只有 𣲵），改判 D。'
  '**補錄裁片時發現 @1708**：盤點照站方的〈丸下弓〉記成 ⿱丸弓，又把字頭讀成丸左弓右；真正補錄裁原刻遮罩時放大核對，原刻「亦作」之字是丸左弓右，'
  '字頭（同頁第 7 帶中線行 9–10 的大字）是弓左丸右，兩者左右相反（`audit2/corrected-1708-arrangement.jpg`：原刻本字｜原刻字頭｜字體字形 𢎫、丸、弓）；'
  '審核卡上的原刻字格本來就是左右式，盤點與模擬兩輪都沒有看出。IDS 索引裡沒有 ⿰丸弓 的已編碼字（同部件的只有 𢎫，`ids-search/search6-1708.txt`），類別、字位與「另補一字」的裁定不變，構形改為 ⿰丸弓。')
A('')
rows=[]
for (page,k),a in sorted(AUDIT.items()):
    r=tok((page,k)); w=a['was']; who={'user':'用戶指出','crop':'補錄裁片時發現'}.get(a.get('by'),'複核')
    if w.get('position'):      # the verdict stood; the cell on the original image had been wrong
        was=f"{w['ids']}，{w['cat']}；原圖位置記作 {w['position']}"
        now=f"{r['ids_print']}，{r['category']}，{r.get('codepoint') or r.get('pua_slot')}；原圖位置 {r['position']}"
        eff='定位改正：原刻裁片、像素框與由此派生的截圖重做，構形與碼位不變'
    else:
        was=f"{w['ids']}，{w['cat']}"+(f"，碼位 U+{w['cp']:04X}" if w.get('cp') else '')+(f"，建議字位 {w['slot']}" if w.get('slot') else '')
        if a.get('mid'): m=a['mid']; was+=f"；複核時改為 {m['cat']}，碼位 U+{m['cp']:05X}（仍然錯）"
        now=f"{r['ids_print']}，{r['category']}，{r.get('codepoint') or r['pua_slot']}"+(f"，部件相同的已編碼字 {r['alt_codepoint']}" if r['category']=='D' and r.get('alt_codepoint') else '')
        if w['cat']=='D' and r['category']=='B': eff=f"D→B：不必補字，`.gj` 換成 {r['codepoint']}"
        elif w['cat']=='B' and r['category']=='D': eff='B→D：不是已編碼的那個字，另補一字'
        elif w['ids']!=r['ids_print']: eff=f"仍為 D：構形改為 {r['ids_print']}"
        elif w['cat']=='B' and r['category']=='B': eff=f"仍為 B：碼位改為 {r['codepoint']}"
        else: eff='—'
    rows.append([f"@{page}", r['token'], was, now, f"（{who}）{a['why']}", eff])
A(table(['頁','描述式','原判定','更正後','錯在哪','影響'],rows))
A('')
d_to_b=[(p,k) for (p,k),a in AUDIT.items() if a['was'].get('cat')=='D' and V[(p,k)]['cat']!='D']
b_to_d=[(p,k) for (p,k),a in AUDIT.items() if a['was'].get('cat')=='B' and V[(p,k)]['cat']=='D']
slots=sorted(int(d['pua_slot'][2:],16) for d in D_distinct)
A(f'改判 B 類的 {len(d_to_b)} 處不再佔建議字位，由 B 改判 D 的 {len(b_to_d)} 處各佔一個；D 類的字位按頁序重排，現為 {len(D_distinct)} 字、U+{slots[0]:04X}–U+{slots[-1]:04X}（用戶已定，2026-12-04；@1708 只改構形，字位不變）。')
A('')
if n_pos:
    A('@1978 的字格先後框錯兩次：第一輪框到同欄上方的「蠢」，第一輪複查改到同帶中線行 14–15 的大字格——那是下一條的字頭 戠，形近 ⿹戈旾，'
      '複核時又只比對了字形、沒有核對框上下的字，於是被當成本字。用戶指出本字在字頭 𢧔 下左小列第 5 行（「或作」之後、「从旾从戈」之前）。'
      '改正後的字格與誤框的字格並排見 `audit2/position-1978.jpg`、`audit/compare-1978.jpg`；planef 補掃也按正確裁片重跑（第 8 節）。'
      '上下文條 `context-*.jpg` 自此在每條下印出 `.gj` 的前後文，其餘 48 處按「框上下兩格的字＝前後文」核對無誤。')
    A('')
A('此前版本據第一批更正寫的「站方寫『下』而原刻是左右結構」「站方按部首次序寫部件」，以及據第一批結論寫的「描述式就是字頭本身」，都不成立，已撤回；'
  '複核時給 @2937 寫的「右上是連筆的 𠂊」「Unicode 另收 𣲵」兩句同樣不成立（本字是分筆的八，𣲵 是口上八下的另一個字），已撤回。'
  '@2494 的兩處按用戶意見保持原樣，不列入修復範圍。')
A('')
A('## 8. 同形字搜索（planef）')
A('')
A(f'按規範 v2 先做了一次粗掃：{sw_q} 個原刻裁片當查詢，掃 `guji-planef.ttf` 的 {sw_font["swept"]:,} 個字形（`tools/fonts/guji_font_sweep.py`，每查詢留前 10 名，{sw_font["seconds"]} 秒）。'
  f'前 10 名在複核圖上逐個看過：沒有同形字；頭名距離 {min(top1):.2f}–{max(top1):.2f}，前列多為實心符號或篆體，與補錄閘的距離不可比。')
if sw1978:
    t19=sw1978['fonts'][0]['top']['p1978-0']
    A('')
    A(f'@1978（C 類，第一輪掃描時尚未改判）另行補掃：頭名 {t19[0]["cp"]} {t19[0]["score"]:.2f}，前 10 名同樣無同形字（`sweep/sweep-planef-1978.json`、`sweep/sweep-sheet-1978.jpg`；'
      f'{sw1978["generated_at"][:10]} 按改正後的字格重跑，此前那次用的是誤框的字頭 戠）。')
A('')
A('限制：木刻裁片當查詢本來就排不出同形字（規範 v2 §3.1 的實測結論），這次粗掃只能算「前列沒有現成同形字」；'
  '真正動手補錄時，每個字仍要按規範重做檢查點 A（供體字＋截圖）與檢查點 B（粗組合）。')
A('')
A('## 9. 建議的落地順序')
A('')
A(f'1. **B 類 {cat["B"]} 處**：先把 `.gj` 裡的描述式換成碼位，這些頁即可繼續校對。')
A(f'2. **C 類 {len(C_distinct)} 個標準碼位**補進 plane2。')
A(f'3. **D 類 {len(D_distinct)} 個**（含 {len(D_with_alt)} 個排列異構字，用戶已定都不逕用）按 U+{SLOT0:04X}–U+{SLOT0+len(D_distinct)-1:04X} 走 PUA 補錄進 plane0。')
A('5. **A 類**：@2494 兩處不處理（用戶定可忽略）。')
A(f'6. 以上都做完後，{len(pages_with)-1} 頁的描述式清零，草稿頁初校的最大障礙即解除；@2494 的兩處詩題括號保留原樣。')
A('')
A('## 10. 方法與限制')
A('')
A('- **盤點**：`scripts/scan.py` 掃全部 `.gj`，正則取 `〈…〉` 與 `<…>`，按 manifest 狀態分組。')
A('- **定位**：`scripts/grids.py` 用 `tools/dataset/original_grid.scan_original` 取每頁 8 帶×2 小列×24 行的格線（`grids.json`），`scripts/layout2.mjs` 先按排版引擎預測字格，再逐處到原圖上核對。'
  '排版引擎對未格式化的草稿頁預測偏差 0–6 行，所以最終位置（`final_pos.py`→`final_boxes.json`）全部以原圖目視為準。'
  '只看字格裡的字形不夠（@1978 因此兩次框錯）：每處還要按「框上下兩格的字＝`.gj` 前後文」核對。')
A('- **身份與碼位**：按原刻構形查 IDS 索引（精確結構／展開後同部件），再把候選的字體字形與裁片並排比對。描述式所指的字與字頭、與形近的已編碼字是不是同一個字，按外形判斷，'
  '不因部件相同或出自同一條就合併——這一點是 2026-12-04 用戶指出 7 處後才確立的（第 7 節）。')
A('- **構形與碼位**：`scripts/idslib.py` 把 CHISE `IDS-UCS-*.txt`、cjkvi-ids `ids.txt`／`ws2015-ids.txt` 建成一個索引'
  f'（{len(L.IDS):,} 個碼位），按原刻結構做「精確結構」與「展開後同部件」兩種檢索（`ids-search/`），再用項目字體把候選字形渲染出來與裁片並排比對；'
  f'Unihan 取自倉庫快照 `var/unihan/Unihan.zip`（文件日期 {uh[0]}-{uh[1]:02d}-{uh[2]:02d}）。')
A('- **審計圖**：`audit/audit-1…9.jpg` 每處一行：原刻裁片｜判定碼位的字體字形｜所屬字頭的字體字形。')
A('- **複核（2026-12-04）**：`scripts/audit_gen.py` 為每處出兩種圖——盲讀圖（所在直條｜字格放大｜二值化，標籤只寫頁、位置、.gj 行與墨跡縫隙提示，不帶舊判定）與比對圖'
  '（原刻｜二值化＋中心十字｜字體字形或模擬字形）；`scripts/search4.py` 按更正後的結構重查 IDS 索引（`ids-search/search4-audit.txt`）。'
  '墨跡縫隙提示（字格中央縱向／橫向投影的最小值）只能當參考，不能代替目視：左右結構裡部件自身留空時中縱縫也會是 0。'
  '定位改正後的 @1978 用 `scripts/sweep_one.py` 重做 planef 補掃（`sweep/sweep-planef-1978.json`、`sweep/sweep-sheet-1978.jpg`）。'
  f'用戶第二批指正的 {len(n_user)} 處：`scripts/audit_gen.py` 為每一處出 `audit2/user-頁.jpg`（原刻字格｜字頭或鄰字的刻形｜候選字形），`scripts/search5.py` 按新構形重查 IDS 索引。'
  '@2937 另出 `audit2/head-2937.jpg`（同頁 𣲵 條的大字字頭與兩處小字 𣲵，都是口上八下）。'
  f'補錄裁片時發現的 {len(n_crop)} 處：`audit2/corrected-1708-arrangement.jpg`（原刻本字｜原刻字頭｜字體字形），`scripts/search6.py` 重查 IDS 索引（`ids-search/search6-1708.txt`）。')
A('- **限制**：')
A('  - 「未收」的結論只到 IDS 索引為止（CHISE 快照的 IDS-UCS-Basic…Ext-J，即基本區與擴展 A–J），不排除 IRG 在審候選字；')
A('  - 站方詞條庫按字頭字形只存一條，@1776／@2741 的條目對不上，這兩條的站方釋文缺席；')
A('  - @2841 的 U+31ECB 本機無字形，CHISE 記作 ⿺毛羊而原刻是羊左毛右，補錄前要先找字形核對；')
A(f'  - planef 粗掃用的是木刻裁片，結論只到「前列無同形字」；B→D 的 {len(b_to_d)} 個字（{pages([tok(k) for k in b_to_d])}）改判後沒有另做粗掃，正式補錄時按規範做檢查點 A；')
A(f'  - B 類 {cat["B"]} 處與 C 類 {len(C_distinct)} 個字已經用戶審核通過，D 類的字位與排列異構字不逕用也是用戶定的（2026-12-04）；D 類的構形沒有經過用戶逐條認可——@1708 的 ⿱丸弓 就是在盤點、模擬兩輪之後、補錄裁片時才發現記錯的。')
A('')
A('## 11. 證據索引')
A('')
A(f'證據目錄 `docs/research/{E}/`（說明見其 [README]({E}/README.md)）：')
A('')
A(f'- [tokens.json]({E}/tokens.json)——{len(R)} 條記錄（頁、行、列、描述式、原刻結構、原圖位置與像素框、判定、碼位、區塊、四份字體覆蓋、Unihan 欄位、部件、建議字位）')
A(f'- 字格表 [cells-1]({E}/cells-1.png)…[cells-4]({E}/cells-4.png)、上下文條 [context-1]({E}/context-1.jpg)…[context-7]({E}/context-7.jpg)、審計圖 `audit/`、複核圖 `audit2/`、planef 掃描 `sweep/`、IDS 檢索輸出 `ids-search/`、腳本 `scripts/`')
A('- 字格表每張 12 處，附頁／位置／.gj 行與判定；上下文條是所在帶的兩小列，紅框為該字，藍字「前／後」標出讀序上前後字。')
A('')
open(OUT,'w',encoding='utf-8').write('\n'.join(o).rstrip('\n')+'\n')   # no blank line at EOF
print('written',OUT,len(o),'lines')
print('cats',dict(cat),'mix',{'+'.join(k):v for k,v in mix.items()},'D distinct',len(D_distinct),'with alt',len(D_with_alt),'C distinct',len(C_distinct),'next pua',hex(next_pua),'sweep q',sw_q,'top1',round(min(top1),2),round(max(top1),2))
print('xia_lr',[r['page'] for r in xia_lr],'noxia_tb',[r['page'] for r in noxia_tb])
