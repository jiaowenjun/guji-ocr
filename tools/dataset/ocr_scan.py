"""Image-evidenced scan proposals; never promoted to human gold automatically."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'eval'))
import kangxi_column_seg as segmentation
from ocr_render import pixel_annotation


def fit_vertical(dark, glyphs, x1, x2, initial_top, initial_pitch, rows):
    """Fit grid phase/step to ink inside glyph slots and whitespace at boundaries.

    Large slots use their full height; blank rows exert no false glyph pressure.
    Search is bounded around detected page frame. Score is a heuristic, not confidence.
    """
    if not glyphs:
        return initial_top, initial_pitch, None
    x1, x2 = max(0, round(x1+3)), min(dark.shape[1], round(x2-3))
    profile = dark[:, x1:x2].mean(axis=1)
    profile = np.convolve(profile, np.ones(5)/5, mode='same')
    ys = np.arange(len(profile))
    best = (-float('inf'), initial_top, initial_pitch)
    # Use unique row spans: parallel small columns should not double-weight a row.
    spans = sorted({(g['grid_bbox'][1], g['grid_bbox'][3]) for g in glyphs})
    for pitch in np.arange(initial_pitch*.96, initial_pitch*1.04+.01, .3):
        for top in np.arange(initial_top-22, initial_top+22.1, 1.5):
            centers = np.array([top+(a+b)*pitch/2 for a, b in spans])
            edges = np.array([top+a*pitch for a, b in spans] + [top+b*pitch for a, b in spans])
            inside = sum(np.interp(centers+delta*pitch, ys, profile).mean() for delta in (-.18, 0, .18))/3
            boundary = np.interp(edges, ys, profile).mean()
            score = inside-.55*boundary-.000015*(top-initial_top)**2-.002*(pitch-initial_pitch)**2
            if top < initial_top-8 or top+rows*pitch > initial_top+rows*initial_pitch+8: continue
            if score > best[0]: best = (float(score), float(top), float(pitch))
    return best[1], best[2], round(best[0], 5)


def select_body_grid(fits):
    """Reject wider frame choices that trade leftmost body text for the spine.

    A short/clipped fishtail can escape fishtail_x. With the same left frame,
    adding the right-hand spine can produce MORE valley support, but shifts the
    16-slot grid right and leaves body text uncovered on the left (@313/@323).
    Compare alternative frames sharing that left edge (including double rules): keep the wider choice
    only if its added width isn't largely lost again at the grid's left edge.
    Sparse pages (@383) can instead spread the added spine width across all
    slots. Their few valleys cannot arbitrate between frames: prefer a measured
    inner frame within one small column when both interiors are mostly empty.
    Once a right edge is identified as spine, moving its left edge inward to a
    dense text column cannot rescue it (@725). Outward/cropped left edges remain
    independent (cropped scans such as @312/@330/@402).
    """
    def grid_left(fit):
        return fit['bx0'] + fit['lines'][-1]

    body_fits, spine_boxes = [], []
    for box, fit in fits:
        includes_spine = any(
            inner[0] > segmentation.SMOOTH_K
            and abs(inner[0] - box[0]) <= inner_fit['pitch'] / 3
            and box[2] - inner[2] >= inner_fit['pitch'] * .5
            and 0 <= grid_left(inner_fit) - inner_fit['bx0'] <= inner_fit['pitch'] * .5
            and (grid_left(fit) - grid_left(inner_fit) >= (box[2] - inner[2]) * .5
                 or (fit.get('ink_coverage', 1.) < .5
                     and inner_fit.get('ink_coverage', 1.) < .5
                     and box[2] - inner[2] <= inner_fit['pitch'] * 1.5))
            for inner, inner_fit in fits
        )
        if includes_spine:
            spine_boxes.append(box)
        else:
            body_fits.append((box, fit))
    # frame_candidates pairs each right rule with the left rule nearest the
    # expected width. A text column can win that pairing while the real left
    # frame exposes the same right rule as spine. Keep that exclusion even if
    # the shifted pair has more valley evidence; it omits still more body text.
    body_fits = [(box, fit) for box, fit in body_fits
                 if not any(box[2] == spine[2] and box[0] >= spine[0]
                            for spine in spine_boxes)]
    return max(body_fits, key=lambda pair: pair[1]['n_ev'])


def exclude_sparse_spine_crops(dark, fits):
    """Prefer a complete sparse frame to a nearby scan-edge/spine pairing.

    With a left-hand spine (@1170), a cropped pair can win on incidental
    valleys in the blank area while losing the rightmost text column. Only
    let a sparse, full-width frame with two sustained rules veto those pairs.
    Dense pages and frames without both measured edges retain crop recovery.
    """
    height, width = dark.shape
    band = dark[int(height * .2):int(height * .8)] > 0
    complete = []
    for box, fit in fits:
        left, _, right, _ = box
        pitch = (right - left - 13) / segmentation.N_SLOTS
        if (fit.get('ink_coverage', 1.) >= .5
                or not segmentation.SMOOTH_K < left < right < width - segmentation.SMOOTH_K
                or not segmentation.PITCH_RANGE[0] <= pitch <= segmentation.PITCH_RANGE[1]):
            continue
        rules = [band[:, x - 3:x + 4].any(axis=1) for x in (left, right)]
        if all(rule.mean() > .85 and all(part.mean() > .75 for part in np.array_split(rule, 4))
               for rule in rules):
            complete.append((box, pitch))
    return [(box, fit) for box, fit in fits
            if box[0] > segmentation.SMOOTH_K or not any(
                .5 * pitch <= full[0] - box[0] <= 1.5 * pitch
                and 0 <= full[2] - box[2] <= 1.5 * pitch
                for full, pitch in complete)]


def _faint_rule_center(band, centers, pitch):
    """Locate a faded rule on one narrow path, not a corridor of glyph strokes.

    Require support in every quarter and an unbroken stroke longer than one
    text row. Repeated disconnected glyph strokes must not qualify even when
    their total ink coverage exceeds that of a faded rule (@1435).
    """
    ys = np.arange(len(band))
    best = None
    for center in centers:
        for drift in range(-12, 13):
            xs = center + np.rint(np.linspace(-drift / 2, drift / 2, len(band))).astype(int)
            if xs.min() < 1 or xs.max() >= band.shape[1] - 1:
                continue
            sampled = band[ys, xs - 1] | band[ys, xs] | band[ys, xs + 1]
            support = float(sampled.mean())
            if support <= .7 or any(part.mean() <= .5 for part in np.array_split(sampled, 4)):
                continue
            gaps = np.flatnonzero(np.r_[True, ~sampled, True])
            if np.max(np.diff(gaps) - 1) < pitch * 1.2:
                continue
            if best is None or support > best[0]:
                best = (support, int(center))
    return None if best is None else best[1]


def slanted_body_candidates(dark, box, fit, *, faint=False):
    """Recover a thin/slightly broken rule missed by the column projection.

    Only retry when a measured left frame loses over half a small column. A
    slightly slanted rule (@405) can have <50% ink at every fixed x, but remains
    present on >90% of rows within a +/-6 px corridor. A faded section (@419)
    may reduce total support to >75%; then also require >90% support over a
    half-band window, so repeated disconnected glyph strokes do not qualify.
    Search one small column inside the selected right frame; do not reinterpret
    cropped left edges or distant rules in sparse pages as a body boundary.
    The faint retry is reserved for otherwise failed pages and additionally
    verifies a narrow straight path through the remaining ink.
    """
    left, top, right, bottom = box
    pitch = fit['pitch']
    if left <= segmentation.SMOOTH_K or fit['lines'][-1] <= pitch * .5:
        return []
    height, width = dark.shape
    band = dark[int(height * .2):int(height * .8)] > 0
    nearby = np.zeros_like(band)
    radius = 6
    for offset in range(-radius, radius + 1):
        dst = slice(max(0, offset), min(width, width + offset))
        src = slice(max(0, -offset), min(width, width - offset))
        nearby[:, dst] |= band[:, src]
    support = nearby.mean(axis=0)
    half = len(nearby) // 2
    sustained = np.maximum.reduce([
        nearby[start:start + half].mean(axis=0)
        for start in (0, len(nearby) // 4, len(nearby) - half)
    ])
    xs = np.flatnonzero(((support > .7) & (sustained > .8)) if faint else
                       ((support > .9)
                        | ((support > .75) & (sustained > .9))
                        | ((support > .8) & (sustained > .85))))
    groups = []
    for x in xs:
        if not groups or x > groups[-1][-1] + 3:
            groups.append([])
        groups[-1].append(int(x))
    candidates = []
    for group in groups:
        if faint:
            centers = [x for x in group if .5 * pitch <= right - x <= 1.5 * pitch
                       and x - left >= segmentation.N_SLOTS * segmentation.PITCH_RANGE[0]]
            inner = _faint_rule_center(band, centers, pitch)
            if inner is not None:
                candidates.append((left, top, inner, bottom))
            continue
        # Keep the original center when the rule met an earlier threshold;
        # accepting its fainter fringe must not move a previously stable grid.
        strong = [x for x in group if support[x] > .9]
        faded = [x for x in group if support[x] > .75 and sustained[x] > .9]
        inner = int(np.mean(strong or faded or group))
        if (.5 * pitch <= right - inner <= 1.5 * pitch
                and inner - left >= segmentation.N_SLOTS * segmentation.PITCH_RANGE[0]):
            candidates.append((left, top, inner, bottom))
    return candidates


def slanted_right_body_boundary(dark, box, fit):
    """Find a slanted body edge one small column inside an outer spine frame.

    Sparse pages can fit the left frame exactly while still stretching the
    lattice into the spine (@373). In that case the ordinary inward recovery
    cannot help because it only handles a missing left edge. Require a strong,
    sustained slanted rule and use its inner edge to close the measured grid.
    Dense glyphs can fill a wide corridor (@807); also require ink following
    one narrow straight path across the band and within each quarter.
    """
    _, _, right, _ = box
    pitch = fit['pitch']
    if fit['lines'][-1] > pitch * .5:
        return None

    height, width = dark.shape
    band = dark[int(height * .2):int(height * .8)] > 0
    fixed_support = band.mean(axis=0)
    nearby = np.zeros_like(band)
    radius = 6
    for offset in range(-radius, radius + 1):
        dst = slice(max(0, offset), min(width, width + offset))
        src = slice(max(0, -offset), min(width, width - offset))
        nearby[:, dst] |= band[:, src]
    support = nearby.mean(axis=0)
    half = len(nearby) // 2
    sustained = np.maximum.reduce([
        nearby[start:start + half].mean(axis=0)
        for start in (0, len(nearby) // 4, len(nearby) - half)
    ])
    xs = np.flatnonzero((support > .9)
                        | ((support > .75) & (sustained > .9))
                        | ((support > .8) & (sustained > .85)))
    groups = []
    for x in xs:
        if not groups or x > groups[-1][-1] + 3:
            groups.append([])
        groups[-1].append(int(x))

    grid_left = fit['bx0'] + fit['lines'][-1]
    fitted_right = fit['bx0'] + fit['lines'][0]
    for group in groups:
        strong = [x for x in group if support[x] > .9]
        if len(strong) < 3 or max(fixed_support[x] for x in strong) >= .5:
            continue
        # The corridor grows each side of a thin stroke; this offset estimates
        # the rule's inner edge, where the text grid should end.
        inner = strong[0] - 4
        gap = right - inner
        new_pitch = (inner - grid_left) / segmentation.N_SLOTS
        if (.5 * pitch <= gap <= 1.5 * pitch
                and .5 * pitch <= fitted_right - inner <= 1.5 * pitch
                and segmentation.PITCH_RANGE[0] <= new_pitch <= segmentation.PITCH_RANGE[1]
                and pitch - new_pitch >= 2):
            ys = np.arange(len(band))
            centers = np.arange(max(radius + 1, strong[0]), min(width - radius - 1, strong[-1] + 1))
            # The +/-6 px candidate corridor admits up to 12 px of drift.
            # Allow a one-pixel fringe around each sampled line for rounding
            # and small printing defects, rather than joining nearby glyphs.
            for drift in range(-2 * radius, 2 * radius + 1):
                offsets = np.rint(np.linspace(-drift / 2, drift / 2, len(band))).astype(int)
                xs = centers[None, :] + offsets[:, None]
                sampled = (band[ys[:, None], xs - 1] | band[ys[:, None], xs]
                           | band[ys[:, None], xs + 1])
                if np.any((sampled.mean(axis=0) > .85)
                          & np.all([part.mean(axis=0) > .75 for part in np.array_split(sampled, 4)], axis=0)):
                    return float(inner)
    return None


def slanted_horizontal_border(dark, left, right, lo, hi, top):
    """Measure a long frame stroke along a slope, returning y = slope*x + b.

    A trapezoid's top and bottom need independent slopes. Search at one pixel
    of end-to-end drift per step, up to 8%; require continuous ink across the
    whole width and in every quarter, rather than accepting text-row peaks.
    The chosen edge is three pixels inside the measured stroke, as in the
    horizontal projection. No page number or transcription enters the fit.
    """
    xs = np.arange(left, right)
    if len(xs) < 4:
        return None
    center = (left + right - 1) / 2
    best = None
    limit = int(len(xs) * .08)
    for drift in range(-limit, limit + 1):
        slope = drift / len(xs)
        ys = np.arange(lo, hi)[:, None] + np.rint((xs - center) * slope).astype(int)
        if ys.min() < 0 or ys.max() >= dark.shape[0]:
            continue
        sampled = dark[ys, xs]
        profile = sampled.mean(axis=1)
        groups = []
        for y in np.flatnonzero(profile > .5):
            if not groups or y > groups[-1][-1] + 2:
                groups.append([])
            groups[-1].append(int(y))
        for group in groups:
            peak = max(group, key=lambda y: profile[y])
            if (profile[peak] < .85
                    or any(part.mean() < .75 for part in np.array_split(sampled[peak], 4))):
                continue
            # Reward aligned thickness; a wider smear from the wrong slope
            # must not beat a narrow, fully supported frame stroke.
            score = float(np.maximum(0, profile[group] - .5).sum())
            edge = lo + (group[-1] + 3 if top else group[0] - 3)
            if best is None or score > best[0]:
                best = (score, slope, edge - slope * center)
    return None if best is None else best[1:]


def detect_grid(dark):
    """Use frame evidence only, explicitly exclude the spine/fishtail strip."""
    height, width = dark.shape
    raw_candidates = segmentation.frame_candidates(dark, 960)
    if not raw_candidates:
        # Both sloping rules can disappear from fixed-row projections. Keep
        # the existing measured vertical-rule pairing, supplying only y bounds.
        left, right = int(width * .2), int(width * .8)
        top_edge = slanted_horizontal_border(dark, left, right, int(height*.05), int(height*.25), True)
        bottom_edge = slanted_horizontal_border(dark, left, right, int(height*.78), int(height*.97), False)
        if top_edge is not None and bottom_edge is not None:
            center = (left + right - 1) / 2
            bounds = tuple(round(slope * center + intercept) for slope, intercept in (top_edge, bottom_edge))
            raw_candidates = segmentation.frame_candidates(dark, 960, y_bounds=bounds)
    tail = segmentation.fishtail_x(dark, width*.55)
    candidates = [b for b in raw_candidates if tail is None or b[2] < tail-12]
    fits = [(b, segmentation._fit_for_block(dark, b, segmentation.PITCH_RANGE)) for b in candidates]
    # Keep sparse measured frames without valleys (@715) in the selection.
    # Existing fits retain their ink-based bounds until spine exclusion below.
    fits = [(b, f if f is not None else segmentation._fit_for_block(
        dark, b, segmentation.PITCH_RANGE, frame_bounds=True)) for b, f in fits]
    fits = [(b, f) for b, f in fits if f]
    # A dense text column can impersonate a right rule (@1005). The fitter
    # relaxes its bounds to fill all 16 slots, but a grid escaping a measured
    # left frame by over half a slot is not a usable body. Discard it before
    # choosing recovery seeds so it cannot hide a thin body rule. Cropped
    # left edges still need the fitter's relaxed bounds.
    fits = [(b, f) for b, f in fits
            if b[0] <= segmentation.SMOOTH_K or f['lines'][-1] >= -f['pitch'] * .5]
    fits = exclude_sparse_spine_crops(dark, fits)
    body_seed = select_body_grid(fits) if fits else None
    recovery_seeds = [body_seed] if body_seed is not None else []
    # A fitting text column can still omit the rightmost slot (@1011), so
    # also search inward from fishtail-excluded frames when a body fit exists.
    # Those spine frames are only search seeds, never accepted body fits.
    spine_seeds = [(b, segmentation._fit_for_block(dark, b, segmentation.PITCH_RANGE))
                   for b in raw_candidates if b not in candidates]
    recovery_seeds.extend((b, f) for b, f in spine_seeds if f)
    for box, fit in recovery_seeds:
        recovered_candidates = slanted_body_candidates(dark, box, fit)
        # A sparse page can fail the left-edge check when its recovered right
        # rule is paired only with the inner of two left rules (@1137). Retry
        # nearby measured outer left rules sharing this seed's right edge.
        # Do not infer a left edge or reuse a distant/cropped frame.
        outer_lefts = {b[0] for b in raw_candidates
                       if b[2] == box[2] and b[0] > segmentation.SMOOTH_K
                       and 0 < box[0] - b[0] <= fit['pitch'] / 3}
        recovered_candidates += [(left, c[1], c[2], c[3])
                                 for c in recovered_candidates for left in sorted(outer_lefts)]
        for candidate in recovered_candidates:
            if tail is not None and candidate[2] >= tail-12:
                continue
            # A nearby estimate of an already measured rule must not perturb
            # its established grid (@445). A text stroke can sit just under
            # half a slot inside the real rule (@1211): only reconsider such
            # a weak fit when the rules differ by more than a double frame.
            nearby_body = (body_seed is not None and box not in candidates
                           and candidate[2] - body_seed[0][2] < body_seed[1]['pitch'] * .5)
            if nearby_body and (candidate[2] - body_seed[0][2] <= body_seed[1]['pitch'] / 3
                                or body_seed[1]['n_ev'] >= segmentation.N_SLOTS / 2):
                continue
            recovered = segmentation._fit_for_block(dark, candidate, segmentation.PITCH_RANGE)
            if recovered and 0 <= recovered['lines'][-1] <= recovered['pitch'] * .5:
                # Demand broad valley agreement without moving the left edge;
                # a merely wider or shifted grid is not a better body frame.
                if nearby_body and (recovered['n_ev'] < segmentation.N_SLOTS * .75
                                    or abs(recovered['bx0'] + recovered['lines'][-1]
                                           - body_seed[1]['bx0'] - body_seed[1]['lines'][-1])
                                    > body_seed[1]['pitch'] / 3):
                    continue
                fits.append((candidate, recovered))
    if not fits:
        # A heavily faded body rule (@1435) can miss every corridor threshold.
        # Retry only failed pages, using a narrow sustained stroke plus broad
        # valley agreement. Successful grids keep their established geometry.
        for box, fit in recovery_seeds:
            for candidate in slanted_body_candidates(dark, box, fit, faint=True):
                if tail is not None and candidate[2] >= tail - 12:
                    continue
                recovered = segmentation._fit_for_block(dark, candidate, segmentation.PITCH_RANGE)
                if (recovered and recovered['n_ev'] >= segmentation.N_SLOTS / 2
                        and 0 <= recovered['lines'][-1] <= recovered['pitch'] * .5):
                    fits.append((candidate, recovered))
    if not fits: raise ValueError('No scan frame/grid evidence; provide a reviewed page with supported layout')
    box, fit = select_body_grid(fits)
    right_body = slanted_right_body_boundary(dark, box, fit)
    if right_body is not None:
        right_local = right_body - fit['bx0']
        left_local = fit['lines'][-1]
        pitch = (right_local - left_local) / segmentation.N_SLOTS
        fit = {**fit, 'pitch': pitch,
               'lines': np.linspace(right_local, left_local, segmentation.N_SLOTS + 1).tolist(),
               'evidence': [False] * (segmentation.N_SLOTS + 1), 'n_ev': 0}
        box = (box[0], box[1], round(right_body), box[3])
    # Apply the empty-margin prior only after frame/spine selection, so blank
    # margin coverage cannot make an unmeasured or spine frame win selection.
    if fit['lines'][-1] > fit['pitch'] * .5:
        fit = segmentation._fit_for_block(dark, box, segmentation.PITCH_RANGE, frame_bounds=True)
    # The old locator may pick the footer as bottom; locate long horizontal frame strokes.
    left, _, right, _ = box
    sample_left, sample_right = max(left+20, 80), min(right-20, width-80)
    profile = dark[:, sample_left:sample_right].mean(axis=1)
    def border(lo, hi, top):
        groups = []
        for y in np.where(profile[lo:hi] > .50)[0]+lo:
            if not groups or y > groups[-1][-1]+2: groups.append([])
            groups[-1].append(int(y))
        if not groups: return None
        group = max(groups, key=lambda g: float(profile[g].sum()))
        return group[-1]+3 if top else group[0]-3
    y0 = border(int(height*.05), int(height*.25), True)
    y1 = border(int(height*.78), int(height*.97), False)
    edges = None
    if y0 is None or y1 is None:
        # Once either rule is ambiguous, measure both slopes: rotating the
        # whole page would incorrectly force a trapezoid's rules to be parallel.
        top_edge = slanted_horizontal_border(dark, sample_left, sample_right, int(height*.05), int(height*.25), True)
        bottom_edge = slanted_horizontal_border(dark, sample_left, sample_right, int(height*.78), int(height*.97), False)
        top_edge = top_edge if top_edge is not None else ((0., float(y0)) if y0 is not None else None)
        bottom_edge = bottom_edge if bottom_edge is not None else ((0., float(y1)) if y1 is not None else None)
        if top_edge is None or bottom_edge is None:
            raise ValueError('Horizontal frame edge is ambiguous; review required')
        edges = (top_edge, bottom_edge)
        center = (sample_left + sample_right - 1) / 2
        y0, y1 = [round(slope * center + intercept) for slope, intercept in edges]
    boundaries = [float(v+fit['bx0']) for v in fit['lines']]
    majors = []
    for j in range(8):
        minors = [{'bound': 'detected' if fit['evidence'][k] and fit['evidence'][k+1] else 'grid'}
                  for k in (2*j, 2*j+1)]
        major = {'x1': boundaries[2*j+2], 'x2': boundaries[2*j], 'minors': minors}
        if edges is not None:
            center = (major['x1'] + major['x2']) / 2
            major['y1'], major['y2'] = [float(slope * center + intercept) for slope, intercept in edges]
        majors.append(major)
    return {'block': [left, y0, right, y1], 'block_src': 'scan-frame', 'pitch': fit['pitch'],
            'lines_evidence': f"{fit['n_ev']}/17", 'fishtail_x': tail, 'majors': majors}


def _has_ink_stroke(mask, minimum_span=0):
    """Require enough connected ink, optionally with an extended stroke span."""
    remaining = {tuple(point) for point in np.argwhere(mask)}
    minimum = max(6, int(np.ceil(mask.size * .006)))
    while remaining:
        stack = [remaining.pop()]
        area = 0
        ymin = ymax = stack[0][0]
        xmin = xmax = stack[0][1]
        while stack:
            y, x = stack.pop()
            area += 1
            ymin, ymax = min(ymin, y), max(ymax, y)
            xmin, xmax = min(xmin, x), max(xmax, x)
            if area >= minimum and max(ymax - ymin + 1, xmax - xmin + 1) >= minimum_span:
                return True
            for dy, dx in ((-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)):
                neighbor = (y + dy, x + dx)
                if neighbor in remaining:
                    remaining.remove(neighbor)
                    stack.append(neighbor)
    return False


def _ink_components(mask):
    """8-connected ink bounds/areas, using row runs without a SciPy dependency."""
    parents, bounds = [], []

    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    previous = []
    for y, row in enumerate(mask):
        edges = np.flatnonzero(np.diff(np.r_[False, row, False]))
        current = []
        first = 0
        for x1, x2 in zip(edges[::2], edges[1::2]):
            i = len(parents)
            parents.append(i)
            bounds.append([int(x1), y, int(x2), y + 1, int(x2 - x1)])
            while first < len(previous) and previous[first][1] < x1:
                first += 1
            for a, b, j in previous[first:]:
                if a > x2:
                    break
                j = root(j)
                if j == i:
                    continue
                parents[j] = i
                old, new = bounds[j], bounds[i]
                bounds[i] = [min(old[0], new[0]), min(old[1], new[1]),
                             max(old[2], new[2]), max(old[3], new[3]), old[4] + new[4]]
            current.append((x1, x2, i))
        previous = current
    return [bounds[i] for i in range(len(parents)) if parents[i] == i]


def _scan_large_rows(gray, box):
    """Protect large-glyph whitespace only where scan strokes span small slots.

    Wide strokes bridge the two columns; a tall, thick central stroke also
    supports narrow heads such as 丨. Thin book rules and page rules do not.
    No draft glyph positions participate in this decision.
    """
    left, top, right, bottom = box
    cw, ch = (right - left) / 2, (bottom - top) / 24
    if cw <= 0 or ch <= 0:
        return set()
    x0, x2 = max(0, int(np.ceil(left + cw * .1))), min(gray.shape[1], int(right - cw * .1))
    y0, y2 = max(0, int(np.ceil(top))), min(gray.shape[0], int(bottom))
    if x2 <= x0 or y2 <= y0:
        return set()
    rows = set()
    strip = gray[y0:y2, x0:x2] < segmentation.DARK_THR
    # A page frame can touch ordinary glyphs in the last row and merge both
    # small columns into one wide component (@466). Remove only full-width
    # horizontal rule rows at the measured top/bottom edge before component
    # analysis. Interior wide strokes such as a large 一 remain evidence.
    edge = min(len(strip), int(np.ceil(ch * .15)))
    for boundary in (strip[:edge], strip[-edge:]):
        boundary[boundary.mean(axis=1) > .65] = False
    components = _ink_components(strip)
    # A complete two-row ink window keeps an upper bar with the rest of its
    # glyph rather than assigning the preceding blank row to that bar.
    weights = np.zeros(strip.shape[0])
    for a, b, c, d, area in components:
        cx = x0 + (a + c) / 2
        if (area / (d - b) >= cw * .08 and d - b <= ch * 2.25
                and (c - a > cw * .95 or abs(cx - (left + right) / 2) < cw * .3)):
            weights[b:d] += strip[b:d, a:c].sum(axis=1)
    ys = y0 + np.arange(len(weights)) + .5
    for a, b, c, d, area in components:
        w, h = c - a, d - b
        cx = x0 + (a + c) / 2
        if a == 0 and c == strip.shape[1] and h < ch * .3:
            continue  # A horizontal rule continuing beyond both band edges.
        wide = w > cw * 1.05 and area / w >= ch * .08
        centre = (left + right) / 2
        central = (w < cw * 1.1 and area / h >= cw * .08
                   and ((h > ch * 1.15 and abs(cx - centre) < cw * .35)
                        or (h > ch * .5 and x0 + a >= centre - cw * .3
                            and x0 + c <= centre + cw * .3)))
        mid = (left + right) / 2 - x0
        centre_ink = strip[b:d, max(a, int(mid - cw * .15)):min(c, int(np.ceil(mid + cw * .15)))]
        thick_centre = np.count_nonzero(centre_ink.sum(axis=1) >= cw * .08) >= min(h * .4, ch * .3)
        if not (wide or (central and thick_centre)) or h > ch * 2.05:
            continue
        local_weights = weights
        if central and not wide and h < ch:
            # A small glyph's detached radical can lean into the band centre
            # (e.g. 郞). Its companion ink at a small-column centre rules out 丶.
            if any(min(d, dd) - max(b, bb) > h * .5
                   and abs(x0 + (aa + cc) / 2 - centre) > cw * .3
                   and dd - bb > ch * .3 and size / (dd - bb) >= cw * .08
                   for aa, bb, cc, dd, size in components):
                continue
            # A central 丶 can belong to a multi-dot head. Include nearby dots
            # in both columns, without pulling a preceding wide glyph into it.
            local_weights = np.zeros_like(weights)
            for aa, bb, cc, dd, size in components:
                if (cc - aa < cw * .7 and dd - bb < ch and size / (dd - bb) >= cw * .08
                        and bb < d + ch and dd > b - ch):
                    local_weights[bb:dd] += strip[bb:dd, aa:cc].sum(axis=1)
        candidates = []
        for start in range(23):
            if y0 + b < top + (start - .12) * ch or y0 + d > top + (start + 2.12) * ch:
                continue
            # A triangular window rewards the full glyph's centre of ink;
            # neighbouring small text near the two-row edges contributes less.
            kernel = np.maximum(0, 1 - np.abs((ys - top) / ch - start - 1))
            candidates.append((float(local_weights @ kernel), start))
        if candidates:
            _, start = max(candidates)
            rows.update((start, start + 1))
    # A left-right headword often breaks at the band axis into two unconnected blocks, neither
    # wide enough nor central (the whole 刂 section). Only blocks count: ink filling a twelfth of
    # a cell within 1.9 rows, which is never small text, a thin rule or a fragment clipped off a
    # neighbouring column. Two signs of one:
    #  - two blocks on opposite sides of the axis whose extent fits one two-row cell, judged together;
    #  - a tall narrow block (刂) clear of both strip edges: too tall for small text.
    # Either is refused between the band edge and the page rule: that side of the rule is margin.
    centre = (left + right) / 2
    blocks = [(a, b, c, d) for a, b, c, d, area in components
              if ch * .5 <= d - b <= ch * 1.9 and area / (d - b) >= cw * .08
              and c - a > cw * .12 and area >= cw * ch * .12]
    unions = [(a, b, c, d) for a, b, c, d in blocks
              if c - a <= cw * .5 and d - b >= ch * 1.35 and a > 0 and c < strip.shape[1]]
    wide = [(a, b, c, d) for a, b, c, d in blocks if c - a >= cw * .92 or d - b >= ch * 1.25]
    for i, (a, b, c, d) in enumerate(wide):
        for a2, b2, c2, d2 in wide[i + 1:]:
            if (x0 + (a + c) / 2 - centre) * (x0 + (a2 + c2) / 2 - centre) < 0:
                unions.append((min(a, a2), min(b, b2), max(c, c2), max(d, d2)))
    for ua, ub, uc, ud in unions:
        candidates = []
        for start in range(23):
            if y0 + ub < top + (start - .12) * ch or y0 + ud > top + (start + 2.12) * ch:
                continue
            kernel = np.maximum(0, 1 - np.abs((ys - top) / ch - start - 1))
            candidates.append((float(strip[ub:ud, ua:uc].sum(axis=1) @ kernel[ub:ud]), start))
        if not candidates:
            continue
        _, start = max(candidates)
        if rows & {start, start + 1} not in (set(), {start, start + 1}):
            continue  # It cuts across a cell already recognised: a headword owns whole rows.
        if start <= 1:                       # the rows just below a window at the top
            rule = strip[int(top + (start + 2) * ch - y0):int(np.ceil(top + (start + 2.3) * ch - y0))]
        elif start >= 22:                    # the rows just above a window at the bottom
            rule = strip[int(top + (start - .3) * ch - y0):int(np.ceil(top + start * ch - y0))]
        else:
            rule = None
        if rule is not None and rule.size and (rule.mean(axis=1) > .85).any():
            continue
        rows.update((start, start + 1))
    return rows


def _scan_centered_rows(gray, box):
    """Find a run of single-row glyphs centred between the two small columns.

    A half-cell core can miss the end of a centred glyph (@445 文). Measure
    whole ink components before splitting cells, including detached strokes.
    Require neighbouring glyphs on the same axis, ink on both sides of it,
    and no companion glyph in either normal column. This is distinct from
    two-row large-glyph protection and never uses transcription positions.
    """
    left, top, right, bottom = box
    cw, ch = (right - left) / 2, (bottom - top) / 24
    if cw <= 0 or ch <= 0:
        return set()
    x0, x2 = max(0, int(np.ceil(left + cw * .1))), min(gray.shape[1], int(right - cw * .1))
    y0, y2 = max(0, int(np.ceil(top))), min(gray.shape[0], int(bottom))
    if x2 <= x0 or y2 <= y0:
        return set()
    strip = gray[y0:y2, x0:x2]
    threshold = np.clip(np.percentile(strip, 80) - 35, 70, segmentation.DARK_THR)
    ink = strip < threshold
    components = [(a + x0, b + y0, c + x0, d + y0, area)
                  for a, b, c, d, area in _ink_components(ink)
                  if area >= max(6, cw * ch * .002)
                  # A small phase shift can include the top frame. A thin
                  # stroke traversing both band edges is not part of a glyph.
                  and not (a == 0 and c == ink.shape[1] and d - b < ch * .3)]
    candidates = {}
    centre = (left + right) / 2
    for row in range(24):
        start, end = top + row * ch, top + (row + 1) * ch
        # A large glyph or a continuous vertical rule is not a small run.
        if any(b < end - ch * .15 and d > start + ch * .15
               and (b < start - ch * .18 or d > end + ch * .18)
               for _, b, _, d, _ in components):
            continue
        parts = [(a, b, c, d, area) for a, b, c, d, area in components
                 if start <= (b + d) / 2 < end]
        if not parts:
            continue
        a, b = min(p[0] for p in parts), min(p[1] for p in parts)
        c, d = max(p[2] for p in parts), max(p[3] for p in parts)
        cx, cy = (a + c) / 2, (b + d) / 2
        if not (cw * .4 <= c - a <= cw * 1.1 and ch * .45 <= d - b <= ch * 1.15
                and abs(cx - centre) <= cw * .2
                and a <= centre - cw * .18 and c >= centre + cw * .18
                and sum(p[4] for p in parts) >= cw * ch * .025):
            continue
        # Several rows of ink must cross the middle corridor: two unrelated
        # small glyphs with sparse outer strokes are not a centred character.
        middle = ink[b - y0:d - y0,
                     max(0, int(centre - cw * .08) - x0):int(np.ceil(centre + cw * .08)) - x0]
        if np.count_nonzero(middle.any(axis=1)) < ch * .2:
            continue
        candidates[row] = (cx, cy)
    rows = set()
    for row, (cx, cy) in candidates.items():
        if row + 1 in candidates:
            nx, ny = candidates[row + 1]
            if abs(nx - cx) <= cw * .2 and ch * .65 <= ny - cy <= ch * 1.35:
                rows.update((row, row + 1))
    return rows


def _has_rule_return(gray, x1, x2, endpoint, outward, cw, ch, threshold):
    """A connected corner turns toward the neighbouring title, not this cell."""
    reach = int(np.ceil(cw * .2))
    left = max(0, x1 - int(np.ceil(cw * .5)) if outward < 0 else x1)
    right = min(gray.shape[1], x2 if outward < 0 else x2 + int(np.ceil(cw * .5)))
    top, bottom = max(0, endpoint - int(np.ceil(ch * .25))), min(gray.shape[0], endpoint + int(np.ceil(ch * .25)) + 1)
    for a, b, c, d, _ in _ink_components(gray[top:bottom, left:right] < threshold):
        if (left + c > x1 and left + a < x2
                and top + b <= endpoint + ch * .1 and top + d >= endpoint - ch * .1
                and ((outward < 0 and left + a <= x1 - reach)
                     or (outward > 0 and left + c >= x2 + reach))):
            return True
    return False


def _book_rule_mask(gray, cell, core_box, threshold):
    """Mask only thin edge rules with continuation AND an outward frame corner.

    A single-cell 丨/亻, repeated disconnected vertical strokes, and horizontal
    strokes are not rules. The normal core inset and ink thresholds stay intact.
    """
    x1, y1, x2, y2 = cell
    a, b, c, d = core_box
    cw, ch = x2 - x1, y2 - y1
    core = gray[b:d, a:c]
    result = np.zeros(core.shape, dtype=bool)
    columns = np.flatnonzero((core < threshold).any(axis=0)) + a
    groups = []
    for x in columns:
        if not groups or x > groups[-1][-1] + 1:
            groups.append([])
        groups[-1].append(int(x))
    for group in groups:
        lo, hi = group[0], group[-1] + 1
        if hi - lo > max(3, cw * .08):
            continue
        outward = -1 if hi <= x1 + cw * .25 else 1 if lo >= x2 - cw * .25 else 0
        if not outward:
            continue
        # One pixel of drift on each side; only this corridor can be masked.
        lo, hi = max(a, lo - 1), min(c, hi + 1)
        top, bottom = max(0, int(y1 - ch)), min(gray.shape[0], int(np.ceil(y2 + ch)))
        support = np.flatnonzero((gray[top:bottom, lo:hi] < threshold).any(axis=1)) + top
        runs = np.split(support, np.flatnonzero(np.diff(support) > max(2, int(ch * .15)) + 1) + 1)
        for run in runs:
            if not len(run):
                continue
            first, last = int(run[0]), int(run[-1])
            if (last - first + 1 < ch * 1.35 or len(run) / (last - first + 1) < .65
                    or np.count_nonzero((run >= b) & (run < d)) < (d - b) * .45
                    or not (first < y1 - ch * .4 or last > y2 + ch * .4)):
                continue
            if any(_has_rule_return(gray, lo, hi, end, outward, cw, ch, threshold) for end in (first, last)):
                result[max(0, first - b):min(d - b, last - b + 1), lo - a:hi - a] = True
    return result


def protected_rows(gray, band_boxes):
    """Rows holding large or centred glyphs, from scan evidence only.

    One ``{'large': [...], 'centered': [...]}`` per band, rows ascending. These are the
    rows detect_blank_cells never reports blank; the reading-order comparison uses them
    as anchors that no transcription can move.
    """
    result = []
    for box in band_boxes:
        result.append({'large': sorted(_scan_large_rows(gray, box)),
                       'centered': sorted(_scan_centered_rows(gray, box))})
    return result


# 原图（约 1900px 宽）保留纸纹斑点：只把面积不小于核心区 0.2% 的连通块计作墨迹，其占比低于 2% 才算稀疏。
# 已初校页上空格漏检的 85% 是零散斑点把原始占比推过 1.5%；去斑点后正文格最淡的 1% 仍有 0.10。
# 见 docs/research/2026-12-01-原图空格识别评测.md。
SPECKLE_MIN_AREA, SPECKLE_INK_MAX = .002, .02


def _glyph_ink_fraction(ink):
    """Share of the core covered by components large enough to be strokes, not paper flecks."""
    minimum = max(4, ink.size * SPECKLE_MIN_AREA)
    return sum(area for *_, area in _ink_components(ink) if area >= minimum) / ink.size


def _long_rule_mask(gray, cell, core_box, threshold, band_x):
    """Thin straight rules running far past the cell: band dividers and frame lines.

    Empty bands on sparse pages are extrapolated, so a rule can cross a cell core
    anywhere, not only at its edge with a corner return (_book_rule_mask). A vertical
    rule stays dark for 1.5 cells above and below the cell; a horizontal one across the
    whole band and beyond. Glyph strokes do neither; at most a quarter of the core is masked.
    """
    x1, y1, x2, y2 = cell
    a, b, c, d = core_box
    left, right = band_x
    cw, ch = x2 - x1, y2 - y1
    height, width = gray.shape
    result = np.zeros((d - b, c - a), dtype=bool)
    widen = np.ones(5)
    top, bottom = max(0, int(y1 - 1.5 * ch)), min(height, int(y2 + 1.5 * ch))
    columns = np.convolve((gray[top:bottom, a:c] < threshold).mean(axis=0) > .9, widen, 'same') > 0
    if columns.mean() <= .25:
        result[:, columns] = True
    start, end = max(0, int(left - .3 * cw)), min(width, int(right + .3 * cw))
    rows = np.convolve((gray[b:d, start:end] < threshold).mean(axis=1) > .9, widen, 'same') > 0
    if rows.mean() <= .25:
        result[rows, :] = True
    return result


def detect_blank_cells(gray, band_boxes, protected=None, *, speckle=False, long_rules=False):
    """Image-derived empty small cells, not transcribed gaps.

    Large/centred-glyph protection and book-rule removal require scan evidence, never
    draft row spans. Includes untranscribed empty areas. Inset 16% avoids adjacent ink;
    local paper tone limits the dark threshold. Sparse compact marks need a
    darker coherent core; extended fine strokes retain the softer threshold.
    ``protected`` is a caller's protected_rows() result for the same boxes.

    Native original scans pass ``speckle`` (ink share counts only stroke-sized
    components) and ``long_rules`` (mask rules crossing the core). Both only add
    blanks; the site-scale defaults are unchanged.
    """
    height, width = gray.shape
    blanks = []
    if protected is None:
        protected = protected_rows(gray, band_boxes)
    for band, (left, top, right, bottom) in enumerate(band_boxes):
        cw, ch = (right - left) / 2, (bottom - top) / 24
        protected_band = protected[band]
        occupied_rows = set(protected_band['large']) | set(protected_band['centered'])
        for col in range(2):
            for row in range(24):
                if row in occupied_rows:
                    continue
                x1, y1 = left + col * cw, top + row * ch
                x2, y2 = x1 + cw, y1 + ch
                # Cropped/invalid cells are unknown, not empty.
                if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                    continue
                core_box = (int(np.ceil(x1 + cw * .16)), int(np.ceil(y1 + ch * .16)),
                            int(np.floor(x2 - cw * .16)), int(np.floor(y2 - ch * .16)))
                a, b, c, d = core_box
                core = gray[b:d, a:c]
                if min(core.shape) < 4:
                    continue
                threshold = np.clip(np.percentile(core, 80) - 35, 70, segmentation.DARK_THR)
                ink = core < threshold
                rule = _book_rule_mask(gray, (x1, y1, x2, y2), core_box, threshold) if ink.any() else np.zeros(core.shape, dtype=bool)
                if long_rules and ink.any():
                    rule |= _long_rule_mask(gray, (x1, y1, x2, y2), core_box, threshold, (left, right))
                ink = ink & ~rule
                # A fleck's gray fringe can just reach the component-size cutoff
                # (@415, before 又). Keep dense/faint glyphs at the original
                # threshold, and preserve even pale thin strokes spanning 1/4
                # of the core; compact dots must also have a coherent dark core.
                if ((ink.mean() < .015 or (speckle and _glyph_ink_fraction(ink) < SPECKLE_INK_MAX))
                        and not _has_ink_stroke((core < threshold - 20) & ~rule)
                        and not _has_ink_stroke(ink, minimum_span=np.ceil(min(core.shape) * .25))):
                    blanks.append({'band': band, 'col': col, 'row': row})
    return blanks


# ---- 圈注：字头上方的带圈序号／增 ----
# 圈注是细笔画正圆，半径约 0.8 格（各卷刻版大小不一，实测 0.66–0.9 格；多数略扁，宽度比高度多不到一成），
# 每个圈独占一个两行的大字格，圆心落在行界上。
RING_DARK, RING_DILATE = 130, 2
RING_RADII = (.62, .92, .03)       # 试的环半径／格长；步长约 1.8 像素，粗搜三像素宽的环道接得住相邻两档
RING_COARSE_KEEP = .7               # 半分辨率粗搜留下来的圆环覆盖率；是不是圈注到原分辨率再判
RING_RADIUS = (.64, .90)            # 判定为圈注的环半径／格长
# 一圈是圈注：圆环本身的墨迹覆盖率（真圈多数 ≥0.9；密集小字、版心卷名凑出的环不到 0.85），再看紧贴圆环外侧
# （r+8）与内侧（r−8）两圈上的墨迹——真圈外侧是留白（≤0.13），密集小字凑出的环外侧到处是笔画（≥0.22）。
# 下限 0.75 是给印得细淡、断笔的圈留的（@602「十八」的圈 0.77）：放到这里，全书只多检出它一个，没有误检。
RING_COVERAGE, RING_OUTSIDE = .75, .18
RING_OUTSIDE_MAX = .25             # 环外墨迹的硬上限：过了它，环内是什么字都不算圈注
# 环内只有居中的一字，与圆环之间留着空（≤0.46）；版心卷名小字紧贴着环（≥0.59）。密笔画的「增」例外（见 detect_rings）。
RING_INSIDE = .48
# 圆心偏离大列中轴的上限（大列宽的比例，只为把搜索挡在两侧界线之内）；环内墨迹质心偏离圆心的上限（像素）
RING_AXIS, RING_LABEL_OFFSET = .3, 10
# 精修在归并出的圆心附近这个半径里找圆心（最强的那个点能偏离真圆心十来个像素，所以圆心取归并点的平均）；
# 一个环上归并的范围（半分辨率像素）
RING_REACH, RING_CLUSTER = 5, 20
RING_LABEL_FILE = Path(__file__).resolve().with_name('ring-labels.json')
RING_LABEL_SIZE, RING_LABEL_FLOOR = 16, .72


def _dilate(mask, times):
    """Square dilation. The scan pipeline stays on NumPy and Pillow only."""
    for _ in range(times):
        height, width = mask.shape
        padded = np.pad(mask, 1)
        grown = np.zeros_like(mask)
        for dy in range(3):
            for dx in range(3):
                grown |= padded[dy:dy + height, dx:dx + width]
        mask = grown
    return mask


def _on_circle(ink, cx, cy, radius):
    """Fraction of the 360 directions whose point on the circle is ink."""
    angles = np.deg2rad(np.arange(360))
    xs = np.rint(cx + radius * np.cos(angles)).astype(int)
    ys = np.rint(cy + radius * np.sin(angles)).astype(int)
    if xs.min() < 0 or ys.min() < 0 or xs.max() >= ink.shape[1] or ys.max() >= ink.shape[0]:
        return 0.
    return float(ink[ys, xs].mean())


def _coarse(ink):
    """Ink at half resolution, the mean of each 2×2 block. A dilated circle is six or seven pixels
    wide, so three remain: enough to look for circles, at a quarter of the pixels."""
    height, width = ink.shape
    return ink[:height - height % 2, :width - width % 2].reshape(height // 2, 2, width // 2, 2).mean(axis=(1, 3))


def _circle_coverage(coarse, box, radii):
    """Ink coverage of thin circles of each radius around every half-resolution point near one
    band (FFT correlation). ``layers[k][y, x]`` is the coverage of the circle of ``radii[k]`` about
    image point (2(x + x0), 2(y + y0)). Returns the layers and (x0, y0) in half-resolution pixels."""
    left, top, right, bottom = box
    height, width = coarse.shape
    n = int(np.ceil(radii[-1] / 2)) + 3
    x0, x1 = max(0, int(left // 2) - n - 8), min(width, int(np.ceil(right / 2)) + n + 8)
    y0, y1 = max(0, int(top // 2) - n - 8), min(height, int(np.ceil(bottom / 2)) + n + 8)
    strip = coarse[y0:y1, x0:x1].astype(np.float32)
    # Zero padding to this size makes the circular convolution equal the linear one
    shape = (strip.shape[0] + 2 * n, strip.shape[1] + 2 * n)
    spectrum = np.fft.rfft2(strip, shape)
    ys, xs = np.mgrid[-n:n + 1, -n:n + 1]
    distance = np.hypot(xs, ys)
    layers = np.empty((len(radii),) + strip.shape, np.float32)
    for k, radius in enumerate(radii):
        kernel = (np.abs(distance - radius / 2) <= .75).astype(np.float32)   # three image pixels wide
        full = np.fft.irfft2(spectrum * np.fft.rfft2(kernel / kernel.sum(), shape), shape)
        layers[k] = full[n:n + strip.shape[0], n:n + strip.shape[1]]
    return layers, (x0, y0)


def _circle_ink(ink, x, y, radii, offsets, angles):
    """Coverage of each circle: ``result[k, n]`` is the ink on the circle of ``radii[k]`` about
    (x, y) + ``offsets[n]``."""
    cos, sin = np.cos(angles), np.sin(angles)
    height, width = ink.shape
    dx, dy = offsets[:, 0], offsets[:, 1]
    spread = radii[:, None, None]
    xs = np.rint(x + dx[None, :, None] + spread * cos[None, None, :]).astype(int)
    ys = np.rint(y + dy[None, :, None] + spread * sin[None, None, :]).astype(int)
    inside = (xs >= 0) & (ys >= 0) & (xs < width) & (ys < height)
    seen = ink[np.clip(ys, 0, height - 1), np.clip(xs, 0, width - 1)]
    return np.where(inside, seen, 0).mean(axis=2)


def _fit_circles(ink, x, y, radii):
    """For each radius, the circle with the most ink on it among those centred within RING_REACH
    pixels of (x, y): the centre is first sought two pixels apart, then one pixel about that.
    Returns the centres and the coverages, one per radius."""
    wide = np.arange(-RING_REACH, RING_REACH + 1, 2)
    dy, dx = (shift.ravel() for shift in np.meshgrid(wide, wide))
    apart = np.stack([dx, dy], axis=1)
    value = _circle_ink(ink, x, y, radii, apart, np.deg2rad(np.arange(0, 360, 4)))
    near = np.array([(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1)])
    centres, coverage = [], []
    for k, (ox, oy) in enumerate(apart[value.argmax(axis=1)]):
        fine = _circle_ink(ink, x + ox, y + oy, radii[k:k + 1], near, np.deg2rad(np.arange(360)))[0]
        best = int(fine.argmax())
        centres.append((x + int(ox) + int(near[best, 0]), y + int(oy) + int(near[best, 1])))
        coverage.append(float(fine[best]))
    return centres, coverage


def _margins(ink, cx, cy, radius):
    """Ink just outside the circle and just inside it."""
    return _on_circle(ink, cx, cy, radius + 8), _on_circle(ink, cx, cy, radius - 8)


def ring_label_vector(gray, ring):
    """The glyph inside a ring as a small ink image. The window is fixed about the centre, so
    where the glyph sits is compared along with its shape."""
    half = int(round(ring['r'] * .64))
    x, y = ring['x'], ring['y']
    window = gray[y - half:y + half, x - half:x + half].astype(float)
    threshold = np.clip(np.percentile(window, 80) - 35, 70, segmentation.DARK_THR)
    ink = ((window < threshold) * 255).astype(np.uint8)
    return np.asarray(Image.fromarray(ink).resize((RING_LABEL_SIZE, RING_LABEL_SIZE), Image.BOX))


def _unit(vector):
    """Mean removed and scaled to length 1: the comparison is by cosine similarity."""
    v = vector.astype(float).ravel() / 255
    v -= v.mean()
    return v / (np.linalg.norm(v) or 1)


def load_ring_labels(path=RING_LABEL_FILE):
    """Label templates built by build_ring_labels.py; an absent file reads as no templates."""
    if not Path(path).is_file():
        return {'labels': [], 'vectors': np.zeros((0, RING_LABEL_SIZE ** 2))}
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    levels = np.array([[int(h, 16) for h in row] for _, row in data['labels']], dtype=np.uint8)
    return {'labels': [label for label, _ in data['labels']],
            'vectors': np.stack([_unit(row * 17) for row in levels])}


def ring_label_scores(gray, ring, templates):
    """The label read and, for every known label, its best similarity to the glyph in the ring.
    The label is None when nothing is close enough (the label is left to the reader). The scores
    are what then tells a numeral that fits the headword's strokes from 增, which look nothing alike."""
    if not len(templates['labels']):
        return None, {}
    scores = templates['vectors'] @ _unit(ring_label_vector(gray, ring))
    best = int(scores.argmax())
    alike = {}
    for label, score in zip(templates['labels'], scores):
        score = round(float(score), 3)
        if score > alike.get(label, -1.):
            alike[label] = score
    return (templates['labels'][best] if scores[best] >= RING_LABEL_FLOOR else None), alike


