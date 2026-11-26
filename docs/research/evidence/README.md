# 资料核查证据说明

新增字体证据：**[U+2C1CC 𬇌 补录报告](../research/2026-11-26-U+2C1CC𬇌补录报告.md)**（@752 厥字头古文五形之第二形，⿱氏可，大字；站方字头索引为 K0000 而其 厥 词条详情的 guwen 字段写作「氒、𬇌、𨈑、𨈐、𣅞」、ctext 作〈氏下可〉；**大字第七例；同档锚字只有一个的一例**），对应 [补前身份／隐藏字形／字体覆盖／校准审计](u2c1cc/audit.json)（Unihan kKangXi 0162.240、kRSUnicode 83.5；十份字体覆盖；十六锚校准表与同档规则；三个搜索的逐候选复核结论）、[同形字搜索 A](u2c1cc/shape-sweep-A.json)（站方 SVG 栅格扫 planef，前 5 名）、[B](u2c1cc/shape-sweep-B.json)（粗字形扫四份字体，各前 20 名）与 [B 加深到前 40 名](u2c1cc/shape-sweep-B-planef40.json)、[粗字形干跑记录](u2c1cc/dry-run.json)、[补录后保护检查与重放](u2c1cc/patch-verification.json)、[无头 Chrome 渲染验收](u2c1cc/browser.json)，图在 `figures/u2c1cc/`。
修订证据（**E719 v2，补上文的点**，[详报开头的「修订 v2」一节](../research/2026-11-26-U+E719⿵⿱⺊冂文补录报告.md)）：[补前审计](e719/audit-v2.json)（用户报告截图 [user-report-v2.png](e719/user-report-v2.png)、閔 的 8 条轮廓逐条归属、点窗口墨迹探针 v1 0 px²／v2 121 px²）、[三种摆法的实测间距](e719/placement-alternatives-v2.json)、[同形字搜索 B（v2 粗组合为查询）](e719/shape-sweep-B-v2.json)与 [planef 前 40](e719/shape-sweep-B-v2-planef40.json)（查询图 [rough-query-v2.png](e719/rough-query-v2.png)；复核图 `figures/e719/sweep-B-v2-*.png`）、[干跑](e719/dry-run-v2.json)、[校准](e719/chamfer-calibration-v2.json)、[机器验证](e719/patch-verification-v2.json)、[浏览器渲染](e719/browser-v2.json)（[字格](e719/browser-cell-v2.png)、[上下文](e719/browser-context-v2.png)、[画布探针图](e719/browser-probe-v2.png)）、[工程回归](e719/engineering-v2.json)；图 `figures/e719/contours-v2.png`（逐轮廓染色）、`revision-v1-v2.png`、`result-comparison-v2.png`、`small-text-context-v2.png`、`components-v2.svg`。

新增字体证据：**[E719〈⿵⿱⺊冂文〉补录报告](../2026-11-26-U+E719⿵⿱⺊冂文补录报告.md)**（@732 𠧜条「【字彙補】同西。亦作⿵⿱⺊冂文」，**第一个包围结构；站方与 ctext 以编码近邻 𠧜 顶替此形，用户判定为误、不采纳**，原刻一小列宽），对应 [补前身份／字体审计](e719/audit.json)（CHISE 按部件穷举：带 ⿱⺊冂 外围的 10 个编码字无一内含文；原图定位行 1313–1361、列 439–468；站方记录与用户判定；ctext 无考證按语）、[同形字搜索 A](e719/shape-sweep-A.json)（planef，截图＋供体 𠧜／閔，各前 5 名；[供体 𠧜 加深到前 20 名](e719/shape-sweep-A-donor20.json)）与 [B](e719/shape-sweep-B.json)（粗组合为查询扫三份小字字体，各前 20 名；[planef 加深到前 40 名](e719/shape-sweep-B-planef40.json)；查询图 [rough-query.png](e719/rough-query.png)；复核图 `figures/e719/sweep-*.png`），[IRG WS2024 IDS 检索](e719/irg-lookup.json)，[干跑](e719/dry-run.json)，[扫描距离校准（闸只作绊线的说明）](e719/chamfer-calibration.json)，[正式写入／完整供体／全量保护／部件间距与腔壁间距](e719/patch-verification.json)，[732 页两处替换](e719/annotation.json)，[浏览器渲染与 canvas 墨迹探针](e719/browser.json)，[工程回归](e719/engineering.json)。外围取 𠧜 的完整外框，文取 plane0 閔 门内的文，皆供体原尺寸，文居中入腔；**字形以小字字体风格为准，不拟合木刻截图（用户规则）**。

