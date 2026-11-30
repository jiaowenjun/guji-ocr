"""页尾短余文的局部容错与待核标记；不依赖网络、真实库或扫描图。"""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import kangxi_page_tool as k


ANCHOR = "十年忠爲令德非其人猶不可况不令乎又姓又集韻"


class TailReviewTest(unittest.TestCase):
    def review(self, source, observed, anchor=ANCHOR):
        return k._review_tail_cut(anchor + source, anchor + observed, len(anchor))

    def assert_pending(self, result, reason):
        end, note = result
        self.assertEqual(end, len(ANCHOR))
        self.assertIn("页尾待核", note)
        self.assertIn(reason, note)

    def test_no_extra_ocr_text_needs_no_review(self):
        self.assertEqual(self.review("郞丁切", ""), (len(ANCHOR), ""))

    def test_one_character_variant_stays_pending_without_independent_evidence(self):
        # 库文「郞」、整页 OCR 读作「郎」：局部只差 1 字，但只凭文本距离分不清
        # 「一字之差」与「OCR 多识」——裁点不动，注释点名余文与库文邻文。
        end, note = self.review("郞丁切正韻", "郎")
        self.assert_pending((end, note), "局部只差 1 字但没有独立旁证")
        self.assertIn("OCR 余文「郎」1 字", note)
        self.assertIn("库文邻文「郞丁切正」", note)
        self.assertIn("请核对末列原图", note)
        self.assertNotIn("复核通过", note)

    def test_two_character_tail_with_one_substitution_is_pending_too(self):
        self.assert_pending(self.review("㸦北史文苑", "乖北"), "局部只差 1 字但没有独立旁证")

    def test_multiple_boundaries_and_insertions_are_not_guessed(self):
        self.assert_pending(self.review("甲乙丙", "乙"), "多个裁点")
        self.assert_pending(self.review("甲丙丁", "乙甲"), "插入或删除")

    def test_large_mismatch_new_head_and_exhausted_source(self):
        for source, observed, reason in (("甲乙丙", "天地", "超过 1 字"),
                                        ("#郞", "郎", "新字头"),
                                        ("", "增", "库文已结束"),
                                        ("甲乙丙丁戊己", "天地玄黃宇", "超过 4 字")):
            with self.subTest(source=source):
                self.assert_pending(self.review(source, observed), reason)

    def test_short_or_repeated_anchor_cannot_locate_tail(self):
        end, note = self.review("郞丁切", "郎", anchor="又集韻")
        self.assertEqual(end, 3)
        self.assertIn("锚点不足", note)
        self.assert_pending(self.review("郞丁切" + ANCHOR, "郎"), "定位不唯一")
        # 重叠出现也不是唯一锚点，不能用 str.count 的非重叠计数放行。
        _, note = self.review("甲郞丁切", "郎", anchor="甲" * 30)
        self.assertIn("定位不唯一", note)

    def test_distant_singleton_match_is_not_replaced_by_adjacent_character(self):
        source = "天地玄黃宇宙洪荒日月山"
        self.assert_pending(self.review(source, "山"), "更后面的库文")


class TailReviewIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((Path(__file__).parent / "fixtures/kangxi-0412-tail.json").read_text())

    def test_real_page_tail_stays_pending_and_names_the_neighbour_text(self):
        d = self.data
        with (
            mock.patch.object(k, "_ocr_cache_read", return_value=d["ocr"]),
            mock.patch.object(k, "_site_page_sha", return_value="current-image"),
            mock.patch.object(k, "ocr_submit_markdown", side_effect=AssertionError("must not submit OCR")),
        ):
            end, total, note = k.ocr_page_cut(412, d["text"], object(), full_page=True)
            bands = [[line] for line in d["text"].splitlines()]
            trimmed, trim_note = k._trim_bands_to_page(412, bands, object())
        self.assertEqual((end, total), (d["expected_end"], d["total"]))
        self.assertIn("页尾待核", note)
        self.assertIn("OCR 余文「郎」1 字", note)
        self.assertIn("库文邻文「郞丁切正」", note)
        self.assertNotIn("复核通过", note)
        self.assertTrue(trimmed[-1][-1].startswith("// 页尾待核："))
        self.assertTrue(trimmed[-2][-1].endswith("又【集韻】"))
        self.assertIn("归页尚未确认", trim_note)
        self.assertNotIn("留给下页自动续入", trim_note)
        self.assertNotIn("子集中康熙", k._norm("".join(k._ocr_groups(d["ocr"]))))

    def test_unresolved_tail_persists_review_comment_through_draft_build(self):
        d = self.data
        with tempfile.TemporaryDirectory() as td:
            with (
                mock.patch.object(k.paths, "OCR_CACHE_DIR", Path(td)),
                mock.patch.object(k, "_ocr_cache_read", return_value=d["ocr"]),
                mock.patch.object(k, "_site_page_sha", return_value="current"),
                mock.patch.object(k, "page_heads", return_value=[]),
                mock.patch.object(k, "ocr_regroup_bands", side_effect=lambda p, b: (b, "略")),
                mock.patch.object(k, "ocr_submit_markdown", side_effect=AssertionError("must not submit OCR")),
            ):
                draft, counts = k.build_draft_gj(412, object(), d["text"].splitlines())
        self.assertIn("// 页尾待核：", draft)
        self.assertNotIn("【集韻】郞", draft)
        self.assertTrue(any("归页尚未确认" in n for n in counts["ocr_notes"]))
        self.assertFalse(any("留给下页自动续入" in n for n in counts["ocr_notes"]))

    def test_complete_candidate_does_not_hide_unmatched_ocr_warning(self):
        with (
            mock.patch.object(k, "_ocr_cache_read", return_value=ANCHOR + "增"),
            mock.patch.object(k, "_site_page_sha", return_value="sha"),
        ):
            bands, note = k._trim_bands_to_page(376, [[ANCHOR]], object())
        self.assertEqual(bands[0], [ANCHOR])
        self.assertTrue(bands[-1][0].startswith("// 页尾待核："))
        self.assertIn("页尾待核", note)
        self.assertNotIn("未溢出页界", note)


if __name__ == "__main__":
    unittest.main()
