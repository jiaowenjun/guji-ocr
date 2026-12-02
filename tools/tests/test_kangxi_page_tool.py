#!/usr/bin/env python3
"""kangxi_page_tool 纯函数单测（stdlib unittest，零外部依赖、零数据依赖）。

只测抽出的纯函数（A/B/C 级封装）；I/O 编排（cmd_add/_prefetch_pipeline 等）
由 tools/eval/ 的回放脚本覆盖（两级测试策略）。用例来源：各函数 docstring
与实现在档的踩坑记录（@313 周期振荡、@334 折点坍缩、@339 双空行…）。

运行：python3 -m unittest discover -s tools/tests -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))

import kangxi_page_tool as kpt  # noqa: E402


def distinct_chars(n: int, start: int = 0x4E00) -> str:
    """n 个互不相同的汉字（对齐用例构造）。"""
    return "".join(chr(start + i) for i in range(n))


# ---- A1 对齐判信 ----


class TestAlignCut(unittest.TestCase):
    def test_clean_prefix_cut(self):
        """候选前缀 = 页面全文 → 裁点在 OCR 全长处。"""
        page_txt = distinct_chars(40)
        end, why = kpt._align_cut(page_txt + distinct_chars(40, 0x5000), page_txt)
        self.assertEqual(end, 40)
        self.assertEqual(why, "")

    def test_too_short_rejected(self):
        """裁点 <20 字拒绝（页面过小无连续性证据）。"""
        ocr = distinct_chars(10)
        end, why = kpt._align_cut(ocr + "甲乙", ocr)
        self.assertIsNone(end)
        self.assertIn("过短", why)

    def test_low_coverage_rejected(self):
        """匹配零星（无大面积匹配块）→ 拒绝。"""
        cand = distinct_chars(60)
        ocr = distinct_chars(60, 0x6000) + cand[:3]  # 只 3 字真匹配
        end, why = kpt._align_cut(cand, ocr)
        self.assertIsNone(end)

    def test_zero_matching_blocks_rejected(self):
        """两串非空但零公共块（@358：残缺 OCR 单字与续文无交集）→ 拒绝而非崩溃。"""
        end, why = kpt._align_cut(distinct_chars(40), distinct_chars(40, 0x9000))
        self.assertIsNone(end)
        self.assertIn("零匹配", why)

    def test_full_page_span_uses_ocr_side(self):
        """full_page=True 判信按 OCR 侧：候选远大于页面仍可裁（@334 场景）。"""
        ocr = distinct_chars(50)
        cand = ocr + distinct_chars(200, 0x7000)  # 候选 250 字，页面 50 字
        end, _ = kpt._align_cut(cand, ocr, full_page=True)
        self.assertEqual(end, 50)

    def test_tail_retraction(self):
        """末段伪匹配回缩：真匹配断流后的孤字（山）不虚增末界（@331 场景）。"""
        page_real = distinct_chars(60)  # 真页 60 字（不含「山」）
        cand = page_real + distinct_chars(10, 0x8000) + "山"  # 溢出段尾的孤字
        ocr = page_real + "山"  # OCR 尾把溢出某字读成「山」
        end, why = kpt._align_cut(cand, ocr, full_page=True)
        self.assertEqual(end, 60)
        self.assertIn("回缩", why)


# ---- A2 宿主标记解析 ----


class TestFindHostMarks(unittest.TestCase):
    def test_explicit_variants_skipped(self):
        """古文标签和变体分行，变体不是宿主。"""
        self.assertEqual(kpt.find_host_marks("#(三)#中\n古文\n#𠁧𠁩"), [("中", 6)])

    def test_standalone_variant_lines_skipped(self):
        """独占式 @313：#丁 + 古文 + 变体 #行。"""
        self.assertEqual(kpt.find_host_marks("#丁\n古文\n#𠆤"), [("丁", 2)])

    def test_bare_ligature_takes_last_char(self):
        """糖连写 #丶宔 ≡ #丶#宔：宿主取串末字。"""
        self.assertEqual(kpt.find_host_marks("#丶宔"), [("宔", 3)])

    def test_separate_guwen_marker(self):
        """主字头后的标点及跨行古文不改变宿主 丹。"""
        self.assertEqual(kpt.find_host_marks("#(三)丹，\n古文：\n#𠁿㣋"), [("丹", 5)])


# ---- A3 续入锚定 ----