新增字体证据：**[U+20AA5 𠪥 补录报告](../2026-11-26-U+20AA5𠪥补录报告.md)**（@750 原字头古文三形之第一形，大字；站方字头索引为 K0000 而其 原 词条详情的 guwen 字段写作「𠪥、𨘡、𠪰」；**规范 v2 之后第一例大字补录**），对应 [补前身份／隐藏字形／字体覆盖／校准审计](u20aa5/audit.json)（Unihan kSemanticVariant U+539F<kKangXi:TZ>、CHISE ⿸原水、十份字体覆盖、十三锚校准表与同档规则、两个检查点的逐候选复核结论）、[同形字搜索 A](u20aa5/shape-sweep-A.json)（站方 SVG 栅格扫 planef 42,520 个码位，前 5 名）与 [B](u20aa5/shape-sweep-B.json)（第一版粗字形扫 plane0／plane2／planef／大字四份字体，各前 20 名；查询图 [rough-query.png](u20aa5/rough-query.png)，记录 [dry-run.json](u20aa5/dry-run.json)；复核图 `figures/u20aa5/sweep-A-*.png` 两页、`sweep-B-*.png` 二十页）——**均未发现同形字**，大字字体里的 ⿸尸果 U+21C7C、厡 U+53A1、⿸尸木 U+3796 是近亲而非同形；[正式写入／全量保护／干跑重放／工程回归](u20aa5/patch-verification.json)、[浏览器只读渲染与 canvas 字体识别](u20aa5/browser.json)（探针像素对补录后字形 0.026、对 plane2 字形 0.431）、[三视图比对图](../figures/u20aa5/comparison.png) 与 [应用内渲染图](../figures/u20aa5/browser-verify.png)。锚字按规则取同档（原刻宽高都与目标相差不超过 5%、写法可靠）七锚里 scale 居中的 𠩭 U+20A6D（0.9346）。采集与复核脚本 `tools/dataset/verify_u20aa5.py`。

新增字体证据：**[E718〈革鼻〉补录报告](../2026-11-26-U+E718革鼻补录报告.md)**（@713 𠥖条「【篇海】刀欛〈革鼻〉刀」，**规范 v2 的第一次补录：写入前先做同形字搜索**；**站方与草稿写作带括号的描述式〈革鼻〉**，原刻一格横跨两个小列），对应 [补前身份／字体审计](e718/audit.json)（CHISE 按部件穷举：无任何同时含革、鼻的编码字，⿰X鼻 一族 25 字；原图定位行 1273–1324、列 955–998；ctext 无考證按语）、[同形字搜索 A](e718/shape-sweep-A.json)（planef，截图＋供体 䩿／𩫬，各前 5 名）与 [B](e718/shape-sweep-B.json)（粗组合为查询扫三份小字字体，各前 20 名；[planef 加深到前 40 名](e718/shape-sweep-B-planef40.json)；查询图 [rough-query.png](e718/rough-query.png)；复核图 `figures/e718/sweep-*.png`），[IRG WS2024 IDS 检索](e718/irg-lookup.json)，[干跑](e718/dry-run.json)，[扫描距离校准（含两个未采纳变体与「只作绊线」的说明）](e718/chamfer-calibration.json)，[正式写入／完整供体／全量保护／部件间距](e718/patch-verification.json)，[713 页单点替换](e718/annotation.json)，[浏览器渲染与 canvas 墨迹探针](e718/browser.json)，[工程回归](e718/engineering.json)。左取䩿的完整革、右取 plane2 𩫬 的完整鼻，皆供体原尺寸；**字形以小字字体风格为准，不拟合木刻截图（用户规则，2026-11-26）**。

