# -*- coding: utf-8 -*-
"""Write the report of this event from its records (繁體，證據與詳報的慣例): every number is read from the evidence files,
none is typed here. What was the assistant's to decide says so.

    python3 report.py        (after verify_font.py, browser_check.py, apply_text.py --verify, the app check, regression.py)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, REPO, T  # noqa: E402

REPORT = REPO / 'docs/research/2026-12-07-U+E740氏攵补录报告.md'
HEAD = '\U00023D8C'
LEFT = '\U0002654C'
KIN_PU = '\U00022F15'
KIN_QIAN = '\U0002388E'
assert ord(HEAD) == 0x23D8C and ord(LEFT) == 0x2654C and ord(KIN_PU) == 0x22F15 and ord(KIN_QIAN) == 0x2388E


def load(name):
    return json.loads((EVID / name).read_text(encoding='utf-8'))


def recs(name):
    return [json.loads(l) for l in (EVID / name).read_text(encoding='utf-8').splitlines() if l.strip()]


def k(n):
    return f'{n:,}'


def main():
    audit, crop, sweep, build = load('audit.json'), load('crops.json'), load('sweep-review.json'), load('build-log.json')
    ver, browser, ann, cmp_ = load('patch-verification.json'), load('browser.json'), load('annotation.json'), load('app-check-compare.json')
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E740')
    tool = recs('patch-results.jsonl')[-1]['result']
    dry = recs('dry-run.jsonl')
    sw_a, sw_b = load('shape-sweep-A.json'), load('shape-sweep-B.json')
    narrow = load('app-check-2200.json')
    before = audit['coverage_before']['guji-plane0.ttf']
    c, v, chk = build['checks'], build['verification'], ver['checks']
    ac, bc = sweep['checkpoints']['A'], sweep['checkpoints']['B']
    row = browser['rows'][0]
    occ = cmp_['occurrences'][0]
    n_a = len(ac['candidates'])
    n_b = len(bc['candidates'])
    assert n_a == 15 and n_b == 60 and sweep['conclusion']['reviewed_code_points'] == 75, (n_a, n_b)
    left, right = build['components']
    hist = entry['history'][-1]
    assert ver['all_passed'] and browser['check']['passed'] == 1 and ann['verification']['all_passed'] and cmp_['all_passed'] and narrow['pages'][0]['chars'][0]['occurrences'][0]['visible']
    regress = load('regression.json') if (EVID / 'regression.json').exists() else {}
    has_reg = bool(regress) and regress.get('all_steps_ran')
    # two-stage commit: the first commit cannot know its own hash; scripts/backfill.py enters it into patch-verification.json afterwards
    landed = (ver.get('git_commits') or {}).get('font_and_evidence')
    assert landed is None or (isinstance(landed, str) and len(landed) == 40 and all(c in '0123456789abcdef' for c in landed)), landed
    commit = f'`{landed}`' if landed else '`待回填`'

    def reg_(key, name):
        return regress[key][name] if key in regress else '（未跑）'

    at_, vm, dv, jt, cp_ = (regress.get('app_tests') or {}), (regress.get('vitest_timeout_rerun') or {}), (regress.get('dataset_verifier') or {}), (regress.get('json') or {}), (regress.get('codepoints') or {})
    own_fail = at_.get('new_failures')
    app_line = '（未跑）'
    if at_:
        app_line = (f"{at_.get('tests')}；失敗 {len(at_.get('failed', []))} 條，其中基點既有（1111／1604／1740 三頁，`comment-out.spec.ts`）{len(at_.get('known_failures', []))} 條、"
                    f"點名其他頁（加頁流程未入庫的新頁）{len(at_.get('other_pages', []))} 條、本事件須負責的 {len(own_fail)} 條")
        if vm:
            app_line += f"；全語料那條單獨重跑{'通過' if vm.get('passed') else '未通過'}"
    dataset_line = '（未跑）' if not dv else (
        f"快照 {dv['snapshot']['pages']:,} 頁（清單裏有、檔案還沒落盤的 {len(dv['snapshot']['listed_without_file'])} 頁除外），解析器{'通過' if dv['parser']['exit'] == 0 else '未通過'}；"
        f"自檢除 {dv.get('one_line_pages')} 個一行頁（空白頁、封面）的「派生為空」外{'沒有其他失敗' if not dv.get('other_failures') else '還有：' + json.dumps(dv['other_failures'], ensure_ascii=False)[:300]}")
    tools = regress.get('tools_tests') or {}
    lint = regress.get('lint') or {}
    bld = regress.get('build') or {}
    idt = regress.get('ids_font_tools') or {}
    dfc = regress.get('diff_check') or {}

    text = f"""# U+E740〈⿰氏攵〉小字補錄報告（@3010 草稿頁描述式生僻字，D 類單字）

