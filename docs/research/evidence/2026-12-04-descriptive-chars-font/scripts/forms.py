"""Component forms drawn by the font itself (step between the same-form search and the composition).

For a component in a position (left / right / above / below), find real compound glyphs of the small fonts whose CHISE IDS
has that component in that position, split each of them contour by contour against the standalone glyphs of its two parts
(splitter.py), and keep the half. Halves that split cleanly (every contour clearly nearer one template, margin ≥ 12 units)
are grouped by ink box (within 30 units) and contour count; the largest group is the component's form in that position,
its first member the one taken.

    FORMS_RESUME=1 python3 forms.py            # all component × position pairs of specs.py → <event>/forms.json
    python3 forms_review.py                    # colour sheets of every pair (red = the component, blue = the other part)
The CHISE snapshot is the one of the 2026-12-03 survey (idslib.py). Readings of the sheets are the assistant's."""
import json
import os
import pickle
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import REPO, EVID, SCRATCH
import specs
import splitter as S

sys.path.insert(0, str(REPO / 'docs/research/evidence/2026-12-03-descriptive-chars/scripts'))
import idslib as L  # noqa: E402

# the form a component takes as a left / bottom radical, when the font has it as a character of its own
# (CHISE normalises 忄 to 心, 氵 to 水 …; the standalone 心 is a poor template for the 忄 of a compound)
RADICAL = {'心': '忄', '手': '扌', '水': '氵', '犬': '犭', '示': '礻', '衣': '衤', '糸': '糹', '金': '釒', '言': '訁', '人': '亻', '刀': '刂',
           '辵': '辶', '艸': '艹', '竹': '⺮', '網': '罒', '阜': '阝', '邑': '阝', '玉': '王', '牛': '牜', '食': '飠', '車': '車', '門': '門',
           '長': '镸', '馬': '馬', '鳥': '鳥', '魚': '魚', '見': '見', '頁': '頁', '革': '革', '目': '目', '月': '月', '米': '米', '舌': '舌'}
BELOW = {'火': '灬'}
ROLE = {'left': ('⿰', 1, True), 'right': ('⿰', 2, True), 'above': ('⿱', 1, False), 'below': ('⿱', 2, False)}
OTHER = {'left': 'right', 'right': 'left', 'above': 'below', 'below': 'above'}
MIN_MARGIN = 12.0        # a contour counts as clearly nearer one template from this difference of mean distances (units)
MAX_TRIES = 40           # analogies tried at the most, per component and position
ENOUGH = 3               # the search stops once this many clean halves agree and at least 5 were tried
BOX_TOLERANCE = 30       # halves whose ink boxes differ by at most this (units) are the same form


def template(ch, role):
    """a standalone character that looks like the component in this role: the radical form when the font has one"""
    if len(ch) != 1:
        return None
    norm = L.norm_leaf(ch)
    for cand in ([RADICAL.get(norm)] if role != 'below' else []) + [BELOW.get(norm)] + [ch, norm]:
        if cand and S.which_font(cand):
            return cand
    return None


def analogs(ids, role):
    """[(cp, font, ids_string, wanted_leaf, other)] — real glyphs whose first-level IDS puts `ids` in `role`"""
    op, idx, _ = ROLE[role]
    keys = {ids, L.show(L.parse_ids(ids))} if len(ids) > 1 else {ids, L.norm_leaf(ids)}
    out = []
    for cp, trees in L.IDS.items():
        n = S.which_font(chr(cp))
        if n is None:
            continue
        for t in trees:
            if t[0] == op and L.show(t[idx]) in keys:
                other = t[3 - idx]
                if isinstance(other, str) and S.which_font(chr(cp)):
                    out.append((cp, n, L.show(t), L.show(t[idx]), other))
                break
    out.sort(key=lambda r: (r[1] != 'guji-plane0.ttf', r[0]))
    return out


def split_analog(role, leaf, other, fontname, ch):
    """split the compound `ch` of `fontname` into its two components; also returns the two templates used, so that the
    split can be repeated from the record (build_glyphs.py) and its labels checked"""
    want_t, other_t = template(leaf, role), template(other, OTHER[role])
    if not want_t or not other_t:
        return None, None
    first, second = (want_t, other_t) if role in ('left', 'above') else (other_t, want_t)
    r = S.split(fontname, ch, first, second, horizontal=ROLE[role][2])
    return r, [first, second]