新增字体证据：**[U+201DD 𠇝 补录报告](../2026-11-25-U+201DD𠇝补录报告.md)**（@652 剛字头古文三形之第二形，大字；站方字头索引为 K0000 而其 剛 词条详情的 guwen 字段写作「𠜛、𠇝、𠇙」），对应 [补前身份／字体审计与校准](u201dd/audit.json)（Unihan kSemanticVariant U+525B<kKangXi:TZ>、十份字体覆盖、同页十一个候选锚字的 scale／字形一致性／字心，与把十二个 SVG 匹配回原页扫描的原刻实测）、[正式写入／全量保护／干跑重放／工程回归及失败项归因](u201dd/patch-verification.json)、[浏览器渲染与 canvas 字体识别](u201dd/browser.json)（探针像素对补录后字形 0.035、对 plane2 字形 0.672）、[三视图比对图](../figures/u201dd/comparison.png) 与 [应用内渲染图](../figures/u201dd/browser-verify.png)。同档三锚（𠜵 0.8995、剙 0.9216、𠇙 去噪点后 0.8944）取居中的 𠜵；𠇙 的 SVG 左下有扫描噪点撑宽外框，且其字体字形与原刻横纵比例不一，只作旁证。采集与复核脚本 `tools/dataset/verify_u201dd.py`。

新增字体证据：**[U+23C9D 𣲝 补录报告](../2026-11-24-U+23C9D𣲝补录报告.md)**（@604 冰字头的古文，大字；站方字头索引为 K0000 而其 冰 词条详情的 guwen 字段写作 U+23C9D），对应 [补前身份／字体审计与校准](u23c9d/audit.json)（Unihan kSemanticVariant U+51B0<kKangXi:TZ>、九份字体覆盖、同页五个锚字的 scale 与把六个 SVG 匹配回原页扫描的原刻实测）、[正式写入／全量保护／干跑重放](u23c9d/patch-verification.json)、[浏览器渲染与 canvas 字体识别](u23c9d/browser.json)（探针像素对补录后字形 0.018、对 plane2 字形 0.668）、[三视图比对图](../figures/u23c9d/comparison.png) 与 [应用内渲染图](../figures/u23c9d/browser-verify.png)。**锚字须与目标在原刻同档**：原刻 冭／冬／𣲝 同档而 冰 刻得较小，字体又把小字放大到统一设计框，故取 冭 不取紧邻的 冰。采集与复核脚本 `tools/dataset/verify_u23c9d.py`。

新增字体证据：**[E717〈共巾〉补录报告](../2026-11-24-U+E717共巾补录报告.md)**（@602 冪条「冪人掌〈共巾〉冪。【註】〈共巾〉可以覆物」，**第二个上下结构**；**站方与草稿拆写作两个字符「共巾」**，原刻正文与注文各一个字格），对应 [补前身份／字体审计](e717/audit.json)（按部件穷举的 IDS 检索、最近编码近亲 㭟 U+3B5F、形近字 𢎵 U+223B5）、[候选检索](e717/font-search.json)、[三字体全量扫描](e717/full-sweep.json)（planef 常规宋体共字头字逐个核对）、[IRG WS2024 IDS 检索](e717/irg-lookup.json)、[干跑](e717/dry-run.json)、[扫描距离校准（含供体原位布局与 恭/蛬 对照）](e717/chamfer-calibration.json)、[正式写入／完整供体／全量保护／上下间距检查](e717/patch-verification.json)、[602 页两处替换](e717/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e717/browser.json)、[工程回归](e717/engineering.json)。上取蛬的上半共，下取帣的下半巾。 2026-11-24 增补 [《康熙字典》考證记录](e717/kaozheng-record.json)（考證判此形为「共巾二字之譌」：刻印讹误，校订文本作 共巾；含逐字引文、页面响应哈希与用户建议的标注）。

新增字体证据：**[E716〈丷丁〉补录报告](../2026-11-24-U+E716丷丁补录报告.md)**（@582 兮条「俗作〈丷丁〉」，**首个上下结构**；**第三例站方转录分歧**：站方作〈丷下丅〉，用户依原图更正），对应 [补前身份／字体审计](e716/audit.json)（按部件穷举的 ⿱丷X 检索、最近编码近亲 亇 U+4E87）、[候选检索](e716/font-search.json)、[干跑](e716/dry-run.json)、[扫描距离校准（含 亇/𢆉 近亲对照）](e716/chamfer-calibration.json)、[正式写入／完整供体／全量保护／上下间距检查](e716/patch-verification.json)、[582 页单点替换](e716/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e716/browser.json)、[工程回归](e716/engineering.json)。上取𠔃的上半丷，下取艼的下半丁。2026-11-24 增补 [IRG WS2024 候选 00035 记录](e716/irg-record.json)（现行 IDS ⿱丷丁、来源 GZHSJ-0056、IRG #63/#65 受理、不与兮和𠔃 统一、尚未编码）。 同日增补 [plane15 同形字 U+F1965 记录](e716/planef-f1965.json)（厂商私用码，仅留档；含对「候选检索无一命中」的更正）。