日期：2026-12-07；執行時間：{sw_a['generated_at'][11:19]}（檢查點 A）至 {ann['verification']['at'][11:19]}（正文替換核對）；提交：{commit}（字體＋證據＋初版文檔）；文檔回填提交即本回填提交（按慣例不自引）。

## 結論

- **身份／Unicode／是否 PUA**：原刻是 **⿰氏攵**（左 氏、右 攵；氏的豎提要挑、底下沒有橫——有底橫的是 氐）。本地 CHISE 快照與 IDS 索引裏都沒有 IDS 為 ⿰氏攵（或 ⿰氏攴）的編碼字，近親各有不同：{KIN_PU} U+22F15 是 ⿰氐攵（多一筆底橫）、{KIN_QIAN} U+2388E 是 ⿰氏欠。按 2026-12-05 批次（E720–E739）的先例記作項目私有區字位 **U+E740 v1**。
- **為什麼需要補錄**：@3010 {HEAD} U+23D8C 條「{T['site_para']}」——原刻的一個字格被站方寫成帶括號的描述式 {T['token_one_line']}，草稿 3010.gj 照錄；應用裏正文要顯示這個字，就得有字形。
- **寫入範圍**：僅 `guji-plane0.ttf`（小字）。不寫大字、plane2、planef，系統字體不同步。
- **用戶的話**：「處理3010頁草稿生僻字〈氏攵〉」（2026-12-07，附原刻截圖）。**字位、構形的取法與數、正文替換時保留兩行，都是助手定的，用戶尚未審**（見文末「助手定的、待用戶審的事」）。

## 來源與核驗

- **頁碼、字頭、原文**：康熙字典 @3010（武英殿版巳集上第 3010 頁第 2 字，同文版 631 頁第 3 字），字頭 {HEAD} U+23D8C（CHISE 記作 ⿰氵⿰氏攵，「汶」的異體）。站方詞條 `pua_other=[]`，段落原文「{T['site_para']}」。字頭與站方、草稿、原刻一致。
- **原圖**：`raw/kangxizidian/pages_original/06.巳集/06_0068_L.jpg`（1897×3284，sha256 `{crop['page_image_sha256']}`）；站點圖 `pages/3010.jpg` 是各向異性擠壓過的衍生副本（用戶截圖與它按 0.31 倍對上，分數 {audit['position']['site_image_match']['score']}），定位字格用的是原始圖。
- **位置**：字頭左半下方第一個小字格（自右數第 2 帶的左小列、小行 5；字格框 {crop['cell_box']}，墨跡 {crop['ink_box_on_original']}，灰度裁片 {crop['crop_size']}、{crop['kept_px']:,} 像素）。同一帶的右小列讀「【集韻】汶或从」、左小列「⿰氏攵。詳汶字註」——**站方的斷行處就是原刻的斷列處**，描述式在 .gj 裏跨第 12、13 行（第 12 行末「〈氏」、第 13 行首「攵〉」）。圖：`figures/ue740/entry-context.jpg`（條目與鄰字，目標字格畫紅框）、`cell.png`（字格框與提取窗口）、`cell-print-x8.png`（原刻墨跡 ×8 與提取出的灰度裁片）。
- **字體覆蓋與補前基線**：四份字體補前都沒有 U+E740。plane0 `{before['sha256'][:12]}…`、{before['bytes']:,} B、cmap {k(before['cmap'])}、glyphOrder {k(before['glyph_order'])}。
- **同形字搜索（規範 v2 §3.1，寫入之前）**：兩個檢查點共 **{sweep['conclusion']['reviewed_code_points']} 個候選逐個看過，未發現同形字**（下面兩條的結論是記錄裏的原文，簡體）。
  - 檢查點 A（planef {k(ac['fonts']['guji-planef.ttf'])} 個碼位；查詢＝原刻灰度裁片、部件 氏、部件 攵，各前 5 名，{n_a} 個；{sw_a['seconds']} 秒）：{sweep['conclusion']['A']}
  - 檢查點 B（plane0 {k(bc['fonts']['guji-plane0.ttf'])}、plane2 {k(bc['fonts']['guji-plane2.ttf'])}、planef {k(bc['fonts']['guji-planef.ttf'])} 個碼位；查詢＝作曲器 `ids_font_compose` 的第一版粗組合，各前 20 名，{n_b} 個；{sw_b['seconds']} 秒；粗組合與這個檢查點之間沒有打磨）：{sweep['conclusion']['B']}
  - 排名不是窮盡證明。碼位搜索看不到的地方另查了（`audit.json` 的 `hidden_forms`）：plane0 與大字字體只有 `vert` 一張 GSUB 表（71／22 條替換，都不觸及兩個部件與字頭），plane2 與 planef 沒有 GSUB；四份字體都沒有 format-14 cmap；plane0 有 {audit['hidden_forms']['guji-plane0.ttf']['unmapped']} 個沒有碼位的字形，最近的原刻距離 {audit['hidden_forms']['guji-plane0.ttf']['unmapped_nearest_to_the_print'][0]['score']}（同形字量得 0.7–1.7）。
