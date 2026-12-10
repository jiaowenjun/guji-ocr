# -*- coding: utf-8 -*-
"""Component forms for the two parts of the target (functions of the 2026-12-04 batch's forms.py, imported): for each
part in its position, the compound glyphs of the small fonts whose CHISE IDS has it in that position are split contour by
contour against the standalone glyphs of their parts; the halves that split cleanly are grouped, and the largest group's
first member is the form taken. Writes <event>/forms.json and the colour sheets figures/ue741/forms-sheet-*.png
(red = the part, blue = the other part of the compound; right tile: the extracted half).

    var/venvs/scan-grid/bin/python forms_pairs.py"""
import json
import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, SPEC, add_paths  # noqa: E402

add_paths()
import forms as F  # noqa: E402

PAIRS = [(part, role) for part, role in zip(SPEC['parts'], ('left', 'right'))]
PICKLE = Path('/tmp/dc-3209/build/forms.pkl')           # the build step reads the full records from here


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    PICKLE.parent.mkdir(parents=True, exist_ok=True)
    res = []
    for ids, role in PAIRS:
        t0 = time.time()
        r = F.form(ids, role)
        r['seconds'] = round(time.time() - t0, 1)
        res.append(r)
        if not r['ok']:
            print(ids, role, 'NONE analogs', r['n_analogs'], 'tried', len(r['tried']))
            continue
        c = r['chosen']
        print(ids, role, 'analogs', r['n_analogs'], 'tried', len(r['tried']), 'clean', len(r['clean']), 'groups', [len(g) for g in r['groups']], '| chosen', c['cp'], c['char'], c['ids'], c['font'],
              'box', [round(v) for v in c['box']], 'contours', c['contours'], 'of', len(c['labels']), 'labels', ''.join(map(str, c['labels'])), '%.1fs' % r['seconds'])
    pickle.dump(res, open(PICKLE, 'wb'))
    out = [dict(ids=r['ids'], role=r['role'], ok=r['ok'], n_analogs=r['n_analogs'], seconds=r['seconds'], tried=r['tried'],
                groups=[[F.record(h) for h in g] for g in r['groups']]) for r in res]
    (EVID / 'forms.json').write_text(json.dumps(dict(pairs=out, numbers=dict(min_margin=F.MIN_MARGIN, max_tries=F.MAX_TRIES, enough=F.ENOUGH, box_tolerance=F.BOX_TOLERANCE),
                                                     generator='docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/forms.py (form), called by ue741/scripts/forms_pairs.py',
                                                     note='component forms split from real compound glyphs; the sheets were read by the assistant'), ensure_ascii=False, indent=1) + '\n')
    for o in F.sheet(res, str(FIG / 'forms-sheet'), px=220, per_page=40):
        print('sheet', Path(o).relative_to(EVID.parents[2]))


if __name__ == '__main__':
    main()
