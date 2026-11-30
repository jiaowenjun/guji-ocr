# 原图路线 B v4 留档

对应[第四轮报告](../../2026-11-30-original-route-b-v4.md)。仅归档，不接入生产校对页。

- 正式实验源码：`detector.py`、`evaluate.py`；`summarize.py`用于读结果汇总。源码原字节保留，`final_source_hashes.json`可核对。
- 最终范围：`selection.json`中的153个非空初校页；`summary.json`是最终统计。早期冻结策略及依赖中可能有空白/草稿历史样本，它们不属于本轮最终测试；用户要求移除空白验收见`protocol-update.json`。
- `page-results.tar.gz`：金标/清单快照、153页格网、OCR文本、圈定位及新页v3对照。拒绝页没有v4 OCR输出。
- `dependency-snapshots.tar.gz`：实际导入的v3/v2/v1源码、站点检测快照及简化前v4；保留冻结版本用于审计，未包含模型或原始扫描。
- `refactor-verification.json`：153页简化前后等价核查。398的旧拒绝诊断缓存曾缺最后版空列掩码，使用冻结及简化函数双算刷新；拒绝和OCR指标未变。
- 接触图与局部裁片为目检依据；`audit.json`及`initial_state.json`是实验当时的工作区状态，不代表后续状态。

历史脚本保留 `/tmp/orig-routeb-v4-20261130` 等绝对路径，**不是开箱即用的生产CLI**。复核统计可直接读JSON，或把逐页归档解到独立临时目录；不要覆盖既有实验。完整重跑还需要原图外置盘、ONNX PP-OCRv6模型和对应Python依赖，且应恢复或明确调整快照路径。参数已见过的开发页不得重新宣称独立验证集。

整页空白由校对者自行查看，不以自动拒绝空白作为验收指标；正文内空列去噪仍用于抑制多余识别字符。
