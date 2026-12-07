# -*- coding: utf-8 -*-
"""audit.json of this event — identity, encoding, font coverage, where the form stands — written before anything is
touched (spec §2.4 and the §3 checklist). Read-only on the production fonts and the drafts.

    var/venvs/scan-grid/bin/python audit_pre.py
Sources: the station's crawl database (opened immutable), the IDS index of ids-font-tools with its CHISE fallback, the raw
CHISE IDS files under var/unihan, the four project fonts, the page's draft and the two scans."""
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALL_FONTS, EVID, FONTS, PAGE_IMAGE, REPO, SITE_IMAGE, T  # noqa: E402

DB = REPO / 'var/crawl/kangxi-crawl.sqlite3'
INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
IDS_FILES = sorted((REPO / 'var/unihan').glob('IDS-*.txt'))
KIN = {'U+22F15': '⿰氐攵', 'U+2388E': '⿰氏欠', 'U+3CB3': '⿰氐失', 'U+4CAD': '⿰氏鳥', 'U+2654C': '⿰氏耳', 'U+3A7F': '⿰乞攴'}


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def font_facts(name):
    path = FONTS / name
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        return dict(path=str(path.relative_to(REPO)), sha256=sha_file(path), bytes=path.stat().st_size, cmap=len(cmap), glyph_order=len(f.getGlyphOrder()),
                    units_per_em=f['head'].unitsPerEm, has_vmtx='vmtx' in f, has_gsub='GSUB' in f,
                    cmap_subtables=[dict(platform=st.platformID, encoding=st.platEncID, format=st.format, entries=len(st.cmap)) for st in f['cmap'].tables],
                    maps=dict(target=T['cp'] in cmap, **{k: int(k[2:], 16) in cmap for k in KIN}))


def hidden_forms(name):
    """what the code-point sweep cannot see: the GSUB table (features, lookups, whether any substitution touches 氏, 攵, 攴 or
    the headword) and the glyphs no code point maps to, each measured against the print mask with the patcher's ruler"""
    import numpy as np
    from PIL import Image, ImageDraw
    from fontTools.pens.recordingPen import RecordingPen
    sys.path.insert(0, str(REPO / 'tools/fonts'))
    from guji_pua_patch import chamfer, norm_ink
    with TTFont(str(FONTS / name), recalcTimestamp=False) as f:
        cmap, order, glyf = f.getBestCmap(), f.getGlyphOrder(), f['glyf']
        inv = {v: k for k, v in cmap.items()}
        gsub = None
        if 'GSUB' in f:
            g = f['GSUB'].table
            feats = sorted({fr.FeatureTag for fr in g.FeatureList.FeatureRecord})
            pairs, touches = 0, []
            for lk in g.LookupList.Lookup:
                for st in lk.SubTable:
                    m = getattr(st, 'mapping', None)
                    if m is None and hasattr(st, 'alternates'):
                        m = {k: v[0] for k, v in st.alternates.items() if v}
                    if m is None and getattr(st, 'LookupType', None) == 1 and hasattr(st, 'Coverage') and hasattr(st, 'Substitute'):
                        m = dict(zip(st.Coverage.glyphs, st.Substitute))
                    if m:
                        pairs += len(m)
                        touches += [(inv.get(k), inv.get(v)) for k, v in m.items() if inv.get(k) in (0x6C0F, 0x6535, 0x6534, 0x23D8C) or inv.get(v) in (0x6C0F, 0x6535, 0x6534, 0x23D8C)]
            gsub = dict(features=feats, scripts=[s.ScriptTag for s in g.ScriptList.ScriptRecord], lookups=len(g.LookupList.Lookup), substitutions=pairs,
                        touches_the_parts_or_the_headword=[[f'U+{a:04X}' if a else None, f'U+{b:04X}' if b else None] for a, b in touches])
        used = set(cmap.values())
        unmapped = [n for n in order if n not in used and n not in ('.notdef', '.null', 'nonmarkingreturn')]
        mask = np.asarray(Image.open(REPO / T['scan_mask']).convert('L')) < 128
        target = norm_ink(mask)
        scored = []
        for n in unmapped:
            pen = RecordingPen()
            glyf[n].draw(pen, glyf)
            polys, cur = [], []
            for op, args in pen.value:
                if op == 'moveTo':
                    if len(cur) > 2: polys.append(cur)
                    cur = [args[0]]
                elif op == 'lineTo':
                    cur.append(args[0])
                elif op == 'qCurveTo':
                    seg = [a for a in args if a is not None]
                    if not cur: continue
                    c0 = cur[-1]
                    for i in range(len(seg) - 1):
                        c, nxt = seg[i], seg[i + 1]
                        end = nxt if i == len(seg) - 2 else ((c[0] + nxt[0]) / 2, (c[1] + nxt[1]) / 2)
                        for k in range(1, 5):
                            t = k / 4
                            cur.append(((1 - t) ** 2 * c0[0] + 2 * (1 - t) * t * c[0] + t * t * end[0], (1 - t) ** 2 * c0[1] + 2 * (1 - t) * t * c[1] + t * t * end[1]))
                        c0 = end
                elif op in ('closePath', 'endPath'):
                    if len(cur) > 2: polys.append(cur)
                    cur = []
            if not polys: continue
            xs = [p[0] for poly in polys for p in poly]; ys = [p[1] for poly in polys for p in poly]
            k = 220 / max(max(xs) - min(xs), max(ys) - min(ys), 1)
            im = Image.new('L', (440, 440), 255); d = ImageDraw.Draw(im)
            for poly in polys:
                if len(poly) > 2: d.polygon([((x - min(xs)) * k + 110, 330 - (y - min(ys)) * k) for x, y in poly], fill=0)
            scored.append((round(float(chamfer(norm_ink(np.asarray(im) < 128), target)), 3), n, int(max(xs) - min(xs)), int(max(ys) - min(ys))))
        scored.sort()
        return dict(gsub=gsub, glyphs=len(order), unmapped=len(unmapped), unmapped_nearest_to_the_print=[dict(glyph=n, score=sc, width=w, height=h) for sc, n, w, h in scored[:5]],
                    unmapped_wider_than_100_units=sum(1 for sc, n, w, h in scored if w > 100))


