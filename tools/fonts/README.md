# 字体工具

此目录集中保存由 OCR／校对和 IDS 工坊共用的字体工具。命令从仓库根执行。

| 文件 | 用途 |
| --- | --- |
| `ids_font_compose.py`、`ids_font_search.py`、`ids_font_auto.py` | IDS 构字、同形字搜索、自动候选与试用字体 |
| `guji_font_sweep.py`、`guji_font_shape_search.py` | 字形检索与历史搜索口径复现 |
| `guji_pua_patch.py`、`guji_std_patch.py`、`kangxi_font_patch.py` | PUA、标准码位与大字字体补录 |
| `guji_*_components.py` | 已审定字形的部件组合生成器 |
| `verify_*.py`、`render_*.py` | 各次补录的验证与报告图生成 |
| `sources/` | 冻结配方、扫描裁片与重建依据，随 Git 保存 |

正式字体位于 `apps/guji-preview-grid/public/fonts/`，PUA 注册表位于该应用的 `src/pua-registry.json`。
写入正式字体前须遵循[字体补录规范](../../docs/font-replenishment-spec.md)。

`sources/`由旧 `tools/dataset/font-sources/` 整体迁入，文件字节和哈希保持原样。
配方内旧的 `scan_source`、`external_donors[].font` 由 `tools/paths.py` 的 `repo_path()` 在读取时转换；历史事件和证据中的路径继续表示当时的目录。
新增配方和当前注册字段使用新路径。不要为更新目录名而重写冻结证据或重生成字体。
