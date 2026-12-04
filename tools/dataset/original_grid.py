"""Native pages_original geometry, reusing the site-image grid/cell/ring detectors.

No site pixels, annotations or OCR predictions are inputs. The extra frame check
excludes paper edges; sparse refinements operate at the existing glyph scale.
"""

from contextlib import contextmanager

import cv2
import numpy as np
from PIL import Image

import body_frame
import ocr_scan
import original_frame
from original_frame import find_frame, Reject
from original_layout import image_at_detection_scale, refine, small_evidence, structure, supplemental_large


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


def inset(bands, quad):
    """How far the outer columns fall short of the measured side rules, in small columns (0 if they reach)."""
    q = np.asarray(quad)
    cw = np.mean(q[[1, 2], 0] - q[[0, 3], 0]) / 16
    return float(max(0, bands[-1][0] - q[[0, 3], 0].mean(), q[[1, 2], 0].mean() - bands[0][2]) / cw)


RULE_TILT = 0.02


def rule_tilt(quad):
    """How far the frame's two side rules differ in slope (dx per pixel of height). Both are cut on one
    block: paper tilt moves them together, and warp beside the 版心 leans one of them by 0.0136 at most
    in the frames checked (@2274). The edge of the shadow there, taken for a rule when the real one is
    too faint, leans further (@2958: left -0.0336 against right -0.0005, the top left corner 77px right
    of the bottom one; @2956 0.0226, @2412 0.0211)."""
    q = np.asarray(quad)
    return float(abs((q[3][0] - q[0][0]) / (q[3][1] - q[0][1]) - (q[2][0] - q[1][0]) / (q[2][1] - q[1][1])))


def frame_lattice(dark, quad, ratio):
    """The column lines the repair path fits inside a measured frame: eight boxes, rightmost first,
    and how many of the 17 lines sit on ink valleys."""
    frame = body_frame.BodyFrame(quad, "original-rules", "inner-rule")
    with detection_scale(ratio, frame_search=False):
        detected = body_frame.grid_from_frame(dark, frame)
    return (
        [[m["x1"], m["y1"], m["x2"], m["y2"]] for m in detected["majors"]],
        int(detected["lines_evidence"].split("/")[0]),
    )


def reaches_rules(boxes, quad):
    """Whether fitted outer lines land on the measured side rules, within 0.12 small column: the text
    fills this frame, so it is the inner rule rather than a thick outer one."""
    q = np.asarray(quad)
    pitch = np.mean(q[[1, 2], 0] - q[[0, 3], 0]) / 16
    return bool(
        abs(boxes[0][2] - q[[1, 2], 0].mean()) <= 0.12 * pitch
        and abs(q[[0, 3], 0].mean() - boxes[-1][0]) <= 0.12 * pitch
    )


def rank_frames(image, dark, frames, sx, sy):
    """Column-line evidence for frames in normalized coordinates: for each, how many of the 17
    lines fitted inside it sit on ink valleys and whether they reach its rules with clear column
    boundaries: (lines, clear, frame)."""
    ranked = []
    for frame in frames:
        quad = [[x * sx, y * sy] for x, y in original_frame.corners(frame)]
        try:
            body_frame.validate_quad(quad, dark.shape)
        except ValueError:
            continue
        fitted, found = frame_lattice(dark, quad, sx)
        clear = reaches_rules(fitted, quad) and not boundary_structure(image, fitted)["reject_reason"]
        ranked.append((found, clear, frame))
    return ranked


def decisive_frame(ranked):
    """The frame with clearly the most lines among those that reach their rules with clear column
    boundaries: at least 10 lines and 4 more than the next eligible one, else None."""
    eligible = sorted(((n, f) for n, ok, f in ranked if ok), key=lambda item: -item[0])
    runner_up = eligible[1][0] if len(eligible) > 1 else 0
    if not eligible or eligible[0][0] < 10 or eligible[0][0] < runner_up + 4:
        return None
    return eligible[0]


