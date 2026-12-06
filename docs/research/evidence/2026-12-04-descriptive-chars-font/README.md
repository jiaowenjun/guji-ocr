# 2026-12-04 草稿頁描述式生僻字補錄——證據

上一輪：[盤點](../2026-12-03-descriptive-chars/README.md)、[模擬補錄與修復](../2026-12-04-descriptive-chars-sim/README.md)（字形起點是它的粗組合）。規範：[docs/font-replenishment-spec.md](../../../font-replenishment-spec.md) v2。

**現況（2026-12-06）**：34 個字的原刻裁片（灰度與二值化遮罩）已裁出，檢查點 A、B（同形字搜索）做完並逐個複核；起初的名單列了 5 個同形字，用戶審閱後把 U+E729、U+E737 移出（見「更正」）。**31 個字已補錄**——26 個 PUA U+E720–E739 寫進 `guji-plane0.ttf`，5 個標準碼位寫進 `guji-plane2.ttf`（見「字形與補錄」）；**3 個 C 類字有同形字、按規範 §3.1 停下未寫**，等用戶定字形來源。正文 `.gj` 沒有改（47 處描述式仍在草稿裏）。驗收（2026-12-06）全部做完：結構與重放、無頭 Chrome 31／31、工程回歸（[regression.json](regression.json)；應用 vitest 有 4 條既有的失敗，與本事件無關，明細在補錄報告 §5.1）。補錄報告：[草稿頁描述式生僻字補錄報告](../../2026-12-04-草稿頁描述式生僻字補錄報告.md)。提交號見補錄報告開頭。

## 檢查點 A、B 的結果

目標 34 個（D 類 26 字→U+E720–E739，C 類 8 字→標準碼位），頁序。同形字＝每一個部件與排列都同目標；下表三個都在 500 px 下逐筆核過：

| 字 | 頁 | 構形 | 類 | 同形字所在 | 距離 | 怎樣找到 | 並排圖（原刻｜粗組合｜候選） |
| --- | --- | --- | --- | --- | --- | --- | --- |
| U+30007 | @2766 | ⿰丂丂 | C | planef **U+F708C** | 0.72 | B：粗組合查詢第 1 名（原刻裁片查詢的前 5 名裡沒有它） | [big-30007-1](../../figures/2026-12-04-descriptive-chars-font/big-30007-1.png) |
| U+32746 | @1473 | ⿰山不 | C | planef **U+F0017** | 1.50 | A：原刻裁片查詢第 1 名（粗組合查詢的前 20 名裡沒有它） | [big-32746-1](../../figures/2026-12-04-descriptive-chars-font/big-32746-1.png) |
| U+317AB | @1945 | ⿰忄柬 | C | plane2 **U+2F8A4**（CJK 兼容漢字，規範等價於 U+226D4 𢛔 ⿰心東）、planef **U+F1D45** | 1.15／1.25 | B：兩份字體都是第 1 名；F1D45 在 A 的原刻裁片查詢裡是第 4 名 | [big-317ab-1](../../figures/2026-12-04-descriptive-chars-font/big-317ab-1.png)、[big-317ab-2](../../figures/2026-12-04-descriptive-chars-font/big-317ab-2.png) |

planef 是中華書局字體的廠商私用面（U+F0000–U+FD01D，42,525 個碼位，沒有任何索引描述它的字形）；plane2 的 U+2F8A4 是已編碼字符，CHISE 也記作 ⿰心柬。其餘 31 個字：A 的 505 個候選、B 的 2,040 個候選裡都沒有同形字；170 px 下排除不了的近鄰另做了放大圖（[zoom-spec.json](scripts/zoom-spec.json) 列了是哪些），逐一排除。排除時特別核過的三處：

