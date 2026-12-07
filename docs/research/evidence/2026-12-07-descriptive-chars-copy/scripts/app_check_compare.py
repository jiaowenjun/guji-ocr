"""Tell the glyph in each screenshot of app_check.mjs apart from the other new glyphs (looking at 47 pictures is not a check).

    python3 app_check_compare.py
Reads <event>/app-check.json and the screenshots it names, the expected replacements from <event>/annotation.json and
the production fonts. For every located occurrence:
  * the ink in the cell of the screenshot (the cell rect, as app_check.mjs clipped PAD around it): darker than the
    middle between the window's background and black; connected ink touching the edge of the window is an outline drawn
    along the cell (a title box, a ring) and is dropped — the glyph's bearing keeps its ink clear of that edge;
  * the intended character and every other new character drawn from the production font at the screenshot's scale
    (fontSize × image scale), as an ink mask nothing clips (Pillow's getmask() cuts the top off glyphs above the ascent);
  * both cut to their ink box, blurred (1.25 % of the box) and reduced to 96 × 96, then compared by normalised
    cross-correlation, the best value over shifts of up to 2 cells: the two rasterisers differ by a pixel or two at 8×
    and slightly in stroke weight, which a plain intersection over union of sharp masks would count against dense
    glyphs (readings of 0.65–0.76 for the same outlines on 2026-12-07). The intended character must come first among
    all new characters.
  * the font: what the browser says it drew the run with (CSS.getPlatformFontsForNode: family, whether it is one of the
    app's web fonts, glyphs per font) must equal what the font stack and the cmaps predict for the run's characters.
Writes <event>/app-check-compare.json and the contact sheets <figures>/app-crops-{1,2}.png.
The thresholds in ACCEPT are the assistant's choice (set from the readings of the 2026-12-07 run, see the report)."""
import json
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

EVID = Path(__file__).resolve().parent.parent
REPO = EVID.parents[3]
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
FIG = REPO / f'docs/research/figures/{EVID.name}'
GRID = 96                     # the grid two ink maps are compared on
BLUR = 0.0125                 # blur before the reduction, as a fraction of the ink box
SHIFT = 2                     # how many cells the two maps may be shifted against each other
ACCEPT = dict(min_ncc=0.80, min_margin=0.15, max_center_offset=0.12, max_aspect_deviation=0.08)

# the app's font stack (index.css): the first of these fonts whose cmap has the character draws it
STACK = [('ZhongHuaSongPlane00', 'guji-plane0.ttf'), ('ZhongHuaSongPlane02', 'guji-plane2.ttf'), ('ZhongHuaSongPlane15', 'guji-planef.ttf')]
FAMILIES = {family for family, _ in STACK}
CMAPS = {name: TTFont(str(FONTS / name), lazy=True).getBestCmap() for _, name in STACK}


def font_of(cp):
    """the family name the browser reports for the font that draws this code point, and that font file"""
    for family, name in STACK:
        if cp in CMAPS[name]:
            return family, FONTS / name
    raise SystemExit(f'U+{cp:04X} is in none of the fonts of the app\'s stack')


def predicted(run):
    """how many of the run's characters each font of the stack draws, the way the browser picks fonts (stack order, cmap)"""
    counts = {}
    for ch in run:
        family = font_of(ord(ch))[0]
        counts[family] = counts.get(family, 0) + 1
    return counts


def reference(ch, px):
    """the character drawn from its production font at px pixels per em, as an ink mask that nothing clips"""
    face = ImageFont.truetype(str(font_of(ord(ch))[1]), px)
    im = Image.new('L', (px * 3, px * 3), 0)
    ImageDraw.Draw(im).text((px, 2 * px), ch, font=face, fill=255, anchor='ls')
    return np.asarray(im) >= 128


def ink_map(mask):
    """the ink's box as a map of its own on the common grid (so that two ink maps compare regardless of size), its
    bounds, and how much of the box is ink (the stroke weight)"""
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    box = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    density = float(box.mean())
    g = ndimage.gaussian_filter(box.astype(float), BLUR * max(box.shape))
    im = Image.fromarray(g).resize((GRID, GRID), Image.BILINEAR)
    return np.asarray(im), (int(xs.min()), int(ys.min()), int(xs.max() + 1), int(ys.max() + 1)), density


