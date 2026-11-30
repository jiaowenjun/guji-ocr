# 原图路线 B v2 实验留档

本目录保留 2026-11-30 冻结实验的测量证据和历史源码，不接入生产检测器或校对页。

- `summary.json` 为各组汇总及逐页指标；`v2-grids/` 含接受、拒绝和几何证据，`v2-reads/` 含预测文本、既有金标、CER 及裁片跳过记录。拒绝页不会生成识别文件。
- `selection.json` 和 `frozen_policy.json` 记录样本、冻结时间及三个核心脚本的 SHA-256；核心源码按原字节保存。
- `manual_review.json`、接触图和 `overlays/` 保存目检证据；`ring_results.json` 和 `skipped_crop_gold_slot_audit.json` 保存辅助检查。
- `initial_state.json`、`final_audit.json` 是当时的工作区快照，不代表今天的仓库状态。期间另有加页活动，报告已区分。

## 执行边界

这里的 Python 文件是历史实验源码，保留当时绝对路径，不是便携 CLI。`runner.py` 依赖 `/tmp/orig-routeb-20261130-eval/evaluate.py`、该目录的检测器快照/先前测量、`/tmp/orig-routeb-v2-20261130/gold_layout.json`、原图外置盘及本机 ONNX 模型与虚拟环境；这些大体积输入和完整运行环境不随本提交归档。辅助分析脚本也保留原目录路径。

检查源码不能视作重新运行识别。要从干净检出重跑，应先另行整理独立输入和可配置路径，并使用新的输出目录；不要覆盖历史结果，不要将已用于开发的样本再次称为独立验证集。

`summary.json` 已保存 v1/站点对照的逐页指标。两个识别结果之间的分歧不是准确率；外框通过也不是内部列界或版式正确的保证。完整解释见上级研究报告。
