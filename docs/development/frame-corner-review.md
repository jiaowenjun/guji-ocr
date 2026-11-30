# 内容框四角人工复核

入口：校对应用工具栏的 **内容框复核**，或开发服务的 [`/frame-review`](http://localhost:5173/frame-review)。可用 `?page=483` 直接打开一页。默认范围是 `frame-geometry-eval-v1` 的 72 页留出评测数据；训练标注抽查使用独立范围 `?scope=training-audit-v1`，对应[训练集抽查批次 v1](../../datasets/kangxi-gold/frame-training-audit-v1/README.md)。

## 操作流程

1. 左侧看整页，确认框包含正文留白、整条鱼尾栏已排除，并核对鱼尾所在侧。
2. 右侧按页面位置同时展示左上、右上、左下、右下四张原图放大窗；保存的点序仍为 **TL、TR、BR、BL**。可选 2／3／4／6／8 倍放大，按原图像素与 CSS 像素计算。
3. 拖动红色十字，或点击图中位置。开启磁吸时，在鼠标周围 12 个屏幕像素内寻找候选点／交点；没有点命中时再投影到边线／延长线。放大后原图范围内的吸附半径自动缩小。
4. 粗细框或文字笔画靠近时，用每角下方的**横线、竖线**下拉框选定候选；视图和吸附仅使用所选线。点击“吸附最近交点”可直接采用两条线的延长交点。候选按钮可直接采用银标参考、待复核提案或旧参考。
5. 逐角勾选“已确认此角”，填写复核人，点击“完成本页复核”。角点有修改时自动取消该角确认；改变鱼尾侧会取消全部四角确认。

快捷操作：

| 操作 | 行为 |
| --- | --- |
| Alt + 拖动／点击 | 暂停磁吸，自由定位 |
| Shift + 拖动 | 平移当前放大窗，不移动角点 |
| 方向键 | 聚焦角点窗时移动 1 原图像素 |
| Shift + 方向键 | 移动 0.1 原图像素 |
| 按住空格 | 暂时隐藏叠加，观察原始墨线 |
| 居中 | 将该角重新置于放大窗中心 |
| 重找边线 | 以当前视窗中心重新检测附近墨线；不自动改变角点 |
| 撤销 | 恢复上一步坐标、确认状态、鱼尾侧或备注快照；保留最近 60 步 |
| 导出本页 | 下载当前修订草稿 JSON，便于保留或合并冲突 |
| 重载本页 | 读取磁盘最新修订；有未保存修改会提示先导出 |

“保存草稿”不计入人工复核完成数。“暂缓复核”需要填写原因。浏览器会暂存未保存的修改；只在源标签哈希和磁盘修订号均相同时恢复。页面切换及关闭时对未保存修改给出提示。

## 线与候选的含义

青色实线表示原图 Canny 边缘经 Hough 提取的近水平／近竖直线段。虚线表示延长线；紫色虚线表示上轮审计中对粗框内缘／鱼尾分隔线的局部拟合。黄色圆点为已有候选，青色小点为边线交点，红色十字为当前角点。

像素检测有意保留粗墨线两侧、细框等多个候选，并不自动判断哪一条是正确内缘。候选编号与近似 x／y 位置显示在选择框中；选定后可直接观察其对应的墨迹。阈值敏感、断线、裁边时仍由复核人确认。拟合线及延长交点均有“推定”来源，不能解释成直接看到了完整墨线交点。

参考坐标只提供已接受证据路径的拟合线，不重新引入已否决的独立候选（例如 497 页错误的鱼尾外侧边）。857、859 页没有可靠的上轮角点测量，但可以用旧参考作为观察起点，结合新的局部像素线与手动坐标进行复核。

## 保存与隔离

留出评测集人工记录保存到 `datasets/kangxi-gold/frame-geometry-human-v1/pages/NNNN.json`；训练抽查记录另存到 `datasets/kangxi-gold/frame-training-audit-v1/reviews/pages/NNNN.json`。每页保存完整修订历史：四角、鱼尾侧、逐角确认、复核人、备注、状态、时间、递增修订号，以及源图／源清单哈希和原划分。两种记录都不覆盖原内容框标签。

原银标评测包、训练标签及 `.gj` 转写不会被这个页面覆盖。复核记录是独立层，始终为 `training_allowed=false`；训练抽查中的确认坐标也不会自动加入训练。后续要修正训练标签时，需人工检查修订并另行生成新训练快照；留出集则继续禁止训练。后续生成新人工确认版本时，应校验本层的哈希、原图、复核人及最终确认状态。

后端使用文件锁与原子替换，保存时对照 `base_revision`：另一标签页抢先保存时返回 409，不覆盖较新修订。发生冲突可先导出本页，重载磁盘修订后合并。保存前再次核对原图哈希，拒绝跨图／跨源版本记录。

浏览器草稿不是正式记录；“完成复核”仍要求四角确认、有效凸四边形、正确点序、图内坐标、鱼尾侧及非空复核人。完成数由磁盘人工记录统计，机器候选不会自动增加该计数。

## 实现与运行

- 界面：`apps/guji-preview-grid/src/components/frame-review/FrameReview.tsx`。
- 吸附几何：同目录 `geometry.ts`；区分线段投影、延长线、近似平行线和交点，吸附半径按实际视图缩放转换。
- HTTP：`apps/guji-preview-grid/scripts/frame-review-plugin.ts`，`POST /dataset/frame-review`，支持 `index / page / aids / save`。接口为本地 Vite 开发服务能力，静态 `dist` 单独部署不提供保存服务。
- Python：`tools/dataset/frame_review.py`；局部 Canny＋Hough 候选检测，读取冻结审计，逐页保存。独立于生产规则／YOLO 推理，不更改生产模型策略。
- 运行时：`var/venvs/yolo-ocr/bin/python`，需要 numpy、Pillow、OpenCV。原图目录从 `datasets/kangxi-gold/manifest.json` 读取；需连接原图所在磁盘。

```bash
cd apps/guji-preview-grid
npm run dev
# 打开终端显示的服务地址 /frame-review
```

验证命令：

```bash
var/venvs/yolo-ocr/bin/python -m unittest \
  tools.tests.test_frame_review tools.tests.test_frame_geometry_audit tools.tests.test_frame_geometry_eval

cd apps/guji-preview-grid
npm test -- --run test/frame-review-geometry.spec.ts test/frame-review-ui.spec.ts
npm run build
```

保存测试在临时目录进行，不产生虚假的人工确认记录。浏览器验证覆盖原图放大、候选点选择、指定边线交点吸附、拖动、微调撤销确认、撤销和页面加载。

训练集抽查的可选初筛：

```bash
var/venvs/yolo-ocr/bin/python tools/dataset/audit_frame_training_labels.py
```

该只读像素审计将差异较大或定位失败页排在前面，仅用于人工复核优先级；不得据此自动改写训练标签或断言差异来自模型训练标签。
