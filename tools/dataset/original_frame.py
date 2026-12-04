"""Original-image body frame detector. No page IDs, site geometry or gold.
Normalized width 1130; long narrow ink ridges, local contrast then absolute fallback.
"""

import cv2, numpy as np


class Reject(ValueError):
    pass


# A double rule's thin line lies 8-18px inside its thick one (@1155, @1995: printed right against it,
# @2686: 10px off); the two maxima of one thick rule 2-5px apart. 6-24px tells the lines of one bundle.
INNER_MIN, INNER_MAX = 6, 24
# A thin rule's ridge run is at most nine positions, a thick one's eleven to nineteen.
THIN_RUN, THICK_RUN = 9, 19
# No printed top or bottom rule of 490 frames scores below 0.60; a line of text (@3075: 0.52, a run of
# 38) and the shade of a page's edge (@1812: 0.51, 53; @3190: 0.51, 43) do, and run longer than any rule.
RULE_SCORE = 0.6


def printed(line):
    """Whether a ridge line is a printed rule: narrow (a thin rule's run is at most nine positions, a thick
    one's at most nineteen) or strong. A line of unknown extent is judged by its score alone."""
    return line.get("extent", THICK_RUN + 1) <= THICK_RUN or line.get("score", 0.0) >= RULE_SCORE


def groups(values, gap):
    out = []
    for v in sorted(values):
        if not out or v - out[-1][-1] > gap:
            out.append([])
        out[-1].append(v)
    return out


def sample(mask, a, b, coords, vertical, off=0):
    pos = np.rint(a * coords + b + off).astype(int)
    if vertical:
        valid = (pos >= 0) & (pos < mask.shape[1])
        vals = mask[coords[valid], pos[valid]]
    else:
        valid = (pos >= 0) & (pos < mask.shape[0])
        vals = mask[pos[valid], coords[valid]]
    return float(vals.mean()) if valid.mean() > 0.95 else 1.0


def ink_mask(gray, mode, delta=18):
    """Ink by absolute threshold, or by local contrast: darker than the blurred background by delta levels."""
    if mode == "absolute":
        return (gray < 160).astype(np.uint8)
    background = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 15)
    return ((gray.astype(np.float32) < background - delta) & (gray < 200)).astype(np.uint8)


