# 證據：草稿頁描述式生僻字——同形字複製到標準碼位與正文替換（2026-12-07）

事實源是補錄報告 [../research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md](../research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md)。這裏是它引用的機器記錄、腳本與截圖；報告由 `scripts/report.py` 從這些記錄生成，數字都是讀出來的。登記簿第 51 項。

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
| `browser.json`、`../../figures/2026-12-07-descriptive-chars-copy/browser-page.png` | 無頭 Chrome 對着應用的 `@font-face` 與新緩存戳的渲染檢查，3／3；頁面截圖 |
| `gj/plan.json`、`gj/NNNN.diff`、`annotation.json` | 正文替換：計劃、每頁的 diff、逐頁的前後 SHA-256、每一處的行列與前後文、歷史記錄、核對結果 |
| `edit-history-all.json`、`placeholders-left.json` | 全庫歷史重放；語料裏仍留着的描述式 |
| `app-check.json` | 真實應用裏的定位：每處的頁號、字格位置、可見範圍、瀏覽器自報的字體 |
| `app-check-compare.json` | 截圖字格與生產字體渲染的比對：每處與全部新字的互相關、名次、外框與長寬比 |
| `app-check-2200.json` | 窗口 2200 px 時的可見性診斷（不捲動、不截圖） |
| `regression.json` | 測試與構建的實際結果；原始輸出在項目根 `logs/2026-12-07-descriptive-chars-copy/`（不入庫） |
| `scripts/` | 下面各腳本 |

圖在 `docs/research/figures/2026-12-07-descriptive-chars-copy/`：`copy-review-1.png`（三個字的審閱圖）、`browser-page.png`（無頭 Chrome 的頁面截圖）、`sweep-recheck-1.png`／`-2.png`（同形字複核）、`app-crops-1.png`／`-2.png`（47 處的總覽）、`app-<頁>-U+<碼位>-<序>.png`（每處 8× 的字格截圖）、`app-<頁>-view.png`（五個代表頁的整窗縮小圖）。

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
