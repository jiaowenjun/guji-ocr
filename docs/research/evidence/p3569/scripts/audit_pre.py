# -*- coding: utf-8 -*-
"""audit.json of this event — identity, encoding, font coverage, where the form stands — written before anything is touched
(spec §2.4 and the §3 checklist). Read-only on the production fonts and the drafts.

    var/venvs/scan-grid/bin/python audit_pre.py
Sources: the station's crawl database (opened immutable), the IDS index of ids-font-tools with its CHISE fallback, the raw
CHISE IDS files under var/unihan, the four project fonts, the page's draft and the two scans. The characters of this form,
its parts and its headword are all in the Basic Multilingual Plane and are built from code points in common.py and asserted;
the characters of the page's other headwords come from the sources' own bytes (the draft and the station's rows).
The helper functions (font_facts, hidden_forms, unmapped_sheet) are those of the 2026-12-08 U+E741 event."""
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALL_FONTS, BOTTOM, CHONG, EVID, FIG, FONTS, GUA, HEAD, HEADWORD_POSITION, OCC, PAGE_IMAGE, REPO, SHI, SITE_IMAGE, T, TOP, XIA, sha_file  # noqa: E402

DB = REPO / 'var/crawl/kangxi-crawl.sqlite3'
INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
IDS_FILES = sorted((REPO / 'var/unihan').glob('IDS-*.txt'))
KIN = [HEAD]                                    # the nearest encoded form is the headword itself (another top over the same 䖵)
NAMED = dict(top=TOP, bottom=BOTTOM, melon=GUA, worm=CHONG, pig=SHI, headword=HEAD)
assert [f'U+{ord(c):04X}' for c in NAMED.values()] == ['U+3F0C', 'U+45B5', 'U+74DC', 'U+8C1B', 'U+8C55', 'U+74E5']
assert not [c for c in Path(__file__).read_text(encoding='utf-8') if ord(c) > 0xFFFF]


def font_facts(name):
    path = FONTS / name
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        blob = subprocess.run(['git', 'show', f'HEAD:{path.relative_to(REPO).as_posix()}'], cwd=str(REPO), capture_output=True).stdout
        at_head = hashlib.sha256(blob).hexdigest() if blob else None          # what git holds; another session may be changing a file meanwhile
        return dict(path=str(path.relative_to(REPO)), sha256=sha_file(path), sha256_at_head=at_head, equals_head=at_head == sha_file(path), bytes=path.stat().st_size, cmap=len(cmap), glyph_order=len(f.getGlyphOrder()),
                    units_per_em=f['head'].unitsPerEm, has_vmtx='vmtx' in f, has_gsub='GSUB' in f,
                    cmap_subtables=[dict(platform=st.platformID, encoding=st.platEncID, format=st.format, entries=len(st.cmap)) for st in f['cmap'].tables],
                    maps=dict(target=T['cp'] in cmap, **{k: ord(c) in cmap for k, c in NAMED.items()}))


def polys_of(pen_value, steps=4):
    """the outlines of a recording pen's value as polygons (quadratic curves flattened)"""
    polys, cur = [], []
    for op, args in pen_value:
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
                for k in range(1, steps + 1):
                    t = k / steps
                    cur.append(((1 - t) ** 2 * c0[0] + 2 * (1 - t) * t * c[0] + t * t * end[0], (1 - t) ** 2 * c0[1] + 2 * (1 - t) * t * c[1] + t * t * end[1]))
                c0 = end
        elif op in ('closePath', 'endPath'):
            if len(cur) > 2: polys.append(cur)
            cur = []
    return polys


