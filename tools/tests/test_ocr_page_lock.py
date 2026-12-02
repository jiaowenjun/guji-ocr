"""整页识别的页锁、逐片结果复用与多页后台预取（2026-12-01 加页提速），以及无结果定论入缓存、
预取范围续接与跳过已定论的页（2026-12-02 加页提速）。临时目录与替身，不跑模型。"""
import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import kangxi_page_tool as kpt
import original_crops
import original_ocr as original
from original_frame import Reject

SOURCE = {"requested": "original", "kind": "original", "fallback_reason": None}


class TempCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        model = self.root / "model.onnx"
        model.write_bytes(b"model")
        for p in [mock.patch.object(original.paths, "OCR_CACHE_DIR", self.root / "cache"),
                  mock.patch.object(original, "MODEL", model)]:
            p.start()
            self.addCleanup(p.stop)


class PageLockTest(TempCache):
    def test_busy_page_is_reported_without_waiting(self):
        with original.exclusive(original.page_lock_path(1070)):
            self.assertTrue(original.page_busy(1070))
            with mock.patch.object(original, "read_cached", return_value=None), \
                 mock.patch.object(original, "_recognize", side_effect=AssertionError("算了第二遍")):
                result = original.recognize_page(1070, wait=False)
        self.assertEqual((result["ok"], result["busy"]), (False, True))
        self.assertFalse(original.page_busy(1070))

    def test_waiting_caller_takes_the_result_of_the_one_that_was_running(self):
        """加页撞上预取：等它算完，读它写下的缓存，不再起第二遍识别。"""
        done = {"ok": True, "page": 1070, "markdown": "正文"}
        reads = iter([None, done])  # 拿锁前未命中；等到锁时预取已经写好
        locked = threading.Event()

        def prefetch():
            with original.exclusive(original.page_lock_path(1070)):
                locked.set()
                time.sleep(0.3)

        worker = threading.Thread(target=prefetch)
        worker.start()
        locked.wait()
        with mock.patch.object(original, "read_cached", side_effect=lambda *a: next(reads)), \
             mock.patch.object(original, "_recognize", side_effect=AssertionError("算了第二遍")):
            result = original.recognize_page(1070)
        worker.join()
        self.assertEqual(result["markdown"], "正文")
        self.assertGreaterEqual(result["timing"]["lock_wait"], 0.2)


class ReuseReadsTest(TempCache):
    """签名变了（版框、字格代码改动）但切片像素没变：逐片结果直接复用，不建模型、不推理。"""

    def run_page(self, crops, *, old=None):
        if old is not None:
            kpt._atomic_json(original.cache_path(1070), old)
        image = self.root / "1070.jpg"
        image.write_bytes(b"image")
        recognizer = mock.Mock(return_value=lambda cs: [("新", 0.5)] * len(cs))
        with mock.patch.object(original, "read_cached", return_value=None), \
             mock.patch.object(original, "image_for", return_value=(image, SOURCE)), \
             mock.patch.object(original, "signature", return_value="new-algorithm"), \
             mock.patch.object(original, "page_grid", return_value={"bands": []}), \
             mock.patch.object(original, "columns", return_value={"majors": []}), \
             mock.patch.object(original, "recognizer", recognizer), \
             mock.patch.object(original_crops, "recognition_inputs",
                               return_value=(None, [], crops, [0, 0, 1], [])):
            result = original.recognize_page(1070)
        return result, recognizer

    def crops(self, value=0):
        return [np.full((48, 60, 3), value + i, np.uint8) for i in range(3)]

    def test_same_crops_reuse_the_stored_reads(self):
        first, model = self.run_page(self.crops())
        model.assert_called_once()
        self.assertFalse(first["timing"]["reused"])
        stored = json.loads(original.cache_path(1070).read_text(encoding="utf-8"))
        self.assertEqual(stored["reads"], [["新", 0.5]] * 3)
        self.assertNotIn("timing", stored)  # 计时只随返回值，不进缓存
        stored["reads"] = [["天", 0.9], ["地", 0.9], ["玄", 0.9]]
        second, model = self.run_page(self.crops(), old=stored)
        model.assert_not_called()
        self.assertTrue(second["timing"]["reused"])
        self.assertEqual(second["markdown"], "天地\n\n玄")
        self.assertEqual(second["algorithm"], "new-algorithm")

    def test_changed_crops_are_recognized_again(self):
        first, _ = self.run_page(self.crops())
        second, model = self.run_page(self.crops(value=1), old=json.loads(
            original.cache_path(1070).read_text(encoding="utf-8")))
        model.assert_called_once()
        self.assertNotEqual(first["inputs"], second["inputs"])

    def test_changed_model_is_recognized_again(self):
        first, _ = self.run_page(self.crops())
        original.MODEL.write_bytes(b"other model")
        _, model = self.run_page(self.crops(), old=json.loads(
            original.cache_path(1070).read_text(encoding="utf-8")))
        model.assert_called_once()