class TestLocateTail(unittest.TestCase):
    def test_short_prefix_uses_page_opening_not_later_repeated_phrase(self):
        entry = "廣韻" + distinct_chars(32) + "廣韻" + distinct_chars(32, 0x8000)
        self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n=entry[2:]), (2, ""))
        self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n=entry[36:]),
                         (None, "short_ocr_mismatch"))

    def test_short_prefix_tolerates_two_ocr_errors_in_opening(self):
        entry = "廣韻" + distinct_chars(32)
        opening = list(entry[2:])
        opening[8], opening[20] = "甲", "乙"
        self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n="".join(opening)), (2, ""))

    def test_terminal_short_remainder_uses_next_head_after_two_positional_errors(self):
        entry = "廣韻集韻𠀤竹律切音㤕短貌"
        observed = "𡖖竹律切音怞短貌伯"
        self.assertEqual(
            kpt.locate_tail(entry, "廣韻集韻", opening_n=observed, next_head_n="伯"),
            (4, ""),
        )
        # 开头几字的位置匹配不依赖下一字头：本页 OCR 开头就是余文（𠀤 被读成 𡖖、
        # 㤕 被读成 怞）即续入，不管后面有没有读出下一字头
        for opening, head in ((observed, None), (observed, "估"), (observed[:-1], "伯")):
            with self.subTest(opening=opening, head=head):
                self.assertEqual(
                    kpt.locate_tail(entry, "廣韻集韻", opening_n=opening,
                                    next_head_n=head),
                    (4, ""),
                )
        # 开头另有多出的字仍不接受
        self.assertEqual(
            kpt.locate_tail(entry, "廣韻集韻", opening_n="甲" + observed, next_head_n="伯"),
            (None, "short_ocr_mismatch"),
        )

    def test_short_remainder_is_confirmed_by_its_first_characters(self):
        """余文不足 8 字时「连续 8 字」永远凑不齐：改为开头几字的位置匹配
        （@527 㒕：余文 8 字、OCR 错 2 字；@466 俞：余文 1 字）。"""
        entry = "玉篇烏江切音央㒕佭不伏也"
        self.assertEqual(kpt.locate_tail(entry, "玉篇烏江", opening_n="切音央傕侔不伏也解集韻舉蟹切"),
                         (4, ""))
        self.assertEqual(kpt.locate_tail("俗兪字", "俗兪", opening_n="字俟廣韻布梗切集韻百猛切"),
                         (2, ""))

    def test_fanqie_mark_is_wildcard_for_ocr(self):
        """𠀤 OCR 从不读对（读成 夶 等形近字或漏掉）：比较时按通配（@529 㒚）。"""
        entry = "廣韻集韻韻會𠀤於靳切音懚依人也"
        for opening in ("韻會夶於靳切音憶依人也又廣韻集", "韻會於靳切音憶依人也又廣韻集"):
            with self.subTest(opening=opening):
                self.assertEqual(kpt.locate_tail(entry, "廣韻集韻", opening_n=opening), (4, ""))

    def test_page_starting_with_its_own_headword_has_no_continuation(self):
        """本页 OCR 开头就是本页首字头的大字：页首没有续文，不因余文很短而放宽。"""
        entry = "廣韻集韻渠尤切音求" + distinct_chars(10, 0x8000)
        self.assertEqual(
            kpt.locate_tail(entry, "廣韻集韻", opening_n="伯唐韻集韻正韻博陌切音百", next_head_n="伯"),
            (None, "short_ocr_mismatch"),
        )

    def test_trusted_tail_skips_ocr_confirmation(self):
        """前页已校对、尾部可信（校对页的页首检查）时不要求 OCR。"""
        entry = "廣韻" + distinct_chars(32)
        self.assertEqual(kpt.locate_tail(entry, "廣韻", confirm=False), (2, ""))
        self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n=entry[36:], confirm=False), (2, ""))

    def test_unique_tail_suffix_pins_the_end_despite_edition_difference(self):
        """尾部中段与库文版本异文、覆盖率不到 0.9（@479 倡：史記樂書／春秋元命包）：
        末 6 字在词条内只出现一次即钉住末界。"""
        head, mid, end6, after = distinct_chars(20), "翼星爲樂庫爲天倡主", distinct_chars(6, 0x9000), distinct_chars(12, 0xA000)
        entry = head + "春秋元命包" + mid + end6 + after
        located, why = kpt.locate_tail(entry, head + "史記樂書卷五" + mid + end6)
        self.assertEqual((located, why), (len(head) + 5 + len(mid) + len(end6), ""))

    def test_tail_end_ignores_far_single_character_match(self):
        """前页尾部末字与库文不同时，那个字会被匹配到后文同字：末界不能取
        「最远的块尾」（@505「註」跳 32 字），只接两侧贴近的后续块。"""
        body = distinct_chars(41)
        entry = body + "車釋文" + distinct_chars(30, 0x8000) + "註" + distinct_chars(9, 0x9000)
        located, _ = kpt.locate_tail(entry, body + "小車註")
        self.assertEqual(located, len(body) + 1)

    def test_short_text_must_be_an_exact_entry_prefix(self):
        entry = distinct_chars(32) + "廣韻" + distinct_chars(32, 0x8000)
        self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n=entry[34:]),
                         (None, "short_prefix"))

    def test_short_prefix_needs_sufficient_ocr_at_page_start(self):
        entry = "廣韻" + distinct_chars(32)
        for opening, reason in [(None, "short_ocr_missing"), ("", "short_ocr_missing"),
                                (entry[2:9], "short_ocr_mismatch"),
                                ("甲乙" + entry[2:], "short_ocr_mismatch"),
                                (distinct_chars(24, 0x8000) + entry[2:], "short_ocr_mismatch")]:
            with self.subTest(opening=opening):
                self.assertEqual(kpt.locate_tail(entry, "廣韻", opening_n=opening), (None, reason))

    def test_head_only_can_continue_when_ocr_confirms_entry_start(self):
        entry = distinct_chars(32)
        self.assertEqual(kpt.locate_tail(entry, "", opening_n=entry), (0, ""))

    def test_complete_short_entry_has_no_continuation(self):
        self.assertEqual(kpt.locate_tail("俗字", "俗字"), (None, "fully"))

    def test_exact_substring(self):
        entry = distinct_chars(40)
        end, why = kpt.locate_tail(entry, entry[10:28])
        self.assertEqual(end, 28)
        self.assertEqual(why, "")

    def test_tolerates_single_edit(self):
        """站点文本少一字：容差对齐仍定位（@334 场景）。改动须在锚定前缀
        （首 8 字）之后，否则锚定整体失败。"""
        entry = distinct_chars(40)
        tail = list(entry[10:30])
        tail[15] = "改"  # 个别校订差异（锚定前缀 tail[:15] 不受影响）
        end, _ = kpt.locate_tail(entry, "".join(tail))
        self.assertEqual(end, 30)

    def test_anchor_failure(self):
        entry = distinct_chars(40, 0x4E00)
        tail = distinct_chars(20, 0x9000)  # 完全不同
        end, why = kpt.locate_tail(entry, tail)
        self.assertIsNone(end)
        self.assertEqual(why, "anchor")

    def test_low_coverage(self):
        """后半段全改：锚定靠前 8 字成功，覆盖率不足拒绝。"""
        entry = distinct_chars(40)
        tail = list(entry[10:30])
        for i in range(10, 20):
            tail[i] = chr(0xA000 + i)
        end, why = kpt.locate_tail(entry, "".join(tail))
        self.assertIsNone(end)
        self.assertTrue(why.startswith("coverage"), why)

    def test_fully_included(self):
        """尾部已覆盖库文全部 → 前页完整收录（@339→340 指引路径）。"""
        entry = distinct_chars(40)
        end, why = kpt.locate_tail(entry, entry[10:])
        self.assertIsNone(end)
        self.assertEqual(why, "fully")


