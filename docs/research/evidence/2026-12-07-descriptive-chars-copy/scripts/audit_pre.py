"""audit.json of this event — identity, encoding, font coverage and the donor of each copy, written before anything is
touched (spec §2.4 and the §3 checklist). Read-only on the production fonts.

    python3 audit_pre.py
Per target: where it is (page, cell, .gj line, headword, the site's record — carried over from the previous event's
audit.json, which also holds the IDS index answer), coverage of the four project fonts, and the same-form glyph it will be
copied from: font file hash, glyph name, hash of the compiled glyph (with its TrueType instructions) and of the bare
outline, contours, points, box, hmtx, the instruction bytes, and whether the hinting tables of the donor font and the
target font are identical (only then do the instructions mean the same thing in the target)."""
import copy
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.ttProgram import Program

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, DONOR, EVID, PREV, FONTS, REPO, SMALL, TARGET_FONT, USER_DECISION  # noqa: E402

FONTS_ALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')
HINTING = ('fpgm', 'prep', 'cvt ')


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def font_facts(name):
    path = FONTS / name
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        return dict(path=str(path.relative_to(REPO)), sha256=sha_file(path), bytes=path.stat().st_size, cmap=len(cmap), glyph_order=len(f.getGlyphOrder()),
                    units_per_em=f['head'].unitsPerEm, has_vmtx='vmtx' in f,
                    cmap_subtables=[dict(platform=st.platformID, encoding=st.platEncID, format=st.format, entries=len(st.cmap)) for st in f['cmap'].tables],
                    hinting_tables={t: (dict(bytes=len(f.getTableData(t)), sha256=hashlib.sha256(f.getTableData(t)).hexdigest()) if t in f else None) for t in HINTING}), cmap


def donor_facts(fontname, cp):
    with TTFont(str(FONTS / fontname), recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        name = cmap[cp]
        g = f['glyf'][name]
        assert not g.isComposite(), 'a composite glyph would bring its components along; not the case here'
        g.recalcBounds(f['glyf'])
        bare = copy.deepcopy(g)
        bare.program = Program()
        bare.program.fromBytecode([])
        return dict(font=fontname, font_sha256=sha_file(FONTS / fontname), cp=f'U+{cp:04X}', glyph_name=name, composite=False,
                    glyph_sha256=hashlib.sha256(g.compile(f['glyf'])).hexdigest(),
                    outline_sha256_without_instructions=hashlib.sha256(bare.compile(f['glyf'])).hexdigest(),
                    contours=int(g.numberOfContours), points=int(len(g.coordinates)), box=[int(g.xMin), int(g.yMin), int(g.xMax), int(g.yMax)],
                    hmtx=[int(v) for v in f['hmtx'][name]], instruction_bytes=list(g.program.getBytecode()))


def main():
    prev = json.loads((PREV / 'audit.json').read_text())
    fonts, cmaps = {}, {}
    for name in FONTS_ALL:
        facts, cmap = font_facts(name)
        fonts[name] = facts
        cmaps[name] = cmap
    hint_same = {t: fonts['guji-planef.ttf']['hinting_tables'][t] == fonts[TARGET_FONT]['hinting_tables'][t] for t in HINTING}
    assert all(hint_same.values()), hint_same
    recheck = json.loads((EVID / 'shape-sweep-recheck.json').read_text())
    sweep = json.loads((PREV / 'sweep-review.json').read_text())
    targets = {}
    for t in COPIES:
        d = DONOR[t['code']]
        cp = int(t['code'][2:], 16)
        assert cp not in cmaps[TARGET_FONT], (TARGET_FONT, t['code'], 'already mapped')
        entry = copy.deepcopy(prev['targets'][t['code']])
        entry.update(decision='用戶 2026-12-07：把現成的同形字字形複製到這個標準碼位（plane2）', donor=donor_facts(d['font'], d['cp']),
                     coverage_before={n: (cp in cmaps[n]) for n in FONTS_ALL}, found=d['found'], distance_at_the_sweep=d['distance'])
        finds = [c for c in sweep['same_form_finds'] if c['target_code'] == t['code']]
        entry['recheck_rank'] = {f['font']: {q: next((i + 1 for i, r in enumerate(rows) if r['cp'] == f"U+{d['cp']:X}"), None) for q, rows in f['top'].items() if q.startswith(t['name'])}
                                 for f in recheck['fonts'] if f['font'] == d['font']}
        entry['previous_find'] = [c for c in finds if c['cp'] == f"U+{d['cp']:X}"]
        entry['other_same_form_glyphs'] = [c for c in finds if c not in entry['previous_find']]
        targets[t['code']] = entry
    audit = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
                 head=subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=str(REPO)).stdout.strip(),
                 user_decision=USER_DECISION, fonts_before=fonts,
                 hinting_tables_planef_vs_plane2_identical=hint_same,
                 scope=dict(written=[TARGET_FONT], not_written=['guji-plane0.ttf', 'guji-planef.ttf', 'guji-large.ttf', '系统字体'], registry='不动（标准码位不入 PUA 注册表）'),
                 same_form_search=dict(previous_event=dict(A='docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-A.json',
                                                           B='docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-B.json',
                                                           review='docs/research/evidence/2026-12-04-descriptive-chars-font/sweep-review.json',
                                                           sheets='docs/research/figures/2026-12-04-descriptive-chars-font/big-*.png（500 px 逐笔）'),
                                       recheck=dict(file='shape-sweep-recheck.json', plan='sweep-plan-recheck.json', queries='每个字的原图裁片与粗组合', fonts=list(SMALL), top=10,
                                                    sheets='docs/research/figures/2026-12-07-descriptive-chars-copy/sweep-recheck-1.png、-2.png',
                                                    conclusion='与 12-04 的两个检查点一致：同形字只有 planef U+F0017（U+32746）、plane2 U+2F8A4 与 planef U+F1D45（U+317AB）、planef U+F708C（U+30007）；'
                                                               'plane0／plane2 里 12-05 新增的 31 个字之后没有新的同形字，各列表前 6 名逐个看过（读法是助手从复核图读的）')),
                 donor_choice=dict(rule='U+317AB 有两个同形字：取目标字体自己的那个（plane2 U+2F8A4，也是离原刻近的那个 1.15 对 1.25）——助手定的，用户只说了「复制现成字形」'),
                 targets=targets)
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n')
    print('audit.json:', {n: (fonts[n]['sha256'][:12], fonts[n]['cmap'], fonts[n]['glyph_order']) for n in FONTS_ALL}, '| hinting tables identical:', hint_same)
    for code, e in targets.items():
        d = e['donor']
        print(code, d['font'], d['cp'], d['contours'], 'contours', d['points'], 'points, instr', len(d['instruction_bytes']), 'bytes, hmtx', d['hmtx'], 'recheck rank', e['recheck_rank'], '| other same-form:', e['other_same_form_glyphs'])


if __name__ == '__main__':
    main()
