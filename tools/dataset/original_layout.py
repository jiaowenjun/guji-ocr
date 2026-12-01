"""Original-only candidate: internal-boundary/layout checks and disconnected glyph evidence."""

import copy
import numpy as np, cv2
import ocr_scan as scan
from PIL import Image


def image_at_detection_scale(rgb, grid):
    ratio = 960 / (grid["bands"][0][2] - grid["bands"][-1][0])
    w = round(rgb.width * ratio)
    h = round(rgb.height * ratio)
    gray = np.array(rgb.convert("L").resize((w, h), Image.Resampling.BICUBIC))
    scale = [w / rgb.width, h / rgb.height, w / rgb.width, h / rgb.height]
    return (gray, np.array(grid["bands"]) * scale, scale)


def structure(gray, bands):
    bg = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 15)
    ink = ((gray < bg - 25) & (gray < 180)).astype(np.uint8)
    ch = np.median((bands[:, 3] - bands[:, 1]) / 24)
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((round(ch * 3), 1), np.uint8))
    clean = ink - rules
    features = []
    for bi, (l, t, r, b) in enumerate(bands):
        cw = (r - l) / 2
        ch = (b - t) / 24
        rowstats = []
        for row in range(24):
            (y0, y1) = (round(t + (row + 0.15) * ch), round(t + (row + 0.85) * ch))
            le = clean[y0:y1, round(l + 0.1 * cw) : round(l + 0.9 * cw)].mean()
            ri = clean[y0:y1, round(l + 1.1 * cw) : round(l + 1.9 * cw)].mean()
            mid = clean[y0:y1, round(l + 0.9 * cw) : round(l + 1.1 * cw)].mean()
            rowstats.append((float(le), float(ri), float(mid)))
        side = sum((max(le, ri) > 0.06 and mid < max(le, ri) * 0.35 for (le, ri, mid) in rowstats))
        paired = sum((min(le, ri) > 0.06 and mid < min(le, ri) * 0.35 for (le, ri, mid) in rowstats))
        centered = sum((mid > 0.12 and mid > min(le, ri) * 1.5 for (le, ri, mid) in rowstats))
        feature = {"band": bi, "side_rows": side, "paired_rows": paired, "centered_rows": centered}
        if bi < 7:
            x = round(l)
            reg = clean[round(t + 0.5 * ch) : round(b - 0.5 * ch)]
            profile = np.convolve(reg.mean(axis=0), np.ones(3) / 3, mode="same")
            xs = np.arange(max(0, round(l - 0.55 * cw)), min(gray.shape[1], round(l + 0.55 * cw)))
            cut = float(profile[x])
            low = float(profile[xs].min())
            clear = xs[profile[xs] <= low + max(0.008, cut * 0.12)]
            best = int(min(clear, key=lambda v: abs(v - l)))
            offset = (best - l) / cw
            feature.update(
                boundary_cut=cut,
                valley=low,
                valley_offset_cells=float(offset),
                conflict=bool(cut > 0.06 and low < cut * 0.45 and (abs(offset) > 0.25)),
            )
        features.append(feature)
    paired = sum((f["paired_rows"] for f in features))
    side = sum((f["side_rows"] for f in features))
    center = sum((f["centered_rows"] for f in features))
    conflicts = [f["band"] for f in features if f.get("conflict")]
    reason = None
    if len(conflicts) >= 2:
        reason = "internal boundaries cross sustained ink with displaced clear valleys"
    elif paired < 4 or (center > max(side, 24) and paired < 20):
        reason = "insufficient parallel small-text evidence for the standard body layout"
    return {
        "bands": features,
        "paired_rows": paired,
        "side_rows": side,
        "centered_rows": center,
        "conflicting_boundaries": conflicts,
        "reject_reason": reason,
    }