# ---- A4 古文前缀剥离 ----


class TestStripGuwenPrefix(unittest.TestCase):
    def test_inline_dunhao(self):
        self.assertEqual(kpt.strip_guwen_prefix("古文#𠁿、#㣋\n殘段"), "殘段")

    def test_separate_colon_label(self):
        self.assertEqual(kpt.strip_guwen_prefix("，\n古文：\n#𠁿㣋\n殘段"), "殘段")

    def test_newline_separated_definition(self):
        """换行结束大字作用域，后续释义不被吞。"""
        self.assertEqual(kpt.strip_guwen_prefix("古文\n#𠁿、㣋\n殘段"), "殘段")

    def test_standalone_variant_line(self):
        self.assertEqual(kpt.strip_guwen_prefix("古文\n#𠆤\n釋文"), "釋文")

    def test_vertical_split_guwen(self):
        """竖排把「古文」拆两行（古\n文\n#𠀚、#𠙐）。"""
        self.assertEqual(kpt.strip_guwen_prefix("古\n文\n#𠀚、#𠙐\n釋文"), "釋文")

    def test_no_prefix_untouched(self):
        self.assertEqual(kpt.strip_guwen_prefix("釋文起句"), "釋文起句")


# ---- A5 折行纯逻辑 ----


class TestFlattenBand(unittest.TestCase):
    def test_merges_lines_strips_leading_trailing_ascii_ws(self):
        """行首尾半角空白剥、行中保留。"""
        self.assertEqual(kpt._flatten_band(["A B", "\tC\t"]), "A BC")

    def test_keeps_fullwidth_space(self):
        """全角空格是内容字符（空字格 ≡*），@312 老样式实测。"""
        self.assertEqual(kpt._flatten_band(["入聲。　"]), "入聲。　")

    def test_comment_band_keeps_newlines(self):
        self.assertEqual(kpt._flatten_band(["#□", "// 註"]), "#□\n// 註")


