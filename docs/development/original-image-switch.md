# 校对链路切换原始扫描图（pages_original 全链）

实现日期：2026-11-30。落地提交 `f688b2a`（feat(ocr): 校对页、上游 OCR 与加页链路切换到原始扫描图）。校对页的原图显示、字格/空格/圈注检测、点击定位，以及加页、OCR、预取、字格预热、列信息的默认链路，全部从站点衍生图（`raw/kangxizidian/pages/`，1130px 宽、各向异性挤压、页脚水印）切换到原始扫描图（`raw/kangxizidian/pages_original/`，约 1870–1950×3280，无水印、字形不挤压）。识别统一用本机 ONNX PP-OCRv6（`PP-OCRv6_medium_rec.onnx`）。

本文汇总切换的动机、验证过程、新架构与运维要点；验证依据是两轮冻结归档（[route B v2](../research/2026-11-30-original-route-b-v2.md)、[route B v4](../research/2026-11-30-original-route-b-v4.md)），证据（冻结源码、逐页结果、接触图、审计 JSON）在 `docs/research/evidence/2026-11-30-original-route-b-v{2,4}/`。

## 背景与决策

- 站点图是原始扫描的各向异性挤压衍生副本（内容比 ≈1.39）且带页脚水印；原始图分辨率约为站点图的 2.7 倍像素，字形纵横比正确。
- 2026-11-30 先做过一轮「只换显示、坐标留在站点系」的评估，结论是叠加层坐标转换是主要成本且仿射残差有风险；随后改为走**全链切换**（路线 B）：几何检测与识别都直接在原始图上做，不留站点坐标。
- 探针定位了堵点：识别端（ONNX PP-OCRv6）在原始图像素上与站点图持平（无增益也无惩罚）；全部失败都在几何检测层——列分割的空间常量 `PITCH_RANGE=(50,70)`/`SMOOTH_K=11`/`SNAP_TOL=5` 是按站点图小列间距（~59px）调的绝对像素值，原始图小列间距 ~95px 在域外，导致带框等分回退、大字行 3–8× 过报、空格误盖真字（CER 48–66%）。

## 验证过程（2026-11-30 当天四轮）

| 轮次 | 范围 | 结果 | 归档 |
|---|---|---|---|
| 四页探针＋12 页三臂 | @312/318/358/1435＋8 页 | 常量按分辨率缩放后 CER 恢复到站点水平（2.5/4.4/12.4% ≈ 站点臂）；确认「检测器复用＋常量缩放」路线可行 | /tmp 探针脚本 |
| v1 | 48 页开发集 | 原图链 v1 CER 9.04% | 实验目录（依赖快照见 v4 归档） |
| v2（15:13 冻结，15:39 入库） | 开发集＋新金标 24 页＋后续 10 卷各 2 页＋8 个非正文对照，共 100 页号/98 张原图 | 开发集 47 页 CER 8.21%（站点对照 8.27%）；稀疏页选框、纸边排除、上下边界修复、裁片拒绝；尚未具备生产条件 | v2 报告＋证据 |
| v3 | 中间轮 | 无独立报告；源码存于 v4 归档的依赖快照 | — |
| v4（16:39 冻结，17:10 入库） | 153 个非空初校页（106 开发＋47 新样本） | 正文 7.43%（站点 8.00%）；目录页漏拦修复；空白页移出验收目标（交校对者）；正式代码收敛为 detector/evaluate/summarize | v4 报告＋证据 |

冻结纪律：冻结后未用新页结果调参；本轮数字不可与草稿页时期数据混算；开发页不得重新宣称独立验证集。

## 新架构

### 图源解析（事实源）

- `tools/dataset/scan_source.py`：页号 → `(路径, 来源)`，`source="original"` 为默认。复用 `tools/crawl/kangxi_page_map.py` 的开表映射；开表不完整时拒绝映射。**plain 开（书衣）只对本地存的那一面给原图**：原始单图恰是两个页号里的一个（`kangxi_page_map.PLAIN_HALF`，80 开逐个图像匹配核过，见 [kangxi-page-mapping.md](../kangxi-page-mapping.md) §三）；另一面是御製扉页、原始集没有，保留站点图（`fallback_reason: "plain-spread"`），表里没有的 plain 开两面都保留站点图。
- 前端不走 `public/dataset/images` 软链取原图：dev 服务新增 `GET /dataset/scan-image/<页号>.jpg`（`scan-grid-plugin.ts`），由同一解析器定图并流式返回；plain 开只有本地没有的那一面落回站点图。

### 几何检测（原图原生，复用站点检测器）

