# 正文版框识别接口与可切换识别流程

实现日期：2026-11-27。正文版框定位现在可选择原规则、YOLO26n-pose，或 YOLO 失败后回退规则。两条路径继续调用既有大小列、字格、大字保护行、居中小字、空格、带圈大字检测，没有增加字符 OCR。全量一致性结果见 [867 页串联对比报告](../research/2026-11-27-正文版框模型接入与全量一致性对比.md)。

## 页面中使用

校对界面的原图栏新增“版框定位”选择框：

- **规则**：默认选项，保留原有识别行为。
- **YOLO（实验）**：只由模型定位正文框；模型失败会显示错误，不暗中使用规则。
- **YOLO → 规则兜底（实验）**：模型无输出、四边形无效、依赖/权重/设备不可用时尝试规则；发生兜底时显示“本页已使用规则兜底”。

切换时取消旧请求并隔离结果；“重新识别”可重新请求后端。切换定位方式不会修改 `.gj`。原有圈注/缺空格补录和“格式化”仍会使用当前选中识别结果，因此 YOLO 标为实验选项，默认保留规则。

兜底只处理**版框检测失败**，不是像素准确率判定。当前权重的高置信度仍可能伴随边缘偏差；有效但不精确的四边形不会自动触发规则。后续列/圈检测失败会正常报错，本轮不把它伪装成“没有空格/圈”。

## HTTP 与命令行

两个只读接口共用 `frame` 策略参数，页码必须在当前 manifest 中，不接受任意图像路径、权重路径或 Python 代码。它们由 Vite 开发服务提供，静态站点构建不会自带推理服务。

### 仅定位正文框

```http
POST /dataset/body-frame
Content-Type: application/json

{"page":578,"frame":"yolo"}
```

返回 `ok,width,height,frame`。`frame` 包含：

| 字段 | 含义 |
| --- | --- |
| `quad` | 原图像素坐标，四点 TL、TR、BR、BL |
| `point_order` | 固定四角顺序 |
| `provider` | 实际使用的识别器，如 `rules`、`yolo` |
| `boundary_policy` | 定位边界口径，不能忽略模型和旧规则的差别 |
| `confidence` | YOLO 检出分数；规则为 `null`；不是像素准确率 |
| `requested` | 规范化后的请求策略 |
| `diagnostics` | 权重 SHA256、推理配置，或规则线证据；兜底时含逐次尝试与失败原因 |

该接口不计算字格、空格或圈注。

### 完整原页面识别

```http
POST /dataset/scan-grid
Content-Type: application/json

{"page":578,"rings":true,"frame":"yolo-rules"}
```

保留原来的 `bands,blank_cells,large_rows,centered_rows,rings`，并在显式指定 `frame` 时附加上述版框信息。旧请求 `{"page":578,"rings":true}` 继续使用规则，响应字段与原接口兼容。

`bands` 为从右到左的 8 个矩形。每列等分为 2 小列、24 小行；`large_rows` 表示大字占位保护行，不是已经读出的字符，也不能直接按行数除以二当作字头数。圈内有限标签沿用已有模板分类，无新增 OCR。

复杂策略可以使用对象：

```json
{
  "page":578,
  "rings":true,
  "frame":{
    "type":"fallback",
    "providers":[
      {"type":"yolo","device":"mps","imgsz":960,"min_confidence":0.1},
      {"type":"rules"}
    ]
  }
}
```

`yolo-rules` 是相同次序的简写，YOLO 默认 `device=cpu,imgsz=960,min_confidence=0.1`。设备支持 `cpu,mps,0,1`。允许 2–4 个有序子策略及最多 4 层嵌套。未知策略、参数拼写错误等配置问题直接报错，不被兜底隐藏。

```bash
# 仅版框
var/venvs/yolo-ocr/bin/python tools/dataset/scan_grid.py --frame-only <<'JSON'
{"page":578,"frame":{"type":"yolo","device":"mps"}}
JSON

# 完整流程
var/venvs/yolo-ocr/bin/python tools/dataset/scan_grid.py <<'JSON'
{"page":578,"rings":true,"frame":"yolo-rules"}
JSON
```

## Python 扩展接口

核心代码为 [`body_frame.py`](../../tools/dataset/body_frame.py)。

```python
from body_frame import FrameContext, BodyFrame, FrameUnavailable
from body_frame import detect_frame, register_provider

# gray 是原图灰度数组；image_path 是同一原图路径，YOLO 保留原始 RGB 输入。
result = detect_frame(FrameContext(gray, image_path), "yolo-rules")
quad = result.quad
```

自定义识别器或混合策略通过 `register_provider(name, detect, fingerprint=..., normalize=...)` 注册。三项职责分别是：

1. `detect(context, normalized_spec) -> BodyFrame`：返回原图四角；预期的不可用情况抛 `FrameUnavailable`，才可参与兜底。
2. `normalize(options) -> dict`：校验和补齐选项；不合法配置抛普通 `ValueError`。
3. `fingerprint(spec)`：返回可 JSON 序列化的版本/模型身份；代码或权重变化必须改变该值，以免复用旧缓存。

