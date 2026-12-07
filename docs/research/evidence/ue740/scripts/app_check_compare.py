# -*- coding: utf-8 -*-
"""Tell the glyph in the app_check.mjs screenshot of U+E740 apart from what it must not be (looking at a picture is not a
check). The comparison functions are the 2026-12-07 copy event's app_check_compare.py, imported unchanged (ink of the cell
window → ink box → blurred → 96 × 96 → normalised cross-correlation over shifts of up to 2 cells); this script only names
the candidates for one page and one character.

    var/venvs/scan-grid/bin/python app_check_compare.py        (after: node …/2026-12-07-descriptive-chars-copy/scripts/app_check.mjs
                                                              <event>/app-check.json docs/research/figures/ue740/app-check 3010:E740)
Candidates, each drawn from the production font at the screenshot's scale: U+E740 itself; the near kin 𢼕 U+22F15 (⿰氐攵)
and 𣢎 U+2388E (⿰氏欠); the headword 𣶌 U+23D8C; the two parts on their own, 氏 and 攵; the neighbouring slot U+E739 and
the slot before this one's predecessor range, U+E704 (a wrong slot would show as one of them). U+E740 must rank first by
the copy event's thresholds (ACCEPT there, the assistant's). The browser's own account of the font of the run must equal
the prediction from the font stack and the cmaps (a fallback font would show up as other counts or a family that is not
one of the app's web fonts). Writes <event>/app-check-compare.json."""
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, REPO, T  # noqa: E402

PREV = REPO / 'docs/research/evidence/2026-12-07-descriptive-chars-copy/scripts/app_check_compare.py'
spec = importlib.util.spec_from_file_location('app_check_compare_prev', PREV)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)

OWN = chr(T['cp'])
OTHERS = [  # (character, what it is); every one is in the production fonts of the app's small-text stack
    ('\U00022F15', 'near kin ⿰氐攵 (an extra bottom stroke on the left)'), ('\U0002388E', 'near kin ⿰氏欠 (right part 欠)'),
    ('\U00023D8C', 'the headword 𣶌 of the entry'), ('氏', 'the left part on its own'), ('攵', 'the right part on its own'),
    ('\ue739', 'the slot before this one (2026-12-05 batch)'), ('\ue704', 'another slot of the PUA range (2026-11-23)'),
]
assert [f'U+{ord(c):04X}' for c, _ in OTHERS[:3]] == ['U+22F15', 'U+2388E', 'U+23D8C']


def main():
    check = json.loads((EVID / 'app-check.json').read_text(encoding='utf-8'))
    plan = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
    assert plan['page'] == T['page'] and plan['replacement']['after_display'].endswith(T['code'])
    page = next(p for p in check['pages'] if p['page'] == T['page'])
    assert page['found'] and page['onThisPage'], page
    entry = next(c for c in page['chars'] if c['ch'] == OWN)
    out = dict(event=EVID.name, page=T['page'], script=f'docs/research/evidence/{EVID.name}/scripts/app_check_compare.py',
               comparison_functions=f'{PREV.relative_to(REPO).as_posix()} (imported)', app_check=dict(window=check['window'], start_title=check.get('startTitle'), editor_head=page.get('editorHead'), title_head=page.get('titleHead')),
               method=('字格窗口內的墨跡（亮度低於窗口背景與黑的中點；貼着窗口邊的連通墨跡是畫在字格邊上的框線或圈，不算）與生產字體在截圖比例下渲染出的墨跡，'
                       '各取墨跡外框、按框的 1.25% 高斯模糊、縮到 96×96，在 ±2 格平移範圍內取歸一化互相關的最大值；與近親、字頭、兩個部件單字、相鄰字位逐一比，本字必須排第一。'
                       '字體：瀏覽器自報畫這個字格所用的字體（CSS.getPlatformFontsForNode）須等於按字體棧與 cmap 對字格裏各字預測的結果'),
               accept=dict(M.ACCEPT, note='門檻沿用 2026-12-07 複製事件（助手按那一輪的讀數定的）'), candidates={f'U+{ord(c):04X}': what for c, what in [(OWN, 'U+E740 itself')] + OTHERS}, occurrences=[], errors=check['errors'])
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
        r['best_other'] = dict(codepoint=ranked[0][0] if r['rank'] != 1 else ranked[1][0], ncc=ranked[0][1] if r['rank'] != 1 else ranked[1][1], what=out['candidates'][(ranked[0][0] if r['rank'] != 1 else ranked[1][0])])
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
    out['expected_occurrences'] = 1
    out['all_passed'] = len(entry['occurrences']) == 1 and bool(occ) and all(o['passed'] for o in out['occurrences']) and not out['errors']
    (EVID / 'app-check-compare.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for o in out['occurrences']:
        if 'ncc' in o:
            print(f"@{T['page']} {T['code']} ncc {o['ncc_own']:.3f} | next {o['best_other']['codepoint']} ({o['best_other']['what']}) {o['best_other']['ncc']:.3f} | rank {o['rank']} | margin {o['margin']}"
                  f" | off {o['center_offset']} aspect {o['aspect_deviation']} | font {o['font_expected']} reported {o['font_reported']}" + ('' if o['passed'] else ' FAIL ' + str({k: v for k, v in o['checks'].items() if not v})))
            print('   all candidates:', o['ncc'])
    print('ALL PASSED' if out['all_passed'] else 'NOT PASSED', '| errors', out['errors'])
    raise SystemExit(0 if out['all_passed'] else 1)


if __name__ == '__main__':
    main()
