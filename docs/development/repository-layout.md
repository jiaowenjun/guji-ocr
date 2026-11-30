# 目录结构与迁移说明

2026-11-30 按应用、服务、金标和共享工具分层。项目入口见[仓库 README](../../README.md)，落盘规则见[数据文件存放规范](../data-storage.md)。

## 路径对应

| 原位置 | 当前位置 |
| --- | --- |
| `guji-preview-grid/` | `apps/guji-preview-grid/` |
| `ids-font-tools/` | `apps/ids-font-tools/` |
| `paddleocr-baseline/` | `services/paddleocr-baseline/` |
| `kangxi-gold/` | `datasets/kangxi-gold/` |
| `tools/dataset/` 下的字体补录、构字、检索、验证和报告脚本 | `tools/fonts/`，文件名不变 |
| `tools/dataset/font-sources/` | `tools/fonts/sources/` |
| 根目录 `康熙字典网勘误.md` | [docs/research/康熙字典网勘误.md](../research/康熙字典网勘误.md) |

## 维护约定

- `apps/` 放用户应用；各应用继续维护自己的依赖、锁文件和测试。
- `services/` 放独立运行的后端服务，私有数据和虚拟环境由服务自身管理。
- `datasets/` 放版本化金标、标注清单和编辑历史。可再生数据集导出放 `var/datasets/`。
- `tools/` 按用途划分，共享路径常量以 `tools/paths.py` 为准。
- `docs/` 放规范、设计、开发指南、研究报告和证据；项目自己的使用说明留在项目内。
- `var/`、`logs/` 和外置盘的归属不变。迁移不移动外置盘原图、不重生成标注、配方或正式字体。

根目录 `Makefile` 只提供命令入口，不合并两个 Web 项目的依赖版本。可在根目录使用 `make help`、`make preview`、`make ids`、`make link-dataset`、`make test` 和 `make build`。

## 历史兼容与本机迁移

旧根路径不保留目录别名；命令和文档链接使用新位置。迁移前已启动的开发服务需要从新位置重启，预览应用的数据访问层通过 `make link-dataset` 重建。
Python 虚拟环境不保证可搬迁；其他克隆执行同样迁移时，按服务 README 在新目录重建 `.venv`，或直接使用有效的 Python 解释器。

字体冻结配方、历史事件、实验 JSON、模型结果和证据快照保留原始字节及路径记录。
`tools/paths.py:repo_path()` 将旧仓库目录前缀解析到新位置，供当前字体工具读取历史配方；新生成内容使用新路径。
固定 Git 修订中的 `commit:path` 仍使用该提交的旧目录，不能改成当前路径。
证据目录里的代码快照用于对应历史实验，复现时应配合报告记载的提交；它们不是当前 CLI 入口。

应用标识 `kangxi-gold`、包名、API 路由和数据集内部相对路径不因目录迁移改变。

## 迁移验证（2026-11-30）

- 两个 Web 应用构建通过；IDS 工坊 55 项测试、OCR 服务 50 项测试通过。
- 预览应用 5,475 项测试中 5,474 项通过。第 1111 页注释操作的既有失败在迁移前代码上复现，未因目录调整增加失败。
- 完整 Python 环境运行 424 项工具测试，通过 420 项；与迁移前工作树的失败集合相同：OCR 数据集短页布局、复核记录导入，以及该环境中的第 373 页边框／圈注识别测试。新增的目录与历史路径测试最终单独运行 5 项全部通过。
- 全量金标校验覆盖 1,130 页和 1,130 张原图；保留原有 115 项校验失败，迁移前后整份校验输出逐字节一致。
- 2,719 个金标、历史、正式字体和冻结来源等受保护文件的内容哈希不变。原有 `ocr_scan.py`、`test_scan_grid.py` 未提交改动及第 1211 页测试图片保留。
- 132 份 Markdown 的本地文件链接无缺失目标；Python 源码语法检查、`git diff --check` 通过。
- 校对应用、IDS 工坊、OCR 服务和列级 OCR worker 已从新布局加载。首页、OCR 健康检查、金标读取、数据集索引、字体候选生成和正文框 CLI 均已验证。（列级 OCR worker 已于 2026-11-30 删除。）

几何评测集原先把历史哈希与当前工具文件直接比较。现将当时的三份代码按原字节存入
`datasets/kangxi-gold/frame-geometry-eval-v1/evidence/source/`，验证冻结快照的哈希；历史评测 JSON 和证据不变。
本机详细检查输出保存在忽略目录 `logs/structure-*.log`。
