# 数据文件存放规范

> 制定日期：2026-11-14；2026-11-30 更新应用／服务／金标分层，见[迁移说明](development/repository-layout.md)。本规范是全仓库数据落盘的**唯一依据**；
> 路径的代码事实源是 [`tools/paths.py`](../tools/paths.py)，两者不一致时以先更新者为准同步另一处。

## 一、分层判定表

新文件落盘前先回答「它是什么」，按类归位：

| 类别 | 定义 | 位置 | 例外与理由 |
| --- | --- | --- | --- |
| **代码 / 文档 / 金标** | 人写的、需要版本管理的文本 | git 仓库（`src/`、`tools/`、`docs/`、`datasets/kangxi-gold/annotations/` 等） | — |
| **草稿变动历史** | 校对页自动保存时追加的逐处改动 `datasets/kangxi-gold/edit-history/NNNN.jsonl` | git 仓库，与对应页的 `.gj` 同一批提交 | 只追加，丢了无法重建（2026-11-25 定）。是校对过程的留痕，日后用它训练自动校对模型；格式见 [edit-history/README.md](../datasets/kangxi-gold/edit-history/README.md) |
| **刻本字体** | `apps/guji-preview-grid/public/fonts/*.ttf`（128M） | git 仓库内 | Safari `local()` 伪命中须 url() 直载；克隆即用、部署自包含。是 git 内唯一的大文件例外 |
| **自定义字形来源与补录证据** | 经采用的单字截图、二值图、SVG、冻结配方、验证 JSON 与对照图 | `tools/fonts/sources/`、`docs/research/evidence/`、`docs/research/figures/`，随 git | 属于重建依据，不能只留临时缓存；如 [@398 U+2E85 来源](../tools/fonts/sources/0398-person-radical)。完整字体备份和机器流水留 `var/unencoded/kangxi-unencoded/`，文档及 Git 提交另存回滚依据 |
| **可再生缓存 / 工作状态** | 丢了能重算、或随进度自会重建 | 仓库本地 `var/`（整目录 gitignore） | OCR 缓存丢了重跑 prefetch；demo 缓存随建随有 |
| **运行日志 / 耗时记录** | 常驻进程的输出日志（`crawl.log`、`ocr-worker.log`…）、预取时间线 `prefetch.log`、加页分步耗时 `add-timing.jsonl` | 仓库根 `logs/`（gitignore） | 2026-11-27 定：不放 `var/`——那是可再生缓存，日志丢了补不回来。路径 `paths.LOGS_DIR`；耗时汇总 `kangxi_page_tool.py add-timing` |
| **爬取状态库** | `var/crawl/kangxi-crawl.sqlite3`（93M+，随全书爬取增长） | **只留仓库本地**，定期快照到 WD `backup/` | exFAT 无 POSIX 锁、断写易损坏，SQLite 高频写**禁止**直接落外置盘 |
| **自采原始数据** | 爬虫抓来的、丢了要重爬（礼貌限速下代价极高） | WD-2T `raw/<站点>/<类别>/`，只增不改 | — |
| **第三方数据集** | 下载的调研数据集 | WD-2T `datasets/<名称>/`（原始包 + 解压目录并存） | 原始 zip 保留作溯源校验，不删 |
| **状态库快照** | sqlite/events 的备份副本 | WD-2T `backup/` | 见 §四 |
| **一次性工作区** | crack-work 等 | WD-2T 顶层，不动 | 历史遗留 |

**采集类不回退原则**：爬虫/落盘类脚本（`tools/crawl/*`）外置盘未挂载时**直接报错退出**
（`paths.require_wd()`），绝不静默写到本地——历史教训：分散的 fallback 目录不存在也不报错，
数据会静默分裂成两处。只读/缓存类脚本不受此约束。

## 二、当前位置清单

### 仓库（git + var/）

```
guji-ocr/
├── docs/                    # 文档（本规范在此）
├── apps/                    # 用户应用
│   ├── guji-preview-grid/   # 校对应用；public/fonts 随 git
│   └── ids-font-tools/      # IDS 工坊；参考库与衍生字形索引 gitignore
├── services/
│   └── paddleocr-baseline/  # OCR 服务；data/ocr 为服务私有存储（gitignore）
├── datasets/
│   └── kangxi-gold/         # 金标数据集；annotations/ 与 edit-history/ 随 git
├── tools/                   # 脚本，按职责分域
│   ├── paths.py             # ★ 仓库与数据路径常量的代码事实源
│   ├── crawl/               # 爬取与状态库
│   ├── dataset/             # 数据集构建、扫描分析与校对接口
│   ├── fonts/               # 字体检索、构字、补录与验证；sources/ 为冻结来源
│   ├── eval/                # 评测与 OCR 辅助
│   ├── train/               # 模型训练
│   ├── download/            # 通用下载
│   ├── docs/                # 文档生成
│   └── tests/               # Python 测试与固定样本
├── logs/                    # gitignore；运行日志与耗时记录（paths.LOGS_DIR），2026-11-27 从 var/logs 迁出
│   ├── add-timing.jsonl     #   加页各步耗时：每次 add／prefetch-run、每个开发服务器往返、前端各步各一行；
│   │                        #   `python3 tools/dataset/kangxi_page_tool.py add-timing` 汇总（run_timing.py）
│   ├── prefetch.log         #   加页后台预取的时间线（`kangxi_page_tool.py prefetch-log` 读它）
│   └── *.log                #   常驻进程的输出：crawl.log、ocr-worker.log、demo.log
└── var/                     # gitignore 整目录；结构见下
    ├── crawl/               #   kangxi-crawl.sqlite3（状态库）+ *-events.jsonl + kangxi-demo-cache/
    ├── ocr-cache/           #   OCR 缓存。现行结果在 original/；根目录下的 NNNN.json 是迁移前的站点图 OCR 缓存，只作历史资料，不再被读取
    │   ├── original/        #   原始扫描图 ONNX PP-OCRv6 结果 NNNN.json（markdown＋列信息；original_ocr.py／prefetch_ocr 产，原图字节、识别代码或模型变了自动作废）
    │   │   └── attempts/    #   识别重试退避记账 page-NNNN.json（同一张图连续没得到可用结果就拉长重试间隔）
    │   ├── scan-grid/       #   站点图字格结果 NNNN.json（历史站点坐标含义，复核／训练资料沿用）
    │   │   └── original/    #   原始扫描图字格／空格／圈注结果 NNNN.json（scan_grid.original_scan_grid 产；图像或检测源码变了自动作废）
    │   └── column-seg/      #   站点图列分割结果 NNNN.json（kangxi_page_tool.page_columns(source="site") 产；原图列信息随 original/ 的 OCR 结果保存）
    ├── datasets/            #   自建可再生 OCR 导出：原图副本、合成图、标签、裁剪、核对页
    ├── unencoded/           #   未编码字头分析产物：svg/ png/ report + font-patches.jsonl
```

