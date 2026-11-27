"""加页流程优化（2026-11-27）：预取只补缺的那一步、加页不抢库的写锁、字格检测可直接吃原图。
全部用临时目录与替身，零网络、不碰真库。"""
from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
import kangxi_page_tool as kpt
import kangxi_store
import kangxi_svg_cache
import scan_grid


def steps_of(result):
    return [(s["step"], s["ok"]) for s in result]


class PrefetchOnlyWhatIsMissingTest(unittest.TestCase):
    """_prefetch_pipeline：库里有的不再抓、缓存有效的不再识别，末尾预热字格检测。"""

    def run_pipeline(self, *, page_missing=False, entries_missing=(), fetch_rc=0, db_error=False,
                     image=True, grid_error=None):
        with tempfile.TemporaryDirectory() as td:
            store = mock.Mock()
            store.page_missing.return_value = {"reading", "scan"} if page_missing else set()
            # 补抓前缺这些、补抓后不缺（第二次询问发生在抓取脚本跑完之后）
            store.coded_chars_missing_entries.side_effect = [list(entries_missing), []]
            opened = []

            def open_store(readonly=False, *_args, **_kwargs):
                opened.append(readonly)
                if db_error and readonly and len(opened) == 1:
                    raise sqlite3.OperationalError("unable to open database file")
                return store

            (Path(td) / "logs").mkdir()  # 预取日志落这里，不碰真日志
            found = kpt.PageImage(Path(td) / "1070.jpg", "sha") if image else None
            grid = mock.Mock(return_value={"ok": True, "bands": [[0] * 4] * 8, "rings": [],
                                           "blank_cells": []})
            if grid_error:
                grid.side_effect = grid_error
            with mock.patch.object(kpt.kangxi_store, "KangxiStore", side_effect=open_store), \
                 mock.patch.object(kpt, "subprocess") as sub, \
                 mock.patch.object(kpt, "page_ocr", return_value="正文") as ocr, \
                 mock.patch.object(kpt, "page_image", return_value=found), \
                 mock.patch.object(kpt.paths, "LOGS_DIR", Path(td) / "logs"), \
                 mock.patch.object(kangxi_svg_cache, "cache_page_svgs",
                                   return_value={"hit": 0, "adopt": 0, "fetch": 0, "error": 0}), \
                 mock.patch.object(kangxi_svg_cache, "pick_svg_dir", return_value=Path(td)), \
                 mock.patch.object(scan_grid, "scan_grid", grid) as warm:
                sub.run.return_value.returncode = fetch_rc
                sub.run.return_value.stderr = "boom"
                steps = kpt._prefetch_pipeline(1070)
            return steps, sub, opened, ocr, warm

    def test_ready_page_runs_no_crawl_script_and_only_opens_read_only(self):
        """全书已入库：页数据、字头详情都在库里——不再起抓取脚本（它联网核查 robots、还做全库统计）。"""
        steps, sub, opened, ocr, warm = self.run_pipeline()
        self.assertEqual(steps_of(steps), [("fetch", True), ("entries", True), ("ocr", True),
                                          ("svg", True), ("scan-grid", True)])
        self.assertEqual(steps[0]["detail"], "库中已有，未起抓取脚本")
        sub.run.assert_not_called()
        self.assertGreaterEqual(len(opened), 1)
        self.assertTrue(all(opened), opened)  # 这条链路不写库，一律只读连接
        ocr.assert_called_once_with(1070, store=ocr.call_args.kwargs["store"])

    def test_ready_page_warms_the_scan_grid_from_the_stored_scan(self):
        """预热走校对页同一份磁盘缓存；下一页还没进清单，所以直接把原图交给它。"""
        _, _, _, _, warm = self.run_pipeline()
        warm.assert_called_once()
        self.assertEqual(warm.call_args.args[0], {"page": 1070, "rings": True})
        self.assertEqual(warm.call_args.kwargs["cache"], kpt.paths.SCAN_GRID_CACHE_DIR)
        self.assertEqual(warm.call_args.kwargs["image"].name, "1070.jpg")

    def test_page_not_in_the_store_is_crawled_then_reopened(self):
        steps, sub, opened, _, _ = self.run_pipeline(page_missing=True)
        self.assertEqual(steps_of(steps)[:2], [("fetch", True), ("entries", True)])
        self.assertEqual(steps[0]["detail"], "阅读页+原图已抓取入库")
        self.assertEqual(sub.run.call_count, 1)
        self.assertTrue(sub.run.call_args.args[0][1].endswith("fetch_kangxi_page.py"))
        self.assertTrue(all(opened), opened)

    def test_failed_crawl_stops_the_pipeline(self):
        steps, sub, _, _, warm = self.run_pipeline(page_missing=True, fetch_rc=1)
        self.assertEqual(steps_of(steps), [("fetch", False)])
        self.assertIn("退出码 1", steps[0]["detail"])
        self.assertEqual(sub.run.call_count, 1)
        warm.assert_not_called()

    def test_missing_entry_details_are_fetched_but_not_the_page(self):
        steps, sub, _, _, _ = self.run_pipeline(entries_missing=["互"])
        self.assertEqual(sub.run.call_count, 1)
        self.assertTrue(sub.run.call_args.args[0][1].endswith("fetch_kangxi_entry.py"))
        self.assertEqual(steps_of(steps), [("fetch", True), ("entries", True), ("ocr", True),
                                          ("svg", True), ("scan-grid", True)])
        self.assertIn("补抓 1 个字头详情", steps[1]["detail"])

    def test_store_that_cannot_be_opened_read_only_is_created_by_the_crawl_script(self):
        """全新环境里库还不存在：只读连接打不开，先让抓取脚本建库，再只读打开。"""
        steps, sub, opened, _, _ = self.run_pipeline(db_error=True)
        self.assertEqual(opened, [True, True])
        self.assertEqual(sub.run.call_count, 1)
        self.assertTrue(sub.run.call_args.args[0][1].endswith("fetch_kangxi_page.py"))
        self.assertEqual(steps_of(steps)[0], ("fetch", True))

    def test_warm_failure_is_logged_and_does_not_hide_the_earlier_steps(self):
        steps, _, _, _, _ = self.run_pipeline(grid_error=ValueError("No scan frame/grid evidence"))
        self.assertEqual(steps_of(steps), [("fetch", True), ("entries", True), ("ocr", True),
                                          ("svg", True), ("scan-grid", False)])
        self.assertIn("ValueError", steps[-1]["detail"])

    def test_missing_scan_skips_the_warm(self):
        steps, _, _, _, warm = self.run_pipeline(image=False)
        warm.assert_not_called()
        self.assertEqual(steps_of(steps)[-1], ("scan-grid", False))
        self.assertEqual(steps[-1]["detail"], "原图不在，未预热")


