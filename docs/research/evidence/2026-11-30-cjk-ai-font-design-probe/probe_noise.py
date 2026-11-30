#!/usr/bin/env python3
"""Read-only probe: noise floor of cjk-ai-font-design's audit score between fonts that are both correct.

Uses probe_audit.analyze_glyph / pair_score (mirrors of audit_glyphs.py at upstream 5f3aa35).
Condition 1: common characters, candidate = a macOS system font face (chosen by subfamily name),
             reference = this repo's guji-plane0. Empty renders are counted and excluded.
Condition 2: this repo's accepted standard-codepoint replenishments, candidate = our glyph,
             reference = Hanazono (HanaMin) and our own plane2 where they have coverage.
Nothing is written except the JSON result whose path is given explicitly.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I does not add the script directory

import numpy as np
from fontTools.ttLib import TTFont
from PIL import ImageFont

import probe_audit as P

TEXT = ("永和九年歲在癸丑暮春之初會于會稽山陰之蘭亭修禊事也群賢畢至少長咸集此地有崇山峻嶺茂林修竹"
        "又有清流激湍映帶左右引以為流觴曲水列坐其次雖無絲竹管絃之盛一觴一詠亦足以暢敘幽情")
OURS_LARGE = [0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD, 0x20AA5, 0x2C1CC, 0x2174F, 0x21D4F]  # guji-large.ttf
OURS_SMALL = [0x313BC]  # guji-plane2.ttf


def faces(path):
    out, i = [], 0
    while i <= 40:
        try:
            with TTFont(path, fontNumber=i, lazy=True) as t:
                out.append((i, t["name"].getDebugName(1), t["name"].getDebugName(2), t["head"].unitsPerEm, set(t.getBestCmap().keys())))
        except Exception:
            break
        i += 1
    return out


def pick(fs, subfamily="Regular"):
    """Prefer Regular, then Light, then Medium, then the first face; the choice is recorded in the output."""
    for want in (subfamily, "Light", "Medium"):
        for i, fam, sub, _, _ in fs:
            if sub == want:
                return i
    return fs[0][0]


def measure(path, cp, index=0):
    """Returns None when the codepoint is unmapped; dict with empty=True when the raster has no ink."""
    with TTFont(path, fontNumber=index, lazy=True) as t:
        if cp not in t.getBestCmap():
            return None
        upm = t["head"].unitsPerEm
    face = ImageFont.truetype(path, 128, index=index)
    bw, comps, holes, sw = P.analyze_glyph(face, chr(cp), upm)
    empty = not bool(bw.any())
    return {"holes": holes, "components": comps, "stroke_w_upm": round(sw, 1), "empty_render": empty}, bw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plane0", required=True)
    ap.add_argument("--large", required=True)
    ap.add_argument("--plane2", required=True)
    ap.add_argument("--system", action="append", required=True, help="NAME=PATH")
    ap.add_argument("--hana", action="append", default=[], help="PATH")
    ap.add_argument("--out-json", required=True)
    a = ap.parse_args()

    result = {"faces": {}, "conditions": [], "our_standard_codepoints": []}
    ref_faces = faces(a.plane0)
    ref_index = pick(ref_faces)

    for spec in a.system:
        name, path = spec.split("=", 1)
        fs = faces(path)
        index = pick(fs)
        result["faces"][name] = {"index": index, "family": fs[index][1], "subfamily": fs[index][2], "upm": fs[index][3],
                                 "cmap_size": len(fs[index][4])}
        chars = [ord(c) for c in dict.fromkeys(TEXT) if ord(c) in ref_faces[ref_index][4] and ord(c) in fs[index][4]]
        scores, hole_mis, comp_mis, empties, rows = [], 0, 0, 0, []
        for cp in chars:
            m_ref, bw_ref = measure(a.plane0, cp, ref_index)
            m_c, bw_c = measure(path, cp, index)
            if m_ref["empty_render"] or m_c["empty_render"]:
                empties += 1
                continue
            sc = P.pair_score(bw_c, m_c["components"], m_c["holes"], bw_ref, m_ref["components"], m_ref["holes"])
            scores.append(sc["score"])
            hole_mis += m_c["holes"] != m_ref["holes"]
            comp_mis += abs(m_c["components"] - m_ref["components"]) >= 2
            rows.append({"char": chr(cp), "score": sc["score"], "holes_cand": m_c["holes"], "holes_ref": m_ref["holes"]})
        rows.sort(key=lambda r: -r["score"])
        result["conditions"].append({
            "candidate": f"{fs[index][1]} {fs[index][2]}", "reference": "guji-plane0.ttf", "mapped_in_both": len(chars),
            "empty_renders_excluded": empties, "n": len(scores),
            "score_median": round(float(np.median(scores)), 3), "score_p90": round(float(np.percentile(scores, 90)), 3),
            "score_min": round(min(scores), 3), "score_max": round(max(scores), 3),
            "hole_count_mismatch": hole_mis, "component_count_diff_ge2": comp_mis,
            "share_of_scores_above_0_053": round(float(np.mean(np.array(scores) > 0.053)), 3), "top5": rows[:5]})

    refs = [("guji-plane2.ttf", a.plane2, 0)] + [(os.path.basename(p), p, 0) for p in a.hana]
    for group, path, cps in (("guji-large.ttf", a.large, OURS_LARGE), ("guji-plane2.ttf", a.plane2, OURS_SMALL)):
        for cp in cps:
            mine, bw_mine = measure(path, cp)
            entry = {"codepoint": f"U+{cp:04X}", "our_font": group, "ours": mine, "references": []}
            for rname, rpath, rindex in refs:
                r = measure(rpath, cp, rindex)
                if r is None:
                    entry["references"].append({"font": rname, "covered": False})
                    continue
                m_r, bw_r = r
                sc = P.pair_score(bw_mine, mine["components"], mine["holes"], bw_r, m_r["components"], m_r["holes"]) if not m_r["empty_render"] else None
                entry["references"].append({"font": rname, "covered": True, "empty_render": m_r["empty_render"], "holes": m_r["holes"],
                                            "components": m_r["components"], "hole_count_mismatch": m_r["holes"] != mine["holes"],
                                            "score_ours_vs_ref": sc})
            result["our_standard_codepoints"].append(entry)

    with open(a.out_json, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    for c in result["conditions"]:
        print(c["candidate"], "| mapped", c["mapped_in_both"], "empty", c["empty_renders_excluded"], "n", c["n"], "| score median", c["score_median"],
              "p90", c["score_p90"], "min", c["score_min"], "max", c["score_max"], "| hole mismatch", c["hole_count_mismatch"], "| comp diff>=2",
              c["component_count_diff_ge2"], "| share>0.053:", c["share_of_scores_above_0_053"])
    for e in result["our_standard_codepoints"]:
        o = e["ours"]
        print(e["codepoint"], e["our_font"], "ours(holes/comps):", (o["holes"], o["components"]), "|",
              "; ".join(f"{r['font']}: " + ("uncovered" if not r["covered"] else f"holes={r['holes']} comps={r['components']} mis={r['hole_count_mismatch']} score={r['score_ours_vs_ref']['score'] if r['score_ours_vs_ref'] else None}")
                        for r in e["references"]))


if __name__ == "__main__":
    main()