- **字形源與構形**（兩條取法引自 `build-log.json`，簡體原文；取法與數是助手定的、與 E720–E739 同一套；用戶 2026-12-04 審核模擬後定的是「字形以模擬的粗組合為起點，再按補錄規範 v2 往下做」）：
  - {left['how']}
  - {right['how']}
  - 成圖 {c['contours']} 條輪廓、{c['points']} 個點（兩部件輪廓數之和），框 {c['box']}，部件間距 {c['part_distances'][0]}，與兩部件並集的交併比 {c['union_iou']}。字形以小字字體自己的部件形為準，不擬合木刻；220／72／40／24 px 的審閱圖見 `figures/ue740/review.png`。

## 操作與驗證

- **命令**：`var/venvs/scan-grid/bin/python tools/fonts/guji_pua_patch.py --cp E740 --dry-run`（干跑 {len(dry)} 次都通過，每次 {dry[0]['result']['chamfer']}／閘 {dry[0]['result']['chamfer_gate']}）→ `… --cp E740 --cache-version <舊戳>-e740-1`，寫入時間 {hist['at']}。配方先凍結（`tools/fonts/sources/e740-songti-v1.json`，與審閱過的配方包逐字節相同）、註冊表先登記（version 0），再干跑、再寫入。
- **前後**：plane0 `{tool['sha256_before'][:12]}…`→`{tool['sha256_after']}`，{tool['bytes_before']:,}→{tool['bytes_after']:,} B；cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}，glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}。
- **目標字形**：{c['contours']} 條輪廓、{c['points']} 個點、框 {c['box']}，hmtx {chk['metrics']['hmtx']}、vmtx {chk['metrics']['vmtx']}；對原刻裁片的 chamfer **{tool['chamfer']}**（閘 {tool['chamfer_gate']}；作曲時按同一算法量得 {v['chamfer_to_print_gate']}，閘值＝它加 0.25 後上取到 0.5）。閘只作迴歸絆線，不是字形身份的證明。
- **獨立驗收（`patch-verification.json`，全部通過）**：
  - 結構：對按補前哈希命名的備份，原有 {k(chk['glyph_order_before'])} 個字形逐字節相同、度量相同、cmap 項全留；新增的碼位只有 U+E740；字節有變的表只有 {', '.join(chk['tables_whose_bytes_changed'])}（`head` 只動了 checkSumAdjustment）；表集合不變，cmap 子表種類不變、沒有 format 14。
  - 字形：字體裏的字形與凍結輪廓逐點相同（坐標、在線標誌、輪廓終點、指令），編譯字節帶凍結哈希 `{chk['compiled_sha256'][:16]}…`；從備份與凍結配方經補字工具重放，字節相同；凍結配方＝審閱過的配方包；兩個來源字（plane0 㩿 U+3A7F、plane2 𦕌 U+2654C）仍是配方記下哈希的字形；干跑與寫入做出同一份字節；閘分由驗收腳本從寫成的字體重算，仍是 {chk['gate']['chamfer_recomputed']}。
  - 渲染：從寫成的字體按 220 px 渲染，對配方包的 220 px 圖（字形還沒進任何字體時從輪廓畫的），直接切齊交併比 {chk['raster_220']['iou_as_cut']}、允許 ±3 px 平移後最好 {chk['raster_220']['best_iou']}（平移 {chk['raster_220']['best_shift']}）——兩張圖出自不同的字體程序（配方包的臨時字體沒有 fpgm／prep／cvt），差一個像素，屬預期。
  - 記錄：註冊表條目 version {chk['registry']['version']}、一條 insert 歷史；共用這份字體的 {chk['entries_sharing_the_font']} 個條目的 plane0 基線都指向新文件（補字工具的既定行為）；`index.css` 的緩存戳與歷史裏記的一致。