def hidden_forms(name):
    """what the code-point sweep cannot see: the GSUB table (features, lookups, whether any substitution touches the parts or
    the headword) and the glyphs no code point maps to, each measured against the print mask with the patcher's ruler"""
    import numpy as np
    from PIL import Image, ImageDraw
    sys.path.insert(0, str(REPO / 'tools/fonts'))
    from guji_pua_patch import chamfer, norm_ink
    named = {ord(c) for c in NAMED.values()}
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
                        touches += [(inv.get(k), inv.get(v)) for k, v in m.items() if inv.get(k) in named or inv.get(v) in named]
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
            polys = polys_of(pen.value)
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


def unmapped_sheet(name, scored, px=300):
    """the nearest unmapped glyphs beside the print, drawn as filled polygons (enough to tell a character from a symbol) —
    figures/p3569/unmapped-nearest-<font>.png"""
    from PIL import Image, ImageDraw, ImageFont
    with TTFont(str(FONTS / name), recalcTimestamp=False) as f:
        glyf = f['glyf']
        label = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 16)
        cells = []
        pc = Image.open(REPO / T['scan_original']).convert('L')
        k = px / max(pc.size)
        cells.append((pc.resize((round(pc.width * k), round(pc.height * k)), Image.LANCZOS), f'print @{T["page"]}'))
        for sc, g, w, h in scored[:4]:
            pen = RecordingPen()
            glyf[g].draw(pen, glyf)
            polys = polys_of(pen.value, 8)
            xs = [p[0] for poly in polys for p in poly]; ys = [p[1] for poly in polys for p in poly]
            k = px / max(max(xs) - min(xs), max(ys) - min(ys), 1)
            im = Image.new('L', (px + 40, px + 40), 255)
            d = ImageDraw.Draw(im)
            for poly in polys:
                if len(poly) > 2: d.polygon([((x - min(xs)) * k + 20, px + 20 - (y - min(ys)) * k) for x, y in poly], fill=0)
            cells.append((im, f'{g}  {sc:.3f}'))
        im = Image.new('L', ((px + 60) * len(cells) + 10, px + 80), 235)
        d = ImageDraw.Draw(im)
        for i, (pic, text) in enumerate(cells):
            im.paste(pic, (10 + i * (px + 60), 10))
            d.text((10 + i * (px + 60), px + 30), text, font=label, fill=0)
        out = FIG / f'unmapped-nearest-{name[5:-4]}.png'
        im.save(out)
        return f'figures/p3569/{out.name}'


def station_entry(db, char):
    """the station's entry of a character, by the headword as the station spells it"""
    row = db.execute('SELECT codepoint, record_json FROM entries WHERE sword=?', (char,)).fetchone()
    if row is None:
        return None
    rec = json.loads(row[1])
    return dict(sword=rec['sword'], unicode=rec['unicode'], codepoint_column=row[0], radical=rec.get('radical'), radical_strokes=rec.get('radical_strokes'), extra_strokes=rec.get('extra_strokes'),
                total_strokes=rec.get('total_strokes'), pua_other=rec.get('pua_other'), juan=rec.get('juan'), wuying_edition=rec.get('wuying_edition'),
                tongwen_edition=rec.get('tongwen_edition'), text_paragraphs=rec.get('text_paragraphs'), fetched_at=rec.get('fetched_at'))


