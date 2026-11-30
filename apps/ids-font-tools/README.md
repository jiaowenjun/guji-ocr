# ids-font-tools

**IDS 合字工坊**：输入任意 IDS（表意文字描述序列，如 `⿰𠦝一`），自动完成收录判定并渲染单字——

1. 判定该序列描述的字符是否被 **Unicode 收录**（CHISE/cjkvi-ids 反查，多候选可切换），已收录给出码位；输入单个汉字（如 `袤`）则直查该字本身（Unicode 按 Unihan、字体按三平面 cmap 判定，并列出其 IDS 描述）
2. 判定是否被 **guji 小字字体**（三平面 TTF，取自 `apps/guji-preview-grid/public/fonts/guji-plane*.ttf`，中华书局宋体的项目衍生副本）收录
3. 已收录且字形数据可用 → 预览**字体真实字形**；否则 → **方案 A（SVG 动态合成）**，缺字自动经 CHISE 兜底拆解

> 实施过程、三方案对比评估（SVG 动态合成 / OpenType 连字 / 图片字库）与最终取舍详见**[验收文档](docs/acceptance.md)**。最终保留 **方案 A**；B/C 评估结论与代码见 git 历史。

## 核心特性

- **截图自动构字（本地服务）**：上传一次，自动提出 IDS／选择原生供体、执行 A／B 查重、分配候选字位、生成 SVG 与完整试用字体，并打包证据。识别目前限于归档原图与有限模板部件；未知结构自动留诊断，不冒充已完成生产发布。见[自动流程说明](../../docs/development/ids-font-authoring.md#截图单入口自动流程)。
- **构字与导出（本地服务）**：输入 IDS，复用审定配方或选取原生偏旁组合，调整间距／比例，导出 SVG、配方和试用字体 ZIP；CLI 支持完整字体副本的暂存入库检查。新组合支持左右／上下／三分及嵌套，正式字体发布仍按补录规范执行。见[构字工作区说明](../../docs/development/ids-font-authoring.md)。
- **同形查重与复核（本地服务）**：构字前以截图和指定供体查 plane F；粗组合后查三份字体。自动排名与放大对照，逐项记录不同／同形／存疑，支持恢复任务和导出包含构字产物、查询图及复核历史的证据包。

- **判定链**：Unicode 收录 → 字体收录 → 真字形/合成，口径与降级原因在界面上如实标注
- **单字直查**：输入单个汉字即判定该字（Unicode 18.0 / guji 小字字体收录），列出 CHISE / cjkvi 的 IDS 描述，按描述合成并与真字形并排对比；私用区、未分配码位如实判「未收录」
- **按部件反查**：IDS 模式 + 通配符（如 `⿰x几` = 左右结构·右为几）搜字体已收录的字，支持任意嵌套构型（`⿰亻⿱x山`、`⿴囗⿰xx`），全量索引预解析后实时匹配，点击结果载入工坊。匹配只看「哪些部件、什么相对位置」，不拘泥描述写法：`⿳` 与 `⿱⿱` 视为同一结构、`x` 可吞同向连续的多个部件、部件与其拆解式互认（`𡉀` ≡ `⿱八土`）——`⿳⺊日x` 同时命中 `⿳⺊日子`、`⿱⿱⺊日韭`、`⿱⿳⺊日八土`。结果按**笔画数升序**（Unihan `kTotalStrokes`，简体字形），同笔画内高频字优先、其余码位升序；私用区码位无笔画记录，排在末尾
- **私用区对照表**：guji 小字字体 plane15（原中华书局宋体 15 平面）的 4.2 万私用区字形既无 Unicode 码位，字体文件也不含结构信息，CHISE / cjkvi-ids 无法描述——`web/public/guji-pua-ids.json`（人工维护、入库）记录「IDS → 私用区码位」，加载时并入判定索引；命中后同走「字体收录 → 真字形/合成对比」，Unicode 一栏如实判「未收录」。描述未命中时字体一栏标「未判定」（≠ 字体没有）
- 任意 IDS 序列**即时渲染**（12 种经典运算符：⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻，支持嵌套）
- **跨字体 cmap 合并路由**：三份平面字体（plane0/2/f）覆盖互斥，统一按码位路由取字形
- **CHISE 兜底拆解**：字形库缺字时自动查官方 IDS 描述递归拆解（如缺 `明` → `⿰日月`，可多级递归）
- **标准字面**：合成字与原字体真实汉字同大、同基线位置（faceBox 由 69 个常用字的 ink 包络统计）
- 构件树悬停联动、码位标注、复制原始 IDS；IDS 运算符以字体原生字形内联显示（防系统字体 tofu）
- **亮暗双主题**：随系统外观自动切换（`prefers-color-scheme`，无需刷新）；颜色全部收进 `web/src/index.css` 的语义变量，暗色主题只覆盖变量值

## 快速开始

```bash
# 1. 生成字体与数据（需 fontTools：pip3 install fonttools）
#    源字体取自 ../guji-preview-grid/public/fonts/guji-plane{0,2,f}.ttf，需先就位
python3 tools/prepare_web_fonts.py   # → web/public/fonts/guji-plane*.ttf（@font-face 按需渲染）+ gujiRanges.ts
python3 tools/build_unicode_index.py   # → ids-unicode-index.json（反查索引 + 字体 cmap / Unihan 已分配区间 / 码位笔画数）+ glyphs-frequent.txt
python3 tools/extract_glyphs.py        # → glyphs.json（高频前 3000 位部件的真字形 + faceBox）
python3 tools/build_fallback.py        # → chise-fallback.json（全量可解析闭包兜底，约 10.2 万码位）

# 2. 启动
cd web && npm install && npm run dev   # http://localhost:5173
npm test                               # vitest（49 用例）
```

三个脚本须按上述顺序各跑一次（后一个依赖前一个的产物）。源数据有两处容易漏读，构建脚本已处理：CHISE 的码位前缀分两种（基本区～扩展 A、扩展 E–J 写 `U+XXXX`，扩展 B/C/D 与兼容补充区写 `U-000XXXXX`），只认 `U+` 会丢掉后者全部 4.7 万行；cjkvi 在描述末尾附来源标签（`[G]`/`[UT]`…，注记该描述特指 UCS 码表某列的字形），构建时剥除。详见[验收文档 9.13](docs/acceptance.md)。

## 目录

```
（字体不自带；源取自 ../guji-preview-grid/public/fonts/ 的 guji 小字三平面，gitignored）
references/              IDS 参考仓库（gitignored：parse-ids、chise-ids、cjkvi-ids、unihan 等）
testcases/ids.txt        用例集（布局引擎覆盖面：嵌套/三元/包围等 8 例）
tools/
  prepare_web_fonts.py   三平面 TTF 净化重存 + unicode-range 区间模块（gujiRanges.ts）
  build_unicode_index.py IDS→Unicode 反查索引 + 字体覆盖标记/区间 + Unihan 已分配区间 + 高频码位清单（前 N 位，与第 N 位同频者一并入选）
  extract_glyphs.py      cmap 合并路由 + faceBox 统计 + 字形提取（含 IDS 运算符）
  build_fallback.py      CHISE/cjkvi-ids 兜底拆解映射（每码位一条前端 parse.ts 可解析的描述）
web/                     Vite + React + TS
  src/core/              框架无关核心：parse / glyphStore / layout / unicodeIndex / patternSearch
  src/components/        IDSRenderer（合成）/ GlyphView（真字形）/ IdsText
  public/guji-pua-ids.json  私用区对照表（IDS → 私用区码位，人工维护、入库；其余 public 数据为衍生产物，gitignored）
docs/acceptance.md       验收文档（实现过程 · 问题与解决 · 评估结论）
```

## 布局引擎

`web/src/core/layout.ts`：`SPLITS` 表定义 12 种运算符的子格切分（包围类带 inset）；叶节点按 ink bbox **各向异性缩放 + 2× 拉伸钳制**（左右结构部件全高横向压缩、上下结构全宽纵向压缩，笔画类部件不变形）；根 cell 为标准字面框。

实测对照（合成 ink vs 原字体真实字形）：`⿱十早` vs `𠦝` 宽高差 ≤1.2%；`⿰𠦝一` vs `朝` 高差 2.5%、垂直中心 362 vs 361。

## 许可注意

guji 小字字体为中华书局宋体（版权为方正电子）的项目衍生副本：plane0/2 含补录字形，planef 与原 15 平面字体字节相同。字体 web 副本与衍生产物（`glyphs.json`、`chise-fallback.json` 等）均已 gitignore，仅限本地研究使用；再分发须获版权方授权。`parse-ids` 为 MIT（源码内保留版权注记）。

字体 IDS 生成模型展示入口为 `web/planef-preview.html`，当前本机地址为 [字体预测结果](http://127.0.0.1:5174/planef-preview.html)。支持验证／测试结果及 plane F 候选的字形对照、搜索、筛选与分页；训练未完成时显示有时间戳的验证快照。数据由 `tools/eval/export_ids_generation_preview.py` 导出到忽略目录 `web/public/planef-preview-data/`，详细运行及同步方式见[首轮生成训练记录](../../docs/research/2026-11-28-planeF-IDS首轮生成训练.md)。