class TestStructuralSpans(unittest.TestCase):
    def test_hash_and_comment_lines_protected(self):
        spans = kpt._structural_spans([["#丹古文#𠁿"], ["正文", "// 註釋"]])
        # band1 全行 6 字 # 起始 → (0, 6)；band2 起点 6+1=7（\u0001 分隔），
        # "// 註釋" 行内偏移 3（正文 2 字 + 换行）→ (10, 15)
        self.assertEqual(spans, [(0, 6), (10, 15)])


class TestMapGroupOffsets(unittest.TestCase):
    def test_maps_inside_blocks_and_drops_gaps(self):
        Block = type("B", (), {})  # 轻量 matching_block 替身
        b0, b1 = Block(), Block()
        b0.a, b0.b, b0.size = 0, 0, 10
        b1.a, b1.b, b1.size = 30, 20, 5
        # 偏移 5 在块0 → 5；15 在间隙 → 丢弃；22 在块1 → 30+(22-20)=32
        self.assertEqual(kpt._map_group_offsets([b0, b1], [5, 15, 22]), [5, 32])


class TestApplyFolds(unittest.TestCase):
    def test_open_bracket_moves_before(self):
        """三种开书名号都随下文起行，句号留在上文。"""
        for opening, closing in [("【", "】"), ("〔", "〕"), ("《", "》")]:
            with self.subTest(opening=opening):
                title = f"{opening}說文{closing}丙丁"
                # 归一化序：甲0 乙1 說2 文3 丙4 丁5；折点 2 位于书名首字。
                pieces = kpt._apply_folds("甲乙。" + title, [2], [])
                self.assertEqual(pieces, ["甲乙。", title])

    def test_close_bracket_moves_after(self):
        """闭书名号随上文收尾。"""
        for opening, closing in [("【", "】"), ("〔", "〕"), ("《", "》")]:
            with self.subTest(opening=opening):
                prefix = f"甲乙{opening}說文{closing}。"
                pieces = kpt._apply_folds(prefix + "丙丁", [4], [])
                self.assertEqual(pieces, [prefix, "丙丁"])

    def test_page380_open_book_bracket_follows_title(self):
        """@380 亰条：忽略标点的折点不能把《正韻》拆开。"""
        prefix = "字《字彙》不載，韻書無考。"
        title = "《正韻》十一先收原邍，亦闕亰。"
        pieces = kpt._apply_folds(prefix + title, [9], [])
        self.assertEqual(pieces, [prefix, title])

    def test_duplicate_cutpoints_collapsed(self):
        """@334 坍缩去重：重复折点不得吞掉后续折点。"""
        full = "甲乙丙丁戊己"
        pieces = kpt._apply_folds(full, [2, 2, 4], [])
        self.assertEqual(pieces, ["甲乙", "丙丁", "戊己"])

    def test_cut_inside_structural_dropped(self):
        """结构行内部折点整点丢弃（不拆字头行，@339 场景）。"""
        full = "#丁古文#𠆤續尾"  # 行首 # 才是结构行
        spans = kpt._structural_spans([[full]])
        # 归一化序：#0 丁1 古2 文3 …；折点 3（文）在字头行内部 → 丢弃
        self.assertIsNone(kpt._apply_folds(full, [3], spans))

    def test_cut_at_structural_start_allowed(self):
        """结构行起点放行：字头行与前行分开不破坏头本身（@313 振荡根因）。"""
        full = "#丁古文#𠆤續尾"
        spans = kpt._structural_spans([[full]])
        pieces = kpt._apply_folds(full, [0], spans)
        self.assertEqual(pieces, ["", full])

    def test_no_effective_cut_returns_none(self):
        self.assertIsNone(kpt._apply_folds("甲乙丙", [5], []))