def settle_competing(image, dark, detail, sx, sy, error):
    """Frames that disagreed with no usable grid to arbitrate (@2160: the rule beside the 版心 and
    the column separator one small column in each made a frame with scores within 0.12, and the
    downsampled baseline lay two rows off). The text decides: the 17 column lines are fitted in
    every competing frame; the one where clearly the most sit on ink valleys, reaching its rules
    with clear column boundaries, is kept. Re-raises the detector's rejection otherwise."""
    ranked = rank_frames(image, dark, detail.get("competing", []), sx, sy)
    best = decisive_frame(ranked)
    if best is None:
        raise error
    found, frame = best
    evidence = original_frame.frame_evidence(frame, detail["mask_mode"], len(detail["competing"]))
    # Eligible frames first, most lines first: the winner leads.
    evidence["settled"] = {
        "valley_lines": [
            [round(f["left"]["x"]), round(f["right"]["x"]), n, ok]
            for n, ok, f in sorted(ranked, key=lambda item: (not item[1], -item[0]))
        ]
    }
    detail.update(best=frame, top_bundle=frame["top_bundle"], bottom_bundle=frame["bottom_bundle"])
    return evidence


def rescue_frame(image, dark, normalized, evidence, detail, sx, sy):
    """The grid built inside the chosen frame failed the ink/valley check, and the frame may be the
    one that is wrong (@481: the right rule lies in the shadow at the paper's edge, and the frame
    runs 0.76 small column past the baseline's rightmost column). The other frames on the same top and bottom rules are
    ranked by column-line evidence; a decisive one replaces the chosen frame. Returns its evidence
    with a ``rescued`` record, else None."""
    best = detail.get("best")
    if not best:
        return None
    others = [
        f
        for f in original_frame.alternate_frames(normalized, detail)
        if max(abs(f["left"]["x"] - best["left"]["x"]), abs(f["right"]["x"] - best["right"]["x"])) > 3
    ]
    ranked = rank_frames(image, dark, others, sx, sy)
    winner = decisive_frame(ranked)
    if winner is None:
        return None
    found, frame = winner
    evidence = original_frame.frame_evidence(frame, detail["mask_mode"], evidence["candidates"])
    evidence["rescued"] = {
        "valley_lines": [
            [round(f["left"]["x"]), round(f["right"]["x"]), n, ok]
            for n, ok, f in sorted(ranked, key=lambda item: (not item[1], -item[0]))
        ]
    }
    detail.update(best=frame, top_bundle=frame["top_bundle"], bottom_bundle=frame["bottom_bundle"])
    return evidence


def boundary_structure(image, boxes):
    """Rows whose two half cells both carry small text with a clear boundary between them."""
    return structure(*image_at_detection_scale(image, {"bands": boxes})[:2])


def text_beyond_grid(dark, bands, quad):
    """Density of text, rules and separators left out, between an inset baseline's outer line and the
    measured rule on the side that falls short. A baseline cutting into a column leaves the rest of
    that column there (@2459: the last column, 0.37 small column); a baseline that is right leaves a
    blank margin however many lines lie beyond it (38 cached pages: a thick outer rule beside the thin
    inner one the baseline reaches). 0 when both sides reach their rule."""
    q = np.asarray(quad)
    left, right = q[[0, 3], 0].mean(), q[[1, 2], 0].mean()
    top, bottom = q[:2, 1].mean(), q[2:, 1].mean()
    pitch = (right - left) / 16
    y0, y1 = top + 0.07 * (bottom - top), bottom - 0.07 * (bottom - top)
    strips = []
    if (bands[-1][0] - left) / pitch > 0.2:
        strips.append((left, bands[-1][0] - 4))
    if (right - bands[0][2]) / pitch > 0.2:
        strips.append((bands[0][2] + 4, right))
    best = 0.0
    for x0, x1 in strips:
        strip = (dark[int(round(y0)) : int(round(y1)), int(round(x0)) : int(round(x1))] > 0).astype(np.uint8)
        if strip.shape[1] < 3:
            continue
        count, labels, stats, _ = cv2.connectedComponentsWithStats(strip, connectivity=8)
        keep = np.ones(count, bool)
        keep[0] = False
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if h >= 150 or (h >= 60 and w <= 4):
                keep[i] = False
        text = keep[labels]
        if text.any(axis=1).mean() >= 0.5:
            best = max(best, float(text.mean()))
    return best


