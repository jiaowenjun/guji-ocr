# guji-ocr

中文竖排古籍 OCR、康熙字典校对排版、版框识别与字体研究工作区。

## 项目入口

| 项目 | 位置与用途 |
| --- | --- |
| [古籍预览与校对](apps/guji-preview-grid/README.md) | `apps/guji-preview-grid/`：`.gj` 编辑、字格排版、扫描图对照与版框复核 |
| [IDS 合字工坊](apps/ids-font-tools/README.md) | `apps/ids-font-tools/`：IDS 检索、构字、字体补录候选与模型结果预览 |
| [PaddleOCR 基线服务](services/paddleocr-baseline/README.md) | `services/paddleocr-baseline/`：异步 OCR job 服务与批量 CLI |
| [康熙金标](datasets/kangxi-gold/README.md) | `datasets/kangxi-gold/`：转写、编辑历史、版框标注和评测集；当前页目以 manifest 为准 |
| [命令行工具](tools/README.md) | `tools/`：采集、数据集构建、字体、评测、训练与下载 |

## 开发入口

在仓库根执行 `make help` 查看常用命令。两个 Web 项目分别维护依赖和锁文件：

```sh
pnpm --dir apps/guji-preview-grid install --frozen-lockfile
npm --prefix apps/ids-font-tools/web ci
make link-dataset  # 连接金标与扫描图，需要 manifest.images_dir 对应的外置盘
make preview       # 古籍校对，默认 http://localhost:5173
make ids           # IDS 工坊，http://127.0.0.1:5174（另开终端）
```

IDS 首次使用需要准备参考数据和字形索引，见[工坊说明](apps/ids-font-tools/README.md#快速开始)。
OCR 的 Python 环境、token 和启动配置见[服务说明](services/paddleocr-baseline/README.md)。
已配置环境可用 `make ocr` 启动；`make test` 运行各项目测试，`make build` 构建两个 Web 应用。
Python 工具测试涉及字体、图像和训练依赖，可用 `make test-tools PYTHON=/path/to/python` 指定已有环境。

## 仓库布局

```text
guji-ocr/
├── apps/                       # 面向用户的应用
│   ├── guji-preview-grid/      # 古籍校对；public/fonts 为正式字体
│   └── ids-font-tools/         # IDS 工坊；web/ 为前端与开发 API
├── services/
│   └── paddleocr-baseline/     # OCR 服务及独立 Python 环境
├── datasets/
│   └── kangxi-gold/            # 版本化金标、清单与编辑历史
├── tools/                      # 按职责分组的 CLI；paths.py 统一仓库路径
│   ├── crawl/                 # 采集
│   ├── dataset/               # 数据集构建、扫描分析与校对接口
│   ├── fonts/                 # 字体检索、构字、补录、验证及 sources/
│   ├── eval/                  # 评测与 OCR worker
│   ├── train/                 # 模型训练
│   ├── download/              # 下载
│   ├── docs/                  # 文档生成
│   └── tests/                 # Python 工具测试与固定样本
├── docs/                       # 使用规范、设计、开发说明与研究证据
├── logs/                       # 本机运行日志与耗时记录，不入库
├── var/                        # 本机缓存、工作状态、模型与实验产物，不入库
└── Makefile                    # 从仓库根启动、测试和构建
```

`datasets/` 存放版本化金标；可再生导出放 `var/datasets/`，扫描图和第三方原始数据放外置盘。
完整归属规则见[数据文件存放规范](docs/data-storage.md)，旧路径对应关系见[目录结构与迁移说明](docs/development/repository-layout.md)。

## 文档

- [文档导航](docs/README.md) · [.gj 语法学习手册](docs/gj-syntax-guide.md)
- [中文竖排古籍 OCR 综合调研](docs/research/README.md) · [参考文献](docs/research/references.md) · [资源索引](docs/research/resources.json)
- [页面版框识别](docs/development/kangxi-page-frame-recognition.md) · [正文框提供器](docs/development/body-frame-providers.md)
- [第 4694 至 5524 頁生僻字補錄](docs/research/2026-12-10-第4694至5524頁生僻字補錄報告.md)
- [全庫未初校草稿生僻字補錄](docs/research/2026-12-08-全庫未初校草稿生僻字補錄報告.md)
- [字体补录规范](docs/font-replenishment-spec.md) · [字体 Changelog](docs/font-changelog.md) · [字体操作登记簿](docs/font-operations.md)
- [康熙字典网勘误](docs/research/康熙字典网勘误.md) · [核查证据说明](docs/research/evidence/README.md)

研究报告中的日期、实验数据与适用边界以各报告为准；当前实现与使用方式见对应项目及开发文档。