def ring_label(gray, ring, templates):
    """Nearest template's label, or None when nothing is close enough (the label is left to the reader)."""
    return ring_label_scores(gray, ring, templates)[0]


def _ring_fit(dark, cx, cy, radius, coverage, outside, cell, top, row_height):
    """Row of a circled label for a circle that can be one, or None. None when the circle is not
    well enough covered by ink, has ink all around it, is off the row lattice or off the lattice
    of cell sizes, or does not hold one centred glyph. ``outside`` is the ink just outside it."""
    if coverage < RING_COVERAGE or outside > RING_OUTSIDE_MAX:
        return None
    if not RING_RADIUS[0] <= radius / cell <= RING_RADIUS[1]:
        return None
    row = (cy - top) / row_height
    if not -.3 <= row <= 23.3:
        return None
    rad = int(radius - 6)
    yy, xx = np.mgrid[cy - rad:cy + rad + 1, cx - rad:cx + rad + 1]
    glyph = (np.hypot(xx - cx, yy - cy) <= rad) & dark[cy - rad:cy + rad + 1, cx - rad:cx + rad + 1]
    if not glyph.any():
        return None
    gy, gx = np.nonzero(glyph)
    if (np.abs(np.array([gx.mean(), gy.mean()]) - rad) > RING_LABEL_OFFSET).any():
        return None
    return row