def valley_lines(located):
    """How many of a legacy baseline's 17 lines sit on ink valleys; None without a measurement."""
    evidence = str(located.get("diagnostics", {}).get("lines_evidence", ""))
    return int(evidence.split("/")[0]) if "/" in evidence else None


def reselect_frame(image, dark, normalized, quad, evidence, detail, boxes, lines, sx, sy):
    """A frame whose own column lines find little valley support may have taken one side rule from
    a broken line inside the text (@1934: the contrast mask has no rule beside the 版心 and used a
    dashed column boundary one small column in, so 16 slots were fitted into 15 columns and the
    first column had no cells). Replace it by the frame one small column wider on one side, from
    either ink mask, whose lines find clearly more support, reach its rules and keep the column
    boundaries clear. Returns the new quad, else None.
    """
    if lines > 6 or not detail:
        return None
    q = np.asarray(quad)
    left, right = q[[0, 3], 0].mean(), q[[1, 2], 0].mean()
    pitch = (right - left) / 16
    current = boundary_structure(image, boxes)
    best = None
    for frame in original_frame.alternate_frames(normalized, detail):
        moved = [[x * sx, y * sy] for x, y in frame["quad"]]
        a = np.asarray(moved)
        outward = (left - a[[0, 3], 0].mean(), a[[1, 2], 0].mean() - right) / pitch
        if not (
            0.5 <= outward[0] <= 1.5 and abs(outward[1]) < 0.2
            or 0.5 <= outward[1] <= 1.5 and abs(outward[0]) < 0.2
        ):
            continue
        try:
            body_frame.validate_quad(moved, dark.shape)
        except ValueError:
            continue
        fitted, found = frame_lattice(dark, moved, sx)
        if found < lines + 5 or not reaches_rules(fitted, moved):
            continue
        check = boundary_structure(image, fitted)
        if check["reject_reason"] or check["paired_rows"] < current["paired_rows"] + 20:
            continue
        if best is None or found > best[2]:
            best = (moved, frame, found)
    if best is None:
        return None
    moved, frame, found = best
    a = np.asarray(moved)
    evidence.update(
        aspect=frame["aspect"],
        score=frame["score"],
        horizontal_support=frame["horizontal_support"],
        vertical_support=[frame["left"]["support"], frame["right"]["support"]],
        reselected={
            "side_rules": [[float(left), float(right)], [float(a[[0, 3], 0].mean()), float(a[[1, 2], 0].mean())]],
            "valley_lines": [lines, found],
        },
    )
    return moved


class NoSmallText(Exception):
    """A page without small text to align (a blank leaf, an endpaper, a cover, a 部封面): a finding,
    not a failure. scan_original reports it as a result so that it is cached like a grid."""


def no_small_text(image, reason):
    """The result for a page without small text: no bands and nothing to align."""
    return {
        "ok": True,
        "kind": "no_small_text",
        "reason": reason,
        "width": image.width,
        "height": image.height,
        "bands": [],
        "blank_cells": [],
        "large_rows": [],
        "centered_rows": [],
        "rings": [],
    }


