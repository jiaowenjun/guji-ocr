"""Native pages_original geometry, reusing the site-image grid/cell/ring detectors.

No site pixels, annotations or OCR predictions are inputs. The extra frame check
excludes paper edges; sparse refinements operate at the existing glyph scale.
"""

from contextlib import contextmanager

import numpy as np
from PIL import Image

import body_frame
import ocr_scan
from original_frame import find_frame, Reject
from original_layout import image_at_detection_scale, refine, structure, supplemental_large


@contextmanager
def detection_scale(ratio, *, frame_search=True):
    """Scope legacy pixel constants to one synchronous CLI scan; always restore.

    The HTTP bridge runs a separate process per request. Batch callers must scan
    sequentially in each process, as with the existing segmentation module.
    """
    seg = ocr_scan.segmentation
    old = seg.PITCH_RANGE, seg.SMOOTH_K, seg.SNAP_TOL, seg.frame_candidates
    seg.PITCH_RANGE = tuple(v * ratio for v in old[0])
    seg.SMOOTH_K = max(3, round(old[1] * ratio))
    seg.SNAP_TOL = old[2] * ratio
    if frame_search:
        seg.frame_candidates = lambda dark, expected_w=960, **kw: old[3](
            dark, round(expected_w * ratio), **kw
        )
    try:
        yield
    finally:
        seg.PITCH_RANGE, seg.SMOOTH_K, seg.SNAP_TOL, seg.frame_candidates = old


def cells(gray, bands):
    protected = ocr_scan.protected_rows(gray, bands)
    return {
        "ok": True,
        "width": gray.shape[1],
        "height": gray.shape[0],
        "bands": bands,
        "large_rows": [p["large"] for p in protected],
        "centered_rows": [p["centered"] for p in protected],
        # blank_cells are measured once, by original_layout.refine, on the final rows.
    }


def frame_delta(bands, quad):
    q = np.asarray(quad)
    cw = np.mean(q[[1, 2], 0] - q[[0, 3], 0]) / 16
    ch = np.mean(q[[3, 2], 1] - q[[0, 1], 1]) / 24
    dx = max(abs(bands[-1][0] - q[[0, 3], 0].mean()), abs(bands[0][2] - q[[1, 2], 0].mean())) / cw

    def edge(a, b, x):
        return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])

    dy = (
        max(
            max(abs(t - edge(q[0], q[1], (l + r) / 2)), abs(b - edge(q[3], q[2], (l + r) / 2)))
            for l, t, r, b in bands
        )
        / ch
    )
    return float(dx), float(dy)


def overhang(bands, quad):
    """How far the outer columns reach past the measured side rules, in small columns (0 if inside)."""
    q = np.asarray(quad)
    cw = np.mean(q[[1, 2], 0] - q[[0, 3], 0]) / 16
    return float(max(0, q[[0, 3], 0].mean() - bands[-1][0], bands[0][2] - q[[1, 2], 0].mean()) / cw)


