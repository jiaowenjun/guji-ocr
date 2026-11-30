# plane F IDS 首轮生成训练执行记录

执行日期：2026-11-28。落实[基座评估](2026-11-28-planeF-IDS模型基座适配评估.md)的第一轮对照，目标为小字字体图 → IDS 生成。原扫描检索模型保持为历史实验。

**2026-11-30 核验更新：两个实验及最终测试、plane F 全量预测均已正常完成。** 最终选定 DenseNet121 第 21 轮，测试 Top-1 80.26%、Top-5 87.91%，42,519 个 plane F 字形均有 5 个候选。详见[最终结果核验](2026-11-30-planeF-IDS训练结果核验.md)。下文保留启动及接续过程中的历史快照，不代表当前状态；最初实测见[证据快照](evidence/2026-11-28-planef-generation-first-runs.json)。

| GPU | 骨干 | 运行名 |
| --- | --- | --- |
| 0 | ResNet34，ImageNet1K V1 | `planef-resnet34-20261128-v1` |
| 1 | DenseNet121，ImageNet1K V1 | `planef-densenet121-20261128-v1` |

服务器实验根目录为 `/home/tantra/workspace/ids-font-generation/`；每个运行分别保存到 `runs/<运行名>/`，日志在 `logs/<运行名>.log`。复用已有 `/home/tantra/workspace/guji-frame-training/.venv/bin/python`，未改动该环境依赖。

**实现与共同配置。**

- 训练／审计／评估／预测入口：[ids_generation.py](../../tools/train/ids_generation.py)；单卡启动器：[run_ids_generation_126.sh](../../tools/train/run_ids_generation_126.sh)；专项测试：[test_ids_generation.py](../../tools/tests/test_ids_generation.py)。
- 从完整骨干提取 stride 8／16／32 特征，通过共同的投影和自顶向下融合，将深层语义传入 stride 8／16 两级，最终给 decoder 320 个空间 token。两级均有二维位置及尺度编码，不进行全局池化。
- decoder 为 4 层、4 头、256 维，词表 9,859 个 token（9,843 叶构件、12 IDC、4 控制符），最长输出 32 token，包含 EOS。不同骨干使用相同的 decoder 初始权重；投影层因输入通道数不同而单独初始化。
- 每卡 batch 64，独立训练上限 30 epochs；FP32、AdamW、视觉学习率 2e-5、decoder 2e-4、权重衰减 0.01、梯度裁剪 1.0，一轮 warmup 后 cosine 降至初始学习率的 10%。连续 5 次验证无改善则停止。
- 种子 20261128。相同整字顺序、每字每轮随机选一个有效参考，并按每字平均 token loss 等权求损失。增强为白底上的 ±3 像素平移、0.95–1.05 缩放和双线性重采样，不添加扫描纸张噪声。
- 每轮在完整 validation 上执行 beam 5 和无语法约束 greedy。只按已见构件子集的 Top-1 选 checkpoint，同分时选 token 编辑距离更小者。保存 `best.pt`、`last.pt`、`validation-best.jsonl`、`best-metrics.json`、逐轮 `metrics.jsonl` 和 `status.json`。
- beam 用树元数与剩余长度约束合法输出，禁止 PAD／BOS／UNK 作为树节点；EOS 仅允许树完整时输出。原始 greedy 另外计语法有效率，避免语法约束掩盖模型本身的结构错误。排序分数不作为校准准确率。

**数据与验证边界。**

直接使用 `ids-font-planef-v1`：78,346 个训练字形、4,364 个验证字形；其中 4,164 个验证字形至少有一条全部叶构件在训练中出现的参考。训练器不加载 test 标签或 plane F 目标作为监督，也不重做划分。完整测试集仅在显式 `evaluate --split test` 时使用。

