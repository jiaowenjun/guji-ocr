#!/usr/bin/env python3
"""kangxi-gold 草稿变动历史的读取与校验（格式见 datasets/kangxi-gold/edit-history/README.md）。

每页一个 NNNN.jsonl，由 guji-preview-grid 校对页的自动保存逐条追加：链首是改动前的全文
（baseline），其后是编辑器里的每一步改动（edit），整篇改写记全文（text）。

用法：
  python3 -I edit_history.py                       # 全部页：记录构成与校验结果
  python3 -I edit_history.py --pages 312,320-325   # 只看这些页
  python3 -I edit_history.py --pages 312 --states  # 逐条列出重放出的全文
退出码：0 全部通过；1 有文件重放不了，或重放结果与记录的 hash 不符。

位置口径：记录里的 from/to 是 UTF-16 偏移（编辑器与 JS 字符串的下标），扩展区汉字占两个
单位；Python 字符串按码点索引，所以重放全程在 UTF-16 字节上切片，不换算成码点下标。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
HISTORY_DIR = REPO_ROOT / "datasets/kangxi-gold" / "edit-history"


def utf16(text: str) -> bytes:
    return text.encode("utf-16-le")


def text_hash(text16: bytes) -> str:
    # 与写入端一致：对全文的 UTF-8 字节取 SHA-256
    return hashlib.sha256(text16.decode("utf-16-le").encode("utf-8")).hexdigest()


def apply_ops(text16: bytes, ops: list[dict]) -> bytes:
    """按顺序施行若干处改动，位置是 UTF-16 单位；越界或不是整数就抛错。"""
    length = len(text16) // 2
    for op in ops:
        start, end, insert = op["from"], op["to"], op["insert"]
        if not (isinstance(start, int) and isinstance(end, int) and 0 <= start <= end <= length):
            raise ValueError(f"改动位置越界：{start}–{end}（文本长度 {length}）")
        text16 = text16[: 2 * start] + utf16(insert) + text16[2 * end:]
        length = len(text16) // 2
    return text16


def replay(path: Path) -> list[dict]:
    """重放一页的历史：每条记录及其之后的全文。施行不了或与记录的 hash 不符时抛 ValueError。"""
    text16: bytes | None = None
    states: list[dict] = []
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name} 第 {number} 行不是 JSON（末行写到一半？）：{exc}") from exc
            if record.get("v") != 1:
                raise ValueError(f"{path.name} 第 {number} 行版本不符：{record.get('v')!r}")
            kind = record.get("k")
            if kind in ("baseline", "text"):
                text16 = utf16(record["text"])
            elif kind == "edit":
                if text16 is None:
                    raise ValueError(f"{path.name} 第 {number} 行的改动之前没有起点")
                try:
                    text16 = apply_ops(text16, record["ops"])
                except (ValueError, KeyError, TypeError) as exc:
                    raise ValueError(f"{path.name} 第 {number} 行的改动施行不了：{exc}") from exc
            else:
                raise ValueError(f"{path.name} 第 {number} 行的记录类型不认识：{kind!r}")
            if text_hash(text16) != record.get("hash"):
                raise ValueError(f"{path.name} 第 {number} 行与记录的 hash 不符")
            states.append({"record": record, "text": text16.decode("utf-16-le")})
    return states


def op_kind(op: dict) -> str:
    if op["from"] == op["to"]:
        return "插入"
    return "删除" if not op["insert"] else "替换"


def summarize(states: list[dict]) -> str:
    kinds = Counter(state["record"]["k"] for state in states)
    edits = [state["record"] for state in states if state["record"]["k"] == "edit"]
    events = Counter(record["event"] or "(无事件名)" for record in edits)
    ops = Counter(op_kind(op) for record in edits for op in record["ops"])
    reasons = Counter(state["record"]["reason"] for state in states if state["record"]["k"] == "text")
    parts = [f"记录 {len(states)}（基线 {kinds['baseline']} · 改动 {len(edits)} · 全文 {kinds['text']}）"]
    if events:
        parts.append("事件 " + " ".join(f"{name}×{count}" for name, count in events.most_common()))
    if ops:
        parts.append(" ".join(f"{name} {count}" for name, count in ops.items()))
    if reasons:
        parts.append("全文来源 " + " ".join(f"{name}×{count}" for name, count in reasons.most_common()))
    return "  ".join(parts)


def parse_pages(spec: str | None) -> set[int] | None:
    if not spec:
        return None
    pages: set[int] = set()
    for part in spec.split(","):
        if "-" in part:
            low, high = part.split("-", 1)
            pages.update(range(int(low), int(high) + 1))
        else:
            pages.add(int(part))
    return pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="重放并校验草稿变动历史")
    parser.add_argument("--pages", help="只看这些页，如 312,320-325；缺省全部")
    parser.add_argument("--states", action="store_true", help="逐条列出重放出的全文")
    parser.add_argument("--history-dir", type=Path, default=HISTORY_DIR, help="历史目录（缺省 datasets/kangxi-gold/edit-history）")
    args = parser.parse_args(argv)

    wanted = parse_pages(args.pages)
    files = sorted(args.history_dir.glob("[0-9][0-9][0-9][0-9].jsonl"))
    if wanted is not None:
        files = [path for path in files if int(path.stem) in wanted]
        missing = sorted(wanted - {int(path.stem) for path in files})
        for page in missing:
            print(f"@{page:04d}  没有历史（这一页还没被改过，或页码不对）")
    failed = 0
    for path in files:
        try:
            states = replay(path)
        except ValueError as exc:
            failed += 1
            print(f"✗ {exc}")
            continue
        print(f"@{path.stem}  {summarize(states)}")
        if args.states:
            for index, state in enumerate(states, 1):
                record = state["record"]
                head = record["k"] if record["k"] != "edit" else f"edit {record['event'] or '(无事件名)'}"
                print(f"--- [{index}] {head}  t={record['t']}")
                print(state["text"], end="" if state["text"].endswith("\n") else "\n")
    if not files:
        return 0 if wanted is not None else 0
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
