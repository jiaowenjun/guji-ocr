# 正文内容框训练标签抽查批次 v1

由 `tools/dataset/build_frame_training_audit.py` 从冻结的 `frame-full-v1` 795 个训练页中生成 30 页抽查清单。原训练标注 SHA256 记录在 `annotations.json`。抽样覆盖 28 个来源组，左右鱼尾各 15 页；包含全部非正文页型、全部稀有非鱼尾提案问题、8 个弱鱼尾分隔线样本及机器提案代表样本。

该批次是有意富集困难样本的诊断抽样，**不能用来估计 795 页的标签错误率**。所有页面都属于 train；本批人工复核记录单独保存在 `reviews/pages/`，即使状态为 `confirmed` 也保持 `training_allowed=false`。确认坐标不会自动覆盖原标签或进入下一轮训练。必须先检查复核结果、决定哪些页需要修正，再生成新的、可追溯的训练标签快照。

独立像素定位器已对这 30 页做只读初筛：12 页列为高优先、11 页中优先、7 页低优先；高优先页包含 5 页定位器失败和 7 页角点最大差异达到 6 px 的页面。它们是人工复核队列排序提示，差异也可能来自曲边、阈值敏感或定位器误选，**不等于确认训练标签错误**。复核页按优先级从高到低排列，详细数值见[`pixel-audit/audit.json`](pixel-audit/audit.json)，重点页叠加图见[`pixel-audit/priority-pages.png`](pixel-audit/priority-pages.png)。

启动 `guji-preview-grid` 开发服务后打开：

```text
http://localhost:5173/frame-review?scope=training-audit-v1&page=312
```

在页面中核对正文侧粗框内缘、排除鱼尾栏、确认鱼尾侧与四角；若现有标签正确，仍需逐角确认后完成本页。抽查工具会要求填写复核人，审查记录以本批 annotations 哈希和原图哈希绑定。

复现抽样清单：

```bash
var/venvs/yolo-ocr/bin/python tools/dataset/build_frame_training_audit.py
```

生成器不会覆盖已有版本；若需要调整抽样策略，另建新版本目录并保留本版证据。