def detect_rings(gray, band_boxes, templates=None):
    """Circled labels above headwords, from the scan only.

    A label is a thin circle centred on the band axis, with bare paper just outside it and one
    centred glyph inside. Circle coverage alone does not separate labels from text (dense small
    glyphs cover whole circles as well); the empty ring outside and the centred glyph do. A dense
    glyph such as 增 comes close to its circle: past the inner margin the glyph itself has to be
    recognised as a label.
    Circles are looked for at half resolution and judged at full resolution. A label owns a
    two-row large cell, so its centre lies on a row boundary and stays clear of the frame edge,
    where the page rule and scanning stripes form arcs. One dict per label in reading order
    (band from the right, then top down); ``label`` is None when unread or unknown, and an unread
    ring then also carries ``scores``, the best similarity of every known label.
    """
    ink = _dilate(gray < RING_DARK, RING_DILATE)
    dark = gray < RING_DARK
    coarse = _coarse(ink)
    rings = []
    for band, (left, top, right, bottom) in enumerate(band_boxes):
        cell = ((right - left) / 2 + (bottom - top) / 24) / 2
        row_height = (bottom - top) / 24
        radii = np.arange(RING_RADII[0], RING_RADII[1] + 1e-6, RING_RADII[2]) * cell
        layers, (x0, y0) = _circle_coverage(coarse, (left, top, right, bottom), radii)
        best = layers.max(axis=0)
        ys, xs = np.nonzero(best >= RING_COARSE_KEEP)
        # Labels sit on the band's axis; the corridor only keeps the search away from both rules.
        candidate = np.zeros(best.shape, bool)
        candidate[ys, xs] = np.abs((xs + x0) * 2 - (left + right) / 2) <= (right - left) * RING_AXIS
        taken = np.zeros(best.shape, bool)
        chosen = []
        for k in np.argsort(-best[ys, xs], kind='stable'):
            y, x = ys[k], xs[k]
            if taken[y, x] or not candidate[y, x]:
                continue
            # Many points lie on one ring, and every candidate point within about 40 image pixels
            # of the strongest belongs to it. The centre is the mean of the points of similar
            # coverage, which a lopsided ring pulls back to its true centre.
            window = (slice(max(0, y - RING_CLUSTER), y + RING_CLUSTER + 1),
                      slice(max(0, x - RING_CLUSTER), x + RING_CLUSTER + 1))
            wy, wx = np.nonzero(candidate[window] & ~taken[window])
            taken[window] |= candidate[window]
            strong = best[window][wy, wx] >= best[y, x] * .85
            chosen.append((int(round(wx[strong].mean())) + max(0, x - RING_CLUSTER),
                           int(round(wy[strong].mean())) + max(0, y - RING_CLUSTER), x, y, best[y, x]))

        def fit(lx, ly):
            # Found at half resolution, judged at full resolution. Of the circles about this point
            # the label's is the one with the least ink beside it: paper outside, a margin inside.
            centres, coverages = _fit_circles(ink, 2 * (lx + x0), 2 * (ly + y0), radii)
            circles = []
            for (cx, cy), radius, coverage in zip(centres, radii, coverages):
                outside, inside = _margins(ink, cx, cy, radius)
                row = _ring_fit(dark, cx, cy, radius, coverage, outside, cell, top, row_height)
                if row is not None:
                    circles.append((outside + inside, cx, cy, radius, row, outside, inside))
            return circles

        for lx, ly, px, py, strength in chosen:
            circles = fit(lx, ly)
            # A ring resting in the corner of the page rule merges with it and the mean is pulled
            # towards the corner (@625): then the strongest point, which stays on the ring, is tried
            # too. Only a strongly covered cluster is worth a second try; the weak ones are text.
            if not circles and strength >= .9 and (px, py) != (lx, ly):
                circles = fit(px, py)
            unread = 0
            for _, cx, cy, radius, row, outside, inside in sorted(circles):
                clear = outside <= RING_OUTSIDE and inside <= RING_INSIDE
                ring = {'band': band, 'x': int(cx), 'y': int(cy), 'r': float(radius), 'row': row}
                # Only the first few unclear circles have their glyph read: nothing recognisable
                # in the best of them means this is not a label.
                label, scores = ring_label_scores(gray, ring, templates) if templates and (clear or unread < 3) else (None, {})
                unread += not clear
                if clear or label is not None:
                    ring['label'] = label
                    if label is None:
                        ring['scores'] = scores    # unread: how alike every known label is
                    rings.append(ring)
                    break
    return sorted(rings, key=lambda ring: (ring['band'], ring['y']))


