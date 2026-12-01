"""整页识别的页锁、逐片结果复用与多页后台预取（2026-12-01 加页提速）。临时目录与替身，不跑模型。"""
import json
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


class BackgroundPrefetchTest(TempCache):
    def test_background_run_skips_pages_already_added_and_walks_the_rest(self):
        steps = [{"step": "ocr", "ok": True, "detail": "正文"}]
        with mock.patch.object(kpt, "_prefetch_pipeline", return_value=steps) as pipeline, \
             mock.patch.object(kpt, "load_manifest", return_value={"pages": [{"page": 1071}]}), \
             mock.patch.object(kpt.os, "nice") as nice:
            result = kpt.cmd_prefetch_run(1071, 1073, background=True)
        self.assertEqual([c.args[0] for c in pipeline.call_args_list], [1072, 1073])
        self.assertEqual(result["pages"][0], {"page": 1071, "skipped": "已在数据集中"})
        self.assertEqual(result["steps"], steps)
        nice.assert_called_once_with(10)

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
