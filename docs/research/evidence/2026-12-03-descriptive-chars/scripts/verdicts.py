import os as _os; WORK=_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))  # 证据目录（数据文件所在；脚本原先在 /tmp/rare-chars 里运行）
# category: A=not a rare char; B=encoded & a project font has the glyph; C=encoded, no project font has it; D=not encoded
# (page,k): dict(cat, ids, cp, note[, alt])  -- ids = structure read from the woodblock print (not from the site's description)
# alt = an encoded character with the same components in a different arrangement (merge candidate, user decides)
# glyph_diff = the project font's glyph for cp is arranged differently from the print (B only)
V = {
 (744,0):  dict(cat='B', ids='⿸厂巾', cp=0x2BA02, note='站方寫「厂下巾」（上下）；Unicode 同字記作 ⿸，厂在上、撇沿巾左側下垂，與原刻一致'),
 (762,0):  dict(cat='D', ids='⿰𠘭几', cp=None, alt=0x20AE0, note='𠘭 在左、几 在右的異體字；字頭 𠫠 是 𠘭 上、几 下的上下式，是兩個字，另補一字（Unicode 只有 𠫠）'),
 (775,0):  dict(cat='D', ids='⿰出叕', cp=None, alt=0x20B74, note='出 在左、叕 在右的異體字；字頭 𠭴 是 叕 左 出 右，左右相反，是兩個字，另補一字'),
 (897,0):  dict(cat='D', ids='⿱𣪫心', cp=None, note='𣪫 在上、心在下橫貫全寬，站方「下」正確；與 @2803 是同一個字'),
 (902,0):  dict(cat='D', ids='⿰虫亨', cp=None, note=''),
 (918,0):  dict(cat='D', ids='⿱炙肉', cp=None, note='前一格是 膹（U+81B9），勿混'),
 (945,0):  dict(cat='D', ids='⿰氵造', cp=None, note=''),
 (983,0):  dict(cat='D', ids='⿰口默', cp=None, note='與下一處同一字，佔一個字位即可'),
 (983,1):  dict(cat='D', ids='⿰口默', cp=None, note='與上一處同一字'),
 (1057,0): dict(cat='C', ids='⿱亦土', cp=0x2EC1F, note='「與…同」裡列舉的異體；字頭 𡊄（U+21284，⿱厶圶）是另一個字'),
 (1226,0): dict(cat='B', ids='⿰土吉', cp=0x212E5, note='土左吉右，與站方描述一致；即 𡋥（plane2 有字形）'),
 (1327,0): dict(cat='D', ids='⿰重孚', cp=None, alt=0x219A2, note='原刻重左孚右；字頭 𡦢（⿰孚重）左右與此相反，其後的 𠄉 又是另一形；Unicode 無 ⿰重孚'),
 (1329,0): dict(cat='D', ids='⿰嘼𡥉', cp=None, note=''),
 (1369,0): dict(cat='D', ids='⿱宷火', cp=None, note=''),
 (1473,0): dict(cat='C', ids='⿰山不', cp=0x32746, note='勿與下一格的 㞸（U+37B8，⿱山不，plane0 有）混同'),
 (1491,0): dict(cat='B', ids='⿱山居', cp=0x2D5B1, note=''),
 (1520,0): dict(cat='D', ids='⿱𡷈甫', cp=None, note=''),
 (1535,0): dict(cat='C', ids='⿰山鬳', cp=0x32797, note=''),
 (1595,0): dict(cat='B', ids='⿰巾貴', cp=0x2D635, note='不是 幘（U+5E58，⿰巾責）——原刻右上是「中」不是「龶」'),
 (1624,0): dict(cat='B', ids='⿰盾攴', cp=0x2D8FD, note='站方寫「盾支」，Unicode 無 ⿰盾支，原刻右半是 攴'),
 (1708,0): dict(cat='D', ids='⿰丸弓', cp=None, alt=0x223AB, note='原刻丸左弓右；同頁字頭 𢎫（U+223AB，⿰弓丸）是弓左丸右，左右相反，是兩個字，另補一字。站方寫「丸下弓」（上下式），與原刻不符'),
 (1776,0): dict(cat='D', ids='⿰足𢾿', cp=None, note=''),
 (1877,0): dict(cat='D', ids='⿱卻心', cp=None, alt=0x2272D, note='卻在上、心在下，站方「下」正確；與字頭 𢜭（⿰忄卻）部件相同、排列不同'),
 (1917,0): dict(cat='D', ids='⿱𢞎心', cp=None, note='𢞎 在上、心 在下橫貫全寬，與字頭 憊（⿱備心）同式；不是左忄右㥯的 懚'),
 (1945,0): dict(cat='C', ids='⿰忄柬', cp=0x317AB, note='大字字體已收，小字三份皆無；站方 1885 頁有此字頭（序號 08455），本地無 SVG'),
 (1947,0): dict(cat='D', ids='⿰忄兾', cp=None, note='右半是 兾（上 丷、下 異）；字頭 懻 的右半是 冀（上 北），俗字與字頭是兩個字，另補一字'),
 (1970,0): dict(cat='D', ids='⿰牛戎', cp=None, note=''),
 (1978,0): dict(cat='C', ids='⿹戈旾', cp=0x304AB, note='戈在上、斜筆沿旾左側下垂，下從旾（屯日）；字頭 𢧔（U+229D4，⿹戈春）下從春，是兩個字；同帶中線行 14–15 的大字是下一條的字頭 戠，不是本字'),
 (2081,0): dict(cat='D', ids='⿰扌𠂹', cp=None, note='與 E705（⿰口𠂹）同類不同字'),
 (2102,0): dict(cat='D', ids='⿰𢪓𢪓', cp=None, note='兩個 𢪓（⿱与手）並列、各自帶手；字頭 𢮠（U+22BA0，⿱⿰与与手）底部一橫通貫，不同'),
 (2246,0): dict(cat='B', ids='⿰口攴', cp=0x2D1C5, note='右半是 攴：取字形成攴的 𭇅 U+2D1C5（plane2），不是攵旁的 呚 U+545A（兩個碼位在 CHISE 裡都記作 ⿰口攴）'),
 (2272,0): dict(cat='B', ids='⿰方亶', cp=0x2D946, note=''),
 (2289,0): dict(cat='D', ids='⿰各戈', cp=None, alt=0x39B4, note='各 在左、戈 在右的左右式，不是半包圍的 㦴 U+39B4（⿹戈各）；本條字頭的碼位 U+3ABE 在索引裡記作 ⿰各斤、plane0 字形右半作 斤，用戶已定另補一字，不動字頭的碼位與字形'),
 (2494,0): dict(cat='A', ids=None, cp=None, note='不是生僻字：詩題「穫下潠」三字各佔一格；用戶定可忽略，不處理'),
 (2494,1): dict(cat='A', ids=None, cp=None, note='不是生僻字：詩題「與從弟」三字各佔一格；用戶定可忽略，不處理'),
 (2497,0): dict(cat='B', ids='⿰天天', cp=0x2D448, note=''),
 (2656,0): dict(cat='D', ids='⿰木䕏', cp=None, note=''),
 (2725,0): dict(cat='B', ids='⿱穴臼', cp=0x2E0FC, note=''),
 (2734,0): dict(cat='D', ids='⿰𡏳欠', cp=None, note=''),
 (2741,0): dict(cat='C', ids='⿰女歡', cp=0x31674, note='與前一格 孉（U+5B49，⿰女雚）是兩個字；站方詞條庫裡 𧆒 是另一條（武英殿 5122 頁），本頁這條站方無文'),
 (2749,0): dict(cat='D', ids='⿱牛匕', cp=None, alt=0x725D, note='字頭 𣥅（U+23945，⿱止匕）是另一形；Unicode 只有左右式的 牝（⿰牛匕）'),
 (2765,0): dict(cat='B', ids='⿰去來', cp=0x2BA2C, note=''),
 (2765,1): dict(cat='D', ids='⿰𠂤來', cp=None, note=''),
 (2765,2): dict(cat='D', ids='⿱䜌正', cp=None, note=''),
 (2766,0): dict(cat='C', ids='⿰丂丂', cp=0x30007, note=''),
 (2768,0): dict(cat='B', ids='⿱巛歺', cp=0x2D5FF, note=''),
 (2803,0): dict(cat='D', ids='⿱𣪫心', cp=None, note='與 @897 是同一個字（𣪫 上心下；站方「下」正確）'),
 (2841,0): dict(cat='C', ids='⿰羊毛', cp=0x31ECB, note='CHISE 記作 ⿺毛羊，原刻羊左毛右；本機四份字體都沒有它的字形，字形待核'),
 (2937,0): dict(cat='D', ids='⿰氵⿱八口', cp=None, alt=0x23CB5, note='右半是八上口下（八 是分筆的短撇與捺）。兩行下的「沿」右半是几上口下；Unicode 收的 𣲵 U+23CB5（同頁 𣲵 條的字頭，康熙 0614.150）右半是口上八下。三個字外形都不同，另補一字'),
}
# 2026-12-04 per-token re-audit. The user pointed out that @1226 is left-right; every token was then re-read from an
# enlarged cell crop (raw | binarised with a centre cross | beside the font glyph) without looking at the earlier verdict,
# and the reading was compared with the earlier verdict, the site's description and the font glyph.
# (page,k): dict(was=<earlier verdict>, why=<why the earlier reading was wrong>[, by='user'][, mid=<an intermediate verdict that was also wrong>]). Tokens not
# listed were confirmed as recorded. was.position / was.pixel_box mark an entry whose structure and codepoint stood but whose cell on the original image was
# wrong. by='user' marks the second round (2026-12-04): the user went through the report in page order and ruled that seven described
# forms had been conflated with the head character or with a look-alike encoded character; each ruling was then checked on the print
# at high zoom (audit2/user-<page>.jpg) and holds. mid marks the one that the re-check got wrong again (@2937: the user then pointed
# out that the described form is 八 over 口, while 𣲵 U+23CB5 is 口 over 八).
# by='crop' marks the fifth round (2026-12-04): found by the assistant while cutting the verify crops for the real
# replenishment — the print is ⿰丸弓 (left-right), the survey had recorded the site's 丸下弓 as ⿱丸弓.
AUDIT = {
 (897,0):  dict(was=dict(cat='D', ids='⿰𣪫心'), why='心在字格下方橫貫全寬，讀成了心在右'),
 (1226,0): dict(was=dict(cat='D', ids='⿱吉土', slot='U+E725'), why='把土左吉右讀成了吉上土下'),
 (1877,0): dict(was=dict(cat='D', ids='⿰卻心'), why='心在字格下方橫貫全寬，讀成了心在右'),
 (1978,0): dict(was=dict(cat='C', ids='⿹戈旾', position='第6帶帶中線大字格（跨兩小列）行14–15（一大字格）', pixel_box=[485, 1867, 641, 2056]),
              why='原圖字格框錯：框到的是同帶中線上的大字，即下一條的字頭 戠，形近 ⿹戈旾 而被當成本字；本字在字頭 𢧔 下左小列第 5 行'),
 (2803,0): dict(was=dict(cat='D', ids='⿰𣪫心'), why='同 @897'),
 (762,0):  dict(was=dict(cat='B', ids='⿰𠘭几', cp=0x20AE0), by='user', why='把「亦作」的字當成了字頭本身：原刻 𠘭 在左、几 在右，字頭 𠫠 是上下式，是兩個字'),
 (775,0):  dict(was=dict(cat='B', ids='⿰出叕', cp=0x20B74), by='user', why='同上：原刻 出 左 叕 右，字頭 𠭴 是 叕 左 出 右'),
 (1917,0): dict(was=dict(cat='B', ids='⿰忄㥯', cp=0x61DA), by='user', why='把心在下、橫貫全寬的上下式讀成左忄右㥯，判成了 懚；原刻是 𢞎 上心下，與字頭 憊 同式'),
 (1947,0): dict(was=dict(cat='B', ids='⿰忄冀', cp=0x61FB), by='user', why='只看了右半底下的 共，沒看頂上是 丷 還是 北：原刻右半是 兾，不是字頭的 冀'),
 (2246,0): dict(was=dict(cat='B', ids='⿰口攴', cp=0x545A), by='user', why='構形記對了（攴），碼位卻給了攵旁的 呚；原刻右半上是 卜 式的豎筆，應取 𭇅 U+2D1C5'),
 (2289,0): dict(was=dict(cat='B', ids='⿰各戈', cp=0x39B4), by='user', why='構形記對了（各左戈右），碼位卻給了半包圍的 㦴 U+39B4（⿹戈各）；左右式的 ⿰各戈 在 IDS 索引裡沒有同形字'),
 (2937,0): dict(was=dict(cat='B', ids='⿰氵㕣', cp=0x6CBF), by='user', mid=dict(cat='B', ids='⿰氵㕣', cp=0x23CB5),
              why='兩次都錯：先把「古作」之字當成了沿（沿 的右半是帶鉤的 几 上口下）；複核時改取 𣲵，又把 八 的捺腳讀成連筆的 𠂊、把字體裡 𣲵（口上八下）的字形看反成八上口下。同頁 𣲵 條的大字字頭與兩處小字 𣲵 都是口上八下，本字是八上口下'),
 (1708,0): dict(was=dict(cat='D', ids='⿱丸弓', alt=0x223AB), by='crop', why='盤點時照站方的「丸下弓」記成上下式，又把字頭 𢎫 讀成丸左弓右。真正補錄裁原刻遮罩時放大核對（audit2/corrected-1708-arrangement.jpg）：原刻「亦作」之字是丸左弓右，字頭（同頁第 7 帶中線行 9–10 的大字）是弓左丸右，兩者左右相反。審核卡上的原刻字格本來就是左右式，盤點與模擬兩輪都沒有看出；類別、字位與「另補一字」的裁定不變，構形改為 ⿰丸弓'),
}
