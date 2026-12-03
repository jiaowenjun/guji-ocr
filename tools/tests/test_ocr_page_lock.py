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

    def test_a_page_without_small_text_is_the_same_verdict(self):
        """空白页、衬纸、封面、部封面：字格检测不再抛 Reject 而是归类（original_grid.no_small_text）。
        对整页识别仍是定论——没有小字可识别：不裁片、不载模型，也不记成「识别出了空正文」。"""
        from PIL import Image
        import original_grid
        found = original_grid.no_small_text(Image.new("L", (64, 96)), "no frame: blank")
        with mock.patch.object(original, "page_grid", return_value=found) as grid, \
             mock.patch.object(original_crops, "recognition_inputs", side_effect=AssertionError("裁片了")) as crops:
            first = original.recognize_page(1070)
        grid.assert_called_once()
        crops.assert_not_called()
        self.assertEqual((first["ok"], first["failed"]), (False, "reject"))
        self.assertEqual(first["error"], "no small text: no frame: blank")
        self.assertIsNone(original.read_cached(1070))
        with mock.patch.object(original, "_recognize", side_effect=AssertionError("又测了一遍")):
            again = original.recognize_page(1070)
        self.assertEqual((again["ok"], again["error"]), (False, "no small text: no frame: blank"))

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


