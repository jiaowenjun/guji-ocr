# -*- coding: utf-8 -*-
"""audit.json of this event — identity, encoding, font coverage, where the form stands — written before anything is
touched (spec §2.4 and the §3 checklist). Read-only on the production fonts and the drafts.

    var/venvs/scan-grid/bin/python audit_pre.py
Sources: the station's crawl database (opened immutable), the IDS index of ids-font-tools with its CHISE fallback, the raw
CHISE IDS files and the Unihan IRG sources under var/unihan, the four project fonts, the page's draft and the two scans.
Outcome of the event, for the record: the same-form search (sweep_review.py) found planef U+F7D39, so nothing was written
to a font, the registry or the drafts (spec §3.1); what the user decides is recorded afterwards."""
import glob
import hashlib
import json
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
UNIHAN = REPO / 'var/unihan/Unihan_IRGSources.txt'
PART_CP = dict(water=0x6C35, right=0x262B4, net=0x7F52, mouth=0x53E3, cover=0x201A2)
# the characters looked at beside the target: the same-form candidate of planef and the nearest kin of checkpoint B
KIN = {'U+F7D39': ('guji-planef.ttf', 'the same-form glyph of checkpoint B: ⿰氵' + '\U000262B4'), 'U+6E42': ('guji-plane0.ttf', '⿰氵咠'),
       'U+23F22': ('guji-plane2.ttf', '⿰氵 with a roof'), 'U+F79EA': ('guji-planef.ttf', '⿰氵 with ⺳ over slanting strokes')}
assert [f'U+{v:X}' for v in PART_CP.values()] == ['U+6C35', 'U+262B4', 'U+7F52', 'U+53E3', 'U+201A2']
# the net-like components of the structural search: 罒 罓 罔 ⺳ 㓁 网, as code points
NET_LIKE = ['\u7F52', '\u7F53', '\u7F54', '\u2E83', '\u34C1', '\u7F51']


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def font_facts(name):
    path = FONTS / name
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        return dict(path=str(path.relative_to(REPO)), sha256=sha_file(path), bytes=path.stat().st_size, cmap=len(cmap), glyph_order=len(f.getGlyphOrder()),
                    units_per_em=f['head'].unitsPerEm, has_vmtx='vmtx' in f, has_gsub='GSUB' in f,
                    cmap_subtables=[dict(platform=st.platformID, encoding=st.platEncID, format=st.format, entries=len(st.cmap)) for st in f['cmap'].tables],
                    maps=dict(slot_free=T['slot_cp'] not in cmap, vendor=T['vendor_cp'] in cmap, **{f'U+{k:X}': k in cmap for k in PART_CP.values()}, headword=ord(T['headword']) in cmap,
                              **{k: int(k[2:], 16) in cmap for k in KIN}))


def hidden_forms(name):
    """what the code-point sweep cannot see: the GSUB table (features, lookups, whether any substitution touches the water,
    the right part or the headword) and the glyphs no code point maps to, each measured against the print mask with the
    patcher's ruler"""
    import numpy as np
    from PIL import Image, ImageDraw
    from fontTools.pens.recordingPen import RecordingPen
    sys.path.insert(0, str(REPO / 'tools/fonts'))
    from guji_pua_patch import chamfer, norm_ink
    watch = (PART_CP['water'], PART_CP['right'], ord(T['headword']))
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
                        touches += [(inv.get(k), inv.get(v)) for k, v in m.items() if inv.get(k) in watch or inv.get(v) in watch]
            fmt = lambda a: f'U+{a:04X}' if a is not None and a <= 0xFFFF else (f'U+{a:X}' if a is not None else None)      # noqa: E731
            gsub = dict(features=feats, scripts=[s.ScriptTag for s in g.ScriptList.ScriptRecord], lookups=len(g.LookupList.Lookup), substitutions=pairs,
                        touches_the_parts_or_the_headword=[[fmt(a), fmt(b)] for a, b in touches])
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


