# 内容框人工复核记录

通过校对应用的“内容框复核”入口或 `/frame-review` 操作，使用说明见[四角人工复核](../../../docs/development/frame-corner-review.md)。

首次保存某页后生成 `pages/NNNN.json`，记录四角、鱼尾侧、逐角确认、复核人、备注、原图与源评测集 SHA256、原划分及完整修订历史。状态为 `draft / confirmed / deferred`；只有复核人填写且四角均已确认的 `confirmed` 记录才表示完成一次人工复核。

这些记录是 [frame-geometry-eval-v1](../frame-geometry-eval-v1/README.md) 的独立人工修订层。保存不会覆盖冻结银标、不改变原 train/val/test 分组。全部页面仍禁止用于训练。生成新的人工确认评测版本时须另行验证原图身份、源标注哈希、最新修订及确认状态；不自动视作经过多人一致性校准的金标。

该目录初始化时没有已确认页。工具与界面测试使用临时目录，不向此处写入测试确认。
