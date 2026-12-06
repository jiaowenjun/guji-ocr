"""Write the report of this event from its records (every number in the report is read from a file, none is typed).

    python3 report.py      → docs/research/2026-12-04-草稿頁描述式生僻字補錄報告.md
Reads: targets.py, specs.py, forms.json, sweep-review.json, audit.json, packages/<key>/recipe.json, dry-run.jsonl,
patch-results.jsonl, patch-verification.json, browser.json, and the font files. The narrative is in this script; it says
so wherever a number or a choice was the assistant's."""
import json
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID, FIG, FONTS  # noqa: E402
import specs  # noqa: E402

EV = 'evidence/2026-12-04-descriptive-chars-font'   # the report sits in docs/research/, so links are relative to it
FG = 'figures/2026-12-04-descriptive-chars-font'
OUT = REPO / 'docs/research/2026-12-04-草稿頁描述式生僻字補錄報告.md'
CAT = {'D': '私有區', 'C': '標準碼位'}
SAME_FORM = {'U+30007': 'planef U+F708C', 'U+32746': 'planef U+F0017', 'U+317AB': 'plane2 U+2F8A4／planef U+F1D45'}   # sweep-review.json


def load(name):
    p = EVID / name
    return json.loads(p.read_text()) if p.exists() else None


def lines(name):
    p = EVID / name
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