服务器同步后核对了所有 87,117 张监督字图的文件哈希、尺寸、灰度模式、非空墨迹，以及三分割之间的整字兼容别名、组、完整 IDS 和精确栅格身份。此处 test 参与的是只读数据隔离审计，没有参与模型选择或准确率评测。训练启动另校验 manifest、训练／验证表及词表哈希，并重新验证词表只由 train 标签构成。

指标同时给出完整验证集、已见／未知构件层、字体平面、IDC、树深、叶数、多参考和稀有叶分组。完整 IDS 命中允许任一有效参考；报告 Top-1／5、token／运算符／叶编辑距离，以及单位增删改的有序树编辑距离。树距离除以两棵树的节点数之和，无有效输出记 1；IDC／深度／叶数／频次分组使用第一条有效参考，分组本身不是额外真值。

**启动前实际检查。**

| 检查 | ResNet34 | DenseNet121 |
| --- | ---: | ---: |
| 32 个训练字形过拟合，完整 IDS Top-1 | 100% | 100% |
| 保存后重新加载 checkpoint 的 Top-1 | 100% | 100% |
| 最长 32 token、batch 64、含 AdamW 状态的峰值已分配显存 | 1,554 MiB | 3,682 MiB |

32 字实验使用较高学习率，仅检查优化、因果解码、语法搜索和存取一致性，不能当作泛化准确率。显存测试是随机输入和最长 decoder 序列的单步压力检查，不是吞吐基准。两项均完成后才启动正式实验，正式实验从 ImageNet 权重重新开始，没有继承这 32 字的过拟合参数。

13 项专项测试通过，覆盖两个骨干的空间尺寸与反向传播、decoder 因果性、批量 beam 的不同树长和样本隔离、非法 token／过早 EOS／长度上限、多参考及未知叶计分、有序树编辑距离、逐字等权损失、数据哈希、跨 split 泄漏及词表来源。

**首轮留出结果。** 两组均已完成第一轮训练、完整验证及 `best.pt`／`last.pt` 保存，并进入后续训练。以下仅为第一轮结果，模型尚未收敛，不能据此决定最终骨干；它们也不是 plane F 准确率。

| 骨干 | 全验证集 Top-1（4,364 字） | 全验证集 Top-5 | 已见构件子集 Top-1（4,164 字） | 无约束 greedy 语法有效率 |
| --- | ---: | ---: | ---: | ---: |
| ResNet34 | 8.25% | 15.42% | 8.65% | 73.46% |
| DenseNet121 | 5.91% | 10.47% | 6.20% | 67.46% |

受约束 beam 的首选输出语法有效率均为 100%，这是解码约束的结果，不等于结构识别正确。ResNet34 首轮预测文件已另核对含 4,364 个唯一验证样本；例如 `⿰亻气`、`⿺元王` 可正确生成，也出现将 `⿰亻夙` 预测成 `⿰亻風` 的局部构件混淆。后续仍按完整验证规则选最佳检查点。

**运行与后续使用。**

新运行可在 126 执行以下命令，第三个参数必须是未使用过的运行名。启动器检查显卡占用、取得每卡锁，并快照脚本和命令；不会覆盖已有实验。

```bash
bash /home/tantra/workspace/ids-font-generation/scripts/run_ids_generation_126.sh \
  0 resnet34 YOUR_NEW_RUN_NAME --epochs 30 --batch-size 64 --eval-batch-size 32 --workers 4
```

训练完成后，使用同版本数据和选择好的 `best.pt` 做显式评估或 plane F 预测，例如：

```bash
/home/tantra/workspace/guji-frame-training/.venv/bin/python \
  /home/tantra/workspace/ids-font-generation/scripts/ids_generation.py evaluate \
  --data /home/tantra/workspace/ids-font-generation/data/ids-font-planef-v1 \
  --checkpoint /home/tantra/workspace/ids-font-generation/runs/SELECTED_RUN/best.pt \
  --split planef --output /home/tantra/workspace/ids-font-generation/runs/NEW_PREDICTION_OUTPUT
```

