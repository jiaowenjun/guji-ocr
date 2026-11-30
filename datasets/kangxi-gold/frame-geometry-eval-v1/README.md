# 正文版框几何评测集 v1

2026-11-27。用于判断正文粗框模型是否真正改善了角点精度和鱼尾栏排除。由独立 Python 像素测量、条件复测及 Codex 视觉复核建立，保留原图证据、逐页决定和 SHA256。

**当前质量为经过 Codex 复核的银标，不是独立人工金标。** 初校只确定页面来源范围，不等于已经有人确认几何坐标。核心集具有较强的像素证据，但尚没有经过人工双标或误差校准。

## 范围与用途

沿用 [frame-full-v1](../frame-full-v1/README.md) 的全部 72 页验证／测试页，不改变来源分组，也不重建随机划分。空白页、封面页已经从原数据中移除；本集不能评估这些页的拒识能力。

| 原划分 | 核心 core | 挑战 challenge | 待复核 pending | 总数 |
| --- | ---: | ---: | ---: | ---: |
| val | 14 | 21 | 3 | 38 |
| test | 14 | 15 | 5 | 34 |
| 合计 | 28 | 36 | 8 | 72 |

- **核心 28 页**：只用原图的独立定位成功；三阈值角点最大变化不超过 2 px；曲边、采样支持和端点噪声检查没有告警；Codex 检查整页、四角及鱼尾栏采样条带。
- **挑战 36 页**：22 页采用独立定位结果，14 页采用旧标签限定区域后的原图测量。含曲边、弱分隔线、端点外推或 2–4 px 的阈值敏感性；分别报告，不混入核心指标。
- **待复核 8 页**：483、623、630、851、853、857、859、1251。测量不稳定或缺少证据，`body_quad=null`。不是无正文负样本，不参与精度评分，但必须报告这 8 页及覆盖率。

64/72 页有银标参考（88.9%）；28/72 页进入核心集（38.9%）。这是**标签可用覆盖率**，不是识别成功率。核心集更偏向容易测量的页面，其结果不能代表全书。val 来自 480–499、620–639 两个来源组，test 来自 840–859、1240–1259 两个来源组；仅同一扫描来源，不覆盖所有新页型、扫描条件或版本。

## 边界与坐标口径

`boundary_policy=coarse_inner_minus_spine_v1`：上、下及远离鱼尾栏的外侧取**粗框朝正文方向的内缘**；靠鱼尾栏的一侧取正文—鱼尾栏分隔线的正文侧。保留粗细框之间的留白和全部正文空白区。无 OCR、文字识别或列／字格定位。

`body_quad` 按 **TL、TR、BR、BL** 保存原图像素坐标。阈值下的墨迹／纸面跃迁取半像素位置，然后通过局部边线交点确定四角；小数位只记录计算结果，不代表达到千分之一像素精度。鱼尾侧的两个角通常是分隔线与上下粗框内缘的**延长交点**，没有真实可见的粗墨角点，标为 `point_status=inferred`。

四边形不能完整表示弯曲印刷线。挑战集中的边距、IoU 和鱼尾残留面积均相对于这个四边形参考，不能解释成真实曲边分割精度。`visible_spine_residual_fraction` 使用分隔线到扫描图边缘之间的带状区域作为几何代理，也不是人工分割的鱼尾栏掩码。

## 文件与复核记录

| 文件 | 内容 |
| --- | --- |
| [annotations.json](annotations.json) | 冻结坐标、质量分层、原划分、原图哈希、原始参考、阈值敏感性和来源 |
| [review-decisions.json](review-decisions.json) | 72 页逐页可追溯的视觉接受／待定决定；同类决定合并记录页号 |
| [spine-review.json](spine-review.json) | 对 64 页鱼尾分隔线的第二轮视觉检查，绑定最终标注哈希 |
| [review.html](review.html) | 页面列表与整页／角点证据入口 |
| `evidence/blind/` | 只用原图定位的完整审计 JSON、18 张整页及角点对照图 |
| `evidence/assisted/` | 旧标签限定区域后的条件测量 JSON、6 张对照图 |
| `evidence/spine/` | 8 张鱼尾分隔线条带图，覆盖 64 页的高度 20%／50%／80% 采样位置 |
| [baseline-yolo60.json](baseline-yolo60.json) | 同一份冻结 YOLO 预测对新参考的重新计分，含同页旧参考对照 |

本轮实际查看全部 18 张独立定位图、6 张条件测量图和 8 张分隔线图。整页上下文覆盖全部 72 页；70 页有可测量角点裁片，857、859 页因裁边缺少可靠样本保持待定。鱼尾条带是采样语义检查，不构成沿整条边逐像素的精度认证。

重要字段：

- `evidence_source=blind / assisted` 区分独立定位与依赖旧标签搜索区域的条件测量；后者不能升级为核心集。
- `quality_flags` 保留曲边、阈值敏感、断续线等告警；`original_reference_quad` 保留旧坐标，未覆盖原训练标签。
- `corner_threshold_spread_px` 是三个阈值所得角点相对中间阈值角点的最大距离。
- `corner_sensitivity_radius_px=max(2, spread+1)` 只是敏感性启发值，**不是校准置信区间或真实误差上限**。不能据此宣称 2 px、4 px 的绝对精度。
- 所有页都为 `training_allowed=false`、`human_review_status=pending`。已接受页为 `label_quality=agent_reviewed_silver`。

## 模型基线与评分

固定模型为 126 上训练 60 轮后原流程选出的 YOLO26n-pose 权重。本次只对已经保存的同一份预测重新计分，未训练、挑选新 checkpoint 或根据模型预测修改参考坐标。