class SignatureScopeTest(unittest.TestCase):
    def test_signature_covers_the_result_shaping_code_and_revision(self):
        base = original._shaping_source()
        self.assertIn("def columns", base)
        self.assertIn("def assemble_markdown", base)
        self.assertIn("def recognizer", base)
        self.assertNotIn("def recognize_page", base)  # 缓存读写、锁、计时改动不让全库作废
        original._shaping_source.cache_clear()
        try:
            with mock.patch.object(original, "CACHE_REVISION", "next"):
                self.assertNotEqual(original._shaping_source(), base)
        finally:
            original._shaping_source.cache_clear()


class CachedVerdictTest(TempCache):
    """版框／字格检测的 Reject 是定论：记进缓存，同一张图、同一套算法不再重测（空页、封面）。"""

    def setUp(self):
        super().setUp()
        self.image = self.root / "1070.jpg"
        self.image.write_bytes(b"image")
        for p in [mock.patch.object(original, "image_for", return_value=(self.image, SOURCE)),
                  mock.patch.object(original, "signature", return_value="algorithm")]:
            p.start()
            self.addCleanup(p.stop)

    def verdict(self):
        with mock.patch.object(original, "page_grid",
                               side_effect=Reject("no narrow horizontal frame strokes")) as grid:
            result = original.recognize_page(1070)
        return result, grid

    def test_reject_is_stored_and_served_without_measuring_again(self):
        first, _ = self.verdict()
        self.assertEqual((first["ok"], first["failed"]), (False, "reject"))
        self.assertEqual(first["error"], "no narrow horizontal frame strokes")
        self.assertIn("grid", first["timing"])
        with mock.patch.object(original, "_recognize", side_effect=AssertionError("又测了一遍")):
            again = original.recognize_page(1070)
        self.assertEqual((again["ok"], again["error"]), (False, "no narrow horizontal frame strokes"))
        self.assertIsNone(original.read_cached(1070))  # 定论不是正文：读侧的缓存命中只认有效正文

    def test_verdict_dies_with_the_algorithm_or_the_scan(self):
        self.verdict()
        self.assertIsNotNone(original.read_failure(1070))
        with mock.patch.object(original, "signature", return_value="next-algorithm"):
            self.assertIsNone(original.read_failure(1070))
        self.image.write_bytes(b"another scan")
        self.assertIsNone(original.read_failure(1070))
        with mock.patch.object(original, "_recognize", return_value={"ok": True}) as run:
            original.recognize_page(1070)
        run.assert_called_once()

    def test_forced_run_measures_again(self):
        self.verdict()
        with mock.patch.object(original, "_recognize", return_value={"ok": True}) as run:
            self.assertTrue(original.recognize_page(1070, force=True)["ok"])
        run.assert_called_once()

    def test_only_the_detector_verdict_is_stored(self):
        """磁盘、模型、别的 ValueError 都可能是暂时的：不入库，下次照常重测。"""
        for error in (OSError("外置盘没挂上"), ValueError("版框四角无效"), RuntimeError("模型没载入")):
            with self.subTest(error=type(error).__name__), \
                 mock.patch.object(original, "page_grid", side_effect=error):
                with self.assertRaises(type(error)):
                    original.recognize_page(1070)
            self.assertFalse(original.cache_path(1070).exists())
            self.assertIsNone(original.read_failure(1070))

    def test_a_later_success_replaces_the_verdict(self):
        self.verdict()
        stat = self.image.stat()
        kpt._atomic_json(original.cache_path(1070), {
            "ok": True, "page": 1070, "markdown": "正文", "source": SOURCE, "algorithm": "algorithm",
            "image_stat": [stat.st_size, stat.st_mtime_ns], "model": original.MODEL_ID})
        self.assertIsNone(original.read_failure(1070))
        self.assertEqual(original.read_cached(1070)["markdown"], "正文")

    def test_grid_and_columns_actions_answer_from_the_verdict(self):
        self.verdict()
        for action in ("grid", "columns"):
            with self.subTest(action), \
                 mock.patch.object(sys, "argv", ["original_ocr.py", action, "--page", "1070"]), \
                 mock.patch.object(original, "page_grid", side_effect=AssertionError("又测了一遍")), \
                 contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(original.main(), 0)
            self.assertEqual(json.loads(out.getvalue())["failed"], "reject")


