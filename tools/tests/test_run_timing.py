"""加页分步耗时记录与汇总的测试；文件 I/O 隔离到临时目录。"""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import run_timing as rt


class TestRunTiming(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = Path(self.tmp.name) / "add-timing.jsonl"
        self.addCleanup(rt.finish_run)
        rt._RUN = None

    def read(self):
        return [json.loads(line) for line in self.file.read_text(encoding="utf-8").splitlines()]

    def test_stages_are_noop_without_run(self):
        with rt.stage("x") as step:
            self.assertIsNone(step)
            time.sleep(0.01)
        rt.mark("里程碑")
        rt.add("y", 3.0)
        rt.note(counts={})
        self.assertIsNone(rt.finish_run())
        self.assertFalse(self.file.exists())

    def test_record_has_flat_steps_with_notes_and_events(self):
        rt.start_run("add", 1051)
        with rt.stage("add.page_ocr", page=1051) as step:
            step["hit"] = True
        with rt.stage("add.draft"):
            time.sleep(0.002)  # at 只记到毫秒：父子起点错开，时间序才有区分
            with rt.stage("draft.trim"):
                time.sleep(0.02)
        rt.mark("草稿+manifest 写盘完成")
        rt.note(counts={"chars": 3})
        rec = rt.finish_run(file=self.file)
        self.assertEqual(len(self.read()), 1)
        self.assertEqual(self.read()[0], rec)
        self.assertEqual((rec["kind"], rec["page"], rec["ok"]), ("add", 1051, True))
        # 步骤在退出时入列：嵌套的子步排在父步之前，按 at 排才是时间序
        self.assertEqual([s["name"] for s in rec["steps"]], ["add.page_ocr", "draft.trim", "add.draft"])
        self.assertEqual([s["name"] for s in sorted(rec["steps"], key=lambda s: s["at"])],
                         ["add.page_ocr", "add.draft", "draft.trim"])
        self.assertLessEqual(rec["steps"][1]["secs"], rec["steps"][2]["secs"])
        self.assertTrue(rec["steps"][0]["hit"])
        self.assertEqual(rec["counts"], {"chars": 3})
        self.assertEqual(rec["events"][0]["msg"], "草稿+manifest 写盘完成")

    def test_failure_is_recorded_and_raised(self):
        rt.start_run("prefetch", 1052)
        with self.assertRaises(ValueError):
            with rt.stage("fetch"):
                raise ValueError("退出码 1")
        rec = rt.finish_run(ok=False, error="ValueError: 退出码 1", file=self.file)
        self.assertFalse(rec["ok"])
        self.assertEqual((rec["steps"][0]["secs"], rec["steps"][0]["error"]), (0, "ValueError"))
        self.assertIn("退出码 1", rec["error"])
        # 收尾只写一次：异常路径之后 finally 再调不重复落盘
        self.assertIsNone(rt.finish_run(ok=False))
        self.assertEqual(len(self.read()), 1)

    def test_long_detail_is_clipped(self):
        rt.start_run("add", 1)
        rt.mark("长" * 500)
        rec = rt.finish_run(file=self.file)
        self.assertLess(len(rec["events"][0]["msg"]), 200)
        self.assertTrue(rec["events"][0]["msg"].endswith("…"))

    def test_write_failure_does_not_break_flow(self):
        (Path(self.tmp.name) / "blocker").write_text("")  # 父目录位置是个文件：建目录失败
        rt.start_run("add", 1)
        rec = rt.finish_run(file=Path(self.tmp.name) / "blocker" / "x.jsonl")
        self.assertTrue(rec["ok"])

    def test_summary_and_table(self):
        records = [
            {"kind": "add", "page": 1, "total": 2.0, "ok": True,
             "steps": [{"name": "a", "secs": 1.5, "skipped": False}, {"name": "b", "secs": 0.5}]},
            {"kind": "add", "page": 2, "total": 1.0, "ok": False, "error": "x",
             "steps": [{"name": "a", "secs": 0.5, "skipped": True}]},
            {"kind": "prefetch", "page": 2, "total": 9.0, "ok": True,
             "steps": [{"name": "fetch", "secs": 9.0, "detail": "阅读页+原图已就绪"}]},
            {"kind": "http", "action": "add", "page": 2, "total": 2.3, "ok": True},
            {"kind": "http", "action": "scan-grid", "page": 2, "total": 1.3, "ok": True},
            {"kind": "http", "action": "scan-grid", "page": 3, "total": 0.3, "ok": True},
            {"kind": "browser", "page": 2, "total": 3.0, "ok": True, "steps": [{"name": "index", "secs": 0.7}]},
            {"kind": "other"},
        ]
        summary = rt.summarize(records)
        self.assertEqual(sorted(summary), ["add", "browser", "http", "prefetch"])
        add = summary["add"]
        self.assertEqual((add["runs"], add["failed"], add["total_mean"], add["total_max"]), (2, 1, 1.5, 2.0))
        self.assertEqual(add["steps"][0]["name"], "a")
        self.assertEqual((add["steps"][0]["n"], add["steps"][0]["runs"], add["steps"][0]["mean"]), (2, 2, 1.0))
        self.assertEqual(add["steps"][0]["notes"], {"skipped": ["False", "True"]})
        self.assertEqual((add["steps"][1]["runs"], add["steps"][1]["mean"]), (1, 0.5))
        http = {s["name"]: s for s in summary["http"]["steps"]}  # 往返记录按动作分组
        self.assertEqual((http["add"]["n"], http["add"]["mean"]), (1, 2.3))
        self.assertEqual((http["scan-grid"]["n"], http["scan-grid"]["max"]), (2, 1.3))
        self.assertEqual(http["scan-grid"]["notes"], {})
        table = rt.format_summary(summary)
        self.assertIn("== add：2 次（失败 1），页 1–2", table)
        self.assertIn("== http：3 次（失败 0）；", table)
        self.assertEqual((http["scan-grid"]["runs"], summary["add"]["steps"][0]["runs"]), (2, 2))
        self.assertIn("skipped=False/True", table)
        self.assertEqual(rt.summarize(summary and records), summary)  # 汇总只依赖记录本身
        with mock.patch.object(rt, "TIMING_FILE", self.file):
            self.file.write_text("\n".join(json.dumps(r) for r in records) + "\n坏行\n", encoding="utf-8")
            self.assertEqual(len(rt.read_records()), 8)


if __name__ == "__main__":
    unittest.main()