- `original_grid.py`：入口。`detection_scale(ratio)` 上下文管理器把站点检测器的三个空间常量按 `ratio` 缩放（`PITCH_RANGE`、`SMOOTH_K`、`SNAP_TOL`、`frame_candidates` 的期望宽度），扫描结束恢复——探针验证过的机制成为生产实现。**该缩放是进程内全局状态**：HTTP 桥每请求一个独立进程所以安全；批量调用方必须逐进程顺序扫描（与既有列分割模块同一约束）。
- `original_frame.py`：原图版框检测（归一化宽 1130 上找长窄墨线、局部背景差取墨迹、纸边/阴影排除），失败抛 `Reject`。2026-12-01 起两处放宽（@1519/@1531 由此不再被拒）：竖线四段覆盖允许一段弱（三段 ≥0.45、最弱 ≥0.3，版心旁内框线下段磨成虚线）；上下内框细线被大字压断时，可由同一双线组里完整的外粗线作担保。担保只决定候选能否进入，几何和评分仍按内线；只在没有任何候选能凭内线自身通过时才启用，避免外粗线以更高分挤掉内框。在 999 个已缓存原图页上回归：13 页版框改变，逐页目检都从外粗线或错框改落到内框细线；其中只有 @971 的最终字格改变（纵向修复改按内框，行位更贴字），其余 12 页字格、大字行、空格不变；无新增拒绝。同日再补一处（@1710 由此不再被拒）：版心旁虚线内框随纸面弯出 2–3px，任何直线路径的芯覆盖都不足 0.65，对比度模式找不到左线，退到绝对阈值模式后落在版心外缘、比正文宽 0.74 小列，横向修正随之被「缺少平行小字列支持」拒掉。现在某一侧一条竖线都没有时，才以 ±2px 芯宽重找这一侧；两侧都有竖线的页不受影响。在 1166 个已缓存原图页上回归：3 页版框改变，均改落内框细线——@1710 由拒绝变为通过；@900 字格不变；@1137 右界从伸进版心改回内框（1858→1801px，列界不再切字）。
- `original_layout.py`：内部列界一致性检查、上下边界修复（偏差 >0.55 格按轴修复、>0.65 格拒绝）、稀疏页小字证据补检（小字格总数 <6 拒绝）、大字补检；降采样基线先缩放 RGB 再转灰度（与冻结版逐页一致）。
- 空格（2026-12-01 起）：`refine` 对每一页只在最终行位上算一次，取原分辨率 `detect_blank_cells(speckle=True, long_rules=True)`（墨迹占比只计笔画大小的连通块，并掩掉穿过格子的长框线）与 120×1560 降采样大列上默认判定的并集；稀疏页另把无内容的大列整列判空。站点图调用保持默认参数。已初校 943 页上空格召回由 88.5% 升到 98.9%，见[原图空格识别评测](../research/2026-12-01-原图空格识别评测.md)。
- `scan_grid.py`：请求带 `source != "site"` 时进入 `original_scan_grid` 分支——同一解析器定图、独立缓存子目录、算法指纹=站点算法摘要＋四个原图模块源码摘要＋cv2 版本；`refresh` 请求旁路缓存；plain 开里本地没有的那一面委托回站点 `scan_grid`（本地有的一面上原图检测，书衣找不到版框、返回 `ok: false`）。原图请求不接受 `image=`/`frame_result=` 覆盖（实验通道只属于站点图）。

### 裁片与识别

- `original_crops.py`：识别前裁片门——整空白或去框线（形态学开运算分离横竖规则线）后无足量字形墨迹的小字裁片拒绝，逐块记录坐标与原因；大字裁片不过此门。空格掩码只进拒绝门（2026-12-01 起），识别输入不再把判空格子涂白、直接用原始扫描像素。
- `original_ocr.py`：本地 ONNX PP-OCRv6 识别，识别惰性加载、跑在 `var/venvs/scan-grid` 环境；持久缓存 `var/ocr-cache/original/NNNN.json`，指纹校验原图字节、识别算法签名、来源与模型。列信息随 OCR 结果一并保存（原图列信息不再依赖站点列分割）。

### 加页与后台链路

- `kangxi_page_tool.py`：`page_image`/`page_columns`/`_page_sha` 默认 `source="original"`；数值依赖经 `_original_call` 用与校对页相同的环境（`var/venvs/scan-grid/bin/python`，可用 `GUJI_SCAN_PYTHON` 覆盖）子进程调用 `original_ocr.py` CLI。本地 `paddleocr-baseline` 服务不再是加页/预取/列信息的依赖（服务与站点缓存保留作历史资料）。
- `prefetch_ocr.py`、`kangxi_ocr_worker.py`：预取与后台 worker 切到原图缓存。
- `rebuild_original_cache.py`：批量重建/迁移 CLI——`var/venvs/scan-grid/bin/python tools/eval/rebuild_original_cache.py --report <json> [--proofread-only|--all|--grid-only|--pages N ...] [--workers 1-4]`；默认迁移既有 OCR 页与数据集页，空白页不在自动范围。

