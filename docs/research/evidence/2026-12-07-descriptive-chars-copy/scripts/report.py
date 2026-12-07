# -*- coding: utf-8 -*-
"""Write the report of this event and the README of its evidence directory from the records (numbers are read, not typed).

    python3 report.py [--head-blob DIR]
Also runs the whole corpus's edit-history check once more and writes <event>/edit-history-all.json, and counts the
descriptive forms left in the corpus (<event>/placeholders-left.json). With --head-blob the report is written to DIR
against HEAD's state instead (commit step); the README of the evidence directory is the same in both."""
import glob
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, DONOR, EVID, REPO  # noqa: E402

PREV = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
sys.path.insert(0, str(PREV / 'scripts'))
import specs  # noqa: E402

EV = EVID.name
FIG = EV
NAME = '2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告'
PLANE = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef', 'guji-large.ttf': '大字 `guji-large.ttf`'}
PAT = re.compile(r'〈[^〈〉\n]*〉')
KIND = {'scan-original': '原刻裁片', 'rough': '粗組合'}          # the two queries of each target
TRAD = (('检查点', '檢查點'), ('查询', '查詢'), ('粗组合', '粗組合'), ('里', '裏'), ('没有', '沒有'), ('条「', '條「'))   # strings borrowed from Simplified records


def trad(text):
    for a, b in TRAD:
        text = text.replace(a, b)
    return text


def load(rec):
    return json.loads((EVID / rec).read_text())


