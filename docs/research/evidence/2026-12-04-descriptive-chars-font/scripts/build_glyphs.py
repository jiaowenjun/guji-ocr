"""Final glyphs for the descriptive-character targets (2026-12-04 event).

A component is taken, at scale 1 and in place, from a real compound glyph of the same font in which it plays the same
role (forms.py: analogies found through the CHISE IDS index and split contour by contour against template glyphs); where
no analogy exists the standalone glyph is used. Both parts are laid between the face edges; a part that does not fit is
condensed along one axis with its stroke thickness kept as far as the room allows (condense(): units that carry strokes
standing across the axis keep their size, the white between them shrinks; strokes thin only when the part is too dense).
When the natural sizes do not fit, the split between the two parts is searched and the one with the least thinning and
cramping wins (fit()).

    python3 build_glyphs.py [target …]
Reads <event>/forms.json; writes one package per target into <event>/packages/<key>/ (recipe.json in the schema of
tools/fonts/guji_pua_patch.py build_compose, glyph.svg, glyph-{220,72,40,24}.png) and <event>/build-log.json.
Nothing here touches the production fonts, the registry or the patch log; the recipes are copied to
tools/fonts/sources/ by freeze.py."""
import hashlib
import json
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID, SOURCES, FONTS  # noqa: E402
import specs  # noqa: E402
import splitter as S  # noqa: E402
from guji_songti_components import contours  # noqa: E402,401
from guji_pua_patch import norm_ink, chamfer  # noqa: E402

FACE = (36, -130, 1004, 848)         # inner design box of the small fonts (units), read off the real compounds
GAP = 20                             # smallest distance kept between two parts (units)
WHITE_WEIGHT = 0.6                   # assistant's number: how much squeezed white counts against thinned strokes (score())
FLOOR_SHARE = 1 / 3                  # assistant's number: no part is squeezed below a third of the room
VERTICAL_ORIGIN = 870                # plane0 convention: vmtx top side bearing = 870 − yMax (read off 一口田日國永)
ROLES = {'lr': ('left', 'right'), 'tb': ('above', 'below'), 'ge': ('enclosing', 'inside')}
CN_AXIS = {0: 'x', 1: 'y'}
CN_ROLE = {'left': '左', 'right': '右', 'above': '上', 'below': '下', 'enclosing': '外包', 'inside': '里面'}   # recipe texts are in Simplified, like the registry


def sha(b):
    return hashlib.sha256(b).hexdigest()


def glyph_sha(font, ch):
    f = S.font(font)
    name = f.getBestCmap()[ord(ch)]
    return sha(f['glyf'][name].compile(f['glyf']))


def ubox(pens):
    from guji_songti_components import bbox
    bs = [bbox(p) for p in pens]
    return [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]


def map_points(pens, fx=None, fy=None):
    """apply fx to every x and fy to every y; keeps the pen operations (points become integers)"""
    out = []
    for p in pens:
        q = RecordingPen()
        for op, args in p.value:
            new = []
            for a in args:
                if a is None:
                    new.append(None)
                else:
                    x, y = a
                    new.append((int(round(fx(x))) if fx else x, int(round(fy(y))) if fy else y))
            q.value.append((op, tuple(new)))
        out.append(q)
    return out


def path_of(pens):
    rec = RecordingPen()
    for p in pens:
        p.replay(rec)
    sp = SVGPathPen(None)
    rec.replay(sp)
    return sp.getCommands()


# ---------------------------------------------------------------- true raster through a scratch font (FreeType applies the winding rules)
CANVAS = (-60, -260, 1084, 1084)     # font units covered: px x = (x - CANVAS[0]) * k, px y = (CANVAS[3] - y) * k