def _large_candidates(gray, bands, existing, opening):
    output = [set(x) for x in existing]
    evidence = []
    for bi, (l, t, r, b) in enumerate(bands):
        cw = (r - l) / 2
        ch = (b - t) / 24
        x0 = max(0, round(l + 0.1 * cw))
        x1 = min(gray.shape[1], round(r - 0.1 * cw))
        y0 = max(0, int(t))
        y1 = min(gray.shape[0], int(np.ceil(b)))
        ink = (gray[y0:y1, x0:x1] < 140).astype(np.uint8)
        lines = cv2.HoughLinesP(
            ink * 255,
            1,
            np.pi / 720,
            threshold=max(30, round(ch)),
            minLineLength=round(ch * 1.2),
            maxLineGap=max(1, round(ch * 0.04)),
        )
        if lines is not None:
            for xa, ya, xb, yb in lines.reshape(-1, 4):
                if abs(xb - xa) < abs(yb - ya) * 0.06 and (
                    abs(yb - ya) > ch * 2.5
                    or min((abs((xa + xb) / 2 + x0 - edge) for edge in (l, (l + r) / 2, r))) < cw * 0.18
                ):
                    cv2.line(ink, (int(xa), int(ya)), (int(xb), int(yb)), 0, 2)
        if opening:
            ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        (n, _, stats, _) = cv2.connectedComponentsWithStats(ink, 8)
        comp = [
            (x + x0, y + y0, x + x0 + w, y + y0 + h, area)
            for (x, y, w, h, area) in stats[1:]
            if area >= cw * ch * 0.035 and w > cw * 0.1 and (h > ch * 0.12)
        ]
        candidates = []
        for start in range(23):
            if output[bi] & {start, start + 1}:
                continue
            a = t + start * ch
            z = a + 2 * ch
            mid = a + ch
            center = (l + r) / 2
            middle = ink[max(0, round(mid - 0.25 * ch - y0)) : min(len(ink), round(mid + 0.25 * ch - y0))]
            if len(middle) < 5:
                continue
            middle_profile = middle.mean(axis=1)
            gap_support = float(
                np.convolve(
                    middle_profile, np.ones(max(2, round(ch * 0.1))) / max(2, round(ch * 0.1)), mode="valid"
                ).min()
            )
            if gap_support < 0.035:
                continue
            parts = [v for v in comp if v[1] >= a - 0.1 * ch and v[3] <= z + 0.1 * ch]
            cross = [
                v
                for v in parts
                if v[1] < mid - 0.2 * ch
                and v[3] > mid + 0.2 * ch
                and (v[3] - v[1] > 0.65 * ch)
                and (v[4] > 0.1 * cw * ch)
            ]
            if not cross:
                continue
            if any(
                (
                    v[1] < z - 0.2 * ch
                    and v[3] > a + 0.2 * ch
                    and (v[1] < a - 0.25 * ch or v[3] > z + 0.25 * ch)
                    for v in comp
                )
            ):
                continue
            if not parts:
                continue
            xlo = min((v[0] for v in parts))
            xhi = max((v[2] for v in parts))
            ylo = min((v[1] for v in parts))
            yhi = max((v[3] for v in parts))
            area = sum((v[4] for v in parts))
            if not (
                1.15 * cw < xhi - xlo < 1.85 * cw
                and 1.4 * ch < yhi - ylo < 2.1 * ch
                and (area > 0.35 * cw * ch)
            ):
                continue
            crossing_left = any(((v[0] + v[2]) / 2 < center - cw * 0.1 for v in cross))
            crossing_right = any(((v[0] + v[2]) / 2 > center + cw * 0.1 for v in cross))
            tall = [v for v in cross if v[3] - v[1] >= 1.3 * ch and v[4] > 0.2 * cw * ch]
            opposite = any(
                (
                    (v[0] + v[2] - 2 * center) * (w[0] + w[2] - 2 * center) < 0 and w[4] > 0.1 * cw * ch
                    for v in tall
                    for w in parts
                )
            )
            if not (crossing_left and crossing_right or opposite):
                continue
            candidates.append((area, start, [xlo, ylo, xhi, yhi], gap_support))
        for area, start, bbox, gap_support in sorted(candidates, reverse=True):
            if output[bi] & {start, start + 1}:
                continue
            output[bi].update([start, start + 1])
            evidence.append(
                {
                    "band": bi,
                    "start": start,
                    "bbox": [int(v) for v in bbox],
                    "area": int(area),
                    "gap_support": gap_support,
                    "reason": "disconnected parts cross the small-row boundary",
                }
            )
    return ([sorted(x) for x in output], evidence)