- @2765〈䜌下正〉（U+E738）：站方把它記在字頭 𣦱 U+239B1 下，plane2 的 U+239B1（B 第 2 名）與 planef U+F2268 也最近。到原圖上放大核對：字頭 𣦱 是 **⿱䜌止**，「亦作」之字 **⿱䜌正** 多頂上一橫，是兩個字；兩個候選的字形底下都是止。
- @1947〈忄兾〉（U+E72F）：最近的 plane0 U+61FB 懻 右半頂上是北，本字右半 兾 頂上是丷，與用戶此前的裁定一致。
- @1520〈𡷈下甫〉（U+E72A）：原刻是三個山（⿱山屾）加甫；planef 第 1 名 U+F5991 上面是 𡷈，下面卻是田加土（重樣），325 px 下像「用」，放大到 460 px 與粗組合的下半並排後才看清不是甫。

### 更正（2026-12-05）：U+E729、U+E737 移出同形字名單

起初的名單還有下面兩個字，是助手在 325 px 的放大圖上讀錯的；用戶審閱後指出不是同形字：

- **U+E729 ⿱宷火 @1369**：planef U+F8BD7（粗組合查詢第 1 名，1.44）的宀下不是米，是一豎貫穿兩道橫、上有丷，沒有米的撇捺。[big-e729-1](../../figures/2026-12-04-descriptive-chars-font/big-e729-1.png)（原刻、粗組合、F8BD7）、[big-e729-2](../../figures/2026-12-04-descriptive-chars-font/big-e729-2.png)（F8BD7、planef U+F6EF0、plane0 的 宷）。
- **U+E737 ⿰𠂤來 @2765**：planef U+F0DFE（第 1 名，1.66）的左半不是𠂤——頂筆自左下向右上、框內只有一道橫、底橫往左伸並在左端向下鉤；本字的 𠂤（plane2 U+200A4 的寫法，也是粗組合的供體）是撇、目（兩道內橫）、底橫往右伸並在右端向下鉤。[big-e737-1](../../figures/2026-12-04-descriptive-chars-font/big-e737-1.png)、[big-e737-2](../../figures/2026-12-04-descriptive-chars-font/big-e737-2.png)（F0DFE、𠂤、來）、[big-e737-3](../../figures/2026-12-04-descriptive-chars-font/big-e737-3.png)（B 的另外三個近鄰）、[big-e737-4](../../figures/2026-12-04-descriptive-chars-font/big-e737-4.png)（A 的供體 𠂤 查詢的頭兩名）。

移出後，這兩個字在檢查點 B 的全部候選（三份字體各前 20 名、共 60 個）以約 300 px 重看了一遍（[recheck-e729-0](../../figures/2026-12-04-descriptive-chars-font/recheck-e729-0.png)…[5](../../figures/2026-12-04-descriptive-chars-font/recheck-e729-5.png)、[recheck-e737-0](../../figures/2026-12-04-descriptive-chars-font/recheck-e737-0.png)…[5](../../figures/2026-12-04-descriptive-chars-font/recheck-e737-5.png)），都不同形；留下來的三個同形字以 500 px 逐筆重核，成立。

### 侷限（寫進報告的口徑）

- 掃描是排名，不是「不存在」的證明。兩種查詢各漏掉對方找得到的同形字：F0017 在原刻裁片查詢下排第 1、在粗組合查詢下進不了前 20；F708C 反過來。廠商字形的比例若兩種查詢都不像，兩輪都會漏掉。
- 讀法的可靠性：325 px 的放大圖上，五個「同形」裡錯了兩個（只比了輪廓，沒有數框內橫畫與鉤的方向），是用戶指出來的。此後判「同形」一律放到 500 px 逐筆數；判「不同形」的讀法（上面「特別核過」幾處、各字的近鄰）只到 325–460 px。
- 已編碼字符以 IDS 索引為準：D 類 26 個字的構形在 CHISE 快照裡都沒有這個 IDS 的已編碼字（`audit.json` 每個字的 `index` 欄 `exact` 都是空的）；其中 4 個在快照裡有部件相同、排列不同的已編碼字（`same_leaves`：@1327 對 U+219A2、@1708 對 U+223AB、@1877 對 U+2272D、@2749 對 U+725D），用戶已定不逕用。plane0／plane2 的掃描只是對索引的複核；planef 的掃描是唯一能到達廠商私用字形的辦法。
- 複核記錄：A 的 505 個候選、B 的 2,040 個候選裡 2,404 個逐名記了部件（[sweep-review.json](sweep-review.json)）；B 裡前 8 個字的 plane2／planef 列表只記了整列的字形串（141 個候選 `same_form` 為 null），這 8 個字的近鄰都另做過放大圖。