class BackgroundPrefetchTest(TempCache):
    def run_background(self, first, until, pipeline, *, ready=None, manifest_pages=()):
        with mock.patch.object(kpt, "_prefetch_pipeline", pipeline) as run, \
             mock.patch.object(kpt, "load_manifest",
                               return_value={"pages": [{"page": p} for p in manifest_pages]}), \
             mock.patch.object(kpt, "_prefetch_ready", side_effect=ready, return_value=False) as is_ready, \
             mock.patch.object(kpt.os, "nice") as nice:
            result = kpt.cmd_prefetch_run(first, until, background=True)
        return result, run, is_ready, nice

    def test_background_run_skips_pages_already_added_and_walks_the_rest(self):
        steps = [{"step": "ocr", "ok": True, "detail": "正文"}]
        result, pipeline, _, nice = self.run_background(1071, 1073, mock.Mock(return_value=steps),
                                                        manifest_pages=[1071])
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1072, 1073])
        self.assertEqual(result["pages"][0], {"page": 1071, "skipped": "已在数据集中"})
        self.assertEqual(result["steps"], steps)
        if kpt.PREFETCH_NICE:
            nice.assert_called_once_with(kpt.PREFETCH_NICE)
        else:  # 加页撞上预取时是空等页锁：默认不再压低预取的优先级
            nice.assert_not_called()

    def test_background_run_skips_pages_whose_ocr_is_settled(self):
        """识别已有定论的页（有效正文，或记下的无结果）不再过一遍预取链路：以前每页复查约 0.3 秒。"""
        result, pipeline, _, _ = self.run_background(1071, 1074, mock.Mock(return_value=[]),
                                                     ready=[True, False, False, True])
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1072, 1073])
        self.assertEqual([p["skipped"] for p in result["pages"] if "skipped" in p], ["识别结果已有定论"] * 2)

    def test_a_later_request_extends_the_running_prefetch(self):
        """加页把新范围记进 prefetch-target.json：在跑的预取做完手里一页就接着做，不必等下一个进程。"""
        done = []

        def pipeline(p):
            done.append(p)
            if p == 1072:  # 做到这一页时用户加到了 1074，请求预取 1075–1077
                kpt._atomic_json(original.prefetch_target_path(), {"owner": 1071, "first": 1075, "last": 1077})
            return []

        result, _, _, _ = self.run_background(1071, 1073, pipeline)
        self.assertEqual(done, [1071, 1072, 1073, 1074, 1075, 1076, 1077])
        self.assertEqual(result["until"], 1077)

    def test_a_request_during_the_last_page_still_extends_the_run(self):
        """做完最后一页、正要放手时才续上的范围也要接住：检查放在循环顶上，而不是只在循环体里。"""
        done = []

        def pipeline(p):
            done.append(p)
            if p == 1073:  # 正在做这一批的最后一页时，用户加到了 1075
                kpt._atomic_json(original.prefetch_target_path(), {"owner": 1071, "first": 1076, "last": 1077})
            return []

        result, _, _, _ = self.run_background(1071, 1073, pipeline)
        self.assertEqual(done, [1071, 1072, 1073, 1074, 1075, 1076, 1077])
        self.assertEqual(result["until"], 1077)

    def test_a_stale_target_of_another_run_does_not_extend_this_one(self):
        """目标文件里留着别的预取（从 2000 起）的范围：这一个从 1001 起，不能被它带着做到 2003。"""
        kpt._atomic_json(original.prefetch_target_path(), {"owner": 2000, "first": 2001, "last": 2003})
        result, pipeline, _, _ = self.run_background(1001, 1003, mock.Mock(return_value=[]))
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1001, 1002, 1003])
        self.assertEqual(result["until"], 1003)

    def test_add_hands_a_forward_range_to_the_running_prefetch_without_spawning(self):
        # 在跑的预取由加 1069 的那次起：目标记着它从 1070 起
        kpt._atomic_json(original.prefetch_target_path(), {"owner": 1070, "first": 1070, "last": 1079})
        with original.exclusive(original.lock_path("prefetch")), \
             mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts") as log:
            kpt.prefetch_next_page(1070)
            popen.assert_not_called()
        self.assertIn("范围已续给它", log.call_args.args[0])
        self.assertEqual(kpt._prefetch_target(), {"owner": 1070, "first": 1071, "last": 1070 + kpt.PREFETCH_DEPTH})
        with mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"):
            kpt.prefetch_next_page(1070)  # 没有预取在跑：照旧起进程
        popen.assert_called_once()

    def test_add_going_back_starts_another_run_instead_of_handing_over(self):
        kpt._atomic_json(original.prefetch_target_path(), {"owner": 2000, "first": 2000, "last": 2009})
        with original.exclusive(original.lock_path("prefetch")), \
             mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"):
            kpt.prefetch_next_page(1499)
        popen.assert_called_once()  # 在跑的那个从 2000 起，接不上 1500 往后：另起一个排队
        self.assertEqual(kpt._prefetch_target(), {"owner": 1500, "first": 1500, "last": 1499 + kpt.PREFETCH_DEPTH})

    def test_a_target_left_by_an_earlier_run_makes_the_next_add_spawn_normally(self):
        """上一次预取早收工了、目标文件还留着：没有进程在跑，加页照旧起新进程，范围记成新请求。"""
        kpt._atomic_json(original.prefetch_target_path(), {"owner": 1070, "first": 1070, "last": 1079})
        with mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"):
            kpt.prefetch_next_page(1071)
        popen.assert_called_once()
        target = kpt._prefetch_target()
        self.assertEqual((target["owner"], target["first"], target["last"]), (1072, 1072, 1071 + kpt.PREFETCH_DEPTH))

    def test_default_depth_is_ten_pages(self):
        self.assertEqual(kpt.PREFETCH_DEPTH, int(os.environ.get("GUJI_PREFETCH_DEPTH", "10")))

    def test_add_hands_the_next_pages_to_one_background_process(self):
        with mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"):
            kpt.prefetch_next_page(7736)
        args = popen.call_args.args[0]
        self.assertEqual(args[args.index("--page") + 1], "7737")
        self.assertEqual(args[args.index("--until") + 1], "7738")  # 不越过全书末页
        self.assertIn("--background", args)
        with mock.patch.object(kpt.subprocess, "Popen") as popen:
            kpt.prefetch_next_page(7738)
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