class TestTortoiseShellBrackets(unittest.TestCase):
    """〔书名〕 与 【书名】 同义：站点转录对黑框标签的另一种写法（@622 凶条
    〔徐曰〕〔疏〕〔註〕），匹配口径、折点贴字须与 【】 一视同仁。"""

    def test_norm_strips_both_spellings(self):
        """括号本身不计入匹配口径，框内标签文字保留。"""
        self.assertEqual(kpt._norm("〔註〕甲〔疏〕乙"), "註甲疏乙")
        self.assertEqual(kpt._norm("〔註〕甲〔疏〕乙"), kpt._norm("【註】甲【疏】乙"))

    def test_dangling_open_bracket_stripped_for_every_spelling(self):
        """页界孤悬的开书名号属下页，页尾一律剥掉（@347 实测尾巴「…共三乏。【」）。"""
        for opening in kpt._OPEN_BRACKETS:
            with self.subTest(opening=opening):
                self.assertEqual(kpt._strip_dangling_open("共三乏。" + opening), "共三乏。")


class TestSiteDash(unittest.TestCase):
    """站点的破折号「──」（两个 U+2500）：原刻该处无字，匹配口径与折点贴字都按标点处理
    （@803 音臺──台背）。"""

    def test_norm_drops_the_dash(self):
        self.assertEqual(kpt._norm("音臺──台背，大老也"), "音臺台背大老也")

    def test_dash_stays_with_the_preceding_text_at_a_fold(self):
        # 归一化序：音0 臺1 台2 背3 …；折点 2 落在「臺」之后，破折号随上文留在列尾
        pieces = kpt._apply_folds("音臺──台背大老也", [2], [])
        self.assertEqual(pieces, ["音臺──", "台背大老也"])


class TestRebuildBands(unittest.TestCase):
    def test_empty_band_dropped_and_newlines_stripped(self):
        """切点贴带界时空带/前导换行被清理（@339 双空行实测）。
        输入是折行 pieces（\n 连接后按 \u0001 分带）。"""
        self.assertEqual(kpt._rebuild_bands(["甲乙\n\u0001\n丙"]), [["甲乙"], ["丙"]])


# ---- A6 band 重组 ----


class TestRegroupBody(unittest.TestCase):
    def test_splits_on_major_change(self):
        groups = kpt._regroup_body(["甲", "乙", "丙"], {0: 0, 1: 0, 2: 1})
        self.assertEqual(groups, [["甲", "乙"], ["丙"]])

    def test_section_header_standalone(self):
        """部题行独立成带（@312「## 子集上### 一部」振荡根因）。"""
        groups = kpt._regroup_body(["甲", "#*子集上", "乙"], {0: 0, 1: 0})
        self.assertEqual(groups, [["甲"], ["#*子集上"], ["乙"]])

    def test_comment_attaches_to_preceding_band(self):
        """// 注释附着前正文行所在带（字符流不丢）。"""
        groups = kpt._regroup_body(["甲", "// 註", "乙"], {0: 0, 1: 1})
        self.assertEqual(groups, [["甲", "// 註"], ["乙"]])


# ---- A7 band 裁点 ----


class TestLocateBandCut(unittest.TestCase):
    def test_counts_norm_chars_only(self):
        """句读不计序号、注释行跳过；char_idx 是含标点的原文偏移。"""
        bands = [["甲，乙"], ["// 註"], ["丙。"]]
        self.assertEqual(kpt._locate_band_cut(bands, 2), (2, 0, 0))  # 丙（// 带跳过）
        self.assertEqual(kpt._locate_band_cut(bands, 1), (0, 0, 2))  # 乙（，占 idx 1）

    def test_past_end_returns_none(self):
        self.assertIsNone(kpt._locate_band_cut([["甲"]], 5))


class TestCutBandsAt(unittest.TestCase):
    def test_cut_on_head_line_keeps_whole_line(self):
        bands = [["前帶"], ["#丁", "釋文"]]
        self.assertEqual(kpt._cut_bands_at(bands, (1, 0, 0)), [["前帶"], ["#丁", "釋文"]])

    def test_prior_lines_in_band_kept(self):
        """裁在大行第 2 行行首时前行属本页（@338 实测踩坑）。"""
        bands = [["前帶"], ["B1", "B2", "B3"]]
        self.assertEqual(kpt._cut_bands_at(bands, (1, 1, 0)), [["前帶"], ["B1"]])


