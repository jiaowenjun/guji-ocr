#!/usr/bin/env python3
"""Resume original-image OCR/grid cache migration without editing human annotations.

Run with var/venvs/scan-grid/bin/python. --proofread-only restricts validation to
first/final pages. The default migrates existing OCR pages and dataset pages;
--all includes all 7,738 page numbers. Failures remain explicit, never site OCR.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dataset"))
import original_ocr


def worker(page, grid_only=False):
    # Two processes fit on the local 8GB machine. Bound native math pools too.
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("GUJI_OCR_THREADS", "2")
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    import cv2
    cv2.setNumThreads(1)
    if not grid_only:
        import torch
        torch.set_num_threads(1)
    # 让路：加页／后台预取正在识别就先等它们（用户在等那几页），最多等 15 分钟
    original_ocr.wait_for_interactive()
    start = time.monotonic()
    try:
        result = original_ocr.page_grid(page) if grid_only else original_ocr.recognize_page(page)
        return {
            "page": page,
            "ok": True,
            # 空白页、衬纸、封面、部封面：没有小字可对齐，报 kind 而不是字格
            **({"kind": result["kind"]} if result.get("kind") else {}),
            "chars": len(result.get("markdown", "")),
            "seconds": round(time.monotonic() - start, 2),
        }
    except Exception as error:
        return {"page": page, "ok": False, "error": str(error), "seconds": round(time.monotonic() - start, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--proofread-only", action="store_true")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--grid-only", action="store_true")
    parser.add_argument("--pages", type=int, nargs="+")
    parser.add_argument("--workers", type=int, default=2, choices=range(1, 5))
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(original_ocr.scan_source.MANIFEST.read_text())
    eligible = {p["page"] for p in manifest["pages"] if p.get("status") in ("first", "final")}
    if args.pages:
        pages = sorted(set(args.pages))
    elif args.all:
        pages = list(range(1, 7739))
    else:
        old = {int(p.stem) for p in original_ocr.paths.OCR_CACHE_DIR.glob("[0-9]*.json")}
        pages = sorted(old | {p["page"] for p in manifest["pages"]})
    if args.proofread_only:
        if args.pages and not set(pages) <= eligible:
            parser.error("测试页必须全部为 first/final")
        pages = [p for p in pages if p in eligible]
    algorithm = original_ocr.signature()
    args.report.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with args.report.open("w") as out, ProcessPoolExecutor(max_workers=args.workers) as pool:
        out.write(
            json.dumps({"algorithm": algorithm, "pages": pages, "proofread_only": args.proofread_only}) + "\n"
        )
        jobs = {pool.submit(worker, page, args.grid_only): page for page in pages}
        for future in as_completed(jobs):
            row = future.result()
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(json.dumps({"done": len(rows), "total": len(pages), **row}, ensure_ascii=False), flush=True)
    good = sum(r["ok"] for r in rows)
    print(
        json.dumps(
            {
                "processed": len(rows),
                "ok": good,
                "failed": len(rows) - good,
                "no_small_text": sum(row.get("kind") == "no_small_text" for row in rows),
                "algorithm_unchanged": algorithm == original_ocr.signature(),
            }
        )
    )
    return 0 if good == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
