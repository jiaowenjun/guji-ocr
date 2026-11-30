"""草稿变动历史的重放：位置按 UTF-16 计，hash 与记录对不上要报错。"""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "datasets/kangxi-gold" / "scripts"))
from edit_history import main, replay, summarize


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def line(**record) -> str:
    return json.dumps(record, ensure_ascii=False) + "\n"


class EditHistoryTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write(self, name: str, lines: list[str]) -> Path:
        path = self.dir / name
        path.write_text("".join(lines), encoding="utf-8")
        return path

    def test_replay_follows_utf16_offsets_across_astral_characters(self):
        # 𠀤 占两个 UTF-16 单位：其后的改动位置按 UTF-16 计，比码点下标大 1
        # （下面这串里 乙 是第 9 个码点，却是第 10 个 UTF-16 单位）
        base = "@312\n\n#甲𠀤乙\n"
        fixed = "@312\n\n#甲𠀤改\n"
        starred = "@312\n\n#甲𠀤改*\n"
        self.assertNotEqual(len(base), len(base.encode("utf-16-le")) // 2)
        at = base.encode("utf-16-le")  # 仅说明口径：下面的位置由写入端按 UTF-16 给出
        self.assertEqual(at[2 * 8:2 * 10].decode("utf-16-le"), "𠀤")
        self.assertEqual(base.index("乙"), 9)
        path = self.write("0312.jsonl", [
            line(v=1, k="baseline", t=10, hash=digest(base), text=base),
            line(v=1, k="edit", t=11, event="input.type", ops=[{"from": 10, "to": 11, "insert": "改"}], hash=digest(fixed)),
            line(v=1, k="edit", t=12, event="input.hint", ops=[{"from": 11, "to": 11, "insert": "*"}], hash=digest(starred)),
            line(v=1, k="text", t=13, reason="format", hash=digest(starred + "\n"), text=starred + "\n"),
        ])
        states = replay(path)
        self.assertEqual([state["text"] for state in states], [base, fixed, starred, starred + "\n"])
        self.assertEqual(summarize(states).split("  ")[0], "记录 4（基线 1 · 改动 2 · 全文 1）")

    def test_edit_before_any_start_is_rejected(self):
        path = self.write("0312.jsonl", [line(v=1, k="edit", t=11, event="undo", ops=[], hash=digest("x"))])
        with self.assertRaisesRegex(ValueError, "之前没有起点"):
            replay(path)

    def test_hash_mismatch_and_out_of_range_ops_are_rejected(self):
        good = line(v=1, k="edit", t=11, event="input.type", ops=[{"from": 2, "to": 2, "insert": "改"}], hash=digest("@1改\n"))
        path = self.write("0312.jsonl", [line(v=1, k="baseline", t=10, hash=digest("@1\n"), text="@1\n"), good.replace(digest("@1改\n"), "0" * 64)])
        with self.assertRaisesRegex(ValueError, "hash 不符"):
            replay(path)
        path = self.write("0313.jsonl", [line(v=1, k="baseline", t=10, hash=digest("@1\n"), text="@1\n"),
                                         line(v=1, k="edit", t=11, event="paste", ops=[{"from": 99, "to": 100, "insert": "改"}], hash="0" * 64)])
        with self.assertRaisesRegex(ValueError, "越界"):
            replay(path)

    def test_truncated_last_line_is_reported_not_silently_dropped(self):
        path = self.write("0312.jsonl", [line(v=1, k="baseline", t=10, hash=digest("@1\n"), text="@1\n"), '{"v":1,"k":"ed'])
        with self.assertRaisesRegex(ValueError, "不是 JSON"):
            replay(path)

    def test_cli_exit_code_and_missing_pages(self):
        path = self.write("0312.jsonl", [
            line(v=1, k="baseline", t=10, hash=digest("@1\n"), text="@1\n"),
            line(v=1, k="edit", t=11, event="input.type", ops=[{"from": 2, "to": 2, "insert": "改"}], hash=digest("@1改\n")),
        ])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--history-dir", str(self.dir), "--pages", "312,313", "--states"])
        self.assertEqual(code, 0)
        self.assertIn("@0312  记录 2（基线 1 · 改动 1 · 全文 0）", out.getvalue())
        self.assertIn("@0313  没有历史", out.getvalue())
        self.assertTrue(out.getvalue().rstrip().endswith("@1改"))  # --states 列出重放出的全文
        path.write_text(path.read_text(encoding="utf-8").replace(digest("@1改\n"), "1" * 64), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["--history-dir", str(self.dir)]), 1)


if __name__ == "__main__":
    unittest.main()
