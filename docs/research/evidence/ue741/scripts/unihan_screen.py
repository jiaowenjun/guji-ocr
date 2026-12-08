# -*- coding: utf-8 -*-
"""Is the form encoded after all? Every character Unihan files under the fire radical (kRSUnicode 86.*) is drawn from
HanaMin (a system font that has the supplementary planes, so that one face draws every candidate alike) and measured
against the printed cell with the project's ruler (guji_pua_patch.norm_ink + chamfer — the ruler the same-form sweeps use).

Three lists, each looked at on a sheet with the printed cell leading (figures/ue741/screen-*.png):
- ranking: all fire-radical characters by distance, the nearest 40;
- residual: the characters of residual strokes 10–12 (the right part \U00022029 has 15 strokes by Unihan, 火 4: the form
  would be filed as 86.11; one stroke either way for counting differences), ranked by distance, the nearest 40;
- fire: of all fire-radical characters, those whose left half is nearest to the printed fire (left 45% of the ink against
  the left 45% of the printed cell), the nearest 40 — the form must be among them if it is encoded under the radical.
A ranking is not a proof of absence; the sheets are what was reviewed. The query is the crop the same-form search used
(queries/occ1-scan-original.png). Writes <event>/unihan-screen/*.json.

    var/venvs/scan-grid/bin/python unihan_screen.py"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, REPO, RIGHT, T  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import chamfer, norm_ink  # noqa: E402

RS = REPO / 'var/unihan/Unihan_IRGSources.txt'
OUT = EVID / 'unihan-screen'
HANA = {'A': Path.home() / 'Library/Fonts/HanaMinA.ttf', 'B': Path.home() / 'Library/Fonts/HanaMinB.ttf'}   # reading aid only: has the SIP
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 11)
RADICAL = '86'          # 火
LEFT = 0.45             # the left 45% of the ink's width is the fire's half


def unihan(field):
    out = {}
    for line in RS.read_text(encoding='utf-8').splitlines():
        if f'\t{field}\t' in line:
            cp, _, v = line.split('\t')
            out.setdefault(int(cp[2:], 16), v)
    return out


def radical_characters(rs):
    cps = {}
    for cp, v in rs.items():
        for item in v.split(','):
            item = item.replace("'", '')
            if item.split('.')[0] == RADICAL:
                cps.setdefault(cp, item)
    return cps


def residual(rs):
    try:
        return int(rs.split('.')[1].strip("'"))
    except ValueError:
        return None


def render(cp):
    face = ImageFont.truetype(str(HANA['A' if cp <= 0xFFFF else 'B']), 220)
    im = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(im).text((44, 44), chr(cp), font=face, fill=0)
    return np.asarray(im) < 128


def left_half(a):
    """the left 45% of the ink's width, normalized with the project's ruler"""
    ys, xs = np.where(a)
    x0, x1 = xs.min(), xs.max()
    cut = a[:, :x0 + int(round(LEFT * (x1 - x0))) + 1]
    return norm_ink(cut)


def sheet(path, rows, px=84, per=20):
    """the printed cell first, then the characters drawn from HanaMin, labelled with code and residual strokes"""
    rows = list(rows)
    cell = px + 22
    cols = per
    lines = (len(rows) + cols - 1) // cols
    im = Image.new('L', (cols * cell, lines * cell + 60), 235)
    d = ImageDraw.Draw(im)
    pc = Image.open(EVID / 'queries' / 'occ1-scan-original.png').convert('L')
    pc = pc.resize((round(pc.width * px / pc.height), px), Image.LANCZOS)
    im.paste(pc, (8, 4))
    d.text((6, 4 + px + 2), f"print @{T['page']}", font=LABEL, fill=0)
    for i, r in enumerate(rows):
        cp = int(r['code'][2:], 16)
        x, y = ((i + 1) % cols) * cell, ((i + 1) // cols) * cell + 60
        f = ImageFont.truetype(str(HANA['A' if cp <= 0xFFFF else 'B']), px)
        d.text((x + cell // 2, y + px // 2), chr(cp), font=f, fill=0, anchor='mm')
        d.text((x + 3, y + px + 2), r['code'][2:] + ' r' + str(r.get('rs')), font=LABEL, fill=0)
    im.save(path)
    return list(im.size)


def main():
    OUT.mkdir(exist_ok=True)
    total = unihan('kTotalStrokes')
    raw_strokes = total[ord(RIGHT)]
    assert ',' not in raw_strokes, ('two stroke counts in Unihan; look at them', raw_strokes)
    strokes = int(raw_strokes)
    expect = strokes - 4                                      # 火 has four strokes
    lo, hi = expect - 1, expect + 1
    query = np.asarray(Image.open(EVID / 'queries' / 'occ1-scan-original.png').convert('L')) < 128
    q, q_left = norm_ink(query), left_half(query)
    rs = unihan('kRSUnicode')
    cps = radical_characters(rs)
    scored = []
    for cp in sorted(cps):
        a = render(cp)
        if not a.any():
            continue
        try:
            scored.append((float(chamfer(q, norm_ink(a))), float(chamfer(q_left, left_half(a))), cp))
        except ValueError:
            pass
    scored.sort()
    code = lambda cp: f'U+{cp:05X}'                                                                  # noqa: E731
    by_distance = lambda s, cp: dict(code=code(cp), rs=residual(cps[cp]), chamfer=round(s, 3))       # noqa: E731
    common = dict(query='queries/occ1-scan-original.png', ruler='guji_pua_patch.norm_ink (128 grid) + chamfer; HanaMin A/B at 220 px',
                  unihan_file=str(RS.relative_to(REPO)), unihan_file_sha256=hashlib.sha256(RS.read_bytes()).hexdigest())
    ranking = dict(**common, radical=RADICAL, radical_characters=len(cps), drawn=len(scored), top40=[by_distance(s, cp) for s, _, cp in scored[:40]])
    (OUT / 'ranking.json').write_text(json.dumps(ranking, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    res = [(s, l, cp) for s, l, cp in scored if residual(cps[cp]) is not None and lo <= residual(cps[cp]) <= hi]
    by_residual = {}
    for s, l, cp in scored:
        r = residual(cps[cp])
        by_residual[r] = by_residual.get(r, 0) + 1
    (OUT / 'residual.json').write_text(json.dumps(dict(
        **common, range=[lo, hi], why=f'the right part U+{ord(RIGHT):X} has {strokes} strokes by Unihan (kTotalStrokes), 火 4: the form would be filed as {RADICAL}.{expect}; one stroke either way',
        drawn=len(res), per_residual={str(k): v for k, v in sorted(by_residual.items(), key=lambda kv: (kv[0] is None, kv[0]))},
        all=[dict(**by_distance(s, cp), left_against_the_printed_fire=round(l, 3)) for s, l, cp in res]), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    # the left half against the printed fire: where the nearest forty end
    by_left = sorted(scored, key=lambda t: t[1])
    fire_rows = [dict(**by_distance(s, cp), left_against_the_printed_fire=round(l, 3), rank_by_distance=scored.index((s, l, cp)) + 1) for s, l, cp in by_left[:40]]
    (OUT / 'fire.json').write_text(json.dumps(dict(
        **common, rule=f'left {int(LEFT * 100)}% of the ink against the left {int(LEFT * 100)}% of the printed cell, normalized with the same ruler',
        left_distances_of_the_nearest_40=[r['left_against_the_printed_fire'] for r in fire_rows], drawn=len(scored), top40=fire_rows), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    sizes = dict(
        ranking_top40=sheet(FIG / 'screen-ranking-top40.png', ranking['top40']),
        residual_top40=sheet(FIG / 'screen-residual-top40.png', [by_distance(s, cp) for s, _, cp in res[:40]]),
        fire_left_top40=sheet(FIG / 'screen-fire-left-top40.png', fire_rows))
    (OUT / 'sheets.json').write_text(json.dumps(sizes, indent=1) + '\n', encoding='utf-8')
    print('fire-radical characters', len(cps), '| drawn', len(scored), '| residual', lo, '–', hi, len(res), '| sheets', sizes)
    print('nearest by distance', [(r['code'], r['rs'], r['chamfer']) for r in ranking['top40'][:8]])
    print('nearest of residual', [(r['code'], r['rs'], r['chamfer']) for r in [by_distance(s, cp) for s, _, cp in res[:8]]])
    print('nearest by the left half', [(r['code'], r['rs'], r['left_against_the_printed_fire'], r['rank_by_distance']) for r in fire_rows[:12]])


if __name__ == '__main__':
    main()