新增字体证据：**[E715〈亻𡿺〉补录报告](../2026-11-23-U+E715亻𡿺补录报告.md)**（@452 㑎条「【姓苑】作〈亻𡿺〉」，**第二例站方转录分歧**：站方作〈亻𡿸〉，用户依原图更正），对应 [补前身份／字体审计](e715/audit.json)（含站方写法 U+21FF8 与右部 U+21FFA 的 Unihan 记录、按部件穷举的 IDS 检索、近亲 𠈈 ⿰亻囟）、[候选检索](e715/font-search.json)、[干跑](e715/dry-run.json)、[扫描距离校准（含站方写法对照组）](e715/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e715/patch-verification.json)、[452 页单点替换](e715/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e715/browser.json)、[工程回归](e715/engineering.json)。左取㑎的完整亻，右取惱的完整右部（巛＋囟）。

新增字体证据：**[E714〈谷几〉补录报告](../2026-11-23-U+E714谷几补录报告.md)**（@463 𠈻条「與𠠶𤸁〈谷几〉極劇字別義通」），对应 [补前审计](e714/audit.json)、[候选检索](e714/font-search.json)、[干跑](e714/dry-run.json)、[校准](e714/chamfer-calibration.json)、[写入验证](e714/patch-verification.json)、[463 页替换](e714/annotation.json)、[浏览器渲染](e714/browser.json)、[工程回归](e714/engineering.json)。双外部供体：𧮭的完整谷＋𠙆的完整几。

新增字体证据：**[U+313BC〈亻革〉补录报告](../2026-11-20-U+313BC亻革补录报告.md)**（@523 𠎹条引荀子，**首例标准码位小字**），对应 [补前身份／字体审计](u313bc/audit.json)（Unihan kRSUnicode 9.9 身份锚、小字栈 TIP 整段空白的覆盖证明）、[候选检索](u313bc/font-search.json)、[干跑](u313bc/dry-run.json)、[扫描距离校准](u313bc/chamfer-calibration.json)、[正式写入／-2.87MB 重编译压实的逐表归因](u313bc/patch-verification.json)、[523 页单点替换](u313bc/annotation.json)、[浏览器渲染与 canvas 分族探针](u313bc/browser.json)、[工程回归](u313bc/engineering.json)。标准码位不入 PUA 注册表（规范第 2 条）。

新增字体证据：**[E713〈忄棠〉补录报告](../2026-11-20-U+E713忄棠补录报告.md)**（@519 㒉条「同惝。或作〈忄棠〉。」），对应 [补前身份／字体审计](e713/audit.json)（真实字符描述式：忄棠均为 BMP 常规字）、[候选检索](e713/font-search.json)、[干跑](e713/dry-run.json)、[扫描距离校准（清晰截图具判别力）](e713/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e713/patch-verification.json)、[519 页单点替换](e713/annotation.json)、[浏览器渲染与 canvas 墨迹探针（含缓存戳先行教训）](e713/browser.json)、[工程回归](e713/engineering.json)。左取惝的完整忄，右取㒉的完整棠部件形。

新增字体证据：**[E712〈亻𫇮〉补录报告](../2026-11-20-U+E712亻𫇮补录报告.md)**（@512 𠌾条「或作〈亻𫇮〉」），对应 [补前身份／字体审计](e712/audit.json)（**首例站方转录分歧**：站方懒代𠌾，金标+截图定形）、[候选检索](e712/font-search.json)、[干跑](e712/dry-run.json)、[扫描距离校准（短亻形差存档）](e712/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e712/patch-verification.json)、[512 页单点替换](e712/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e712/browser.json)、[工程回归含 2 项失败的归因分析](e712/engineering.json)。首例双外部供体：𠌾 的完整亻＋plane2 完整𫇮。

新增字体证据：**[E711〈亻𠨟〉补录报告](../2026-11-20-U+E711亻𠨟补录报告.md)**（@480 倦条按语「人部作〈亻𠨟〉」），对应 [补前身份／字体审计](e711/audit.json)（部件𠨟 U+20A1F 标准编码与 E710 站方 E854 案的类型区分）、[候选检索](e711/font-search.json)、[干跑](e711/dry-run.json)、[扫描距离校准（短亻形差如实存档）](e711/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e711/patch-verification.json)、[480 页单点替换](e711/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e711/browser.json)、[工程回归](e711/engineering.json)。左部取倦的完整亻，右部取 plane2 完整𠨟；原刻短亻形，构形按供体原样取件并记录形差。

