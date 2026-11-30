#!/usr/bin/env python3
"""Read-only probe: apply cjk-ai-font-design's structural-audit signal to this repo's glyphs.

analyze_glyph() and pair_score() mirror scripts/audit_glyphs.py lines 47-75 and 128-132 of
upstream commit 5f3aa35 (re-implemented here line for line; the third-party script is NOT
imported or executed). The only deviation is that the stroke-width proxy is scaled by the
font's real unitsPerEm instead of the hard-coded 1000.

Inputs are font files and codepoints passed on the command line; nothing is written except
the JSON result and one contact image, whose paths are given explicitly.
"""
import argparse
import hashlib
import json

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def analyze_glyph(font, ch, upm, px=128):
    """audit_glyphs.py:47-75. Returns (bitmap, components, holes, stroke_width)."""
    img = Image.new("L", (px * 2, px * 2), 255)
    ImageDraw.Draw(img).text((px // 2, px // 2), ch, fill=0, font=font)
    arr = np.asarray(img) < 128
    ys, xs = np.where(arr)
    if len(xs) == 0:
        return np.zeros((96, 96), dtype=bool), 0, 0, 0.0
    dt = ndimage.distance_transform_edt(arr)
    vals = dt[arr]
    stroke_w = float(np.percentile(vals, 75) * 2.0 * (upm / px)) if len(vals) else 0.0
    crop = Image.fromarray((arr[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1] * 255).astype(np.uint8))
    crop.thumbnail((88, 88), Image.Resampling.BILINEAR)
    canvas = Image.new("L", (96, 96), 0)
    canvas.paste(crop, ((96 - crop.width) // 2, (96 - crop.height) // 2))
    bw = np.asarray(canvas) > 96
    lbl, n_fg = ndimage.label(bw)
    fg_sizes = ndimage.sum(bw, lbl, range(1, n_fg + 1)) if n_fg else []
    comps = int(np.sum(np.asarray(fg_sizes) >= 6)) if n_fg else 0
    inv = ~bw
    blbl, n_bg = ndimage.label(inv)
    border = set(blbl[0, :]) | set(blbl[-1, :]) | set(blbl[:, 0]) | set(blbl[:, -1])
    holes = sum(1 for lid in range(1, n_bg + 1) if lid not in border and int(np.sum(blbl == lid)) >= 8)
    return bw, comps, holes, stroke_w


def pair_score(a, fa, ha, b, fb, hb):
    """audit_glyphs.py:128-132. a = candidate, b = reference."""
    a_d = ndimage.binary_dilation(a, iterations=2)
    b_d = ndimage.binary_dilation(b, iterations=2)
    miss = float(np.logical_and(b, ~a_d).sum() / max(1, b.sum()))
    extra = float(np.logical_and(a, ~b_d).sum() / max(1, a.sum()))
    return {"miss": round(miss, 3), "extra": round(extra, 3),
            "score": round((miss + extra) * 2.0 + abs(ha - hb) * 0.35 + max(0, abs(fa - fb) - 1) * 0.12, 3)}


def measure(font_path, cp):
    with TTFont(font_path, lazy=True) as tt:
        upm = tt["head"].unitsPerEm
        name = tt.getBestCmap().get(cp)
        compiled = hashlib.sha256(tt["glyf"][name].compile(tt["glyf"])).hexdigest() if name else None
        has_vmtx = "vmtx" in tt and name in tt["vmtx"].metrics
    face = ImageFont.truetype(font_path, 128)
    bw, comps, holes, sw = analyze_glyph(face, chr(cp), upm)
    return {"glyph": name, "compiled_glyf_sha256": compiled, "has_vmtx": has_vmtx,
            "holes": holes, "components": comps, "stroke_w_upm": round(sw, 1)}, face, bw


def render(face, ch, px=128, cell=140):
    im = Image.new("L", (cell, cell), 255)
    ImageDraw.Draw(im).text((6, 6), ch, fill=0, font=ImageFont.truetype(face.path, px))
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--current", required=True)
    ap.add_argument("--backup-dir", required=True)
    ap.add_argument("--out-json", required=True)
    ap.add_argument("--out-png", required=True)
    a = ap.parse_args()

    fonts = {"current": a.current}

    def backup(prefix):
        import os
        hit = [f for f in os.listdir(a.backup_dir) if f.startswith(f"guji-plane0.ttf.{prefix}")]
        assert len(hit) == 1, (prefix, hit)
        fonts[prefix] = os.path.join(a.backup_dir, hit[0])
        return prefix

    # (label, codepoint, rejected/earlier state, accepted/later state, kind)
    pairs = [
        ("E719 v1->v2", 0xE719, backup("8bbc734f4f7e"), backup("0c0f70094e1f"), "structural error fixed (v1 missed the dot of 文)"),
        ("E71A v1->v2", 0xE71A, backup("3dcd649d957d"), backup("42b3af01bd0f"), "design revision (上 moved up)"),
        ("E71D v1->v2", 0xE71D, backup("6e57b2eeca1d"), backup("b99a754ff485"), "design revision (厶 scaled to 0.8)"),
        ("E707 v1->v3", 0xE707, backup("f4355c73a6ac"), backup("3409fd6cdebe"), "design revision (native radical donors)"),
    ]

    result = {"fonts": {k: {"path": v, "sha256": sha256(v)} for k, v in fonts.items()},
              "sanity_hole_counts": {}, "pairs": []}

    cur_face = ImageFont.truetype(fonts["current"], 128)
    with TTFont(fonts["current"], lazy=True) as tt:
        upm = tt["head"].unitsPerEm
    for ch in "口日目回文":
        _, comps, holes, sw = analyze_glyph(cur_face, ch, upm)
        result["sanity_hole_counts"][ch] = {"holes": holes, "components": comps, "stroke_w_upm": round(sw, 1)}

    rows = []
    for label, cp, k_before, k_after, kind in pairs:
        m_before, face_b, bw_b = measure(fonts[k_before], cp)
        m_after, face_a, bw_a = measure(fonts[k_after], cp)
        m_now, _, _ = measure(fonts["current"], cp)
        same_as_current = m_now["compiled_glyf_sha256"] == m_after["compiled_glyf_sha256"]
        entry = {
            "pair": label, "codepoint": f"U+{cp:04X}", "kind": kind,
            "earlier": m_before, "later": m_after,
            "later_equals_current_glyph": same_as_current,
            "holes_changed": m_before["holes"] != m_after["holes"],
            "components_changed": m_before["components"] != m_after["components"],
            "earlier_as_candidate_vs_later": pair_score(bw_b, m_before["components"], m_before["holes"], bw_a, m_after["components"], m_after["holes"]),
            "later_as_candidate_vs_earlier": pair_score(bw_a, m_after["components"], m_after["holes"], bw_b, m_before["components"], m_before["holes"]),
        }
        result["pairs"].append(entry)
        rows.append((label, chr(cp), render(face_b, chr(cp)), render(face_a, chr(cp))))

    cell = 140
    sheet = Image.new("L", (cell * 2 + 20, cell * len(rows) + 10), 235)
    dr = ImageDraw.Draw(sheet)
    for i, (label, ch, im_b, im_a) in enumerate(rows):
        sheet.paste(im_b, (10, 5 + i * cell))
        sheet.paste(im_a, (cell + 10, 5 + i * cell))
    sheet.save(a.out_png)
    with open(a.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    for e in result["pairs"]:
        print(e["pair"], "|", e["kind"])
        print("   earlier:", {k: e["earlier"][k] for k in ("holes", "components", "stroke_w_upm")}, "vmtx" if e["earlier"]["has_vmtx"] else "no-vmtx",
              "| later:", {k: e["later"][k] for k in ("holes", "components", "stroke_w_upm")}, "| later==current:", e["later_equals_current_glyph"])
        print("   holes_changed:", e["holes_changed"], "| score earlier-vs-later:", e["earlier_as_candidate_vs_later"], "| reversed:", e["later_as_candidate_vs_earlier"])
    print("sanity:", result["sanity_hole_counts"])


if __name__ == "__main__":
    main()