def ncc(a, b):
    """normalised cross-correlation: 1 for the same map up to a factor (a lighter stroke weighs less, not less alike)"""
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / max(1e-9, np.sqrt((a * a).sum() * (b * b).sum())))


def match(a, b):
    """the best normalised cross-correlation over shifts of up to SHIFT cells (zero padding, so nothing wraps around)"""
    pad = np.pad(b, SHIFT)
    best = -1.0
    for dy in range(2 * SHIFT + 1):
        for dx in range(2 * SHIFT + 1):
            best = max(best, ncc(a, pad[dy:dy + GRID, dx:dx + GRID]))
    return best


def main():
    check = json.loads((EVID / 'app-check.json').read_text())
    plan = json.loads((EVID / 'annotation.json').read_text())
    expected = {p['page']: p['replacements'] for p in plan['pages']}
    new_chars = sorted({r['after'] for reps in expected.values() for r in reps})
    refs = {}                                                  # (char, pixel size) → ink map on the common grid
    out = dict(event=EVID.name, script=f'docs/research/evidence/{EVID.name}/scripts/app_check_compare.py',
               app_check=dict(window=check['window'], scroll=check.get('scroll'), start_title=check.get('startTitle')),
               method=('字格窗口內的墨跡（亮度低於窗口背景與黑的中點；貼着窗口邊的連通墨跡是畫在字格邊上的框線或圈，不算）與生產字體在截圖比例下渲染出的墨跡，'
                       '各取墨跡外框、按框的 1.25% 高斯模糊、縮到 96×96，在 ±2 格平移範圍內取歸一化互相關的最大值'
                       '（兩個光柵器的筆畫位置差一兩個像素、輕重略有出入；直接對銳利墨跡算交併比會冤枉筆畫細的密字，同一輪讀數只有 0.65–0.76）；與全部新字逐一比，正確的字必須排第一。'
                       '字體：瀏覽器自報畫這個字格所用的字體（CSS.getPlatformFontsForNode）須等於按字體棧與 cmap 對字格裏各字預測的結果'),
               accept=dict(ACCEPT, note='門檻是助手按 2026-12-07 這一輪的讀數定的，見報告'), pages=[], missing_pages=[], errors=check['errors'])
    checked = {p['page']: p for p in check['pages']}
    for page in sorted(expected):
        reps = expected[page]
        rec = dict(page=page, expected={c: sum(1 for r in reps if r['after'] == c) for c in sorted({r['after'] for r in reps})}, chars=[], passed=True)
        if page not in checked or not checked[page].get('found'):
            rec['passed'] = False
            out['missing_pages'].append(page)
            out['pages'].append(rec)
            continue
        cp = checked[page]
        rec['on_this_page'] = bool(cp.get('onThisPage'))
        rec['passed'] = rec['on_this_page']
        for entry in cp['chars']:
            ch = entry['ch']
            e = dict(codepoint=entry['codepoint'], expected=rec['expected'].get(ch, 0), occurrences=[])
            for o in entry['occurrences']:
                r = dict(k=o['k'], visible=o['visible'], visible_as_loaded=o.get('visibleAsLoaded'), screenshot=o.get('screenshot'), scrolled=o['scrolled'])
                e['occurrences'].append(r)
                if not (o['visible'] and o.get('screenshot')):
                    rec['passed'] = False
                    r['failed'] = 'not visible / no screenshot'
                    continue
                im = Image.open(FIG / o['screenshot']).convert('L')
                a = np.asarray(im)
                s = im.width / (o['w'] + 2 * o['pad'])                 # image pixels per CSS px
                x0, y0, x1, y1 = o['pad'] * s, o['pad'] * s, (o['pad'] + o['w']) * s, (o['pad'] + o['h']) * s
                win = a[int(round(y0)):int(round(y1)), int(round(x0)):int(round(x1))]
                bg = float(np.median(win))
                ink = win < (bg + 20) / 2
                lab, n = ndimage.label(ink, structure=np.ones((3, 3)))
                edge = np.zeros(n + 1, bool)
                edge[lab[0, :]] = edge[lab[-1, :]] = edge[lab[:, 0]] = edge[lab[:, -1]] = True
                dropped = int((ink & edge[lab]).sum())
                ink &= ~edge[lab]
                h, w = ink.shape
                shot = ink_map(ink)
                size = int(round(float(o['fontSize'].rstrip('px')) * s))
                r.update(dict(run=o.get('run'), platform_fonts=o.get('platformFonts'), font_size_css_px=o['fontSize'], image_scale=round(s, 4), background_luminance=round(bg, 1),
                              ink_pixels=int(ink.sum()), ink_touching_edge_dropped=dropped, ink_box_in_cell=shot[1] if shot else None, reference_px=size))
                if shot is None:
                    rec['passed'] = False
                    r['failed'] = 'no ink in the cell'
                    continue
                sm, (sx0, sy0, sx1, sy1), density = shot
                r['center_offset'] = [round(((sx0 + sx1) / 2) / w - 0.5, 4), round(((sy0 + sy1) / 2) / h - 0.5, 4)]
                r['ink_density'], r['ncc'], r['ncc_unshifted'] = round(density, 4), {}, {}
                for c in new_chars:
                    key = (c, size)
                    if key not in refs:
                        refs[key] = ink_map(reference(c, size))
                    rm, (rx0, ry0, rx1, ry1), rdensity = refs[key]
                    r['ncc'][f'U+{ord(c):04X}'] = round(match(sm, rm), 4)
                    r['ncc_unshifted'][f'U+{ord(c):04X}'] = round(ncc(sm, rm), 4)
                    if c == ch:
                        r['reference_ink_box'] = [rx1 - rx0, ry1 - ry0]
                        r['reference_ink_density'] = round(rdensity, 4)
                code = entry['codepoint']
                r['ink_box'] = [sx1 - sx0, sy1 - sy0]
                r['aspect'] = round(r['ink_box'][0] / r['ink_box'][1], 4)
                r['reference_aspect'] = round(r['reference_ink_box'][0] / r['reference_ink_box'][1], 4)
                r['aspect_deviation'] = round(float(abs(np.log(r['aspect'] / r['reference_aspect']))), 4)
                r['size_deviation'] = round(float(abs(np.log((r['ink_box'][0] * r['ink_box'][1]) / (r['reference_ink_box'][0] * r['reference_ink_box'][1])) / 2)), 4)
                ranked = sorted(r['ncc'].items(), key=lambda kv: -kv[1])
                r['rank'] = [k for k, _ in ranked].index(code) + 1
                r['ncc_own'], r['ncc_unshifted_own'] = r['ncc'][code], r['ncc_unshifted'][code]
                r['best_other'] = dict(codepoint=ranked[0][0] if r['rank'] != 1 else ranked[1][0], ncc=ranked[0][1] if r['rank'] != 1 else ranked[1][1])
                r['margin'] = round(r['ncc_own'] - r['best_other']['ncc'], 4)
                # the font: the browser's own account of the run must equal the prediction for the run's characters; a
                # fallback font drawing the character would show as other counts, or as a family that is not a web font
                r['font_expected'] = font_of(ord(ch))[0]
                reported = {}
                for f in r['platform_fonts'] or []:
                    if f['familyName'] in FAMILIES and f['isCustomFont']:
                        reported[f['familyName']] = reported.get(f['familyName'], 0) + f['glyphCount']
                r['font_predicted'], r['font_reported'] = predicted(o.get('run') or ''), reported
                r['checks'] = dict(ncc=bool(r['ncc_own'] >= ACCEPT['min_ncc']), first=bool(r['rank'] == 1), margin=bool(r['margin'] >= ACCEPT['min_margin']),
                                   centred=bool(max(abs(v) for v in r['center_offset']) <= ACCEPT['max_center_offset']),
                                   aspect=bool(r['aspect_deviation'] <= ACCEPT['max_aspect_deviation']),
                                   font=bool(reported == r['font_predicted'] and r['font_predicted'].get(r['font_expected'], 0) >= 1))
                rec['passed'] = bool(rec['passed'] and all(r['checks'].values()))
            e['found'] = len(e['occurrences'])
            e['extra_occurrences'] = e['found'] - e['expected']          # the character already typed elsewhere on the page
            rec['passed'] = bool(rec['passed'] and e['found'] >= e['expected'])
            rec['chars'].append(e)
        out['pages'].append(rec)
    occ = [o for p in out['pages'] for c in p['chars'] for o in c['occurrences'] if 'ncc' in o]
    own = [o['ncc_own'] for o in occ]
    out['summary'] = dict(pages=len(expected), pages_passed=sum(1 for p in out['pages'] if p['passed']), replacements=sum(len(v) for v in expected.values()),
                          occurrences=len(occ), occurrences_passed=sum(1 for o in occ if all(o['checks'].values())), distinct_new_characters=len(new_chars),
                          scrolled=sum(1 for o in occ if o['scrolled']), not_visible_as_loaded=sum(1 for o in occ if o.get('visible_as_loaded') is False),
                          font_checks=sum(1 for o in occ if o['checks']['font']),
                          ncc_own=dict(min=round(min(own), 4), median=round(float(np.median(own)), 4), max=round(max(own), 4)),
                          ncc_unshifted_own=dict(min=round(min(o['ncc_unshifted_own'] for o in occ), 4), median=round(float(np.median([o['ncc_unshifted_own'] for o in occ])), 4)),
                          best_other_max=round(max(o['best_other']['ncc'] for o in occ), 4), margin_min=round(min(o['margin'] for o in occ), 4),
                          ink_density_browser_over_reference=dict(min=round(min(o['ink_density'] / o['reference_ink_density'] for o in occ), 4), max=round(max(o['ink_density'] / o['reference_ink_density'] for o in occ), 4)),
                          center_offset_max=round(max(max(abs(v) for v in o['center_offset']) for o in occ), 4),
                          aspect_deviation_max=round(max(o['aspect_deviation'] for o in occ), 4), size_deviation_max=round(max(o['size_deviation'] for o in occ), 4))
    out['all_passed'] = not out['missing_pages'] and out['summary']['pages_passed'] == len(expected) and not out['errors']
    (EVID / 'app-check-compare.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    for p in out['pages']:
        for c in p['chars']:
            for o in c['occurrences']:
                if 'ncc' in o:
                    print(f"@{p['page']} {c['codepoint']}#{o['k'] + 1} ncc {o['ncc_own']:.3f} (unshifted {o['ncc_unshifted_own']:.3f}) next {o['best_other']['codepoint']} {o['best_other']['ncc']:.3f} rank {o['rank']}"
                          f" off {o['center_offset']} aspect {o['aspect_deviation']} size {o['size_deviation']} density {o['ink_density']}/{o['reference_ink_density']} font {o['font_expected']}"
                          + ('' if all(o['checks'].values()) else ' FAIL ' + str({k: v for k, v in o['checks'].items() if not v})))
                else:
                    print(f"@{p['page']} {c['codepoint']}#{o['k'] + 1} FAILED: {o.get('failed')}")
    print(out['summary'], '| errors', out['errors'])
    print('ALL PASSED' if out['all_passed'] else 'NOT PASSED')
    # contact sheets: every occurrence's screenshot at half size, with page, code point and the readings
    shots = [(p['page'], c['codepoint'], o) for p in out['pages'] for c in p['chars'] for o in c['occurrences'] if o.get('screenshot')]
    lab = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)
    per, cols = 24, 6
    for n in range(0, len(shots), per):
        part = shots[n:n + per]
        cw, chh, lh = 300, 314, 22
        sheet = Image.new('RGB', (cols * cw, lh * 2 + ((len(part) + cols - 1) // cols) * (chh + lh)), 'white')
        d = ImageDraw.Draw(sheet)
        for i, (page, code, o) in enumerate(part):
            x, y = (i % cols) * cw, (i // cols) * (chh + lh) + lh * 2
            im = Image.open(FIG / o['screenshot']).convert('RGB')
            im.thumbnail((cw - 4, chh - 4))
            sheet.paste(im, (x + 2, y + lh))
            ok = all(o['checks'].values())
            d.text((x + 4, y + 2), f"@{page} {code}  NCC {o['ncc_own']:.2f} (next {o['best_other']['ncc']:.2f})" + ('' if ok else '  FAIL'), fill=(0, 0, 0) if ok else (200, 0, 0), font=lab)
        d.text((4, 4), f"{EVID.name}: the replaced characters as the proofreading app renders them (dev server, headless Chrome, window {check['window']['width']} px; "
                       f"the cell at 8x, shown at half size) - sheet {n // per + 1}", fill=(0, 0, 0), font=lab)
        name = FIG / f'app-crops-{n // per + 1}.png'
        sheet.save(name, optimize=True)
        print('sheet', name.name, sheet.size, name.stat().st_size)


if __name__ == '__main__':
    main()