def group(clean):
    """halves whose ink boxes agree within BOX_TOLERANCE and that have the same number of contours"""
    groups = []
    for h in clean:
        for g in groups:
            b = g[0]['box']
            if all(abs(h['box'][i] - b[i]) <= BOX_TOLERANCE for i in range(4)) and h['contours'] == g[0]['contours']:
                g.append(h)
                break
        else:
            groups.append([h])
    groups.sort(key=lambda g: -len(g))
    return groups


def form(ids, role):
    """the component in `role`: every cleanly split analogy; the largest group of mutually consistent halves is the form"""
    cands = analogs(ids, role)
    tried, clean = [], []
    for cp, n, ids_str, leaf, other in cands[:MAX_TRIES]:
        r, temps = split_analog(role, leaf, other, n, chr(cp))
        if r is None:
            tried.append(dict(cp=L.ustr(cp), ids=ids_str, ok=False, why='template missing'))
            continue
        if not r['ok']:
            tried.append(dict(cp=L.ustr(cp), ids=ids_str, ok=False, why=r.get('why')))
            continue
        w = 0 if role in ('left', 'above') else 1
        box = S.union_box(r['pens'], r['labels'], w)
        pens = [p for p, l in zip(r['pens'], r['labels']) if l == w]
        ok = bool(box) and min(r['margins']) >= MIN_MARGIN and 0 < len(pens) < len(r['labels'])
        tried.append(dict(cp=L.ustr(cp), ids=ids_str, ok=ok, box=[round(v) for v in box] if box else None, contours=len(pens),
                          of=len(r['labels']), labels=''.join(map(str, r['labels'])), margins=r['margins']))
        if ok:
            clean.append(dict(cp=L.ustr(cp), char=chr(cp), font=n, ids=ids_str, templates=temps, pens=pens, contours=len(pens), box=box,
                              labels=r['labels'], margins=r['margins'], pens_all=r['pens']))
        groups = group(clean)
        if groups and len(groups[0]) >= ENOUGH and len(tried) >= 5:
            break
    groups = group(clean)
    return dict(ids=ids, role=role, ok=bool(groups), groups=groups, chosen=groups[0][0] if groups else None,
                n_analogs=len(cands), tried=tried, clean=clean)


def pairs():
    """every component × position the targets need: [(component as written in specs.py, position, what is searched)]"""
    out = {}
    for name, spec in specs.SPECS.items():
        if spec['structure'] == 'ge':
            continue
        roles = ('left', 'right') if spec['structure'] == 'lr' else ('above', 'below')
        for part, role in zip(spec['parts'], roles):
            out[(part, role)] = specs.ALIAS.get(part, part)
    return list(out.items())


def record(h):
    """a clean half without its contours"""
    return {k: v for k, v in h.items() if k not in ('pens', 'pens_all')}


def flatten(pen):
    """points of a contour with its quadratic curves flattened (enough to fill a check image)"""
    pts, cur, start = [], None, None

    def quad(p0, p1, p2, n=6):
        return [((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0], (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]) for t in [i / n for i in range(1, n + 1)]]
    for op, args in pen.value:
        if op == 'moveTo':
            cur = args[0]; start = cur; pts.append(cur)
        elif op == 'lineTo':
            cur = args[0]; pts.append(cur)
        elif op == 'qCurveTo':
            seg = [p for p in args if p is not None]
            if args[0] is None:            # closed contour starting with off-curve points
                raise ValueError('open off-curve start not handled')
            for i in range(len(seg) - 1):
                c, nxt = seg[i], seg[i + 1]
                end = nxt if i == len(seg) - 2 else ((c[0] + nxt[0]) / 2, (c[1] + nxt[1]) / 2)
                pts += quad(cur, c, end); cur = end
        elif op in ('closePath', 'endPath'):
            if start is not None and cur != start:
                pts.append(start)
    return pts