# ---- B1 草稿组装 ----


def char_item(ord_: int, char: str | None, codepoint: int | None, k_code: str = "", svg="s.svg"):
    return {"ord": ord_, "char": char, "codepoint": codepoint, "k_code": k_code, "svg": svg}


class TestDraftBands(unittest.TestCase):
    def test_guwen_exact_merge(self):
        """K 码簇与 guwen 数量精确匹配 → 归并字头行（@331/@334 先例）。"""
        chars = [
            char_item(1, "丹", 20025),
            char_item(2, None, None, k_code="K1", svg="a.svg"),
            char_item(3, None, None, k_code="K2", svg="b.svg"),
        ]
        details = {20025: {"guwen": "𠁿、㣋", "text_paragraphs": ["段一"]}}
        bands, counts = kpt._draft_bands(chars, details)
        self.assertEqual(bands[0], ["#丹", "古文：", "#𠁿㣋"])
        self.assertEqual(counts["guwen_merged"], 1)
        self.assertEqual(counts["chars"], 1)
        self.assertEqual(counts["with_text"], 1)
        self.assertIn(["段一"], bands)

    def test_guwen_mismatch_placeholder(self):
        """数量不符 → #□ 占位 + 注释。"""
        chars = [
            char_item(1, "丹", 20025),
            char_item(2, None, None, k_code="K1"),
            char_item(3, None, None, k_code="K2"),
        ]
        details = {20025: {"guwen": "𠁿", "text_paragraphs": []}}
        bands, counts = kpt._draft_bands(chars, details)
        self.assertEqual(bands[0], ["#丹"])
        self.assertEqual(counts["unencoded"], 2)
        self.assertEqual([b[0] for b in bands if b[0] == "#□"], ["#□", "#□"])

    def test_companion_comment_only(self):
        """2 段名伴随字形只留注释行。"""
        chars = [char_item(1, "丹", 20025), char_item(2, None, None, k_code="", svg="c.svg")]
        bands, counts = kpt._draft_bands(chars, {20025: None})
        self.assertEqual(counts["companions"], 1)
        self.assertTrue(any("伴随字形" in b[0] for b in bands))

    def test_orphan_at_page_head(self):
        chars = [char_item(1, None, None, k_code="K9", svg="o.svg"), char_item(2, "丹", 20025)]
        bands, counts = kpt._draft_bands(chars, {20025: None})
        self.assertEqual(counts["unencoded"], 1)
        self.assertTrue(any("本页无前邻主字头" in b[0] for b in bands))

    def test_skip_head_and_continuation_first(self):
        chars = [char_item(1, "丹", 20025)]
        bands, counts = kpt._draft_bands(
            chars, {20025: {"guwen": "", "text_paragraphs": []}},
            continuation=["續文段"], skip_head="丹",
        )
        self.assertEqual(bands[0], ["續文段"])
        self.assertEqual(counts["skipped_dup"], 1)
        self.assertEqual(counts["chars"], 0)


# ---- B2/B3 小工具 ----


class TestIndexFromManifest(unittest.TestCase):
    def test_field_mapping_and_defaults(self):
        m = {"images_dir": "/x", "pages": [
            {"page": 312, "image": "0312.jpg", "status": "draft",
             "annotations": {"gj": "0312.gj"}, "width": 1130, "height": 1679},
            {"page": 313, "image": "0313.jpg"},  # 无 annotations/status → 缺省
        ]}
        out = kpt._index_from_manifest(m)
        self.assertEqual(out["source"], "kangxi-gold")
        self.assertEqual(out["pages"][0]["gj"], "0312.gj")
        self.assertEqual(out["pages"][1]["gj"], "0313.gj")
        self.assertEqual(out["pages"][1]["status"], "first")


class TestFetchSummary(unittest.TestCase):
    def test_stats_json(self):
        s = kpt._fetch_summary('{"pages_total": 100, "entries_total": 5}', "頁數據")
        self.assertEqual(s, "頁數據：联网补抓完成（库内 100 页 / 5 条字头）")

    def test_plain_line(self):
        self.assertEqual(kpt._fetch_summary("普通輸出", "X"), "X：普通輸出")

    def test_empty(self):
        self.assertEqual(kpt._fetch_summary("", "X"), "X：完成")


