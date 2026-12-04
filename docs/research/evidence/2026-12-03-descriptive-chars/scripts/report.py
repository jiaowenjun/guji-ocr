"""Generate the survey report (markdown) from the evidence folder:
    report.py EVIDENCE_DIR OUT.md
All counts, codepoints, block names, font coverage and PUA slots come from tokens.json / rows.json / the registry."""
import sys, json, os, collections, zipfile
EVID=sys.argv[1]; OUT=sys.argv[2]
REPO='/Users/jwj/workspace/guji-ocr'
sys.path.insert(0, EVID+'/scripts')
import idslib as L
R=json.load(open(EVID+'/tokens.json'))
ROWS=json.load(open(EVID+'/rows.json'))
man=json.load(open(REPO+'/datasets/kangxi-gold/manifest.json'))
reg=json.load(open(REPO+'/apps/guji-preview-grid/src/pua-registry.json'))
next_pua=max(int(g['cp'],16) for g in reg['glyphs'])+1
status=collections.Counter(p.get('status') for p in man['pages'])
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

o=[]; A=o.append
A('# 草稿頁描述式生僻字符盤點')
A('')
A(f'盤點日期：2026-12-03。範圍：`datasets/kangxi-gold/manifest.json` 當時的 {len(man["pages"])} 頁裡狀態為「草稿」的 {status["draft"]} 頁。'
  '本報告只做盤點與評估：沒有改任何 `.gj`、字體、PUA 註冊表或緩存戳。')
A('')
A('## 結論')
A('')
A(f'- 草稿頁裡的描述式寫法共 **{len(tok_draft)} 處、分佈在 {len(pages_with)} 頁**，全部是站方的 `〈A下B〉`／`〈AB〉` 形式；'
  f'`<…>` 形式全庫 **{kinds.get("<>",0)} 處**。另有 {len(tok_first)} 處出現在已初校頁 {pages(tok_first)} 的 `//` 註釋行裡（E717 補錄時留下的說明），不是待處理項。')
A(f'- 按處分類：**A 不是生僻字 {cat["A"]} 處；B Unicode 已收、項目字體有字形 {cat["B"]} 處；C Unicode 已收、四份項目字體都沒有 {cat["C"]} 處；D Unicode 未收 {cat["D"]} 處**（D 的 {cat["D"]} 處是 {len(D_distinct)} 個不同的字）。')
mixtxt='、'.join(f"{'＋'.join(k)} {v} 頁" for k,v in sorted(mix.items(), key=lambda kv:(-kv[1],kv[0])))
A(f'- 按頁分類（{len(pages_with)} 頁）：{mixtxt}。')
A(f'- B 類只改 `.gj`（把描述式換成碼位）就能往下校，不動字體；其中 {len(B_rev)} 處（{pages(B_rev)}）項目字體的字形與原刻左右相反，換碼位前要先定接受字形還是另修。')
A(f'- C 類 {len(C_distinct)} 個標準碼位要補進小字字體（plane2，U+313BC 先例）；部件全部已在 plane0／plane2 裡，只有 @2841 的字形本機無處可比、待核。')
A(f'- D 類 {len(D_distinct)} 個字要走項目 PUA（下一個空位 U+{next_pua:04X}）；其中 **{len(D_with_alt)} 個有「部件相同、排列不同」的已編碼字**（{pages(D_with_alt)}），'
  f'若決定逕用該碼位就不必補，PUA 實際要補 {len(D_distinct)-len(D_with_alt)}–{len(D_distinct)} 個。')