def supplemental_large(gray, bands, existing):
    (opened, clean_evidence) = _large_candidates(gray, bands, existing, True)
    (_, raw_evidence) = _large_candidates(gray, bands, existing, False)
    result = [set(x) for x in opened]
    evidence = clean_evidence[:]
    for ev in raw_evidence:
        (bi, start) = (ev["band"], ev["start"])
        if ev["gap_support"] >= 0.16 and (not result[bi] & {start, start + 1}):
            result[bi].update([start, start + 1])
            evidence.append({**ev, "reason": "strong ink crossing after thin-rule removal"})
    return ([sorted(x) for x in result], evidence)


def small_evidence(im, g):
    features = []
    for bi, (l, t, r, b) in enumerate(g["bands"]):
        gray = np.asarray(
            im.crop((round(l), round(t), round(r), round(b)))
            .convert("L")
            .resize((120, 1560), Image.Resampling.BICUBIC)
        )
        box = [0, 0, 120, 1560]
        pr = scan.protected_rows(gray, [box])[0]
        bg = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 15)
        ink = ((gray < 140) & (gray < bg - 25)).astype(np.uint8)
        rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((143, 1), np.uint8))
        rules = cv2.dilate(rules, np.ones((3, 3), np.uint8))
        ink[rules > 0] = 0
        per = [[], []]
        stats = []
        for row in range(24):
            cells = []
            for col in range(2):
                cell = ink[round((row + 0.12) * 65) : round((row + 0.88) * 65), col * 60 + 7 : col * 60 + 53]
                mid = ink[round((row + 0.12) * 65) : round((row + 0.88) * 65), 55:65].mean()
                evidence = bool(
                    row not in pr["large"]
                    and row not in pr["centered"]
                    and (cell.mean() > 0.055)
                    and (mid < cell.mean() * 0.45)
                    and scan._has_ink_stroke(cell)
                )
                per[col].append(evidence)
                cells.append((round(float(cell.mean()), 3), round(float(mid), 3), evidence))
            stats.append(cells)

        def longest(xs):
            best = run = 0
            for x in xs:
                run = run + 1 if x else 0
                best = max(best, run)
            return best

        features.append(
            {
                "band": bi,
                "small_cells": sum(map(sum, per)),
                "runs": list(map(longest, per)),
                "large": pr["large"],
                "centered": pr["centered"],
                "rows": stats,
            }
        )
    return features


def norm_band(im, box):
    (l, t, r, b) = box
    return np.asarray(
        im.crop((round(l), round(t), round(r), round(b)))
        .convert("L")
        .resize((120, 1560), Image.Resampling.BICUBIC)
    )


def active_bands(im, g):
    out = []
    for i, b in enumerate(g["bands"]):
        a = norm_band(im, b)
        bg = cv2.GaussianBlur(a.astype(np.float32), (0, 0), 15)
        ink = ((a < 140) & (a < bg - 25)).astype(np.uint8)
        rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((143, 1), np.uint8))
        ink[cv2.dilate(rules, np.ones((3, 3), np.uint8)) > 0] = 0
        if ink.mean() > 0.018:
            out.append(i)
    return out