# ---- C .gj 解析 ----


class TestParseGjBands(unittest.TestCase):
    def test_head_and_bands(self):
        head, bands = kpt.parse_gj_bands("// 註\n@312\n\n#一\n\n甲\n乙\n\n丙")
        self.assertEqual(head, ["// 註", "@312"])
        self.assertEqual(bands, [["#一"], ["甲", "乙"], ["丙"]])

    def test_no_trailing_newline(self):
        _, bands = kpt.parse_gj_bands("@312\n\n甲")
        self.assertEqual(bands, [["甲"]])


class TestLineScopedType(unittest.TestCase):
    def test_flatten_keeps_type_boundaries(self):
        self.assertEqual(kpt._flatten_band(["#甲，", "古文：", "#乙丙", "正文", "續文"]), "#甲，\n古文：\n#乙丙\n正文續文")

    def test_midline_large_scope_protected(self):
        band = ["正文#甲乙", "釋文"]
        full = kpt._flatten_band(band)
        self.assertEqual(full, "正文#甲乙\n釋文")
        spans = kpt._structural_spans([band])
        self.assertEqual(spans, [(2, 5)])
        self.assertIsNone(kpt._apply_folds(full, [4], spans))

    def test_repeated_fold_preserves_large_and_small(self):
        bands = [["#甲", "古文：", "#乙丙", "釋義正文"]]
        full = kpt._flatten_band(bands[0])
        spans = kpt._structural_spans(bands)
        # Force a cut in the definition; the three earlier type boundaries remain explicit.
        cut = len(kpt._norm("#甲\n古文：\n#乙丙\n釋義"))
        pieces = kpt._apply_folds(full, [cut], spans)
        result = kpt._rebuild_bands(pieces)
        self.assertEqual(result, [["#甲", "古文：", "#乙丙", "釋義", "正文"]])
        self.assertEqual(kpt._flatten_band(result[0]), full)

    def test_titles_excluded_from_hosts(self):
        source = "#康熙字典\n\n#*子集中\n\n#**一部\n\n#一:\n正文"
        self.assertEqual(kpt.find_host_marks(source), [("一", source.index("一:") + 1)])


# ---- D 空白页添加 ----


class TestBlankPageDraft(unittest.TestCase):
    """@329 类空白页：无字头索引且无前页续文 → 草稿仅 @页码 行（mock 掉 I/O）。"""

    def test_blank_page_draft_is_header_only(self):
        with (
            mock.patch.object(kpt, "page_heads", return_value=[]),
            mock.patch.object(kpt, "_trim_bands_to_page") as trim,
            mock.patch.object(kpt, "ocr_fold_page_lines") as fold,
            mock.patch.object(kpt, "ocr_regroup_bands") as regroup,
        ):
            draft, counts = kpt.build_draft_gj(329, object())
        self.assertEqual(draft, "@329\n")
        self.assertTrue(counts["blank"])
        self.assertEqual(
            (counts["chars"], counts["unencoded"], counts["with_text"]), (0, 0, 0)
        )
        self.assertIn("空白页", "".join(counts["ocr_notes"]))
        trim.assert_not_called()  # 零内容无裁剪对象，提示语反会误导校对者
        fold.assert_not_called()
        regroup.assert_not_called()

    def test_nonblank_page_still_requires_data(self):
        """有前页续文的纯延续页（@332 型）不走空白分支——续文进 bands。"""
        with (
            mock.patch.object(kpt, "page_heads", return_value=[]),
            mock.patch.object(kpt, "_draft_bands",
                              return_value=([["續文甲乙"]], {"chars": 0, "with_text": 1})) as bands,
            mock.patch.object(kpt, "_trim_bands_to_page",
                              side_effect=lambda p, b, s: (b, "略")),
            mock.patch.object(kpt, "ocr_fold_page_lines",
                              side_effect=lambda p, b, s: (b, "略")),
            mock.patch.object(kpt, "ocr_regroup_bands",
                              side_effect=lambda p, b: (b, "略")),
        ):
            draft, counts = kpt.build_draft_gj(332, object(), continuation=["續文甲乙"])
        self.assertEqual(draft, "@332\n\n續文甲乙\n")
        self.assertNotIn("blank", counts)
        bands.assert_called_once()


