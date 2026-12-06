"""Split a real compound glyph of the font into its two components by labelling each contour against template glyphs
(the standalone forms of the two components squeezed into their share of the glyph). Left/right and above/below.
Every contour gets a label and a margin (difference of the two mean distances, font units)."""
import os
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import REPO                  # the shared table of this event
sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_songti_components import contours, bbox

FONTS = str(REPO / 'apps/guji-preview-grid/public/fonts') + '/'
DEBUG = bool(os.environ.get('SPLIT_DEBUG'))
K = 1                      # pixels per font unit
X0, Y0, W, H = 120, 1100, 1240, 1800   # canvas: px x = x + X0 ; px y = Y0 - y  (font units, y up)
_font = {}
def font(name):
    if name not in _font:
        _font[name] = TTFont(FONTS + name, lazy=False, recalcTimestamp=False)
    return _font[name]
def which_font(ch):
    for n in ('guji-plane0.ttf', 'guji-plane2.ttf'):
        if ord(ch) in font(n).getBestCmap():
            return n
    return None
def canvas():
    return Image.new('L', (W, H), 255)
def ink_box(a):
    ys, xs = np.where(a)
    return (xs.min() - X0, Y0 - ys.max(), xs.max() - X0, Y0 - ys.min())      # font units
def glyph_parts(fontname, ch):
    """(pens, full ink, per-contour ink, ink box in font units)"""
    f = font(fontname); pens = contours(f, ch)
    fb = FontBuilder(1024, isTTF=True)
    names = ['.notdef'] + [f'c{i}' for i in range(len(pens))]
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({0xE000 + i: f'c{i}' for i in range(len(pens))})
    glyf = {}
    for i, p in enumerate(pens):
        tp = TTGlyphPen(None); p.replay(tp); glyf[f'c{i}'] = tp.glyph()
    glyf['.notdef'] = TTGlyphPen(None).glyph()
    fb.setupGlyf(glyf)
    # Pillow places a glyph by its left bearing when the anchor starts with 'l', so the bearing must be the true xMin
    fb.setupHorizontalMetrics({n: (1024, int(glyf[n].xMin) if glyf[n].numberOfContours else 0) for n in names})
    fb.setupHorizontalHeader(ascent=1024, descent=-176)
    fb.setupNameTable({'familyName': 'split', 'styleName': 'R', 'uniqueFontIdentifier': 'split', 'fullName': 'split', 'psName': 'split'})
    fb.setupPost(); buf = BytesIO(); fb.save(buf)
    face = ImageFont.truetype(BytesIO(buf.getvalue()), 1024 * K)
    parts = []
    for i in range(len(pens)):
        im = canvas()
        try:
            ImageDraw.Draw(im).text((X0, Y0), chr(0xE000 + i), font=face, fill=0, anchor='ls')
        except OSError:                      # a contour FreeType cannot rasterise (degenerate): counts as no ink
            pass
        parts.append(np.asarray(im) < 128)
    full = parts[0].copy()
    for p in parts[1:]:
        full |= p
    return pens, full, parts, ink_box(full)
_face = {}
def real_face(n):
    """Pillow face of a project font, loaded once (the files are 17–40 MB)"""
    if n not in _face:
        _face[n] = ImageFont.truetype(FONTS + n, 1024 * K)
    return _face[n]