### 前端

`ScanImage.tsx` 改用 `/dataset/scan-image/<页号>.jpg`；`use-scan-grid.ts` 请求带 `source: "original"`；`DatasetWorkspace.tsx` 相应调整。字格/空格/圈注叠加层与点击定位直接消费原图坐标，无跨坐标系换算。

## 缓存布局（详见 docs/data-storage.md）

```
var/ocr-cache/
├── original/            # 现行：原始图 ONNX PP-OCRv6 结果 NNNN.json（含列信息）＋attempts/ 退避记账
├── scan-grid/
│   ├── original/        # 现行：原始图字格/空格/圈注 NNNN.json（图像或检测源码变了自动作废）
│   └── NNNN.json        # 站点图字格结果：复核/训练资料沿用（FrameReview、历史复核仍按站点坐标含义）
├── column-seg/          # 站点图列分割：source="site" 时才产；历史资料
└── NNNN.json            # 迁移前的站点图 OCR 缓存：不再被读取，仅历史资料
```

截至 2026-12-01，`original/` 已有 971 页 OCR 结果、`scan-grid/original/` 975 页字格结果（`rebuild_original_cache.py` 产出）。

## 保留项与兼容性

- manifest 未改：`images_dir` 仍指向站点 `pages/`，`sha256/width/height` 仍是站点图事实；切换只发生在解析层。
- `.gj` 标注、编辑历史、字体补录资料不动。
- FrameReview 四角复核、frame 训练数据、站点图缓存（`scan-grid/NNNN.json`、`column-seg/`、根目录 OCR 缓存）保留，仍按站点坐标含义使用。
- `scan-grid` 端点对原图请求强制 `frame=rules`（原图不用 YOLO 版框；站点模型仅用于站点图复核）。

## 运行要点

- 新环境 `var/venvs/scan-grid`（依赖见 `tools/dataset/requirements-scan.txt`：numpy/Pillow/opencv-headless/ultralytics/onnxruntime 等）；HTTP 桥与加页数值子进程都默认用它。
- `detection_scale` 的进程级状态决定了「一请求一进程」的隔离模型；任何新调用方（脚本、测试、服务化）都必须逐进程顺序扫描，不得并发复用进程。
- 缓存全部按内容指纹自动失效（原图字节、检测/识别源码摘要、cv2 版本、模型），无手工版本号；改任一 `original_*.py` 或换模型后重跑 `rebuild_original_cache.py`。

## 已知边界与遗留

- 验证范围是 153 个非空初校页＋跨卷抽样；**草稿页（含 @950/@1139 等 v2 轮已知问题页）未在冻结范围内重新验证**。
- 遗留问题（v4 报告）：极短正文页（@363）需人工查看；部分页仍有检框冲突（@556/@1060/@1208/@1350/@571/@587/@1480）；@1160 类「校正副作用」单页净增 1 个编辑错误；大字行位 TP/FP/FN 与空格压字残留未清零。
- 整页空白由校对者自行判断，无整页空白自动分类器；正文内空列去噪保留。
- plain 开：本地单图是书衣（卷首封面＝偶数页，卷末与分卷对前一开的封面底＝奇数页），这些页号 2026-12-01 起显示原图；站点另一面是御製扉页、原始集没有，仍显示站点图。落在 plain 开的页号都是一行空白页（`.gj` 只有 `@页号`），影响仅限显示。
- 站点↔原始两套图之间存在页内非仿射漂移（逐带可达 ±45px 站点系），任何「站点几何搬运到原图」的混合方案都不可靠——这也是选全链而非混合链的依据之一。

## 相关文档

- [kangxi-page-mapping.md](../kangxi-page-mapping.md)：站点页号 ↔ 原始图页号映射规则与验证。
- [body-frame-providers.md](body-frame-providers.md)：站点图版框定位（YOLO/规则），仅用于站点图复核。
- [data-storage.md](../data-storage.md)：缓存目录与指纹失效规则。
- [route B v2 报告](../research/2026-11-30-original-route-b-v2.md) / [v4 报告](../research/2026-11-30-original-route-b-v4.md)：冻结参数、逐页数值、拒绝机制边界与目检记录。