class TestContinuationAcrossBlankPage(unittest.TestCase):
    """空白页只余 @页码 行：回溯宿主页续入时页码杂字不得混进锚定尾部。"""

    def test_blank_prev_page_does_not_pollute_tail(self):
        entry = ["甲" * 30 + "乙" * 10, "丙" * 20]
        with tempfile.TemporaryDirectory() as td:
            ann = Path(td)
            (ann / "0328.gj").write_text(
                f"@328\n\n#丁\n{entry[0][:20]}\n", encoding="utf-8")
            (ann / "0329.gj").write_text("@329\n", encoding="utf-8")
            with (
                mock.patch.object(kpt, "ANNOTATIONS", ann),
                mock.patch.object(kpt, "entry_detail",
                                  return_value={"text_paragraphs": entry}),
            ):
                rest, info = kpt.continuation_from_prev(330, object())
        self.assertEqual((info["host_page"], info["head"]), (328, "丁"))
        # 不剥离 @329：覆盖率 20/24 < 0.9 → 续入被误判不可信而丢失
        self.assertEqual(rest, [entry[0][20:], entry[1]])


if __name__ == "__main__":
    unittest.main()


# ---- B2 部的第一页：标题带 ----


class TestOpenRadicalPage(unittest.TestCase):
    """页首是部首字头时加部题行（卷首再加书名、卷名）；初校 39/39 与手工一致、其余 856 页不加"""

    JUAN = {"子": "寅集上", "宀": "寅集上", "尢": "寅集上", "彳": "寅集下", "心": "卯集上", "玄": None, "牛": "巳集下", "玉": "午集上"}

    def run_page(self, bands, extra_radicals=None):
        radical_of = lambda head: head if head in kpt.RULES["radicals"] else (extra_radicals or {}).get(head)  # noqa: E731
        return kpt._open_radical_page(bands, radical_of, self.JUAN.get)

    def test_radical_title(self):
        bands, titles = self.run_page([["#宀"], ["【廣韻】武延切。"]])
        self.assertEqual(titles, ["#**宀部$"])
        self.assertEqual(bands, [["#**宀部$"], ["#宀"], ["【廣韻】武延切。"]])

    def test_volume_start(self):
        """卷名与前一个部不同：卷首，加 #康熙字典$、#*卷名$（@1796）"""
        bands, titles = self.run_page([["#心"], ["【唐韻】息林切。"]])
        self.assertEqual(titles, ["#康熙字典$", "#*卯集上$", "#**心部$"])
        self.assertEqual(bands[:3], [["#康熙字典$"], ["#*卯集上$"], ["#**心部$"]])

    def test_missing_juan_skipped(self):
        """站点缺卷名的部（玄）不比：玄部不当卷首，玉部与玄之前的牛部比"""
        self.assertEqual(self.run_page([["#玄"]])[1], ["#**玄部$"])
        self.assertEqual(self.run_page([["#玉"]])[1], ["#康熙字典$", "#*午集上$", "#**玉部$"])

    def test_variant_radical_form(self):
        """部首的另一种字形（@1408 𡯁，部首表作 尢）：标题用页首字头本身的写法"""
        _, titles = self.run_page([["#𡯁", "【廣韻】"]], {"𡯁": "尢"})
        self.assertEqual(titles, ["#**𡯁部$"])

    def test_not_radical_or_continuation(self):
        """页首字头不是部首、页首是上一页的长续文：不加"""
        self.assertEqual(self.run_page([["#丹"], ["段"]]), ([["#丹"], ["段"]], []))
        long = [["上一页的續文還有很多字。"], ["#宀"]]
        self.assertEqual(self.run_page(long), (long, []))
        self.assertEqual(self.run_page([["正文"]]), ([["正文"]], []))

    def test_stray_before_radical(self):
        """部首字头前的几个字续文（@1330「𤲶。」与字头同带）：改成注释，标题照加"""
        bands, titles = self.run_page([["𤲶。", "#宀"], ["【廣韻】"]])
        self.assertEqual(titles, ["#**宀部$"])
        self.assertEqual(len(bands), 4)
        self.assertTrue(bands[0][0].startswith("// 部首页页首的续文「𤲶。」"))
        self.assertEqual(bands[1:], [["#**宀部$"], ["#宀"], ["【廣韻】"]])

    def test_existing_comment_kept(self):
        bands, _ = self.run_page([["// 站点伴随字形"], ["#宀"]])
        self.assertEqual(bands, [["// 站点伴随字形"], ["#**宀部$"], ["#宀"]])