def unframed_page(gray):
    """Why a page without a frame has no text to grid: an endpaper carries no ink in the centre of
    the page (blank), a cover is dark paper with a title slip. None when it is neither."""
    height, width = gray.shape
    centre = gray[int(height * 0.06) : int(height * 0.94), int(width * 0.08) : int(width * 0.92)]
    if (centre < 110).mean() < 0.001:
        return "blank"
    if (centre < 140).mean() > 0.5:
        return "cover"
    return None


def dense_small_text(normalized_gray):
    """Whether the page carries small text in quantity, whatever grid was fitted on it: pieces of ink
    the size of a small character's stroke, counted in the centre of the normalized page. A 部封面
    has at most a few hundred (@1460: 326), a text page a thousand and more (@2995: 1398); 700 lies
    between. The grid fitted on a text page can be so wrong that it shows but a dozen small cells
    (@3072: 13 inside a frame whose left rule stands in the first column, 1929 strokes on the page)."""
    height, width = normalized_gray.shape
    centre = normalized_gray[int(height * 0.06) : int(height * 0.94), int(width * 0.08) : int(width * 0.92)]
    _, _, stats, _ = cv2.connectedComponentsWithStats((centre < 120).astype(np.uint8), connectivity=8)
    heights, widths = stats[1:, cv2.CC_STAT_HEIGHT], stats[1:, cv2.CC_STAT_WIDTH]
    strokes = int(((heights >= 3) & (heights <= 40) & (widths >= 2) & (widths <= 40)).sum())
    return strokes > 700


def small_text_weak(image, grid, normalized_gray):
    """Whether a grid meets no small text to align: fewer than six small cells in all eight bands or
    no run of two (the final gate's own measure), or a 部封面, whose large title reads as a dozen
    small cells in runs in bands that carry large rows of their own: strokes of the title in at
    least three bands beside fewer than thirty small cells (@1154: 12 small cells, large rows in six
    bands; @556: 14 and eight). A short text page keeps its large rows to the first column or two
    (@1406: 18 small cells, large rows in one band). A page dense with small text is never weak."""
    if dense_small_text(normalized_gray):
        return False
    features = small_evidence(image, grid)
    small = sum(f["small_cells"] for f in features)
    titled = sum(1 for rows in grid["large_rows"] if rows)
    return small < 6 or max(max(f["runs"]) for f in features) < 2 or (small < 30 and titled >= 3)


def scan_original(image, *, rings=False):
    try:
        return _scan_original(image, rings=rings)
    except NoSmallText as page:
        return no_small_text(image, str(page))


