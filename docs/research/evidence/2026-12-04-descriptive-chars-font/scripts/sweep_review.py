"""sweep-review.json — the review of every candidate the two same-form search checkpoints listed, from the sweep
tool's JSON plus the two notes files (review_notes_A.py / review_notes_B.py, written while looking at the review
sheets and the zoom sheets):

    python3 sweep_review.py
Every candidate of shape-sweep-A.json (top 5 under each query) and shape-sweep-B.json (top 20 under each rough
composition) gets its rank, code point, distance, IDS, the parts as read, and same_form True/False/None (None = no
individual reading recorded; the first eight targets of checkpoint B were noted per font as one string, so only the
tokens that match a candidate's character could be placed). The same-form finds are collected in one list with the
zoom sheet that settled them. Readings are the assistant's; the user decides what to do with a find (spec §3.1).
"""
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID

FONTS = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
KEY = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}
SOLIDS = {'￭', '．', '﹒'}


def notes(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / f'review_notes_{name}.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def place(tokens, cands):
    """tokens in rank order onto the candidates; a token is placed on the first not-yet-used candidate whose
    character it starts with (solid shapes on the three halfwidth/fullwidth solid code points)"""
    out = [None] * len(cands)
    used = set()
    for tok in tokens:
        for i, c in enumerate(cands):
            if i in used:
                continue
            ch = c.get('char') or ''
            ok = (ch and (tok.startswith(ch) or ch in tok[:4])) or (tok.startswith('solid') and ch in SOLIDS) or (tok.startswith('heavy') and ch in SOLIDS)
            if ok:
                out[i] = tok
                used.add(i)
                break
    return out


def main():
    A, B = notes('A').A, notes('B').B
    sweep_a = json.loads((EVID / 'shape-sweep-A.json').read_text())
    sweep_b = json.loads((EVID / 'shape-sweep-B.json').read_text())
    plan_a = json.loads((EVID / 'sweep-plan-A.json').read_text())
    plan_b = json.loads((EVID / 'sweep-plan-B.json').read_text())
    tops_a = {f['font']: f['top'] for f in sweep_a['fonts']}
    tops_b = {f['font']: f['top'] for f in sweep_b['fonts']}
    spec = json.loads((Path(__file__).resolve().parent / 'zoom-spec.json').read_text())
    fig = 'docs/research/figures/' + EVID.name
    targets, finds, count = {}, [], dict(A=[0, 0], B=[0, 0])
    for t in TARGETS:
        name = t['name']
        entry = dict(ids=t['ids'], code=t['code'], page=t['page'], category=t['cat'])
        # checkpoint A
        qa = plan_a['queries'][name]
        queries = {}
        for q in ['crop'] + [f'donor-U+{ord(ch):04X}' for ch in qa['donors']]:
            notes_q = A[name].get('crop' if q == 'crop' else 'donor_' + q[7:].replace('+', ''), {})
            rows = []
            for i, c in enumerate(tops_a['guji-planef.ttf'][name if q == 'crop' else q]):
                parts = notes_q.get(i + 1)
                rows.append(dict(rank=i + 1, cp=c['cp'], score=round(c['score'], 2), parts=parts, same_form=(c['cp'] in A[name]['same_form']) if A[name]['same_form'] else (False if parts else None)))
                count['A'][0] += 1
                count['A'][1] += parts is not None
            queries[q] = rows
        entry['A'] = dict(conclusion=A[name]['conclusion'], same_form=A[name]['same_form'], queries=queries)
        # checkpoint B
        fb = {}
        for font in FONTS:
            tokens = B[name].get(KEY[font], [])
            cands = tops_b[font][name]
            placed = tokens if len(tokens) == len(cands) else place(tokens, cands)
            rows = []
            for i, c in enumerate(cands):
                parts = placed[i] if i < len(placed) else None
                sf = c['cp'] in B[name]['same']
                rows.append(dict(rank=i + 1, cp=c['cp'], score=round(c['score'], 2), parts=parts,
                                same_form=True if sf else (False if parts else None), zoom=B[name].get('zoom', {}).get(c['cp'])))
                count['B'][0] += 1
                count['B'][1] += parts is not None
                if sf:
                    finds.append(dict(target=name, ids=t['ids'], target_code=t['code'], page=t['page'], category=t['cat'], font=font, cp=c['cp'], score=round(c['score'], 2),
                                      found_by=('checkpoint B: rank %d under the rough composition' % (i + 1)), zoom_sheet=f'{fig}/zoom-{name}-1.png',
                                      zoom=B[name].get('zoom', {}).get(c['cp'])))
            fb[KEY[font]] = rows
        for cp in B[name]['same']:
            if not any(f['target'] == name and f['cp'] == cp for f in finds):
                c = next((r for r in tops_b['guji-planef.ttf'][name] if r['cp'] == cp), None)
                finds.append(dict(target=name, ids=t['ids'], target_code=t['code'], page=t['page'], category=t['cat'], font='guji-planef.ttf', cp=cp,
                                  score=round(c['score'], 2) if c else None, found_by=('checkpoint B: rank %d under the rough composition' % (tops_b['guji-planef.ttf'][name].index(c) + 1)) if c else 'zoom sheet only',
                                  zoom_sheet=f'{fig}/zoom-{name}-1.png', zoom=B[name].get('zoom', {}).get(cp)))
        for cp in A[name]['same_form']:
            if cp in B[name]['same'] or any(f['target'] == name and f['cp'] == cp for f in finds):
                continue
            rows = tops_a['guji-planef.ttf'][name]
            c = next(r for r in rows if r['cp'] == cp)
            finds.append(dict(target=name, ids=t['ids'], target_code=t['code'], page=t['page'], category=t['cat'], font='guji-planef.ttf', cp=cp, score=round(c['score'], 2),
                              found_by=f'checkpoint A: rank {rows.index(c) + 1} under the print crop (not in the top 20 under the rough composition)',
                              zoom_sheet=f'{fig}/zoom-{name}-1.png', zoom=A[name].get('crop', {}).get(rows.index(c) + 1)))
        entry['B'] = dict(conclusion=B[name]['conclusion'], same_form=B[name]['same'], zoomed=spec.get(name, {}), fonts=fb)
        targets[name] = entry
    finds.sort(key=lambda f: (f['page'], f['target']))
    for f in finds:
        f['zoom_sheet'] = f"{fig}/zoom-{f['target']}-1.png"
    out = dict(
        event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        ruler=sweep_b.get('ruler'),
        method=dict(
            A=dict(font='guji-planef.ttf', queries='each target\'s print crop + every character the descriptions name', top=5, candidates=count['A'][0], individually_read=count['A'][1],
                   note='print crops are the grey crops tools/fonts/sources/<name>-scan-original.png (prep_crops.py; the sweep tool takes ink < 128 itself); donor queries are rendered from the first small font that maps the character; the sha256 of every query image is in query-sha256.json'),
            B=dict(fonts=list(FONTS), queries='the first rough composition of each target (evidence/2026-12-04-descriptive-chars-sim/packages/<key>/rough.png)', top=20, candidates=count['B'][0], individually_read=count['B'][1]),
            query_hashes='query-sha256.json (the query images themselves live in /tmp and are not kept)',
            review_sheets=dict(A=f'{fig}/sweep-A-<name>.png (one row per query)', B=f'{fig}/sweep-B-<name>.png (one block per font, rows of seven)'),
            zoom='candidates not ruled out on the 170 px sheets were rendered again at 325 px beside the print mask and the rough composition (zoom_sheets.py, list in zoom-spec.json)',
            same_form='True only when every part and the arrangement match the target; None where no individual reading was recorded',
            readings='the assistant\'s'),
        same_form_finds=finds,
        limitations=[
            'A ranking, not a proof of absence: each of the two query shapes finds same-form glyphs the other misses. U+F0017 (⿰山不) is first under the print crop and outside the top 20 under the rough composition; U+F708C (⿰丂丂) is first under the rough composition and outside the top 5 under the print crop. A vendor glyph whose proportions follow neither shape would be missed by both.',
            'Correction of 2026-12-05: planef U+F8BD7 (for U+E729 ⿱宷火) and U+F0DFE (for U+E737 ⿰𠂤來) had been listed as same-form after 325 px sheets; the user took them off the list (U+F8BD7 has a vertical through two horizontals under 宀, not 米; U+F0DFE has a reversed top stroke, one inner horizontal and a bottom stroke extending left, not 𠂤). Every checkpoint-B candidate of the two targets (60 each) was looked at again at 300 px (recheck-<name>-<n>.png) and the three remaining finds at 500 px (big-<name>-<n>.png); they stand.',
            'The IDS index (CHISE snapshot of the survey) is the complete answer for encoded characters: no encoded character has the structure of any of the 22 D targets (U+2F8A4, a CJK compatibility ideograph canonical to U+226D4 ⿰心東, is listed in CHISE with ⿰心柬 like U+317AB itself). The sweeps of plane0 and plane2 therefore only double-check the index; the sweep of planef is the only way to reach its vendor private-use glyphs, which no index describes.',
            'planef holds solid placeholder shapes (crown, circle, trapezoid, arrow, blob at a few code points) and heavy-weight glyphs; they rank high under many queries and were noted as such.'],
        targets=targets)
    (EVID / 'sweep-review.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    print('candidates', count, '| same-form finds', len(finds))
    for f in finds:
        print(' ', f['target'], f['ids'], '@' + str(f['page']), f['font'], f['cp'], f['score'], '|', f['found_by'])


if __name__ == '__main__':
    main()
