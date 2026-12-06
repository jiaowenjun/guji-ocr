# 2026-12-04 草稿頁描述式生僻字：模擬補錄與修復——證據

報告：[草稿頁描述式生僻字符：模擬補錄與修復](../../2026-12-04-草稿頁描述式生僻字模擬補錄與修復.md)；上一輪盤點：[2026-12-03-descriptive-chars](../2026-12-03-descriptive-chars/README.md)。

**只讀模擬**：字體寫進臨時副本、正文改在臨時副本上；正式字體、PUA 註冊表、補錄流水與 `datasets/` 正文都沒有動（模擬前後正式字體 SHA-256 一致，見 `stage-audit.json`）。

**2026-12-04 按更正後的判定重跑**：盤點的判定先後更正了五批（見[盤點證據的「複查更正」「用戶裁定」「用戶第三輪指正」與「補錄裁片時的更正」](../2026-12-03-descriptive-chars/README.md)）——逐處複核 4 處（@1226 改判 B 類；@897／@2803、@1877 的構形改為上下式）、@1978 原圖定位改正（截圖與構字不受影響）、其後用戶指出 7 處把描述式混同於字頭或形近的已編碼字並定 @2494 可忽略、再指出 @2937 是八上口下（既不是沿，也不是口上八下的 𣲵）、補錄裁片時更正 @1708 為左右式 ⿰丸弓（第五批，見盤點證據的「補錄裁片時的更正」）。與第一版相比：構字目標 29→34（@762 ⿰𠘭几、@775 ⿰出叕、@1917 ⿱𢞎心、@1947 ⿰忄兾、@2289 ⿰各戈、@2937 ⿰氵⿱八口 由「只換碼位」改為另補一字，⿱吉土 不再補，@897、@1877、@1708 三個包重做），plane0 副本 21→26 個私有區字形（U+E720–U+E739，按頁序重排），plane2 副本仍是 8 個；只換碼位的 B 類 17→11 處（@1226 換成 𡋥 U+212E5，@2246 換成 𭇅 U+2D1C5）；A 類兩處（@2494）不處理，該頁不在替換範圍，也不出卡。**同日用戶審核**：B 類 11 處與 C 類 8 個字通過；@2289 另補一字；字形以粗組合為起點。同日用戶又定：D 類 26 字的私有區字位按 U+E720–E739 的頁序分配，排列異構字不逕用，並指示執行補錄；執行的經過見[補錄報告](../../2026-12-04-草稿頁描述式生僻字補錄報告.md)（證據在 [2026-12-04-descriptive-chars-font](../2026-12-04-descriptive-chars-font/README.md)）。正文的替換還沒有指示。

## 審核入口

| 文件 | 內容 |
| --- | --- |
| [review.html](review.html) | 審核頁：頂部是 47 處的索引表（頁、`.gj` 位置、類別、描述式→替換字、IDS 與讀法；A 類 @2494 不處理、不列），點頁號跳到卡片；卡片按 D→C→B 排序、可按類篩選、每張可展開該頁的 `.gj` diff。卡片以相對路徑連到同目錄的 `cards/`，要留在本目錄裡打開 |
| `cards/card-頁-序.jpg`（47 張；A 類 @2494 不出卡） | 每處一張：資訊（頁、`.gj` 位置、字頭、類別、描述式→碼位、IDS 與讀法、部件、原刻說明、模擬組合取件）｜原圖字格｜模擬字形（含 64／40／28 px 小字尺寸與「亨」對照）｜原圖直條｜修復後以模擬字體渲染的同一行；D 類另有「排列不同的已編碼字」的字體字形縮圖 |
| `sheets/contact-1.jpg`…`contact-4.jpg` | 原刻字格｜字形的總覽（每張 15 處） |
| `glyphs/p頁-序.png`（47 張） | 每個 B／C／D 字「原刻｜字形」無損小圖（報告表裡內嵌的就是它） |
| [browser-check-1.png](browser-check-1.png)、[browser-check-2.png](browser-check-2.png) | 無頭 Chrome 以小字字體棧渲染每個修復行（28 px 與編輯器 15 px，豎排），每行並列副本字形與正式字體同字位（畫不出來） |
| [cards.json](cards.json) | 47 張卡的索引（頁、序、類別、碼位、IDS 與讀法、位置、字形來源字體、排列異構字） |

## 模擬補錄（字體）

| 文件 | 內容 |
| --- | --- |
| [compose.json](compose.json) | 34 個目標的構字記錄（IDS、字位、請求、邊界、取件與變換、構字器提示） |
| `packages/<key>/`（34 個） | IDS 構字器原生輸出：`recipe.json`（凍結配方）、`recipe-plane2.json`（C 類：目標字體改成 plane2 的配方）、`result.json`、`request.json`、`glyph.svg`、`preview.ttf`（只含該字形，碼位 U+E000）、`rough.png`、`report.md`、`manifest.json` |
| [stage-audit.json](stage-audit.json) | 模擬入庫審計：兩份臨時字體副本的位置與前後 SHA-256／字節／cmap／字形數，每個字位的配方哈希、輪廓哈希、輪廓數與 `verify_addition` 結果；正式字體前後 SHA-256，以及各階段入庫時的正式字體與合併審計時一致 |
| [browser-check.json](browser-check.json) | 瀏覽器核對的逐字讀數（副本字形墨跡像素數、字棧渲染與副本是否逐像素一致、正式字體同字位的墨跡、64／40／28／15 px 下的墨跡）與字族載入狀態 |

臨時字體副本在 `var/scratch/descriptive-chars-sim/fonts/`（`guji-plane0.ttf` 含 26 個私有區字形 U+E720–U+E739，`guji-plane2.ttf` 含 8 個標準碼位字形；SHA-256 見 `stage-audit.json`），不入庫，由腳本重建。

