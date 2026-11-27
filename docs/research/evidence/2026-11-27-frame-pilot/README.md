# 本机粗框最小训练的证据

`propose.py`、`refine.py`、`review.py` 是本次制作参考标签的过程快照，用于说明辅助线来源和复核方式，不是自动生成正式金标的工具。它们不调用生产 `detect_grid()`。从仓库根目录按该顺序运行会生成 `var/frame-pilot/` 下的临时建议和核对图；`refine.py` 不应重复作用于已经修正的建议。

最终逐页复核后的冻结数据在 `kangxi-gold/frame-pilot-v1/annotations.json`。训练只读取冻结数据。所有 37 页经过两轮代理视觉检查，@1137／@1138 另看放大栏界并作人工式坐标修正；这里的“复核”不表示已经得到独立人类审核。

标注辅助图保存在本机 `var/frame-pilot/review/`。可由冻结真值重建的完整叠图画廊在 `var/datasets/kangxi-frame-pilot-v1/review/index.html`，生成命令为 `tools/train/frame_pilot.py build`。

训练结果已经归档：

- `mps640-v1-*`、`mps640-v2-*`、`mps640-v3-refine-*`：各轮配置、训练历史、来源与仅用验证集选权重的记录。v1 的原始 epoch 回调日志含最终 best 验证事件，解释见 `protocol.json`，实际只训练 30 轮。
- `final-model.json`：最终模型来源、SHA-256 与跨实验验证选择；`evaluation.json`：冻结模型的全部逐页评估；`performance.json`：本机顺序推理耗时口径。
- `val-predictions.jpg`、`test-predictions.jpg`：蓝色参考线、红色模型预测；未达到自动定位精度。
- `oks-gradient-check.json`：关键点损失饱和的示例诊断；`padding-validation-check.json`：仅验证集的补边对照。
- `source-status.json`、`environment.json`、`verification.json`、`inference-smoke.json`：文字状态快照、环境、数据与指标核验、单图推理核验。

大型权重与图像副本保存在忽略目录 `var/`，不加入代码仓库。最终本机权重为 `var/models/frame-pilot/body-frame-pilot-v1.pt`；它是实验产物，不代表通过验收或已接入生产。