| 质量层／划分 | 页数 | 平均角点误差 px | 角点 P95 px | Pass@4 | Pass@8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 核心 val | 14 | 8.31 | 12.98 | 0/14 | 0/14 |
| 核心 test | 14 | 9.58 | 14.92 | 0/14 | 0/14 |
| 挑战 val | 21 | 8.19 | 13.73 | 0/21 | 2/21 |
| 挑战 test | 15 | 9.58 | 18.43 | 0/15 | 2/15 |

Pass@K 要求该页四角的最大欧氏距离，以及对应四条边对称采样距离的各边 P95，全部不超过 K 原图像素。均值／P95 只使用有效预测；漏检或无效四角在 Pass 分母中保留，`missing_penalized_corner_mean_px` 另以图像对角线长度处罚漏检，避免漏掉难页反而提高评分。8 页待复核单独列出。

这些 val/test 页已在此前实验中使用过；重新复核标签**不会产生新的盲测集**。以后调参只看 val，test 作冻结回归报告，不能声称独立最终验收。核心 test 只有 14 页、两个来源组，不能据此宣称 99% 稳定性。

## 使用与复现

以下命令从项目根目录执行，使用当前 Python 环境（本次 numpy 2.5.5、OpenCV 5.0.0、Pillow 13.0.0）。重新计分无需原图盘或 GPU，输出文件必须不存在。

```bash
var/venvs/yolo-ocr/bin/python tools/eval/eval_frame_geometry.py \
  --predictions docs/research/evidence/2026-11-27-frame-full/geometry/evaluation.json \
  --output var/frame-geometry-eval/yolo60-rescore.json

var/venvs/yolo-ocr/bin/python -m unittest \
  tools.tests.test_frame_geometry_audit tools.tests.test_frame_geometry_eval \
  tools.tests.test_frame_pilot tools.tests.test_frame_full
```

新模型用 `--weights` 进行只读原图推理；原图位置从 `datasets/kangxi-gold/manifest.json` 的 `images_dir` 解析，逐图校验 SHA256。需本地权重及 Ultralytics／PyTorch 环境，推理为 `imgsz=960, conf=0.1, max_det=5, nms=False, rect=True`，取最高置信度实例的四点。

```bash
var/venvs/yolo-ocr/bin/python tools/eval/eval_frame_geometry.py \
  --weights var/models/frame-full/body-frame-full-v1.pt \
  --device mps --imgsz 960 \
  --output var/frame-geometry-eval/local-model.json
```

也可传入保存的预测 JSON：含绑定本集或原 `frame-full-v1/annotations.json` SHA256 的 `annotations_sha256`，以及 `pages=[{"page":480,"pred_quad":[...]}]`。应记录模型哈希与推理配置；坐标必须为原图 TL/TR/BR/BL。缺页按漏检计，重复页报错；若提供 `split` 或 `image_sha256`，必须与源清单相同。跨模型／混合流程对比必须使用同一输入和坐标口径。

评测入口校验原划分、来源身份、禁止训练标志、审计与决定哈希、坐标与复核证据的一致性、最终分隔线检查，以及全部 32 张证据图哈希。哈希保障版本可追溯，不能证明标注本身无误。

重建规则提案时必须使用新目录，并重新进行视觉接受决定；禁止直接覆盖冻结 v1：

```bash
# 仅原训练页上的算法开发检查，不能把这些页加入评测。
var/venvs/yolo-ocr/bin/python tools/dataset/audit_frame_geometry.py \
  --scope challenge --output var/frame-geometry-audit/rebuild-dev

# 冻结算法后才执行留出页；输出仍只是待复核提案。
var/venvs/yolo-ocr/bin/python tools/dataset/audit_frame_geometry.py \
  --scope holdout --output var/frame-geometry-audit/rebuild-holdout

var/venvs/yolo-ocr/bin/python tools/dataset/assist_frame_geometry.py \
  --audit var/frame-geometry-audit/rebuild-holdout/audit.json \
  --pages 480,481,482,483,497,499,622,623,625,628,630,632,634,846,851,852,853,856,857,859,1244,1251 \
  --output var/frame-geometry-audit/rebuild-assisted
```

`finalize_frame_geometry.py` 接受 `--primary`、`--assisted`、`--decisions`、`--output`。必须先检查新提案证据，记录与新审计哈希匹配的显式决定；生成包后再查看分隔线条带并记录 `spine-review.json`。不可把旧视觉决定自动签给新结果。

## 后续使用约束

1. 这 72 页的图像及原来源组继续留出；本集坐标禁止用于训练、蒸馏、伪标签回流或自动增量训练。
2. 本次算法用原训练集的 12 页开发：312、363、383、557、558、578、699、715、764、955、1042、1137；之后冻结独立定位器。后续修改规则须先在训练开发页验证，保持本包版本不变。
3. 阈值稳定不能证明选中了正确的线。第 497 页独立规则误选鱼尾外边，由视觉否决；条件复测结果只列为挑战参考。
4. 未来若把本次相同像素拟合器接入模型后处理，不能用由它生成的标签宣称独立精度提升；需另建独立人工抽查或另一种独立测量参考。
5. 优先把少量人工投入 8 页待复核及左右鱼尾核心页的分层抽样，而非重新逐页框全部数据。新校对页可补充新的来源组，但进入训练前要排除保留评测组；真正的新盲测组应在下次模型开发前锁定。

算法、失败案例及后续实验建议见[复核技术报告](../../../docs/research/2026-11-27-正文版框几何评测集复核.md)。