def ridge_lines(mask, lo, hi, vertical, core_width=3, weakest=0.3, dense=False):
    """Enumerate long narrow ink strokes by vectorized slope search, including broken/faint lines.

    core_width is the across-line tolerance of the core trace; flanks stay on the raw mask.
    weakest is the floor for a vertical rule's faintest quarter. dense lets a vertical trace covered
    in every quarter stand in for a long unbroken run (a faint rule beside the 版心).
    """
    n = mask.shape[1 if vertical else 0]
    coords = np.arange(round(lo), round(hi), 3)
    center = float(coords.mean())
    pos = np.arange(n)
    best = np.full(n, -10.0)
    aa = np.zeros(n)
    cores = np.zeros(n)
    f1 = np.ones(n)
    f2 = np.ones(n)
    coremask = cv2.dilate(mask, np.ones((1, core_width) if vertical else (core_width, 1), np.uint8))
    slope_max = 0.035 if vertical else 0.08
    slopes = np.arange(-slope_max, slope_max + 0.0001, 0.0015)
    if not vertical:
        # Paths steeper than 0.07 hop from one rule to the next (@1134: slope -0.08 to -0.074 across the
        # thick bottom rule, core 0.65 against 0.96 for the thin rule above it) and are the window's own
        # artifact, not a rule: the steepest printed rule of every third page leans 0.05.
        slopes = slopes[np.abs(slopes) < 0.07]
    for a in slopes:
        p = pos[None, :] + np.rint((coords - center) * a).astype(int)[:, None]
        p = np.clip(p, 0, n - 1)
        sampled = mask[coords[:, None], p] if vertical else mask[p, coords[:, None]]
        prof = sampled.mean(axis=0)
        raw_prof = prof.copy()
        fl1 = np.minimum.reduce([np.roll(prof, k) for k in (20, 24, 28)])
        fl2 = np.minimum.reduce([np.roll(prof, -k) for k in (20, 24, 28)])
        core_sample = coremask[coords[:, None], p] if vertical else coremask[p, coords[:, None]]
        prof = core_sample.mean(axis=0)
        good = (prof >= 0.65) & (np.minimum(fl1, fl2) < 0.45) & (np.maximum(fl1, fl2) < 0.7)
        good[:20] = False
        good[-20:] = False
        if vertical:
            good[round(n * 0.24) : round(n * 0.75)] = False
        else:
            good[: round(n * 0.06)] = False
            good[round(n * 0.945) :] = False
            good[round(n * 0.45) : round(n * 0.65)] = False
        score = prof + 0.2 * raw_prof - 0.6 * (fl1 + fl2)
        update = good & (score > best)
        best[update] = score[update]
        aa[update] = a
        cores[update] = prof[update]
        f1[update] = fl1[update]
        f2[update] = fl2[update]
    idx = np.flatnonzero(best > -0.5)
    out = []
    for group in groups(idx, 3):
        strongest = max(group, key=lambda g: (best[g], -g))
        peaks = ridge_peaks(group, best)
        # where each line's own run of positions ends: the lowest score between two neighbouring lines
        cuts = [0]
        for first, second in zip(peaks, peaks[1:]):
            cuts.append(min((k for k, g in enumerate(group) if first < g < second), key=lambda k: best[group[k]]))
        cuts.append(len(group))
        for j, start, stop in zip(peaks, cuts, cuts[1:]):
            path = np.clip(j + np.rint((coords - center) * aa[j]).astype(int), 0, n - 1)
            trace = (coremask[coords, path] if vertical else coremask[path, coords]) > 0
            changes = np.flatnonzero(np.diff(np.r_[False, trace, False].astype(int)))
            longest = max(changes[1::2] - changes[::2], default=0) * 3
            # Every quarter must carry the rule, but one quarter may be faint (worn stretch
            # of a dashed inner rule): three quarters >= 0.45, the weakest >= `weakest`.
            quarters = sorted(part.mean() for part in np.array_split(trace, 4))
            # A faint rule in the shadow beside the 版心 comes out as a dense dashed trace (@2169: longest
            # run 81px against the 84 required, yet 0.82 covered and every quarter above 0.7). Only the
            # retry for a side without any rule accepts it: in the absolute mask the edge of the shadow
            # itself looks that way (@2160: a line 30px inside the rule).
            dashed = dense and cores[j] >= 0.8 and quarters[0] >= 0.65
            if vertical and ((longest < (hi - lo) / 12 and not dashed) or quarters[1] < 0.45 or quarters[0] < weakest):
                continue
            out.append(
                {
                    "a": float(aa[j]),
                    "b": float(j - aa[j] * center),
                    "support": float(cores[j]),
                    "flanks": [float(f1[j]), float(f2[j])],
                    "score": float(best[j]),
                    "extent": stop - start,
                    # a lesser maximum of its run, not the run's best
                    "lesser": bool(j != strongest),
                }
            )
    return out


def ridge_peaks(group, best, prominence=0.1, reach=INNER_MAX):
    """The lines in one run of ridge positions. A thick rule's flat top is one peak, however many equal
    maxima it has (@578: two 1.20s six positions apart over a dip of 0.01, taken for a double rule).
    Steep paths hop from one rule to the next across the paper between them and merge two rules into
    one run (@1794: the thin bottom rule scores 1.14, the paths between 0.59-0.75, the thick one 1.19,
    11px apart); keeping the higher one alone loses the inner rule and the frame drops to the thick one.
    So: the run's best position, and every other local maximum that stands at least `prominence` above
    the valley between it and the nearest peak on each side that is not lower, provided such a peak
    lies within `reach` of it, as a double rule's thin line beside its thick one. Farther off, a lesser
    maximum is what joined two rules into one run (@481: a faint crease in the paper 56px under the
    thick rule, 0.47 against its 0.92), and the run's best line stands for it as it always did."""
    strongest = max(group, key=lambda g: (best[g], -g))
    tops = []
    for k, j in enumerate(group):
        before = best[group[k - 1]] if k else -np.inf
        after = best[group[k + 1]] if k + 1 < len(group) else -np.inf
        if best[j] > before and best[j] >= after:
            tops.append(j)
    kept = []
    for i, j in enumerate(tops):
        if j == strongest:
            kept.append(j)
            continue
        saddles = []
        for step in (-1, 1):
            k, saddle = i + step, np.inf
            # the lowest score between this peak and the nearest one on each side that is not lower,
            # not counting the positions of their own flat tops
            while 0 <= k < len(tops):
                higher = max(best[j], best[tops[k]])
                between = [best[g] for g in group if min(j, tops[k]) < g < max(j, tops[k]) and best[g] < higher]
                saddle = min(saddle, min(between, default=np.inf))
                if best[tops[k]] >= best[j]:
                    break
                k += step
            saddles.append(saddle if 0 <= k < len(tops) else -np.inf)
        beside = any(k != j and best[k] >= best[j] and abs(k - j) <= reach for k in tops)
        if best[j] - max(saddles) >= prominence and beside:
            kept.append(j)
    return kept