class InteractiveLockTest(TempCache):
    """加页／预取的识别持交互锁的共享端；批量重建见到它就让路。"""

    def test_recognizing_for_the_user_holds_the_shared_lock_only_while_computing(self):
        seen = []

        def compute(page, *_):
            seen.append(original.interactive_busy())
            return {"ok": True, "page": page}

        self.assertFalse(original.interactive_busy())
        with mock.patch.object(original, "read_cached", return_value=None), \
             mock.patch.object(original, "read_failure", return_value=None), \
             mock.patch.object(original, "_recognize", side_effect=compute):
            self.assertTrue(original.recognize_page(1070, interactive=True)["ok"])
            original.recognize_page(1070)  # 批量任务：不持锁
        self.assertEqual(seen, [True, False])
        self.assertFalse(original.interactive_busy())
        self.assertTrue(original.wait_for_interactive())

    def test_batch_job_waits_while_the_user_is_being_served(self):
        with original.shared(original.interactive_lock_path()):
            self.assertTrue(original.interactive_busy())
            self.assertFalse(original.wait_for_interactive(max_wait=0.05))
        self.assertTrue(original.wait_for_interactive())

    def test_rebuild_worker_yields_before_each_page(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
        import rebuild_original_cache

        with mock.patch.object(original, "wait_for_interactive", return_value=True) as wait, \
             mock.patch.object(original, "page_grid", return_value={"bands": []}) as grid:
            self.assertTrue(rebuild_original_cache.worker(5, grid_only=True)["ok"])
        wait.assert_called_once_with()
        grid.assert_called_once_with(5)


class InProcessOcrTest(TempCache):
    """后台预取进程跑在 scan-grid 环境里：识别在进程内做，模型常驻，不再每页起子进程。"""

    def test_subprocess_when_this_interpreter_cannot_recognize(self):
        with mock.patch.object(kpt, "_OCR_INPROCESS", False), \
             mock.patch.object(original, "recognize_page") as direct, \
             mock.patch.object(kpt, "_original_call", return_value={"ok": True, "markdown": "正文"}) as sub, \
             mock.patch.object(kpt, "_ocr_cache_read", return_value=None):
            self.assertEqual(kpt.page_ocr(1070), "正文")
        sub.assert_called_once_with("ocr", 1070, force=False, wait=True)
        direct.assert_not_called()

    def test_in_process_only_when_the_prefetch_process_asked_for_it(self):
        """测试也跑在 scan-grid 环境里：光认得出 onnxruntime 不算，要起进程时明确要求。"""
        self.addCleanup(setattr, kpt, "_OCR_INPROCESS", None)
        with mock.patch.dict(kpt.os.environ, {"GUJI_OCR_INPROCESS": ""}), mock.patch.object(kpt, "_OCR_INPROCESS", None):
            self.assertFalse(kpt._ocr_inprocess())
        with mock.patch.dict(kpt.os.environ, {"GUJI_OCR_INPROCESS": "1"}), mock.patch.object(kpt, "_OCR_INPROCESS", None):
            self.assertTrue(kpt._ocr_inprocess())
        with mock.patch.object(kpt, "_OCR_INPROCESS", True), \
             mock.patch.object(original, "recognize_page", return_value={"ok": True, "markdown": "正文"}) as direct, \
             mock.patch.object(kpt, "_original_call", side_effect=AssertionError("又起了子进程")), \
             mock.patch.object(kpt, "_ocr_cache_read", return_value=None):
            self.assertEqual(kpt.page_ocr(1070, wait=False), "正文")
        direct.assert_called_once_with(1070, force=False, wait=False, interactive=True)

    def test_an_exception_in_process_reports_like_a_failed_subprocess(self):
        with mock.patch.object(kpt, "_OCR_INPROCESS", True), \
             mock.patch.object(original, "recognize_page", side_effect=RuntimeError("模型没载入")), \
             mock.patch.object(kpt, "_ocr_cache_read", return_value=None):
            self.assertIsNone(kpt.page_ocr(1070))


class BackgroundPrefetchTest(TempCache):
    def setUp(self):
        super().setUp()
        patches = [mock.patch.object(kpt, "PREFETCH_LINGER", 0.0), mock.patch.object(kpt, "PREFETCH_POLL", 0.01),
                   mock.patch.object(kpt, "PREFETCH_SLOT_WAIT", 0.05), mock.patch.object(kpt.os, "nice")]
        self.nice = patches[-1].start()
        for p in patches[:-1]:
            p.start()
        for p in patches:
            self.addCleanup(p.stop)

    def serve(self, first, until, pipeline, *, ready=lambda p: False, manifest_pages=()):
        with mock.patch.object(kpt, "_prefetch_pipeline", pipeline) as run, \
             mock.patch.object(kpt, "load_manifest", return_value={"pages": [{"page": p} for p in manifest_pages]}), \
             mock.patch.object(kpt, "_prefetch_ready", side_effect=ready):
            result = kpt.cmd_prefetch_run(first, until, background=True, record=True)
        return result, run

    def test_background_run_skips_pages_already_added_and_walks_the_rest(self):
        steps = [{"step": "ocr", "ok": True, "detail": "正文"}]
        result, pipeline = self.serve(1071, 1073, mock.Mock(return_value=steps), manifest_pages=[1071])
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1072, 1073])
        self.assertEqual([p["page"] for p in result["pages"]], [1072, 1073])
        self.assertEqual(result["steps"], steps)
        self.nice.assert_not_called()  # 加页撞上预取时是空等页锁：默认不压低预取的优先级

    def test_background_run_skips_pages_whose_ocr_is_settled(self):
        """识别已有定论的页（有效正文，或记下的无结果）不再过一遍预取链路：以前每页复查约 0.3 秒。"""
        _, pipeline = self.serve(1071, 1074, mock.Mock(return_value=[]), ready=lambda p: p in (1071, 1074))
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1072, 1073])

    def test_a_later_request_extends_the_running_prefetch(self):
        """加页把新范围记进 prefetch-target.json：在跑的预取做完手里这一页就接着做，不必等下一个进程。"""
        done = []

        def pipeline(p):
            done.append(p)
            if p == 1072:  # 做到这一页时用户加到了 1074，请求预取 1075–1077
                kpt._atomic_json(original.prefetch_target_path(), {"first": 1075, "last": 1077, "at": time.time()})
            return []

        result, _ = self.serve(1071, 1073, pipeline)
        self.assertEqual(done, [1071, 1072, 1073, 1074, 1075, 1076, 1077])
        self.assertEqual(result["until"], 1077)

    def test_a_request_during_the_last_page_still_extends_the_run(self):
        """做完最后一页、正要放手时才续上的范围也要接住：每轮循环都重读目标。"""
        done = []

        def pipeline(p):
            done.append(p)
            if p == 1073:
                kpt._atomic_json(original.prefetch_target_path(), {"first": 1076, "last": 1077, "at": time.time()})
            return []

        result, _ = self.serve(1071, 1073, pipeline)
        self.assertEqual(done, [1071, 1072, 1073, 1074, 1075, 1076, 1077])
        self.assertEqual(result["until"], 1077)

    def test_a_stale_target_of_another_run_does_not_extend_this_one(self):
        """目标文件里留着别的预取（更早写下、从 2001 起）的范围：这一个从 1001 起，不能被它带着做到 2003。"""
        kpt._atomic_json(original.prefetch_target_path(), {"first": 2001, "last": 2003, "at": 1.0})
        result, pipeline = self.serve(1001, 1003, mock.Mock(return_value=[]))
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1001, 1002, 1003])
        self.assertEqual(result["until"], 1003)

    def test_a_page_claimed_by_another_prefetch_is_left_to_it(self):
        with original.exclusive(original.prefetch_claim_path(1072)):
            result, pipeline = self.serve(1071, 1073, mock.Mock(return_value=[]))
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1071, 1073])

    def test_a_process_without_a_free_slot_quietly_steps_aside(self):
        with original.exclusive(original.prefetch_slot_path(0)), original.exclusive(original.prefetch_slot_path(1)):
            self.assertEqual(kpt._prefetch_workers_running(), 2)
            result, pipeline = self.serve(1071, 1073, mock.Mock(return_value=[]))
        pipeline.assert_not_called()
        self.assertEqual(result["skipped"], "预取进程已满")

    def test_two_prefetch_processes_split_the_pages(self):
        done = []

        done_pages = set()

        def pipeline(p):
            done.append((threading.get_ident(), p))
            done_pages.add(p)
            time.sleep(0.15)
            return []

        results = []
        with mock.patch.object(kpt, "_prefetch_pipeline", side_effect=pipeline), \
             mock.patch.object(kpt, "load_manifest", return_value={"pages": []}), \
             mock.patch.object(kpt, "_prefetch_ready", side_effect=lambda p: p in done_pages):
            threads = [threading.Thread(target=lambda: results.append(
                kpt.cmd_prefetch_run(1071, 1076, background=True, record=True))) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(10)
        by_worker = {}
        for ident, p in done:
            by_worker.setdefault(ident, []).append(p)
        self.assertEqual(len(by_worker), 2, by_worker)
        self.assertEqual(sorted(p for ps in by_worker.values() for p in ps), list(range(1071, 1077)))
        self.assertEqual(sorted(r["worker"] for r in results), [0, 1])

    def test_a_page_that_failed_is_not_retried_until_the_algorithm_changes(self):
        """同一套签名下失败过的页不再重试（代码改到一半时不反复撞同一堵墙）；签名一变清零重来。"""
        algorithms = ["a", "a", "b"] + ["b"] * 80
        with mock.patch.object(kpt, "PREFETCH_LINGER", 0.15), \
             mock.patch.object(original, "signature", side_effect=algorithms):
            _, pipeline = self.serve(1071, 1071, mock.Mock(return_value=[{"step": "ocr", "ok": False}]))
        self.assertEqual(pipeline.call_count, 2)

    def test_a_loitering_process_reworks_the_range_when_the_algorithm_changes(self):
        """守着不退出的预取进程：识别代码一变，范围里的页又要重做——签名变更后的重热不必等下一次加页。"""
        done, calls, state = [], [], {"algorithm": "a"}

        def signature():
            calls.append(1)
            state["algorithm"] = "b" if calls and len(calls) > 2 else "a"
            return state["algorithm"]

        def pipeline(p):
            done.append((state["algorithm"], p))
            return []

        with mock.patch.object(kpt, "PREFETCH_LINGER", 0.15), \
             mock.patch.object(original, "signature", side_effect=signature):
            _ = self.serve(1071, 1071, pipeline, ready=lambda p: (state["algorithm"], p) in done)
        self.assertEqual(done, [("a", 1071), ("b", 1071)])

    def test_add_hands_a_forward_range_to_the_running_prefetch_without_spawning(self):
        now = time.time()
        kpt._atomic_json(original.prefetch_target_path(), {"first": 1070, "last": 1079, "at": now})  # 在跑的那个自己的范围
        with original.exclusive(original.prefetch_slot_path(0)), \
             mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts") as log:
            kpt.prefetch_next_page(1070)
            popen.assert_not_called()
        self.assertIn("范围已续给它", log.call_args.args[0])
        self.assertEqual(kpt._prefetch_target()["last"], 1070 + kpt.PREFETCH_DEPTH)
        self.assertGreaterEqual(kpt._prefetch_target()["at"], now)

    def test_add_going_back_starts_another_run_that_waits_for_a_slot(self):
        kpt._atomic_json(original.prefetch_target_path(), {"first": 2000, "last": 2009, "at": time.time()})
        with original.exclusive(original.prefetch_slot_path(0)), \
             mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"):
            kpt.prefetch_next_page(1499)
        popen.assert_called_once()  # 在跑的那个从 2000 起，接不上 1500 往后：另起一个等名额
        self.assertEqual(kpt._prefetch_target()["last"], 1499 + kpt.PREFETCH_DEPTH)

    def test_add_starts_one_process_per_free_slot_with_the_recognizing_interpreter(self):
        with mock.patch.object(kpt.subprocess, "Popen") as popen, mock.patch.object(kpt, "_log_ts"), \
             mock.patch.object(kpt, "_prefetch_python", return_value="/venv/bin/python"):
            kpt.prefetch_next_page(1070)
        self.assertEqual(popen.call_count, kpt.PREFETCH_WORKERS)
        args = popen.call_args.args[0]
        self.assertEqual(args[0], "/venv/bin/python")
        self.assertEqual(args[args.index("--page") + 1], "1071")
        self.assertEqual(args[args.index("--until") + 1], str(1070 + kpt.PREFETCH_DEPTH))
        self.assertIn("--background", args)
        self.assertTrue(all(call.args[0] == args for call in popen.call_args_list))
        with mock.patch.object(kpt.subprocess, "Popen") as popen:
            kpt.prefetch_next_page(7738)
        popen.assert_not_called()

    def test_prefetch_python_falls_back_to_the_current_interpreter(self):
        with mock.patch.dict(kpt.os.environ, {"GUJI_SCAN_PYTHON": "/nonexistent/python"}):
            self.assertEqual(kpt._prefetch_python(), sys.executable)

    def test_defaults(self):
        self.assertEqual(kpt.PREFETCH_DEPTH, int(os.environ.get("GUJI_PREFETCH_DEPTH", "10")))
        self.assertEqual(kpt.PREFETCH_WORKERS, int(os.environ.get("GUJI_PREFETCH_WORKERS", "2")))
        self.assertEqual(kpt.PREFETCH_NICE, 0)


if __name__ == "__main__":
    unittest.main()
