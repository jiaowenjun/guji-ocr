# -*- coding: utf-8 -*-
"""Tell the glyph in the app_check.mjs screenshots of U+E741 apart from what it must not be (looking at a picture is not a
check). The comparison functions are the 2026-12-07 copy event's app_check_compare.py, imported unchanged (ink of the cell
window → ink box → blurred → 96 × 96 → normalised cross-correlation over shifts of up to 2 cells); this script only names
the candidates for one page and one character, of which the page has two occurrences.

    var/venvs/scan-grid/bin/python app_check_compare.py        (after: node …/2026-12-07-descriptive-chars-copy/scripts/app_check.mjs
                                                              <event>/app-check.json docs/research/figures/ue741/app-check 3209:E741)
Candidates, each drawn from the production font at the screenshot's scale: U+E741 itself; the near kin \U000243EF (fire with an
enclosure over 土 on the right); the right part on its own (\U00022029); the headword \U00024229 of the entry; the part 火 on its own; 㷢,
the character whose vulgar form the target is; the nearest planef candidates (the right part's top over 土; a 室 on the right);
the neighbouring slots U+E740 and U+E739 (a wrong slot would show as one of them). U+E741 must rank first in both occurrences
by the copy event's thresholds (ACCEPT there, the assistant's). The browser's own account of the font of the run must equal
the prediction from the font stack and the cmaps. Writes <event>/app-check-compare.json."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, HEAD, OCC, REPO, RIGHT, T, ZHA  # noqa: E402

PREV = REPO / 'docs/research/evidence/2026-12-07-descriptive-chars-copy/scripts/app_check_compare.py'
spec = importlib.util.spec_from_file_location('app_check_compare_prev', PREV)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

KIN = '\U000243EF'
OWN = chr(T['cp'])
OTHERS = [  # (character, what it is); every one is in the production fonts of the app's small-text stack
    (KIN, 'near kin: fire with an enclosure over 土 on the right'),
    (RIGHT, 'the right part on its own'),
    (HEAD, 'the headword of the entry'),
    ('\u706B', 'the part 火 on its own'),
    (ZHA, '㷢, the character whose vulgar form the target is'),
    ('\U000F6D1A', 'the nearest planef candidate: the right part\'s top over 土 (no fire)'),
    ('\U000F8859', 'the nearest planef candidate of checkpoint B: fire with a 室-like right part'),
    ('\ue740', 'the slot before this one (2026-12-07)'), ('\ue739', 'another slot of the 2026-12-05 batch'),
]
assert [f'U+{ord(c):04X}' for c, _ in OTHERS[:6]] == ['U+243EF', 'U+22029', 'U+24229', 'U+706B', 'U+3DE2', 'U+F6D1A'] and len(OCC) == 2


def main():
    check = json.loads((EVID / 'app-check.json').read_text(encoding='utf-8'))
    plan = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
    assert plan['page'] == T['page'] and len(plan['replacements']) == len(OCC) and all(r['after_display'].endswith(T['code']) for r in plan['replacements'])
    page = next(p for p in check['pages'] if p['page'] == T['page'])
    assert page['found'] and page['onThisPage'], page
    entry = next(c for c in page['chars'] if c['ch'] == OWN)
    out = dict(event=EVID.name, page=T['page'], script=f'docs/research/evidence/{EVID.name}/scripts/app_check_compare.py',
               comparison_functions=f'{PREV.relative_to(REPO).as_posix()} (imported)', app_check=dict(window=check['window'], start_title=check.get('startTitle'), editor_head=page.get('editorHead'), title_head=page.get('titleHead')),
               method=('字格窗口內的墨跡（亮度低於窗口背景與黑的中點；貼着窗口邊的連通墨跡是畫在字格邊上的框線或圈，不算）與生產字體在截圖比例下渲染出的墨跡，'
                       '各取墨跡外框、按框的 1.25% 高斯模糊、縮到 96×96，在 ±2 格平移範圍內取歸一化互相關的最大值；與近親、右部件單字、字頭、部件 火、㷢、最近的 planef 候選、相鄰字位逐一比，本字必須排第一。'
                       '字體：瀏覽器自報畫這個字格所用的字體（CSS.getPlatformFontsForNode）須等於按字體棧與 cmap 對字格裏各字預測的結果'),
               accept=dict(M.ACCEPT, note='門檻沿用 2026-12-07 複製事件（助手按那一輪的讀數定的）'), candidates={f'U+{ord(c):04X}': what for c, what in [(OWN, 'U+E741 itself')] + OTHERS}, occurrences=[], errors=check['errors'])
    refs = {}
    for o in entry['occurrences']:
        r = dict(k=o['k'], visible=o['visible'], visible_as_loaded=o.get('visibleAsLoaded'), screenshot=o.get('screenshot'), scrolled=o['scrolled'], run=o.get('run'), x=o['x'], y=o['y'], w=o['w'], h=o['h'])
        if not (o['visible'] and o.get('screenshot')):
            r['passed'] = False
            out['occurrences'].append(r)
            continue
        im = Image.open(FIG / o['screenshot']).convert('L')
        a = np.asarray(im)
        s = im.width / (o['w'] + 2 * o['pad'])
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
        shot = M.ink_map(ink)
        size = int(round(float(o['fontSize'].rstrip('px')) * s))
        r.update(platform_fonts=o.get('platformFonts'), font_size_css_px=o['fontSize'], image_scale=round(s, 4), background_luminance=round(bg, 1),
                 ink_pixels=int(ink.sum()), ink_touching_edge_dropped=dropped, reference_px=size)
        assert shot is not None, 'no ink in the cell'
        sm, (sx0, sy0, sx1, sy1), density = shot
        r['center_offset'] = [round(((sx0 + sx1) / 2) / w - 0.5, 4), round(((sy0 + sy1) / 2) / h - 0.5, 4)]
        r['ncc'] = {}
        for c, _ in [(OWN, '')] + OTHERS:
            if (c, size) not in refs:
                refs[(c, size)] = M.ink_map(M.reference(c, size))
            rm, box, _ = refs[(c, size)]
            r['ncc'][f'U+{ord(c):04X}'] = round(M.match(sm, rm), 4)
            if c == OWN:
                r['reference_ink_box'] = [box[2] - box[0], box[3] - box[1]]
        code = T['code']
        r['ink_box'] = [sx1 - sx0, sy1 - sy0]
        r['aspect'], r['reference_aspect'] = round(r['ink_box'][0] / r['ink_box'][1], 4), round(r['reference_ink_box'][0] / r['reference_ink_box'][1], 4)
        r['aspect_deviation'] = round(float(abs(np.log(r['aspect'] / r['reference_aspect']))), 4)
        ranked = sorted(r['ncc'].items(), key=lambda kv: -kv[1])
        r['rank'] = [k for k, _ in ranked].index(code) + 1
        r['ncc_own'] = r['ncc'][code]
        other = ranked[0] if r['rank'] != 1 else ranked[1]
        r['best_other'] = dict(codepoint=other[0], ncc=other[1], what=out['candidates'][other[0]])
        r['margin'] = round(r['ncc_own'] - r['best_other']['ncc'], 4)
        r['font_expected'] = M.font_of(T['cp'])[0]
        reported = {}
        for f in r['platform_fonts'] or []:
            if f['familyName'] in M.FAMILIES and f['isCustomFont']:
                reported[f['familyName']] = reported.get(f['familyName'], 0) + f['glyphCount']
        r['font_predicted'], r['font_reported'] = M.predicted(o.get('run') or ''), reported
        A = M.ACCEPT
        r['checks'] = dict(ncc=bool(r['ncc_own'] >= A['min_ncc']), first=bool(r['rank'] == 1), margin=bool(r['margin'] >= A['min_margin']),
                           centred=bool(max(abs(v) for v in r['center_offset']) <= A['max_center_offset']),
                           aspect=bool(r['aspect_deviation'] <= A['max_aspect_deviation']),
                           font=bool(reported == r['font_predicted'] and r['font_predicted'].get(r['font_expected'], 0) >= 1))
        r['passed'] = all(r['checks'].values())
        out['occurrences'].append(r)
    occ = [o for o in out['occurrences'] if 'ncc' in o]
    out['expected_occurrences'] = len(OCC)
    out['all_passed'] = len(entry['occurrences']) == len(OCC) and bool(occ) and all(o['passed'] for o in out['occurrences']) and not out['errors']
    (EVID / 'app-check-compare.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for o in out['occurrences']:
        if 'ncc' in o:
            print(f"@{T['page']} {T['code']} ncc {o['ncc_own']:.3f} | next {o['best_other']['codepoint']} ({o['best_other']['what']}) {o['best_other']['ncc']:.3f} | rank {o['rank']} | margin {o['margin']}"
                  f" | off {o['center_offset']} aspect {o['aspect_deviation']} | font {o['font_expected']} reported {o['font_reported']}" + ('' if o['passed'] else ' FAIL ' + str({k: v for k, v in o['checks'].items() if not v})))
        else:
            print(f"@{T['page']} occurrence not visible / not photographed:", {k: v for k, v in o.items() if k in ('k', 'visible', 'screenshot', 'scrolled')})
    print('ALL PASSED' if out['all_passed'] else 'NOT PASSED', '| errors', out['errors'])
    raise SystemExit(0 if out['all_passed'] else 1)


if __name__ == '__main__':
    main()