def main():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    db = sqlite3.connect(f'file:{DB}?immutable=1', uri=True)
    row = db.execute('SELECT codepoint, record_json FROM entries WHERE sword=?', (T['headword'],)).fetchone()
    rec = json.loads(row[1])
    station = dict(sword=rec['sword'], unicode=rec['unicode'], codepoint_column=row[0], radical=rec.get('radical'), total_strokes=rec.get('total_strokes'),
                   pua_other=rec.get('pua_other'), juan=rec.get('juan'), wuying_edition=rec.get('wuying_edition'), tongwen_edition=rec.get('tongwen_edition'),
                   text_paragraphs=rec.get('text_paragraphs'), fetched_at=rec.get('fetched_at'))
    assert station['unicode'] == T['headword_cp'] and T['token_one_line'] in station['text_paragraphs'][0] and station['text_paragraphs'] == [T['site_para']], station
    page_chars = [dict(ord=r[0], k_code=r[1], codepoint=r[2], char=r[3], svg=r[4]) for r in db.execute('SELECT ord, k_code, codepoint, char, svg FROM page_chars WHERE page=? ORDER BY ord', (T['page'],))]
    # the draft: where the token stands
    gj = (REPO / T['gj']).read_text(encoding='utf-8')
    lines = gj.split('\n')
    i = next(k for k, l in enumerate(lines) if l.endswith('〈氏'))
    assert lines[i + 1].startswith('攵〉')
    hw = lines[i - 1]
    assert hw == '#' + T['headword'] and T['token'] in gj and gj.count('〈') == 1 and gj.count('〉') == 1
    manifest = json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))
    entry = next(p for p in manifest['pages'] if p['page'] == T['page'])
    draft = dict(file=T['gj'], sha256=sha_file(REPO / T['gj']), status=entry.get('status'), head_line=i - 1, headword=hw,
                 token_line0=i, token_end_line0=i + 1, token_column0=lines[i].index('〈'), token=T['token'], spans_two_lines=True,
                 lines_around=lines[i - 1:i + 2], tracked_in_git=bool(subprocess.run(['git', 'ls-files', '--error-unmatch', T['gj']], cwd=str(REPO), capture_output=True).returncode == 0),
                 history_file=T['history'], history_exists=(REPO / T['history']).exists(),
                 history_records=sum(1 for l in (REPO / T['history']).read_text(encoding='utf-8').splitlines() if l.strip()) if (REPO / T['history']).exists() else 0)
    # encoding: the IDS index, its fallback and the raw CHISE files
    idx = json.loads(INDEX.read_text(encoding='utf-8'))
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    keys = sorted(k for k in idx['index'] if k == T['ids'] or k.replace('攴', '攵') == T['ids'])
    equal, containing = {}, {}
    for f in IDS_FILES:
        for line in f.read_text(encoding='utf-8').splitlines():
            parts = line.split('\t')
            if len(parts) < 3:
                continue
            rec_ = dict(code='U+' + parts[0][-5:], char=parts[1], ids=parts[2], file=f.name)
            if parts[2].split('\t')[0] in (T['ids'], T['ids'][:-1] + '攴'):
                equal.setdefault(parts[0], rec_)
            elif T['ids'] in parts[2]:
                containing.setdefault(parts[0], rec_)
    inv = {}
    for k, v in idx['index'].items():
        for e in v:
            inv.setdefault(e[0], []).append(k)
    kin = {}
    for code, ids in KIN.items():
        h = code[2:]
        kin[code] = dict(ids=ids, index=inv.get(h, []), fallback=fb.get(h))
    fonts = {n: font_facts(n) for n in ALL_FONTS}
    crop = json.loads((EVID / 'crops.json').read_text(encoding='utf-8'))
    audit = dict(
        event='ue740', generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), head=head,
        target=dict(code=T['code'], ids=T['ids'], ids_as_searched=['⿰氏攵', '⿰氏攴'], category='D (unencoded form → project PUA)', token=T['token'], token_one_line=T['token_one_line'],
                    parts=T['donors'], page=T['page'], key=T['key'], slot_note='U+E740 is the assistant\'s pick: the next free slot after the 26 of 2026-12-05 (U+E720–E739)'),
        identity=dict(
            reading='The print shows ⿰氏攵: the left part is 氏 (the rising foot of its 竖提, no bottom horizontal — that would be 氐), the right part 攵. The station writes the same form as 〈氏攵〉.',
            headword=dict(char=T['headword'], cp=T['headword_cp'], ids=T['headword_ids'], note='the headword above the form: 汶 written with 氏攵 for 文; the same 氏 sits in it, at headword size'),
            context=T['site_para'], station_record=station, page_chars_of_page=page_chars,
            first_evidence='the user\'s screenshot matched the station scan at scale 0.31 (page pixels 814,447 53×65); the character was then read on the original scan at ×6–×14',
            user_request='「处理3010页草稿生僻字〈氏攵〉」with a crop of the print (2026-12-07)'),
        position=dict(page_image=str(PAGE_IMAGE), page_image_bytes=PAGE_IMAGE.stat().st_size, page_image_sha256=sha_file(PAGE_IMAGE), site_image=str(SITE_IMAGE), site_image_sha256=sha_file(SITE_IMAGE),
                      site_image_match=dict(scale=0.31, box=[814, 447, 53, 65], score=0.970),
                      band_0_based_from_right=1, minor='left (0-based col 0 of the band)', row_0_based=5, note='the headword fills rows 3–4 of the band (the grid\'s large_rows); the form is the first small cell under its left half',
                      cell_box_on_original=crop['cell_box'], ink_box_on_original=crop['ink_box_on_original'],
                      box_note=crop['box_note'], position_note=crop['position'],
                      extraction={k: crop[k] for k in ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'solid_line_px_removed', 'column_segments_removed_page_x', 'column_segments_px', 'extra_ink_px', 'other_ink_dropped_px', 'otsu_of_window')},
                      scan_original=crop['scan_original'], scan_mask=crop['scan_mask']),
        draft=draft,
        encoding=dict(ids_index=dict(path=str(INDEX.relative_to(REPO)), unihan_version=idx.get('unihan', {}).get('version'), entries_for_the_ids=keys, hit=bool(keys)),
                      raw_chise_equal_to_the_ids=list(equal.values()), raw_chise_containing_the_ids=list(containing.values()), raw_chise_files=[f.name for f in IDS_FILES],
                      fallback_has_the_ids=bool(any(v == T['ids'] for v in fb.values())), kin=kin,
                      verdict='not encoded: no character of IDS ⿰氏攵 (nor ⿰氏攴) in the CHISE snapshot; the nearest encoded forms differ in a part'),
        coverage_before=fonts,
        hidden_forms={n: hidden_forms(n) for n in ALL_FONTS},
        scope=dict(write=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ('guji-plane0.ttf',)],
                   not_written=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ('guji-large.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')] + ['system fonts']))
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('draft', {k: draft[k] for k in ('status', 'token_line0', 'token_column0', 'tracked_in_git', 'history_records')})
    print('encoding', audit['encoding']['verdict'], '| index hit', bool(keys), '| raw equal', [r['code'] for r in equal.values()], '| raw containing', [r['code'] + ' ' + r['ids'] for r in containing.values()])
    for n, f in fonts.items():
        print(n, f['sha256'][:12], f['bytes'], 'cmap', f['cmap'], 'maps target', f['maps']['target'], 'kin', {k: v for k, v in f['maps'].items() if k != 'target'})


if __name__ == '__main__':
    main()
