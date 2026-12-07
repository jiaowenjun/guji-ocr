# -*- coding: utf-8 -*-
"""The review of the same-form search: every candidate of the two checkpoints with its structure and the assistant's
verdict, read off the labelled sheets (figures/p3065/review-*.png: every candidate of a font and query in one picture, with
its IDS when it has one) and, for the nearest ones, off figures/p3065/kin-1.png, kin-2.png (560 px beside the carving).
The search itself was run before any layout work with tools/fonts/guji_font_sweep.py:

    A  (planef, top 5):  guji_font_sweep.py <scan crop> --donor 氵 --donor \U000262B4 --top 5 --font guji-planef.ttf
    B  (three small fonts, top 20):  guji_font_sweep.py <first rough composition of tools/fonts/ids_font_compose.py> --top 20
The tool's records are shape-sweep-A.json / shape-sweep-B.json (written to a scratch directory and copied here unchanged;
their query paths are that directory — the same bytes are kept under <event>/queries/); its own 380 px sheets are
figures/p3065/sweep-*.png.

Result: checkpoint B found a same-form glyph, planef U+F7D39 (rank 2, 1.97) — the replenishment stops here (spec §3.1):
the code point, the enlarged comparison (same_form.py → same-form.json, kin-*.png) and the distance go to the user, who
decides between the vendor's code and a project slot. Nothing was written to a font, the registry or the drafts.
Writes <event>/sweep-review.json and <event>/sweep-plan.json.

    var/venvs/scan-grid/bin/python sweep_review.py"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, T, sha_file  # noqa: E402

INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
SAME = 'U+F7D39'
# the assistant's reading of every candidate (sheets review-*.png; the nearest also at 560 px, kin-*.png)
READ = {
    # ---- A: planef, the print crop
    'U+F4DCB': 'a 卜-like stroke over a 冂-like frame with strokes inside; no water, no net — not the form',
    'U+F4E20': 'a 角-like left part and a 萑-like right part; no water — not the form',
    'U+F4964': 'a 魚-like left part and a coiled right part; no water — not the form',
    'U+F5627': 'a 臣-like left part and two upright frames with 丷 and 木 inside; no water — not the form',
    'U+F561A': 'as U+F5627: a 臣-like left part and upright frames with strokes inside — not the form',
    # ---- A: planef, the right part as the query
    'U+F992D': 'a net on top, a bar, 土 and 八 over a base line below; no cover, no mouth — not the right part',
    'U+F286E': 'a cover (⺇-like) on top, \U000201A2 with a bar and a mouth below: the lower two thirds as the target, the top is a cover, not a net — not the same',
    'U+F6FF8': 'a net on top, ⺌ and 巾 below; no cover, no mouth — not the right part',
    'U+F103F': 'a solid blob (a placeholder shape) — not the right part',
    'U+FD008': 'a 養-like glyph — not the right part',
    # ---- A: planef, the water as the query
    'U+FC749': 'a solid leaf', 'U+F18EE': 'a hook, 了-like', 'U+FC6BF': 'a stick-figure glyph', 'U+F551B': 'a totem-like glyph',
    'U+F5B63': 'a 人 over a 工-like shape: none of the five is a water — the vendor plane has no water glyph of its own near the top',
    # ---- B: plane0
    'U+6E42': '⿰氵咠: two mouths on top and an open 丂-like frame below — neither the net nor the mouth of the target; the nearest encoded kin (1.59)',
    'U+6498': '⿰扌荅', 'U+6FD0': '⿰氵維: a net-shaped top (the 糸 of 維), then 隹 — not the form', 'U+6FD6': '⿰氵維 as U+6FD0',
    'U+6F3B': '⿰氵 with a ⺈ top and slanting strokes below', 'U+6115': '⿰忄咢: 忄 on the left, 咢 on the right', 'U+6DBD': '⿰氵普',
    'U+6D56': '⿰氵孚', 'U+7001': '⿰氵魚', 'U+6FEF': '⿰氵帶', 'U+6E8D': '⿰氵眔: a net-shaped top, a water-like bottom — no cover, no mouth',
    'U+3D64': '⿰忄聚', 'U+6DBA': '⿰氵居', 'U+6E9A': '⿰氵 with 水 over 日', 'U+3CE2': '⿰氵乔', 'U+8921': '⿰衤荅',
    'U+6FE9': '⿰氵 with a 艹-like top and slanting strokes', 'U+6D84': '⿰氵肖', 'U+6F1D': '⿰氵習', 'U+6999': '⿰木荅',
    # ---- B: plane2
    'U+23F22': '⿰氵 with a 宀-like roof and ㇒ over 女/夂-like strokes: no net', 'U+23F5B': '⿰氵答', 'U+2DC6D': '⿰氵爭',
    'U+24046': 'a net on top of a 衣-like form, no water — the top alone agrees', 'U+22101': '⿱丷巾-like', 'U+23FD3': '⿰氵 with 一 over 巾',
    'U+27761': '⿰衤答', 'U+23EBD': '⿰氵 with a 宀-like roof and 夂/女-like strokes', 'U+26B85': 'two 屮 over 巾',
    'U+23D9F': '⿰氵凶', 'U+2E5AE': '⿰木翏', 'U+23D20': '⿰氵 with 乂 over 凵', 'U+23F41': '⿰氵凶', 'U+23EF5': '⿰氵凶',
    'U+24073': '⿰氵 with a ⻗-like top and 彐', 'U+2C1F3': '⿰氵 with a 尸/户-like frame and 斤', 'U+243E7': '⿱火答', 'U+24025': '⿰氵尊',
    'U+23DE2': '⿰氵区', 'U+2F910': 'a compatibility ideograph: a net over 暑-like parts — the net alone agrees',
    # ---- B: planef
    'U+F79EA': '⿰氵 with a ⺳-like top and slanting strokes (㐱-like) below: no \U000201A2 with a bar, no mouth — not the same',
    'U+F7D39': '⿰氵 with a net on top, \U000201A2 with a bar in the middle and a mouth at the bottom — every part and the structure agree with ⿰氵'
               + chr(0x262B4) + ': the same form',
    'U+F85CC': '⿰氵 with a ⺤-like top (hooked strokes), a bar and a mouth: the top is not a net — not the same',
    'U+F0101': '⿰亻咠: 亻 on the left; the right part as in 湂', 'U+F7549': '⿰扌 with 荅',
    'U+F7E84': '⿰氵 with a ⺤-like top, a bar and a mouth: the top is not a net — not the same',
    'U+F0B6B': '⿰氵 with ⺊/丬-like strokes, 彐 and a hook', 'U+F69D7': '⿰氵 with a ⺳-like top and 早 below', 'U+F0ABC': '⿰氵維',
    'U+F295C': '⿰氵 with a ⺤-like top, a bar and 朩-like strokes below', 'U+F8B91': '⿰忄咠', 'U+F052B': '⿰忄 with 荅/答',
    'U+F03F8': '⿰氵維', 'U+F919B': '⿰亻 with a ⺾/罒-like top and 丘 below', 'U+F7285': '⿰氵 with a ⺤-like top, a bar and 夂',
    'U+F0BBB': '⿰氵 with a ⺤-like top, a bar and 阝/乃-like strokes', 'U+F8D2B': '⿰氵 with a ⺳-like top and 心 below',
    'U+F5E15': '⿰氵 with a ⺤-like top and 㐅 below', 'U+F5B2E': 'an odd solid three-pronged glyph',
    'U+F6383': 'no water: a ⺤-like top over 大/犬-like strokes',
}
KIN = ['U+6E42', 'U+F79EA', 'U+F85CC', 'U+F0101', 'U+23F22']
# the two supplementary-plane characters quoted in the readings, written as code points as well
assert [f'U+{ord(c):04X}' for c in '\U000201A2\U000262B4'] == ['U+201A2', 'U+262B4']


def structure(cp):
    h = f'{cp:04X}' if cp <= 0xFFFF else f'{cp:05X}'
    idx = json.loads(INDEX.read_text(encoding='utf-8'))['index']
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    ids = sorted({k for k, v in idx.items() if any(e[0] == h for e in v)}) or ([fb[h]] if fb.get(h) else [])
    return [i for i in ids if i]


def verdict(cp):
    ids = structure(int(cp[2:], 16))
    if cp == SAME:
        return ids, READ[cp], True
    note = READ.get(cp)
    if note is None:
        raise SystemExit(f'{cp} has not been read: review it before writing this record')
    if T['ids'] in ids:
        raise SystemExit(f'{cp} has the IDS of the target: stop, a same-form glyph was found')
    return ids, (note if ids else note), False


def main():
    a = json.loads((EVID / 'shape-sweep-A.json').read_text(encoding='utf-8'))
    b = json.loads((EVID / 'shape-sweep-B.json').read_text(encoding='utf-8'))
    q = {x['name']: x for x in a['queries'] + b['queries']}
    assert q['scan-original']['sha256'] == sha_file(EVID / 'queries' / 'scan-original.png')
    assert q['rough-first']['sha256'] == sha_file(EVID / 'queries' / 'rough-first.png') == sha_file(EVID / 'rough-first' / 'rough.png')
    same = json.loads((EVID / 'same-form.json').read_text(encoding='utf-8'))
    out = dict(
        target=dict(ids=T['ids'], page=T['page'], same_form=T['vendor'], slot_not_opened=T['slot']), spec='docs/font-replenishment-spec.md §3.1',
        tool='tools/fonts/guji_font_sweep.py',
        order='A, then the first rough composition, then B — one after the other, before any component was looked at; nothing refined before B',
        checkpoints={}, figures=dict(tool_sheets='figures/p3065/sweep-*.png (the tool\'s 380 px sheets, copied from the scratch directory the tool wrote to)',
                                     labelled_sheets='figures/p3065/review-A-*.png, review-B-*.png (every candidate of a font and query in one picture with its IDS)',
                                     same_form='figures/p3065/kin-1.png, kin-2.png, planef-neighbourhood.png (same_form.py)'),
        scratch_paths='the tool recorded its queries and sheets under /tmp/dc-3065/formal/; the query images are the bytes now kept under <event>/queries/, the sheets under figures/p3065/')
    n = 0
    for tag, res in (('A', a), ('B', b)):
        cp = dict(fonts={f['font']: f['swept'] for f in res['fonts']}, queries=[x['name'] for x in res['queries']], seconds=res['seconds'],
                  generated_at=res['generated_at'], review_sheets=len(res['review_sheets']), candidates=[])
        for f in res['fonts']:
            for qname, rows in f['top'].items():
                for i, r in enumerate(rows):
                    ids, note, same_form = verdict(r['cp'])
                    cp['candidates'].append(dict(query=qname, font=f['font'], rank=i + 1, cp=r['cp'], score=r['score'], ids=ids, reading=note, same_form=same_form, nearest=r['cp'] in KIN))
                    n += 1
        cp['reviewed'] = n
        out['checkpoints'][tag] = cp
    assert len(out['checkpoints']['A']['candidates']) == 15 and len(out['checkpoints']['B']['candidates']) == 60
    hit = [c for c in out['checkpoints']['B']['candidates'] if c['same_form']]
    assert len(hit) == 1 and hit[0]['cp'] == SAME and hit[0]['rank'] == 2
    near = lambda c: [f"{x['cp']}（{x['score']:.2f}，{x['reading'][:60]}）" for x in c if x['nearest']]
    out['conclusion'] = dict(
        A='未发现同形字（planef 42,520 个码位；查询：原刻裁片、部件 氵（U+6C35）、部件 \U000262B4（U+262B4），各前 5 名，15 个逐个看过）。裁片的前 5 名是没有水的密体字（1.78–1.88）；'
          '部件 \U000262B4 的前 5 名里没有 \U000262B4 本身（最近的是 U+F992D 1.69，罒下一横、土八、底线）；部件 氵 的前 5 名没有一个是氵。',
        B='发现同形字：planef U+F7D39（粗组合查询，第 2 名，距离 1.97）——氵在左，罒在上，\U000201A2加一横居中，口在下，部件与结构同 ⿰氵\U000262B4 逐一对得上（same-form.json：右半对 plane2 的 \U000262B4 '
          '压到同宽，chamfer 0.80；左半对 plane0 独体 氵，0.95）。按规范 §3.1 到此停止，不写字体。其余 59 个逐个看过：plane0 29,045、plane2 61,128、planef 42,520 个码位，各前 20 名。'
          '距离分不出同形与近亲：plane0 第 1 名 湂 U+6E42（1.59）上下都不是，而同形的 U+F7D39 排在 planef 第 2。',
        same_form=dict(code=SAME, font='guji-planef.ttf', found_by='checkpoint B', rank=2, score=1.97, measurements=same['measurements'], readings=same['readings']['verdict']),
        nearest=dict(A=near(out['checkpoints']['A']['candidates']), B=near(out['checkpoints']['B']['candidates'])),
        reviewed_code_points=n,
        note='A ranking is not proof of absence. What the code-point sweep cannot see is in audit.json (hidden_forms). U+F7D39 has no IDS in the ids-font-tools index; '
             'the planef preview data of 2026-11-28 lists ⿰氵⿱罒合-like structures among its image-search candidates (hit: none) — a corroboration, not an identification.')
    (EVID / 'sweep-review.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (EVID / 'sweep-plan.json').write_text(json.dumps(dict(
        A=dict(command='var/venvs/scan-grid/bin/python tools/fonts/guji_font_sweep.py <scan crop> --donor 氵 --donor \U000262B4 --top 5 --font apps/guji-preview-grid/public/fonts/guji-planef.ttf --output shape-sweep-A.json --sheet sweep-A',
               query_images=dict(**{'scan-original': 'queries/scan-original.png (the print crop; prep_crop.py)'},
                                 donors={'U+6C35': 'queries/donor-U+6C35 (rendered by the tool from guji-plane0.ttf)', 'U+262B4': 'queries/donor-U+262B4 (rendered by the tool from guji-plane2.ttf)'})),
        B=dict(command='var/venvs/scan-grid/bin/python tools/fonts/guji_font_sweep.py <first rough composition> --top 20 --output shape-sweep-B.json --sheet sweep-B',
               query_images={'rough-first': 'queries/rough-first.png = rough-first/rough.png: the first composition of tools/fonts/ids_font_compose.py for ⿰氵\U000262B4 '
                                            '(both parts as standalone outlines, 氵 from plane0 and \U000262B4 from plane2, squeezed to fit; nothing adjusted by hand)'})),
        ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('reviewed', n, '| same form', SAME, '| nearest', out['conclusion']['nearest'])


if __name__ == '__main__':
    main()