## 字形與補錄（2026-12-05）

同形字搜索之後，31 個字按[規範](../../../font-replenishment-spec.md) §4 補錄；3 個有同形字的 C 類字停下未寫。

**取法。** 模擬的粗組合把獨體字橫向擠到 0.46–0.76，筆畫跟着變細，不當正式字形。量得字體在合體字裏保留筆畫粗細（諫 裏的 柬 947→697、想 裏的 相 990→635，豎畫粗細不變），所以：

1. **部件形**：按 CHISE IDS 索引找字體自己的合體字裏同一部件在同一位置的例子，逐條輪廓對着兩個部件的獨體字歸屬切開（`splitter.py`、`forms.py`），取那一半，原尺寸原位。57 個「部件×位置」裏 47 個有（[forms.json](forms.json)），10 個沒有、用獨體字。
2. **壓縮與分攤**（`build_glyphs.py`）：部件放不進字面時沿一個軸壓縮，承筆畫的單位不縮、空白縮，部件密到空白不夠時筆畫才變細；兩個部件怎樣分攤由搜索定，取筆畫變細與空白擠壓最少的一種。
3. ⿹戈旾（U+304AB）沿用模擬的框：plane2 的 ⿹ 式合體字 𢧔 裏戈的外框兩條輪廓（第 1、4 條，共 5 條），原尺寸原位。

**結果。** 31 個字的結構都與原刻對得上（[審閱圖](../../figures/2026-12-04-descriptive-chars-font/glyph-review-0.png)逐個看過：每個字一行，原刻｜220／72／40／24 px｜部件｜部件形的來源字）。兩個部件都偏密、擠不進字面的 6 個字（U+E720、E724、E728、E72C、E732、E734）筆畫縮到常規的 66–74%，與字體自己最密的 爨（34–36）、齉（30–34）同一檔（常規 42–46 個單位）。每個部件取用的輪廓點數與來源相同；成圖輪廓數＝各部件之和；成圖與各部件並集的 IoU ≥ 0.995；部件間距 ≥ 20。

**寫入。** 凍結配方 31 份（`tools/fonts/sources/e720…e739-songti-v1.json`、`u2ec1f`、`u304ab`、`u31674`、`u31ecb`、`u32797`），註冊表加 E720–E739；干跑 31 個全過，正式寫入依頁序逐個走 `tools/fonts/guji_pua_patch.py`／`guji_std_patch.py`（備份、保護檢查、原子替換、流水）。補字工具改了一處：新增字位的豎排度量原來照抄錨字，現在配方裏給了 `vmtx` 就用配方的（這批按字體慣例寫 `870 − yMax`；既有配方都是 `[1024, 22]`，結果不變）。寫入後更正過三處文字（註冊表 E72C 兩個字段、配方 `e72c`／`u31674` 的 `description`、`u304ab` 一個部件的說明；字形字段沒有動，更正後重跑 `verify_fonts.py` 仍全部通過）。

## 文件