def template(ch, box):
    """standalone `ch` squeezed into `box` (font units) on the same canvas; None when no small font has it"""
    n = which_font(ch)
    if n is None:
        return None
    face = real_face(n)
    im = canvas(); ImageDraw.Draw(im).text((X0, Y0), ch, font=face, fill=0, anchor='ls')
    a = np.asarray(im)
    ys, xs = np.where(a < 128)
    crop = Image.fromarray(a[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    w, h = max(1, int(round(box[2] - box[0]))), max(1, int(round(box[3] - box[1])))
    out = canvas()
    out.paste(crop.resize((w, h), Image.BILINEAR), (int(round(box[0])) + X0, Y0 - int(round(box[3]))))
    return np.asarray(out) < 128
def label(parts, df, ds):
    """labels, margins and the ink-weighted mean of the smaller distance (the cost of a labelling)"""
    labels, margins, cost, ink = [], [], 0.0, 0
    for m in parts:
        p, q = float(df[m].mean()), float(ds[m].mean())
        labels.append(0 if p < q else 1); margins.append(round(abs(p - q) / K, 1))
        cost += min(p, q) * int(m.sum()); ink += int(m.sum())
        if DEBUG:
            print('   d_first %.1f d_second %.1f ink %d' % (p, q, int(m.sum())))
    return labels, margins, cost / max(ink, 1)
def split(fontname, ch, first, second, horizontal=True, rounds=2):
    """the first cut is chosen among several by the cost of the labelling it gives, then the boxes of the two
    labelled groups replace the first guess and the labelling is repeated until it settles"""
    pens, full, parts, box = glyph_parts(fontname, ch)
    if which_font(first) is None or which_font(second) is None:
        return dict(ok=False, why=f'template missing: {first} / {second}')
    best = None
    for f in ((0.30, 0.36, 0.42, 0.48, 0.54, 0.60, 0.66) if horizontal else (0.38, 0.44, 0.50, 0.56, 0.62, 0.70)):
        if horizontal:
            cut = box[0] + f * (box[2] - box[0]); bf, bs = (box[0], box[1], cut, box[3]), (cut, box[1], box[2], box[3])
        else:
            cut = box[3] - f * (box[3] - box[1]); bf, bs = (box[0], cut, box[2], box[3]), (box[0], box[1], box[2], cut)
        tf, ts = template(first, bf), template(second, bs)
        if tf is None or ts is None:
            return dict(ok=False, why=f'template missing: {first if tf is None else second}')
        labels, margins, cost = label(parts, ndimage.distance_transform_edt(~tf), ndimage.distance_transform_edt(~ts))
        if 0 < sum(labels) < len(labels) and (best is None or cost < best[0]):
            best = (cost, bf, bs, labels, margins)
    if best is None:
        return dict(ok=False, why='no cut separates the contours')
    cost, bf, bs, labels, margins = best
    seen = {tuple(labels)}
    for _ in range(rounds):
        nb, ns = union_box(pens, labels, 0), union_box(pens, labels, 1)
        if not nb or not ns:
            break
        bf, bs = nb, ns
        tf, ts = template(first, bf), template(second, bs)
        new, margins, cost = label(parts, ndimage.distance_transform_edt(~tf), ndimage.distance_transform_edt(~ts))
        if 0 < sum(new) < len(new) and tuple(new) not in seen:
            labels = new; seen.add(tuple(new))
        else:
            break
    return dict(ok=True, labels=labels, margins=margins, pens=pens, box=box, boxes=(bf, bs), cost=cost)
def union_box(pens, labels, which):
    sel = [p for p, l in zip(pens, labels) if l == which]
    if not sel:
        return None
    bs = [bbox(p) for p in sel]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
if __name__ == '__main__':
    sys.path.insert(0, str(REPO / 'docs/research/evidence/2026-12-03-descriptive-chars/scripts'))
    import idslib as L, time
    for arg in sys.argv[1:]:
        ch, role = arg.split(':')
        t0 = time.time()
        t = [x for x in L.IDS.get(ord(ch), []) if x[0] in '⿰⿱'][0]
        n = which_font(ch)
        r = split(n, ch, t[1], t[2], horizontal=role in ('left', 'right'))
        w = 0 if role in ('left', 'above') else 1
        b = union_box(r['pens'], r['labels'], w)
        print(f"{arg} {L.show(t)} [{n[5:-4]}] box={[round(v) for v in b] if b else None} labels={''.join(map(str, r['labels']))} margins={r['margins']} {time.time()-t0:.1f}s")