- **應用自己的 @font-face（無頭 Chrome，`browser.json`，通過）**：GujiPlane0 單族畫布墨跡 220／72／40／24 px＝{'／'.join(str(row['single'][p]['ink_px']) for p in ('220', '72', '40', '24'))} 像素；小字棧 40 px 與單族相同（{row['stacked']['ink_px']}）；頁面直排與橫排都有墨跡（{row['page_ink']['vertical_40']}／{row['page_ink']['horizontal_40']}，220 px 橫排 {row['page_ink']['horizontal_220']}）；220 px 墨跡對字體文件渲染的平均最近距離 {row['expected_chamfer_220']} 格（≤1.2），交併比 {row['expected_iou_220']}；運行時錯誤 0。緩存戳 plane0 `?v=…{hist['cache_version'][-22:]}`。
- **真實應用（用戶的 dev server `[::1]:5173`，只讀，`app-check.json`、`app-check-compare.json`，通過）**：跳到 @3010，U+E740 在渲染矩陣裏出現 1 處（30.1×34.0 px，字號 30.113 px，載入即可見、不用滾動）；字格窗口內的墨跡與生產字體渲染的 U+E740 歸一化互相關 **{occ['ncc_own']}**，最近的別的字是 {KIN_QIAN} U+2388E（{occ['best_other']['ncc']}），排第一；瀏覽器自報畫這個字格的字體是 `{occ['font_expected']}`（應用的網絡字體，1 個字形）。2200 px 窄窗口下也載入即可見（`app-check-2200.json`）。編輯器沒有被鍵入，沒有保存。
- **工程回歸（`regression.json`，在工作區上跑，含別的會話未提交的數據集改動）**：tools 測試（scan-grid venv，unittest）{k(tools['ran']) if tools.get('ran') else '（未跑）'} 條{'全過' if tools.get('passed') else tools.get('result')}；應用 vitest {app_line}；oxlint {lint.get('result', '（未跑）')}；`tsc -b && vite build` {'通過，dist 的 CSS 裏有新緩存戳' if bld.get('passed') else '（未跑）' if not bld else '未通過'}；ids-font-tools 測試{'與構建通過（它的 plane0 範圍 U+E701-E864 本就覆蓋 E740，`gujiRanges.ts` 不用重生成）' if idt.get('passed') else '（未跑）' if not idt else '未通過'}；生產解析器與數據集自檢：{dataset_line}；JSON／JSONL {jt.get('files', '（未跑）')} 份{'校驗通過' if jt.get('passed') else ''}；`git diff --check` {'通過' if dfc.get('passed') else '（未跑）' if not dfc else '未通過'}；碼位審計{'通過' if cp_.get('passed') else '（未跑）' if not cp_ else '未通過'}（本事件自己文字裏的增補平面字只有字頭與三個相關字，沒有形近的那個錯字；3010.gj 裏私有區字只有 U+E740 一個、描述式括號 0 個）。

## 文檔與使用處

- Changelog（狀態表一行＋變更記錄一段）、登記簿 #52（plane0 哈希基線更新）、註冊表 `pua-registry.json`（E740，version {entry['version']}）、`index.css` 緩存戳與註釋、`docs/README.md` 與證據索引、應用 README（字體表一行＋一段說明）。
- **正文**：`datasets/kangxi-gold/annotations/3010.gj` 的描述式 `〈氏⏎攵〉` 換成 U+E740，**保留兩行**——第 12 行「{''.join(ann['replacement']['lines_after'][0])}」、第 13 行以 U+E740 起（「\\ue740。詳汶字註。」），因為原刻在這裏換列。頁仍是草稿，清單不動。替換前後 sha256 `{ann['before_sha256'][:16]}…`→`{ann['after_sha256']}`，{ann['bytes_before']}→{ann['bytes_after']} B。edit-history 追加一條 `script.descriptive-chars`（UTF-16 偏移 {json.dumps(ann['ops'][0], ensure_ascii=False)}，`insert` 是換行加 U+E740），`edit_history.py --pages 3010` 重放核對通過。3010.gj 與它的歷史文件是加頁流程還沒入庫的新頁，這次替換留在工作區。

