# kangxi-gold：康熙字典自建精标金标

康熙字典**武英殿版**文本级开发语料。以下规模为 2026-11-16 的 45 页基线
（@312–@358，不含 329、337）；当前页数与校对状态以 manifest 为准。
最初 17 页（@312–@328）来自一部样例，现已逐页扩充并完成初校；manifest 中均为 `first`，
不表示已经完成独立终校。评测协议见 [综合调研报告 §11](../../docs/research/README.md#evaluation)。

| 项 | 值 |
| --- | --- |
| 规模 | 45 页，正文 15,266 个非空白 Unicode 码点（含扩展 B 区） |
| 图片 | 整页扫描 JPEG（1130px 宽），共 22.80 MiB，存于 WD-2T（见下） |
| 标注来源 | 初始样例加逐页扩充／人工修订；`annotations/*.gj` 为转写源 |
| 标注格式 | `.gj` 为源，IR/TXT 按需派生；磁盘 JSON/TXT 为显式导出快照 |
| 当前版式 | 360 band；45 页均为 8 大列、16 格宽、24 格高 |

2026-11-16：用户修复了 318／320／322／325／327 的分段错误，对应 JSON/TXT 已同步，
去空白后的正文阅读序不变。结构检查无宽度／重叠／溢出告警；8 个空大列按留白保留。
详见 [排版审计及优化报告](../../docs/research/2026-11-16-古籍排版数据结构与算法评估.md)。

## 目录结构

```
datasets/kangxi-gold/
  dataset-config.json      武英殿版式预设（8／12／2）、扫描边距与纸色
  manifest.json            页清单：来源 URL、图片 sha256/尺寸/路径、标注文件、版本证据
  annotations/NNNN.gj      单页 .gj 原文（按 @页码 拆分，逐行原样保留）
  annotations/NNNN.json    结构化金标（IR v3 骨架 + overlays）
  annotations/NNNN.txt     阅读序纯文本（CER 参考文本）
  edit-history/NNNN.jsonl  草稿变动历史：校对页每次保存的逐处改动，只追加，随 git（格式见该目录 README）
  scripts/download_pages.py   下载扫描图（限速、校验、断点续传、维护 manifest）
  scripts/build_annotations.ts 从当前 .gj 显式导出 JSON/TXT（不修改源或清单）
  scripts/verify_dataset.py    数据集一致性校验
  scripts/eval_cer.py          严格 CER 评测（对接 paddleocr-baseline 输出）
  scripts/edit_history.py      草稿变动历史的重放与校验
图片不在 git 内：/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/NNNN.jpg
```

## 来源与页码对齐验证

- 图片来源：[kangxizidian.com](https://www.kangxizidian.com/v2/)（康熙字典網上版），
  站点默认版本即**武英殿版**，整页图直链 `https://p.kangxizidian.com/kangxi2/NNNN.jpg`。
- 页码体系与 .gj 样例一致：站点部首检索「一」→ `index.php?page=312`，即 .gj 的 @312。
- 目视核对（2026-11-12，下载证据见
  [evidence/2026-11-12-kangxi-gold-images.json](../../docs/research/evidence/2026-11-12-kangxi-gold-images.json)）：
  - **0312**：版心「康熙字典 子集上」，页首标题「康熙字典/子集上/一部」，唯一字头「一」+古文「弌」，
    注文开头「【唐韻】【韻會】於悉切…」与 .gj 逐字吻合；
  - **0315**：始于「丁」条续文，「丂」字头注文（苦浩切音考、玉篇古文巧字註詳工部二畫）逐句吻合；
  - **0328**：增补字头页，「增/增/七/十/十五」带圈标注序列与 .gj 吻合。
- 每页扫描图页脚有站点水印（`kangxizidian.com` + 页码），非原书内容。

## 扩页与页标签

- 经 guji-preview-grid「添加新页」录入：`tools/dataset/kangxi_page_tool.py` 以 sqlite
  （`var/crawl/kangxi-crawl.sqlite3`，已有数据零联网）+ 站点增量爬取生成 .gj 草稿，
  manifest 记 `status`；校对的改动自动保存，只写 `.gj`，并把逐处改动追加到 `edit-history/`。`verify_dataset.py` 和默认 CER 评测
  按 manifest 逐页读取 `.gj`，缺源或页号不符直接报错，不依赖快照是否齐全
- 页标签：`draft` 草稿（爬取生成）→ `first` 初校（人工校对过）→ `final` 精校
  （复核确认）；v1 的 17 页（312–328）定为初校
- `NNNN.json` 为 **Guji IR v3**（骨架/overlay 双层：页→大行→小行，大字/小字/合字元素；圆圈与书名为文档级 overlay（行+码点区间），
  text 保留标点，清洗口径在 `meta.profile`，`lineLayout: fold` 声明小行=转写折行；设计见
  [docs/design/guji-ir.md](../../docs/design/guji-ir.md)），manifest 记
  `annotations_schema: guji-ir/3`；`eval_cer.py --from-ir` 显式评测历史 IR 快照，
  `--snapshot` 显式评测 TXT 快照，默认对有 manifest 的数据集使用当前 `.gj`

## 标注规范

- 语法与语义以 [guji-preview-grid 的 .gj 语法](../../apps/guji-preview-grid/README.md) 为准；
  样例 fixture 检查属于旧解析器兼容性契约；当前 45 页以逐页 `.gj`→IR→TXT 为准。
  旧解析器比较、新鲜度和几何诊断分别报告，不能以“零漂移”概括全部验证。
- **识别范围**：字头（大字）、正文、双行夹注（小字）、书名框、带圈标注入金标；
  版心、边框、鱼尾、印章、页脚水印**不在**金标内。
- **清洗约定**（解析器预处理，金标侧已发生）：剔除 CJK 标点 `。，·":：、《》`，
  全角空格转空格标记，`//` 注释行丢弃。
- **忠实转写**：异体字、扩展 B 区字（𠀤 等）原样保留，不做繁简/异体归并。
- **刻印讹误**：@602 冪条的 `⿱共巾` 形（《康熙字典》考證：「謹按〈共下巾〉字乃共巾二字之譌」）照录原刻，以 U+E717 表示、一个字格，校订文本则为「共巾」两个字符；0602.gj 用 `//` 注释注明。详见 [U+E717 补录报告 §7](../../docs/research/2026-11-24-U+E717共巾补录报告.md)。
- **阅读序**：以 .gj 转写序为准（夹注按转写者折行顺序展开）；
  TXT 每个大行（band）一行，标题行保留（0312 页首的三级标题为原书实有内容）。
- **无坐标**：v1 为纯文本金标，支持整页 CER 条件；行/字定位（IoU 指标）留待后续
  用 OCR 对齐半自动补充。

## 用法

版式与文字 OCR 数据集的双域导出、原图定位核对和后续初校页增量构建，见
[增量构建指南](../../docs/development/ocr-dataset.md)。入口：
`python3 tools/dataset/build_ocr_dataset.py`（在仓库根目录执行）。
生成物位于 `var/datasets/kangxi-ocr/`；原图自动框明确标为候选，不作为终校定位金标。

```bash
# 1. 下载/补齐图片（WD-2T 需挂载；可用 --images-dir 换路径）
python3 scripts/download_pages.py

# 2. 可选：显式导出 JSON/TXT。始终以 manifest 指定的 .gj 为源；不改写源或清单。
#    --pages 312,367 可只导出选定页；旧 --allow-drift 参数仅兼容，不改变行为。
npx -y tsx scripts/build_annotations.ts

# 3. 校验当前源和图片；--snapshots 额外检查导出快照是否与当前源一致。
python3 -I scripts/verify_dataset.py
# 另在仓库根目录执行派生文件与几何检查（不修改语料）
# node tools/eval/audit_gj_layout.mjs --check --strict-layout

# 4. 评测：paddleocr-baseline 批量输出目录（每图 <stem>.md）→ 严格 CER
python3 -I scripts/eval_cer.py --ocr-dir <批量输出目录> [--json 结果.json]
python3 -I scripts/eval_cer.py --self-test   # S/D/I 对齐自测
```

评测口径：两侧施加同一清洗函数（去空白 + 显式标点集，含书名框括号与圈号），
不做任何 Unicode 归一化/繁简转换；CER = (S+D+I)/N，报微平均、页均与 S/D/I 分项；
缺失/空输出按全删计，不剔除失败页。注意页脚水印字符会被 OCR 读出并计入插入错误，
属真实差异，不清洗。gold vs gold 全链路冒烟：微平均 CER = 0.0000（2026-11-12）。

## 已知边界

- 当前 45 页来自同一版本，只能作为开发案例；不能替代跨书／跨版式的独立测试集
  （站点无纯文本，页面文字由逐字 SVG 渲染）。
- 图片版权归 kangxizidian.com / 原书相关方；本数据集仅供内部研究评测。
- 同书相邻页不可跨开发/测试分组划分（协议 §11.1）。
