"""Checkpoint A review notes (planef only; queries = each target's print crop and every character the descriptions
name; top 5 per query), written while looking at figures/2026-12-04-descriptive-chars-font/sweep-A-<name>.png
(170 px tiles, candidates rendered at 440 px) and, for the candidates that could not be ruled out there,
zoom-<name>-<n>.png (325 px). For each query the five candidates in rank order with the parts as read off the sheet;
"same_form" lists the code points whose every part and arrangement match the target; planef's solid placeholder
shapes (crown, circle, trapezoid, arrow, blob) are said so. Readings are the assistant's.
key: target name → dict(crop={rank: 'parts'}, donor_XXXX={rank: 'parts'}, same_form=[…], conclusion='…'); XXXX = the donor's code point in hex
"""

A = {
 'e720': dict(  # ⿰𠘭几
   crop={1: '誰-like: ⿰言+羽/隹 strokes', 2: '⿱罒而 with 灬-like legs (羀-like)', 3: '那', 4: 'solid circle', 5: '檀'},
   donor_2062D={1: '⿱⺌兀-like (光／充 form)', 2: '皃 (⿱白儿)', 3: '兊/先-like', 4: '兀／尢-like', 5: '焭-like (⿱丙火)'},
   donor_51E0={1: '几 itself', 2: '几 itself', 3: '几 itself', 4: '几 itself', 5: '凤 (⿵几又)'},
   same_form=[], conclusion='未发现同形字'),
 'e721': dict(  # ⿰出叕
   crop={1: '⿰氵+疑-like', 2: '歸-like with a solid block', 3: '⿰虫/⊗+丨丨 (㶬-like)', 4: '⿱⿰糹言木 (鱗-like without fish)', 5: '⿷匚 orphans (匶-like)'},
   donor_51FA={1: '出 itself (bold)', 2: '⿱山由 (畁-like)', 3: '⿰山+屮-like', 4: '田', 5: '⺌／小'},
   donor_53D5={1: '⿰羊殳 (羖-like)', 2: '⿰叕殳? left 叕-like + right 殳 (㚟-like)', 3: '⿰谷奚 (豀)', 4: '殿', 5: '⿰殻殳 (毃-like)'},
   same_form=[], conclusion='未发现同形字'),
 'e722': dict(  # ⿱𣪫心
   crop={1: '⿰氵+靳/斬-like (澵)', 2: 'crown-like solid', 3: 'solid circle', 4: 'key-like solid', 5: '⿰氵靳'},
   donor_23AAB={1: '𣪫 itself', 2: '𣪫 itself', 3: '𣪫 itself', 4: '𣪫 itself', 5: '⿱曰殳 (𣪵-like: top is 曰, not the 𣪫 top)'},
   donor_5FC3={1: '⿱士心 (志)', 2: 'key-like solid', 3: '心 itself', 4: '⿱艹心', 5: '⿱人心 (𢗭-like)'},
   same_form=[], conclusion='未发现同形字'),
 'e723': dict(  # ⿰虫亨
   crop={1: '⿰忄單 (憚)', 2: '⿰角+單-like (觶)', 3: '⿰酉+焦-like (醮)', 4: '⿰山+鬼-like (㟴)', 5: '⿰山樂 (𡼏)'},
   donor_866B={1: '重', 2: '虫 itself', 3: '史-like (虫 without the middle)', 4: 'solid 山-like', 5: '虫 (wide variant)'},
   donor_4EA8={1: '亨 itself', 2: '亭／亳-like (⿱亠口冖丁 with an extra)', 3: '亳-like', 4: '亨 itself', 5: '⿰中丰-like'},
   same_form=[], conclusion='未发现同形字'),
 'e724': dict(  # ⿱炙肉
   crop={1: '⿰忄兼 (嫌-like)', 2: '⿱丨丨一 with bars (solid 卅-like)', 3: '⿰扌+兼-like', 4: '⿰革+高 (鞽)', 5: '⿰車+而 (轜)'},
   donor_7099={1: '炙 itself', 2: '炙 itself', 3: '炙 itself', 4: '炙 itself', 5: '⿱⺈夂 (炰-like top ⺈)'},
   donor_8089={1: '肉 itself', 2: '肉 itself', 3: '肉 itself', 4: '肉 itself', 5: '肉 itself'},
   same_form=[], conclusion='未发现同形字'),
 'e725': dict(  # ⿰氵造
   crop={1: '⿰朔辶 (遡)', 2: '⿰氵靳 (澵)', 3: 'solid circle', 4: '⿰虫/⊗+丨丨 (㶬-like)', 5: 'solid bars'},
   donor_6C35={1: 'solid leaf', 2: 'key-like solid', 3: 'key-like solid', 4: '⿱口口口 with a stroke (counting rod-like)', 5: 'solid arrow'},
   donor_9020={1: '造 itself', 2: '造 itself', 3: '造 itself', 4: '造 itself', 5: '造 itself'},
   same_form=[], conclusion='未发现同形字'),
 'e726': dict(  # ⿰口默
   crop={1: 'solid circle', 2: 'solid 山-like bars', 3: '⿰犭+獵-like', 4: '⿱⿰糹言木 (疉-like)', 5: '⿰虫/⊗+丨丨 (㶬-like)'},
   donor_53E3={1: '口 itself', 2: '口 with an inner vertical (凹-like)', 3: '⿰人口-like (内 turned)', 4: '⿰口十 (叶)', 5: 'solid ∩'},
   donor_9ED8={1: '默 itself', 2: '默 itself', 3: '默 itself', 4: '默 itself', 5: '黙 (⿱黑犬 variant)'},
   same_form=[], conclusion='未发现同形字'),
 '2ec1f': dict(  # ⿱亦土
   crop={1: 'solid trapezoid', 2: '⿱竹+㡀-like (簋-like)', 3: 'solid column', 4: '⿱竹盡 (藎)', 5: '⿱竹+考-like (篤-like)'},
   donor_4EA6={1: '⿱一亦-like (弈-like top)', 2: '⿰亦弓 (奕-like)', 3: '㐅-like 亦 variant', 4: '⿱亦口', 5: '⿰赤赤-like (赫)'},
   donor_571F={1: '土 itself', 2: '土 itself', 3: '土 itself', 4: '⿱土+丨-like (圭-like)', 5: '⿱一丨一一 (壬-like)'},
   same_form=[], conclusion='未发现同形字'),
 'e727': dict(  # ⿰重孚
   crop={1: 'solid crown', 2: 'solid circle', 3: 'solid trapezoid', 4: 'solid crown', 5: '糟 (seal style, 米+曹)'},
   donor_91CD={1: '重 itself (heavy weight)', 2: '童-like (⿱立里)', 3: '⿱竹重 (𥫉-like)', 4: '墓', 5: '惠'},
   donor_5B5A={1: '⿱爫干-like', 2: '乳', 3: '孚 with an extra stroke', 4: '孚 itself (wide)', 5: '孚 itself'},
   same_form=[], conclusion='未发现同形字'),
 'e728': dict(  # ⿰嘼𡥉
   crop={1: 'solid crown', 2: 'solid circle', 3: 'solid crown', 4: 'solid trapezoid', 5: 'seal style'},
   donor_563C={1: '嘼 itself (0.07)', 2: '嘼 variant (⿱吅田)', 3: '曺 (⿱吅日)', 4: '書', 5: '寶-like (seal)'},
   donor_21949={1: 'heavy: 子 under 又又-like strokes (㝉-like)', 2: 'heavy: 子 under 事-like strokes', 3: 'heavy 桑 (⿱又又木)', 4: 'solid circle', 5: 'solid crown'},
   same_form=[], conclusion='未发现同形字'),
 'e729': dict(  # ⿱宷火
   crop={1: 'seal style', 2: 'heavy ⿱丷米 (类-like)', 3: 'heavy 夾', 4: 'heavy 肅-like', 5: 'seal style'},
   donor_5BB7={1: '來-like (not 宷; corrected 2026-12-05)', 2: '來', 3: '莱 (⿱艹來)', 4: '乘', 5: '⿱木世-like (𣐊)'},
   donor_706B={1: '火 itself (heavy)', 2: '⿱一火-like', 3: '⿱米火-like (類/炎-like)', 4: 'heavy 夾', 5: '⿱一火-like'},
   same_form=[], conclusion='未发现同形字（粗組合查詢的頭名 U+F8BD7 我在 325 px 下讀成過同形，用戶 2026-12-05 指出不是：宀下不是米）'),
 '32746': dict(  # ⿰山不
   crop={1: '⿰山不 — every part and arrangement match the target (zoomed: 山 left, 不 right)', 2: '輦-like (⿰車⿰卒卒)', 3: '虫+氏 (蚔-like)', 4: '⿰金族 (鏃-like)', 5: 'seal style'},
   donor_5C71={1: '山 itself (heavy)', 2: '⿱山由 (峀)', 3: 'seal style', 4: 'seal style', 5: 'solid circle with a cross'},
   donor_4E0D={1: '孚', 2: '木 with 不 (𣏒-like)', 3: '孚 itself (wide)', 4: '⿱一𠆢-like', 5: '⿱一不-like'},
   same_form=['U+F0017'], conclusion='发现同形字：planef U+F0017（原刻裁片查詢第 1 名，1.50）'),
 'e72a': dict(  # ⿱𡷈甫
   crop={1: 'seal style', 2: 'seal style', 3: 'seal style, 獻/鬳-like', 4: 'solid crown', 5: 'seal style'},
   donor_21DC8={1: '甫 with a 屮-like top', 2: '盡-like (⿱⿰屮屮皿)', 3: '⿱⺊虫-like', 4: '⿱⺊虫-like', 5: '亯/毫-like'},
   donor_752B={1: '甫 (heavy weight)', 2: '甫 (heavy weight)', 3: '甫 variant', 4: '官/宿-like', 5: '甫 variant'},
   same_form=[], conclusion='未发现同形字'),
 '32797': dict(  # ⿰山鬳
   crop={1: 'solid crown', 2: 'seal style', 3: 'seal style', 4: 'seal style', 5: 'seal style'},
   donor_5C71={1: '山 itself (heavy)', 2: '⿱山由 (峀)', 3: 'seal style', 4: 'seal style', 5: 'solid circle with a cross'},
   donor_9B33={1: '鬳 itself (0.56)', 2: '鬳 itself', 3: '獻-like (⿰鬳犬)', 4: '鬳 variant', 5: '鬳 variant'},
   same_form=[], conclusion='未发现同形字'),
 'e72b': dict(  # ⿰丸弓
   crop={1: '⿱宀? with 口 (㡯/庤-like)', 2: 'seal style', 3: 'seal style', 4: 'seal style', 5: 'seal style'},
   donor_4E38={1: '⿱宀儿 (宂/亢-like)', 2: '丸 with an extra stroke', 3: '氣/氛-like', 4: '火 (heavy)', 5: '瓮-like (⿱公乙)'},
   donor_5F13={1: '弓 itself', 2: '弓 itself', 3: '弓 itself', 4: '寫-like (⿱冖与)', 5: '寫-like'},
   same_form=[], conclusion='未发现同形字'),
 'e72c': dict(  # ⿰足𢾿
   crop={1: 'solid crown', 2: 'solid circle', 3: 'heavy 率/辛-like', 4: 'seal style', 5: 'seal style'},
   donor_8DB3={1: '是', 2: '是 variant (⿱日⺊龰)', 3: '是 variant', 4: '是 variant', 5: '受/爰-like'},
   donor_22FBF={1: '㪩/敵-like (left 亠/方, not 來)', 2: '敲', 3: '鼖-like', 4: '⿰厂/雁-like + 攵', 5: '⿰羽攵 (翓-like)'},
   same_form=[], conclusion='未发现同形字'),
 'e72d': dict(  # ⿱卻心
   crop={1: '匑/勻-like', 2: 'seal style 斗', 3: '悤 (⿱囱心)', 4: 'seal style', 5: 'heavy 印-like'},
   donor_537B={1: '御', 2: '郄/郇-like', 3: '郚', 4: '鄀', 5: '鄱/酃-like'},
   donor_5FC3={1: 'heavy 𠔼/宁-like', 2: 'solid blob', 3: '心 itself', 4: 'heavy 屯/凵-like', 5: '仑/𠆢-like'},
   same_form=[], conclusion='未发现同形字'),
 'e72e': dict(  # ⿱𢞎心
   crop={1: 'seal style', 2: 'solid crown', 3: 'seal style', 4: 'seal style', 5: 'seal style'},
   donor_2278E={1: '備 itself (0.84)', 2: '備-like', 3: '憊 (⿱備心)', 4: '懊 (⿰忄奥)', 5: '備/㣇-like'},
   donor_5FC3={1: 'heavy 𠔼/宁-like', 2: 'solid blob', 3: '心 itself', 4: 'heavy 屯/凵-like', 5: '仑/𠆢-like'},
   same_form=[], conclusion='未发现同形字'),
 '317ab': dict(  # ⿰忄柬
   crop={1: '悚 (⿰忄束)', 2: 'solid circle', 3: 'solid crown', 4: '⿰忄柬 — every part and arrangement match the target', 5: 'heavy 卌-like'},
   donor_5FC4={1: '忄 itself', 2: '牛-like', 3: '中', 4: '十 (heavy)', 5: '十'},
   donor_67EC={1: '柬 itself', 2: '柬 itself', 3: '柬 itself', 4: '柬 itself', 5: '柬 itself'},
   same_form=['U+F1D45'], conclusion='发现同形字：planef U+F1D45（原刻裁片查詢第 4 名 1.56；粗組合查詢第 1 名 1.25）；另 plane2 的 CJK 兼容漢字 U+2F8A4 同形（檢查點 B）'),
 'e72f': dict(  # ⿰忄兾
   crop={1: 'seal style', 2: 'seal style', 3: 'seal style', 4: 'seal style', 5: 'seal style'},
   donor_5FC4={1: '忄 itself', 2: '牛-like', 3: '中', 4: '十 (heavy)', 5: '十'},
   donor_517E={1: '冀/兾 itself (北 top)', 2: '冀/兾 variant', 3: '兾-like (丷 top)', 4: 'heavy 㸚-like', 5: '棄-like'},
   same_form=[], conclusion='未发现同形字'),
 'e730': dict(  # ⿰牛戎
   crop={1: 'solid circle', 2: 'heavy seal style', 3: 'seal style 齲/齟-like', 4: 'solid ?', 5: 'heavy seal style'},
   donor_725B={1: '牛 itself', 2: '牛 itself', 3: '牛 itself', 4: '牛 itself', 5: '半'},
   donor_620E={1: '戎 itself', 2: '戎 itself', 3: '戎 itself', 4: '戎 itself', 5: '戚/袯-like'},
   same_form=[], conclusion='未发现同形字'),
 '304ab': dict(  # ⿹戈旾
   crop={1: '袯/䘮-like (戈 at right)', 2: '戜/戧-like', 3: '戎 itself', 4: '或', 5: 'seal style'},
   donor_6208={1: '戈/戉 itself', 2: '戉 variant', 3: '戋/夷-like', 4: 'heavy 夾/爽-like', 5: '吏'},
   donor_65FE={1: '⿱春-top 田 (𤱲/畫-like)', 2: '畫 variant', 3: '言', 4: '鑿/寶-like', 5: '審/葘-like'},
   same_form=[], conclusion='未发现同形字'),
 'e731': dict(  # ⿰扌𠂹
   crop={1: 'seal style', 2: 'seal style', 3: 'solid crown', 4: 'seal style', 5: 'seal style'},
   donor_624C={1: '扌 itself', 2: '木', 3: '木 (heavy)', 4: '牛', 5: '丰'},
   donor_200B9={1: '𠂹 itself', 2: 'heavy 桑 (⿱又又木)', 3: 'seal style', 4: '𠂹-like', 5: '禾'},
   same_form=[], conclusion='未发现同形字'),
 'e732': dict(  # ⿰𢪓𢪓
   crop={1: 'solid circle', 2: 'solid crown', 3: 'solid blob', 4: 'seal style', 5: 'seal style'},
   donor_22A93={1: '搚/撠-like (扌 + ?)', 2: '挐/拏 (⿰手奴)', 3: '挐 (⿰手如)', 4: '疊/壘-like', 5: '擧/擊-like'},
   same_form=[], conclusion='未发现同形字'),
 'e733': dict(  # ⿰各戈
   crop={1: '找/我-like (扌 + 戈)', 2: 'heavy seal style', 3: '斌/赥-like (文 + 戈)', 4: '㦴/戣-like', 5: '栽/烖-like (土/火 + 戈)'},
   donor_5404={1: 'heavy 夂', 2: '客/絡-like (⿱夂口)', 3: '客', 4: '客', 5: '客/萒-like'},
   donor_6208={1: '戈/戉 itself', 2: '戉 variant', 3: '戋/夷-like', 4: 'heavy 夾/爽-like', 5: '吏'},
   same_form=[], conclusion='未发现同形字'),
 'e734': dict(  # ⿰木䕏
   crop={1: 'heavy 卌-like', 2: 'solid circle', 3: 'heavy seal style', 4: '桅-like (⿰木厄/㔾)', 5: 'heavy 攀/藥-like'},
   donor_6728={1: '木 itself', 2: '半', 3: 'solid arrow', 4: '禾', 5: '永'},
   donor_454F={1: '蘘 (⿱艹襄)', 2: '蘘', 3: '蘘', 4: '蘘', 5: '蘘 variant'},
   same_form=[], conclusion='未发现同形字'),
 'e735': dict(  # ⿰𡏳欠
   crop={1: 'seal style', 2: 'seal style', 3: 'seal style', 4: 'seal style', 5: 'seal style'},
   donor_213F3={1: '墓 (⿱莫土: has 大, the target has none)', 2: '墓', 3: '墓', 4: '墓', 5: '墓'},
   donor_6B20={1: '火 (heavy)', 2: 'heavy 夾/爽-like', 3: '焚', 4: '央', 5: '央'},
   same_form=[], conclusion='未发现同形字'),
 '31674': dict(  # ⿰女歡
   crop={1: 'heavy seal style', 2: 'heavy 桑', 3: 'solid crown', 4: 'seal style', 5: 'seal style'},
   donor_5973={1: '女 itself', 2: '女 itself', 3: 'heavy 亼/夵-like', 4: '女/夊-like', 5: '責-like (⿱?貝)'},
   donor_6B61={1: '歡 itself', 2: '歡 itself', 3: '歡 itself', 4: '歡 itself', 5: '歡 itself'},
   same_form=[], conclusion='未发现同形字'),
 'e736': dict(  # ⿱牛匕
   crop={1: 'solid arrow', 2: 'heavy 卌-like', 3: 'solid arrow + 甶', 4: '遠/薳-like', 5: '躉/濤-like'},
   donor_725B={1: '牛 itself', 2: '牛 itself', 3: '牛 itself', 4: '牛 itself', 5: '半'},
   donor_5315={1: '匕 itself', 2: '乀/之-like', 3: '乚/匕', 4: '匕 itself', 5: 'heavy 兔/亀-like'},
   same_form=[], conclusion='未发现同形字'),
 'e737': dict(  # ⿰𠂤來
   crop={1: '⿰目米 (眯-like)', 2: '⿰目來 (no 丿 on the 目; zoomed)', 3: '皟-like (⿰白?)', 4: '皞/皟-like (⿰白?)', 5: '⿰目柬 (暕; zoomed)'},
   donor_200A4={1: '冏/甹-like', 2: '冊/冏-like', 3: '冒/冐-like (⿱冃目)', 4: '冊-like', 5: '窗/窓-like'},
   donor_4F86={1: '來 itself', 2: '來 itself', 3: '來/栞-like', 4: '來 itself', 5: '來/穀-like'},
   same_form=[], conclusion='未发现同形字（粗組合查詢的頭名 U+F0DFE 我在 325 px 下讀成過同形，用戶 2026-12-05 指出不是：左半不是𠂤）'),
 'e738': dict(  # ⿱䜌正
   crop={1: 'heavy 卌-like', 2: 'heavy 卌-like', 3: 'heavy 攀/藥-like', 4: 'solid circle', 5: 'heavy ⿱人?止-like'},
   donor_470C={1: '䜌 itself', 2: '䜌 itself', 3: 'solid circle', 4: '䜌 itself', 5: 'heavy 㸚-like'},
   donor_6B63={1: '正 with a 宀/冖-like top', 2: '正 with a 宀/冖-like top', 3: '匚-like', 4: '玉/壬', 5: '伍/五'},
   same_form=[], conclusion='未发现同形字（plane2 U+239B1 與 planef U+F2268 是字頭 ⿱䜌止，比正字少頂上一橫，放大並對原刻字頭核過）'),
 '30007': dict(  # ⿰丂丂
   crop={1: 'solid crown', 2: 'solid crown', 3: '⿱艹?丂-like (芀-like)', 4: 'heavy 骂/罵-like', 5: 'seal style'},
   donor_4E02={1: '丂 itself', 2: '丂 variant (⺄-like)', 3: 'heavy 丂/雩-like', 4: 'solid crown', 5: 'heavy 亏/雩-like'},
   same_form=['U+F708C'], conclusion='发现同形字：planef U+F708C（粗組合查詢第 1 名 0.72；原刻裁片查詢的前 5 名裡沒有它）'),
 '31ecb': dict(  # ⿰羊毛
   crop={1: 'seal style 闕/闣-like', 2: 'solid circle', 3: 'heavy 充/㒸-like', 4: 'seal style', 5: 'seal style'},
   donor_7F8A={1: '羊 itself', 2: '羊/半-like', 3: '羊 itself', 4: '半', 5: '半'},
   donor_6BDB={1: '碣/堨-like (⿰石曷)', 2: '黽/鼋-like', 3: '毛 itself', 4: '垣/𡉚-like', 5: '⿱?电/黾-like'},
   same_form=[], conclusion='未发现同形字'),
 'e739': dict(  # ⿰氵⿱八口
   crop={1: 'seal style', 2: 'seal style', 3: 'seal style', 4: 'seal style', 5: 'seal style 外/㕵-like'},
   donor_6C35={1: 'solid leaf', 2: 'heavy ?-like', 3: 'heavy 𠃛/𠓜-like', 4: 'heavy 卝/𢆉-like', 5: 'solid arrow'},
   donor_516B={1: '八 itself', 2: 'heavy 人/八', 3: '⿱⺌八 (㒲/㷠-like)', 4: '儿', 5: 'heavy 六/亢-like'},
   donor_53E3={1: '口 itself', 2: '口/⿰丨口', 3: '⿰?口 with 丿 (𠮛-like)', 4: '⿱⺊口', 5: 'heavy ∩'},
   same_form=[], conclusion='未发现同形字'),
}
