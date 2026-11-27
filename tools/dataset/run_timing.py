"""加页／预取链路的分步耗时记录：为优化流程积累数据。

每次 CLI 入口（add、prefetch-run）调用 start_run 开启一次记录，进程结束前
finish_run 把一行 JSON 追加到 logs/add-timing.jsonl：

    {"kind": "add", "page": 1051, "ts": "...", "total": 1.4, "ok": true,
     "startup_cpu": 0.4,
     "steps": [{"name": "ocr.job", "secs": 3.2, "at": 0.5, "polls": 9}],
     "events": [{"at": 1.4, "msg": "..."}]}

只有 CLI 入口开启记录；库函数直接调用、测试里 stage() 是空操作，不写盘。
steps 是平铺的：嵌套的步骤各记一条（draft.fold 里若有 OCR 作业，两条都在），
at 是该步起点距开跑的秒数，按它排即时间序。开发服务器也往同一文件追加
kind=http（page-tool 各动作往返）与 kind=browser（前端各步）的行；
汇总看 kangxi_page_tool.py add-timing。只依赖标准库。"""
from __future__ import annotations

import json
import statistics
import sys
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

# 单独运行（python3 tools/dataset/run_timing.py）时 tools/ 不在路径上
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths  # noqa: E402

TIMING_FILE = paths.LOGS_DIR / "add-timing.jsonl"
_DETAIL_MAX = 120  # 备注里的长文本截断，记录保持一行可读


def _clip(value: Any) -> Any:
    if isinstance(value, str) and len(value) > _DETAIL_MAX:
        return value[:_DETAIL_MAX] + "…"
    return value


class _Run:
    def __init__(self, kind: str, page: int):
        self.kind = kind
        self.page = page
        # 带时区偏移：开发服务器写的是 UTC（…Z），两边对照时不看错
        self.ts = datetime.now().astimezone().isoformat(timespec="milliseconds")
        self.t0 = time.monotonic()
        # 进程开跑到这里（解释器启动＋模块导入）的 CPU 秒；墙钟拿不到，作近似
        self.startup_cpu = round(time.process_time(), 3)
        self.steps: list[dict] = []
        self.events: list[dict] = []
        self.extra: dict = {}

    def elapsed(self) -> float:
        return time.monotonic() - self.t0

    @contextmanager
    def stage(self, name: str, **note: Any) -> Iterator[dict]:
        step: dict = {"name": name, "at": round(self.elapsed(), 3)}
        t = time.monotonic()
        try:
            yield step
        except Exception as e:
            step["secs"] = round(time.monotonic() - t, 3)
            step.update(note)
            step["error"] = type(e).__name__
            self.steps.append(step)
            raise
        step["secs"] = round(time.monotonic() - t, 3)
        step.update(note)
        self.steps.append(step)

    def mark(self, msg: str) -> None:
        self.events.append({"at": round(self.elapsed(), 3), "msg": _clip(msg)})

    def record(self, ok: bool, error: str | None) -> dict:
        out: dict = {"kind": self.kind, "page": self.page, "ts": self.ts,
                     "total": round(self.elapsed(), 3), "ok": ok}
        if error:
            out["error"] = _clip(error)
        out.update(self.extra)
        if self.startup_cpu >= 0.05:  # 阈值以下（几乎只有入口自身）不记
            out["startup_cpu"] = self.startup_cpu
        if self.steps:
            out["steps"] = self.steps
        if self.events:
            out["events"] = self.events
        return out


_RUN: _Run | None = None


def start_run(kind: str, page: int) -> None:
    global _RUN
    _RUN = _Run(kind, page)


def add(name: str, secs: float, **note: Any) -> None:
    """记一条已经自己量好的步骤（预取链路的 done() 用）；没有开跑时丢弃。"""
    if _RUN is not None:
        _RUN.steps.append({"name": name, "secs": round(secs, 3),
                           "at": round(_RUN.elapsed(), 3), **note})


@contextmanager
def stage(name: str, **note: Any) -> Iterator[dict | None]:
    """计时一段流程；在 with 块里往产出的字典赋值可补备注（如实际轮询次数）。"""
    if _RUN is None:
        yield None
        return
    with _RUN.stage(name, **note) as step:
        yield step


