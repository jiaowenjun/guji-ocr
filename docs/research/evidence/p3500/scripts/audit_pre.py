# -*- coding: utf-8 -*-
"""audit.json of this event — the facts the replacement rests on, written before anything is touched: the station's record of
the entry and of the page, where the form stands on the scan and in the draft, what Unicode and the IDS sources say of the
form, which fonts map the code point and whether the production glyph is the vendor's, and that this event writes no font.
Read-only on the production fonts, the registry and the drafts (spec §2.4 and the §3 checklist; the same-form search of
§3.1 is a step before a write and is not run here — nothing is written). It describes the draft as it was before the
replacement: run again after the replacement, it takes that text from the edit history (the state before this event's
script record) and checks it against the plan's hash.

    var/venvs/scan-grid/bin/python audit_pre.py
Sources: the station's crawl database (opened immutable), the IDS index of ids-font-tools with its CHISE fallback, the raw
CHISE IDS files and the Unihan files under var/unihan, the four project fonts, the reference fonts of this machine, the
page's draft and history, and the records the earlier scripts of this event wrote (grid-3500.json,
crops.json, identity.json). Every character outside the Basic Multilingual Plane comes from common.py (escapes) or from
the sources' own bytes."""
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
from common import ALL_FONTS, CH, CHENG, EVID, EVENT_NAME, FONTS, HEAD, LEFT, OCC, PAGE_IMAGE, REPO, REGISTRY, RIGHT, SITE_IMAGE, T, TARGET_FONT, sha_file  # noqa: E402

DB = REPO / 'var/crawl/kangxi-crawl.sqlite3'
INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
IDS_FILES = sorted((REPO / 'var/unihan').glob('IDS-*.txt'))
UNIHAN = {k: REPO / 'var/unihan' / f'Unihan_{k}.txt' for k in ('IRGSources', 'Readings', 'DictionaryLikeData', 'Variants', 'OtherMappings')}
REFERENCE = {'HanaMinB': Path.home() / 'Library/Fonts/HanaMinB.ttf', 'vendor-plane2': Path.home() / 'Library/Fonts/中华书局宋体02平面_20221110.TTF',
             'vendor-plane0': Path.home() / 'Library/Fonts/中华书局宋体00平面_20211201.TTF', 'vendor-plane15': Path.home() / 'Library/Fonts/中华书局宋体15平面_20230105.TTF'}
NAMED = dict(headword=HEAD, vulgar_of=CHENG, left=LEFT, right=RIGHT, target=CH)
assert [f'U+{ord(c):04X}' if ord(c) <= 0xFFFF else f'U+{ord(c):05X}' for c in NAMED.values()] == ['U+73FD', 'U+73F5', 'U+738B', 'U+4EFB', 'U+2DE46']
INDEX_CSS = REPO / 'apps/guji-preview-grid/src/index.css'


def hexcp(c):
    return f'{ord(c):04X}' if ord(c) <= 0xFFFF else f'{ord(c):05X}'


def station_entry(db, char):
    row = db.execute('SELECT codepoint, record_json FROM entries WHERE sword=?', (char,)).fetchone()
    if row is None:
        return None
    rec = json.loads(row[1])
    return dict(sword=rec['sword'], unicode=rec['unicode'], codepoint_column=row[0], radical=rec.get('radical'), radical_strokes=rec.get('radical_strokes'),
                total_strokes=rec.get('total_strokes'), pua_other=rec.get('pua_other'), juan=rec.get('juan'), wuying_edition=rec.get('wuying_edition'),
                tongwen_edition=rec.get('tongwen_edition'), text_paragraphs=rec.get('text_paragraphs'), fetched_at=rec.get('fetched_at'))


def font_facts(key, path):
    """what a font maps of the characters this event names; for the project fonts also what git holds of the file"""
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        out = dict(path=str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path), sha256=sha_file(path), bytes=path.stat().st_size, mapped_code_points=len(cmap),
                   units_per_em=f['head'].unitsPerEm, maps={k: (ord(c) in cmap) for k, c in NAMED.items()}, glyph_of_the_target=cmap.get(ord(CH)))
        if ord(CH) in cmap:
            glyf = f['glyf']
            gl = glyf[cmap[ord(CH)]]
            coords, ends, flags = gl.getCoordinates(glyf)
            out['target_glyph'] = dict(glyph=cmap[ord(CH)], contours=gl.numberOfContours, points=len(coords), box=[gl.xMin, gl.yMin, gl.xMax, gl.yMax], advance=f['hmtx'][cmap[ord(CH)]][0],
                                       has_instructions=bool(gl.program.bytecode), compiled_sha256=hashlib.sha256(gl.compile(glyf)).hexdigest())
    if path.is_relative_to(REPO):
        blob = subprocess.run(['git', 'show', f'HEAD:{path.relative_to(REPO).as_posix()}'], cwd=str(REPO), capture_output=True).stdout
        at_head = hashlib.sha256(blob).hexdigest() if blob else None
        out.update(sha256_at_head=at_head, equals_head=at_head == out['sha256'])
    return out


