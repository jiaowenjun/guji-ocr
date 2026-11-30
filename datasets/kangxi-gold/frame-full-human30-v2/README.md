# human30-v2 训练标签快照

在冻结的 `frame-full-v1` 基础上，只将 30 个训练页的正文内容框四角替换为用户于 2026-11-28 确认完成人工复核的坐标。版框口径为粗框朝正文的内缘，并排除整条鱼尾栏。

- 划分仍为 795 train / 38 val / 34 test，图像和来源组不变。
- 其余 765 个训练页沿用旧标签；本快照不是全量人工金标。
- val/test 的原标注记录保持不变。训练选模独立读取 `frame-geometry-human-v1/pages` 的 38 页人工确认 val，不将 72 页留出几何金标加入训练。
- 原始抽查批次在 `frame-training-audit-v1`，人工修改记录位于其 `reviews/pages/`。记录中的 `reviewer` 为空；确认来源保存在快照的 `human_review.attestation`，未代填复核人身份。
- 原标注 SHA256：`9cf5e78a8f48ffc3c7df82e3433eb5c684f401841c582b862389e36297682bce`。
- 本标注 SHA256：`13c61a41b07a09f74617cf063b01d41892baa3a574e122ce1d2756d0d4129c3a`。

`tools/dataset/build_frame_training_human30_v2.py` 验证抽查批次、复核状态、页身份和图像哈希后构建新快照，拒绝覆盖旧版本。导出图像与 YOLO 标签保存在忽略目录 `var/datasets/kangxi-frame-full-human30-v2`。

审计、实验协议和结果见 [30 页训练标签人工复核与受限微调](../../../docs/research/2026-11-28-30页训练标签人工复核与受限微调.md)。
