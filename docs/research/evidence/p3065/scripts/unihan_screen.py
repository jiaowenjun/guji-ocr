# -*- coding: utf-8 -*-
"""Is the form encoded after all? Every character Unihan files under the water radical (kRSUnicode 85.*) is drawn from HanaMin (a
system font that has the supplementary planes, so that one face draws every candidate alike) and measured against the
printed cell with the project's ruler (guji_pua_patch.norm_ink + chamfer — the ruler the same-form sweeps use).

Three lists, each looked at on a contact sheet with the printed cell leading:
- ranking: all water-radical characters by distance;
- residual: the characters of residual strokes 10–12 (the right part has 11 strokes by Unihan, 氵 3: the form would be filed as 85.11;
  one stroke either way for counting differences), ranked by distance, the nearest 40 on a sheet;
- holes: of those, the characters whose right half shows at least two enclosed holes above and one below (the printed right half has a
  net on top and a mouth at the bottom).
A ranking is not a proof of absence; the sheets are what was reviewed. This script was consolidated from four scratch scripts of the
survey (unihan_shape.py, water_sheets.py, hole_filter.py, sheet_of.py); the numbers are the same method run on the event's own crop.
The query is the same file the same-form search used (queries/scan-original.png).

    var/venvs/scan-grid/bin/python unihan_screen.py"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, HANA, OUT, REPO, T  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import chamfer, norm_ink  # noqa: E402

RS = REPO / 'var/unihan/Unihan_IRGSources.txt'
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 11)


def water_radical():
    cps = {}
    for line in RS.read_text(encoding='utf-8').splitlines():
        if '\tkRSUnicode\t' in line:
            cp, _, v = line.split('\t')
            for item in v.split(','):
                item = item.replace("'", '')
                if item.split('.')[0] == '85':
                    cps.setdefault(int(cp[2:], 16), item)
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


def holes(a):
    """enclosed holes of the right half (past 45% of the ink's width), above and below 48% of the ink's height"""
    ys, xs = np.where(a)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    pad = np.pad(~a, 1, constant_values=True)
    lab, k = ndimage.label(pad)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])))
    upper = lower = 0
    for i in range(1, k + 1):
        if i in border:
            continue
        hy, hx = np.where(lab == i)
        if len(hy) < 12:                       # specks
            continue
        cx, cy = hx.mean(), hy.mean()
        if cx > x0 + 0.45 * (x1 - x0):
            if cy < y0 + 0.48 * (y1 - y0):
                upper += 1
            else:
                lower += 1
    return upper, lower


def sheet(path, rows, px=84, per=20):
    """the printed cell first, then the characters drawn from HanaMin, labelled with code and residual strokes"""
    rows = list(rows)
    cell = px + 22
    cols = per
    lines = (len(rows) + cols - 1) // cols
    im = Image.new('L', (cols * cell, lines * cell + 60), 235)
    d = ImageDraw.Draw(im)
    pc = Image.open(REPO / T['scan_original']).convert('L')
    pc = pc.resize((round(pc.width * px / pc.height), px), Image.LANCZOS)
    im.paste(pc, (8, 4))
    d.text((6, 4 + px + 2), 'print @3065', font=LABEL, fill=0)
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
    query = np.asarray(Image.open(REPO / T['scan_original']).convert('L')) < 128
    q = norm_ink(query)
    cps = water_radical()
    scored = []
    for cp in sorted(cps):
        a = render(cp)
        if not a.any():
            continue
        try:
            scored.append((float(chamfer(q, norm_ink(a))), cp))
        except ValueError:
            pass
    scored.sort()
    rank = {cp: i for i, (_, cp) in enumerate(scored)}
    code = lambda cp: f'U+{cp:05X}'                                                                  # noqa: E731
    row = lambda s, cp: dict(code=code(cp), rs=residual(cps[cp]), chamfer=round(s, 3))                # noqa: E731
    ranking = dict(query=T['scan_original'], ruler='guji_pua_patch.norm_ink (128 grid) + chamfer; HanaMin A/B at 220 px',
                   unihan_file=str(RS.relative_to(REPO)), unihan_file_sha256=__import__('hashlib').sha256(RS.read_bytes()).hexdigest(),
                   water_radical_characters=len(cps), drawn=len(scored), top40=[row(s, cp) for s, cp in scored[:40]])
    (OUT / 'ranking.json').write_text(json.dumps(ranking, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    res = sorted(((s, cp) for s, cp in scored if residual(cps[cp]) is not None and 10 <= residual(cps[cp]) <= 12))
    by_residual = {}
    for s, cp in scored:
        r = residual(cps[cp])
        by_residual[r] = by_residual.get(r, 0) + 1
    (OUT / 'residual-10-12.json').write_text(json.dumps(dict(
        range=[10, 12], why='the right part \U000262B4 has 11 strokes by Unihan (kTotalStrokes), 氵 3: the form would be filed as 85.11; one stroke either way',
        drawn=len(res), per_residual={str(k): v for k, v in sorted(by_residual.items(), key=lambda kv: (kv[0] is None, kv[0]))},
        all=[row(s, cp) for s, cp in res]), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    kept = []
    for s, cp in res:
        up, lo = holes(render(cp))
        if up >= 2 and lo >= 1:
            kept.append(dict(**row(s, cp), upper_holes=up, lower_holes=lo, rank_in_range=res.index((s, cp)) + 1))
    (OUT / 'holes-10-12.json').write_text(json.dumps(dict(
        range=[10, 12], rule='right half (past 45% of the ink width): at least two enclosed holes above 48% of the ink height and one below',
        drawn=len(res), kept=len(kept), keep=kept), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    sizes = dict(
        ranking_top40=sheet(FIG / 'screen-ranking-top40.png', ranking['top40']),
        residual_top40=sheet(FIG / 'screen-residual-top40.png', [row(s, cp) for s, cp in res[:40]]),
        holes_kept=sheet(FIG / 'screen-holes-kept.png', kept))
    (OUT / 'sheets.json').write_text(json.dumps(sizes, indent=1) + '\n', encoding='utf-8')
    print('water-radical characters', len(cps), '| drawn', len(scored), '| residual 10–12', len(res), '| holes kept', len(kept))
    print('nearest', [(r['code'], r['rs'], r['chamfer']) for r in ranking['top40'][:8]])
    print('nearest of residual 10–12', [(r['code'], r['rs'], r['chamfer']) for r in [row(s, cp) for s, cp in res[:8]]])
    print('sheets', sizes)


if __name__ == '__main__':
    main()