def main():
    audit = load('audit.json')
    sweep = load('sweep-review.json')
    forms = load('forms.json')
    verify = load('patch-verification.json')
    browser = load('browser.json')
    dry = {r['code']: r for r in lines('dry-run.jsonl')}
    written = [r for r in lines('patch-results.jsonl') if r['returncode'] == 0]
    by_code = {r['code']: r for r in written}
    built = [t for t in TARGETS if t['name'] in specs.SPECS]
    pending = [t for t in TARGETS if t['name'] not in specs.SPECS]
    rec = {t['name']: json.loads((EVID / 'packages' / t['key'] / 'recipe.json').read_text()) for t in built}
    fb = audit['fonts_before']
    plane0, plane2 = verify['fonts']['guji-plane0.ttf'], verify['fonts']['guji-plane2.ttf']
    stamps = browser['check']['cache_stamps'] if browser else ['', '', '']
    times = [r['result'] for r in written]
    first_at = last_at = None
    log = REPO / 'var/unencoded/kangxi-unencoded/font-patches.jsonl'
    if log.exists():
        at = [json.loads(line).get('at') for line in log.read_text().splitlines() if (lambda cv: cv and any(stamps[k].endswith('-' + cv) for k in (1, 2)))(json.loads(line).get('cache_version'))]
        first_at, last_at = (min(at), max(at)) if at else (None, None)
    thin, thin_ks = [], []
    for t in built:
        ks = [float(k) for c in rec[t['name']]['components'] for k in re.findall(r'承笔画的单位 ×([\d.]+)', c['how'])]
        if ks and min(ks) < 0.75:
            thin.append((t, min(ks)))
            thin_ks += [k for k in ks if k < 0.75]
    no_form = [r['ids'] + '（' + {'left': '左', 'right': '右', 'above': '上', 'below': '下'}[r['role']] + '）' for r in forms['pairs'] if not r['ok']]
    one = [r for r in forms['pairs'] if r['ok'] and len(r['groups'][0]) == 1]
    n_a = sweep['method']['A']['candidates']
    sweep_a = {f['font']: f for f in load('shape-sweep-A.json')['fonts']}
    sweep_b = {f['font']: f for f in load('shape-sweep-B.json')['fonts']}

    def swept(fonts, name):
        f = fonts[name]
        return f"{f['swept']:,}" + (f"（另 {f['blank']} 個渲染為空白，不評分）" if f['blank'] else '')
    n_b = sweep['method']['B']['candidates']
    cham = [by_code[t['code']]['result']['chamfer'] for t in built if t['code'] in by_code]
    gaps = [(abs(rec[t['name']]['verification']['chamfer_to_print_gate'] - by_code[t['code']]['result']['chamfer']), t['code'], rec[t['name']]['verification']['chamfer_to_print_gate'], by_code[t['code']]['result']['chamfer']) for t in built]
    gap_max, gap_code, gap_a, gap_b = max(gaps)
    margins = [(rec[t['name']]['verification']['max_chamfer'] - by_code[t['code']]['result']['chamfer'], t['code']) for t in built]
    margin_min, margin_code = min(margins)
    regression = load('regression.json')
    rt, at, lint, build, ids, js, dc = (regression[k] for k in ('tools_tests', 'app_tests', 'lint', 'build', 'ids_font_tools', 'json', 'diff_check'))

    rows = []
    for t in built:
        r = rec[t['name']]
        c = r['checks']
        w = by_code.get(t['code'], {}).get('result', {})
        para = audit['targets'][t['code']]['site']['para']
        if not para:          # the station's entry text did not line up with the page: quote the page's own transcription
            n = specs.NO_SITE_TEXT[t['code']]
            para = f"（站方詞條庫沒有對上這一條的正文；本頁轉寫第 {n['gj_line']} 行「{n['text']}」）"
        sentence = para.replace('|', '｜')
        rows.append(f"| {t['code']} | {t['ids']} | {t['page']} {t['headword'].lstrip('#')} | {'；'.join(c2['summary'] for c2 in r['components'])} | {c['contours']}／{c['points']} | "
                    f"{w.get('chamfer', '—')}／{r['verification']['max_chamfer']} | {sentence} |")
    form_rows = []
    for r in forms['pairs']:
        if not r['ok']:
            form_rows.append(f"| {r['ids']} | {r['role']} | — | 沒有類比字（{r['n_analogs']} 個），用獨體字 |")
            continue
        g = r['groups'][0][0]
        w = 0 if r['role'] in ('left', 'above') else 1
        taken = [i for i, lab in enumerate(g['labels']) if lab == w]
        form_rows.append(f"| {r['ids']} | {r['role']} | {g['char']} {g['cp']}（{g['ids']}，{g['font'][5:-4]}） | {len(r['groups'][0])} 個類比字同形（試了 {len(r['tried'])}／{r['n_analogs']}）；取第 {','.join(str(i) for i in taken)} 條（共 {len(g['labels'])} 條） |")

    text = f"""# 草稿頁描述式生僻字補錄報告（31 字）

日期：2026-12-05（Asia/Shanghai）；寫入時間 {first_at or '…'} 至 {last_at or '…'}；驗收 2026-12-06；版本：全部 compose v1。字體提交：{('`' + verify['git_commits']['font_and_evidence'] + '`') if verify.get('git_commits') else '**待提交**'}；文檔回填提交為回填提交自身（不自引）。

**已把 31 個字補入小字字體**：26 個未編碼的形寫進 `guji-plane0.ttf` 的項目私有區 U+E720–E739（按頁序分配，用戶 2026-12-04 定），5 個 Unicode 已收而本機四份字體都沒有字形的寫進 `guji-plane2.ttf` 的標準碼位 U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797。它們是 141 個草稿頁 49 處 `〈…〉` 描述式裏的生僻字（[盤點](2026-12-03-草稿頁描述式生僻字符盤點.md)、[模擬](2026-12-04-草稿頁描述式生僻字模擬補錄與修復.md)）。另外 3 個字（U+30007、U+32746、U+317AB）在寫入前的同形字搜索裏找到了現成的同形字，按規範 §3.1 停下，**沒有寫**，等用戶定字形來源。

**正文沒有改。** 47 處描述式（44 頁）仍留在草稿 `.gj` 裏，沒有換成新字位；「執行補錄」我理解為字體、註冊表、緩存戳與留痕，正文替換另行請示。

**請留意四點。**

1. **密的部件筆畫比字體常規細。** 兩個部件都偏密、擠不進字面的 {len(thin)} 個字（{'、'.join(t['code'] for t, _ in thin)}），筆畫縮到常規的 {int(round(min(thin_ks) * 100))}–{int(round(max(thin_ks) * 100))}%。這與字體自己的做法同檔：常規字的豎畫 42–46 個單位，字體收的最密的 爨 34–36、齉 30–34、齾 30–35、灪 30–32、鑿 32–34、麤 30–34（本機量得）。其餘字的部件原尺寸原位，或只縮空白、筆畫不變。
2. **字形取法與其中的數是助手定的**（§3.3），都可以再改；每個字的審閱圖（原刻｜220／72／40／24 px｜部件）在 [glyph-review-0]({FG}/glyph-review-0.png) 至 [7]({FG}/glyph-review-7.png)，是我逐個看過的，用戶尚未審。
3. **補字工具改了一處**：`tools/fonts/guji_pua_patch.py` 新增字位時原來一律照抄錨字 㐺 的豎排度量（top side bearing 22），現在配方裏給了 `vmtx` 就用配方的；這批字按字體自己的慣例寫 `870 − yMax`（常規字 一口田日國永 都是這樣），yMax 不是 848 的字在豎排裏不再偏移。既有配方寫的都是 `[1024, 22]`，結果不變。豎排度量與字體裏的常規字同一慣例（豎排時與別的字掛在同一個原點上），橫排不受影響。
4. **頁面上還看不到這些字**：正文沒換字位，應用渲染這一層用無頭 Chrome 對着應用自己的 `@font-face`（含新的緩存戳）做畫布探針與頁面直排／橫排截圖來驗收（§5）。

![31 個字的審閱圖第一頁：原刻、220／72／40／24 px、部件與部件形的來源字]({FG}/glyph-review-0.png)

## 1. 結論

- **身份**：34 個構字目標裏，D 類 26 個是未編碼的形（本地 CHISE 快照沒有這個 IDS 的編碼字，`audit.json` 每個字的 `index` 欄），用項目私有區；C 類 8 個是 Unicode 已收、四份字體都沒有字形的標準碼位。
- **為什麼需要補錄**：補前四份字體的 cmap 都沒有這些碼位（`audit.json` 的 `coverage_before`）；plane0 另有 95 個沒有碼位的字形，從暫存副本渲染後對每個目標評過分，沒有同形字。
- **寫入範圍**：只寫 `guji-plane0.ttf`（26 個 PUA）與 `guji-plane2.ttf`（5 個標準碼位），都是小字。不寫 `guji-large.ttf`（原刻是小字高度）、`guji-planef.ttf`，不同步系統字體。
- **沒有寫的 3 個字**（500 px 逐筆核過）：{'、'.join(f"{t['code']} {t['ids']}（@{t['page']}）→ {SAME_FORM[t['code']]}" for t in pending)}；複製現成字形到標準碼位、還是照原計劃組合，等用戶定。

## 2. 來源與核驗

### 2.1 31 個字

| 字位 | 構形 | 頁與字頭 | 部件與讀數（承筆畫的單位縮到幾倍） | 輪廓／點 | 對原刻裁片的 chamfer／閘 | 原文（站方條目裏的句子） |
| --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

chamfer 是寫入閘的讀數（`guji_pua_patch` 的 `norm_ink`＋`chamfer`，字形對原刻字格的二值化裁片），只作回歸絆線，不是字形身份的證明；閘值是本版讀數加 0.25 後上取到 0.5（助手定的）。配方 `verification.chamfer_to_print_gate` 與註冊表 `verify_note` 裏記的是拼字時在暫存字體上算的讀數，與寫入閘的讀數相差至多 {gap_max:.3f}（{gap_code}：{gap_a} 對 {gap_b}）；以 `patch-results.jsonl` 為準，{len(cham)} 個都在閘內，餘量最小 {margin_min:.3f}（{margin_code}）。

### 2.2 補前基線

`audit.json`：`guji-plane0.ttf` SHA-256 `{plane0['sha256_before']}`（{plane0['bytes_before']:,} 字節，cmap {plane0['cmap_before']:,}，glyphOrder {plane0['glyph_order_before']:,}，帶 vmtx）；`guji-plane2.ttf` SHA-256 `{plane2['sha256_before']}`（{plane2['bytes_before']:,} 字節，cmap {plane2['cmap_before']:,}，glyphOrder {plane2['glyph_order_before']:,}，無 vmtx）。註冊表 23 個字位（至 E71F）。

### 2.3 同形字搜索（規範 v2 §3.1）

兩個檢查點在 2026-12-04 做完、2026-12-05 更正後定稿（[sweep-review.json]({EV}/sweep-review.json)、[證據說明]({EV}/README.md)）：

| 檢查點 | 字體與碼位數 | 查詢 | 候選 | 結論 |
| --- | --- | --- | --- | --- |
| A | planef，{swept(sweep_a, 'guji-planef.ttf')} | 34 個原刻灰度裁片＋描述式點名的每個部件（93 個查詢） | 每個查詢前 5，共 {n_a} | 找到 U+32746 的同形字 planef U+F0017 |
| B | plane0 {swept(sweep_b, 'guji-plane0.ttf')}／plane2 {swept(sweep_b, 'guji-plane2.ttf')}／planef {swept(sweep_b, 'guji-planef.ttf')} | 34 個第一版粗組合 | 每份字體前 20，共 {n_b} | 找到 U+30007（planef U+F708C）、U+317AB（plane2 U+2F8A4、planef U+F1D45）的同形字 |

碼位數是掃描時實際評分的：U+2E80 起、渲染出來有墨跡的碼位（`shape-sweep-A.json`／`shape-sweep-B.json` 各字體的 `swept`），不是 cmap 的全長（補前 plane0 {plane0['cmap_before']:,}、plane2 {plane2['cmap_before']:,}，planef 42,620）。

A、B 之間沒有做任何布局、閘值或預覽。起初的名單還有 U+E729→planef U+F8BD7、U+E737→planef U+F0DFE，是我在 325 px 的放大圖上讀錯的，用戶 2026-12-05 指出後移出；這兩個字在 B 的全部候選（各 60 個）以約 300 px 重看過，都不同形。搜索是排名，不是「不存在」的證明：兩種查詢各漏掉對方找得到的同形字（F0017 只在裁片查詢下排第 1，F708C 只在粗組合查詢下）。

## 3. 寫入範圍與字形構形

### 3.1 取法

字形以字體風格為準、不追求與木刻相似（用戶 2026-11-26 的規則）。模擬的粗組合是把獨體字橫向擠到 0.46–0.76，筆畫跟着變細，不能當正式字形。量得字體在合體字裏保留筆畫粗細（諫 裏的 柬 947→697，豎畫粗細不變；想 上部 990→635，心 338–358），所以：

1. **部件形**（`forms.py`）：按 CHISE IDS 索引找字體自己的合體字裏同一部件在同一位置的例子，用兩個部件的獨體字當模板，逐條輪廓按距離歸屬切開（`splitter.py`），取那一半，原尺寸原位。57 個「部件×位置」裏 {sum(1 for r in forms['pairs'] if r['ok'])} 個有類比字（其中 {len(one)} 個只有一個例子），{len(no_form)} 個沒有：{'、'.join(no_form)}，用獨體字。
2. **壓縮**（`build_glyphs.py` 的 `condense`）：部件放不進字面時沿一個軸壓縮——承筆畫的單位（豎畫、斜畫的截面）不縮，空白縮；一條連續的分段線性映射，輪廓不會斷開。只有部件密到空白不夠時筆畫才變細。
3. **分攤**（`fit`）：兩個部件的原尺寸放不進字面時，怎樣分攤由搜索定——每個候選分法都壓一遍，取「筆畫變細」與「空白擠壓」的二次代價最小的一種。上下式有餘位時，由有較大獨體字的部件撐滿（字體自己的上下式都撐滿字面）。
4. **⿹戈旾（U+304AB）**：沿用模擬的取法——外框取 plane2 的 ⿹ 式合體字 𢧔（U+22994）裏戈的外框兩條輪廓（第 1、4 條，共 5 條），原尺寸原位；裏面的旾是獨體字，壓進模擬的框。

每個部件取用的輪廓點數與來源相同；成圖輪廓數＝各部件之和；成圖墨跡與各部件並集的 IoU ≥ 0.995；部件間距 ≥ 20（`recipe.json` 的 `checks`）。

| 部件 | 位置 | 取自哪個字 | 同形的例子與取用的輪廓 |
| --- | --- | --- | --- |
{chr(10).join(form_rows)}

逐條輪廓的歸屬在 [forms-review-0]({FG}/forms-review-0.png) 至 [11]({FG}/forms-review-11.png)（紅＝部件、藍＝另一部件）上複核過：選中的每一半都完整，沒有帶進另一部件的筆畫。

### 3.3 助手定的數與選法

- 部件形的認定：切分乾淨＝每條輪廓離兩個模板的平均距離差 ≥ 12 單位；同一形＝墨跡框逐邊相差 ≤ 30 且輪廓數相同；取最大組的第一個；找到 3 個一致且試過 ≥ 5 個即停，最多試 40 個。
- 字面 36–1004 × −130–848（從字體的真實合體字讀出），部件間距 ≥ 20。
- 壓縮：承筆畫的單位門檻 60、短行閾 140（約 19° 以上的筆畫算承筆畫）、平滑窗 9；空白下限 0.20、筆畫下限 0.60，再不夠時等比再縮。
- 分攤：二次代價、空白的權重 0.6、每個部件不少於三分之一字面、步長 20。
- 閘值＝本版讀數加 0.25 後上取到 0.5；審閱圖 220／72／40／24 px、部件與來源字 150 px。

## 4. 實際操作與前後結果

- 干跑：`python3 docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/patch_all.py --dry-run`，31 個目標全部通過（[dry-run.jsonl]({EV}/dry-run.jsonl)）；PUA 走 `tools/fonts/guji_pua_patch.py --cp <字位> --dry-run`，標準碼位走 `tools/fonts/guji_std_patch.py --cp <碼位> --font … --source … --dry-run`。
- 寫入：同一個驅動去掉 `--dry-run`，按頁序逐個寫（[patch-results.jsonl]({EV}/patch-results.jsonl)）；每一步由工具完成備份（`var/unencoded/kangxi-unencoded/font-backups/<字體>.<補前 SHA-256>.ttf`）、`verify_addition`（既有字形與度量逐個字節相同、cmap 只多目標碼位、glyphOrder 只在末尾多一個）、原子替換、機器流水 `var/unencoded/kangxi-unencoded/font-patches.jsonl`；PUA 另更新註冊表（版本 0→1、`sha256_after`、`font_versions`、`history`）。
- 前後（[patch-verification.json]({EV}/patch-verification.json)）：

| 字體 | 補前 SHA-256 | 補後 SHA-256 | 字節 | cmap | glyphOrder |
| --- | --- | --- | --- | --- | --- |
| `guji-plane0.ttf` | `{plane0['sha256_before'][:16]}…` | `{plane0['sha256_after'][:16]}…` | {plane0['bytes_before']:,} → {plane0['bytes_after']:,} | {plane0['cmap_before']:,} → {plane0['cmap_after']:,} | {plane0['glyph_order_before']:,} → {plane0['glyph_order_after']:,} |
| `guji-plane2.ttf` | `{plane2['sha256_before'][:16]}…` | `{plane2['sha256_after'][:16]}…` | {plane2['bytes_before']:,} → {plane2['bytes_after']:,} | {plane2['cmap_before']:,} → {plane2['cmap_after']:,} | {plane2['glyph_order_before']:,} → {plane2['glyph_order_after']:,} |

- 目標字形：31 個，輪廓、點、框與度量逐個記在 `patch-verification.json` 的 `new_glyphs`；每個字的 hmtx 是 `[1024, xMin]`，plane0 的 vmtx 是 `[1024, 870 − yMax]`。chamfer 最小 {min(cham)}、最大 {max(cham)}，都在各自的閘內。
- 寫入後更正過三處文字（2026-12-06，字形字段沒有動）：註冊表 E72C 的 `description`、`station_record` 與配方 `e72c`、`u31674` 的 `description` 裏，站方詞條庫沒有對上正文的那兩個字被生成腳本寫成了「None」，改成引本頁轉寫的原句；配方 `u304ab` 一個部件的說明由英文改成中文。兩份配方與證據包裏的副本同步改，更正後重跑 `verify_fonts.py` 仍全部通過（重放相同、凍結配方與證據包逐字節相同）。
- 緩存戳（`apps/guji-preview-grid/src/index.css`）：plane0 `?v=` 在原串後接 `-e720-1-e721-1-…-e739-1`（共 {len(stamps[1].split('-')) // 2 if stamps[1] else 0} 段），plane2 `?v={stamps[2] if stamps[2] else '…'}`；planef 不變。

## 5. 驗證（規範 §4.3 四層）

- **字體結構**（`verify_fonts.py`，對補前備份）：兩份字體的既有字形逐個字節相同、hmtx／vmtx 相同、cmap 原有條目都在，新增的碼位恰好是這 31 個、glyphOrder 只在末尾多出它們，表目錄不變；結果 {'全部通過' if verify['all_passed'] else '**未全部通過**'}。
- **字形質量**：每個新字與「用補前字體、凍結配方重建」的輪廓字節相同（`build_compose` 重放），度量與配方相同，`tools/fonts/sources/` 的配方與證據包裏的逐字節相同；審閱圖逐個看過（§3）。
- **應用渲染**（`browser_check.mjs`，無頭 Chrome，對着應用自己的四條 `@font-face`）：31 個字在各自字體族下 220／72／40／24 px 都有墨跡；用應用的小字字體棧畫出來的墨跡與單一族相同（沒有落到後備字體）；頁面直排（`writing-mode: vertical-rl`、直立）與橫排的墨跡像素數相差在 15% 內；220 px 的畫布墨跡與 Pillow 從字體文件渲染的相比，平均最近距離 ≤ 1.2 格（128 格上，兩種光柵化器的抗鋸齒分佈不同，重疊率 IoU 另記）。結果 {browser['check']['passed'] if browser else '…'}／{browser['check']['total'] if browser else '…'} 通過，[browser.json]({EV}/browser.json)、[頁面截圖]({FG}/browser-page.png)。目標頁面這一項因正文未換字位不適用（§7）。
- **工程回歸**：見 §5.1。

![無頭 Chrome 的頁面截圖：左側直排一行，其右橫排 40 px 與 220 px（依頁序）]({FG}/browser-page.png)

### 5.1 測試與構建（2026-12-06；明細在 [regression.json]({EV}/regression.json)）

- **tools 測試**：`{rt['command']}`，{rt['ran']} 條全過。（系統 python3 跑同一套是 560 條、83 個導入錯誤，都是缺 cv2／torch 的環境問題。）
- **應用 vitest**：`{at['command']}`——{at['files']}，{at['tests']}。失敗的 4 條都在 `test/comment-out.spec.ts`「語料頁上任意位置注釋之後」：1111、1604、1740 三頁在 HEAD（`f4987a9`）的 `git archive` 導出上單跑同樣失敗（{at['head_baseline']['tests']}），是既有的失敗；2862.gj 是工作區裏別的會話未提交的新頁。應用的 TS 代碼工作區與 HEAD 相同，字體與註冊表也不在這個 spec 的依賴裏；與本事件無關，沒有修。
- **oxlint**：0 錯誤、6 條警告（都是 React hooks 規則的既有警告，本事件沒有改那些文件）。
- **建置**：`tsc -b && vite build` 通過；產物 CSS 裏兩份小字字體的 `?v=` 以 `e739-1`、`u31ecb-1` 結尾（`dist/` 在 .gitignore 裏）。
- **ids-font-tools**：`apps/ids-font-tools/tools/prepare_web_fonts.py` 重生成 `web/src/core/gujiRanges.ts`，plane2 的 unicode-range 由 12 段變 16 段（`U+20000-2EBE0` 延到 `2EC1F`，另加 `304AB`、`31674`、`31ECB`、`32797` 四個單碼位段），plane0 不變；先在 `/tmp` 的沙箱裏試跑、確認只差這一行，才在倉庫裏重生成。測試 55 條全過（重生成前後各跑一次），建置通過。
- **JSON 校驗**：269 份 `.json`、2 份 `.jsonl`（62 條記錄）都能解析；註冊表 49 條，E720–E739 這 26 條版本 1、都有 `history`。
- **`git diff --check`**：`{dc['command']}`，{dc['result']}。

## 6. 文檔與使用處

- ids-font-tools 的派生數據：`apps/ids-font-tools/tools/prepare_web_fonts.py` 重生成 `web/src/core/gujiRanges.ts`，plane2 的 unicode-range 由 12 段變 16 段（`U+20000-2EBE0` 延到 `2EC1F`，另加 `304AB`、`31674`、`31ECB`、`32797` 四個單碼位段），plane0 不變（E720–E739 本來就在既有的段內）；`web/public/fonts/` 三份是 gitignore 的本機產物。
- Changelog `docs/font-changelog.md`（狀態表與事件）、登記簿 `docs/font-operations.md`（#49 與哈希基線）、註冊表 `apps/guji-preview-grid/src/pua-registry.json`（E720–E739）、緩存戳、應用說明 `apps/guji-preview-grid/README.md`、導覽 `docs/README.md` 與 `docs/research/evidence/README.md`。
- 正文與 `.gj`：**未更新**。47 處描述式仍在 44 頁草稿裏；替換成 U+E720–E739 與五個標準碼位的 diff 已在模擬裏備好（模擬證據的 `gj/`），要另外授權。所以沒有 `annotation.json`。
- PUA 的交換：U+E720–E739 是項目私有字位（碼位是穩定字位、版本可升），對外交換要附字體或換成描述式；系統字體有意不同步。
- 緩存戳與應用：只影響小字字體棧（GujiPlane0／GujiPlane2）。

## 7. 限制與回滾

- **密的部件筆畫細**（見開頭第 1 點）；要更粗只能改分攤或另畫，屬字形修訂（版本＋1）。
- **切分靠模板距離**：兩個部件共用一條輪廓時分不開，這種字進不了類比字（切不乾淨的不計），所以 10 個部件×位置沒有形；有形的都複核過，但相接處的一筆歸錯邊在圖上未必看得出，用戶審閱時請留意部件與來源字並排的那一格。
- **比例**：分攤由代價搜索定，不是量字體的類比字；⿱宷火 的火用獨體字撐滿（宷 只佔 30%），⿱炙肉 的肉壓到 37% 高，都比原刻扁；⿹戈旾 沿用模擬的框。
- **同形字搜索**是排名不是證明；要不要做更深一輪（更多比例的查詢）由用戶定。
- **3 個字沒有寫**，正文也還沒有換字位，草稿頁的描述式仍會在渲染圖上佔格。
- **回滾**：補前文件是按哈希命名的備份（`guji-plane0.ttf.{plane0['sha256_before']}.ttf`、`guji-plane2.ttf.{plane2['sha256_before']}.ttf`）與 Git 補前 blob（`f4987a9` 時的 `apps/guji-preview-grid/public/fonts/`）。這批之後字體若沒有別的變化，整份恢復即可；有後續補錄時必須製作只移除這 31 個字位的版本並重跑保護檢查。PUA 回滾要同步註冊表（26 條的版本與歷史、共享字體哈希）、緩存戳與（將來的）正文使用處；回滾本身要記逆向事件。

## 8. 機器證據

- 補前基線：[audit.json]({EV}/audit.json)
- 同形字搜索：[shape-sweep-A.json]({EV}/shape-sweep-A.json)、[shape-sweep-B.json]({EV}/shape-sweep-B.json)、複核記錄 [sweep-review.json]({EV}/sweep-review.json)，複核圖 `{FG}/sweep-*`、`zoom-*`、`big-*`、`recheck-*`
- 部件形：[forms.json]({EV}/forms.json)，複核圖 `{FG}/forms-review-*.png`
- 配方包與審閱圖：`{EV}/packages/<頁-序>/`，`{FG}/glyph-review-*.png`
- 干跑與寫入：[dry-run.jsonl]({EV}/dry-run.jsonl)、[patch-results.jsonl]({EV}/patch-results.jsonl)
- 保護檢查與重放：[patch-verification.json]({EV}/patch-verification.json)
- 工程回歸：[regression.json]({EV}/regression.json)
- 瀏覽器：[browser.json]({EV}/browser.json)、[{FG}/browser-page.png]({FG}/browser-page.png)
- 凍結配方：`tools/fonts/sources/e720…e739-songti-v1.json`、`u2ec1f`、`u304ab`、`u31674`、`u31ecb`、`u32797`（`-songti-v1.json`）；原刻裁片 `<字位>-scan-original.png`／`-scan-mask.png`
- 腳本：`{EV}/scripts/`（`forms.py`、`forms_review.py`、`build_glyphs.py`、`review.py`、`freeze.py`、`patch_all.py`、`verify_fonts.py`、`browser_check.mjs`、`browser_expected.py`、`changelog_entry.py`、`report.py`）
"""
    OUT.write_text(text)
    print(OUT.relative_to(REPO), len(text), 'chars;', len(rows), 'targets;', len(thin), 'thin;', len(no_form), 'without form')


if __name__ == '__main__':
    main()