def sheet(results, out_prefix, px=200, per_page=40):
    """every cleanly split analogy, two tiles each: all contours outlined (red = the wanted component, blue = the other)
    and the extracted half filled; written in pages of per_page analogies"""
    tiles = [(h, r) for r in results for h in r['clean']]
    label = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 13)
    outs = []
    for p0 in range(0, max(len(tiles), 1), per_page // 2):
        part = tiles[p0:p0 + per_page // 2]
        cols = min(5, max(1, len(part)))
        rows = (len(part) + cols - 1) // cols
        im = Image.new('RGB', (cols * 2 * (px + 6) + 12, rows * (px + 34) + 8), 'white')
        d = ImageDraw.Draw(im)
        for k, (h, r) in enumerate(part):
            w = 0 if r['role'] in ('left', 'above') else 1
            allb = S.union_box(h['pens_all'], [0] * len(h['pens_all']), 0)
            sc = px / max(allb[2] - allb[0], allb[3] - allb[1])

            def tm(p):
                return ((p[0] - allb[0]) * sc, (allb[3] - p[1]) * sc)
            x0, y0 = 8 + (k % cols) * 2 * (px + 6), 8 + (k // cols) * (px + 34)
            d.text((x0, y0 - 18), f"{r['ids']}:{r['role']} {h['cp']} {h['ids']} {h['font'][5:-4]} m{min(h['margins'])} n{h['contours']}/{len(h['labels'])}", font=label, fill='black')
            for pen, lab in zip(h['pens_all'], h['labels']):
                pts = [tm(p) for p in flatten(pen)]
                if len(pts) > 2:
                    d.polygon([(x0 + p[0], y0 + p[1]) for p in pts], outline='red' if lab == w else 'blue')
            for pen in h['pens']:
                pts = [tm(p) for p in flatten(pen)]
                if len(pts) > 2:
                    d.polygon([(x0 + px + 6 + p[0], y0 + p[1]) for p in pts], fill='black')
        out = f'{out_prefix}-{p0 // (per_page // 2)}.png'
        im.save(out); outs.append(out)
    return outs


def main():
    pk = Path(SCRATCH) / 'build' / 'forms.pkl'
    pk.parent.mkdir(parents=True, exist_ok=True)
    res = pickle.load(open(pk, 'rb')) if os.environ.get('FORMS_RESUME') and pk.exists() else []
    done = {(r['ids'], r['role']) for r in res}
    # without arguments every pair of specs.py; with arguments the given component:role pairs
    wanted = [(arg.rsplit(':', 1)[0], arg.rsplit(':', 1)[1]) for arg in sys.argv[1:]] or pairs()
    for (part, role), ids in wanted:
        if (ids, role) in done:
            continue
        t0 = time.time()
        r = form(ids, role)
        res.append(r)
        pickle.dump(res, open(pk, 'wb'))            # checkpoint after every component
        if not r['ok']:
            print(f"{part} ({ids}):{role}  NONE  analogs={r['n_analogs']} tried={len(r['tried'])}", [(t['cp'], t.get('why', '')) for t in r['tried'][:3]], flush=True); continue
        g = r['groups']; c = r['chosen']
        print(f"{part} ({ids}):{role}  analogs={r['n_analogs']} clean={len(r['clean'])} groups={[len(x) for x in g]}  chosen {c['cp']} {c['ids']} box={[round(v) for v in c['box']]} contours={c['contours']}  {time.time() - t0:.0f}s", flush=True)
    pickle.dump(res, open(pk, 'wb'))
    out = []
    for (part, role), ids in wanted:
        r = next(x for x in res if (x['ids'], x['role']) == (ids, role))
        out.append(dict(part=part, ids=r['ids'], role=r['role'], ok=r['ok'], n_analogs=r['n_analogs'], tried=r['tried'],
                        groups=[[record(h) for h in g] for g in r['groups']]))
    (EVID / 'forms.json').write_text(json.dumps(dict(pairs=out, numbers=dict(min_margin=MIN_MARGIN, max_tries=MAX_TRIES, enough=ENOUGH, box_tolerance=BOX_TOLERANCE),
                                                      note='component forms split from real compound glyphs; the sheets (forms_review.py) were read by the assistant'), ensure_ascii=False, indent=1) + '\n')
    for o in sheet([r for r in res if (r['ids'], r['role']) in {(i, ro) for (_, ro), i in wanted}], str(SCRATCH / 'build' / 'forms-sheet')):
        print(o)


if __name__ == '__main__':
    main()