| 文件 | 內容 |
| --- | --- |
| `scripts/targets.py` | 34 個目標的共用表（頁、位置、構形、字位、部件、原圖、字頭、站方記錄；取自模擬的 `compose.json` 與盤點的 `tokens.json`） |
| `tools/fonts/sources/<字位>-scan-original.png`、`<字位>-scan-mask.png`（各 34） | 原刻字格的灰度裁片與二值化遮罩（寫入閘的比對圖）。`<字位>` 是 e720…e739、2ec1f 等小寫十六進制 |
| [crops.json](crops.json) | 每個裁片的字格框、墨跡框、輸出路徑、留下的連通塊 |
| `cells/<字位>.png` | 字格上下文（字格框紅、裁片藍），核對裁片用 |
| [audit.json](audit.json) | 補前基線：四份字體的 SHA-256／字節／cmap／字形數／未映射字形／GSUB、供體字形哈希、註冊表現狀、每個字的位置與 `.gj` 行、站方記錄、IDS 索引答覆、補前覆蓋、粗組合與裁片資訊 |
| [../../figures/2026-12-04-descriptive-chars-font/unmapped-plane0.png](../../figures/2026-12-04-descriptive-chars-font/unmapped-plane0.png) | plane0 的 95 個沒有碼位的字形（掃描按碼位走、到不了它們）的接觸表；這些字形從暫存副本渲染後對每個目標評分（結果在 `audit.json` 的 `unmapped_plane0`）：全是帶附加符號的拉丁字母、箭頭與幾何形、角號與點框、假名、標點，最近的距離 1.50（對原刻遮罩）／1.76（對粗組合），沒有同形字 |
| [shape-sweep-A.json](shape-sweep-A.json)、[sweep-plan-A.json](sweep-plan-A.json) | 檢查點 A：只掃 planef，查詢＝34 個原刻灰度裁片（`<字位>-scan-original.png`，掃描工具自己取墨跡）＋描述式點名的每個部件，每個查詢前 5 名（93 個查詢、505 個候選）；plan 記哪個查詢屬於哪個目標、部件由哪份字體渲染 |
| [query-sha256.json](query-sha256.json) | 兩輪掃描實際用的查詢圖的 SHA-256（查詢圖本身在 `/tmp`、不留存）：A 的 34 個裁片＝`tools/fonts/sources/<字位>-scan-original.png`、B 的 34 個＝模擬證據裡的 `packages/<key>/rough.png`，第五批更正（@1708）後逐個核過 34/34、34/34 |
| [shape-sweep-B.json](shape-sweep-B.json)、[sweep-plan-B.json](sweep-plan-B.json) | 檢查點 B：三份小字字體，查詢＝每個字的第一版粗組合，每份字體前 20 名（2,040 個候選） |
| `../../figures/2026-12-04-descriptive-chars-font/sweep-A-<字位>.png`（34 張） | A 的複核圖：每個查詢一行（原刻或部件的查詢格在前），接 planef 的前 5 名，標名次、碼位、距離與 CHISE IDS |
| `../../figures/2026-12-04-descriptive-chars-font/sweep-B-<字位>.png`（34 張） | B 的複核圖：每份字體一塊（粗組合在前），前 20 名每行 7 個 |
| [scripts/review_notes_A.py](scripts/review_notes_A.py)、[scripts/review_notes_B.py](scripts/review_notes_B.py) | 逐個候選的部件讀法（助手讀的）與每個字的結論 |
| [scripts/zoom-spec.json](scripts/zoom-spec.json)、`../../figures/2026-12-04-descriptive-chars-font/zoom-<字位>-<n>.png` | 170 px 下排除不了的候選與每個同形字，325 px，首行並排原刻遮罩與粗組合 |
| [scripts/sweep_review.py](scripts/sweep_review.py) → [sweep-review.json](sweep-review.json) | 把掃描結果與讀法合成的複核記錄：每個候選的名次、碼位、距離、IDS、部件、是否同形、放大結論；同形字名單；侷限 |
| [../../figures/2026-12-04-descriptive-chars-font/big-<字位>-<n>.png](../../figures/2026-12-04-descriptive-chars-font/big-e729-1.png)（10 張） | 500 px 的並排圖：原刻、粗組合與每個同形字和移出的候選，加同一字體的參照字；每張至多 3 格，查看時不會被縮小 |
| `../../figures/2026-12-04-descriptive-chars-font/recheck-<字位>-<n>.png`（12 張） | 移出的兩個字在檢查點 B 的全部候選（各 60 個）以約 300 px 重排，每頁 12 格，首兩格是原刻與粗組合 |
| [scripts/recheck_sheets.py](scripts/recheck_sheets.py) | 上面兩種圖的生成腳本（並排圖放哪些參照字在 `BIG`） |
| [forms.json](forms.json) | 部件形搜索的記錄：57 個部件×位置，每個試過哪些類比字、切分標籤與邊距、同形的分組；助手定的數（邊距 12、框差 30、最多 40 個等）在 `numbers` |
| `../../figures/2026-12-04-descriptive-chars-font/forms-review-<n>.png`（12 張） | 每個部件×位置的複核圖：類比字全字（紅＝部件、藍＝另一部件）與取出的半邊；沒有三個同形例子的，列出其他分組的例子 |
| `packages/<頁-序>/`（31 個） | 每個字的配方包：`recipe.json`（與 `tools/fonts/sources/` 裏的凍結配方逐字節相同）、`glyph.svg`、`glyph-{220,72,40,24}.png` |
| `../../figures/2026-12-04-descriptive-chars-font/glyph-review-<n>.png`（8 張） | 每個字一行的審閱圖：原刻、220／72／40／24 px、部件、部件形的來源字（150 px，用來比筆畫粗細與比例） |
| [dry-run.jsonl](dry-run.jsonl) | 干跑：補字工具對每個字的輸出（臨時字體的哈希、字節、cmap、chamfer 與閘） |
| [patch-results.jsonl](patch-results.jsonl) | 正式寫入：每一步工具的輸出（前後哈希、字節、cmap、備份路徑） |
| [patch-verification.json](patch-verification.json) | 寫入後的獨立檢查：對補前備份逐字形比對既有字形與度量、新增碼位恰好是這 31 個、每個字與凍結配方從補前字體重放的結果相同 |
| [browser.json](browser.json)、`../../figures/2026-12-04-descriptive-chars-font/browser-page.png` | 無頭 Chrome 對着應用自己的 `@font-face`（含新緩存戳）的渲染檢查：單一族與小字棧的畫布墨跡、頁面直排與橫排、對字體文件渲染的距離；頁面截圖 |
| [regression.json](regression.json) | 工程回歸的實際結果（2026-12-06）：tools 測試、應用 vitest（4 條失敗的歸因與 HEAD 導出上的基線）、oxlint、建置、ids-font-tools（`gujiRanges.ts` 重生成）、JSON 校驗、`git diff --check` |

