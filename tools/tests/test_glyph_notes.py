#!/usr/bin/env python3
"""glyph_notes 纯函数单测：站点字形按语的句式、段末切分、原图旁证（stdlib unittest，零数据依赖）。

用例取自 2026-12 初校编辑历史：用户手工加过 //： 的按语，和被规则误中过的原书正文。

运行：python3 -m unittest tools.tests.test_glyph_notes -v（或 make test-tools）
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))

import glyph_notes as gn  # noqa: E402
import kangxi_page_tool as kpt  # noqa: E402


class TestNoteSentence(unittest.TestCase):
    def test_site_notes(self):
        """初校里手工改成 //： 的站点按语"""
        for s in (
            "堠字从𥎦作。", "尵字从䝿。", "𡭒字下从寸作。", "哤字原从口从厖作。",  # X字(原/下)从…
            "𦝮原从昏。", "𢫶原字从拜从下。",                                  # X原(字)从
            "𡖕字从𠃨作，不从出。", "①字作北下𤰞。",
            "𠨐，俗卬字。", "𢒠，古文馬。", "䝿，古貴字。", "𢍃，奔本字。", "又𡁅，俗嚵字。",
            "𢧌，同𡌳。", "𠮍，同。", "又𡓗、𨼰，同隓。",
            "𤆽从火从収。", "㝹从免。",
            "又𡻱。", "又𡓗、𨼰。",
        ):
            with self.subTest(s=s):
                self.assertTrue(gn.is_note_sentence(s))

    def test_original_text(self):
        """原书正文：初校里留在正文、规则曾误中过的句子"""
        for s in (
            "鴇字从此。",          # 《說文》X字从此
            "【說文】屈，本作𡲬。",  # 带书名号的引文
            "或从兀。", "从宀从六。", "疑从𥥺譌。", "俗从山作崡。", "應从嶨礐。", "今从𡻛，譌。",
            "又作𠉔。", "又與𡎰同。", "又作峵𡵓。",
            "示，古祇字。", "又甒屬，同壜。",  # 被说的字是常用字
            "別作𠫻，譌作奙。", "本作𡧗，俗作𡧗。",
            "又姓。", "又官名。", "義同。",
            "噴从𠦄作。",  # 也是站点按语，但被说的字是常用字，同「示，古祇字。」一样不判（宁漏勿错）
        ):
            with self.subTest(s=s):
                self.assertFalse(gn.is_note_sentence(s))


class TestSplitTrailingNote(unittest.TestCase):
    def test_trailing_sentences(self):
        self.assertEqual(gn.split_trailing_note("【六書故】作堠。通作𠋫。堠字从𥎦作。"), ("【六書故】作堠。通作𠋫。", "堠字从𥎦作。"))
        # 连续两句按语一起切
        self.assertEqual(gn.split_trailing_note("本作尵。俗作𡯺，非。尵字从䝿。又𡻱。"), ("本作尵。俗作𡯺，非。", "尵字从䝿。又𡻱。"))
        # 整段都是按语
        self.assertEqual(gn.split_trailing_note("𠨐，俗卬字。"), ("", "𠨐，俗卬字。"))

    def test_only_at_end(self):
        """按语句式出现在段中、段末是正文：不切"""
        text = "堠字从𥎦作。通作𠋫。"
        self.assertEqual(gn.split_trailing_note(text), (text, ""))
        # 段末不以「。」收尾的残句（溢出到下页的段）：不切
        self.assertEqual(gn.split_trailing_note("通作𠋫。堠字从𥎦"), ("通作𠋫。堠字从𥎦", ""))


class TestScanEvidence(unittest.TestCase):
    PARA = "【六書故】作堠。通作𠋫。堠字从𥎦作。"

    def test_absent_from_scan_comments(self):
        scan = gn.scan_text("六書故作堠通作𠋫")
        self.assertEqual(gn.note_lines(self.PARA, scan), ["【六書故】作堠。通作𠋫。", "//：堠字从𥎦作。"])

    def test_read_on_scan_keeps(self):
        """原图读得到（哪怕有误识）：是原文，不动"""
        scan = gn.scan_text("六書故作堠通作𠋫堠字从𥎦伤")
        self.assertEqual(gn.note_lines(self.PARA, scan), [self.PARA])

    def test_no_ocr_keeps(self):
        self.assertEqual(gn.note_lines(self.PARA, None), [self.PARA])

    def test_whole_paragraph(self):
        self.assertEqual(gn.note_lines("𠨐，俗卬字。", gn.scan_text("別的字")), ["//：𠨐，俗卬字。"])

    def test_short_note_by_pattern(self):
        """不足 3 字的按语没有片段可比，只凭句式"""
        self.assertEqual(gn.note_lines("亦作𡻜。又𡻱。", gn.scan_text("亦作𡻜又")), ["亦作𡻜。", "//：又𡻱。"])


def char_item(ord_: int, char: str, codepoint: int):
    return {"ord": ord_, "char": char, "codepoint": codepoint, "k_code": "", "svg": "s.svg"}


class TestDraftBandsNotes(unittest.TestCase):
    def test_last_paragraph_only(self):
        """只看词条最后一段；按语拆成同一大行里的 //： 注释行，计数"""
        chars = [char_item(1, "堠", ord("堠")), char_item(2, "尵", ord("尵"))]
        details = {
            # 不是最后一段的不看：段末句式也像按语，原图也读不到
            ord("堠"): {"text_paragraphs": ["土堡也。又𡻱。", "【六書故】作堠。通作𠋫。堠字从𥎦作。"]},
            ord("尵"): {"text_paragraphs": ["本作尵。俗作𡯺，非。尵字从䝿。"]},
        }
        scan = gn.scan_text("堠土堡也六書故作堠通作𠋫尵本作尵俗作𡯺非")
        bands, counts = kpt._draft_bands(chars, details, scan_text=scan)
        self.assertEqual(bands, [
            ["#堠"], ["土堡也。又𡻱。"], ["【六書故】作堠。通作𠋫。", "//：堠字从𥎦作。"],
            ["#尵"], ["本作尵。俗作𡯺，非。", "//：尵字从䝿。"],
        ])
        self.assertEqual(counts["glyph_notes"], 2)

    def test_continuation_last_paragraph(self):
        bands, counts = kpt._draft_bands([], {}, ["上段。", "古文：\n通作𠋫。堠字从𥎦作。"], scan_text=gn.scan_text("上段古文通作𠋫"))
        self.assertEqual(bands, [["上段。"], ["古文：", "通作𠋫。", "//：堠字从𥎦作。"]])
        self.assertEqual(counts["glyph_notes"], 1)

    def test_without_scan_unchanged(self):
        chars = [char_item(1, "尵", ord("尵"))]
        details = {ord("尵"): {"text_paragraphs": ["本作尵。尵字从䝿。"]}}
        bands, counts = kpt._draft_bands(chars, details)
        self.assertEqual(bands, [["#尵"], ["本作尵。尵字从䝿。"]])
        self.assertNotIn("glyph_notes", counts)


if __name__ == "__main__":
    unittest.main()