def horizontal_bundles(mask, H, W):
    """Horizontal double rules as bundles ordered inner line first: (tops, bottoms)."""
    hlines = ridge_lines(mask, W * 0.18, W * 0.86, False)
    if not hlines:
        raise Reject("no narrow horizontal frame strokes")
    bundles = []
    for l in sorted(hlines, key=lambda l: l["a"] * W / 2 + l["b"]):
        y = l["a"] * W / 2 + l["b"]
        if not bundles or y - bundles[-1][-1]["y"] > 24:
            bundles.append([])
        bundles[-1].append({**l, "y": y})
    # A bundle is a double rule: its strongest line, and the strongest of those lying a thin rule's
    # distance inside it. A rule's shoulder, a short steep path or a crease in the paper chains into
    # the bundle too (@481: 0.35 and 0.46, 7 and 20px above the thin bottom rule; @522: 0.39, a path
    # leaning 100px across the page) and, ordered inner line first, would have been the frame's rule.
    doubles = []
    for g in bundles:
        outer = max(g, key=lambda l: l["score"])
        side = 1 if np.mean([l["y"] for l in g]) < 0.5 * H else -1
        # and thin: the gap between the last two rows of text lies a thin rule's distance inside the
        # bottom rule too (@3400: 0.49, a run of 13), and a rule's shoulder or a text line runs longer
        inner = [
            l
            for l in g
            if l is not outer and INNER_MIN <= side * (l["y"] - outer["y"]) <= INNER_MAX and l["extent"] <= THIN_RUN
        ]
        doubles.append(sorted(inner, key=lambda l: -l["score"])[:1] + [outer])
    bundles = doubles
    # Each bundle is a double rule ordered inner line first; the inner line is the frame.
    tops = [
        sorted(g, key=lambda l: -l["y"]) for g in bundles if 0.06 * H < np.mean([l["y"] for l in g]) < 0.45 * H
    ]
    bottoms = [
        sorted(g, key=lambda l: l["y"]) for g in bundles if 0.65 * H < np.mean([l["y"] for l in g]) < 0.945 * H
    ]
    return tops, bottoms


def side_rules(mask, top, bottom, span=None, **tolerance):
    """Vertical rules between two horizontal rules, (lefts, rights); each line's x is taken at mid-height.
    span: the y-range searched, the two rules given unless the frame's outer rules are passed."""
    y0, y1 = span or (top["y"], bottom["y"])
    height = y1 - y0
    vlines = [
        {**v, "x": v["a"] * (top["y"] + bottom["y"]) / 2 + v["b"]}
        for v in ridge_lines(mask, y0 + height * 0.12, y1 - height * 0.12, True, **tolerance)
    ]
    W = mask.shape[1]
    return [l for l in vlines if 4 < l["x"] < W * 0.24], [l for l in vlines if W * 0.75 < l["x"] < W - 4]


def horizontal_evidence(bundle, xcoords, mask, support_mask):
    """Inner line's own support and flank, and how the bundle passes.

    Returns "inner" when the inner line passes by itself, "partner" when only a
    solid outer partner does (a thin inner rule broken under a large glyph), else
    None. Geometry and score always stay on the inner line.
    """
    measured = []
    for l in bundle:
        sup = sample(support_mask, l["a"], l["b"], xcoords, False)
        flank = max(
            min((sample(mask, l["a"], l["b"], xcoords, False, -d) for d in (20, 24, 28))),
            min((sample(mask, l["a"], l["b"], xcoords, False, d) for d in (20, 24, 28))),
        )
        measured.append((sup, flank))
        if sup >= 0.66 and flank <= 0.7:
            return (*measured[0], "inner" if len(measured) == 1 else "partner")
    return (*measured[0], None)


def candidate_frame(left, right, top_bundle, bottom_bundle, mask, support_mask, H, W):
    """One four-sided frame from two side rules and two horizontal bundles, or None when its width
    or aspect is implausible or a horizontal rule fails its own evidence."""
    top, bottom = top_bundle[0], bottom_bundle[0]
    height = bottom["y"] - top["y"]
    width = right["x"] - left["x"]
    aspect = height / width
    if not 0.72 * W < width < 0.93 * W or not 1.33 < aspect < 1.59:
        return None
    xcoords = np.arange(round(left["x"] + 15), round(right["x"] - 15), 2)
    sup, flank, passed = zip(*(horizontal_evidence(b, xcoords, mask, support_mask) for b in [top_bundle, bottom_bundle]))
    sup, flank = list(sup), list(flank)
    if None in passed:
        return None
    score = sum(sup) + left["score"] + right["score"] - 0.4 * abs(aspect - 1.48) - 0.1 * sum(flank)
    return {
        "top": top,
        "bottom": bottom,
        "left": left,
        "right": right,
        "aspect": aspect,
        "score": score,
        "horizontal_support": sup,
        "partner": "partner" in passed,
        "height": height,
        "width": width,
        "top_bundle": top_bundle,
        "bottom_bundle": bottom_bundle,
    }