## 模擬修復（正文）

| 文件 | 內容 |
| --- | --- |
| [gj/patch-index.json](gj/patch-index.json) | 47 處替換的索引：頁、行、列、替換前後、碼位、類別、IDS、原圖位置、替換後的上下文；另有 `skipped`（A 類兩處，不處理）與問題清單（本次為空） |
| `gj/diffs/頁.diff`（44 份） | 每頁的 unified diff（私有區字形在 diff 裡是不可見字符，review.html 裡顯示為 ⟨E7xx⟩） |

正文副本在 `var/scratch/descriptive-chars-sim/annotations/`（44 頁；@2494 沒有副本）。

## 腳本與重跑

```sh
PY=var/venvs/scan-grid/bin/python
S=docs/research/evidence/2026-12-04-descriptive-chars-sim/scripts
E=docs/research/evidence/2026-12-03-descriptive-chars      # 盤點證據（tokens.json、grids.json、final_boxes.json）
O=docs/research/evidence/2026-12-04-descriptive-chars-sim
RUN=$(mktemp -d)                                           # 構字包工作目錄
$PY $S/compose_all.py   $E $RUN                            # 34 個構字包（內部調用 sim_compose_1978.py）
$PY $S/sim_stage.py     $RUN var/scratch/descriptive-chars-sim/fonts plane0   # plane0 副本，26 步，約 17 分鐘
$PY $S/sim_stage.py     $RUN var/scratch/descriptive-chars-sim/fonts plane2   # plane2 副本，8 步，約 8–13 分鐘
$PY $S/sim_stage.py     $RUN var/scratch/descriptive-chars-sim/fonts none     # 只合併兩階段審計為 stage-audit.json
rm -rf var/scratch/descriptive-chars-sim/annotations var/scratch/descriptive-chars-sim/diffs   # 舊跑留下的頁不會自動清（頁集變小時，如 @2494 退出）
$PY $S/sim_patch_gj.py  $E var/scratch/descriptive-chars-sim                 # 44 頁正文副本、diff、patch-index.json（@2494 的兩處記在 skipped）
rm -rf $O/gj/diffs && cp -R var/scratch/descriptive-chars-sim/diffs $O/gj/diffs && cp var/scratch/descriptive-chars-sim/patch-index.json $O/gj
rm -f $O/cards/card-2494-0.jpg $O/cards/card-2494-1.jpg                  # A 類不再出卡（sim_review.py 只覆寫、不刪舊卡）
$PY $S/sim_review.py    $E $RUN var/scratch/descriptive-chars-sim $O          # 審核卡、接觸表、小圖、cards.json、review.html
node $S/sim_browser_check.mjs $RUN var/scratch/descriptive-chars-sim $O       # 無頭 Chrome 核對與截圖
cp $RUN/stage-audit.json $RUN/compose.json $O && rm -rf $O/packages && cp -R $RUN/pkgs $O/packages
$PY $S/sim_report.py    $E $O $RUN docs/research/2026-12-04-草稿頁描述式生僻字模擬補錄與修復.md
```

`sim_ids.py` 是 `sim_review.py`／`sim_report.py` 共用的 IDS 讀法模組。`sim_browser_check.mjs` 自帶一個只監聽 127.0.0.1 的臨時靜態服務（默認端口 8791，可作第 4 個參數改），通過 CDP 驅動本機 Chrome，做法同 `tools/fonts/cdp_font_verify.mjs`。

依賴：`tools/fonts/ids_font_compose.py`（IDS 構字器，只讀正式字體）、`guji_pua_patch.build_compose／verify_addition`、`guji_std_patch.patch_font`；原圖在 WD-2T（審核卡裁片）；正式字體只讀。

## 口徑

- 字形＝粗組合候選：33 個用構字器預設布局（左右／上下按部件自然寬度分配後各自拉伸填滿字面，部件取獨體輪廓或已審定配方裡的部件），1 個包圍結構（@1978 ⿹戈旾）以字體自己的 𢧔 為類比字拼出，縮放 0.52 與位置是模擬時助手定的。模擬本身沒有做補錄規範 v2 的檢查點 A／B、取件清點與小字號審閱（正式補錄時做，見補錄報告）。
- 入庫校驗沿用生產寫入器：plane0 走 `stage_package` 同款插入（hmtx／vmtx、format-4／12 cmap），plane2 走 `guji_std_patch.patch_font`（無 vmtx、advance 1024、format-12 cmap）；每一步都用 `verify_addition(before, after, cp)` 核對，再核對輪廓哈希與度量。本次重跑的 plane2 副本與第一版字節一致（8 個目標及其配方都沒變）；plane0 副本的目標由 21 個增至 26 個、字位也重排，文件不同。第一版的 plane0 階段曾重跑過一次，兩次產物字節一致。
- 瀏覽器核對的判據：副本字形有墨跡；字棧（plane0 副本 → plane2 副本 → planef 正式，與 `apps/guji-preview-grid/src/index.css` 的小字字體棧同序）渲染與副本逐像素一致；正式字體同字位的渲染與副本不同。這不是校對應用本身的截圖。
- 正文替換：B／C 類換成碼位字符，D 類換成建議的私有區字符；A 類（@2494 兩處詩題）不是生僻字，用戶定可忽略，不處理。替換時重讀當前正文按行、列定位，對不上就報問題，不在過期位置上改。
- 排列異構字的 IDS 取自 CHISE；@1708 的排列異構字 𢎫 U+223AB 是 弓左丸右（CHISE 與字體字形一致），本字是 丸左弓右。8 個排列異構字用戶已定都不混同，卡片上的縮圖只作對照。