def unihan(cp):
    key = f'U+{cp:X}\t'
    out = {}
    for line in UNIHAN.read_text(encoding='utf-8').splitlines():
        if line.startswith(key):
            k, _, v = line.split('\t')
            out.setdefault(k, []).append(v)
    return out


def main():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    db = sqlite3.connect(f'file:{DB}?immutable=1', uri=True)
    row = db.execute('SELECT codepoint, record_json FROM entries WHERE sword=?', (T['headword'],)).fetchone()
    rec = json.loads(row[1])
    station = dict(sword=rec['sword'], unicode=rec['unicode'], codepoint_column=row[0], radical=rec.get('radical'), total_strokes=rec.get('total_strokes'),
                   pua_other=rec.get('pua_other'), juan=rec.get('juan'), wuying_edition=rec.get('wuying_edition'), tongwen_edition=rec.get('tongwen_edition'),
                   text_paragraphs=rec.get('text_paragraphs'), fetched_at=rec.get('fetched_at'),
                   entries_of_the_right_part=db.execute('SELECT count(*) FROM entries WHERE sword=?', (chr(PART_CP['right']),)).fetchone()[0])
    assert station['unicode'] == T['headword_cp'] and T['token_one_line'] in station['text_paragraphs'][0] and station['text_paragraphs'] == [T['site_para'], ], station
    assert station['entries_of_the_right_part'] == 0
    page_chars = [dict(ord=r[0], k_code=r[1], codepoint=r[2], char=r[3], svg=r[4]) for r in db.execute('SELECT ord, k_code, codepoint, char, svg FROM page_chars WHERE page=? ORDER BY ord', (T['page'],))]
    assert [p['codepoint'] for p in page_chars].count(PART_CP['right']) == 0 and [p['codepoint'] for p in page_chars].count(ord(T['headword'])) == 1
    # the draft: where the token stands
    gj = (REPO / T['gj']).read_text(encoding='utf-8')
    lines = gj.split('\n')
    i = next(k for k, l in enumerate(lines) if T['token'] in l)
    assert lines[i].count(T['token']) == 1 and gj.count(T['token']) == 1 and gj.count('〈') == 1 and gj.count('〉') == 1
    hw = next(lines[k] for k in range(i, -1, -1) if lines[k].startswith('#'))
    assert hw == '#(' + T['headword_mark'] + ')' + T['headword'] and lines[i - 1].endswith('法') and lines[i].endswith('，')
    manifest = json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))
    entry = next(p for p in manifest['pages'] if p['page'] == T['page'])
    hist = REPO / T['history']
    draft = dict(file=T['gj'], sha256=sha_file(REPO / T['gj']), status=entry.get('status'), headword=hw, head_line0=lines.index(hw), head_line=lines.index(hw) + 1,
                 token_line0=i, token_line=i + 1, token_column0=lines[i].index('〈'), token=T['token'], spans_two_lines=False,
                 lines_around=lines[i - 1:i + 2], tracked_in_git=bool(subprocess.run(['git', 'ls-files', '--error-unmatch', T['gj']], cwd=str(REPO), capture_output=True).returncode == 0),
                 history_file=T['history'], history_exists=hist.exists(), history_records=sum(1 for l in hist.read_text(encoding='utf-8').splitlines() if l.strip()) if hist.exists() else 0)
    # encoding: the IDS index, its fallback, the raw CHISE files and Unihan
    idx = json.loads(INDEX.read_text(encoding='utf-8'))
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    right = chr(PART_CP['right'])
    keys = sorted(k for k in idx['index'] if k == T['ids'])
    equal, containing, right_line, right_inside, stacked = [], [], None, [], []
    for f in IDS_FILES:
        for line in f.read_text(encoding='utf-8').splitlines():
            parts = line.split('\t')
            if len(parts) < 3:
                continue
            code = int(parts[0][2:], 16)
            ids = parts[2].split('\t')[0]
            r = dict(code=f'U+{code:05X}', char=parts[1], ids=ids, ids_code_points=[f'U+{ord(c):04X}' for c in ids], file=f.name)
            if ids == T['ids']:
                equal.append(r)
            elif right in ids:
                containing.append(r)
            if code == PART_CP['right']:
                right_line = r
            if code == ord(T['headword']):
                head_line = r
            if ids.startswith('⿰氵⿱'):
                stacked.append(r)
    assert not equal and not containing and right_line is None and head_line['ids_code_points'] == [f'U+{ord(c):04X}' for c in T['headword_ids']]
    net_like = [r for r in stacked if any(c in r['ids'] for c in NET_LIKE)]
    (EVID / 'ids-water-left-stacked.json').write_text(json.dumps(dict(
        rule="every CHISE line whose IDS starts ⿰氵⿱ (water on the left, a stack on the right) or has water with a net-like component; none has a net over a cover with a bar over a mouth on the right",
        stacked=len(stacked), stacked_all=stacked, with_a_net_like_component=net_like), ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    screen = {n: json.loads((EVID / 'unihan-screen' / n).read_text(encoding='utf-8')) for n in ('ranking.json', 'residual-10-12.json', 'holes-10-12.json')}
    fonts = {n: font_facts(n) for n in ALL_FONTS}
    crop = json.loads((EVID / 'crops.json').read_text(encoding='utf-8'))
    grid = json.loads((EVID / 'grid-3065.json').read_text(encoding='utf-8'))        # the page's grid (scan_grid.scan_grid, source original), saved during the survey
    band = grid['bands'][5] if grid else None
    review = json.loads((EVID / 'sweep-review.json').read_text(encoding='utf-8'))
    audit = dict(
        event='p3065', generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), head=head,
        outcome='stopped at the same-form search: planef U+F7D39 has the form; nothing written to a font, the registry or the drafts; the user decides (spec §3.1)',
        target=dict(ids=T['ids'], same_form=T['vendor'] + ' in ' + T['vendor_font'], slot_not_opened=T['slot'], category='D (unencoded form → a project PUA slot, unless the vendor\'s code is adopted)',
                    token=T['token'], token_one_line=T['token_one_line'], parts=T['donors'], page=T['page'], key=T['key'],
                    slot_note=T['slot'] + ' would have been the assistant\'s pick: the next free slot after U+E740 of 2026-12-07 (page order: 3010, then 3065); it is still free'),
        identity=dict(
            reading='The print shows ⿰氵' + '\U000262B4' + ': water on the left; on the right a net on top, a 人-shaped cover with a horizontal bar from the ㇒ into the ㇏, and a mouth at the bottom. '
                    'The station writes the same form as 〈氵' + '\U000262B4' + '〉. The cell right below it is the headword ' + '\U00023E75' + ' itself (山 over 耴-like bottom): two different characters.',
            headword=dict(char=T['headword'], cp=T['headword_cp'], ids=T['headword_ids'], mark=T['headword_mark'], ids_code_points=[f'U+{ord(c):04X}' for c in T['headword_ids']],
                          note='the headword above the entry, with the circled 增; its CHISE IDS writes the bottom as 耳 U+8034'),
            right_part=dict(char=right, cp='U+262B4', unihan=unihan(PART_CP['right']), chise_line=None,
                            structure='by Unihan: radical 网 (+6 strokes), 11 strokes in all — 罒 (5) + ㇒㇏ (2) + 一 (1) + 口 (3); the plane2 font draws it so'),
            context=T['site_para'], station_record=station, page_chars_of_page=page_chars,
            first_evidence='the entry was located on the original scan by its text (the user\'s crop shows the first of two small cells); the form was read at ×8–×24 and set beside the '
                           'plane2 font\'s own glyph of U+262B4 and HanaMinB\'s (stroke for stroke the same), the cell below beside U+23E75',
            user_request='「處理3065頁草稿生僻字〈氵' + '\U000262B4' + '〉」with a crop of the print (2026-12-07)',
            print_note='the top horizontal of the net is not printed in this copy (four verticals with the wavy bottom line): three cells of equal width, so a net, not two mouths'),
        position=dict(page_image=str(PAGE_IMAGE), page_image_bytes=PAGE_IMAGE.stat().st_size, page_image_sha256=sha_file(PAGE_IMAGE), site_image=str(SITE_IMAGE), site_image_sha256=sha_file(SITE_IMAGE),
                      band_0_based_from_right=5, band_box_on_original=band, grid_record='grid-3065.json', minor='left (0-based col 0 of the band)',
                      note='the headword, with the circled 增, fills the rows at the top of the band; the form is the fifth small cell of the left minor column under it (切、\U00020024、音、䎎, then the form, then the headword again as a small cell, 水, 貌)',
                      cell_box_on_original=crop['cell_box'], ink_box_on_original=crop['ink_box_on_original'],
                      box_note=crop['box_note'], position_note=crop['position'],
                      extraction={k: crop[k] for k in ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'specks_removed_px', 'solid_line_px_removed', 'column_segments_removed_page_x', 'column_segments_px', 'extra_ink_px', 'other_ink_dropped_px', 'otsu_of_window')},
                      scan_original=crop['scan_original'], scan_mask=crop['scan_mask']),
        draft=draft,
        encoding=dict(ids_index=dict(path=str(INDEX.relative_to(REPO)), unihan_version=idx.get('unihan', {}).get('version'), entries_for_the_ids=keys, hit=bool(keys)),
                      fallback_has_the_ids=bool(any(v == T['ids'] for v in fb.values())),
                      raw_chise_equal_to_the_ids=equal, raw_chise_containing_the_right_part=containing,
                      raw_chise_right_part_line=right_line, raw_chise_headword_line=head_line, raw_chise_files=[f.name for f in IDS_FILES],
                      unihan_file=dict(path=str(UNIHAN.relative_to(REPO)), sha256=sha_file(UNIHAN)),
                      water_left_stacked=dict(file='ids-water-left-stacked.json', stacked=len(stacked), with_a_net_like_component=len(net_like)),
                      shape_screening=dict(script='unihan_screen.py', records='unihan-screen/', water_radical_characters=screen['ranking.json']['water_radical_characters'],
                                           nearest_of_all=[(r['code'], r['rs'], r['chamfer']) for r in screen['ranking.json']['top40'][:5]],
                                           residual_10_12=dict(drawn=screen['residual-10-12.json']['drawn'], nearest=[(r['code'], r['rs'], r['chamfer']) for r in screen['residual-10-12.json']['all'][:5]]),
                                           holes_kept=screen['holes-10-12.json']['kept'],
                                           verdict='no encoded water-radical character of this form: the nearest of all 3,927 is 2.14 away (HanaMin drawings against the carving; same forms measure 0.7–1.7); the top 40 of the ranking, the top 40 of residual 10–12 strokes and all 101 of the hole filter were looked at on sheets'),
                      verdict='not encoded: no character of IDS ⿰氵' + '\U000262B4' + ' in the CHISE snapshot, no IDS contains ' + '\U000262B4' + ' at all, and no encoded water-radical character has the form'),
        coverage_before=fonts,
        hidden_forms={n: hidden_forms(n) for n in ALL_FONTS},
        same_form_search=dict(review='sweep-review.json', plan='sweep-plan.json', same_form='same-form.json', found=review['conclusion']['same_form']['code'],
                              candidate=review['conclusion']['same_form']),
        scope=dict(write=[], not_written=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ALL_FONTS] + ['system fonts', 'apps/guji-preview-grid/src/pua-registry.json', 'apps/guji-preview-grid/src/index.css', T['gj']]))
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('draft', {k: draft[k] for k in ('status', 'token_line0', 'token_column0', 'tracked_in_git', 'history_records')})
    print('encoding', audit['encoding']['verdict'][-60:], '| index hit', bool(keys), '| raw equal', len(equal), '| containing', len(containing), '| stacked', len(stacked), 'net-like', len(net_like))
    for n, f in fonts.items():
        print(n, f['sha256'][:12], f['bytes'], 'cmap', f['cmap'], {k: v for k, v in f['maps'].items() if v})


if __name__ == '__main__':
    main()