class AddNeverTakesTheWriteLockTest(unittest.TestCase):
    """cmd_add 自己不写库（缺的由抓取子进程补）：只用只读连接，不被别处的读锁挡住。"""

    def test_add_opens_the_store_read_only(self):
        with mock.patch.object(kpt, "load_manifest", return_value={"pages": [], "images_dir": "/tmp"}), \
             mock.patch.object(kpt.kangxi_store, "KangxiStore") as store_cls, \
             mock.patch.object(kpt, "run_fetch") as fetch, \
             mock.patch.object(kpt, "_log_ts"), mock.patch.object(kpt, "prefetch_next_page"), \
             mock.patch.object(kpt, "MANIFEST", Path("/nonexistent/manifest.json")):
            store_cls.return_value.page_missing.return_value = set()
            with self.assertRaises(Exception):  # 没有原图数据，流程在后面报错停住——这里只看连接方式
                kpt.cmd_add(1070)
        self.assertGreaterEqual(store_cls.call_count, 1)
        self.assertTrue(all(c.kwargs == {"readonly": True} for c in store_cls.call_args_list), store_cls.call_args_list)
        fetch.assert_not_called()

    def test_add_crawls_first_when_the_store_cannot_be_opened_read_only(self):
        states = iter([sqlite3.OperationalError("unable to open database file"), mock.Mock()])

        def open_store(**_kwargs):
            item = next(states)
            if isinstance(item, Exception):
                raise item
            return item

        with mock.patch.object(kpt, "load_manifest", return_value={"pages": [], "images_dir": "/tmp"}), \
             mock.patch.object(kpt.kangxi_store, "KangxiStore", side_effect=open_store), \
             mock.patch.object(kpt, "run_fetch", return_value="页数据：联网补抓完成") as fetch, \
             mock.patch.object(kpt, "_log_ts"), mock.patch.object(kpt, "prefetch_next_page"), \
             mock.patch.object(kpt, "MANIFEST", Path("/nonexistent/manifest.json")):
            with self.assertRaises(Exception):  # 抓取之后仍然没有原图数据：流程在后面报错停住——这里只看次序
                kpt.cmd_add(1070)
        fetch.assert_called_once()
        self.assertTrue(fetch.call_args.args[0].endswith("fetch_kangxi_page.py"))