A('- 站方的描述式不能直接當構形用：有該標「下」而原刻是左右結構的，有漏標上下的，也有把字頭本身的字形寫成描述式的；第 7 節逐類列出。')
A('')
A('## 1. 分類口徑')
A('')
A('| 類 | 定義 | 處置 |')
A('| --- | --- | --- |')
A('| A | 括號裡是普通文字（詩題），不是生僻字 | 改回普通文字，書名號用法由用戶定 |')
A('| B | Unicode 已收，且 plane0／plane2／大字字體至少一份有字形 | `.gj` 裡把描述式換成碼位；不動字體 |')
A('| C | Unicode 已收，但項目四份字體都沒有 | 標準碼位補錄進 plane2（`tools/fonts/guji_std_patch.py`） |')
A('| D | Unicode 未收（IDS 全索引裡沒有這個結構） | 項目 PUA 補錄進 plane0；按補錄規範 v2 先做同形字搜索，碼位由用戶定 |')
A('')
A(f'「原刻結構」一律按原書刻形讀（⿰左右、⿱上下、⿸⿹⿺包圍），不按站方的描述；每處都以[審計圖]({E}/audit/)（原刻裁片｜判定碼位的字體字形｜所屬字頭的字體字形並排）過目為準。'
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
A(f'直接換碼位即可，不動字體。其中 {len(B_rev)} 處（{pages(B_rev)}）項目字體的字形與原刻左右相反：換碼位前先定「接受字體字形」還是「另修字形」。'
  '@762／@775／@1947 的描述式就是字頭本身（見第 7 節），碼位即字頭的碼位。')
A('')
rows=[]
for r in [x for x in R if x['category']=='B']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['ids_print'], r['position'], f"{chr(int(r['codepoint'][2:],16))} {r['codepoint']}", blk(r), unihan(r), cov(r['coverage']), ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原刻結構','原圖位置','碼位','區塊','Unihan','字體 plane0 plane2 planef／大字','上下文','備註'],rows))
A('')
A(f'## 4. C 類：Unicode 已收、項目字體沒有（{cat["C"]} 處，{len(C_distinct)} 個字）')
A('')
A('走標準碼位補錄進 plane2（U+313BC 先例），不入 PUA 註冊表；字形以字體風格為準、不貼合木刻截圖（2026-11-26 用戶規則）。部件一欄括號裡是該部件所在的項目字體。')
A('')
rows=[]
for r in [x for x in R if x['category']=='C']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['ids_print'], r['position'], f"{chr(int(r['codepoint'][2:],16))} {r['codepoint']}", blk(r), r.get('kIRG_GSource') or '—', f"{r.get('kTotalStrokes') or '—'} 畫", comps(r), ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原刻結構','原圖位置','碼位','區塊','G 源','筆畫','部件（字體）','上下文','備註'],rows))
A('')
A(f'## 5. D 類：Unicode 未收（{cat["D"]} 處，{len(D_distinct)} 個字）')
A('')
A(f'每個字一個項目 PUA 字位，下表自 U+{next_pua:04X} 起按頁序分配（只是便於討論的建議，**碼位由用戶定**）。補錄走 `docs/font-replenishment-spec.md` v2：'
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
A(table(['建議字位','原刻結構','出現處','部件（字體）','部件相同的已編碼字','備註'],rows))
A('')
A(f'「部件相同的已編碼字」欄有值的 {len(D_with_alt)} 個字，原刻與該編碼字只差部件排列（上下對左右、左右對調）。'
  '逕用已編碼字在語義上說得通（都是同一字頭下的「亦作」）——**是否逕用由用戶定**，逕用則該字不補、`.gj` 直接寫該碼位。')
A('')
A(f'## 6. A 類：不是生僻字（{cat["A"]} 處）')
A('')
A('括號裡是三個普通字各佔一格，站方把詩題也包進了〈〉。')
A('')
rows=[]
for r in [x for x in R if x['category']=='A']:
    rows.append([f"@{r['page']}", gj(r), head(r), r['token'], r['position'], ctx(r), r['note']])
A(table(['頁','.gj 位置','字頭','描述式','原圖位置','上下文','備註'],rows))
A('')
A('## 7. 站方描述與原刻的出入')
A('')
A('這些出入決定了「原刻結構」不能從描述式直接讀出來；補錄取件時一律以原刻裁片為準。')
A('')
A('**站方寫「下」、原刻是左右結構**（'+'、'.join(f"@{r['page']} 〈{r['token'][1:-1]}⟩→{r['ids_print']}" for r in xia_lr).replace('⟩','〉')+'）：')
A('')
A('**站方未標上下、原刻是上下結構**（'+'、'.join(f"@{r['page']} 〈{r['token'][1:-1]}〉→{r['ids_print']}" for r in noxia_tb)+'）：'
  '@1226 是部件次序問題——站方按部首次序寫「土吉」，原刻是吉上土下。')
A('')
A('**包圍結構寫成「下」**：@744 ⿸厂巾、@1978 ⿹戈旾——斜筆沿左側下垂的包圍結構，站方的「下」不算錯，但補錄取件時要按包圍擺。')
A('')
A('**部件寫錯**：@1624 站方〈盾支〉，原刻右半是 攴（Unicode 只有 ⿰盾攴）；@1947 站方〈忄兾〉，原刻右半底部是「共」（冀）。')
A('')
A('**描述式就是字頭本身**（「亦作 X」的 X 與字頭同形，站方以描述式代替）：@762 〈𠘭几〉＝字頭 𠫠、@775 〈出叕〉＝字頭 𠭴、@1947 〈忄兾〉＝字頭 懻。這三處的碼位就是字頭的碼位。')
A('')
A('**站方詞條庫對不上的兩條**：@1776 的字頭 𢖉、@2741 的字頭 𧆒 在站方詞條庫裡各只有另一條同形條目（武英殿 1778／5122 頁），本頁這條站方無釋文可對。')
A('')
A('## 8. 同形字搜索（planef）')
A('')
A(f'按規範 v2 先做了一次粗掃：{sw_q} 個原刻裁片當查詢，掃 `guji-planef.ttf` 的 {sw_font["swept"]:,} 個字形（`tools/fonts/guji_font_sweep.py`，每查詢留前 10 名，{sw_font["seconds"]} 秒）。'
  f'前 10 名在複核圖上逐個看過：沒有同形字；頭名距離 {min(top1):.2f}–{max(top1):.2f}，前列多為實心符號或篆體，與補錄閘的距離不可比。')
if sw1978:
    t19=sw1978['fonts'][0]['top']['p1978-0']
    A('')
    A(f'@1978（複查時才改正為 C 類）另行補掃：頭名 {t19[0]["cp"]} {t19[0]["score"]:.2f}，前 10 名同樣無同形字（`sweep/sweep-planef-1978.json`）。')
A('')
A('限制：木刻裁片當查詢本來就排不出同形字（規範 v2 §3.1 的實測結論），這次粗掃只能算「前列沒有現成同形字」；'
  '真正動手補錄時，每個字仍要按規範重做檢查點 A（供體字＋截圖）與檢查點 B（粗組合）。')
A('')
A('## 9. 建議的落地順序')
A('')
A(f'1. **B 類 {cat["B"]} 處**：先把 `.gj` 裡的描述式換成碼位，這些頁即可繼續校對（{pages(B_rev)} 先定字形取捨）。')
A(f'2. **D 類裡 {len(D_with_alt)} 個有「部件相同排列不同」已編碼字的**：用戶先定是否逕用；逕用者不補。')
A(f'3. **C 類 {len(C_distinct)} 個標準碼位**補進 plane2。')
A(f'4. **其餘 D 類**（{len(D_distinct)-len(D_with_alt)}–{len(D_distinct)} 個）走 PUA 補錄進 plane0。')
A(f'5. **A 類**：{pages([r for r in R if r["category"]=="A"])} 兩處改回普通文字（詩題用《》還是不加標，由用戶定）。')
A(f'6. 以上都做完後，{len(pages_with)} 頁的描述式清零，草稿頁初校的最大障礙即解除。')
A('')
A('## 10. 方法與限制')
A('')
A('- **盤點**：`scripts/scan.py` 掃全部 `.gj`，正則取 `〈…〉` 與 `<…>`，按 manifest 狀態分組。')
A('- **定位**：`scripts/grids.py` 用 `tools/dataset/original_grid.scan_original` 取每頁 8 帶×2 小列×24 行的格線（`grids.json`），`scripts/layout2.mjs` 先按排版引擎預測字格，再逐處到原圖上核對。'
  '排版引擎對未格式化的草稿頁預測偏差 0–6 行，所以最終位置（`final_pos.py`→`final_boxes.json`）全部以原圖目視為準。')
A('- **構形與碼位**：`scripts/idslib.py` 把 CHISE `IDS-UCS-*.txt`、cjkvi-ids `ids.txt`／`ws2015-ids.txt` 建成一個索引'
  f'（{len(L.IDS):,} 個碼位），按原刻結構做「精確結構」與「展開後同部件」兩種檢索（`ids-search/`），再用項目字體把候選字形渲染出來與裁片並排比對；'
  f'Unihan 取自倉庫快照 `var/unihan/Unihan.zip`（文件日期 {uh[0]}-{uh[1]:02d}-{uh[2]:02d}）。')
A('- **審計圖**：`audit/audit-1…9.jpg` 每處一行：原刻裁片｜判定碼位的字體字形｜所屬字頭的字體字形。')
A('- **限制**：')
A('  - 「未收」的結論只到 IDS 索引為止（CHISE 快照的 IDS-UCS-Basic…Ext-J，即基本區與擴展 A–J），不排除 IRG 在審候選字；')
A('  - 站方詞條庫按字頭字形只存一條，@1776／@2741 的條目對不上，這兩條的站方釋文缺席；')
A('  - @2841 的 U+31ECB 本機無字形，CHISE 記作 ⿺毛羊而原刻是羊左毛右，補錄前要先找字形核對；')
A('  - planef 粗掃用的是木刻裁片，結論只到「前列無同形字」。')
A('')
A('## 11. 證據索引')
A('')
A(f'證據目錄 `docs/research/{E}/`（說明見其 [README]({E}/README.md)）：')
A('')
A(f'- [tokens.json]({E}/tokens.json)——{len(R)} 條記錄（頁、行、列、描述式、原刻結構、原圖位置與像素框、判定、碼位、區塊、四份字體覆蓋、Unihan 欄位、部件、建議字位）')
A(f'- 字格表 [cells-1]({E}/cells-1.png)…[cells-4]({E}/cells-4.png)、上下文條 [context-1]({E}/context-1.jpg)…[context-7]({E}/context-7.jpg)、審計圖 `audit/`、planef 掃描 `sweep/`、IDS 檢索輸出 `ids-search/`、腳本 `scripts/`')
A('- 字格表每張 12 處，附頁／位置／.gj 行與判定；上下文條是所在帶的兩小列，紅框為該字，藍字「前／後」標出讀序上前後字。')
A('')
open(OUT,'w',encoding='utf-8').write('\n'.join(o).rstrip('\n')+'\n')   # no blank line at EOF
print('written',OUT,len(o),'lines')
print('cats',dict(cat),'mix',{'+'.join(k):v for k,v in mix.items()},'D distinct',len(D_distinct),'with alt',len(D_with_alt),'C distinct',len(C_distinct),'next pua',hex(next_pua),'sweep q',sw_q,'top1',round(min(top1),2),round(max(top1),2))
print('xia_lr',[r['page'] for r in xia_lr],'noxia_tb',[r['page'] for r in noxia_tb])
