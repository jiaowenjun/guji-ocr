"""Reject fully masked or non-glyph-sized small-text crops before recognition.
Large glyph crops are never rejected here. Records every rejection for inspection.
"""

import cv2, numpy as np
from PIL import Image, ImageDraw


def rule_inset_bands(bands, rule_bands, inset):
    """Bands whose rows are the frame's rules (`frame_rows` in the grid's frame diagnostics), begun and
    ended `inset` px inside: at the rules' inner edge. Other bands as they are."""
    out = [list(b) for b in bands]
    for bi in rule_bands:
        if 0 <= bi < len(out):
            out[bi][1] += inset
            out[bi][3] -= inset
    return out


def recognition_inputs(image_path, grid, chunk_rows=6):
    g = grid
    rgb = Image.open(image_path).convert("RGB")
    gray = np.asarray(rgb.convert("L"))
    s = rgb.width / 1130
    # A band with the rules' rows begins and ends on a rule's centre line, and its first and last crop
    # would carry half the rule to the recognizer (@2055: 菝 read 拔). Crops begin at the rule's inner
    # edge, 3px of the normalized page in from its centre, as they do on a frame's fitted rows.
    rule_bands = ((g.get("frame") or {}).get("diagnostics") or {}).get("frame_rows") or []
    bands = rule_inset_bands(g["bands"], rule_bands, round(3 * s))
    background = cv2.GaussianBlur(gray.astype(np.float32), (0, 0), 15 * s)
    ink = ((gray < background - 30) & (gray < 160)).astype(np.uint8) * 255
    ch = np.median([(b[3] - b[1]) / 24 for b in bands])
    cw = np.median([(b[2] - b[0]) / 2 for b in bands])
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((max(3, round(ch * 2.2)), 1), np.uint8))
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, max(3, round(cw * 2.5))), np.uint8))
    rules = cv2.dilate(vertical | horizontal, np.ones((3, 3), np.uint8))
    ink[rules > 0] = 0
    inkim = Image.fromarray(ink)
    segs = segments(bands, g["blank_cells"], g["large_rows"])
    crops = []
    owners = []
    skipped = []
    for si, (bi, kind, rect, masks, n) in enumerate(segs):
        (x1, y1, x2, y2) = rect
        coords = (int(np.floor(x1)), int(np.floor(y1)), int(np.ceil(x2)), int(np.ceil(y2)))
        box = rgb.crop(coords)
        ib = inkim.crop(coords)
        # Blank masks only feed the skip gate below; the crop stays untouched so
        # recognition sees the raw scan pixels.
        di = ImageDraw.Draw(ib)
        for m in masks:
            xy = [m[0] - x1, m[1] - y1, m[2] - x1, m[3] - y1]
            di.rectangle(xy, fill=0)
        ch = (y2 - y1) / n
        cw = x2 - x1
        for c0 in range(0, n, chunk_rows):
            count = min(chunk_rows, n - c0)
            ya = round(c0 * box.height / n)
            yb = min(box.height, round((c0 + count) * box.height / n))
            piece = box.crop((0, ya, box.width, yb))
            if min(piece.size) < 8:
                continue
            reason = None
            largest = 0
            if kind != "large":
                ylo = y1 + c0 * ch
                yhi = y1 + (c0 + count) * ch
                masked = sum((max(0, min(m[3], yhi) - max(m[1], ylo)) for m in masks))
                if masked >= (yhi - ylo) * 0.999:
                    reason = "all cells detected blank"
                else:
                    binary = np.asarray(ib.crop((0, ya, box.width, yb)))
                    (_, _, stats, _) = cv2.connectedComponentsWithStats(binary, 8)
                    valid = []
                    for x, y, w, h, area in stats[1:]:
                        if h > ch * 1.5 and w < cw * 0.13:
                            continue
                        if (
                            w > cw * 0.85
                            and h < ch * 0.12
                            and (y < ch * 0.15 or y + h > binary.shape[0] - ch * 0.15)
                        ):
                            continue
                        largest = max(largest, int(area))
                        if area >= cw * ch * 0.012 and (w >= cw * 0.3 or h >= ch * 0.35):
                            valid.append(area)
                    if not valid:
                        reason = "no glyph-sized ink after rule removal"
            if reason:
                skipped.append(
                    {
                        "band": bi,
                        "kind": kind,
                        "bbox": [x1, y1 + c0 * ch, x2, y1 + (c0 + count) * ch],
                        "reason": reason,
                        "largest_component_area": largest,
                    }
                )
                continue
            crops.append(np.asarray(piece)[:, :, ::-1].copy())
            owners.append(si)
    return (rgb, segs, crops, owners, skipped)


def segments(bands, blanks, larges):
    """(band, kind, rect, mask_rects) 列表，带内行程序、右小列先读。"""
    out = []
    for bi, (left, top, right, bottom) in enumerate(bands):
        (cw, ch) = ((right - left) / 2, (bottom - top) / 24)
        large = {r for r in larges[bi] if 0 <= r < 24}
        blank = {(b["col"], b["row"]) for b in blanks if b["band"] == bi}
        (runs, r0) = ([], 0)
        for r in range(25):
            if r == 24 or (r in large) != (r0 in large):
                if r > r0:
                    runs.append((r0, r, r0 in large))
                r0 = r
        for r0, r1, is_large in runs:
            (y1, y2) = (top + r0 * ch, top + r1 * ch)
            if is_large:
                out.append((bi, "large", (left, y1, right, y2), [], r1 - r0))
            else:
                for col in (1, 0):
                    x1 = left + col * cw
                    masks = [
                        (x1, top + rr * ch, x1 + cw, top + (rr + 1) * ch)
                        for (c, rr) in blank
                        if c == col and r0 <= rr < r1
                    ]
                    out.append((bi, f"text-c{col}", (x1, y1, x1 + cw, y2), masks, r1 - r0))
    return out