def refine(im, grid):
    g = copy.deepcopy(grid)
    active = active_bands(im, g)
    sparse = len(active) <= 3
    changes = []
    fs = small_evidence(im, g)
    if sparse:
        for i in active:
            origin = fs[i]
            score = origin["small_cells"] + 2 * max(origin["runs"])
            (l, t, r, b) = g["bands"][i]
            cw = (r - l) / 2
            options = []
            for shift in [-0.3, -0.2, -0.1, 0.1, 0.2, 0.3]:
                box = [l + shift * cw, t, r + shift * cw, b]
                if box[0] < 0 or box[2] > im.width:
                    continue
                f = small_evidence(im, {"bands": [box]})[0]
                sc = f["small_cells"] + 2 * max(f["runs"])
                if (
                    f["small_cells"] >= max(8, origin["small_cells"] + 5)
                    and max(f["runs"]) >= 3
                    and (sc >= max(12, score * 1.5))
                ):
                    options.append((sc, shift, box, f))
            if options:
                best = max((x[0] for x in options))
                (sc, shift, box, f) = min((x for x in options if x[0] >= best - 2), key=lambda x: abs(x[1]))
                g["bands"][i] = box
                fs[i] = {**f, "band": i}
                changes.append(
                    {
                        "band": i,
                        "shift_cells": shift,
                        "before_small_cells": origin["small_cells"],
                        "after_small_cells": f["small_cells"],
                    }
                )
        if changes:
            pr = scan.protected_rows(np.asarray(im.convert("L")), g["bands"])
            g["large_rows"] = [x["large"] for x in pr]
            g["centered_rows"] = [x["centered"] for x in pr]
            (a, bs, _) = image_at_detection_scale(im, g)
            (g["large_rows"], _) = supplemental_large(a, bs, g["large_rows"])
        for i in active:
            native = set(g["large_rows"][i])
            candidate = set(fs[i]["large"])
            extra = candidate - native
            for start in sorted(extra):
                if start + 1 in extra and (not native & {start, start + 1}):
                    native.update([start, start + 1])
                    extra -= {start, start + 1}
            g["large_rows"][i] = sorted(native)
    # Every page: native cells with flecks and crossing rules discounted, united with the
    # same test on a site-scale band (resampling also smooths paper texture).
    prot = [{"large": g["large_rows"][i], "centered": g["centered_rows"][i]} for i in range(8)]
    native = scan.detect_blank_cells(np.asarray(im.convert("L")), g["bands"], prot, speckle=True, long_rules=True)
    blank = {(x["band"], x["col"], x["row"]) for x in native}
    for i, b in enumerate(g["bands"]):
        for x in scan.detect_blank_cells(norm_band(im, b), [[0, 0, 120, 1560]], [prot[i]]):
            blank.add((i, x["col"], x["row"]))
    if sparse:
        for i, f in enumerate(fs):
            if i not in active and f["small_cells"] <= 1 and (not f["large"]) and (not f["centered"]):
                protected = set(g["large_rows"][i]) | set(g["centered_rows"][i])
                blank.update(((i, c, r) for c in range(2) for r in range(24) if r not in protected))
    g["blank_cells"] = [{"band": i, "col": c, "row": r} for (i, c, r) in sorted(blank)]
    (a, bs, _) = image_at_detection_scale(im, g)
    st = structure(a, bs)
    total = sum((f["small_cells"] for f in fs))
    run = max((max(f["runs"]) for f in fs))
    reason = None
    if len(st["conflicting_boundaries"]) >= 2:
        reason = "internal boundaries cross sustained ink with displaced clear valleys"
    elif total < 6 or run < 2:
        reason = "no coherent small-text sequence after excluding large glyphs and page rules"
    return (
        g,
        {
            "active_bands": active,
            "sparse": sparse,
            "shifts": changes,
            "small_cells": total,
            "longest_small_run": run,
            "features": fs,
            "internal_check": st,
            "reject_reason": reason,
        },
    )
