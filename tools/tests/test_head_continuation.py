"""页首续文检查（page_head_continuation）的回归：临时标注与 OCR 缓存，词条库打桩。
用例取自 330 个初校页界的回放（2026-11-25）。"""
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import kangxi_page_tool as kpt
import original_ocr as original

SOURCE = {"requested": "original", "kind": "original", "fallback_reason": None}

P1 = "【廣韻】寫耶切【正韻】思遮切，𠀤瀉平聲。"
P2 = "【廣韻】少也。"
P3 = "又【集韻】桑何切，音娑。挽歌聲。"
P1_REST = P1.removeprefix("【廣韻】")      # 「【廣韻」排在前页
OWN = "唐韻古拜切，音戒。際也。从人从介。亦姓氏。又堅介也。"   # 本页首字头 𠄨 的释文（OCR 至少 20 字才算有效缓存）
OWN_PAGE = f"@371\n\n#𠄨\n{OWN}\n"


class HeadContinuationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.annotations = root / "annotations"
        self.annotations.mkdir()
        self.cache = root / "ocr-cache"
        self.cache.mkdir()
        self.store = mock.Mock()
        self.detail = {"text_paragraphs": [P1, P2, P3]}
        self.image = root / "0371.jpg"
        self.image.write_bytes(b"scan")
        for p in (patch.object(kpt, "ANNOTATIONS", self.annotations),
                  patch.object(kpt.paths, "OCR_CACHE_DIR", self.cache),
                  patch.object(kpt, "_page_sha", return_value="scan-sha"),
                  patch.object(original, "image_for", return_value=(self.image, SOURCE)),
                  patch.object(original, "signature", return_value="algorithm"),
                  patch.object(kpt, "_original_call", side_effect=AssertionError("must not start inference")),
                  patch.object(kpt, "entry_detail", side_effect=lambda *_a, **_k: self.detail),
                  patch.object(kpt, "ocr_submit_markdown",
                               side_effect=AssertionError("must not submit OCR"))):
            p.start()
            self.addCleanup(p.stop)

    def prev(self, text):
        (self.annotations / "0370.gj").write_text(text, encoding="utf-8")

    def page(self, text):
        (self.annotations / "0371.gj").write_text(text, encoding="utf-8")

    def ocr(self, markdown):
        result = {"ok": True, "page": 371, "source": SOURCE,
                  "sha256": original.digest(self.image), "algorithm": original.signature(),
                  "model": original.MODEL_ID, "fetched_at": "2026-11-30",
                  "markdown": markdown, "columns": {"majors": []}}
        original.cache_path(371).parent.mkdir(parents=True, exist_ok=True)
        kpt._atomic_json(original.cache_path(371), result)

    def check(self, text=None):
        return kpt.page_head_continuation(371, text, self.store)

    def test_none_when_previous_page_holds_the_whole_entry(self):
        self.prev(f"@370\n\n#些\n{P1}\n{P2}\n{P3}\n")
        self.assertEqual(self.check()["state"], "none")

    def test_ok_when_page_starts_with_the_remainder(self):
        self.prev(f"@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n{P1_REST}\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        self.assertEqual(self.check()["state"], "ok")

    def test_missing_when_page_starts_with_its_own_headword(self):
        """@468：前页只剩字头「修」，本页草稿直接从「俯」起，181 字续文没排入。"""
        self.prev("@370\n\n#些\n")
        self.page(OWN_PAGE)
        rest = [P1, P2, P3]
        self.ocr("\n\n".join(rest).replace("𠀤", "𡋣") + "\n\n𠄨\n\n" + OWN)
        result = self.check()
        self.assertEqual(result["state"], "missing")
        self.assertEqual(result["evidence"], "ocr")
        self.assertEqual(result["host"], "些")
        self.assertEqual(result["offset"], len(kpt._norm("".join(rest))))
        self.assertEqual(result["insert_before"], rest)
        self.assertEqual(result["prepend"], "")

    def test_missing_without_ocr_has_no_evidence(self):
        self.prev("@370\n\n#些\n")
        self.page(OWN_PAGE)
        self.assertEqual(self.check()["evidence"], "none")

    def test_handwritten_margin_note_before_the_remainder(self):
        """@468：版框外的手写批注排在 OCR 最前，余文在其后几字。"""
        self.prev("@370\n\n#些\n")
        self.page(OWN_PAGE)
        self.ocr("人：廟\n\n然：此\n\n有誤也\n\n" + P1)
        self.assertEqual(self.check()["evidence"], "ocr")

    def test_against_when_the_scan_starts_with_the_page_text(self):
        """站点比原书多出一段（校记）：本页原图开头就是本页现有的文字，
        这段不在本页页首，不提示。"""
        self.prev(f"@370\n\n#些\n{P1}\n{P2}\n")
        self.page(OWN_PAGE)
        self.ocr("𠄨\n\n" + OWN)
        result = self.check()
        self.assertEqual((result["state"], result["evidence"]), ("missing", "against"))

    def test_partial_when_page_starts_inside_the_remainder(self):
        """@505：草稿页首接在余文中间，缺前面一段。"""
        self.prev("@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n切，𠀤瀉平聲。\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        result = self.check()
        self.assertEqual(result["state"], "partial")
        self.assertEqual(result["offset"], 7)
        self.assertEqual(result["insert_before"], [])
        self.assertEqual(result["prepend"], "寫耶切【正韻】思遮")

    def test_missing_head_spans_whole_paragraphs(self):
        """本页从第二段中间起：整段排在本页首行之前，半行接在行首。"""
        self.prev("@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n也。\n{P3}\n#𠄨\n{OWN}\n")
        result = self.check()
        self.assertEqual(result["offset"], len(kpt._norm(P1_REST)) + 3)
        self.assertEqual(result["insert_before"], [P1_REST])
        self.assertEqual(result["prepend"], "【廣韻】少")

    def test_small_edition_difference_at_the_head_is_not_missing(self):
        """@464／@505：余文开头与原书差几个字（版本异文），不算缺。"""
        self.prev("@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n鍇曰，{P1_REST}\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        self.assertEqual(self.check()["state"], "ok")

    def test_one_character_remainder(self):
        """@466：余文只有 1 字。"""
        self.detail = {"text_paragraphs": [P1, P2]}
        self.prev(f"@370\n\n#些\n{P1}【廣韻】少\n")
        self.page(f"@371\n\n也。\n#𠄨\n{OWN}\n")
        self.assertEqual(self.check()["state"], "ok")
        self.page(OWN_PAGE)
        result = self.check()
        self.assertEqual((result["state"], result["offset"]), ("missing", 1))

    def test_unknown_when_no_remainder_can_be_computed(self):
        for prev, why in ((None, "不在数据集"), ("@370\n\n", "还没有内容"),
                          (f"@370\n\n#些\n{P1}\n" + "甲乙丙丁戊己庚辛壬癸子丑\n" * 2, "覆盖率")):
            with self.subTest(prev=prev):
                if prev is not None:
                    self.prev(prev)
                self.page(OWN_PAGE)
                result = self.check()
                self.assertEqual(result["state"], "unknown")
                self.assertIn(why, result["reason"])

    def test_guwen_variant_split_from_previous_page(self):
        """@651「剔」：古文标签和第一个变体在前页末尾，第二个变体排在本页页首——
        它不是本页自己的字头。"""
        self.detail = {"guwen": "甲、乙", "text_paragraphs": [P1, P2, P3]}
        self.prev("@370\n\n#些\n古文\n#甲\n")
        self.page(f"@371\n\n#乙\n{P1}\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        self.assertEqual(self.check()["state"], "ok")
        # add 管线（须 OCR 确认）：变体字形 OCR 读不出（读成「亿」），后面的释义对上即续入
        self.ocr("亿" + P1 + "\n\n𠄨\n\n" + OWN)
        with patch.object(kpt, "page_heads", return_value=[]):
            cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, ["#乙", P1, P2, P3])
        self.assertIsNone(info["skipped"])

    def test_buffer_text_replaces_the_file(self):
        self.prev("@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n{P1_REST}\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        self.assertEqual(self.check()["state"], "ok")
        self.assertEqual(self.check(OWN_PAGE)["state"], "missing")

    def test_command_reads_the_page_text_from_stdin(self):
        self.prev("@370\n\n#些\n【廣\n韻】\n")
        self.page(f"@371\n\n{P1_REST}\n{P2}\n{P3}\n#𠄨\n{OWN}\n")
        stdin = mock.Mock()
        stdin.isatty.return_value = False
        for given, state in ((OWN_PAGE, "missing"), ("", "ok")):
            with self.subTest(given=given), patch.object(sys, "stdin", stdin):
                stdin.read.return_value = given
                self.assertEqual(kpt.cmd_head_continuation(371)["state"], state)


if __name__ == "__main__":
    unittest.main()
