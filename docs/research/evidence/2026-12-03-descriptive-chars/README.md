# 2026-12-03 草稿頁描述式生僻字符盤點——證據

報告：[草稿頁描述式生僻字符盤點](../../2026-12-03-草稿頁描述式生僻字符盤點.md)

範圍：`datasets/kangxi-gold` 當時 2647 頁裡 141 個草稿頁中的 49 處 `〈…〉` 描述式（45 頁）。只讀盤點：沒有改任何 `.gj`、字體、PUA 註冊表或緩存戳。

## 文件

| 文件 | 內容 |
| --- | --- |
| [tokens.json](tokens.json) | 49 條記錄：頁、行、列、描述式、所在行文本、所屬字頭（含頁首續文回看前頁）、原刻結構、原圖位置與像素框、原圖文件、分類（A／B／C／D）、碼位、區塊、四份項目字體覆蓋、Unihan 欄位（kRSUnicode／kKangXi／kIRG_GSource／kTotalStrokes）、部件及其所在字體、D 類的建議字位與「部件相同的已編碼字」、站方詞條庫記錄 |
| `rows.json` | 盤點原始結果：全部 `.gj` 裡的 `〈…〉`／`<…>`（含已初校頁 @602 註釋行裡的 2 處） |
| `cells-1.png`…`cells-4.png` | 字格表，每張 12 處：原刻裁片＋頁／位置／.gj 行＋描述式→原刻結構＋判定 |
| `context-1.jpg`…`context-7.jpg` | 上下文條：該字所在帶的兩小列（前後各留幾行），紅框為該字，藍字「前／後」標讀序前後字 |
| `audit/audit-1.jpg`…`audit-9.jpg` | 審計圖，每處一行：原刻裁片｜判定碼位的字體字形｜所屬字頭的字體字形 |
| `audit/compare-1978.jpg`、`compare-2102.jpg` | @1978（戈／旾 vs 字頭 𢧔 與誤判候選 𢦟）、@2102（三個拜形並排）的放大比對 |
| `audit/zoom-*.jpg` | 複查時用過的放大裁片（@762、@775、@897、@1226、@1327、@2803） |
| `sweep/sweep-planef.json`、`sweep-sheet-1.jpg`、`sweep-sheet-2.jpg` | planef 同形字粗掃：32 個原刻裁片當查詢，掃 `guji-planef.ttf` 42,520 個字形，每查詢前 10 名與複核圖 |
| `sweep/sweep-planef-1978.json`、`sweep-sheet-1978.jpg` | @1978 補掃（複查時才改判為 C 類） |
| `sweep/sweep-top.json`、`sweep/queries/` | 每 query 的前 10 名（碼位＋距離）；查詢裁片 |
| `ids-search/search1-chise.txt`、`search2-chise-cjkvi.txt`、`search3-full-index.txt` | IDS 索引檢索輸出（精確結構／展開後同部件）；search3 含複查更正後的結構 |
| `grids.json`、`grids-x.json` | 47 頁（另 @761）的格線：8 帶框、大字行等（`tools/dataset/original_grid.scan_original`） |
| `final_boxes.json` | 最終核定位置→像素框（`final_pos.py` 經 `sheets.py` 展開） |
| `layout2.json`、`placed.json` | 排版引擎對草稿頁的字格預測（初篩用；偏差 0–6 行，最終位置以原圖目視為準） |
| `site.json` | 每處的站方詞條庫記錄：所屬字頭、碼位、武英殿頁、釋文段落與匹配方式 |
| `scripts/` | 全部腳本 |

## 腳本與重跑

腳本原先在 `/tmp/rare-chars` 裡運行，搬入時把該路徑改成了「腳本所在目錄的上一級」（即本目錄）。`REPO` 仍是本倉庫絕對路徑。

```sh
PY=var/venvs/scan-grid/bin/python
E=docs/research/evidence/2026-12-03-descriptive-chars
T=$(mktemp -d)
$PY $E/scripts/build.py   "$T"        # tokens.json、cells-*.png、context-*.jpg（已驗證與本目錄逐字節相同）
$PY $E/scripts/cmp_all.py "$T/audit"  # audit-*.jpg（同上）
$PY $E/scripts/report.py  "$E" "$T/report.md"   # 報告
```

依賴外部數據、未在搬入後重跑的腳本：`scan.py`（掃 `.gj`）、`grids.py`／`gridsx.py`（WD-2T 原圖）、`site.py`（`var/crawl/kangxi-crawl.sqlite3`）、`layout2.mjs`（Node 26 原生剝類型＋補擴展名的 resolve hook，見報告第 10 節）、`idslib.py`（CHISE／cjkvi-ids／Unihan 快照）、`search*.py`、`sweepsheet.py`、`view.py`、`zoom2.py`（看圖用）。

## 判定鏈

1. `scan.py` 取全部描述式 → `rows.json`。
2. `grids.py` 取格線；`layout2.mjs` 給初篩位置；逐處到原圖上核對後手寫進 `final_pos.py`（含 @1978 的帶中線大字格）→ `sheets.py` → `final_boxes.json`。
3. `idslib.py` 建 IDS 索引；`search*.py` 按原刻結構檢索；`site.py` 取站方記錄；人工看審計圖後寫 `verdicts.py`。
4. `build.py` 由以上數據生成 `tokens.json` 與字格表、上下文條；`cmp_all.py` 生成審計圖；`report.py` 生成報告。報告裡的數字、碼位、區塊、字體覆蓋與字位全部由腳本從這些文件算出。

## 複查更正

第一輪判定有五處錯，複查審計圖時更正（`verdicts.py` 現為準）：

- @1978：原先框到同行上方的「蠢」，實際字格在下方兩行、而且是跨兩小列的帶中線大字格；碼位由 𢦟（U+2299F，⿹戈今，古堪字）改為 𰒫（U+304AB，⿹戈旾），B→C。
- @1226：原刻是吉上土下（⿱吉土），不是 ⿰土吉；Unicode 只有左右式的 𡋥，B→D。
- @1327：原刻是重左孚右（⿰重孚），與字頭 𡦢（⿰孚重）左右相反；B→D。
- @2803：與 @897 同為左𣪫右心，不是上下式；兩處共用一個字位。
- @762：站方描述〈𠘭几〉其實正確，原刻就是字頭 𠫠 的字形。