def main():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    db = sqlite3.connect(f'file:{DB}?immutable=1', uri=True)
    page_chars = [dict(ord=r[0], k_code=r[1], codepoint=r[2], char=r[3], svg=r[4]) for r in db.execute('SELECT ord, k_code, codepoint, char, svg FROM page_chars WHERE page=? ORDER BY ord', (T['page'],))]
    station = station_entry(db, HEAD)
    text = ''.join(station['text_paragraphs'])
    assert station['unicode'] == T['headword_cp'] == f'U+{ord(HEAD):X}' and station['wuying_edition']['page'] == T['page'] and station['pua_other'] == []
    assert text.count(T['token']) == 1 and text.count('〈') == text.count('〉') == 1 and text.startswith(T['site_para']) and T['token'].replace(XIA, '') not in text
    top_entry, bottom_entry = station_entry(db, TOP), station_entry(db, BOTTOM)
    # the draft: where the token stands
    gj = (REPO / T['gj']).read_text(encoding='utf-8')
    lines = gj.split('\n')
    occurrences = []
    for occ in OCC:
        i, col = occ['line0'], occ['column0']
        assert not occ['spans_two_lines'] and lines[i][col:col + len(occ['text'])] == occ['text']
        occurrences.append(dict(n=occ['n'], line_1based=i + 1, column_1based=col + 1, text=occ['text'], spans_two_lines=False,
                                band_0_based_from_right=occ['band'], minor_column=occ['minor'], row_0_based=occ['row'], reading=occ['reading'],
                                lines=[dict(line_1based=k + 1, text=lines[k]) for k in range(i - 1, i + 2)]))
    assert gj.count(T['token']) == 1 and gj.count('〈') == gj.count('〉') == 1
    headwords = [dict(line_1based=k + 1, text=l) for k, l in enumerate(lines) if l.startswith('#')]
    stripped = [re.sub(r'^#(\([^)]*\))?', '', h['text']) for h in headwords]
    assert stripped == [c['char'] for c in page_chars], (stripped, [c['char'] for c in page_chars])
    nth = stripped.index(HEAD) + 1
    assert nth == station['wuying_edition']['nth_char']
    head_line = headwords[nth - 1]['line_1based']
    manifest = json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))
    entry = next(p for p in manifest['pages'] if p['page'] == T['page'])
    hist = REPO / T['history']
    draft = dict(file=T['gj'], sha256=sha_file(REPO / T['gj']), bytes=(REPO / T['gj']).stat().st_size, lines=len(lines), status=entry.get('status'),
                 head_line_1based=head_line, headword=lines[head_line - 1], headwords_of_the_page=headwords, entry_nth_on_the_page=nth, occurrences=occurrences,
                 glyph_note_lines=[dict(line_1based=k + 1, text=l) for k, l in enumerate(lines) if l.startswith('//')],
                 literal_parts_outside_the_form={f'U+{ord(c):04X}': gj.count(c) for c in (TOP, BOTTOM)},
                 tracked_in_git=bool(subprocess.run(['git', 'ls-files', '--error-unmatch', T['gj']], cwd=str(REPO), capture_output=True).returncode == 0),
                 history_file=T['history'], history_exists=hist.exists(),
                 history_records=sum(1 for l in hist.read_text(encoding='utf-8').splitlines() if l.strip()) if hist.exists() else 0,
                 last_history_hash_is_the_disk=hist.exists() and json.loads(hist.read_text(encoding='utf-8').splitlines()[-1]).get('hash') == sha_file(REPO / T['gj']))
    # encoding: the IDS index, its fallback and the raw CHISE files
    idx = json.loads(INDEX.read_text(encoding='utf-8'))
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    keys = sorted(k for k in idx['index'] if k == T['ids'])
    equal, containing, with_top, with_bottom, lines_of = {}, {}, {}, {}, {}
    for f in IDS_FILES:
        for line in f.read_text(encoding='utf-8').splitlines():
            parts = line.split('\t')
            if len(parts) < 3:
                continue
            rec_ = dict(code='U+' + parts[0][-5:], char=parts[1], ids=parts[2], file=f.name)
            if parts[2] == T['ids']:
                equal.setdefault(parts[0], rec_)
            elif T['ids'] in parts[2]:
                containing.setdefault(parts[0], rec_)
            elif TOP in parts[2]:
                with_top.setdefault(parts[0], rec_)
            elif BOTTOM in parts[2]:
                with_bottom.setdefault(parts[0], rec_)
            for k, c in (('top', TOP), ('bottom', BOTTOM), ('headword', HEAD), ('kin', KIN[0])):
                if parts[1] == c:
                    lines_of.setdefault(k, []).append(rec_)
    inv = {}
    for k, v in idx['index'].items():
        for e in v:
            inv.setdefault(e[0], []).append(k)
    hexcp = lambda c: f'{ord(c):04X}' if ord(c) <= 0xFFFF else f'{ord(c):05X}'      # noqa: E731
    structure = lambda c: dict(code=f'U+{ord(c):X}', index=sorted(inv.get(hexcp(c), [])), fallback=fb.get(hexcp(c)))   # noqa: E731
    fonts = {n: font_facts(n) for n in ALL_FONTS}
    audit_hidden = {n: hidden_forms(n) for n in ALL_FONTS}
    crop = json.loads((EVID / 'crops.json').read_text(encoding='utf-8'))
    grid = json.loads((EVID / 'grid-3569.json').read_text(encoding='utf-8'))
    occ = OCC[0]
    assert [round(v, 1) for v in grid['bands'][occ['band']]] == [245.0, 710.5, 427.0, 2934.3] and grid['large_rows'][occ['band']] == HEADWORD_POSITION['detector_rows'], grid['bands'][occ['band']]
    foreign = [n for n, f in fonts.items() if not f['equals_head']]
    both = [dict(ids=k, codes=[f'U+{int(e[0], 16):X}' for e in v]) for k, v in sorted(idx['index'].items()) if TOP in k and BOTTOM in k]
    audit = dict(
        event=T['name'], generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), head=head,
        target=dict(code=T['code'], ids=T['ids'], category='D (unencoded form → project PUA)', token_one_line=T['token_one_line'], parts=T['parts'], page=T['page'], key=T['key'],
                    slot_note='U+E742 is the assistant\'s pick: the next free slot after U+E741 of 2026-12-08 (page 3209); page order 3209, then 3569'),
        identity=dict(
            reading='The print shows two 瓜 side by side over two 虫 side by side: ⿱⿰瓜瓜⿰虫虫, which is ⿱㼌䖵 (CHISE reads 㼌 U+3F0C as ⿰瓜瓜 and 䖵 U+45B5 as ⿰虫虫). '
                    'The station describes the same form as 〈㼌下䖵〉 (its 「下」 says that 㼌 stands above 䖵; the print agrees). Read at ×7 and ×8 on the original scan '
                    '(figures/p3569/zone-occ1.png, cell-occ1.png, crop-and-mask.png and encoded-comparison.png).',
            headword=dict(char=HEAD, cp=T['headword_cp'], chise_ids=lines_of.get('headword', []), **structure(HEAD),
                          note='printed large at the top of band 7 under a circled 增 (small rows 2–3; the circle takes rows 0–1): 瓜 and 豕 side by side over 䖵 — the near kin, another character'),
            top_part=dict(char=TOP, station_entry=top_entry, chise_ids=lines_of.get('top', []), **structure(TOP)),
            bottom_part=dict(char=BOTTOM, station_entry=bottom_entry, chise_ids=lines_of.get('bottom', []), **structure(BOTTOM)),
            near_kin=[dict(**structure(c), chise_ids=lines_of.get('kin', []), station_entry=station_entry(db, c), note='the headword: ⿰瓜豕 over 䖵 — the top is 瓜豕, not 瓜瓜: another character') for c in KIN],
            context=T['site_para'], station_record=station, page_chars_of_page=page_chars,
            how_located='the cell was located from the entry\'s text read on the original scan (the left minor column of band 7, the leftmost band): 奇字韻韻會補作 [the form] 劉子政集作; not by matching images',
            user_request=f'「處理{T["page"]}頁草稿生僻字{T["token"]}：」with the draft text (2026-12-08)'),
        position=dict(page_image=str(PAGE_IMAGE), page_image_bytes=PAGE_IMAGE.stat().st_size, page_image_sha256=sha_file(PAGE_IMAGE), site_image=str(SITE_IMAGE), site_image_sha256=sha_file(SITE_IMAGE),
                      grid=dict(file='grid-3569.json (tools/dataset/scan_grid.scan_grid, source original, no disk cache)', bands_from_right_0_based=len(grid['bands']),
                                band_of_the_form=[round(v, 1) for v in grid['bands'][occ['band']]], large_rows_of_band_7=grid['large_rows'][occ['band']]),
                      headword=HEADWORD_POSITION,
                      occurrences=[dict(n=o['n'], band=o['band'], minor=o['minor'], row_0_based=o['row'], ink_box_on_original=c['ink_on_page'], position_note=c['position'],
                                         gaps_to_neighbours_px=c['gaps_to_neighbours_px'],
                                         extraction={k: c[k] for k in ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'scan_ink_under_128_inside_the_ink_box', 'lost_inside_px', 'otsu_of_window')},
                                         batch_rules_would_give=c['batch_rules_would_give'],
                                         scan_original=c['scan_original'], scan_mask=c['scan_mask']) for o, c in zip(OCC, crop['occurrences'])],
                      sources=crop['sources']),
        draft=draft,
        encoding=dict(ids_index=dict(path=str(INDEX.relative_to(REPO)), unihan_version=idx.get('unihan', {}).get('version'), entries_for_the_ids=keys, hit=bool(keys)),
                      raw_chise_equal_to_the_ids=list(equal.values()), raw_chise_containing_the_ids=list(containing.values()), raw_chise_files=[f.name for f in IDS_FILES],
                      index_ids_containing_the_top_part=[dict(ids=k, codes=[f'U+{int(e[0], 16):X}' for e in v]) for k, v in sorted(idx['index'].items()) if TOP in k],
                      index_ids_containing_both_parts=both,
                      fallback_has_the_ids=bool(any(v == T['ids'] for v in fb.values())),
                      verdict='not encoded: no character of IDS ⿱㼌䖵 in the IDS index or its fallback (no structure holds both parts); the raw CHISE files hold the Basic Multilingual Plane and Ext-B only '
                              '(the index covers the parts from cjkvi-ids); the nearest encoded form, the headword, has another top'),
        coverage_before=fonts,
        hidden_forms=audit_hidden,
        files_changed_by_another_session=dict(fonts=foreign, note='these working files differ from HEAD although this event has not written anything yet: another session, or this session\'s '
                                                                   'earlier event not yet committed, is at work on them (not this event\'s scope; this event writes plane0 only)'),
        unmapped_figures={n: unmapped_sheet(n, [(u['score'], u['glyph'], u['width'], u['height']) for u in h['unmapped_nearest_to_the_print']]) for n, h in audit_hidden.items() if h['unmapped']},
        scope=dict(write=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ('guji-plane0.ttf',)],
                   not_written=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ('guji-large.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')] + ['system fonts']))
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('draft', {k: draft[k] for k in ('status', 'lines', 'head_line_1based', 'tracked_in_git', 'history_records', 'last_history_hash_is_the_disk')}, [(o['n'], o['line_1based'], o['column_1based']) for o in occurrences])
    print('encoding', audit['encoding']['verdict'][:70], '| index hit', bool(keys), '| raw equal', len(equal), '| raw containing', len(containing))
    print('structures with the top part (index):', len(audit['encoding']['index_ids_containing_the_top_part']), '| with both parts:', len(both))
    for n, f in fonts.items():
        print(n, f['sha256'][:12], f['bytes'], 'cmap', f['cmap'], 'maps', f['maps'])
    for n, h in audit['hidden_forms'].items():
        print(n, 'gsub', (h['gsub'] or {}).get('features'), (h['gsub'] or {}).get('substitutions'), 'touches', len((h['gsub'] or {}).get('touches_the_parts_or_the_headword', [])), '| unmapped', h['unmapped'], 'nearest', [(u['glyph'], u['score']) for u in h['unmapped_nearest_to_the_print'][:2]])


if __name__ == '__main__':
    main()