新增字体证据：**[E710〈𠦝一〉补录报告](../2026-11-20-U+E710𠦝一补录报告.md)**（@478 倝条「本作〈𠦝一〉」），对应 [补前身份／字体审计](e710/audit.json)（含站方 E854=𠦝单字槽、整字两字符转写的记录）、[候选检索](e710/font-search.json)、[干跑](e710/dry-run.json)、[扫描距离校准](e710/chamfer-calibration.json)（清晰截图恢复判别力）、[正式写入／完整供体／全量保护](e710/patch-verification.json)、[478 页单点替换](e710/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e710/browser.json)、[工程回归](e710/engineering.json)。左部取朝的完整𠦝，右部取示的顶部短横；倝（⿰𠦝人）、朝、𠦝整字均不能代替目标。

新增字体证据：**[E709〈亻亨〉补录报告](../2026-11-20-U+E709亻亨补录报告.md)**（@471 倀条「倀〈亻亨〉，疎率也」），对应 [补前身份／字体审计](e709/audit.json)（含站方库 pua_other=[] 硬证据）、[候选检索](e709/font-search.json)、[干跑](e709/dry-run.json)、[扫描距离校准（同页真值带）](e709/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e709/patch-verification.json)、[471 页单点替换](e709/annotation.json)、[浏览器渲染与 canvas 墨迹探针](e709/browser.json)、[工程回归](e709/engineering.json)。左部仅取𠆼的完整亻，右部取悙的完整右亨；无标准码位（WS2024 UK-30044），停形经笔画级排除。2026-11-24 增补 [IRG WS2024 候选 00127 记录](e709/irg-record.json)（受理会议为 IRG #65、《集韻》宋本为评审证据，含对原记述三处的更正）。

新增字体证据：**[E708〈彳𢾕〉补录报告](../2026-11-19-U+E708彳𢾕补录报告.md)**（@504 傲条），对应 [补前身份／字体审计](e708/audit.json)、[候选检索](e708/font-search.json)、[干跑](e708/dry-run.json)、[扫描距离反例](e708/chamfer-calibration.json)、[正式写入／完整供体／全量保护](e708/patch-verification.json)、[504 页单点替换](e708/annotation.json)、[实际字体与截图](e708/browser.json)。左部仅取𢕟的完整彳，右部取完整𢾕；上部出形不以敖形替代。

2026-11-19 原图空格识别修复：[427 页修复报告](../2026-11-19-427页原图空格识别修复报告.md)及[证据索引](2026-11-19-scan-blank-fix/README.md)。冻结旧新源码、输入跨度、116 页逐页回放和差异图；102 页可比较，14 页沿用定位失败。明确保留纸斑、题字和印章边线等遗留影响，不将空格数量变化视为准确率。

新增字体证据：**[U+2023F 𠈿 补录报告](../2026-11-19-U+2023F𠈿补录报告.md)**（@467，大字），对应 [补前审计](u2023f/audit.json)、[补录参数／哈希／四层验收](u2023f/patch-verification.json)（含干跑重放、vitest 1138/1138、构建、dist 哈希一致）、[浏览器等价记录](u2023f/browser.json)、[三视图比对图](../figures/u2023f/comparison.png) 与 [应用内渲染图](../figures/u2023f/browser-verify.png)。身份由站方 SVG 文件名码位映射与爬取库词条锚定；与 K0000 不同类——站方已编码、康熙傳承版 v14 自身缺收，回退链（含 HanaMinA、系统字体）实测全缺。

字体证据中的哈希、cmap 计数及 `current-fonts.json` 均是各次核验时的快照，不随后续补字覆盖。截至 2026-11-19 的现行基线见[字体操作登记簿](../../font-operations.md)，事件顺序见[字体补录 Changelog](../../font-changelog.md)。

2026-11-18 历史字体补录补充核验（以下两项早于当日 U+2E85 补录）：

