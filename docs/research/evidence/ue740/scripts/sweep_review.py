# -*- coding: utf-8 -*-
"""The review of the same-form search: every candidate of the two checkpoints with its structure and the assistant's
verdict, read off the labelled sheets (figures/ue740/review-*.png: every candidate of a font in one row, with its IDS when
it has one) and, for the nearest ones, off figures/ue740/kin-*.png (360 px beside the carving). The search itself was run
before any layout work with tools/fonts/guji_font_sweep.py:

    A  (planef, top 5):  guji_font_sweep.py <scan crop> --donor 氏 --donor 攵 --top 5 --font guji-planef.ttf
    B  (three small fonts, top 20):  guji_font_sweep.py <first rough composition of tools/fonts/ids_font_compose.py> --top 20
The tool's records are shape-sweep-A.json / shape-sweep-B.json (its query paths were a scratch directory; the same bytes
are kept under <event>/queries/ and, for the print crop, in tools/fonts/sources/); its own 380 px sheets are
figures/ue740/sweep-*.png. Writes <event>/sweep-review.json and <event>/sweep-plan.json.

    python3 sweep_review.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, REPO, SOURCES, T, sha_file  # noqa: E402

INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
# the assistant's reading of the candidates that have no IDS, and of the nearest encoded ones (sheets review-*.png, kin-*.png)
READ = {
    'U+F5903': 'left: a 𠥑-like box with strokes inside; right 攵 — not 氏',
    'U+F77D7': 'left 飠; right 攵',
    'U+F9236': 'left a 皿-like box; right 攵',
    'U+F0E7C': 'a cursive two-stroke glyph; neither part is 氏 or 攵',
    'U+F242F': 'left a 臣-like box; right 攵',
    'U+F5A53': '氏 alone, a variant with the dot grown into the hook', 'U+F5A54': '氏 alone, a variant', 'U+F1660': '氏 alone, a variant',
    'U+F1454': '氏 alone, a variant', 'U+F15BB': 'a 乇-like form; no 攵',
    'U+F18DE': '攵 alone', 'U+F29BC': '攵 alone', 'U+F5FF5': '攵 alone', 'U+F1244': '攵 alone', 'U+F83EE': '攵 alone',
    'U+F62F4': 'the nearest of checkpoint B (1.48): left a 匚-shaped enclosure with strokes inside (the 斜钩 of 氏 is not there); right 攵 — not the same form',
    'U+F1E4E': 'left a 㡀-like form; right 攵', 'U+F2034': 'left a 爭-like form; right 攵', 'U+F6899': 'left a 冊-like form; right 攵',
    'U+F5AA3': 'left 鳥; right 攵', 'U+F14B0': '⿰氐攵 as the vendor draws it: 氐 with its bottom horizontal — the form differs from the target in that stroke',
    'U+F0334': 'left 咅; right 攵', 'U+F9205': 'left 業; right 攵', 'U+F1500': 'left 咅; right 攵', 'U+F9161': 'left 酉; right 攵',
    'U+F034E': 'left 南; right 攵', 'U+F0E6B': 'left a 吅-like pair; right 攵',
    'U+F7BD6': '氐 on the left with a curled bottom stroke, 攵 on the right — the bottom horizontal makes it 氐, not 氏',
    'U+F172F': 'left 亩; right 攵', 'U+FCB50': 'left 來; right 攵', 'U+F0922': 'left 副; right 攵', 'U+F88A5': 'left 麻; right 攵',
    'U+F71AD': 'left a 翏-like form; right 攵', 'U+FCB2C': 'left a 臣-like box; right 攵', 'U+FCB53': 'left 糸; right 攵',
    'U+22F15': '⿰氐攵: the right part is 攵, the left part is 氐 (bottom horizontal) — one stroke more than the target; the nearest encoded kin',
    'U+2388E': '⿰氏欠: the left part is 氏, the right part is 欠 (hooked top stroke), not 攵',
    'U+3CB3': '⿰氐失: left 氐, right 失',
}
KIN = ['U+22F15', 'U+2388E', 'U+F62F4', 'U+F14B0', 'U+F7BD6', 'U+FCB2C', 'U+3CB3']


def structure(cp):
    h = f'{cp:04X}' if cp <= 0xFFFF else f'{cp:05X}'
    idx = json.loads(INDEX.read_text(encoding='utf-8'))['index']
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    ids = sorted({k for k, v in idx.items() if any(e[0] == h for e in v)}) or ([fb[h]] if fb.get(h) else [])
    return ids


def verdict(cp):
    note = READ.get(cp)
    ids = structure(int(cp[2:], 16))
    if note:
        return ids, note, False
    if T['ids'] in ids:
        raise SystemExit(f'{cp} has the IDS of the target: stop, a same-form glyph was found')
    if ids:
        return ids, 'IDS ' + ' / '.join(ids) + ': the parts do not both match ⿰氏攵 (seen on the labelled sheet)', False
    raise SystemExit(f'{cp} has neither an IDS nor a reading: review it before writing this record')


def main():
    a = json.loads((EVID / 'shape-sweep-A.json').read_text(encoding='utf-8'))
    b = json.loads((EVID / 'shape-sweep-B.json').read_text(encoding='utf-8'))
    q = {x['name']: x for x in a['queries'] + b['queries']}
    assert q['scan-original']['sha256'] == sha_file(SOURCES / 'e740-scan-original.png') == sha_file(EVID / 'queries' / 'scan-original.png')
    assert q['rough-first']['sha256'] == sha_file(EVID / 'queries' / 'rough-first.png') == sha_file(EVID / 'rough-first' / 'rough.png')
    out = dict(
        target=dict(code=T['code'], ids=T['ids']), spec='docs/font-replenishment-spec.md §3.1', tool='tools/fonts/guji_font_sweep.py',
        order='A then B, one after the other, before any component was looked at; nothing between them and nothing refined before B',
        checkpoints={}, figures=dict(tool_sheets='figures/ue740/sweep-*.png (the tool\'s 380 px sheets, copied from the scratch directory the tool wrote to)',
                                     labelled_sheets='figures/ue740/review-A-*.png, review-B-*.png (every candidate of a font in one picture with its IDS)',
                                     nearest='figures/ue740/kin-1.png, kin-2.png (the nearest six at 360 px beside the carving, with 氏 and 氐)'),
        scratch_paths='the tool recorded its queries and sheets under /private/tmp/dc-3010/formal/; the query images are the bytes now kept under <event>/queries/ and tools/fonts/sources/, the sheets under figures/ue740/')
    n = 0
    for tag, res in (('A', a), ('B', b)):
        cp = dict(fonts={f['font']: f['swept'] for f in res['fonts']}, queries=[x['name'] for x in res['queries']], seconds=res['seconds'],
                  generated_at=res['generated_at'], review_sheets=len(res['review_sheets']), candidates=[])
        for f in res['fonts']:
            for qname, rows in f['top'].items():
                for i, r in enumerate(rows):
                    ids, note, same = verdict(r['cp'])
                    cp['candidates'].append(dict(query=qname, font=f['font'], rank=i + 1, cp=r['cp'], score=r['score'], ids=ids, reading=note, same_form=same, nearest=r['cp'] in KIN))
                    n += 1
        cp['reviewed'] = n
        out['checkpoints'][tag] = cp
    assert len(out['checkpoints']['A']['candidates']) == 15 and len(out['checkpoints']['B']['candidates']) == 60
    near = lambda c: [f"{x['cp']}（{x['score']:.2f}，{x['reading'].split('：')[-1][:40] if '：' in x['reading'] else x['reading'][:40]}）" for x in c if x['nearest']]
    out['conclusion'] = dict(
        A='未发现同形字（planef 42,520 个码位；查询：原刻裁片、部件 氏、部件 攵，各前 5 名，15 个逐个看过）。裁片最近的是 U+F5903（2.04，左半是方框）、U+F77D7（2.16，⿰飠攵）；部件 氏 的前 5 名都是 氏 的异形，部件 攵 的前 5 名都是 攵 单体。',
        B='未发现同形字（plane0 29,044、plane2 61,128、planef 42,520 个码位，粗组合查询各前 20 名，60 个逐个看过）。最近的是 planef U+F62F4（1.48，左半是匚形框）、U+F14B0（1.98，⿰氐攵）；plane2 U+2388E（1.97，⿰氏欠）、U+22F15（2.03，⿰氐攵）；plane0 U+655E 敞（1.97）。都是「⿰某攵」的近亲：左半不是 氏，或比 氏 多一笔底横（氐）；U+2388E 左半是 氏 而右半是 欠。',
        nearest=dict(A=near(out['checkpoints']['A']['candidates']), B=near(out['checkpoints']['B']['candidates'])),
        reviewed_code_points=n, note='A ranking is not proof of absence. What the code-point sweep cannot see is in audit.json (hidden_forms): the small font plane0 and the large font carry only a `vert` table, none of whose 71 resp. 22 substitutions touches the parts or the headword; plane2 and planef have no GSUB; no font has a format-14 cmap; plane0 has 95 unmapped glyphs, all far from the print (the nearest 2.589; same-form glyphs measure 0.7\u20131.7).')
    (EVID / 'sweep-review.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (EVID / 'sweep-plan.json').write_text(json.dumps(dict(
        A=dict(command='var/venvs/scan-grid/bin/python tools/fonts/guji_font_sweep.py <scan crop> --donor 氏 --donor 攵 --top 5 --font apps/guji-preview-grid/public/fonts/guji-planef.ttf --output shape-sweep-A.json --sheet sweep-A',
               query_images=dict(**{'scan-original': 'tools/fonts/sources/e740-scan-original.png (queries/scan-original.png)'}, donors={'氏': 'U+6C0F', '攵': 'U+6535'}, rendered_from='guji-plane0.ttf')),
        B=dict(command='var/venvs/scan-grid/bin/python tools/fonts/guji_font_sweep.py <first rough composition> --top 20 --output shape-sweep-B.json --sheet sweep-B',
               query_images={'rough-first': 'queries/rough-first.png = rough-first/rough.png: the first composition of tools/fonts/ids_font_compose.py for ⿰氏攵 (both parts as standalone outlines, squeezed to 0.491 of their width; nothing adjusted by hand)'})),
        ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('reviewed', n, '| nearest', out['conclusion']['nearest'])


if __name__ == '__main__':
    main()