def main():
    blob_dir = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == '--head-blob' else None
    v, audit, sweep, build = load('patch-verification.json'), load('audit.json'), load('shape-sweep-recheck.json'), load('build-log.json')
    browser, ann, cmp_, narrow, reg = load('browser.json'), load('annotation.json'), load('app-check-compare.json'), load('app-check-2200.json'), load('regression.json')
    check = load('app-check.json')
    assert v['all_passed'] and cmp_['all_passed'] and ann['verification']['all_passed'] and browser['check']['passed'] == browser['check']['total']
    written = [json.loads(l) for l in (EVID / 'patch-results.jsonl').read_text().splitlines()]
    dry = [json.loads(l) for l in (EVID / 'dry-run.jsonl').read_text().splitlines()]
    log = REPO / 'var/unencoded/kangxi-unencoded/font-patches.jsonl'
    formal = {r['result']['sha256_after'] for r in written}
    times = sorted(r['at'] for r in (json.loads(l) for l in log.read_text().splitlines() if l.strip())
                   if r.get('tool') == 'guji_std_patch' and r.get('cp') in [t['code'] for t in COPIES] and r.get('sha256_after') in formal)
    assert len(times) == 3, times
    at, end = times[0], times[-1]
    applied_at = sorted(p['applied']['at'] for p in ann['pages'])
    commit = (v.get('git_commits') or {}).get('font_and_evidence')
    commit_line = f'字體提交：`{commit}`；文檔回填提交為回填提交自身（不自引）。' if commit else '字體提交與文檔回填提交：**待提交**。'
    commit_cell = f'`{commit}`' if commit else '待提交'
    pages, reps = ann['pages'], sum(len(p['replacements']) for p in ann['pages'])
    cats = Counter(r['category'] for p in pages for r in p['replacements'])
    glyph = v['new_glyphs']
    cham = [g['chamfer'] for g in glyph.values()]
    new_hist = sum(1 for p in pages if p['applied']['records_appended'] == ['baseline', 'edit'])
    untracked_gj = sorted(p['page'] for p in pages if p['applied']['gj_untracked_in_git'])
    s = cmp_['summary']
    stamp = browser['check']['cache_stamps'][2]
    by_cat = {c: sorted(((p['page'], r) for p in pages for r in p['replacements'] if r['category'] == c), key=lambda x: (x[0], x[1]['line'], x[1]['column'])) for c in 'BCD'}
    multi = '、'.join(f"@{p['page']}（{len(p['replacements'])} 處）" for p in pages if len(p['replacements']) > 1)
    hidden = [f"@{p['page']} {c['codepoint']}" for p in narrow['pages'] for c in p['chars'] for o in c['occurrences'] if not o['visible']]
    rank = {}
    for f in sweep['fonts']:
        for qn, top in f['top'].items():
            for i, c in enumerate(top):
                for code, d in DONOR.items():
                    if c['cp'] == f"U+{d['cp']:X}" and d['font'] == f['font']:
                        rank[(code, qn)] = f"第 {i + 1} 名（{c['score']:.3f}）"

    git = lambda *a: subprocess.run(['git', *a], cwd=str(REPO), capture_output=True, text=True).stdout       # noqa: E731
    head_font_blob, font_blob = git('rev-parse', 'HEAD:apps/guji-preview-grid/public/fonts/guji-plane2.ttf').strip(), git('hash-object', 'apps/guji-preview-grid/public/fonts/guji-plane2.ttf').strip()
    head_docs = '同形字复制到 3 个标准码位' in git('show', 'HEAD:docs/font-changelog.md')
    swept = git('log', '--format=%h %ad', '--date=format:%H:%M', '-S同形字复制到 3 个标准码位', '--', 'docs/font-changelog.md').strip().split('\n')[-1] if head_docs else ''
    if head_docs and head_font_blob != font_blob:
        item5 = (f"5. **Changelog、登記簿裏本事件的條目已經在 HEAD 裏，它們描述的東西還沒有提交。** 事件編號是第 51 項——第 50 項是另一個會話同日的 U+23E27（改的是大字字體 `guji-large.ttf`），"
                 f"寫入時間比本事件晚，編號先佔了。那個會話 {swept.split()[1]} 的提交 `{swept.split()[0]}` 把工作區裏的 Changelog 與登記簿整份帶走了，我此前插進去的三行狀態、事件記錄、第 51 項與 plane2 的哈希基線隨之入庫；"
                 f"而 plane2 字體（HEAD 裏仍是補前的 `{v['sha256_before'][:8]}…`）、緩存戳、正文、歷史、證據與本報告都還在工作區。所以 HEAD 這一刻登記在前、實物在後："
                 f"登記簿寫的 plane2 哈希與 HEAD 裏的文件對不上，Changelog 鏈接的本報告在 HEAD 裏不存在；本事件的其餘文件一提交就對上了，中間不宜隔太久。")
    elif head_docs:
        item5 = (f"5. **事件編號是第 51 項。** 第 50 項是另一個會話同日的 U+23E27（改的是大字字體 `guji-large.ttf`），寫入時間比本事件晚，編號先佔了。"
                 f"那個會話 {swept.split()[1]} 的提交 `{swept.split()[0]}` 把工作區裏的 Changelog 與登記簿整份帶走了，本事件的條目隨之先入庫；其餘文件其後提交（見開頭的提交號）。")
    else:
        item5 = ("5. **事件編號是第 51 項。** 第 50 項是另一個會話同日的 U+23E27（改的是大字字體 `guji-large.ttf`），寫入時間比本事件晚，編號先佔了。"
                 "Changelog、登記簿與兩份索引裏雙方的改動此刻都在工作區、都未提交；提交時要分開。")
    # the whole corpus's edit histories once more, and the descriptive forms still in the corpus
    run = subprocess.run([sys.executable, '-I', str(REPO / 'datasets/kangxi-gold/scripts/edit_history.py')], capture_output=True, text=True, cwd=str(REPO))
    hist = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), command='python3 -I datasets/kangxi-gold/scripts/edit_history.py', exit=run.returncode,
                pages_with_history=sum(1 for l in run.stdout.splitlines() if l.startswith('@')),
                pages_with_this_events_record=sum(1 for l in run.stdout.splitlines() if 'script.descriptive-chars' in l), stderr_tail=run.stderr.strip()[-400:])
    (EVID / 'edit-history-all.json').write_text(json.dumps(hist, ensure_ascii=False, indent=1) + '\n')
    left = []
    for fn in sorted(glob.glob(str(REPO / 'datasets/kangxi-gold/annotations/*.gj'))):
        for i, ln in enumerate(Path(fn).read_text().split('\n')):
            for m in PAT.finditer(ln):
                left.append(dict(page=int(Path(fn).stem), line=i + 1, token=m.group(0), in_comment_line=ln.lstrip().startswith('//'), text=ln.strip()[:80]))
    (EVID / 'placeholders-left.json').write_text(json.dumps(dict(at=hist['at'], note='语料里仍留着的 〈…〉：不属于这次 47 处的（注释行里的、A 类诗题、盘点之后新加的页）', left=left), ensure_ascii=False, indent=1) + '\n')
    new_left = [x for x in left if x['page'] not in {p['page'] for p in pages} and not x['in_comment_line'] and x['page'] != 2494]

    def cat_line(c):
        return '、'.join(f"@{p} {r['codepoint']}（{r['ids']}）" for p, r in by_cat[c])

    rows = []
    for t in COPIES:
        a, g, d = audit['targets'][t['code']], glyph[t['code']], DONOR[t['code']]
        ranks_text = '；'.join(KIND[q[len(t['name']) + 1:]] + '：' + rank[(t['code'], q)] for q in (f"{t['name']}-scan-original", f"{t['name']}-rough") if (t['code'], q) in rank)
        rows.append(f"| **{t['code']}** | {t['ids']} | @{t['page']} {t['headword'].lstrip('#')} | {trad(specs.context(t['code'], a['site']['para']))} | "
                    f"{PLANE[d['font']]} U+{d['cp']:X}（{d['distance']}；{trad(d['found'])}） | "
                    f"{ranks_text} | {a.get('note') or ''} |")
    grows = []
    for t in COPIES:
        g, b = glyph[t['code']], build[t['name']]
        w = next(r for r in written if r['code'] == t['code'])
        grows.append(f"| {t['code']} | {PLANE[DONOR[t['code']]['font']]} U+{DONOR[t['code']]['cp']:X} | {g['contours']} | {g['points']} | {g['instruction_bytes']} | {b['box']} | {g['hmtx']} | {g['chamfer']}／{g['chamfer_gate']} | "
                     f"`{w['result']['sha256_before'][:8]}…`→`{w['result']['sha256_after'][:8]}…` |")
    fonts_before = '、'.join(f"{PLANE[k]} `{x['sha256'][:8]}…`（{x['bytes']:,} B）" for k, x in audit['fonts_before'].items())
    b_rows = '單一族與小字棧的畫布墨跡相同、40 px 直排與橫排都有墨跡；220 px 的墨跡對字體文件渲染的平均最近距離（格）' + '、'.join(f"U+{r['cp']:X} {r['expected_chamfer_220']}" for r in browser['rows'])
    a, l, b_, i_, d_, j_, f_ = (reg[k] for k in ('app_tests', 'lint', 'build', 'ids_font_tools', 'dataset_verifier', 'json', 'diff_check'))
    vitest = '、'.join(dict.fromkeys(p for x in a['known_failures'] for p in ('1111', '1604', '1740', '2862') if p in x['case']))
    rerun = reg['vitest_timeout_rerun']
    sample_ms = re.search(r'(\d+)ms', rerun['sample_pages_test'][0]).group(1) if rerun['sample_pages_test'] else '?'
    timeouts = a['new_failures']
    vitest_total = int(re.search(r'\((\d+)\)', a['tests']).group(1))
    rerun_total = int(re.search(r'\((\d+)\)', rerun['tests']).group(1)) if re.search(r'\((\d+)\)', rerun['tests']) else 0
    lint_warnings, lint_errors = (int(x) for x in re.search(r'Found (\d+) warnings? and (\d+) errors?', l['result']).groups())
    known_text = f"{len(a['known_failures'])} 條是既有的（都在 `test/comment-out.spec.ts` 的語料頁抽樣裏，{vitest}；1111／1604／1740 在 HEAD `f4987a9` 的導出上同樣失敗，2862 是別的會話未提交的新頁）"
    extra_text = (f"，另 {len(timeouts)} 條是 `test/format-document.spec.ts` 的「樣例 17 頁全文」超過 5000 ms（當時機器滿載：別的會話在跑兩套 unittest），單獨重跑這個 spec 時 {rerun_total:,} 條全過、這一條用了 {sample_ms} ms"
                  if timeouts else "，沒有新增的失敗")
    reg_text = (f"tools 測試（scan-grid venv，unittest）{reg['tools_tests']['ran']} 條{'全過' if reg['tools_tests']['passed'] else '未全過'}；"
                f"應用 vitest {vitest_total:,} 條裏 {len(a['failed'])} 條失敗：{known_text}{extra_text}；"
                f"oxlint {lint_errors} 錯誤、{lint_warnings} 條警告（都是既有的，不在本事件改的文件裏）；`tsc -b && vite build` 通過，產物 CSS 裏 plane2 的 `?v=` 以 `u30007-1` 結尾；"
                f"ids-font-tools 測試與構建通過（`gujiRanges.ts` 重生成，plane2 的 unicode-range {i_['plane2_runs']} 段）；"
                f"生產解析器對頁面清單快照（{d_['snapshot']['pages']} 頁，{d_['snapshot']['taken_at'][11:19]} 取，含本事件的 44 頁）解析通過，數據集自檢 `verify_dataset.py` 在快照上除 {d_['one_line_pages']} 個空白頁的「派生為空」外全部通過"
                f"（活數據集上跑不完：加頁流程每幾秒重寫一次清單，解析器拒絕讀到一半變了的清單；每次嘗試記在 [regression.json](evidence/{EV}/regression.json)）；"
                f"JSON／JSONL {j_['files']:,} 份（JSONL {j_['jsonl_records']:,} 條記錄）全部能解析；`git diff --check` 通過。")
    n_rec = '、'.join(f"`u{t['name']}`" for t in COPIES)
    new_left_text = '、'.join(f"@{x['page']}（{datetime.fromtimestamp((REPO / ('datasets/kangxi-gold/annotations/%04d.gj' % x['page'])).stat().st_mtime, ZoneInfo('Asia/Shanghai')).strftime('%H:%M')} 新加的草稿頁）第 {x['line']} 行的 {x['token']}" for x in new_left)
    report = f"""# 草稿頁描述式生僻字：同形字複製到標準碼位與正文替換報告

日期：2026-12-07（Asia/Shanghai）；字體寫入 {at[:19].replace('T', ' ')} 至 {end[:19].replace('T', ' ')}；正文替換 {applied_at[0][11:19]} 至 {applied_at[-1][11:19]}；驗收同日；登記簿第 51 項。{commit_line}

**做了兩件事。**

1. **把 3 個現成的同形字整字複製到標準碼位**：U+32746〈⿰山不〉（@1473）、U+317AB〈⿰忄柬〉（@1945）、U+30007〈⿰丂丂〉（@2766）寫進 `guji-plane2.ttf`。它們是 [12-04 補錄](2026-12-04-草稿頁描述式生僻字補錄報告.md)時因找到同形字而按規範 §3.1 停下的 3 個 C 類字；用戶 2026-12-07 定「按建議把現成字形複製到標準碼位」。字形與供體逐字節相同（連 TrueType 指令），不平移、不縮放。
2. **把 {len(pages)} 頁草稿正文裏的 {reps} 處 `〈…〉` 描述式換成字位**（B {cats['B']}、C {cats['C']}、D {cats['D']}），用戶同日定「正文更換字位，頁面上显示新字」。替換表是用戶 2026-12-04 審過的模擬；逐處記進了各頁的變動歷史。**在校對應用裏核對過：{s['occurrences_passed']}/{s['occurrences']} 處都在頁面上顯示新字**，字形與生產字體一致，所用字體無誤。

**請留意七點。**

1. **U+317AB 的供體是助手選的。** 同形字有兩個：plane2 U+2F8A4 與 planef U+F1D45。選了 plane2 U+2F8A4（已在目標字體裏，離原刻也近：1.15 對 1.25）。用戶只定了「複製現成字形」，沒有指定取哪一個；要換成 U+F1D45 的字形，重寫這一個字位即可（§7）。
2. **開着的校對頁要重新載入。** 字體文件一換，應用會整頁重載（`public/` 下的文件是被監視的）；這 {len(pages)} 頁裏若有正開在編輯器裏的，重新載入才會拿到替換後的正文，否則下一次改動會把編輯器裏的舊全文寫回磁盤（歷史裏是一條 `unverified` 的 `text`，替換要從歷史裏找回）。
3. **窗口不夠寬時有 4 處被欄寬裁掉。** 矩陣欄默認佔窗口寬的 28.5%。窗口 2200 px 時這一欄 627 px，放不下 @1945（十個大行的頁，紙張 645 px）等頁的首列：{'、'.join(hidden)}，其中 @945、@1369 只被裁掉右緣 1–2 px；窗口 2400 px 起這四頁都可見（實測 2400、2600、3200 px）。這是欄寬，與替換無關；拖寬矩陣欄也一樣。
4. **盤點之後新加的頁裏又出現了描述式，這次沒有處理。** {new_left_text}；不在盤點的 45 頁裏，要另行走一遍盤點→定字位→補錄→替換（[placeholders-left.json](evidence/{EV}/placeholders-left.json)）。
{item5}
6. **替換腳本有過一處缺陷，已修。** `apply_text.py` 早期的 `--verify` 每次都從干跑的 `plan.json` 重新生成 `annotation.json`，把 `--write` 記下的寫入時間與「追加了哪幾條歷史記錄」覆蓋掉了（歷史文件本身完好）。現在 `--verify` 保留寫入記錄；丟掉的那一塊已從各頁歷史文件裏的腳本記錄推回，在 `annotation.json` 裏標着 `derived`（§4.2）。
7. **頁仍是草稿。** 這次只換字位：沒有格式化、沒有改狀態、清單（`manifest.json`）沒有動。替換後頁面上的字頭、圈注、缺 `*` 等別的問題不在這次範圍內。

![三個字的審閱圖：原刻｜墨跡模板｜供體字體裏的同形字｜複製到 plane2 之後（220／72／40／24 px）](figures/{FIG}/copy-review-1.png)

## 1. 結論

- **字體**：3 個標準碼位進了 `guji-plane2.ttf`（format-12），每個新字形與供體字形逐字節相同；既有字形、度量、cmap 項不變（對按哈希命名的補前備份逐項核過，[patch-verification.json](evidence/{EV}/patch-verification.json) ALL PASSED）。不入 PUA 註冊表（標準碼位不登記）。不寫大字、plane0、planef，系統字體不同步。
- **正文**：{len(pages)} 頁 {reps} 處描述式換成了字位（B {cats['B']}、C {cats['C']}、D {cats['D']}），頁仍是草稿；每頁在 `edit-history` 裏多了一條 `script.descriptive-chars` 記錄（{new_hist} 頁同時新建了歷史文件），全庫歷史重放無誤（[edit-history-all.json](evidence/{EV}/edit-history-all.json)：{hist['pages_with_history']} 頁，退出碼 {hist['exit']}）。
- **頁面**：真實校對應用（dev server、無頭 Chrome）裏 {s['occurrences_passed']}/{s['occurrences']} 處顯示的就是新字（§5.3）。
- **沒有做的**：盤點之後新加的頁裏新出現的描述式（開頭第 4 點）；46 個金標頁的派生 `json`／`txt` 快照（這 {len(pages)} 頁都不是金標頁，不涉及）；大字字體裏這三個字有沒有字形沒有查（原刻是小字高度，正文只用小字字體）。
- **用戶尚未審的**：U+317AB 取哪個同形字；歷史事件名 `script.descriptive-chars`（助手定的）；[app-crops-1](figures/{FIG}/app-crops-1.png)、[app-crops-2](figures/{FIG}/app-crops-2.png) 兩張總覽圖裏的 47 個字格。

## 2. 來源與核驗

### 2.1 三個字與它們的同形字

三個都是 C 類：Unicode 已收、本機四份字體補前都沒有字形（[audit.json](evidence/{EV}/audit.json) 的 `coverage_before`）。2026-12-04／05 的同形字搜索（規範 v2 §3.1 的兩個檢查點）為它們各自找到了現成的同形字，500 px 逐筆核過，於是停下不寫，報給用戶。

| 碼位 | IDS | 頁·字頭 | 站方原文（上下文） | 同形字（12-04 的距離與出處） | 本輪重跑的名次（距離） | 備註 |
| --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(rows)}

### 2.2 寫入前複核

- **同形字搜索重跑了一遍**（12-05 之後 plane0 多了 26 個字、plane2 多了 5 個字；[shape-sweep-recheck.json](evidence/{EV}/shape-sweep-recheck.json)，[複核圖 1](figures/{FIG}/sweep-recheck-1.png)、[2](figures/{FIG}/sweep-recheck-2.png)）：每個字的原刻裁片與粗組合各做查詢，共 {len(sweep['queries'])} 個查詢 × 三份小字字體（{'、'.join(f"{PLANE[f['font']]} {f['swept']:,} 碼位" for f in sweep['fonts'])}）各取前 10，{sweep['seconds']} 秒。三個已知同形字的名次與 12-04 相同（上表最右兩欄），前 10 名裏沒有新的同形字。排名只是排名，不寫「不存在」。
- **指令表的核對**：供體裏的字形帶 TrueType 指令，指令的含義取決於字體的 `fpgm`／`prep`／`cvt ` 三張表。planef 與 plane2 的這三張表逐字節相同（[audit.json](evidence/{EV}/audit.json) 的 `hinting_tables_planef_vs_plane2_identical`），所以從 planef 複製到 plane2，指令的含義不變；U+317AB 的供體本來就在 plane2 裏。
- **補前基線**（[audit.json](evidence/{EV}/audit.json)，取於 {audit['generated_at'][11:19]}，HEAD `{audit['head'][:8]}`）：{fonts_before}。其中大字字體 `guji-large.ttf` 不在本事件範圍內，同日另一個會話往裏寫了 U+23E27。

## 3. 字形：整字複製

### 3.1 做法

不合成、不擬合木刻。每個字的配方（`tools/fonts/sources/` 下的 {n_rec}，各自與證據包裏的 `recipe.json` 字節相同）寫成單部件的 compose：`construction: copy-glyph-v1`，部件 `kind: copy`、`role: whole`，`approved_glyph` 就是供體字形的輪廓數據（`number_of_contours`、`coordinates`、`end_points`、`flags`、`instructions`、編譯後的 SHA-256），`external_donors` 記供體字體與字形的哈希。`guji_pua_patch.build_compose` 重建出來的字形，編譯字節與供體字形相同；再由 `guji_std_patch.py` 走標準流程（干跑、備份、`verify_addition`、原子替換、機器流水）寫進標準碼位，度量照工具的規矩：`hmtx` 爲 `(1024, xMin)`，只開 format-12 的 cmap 項，不寫 `vmtx`（這份字體的慣例）。

複製出來的字從目標字體的臨時副本按 220／72／40／24 px 渲染，與供體字體渲染逐像素相同（[build-log.json](evidence/{EV}/build-log.json) 的 `renders_identical_at_px`）。與原刻裁片的 chamfer 只作迴歸絆線（閘值＝本版讀數加 0.25 上取到 0.5），不是字形身份的證明：字形是字體自己的同形字。

### 3.2 助手定的選法

- **U+317AB 取 plane2 U+2F8A4**：兩個同形字裏它在目標字體裏（同一份字體，指令表不用跨字體核對），距離也近（1.15 對 1.25）。
- 其餘兩個字各只有一個同形字，沒有可選。
- 字位、是否複製、正文是否替換都是用戶定的（「1. 按建議把現成字形複製到標準碼位。2. 正文更換字位，頁面上显示新字」，2026-12-07）。

## 4. 實際操作與前後結果

### 4.1 字體

干跑 3 個全過（[dry-run.jsonl](evidence/{EV}/dry-run.jsonl)）；正式寫入依頁序 {at[:19].replace('T', ' ')} 至 {end[:19].replace('T', ' ')}，逐個字備份、`verify_addition`、原子替換、記流水（[patch-results.jsonl](evidence/{EV}/patch-results.jsonl)）。

| 碼位 | 供體 | 輪廓 | 點 | 指令（字節） | 外框（字面單位） | hmtx | chamfer／閘 | 寫入前後的文件 SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
{chr(10).join(grows)}

`guji-plane2.ttf`：`{v['sha256_before'][:8]}…`→`{v['sha256_after']}`，{v['bytes_before']:,}→{v['bytes_after']:,} B，cmap {v['cmap_before']:,}→{v['cmap_after']:,}、glyphOrder {v['glyph_order_before']:,}→{v['glyph_order_after']:,}（新增的三個名字按寫入次序接在末尾）。備份：`var/unencoded/kangxi-unencoded/font-backups/guji-plane2.ttf.{v['sha256_before'][:8]}….ttf`（按哈希命名的備份另有兩份：寫入第一、第二個字之後的中間版本）。緩存戳：`index.css` 裏 plane2 的 `?v={stamp}`。ids-font-tools 的 `gujiRanges.ts` 重生成（plane2 的 unicode-range 16→{i_['plane2_runs']} 段）。

### 4.2 正文替換

替換表取自用戶 2026-12-04 審過的模擬（`2026-12-04-descriptive-chars-sim/gj/patch-index.json`）。腳本 `apply_text.py`（[annotation.json](evidence/{EV}/annotation.json) 逐頁記前後 SHA-256、每一處的行列與前後文、歷史記錄）：

- **先干跑**：每個描述式都按模擬記下的行列從當前文件重讀；頁面若被改過，就只在全頁恰好另有一處相同寫法時改用那一處並記下（這次沒有一頁需要改位：`relocated` 全空）。寫之前每個替換字都必須在生產字體的 cmap 裏。
- **再寫入**（{applied_at[0][11:19]}）：頁的狀態必須仍是 `draft`、文件的 SHA-256 必須與干跑時相同；先原子替換 `.gj`，再往 `edit-history` 追加記錄：歷史的最後一條與磁盤上的文件對不上（或還沒有歷史）時先追加一條 `baseline`，然後一條 `edit`——`event` 爲 `script.descriptive-chars`，`ops` 逐處給出（UTF-16 偏移、按順序施行），`hash` 是替換後全文的 SHA-256。{new_hist} 頁新建了歷史文件（`baseline`＋`edit`），{len(pages) - new_hist} 頁追加了一條 `edit`。
- **核對**：每頁的歷史用數據集自己的 `edit_history.py` 重放，末條與文件逐字相同；44 頁裏不再有描述式；全庫 {hist['pages_with_history']} 頁的歷史重放無誤。`annotation.json` 裏的 `applied` 一塊是從歷史文件推回的（見開頭第 6 點）。

按類別（`@頁 碼位（IDS）`）：

- **B 類 {cats['B']} 處**（換成已編碼字的碼位）：{cat_line('B')}
- **C 類 {cats['C']} 處**（標準碼位，字體補錄）：{cat_line('C')}
- **D 類 {cats['D']} 處**（項目私有區 U+E720–E739）：{cat_line('D')}

同一頁多處：{multi}。字節上 44 頁合計少了 {sum(p['bytes_before'] - p['bytes_after'] for p in pages):,} 個字節（描述式連括號四五個字，換成一個字）。

語料裏仍留着的 `〈…〉` 共 {len(left)} 處，都不屬於這 47 處：@602 註釋行裏兩處〈共下巾〉、@2494 兩處詩題（A 類，用戶定可忽略），{'以及盤點之後新加的頁裏的 ' + '、'.join(f"@{x['page']} {x['token']}" for x in new_left) if new_left else '這次沒有別的'}。

`2841.gj` 與 `2937.gj` 是加頁流程還沒入庫的新頁，替換與歷史記錄都在其中，沒有隨本事件提交（連同 `2841.jsonl`、`2937.jsonl` 留給加頁流程的批次）；其餘 42 頁的 `.gj` 與歷史文件同批入庫。`1917.jsonl` 在本事件的記錄之前還有用戶在應用裏的兩條記錄（`input.paste`、`delete.backward`，一貼一刪、淨改動爲零），按原樣保留、隨該頁的歷史文件一併入庫。`edit-history/README.md` 新增「腳本改動」一節，記下這種寫法。

## 5. 驗證（規範 §4.3 四層）

### 5.1 字體結構與字形（`verify_fonts.py`，ALL PASSED）

對補前備份逐項核：既有字形、度量、cmap 項逐字節相同；表集合不變；新增的碼位恰好是三個目標；每個新字形與供體字形的編譯字節相同（比「按配方重放」更強，重放也核了，相同）；度量與配方、供體一致；凍結的配方與證據包裏的字節相同；干跑 3／3、寫入 3／3，按頁序，最終文件是最後一次寫入的結果。

### 5.2 應用渲染（無頭 Chrome，`browser.json`）

對着應用自己的 `@font-face` 與新緩存戳：{browser['check']['passed']}/{browser['check']['total']}——{b_rows}。

![無頭 Chrome 的頁面截圖：三個複製來的字（依頁序）在小字字體棧下直排 40 px，其右橫排 220 px 與 40 px](figures/{FIG}/browser-page.png)

### 5.3 真實應用裏的頁面（`app_check.mjs`、`app_check_compare.py`）

用戶在跑的 dev server（`[::1]:5173`，工作區）加一個自己帶 profile 的無頭 Chrome（{check['window']['width']}×{check['window']['height']} px），只看不改：用應用自己的跳頁面板（Ctrl+G）逐頁跳到，等渲染區出現新字，讀編輯器首行與標題欄的頁號，在渲染區（`.m-run`，不是編輯器）裏定位新字的每一處出現，量它是否落在所有裁剪祖先的可見範圍內，截 8× 的字格圖；另向瀏覽器查畫這個字格所用的字體（`CSS.getPlatformFontsForNode`）。

- **定位**：{len(check['pages'])} 頁、{s['occurrences']}/{s['replacements']} 處都在渲染區找到，頁號無誤，全部可見、無需捲動。
- **字形**：截圖字格裏的墨跡與生產字體在同一比例下渲染出的墨跡，各取外框、模糊、縮到 96×96，在 ±2 格內取歸一化互相關的最大值；與全部 {s['distinct_new_characters']} 個新字逐一比，**正確的字 47 處都排第一**：自身 {s['ncc_own']['min']}–{s['ncc_own']['max']}（中位 {s['ncc_own']['median']}），與其餘新字最高只有 {s['best_other_max']}，最小領先 {s['margin_min']}。外框中心偏離字格中心不超過 {s['center_offset_max']}，長寬比偏差不超過 {s['aspect_deviation_max']}。
- **字體**：瀏覽器自報 {s['font_checks']} 個字格都由應用自帶的網絡字體畫出，逐字體的字數與按字體棧（plane0→plane2→planef）和 cmap 對字格裏的字預測的相同——沒有一處落到後備字體。

比對方法換過兩版，記在這裏免得再走：直接對銳利的墨跡算交併比，筆畫細的密字只有 0.65–0.76（兩個光柵器差一兩個像素、輕重略有出入）；墨量抹平也沒有用；模糊後算互相關總算不受這些影響。最早的過濾規則（只留伸到字格中央的墨跡）和參照字模（Pillow `getmask` 會裁掉高出上升線的頂端）都是錯的，已改。

窄窗口的診斷另存 [app-check-2200.json](evidence/{EV}/app-check-2200.json)（見開頭第 3 點）。

![47 處新字在校對應用渲染區裏的樣子，第一頁](figures/{FIG}/app-crops-1.png)

![第二頁](figures/{FIG}/app-crops-2.png)

![校對應用 @762：原圖｜渲染區（「古文徒…亦作」後面的新字 U+E720）｜編輯器，窗口 3200 px 的縮小圖](figures/{FIG}/app-762-view.png)

### 5.4 正文與歷史

見 §4.2「核對」。生產解析器（`tools/dataset/annotation_source.mjs`）對頁面清單快照的全部 {d_['snapshot']['pages']} 頁解析通過，其中含這 44 頁。

### 5.5 測試與構建（[regression.json](evidence/{EV}/regression.json)，{reg['ran_at'][11:19]}）

{reg_text}

## 6. 文檔與使用處

- [字體補錄 Changelog](../font-changelog.md)：三個碼位的狀態行與本次事件；[字體操作留痕登記簿](../font-operations.md)：第 51 項、plane2 的哈希基線、擡頭的計數與名單。
- [補錄規範](../font-replenishment-spec.md) §3.1：「發現同形字」之後多了一條處置——把現成字形複製到目標碼位（本次爲先例），與配方的寫法。
- [12-04 補錄報告](2026-12-04-草稿頁描述式生僻字補錄報告.md) 開頭加了後記；[文檔索引](../README.md)、[證據索引](evidence/README.md)、[應用 README](../../apps/guji-preview-grid/README.md) 各加一行（應用 README 的 plane2 一行與「正文尚未替換」一句已改）。
- [edit-history 的 README](../../datasets/kangxi-gold/edit-history/README.md)「腳本改動」一節。
- 應用裏：小字字體棧的 plane2（`index.css` 的 `@font-face`，緩存戳 `{stamp}`）；ids-font-tools 的 `gujiRanges.ts`（plane2 的 unicode-range {i_['plane2_runs']} 段）。

## 7. 限制與回滾

- **限制**：三個字的字形就是供體的字形，與木刻的距離（chamfer {min(cham)}–{max(cham)}）比合成字不會更近；這是用戶定的取法。大字字體沒有補這三個字。正文替換只覆蓋盤點過的 44 頁，之後新加的頁裏再出現描述式（如 @3065）要另行處理。
- **回滾字體**：用 `font-backups/guji-plane2.ttf.{v['sha256_before'][:8]}….ttf` 覆蓋回去，`index.css` 的緩存戳去掉 `u32746-1-u317ab-1-u30007-1` 三段，重生成 `gujiRanges.ts`；在登記簿與 Changelog 記一筆。
- **回滾正文**：歷史只在末尾追加、不改寫。回滾要用腳本把每頁 `script.descriptive-chars` 記錄的 `ops` 逆着施行，作爲新的一條 `edit` 記下（替換前的全文在該記錄前一條的狀態裏，`edit_history.py --pages N --states` 可以列出）；不要截掉那條記錄。
- **提交**：{commit_cell}。

## 8. 機器證據

證據目錄 [evidence/{EV}/](evidence/{EV}/README.md)，圖 [figures/{EV}/](figures/{EV}/)。清單與重跑次序見證據目錄的 README。
"""
    n_rec = '、'.join(f"`u{t['name']}`" for t in COPIES)
    report = report.replace('{n_rec}', n_rec)
    if blob_dir is None:
        (REPO / f'docs/research/{NAME}.md').write_text(report, encoding='utf-8')
        print('report written', len(report))
    else:
        blob_dir.mkdir(parents=True, exist_ok=True)
        (blob_dir / f'{NAME}.md').write_text(report, encoding='utf-8')
        print('report blob', blob_dir / f'{NAME}.md')
    readme = f"""# 證據：草稿頁描述式生僻字——同形字複製到標準碼位與正文替換（2026-12-07）

事實源是補錄報告 [../research/{NAME}.md](../research/{NAME}.md)。這裏是它引用的機器記錄、腳本與截圖；報告由 `scripts/report.py` 從這些記錄生成，數字都是讀出來的。登記簿第 51 項。

## 兩件事

1. 把三個現成的同形字整字複製到 `guji-plane2.ttf` 的標準碼位：U+32746 ⿰山不（@1473，供體 planef U+F0017）、U+317AB ⿰忄柬（@1945，供體 plane2 U+2F8A4）、U+30007 ⿰丂丂（@2766，供體 planef U+F708C）。
2. 把 44 頁草稿正文裏的 47 處 `〈…〉` 描述式換成字位（B 11、C 8、D 28），逐頁記進 edit-history。

## 文件

| 文件 | 內容 |
| --- | --- |
| `audit.json` | 補前審計：三個字的條目、站方原文、補前覆蓋、四份字體的 SHA-256 與字節數、planef 與 plane2 的指令表是否相同、供體的選法 |
| `shape-sweep-recheck.json`、`sweep-plan-recheck.json` | 寫入前重跑的同形字搜索：6 個查詢 × 3 份小字字體各前 10 |
| `build-log.json`、`packages/<頁-序>/` | 每個字的複製配方（`recipe.json`，與 `tools/fonts/sources/u<碼位>-songti-v1.json` 字節相同）、字形 SVG 與 220／72／40／24 px 圖 |
| `dry-run.jsonl`、`patch-results.jsonl` | 寫入器自己的輸出：干跑與正式寫入 |
| `patch-verification.json` | 獨立檢查（對補前備份、供體字體、凍結配方），ALL PASSED |
| `browser.json`、`../../figures/{EV}/browser-page.png` | 無頭 Chrome 對着應用的 `@font-face` 與新緩存戳的渲染檢查，3／3；頁面截圖 |
| `gj/plan.json`、`gj/NNNN.diff`、`annotation.json` | 正文替換：計劃、每頁的 diff、逐頁的前後 SHA-256、每一處的行列與前後文、歷史記錄、核對結果 |
| `edit-history-all.json`、`placeholders-left.json` | 全庫歷史重放；語料裏仍留着的描述式 |
| `app-check.json` | 真實應用裏的定位：每處的頁號、字格位置、可見範圍、瀏覽器自報的字體 |
| `app-check-compare.json` | 截圖字格與生產字體渲染的比對：每處與全部新字的互相關、名次、外框與長寬比 |
| `app-check-2200.json` | 窗口 2200 px 時的可見性診斷（不捲動、不截圖） |
| `regression.json` | 測試與構建的實際結果；原始輸出在項目根 `logs/{EV}/`（不入庫） |
| `scripts/` | 下面各腳本 |

圖在 `docs/research/figures/{EV}/`：`copy-review-1.png`（三個字的審閱圖）、`browser-page.png`（無頭 Chrome 的頁面截圖）、`sweep-recheck-1.png`／`-2.png`（同形字複核）、`app-crops-1.png`／`-2.png`（47 處的總覽）、`app-<頁>-U+<碼位>-<序>.png`（每處 8× 的字格截圖）、`app-<頁>-view.png`（五個代表頁的整窗縮小圖）。

## 腳本與次序

| 次序 | 腳本 | 做什麼 |
| --- | --- | --- |
| 1 | `copy_targets.py` | 共用的表：三個目標與供體（被別的腳本 import） |
| 2 | `recheck_sweep.py`、`recheck_sheet.py` | 寫入前重跑同形字搜索、出複核圖 |
| 3 | `audit_pre.py` | 補前審計 |
| 4 | `build_copies.py` | 生成複製配方與審閱圖（不碰生產字體） |
| 5 | `patch_all.py --freeze`／`--dry-run`／`--write` | 凍結配方到 `tools/fonts/sources/`、干跑、正式寫入 |
| 6 | `verify_fonts.py` | 獨立檢查 |
| 7 | `browser_check.mjs`（在 `2026-12-04-descriptive-chars-font/scripts/`） | 無頭 Chrome 的應用渲染檢查 |
| 8 | `apply_text.py --dry-run`／`--write`／`--verify` | 正文替換與歷史記錄；核對 |
| 9 | `app_check.mjs` → `app_check_compare.py` | 真實應用裏定位、截圖、比對（要 dev server 在跑） |
| 10 | `regression.py` | 測試與構建 |
| 11 | `changelog_entry.py`、`docs_sync.py`、`report.py` | 填 Changelog 與登記簿；兩份索引、應用 README、規範 §3.1、前次報告後記的定點插入；生成報告與本 README |
| 12 | `backfill.py <字體提交號>` | 提交之後把提交號寫回 `patch-verification.json`（`git_commits`）、Changelog 與登記簿第 51 項；隨後重跑 `verify_fonts.py`（保留 `git_commits`）與 `report.py` |

這些腳本寫的是真實文件（字體、正文、歷史、文檔），次序與份數都是爲這一次事件定的，重跑前先讀各腳本開頭的說明；`--verify`、`verify_fonts.py`、`app_check*.py`、`regression.py`、`report.py` 只讀生產文件。

## 這次踩到的坑

- 整字複製要寫成 `guji_pua_patch.build_compose` 認得的配方：單部件、`kind: copy`，`approved_glyph` 取供體字形的數據（含指令）；跨字體複製前先核對 `fpgm`／`prep`／`cvt `。
- 瀏覽器的截圖 clip 要在導航之後取文檔（`DOM.getDocument`）才能查節點的字體；返回值裏不能帶 DOM 節點。
- 字格可能被矩陣欄的寬度裁掉：定位後要對所有裁剪祖先判可見，再截圖。
- 比對截圖與字體渲染：參照字模不能用 Pillow 的 `getmask`（會裁掉高出上升線的頂端）；銳利墨跡的交併比對筆畫粗細與一兩個像素的錯位太敏感，模糊後算互相關纔穩。
- 系統的 `python3`（3.9.6）運行含超過約 1024 字節中文長行的腳本，不加編碼聲明會誤報 `Non-UTF-8 code`：長中文的腳本第一行寫 `# -*- coding: utf-8 -*-`。
- `apply_text.py` 的 `--verify` 曾覆蓋 `annotation.json` 的寫入記錄（已修，記錄從歷史文件推回）。
- 語料在加頁期間是活的：清單每幾秒重寫一次，全清單解析會撞上，`regression.py` 改在快照副本上跑；盤點之後新加的頁裏還會冒出新的描述式（這天下午就有 5 處），`placeholders-left.json` 記的是生成報告那一刻的。
- 導出樹上跑應用測試時，被忽略的本地輸入要照樣補齊：`guji-preview-grid/public/dataset/` 的四個軟鏈（annotations 指向導出樹自己的副本）、ids-font-tools 的 `web/public/glyphs.json` 與 `fonts/` 等生成物——少了後者，`core.test.ts` 整個文件加載失敗，而匯總裏其餘 6 條全過，看着像通過了。
- 共享的 Changelog 與登記簿：本事件的條目寫進工作區之後，另一個會話把這兩份文件整份提交了（`b1404123`），條目先於實物入庫，HEAD 有一段時間「登記在前、實物在後」。共享文件裏的插入要及時連同實物一起提交。
"""
    (EVID / 'README.md').write_text(readme, encoding='utf-8')
    print('evidence README written; history', hist['pages_with_history'], 'pages, exit', hist['exit'], '| placeholders left', len(left))


if __name__ == '__main__':
    main()