def unihan():
    out = {}
    for key, path in UNIHAN.items():
        if not path.exists():
            continue
        with path.open(encoding='utf-8') as f:
            for line in f:
                if line.startswith('U+2DE46\t'):
                    field, value = line.rstrip('\n').split('\t')[1:3]
                    out[field] = value
    return out


def main():
    head = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    db = sqlite3.connect(f'file:{DB}?immutable=1', uri=True)
    station = station_entry(db, HEAD)
    text = ''.join(station['text_paragraphs'])
    assert station['unicode'] == T['headword_cp'] and station['wuying_edition']['page'] == T['page']
    assert text.count(T['token_one_line']) == 1 and text.count('〈') == text.count('〉') == 1 and T['site_para'] in text
    cheng_entry = station_entry(db, CHENG)
    assert cheng_entry['unicode'] == f'U+{ord(CHENG):X}'
    own = db.execute('SELECT codepoint, record_json FROM entries WHERE codepoint=?', (ord(CH),)).fetchone()
    page_chars = [dict(ord=r[0], k_code=r[1], codepoint=r[2], char=r[3], svg=r[4]) for r in db.execute('SELECT ord, k_code, codepoint, char, svg FROM page_chars WHERE page=? ORDER BY ord', (T['page'],))]
    assert [c['char'] for c in page_chars].count(HEAD) == 1 and page_chars.index(next(c for c in page_chars if c['char'] == HEAD)) + 1 == station['wuying_edition']['nth_char']
    db.close()
    # the draft before the replacement: where the token stands. Run before the replacement it is the file on disk; run after it,
    # it is the state the edit history replays to just before this event's script record (checked against the plan's hash)
    sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
    import edit_history as EH
    hist = REPO / T['history']
    hist_lines = [l for l in hist.read_text(encoding='utf-8').splitlines() if l.strip()] if hist.exists() else []
    states = EH.replay(hist) if hist.exists() else []
    disk = (REPO / T['gj']).read_bytes()
    mine = [k for k, st in enumerate(states) if st['record'].get('event') == EVENT_NAME]
    if T['token'] in disk.decode('utf-8'):
        assert not mine, 'the history already holds a script record of this event although the file still has the token'
        gj, gj_bytes, source = disk.decode('utf-8'), disk, dict(source='the file on disk', script_records_in_the_history=0)
        records_then, last_then = len(hist_lines), (json.loads(hist_lines[-1]).get('hash') if hist_lines else None)
    else:
        assert len(mine) == 1 and CH in disk.decode('utf-8'), 'neither the token nor the code point is in the file, or the history has no single script record of this event'
        gj, gj_bytes = states[mine[0] - 1]['text'], states[mine[0] - 1]['text'].encode('utf-8')
        plan = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
        assert hashlib.sha256(gj_bytes).hexdigest() == plan['before_sha256'] == states[mine[0] - 1]['record']['hash'], 'the text before the script record is not the text the plan started from'
        source = dict(source='the edit history: the state before this event\'s script record (the file on disk holds the replaced text)',
                      file_now=dict(sha256=hashlib.sha256(disk).hexdigest(), equals_plan=hashlib.sha256(disk).hexdigest() == plan['after_sha256']))
        records_then, last_then = mine[0], states[mine[0] - 1]['record']['hash']
    lines = gj.split('\n')
    occurrences = []
    for occ in OCC:
        i, col = occ['line0'], occ['column0']
        assert not occ['spans_two_lines'] and lines[i][col:col + len(occ['text'])] == occ['text']
        occurrences.append(dict(n=occ['n'], line_1based=i + 1, column_1based=col + 1, text=occ['text'], spans_two_lines=False, band_0_based_from_right=occ['band'], minor_column=occ['minor'],
                                row_0_based=occ['row'], reading=occ['reading'], line=dict(line_1based=i + 1, text=lines[i])))
    assert gj.count(T['token_one_line']) == 1 and gj.count('〈') == gj.count('〉') == 1 and CH not in gj
    head_line = lines.index('#' + HEAD)
    headwords = [dict(line_1based=k + 1, text=l) for k, l in enumerate(lines) if l.startswith('#')]
    assert [h['text'][1:] for h in headwords] == [c['char'] for c in page_chars], ([h['text'] for h in headwords], [c['char'] for c in page_chars])
    # the entry's last words as the station has them are the draft's last two lines of the entry joined (the draft wraps after 或作)
    assert T['site_para'] in ''.join(lines[occurrences[0]['line_1based'] - 2:occurrences[0]['line_1based']])
    manifest = json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))
    entry = next(p for p in manifest['pages'] if p['page'] == T['page'])
    draft = dict(file=T['gj'], sha256=hashlib.sha256(gj_bytes).hexdigest(), bytes=len(gj_bytes), lines=len(lines), status=entry.get('status'), text_source=source,
                 head_line_1based=head_line + 1, headword=lines[head_line], headwords_of_the_page=headwords, entry_nth_on_the_page=station['wuying_edition']['nth_char'], occurrences=occurrences,
                 tracked_in_git=bool(subprocess.run(['git', 'ls-files', '--error-unmatch', T['gj']], cwd=str(REPO), capture_output=True).returncode == 0),
                 history_file=T['history'], history_exists=hist.exists(), history_records=records_then,
                 history_events=[st['record'].get('event') or st['record']['k'] for st in states[:records_then]],
                 last_history_hash_is_the_text=last_then == hashlib.sha256(gj_bytes).hexdigest())
    assert draft['last_history_hash_is_the_text']
    # encoding: the IDS index, its fallback, the raw CHISE files, Unihan
    idx = json.loads(INDEX.read_text(encoding='utf-8'))
    fb = json.loads(FALLBACK.read_text(encoding='utf-8'))
    inv = {}
    for k, v in idx['index'].items():
        for e in v:
            inv.setdefault(e[0], []).append(k)
    jade_ids = fb.get(hexcp(CH))                      # the same structure as the fallback table writes it (with the jade form of the radical): taken from the table, not typed
    assert jade_ids and jade_ids in idx['index'] and list(jade_ids)[0] == T['ids'][0] and list(jade_ids)[2:] == list(T['ids'])[2:], jade_ids
    hits = {k: [dict(code='U+' + e[0], n=e[1], char=chr(int(e[0], 16))) for e in idx['index'][k]] for k in (T['ids'], jade_ids) if k in idx['index']}
    other_codes = sorted({e[0] for k in (T['ids'], jade_ids) for e in idx['index'].get(k, [])})
    raw_equal, raw_of_target, raw_named = [], [], {}
    for f in IDS_FILES:
        for line in f.read_text(encoding='utf-8').splitlines():
            parts = line.split('\t')
            if len(parts) < 3:
                continue
            rec_ = dict(code='U+' + parts[0][2:], char=parts[1], ids=parts[2], file=f.name)
            if parts[2] in (T['ids'], jade_ids):
                raw_equal.append(rec_)
            if parts[0][2:].upper() == f'{ord(CH):X}':
                raw_of_target.append(rec_)
            for key, c in NAMED.items():
                if parts[1] == c:
                    raw_named.setdefault(key, []).append(rec_)
    raw_planes = dict(basic='U+4E00–9FFF etc.', ext_b='U+20000–2A6DF', note='the snapshot holds the Basic block and Ext-B (CD) files only; Ext-F, where the code point lies, is not among them')
    uni = unihan()
    in_range = any(int(a, 16) <= ord(CH) <= int(b, 16) for a, b in idx['unihan']['ranges'])
    fonts = {n: font_facts(n, FONTS / n) for n in ALL_FONTS}
    refs = {k: font_facts(k, p) for k, p in REFERENCE.items() if p.is_file()}
    production, vendor = fonts[TARGET_FONT], refs.get('vendor-plane2')
    assert production['maps']['target'] and production['target_glyph']['compiled_sha256'] == (vendor or {}).get('target_glyph', {}).get('compiled_sha256')
    reg = json.loads(REGISTRY.read_text(encoding='utf-8'))
    reg_text = REGISTRY.read_text(encoding='utf-8')
    assert '2DE46' not in reg_text.upper() and not any(g.get('cp', '').upper() == '2DE46' for g in reg['glyphs'])
    css = INDEX_CSS.read_text(encoding='utf-8')
    face = re.search(r'@font-face\s*\{[^}]*guji-plane2\.ttf[^}]*\}', css, re.S)
    assert face, 'the @font-face of guji-plane2.ttf is not in index.css'
    face_range = re.search(r'unicode-range\s*:\s*([^;]+);', face.group(0))
    crop = json.loads((EVID / 'crops.json').read_text(encoding='utf-8'))['occurrences'][0]
    grid = json.loads((EVID / 'grid-3500.json').read_text(encoding='utf-8'))
    identity = json.loads((EVID / 'identity.json').read_text(encoding='utf-8'))
    occ = OCC[0]
    assert grid['large_rows'][occ['band']] == [10, 11, 17, 18] and grid['bands'][occ['band']][0] <= crop['ink_on_page'][0] and crop['ink_on_page'][2] <= (grid['bands'][occ['band']][0] + grid['bands'][occ['band']][2]) / 2
    foreign = [n for n, f in fonts.items() if not f['equals_head']]
    audit = dict(
        event=T['name'], generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), head=head,
        target=dict(code=T['code'], ids=T['ids'], category='B (encoded, and the small font guji-plane2 already maps the code point: the draft\'s descriptive form is replaced by the code point; no font is written)',
                    token=T['token'], parts=T['donors'], page=T['page'], key=T['key']),
        identity=dict(
            reading='The print has the jade form of 王 on the left and 任 on the right (a left-falling stroke turned into a horizontal, beside 壬); no enclosure anywhere. The glyph of U+2DE46 in guji-plane2 '
                    '(the vendor\'s plane-2 glyph, the same bytes) and in HanaMinB has the same parts in the same places. The near kin 珵, the character whose vulgar '
                    'form the entry calls the target, has 口 at the top right instead of that stroke: another character. Figures: identity-sheet.png, identity-zoom.png, '
                    'halves-print-and-plane2.png; the distances are in identity.json and do not settle the question by themselves.',
            headword=dict(char=HEAD, cp=T['headword_cp'], chise_ids=raw_named.get('headword', []), index_ids=sorted(inv.get(hexcp(HEAD), [])), fallback=fb.get(hexcp(HEAD)),
                          note='printed large in band 1 (the grid\'s large rows 5–6); the entry whose last line holds the form'),
            vulgar_form_of=dict(char=CHENG, cp=f'U+{ord(CHENG):X}', station_entry=cheng_entry, chise_ids=raw_named.get('vulgar_of', []), index_ids=sorted(inv.get(hexcp(CHENG), [])),
                                note='the entry\'s last words: 《集韻》 or the character is written 珵; 毛氏 says the vulgar writing is the target, and wrong'),
            near_kin=[dict(char=CHENG, code=f'U+{ord(CHENG):X}', what=f'{sorted(inv[hexcp(CHENG)])[0]} (the index): 口 over 王-like strokes on the right instead of the stroke pair beside 壬 (identity-zoom.png): another character')],
            context=T['site_para'], station_record=station, station_record_of_the_code_point=(json.loads(own[1]) if own else None), page_chars_of_page=page_chars,
            how_located='the cell was located from the entry\'s text read on the original scan: the left minor column of band 4 reads 作珵毛氏曰俗作[the form]誤 after the right '
                        'minor column 大圭長尺二寸【集韻】或 (zone-occ1.png), which is the draft\'s lines 28–29; the user\'s crop shows the same cell',
            user_request=f'「處理3500頁草稿生僻字{T["token"]}：」with the draft text and a crop of the print (2026-12-08)',
            distances=identity['distances'], glyphs=identity['glyphs']),
        position=dict(page_image=str(PAGE_IMAGE), page_image_bytes=PAGE_IMAGE.stat().st_size, page_image_sha256=sha_file(PAGE_IMAGE), site_image=str(SITE_IMAGE), site_image_sha256=sha_file(SITE_IMAGE) if SITE_IMAGE.exists() else None,
                      resolved_by='tools/dataset/scan_source.resolve_source(3500, source="original"): the left half of the spread 07_0022 of 午集',
                      grid=dict(file='grid-3500.json (tools/dataset/scan_grid.scan_grid, source original, no disk cache)', bands_from_right_0_based=len(grid['bands']), band_of_the_form=[round(v, 1) for v in grid['bands'][occ['band']]],
                                large_rows_of_band_1=grid['large_rows'][1], large_rows_of_band_4=grid['large_rows'][4]),
                      occurrence=dict(n=1, band=occ['band'], minor=occ['minor'], row_0_based=occ['row'], ink_box_on_original=crop['ink_on_page'], gaps_to_neighbours_px=crop['gaps_to_neighbours_px'],
                                      column_runs=crop['column_runs'][:9], column_pitch_px=crop['column_pitch_px'], position=crop['position'],
                                      extraction={k: crop[k] for k in ('window_box', 'ink_crop', 'crop_size', 'kept_px', 'components', 'scan_ink_under_128_inside_the_ink_box', 'lost_inside_px', 'otsu_of_window')},
                                      batch_rules_would_give=crop['batch_rules_would_give'], scan_original=crop['scan_original'], scan_mask=crop['scan_mask'])),
        draft=draft,
        encoding=dict(
            ids_index=dict(path=str(INDEX.relative_to(REPO)), unihan_version=idx.get('unihan', {}).get('version'), entries_for_the_ids=hits, codes=other_codes,
                           note=f'{len(other_codes)} code point(s) of IDS {T["ids"]} in the index (the same one under the jade form of the radical)' if len(other_codes) == 1 else 'several code points: stop'),
            fallback=dict(path=str(FALLBACK.relative_to(REPO)), ids=fb.get(hexcp(CH)), raw_chise_equal_to_the_ids=raw_equal, raw_chise_lines_of_the_code_point=raw_of_target, raw_chise_files=[f.name for f in IDS_FILES], raw_chise_planes=raw_planes,
                          index_ids_of_the_code_point=sorted(inv.get(hexcp(CH), []))),
            unihan=dict(fields=uni, in_the_assigned_ranges_of_the_index=in_range, files_read=[p.name for p in UNIHAN.values() if p.exists()],
                        note=f"kRSUnicode {uni.get('kRSUnicode')} (radical no. {uni.get('kRSUnicode', '.').split('.')[0]}, {uni.get('kRSUnicode', '.').split('.')[-1]} strokes besides); kTotalStrokes {uni.get('kTotalStrokes')}; "
                             f"IRG sources {[v for k, v in uni.items() if k.startswith('kIRG_')]}"),
            verdict=f'encoded: U+2DE46 is the one character of IDS {T["ids"]} in the index and in the fallback table; the raw CHISE snapshot does not cover its plane'),
        fonts=dict(project=fonts, reference=refs, production_font=TARGET_FONT,
                   production_glyph_is_the_vendor_s=production['target_glyph']['compiled_sha256'] == vendor['target_glyph']['compiled_sha256'],
                   app_font_face=face.group(0), app_font_face_unicode_range=face_range.group(1).strip() if face_range else None, index_css_sha256=sha_file(INDEX_CSS)),
        registry=dict(path=str(REGISTRY.relative_to(REPO)), sha256=sha_file(REGISTRY), entries=len(reg['glyphs']), names_the_code_point=False, note='a standard code point is not entered in the PUA registry; this event adds nothing'),
        same_form_search='not run: spec v2 §3.1 is a step before writing a font, and this event writes none (the production font already maps the code point)',
        files_changed_in_the_working_tree_by_other_events=dict(fonts=foreign, note='these working files differ from HEAD although this event has not written anything: the U+E741 event of this session (plane0) or another session'),
        scope=dict(write=[], change=[T['gj'], T['history']], not_written=[f'apps/guji-preview-grid/public/fonts/{n}' for n in ALL_FONTS] + ['the registry', 'index.css cache stamps', 'system fonts']))
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('draft', {k: draft[k] for k in ('status', 'lines', 'head_line_1based', 'tracked_in_git', 'history_records', 'last_history_hash_is_the_text')}, draft['text_source'], [(o['n'], o['line_1based'], o['column_1based']) for o in occurrences])
    print('encoding', audit['encoding']['verdict'], '| index', hits, '| fallback', fb.get(hexcp(CH)), '| unihan', uni)
    for k, f in {**fonts, **refs}.items():
        print(f"  {k:14s} maps {f['mapped_code_points']:6,} | target {f['maps']['target']} glyph {f['glyph_of_the_target']} | named {f['maps']} | equals HEAD {f.get('equals_head')}")
    print('production glyph == vendor glyph:', audit['fonts']['production_glyph_is_the_vendor_s'], '| registry names the code point: no |', audit['scope'])


if __name__ == '__main__':
    main()