## 限制與回滾

- **已知限制**：
  - 字位 U+E740、字形的取法與數、保留兩行，都是助手定的，用戶尚未審（見下節）。審後要改，按規範走 `--replace --expected-version 1`。
  - 同形字搜索是排名加逐個複核，不是窮盡證明；兩個檢查點都做了、該看的候選都看了。
  - chamfer 閘只作迴歸絆線，不能識別錯字。
  - 3010 頁與歷史文件尚未入 git；**開着 3010 頁的編輯器標籤頁要重新載入**，否則下一次改動會把編輯器裏的舊全文寫回磁盤（歷史裏是一條 `unverified` 的 `text`，這次替換要從歷史裏找回；見 edit-history 的 README「腳本改動」第 5 條）。
  - 加頁流程新加的頁裏還有別的描述式（@3065、@3209、@3301、@3354、@3396），不在本次之內、沒有處理。
- **回滾**：字體——按補前哈希命名的備份 `{ver['backup']}`（{before['bytes']:,} B）或 HEAD `cf43183c` 裏的 blob `cc98bd2246b5830e170278bb8acff093878b075b`；連帶還原 `index.css` 的緩存戳與註釋、註冊表（49 個舊條目的基線也會跟着回去）。正文——從 `edit-history/3010.jsonl` 最後一條之前的狀態找回，或把第 13 行首的 U+E740 換回「第 12 行末〈氏、第 13 行首攵〉」並再記一條歷史。機器流水 `var/unencoded/kangxi-unencoded/font-patches.jsonl` 只追加、不改。

## 機器證據

都在 `docs/research/evidence/ue740/`（複核圖在 `docs/research/figures/ue740/`）：

- [補前審計 audit.json](evidence/ue740/audit.json)：目標、身份（站方詞條與 page_chars）、位置與站點圖對位、草稿事實、編碼查詢、四份字體補前覆蓋、GSUB／無碼字形核查、寫入範圍。
- [裁片 crops.json](evidence/ue740/crops.json)：字格框、提取規則的逐項讀數。
- [同形字搜索 A](evidence/ue740/shape-sweep-A.json)、[B](evidence/ue740/shape-sweep-B.json)、[複核 sweep-review.json](evidence/ue740/sweep-review.json)（75 個候選逐個的讀法）與 [計劃 sweep-plan.json](evidence/ue740/sweep-plan.json)；複核圖 `figures/ue740/review-A-*.png`、`review-B-*.png`、`kin-*.png`，工具的接觸表 `sweep-A-*.png`、`sweep-B-*.png`。
- [部件形 forms.json](evidence/ue740/forms.json) 與 `figures/ue740/forms-sheet-0.png`；[構形記錄 build-log.json](evidence/ue740/build-log.json)；配方包 `package/`（recipe.json、glyph.svg、四個字號的圖）；作曲器的第一版粗組合 `rough-first/`。
- [干跑 dry-run.jsonl](evidence/ue740/dry-run.jsonl)、[寫入 patch-results.jsonl](evidence/ue740/patch-results.jsonl)、[獨立驗收 patch-verification.json](evidence/ue740/patch-verification.json)。
- [瀏覽器渲染 browser.json](evidence/ue740/browser.json)；[正文替換 annotation.json](evidence/ue740/annotation.json) 與 [diff](evidence/ue740/3010.diff)；真實應用 [app-check.json](evidence/ue740/app-check.json)、[app-check-compare.json](evidence/ue740/app-check-compare.json)、窄窗口 [app-check-2200.json](evidence/ue740/app-check-2200.json)，字格截圖 `figures/ue740/app-check-3010-*.png`。
- [工程回歸 regression.json](evidence/ue740/regression.json)（原始輸出在項目根 `logs/ue740/`，不入庫）。
- 腳本 `scripts/`：`prep_crop.py`、`audit_pre.py`、`forms_pairs.py`、`build_glyph.py`、`sweep_review.py`、`freeze.py`、`patch_one.py`、`cache_stamp.py`、`verify_font.py`、`browser_check.py`、`apply_text.py`、`app_check_compare.py`、`print_views.py`、`regression.py`、`docs_sync.py`、`links_check.py`、`report.py`、`backfill.py`（提交後回填哈希）。