def scratch_font(pens_list, px, ascent=1024, descent=-176, cp0=0xE000):
    """font of `px` pixels per em with one glyph per entry at cp0 + i, in their own coordinates"""
    fb = FontBuilder(1024, isTTF=True)
    names = ['.notdef'] + [f'c{i}' for i in range(len(pens_list))]
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({cp0 + i: f'c{i}' for i in range(len(pens_list))})
    glyf = {}
    for i, pens in enumerate(pens_list):
        tp = TTGlyphPen(None)
        for p in pens:
            p.replay(tp)
        glyf[f'c{i}'] = tp.glyph()
    glyf['.notdef'] = TTGlyphPen(None).glyph()
    fb.setupGlyf(glyf)
    # Pillow places a glyph by its left bearing when the anchor starts with 'l', so the bearing must be the true xMin
    fb.setupHorizontalMetrics({n: (1024, int(glyf[n].xMin) if glyf[n].numberOfContours else 0) for n in names})
    fb.setupHorizontalHeader(ascent=ascent, descent=descent)
    fb.setupVerticalMetrics({n: (1024, 0) for n in names})
    fb.setupVerticalHeader(ascent=870, descent=-154)
    fb.setupOS2()
    fb.setupNameTable({'familyName': 'glyph check', 'styleName': 'Regular', 'uniqueFontIdentifier': 'glyphcheck', 'fullName': 'glyph check', 'psName': 'glyphcheck'})
    fb.setupPost()
    fb.setupMaxp()
    buf = BytesIO()
    fb.save(buf)
    return buf.getvalue()


def ink_of(face, ch, k):
    W, H = int((CANVAS[2] - CANVAS[0]) * k), int((CANVAS[3] - CANVAS[1]) * k)
    im = Image.new('L', (W, H), 255)
    ImageDraw.Draw(im).text((-CANVAS[0] * k, CANVAS[3] * k), ch, font=face, fill=0, anchor='ls')
    return np.asarray(im) < 128


def raster(pens_list, k=2):
    """ink of each contour set, rendered through FreeType: [array]"""
    face = ImageFont.truetype(BytesIO(scratch_font(pens_list, 1024 * k)), 1024 * k)
    return [ink_of(face, chr(0xE000 + i), k) for i in range(len(pens_list))]


def image_of(pens, px):
    """the glyph rendered at px pixels per em, cut to its ink (what the app shows at that size)"""
    face = ImageFont.truetype(BytesIO(scratch_font([pens], px)), px)
    W = int(px * 1.3)
    im = Image.new('L', (W, W), 255)
    ImageDraw.Draw(im).text((px * 0.15, px * 0.15 + px * 0.86), chr(0xE000), font=face, fill=0, anchor='ls')
    a = np.asarray(im)
    ys, xs = np.where(a < 250)                 # small sizes render as light grey only
    return im.crop((xs.min() - 2, ys.min() - 2, xs.max() + 3, ys.max() + 3))


def tool_score(pens, cp, target_font, mask_path):
    """the gate score exactly as tools/fonts/guji_pua_patch.py computes it: the glyph rendered from a font file of the
    target font's ascent / descent at 220 px into a 440 × 440 canvas, against the print mask"""
    tf = S.font(target_font)
    hhea = tf['hhea']
    face = ImageFont.truetype(BytesIO(scratch_font([pens], 220, hhea.ascent, hhea.descent, cp0=cp)), 220)
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(cp), font=face, fill=0)
    mask = np.asarray(Image.open(mask_path).convert('L')) < 128
    return float(chamfer(norm_ink(np.asarray(image) < 128), norm_ink(mask)))