`evaluate` 的默认 split 是 validation；test 必须显式指定。`--split planef` 只输出候选 JSONL、图像／字体版本及 `proposed_unverified` 状态，不回写 PUA 映射，不生成伪标签，也不报告 plane F 准确率。输出目录必须全新。

中断后的训练可使用同一运行目录的 `last.pt` 通过 `train --resume` 恢复模型、AdamW、scheduler、随机数状态、epoch 与最佳指标；必须保持原数据身份及关键训练参数。恢复时仍需确保显卡空闲，并持有同一个 `gpu-N.lock`，不要用拒绝重复运行名的首启脚本重复启动。

**22:22（北京时间）接续进展。** ResNet34 已进入第 15 轮，最佳为第 14 轮；DenseNet121 正在验证第 10 轮，当前最佳为第 9 轮。完整验证集 Top-1 分别为 76.37%／77.06%。这是进行中的快照，不是最后结果。完整状态见[接续证据](evidence/2026-11-28-planef-generation-progress.json)。

已启动一次性的后续流水线，无需重新发起训练：

1. 服务器运行 [finish_ids_generation_126.py](../../tools/train/finish_ids_generation_126.py)，等待两组训练均以 0 退出并确认 `completed`；在 `runs/comparison-20261128-v1/selection.json` 先固定验证集选模结果，再取得两张 GPU 的锁，分别执行一次最终 test。不能根据 test 改选模型。
2. 用选定检查点对 42,519 个 plane F 目标预测，核对完整样本清单、码位、字形／字体哈希及检查点哈希。结果写到 `runs/comparison-20261128-v1/planef/`，汇总为 `summary.json`。若训练或评估失败，写 `status.json` 并停止，不发布残缺结果。
3. 本机运行 [sync_ids_generation_126.py](../../tools/eval/sync_ids_generation_126.py)，等待服务器汇总完成，拉取两组验证／测试记录、plane F 预测及选定的 `best.pt`，再调用[预览导出器](../../tools/eval/export_ids_generation_preview.py)。本地目录为 `var/experiments/ids-font-planef-v1/final-comparison-20261128-v1/`，状态写入其 `status.json`；成功后写 `docs/research/evidence/2026-11-28-planef-generation-final.json`。两个等待任务最长为 6 小时，状态失败或超时都保留原因；本机同步需要电脑保持运行且能连接 126。

新的[字体预测页](http://127.0.0.1:5174/planef-preview.html)已经可用。当前版本 `validation-20261128-v1` 展示 ResNet34 第 12 轮、DenseNet121 第 9 轮各 4,364 个验证字形，页面明确标记“训练快照”。支持切换模型、按字符／码位／候选 IDS 搜索、筛选命中／未命中／未知构件、低生成分数排序和分页；源图来自本轮冻结字体数据，IDS 拼合图仅作结构示意。页面显示快照指标，可能落后于服务器当前最佳结果。

导出器按 manifest、字图哈希和逐样本命中重新核对记录，再分成 256 条一片的 JSON；页面每页展示 12 字，仅加载所需分片。所有文件写入独立版本目录，完成后才原子替换入口 manifest，失败保留上一版页面。最终同步完成后刷新同一网址，即可查看测试集及 plane F 全量候选。派生字图／预测数据位于 Git 忽略的 `apps/ids-font-tools/web/public/planef-preview-data/`，不修改字体和 PUA 映射。

新增 5 项交付测试已通过，包括“先选模再测试”的模拟全流程、预测清单完整性、指标与图像哈希一致性、发布失败保留旧 manifest，以及无标签结果不计算准确率。TypeScript 检查、Vite 构建通过；浏览器已核对原图／结构图显示、码位搜索、模型切换、未命中筛选和分页，无页面控制台错误。真实最终 test 和 plane F 推理在本快照时仍排队等待训练结束，模拟测试不代表这些任务已经完成。