def _scan_original(image, *, rings=False):
    from scan_grid import band_boxes

    gray = np.asarray(image.convert("L"))
    w, h = image.size
    nh = round(h * 1130 / w)
    normalized = image.resize((1130, nh), Image.Resampling.BICUBIC)
    sx, sy = w / 1130, h / nh
    dark = (gray < ocr_scan.segmentation.DARK_THR).astype(float)
    baseline, located = None, {}
    try:
        with detection_scale(sx):
            baseline = cells(gray, band_boxes(gray, w, h, frame_out=located))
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
    normalized_gray = np.asarray(normalized.convert("L"))
    def reject(grid, reason):
        # A blank leaf or a 部封面 has no small text to align whatever check stops it (@1399:
        # bleed-through read as four small cells; @792: strokes of the title read as five; @1154:
        # twelve beside 31 large rows, stopped one check earlier). With small text present the
        # rejection stands.
        # A page dense with small text is never taken for one without, whatever its grid shows (@3072).
        if small_text_weak(image, grid, normalized_gray):
            raise NoSmallText(reason)
        raise Reject(reason)

    def assemble(quad, evidence, fitted, lines, keep_columns=False, moved=False):
        dx, dy = frame_delta(baseline["bands"], quad) if baseline else (float("inf"), float("inf"))
        repair_y = dy > 0.55
        # A baseline whose frame misses the measured rules vertically came from weak legacy
        # line evidence; its columns are no better, so a smaller horizontal gap is repaired too
        # (@1717: bottom 2.7 rows off, rightmost column 0.33 small column short of the rule).
        # Text never lies outside the inner rule: columns reaching past it into the margin or
        # the 版心 are repaired from a smaller gap (@1813: rightmost 0.40 small column outside).
        repair_x = dx > 0.55 or (repair_y and dx > 0.2) or (baseline and overhang(baseline["bands"], quad) > 0.3)
        baseline_lines = valley_lines(located)
        if (
            baseline
            and not repair_x
            and baseline_lines is not None
            and inset(baseline["bands"], quad) > 0.2
            and reaches_rules(fitted, quad)
        ):
            # The legacy fit is bounded by the block its frame finder saw; a side rule tilted past the
            # fixed-row projection leaves the text edge as that bound and every line drifts further from
            # its column (@1933: right rule tilted 11px, 9/17 lines on valleys, rightmost 0.22 small
            # column short). Only a frame fit that reaches both rules with clearly more support
            # displaces a vertically sound baseline: one stopping short of a rule sits on an outer
            # (@1717's geometry). Where the columns are dense the valleys say nothing either way (@2459:
            # 7 and 7), and the text decides: a baseline whose outer line cuts into a column leaves the rest
            # of the column between itself and the rule.
            beyond = text_beyond_grid(dark, baseline["bands"], quad) if lines >= baseline_lines - 1 else 0.0
            if lines >= baseline_lines + 4 or beyond >= 0.08:
                repair_x = True
                evidence["lattice"] = {
                    "inset": round(inset(baseline["bands"], quad), 3),
                    "valley_lines": [baseline_lines, lines],
                }
                if lines < baseline_lines + 4:
                    evidence["lattice"]["text"] = beyond
        if moved:
            # The baseline's horizontal verdict was passed against the frame just replaced.
            repair_x = True
        if not keep_columns and repair_x and not moved and baseline and rule_tilt(quad) > RULE_TILT:
            # The frame's side rules are not parallel, so it is not the printed frame (@2958: the rule
            # beside the 版心 is a dashed line fainter than any contrast mask, and the absolute mask
            # offers the tilted edge of the shadow 0.56 small column outside the columns, which are
            # right, 12 of 17 lines on valleys). Its horizontal verdict is void before the columns are
            # refitted inside it: a grid refitted there may pass every ink check with each line beside
            # its column. The caller rescues: a decisive alternative frame, else the baseline's columns;
            # a page without small text meets its own gates there and is reported in its own words.
            raise Reject("版框两侧框线不平行，不能据此横向修正")
        if keep_columns:
            # The frame's own lines found no valley to stand on: it cannot overrule the baseline's columns.
            repair_x = False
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
        if not keep_columns:
            dx, dy = frame_delta(grid["bands"], quad)
            if dx > 0.65 or dy > 0.65:
                reject(grid, f"字格未覆盖实测版框（横向 {dx:.2f}、纵向 {dy:.2f} 格）")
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
                reject(grid, "版框横向修正缺少平行小字列支持")
        if not check["reject_reason"]:
            large, additions = supplemental_large(scaled, bands, grid["large_rows"])
            if additions:
                grid["large_rows"] = large
        grid, diagnostics = refine(image, grid)
        if diagnostics["reject_reason"]:
            reject(grid, diagnostics["reject_reason"])
        # Sparse shifts must not move the outermost columns outside the measured frame.
        if not keep_columns:
            dx, dy = frame_delta(grid["bands"], quad)
            if dx > 0.65 or dy > 0.65:
                reject(grid, "稀疏列调整后超出版框")
        frame.diagnostics.update(
            repaired_axes=("x" if repair_x else "") + ("y" if repair_y else ""),
            sparse_shifts=diagnostics["shifts"],
        )
        return frame, grid

    def measured():
        """The grid built on the measured frame, with its rescues; raises Reject when none holds."""
        detail = {}
        try:
            evidence = find_frame(normalized_gray, hint, detail)
        except Reject as error:
            try:
                evidence = settle_competing(image, dark, detail, sx, sy, error)
            except Reject:
                # No frame at all: an endpaper or a cover has no small text either way.
                unframed = unframed_page(gray)
                if unframed is None:
                    raise
                raise NoSmallText(f"no frame: {unframed}") from error
        quad = [[x * sx, y * sy] for x, y in evidence.pop("quad")]
        body_frame.validate_quad(quad, gray.shape)
        fitted, lines = frame_lattice(dark, quad, sx)
        moved = reselect_frame(
            image, dark, normalized_gray, quad, evidence, detail, fitted, lines, sx, sy
        )
        if moved:
            quad = moved
            body_frame.validate_quad(quad, gray.shape)
            fitted, lines = frame_lattice(dark, quad, sx)

        try:
            frame, grid = assemble(quad, evidence, fitted, lines, False, bool(moved))
        except Reject:
            # The frame may be the one that is wrong. A rule beside the 版心 lost in the spine's
            # shadow leaves the absolute mask's edge of the shadow in its place, and a thick outer
            # rule outscores the thin inner one (@522, @1434: the frame begins 0.60 and 0.62 small
            # columns outside the baseline's columns, which are right: 14 and 12 of their 17 lines
            # on valleys; @481: the frame ends 0.76 past them). The disagreement made the pipeline
            # refit the baseline inside the wrong frame. A frame decisive by column-line evidence
            # replaces the chosen one; else a baseline with many lines keeps its columns when the
            # frame's fit finds few. Both run only where the page would otherwise be rejected: by its
            # gates, or by a frame whose side rules are not parallel.
            rescued = rescue_frame(image, dark, normalized_gray, evidence, detail, sx, sy)
            if rescued:
                evidence = rescued
                quad = [[x * sx, y * sy] for x, y in evidence.pop("quad")]
                body_frame.validate_quad(quad, gray.shape)
                fitted, lines = frame_lattice(dark, quad, sx)
                frame, grid = assemble(quad, evidence, fitted, lines, False, bool(moved))
            elif baseline and (rule_tilt(quad) > RULE_TILT or (lines <= 6 and (valley_lines(located) or 0) >= 10)):
                evidence["rescued"] = {
                    "kept_baseline": [lines, valley_lines(located)],
                    "frame_gap": round(frame_delta(baseline["bands"], quad)[0], 3),
                }
                if rule_tilt(quad) > RULE_TILT:
                    evidence["rescued"]["rule_tilt"] = round(rule_tilt(quad), 4)
                frame, grid = assemble(quad, evidence, fitted, lines, keep_columns=True)
            else:
                # No frame decides: the caller may still fall back to the baseline's columns.
                raise
        return frame, grid

    def baseline_only(error):
        """The measured frame is wrong, weak or missing altogether and no other frame is decisive:
        the legacy baseline's columns stand on their own, held by assemble() to the same ink and
        small-text checks as any grid (@3075 has no frame at all; @3080, @3088 and @3118: the frame's
        fit found no valley to stand on and the baseline's own lines are too few to keep it by
        evidence). Without a baseline the rejection stands."""
        if not baseline:
            raise error
        boxes = baseline["bands"]
        top, bottom = float(np.mean([b[1] for b in boxes])), float(np.mean([b[3] for b in boxes]))
        quad = [[boxes[-1][0], top], [boxes[0][2], top], [boxes[0][2], bottom], [boxes[-1][0], bottom]]
        body_frame.validate_quad(quad, gray.shape)
        evidence = {
            "mask_mode": "baseline",
            "rescued": {"baseline_only": valley_lines(located), "frame_rejected": str(error)},
        }
        return assemble(quad, evidence, [], 0, keep_columns=True)

    try:
        frame, grid = measured()
    except Reject as error:
        frame, grid = baseline_only(error)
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