### 外置盘 /Volumes/WD-2T/guji-ocr/（exFAT，1.8T）

```
├── datasets/                # 第三方数据集（46G）
│   ├── ancientdoc/          #   5.0G AncientDoc（imgs 16 类 + label.csv；内含 HF 缓存 452M）
│   ├── ancientdoc-ocr-mini/ #   17M AncientDoc_OCR 代码包
│   ├── casia-ahcdb/         #   18G CASIA-AHCB（style1/2 × basic/enhanced；6 个原始 zip 并存）
│   ├── chronicles-ocr/      #   1.8G Chronicles-OCR（按字体 7 类 + eval）
│   ├── hisdoc1b/            #   8.0G data.zip——HisDoc1B 加密包（申请被拒，拒绝破解）
│   ├── gxdq/                #   国学大全 PDF（10002/ 卷册 + 卷一）
│   ├── mthv2/               #   11G MTH1000/1200 + TKH（含 TKHMTH2200.zip 4.6G）
│   └── MANIFEST.json        #   下载清单（make_manifest.py 生成）
├── raw/                     # ★ 自采原始数据（只增不改，按站点分组）
│   └── kangxizidian/
│       ├── pages/           #   整页扫描 NNNN.jpg（kangxi-gold 的 images_dir 指此处）
│       ├── entries/         #   字头详情 JSON（按码位命名，20000.json…）
│       └── heads-svg/       #   字头 SVG 缓存（0000s–7000s 分桶）
├── backup/                  # ★ 状态库快照（§四）
└── crack-work/              # zip 密码破解历史工作区（1.0G，保留不动）
```

kangxi-gold 扫描图的路径契约：`datasets/kangxi-gold/manifest.json` 的 `images_dir` 字段是
**唯一事实源**（下载、校验、前端 link-dataset.sh 都读它）；当前值
`/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages`。

## 三、代码里怎么取路径

- 一律 `import paths`（`tools/paths.py`），不要在脚本里写 `/Volumes/...` 字面量；
  `GUJI_WD_ROOT` 环境变量可整体重定向外置盘根（换盘/换机器零改码）。
- 各脚本保留 `--xxx-dir` CLI 覆盖；默认值来自 paths。
- 跨子目录 import 用既有的 sys.path bootstrap 模式（入口脚本把 `tools/`、
  `tools/crawl/`、`tools/dataset/`、`tools/fonts/` 按需插入 sys.path）。
- 数据集下载脚本的默认 images-dir 须与 paths 保持同步；标注派生通过 `tools/dataset/annotation_source.mjs` 共用应用解析器。
- 仓库内应用和金标可用 `paths.PREVIEW_DIR`、`paths.IDS_DIR`、`paths.GOLD_DIR`；读取历史字体配方使用 `paths.repo_path()`，保持冻结来源字节及哈希不变。

## 四、备份（var → WD backup/）

爬取状态库是全书爬取进度的唯一记录，损坏 = 重爬。定期（建议每周或每 ~500 页）快照：

```sh
# SQLite 必须用在线备份法（cp 活库有 WAL 撕裂风险）
sqlite3 var/crawl/kangxi-crawl.sqlite3 ".backup '/Volumes/WD-2T/guji-ocr/backup/kangxi-crawl.sqlite3'"
# 事件日志增量同步（排除 exFAT 的 AppleDouble 垃圾）
rsync -a --exclude '._*' --exclude '.DS_Store' var/crawl/*-events.jsonl /Volumes/WD-2T/guji-ocr/backup/
```

## 五、exFAT 注意事项

- **无符号链接**：符号链接只能建在仓库侧指向 WD（`link-dataset.sh` 机制），不能建在盘上。
- **AppleDouble `._*`**：macOS 写 exFAT 自动产生元数据垃圾，清理用 `dot_clean -m <目录>`；
  rsync 到盘上永远带 `--exclude '._*'`。
- **无 POSIX 锁**：SQLite 禁止直接建在盘上（WAL/锁失效，断写即损坏）——只放快照。
- 大批量小文件（entries JSON、svg）在 exFAT 上目录项膨胀明显，分桶目录已是既有做法，沿用。

## 六、hf_snapshot 下载环境（已删的 scripts/.venv-dl 重建法）

`tools/download/hf_snapshot.py` 需要 huggingface_hub；原 `scripts/.venv-dl`（35M）已删，
需要时重建：

```sh
python3 -m venv tools/.venv-dl && tools/.venv-dl/bin/pip install huggingface_hub
tools/.venv-dl/bin/python tools/download/hf_snapshot.py <repo> <target_dir>
```
