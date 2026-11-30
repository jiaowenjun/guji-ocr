"""ONNX PaddleOCR for original scans; reusable cache and CLI for the add-page tool.

Import/cache reads use only the standard library. Recognition is lazy, in the
scan-grid environment. No annotations or historical site-coordinate data change.
"""

from contextlib import redirect_stdout
from datetime import date
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import sys

import scan_source
from scan_source import paths

MODEL = Path(
    os.environ.get("GUJI_ORIGINAL_OCR_MODEL", paths.REPO_ROOT / "var/scratch/PP-OCRv6_medium_rec.onnx")
)
MODEL_ID = "paddle-onnx-original"


@lru_cache(maxsize=8192)
def _digest_file(path, mtime, size):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(path):
    stat = path.stat()
    return _digest_file(str(path), stat.st_mtime_ns, stat.st_size)


def signature():
    root = Path(__file__).parent
    files = [
        root / name
        for name in (
            "original_ocr.py",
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
        "".join(digest(p) if p.is_file() else "missing" for p in files).encode()
    ).hexdigest()


def cache_path(page):
    return paths.OCR_CACHE_DIR / "original" / f"{page:04d}.json"


def image_for(page, manifest_path=scan_source.MANIFEST):
    return scan_source.resolve_source(page, manifest_path, allow_unlisted=True)


def read_cached(page, manifest_path=scan_source.MANIFEST):
    try:
        result = json.loads(cache_path(page).read_text(encoding="utf-8"))
        image, source = image_for(page, manifest_path)
        stat = image.stat()
        unchanged = result.get("image_stat") == [stat.st_size, stat.st_mtime_ns]
        if (
            result.get("page") == page
            and (unchanged or result.get("sha256") == digest(image))
            and result.get("source") == source
            and result.get("algorithm") == signature()
            and result.get("model") == MODEL_ID
            and result.get("ok") is True
            and isinstance(result.get("markdown"), str)
        ):
            return result
    except (OSError, ValueError, TypeError):
        pass
    return None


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
            options.intra_op_num_threads = max(1, int(os.environ.get("GUJI_OCR_THREADS", "2")))
            options.inter_op_num_threads = 1
            self.backend = ONNXBackend(str(MODEL), torch.device("cpu"), session_options=options)
            self.session, self.lock = self.backend.session, nullcontext()
            self.output = self.backend.output_names[0], "cpu", 0
            self.characters = ["", *self.backend.metadata["character"].split("\n"), " "]

    return LocalRecognizer()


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


def recognize_page(page, *, force=False, manifest_path=scan_source.MANIFEST):
    if not force:
        cached = read_cached(page, manifest_path)
        if cached is not None:
            return cached
    from original_crops import recognition_inputs
    import kangxi_page_tool as page_tool

    image, source = image_for(page, manifest_path)
    sha, algorithm = digest(image), signature()
    grid = page_grid(page, manifest_path)
    rgb, segments, crops, owners, skipped = recognition_inputs(image, grid)
    with redirect_stdout(sys.stderr):
        reads = recognizer(digest(MODEL))(crops) if crops else []
    grouped = {}
    for owner, (text, confidence) in zip(owners, reads):
        grouped.setdefault(owner, []).append(text)
    # Chunk boundaries are an inference detail, not a physical line break.
    groups = ["".join(grouped[i]).strip() for i in sorted(grouped)]
    result = {
        "ok": True,
        "page": page,
        "source": source,
        "sha256": sha,
        "algorithm": algorithm,
        "image_stat": [image.stat().st_size, image.stat().st_mtime_ns],
        "model": MODEL_ID,
        "fetched_at": date.today().isoformat(),
        "markdown": "\n\n".join(s for s in groups if s),
        "columns": {"page": page, **columns(grid, rgb)},
        "chunks": len(crops),
        "skipped_chunks": skipped,
    }
    # A blank result is legitimate; only a detector/inference error prevents storage.
    page_tool._atomic_json(cache_path(page), result)
    return result


def main():
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["ocr", "grid", "columns"])
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "ocr":
            result = recognize_page(args.page, force=args.force)
        else:
            cached = read_cached(args.page)
            if args.action == "columns" and cached:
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