def corners(frame):
    """Rule intersections, moved 3px inward to the inner edge of the rules."""
    def intersect(v, h):
        x = (v["a"] * h["b"] + v["b"]) / (1 - v["a"] * h["a"])
        return [x, h["a"] * x + h["b"]]

    q = [
        intersect(frame["left"], frame["top"]),
        intersect(frame["right"], frame["top"]),
        intersect(frame["right"], frame["bottom"]),
        intersect(frame["left"], frame["bottom"]),
    ]
    q[0][0] += 3
    q[3][0] += 3
    q[1][0] -= 3
    q[2][0] -= 3
    q[0][1] += 3
    q[1][1] += 3
    q[2][1] -= 3
    q[3][1] -= 3
    return q


def search_span(top_bundle, bottom_bundle):
    """The y-range the side rules of two bundles are searched over: each bundle's inner line, unless it
    is a lesser maximum of the thick rule's own run, in which case that whole run stands for the frame's
    edge (@1212: the cropped page's worn left rule holds together over the thick rules' height and comes
    apart between the thin ones; @2459: the faint rule beside the 版心 shows between thin rules of
    their own)."""
    def edge(bundle):
        return bundle[-1]["y"] if bundle[0].get("lesser") else bundle[0]["y"]

    return edge(top_bundle), edge(bottom_bundle)


def _find_frame(gray, hint, mode, detail=None):
    (H, W) = gray.shape
    mask = ink_mask(gray, mode)
    tops, bottoms = horizontal_bundles(mask, H, W)
    support_mask = cv2.dilate(mask, np.ones((5, 1), np.uint8))
    candidates = []
    for top_bundle in tops:
        for bottom_bundle in bottoms:
            top, bottom = top_bundle[0], bottom_bundle[0]
            if not 0.5 * H < bottom["y"] - top["y"] < 0.82 * H:
                continue
            span = search_span(top_bundle, bottom_bundle)
            lefts, rights = side_rules(mask, top, bottom, span=span)
            if not lefts or not rights:
                # The dashed inner rule beside the spine can bow a pixel or two with the
                # paper and miss the straight core (@1710), or its dashes thin out over one
                # quarter (@1716). Only a side with no rule at all gets ±2px tolerance and a
                # lower floor for that quarter, so strict rules elsewhere keep their geometry.
                bowed_lefts, bowed_rights = side_rules(
                    mask, top, bottom, span=span, core_width=5, weakest=0.2, dense=True
                )
                lefts, rights = lefts or bowed_lefts, rights or bowed_rights
                if mode == "contrast" and not (lefts and rights):
                    # A rule fainter than the mask's 18 levels (@2459: gray 132 on 150 beside the 版心,
                    # 0.75 covered) shows at 12 and passes the ordinary criteria. The contrast mask
                    # only: at this contrast the edge of the spine's shadow becomes a line too (@2160).
                    faint_lefts, faint_rights = side_rules(ink_mask(gray, mode, delta=12), top, bottom, span=span)
                    lefts, rights = lefts or faint_lefts, rights or faint_rights
            for left in lefts:
                for right in rights:
                    frame = candidate_frame(left, right, top_bundle, bottom_bundle, mask, support_mask, H, W)
                    if frame:
                        candidates.append(frame)
    # Partner-vouched candidates only when no inner rule pair passes by itself: a thick
    # outer rule scores higher than the thin inner one, so admitting it alongside strict
    # candidates would let it displace the inner frame.
    candidates = [c for c in candidates if not c["partner"]] or candidates
    # And on printed rules: a frame whose top or bottom is neither narrow nor strong (@3190: the shade
    # along the page's lower edge, 0.51 over 43 positions, a hair taller than the thin rule's frame and
    # so nearer the expected aspect) stands only when no other does.
    solid = [c for c in candidates if printed(c["top"]) and printed(c["bottom"])]
    candidates = solid or candidates
    if not candidates:
        raise Reject("no four-sided narrow-rule frame with plausible body aspect")
    candidates.sort(key=lambda c: c["score"], reverse=True)
    best = candidates[0]
    close = [
        c
        for c in candidates
        if abs(c["left"]["x"] - best["left"]["x"]) < best["width"] / 40
        and abs(c["right"]["x"] - best["right"]["x"]) < best["width"] / 40
        and (abs(c["top"]["y"] - best["top"]["y"]) < 15)
        and (abs(c["bottom"]["y"] - best["bottom"]["y"]) < 15)
        and (c["score"] >= best["score"] - 0.35)
    ]
    best = min(close, key=lambda c: c["width"])
    alternatives = [
        c
        for c in candidates
        if max(abs(c["left"]["x"] - best["left"]["x"]), abs(c["right"]["x"] - best["right"]["x"]))
        > best["width"] / 32
        and c["score"] > best["score"] - 0.15
    ]
    if alternatives:
        anchored = []
        if hint is not None:

            def distance(c):
                return max(abs(c["left"]["x"] - hint[0]), abs(c["right"]["x"] - hint[2])) / (
                    c["width"] / 16
                ) + max(abs(c["top"]["y"] - hint[1]), abs(c["bottom"]["y"] - hint[3])) / (c["height"] / 24)

            anchored = sorted(
                [c for c in candidates if c["score"] >= candidates[0]["score"] - 0.35 and distance(c) < 1.0],
                key=distance,
            )
        if not anchored:
            # No grid to arbitrate, or none within a column and a row of it (@2160: the downsampled
            # baseline's bottom lies two rows low, so no frame qualified). The caller settles these
            # by column-line evidence (original_grid.settle_competing).
            if detail is not None:
                detail["competing"] = candidates
                detail["mask_mode"] = mode
            raise Reject(
                "competing frames disagree by more than half a small column"
                if hint is None
                else "ambiguous independent frames disagree with the original-only grid"
            )
        best = anchored[0]

    if detail is not None:
        # The chosen rules and their horizontal bundles, for a caller that re-examines the sides.
        detail.update(best=best, top_bundle=best["top_bundle"], bottom_bundle=best["bottom_bundle"], mask_mode=mode)
    return frame_evidence(best, mode, len(candidates))


