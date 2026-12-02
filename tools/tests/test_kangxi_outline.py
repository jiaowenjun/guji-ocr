"""卷部大纲（kangxi_outline）：并段规则、爬取库读取、缓存。真实临时 SQLite，零网络。"""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import kangxi_outline as ko

JS, JC, CS = ("子集上", "一"), ("子集上", "丶"), ("丑集上", "口")  # 子集上·一部、子集上·丶部、丑集上·口部


def entry(juan: str, radical: str) -> dict:
    return {"juan": f"〈{juan}〉", "radical": radical, "sword": "甲"}


class OutlineRulesTest(unittest.TestCase):
    def test_page_key_most_frequent_then_previous_then_first(self):
        self.assertEqual(ko.page_key([JS, JS]), JS)
        # 首字头记在别处（@662 的样子），页里占多数的才是这一页的
        self.assertEqual(ko.page_key([("亥集下", "麻"), JC, JS, JC]), JC)
        # 并列：上一段的部还在就沿用（换部那页上前后两部各半，算前一部的）；否则取先出现的
        dao, li = ("子集下", "刀"), ("子集下", "力")
        self.assertEqual(ko.page_key([dao, dao, li, li], dao), dao)
        self.assertEqual(ko.page_key([dao, dao, li, li], li), li)
        self.assertEqual(ko.page_key([dao, li, li, li], dao), li)
        self.assertEqual(ko.page_key([("亥集下", "麻"), dao], dao), dao)
        self.assertEqual(ko.page_key([JS, JC]), JS)
        self.assertEqual(ko.page_key([JS, JC], CS), JS)
        self.assertIsNone(ko.page_key([]))
        self.assertIsNone(ko.page_key([], JS))

    def test_clean_juan(self):
        self.assertEqual(ko.clean_juan("〈子集上〉"), "子集上")
        self.assertEqual(ko.clean_juan(" 〈備考 亥集〉 "), "備考 亥集")
        self.assertEqual(ko.clean_juan("子集上"), "子集上")
        self.assertIsNone(ko.clean_juan(""))
        self.assertIsNone(ko.clean_juan(None))
        self.assertIsNone(ko.clean_juan("〈〉"))

    def test_segments_continue_and_split(self):
        pages = [(1, [JS]), (2, []), (3, [JS]), (4, [JC, JC]), (5, [JC]), (6, [CS])]
        self.assertEqual(ko.segments_from_pages(pages), [
            {"page": 1, "juan": "子集上", "radical": "一"},
            {"page": 4, "juan": "子集上", "radical": "丶"},
            {"page": 6, "juan": "丑集上", "radical": "口"},
        ])
        self.assertEqual(ko.segments_from_pages([]), [])
        self.assertEqual(ko.segments_from_pages([(1, []), (2, [])]), [])

    def test_boundary_page_goes_to_the_new_part_by_majority(self):
        # 第 9 页上换了部：前两列还是一部，后面都是丶部——算丶部的头一页
        pages = [(8, [JS]), (9, [JS, JC, JC, JC]), (10, [JC])]
        self.assertEqual([s["page"] for s in ko.segments_from_pages(pages)], [8, 9])
        # 各占一半：算前一部的，下一页才换
        self.assertEqual([s["page"] for s in ko.segments_from_pages([(8, [JS]), (9, [JS, JS, JC, JC]), (10, [JC])])], [8, 10])

    def test_glitch_single_page_between_identical_segments_is_removed(self):
        # @662：首字头记成亥集下·麻部，前后都是子集下·刀部；页内别的字头才是刀部，但也有整页只有它的情况
        dao, ma = ("子集下", "刀"), ("亥集下", "麻")
        pages = [(660, [dao]), (661, [dao, dao]), (662, [ma, dao]), (663, [dao]), (664, [dao, ("子集下", "力"), ("子集下", "力")])]
        self.assertEqual(ko.segments_from_pages(pages), [
            {"page": 660, "juan": "子集下", "radical": "刀"},
            {"page": 664, "juan": "子集下", "radical": "力"},
        ])
        # 记错的首字头＋上一部的字头：上一部的还在，沿用；整页只有那一个记错的字头：靠前后相同去掉
        self.assertEqual(ko.segments_from_pages([(1, [JS]), (2, [ma, JS]), (3, [JS])]),
                         [{"page": 1, "juan": "子集上", "radical": "一"}])
        self.assertEqual(ko.segments_from_pages([(1, [JS]), (2, [ma]), (3, [JS])]),
                         [{"page": 1, "juan": "子集上", "radical": "一"}])
        # 两页的段不是毛刺（换部的那两页）——保留
        self.assertEqual([s["page"] for s in ko.segments_from_pages([(1, [JS]), (2, [JC]), (3, [JC]), (4, [JS])])], [1, 2, 4])

    def test_juan_change_is_a_new_segment_even_if_radical_matches(self):
        pages = [(1, [JS]), (2, [("子集中", "一"), ("子集中", "一")])]
        self.assertEqual(ko.segments_from_pages(pages), [
            {"page": 1, "juan": "子集上", "radical": "一"}, {"page": 2, "juan": "子集中", "radical": "一"}])