def locate_scan(layout, image_path, review=None):
    image = Image.open(image_path).convert('L'); width, height = image.size
    if layout['cols'] != 16 or len(layout['bands']) != 8:
        raise ValueError('Scan locator currently requires the Kangxi 8-band / 16-slot profile')
    dark = (np.asarray(image) < segmentation.DARK_THR).astype(float)
    # No mutable OCR cache/database participates in a reproducible dataset build.
    detected = detect_grid(dark)
    _, y0, _, y1 = detected['block']
    band_boxes = {}; evidence = []
    for band, major in zip(layout['bands'], detected['majors']):
        top, bottom = major.get('y1', y0), major.get('y2', y1)
        pitch = (bottom - top) / layout['rows']
        glyphs = [g for g in layout['glyphs'] if g['band_id'] == band['id']]
        bt, bp, score = fit_vertical(dark, glyphs, major['x1'], major['x2'], top, pitch, layout['rows'])
        box = [major['x1'], bt, major['x2'], bt+bp*layout['rows']]
        band_boxes[band['id']] = box
        evidence.append({'band_id': band['id'], 'method': 'scan-valleys+bounded-vertical-ink-fit',
                         'score': score, 'minor_bounds': [m['bound'] for m in major['minors']]})
    review = review or {}
    known_bands = set(band_boxes)
    for key, box in review.get('band_bboxes', {}).items():
        if key not in known_bands: raise ValueError(f'Unknown reviewed band {key}')
        validate_box(box, width, height)
        band_boxes[key] = box
    band_grid = {b['id']: b['grid_bbox'] for b in layout['bands']}

    def mapper(band_id, b):
        x1, y1, x2, y2 = band_boxes[band_id]; grid = band_grid[band_id]
        ux = (x2-x1)/(grid[2]-grid[0]); uy = (y2-y1)/layout['rows']
        return [x1+(b[0]-grid[0])*ux, y1+b[1]*uy, x1+(b[2]-grid[0])*ux, y1+b[3]*uy]

    annotation = pixel_annotation(layout, width, height, 'scan', mapper)
    annotation.update(geometry_status='proposed', bbox_type='estimated-layout-cell',
                      method='image-grid+IR-local-layout/1',
                      band_geometry_status=review.get('band_geometry_status', 'proposed'),
                      alignment={'column_detection': detected, 'bands': evidence},
                      review=copy.deepcopy(review))
    # Explicit region corrections are useful without asserting child glyph accuracy.
    known_regions = {r['id']: r for r in annotation['regions']}
    for key, box in review.get('region_bboxes', {}).items():
        if key not in known_regions: raise ValueError(f'Unknown reviewed region {key}')
        validate_box(box, width, height)
        known_regions[key]['bbox'] = box
        known_regions[key]['geometry_status'] = 'reviewed'
    boxes = [b['bbox'] for b in annotation['bands']]
    x1, y1 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x2, y2 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    annotation['content_bbox'] = [x1, y1, x2, y2]
    annotation['ignore_regions'] = [
        {'bbox': b, 'reason': 'outside-transcribed-body'} for b in
        ([0, 0, width, y1], [0, y2, width, height], [0, y1, x1, y2], [x2, y1, width, y2])
        if b[2] > b[0] and b[3] > b[1]]
    annotation['quality_flags'] = []
    if any(g['clipped'] for g in annotation['glyphs']): annotation['quality_flags'].append('clipped-glyph-proposals')
    for region in annotation['regions']:
        a, b, c, d = [round(v) for v in region['bbox']]
        region['ink_fraction'] = round(float(dark[b:d, a:c].mean()), 5) if d>b and c>a else 0
        region.setdefault('geometry_status', 'proposed')
        if region['ink_fraction'] < .015: annotation['quality_flags'].append('low-ink:'+region['id'])
    return annotation


def validate_box(box, width, height):
    if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) and np.isfinite(v) for v in box):
        raise ValueError(f'Invalid bbox: {box}')
    x1, y1, x2, y2 = box
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError(f'Out-of-image bbox: {box}')
