# 工具导航

命令均从仓库根执行。共享路径定义在 [`paths.py`](paths.py)，常用启动与验证入口见根目录 `make help`。

| 目录 | 职责与常用入口 |
| --- | --- |
| `crawl/` | 站点采集、SQLite 状态库、页码与字头查询 |
| `dataset/` | `kangxi_page_tool.py` 校对页操作，`scan_grid.py` 扫描分析，`build_ocr_dataset.py`、`build_frame_dataset.py` 与 `build_ids_*` 数据集构建 |
| [`fonts/`](fonts/README.md) | 字体检索、构字、补录与验证；冻结来源放 `fonts/sources/` |
| `eval/` | 版框／OCR／排版评测、OCR worker、预取与训练结果导出 |
| `train/` | 版框、IDS 检索与生成训练；远端执行脚本 |
| `download/` | 通用下载，不承载站点采集状态 |
| `docs/` | 语法手册等文档的生成工具 |
| `tests/` | 工具测试；`fixtures/` 保存可复现的固定样本 |

新增工具按职责归位；字体工具不再放入 `dataset/`。应用内部专用的构建和服务插件留在应用目录，数据集自带的校验脚本留在 `datasets/<名称>/scripts/`。

工具输出遵循[数据文件存放规范](../docs/data-storage.md)：缓存与实验结果写入 `var/`，运行日志写入 `logs/`，金标和冻结证据随 Git 保存。

```sh
python3 tools/dataset/kangxi_page_tool.py --help
echo '{"page":312}' | python3 tools/dataset/scan_grid.py --frame-only
python3 tools/fonts/ids_font_compose.py --help
make test-tools PYTHON=var/venvs/yolo-ocr/bin/python
```

训练与图像测试需要相应 Python 依赖；各环境按对应开发文档准备，不要求 OCR 服务的虚拟环境同时安装训练依赖。
