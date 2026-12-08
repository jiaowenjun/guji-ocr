"""站点查無資料的字头（entry_gaps，2026-12-08：加 @3530 因 𤦼 失败）：缩略图列有它、详情库没有它的卡。
定论入库存、不再算「缺详情」；加页不因它失败，草稿只有字头行并留提示；下一页的续入到它为止。
全部用临时库、临时目录与替身，零网络、不碰真库。"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
import fetch_kangxi_entry as fe
import kangxi_page_tool as kpt
import kangxi_store
import kangxi_svg_cache

GAP = "𤦼"  # U+249BC，@3530 第 6 个字头
OTHER = "瑩"  # 同页第 7 个字头，站点有卡
# 详情端点对 𤦼 的原应答（2026-12-08 抓取，514 字节）：<font color=red>抱歉，查無資料....請重試！</font>
NO_DATA = (Path(__file__).parent / "fixtures" / "kangxi-no-data.html").read_bytes()
NOTE = f"// 站点查無資料：字头「{GAP}」的正文须对照原图补录"
READING = (f"<a href='index2.php?page=3530&sword=&#x{ord(OTHER):04X}'>"
           f"<a href='index2.php?page=3530&sword=&#x{ord(GAP):04X}'>").encode()


def head(ord_: int, char: str) -> dict:
    return {"page": 3530, "ord": ord_, "page_seq": ord_ + 1, "entry_no": None, "k_code": None,
            "codepoint": ord(char), "char": char, "svg": f"3000s/3530-{ord_ + 1:02d}-{ord(char):04X}.svg"}


class EntryGapStoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "crawl.sqlite3"
        self.store = kangxi_store.KangxiStore(self.db)
        self.store.save_reading(3530, READING)
        self.store.save_page_chars(3530, [head(0, OTHER), head(1, GAP)])
        self.store.save_entry(OTHER, {"text_paragraphs": ["玉色。"]})

    def test_headword_is_missing_only_until_the_site_has_answered(self):
        self.assertEqual(self.store.coded_chars_missing_entries(3530), [GAP])
        self.assertEqual(self.store.page_rows()[0]["entries_missing_n"], 1)

        self.store.save_entry_gap(GAP, NO_DATA)

        self.assertEqual(self.store.coded_chars_missing_entries(3530), [])
        self.assertEqual(self.store.page_rows()[0]["entries_missing_n"], 0)
        gap = self.store.get_entry_gap(ord(GAP))
        self.assertEqual((gap["sword"], gap["body_sha256"]), (GAP, kangxi_store.sha256_of(NO_DATA)))
        self.assertEqual(list(self.store.entry_gaps([ord(GAP), ord(OTHER), None])), [ord(GAP)])
        self.assertEqual(self.store.entry_gaps([]), {})

    def test_entry_wins_over_a_stale_verdict(self):
        self.store.save_entry_gap(GAP, NO_DATA)
        self.store.save_entry(GAP, {"text_paragraphs": ["後來拿到的卡"]})
        self.assertIsNone(self.store.get_entry_gap(ord(GAP)))
        self.assertEqual(self.store.entry_gaps([ord(GAP)]), {})
        self.store.clear_entry_gap(ord(GAP))
        self.store.clear_entry_gap(ord(GAP))  # 没有行时清一次不出错
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM entry_gaps").fetchone()[0], 0)

    def test_answering_again_refreshes_the_one_record_and_is_logged(self):
        self.store.save_entry_gap(GAP, NO_DATA)
        self.store.save_entry_gap(GAP, b"another body")
        with sqlite3.connect(self.db) as c:
            rows = c.execute("SELECT sword, body_sha256 FROM entry_gaps").fetchall()
            actions = [r[0] for r in c.execute(
                "SELECT action FROM fetch_log WHERE kind='entry' AND key=?", (f"U+{ord(GAP):04X}",))]
        self.assertEqual(rows, [(GAP, kangxi_store.sha256_of(b"another body"))])
        self.assertEqual(actions, ["no-data", "no-data"])

    def test_database_from_before_the_table_reads_as_no_verdict_and_is_not_written(self):
        with sqlite3.connect(self.db) as c:
            c.execute("DROP TABLE entry_gaps")  # 加这张表之前建的库
        before = self.db.read_bytes()
        readonly = kangxi_store.KangxiStore(self.db, readonly=True)
        self.assertEqual(readonly.coded_chars_missing_entries(3530), [GAP])
        self.assertEqual(readonly.page_rows()[0]["entries_missing_n"], 1)
        self.assertIsNone(readonly.get_entry_gap(ord(GAP)))
        self.assertEqual(readonly.entry_gaps([ord(GAP)]), {})
        self.assertEqual(self.db.read_bytes(), before)
        # 抓取脚本一开可写连接就把表补上
        kangxi_store.KangxiStore(self.db)
        self.assertEqual(kangxi_store.KangxiStore(self.db, readonly=True).entry_gaps([ord(GAP)]), {})


class EntryGapFetchTest(unittest.TestCase):
    """fetch_kangxi_entry：站点答「查無資料」是定论，不是抓取失败。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "entries"
        self.out.mkdir()
        self.db = Path(tmp.name) / "crawl.sqlite3"
        self.store = kangxi_store.KangxiStore(self.db)
        self.store.save_reading(3530, READING)
        self.store.save_page_chars(3530, [head(0, OTHER), head(1, GAP)])
        self.store.save_entry(OTHER, {"text_paragraphs": ["玉色。"]})
        patches = (mock.patch.object(fe, "http_get", return_value=(NO_DATA, "text/html; charset=UTF-8")),
                   mock.patch.object(fe, "polite_sleep"), mock.patch.object(fe, "check_robots"))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.http = fe.http_get  # 打过桩后模块属性就是替身

    def fetch(self, sword: str, *, force: bool = False) -> bool:
        """直接调 fetch_entry（脚本的逐字入口）；stdout／stderr 收进替身，不刷测试输出。"""
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return fe.fetch_entry(sword, self.out, self.store, save_html=False, force=force)

    def run_main(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        with mock.patch.object(sys, "argv", ["fetch_kangxi_entry.py", *argv,
                                             "--out", str(self.out), "--db", str(self.db)]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            rc = fe.main()
        return rc, out.getvalue()

    def test_no_data_answer_is_recorded_and_never_asked_about_again(self):
        self.assertTrue(self.fetch(GAP, force=False))
        self.assertEqual(self.http.call_count, 1)
        self.assertEqual(self.store.get_entry_gap(ord(GAP))["sword"], GAP)
        self.assertIsNone(self.store.get_entry(ord(GAP)))
        self.assertFalse((self.out / f"{ord(GAP):04X}.json").exists())  # 没有卡，不落 JSON 副本

        self.assertTrue(self.fetch(GAP, force=False))
        self.assertEqual(self.http.call_count, 1)  # 第二次零网络

    def test_page_run_succeeds_and_names_the_headword(self):
        rc, out = self.run_main("--pages", "3530")
        self.assertEqual(rc, 0, out)
        self.assertIn("完成：2/2 字", out)
        self.assertIn(f"站点查無資料 1 个：['{GAP}']", out)
        self.assertEqual(self.store.coded_chars_missing_entries(3530), [])

        rc, again = self.run_main("--pages", "3530")  # 再跑一遍：不再联网，结论照报
        self.assertEqual((rc, self.http.call_count), (0, 1))
        self.assertIn(f"站点查無資料 1 个：['{GAP}']", again)

    def test_page_that_is_neither_a_card_nor_the_notice_is_still_a_failure(self):
        self.http.return_value = (b"<html><center>Service Unavailable</center></html>", "text/html")
        self.assertFalse(self.fetch(GAP, force=False))
        self.assertIsNone(self.store.get_entry_gap(ord(GAP)))  # 不记成定论：下次还会重试
        rc, out = self.run_main("--pages", "3530")
        self.assertEqual(rc, 1)
        self.assertIn(f"失败：['{GAP}']", out)
        self.assertNotIn("站点查無資料", out)

        self.http.side_effect = RuntimeError("多次重试仍失败")
        with self.assertRaises(RuntimeError):
            self.fetch(GAP, force=False)
        self.assertIsNone(self.store.get_entry_gap(ord(GAP)))

    def test_force_recheck_that_finds_a_card_lifts_the_verdict(self):
        self.store.save_entry_gap(GAP, NO_DATA)
        card = {"sword": GAP, "text_paragraphs": ["後來拿到的卡。"], "text_chars": 8, "pua_other": [],
                "juan": "〈午集上〉", "wuying_edition": {"page": 3530, "nth_char": 6}}
        self.http.return_value = (b"<html>card</html>", "text/html")
        with mock.patch.object(fe, "parse_detail", return_value=dict(card)):
            self.assertTrue(self.fetch(GAP, force=True))
        self.assertEqual(self.http.call_count, 1)  # --force 才为它联网
        row = self.store.get_entry(ord(GAP))
        self.assertEqual(json.loads(row["record_json"])["text_paragraphs"], ["後來拿到的卡。"])
        with sqlite3.connect(self.db) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM entry_gaps").fetchone()[0], 0)


class EntryGapDraftTest(unittest.TestCase):
    """草稿：只有字头行，行下一行注释说明；预取状态与重放同一口径。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "ocr-cache").mkdir()
        db = root / "crawl.sqlite3"
        store = kangxi_store.KangxiStore(db)
        store.save_page_chars(3530, [head(0, "瑨"), head(1, GAP), head(2, OTHER)])
        store.save_entry("瑨", {"text_paragraphs": ["石之似玉者。"]})
        store.save_entry(OTHER, {"text_paragraphs": ["玉色。"]})
        store.save_entry_gap(GAP, NO_DATA)
        self.store = kangxi_store.KangxiStore(db, readonly=True)
        patch = mock.patch.object(kpt.paths, "OCR_CACHE_DIR", root / "ocr-cache")
        patch.start()
        self.addCleanup(patch.stop)

    def test_draft_keeps_the_head_line_and_says_why_it_has_no_text(self):
        draft, counts = kpt.build_draft_gj(3530, self.store, fold=False)
        self.assertEqual(
            draft, f"@3530\n\n#瑨\n\n石之似玉者。\n\n#{GAP}\n\n{NOTE}\n\n#瑩\n\n玉色。\n")
        self.assertEqual(counts["site_gaps"], 1)
        self.assertTrue(any(note.startswith(f"站点查無資料 1 个（{GAP}）") for note in counts["ocr_notes"]),
                        counts["ocr_notes"])

    def test_without_the_verdict_the_head_line_stays_bare(self):
        """还没查明时不说「查無資料」：只是没有库文的光杆字头，同以前。"""
        chars = [head(0, "瑨"), head(1, GAP)]
        details = {c["svg"]: None for c in chars}
        bands, counts = kpt._draft_bands(chars, details)
        self.assertEqual(bands, [["#瑨"], [f"#{GAP}"]])
        self.assertNotIn("site_gaps", counts)

    def test_replay_and_prefetch_state_agree_with_the_draft(self):
        # 重放自己按默认路径开库：指到这里的临时库，不碰真库
        with tempfile.TemporaryDirectory() as td, mock.patch.object(kpt, "ANNOTATIONS", Path(td)), \
                mock.patch.object(kpt.kangxi_store, "KangxiStore", return_value=self.store):
            replay = kpt.cmd_pipeline_replay(3530)
        state = kpt.page_prefetch_state(3530, self.store)
        self.assertEqual(replay["data"]["missing_entries"], [])
        self.assertEqual(replay["draft"]["counts"]["site_gaps"], 1)
        self.assertIn([NOTE], replay["draft"]["stages"][0]["bands"])
        self.assertEqual(state["steps"]["entries"],
                         {"ok": True, "detail": f"字头 3，缺详情 0；站点查無資料 1（{GAP}）"})


class EntryGapAddTest(unittest.TestCase):
    """加页：站点查無資料的字头不挡 add；定论已在库里就不再起抓取脚本。"""

    ROW = {"codepoint": ord(GAP), "sword": GAP, "checked_at": "2026-12-08T11:30:00", "body_sha256": "x"}
    ENTRIES = {"瑨": {"text_paragraphs": ["石之似玉者。"]}, "瑩": {"text_paragraphs": ["玉色。"]}}

    @contextlib.contextmanager
    def environment(self, store):
        """跑真正的 cmd_add（组装草稿并写稿）；采集与图像依赖换成替身，同 test_draft_continuation。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ann = root / "annotations"
            ann.mkdir()
            scan = root / "3530.jpg"
            scan.touch()
            store.page_missing.return_value = False
            store.get_page.return_value = {"scan_file": str(scan), "scan_sha256": "fixture", "scan_bytes": 0,
                                           "scan_width": 1130, "scan_height": 1731}

            def detail(head, *_args, **_kwargs):  # 收码位（加页）或单字（部首判定）
                return self.ENTRIES.get(head if isinstance(head, str) else chr(head))

            with (mock.patch.object(kpt, "REPO", root),
                  mock.patch.object(kpt, "ANNOTATIONS", ann),
                  mock.patch.object(kpt, "MANIFEST", root / "manifest.json"),
                  mock.patch.object(kpt, "load_manifest", return_value={"images_dir": str(root), "pages": []}),
                  mock.patch.object(kpt.kangxi_store, "KangxiStore", return_value=store),
                  mock.patch.object(kpt, "page_heads", return_value=[head(0, "瑨"), head(1, GAP), head(2, OTHER)]),
                  mock.patch.object(kpt, "entry_detail", side_effect=detail),
                  mock.patch.object(kpt, "_ocr_cache_read", return_value=None),
                  mock.patch.object(kpt, "page_ocr"),
                  mock.patch.object(kpt, "ocr_regroup_bands", side_effect=lambda p, b: (b, "未运行图像分列")),
                  mock.patch.object(kpt, "_compare_bands", return_value={}),
                  mock.patch.object(kpt, "_log_ts"),
                  mock.patch.object(kpt, "prefetch_next_page"),
                  mock.patch.object(kangxi_svg_cache, "pick_svg_dir", return_value=root),
                  mock.patch.object(kangxi_svg_cache, "cache_page_svgs", return_value={})):
                yield ann

    def test_verdict_on_record_adds_the_page_and_crawls_nothing(self):
        store = mock.Mock()
        store.entry_gaps.return_value = {ord(GAP): dict(self.ROW)}
        store.get_entry_gap.return_value = None
        with self.environment(store) as ann, \
                mock.patch.object(kpt, "run_fetch", side_effect=AssertionError("定论不该再起抓取脚本")) as fetch:
            result = kpt.cmd_add(3530)
            draft = (ann / "3530.gj").read_text(encoding="utf-8")
        self.assertTrue(result["ok"])
        fetch.assert_not_called()
        self.assertIn(f"#{GAP}\n\n{NOTE}\n", draft)
        self.assertIn("字头详情：库中已有 2/3，未联网；站点查無資料 1 个", result["summaries"])
        self.assertTrue(any(note.startswith(f"站点查無資料 1 个（{GAP}）") for note in result["summaries"]),
                        result["summaries"])

    def test_verdict_recorded_by_the_crawl_script_during_the_run_also_adds_the_page(self):
        store = mock.Mock()
        recorded = {}
        store.entry_gaps.side_effect = lambda codepoints: dict(recorded)  # 抓取脚本跑完才有
        store.get_entry_gap.return_value = None

        def crawl(script, page, label):
            recorded[ord(GAP)] = dict(self.ROW)
            return f"{label}：联网补抓完成"

        with self.environment(store) as ann, mock.patch.object(kpt, "run_fetch", side_effect=crawl) as fetch:
            result = kpt.cmd_add(3530)
            draft = (ann / "3530.gj").read_text(encoding="utf-8")
        self.assertEqual([call.args[0] for call in fetch.call_args_list], ["fetch_kangxi_entry.py"])
        self.assertTrue(result["ok"])
        self.assertIn(f"#{GAP}\n\n{NOTE}\n", draft)


class EntryGapContinuationTest(unittest.TestCase):
    """下一页的前页续入：页末字头站点查無資料就到它为止，不退到更早的字头当宿主（@7491 𧥙 是页末字头）。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.ann = root / "annotations"
        self.ann.mkdir()
        db = root / "crawl.sqlite3"
        store = kangxi_store.KangxiStore(db)
        store.save_entry("甲", {"text_paragraphs": ["甲之釋文。", "又一段。"]})
        store.save_entry_gap(GAP, NO_DATA)
        self.store = kangxi_store.KangxiStore(db, readonly=True)
        patch = mock.patch.object(kpt, "ANNOTATIONS", self.ann)
        patch.start()
        self.addCleanup(patch.stop)

    def page(self, number: int, text: str) -> None:
        (self.ann / f"{number:04d}.gj").write_text(text, encoding="utf-8")

    def test_last_headword_without_site_text_stops_the_continuation(self):
        self.page(370, f"@370\n\n#甲\n甲之釋文。\n\n#{GAP}\n對照原圖補錄的正文，排到了下一頁\n")
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, [])
        self.assertIsNone(info["head"])
        self.assertEqual(info["skipped"],
                         f"第 370 页末字头「{GAP}」站点查無資料，续文没有库文可续，请对照原图补录")
        # 校对页「页首续文」提示同一口径：算不出余段，原因照给
        out = kpt.page_head_continuation(371, "對照原圖補錄的正文", self.store)
        self.assertEqual((out["state"], out["reason"]), ("unknown", info["skipped"]))

    def test_merely_missing_detail_still_falls_back_to_the_earlier_headword(self):
        """没详情又不是定论的字头（如行内古文变体）照旧跳过，宿主往前找。"""
        self.page(370, "@370\n\n#甲\n甲之釋文。\n\n#乙\n乙的正文\n")
        _cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(info["head"], "甲")

    def test_walking_back_stops_at_the_verdict_too(self):
        self.page(370, "@370\n\n只有續文，沒有字頭。\n")
        self.page(369, f"@369\n\n#甲\n甲之釋文。\n\n#{GAP}\n補錄的正文\n")
        cont, info = kpt.continuation_from_prev(371, self.store)
        self.assertEqual(cont, [])
        self.assertEqual(info["host_page"], 370)
        self.assertEqual(info["skipped"],
                         f"第 369 页末字头「{GAP}」站点查無資料，续文没有库文可续，请对照原图补录")


if __name__ == "__main__":
    unittest.main()
