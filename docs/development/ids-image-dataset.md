# 单字图像到 IDS 数据集

首阶段先冻结 IDS 参考标签，不把图像—IDS 模型训练结果回写为真值。当前导出保留 CHISE/cjkvi 合并反查索引与项目人工 PUA 表的原始描述、来源、同一描述关联的全部码位、字体覆盖位及源文件 SHA-256。

在仓库根目录运行：

```bash
python3 tools/dataset/build_ids_reference_dataset.py
```

结果写入被忽略、可重建的 `var/datasets/ids-reference/`：`references.jsonl` 按码位列出所有 IDS 候选，`manifest.json` 冻结源文件哈希、标签政策和统计。`supported_tree` 是首轮检索训练的可用目标；含扩展 IDC、残缺表达式、并列部件串仍保存在清单中供审计，不参与首轮结构训练。12 个经典 IDC 按原顺序解析为树，不规范化不同来源的原字符串。

`chise-fallback.json` 不作为独立参考来源，因为它为缺字渲染选出每个码位的一条递归拆解，无法代表完整多参考标签。Unicopedia Sinica 原始地区来源表目前不在这份导出中；接入前需保留地区标签并确认本地版本和授权。项目 PUA 标签与 Unicode 反查分别标注，不能据此推断其它私用区字形的结构。

从已有的 45 页开发导出生成真实扫描弱配对：

```bash
python3 tools/dataset/build_ids_scan_pairs.py
```

输出写入 `var/datasets/ids-scan-pairs/`。`pairs.jsonl` 引用单码位裁片、所有语法可用 IDS 参考及页/原图哈希；`unmatched.jsonl` 保留多码位格、无 IDS 参考和只有不支持表达式的条目。每条都标为未人工核验，沿用 `kangxi-wuyingdian-development` 页组，不能作为测试集。重复运行会按当前 OCR/IDS manifest 重建索引和裁片。

验证：`python3 -m unittest tools.tests.test_ids_reference_dataset`。

首轮检索实验使用 DenseNet121 ImageNet 视觉初始化、两层 IDS Transformer，并在参考 IDS 树上先做一轮无监督掩码预训练，再进行多正样本图文对比训练。训练不读入页留出集和码位留出集的扫描图；IDS 序列库用于候选检索与文本侧无监督预训练。指标只反映与当前弱标签的一致性，不能解释为人工确认的字形准确率。

126 服务器启动脚本：`tools/train/run_ids_retrieval_126.sh`。实验目录固定在服务器 `/home/tantra/workspace/ids-image-to-ids/`，独立于既有 YOLO 项目；脚本要求双卡可见、用独立锁防止重复启动，并在 run 目录已存在时退出。首轮评估同时报告：页留出上的全库 Top-K、码位留出上的全库 Top-K，以及码位留出上仅含训练已见构件的候选池 Top-K。