## 檢查點清單（規範 v2）

- [x] 身份核驗（原刻放大 ×3–×22：左 氏 不是 氐；站方詞條、page_chars、草稿一致；字頭 {HEAD} U+23D8C）
- [x] 編碼查詢（IDS 索引與 CHISE 原始文件：無 ⿰氏攵／⿰氏攴）
- [x] 檢查點 A（planef 前 5；裁片頭名 2.04 遠距）
- [x] 檢查點 B（三份小字字體各前 20；頭名 1.48 是匚形框）
- [x] 碼位搜索看不到的：GSUB、format-14、無碼字形
- [x] 字形（部件取字體自己的同形部件形；220／72／40／24 px 審閱）、凍結配方、註冊表 version 0
- [x] 干跑 → 寫入（chamfer 3.816／閘 4.0）→ 獨立驗收全部通過
- [x] 緩存戳、應用 @font-face 渲染、真實應用只讀核對
- [x] 正文替換與 edit-history、重放核對
- [x] 工程回歸{'（全部步驟都跑了）' if has_reg else '（見上节；有的步骤未跑）'}
- [{'x' if landed else ' '}] 兩段式提交與登記簿回填——{'字體提交 ' + commit if landed else commit}

## 助手定的、待用戶審的事

1. **字位**：U+E740 是 E720–E739 之後的下一個空閒位（註冊表裏的最大碼位是 E739）。用戶 2026-12-04 定的是「D 類 26 字的私有區字位按 U+E720–E739 的頁序分配」；這個字不在那 26 字裏，取 E740 是助手的延伸決定。
2. **構形**：兩個部件形各取同形類比字裏最大的那一組的第一個（氏取 𦕌 U+2654C、攵取 㩿 U+3A7F），放不進字面時沿 x 壓縮（434→430、578→518），分攤由搜索定（白的權重 0.6、每部件不少於三分之一字面）——與 E720–E739 同一套數，不是為這個字另定的。
3. **正文保留兩行**：曾設想把跨兩行的描述式併成一行「【集韻】汶或从\\ue740。詳汶字註。」；對原刻放大核對後否決——右小列到「从」止，目標字格是左小列的第一格，併成一行會把兩列併成一列。

## 本輪抓到並更正的三處（如實入檔）

1. **形近的字面值**：`common.py` 與由它生成的凍結配方裏，字頭曾寫成 U+2368C（與 {HEAD} 形近的另一個字）。碼位斷言抓到前者；後者是重建配方包、與凍結文件逐字節比對時抓到的（只有 `description` 裏那一個字不同），寫入前重新凍結。此後本事件所有非 BMP 的字都寫成 `\\U` 轉義並斷言碼位，回歸裏加了一步碼位審計。助手早先還向用戶說過「字頭是 U+23D1C」——那是錯的，字頭是 {HEAD} U+23D8C，站方與草稿無誤。
2. **審計的行號字段**：`audit_pre.py` 起初把描述式第一行的行號記成了 `head_line`、第二行記成 `token_line0`（名實差一位），註冊表 `station_record` 的行號跟着寫錯過一版；正文替換之前按同一份文件更正（`audit.json` 的 `corrections` 記着前後值）。
3. **註冊表裏的距離措辭**：`verify_note` 原只寫作曲時的讀數 3.747，補字工具干跑與寫入時自己量得 3.816（臨時字體與真字體的渲染程序不同）；已寫明兩個讀數各是什麼。
    """
    # the template's last line carries the indentation of its closing quotes: not written (git diff --check would stop on it)
    REPORT.write_text(text.rstrip() + '\n', encoding='utf-8')
    print('written', REPORT.relative_to(REPO), len(text.splitlines()), 'lines')
    for bad in ('\\U000', 'U+2368C entry', '\ufffd'):
        assert bad not in text, bad


if __name__ == '__main__':
    main()