可在宿主 Python 进程中替换同名实现，无需改动字格、判空和圈注消费方。自定义混合实现可以在 `detect` 中调用 `detect_frame(context, "yolo")` 和 `detect_frame(context, "rules")`，执行自己的边界细化或质量仲裁，然后返回同一 `BodyFrame`。本轮没有实现坐标平均、模型融合或“像素质量达标”的自动仲裁，不能把普通错误兜底称为这些能力。新增注册逻辑需由可信服务入口导入，网页请求不能注册可执行代码。

## 如何衔接现有网格

```mermaid
flowchart LR
    A[原始扫描图] --> B[版框策略接口]
    B --> R[原规则适配器]
    B --> Y[YOLO 四角定位]
    R --> L[保留原列网格解]
    Y --> Q[四角有效性检查]
    Q --> V[框内列谷值拟合]
    L --> D[8 大列的纵向墨迹拟合]
    V --> D
    D --> E[16 小列 × 24 行字格]
    D --> F[大字与居中小字保护行]
    F --> G[空格检测]
    D --> H[圈注几何与已有标签模板]
```

旧规则的候选框选择与列拟合互相参与仲裁，不能机械拆开后再次拟合。因此规则适配器保留其已有 `legacy_grid`，后续直接复用；它只在 Python 内部存在，不作为公开响应字段。规则的 `boundary_policy=legacy_body_grid_bounds`，并不宣称它已经输出严格的粗外框内缘金标。

YOLO 的 `boundary_policy=coarse_inner_minus_spine_v1`。其四角只用于选择正文范围；不会再次调用规则的整页版框搜索。适配层复用现有 `_fit_for_block` 谷值算法，在模型框内拟合 16 小列，抵消旧算法针对框线做的 6 px 内缩，避免对已定位的内缘再缩一次。拟合若漏掉超过半小列的边缘，则保留覆盖整个模型框的 16 等分；符合范围的内列界可吸附谷值。

模型的左右边在上下角点间取平均横坐标，上、下边则分别插值到各大列中心。随后仍执行原有 `fit_vertical`，拟合每列顶部和 24 行行距，再执行保护行、判空、圈注。**最终仍是局部矩形字格，不是四边形逐格透视映射**。明显侧边倾斜、弯曲框线以及模型误差仍会传播至后续结果。

## 权重、运行时与热替换

默认权重：`var/models/frame-full/body-frame-full-v1.pt`。可在服务启动环境设置 `GUJI_FRAME_WEIGHTS` 指向另一个可信本地权重。缺少文件时明确报错，不自动下载。必须保持 YOLO26 四角任务与 TL/TR/BR/BL 顺序，推理固定 `nms=False,rect=True`。

HTTP 默认规则请求仍使用原 `python3`。神经模型请求优先使用本项目 `var/venvs/yolo-ocr/bin/python`；可通过 `GUJI_SCAN_PYTHON` 配置统一运行时。YOLO 依赖按需导入，规则模式不要求安装 PyTorch。

后端缓存身份包含图像哈希、检测源码、NumPy/Pillow、规范化策略及 YOLO 权重内容 SHA256、Torch/Ultralytics 版本。不同策略分别落盘，不互相覆盖。权重文件可在相同路径**原子替换**，下次请求重新核对内容并失效缓存；长驻 Python 调用还以权重内容和设备作为模型实例缓存键。发生兜底的结果不持久缓存，避免把临时设备故障固定下来。

前端规则模式仍保留会话缓存；重新进入神经模型模式会请求后端，让后端核对当前权重。“重新识别”会清除当前前端缓存，但若后端图像、代码、配置和权重都未变，仍可命中其有效缓存。切换配置立即生效；已经显示的页面不会因为磁盘文件替换而自动轮询刷新。

当前 HTTP 采用每次请求启动 Python 子进程的方式。模型未缓存时还包括进程启动、库导入和模型加载，耗时数秒；不能把长驻模型的约 46 ms 推理延迟作为 HTTP 延迟。后续如需降低首次页面等待，可单独改为长驻推理服务，不改变本接口的数据结构。

## 对比测试与复现

[`compare_frame_pipeline.py`](../../tools/eval/compare_frame_pipeline.py) 只使用冻结的 982 页初校范围，剔除 115 页空白/封面，比较其余 867 页。标注文件用于固定页号、图像身份和 train/val/test 划分，不把 `body_quad` 或 `.gj` 内容输入检测。

```bash
var/venvs/yolo-ocr/bin/python tools/eval/compare_frame_pipeline.py \
  --annotations datasets/kangxi-gold/frame-full-v1/annotations.json \
  --data var/datasets/kangxi-frame-full-v1 \
  --out var/frame-integration/comparison-new \
  --device mps --workers 4

python3 -m unittest discover -s tools/tests -p 'test_scan*.py'
python3 -m unittest tools.tests.test_body_frame
```

输出保存到全新目录，拒绝覆盖既有实验。包括 `rules/`、`yolo/`、`frames/`、逐页 `pages/` 差异及 `summary.json`。可用 `--baseline` 对照改造前保存的规则结果。比较覆盖字格坐标与 IoU、空格集合、大字/居中保护行、圈注几何配对及标签一致性；失败页明确记录，不作为空集合计入成功页指标。