def mark(msg: str) -> None:
    if _RUN is not None:
        _RUN.mark(msg)


def note(**extra: Any) -> None:
    """给本次记录挂上下文（如字头数），供汇总时对照规模。"""
    if _RUN is not None:
        _RUN.extra.update(extra)


def finish_run(ok: bool = True, error: str | None = None, file: Path | None = None) -> dict | None:
    """收尾并落盘；重复调用（异常后的 finally）不重复写。写不上不影响主流程。"""
    global _RUN
    if _RUN is None:
        return None
    run, _RUN = _RUN, None
    rec = run.record(ok, error)
    try:
        f = file or TIMING_FILE
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return rec


def _pct(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def summarize(records: list[dict]) -> dict:
    """按 kind 分组：每次记录的总耗时，与各步骤在出现它的那些次里的均值／上限。"""
    out: dict = {}
    for kind in ("add", "prefetch", "browser", "http"):
        runs = [r for r in records if r.get("kind") == kind]
        if not runs:
            continue
        totals = [r["total"] for r in runs if isinstance(r.get("total"), (int, float))]
        by_name: dict[str, list[dict]] = {}
        runs_with: dict[str, int] = {}
        for r in runs:
            # 往返记录没有分步：按动作各成一行
            steps = r.get("steps") or ([{"name": r["action"], "secs": r["total"]}]
                                       if r.get("action") else [])
            for s in steps:
                by_name.setdefault(s["name"], []).append(s)
            for name in {s["name"] for s in steps}:
                runs_with[name] = runs_with.get(name, 0) + 1
        steps = []
        for name, items in sorted(by_name.items()):
            secs = [s["secs"] for s in items]
            # 跨记录重复的备注键（命中与否、轮询次数）一并列出，便于分档比较
            keys = (set().union(*(s.keys() for s in items)) - {"name", "secs", "at", "page"})
            notes = {k: sorted({str(s[k]) for s in items if k in s})[:6] for k in sorted(keys)}
            steps.append({"name": name, "n": len(items), "runs": runs_with[name],
                "mean": round(statistics.mean(secs), 3),
                "p95": round(_pct(secs, 0.95), 3), "max": round(max(secs), 3),
                "sum": round(sum(secs), 3), "notes": notes})
        steps.sort(key=lambda s: -s["sum"])
        out[kind] = {
            "runs": len(runs), "failed": sum(1 for r in runs if r.get("ok") is False),
            **({"from": runs[0].get("page"), "to": runs[-1].get("page")} if kind != "http" else {}),
            "total_mean": round(statistics.mean(totals), 3) if totals else None,
            "total_p95": round(_pct(totals, 0.95), 3) if totals else None,
            "total_max": round(max(totals), 3) if totals else None,
            "steps": steps,
        }
    return out


def format_summary(summary: dict, unit: str = "s") -> str:
    """汇总表（纯文本）：每类一张，步骤按累计耗时降序。"""
    lines: list[str] = []
    for kind, s in summary.items():
        pages = f"，页 {s['from']}–{s['to']}" if "from" in s else ""  # 往返记录不限页
        lines.append(f"== {kind}：{s['runs']} 次（失败 {s['failed']}）{pages}；"
                     f"每次合计 均值 {s['total_mean']}{unit} / p95 {s['total_p95']}{unit} / 最大 {s['total_max']}{unit}")
        lines.append(f"{'步骤':<28}{'次数':>5}{'出现/次':>8}{'均值':>9}{'p95':>9}{'最大':>9}{'累计':>9}  备注")
        for st in s["steps"]:
            notes = " ".join(f"{k}={'/'.join(v)}" for k, v in st["notes"].items())
            lines.append(f"{st['name']:<28}{st['n']:>5}{st['runs']:>8}{st['mean']:>9.3f}"
                         f"{st['p95']:>9.3f}{st['max']:>9.3f}{st['sum']:>9.2f}  {notes}")
        lines.append("")
    return "\n".join(lines)


def read_records(file: Path | None = None) -> list[dict]:
    f = file or TIMING_FILE
    if not f.exists():
        return []
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 50
    print(format_summary(summarize(read_records()[-n:])))