- [U+2BD6E 全过程](../2026-11-18-U+2BD6E𫵮调研核验与补录报告.md)：[来源摘录](u2bd6e/source-excerpts.json)、[历史流水](u2bd6e/historical-events.json)、[核验时字体快照](u2bd6e/current-fonts.json)、[精确重建](u2bd6e/rebuild.json)；目标及校准 SVG 一并归档。旧核验 JSON 的 Ext-C 与 U+4E2B 字面错误见新报告勘误。
- [U+E701 全过程](../2026-11-18-U+E701调研核验与补录报告.md)：[来源及编码查询](e701/source-excerpts.json)、[历史流水](e701/historical-events.json)、[核验时字体快照](e701/current-fonts.json)、[新做的候选排名](e701/font-search.json)、[只读核验](e701/supplemental-checks.json)。候选搜索使用补录前字体，不冒充早期已执行的工作。

新增字体证据：**[E704〈二心支〉全过程报告](../2026-11-18-U+E704二心支调研核验与补录报告.md)**，对应 [补录前核验](e704/audit-before.json)、[候选排名](e704/font-search.json)、[正式补录与验证](e704/patch-verification.json)、[浏览器字体确认](e704/browser.json)。检索结论有明确范围，不把未命中当成 Unicode 官方不存在证明。

**[U+2E85 ⺅ 补录报告](../2026-11-18-U+2E85补录报告.md)**（@398，大字）：[补前四字体快照](0398-person-radical/before.json)、[形似候选](0398-person-radical/font-search.json)、[补录参数／哈希／验证／提交](0398-person-radical/patch-verification.json)、[398 页解析结果](0398-person-radical/annotation-derived.json)。[原始截图与 SVG](../../../tools/dataset/font-sources/0398-person-radical/)随版本库保存；[页面截图](../figures/0398-person-radical/browser-page398.jpg)记录实际显示。U+2F08 是「⼈」，本次经用户确认只补 U+2E85「⺅」。

新增字体证据：**[E705〈口𠂹〉全过程报告](../2026-11-18-U+E705口𠂹调研核验与补录报告.md)**，对应 [补录前编码调研](kou-200b9/audit.json)、[全字体排名](kou-200b9/font-search.json)、[字体覆盖](kou-200b9/font-coverage.json)、[口部候选](kou-200b9/mouth-candidates.json)、[写入前基线](e705/before.json)、[试作参数](e705/layout-trials.json)、[反例与来源拒绝](e705/extra-checks.json)、[正式写入和全量保护核验](e705/patch-verification.json)、[正文替换](e705/annotation.json)、[实际浏览器字体](e705/browser.json)。形似分数是弱回归检查，不能单独识别目标；报告明确保存通过数值闸的错误结构对照。

新增字体证据：**[E706〈亻亻亻〉全过程报告](../2026-11-18-U+E706亻亻亻调研核验与补录报告.md)**，对应 [字符身份与补前字体核验](e706/audit.json)、[补前全字体候选](e706/font-search.json)、[正式写入与原字保护](e706/patch-verification.json)、[421页单点替换](e706/annotation.json)、[实际浏览器字体](e706/browser.json)。U+343A 已编码；E706 只保存原文明确另举的三侧立人字形，不能写成 Unicode 新字符。

新增字体证据：**[E707〈貝司〉全过程报告](../2026-11-19-U+E707貝司调研核验与补录报告.md)**，对应 [字符身份与补前字体核验](e707/audit.json)、[补前全字体候选](e707/font-search.json)、[v1 写入及 v2／v3 偏旁方案升级](e707/patch-verification.json)、[427页单点替换](e707/annotation.json)、[实际浏览器字体](e707/browser.json)。U+4F3A 已编码；现行 E707 v3 取 䝭 的完整左貝旁与飼的完整右司旁，均保持原生坐标，并以约 4 字体单位净间隙消除 v2 的笔画重叠。

**[445 页「使」古文异体取字核验](../2026-11-19-445页使字古文异体取字核验.md)**：机器记录见 [audit.json](page445-shi-variants/audit.json)。它分开保存站点 `guwen=𡥐、𠭆`、Unihan／IDS 差异、四字体覆盖、U+21DEE 形似候选和项目最终采用 `#𡥐𡷮` 的编辑决定。𡷮与𠭆不建立全局互换规则；大字字体已有 U+21DEE，本次没有字体操作。教育部《异体字字典》与《澳典》的具体结论标为用户提供的查考，《汉典》页面和本地数据为本次直接复核。

这里保存 2026-11-11 调研时对公开文件的检查记录。它们是支撑[综合报告](../README.md)的文件计数、哈希和局部观察，**不是 OCR 性能复现实验，也不是全库人工质量审计**。

