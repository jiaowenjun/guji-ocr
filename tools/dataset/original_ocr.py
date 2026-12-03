"""ONNX PaddleOCR for original scans; reusable cache and CLI for the add-page tool.

Import/cache reads use only the standard library. Recognition is lazy, in the
scan-grid environment. No annotations or historical site-coordinate data change.
"""

from contextlib import contextmanager, nullcontext, redirect_stdout
from datetime import date
import fcntl
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import scan_source
from scan_source import paths

MODEL = Path(
    os.environ.get("GUJI_ORIGINAL_OCR_MODEL", paths.REPO_ROOT / "var/scratch/PP-OCRv6_medium_rec.onnx")
)
MODEL_ID = "paddle-onnx-original"
# 大于此值的文件（识别模型 76MB）把摘要记在磁盘上：每个加页进程都要算签名，不必每次重读模型
_DIGEST_MEMO_MIN = 1 << 20


def _digest_memo_path():
    return paths.OCR_CACHE_DIR / "original" / "digests.json"


@lru_cache(maxsize=8192)
def _digest_file(path, mtime, size):
    if size < _DIGEST_MEMO_MIN:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    key = f"{path}|{mtime}|{size}"
    memo_path = _digest_memo_path()
    try:
        memo = json.loads(memo_path.read_text(encoding="utf-8"))
        if isinstance(memo, dict) and isinstance(memo.get(key), str):
            return memo[key]
    except (OSError, ValueError):
        memo = {}
    value = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    try:
        # 只留同一路径的最新一条：模型换了旧条目随之丢掉
        memo = {k: v for k, v in memo.items() if not k.startswith(f"{path}|")} if isinstance(memo, dict) else {}
        memo[key] = value
        _write_json(memo_path, memo)
    except OSError:
        pass
    return value


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(json.dumps(value, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def lock_path(name):
    return paths.OCR_CACHE_DIR / "original" / "locks" / f"{name}.lock"


@contextmanager
def exclusive(path, wait=True):
    """文件锁（进程退出自动释放）。wait=False 拿不到时产出 False，不等。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            got = True
        except BlockingIOError:
            got = False
        try:
            yield got
        finally:
            if got:
                fcntl.flock(f, fcntl.LOCK_UN)


@contextmanager
def shared(path, wait=True):
    """共享端文件锁：几个「交互方」可以同时持有；批量任务用 exclusive(wait=False) 探它，探不到就等。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_SH | (0 if wait else fcntl.LOCK_NB))
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def interactive_lock_path():
    return lock_path("interactive")


def interactive_busy():
    """此刻有加页／后台预取的识别在跑（它们持这把锁的共享端）。批量重建开工前先看它。"""
    try:
        with exclusive(interactive_lock_path(), wait=False) as free:
            return not free
    except OSError:
        return False


def wait_for_interactive(max_wait=900):
    """批量任务让路：加页／预取正在识别就等它们做完（最多 max_wait 秒），不跟用户抢 CPU。"""
    waited = time.monotonic()
    while interactive_busy():
        if time.monotonic() - waited > max_wait:
            return False
        time.sleep(0.5)
    return True


def held(path):
    """锁现在是否被别的进程拿着（只探一下，不等）。"""
    if not path.exists():
        return False
    try:
        with exclusive(path, wait=False) as got:
            return not got
    except OSError:
        return False


def page_lock_path(page):
    """同一页同一时刻只让一个进程识别：加页、后台预取、批量重建都经 recognize_page 取这把锁。"""
    return lock_path(f"{page:04d}")


def page_busy(page):
    return held(page_lock_path(page))


def digest(path):
    stat = path.stat()
    return _digest_file(str(path), stat.st_mtime_ns, stat.st_size)


def signature():
    root = Path(__file__).parent
    # 本文件只算决定结果的几个函数（见 _shaping_source）；缓存读写、锁、计时的改动不让全库作废
    files = [
        root / name
        for name in (
            "original_crops.py",
            "original_grid.py",
            "original_frame.py",
            "original_layout.py",
            "scan_grid.py",
            "scan_source.py",
            "ocr_scan.py",
            "body_frame.py",
            "ring-labels.json",
            "requirements-scan.txt",
        )
    ]
    files += [root.parent / "eval/kangxi_column_seg.py", MODEL]
    return hashlib.sha256(
        ("".join(digest(p) if p.is_file() else "missing" for p in files) + _shaping_source()).encode()
    ).hexdigest()


# 整页结果的结构或含义变了、而改动又不在 _shaping_source 列出的函数里（如增删结果字段、
# 换了切片到行段的归属规则），就把它加一，让旧缓存作废。
CACHE_REVISION = "1"


@lru_cache(maxsize=1)
def _shaping_source():
    import inspect

    funcs = (columns, _RECOGNIZER_CODE, assemble_markdown)
    return CACHE_REVISION + "".join(inspect.getsource(f) for f in funcs)


def cache_path(page):
    return paths.OCR_CACHE_DIR / "original" / f"{page:04d}.json"


def image_for(page, manifest_path=scan_source.MANIFEST):
    return scan_source.resolve_source(page, manifest_path, allow_unlisted=True)


def _read_entry(page, manifest_path):
    """缓存条目，以及它是否仍属于这一页、这张图、这套算法：读不出或不属于 → (None, False)。"""
    try:
        result = json.loads(cache_path(page).read_text(encoding="utf-8"))
        if not isinstance(result, dict) or result.get("page") != page:
            return None, False
        image, source = image_for(page, manifest_path)
        stat = image.stat()
        unchanged = result.get("image_stat") == [stat.st_size, stat.st_mtime_ns]
        current = (
            (unchanged or result.get("sha256") == digest(image))
            and result.get("source") == source
            and result.get("algorithm") == signature()
            and result.get("model") == MODEL_ID
        )
        return result, bool(current)
    except (OSError, ValueError, TypeError):
        return None, False


def read_cached(page, manifest_path=scan_source.MANIFEST):
    result, current = _read_entry(page, manifest_path)
    if current and result.get("ok") is True and isinstance(result.get("markdown"), str):
        return result
    return None


def read_failure(page, manifest_path=scan_source.MANIFEST):
    """这一页在这张图、这套算法下记下的「无结果」定论（版框／字格检测的 Reject，或归类为无小字页：
    空页、衬纸、封面、部封面……）。
    与 read_cached 同一套核对，图或算法一变即失效；别的异常不入库，下次照常重测。"""
    result, current = _read_entry(page, manifest_path)
    if current and result.get("failed") == "reject" and isinstance(result.get("error"), str):
        return result
    return None


def prefetch_target_path():
    return paths.OCR_CACHE_DIR / "original" / "prefetch-target.json"


def prefetch_slot_path(index):
    """后台预取进程的名额锁：同一时刻最多 PREFETCH_WORKERS 个预取进程。"""
    return lock_path(f"prefetch-slot-{index}")


def prefetch_claim_path(page):
    """预取进程认领一页的锁：两个预取进程不会对同一页各做一遍。"""
    return lock_path(f"prefetch-claim-{page:04d}")


def ocr_threads():
    """推理线程数。不影响识别结果，故放在 recognizer 之外（它的源码进缓存签名）。
    2026-12-01 空载实测每片耗时：2 线程 0.071 秒、4 线程 0.041 秒、6 线程 0.057 秒。"""
    return max(1, int(os.environ.get("GUJI_OCR_THREADS", "4")))


@lru_cache(maxsize=1)
def recognizer(model_digest):
    if not MODEL.is_file():
        raise ValueError(f"ONNX 识别模型不存在：{MODEL}")
    from ultralytics.solutions.ocr import TextRecognizer
    from ultralytics.nn.backends.onnx import ONNXBackend
    from contextlib import nullcontext
    import onnxruntime
    import torch

    class LocalRecognizer(TextRecognizer):
        """Reuse Paddle preprocessing/CTC decoding, with an explicit CPU pool.

        TextRecognizer's public constructor does not accept SessionOptions;
        otherwise each batch worker creates a pool for all host cores.
        """

        def __init__(self):
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = ocr_threads()
            options.inter_op_num_threads = 1
            self.backend = ONNXBackend(str(MODEL), torch.device("cpu"), session_options=options)
            self.session, self.lock = self.backend.session, nullcontext()
            self.output = self.backend.output_names[0], "cpu", 0
            self.characters = ["", *self.backend.metadata["character"].split("\n"), " "]

    return LocalRecognizer()


_RECOGNIZER_CODE = recognizer.__wrapped__  # 源码进签名与逐片结果的复用键（测试替换 recognizer 也不受影响）


def assemble_markdown(owners, reads):
    """逐片识别结果按所属行段拼回正文：段间空行，段内各片直接相连。"""
    grouped = {}
    for owner, (text, confidence) in zip(owners, reads):
        grouped.setdefault(owner, []).append(text)
    # Chunk boundaries are an inference detail, not a physical line break.
    groups = ["".join(grouped[i]).strip() for i in sorted(grouped)]
    return "\n\n".join(s for s in groups if s)


def columns(grid, image):
    """Keep the existing column API and ink/peak counting at the site glyph scale."""
    import numpy as np
    from original_layout import norm_band
    import ocr_scan

    seg = ocr_scan.segmentation
    majors = []
    for box in grid["bands"]:
        l, t, r, b = box
        a = norm_band(image, box) < seg.DARK_THR
        minors = []
        for col in (1, 0):
            strip = a[:, col * 60 + 1 : (col + 1) * 60 - 1].astype(np.float32)
            extent = seg.minor_y_extent(strip)
            y0, y1 = extent if extent else (0, 0)
            x1, x2 = l + col * (r - l) / 2, l + (col + 1) * (r - l) / 2
            minors.append(
                {
                    "x1": x1,
                    "x2": x2,
                    "cx": (x1 + x2) / 2,
                    "y1": t + y0 / 1560 * (b - t) if extent else None,
                    "y2": t + y1 / 1560 * (b - t) if extent else None,
                    "cap": max(1, round((y1 - y0) / 65) + 1) if extent else 0,
                    "chars_est": seg.char_peaks(strip, 65) if extent else 0,
                    "bound": "grid",
                }
            )
        majors.append({"kind": "pair", "x1": l, "x2": r, "minors": minors})
    return {
        "block": [
            grid["bands"][-1][0],
            min(b[1] for b in grid["bands"]),
            grid["bands"][0][2],
            max(b[3] for b in grid["bands"]),
        ],
        "block_src": grid.get("source", {}).get("kind", "original"),
        "pitch": float(np.mean([(b[2] - b[0]) / 2 for b in grid["bands"]])),
        "n_minors": 16,
        "n_majors": 8,
        "majors": majors,
    }


def page_grid(page, manifest_path=scan_source.MANIFEST):
    from scan_grid import original_scan_grid

    return original_scan_grid(
        {"page": page, "source": "original", "rings": True},
        manifest_path,
        cache=paths.SCAN_GRID_CACHE_DIR,
        allow_unlisted=True,
    )


def _library_versions():
    from importlib import metadata

    out = []
    for lib in ("ultralytics", "onnxruntime"):
        try:
            out.append(f"{lib}={metadata.version(lib)}")
        except metadata.PackageNotFoundError:
            out.append(f"{lib}=?")
    return ",".join(out)


def inputs_key(crops):
    """逐片识别结果只取决于送进模型的切片像素、模型和识别库：这几样都没变，旧结果就能直接用。"""
    import inspect

    code = inspect.getsource(_RECOGNIZER_CODE)  # 预处理、解码改了，旧的逐片结果不再复用
    h = hashlib.sha256(f"{digest(MODEL)}|{_library_versions()}|{code}".encode())
    for crop in crops:
        h.update(f"{crop.dtype}{crop.shape}".encode())
        h.update(crop.tobytes())
    return h.hexdigest()


def _previous_reads(page, key, count):
    """上次存下的逐片结果（签名变了、整页缓存已失效也照样看）；切片完全相同才复用。"""
    try:
        old = json.loads(cache_path(page).read_text(encoding="utf-8"))
        reads = old.get("reads")
        if old.get("inputs") == key and isinstance(reads, list) and len(reads) == count:
            return [(str(text), float(conf)) for text, conf in reads]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _settled(page, manifest_path):
    """这一页已经算定的结果：有效正文，或记下的无结果定论；都没有 → None（得现算）。"""
    return read_cached(page, manifest_path) or read_failure(page, manifest_path)


def recognize_page(page, *, force=False, manifest_path=scan_source.MANIFEST, wait=True, interactive=False):
    """整页识别并写缓存。返回值多带一个 timing（各段秒数，不进缓存）。

    同一页同时只有一个进程在算：wait=True 时等别人算完再读它的结果；
    wait=False（后台预取）拿不到锁就返回 {"ok": False, "busy": True}，交给正在算的那个。
    interactive=True：这是用户在等的识别（加页、后台预取），算的期间持交互锁的共享端，
    批量重建（rebuild_original_cache）见到它就让路。
    """
    started = time.monotonic()
    if not force:
        settled = _settled(page, manifest_path)
        if settled is not None:
            return settled
    with exclusive(page_lock_path(page), wait) as got:
        if not got:
            return {"ok": False, "busy": True, "page": page, "error": "另一进程正在识别本页"}
        timing = {"lock_wait": round(time.monotonic() - started, 3)}
        if not force:  # 等锁期间别人可能刚算完
            settled = _settled(page, manifest_path)
            if settled is not None:
                timing["total"] = round(time.monotonic() - started, 3)
                return {**settled, "timing": timing}
        with (shared(interactive_lock_path()) if interactive else nullcontext()):
            result = _recognize(page, manifest_path, force, timing)
    timing["total"] = round(time.monotonic() - started, 3)
    return {**result, "timing": timing}


def _recognize(page, manifest_path, force, timing):
    def lap(name, since):
        now = time.monotonic()
        timing[name] = round(now - since, 3)
        return now

    from original_crops import recognition_inputs
    import kangxi_page_tool as page_tool

    t = time.monotonic()
    image, source = image_for(page, manifest_path)
    sha, algorithm = digest(image), signature()
    t = lap("signature", t)
    verdict = None  # 这一页没有可识别的小字时是原因（见下），否则 None
    try:
        grid = page_grid(page, manifest_path)
    except ValueError as error:
        from original_frame import Reject

        if not isinstance(error, Reject):
            raise
        verdict = str(error)
    else:
        if grid.get("kind") == "no_small_text":
            # 空白页、衬纸、封面、部封面：字格检测把它们归类为无小字页（original_grid），不是失败；
            # 对整页识别同样是定论——没有小字可识别，不裁片、不载模型，也不记成「识别出了空正文」。
            verdict = f"no small text: {grid['reason']}"
    if verdict is not None:
        # 版框／字格检测对这张图的定论（空页、封面、格线对不上版框）：同一张图、同一套算法
        # 重测多少次都是它。记进缓存，加页与预取不再为这一页起进程重测；图或算法一变条目自然失效。
        t = lap("grid", t)
        result = {
            "ok": False,
            "failed": "reject",
            "error": verdict,
            "page": page,
            "source": source,
            "sha256": sha,
            "algorithm": algorithm,
            "image_stat": [image.stat().st_size, image.stat().st_mtime_ns],
            "model": MODEL_ID,
            "fetched_at": date.today().isoformat(),
        }
        page_tool._atomic_json(cache_path(page), result)
        lap("finish", t)
        return result
    t = lap("grid", t)
    rgb, segments, crops, owners, skipped = recognition_inputs(image, grid)
    key = inputs_key(crops)
    t = lap("crops", t)
    reads = None if force else _previous_reads(page, key, len(crops))
    timing["reused"] = reads is not None
    if reads is None:
        with redirect_stdout(sys.stderr):
            model = recognizer(digest(MODEL)) if crops else None
            t = lap("model_load", t)
            reads = model(crops) if crops else []
        t = lap("infer", t)
    result = {
        "ok": True,
        "page": page,
        "source": source,
        "sha256": sha,
        "algorithm": algorithm,
        "image_stat": [image.stat().st_size, image.stat().st_mtime_ns],
        "model": MODEL_ID,
        "fetched_at": date.today().isoformat(),
        "markdown": assemble_markdown(owners, reads),
        "columns": {"page": page, **columns(grid, rgb)},
        "chunks": len(crops),
        "skipped_chunks": skipped,
        "inputs": key,
        "reads": [[str(text), float(conf)] for text, conf in reads],
    }
    # A blank result is legitimate; only a detector/inference error prevents storage.
    page_tool._atomic_json(cache_path(page), result)
    lap("finish", t)  # 拼正文、列坐标、写盘
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ocr", "grid", "columns"])
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--no-wait", action="store_true",
                        help="本页正被别的进程识别时不等，直接返回 busy（后台预取用）")
    args = parser.parse_args()
    try:
        if args.action == "ocr":
            result = recognize_page(args.page, force=args.force, wait=not args.no_wait, interactive=True)
        else:
            cached = read_cached(args.page)
            settled = None if cached or args.force else read_failure(args.page)
            if settled is not None:  # 无版框的页：列坐标、字格同样无从谈起，直接回定论
                result = {"ok": False, "failed": settled["failed"], "error": settled["error"]}
            elif args.action == "columns" and cached:
                result = {"ok": True, **cached["columns"]}
            else:
                grid = page_grid(args.page)
                if args.action == "grid":
                    result = grid
                else:
                    from PIL import Image

                    with Image.open(image_for(args.page)[0]) as im:
                        result = {"ok": True, "page": args.page, **columns(grid, im)}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
