# 正文粗框全量训练数据 v1

本版依据用户冻结的 **982 页已完成初校页面**构建。按后续要求移除 **115 页空白页、封面页**，实际导出 **867 页**：训练 795、验证 38、测试 34。移除范围包括有版框、有栏线但没有正文的空白页；有正文的稀疏页、部首页及目录页仍保留。全部页号均在 `source-manifest.json` 的明确允许清单内，没有扫描整个原图目录。

## 标签口径与质量

- 仅定位粗外框内缘，并沿正文与鱼尾栏之间的分隔线排除**整条鱼尾栏**。不识别 OCR 字符、细内框、列或字格。
- 四点顺序固定为 TL、TR、BR、BL，保存原图像素坐标。正文内部的空白区域仍属于版框。
- 训练集：155 页经 Codex 视觉复核；640 页是通过质量门槛的机器候选标签。
- 验证集 38 页、测试集 34 页均经 Codex 逐页查看原图叠加框与放大的角点；630、699、857、859 页经过局部像素测量修正，其中 699 页属于训练集。
- **所有标签均尚未经独立人工复核，不应称为正式人工金标。** `.gj` 的初校状态只用于确定可使用页面，不意味着已经具有人工几何标注。
- 未训练封面或空白页拒识能力；这两类页面没有作为负样本进入任何划分。

## 冻结文件

| 文件 | 内容 |
| --- | --- |
| `source-manifest.json` | 982 页授权源清单、原图尺寸与 SHA256、初校状态快照 |
| `review-decisions.json` | 逐页保留/剔除决定、视觉复核状态、四角修正与来源 |
| `annotations.json` | 867 页最终实验标签及 115 页剔除清单、划分与标签质量 |

验证集来自页组 480–499、620–639；测试集来自 840–859、1240–1259。先按 20 页连续来源组划分，再过滤草稿、空白及封面，因此实际页数少于区间长度。相同来源组和相同图像哈希不得跨划分。新验证/测试页不与先前 37 页试验重叠；先前试验页中满足本次范围的正文页可进入训练。所有划分都来自同一套扫描图，不能据此推断跨版本、跨扫描设备表现。

## 构建与复现

```bash
var/venvs/yolo-ocr/bin/python tools/dataset/build_frame_dataset.py
var/venvs/yolo-ocr/bin/python tools/dataset/export_frame_dataset.py
var/venvs/yolo-ocr/bin/python -m unittest tools.tests.test_frame_pilot tools.tests.test_frame_full
```

候选生成使用冻结允许清单和图像哈希；像素线拟合不调用生产网格识别，也不读取 OCR 预测。`review-decisions.json` 是已保存的逐页视觉复核与筛选记录，不能由候选生成器自动覆盖。导出器校验候选与复核记录的哈希依赖，拒绝未复核的异常候选进入训练、未复核页面进入验证/测试，并拒绝覆盖已有 `images/labels` 目录。重新导出须指定新的 `--output` 目录；仅导出不会重新做视觉复核。

派生数据位于 `var/datasets/kangxi-frame-full-v1/`：图像、YOLO pose 标签、`data.json`、完整标签副本和 `build.json`。图像不加入 Git。复核缩略图由 `tools/dataset/review_frame_dataset.py` 按明确页号生成，保存在 `var/frame-full-v1/review/`。

## 服务器训练与推理

本版已在 126 完成双卡 60 轮训练，用时约 74 分钟。最终权重为 `var/models/frame-full/body-frame-full-v1.pt`（约 5.97 MB），模型卡位于同目录 `model-card.json`。34 页测试平均角点误差 9.75 px、Pass@8 为 1/34，**尚未达到替换规则识别的精度**。完整结果、标签限制和本机验证见 [全量训练报告](../../../docs/research/2026-11-27-正文粗框全量数据与126训练.md)。

126 的独立工作目录为 `/home/tantra/workspace/guji-frame-training`，派生数据放在 `var/kangxi-frame-full-v1/`。上传数据后核对全部 867 张图像的 SHA256、标签文件数和标注文件哈希，再运行 `tools/train/run_frame_full_126.sh` 对应的服务器脚本。

训练器为 `tools/train/train_frame.py`：YOLO26n-pose 官方预训练权重、4 个角点、解冻骨干、960 输入、Smooth L1 角点损失、轻微旋转/平移/缩放。双卡子进程通过 `on_train_start` 安装同一损失函数，日志中的两个 `FRAME_WORKER_LOSS` 记录用于确认安装成功。

**推理必须显式设置 `nms=False`**，与本次训练验证使用的 YOLO26 端到端分支一致。Ultralytics 8.4.215 默认分支在小样本诊断中出现显著偏差。配置不同的预测结果不能混合比较。

```python
from ultralytics import YOLO
model = YOLO("body-frame-full-v1.pt")
result = model.predict("page.jpg", imgsz=960, device="cpu",
                       nms=False, conf=0.1, max_det=5, verbose=False)[0]
if len(result.boxes):
    i = int(result.boxes.conf.argmax())
    quad = result.keypoints.xy[i].cpu().numpy()  # TL, TR, BR, BL，原图坐标
```

检查四角凸性、顺序、范围后再使用。置信度不代表像素精度。这个实验不会改动应用当前规则识别流程。

已有单图命令也支持同一分支设置，并导出原图坐标 JSON 与叠加图：

```bash
var/venvs/yolo-ocr/bin/python tools/train/frame_pilot.py predict \
  --weights var/models/frame-full/body-frame-full-v1.pt \
  --image var/datasets/kangxi-frame-full-v1/images/test/0840.jpg \
  --imgsz 960 --device mps --end2end --out var/frame-full-v1/predictions
```