| 文件 | 检查方法与结果 | 适用边界 |
| --- | --- | --- |
| [AncientDoc 定向核查](2026-11-11-ancientdoc-spotcheck.json) | 读取完整 HF 图像树分页元数据、LFS 哈希和 `label.csv`；下载两张已知问题图目视比对；记录标签数、重复路径及样例遗漏 | 只检查当前访问版本；两图来自批评文章的已知样例，不是随机抽样；不能估算全库错误率，未复算文章 CER |
| [微信资料原始来源核查](2026-11-11-wechat-source-checks.json) | 记录七篇文章及原始来源；读取 11 页样本标签／notebook、Chronicles JSONL／评分代码和部分许可；保存文件 SHA-256 | 未运行 notebook、模型或桌面软件；未下载 Chronicles 全图，2,799 为不同路径数，未作全图内容去重；不能复现 dots 8.9% CER |
| [可下载数据集落地清单](2026-11-11-dataset-downloads.json) | 将调研中可直接获取的 MTHv2、AncientDoc、Chronicles-OCR、CASIA-AHCDB、HisDoc1B、AncientDoc_OCR 小样本下载至本地（后移至移动硬盘，现位于 `/Volumes/WD-2T/guji-ocr/datasets/`，布局见 [数据存放规范](../../data-storage.md)）；记录来源、版本指针、大小、SHA-256、MD5 对照与 unzip 完整性结果 | 只证明文件取得与位完整，不是标注质量审计；压缩包因磁盘空间未解压；下载不等于取得授权，非商业／申请制条款仍然适用 |
| [kangxi-gold 图片下载与对齐](2026-11-12-kangxi-gold-images.json) |
| [OCR 裁剪试探](2026-11-13-ocr-trim-feasibility.json) |
| [OCR 折行试探](2026-11-13-ocr-fold-feasibility.json) |
| [OCR 导入全量测试](2026-11-13-ocr-import-fulltest.json) | 21 页全量（@312–@333 初校基准）：范围 micro-CER 5.65%（最差 @328 12.6%）；折行界 384/399 ±0（96.2%）、±2 内 97.2%；@333 裁剪回放差 1 字、@334 整页判定精确；两个回放混淆为重校时序所致非算法 | 评估脚本 tools/eval/eval_ocr_import.py；OCR 组过分裂（如 @331 19→30 组）需生产 pass 合并；行界遗漏与 OCR 错字位移相关 | @333 单页试探：OCR markdown 空行组=物理行，15/15 折行界 ±0 命中，行首/末字 16/16 正确 | 单样本纯延续页（最易场景）；band 边界与折行边界的区分规则需设计；OCR 错字不移折行骨架但内容不可信 | @333 单页试探：PaddleOCR-VL 识别 96.5%，归一化对齐自动裁剪 377 字 vs 初校 376 字（差 1 字）；差异分解（5 冒号/9 异体/3 真错/框线全丢） | OCR 仅作范围标尺不作文本来源；单样本，简单竖排无界栏场景；每页一次请求成本未累计评估 | 自建金标用图：kangxizidian.com 武英殿版 17 页（0312–0328）下载记录（robots、限速方式、逐页 SHA-256）与页码对齐目视核对（0312 全文级、0315 逐句、0328 结构级）；标注零漂移对照结论 | 目视核对只覆盖 3 页且扩展 B 区字形仅确认结构；未跑任何 OCR 模型，gold vs gold 冒烟 CER=0 只验证脚本链路；图片版权归站点/原书相关方，限内部研究评测 |
| [kangxizidian 站点结构](2026-11-12-kangxizidian-site-structure.json) | 阅读页 `/v2/index2.php` 结构调研：2 个样本页原始 HTML（SHA-256 固定）、字头缩略图两种命名形态、214 部首→起始页全表、0313 字头与 .gj 人工转写交叉验证、HTML 怪癖清单；同日补充核查字头详情页 `/search/index_v.php`（3 样本 SHA-256）：**完整释文纯 Unicode 文本**（丁条对金标正文零差异、丂条相似比 1.0）、双版本页位映射、K 码字可查（𠆤）、PUA U+EAB1 段落分隔符、侧栏古今人名随机轮换勿爬 | 阅读页仅抽样 2 页，流水号连续性与 K 码编号规则为小样本推断；SVG 无页内坐标；释文保真度仅比对 2 条不能外推全书；真·未编码字（缩略图破损实体 &#x）不可经详情端点查询；未抓全书页面、未运行 OCR；结论详见[调研报告](../2026-11-12-kangxizidian-网站结构调研.md)第 7 节 |
| [kangxi 歺形码位核验](2026-11-14-kangxi-ea-form-codepoints.json) | 〈歺㐱〉（殄的康熙歺旁刻形）身份与字体覆盖：Unihan kKangXi classic 578–580 歹部槽位名册仲裁（殄 U+6B84 独占 0579.450）、CHISE IDS 全库检索（⿰歺㐱 零命中）、爬取库 site 2766 页名册对照、fontTools 四字体 cmap 实测（plane2 全覆盖 歺形专码区 U+239B5–239F7 共 67 字，guji-large 缺 5 已列名）、同字体 Ext-B ⿰歺X/⿰歹X 参照 chamfer 判定 U+6B84 左旁为标准歹旁 | classic 579.450 处刻本左旁形态未独立核对扫描原件（视觉判读两次矛盾已弃用，结论对该歧义不敏感——无论歺歹可用码位均只有 U+6B84）；殄 所在 site 页爬取未及，站方映射一致性仅建立在可见段；chamfer 参照须同为左部件，独体字混比会失真；结论详见[核验报告](../2026-11-14-kangxi-歹部歺形码位核验.md) |