class OutlineStoreTest(unittest.TestCase):
    def setUp(self):
        # 夹具库用爬取库的真实表结构来建（kangxi_outline 自己只读，不依赖这个模块）
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
        import kangxi_store

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "crawl.sqlite3"
        self.cache = root / "var" / "kangxi-outline.json"
        self.store = kangxi_store.KangxiStore(self.db)
        for ch, (juan, radical) in {"甲": JS, "乙": JC, "丙": CS, "丁": ("亥集下", "麻")}.items():
            self.store.save_entry(ch, entry(juan, radical))

    def heads(self, page: int, chars: list[str | None]) -> None:
        self.store.save_page_chars(page, [
            {"page": page, "ord": n, "page_seq": None, "entry_no": None, "k_code": None if ch is None else "K1",
             "codepoint": None if ch is None else ord(ch), "char": ch, "svg": f"{page}-{n}.svg"}
            for n, ch in enumerate(chars)
        ])

    def test_fetch_pages_and_build_with_cache(self):
        self.heads(1, ["甲", None, "甲"])   # 未编码字头没有词条，不参与
        self.heads(2, ["丁", "乙", "乙"])   # 首字头记在别处：乙出现两次
        self.heads(3, ["乙"])
        self.heads(4, ["丁", "甲", "甲"])     # @662 的样子：首字头记在别处，页里一部的占多数
        self.heads(5, ["甲"])
        self.heads(6, ["丙", "丙"])
        self.assertEqual(ko.fetch_pages(self.db), [(1, [JS, JS]), (2, [("亥集下", "麻"), JC, JC]), (3, [JC]), (4, [("亥集下", "麻"), JS, JS]), (5, [JS]), (6, [CS, CS])])
        segments, cached = ko.build(self.db, self.cache)
        self.assertFalse(cached)
        self.assertEqual(segments, [
            {"page": 1, "juan": "子集上", "radical": "一"}, {"page": 2, "juan": "子集上", "radical": "丶"},
            {"page": 4, "juan": "子集上", "radical": "一"}, {"page": 6, "juan": "丑集上", "radical": "口"},
        ])
        saved = json.loads(self.cache.read_text(encoding="utf-8"))
        self.assertEqual(saved["segments"], segments)
        self.assertEqual(saved["stamp"]["entries"], 4)
        self.assertEqual(saved["stamp"]["page_chars"], 13)
        # 第二次走缓存；库变了重算；缓存坏了也重算
        self.assertEqual(ko.build(self.db, self.cache), (segments, True))
        self.store.save_entry("戊", entry("丑集上", "口"))
        self.assertEqual(ko.build(self.db, self.cache)[1], False)
        self.assertEqual(ko.build(self.db, self.cache)[1], True)
        self.cache.write_text("{not json", encoding="utf-8")
        self.assertEqual(ko.build(self.db, self.cache)[1], False)
        self.assertEqual(ko.build(self.db, self.cache, refresh=True)[1], False)
        self.assertEqual(ko.build(self.db, self.cache)[1], True)
        # 段的形状不对的缓存不认
        data = json.loads(self.cache.read_text(encoding="utf-8"))
        for bad in ([], [{"page": 3, "juan": "x", "radical": "y"}, {"page": 2, "juan": "x", "radical": "y"}], [{"page": 2, "juan": 1, "radical": "y"}]):
            self.cache.write_text(json.dumps({**data, "segments": bad}), encoding="utf-8")
            self.assertFalse(ko.build(self.db, self.cache)[1])

    def test_cache_write_failure_does_not_fail_the_result(self):
        self.heads(1, ["甲"])
        with patch.object(ko, "save_cache", side_effect=OSError("disk full")):
            self.assertEqual(ko.build(self.db, self.cache), ([{"page": 1, "juan": "子集上", "radical": "一"}], False))

    def test_main_prints_one_json_line_and_reports_errors(self):
        self.heads(1, ["丙"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(sys, "argv", ["kangxi_outline.py", "--db", str(self.db), "--cache", str(self.cache)]):
            self.assertEqual(ko.main(), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(out.getvalue().count("\n"), 1)
        self.assertEqual((data["ok"], data["cached"], data["segments"]), (True, False, [{"page": 1, "juan": "丑集上", "radical": "口"}]))
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM page_chars")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(sys, "argv", ["kangxi_outline.py", "--db", str(self.db), "--cache", str(self.cache), "--refresh"]):
            self.assertEqual(ko.main(), 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out), patch.object(sys, "argv", ["kangxi_outline.py", "--db", str(self.db.parent / "missing.sqlite3")]):
            self.assertEqual(ko.main(), 1)
        self.assertFalse(json.loads(out.getvalue())["ok"])

    def test_empty_page_chars_table_gives_no_segments_instead_of_crashing(self):
        self.assertEqual(ko.fetch_pages(self.db), [])
        self.assertEqual(ko.segments_from_pages([]), [])


if __name__ == "__main__":
    unittest.main()