## 腳本與重跑

```sh
PY=var/venvs/scan-grid/bin/python
F=docs/research/evidence/2026-12-04-descriptive-chars-font
G=docs/research/figures/2026-12-04-descriptive-chars-font
python3 $F/scripts/prep_crops.py                 # 裁片與 crops.json（輸出已存在就報錯，重跑先刪 tools/fonts/sources/*-scan-*.png）
python3 $F/scripts/crop_sheets.py /tmp/crops      # 看裁片用的接觸表（不入庫）
$PY    $F/scripts/run_sweep.py A                 # shape-sweep-A.json（約 4 分鐘）
$PY    $F/scripts/run_sweep.py B                 # shape-sweep-B.json（約 3 分鐘；第 2 個參數可指別的構字包目錄）
python3 $F/scripts/sweep_sheets.py A $G /tmp/review-template-A.json   # 複核圖
python3 $F/scripts/sweep_sheets.py B $G /tmp/review-template-B.json
python3 $F/scripts/zoom_sheets.py $F/scripts/zoom-spec.json $G       # 放大圖（第 3 個參數可指構字包目錄）
python3 $F/scripts/recheck_sheets.py             # 500 px 並排圖（big-*.png）與重看圖（recheck-*.png）
python3 $F/scripts/sweep_review.py               # sweep-review.json
python3 $F/scripts/forms.py                    # forms.json（約 15 分鐘；FORMS_RESUME=1 從 /tmp/font-event-20261204/build/forms.pkl 續跑）
python3 $F/scripts/forms_review.py             # forms-review-<n>.png
python3 $F/scripts/build_glyphs.py             # packages/<頁-序>/（約 2 分鐘；可跟字位只建一部分）
python3 $F/scripts/review.py                   # glyph-review-<n>.png
python3 $F/scripts/freeze.py                   # 配方複製到 tools/fonts/sources/、註冊表加 E720–E739（已登記而未寫入的條目會重生成）
python3 $F/scripts/patch_all.py --dry-run      # dry-run.jsonl（干跑不寫任何共享文件，可分幾路並行：--out <文件> <字位…>）
python3 $F/scripts/patch_all.py --write        # 正式寫入，依頁序逐一（已寫入的跳過）
python3 $F/scripts/verify_fonts.py             # patch-verification.json
python3 $F/scripts/browser_expected.py /tmp/expected.json e720 …   # 字體文件的渲染，給瀏覽器檢查比對
node    $F/scripts/browser_check.mjs /tmp/expected.json $F/browser.json $G/browser e720 …
python3 $F/scripts/changelog_entry.py         # docs/font-changelog.md（狀態表＋事件）與 docs/font-operations.md（#49＋哈希基線）；要先有 regression.json
python3 $F/scripts/report.py                   # 補錄報告
$PY    $F/scripts/audit_pre.py                   # audit.json（約數分鐘；改動正式字體或註冊表之前跑）
```