class ScanGridFromGivenImageTest(unittest.TestCase):
    def test_given_image_matches_the_manifest_lookup(self):
        """下一页还没进清单时按原图测量，结果与按清单取图完全相同。"""
        fixture = Path(__file__).parent / "fixtures" / "kangxi-1011.jpg"
        with tempfile.TemporaryDirectory() as temp:
            listing = Path(temp) / "manifest.json"
            # 清单里还没有这一页
            listing.write_text(json.dumps({"images_dir": str(fixture.parent.resolve()),
                                           "pages": [{"page": 1010, "image": fixture.name}]}))
            with self.assertRaisesRegex(ValueError, "页码不在数据集内"):
                scan_grid.scan_grid({"page": 1011}, listing)
            direct = scan_grid.scan_grid({"page": 1011}, listing, image=fixture)
            listing.write_text(json.dumps({"images_dir": str(fixture.parent.resolve()),
                                           "pages": [{"page": 1011, "image": fixture.name}]}))
            from_manifest = scan_grid.scan_grid({"page": 1011}, listing)
        self.assertEqual(direct, from_manifest)
        self.assertEqual(len(direct["bands"]), 8)

    def test_invalid_page_is_rejected_even_with_an_image(self):
        with self.assertRaises(ValueError):
            scan_grid.scan_grid({"page": 0}, image=Path("x.jpg"))


class StoreStatsIndexTest(unittest.TestCase):
    """stats() 在抓取脚本里每次都跑：每条计数都必须走索引（无索引时全表扫描 10.5 秒、持读锁挡写者）。"""

    def test_counts_follow_the_data_including_missing_bodies(self):
        with tempfile.TemporaryDirectory() as td:
            store = kangxi_store.KangxiStore(Path(td) / "crawl.sqlite3")
            store.save_reading(1, b"<html>collected</html>")
            store.save_page_chars(1, [{"page": 1, "ord": 0, "svg": "0000s/raw.svg", "char": None, "codepoint": None,
                                       "page_seq": 1, "entry_no": None, "k_code": "K1"}])
            store.save_entry("互", {"p": []}, raw_html="<html>detail</html>")
            store.save_entry("甲", {"p": []})  # 采纳旧 JSON：没有详情页原文
            self.assertEqual(store.stats(), {
                "pages_total": 1, "pages_with_scan": 0, "pages_with_reading": 1,
                "entries_total": 2, "entries_with_raw_html": 1,
                "page_chars_total": 1, "page_chars_unencoded": 1,
            })
            with sqlite3.connect(Path(td) / "crawl.sqlite3") as c:
                names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='index'")}
            self.assertLessEqual({"idx_pages_scan_sha", "idx_pages_has_reading", "idx_entries_has_raw_html"}, names)

    def test_every_count_can_be_answered_from_an_index_alone(self):
        """逐条检查：至少有一个索引能直接答出这条计数（计划里有 COVERING INDEX，不必回表读正文）。
        空库上优化器未必挑索引，所以用 INDEXED BY 逐个索引去问，而不是看它默认选了什么。"""
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "crawl.sqlite3"
            kangxi_store.KangxiStore(db)
            seen = []
            real_connect = sqlite3.connect

            def connect(*args, **kwargs):
                conn = real_connect(*args, **kwargs)
                conn.set_trace_callback(seen.append)
                return conn

            with mock.patch.object(kangxi_store.sqlite3, "connect", connect):
                kangxi_store.KangxiStore(db, readonly=True).stats()
            queries = [s for s in seen if s.lstrip().upper().startswith("SELECT")]
            self.assertEqual(len(queries), 7, queries)
            with sqlite3.connect(db) as c:
                indexes = {}
                for name, table in c.execute("SELECT name, tbl_name FROM sqlite_master WHERE type = 'index'"):
                    indexes.setdefault(table, []).append(name)
                for query in queries:
                    head, _, tail = query.partition(" WHERE ")
                    table = head.split()[-1]
                    plans = []
                    for name in indexes.get(table, []):
                        forced = f"{head} INDEXED BY {name}" + (f" WHERE {tail}" if tail else "")
                        plans += [row[3] for row in c.execute("EXPLAIN QUERY PLAN " + forced)]
                    self.assertTrue(any("COVERING INDEX" in plan for plan in plans),
                                    f"没有索引能直接回答：{query}；计划：{plans}")


if __name__ == "__main__":
    unittest.main()
