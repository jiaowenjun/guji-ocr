"""OCR 重试优化（2026-11-27）：查询先查后等、按图记账、worker 按记账退避。临时目录与替身，不碰识别服务。"""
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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "eval"))
import kangxi_ocr_worker  # noqa: E402
import kangxi_column_ocr_worker  # noqa: E402
import kangxi_page_tool as kpt  # noqa: E402
import kangxi_store  # noqa: E402

TEXT = "天地玄黃宇宙洪荒日月盈昃辰宿列張寒來暑往秋收冬藏"  # 过 20 字下限


def reply(payload: dict) -> mock.MagicMock:
    """urlopen 的返回值：with … as r: r.read()。"""
    r = mock.MagicMock()
    r.__enter__.return_value = r
    r.read.return_value = json.dumps(payload).encode()
    return r


class PollBeforeWaitingTest(unittest.TestCase):
    """服务按图像内容去重：见过的图（连失败结果）当场给已存的结果，第一次查询不该先睡 3 秒。"""

    def submit(self, views):
        # ocr_submit_markdown 里是就地 import 的 urllib：补全局的那一个
        with mock.patch("urllib.request.urlopen", side_effect=views) as get, \
             mock.patch.object(kpt, "ocr_service_up", return_value=True), \
             mock.patch.object(kpt.time, "sleep") as sleep:
            md = kpt.ocr_submit_markdown(b"jpeg", "1070.jpg")
        return md, get, sleep

    def test_seen_image_is_answered_on_the_first_poll(self):
        md, get, sleep = self.submit([reply({"image_id": "img_x"}), reply({"result": {"markdown": "正文"}})])
        self.assertEqual(md, "正文")
        self.assertEqual(get.call_count, 2)
        sleep.assert_not_called()

    def test_a_stored_failure_comes_back_at_once_too(self):
        md, get, sleep = self.submit([reply({"image_id": "img_x"}),
                                      reply({"result": None, "error": {"message": "provider rejected"}})])
        self.assertIsNone(md)
        self.assertEqual(get.call_count, 2)
        sleep.assert_not_called()

    def test_new_image_is_polled_at_once_then_every_three_seconds(self):
        views = [reply({"image_id": "img_n"}), reply({"result": None, "error": None}),
                 reply({"result": None, "error": None}), reply({"result": {"markdown": "好了"}})]
        md, get, sleep = self.submit(views)
        self.assertEqual(md, "好了")
        self.assertEqual(get.call_count, 4)
        self.assertEqual(sleep.call_args_list, [mock.call(3), mock.call(3)])


class BackoffLedgerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = mock.patch.object(kpt.paths, "OCR_CACHE_DIR", self.root / "cache")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_failure_lengthens_the_wait_up_to_a_day(self):
        now = 1_000_000.0
        expected = iter(kpt.OCR_RETRY_BACKOFF)
        for fails in range(1, len(kpt.OCR_RETRY_BACKOFF) + 4):
            with mock.patch.object(kpt.time, "time", return_value=now):
                self.assertEqual(kpt.ocr_attempt_failed(7, "sha", "page"), fails)
            delay = kpt.ocr_retry_delay(7, "sha", "page", now=now)
            self.assertAlmostEqual(delay, min(next(expected, kpt.OCR_RETRY_BACKOFF[-1]), kpt.OCR_RETRY_BACKOFF[-1]), delta=0.01)
            self.assertEqual(kpt.ocr_retry_delay(7, "sha", "page", now=now + delay + 1), 0.0)  # 到点就该再试
            now += kpt.OCR_RETRY_BACKOFF[-1] * 2

    def test_page_without_failures_or_with_another_scan_is_due_at_once(self):
        self.assertEqual(kpt.ocr_retry_delay(7, "sha", "page"), 0.0)
        kpt.ocr_attempt_failed(7, "sha", "page")
        self.assertGreater(kpt.ocr_retry_delay(7, "sha", "page"), 0.0)
        self.assertEqual(kpt.ocr_retry_delay(7, "sha", "column"), 0.0)  # 整页与列级各记各的
        self.assertEqual(kpt.ocr_retry_delay(7, "换了一张图", "page"), 0.0)  # 图换了，旧账不算
        self.assertEqual(kpt.ocr_retry_delay(8, "sha", "page"), 0.0)

    def test_success_clears_the_ledger_and_a_damaged_entry_reads_as_due(self):
        kpt.ocr_attempt_failed(7, "sha", "page")
        kpt.ocr_attempt_succeeded(7, "page")
        self.assertEqual(kpt.ocr_retry_delay(7, "sha", "page"), 0.0)
        kpt.ocr_attempt_failed(7, "sha", "page")
        self.assertEqual(kpt.ocr_attempt_failed(7, "sha", "page"), 2)  # 同一张图累计
        (kpt.paths.OCR_CACHE_DIR / "attempts" / "page-0007.json").write_text("坏文件", encoding="utf-8")
        self.assertEqual(kpt.ocr_retry_delay(7, "sha", "page"), 0.0)

    def test_whole_page_ocr_records_failures_and_forgets_them_on_success(self):
        img = mock.Mock()
        img.read_bytes.return_value = b"jpeg"
        with mock.patch.object(kpt, "_ocr_cache_read", return_value=None), \
             mock.patch.object(kpt, "_scan_for", return_value=(img, "sha")):
            with mock.patch.object(kpt, "ocr_submit_markdown", return_value=""):
                self.assertIsNone(kpt._ocr_markdown(1070, mock.Mock()))
            self.assertGreater(kpt.ocr_retry_delay(1070, "sha", "page"), 0.0)
            with mock.patch.object(kpt, "ocr_submit_markdown", return_value=None):  # 任务出错也记
                self.assertIsNone(kpt._ocr_markdown(1070, mock.Mock()))
            self.assertEqual(kpt.ocr_attempt_failed(1070, "sha", "page"), 3)
            with mock.patch.object(kpt, "ocr_submit_markdown", return_value=TEXT):
                self.assertEqual(kpt._ocr_markdown(1070, mock.Mock()), TEXT)
            self.assertEqual(kpt.ocr_retry_delay(1070, "sha", "page"), 0.0)

    def test_backoff_wait_is_the_earliest_retry_over_the_store(self):
        db = self.root / "crawl.sqlite3"
        store = kangxi_store.KangxiStore(db)
        for page in (1, 2, 3):
            store.save_reading(page, b"x")
        with sqlite3.connect(db) as c:
            c.execute("UPDATE pages SET scan_sha256 = 'sha-' || page")
        self.assertEqual(kpt.ocr_backoff_wait(store, "page"), 0.0)
        with mock.patch.object(kpt.time, "time", return_value=5000.0):
            kpt.ocr_attempt_failed(2, "sha-2", "page")
        kpt.ocr_attempt_failed(3, "sha-3", "page")
        wait = kpt.ocr_backoff_wait(store, "page")
        self.assertGreater(wait, kpt.OCR_RETRY_BACKOFF[0] - 5)  # 最早到期的是 @2（记得早），只剩不到 15 分钟


class WorkerTodoTest(unittest.TestCase):
    """worker 的待办跳过正在退避里的页；页缓存与记账都落在临时目录。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        patcher = mock.patch.object(kpt.paths, "OCR_CACHE_DIR", self.root / "cache")
        patcher.start()
        self.addCleanup(patcher.stop)
        db = self.root / "crawl.sqlite3"
        self.store = kangxi_store.KangxiStore(db)
        for page in (1, 2, 3):
            self.store.save_reading(page, b"x")
        with sqlite3.connect(db) as c:
            c.execute("UPDATE pages SET scan_sha256 = 'sha-' || page")

    def test_whole_page_worker_skips_pages_in_backoff(self):
        kpt.ocr_attempt_failed(2, "sha-2", "page")
        self.assertEqual(kangxi_ocr_worker.pending_pages(self.store), [1, 3])
        self.assertGreater(kpt.ocr_backoff_wait(self.store, "page"), 0.0)
        kpt.ocr_attempt_succeeded(2, "page")
        self.assertEqual(kangxi_ocr_worker.pending_pages(self.store), [1, 2, 3])

    def test_column_worker_skips_pages_in_backoff_separately(self):
        kpt.ocr_attempt_failed(3, "sha-3", "column")
        self.assertEqual(kangxi_column_ocr_worker.pending_pages(self.store), [1, 2])
        self.assertEqual(kangxi_ocr_worker.pending_pages(self.store), [1, 2, 3])  # 整页的记账不受影响
        self.assertGreater(kpt.ocr_backoff_wait(self.store, "column"), 0.0)
        self.assertEqual(kpt.ocr_backoff_wait(self.store, "page"), 0.0)


if __name__ == "__main__":
    unittest.main()
