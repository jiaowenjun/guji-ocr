# 正文粗框小型几何标注集 v1

日期：2026-11-27。任务仅为**粗外框内缘定位并排除整条鱼尾栏**，不含字符 OCR、细内框、列或字格识别。

本目录是小型金标建设的首版参考集：37 页已由 Codex 对原图做两轮视觉复核，**尚未经独立人工终审，不能称为正式人工金标**。文字初校完成不代表几何标注已人工确认。

## 目标与坐标

- 真值：[annotations.json](annotations.json)。坐标使用原图像素，原点左上，x 向右、y 向下。
- `body_quad` 固定顺序 `TL, TR, BR, BL`；通常三边是粗外框的内缘，鱼尾侧的一边是正文与鱼尾栏的分界，取正文侧边缘。
- `boundary_policy=coarse_inner_minus_spine_v1`。鱼尾黑块、栏内文字以及栏内空白均排除；正文内没有字的地方仍保留。
- 左／右鱼尾侧来自原图观察，不依据页码奇偶。`spine_boundary` 与对应四角一致；`edge_source` 与四边顺序一致。
- `point_status=visible` 表示可见交点；`inferred` 表示有可见线条支持的延长交点。导出 YOLO 格式时分别使用 visibility 2／1，二者都参与定位监督。
- @390 为装饰页，没有本任务的普通正文框，`body_quad=null`。它是明确不适用的负例，不把未知边界冒充负例。

## 数据划分

| 集合 | 数量 | 页号 |
| --- | ---: | --- |
| 训练 | 25（24 正例、1 负例） | 312、373、383、390、419、427、443、445、567、578、673、674、715、716、725、726、807、808、1005、1006、1011、1137、1138、1170、1211 |
| 验证 | 6 | 900—905 |
| 测试 | 6 | 502、503、1040—1043 |

先按连续 20 页的来源组划分，再导出图像和标签。相同来源组、相同图像 SHA-256、相同页号不跨集合。先前用于规则回归或视觉方案分析的页面只放训练集。测试页可用于制作真值和检查标注，但不用于模型选型或训练参数选择。

这只是同一扫描来源的页段留出，并不等价于不同版本、扫描设备或藏本的外部测试。验证集只有 1 个页组、测试集只有 2 个页组；不存在独立的负例测试集。还需扩展真实遮挡、破损、截断、装饰页等样本。

按本次 manifest 快照，35 页文字状态为 `first`，@808、@902 为 `draft`。这两页只使用原图与独立几何标签，不使用其文字草稿作为监督；本任务无须等待文字校对。逐页快照保存在 [source-status.json](../../../docs/research/evidence/2026-11-27-frame-pilot/source-status.json)。

## 标注来源与复核

标注辅助脚本使用原图灰度投影与局部线边缘给出建议，再逐页核对四角放大图和鱼尾分界中段，修正后复查全部页面。没有把当前生产 `detect_grid()` 的输出当真值。每页保留 `initial_quad`、`review_adjustment_px`、`review_note`、原图哈希、复核状态与属性。

`annotation_source` 记录最初辅助线来源；实际复核状态以 `review_status=agent_visual_reviewed` 和 `human_review_status=pending` 为准。两轮由同一代理完成，不是两位独立标注者复核。`annotation_uncertainty_px=4` 是暂定工作容差，尚未经人工重复标注测量。

@1137 的分界略弯：上下端点之间用直线表示，中段与真实线条可差约 6 px；`curved_separator` 属性保留这一局限。@1138 曾出现辅助线取错斜率，经放大原图纠正。后续人工终审应优先检查这些页以及弱框、稀疏、交点推定页。

## 复现

在仓库根目录执行，原图目录由 `datasets/kangxi-gold/manifest.json` 的 `images_dir` 解析：

```sh
var/venvs/yolo-ocr/bin/python tools/train/frame_pilot.py build
var/venvs/yolo-ocr/bin/python -m unittest tools.tests.test_frame_pilot -v
```

导出位置为 `var/datasets/kangxi-frame-pilot-v1/`：`images`、`labels`、`data.yaml`、`build.json` 以及可打开的 `review/index.html`。数据配置采用 JSON 语法（YAML 子集）。原图复制到派生目录，标签真值不被训练或预测覆盖。

训练命令、实际模型结果、推理入口见[本机最小训练报告](../../../docs/research/2026-11-27-正文粗框本机最小训练验证.md)。辅助标注的过程证据见[说明](../../../docs/research/evidence/2026-11-27-frame-pilot/README.md)。

人工复核后应保存新标注版本与修改记录，并重建派生数据；不要用模型预测覆盖本版真值后继续沿用旧测试指标。