def scan_original(image, *, rings=False):
    from scan_grid import band_boxes

    gray = np.asarray(image.convert("L"))
    w, h = image.size
    nh = round(h * 1130 / w)
    normalized = image.resize((1130, nh), Image.Resampling.BICUBIC)
    sx, sy = w / 1130, h / nh
    baseline = None
    try:
        with detection_scale(sx):
            baseline = cells(gray, band_boxes(gray, w, h))
    except ValueError:
        try:
            # The existing detector can recover faint native frames after downsampling.
            # Same order as the frozen evaluation: resize RGB first, then convert to gray.
            small = np.asarray(image.convert("RGB").resize((1130, nh), Image.Resampling.LANCZOS).convert("L"))
            baseline = cells(small, band_boxes(small, 1130, nh))
            baseline.update(width=w, height=h)
            baseline["bands"] = (np.asarray(baseline["bands"]) * [sx, sy, sx, sy]).tolist()
        except ValueError:
            pass
    hint = None
    if baseline:
        boxes = baseline["bands"]
        hint = [
            boxes[-1][0] / sx,
            float(np.mean([b[1] for b in boxes])) / sy,
            boxes[0][2] / sx,
            float(np.mean([b[3] for b in boxes])) / sy,
        ]
    evidence = find_frame(np.asarray(normalized.convert("L")), hint)
    quad = [[x * sx, y * sy] for x, y in evidence.pop("quad")]
    body_frame.validate_quad(quad, gray.shape)
    dx, dy = frame_delta(baseline["bands"], quad) if baseline else (float("inf"), float("inf"))
    repair_y = dy > 0.55
    # A baseline whose frame misses the measured rules vertically came from weak legacy
    # line evidence; its columns are no better, so a smaller horizontal gap is repaired too
    # (@1717: bottom 2.7 rows off, rightmost column 0.33 small column short of the rule).
    # Text never lies outside the inner rule: columns reaching past it into the margin or
    # the 版心 are repaired from a smaller gap (@1813: rightmost 0.40 small column outside).
    repair_x = dx > 0.55 or (repair_y and dx > 0.2) or (baseline and overhang(baseline["bands"], quad) > 0.3)
    frame = body_frame.BodyFrame(quad, "original-rules", "inner-rule", diagnostics=evidence)
    if repair_x or repair_y:
        with detection_scale(sx, frame_search=False):
            boxes = band_boxes(gray, w, h, prepared=frame)
        if baseline:
            for i, box in enumerate(boxes):
                for j in ([0, 2] if not repair_x else []) + ([1, 3] if not repair_y else []):
                    box[j] = baseline["bands"][i][j]
        grid = cells(gray, boxes)
    else:
        grid = baseline
    dx, dy = frame_delta(grid["bands"], quad)
    if dx > 0.65 or dy > 0.65:
        raise Reject(f"字格未覆盖实测版框（横向 {dx:.2f}、纵向 {dy:.2f} 格）")
    # A frame disagreement is repaired only when the resulting internal boundaries
    # pass the same ink/valley check. Dense pages no longer fail solely for disagreeing.
    scaled, bands, _ = image_at_detection_scale(image, grid)
    check = structure(scaled, bands)
    if repair_x and baseline:
        q = np.asarray(quad)
        crop = gray[
            max(0, round(q[:2, 1].mean() + h * 0.07)) : min(h, round(q[2:, 1].mean() - h * 0.07)),
            max(0, round(q[[0, 3], 0].mean())) : min(w, round(q[[1, 2], 0].mean())),
        ]
        profile = (crop < 140).mean(axis=0)
        window = max(3, round(sx * 11))
        coverage = float((np.convolve(profile, np.ones(window) / window, mode="same") > 0.05).mean())
        if coverage > 0.5 and check["paired_rows"] < 20:
            raise Reject("版框横向修正缺少平行小字列支持")
    if not check["reject_reason"]:
        large, additions = supplemental_large(scaled, bands, grid["large_rows"])
        if additions:
            grid["large_rows"] = large
    grid, diagnostics = refine(image, grid)
    if diagnostics["reject_reason"]:
        raise Reject(diagnostics["reject_reason"])
    # Sparse shifts must not move the outermost columns outside the measured frame.
    dx, dy = frame_delta(grid["bands"], quad)
    if dx > 0.65 or dy > 0.65:
        raise Reject("稀疏列调整后超出版框")
    frame.diagnostics.update(
        repaired_axes=("x" if repair_x else "") + ("y" if repair_y else ""),
        sparse_shifts=diagnostics["shifts"],
    )
    grid["frame"] = frame.public()
    if rings:
        scaled, bands, scale = image_at_detection_scale(image, grid)
        found = ocr_scan.detect_rings(scaled, bands, ocr_scan.load_ring_labels())
        for ring in found:
            ring["x"] /= scale[0]
            ring["y"] /= scale[1]
            ring["r"] /= (scale[0] + scale[1]) / 2
        grid["rings"] = found
    return grid