# ---------------------------------------------------------------- condensing with the stroke thickness kept
def unit_grid(ink, k):
    """ink per unit of the canvas: grid[row from the top, column]"""
    H, W = ink.shape
    return ink.reshape(H // k, k, W // k, k).any(axis=(1, 3))


def stroke_profile(ink, axis, k, L=140):
    """per unit along the axis (0 = x columns, 1 = y rows from the bottom): in how many units along the other axis the
    column carries ink that belongs to a run shorter than L units — the vertical extent of strokes standing across the
    axis. A long run is a stroke lying along the axis (or a merged junction) and does not count: its thickness lives
    along the other axis and is not touched by a compression along this one. L = 140 keeps every stroke steeper than
    about 19° on the stroke side (the cross-section of a 45-unit stroke at 19°)."""
    a = ink if axis == 0 else ink.T[::-1]
    H, W = a.shape
    flat = np.concatenate([a, np.zeros((H, 1), bool)], axis=1).ravel()
    cut = np.flatnonzero(flat[1:] != flat[:-1]) + 1
    starts = np.concatenate([[0], cut])
    ends = np.concatenate([cut, [len(flat)]])
    values = flat[starts]
    lengths = ends - starts
    short = np.repeat(values & (lengths < L * k), lengths).reshape(H, W + 1)[:, :W]
    return short.reshape(H, W // k, k).sum(axis=(0, 2)) / k


def condense(pens, axis, target, k_white_min=0.20, k_ink_min=0.60, k=2, L=140, T=60.0, smooth=9):
    """condense along `axis` (0 = x, 1 = y) so that the ink box measures `target` units, keeping the stroke thickness:
    the scale of each column / row follows its stroke profile — units that carry at least the cross-section of one
    stroke standing across the axis (T) keep their size (k_ink = 1), free units take the compression (k_white); the map
    is one continuous piecewise-linear function of x (y), so contours stay connected. Strokes thin (k_ink < 1) only when
    the part is too dense to take the whole reduction out of the white."""
    ink = raster([pens], k)[0]
    grid = unit_grid(ink, k)
    has = grid.any(axis=0) if axis == 0 else grid.any(axis=1)[::-1]
    v = stroke_profile(ink, axis, k, L)
    box = ubox(pens)
    first = int(CANVAS[0]) if axis == 0 else int(CANVAS[1])
    idx = np.flatnonzero(has)
    u0, u1 = int(idx[0]), int(idx[-1]) + 1
    lo = first + u0
    total = u1 - u0
    outline_lo, outline_w = (box[0], box[2] - box[0]) if axis == 0 else (box[1], box[3] - box[1])
    assert abs(lo - outline_lo) <= 2 and abs(total - outline_w) <= 3, (lo, outline_lo, total, outline_w)
    vv = v[u0:u1]
    if smooth > 1:
        vv = ndimage.uniform_filter1d(vv, size=smooth, mode='nearest')
    g = np.clip(vv / T, 0, 1)
    if target >= total:
        k_ink = k_white = target / total
    else:
        k_ink, k_white = 1.0, (target - g.sum()) / max((1 - g).sum(), 1e-9)
        if k_white < k_white_min:
            k_white = k_white_min
            k_ink = (target - k_white * (1 - g).sum()) / max(g.sum(), 1e-9)
            k_ink = max(k_ink, k_ink_min)
        width = k_ink * g.sum() + k_white * (1 - g).sum()
        if width > target:              # denser than the limits allow: everything is scaled down further, the ratio kept
            k_ink, k_white = k_ink * target / width, k_white * target / width
    kk = k_ink * g + k_white * (1 - g)
    F = np.concatenate([[0.0], kk.cumsum()])
    assert abs(F[-1] - target) < 1e-6, (F[-1], target)

    def f(u):
        t = min(max(u - lo, 0.0), total)
        i = min(int(t), total - 1)
        return lo + F[i] + (t - i) * (F[i + 1] - F[i])
    out = map_points(pens, f if axis == 0 else None, f if axis == 1 else None)
    return out, dict(axis=CN_AXIS[axis], source=total, target=round(float(target), 1), k_ink=round(float(k_ink), 3), k_white=round(float(k_white), 3),
                     stroke_bearing_units=int(round(float(g.sum()))))


def extent(part, axis):
    return part['box'][2] - part['box'][0] if axis == 0 else part['box'][3] - part['box'][1]


def score(info):
    """what a condensing costs, quadratic in both distortions so that a large one on one part is worse than two small
    ones: strokes thinned (the scale lost on stroke-bearing units) weighs WHITE_WEIGHT times as much as white squeezed"""
    thin = (1 - info['k_ink']) ** 2 * info['stroke_bearing_units']
    cramp = WHITE_WEIGHT * (1 - info['k_white']) ** 2 * (info['source'] - info['stroke_bearing_units'])
    return thin + cramp


# ---------------------------------------------------------------- parts
def to_glyph(pens, glyf):
    tp = TTGlyphPen(None)
    for p in pens:
        p.replay(tp)
    g = tp.glyph()
    g.recalcBounds(glyf)
    return g


def freeze(g, glyf):
    return {'number_of_contours': g.numberOfContours, 'coordinates': [list(p) for p in g.coordinates], 'end_points': list(g.endPtsOfContours),
            'flags': list(g.flags), 'instructions': [], 'compiled_sha256': sha(g.compile(glyf))}


def shift(part, dx=0, dy=0):
    part['pens'] = map_points(part['pens'], (lambda x: x + dx) if dx else None, (lambda y: y + dy) if dy else None)
    part['box'] = ubox(part['pens'])
    part.setdefault('moves', []).append([round(dx, 1), round(dy, 1)])


def shift_edge(part, edge, value):
    """move the contours so that edge (0 xMin, 1 yMin, 2 xMax, 3 yMax) of the ink box sits at `value`"""
    shift(part, value - part['box'][edge] if edge in (0, 2) else 0, value - part['box'][edge] if edge in (1, 3) else 0)


def min_distance(a, b, k=2):
    da = ndimage.distance_transform_edt(~a) / k
    db = ndimage.distance_transform_edt(~b) / k
    return round(float(min(da[b].min(), db[a].min())), 1)


class Builder:
    def __init__(self, forms):
        self.forms = forms
        self.fonts = {n: S.font(n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf')}
        self.cache = {}

    def form(self, ids, role):
        """the font's own form of `ids` in `role`: the first member of the largest group of forms.json, split again from
        its compound glyph (the labels and the box must repeat the record)"""
        key = (specs.ALIAS.get(ids, ids), role)
        if key in self.cache:
            return dict(self.cache[key], pens=list(self.cache[key]['pens']), moves=[]) if self.cache[key] else None
        r = self.forms.get(key)
        h = r['groups'][0][0] if r and r['ok'] else None
        if not h:
            self.cache[key] = None
            return None
        res = forms_split(role, h)
        w = 0 if role in ('left', 'above') else 1
        assert res['ok'] and res['labels'] == h['labels'], (key, 'the split does not repeat')
        pens = [p for p, l in zip(res['pens'], res['labels']) if l == w]
        box = S.union_box(res['pens'], res['labels'], w)
        assert all(abs(box[i] - h['box'][i]) < 0.5 for i in range(4)), (key, box, h['box'])
        taken = [i for i, l in enumerate(res['labels']) if l == w]
        part = dict(kind='form', pens=pens, box=box, char=h['char'], cp=h['cp'], ids_of_analog=h['ids'], font=h['font'],
                    contours=len(pens), agreeing=len(r['groups'][0]), groups=[len(g) for g in r['groups']], tried=len(r['tried']),
                    analogs=r['n_analogs'], taken=taken, analog_contours=len(res['labels']))
        self.cache[key] = part
        return dict(part, pens=list(pens), moves=[])

    def standalone(self, ids):
        if len(ids) != 1 or not S.which_font(ids):
            return None
        pens = contours(self.fonts[S.which_font(ids)], ids)
        return dict(kind='standalone', pens=pens, box=ubox(pens), char=ids, cp=f'U+{ord(ids):04X}', font=S.which_font(ids), contours=len(pens),
                    taken=list(range(len(pens))), analog_contours=len(pens))

    def condensed(self, part, axis, target, edge=None, value=None):
        pens, info = condense(part['pens'], axis, target)
        part = dict(part, pens=pens, box=ubox(pens), condense=info, condenses=list(part.get('condenses', [])) + [info], moves=[])
        if edge is not None:
            shift_edge(part, edge, value)
        return part


def forms_split(role, h):
    """repeat the split recorded for a form: the analog glyph of forms.json against the templates stored with it"""
    import forms as F
    return S.split(h['font'], h['char'], h['templates'][0], h['templates'][1], horizontal=F.ROLE[role][2])


# ---------------------------------------------------------------- layout
def fit(b, make, axis, ids, plan, fill=False):
    """make() -> fresh [P, Q] in their natural forms (the font's own form for the position where analogies exist, else
    the standalone glyph). Both are laid along `axis` (0 = x, 1 = y) between the face edges with GAP between them. When
    the natural extents do not fit, the split is searched: every candidate split is condensed and scored (score()), and
    the least costly wins; when they leave room and `fill`, the part with the larger standalone glyph takes the room (its
    standalone form condensed to fit), as the font's own stacked compounds fill the face."""
    room = FACE[2] - FACE[0] - GAP if axis == 0 else FACE[3] - FACE[1] - GAP
    fixed = plan.get('left_width' if axis == 0 else 'top_height')
    nat = [extent(p, axis) for p in make()]
    floor = round(room * FLOOR_SHARE)
    excess = nat[0] + nat[1] - room
    if fixed:
        cands = [min(max(fixed, floor), nat[0], room - floor)]
    elif excess <= 0:
        cands = [nat[0]]
    else:
        g = max(nat[0] - excess, min(nat[0], nat[1])) if nat[0] > nat[1] else nat[0]
        g = min(max(round(g / 10) * 10, floor), min(nat[0], room - floor))
        cands = sorted({g} | set(range(floor, int(min(nat[0], room - floor)) + 1, 20)))
    table, best = [], None
    for e in cands:
        P, Q = make()
        infos = []
        if e < nat[0]:
            P = b.condensed(P, axis, e)
            infos.append(P['condense'])
        f = min(nat[1], room - e)
        if f < nat[1]:
            Q = b.condensed(Q, axis, f)
            infos.append(Q['condense'])
        sc = sum(score(c) for c in infos)
        table.append((round(sc, 1), round(e), round(f)))
        if best is None or sc < best[0] - 1e-9:
            best = (sc, e, f, P, Q, infos)
    sc, e, f, P, Q, infos = best
    log = [f"natural extents {[round(v) for v in nat]} in room {room}" + (' (split fixed by plan)' if fixed else '')]
    for c in infos:
        log.append(f"condensed along {c['axis']} {c['source']}→{c['target']}: ink ×{c['k_ink']}, white ×{c['k_white']} (stroke-bearing units {c['stroke_bearing_units']})")
    if len(table) > 1:
        log.append(f"split {round(e)}|{round(f)} chosen among {len(table)} candidates (cost, first part, second part; three best) {sorted(table)[:3]}")
    if fill and excess <= 0:
        slack = -excess
        for i in (1, 0):
            if slack <= 20:
                break
            st = b.standalone(ids[i])
            cur = (Q, P)[1 - i]
            if st and extent(st, axis) > extent(cur, axis):
                e2 = min(extent(st, axis), extent(cur, axis) + slack)
                new = b.condensed(st, axis, e2)
                log.append(f"room left: {ids[i]} takes it as its standalone form condensed along {CN_AXIS[axis]} {new['condense']['source']}→{e2} "
                           f"(ink ×{new['condense']['k_ink']}, white ×{new['condense']['k_white']}) instead of the {extent(cur, axis):.0f}-unit form")
                slack -= e2 - extent(cur, axis)
                if i == 1:
                    Q = new
                else:
                    P = new
    if axis == 0:
        shift_edge(P, 0, FACE[0])
        shift_edge(Q, 2, FACE[2])
        gap = Q['box'][0] - P['box'][2]
    else:
        shift_edge(P, 3, FACE[3])
        shift_edge(Q, 1, FACE[1])
        gap = P['box'][1] - Q['box'][3]
    log.append(f"gap {gap:.0f}")
    return [P, Q], log


def side_by_side(b, left_ids, right_ids, plan):
    """⿰A B"""
    make = lambda: [b.form(left_ids, 'left') or b.standalone(left_ids), b.form(right_ids, 'right') or b.standalone(right_ids)]  # noqa: E731
    assert all(make()), (left_ids, right_ids)
    return fit(b, make, 0, (left_ids, right_ids), plan)


def stacked(b, top_ids, bottom_ids, plan):
    """⿱A B"""
    make = lambda: [b.form(top_ids, 'above') or b.standalone(top_ids), b.form(bottom_ids, 'below') or b.standalone(bottom_ids)]  # noqa: E731
    assert all(make()), (top_ids, bottom_ids)
    return fit(b, make, 1, (top_ids, bottom_ids), plan, fill=True)


def enclosing_ge_wen(b, sim):
    """⿹戈旾: the frame of 𢧔 (the horizontal, the slanting hook and the dot of 戈) with the contours the simulation
    took, at scale 1 in place; the 旾 of the simulation's box, condensed with the stroke thickness kept"""
    sim_recipe = json.loads((REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-sim/packages/p1978-0/recipe.json').read_text())
    comps = sim_recipe['components']
    font = 'guji-plane2.ttf'
    pens_all = contours(b.fonts[font], '𢧔')
    taken = [i for c in comps if c['source_char'] == '𢧔' for i in c['contours']]
    frame = [pens_all[i] for i in taken]
    F = dict(kind='form', pens=frame, box=ubox(frame), char='𢧔', cp='U+22994', ids_of_analog='⿹ 式合体字 𢧔 的外框', font=font,
             contours=len(frame), taken=taken, analog_contours=len(pens_all))
    wen = comps[-1]
    tr = wen['transform']
    W = b.standalone('旾')
    wb = W['box']
    target_w, target_h = round((wb[2] - wb[0]) * tr[0]), round((wb[3] - wb[1]) * tr[3])
    W = b.condensed(W, 0, target_w, 0, wb[0] * tr[0] + tr[4])
    W = b.condensed(W, 1, target_h, 1, wb[1] * tr[3] + tr[5])
    return [F, W], ['frame of 𢧔 as in the simulation (same contours, scale 1, in place); 旾 condensed into the simulation box with the stroke thickness kept']


BUILDERS = {'lr': lambda b, p, plan: side_by_side(b, p[0], p[1], plan), 'tb': lambda b, p, plan: stacked(b, p[0], p[1], plan),
            'ge': lambda b, p, plan: enclosing_ge_wen(b, None)[:2]}


def iou(a, b):
    return round(float((a & b).sum() / (a | b).sum()), 4)


def package(b, t, spec, out):
    parts, log = BUILDERS[spec['structure']](b, spec['parts'], spec.get('plan', {}))
    roles = ROLES[spec['structure']]
    target_font = 'guji-plane2.ttf' if t['cat'] == 'C' else 'guji-plane0.ttf'
    cp = int(t['code'][2:], 16)
    glyf = b.fonts[target_font]['glyf']
    pens = [p for part in parts for p in part['pens']]
    g = to_glyph(pens, glyf)
    box = [int(g.xMin), int(g.yMin), int(g.xMax), int(g.yMax)]
    comps, donors = [], {}

    def donor(fontname, ch):
        donors.setdefault(fontname, {})[f'{ord(ch):04X}'] = glyph_sha(fontname, ch)
    for role, part in zip(roles, parts):
        donor(part['font'], part['char'])
        source = contours(S.font(part['font']), part['char'])
        assert len(source) == part['analog_contours']
        # 取件清點: every contour taken keeps its number of points; an untouched contour is byte-identical to the donor's
        untouched = [sha(to_glyph([p], glyf).compile(glyf)) == sha(to_glyph([source[i]], glyf).compile(glyf)) for i, p in zip(part['taken'], part['pens'])]
        points_kept = all(len(p.value) == len(source[i].value) for i, p in zip(part['taken'], part['pens']))
        assert points_kept, (t['name'], role, 'a contour lost points')
        if part['kind'] == 'form':
            how = (f"{CN_ROLE[role]}：取 {part['ids_of_analog']} {part['char']} {part['cp']}（{part['font'][5:-4]}）里这个部件的 {part['contours']} 条轮廓"
                   f"（第 {','.join(str(i) for i in part['taken'])} 条，共 {part['analog_contours']} 条），原位原尺寸")
            if 'analogs' in part:
                how += f"；同形的有 {part['agreeing']} 个类比字（试了 {part['tried']}/{part['analogs']}）"
        else:
            how = f"{CN_ROLE[role]}：独体字 {part['char']} {part['cp']}（{part['font'][5:-4]}）的 {part['contours']} 条轮廓"
        for c in part.get('condenses', []):
            how += f"；沿 {c['axis']} 压缩 {c['source']}→{c['target']}（承笔画的单位 ×{c['k_ink']}、空白 ×{c['k_white']}）"
        moved = [m for m in part.get('moves', []) if m != [0, 0]]
        if moved:
            how += "；平移 " + '、'.join(f"({m[0]:+}, {m[1]:+})" for m in moved)
        summary = f"{CN_ROLE[role]}：" + (f"取 {part['ids_of_analog']} 的部件形" if part['kind'] == 'form' else f"独体 {part['char']}") + ''.join(
            f"，沿 {c['axis']} {c['source']}→{c['target']}" for c in part.get('condenses', []))
        comps.append(dict(role=role, kind=part['kind'], source_char=part['char'], codepoint=part['cp'], source_font=part['font'],
                          analog=None if part['kind'] != 'form' else dict(char=part['char'], cp=part['cp'], ids=part['ids_of_analog'], taken=part['taken'],
                                                                          of=part['analog_contours'], agreeing=part.get('agreeing')),
                          contours=part['contours'], box=[round(v, 1) for v in part['box']], how=how, summary=summary,
                          points_kept_from_source=True, contours_identical_to_source_when_untouched=untouched, path=path_of(part['pens'])))
    ra = raster([p['pens'] for p in parts])
    whole = raster([pens])[0]
    union = ra[0].copy()
    for a in ra[1:]:
        union |= a
    mask_path = SOURCES / f"{t['name']}-scan-mask.png"
    assert mask_path.exists() and (SOURCES / f"{t['name']}-scan-original.png").exists(), mask_path
    gate_score = tool_score(pens, cp, target_font, mask_path)
    gate = float(np.ceil((gate_score + 0.25) * 2) / 2)
    checks = dict(contours=int(g.numberOfContours), points=int(len(g.coordinates)), box=box,
                  contour_count_equals_sum_of_parts=g.numberOfContours == sum(p['contours'] for p in parts),
                  inside_preview_box=bool(g.xMin >= 0 and g.xMax <= 1024 and g.yMin >= -176 and g.yMax <= 1024),
                  part_distances=[min_distance(ra[i], ra[j]) for i in range(len(ra)) for j in range(i + 1, len(ra))],
                  union_iou=iou(whole, union), single_part_iou=[iou(whole, a) for a in ra],
                  chamfer_to_print_gate=round(gate_score, 3), chamfer_to_print=round(float(chamfer(norm_ink(whole), norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128))), 3))
    assert checks['contour_count_equals_sum_of_parts'] and checks['union_iou'] >= 0.995 and checks['inside_preview_box'], checks
    assert min(checks['part_distances']) >= GAP - 3, checks
    ext = [{'font': f'apps/guji-preview-grid/public/fonts/{n}', 'glyph_sha256': h} for n, h in donors.items() if n != target_font]
    recipe = dict(schema=2, scheme='compose', construction='descriptive-chars-v1', revision=1,
                  description=(f"{t['code']}：康熙字典 @{t['page']} {t['headword'].lstrip('#')} {specs.context(t['code'], t['site_para'])}里的 {t['ids']}"
                               f"（站方写成描述式 {t['token']}）；" + ('项目私有区字位，' if t['cat'] == 'D' else '标准码位，') + "仅小字字体，完整构形不得用描述式代替。"),
                  descriptive_ids=t['ids'], font=target_font, units_per_em=1024,
                  generator='docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/build_glyphs.py',
                  generator_inputs=dict(forms='docs/research/evidence/2026-12-04-descriptive-chars-font/forms.json',
                                        structure=f"docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/specs.py [{t['name']}]" + (f" plan {spec['plan']}" if spec.get('plan') else '')),
                  unicode_status='independent-codepoint-not-confirmed' if t['cat'] == 'D' else 'standard-codepoint-confirmed',
                  components=comps, donor_glyph_sha256=donors.get(target_font, {}), external_donors=ext, approved_glyph=freeze(g, glyf),
                  metrics={'hmtx': [1024, int(g.xMin)]}, scan_source=f"tools/fonts/sources/{t['name']}-scan-original.png",
                  verification={'max_chamfer': gate, 'chamfer_to_print_gate': round(gate_score, 3),
                                'note': '与原刻裁片的 chamfer 只作回归绊线（闸值＝本版读数加 0.25 后上取到 0.5），不是字形身份的证明；字形以字体自己的部件形为准，不拟合木刻。'},
                  checks=checks, assembly_log=log,
                  note=("部件取自字体自己的合体字（forms.json 记录每个部件形的来源字、切分标签与同形的类比字数；build_glyphs.py 每次从来源字重新切分并核对标签与框），"
                        "没有类比字的部件用独体字。放不进字面时沿一个轴压缩、尽量保住笔画粗细（condense），两个部件怎样分摊由 fit() 搜索、取变细与拥挤最少的分法。"
                        "每个部件取用的轮廓点数与来源相同；成图轮廓数＝各部件之和；成图与各部件并集的 IoU ≥ 0.995；部件间距 ≥ 20。"))
    if 'vmtx' in b.fonts[target_font]:
        recipe['metrics']['vmtx'] = [1024, VERTICAL_ORIGIN - int(g.yMax)]
    out.mkdir(parents=True, exist_ok=True)
    (out / 'recipe.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=1) + '\n')
    (out / 'glyph.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1200"><g transform="translate(0 1024) scale(1 -1)"><path d="' + path_of(pens) + '" fill="currentColor"/></g></svg>')
    for px in (220, 72, 40, 24):
        image_of(pens, px).save(out / f'glyph-{px}.png')
    return recipe, pens


def main():
    want = set(sys.argv[1:])
    forms = {(r['ids'], r['role']): r for r in json.loads((EVID / 'forms.json').read_text())['pairs']}
    b = Builder(forms)
    done = []
    for t in TARGETS:
        spec = specs.SPECS.get(t['name'])
        if not spec or (want and t['name'] not in want):
            continue
        r, pens = package(b, t, spec, EVID / 'packages' / t['key'])
        c = r['checks']
        print(t['name'], t['ids'], 'contours', c['contours'], 'box', c['box'], 'dist', c['part_distances'], 'iou', c['union_iou'], 'gate', c['chamfer_to_print_gate'], r['verification']['max_chamfer'], '|', ' ; '.join(r['assembly_log']), flush=True)
        done.append(t['name'])
    print(len(done), 'packages')


if __name__ == '__main__':
    main()