def frame_evidence(frame, mask_mode, candidates):
    """What find_frame reports about a chosen frame."""
    return {
        "quad": corners(frame),
        "score": frame["score"],
        "candidates": candidates,
        "aspect": frame["aspect"],
        "horizontal_support": frame["horizontal_support"],
        "vertical_support": [frame["left"]["support"], frame["right"]["support"]],
        "mask_mode": mask_mode,
    }


def find_frame(gray, hint=None, detail=None):
    errors = []
    for mode in ["contrast", "absolute"]:
        try:
            return _find_frame(gray, hint, mode, detail)
        except Reject as e:
            errors.append(f"{mode}: {e}")
    raise Reject("; ".join(errors))


def alternate_frames(gray, detail):
    """Frames on the chosen top and bottom rules whose side rules come from either ink mask at
    either tolerance. ``find_frame`` could only see one mask and, per side, one tolerance:
    @1934's rule beside the 版心 shows in the absolute mask only, while a broken line inside the
    text is the one left rule the contrast mask has. The chosen frame itself is among them.
    """
    (H, W) = gray.shape
    best = detail["best"]
    mask = ink_mask(gray, detail["mask_mode"])
    support_mask = cv2.dilate(mask, np.ones((5, 1), np.uint8))
    # the same search span as the frame's own search
    span = search_span(detail["top_bundle"], detail["bottom_bundle"])
    rules = []
    for mode in ("contrast", "absolute"):
        ink = ink_mask(gray, mode)
        for tolerance in ({}, {"core_width": 5, "weakest": 0.2}):
            lefts, rights = side_rules(ink, best["top"], best["bottom"], span=span, **tolerance)
            rules += [{**l, "side": "left"} for l in lefts] + [{**l, "side": "right"} for l in rights]
    # One record per physical rule: the best-scoring path within 3px.
    rules.sort(key=lambda l: -l["score"])
    kept = []
    for l in rules:
        if all(l["side"] != k["side"] or abs(l["x"] - k["x"]) > 3 for k in kept):
            kept.append(l)
    frames = []
    for left in [l for l in kept if l["side"] == "left"]:
        for right in [l for l in kept if l["side"] == "right"]:
            frame = candidate_frame(
                left, right, detail["top_bundle"], detail["bottom_bundle"], mask, support_mask, H, W
            )
            if frame:
                frame["quad"] = corners(frame)
                frames.append(frame)
    return frames