## 如何解读

- **文件哈希固定所读内容。** 远程 `main` 会变化；哈希用于核对版本，不保证页面永久保留。JSON 本身未附全部原始大文件或图片，不能单凭它重跑全套检查。
- **计数有明确单位。** 记录数、非空 OCR 行数、图像路径数和不同内容哈希数分别统计，不能互换为独立金标页数。
- **文件事实与质量结论分开。** 找到重复或两个错漏样例，能证明这些局部情况存在，不能据此推出全库错误比例或学术不端。
- **源文件代码问题与实际使用分开。** 11 页 notebook 的窄 Unicode 清洗和按字节大小配对存在风险，但没有证据证明微信作者的 dots 测试使用了同样流程。
- **许可记录按对象区分。** 代码许可证不能自动覆盖数据、权重、影像或输出；保存的许可哈希只对应当时读取版本。

## 后续核查记录

- [2026-11-18 排版引擎升级证据](2026-11-18-layout-engine-upgrade.json)：锁定实现及源文件提交 `8346886`，重新比较 71 页固定旧布局哈希（70 页正文＋空页 @329），验证 382 页精确格式化、幂等和字格／装饰计数。单独记录历史 86 条清单捕获、610 项测试及空正文校验失败的范围，不把它们混同为新的全库终校。完整来龙去脉见[升级纪实](../2026-11-18-排版引擎自动流式与均式升级纪实.md)。
- [2026-11-16 优化及分段修订后的最新审计](2026-11-16-gj-layout-optimized.json)：45 页 JSON/TXT 同步，360 band，全部 16×24 小字格；318／320／322／325／327 分段已修复，无宽度／重叠／溢出告警。profile 探针已生效；含逐页源码及实现哈希。复跑 `node tools/eval/audit_gj_layout.mjs --check --strict-layout`；脚本不执行原图终校。
- [2026-11-16 初次审计（仅 @318 修复后）](2026-11-16-gj-layout-audit.json)：保留优化前及其余四页修复前的历史结果，363 band、四个宽度候选，不代表当前状态。
- [@318 修复前审计快照](2026-11-16-gj-layout-audit-before-0318-fix.json)：保留首次报告依据；该快照中仍为 364 band。现行修订及同步状态见最新审计。
- [2026-11-16 排版相关来源核查](2026-11-16-gj-layout-sources.json)：LuaTeX-CN、vRain、W3C、PAGE、GODDAG、排版论文与技术文章的阅读范围、URL、可取得文件哈希及未完成核查。结论见[古籍排版数据结构与算法评估](../2026-11-16-古籍排版数据结构与算法评估.md)。

既有两个 JSON 保留为当时快照。新增核查应另建带日期文件，至少记录来源 URL／revision、时间、文件清单与哈希、方法、计数单位、直接观察、未执行步骤和限制；修订金标同时保留原标签、修改文本、图像定位及修改理由。

模型实测另存运行配置、原始输出和评分结果，不将模型自报数字写入文件核查结果。逐项资源状态见 [resources.json](../resources.json)，历史论述见[古籍酷与 RGD 补充报告](../2026-11-11-古籍酷与RGD论文补充调研.md)及[微信资料追踪报告](../2026-11-11-微信七篇古籍OCR资料追踪.md)。
