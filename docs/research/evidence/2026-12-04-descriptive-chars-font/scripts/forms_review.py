"""Review of the analogy search: one row per component and position; for each analogy shown, the whole glyph with the
wanted component filled red and the other part filled blue (contours as labelled by the splitter), then the extracted
half alone in black. The chosen group first; when it has fewer than three members, analogies of the other groups follow
so that the disagreement can be seen.

    python3 forms_review.py        → figures/<event>/forms-review-<n>.png
The sheets were read by the assistant (2026-12-05): every chosen half is complete and carries no stroke of the other part."""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import EVID, FIG  # noqa: E402
import splitter as S  # noqa: E402

PX, ROWS = 170, 5
LABEL = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)


def placed(mask, box, px):
    """mask (canvas: px x = x + S.X0, px y = S.Y0 - y) cut to `box` in font units, scaled and centred in a px × px image"""
    x0, y0, x1, y1 = box
    sub = mask[int(round(S.Y0 - y1)):int(round(S.Y0 - y0)) + 1, int(round(x0 + S.X0)):int(round(x1 + S.X0)) + 1]
    sc = px / max(sub.shape[1], sub.shape[0])
    im = Image.fromarray((sub * 255).astype('uint8')).resize((max(int(round(sub.shape[1] * sc)), 1), max(int(round(sub.shape[0] * sc)), 1)), Image.BILINEAR)
    out = Image.new('L', (px, px), 0)
    out.paste(im, ((px - im.width) // 2, (px - im.height) // 2))
    return out


def colour(h, w, px):
    parts = S.glyph_parts(h['font'], h['char'])[2]
    full = np.zeros_like(parts[0])
    for p in parts:
        full |= p
    ys, xs = np.where(full)
    allb = (xs.min() - S.X0, S.Y0 - ys.max(), xs.max() - S.X0, S.Y0 - ys.min())
    whole = Image.new('RGB', (px, px), 'white')
    half = Image.new('RGB', (px, px), 'white')
    for p, lab in zip(parts, h['labels']):
        if not p.any():
            continue
        m = placed(p, allb, px)
        whole.paste((214, 39, 40) if lab == w else (48, 86, 200), (0, 0), m)
        if lab == w:
            half.paste((0, 0, 0), (0, 0), placed(p, h['box'], px))
    return whole, half


def main():
    pairs = json.loads((EVID / 'forms.json').read_text())['pairs']
    tiles = []
    for r in pairs:
        gs = r['groups'] if r['ok'] else []
        shown = (gs[0] if gs else [])[:3]
        for g in gs[1:]:
            shown += g[:3 - len(shown)]
        tiles.append((r, shown[:3]))
    FIG.mkdir(parents=True, exist_ok=True)
    made = []
    for p0 in range(0, len(tiles), ROWS):
        part = tiles[p0:p0 + ROWS]
        im = Image.new('RGB', (230 + 3 * 2 * (PX + 6), len(part) * (PX + 22) + 8), 'white')
        d = ImageDraw.Draw(im)
        for k, (r, shown) in enumerate(part):
            y = 6 + k * (PX + 22)
            gs = r['groups'] if r['ok'] else []
            d.text((6, y + 4), f"{r['ids']} : {r['role']}", font=LABEL, fill='black')
            d.text((6, y + 24), 'no analogy' if not shown else f"groups {[len(g) for g in gs][:5]}", font=LABEL, fill='black')
            d.text((6, y + 44), f"box {[round(v) for v in gs[0][0]['box']]}" if gs else '', font=LABEL, fill='black')
            d.text((6, y + 64), f"{gs[0][0]['contours']} contours" if gs else '', font=LABEL, fill='black')
            for j, h in enumerate(shown):
                which = next((i for i, g in enumerate(gs) if h in g), None)
                x = 230 + j * 2 * (PX + 6)
                d.text((x, y - 10), f"{h['char']} {h['cp']} {h['font'][5:-4]} g{which}", font=LABEL, fill='black')
                whole, half = colour(h, 0 if r['role'] in ('left', 'above') else 1, PX)
                im.paste(whole, (x, y + 8))
                im.paste(half, (x + PX + 6, y + 8))
        out = FIG / f'forms-review-{p0 // ROWS}.png'
        im.save(out)
        made.append(out)
    print('\n'.join(f'{p.relative_to(FIG.parent.parent.parent.parent)} {Image.open(p).size}' for p in made))


if __name__ == '__main__':
    main()