`cell_view.py` 是看字格上下文的診斷腳本。掃描工具是 `tools/fonts/guji_font_sweep.py`，沒有改；距離是它的 `norm_ink`／`chamfer`。

## 助手定的數與選法

- 裁片：灰度閾值 128（各字格 Otsu 值 107–131）、去斑 8 px、框線與鄰格線的判別窗與閾值、四個字格手工加的排除矩形與 @1057 的框位修正，都寫在 `prep_crops.py` 的文件頭與常量裡。
- 檢查點的查詢與名次（A 前 5、B 前 20）是規範定的；A 的部件查詢由第一份收錄該部件的小字字體渲染。
- 複核圖小格 170 px（候選以 440 px 渲染後縮小）、放大圖 325 px（760 px 渲染），每張圖 3 欄、至多 7 個候選。
- 放大名單（`zoom-spec.json`）是助手在看過 170 px 複核圖後定的：每份列表裡距離近的、以及部件在這個尺寸下分不清的。
- 同形字的認定與各候選的部件讀法是助手讀的；裁定權在用戶。325 px 下讀錯過兩個（見「更正」）。
- 重看圖每格約 300 px、並排圖每字 500 px、每張至多 3 格（寬度上限 1730 px，再寬查看時會被縮小）；並排圖裡放哪些參照字是助手定的。
- 部件形：切分乾淨＝每條輪廓離兩個模板的平均距離差 ≥ 12 單位；同一形＝墨跡框逐邊相差 ≤ 30 且輪廓數相同；取最大組的第一個；找到 3 個一致且試過 ≥ 5 個即停，最多試 40 個。
- 拼字：字面 36–1004 × −130–848（從字體的真實合體字讀出）、部件間距 ≥ 20；壓縮時承筆畫的單位門檻 60、短行閾 140、平滑窗 9，空白下限 0.20、筆畫下限 0.60；分攤搜索用二次代價、空白的權重 0.6、每個部件不少於三分之一字面、步長 20；閘值＝本版讀數加 0.25 後上取到 0.5。
- 補錄報告由 `scripts/report.py` 從這些記錄生成，敘述裏的取法與數是助手定的，都可以再改。
