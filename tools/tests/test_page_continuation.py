"""跨页续入回归：临时词条库、标注及 OCR 缓存，不依赖外置盘或联网。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import kangxi_page_tool as kpt
import original_ocr as original

SOURCE = {"requested": "original", "kind": "original", "fallback_reason": None}


class ShortPageContinuationTest(unittest.TestCase):
    # @370→371：廣韻在词条内重复，OCR 有两个错字，不能靠短串全局搜索定位。
    paragraphs = [
        "【廣韻】寫耶切【正韻】思遮切，𠀤瀉平聲。",
        "【廣韻】少也。",
        "【集韻】或作𡭟。　又【集韻】桑何切，音娑。挽歌聲。　又【韻會】蘇箇切，娑去聲。語辭也。",
        "【楚辭·招魂】何爲四方些。",
        "【註】沈存中筆談，夔峽湖湘人，凡禁呪語末云娑婆訶，三合而爲些也。　又同娑。邏些，吐蕃城名。又麼些，禿光些，皆蠻族。",
    ]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.annotations = root / "annotations"
        self.annotations.mkdir()
        self.cache = root / "ocr-cache"
        self.cache.mkdir()
        self.prev = self.annotations / "0370.gj"
        self.prev.write_text("@370\n\n#些\n【廣\n韻】\n")
        db = root / "crawl.sqlite3"
        kpt.kangxi_store.KangxiStore(db).save_entry("些", {"text_paragraphs": self.paragraphs})
        self.store = kpt.kangxi_store.KangxiStore(db, readonly=True)
        self.image = root / "0371.jpg"
        self.image.write_bytes(b"scan")
        for p in (patch.object(kpt, "ANNOTATIONS", self.annotations),
                  patch.object(kpt.paths, "OCR_CACHE_DIR", self.cache),
                  patch.object(kpt, "_page_sha", return_value="scan-sha"),
                  patch.object(original, "image_for", return_value=(self.image, SOURCE)),
                  patch.object(original, "signature", return_value="algorithm"),
                  patch.object(kpt, "_original_call", side_effect=AssertionError("must not start inference")),
                  patch.object(kpt, "ocr_submit_markdown", side_effect=AssertionError("must not submit OCR"))):
            p.start()
            self.addCleanup(p.stop)

    def write_ocr(self, markdown, sha=None):
        result = {"ok": True, "page": 371, "source": SOURCE,
                  "sha256": sha or original.digest(self.image), "algorithm": original.signature(),
                  "model": original.MODEL_ID, "fetched_at": "2026-11-30",
                  "markdown": markdown, "columns": {"majors": []}}
        original.cache_path(371).parent.mkdir(parents=True, exist_ok=True)
        kpt._atomic_json(original.cache_path(371), result)

    def test_page371_recovers_entire_remainder_before_new_headword(self):
        expected = [self.paragraphs[0].removeprefix("【廣韻】"), *self.paragraphs[1:]]
        self.write_ocr("\n\n".join(expected).replace("𠀤", "𡋣").replace("𡭟", "尖") +
                       "\n\n死\n\n說文古文恆字\n\n註詳心部六畫")
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, expected)
        self.assertEqual(info, {"prev_page": 370, "host_page": 370, "head": "些",
                                "paragraphs": 5, "skipped": None})
        self.assertEqual(len(kpt._norm("".join(cont))), 97)
        bands, _ = kpt._draft_bands(
            [{"char": "𠄨", "codepoint": ord("𠄨"), "ord": 0}], {}, cont, info["head"])
        self.assertEqual(bands, [[p] for p in expected] + [["#𠄨"]])

    def test_missing_stale_or_conflicting_ocr_is_reported_as_uncertain(self):
        for markdown, sha in [(None, "scan-sha"), ("".join(self.paragraphs), "old-sha"),
                              ("說文古文恆字註詳心部六畫" + "".join(self.paragraphs), "scan-sha")]:
            with self.subTest(markdown=markdown, sha=sha):
                if markdown is not None:
                    self.write_ocr(markdown, sha)
                cont, info = kpt.continuation_from_prev(371, self.store)
                self.assertEqual(cont, [])
                self.assertIn("跨页续文待核", info["skipped"])
                self.assertIn("正文仅 2 字", info["skipped"])
                self.assertNotIn("大幅校订", info["skipped"])

    def test_head_only_keeps_opening_book_bracket(self):
        self.prev.write_text("@370\n\n#些\n")
        self.write_ocr("\n\n".join(self.paragraphs))
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertIsNone(info["skipped"])
        self.assertEqual(cont, self.paragraphs)

    def test_split_book_title_keeps_closing_bracket(self):
        self.prev.write_text("@370\n\n#些\n【廣\n")
        self.write_ocr("韻】" + self.paragraphs[0].removeprefix("【廣韻】") + "".join(self.paragraphs[1:]))
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertIsNone(info["skipped"])
        self.assertEqual(cont[0], self.paragraphs[0].removeprefix("【廣"))

    def test_remainder_at_paragraph_boundary_keeps_opening_bracket(self):
        self.write_ocr("\n\n".join(self.paragraphs))
        with patch.object(kpt, "entry_detail", return_value={"text_paragraphs": ["【廣韻】", *self.paragraphs]}):
            cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertIsNone(info["skipped"])
        self.assertEqual(cont, self.paragraphs)

    def test_book_opener_already_on_previous_page_is_not_duplicated(self):
        self.prev.write_text("@370\n\n#些\n【\n")
        self.write_ocr("\n\n".join(self.paragraphs))
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertIsNone(info["skipped"])
        self.assertEqual(cont, [self.paragraphs[0][1:], *self.paragraphs[1:]])

    def test_terminal_short_remainder_is_bounded_by_next_page_head(self):
        self.prev.write_text("@370\n\n#㑁\n【廣韻】【集韻】\n")
        self.write_ocr(
            "𡖖竹律切\n\n音怞短貌\n\n伯\n\n"
            "唐韻集韻正韻博陌切音百說文長也父之兄曰伯父"
        )
        detail = {"text_paragraphs": ["【廣韻】【集韻】𠀤竹律切，音㤕。短貌。"]}
        with (patch.object(kpt, "entry_detail", return_value=detail),
              patch.object(kpt, "page_heads", return_value=[{"char": "伯"}])):
            cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, ["𠀤竹律切，音㤕。短貌。"])
        self.assertIsNone(info["skipped"])
        self.assertEqual(info["head"], "㑁")

    def test_trusted_short_tail_does_not_need_ocr(self):
        """前页已校对、尾部可信（校对页的页首检查）：不要求本页 OCR 确认。"""
        cont, info = kpt.continuation_from_prev(371, self.store, trust=True)
        self.assertEqual(cont, [self.paragraphs[0].removeprefix("【廣韻】"), *self.paragraphs[1:]])
        self.assertIsNone(info["skipped"])

    def test_bare_headword_puts_guwen_lines_first(self):
        """前页只剩字头、字头有古文变体：古文行同释义一起排到本页页首（@698「匊」）。"""
        detail = {"guwen": "𡭟、尖", "text_paragraphs": self.paragraphs}
        self.prev.write_text("@370\n\n#些\n")
        self.write_ocr("古文尖尖" + "".join(self.paragraphs).replace("𠀤", "𡋣").replace("𡭟", "尖"))
        with (patch.object(kpt, "entry_detail", return_value=detail),
              patch.object(kpt, "page_heads", return_value=[])):
            cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont[0], "古文：\n#𡭟尖")
        self.assertEqual(info["paragraphs"], 5)
        bands, _ = kpt._draft_bands([{"char": "𠄨", "codepoint": ord("𠄨"), "ord": 0}], {}, cont, info["head"])
        self.assertEqual(bands[0], ["古文：", "#𡭟尖"])   # 古文行与变体同属一带
        self.assertEqual(bands[1], [cont[1]])
        self.assertIsNone(info["skipped"])

    def test_guwen_on_previous_page_is_not_repeated(self):
        self.prev.write_text("@370\n\n#些\n古文：\n#𡭟\n")
        self.write_ocr("\n\n".join(self.paragraphs))
        detail = {"guwen": "𡭟", "text_paragraphs": self.paragraphs}
        with patch.object(kpt, "entry_detail", return_value=detail):
            cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, self.paragraphs)
