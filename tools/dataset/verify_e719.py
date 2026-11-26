#!/usr/bin/env python3
"""Capture the E719 baseline or verify its recorded insertion and donor recipe.

Enclosure composition with one external donor (𠧜, plane2: the frame) and one
internal one (閔, plane0: the 文 inside the 門). The station paragraph and ctext
print the form as its encoded neighbour 𠧜 (「亦作𠧜」); the user rejected that
substitution. The woodblock of @732 prints one glyph the size of a small
character, under 亦作 in the 𠧜 entry. The same-form search of spec v2
(docs/font-replenishment-spec.md §3.1) ran at both checkpoints and found nothing.
"""
import argparse
import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.misc.transform import Transform
from fontTools.ttLib import TTFont

from guji_bu_jiong_wen_components import (ROOT, FONT0, FONT2, RECIPE, SCAN, MASK, CP, MIN_PART_GAP, WEN_CONTOURS,
                                          ENCLOSURE_CONTOURS, build, make_recipe, cavity, pieces, _distance)
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import moved

OUT = ROOT/'docs/research/evidence/e719'
LOCAL = ROOT/'var/font-audit/0732-e719'
ANNOTATION = ROOT/'kangxi-gold/annotations/0732.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0732.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
# The draft's placeholder for the form: in the printed text and once more in the
# comment that quotes the station's remark. The station itself prints 𠧜.
OLD = '？'
NEW = chr(CP)
OCCURRENCES = 2
# Raw page 0732, read off the ink rows: one small column under 亦作.
CELLS = {
    'target': [439, 1313, 469, 1362],
    '亦作_above': [432, 1240, 474, 1303],
    '同西_the_column_to_the_right': [497, 1318, 521, 1359],
}
MATCH = {'scale': 0.5, 'row_col': [1313, 439], 'ncc': 0.946, 'far_second': {'ncc': 0.694, 'row_col': [849, 557]}, 'scale_range_tried': [0.36, 0.66]}
# What the review made of every listed planef candidate (no IDS exists there; these
# are eye readings on the review sheets), and of the two encoded code points the local
# IDS snapshot does not list. Other plane0 and plane2 code points get their IDS.
PLANEF_NOTES = {
    'U+2EE7': '同一个框（底边封口），框内是乂（目测；IDS 快照未收）', 'U+2FC4': '同一个框（底边封口），框内是乂（目测；IDS 快照未收）',
    'U+F0F90': '古文字形（粗线，人形上立一竖）', 'U+F3D50': '篆体（冂形框内存交叉笔）', 'U+F586B': '篆体', 'U+F3301': '篆体', 'U+F2FA0': '古文字形（粗线）',
    'U+F15B6': '同一个框，框内是夂一类（目测；放大核对：没有文的横画）',
    'U+F95B5': '同一个框，框内是壬一类（目测）', 'U+F0A79': '同一个框，框内是人／力一类（目测）', 'U+F925E': '同一个框，框内是兩一类（目测）',
    'U+F0D7E': '同一个框，框内是亶一类（目测）', 'U+F8B59': '門字框内存攵（目测）', 'U+F0313': '門字框内存尤一类（目测）',
    'U+F1B12': '門字框内存夂一类（目测）', 'U+FCE18': '門字框内存多一类（目测）', 'U+F044B': '門字框内存圭一类（目测）',
    'U+F1D11': '粗线符号（㒳一类）', 'U+F9906': '同一个框，框内是庫一类（目测）', 'U+F1B7F': '上横之上升出两竖，框内是攵一类（目测）',
    'U+F0D77': '粗线符号', 'U+F858E': '⿰氵⋯（目测）', 'U+FCA5D': '囗字框内存羽一类（目测）', 'U+F8A55': '同一个框（底边封口），框内是乂（目测）',
    'U+F1209': '粗线符号', 'U+F5ADF': '同一个框，框内是人＋口（目测）', 'U+F59E6': '粗线符号', 'U+F661E': '⿰西夸一类（目测）',
    'U+F2075': '⿸疒⋯（目测）', 'U+F8394': '⿸疒冒一类（目测）', 'U+F184A': '粗线符号', 'U+FC8F5': '同一个框，框内是員一类（目测）',
    'U+F5B51': '同一个框，框内是攵一类（目测）', 'U+F5E56': '同一个框，升出的竖落在框内，框内是乂（目测）', 'U+F058E': '⿸疒⋯（目测）',
    'U+F15A2': '匚形框内存乂一类（目测）', 'U+F6A49': '同一个框（上横之上升出两竖），框内是口（目测）', 'U+F0D21': '粗线符号',
    'U+F8A07': '⿸疒禾禾一类（目测）', 'U+F08FD': '同一个框，框内是口（目测）', 'U+F1AC2': '器一类（四个口）',
    'U+F66EA': '同一个框，框内是夭一类（目测）', 'U+F663D': '⿸⋯專（目测）', 'U+F7CBA': '⿰趾專一类（目测）', 'U+FCA9D': '⿸疒誇（目测）',
    'U+F7A70': '盛皿一类（目测）', 'U+F8F5D': '⿰⺊冊一类（目测）', 'U+F296F': '同一个框，框内是乂一类（目测）', 'U+F2A96': '⿰予專（目测）',
    'U+F7F3B': '⿱丙禸一类（目测）', 'U+F040A': '⿱⺊喜（目测）', 'U+F1890': '⿱𠆢甸一类（目测）', 'U+F8611': '同一个框（升出两竖），框内是東（目测）',
    'U+F2CBA': '雨形头下加馬一类（目测）', 'U+F97DB': '⿱𦥯皿（目测）', 'U+F8E83': '同一个框（升出两竖），框内是庭一类（目测）', 'U+F89A3': '⿰魚⋯（目测）',
}
SAME_FRAME = {'U+F15B6', 'U+F95B5', 'U+F0A79', 'U+F925E', 'U+F0D7E', 'U+F9906', 'U+F1B7F', 'U+F8A55', 'U+F5ADF', 'U+F5B51', 'U+F5E56',
              'U+F6A49', 'U+FC8F5', 'U+F08FD', 'U+F66EA', 'U+F296F', 'U+F8611', 'U+F8E83'}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+'\n')


def facts(path):
    with TTFont(path, recalcTimestamp=False) as font:
        cmap = font.getBestCmap()
        return {
            'path': str(path.relative_to(ROOT)), 'sha256': sha(path),
            'bytes': path.stat().st_size, 'cmap': len(cmap),
            'glyph_order': len(font.getGlyphOrder()),
            'contains_E719': CP in cmap,
            'unmapped_count': len(set(font.getGlyphOrder())-set(cmap.values())),
            'format14': any(t.format == 14 for t in font['cmap'].tables),
            'gsub_features': ([r.FeatureTag for r in font['GSUB'].table.FeatureList.FeatureRecord]
                              if 'GSUB' in font else []),
        }


def ids_index():
    index = {}
    for path in (ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt'):
        for line in path.read_text(encoding='utf-8').splitlines():
            if line.startswith('U+'):
                head, _char, ids = line.split('\t')[:3]
                index.setdefault(int(head[2:], 16), []).append(ids.lstrip('^').split('$')[0])
    return index


def site_record():
    db = sqlite3.connect(CRAWL_DB)
    out = []
    for code in (0x209DC,):            # the crawl stores codepoint as a decimal string
        row = db.execute('SELECT record_json FROM entries WHERE codepoint=?', (str(code),)).fetchone()
        if row is None:
            out.append({'codepoint': f'U+{code:04X}', 'present': False})
            continue
        rec = json.loads(row[0])
        out.append({'codepoint': f'U+{code:04X}', 'unicode': rec['unicode'], 'sword': rec['sword'],
                    'radical': rec['radical'], 'total_strokes': rec['total_strokes'], 'pua_other': rec['pua_other'],
                    'tongwen_edition': rec.get('tongwen_edition'), 'wuying_edition': rec.get('wuying_edition'),
                    'text_paragraphs': rec['text_paragraphs'],
                    'substitution': 'The paragraph prints the encoded neighbour 𠧜 U+209DC (⿵⿱⺊冂女) where the woodblock has ⿵⿱⺊冂文, then says that the character takes 文, not 女.'})
    db.close()
    return out


def reviewed(name, ids):
    """The candidates of one sweep file with what the review made of each."""
    data = json.loads((OUT/name).read_text())
    out = []
    for font in data['fonts']:
        for query, rows in font['top'].items():
            for row in rows:
                cp = row['cp']
                note = PLANEF_NOTES.get(cp)
                if note is None:
                    note = '／'.join(dict.fromkeys(ids.get(int(cp[2:], 16), [])))
                    if not note:
                        raise ValueError(f'No IDS and no reading for {cp}')
                out.append({'font': font['font'], 'query': query, 'cp': cp, 'score': row['score'],
                            'ids_or_reading': note, 'same_form': False,
                            'class': 'same enclosure ⿱⺊冂, something else inside' if cp in SAME_FRAME else None})
    return {'file': f'docs/research/evidence/e719/{name}', 'tool_sha256': data['tool_sha256'],
            'generated_at': data['generated_at'], 'queries': [{'name': q['name'], 'ink_box': q['ink_box']} for q in data['queries']],
            'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept'], 'blank': f['blank']} for f in data['fonts']],
            'review_sheets': len(data['review_sheets']), 'candidates': out}


def capture():
    if (OUT/'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    OUT.mkdir(parents=True, exist_ok=True)
    LOCAL.mkdir(parents=True, exist_ok=True)
    mask_path = ROOT/'tools/dataset/font-sources/e719-scan-mask.png'
    shutil.copy2(ANNOTATION, LOCAL/'0732.gj.before')
    font_facts = [facts(ROOT/'guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    assert not any(f['contains_E719'] for f in font_facts)
    ids = ids_index()
    wanted = (0x9594, 0x209DC, 0x6587, 0x5973, 0x897F, 0x209D6, 0x209F0, 0x5363, 0x20B26, 0x5364)
    donors = {f'U+{cp:04X}' if cp <= 0xFFFF else f'U+{cp:05X}': sorted(set(v)) for cp, v in ids.items() if cp in wanted}
    ids_facts = {
        'sources': [str(p.relative_to(ROOT)) for p in (ROOT/'var/font-audit/0373/babelstone-ids.txt', ROOT/'var/font-audit/0367/cjkvi-ids.txt')],
        'target_matches': [f'U+{cp:05X} {s}' for cp, v in ids.items() for s in v if '⺊冂文' in s],
        'enclosure_family': sorted({f'U+{cp:05X} {s}' for cp, v in ids.items() for s in v if '⿱⺊冂' in s}),
        'ids_with_文_and_冂': [f'U+{cp:04X} {s}' for cp, v in ids.items() for s in v if '文' in s and '冂' in s],
        'donors_and_near_neighbours': donors,
    }
    irg = json.loads((OUT/'irg-lookup.json').read_text())
    cal = json.loads((OUT/'chamfer-calibration.json').read_text())
    sweeps = {'checkpoint_A': reviewed('shape-sweep-A.json', ids),
              'checkpoint_A_enclosure_donor_deepened': reviewed('shape-sweep-A-donor20.json', ids),
              'checkpoint_B': reviewed('shape-sweep-B.json', ids),
              'checkpoint_B_planef_deepened': reviewed('shape-sweep-B-planef40.json', ids)}
    for s in sweeps.values():
        s['reviewed'] = 'every listed candidate looked at on its review sheet (long side 380 px) and described part by part'
        s['result'] = '未发现同形字'
    draft = ANNOTATION.read_text()
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', str(ANNOTATION.relative_to(ROOT))],
                             cwd=ROOT, capture_output=True).returncode == 0
    write(OUT/'audit.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'page': 732, 'headword': '𠧜', 'headword_codepoint': 'U+209DC',
        'context': draft[draft.find('#𠧜'):draft.find('#卤')] if '#𠧜' in draft else draft,
        'target_ids': '⿵⿱⺊冂文',
        'unicode_status': 'independent-codepoint-not-confirmed',
        'transcription': {
            'station_and_ctext': '𠧜 U+209DC (⿵⿱⺊冂女) — 「【字彙補】同西。亦作𠧜。𠧜字原从文，不从女。」: the encoded neighbour stands in for the form',
            'user_decision': '站方将？用𠧜字代替是错误做法，不采纳站方（2026-11-26）。The form is ⿵⿱⺊冂文: the enclosure of 𠧜 with 文, not 女, inside.',
            'draft': '？ — one placeholder in the printed text after 亦作, one in the // comment that quotes the remark',
            'woodblock': 'One glyph under 亦作 at the end of the entry: rows 1313-1361, x 439-468 (30x49 px on the raw page), one small column wide and a small character tall; its frame is tall and narrow and the 文 inside it nearly square',
            'raw_page': {'path': str(PAGE), 'sha256': sha(PAGE), 'cells_xyxy': CELLS, 'template_match': MATCH},
            'ctext': {'url': 'https://ctext.org/dictionary.pl?if=gb&char=%F0%A0%A7%9C', 'retrieved': '2026-11-26',
                      'response_sha256': sha(Path('/tmp/e720/web/ctext_209DC.html')),
                      'text': '《康熙字典·卜部·五》𠧜：《字彙補》同西。亦作𠧜。',
                      'kaozheng_note': 'none on the page (no 謹按, no 考證)'},
        },
        'distinction': 'No encoded character has IDS ⿵⿱⺊冂文 in the local CHISE snapshot (Basic + Ext-B), none has both 文 and 冂 in any arrangement, and none of the 10 encoded characters with the ⿱⺊冂 enclosure holds a 文. The only ⿵-enclosure over 文 is 閔 ⿵門文, with the 門 frame.',
        'near_neighbours': [
            {'char': '𠧜', 'cp': 'U+209DC', 'ids': '⿵⿱⺊冂女', 'why_not_target': '女 inside; what the station and ctext print', 'patcher_metric_score': cal['scores']['𠧜-⿵⿱⺊冂女-enclosure-donor']},
            {'char': '卣', 'cp': 'U+5363', 'ids': '⿱⺊囙', 'why_not_target': 'the font draws ⺊ over a 冂-shaped frame with 乂 inside; no 亠', 'patcher_metric_score': cal['scores']['卣-⿱⺊囙']},
            {'char': '閔', 'cp': 'U+9594', 'ids': '⿵門文', 'why_not_target': '門 frame', 'patcher_metric_score': cal['scores']['閔-⿵門文-wen-donor']},
        ],
        'site_record': site_record(),
        'source': {'screenshot': str(SCAN.relative_to(ROOT)), 'screenshot_sha256': sha(SCAN),
                   'screenshot_note': 'User-provided site-zoom crop of the woodblock, 96x124 px, ink box 60x98.',
                   'mask': str(mask_path.relative_to(ROOT)), 'mask_sha256': sha(mask_path),
                   'mask_method': 'grayscale < 128, discard connected ink components smaller than 8 pixels (one 3-pixel speck dropped)'},
        'fonts_before': font_facts,
        'ids_search': {'queries': ['⿵⿱⺊冂文', '⺊冂文', '文 and 冂'], **ids_facts},
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/dataset/guji_font_sweep.py',
                         'ruler': 'guji_pua_patch.norm_ink + chamfer, every mapped code point from U+2E80 up',
                         'planef_reviewed': 'checkpoint A: top 5 of each of three queries and the top 20 for the enclosure donor; checkpoint B: top 40 with the first rough composition',
                         'plane0_plane2_reviewed': 'checkpoint B: top 20 each',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         **sweeps},
        'irg_lookup': {'database': 'IRG WS2024', 'page_version': irg['control']['page_version'],
                       'queries': list(irg['queries']), 'result': 'Record Not Found for all three; control ⿱丷丁 returns 00035',
                       'evidence': 'docs/research/evidence/e719/irg-lookup.json'},
        'calibration': {'gate': cal['gate'], 'scores': cal['scores'], 'role': 'regression tripwire, not a target',
                        'decision': cal['decision'], 'evidence': 'docs/research/evidence/e719/chamfer-calibration.json'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。Both parts keep their native size: the enclosure as 𠧜 draws it and the 文 as 閔 keeps it.',
        'allocation': {'cp': 'E719', 'note': 'E701, E704-E718 occupied; E702/E703 reserved historical slots; E719 absent from all four cmap tables.'},
        'annotation_before': {'path': str(ANNOTATION.relative_to(ROOT)), 'sha256': sha(ANNOTATION),
                              'tracked': tracked, 'target_occurrences': draft.count(OLD),
                              'lines_with_the_placeholder': [i + 1 for i, l in enumerate(draft.split('\n')) if OLD in l]},
        'rollback': {'git_head': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git','rev-parse','HEAD:guji-preview-grid/public/fonts/guji-plane0.ttf'],cwd=ROOT,text=True).strip()},
    })
    print('Captured source, font/Unicode baseline and annotation snapshot')


def verify():
    audit = json.loads((OUT/'audit.json').read_text())
    recipe = json.loads(RECIPE.read_text())
    baseline = audit['fonts_before'][0]
    backup = ROOT/'var/unencoded/kangxi-unencoded/font-backups'/f"guji-plane0.ttf.{baseline['sha256']}.ttf"
    if sha(backup) != baseline['sha256']:
        raise ValueError('Backup hash differs from captured baseline')
    with TTFont(backup, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after:
        verify_addition(before, after, CP)
        with TTFont(FONT2, recalcTimestamp=False) as donor:
            rebuilt = make_recipe(after, donor)
        if rebuilt != recipe:
            raise ValueError('Frozen recipe does not reproduce from native donors')
        built = build_compose(after, recipe)
        name = after.getBestCmap()[CP]
        glyph = after['glyf'][name]
        if built.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('Production outline differs from reviewed recipe')
        for tag, expected in recipe['metrics'].items():
            assert list(after[tag][name]) == expected
        rejected = []
        for label in ('donor-hash-9594', 'donor-hash-209DC', 'frozen-outline'):
            bad = copy.deepcopy(recipe)
            if label == 'donor-hash-9594':
                bad['donor_glyph_sha256']['9594'] = '0'*64
            elif label == 'donor-hash-209DC':
                bad['external_donors'][0]['glyph_sha256']['209DC'] = '0'*64
            else:
                bad['approved_glyph']['coordinates'][0][0] += 7
            try:
                build_compose(after, bad)
            except ValueError:
                rejected.append(label)
            else:
                raise ValueError(f'Corrupt {label} was accepted')
        glyph_result = {'name': name, 'contours': glyph.numberOfContours,
                        'points': len(glyph.coordinates),
                        'bbox': [glyph.xMin,glyph.yMin,glyph.xMax,glyph.yMax],
                        'hmtx': list(after['hmtx'][name]), 'vmtx': list(after['vmtx'][name]),
                        'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()}
        # The two parts rebuilt from the frozen transforms, measured against each other.
        with TTFont(FONT2, recalcTimestamp=False) as donor:
            enclosure, wen = pieces(after, donor)
        frame, inner = recipe['components']
        frame_tf, inner_tf = Transform(*frame['transform']), Transform(*inner['transform'])
        gap = _distance(moved(enclosure, frame_tf), moved(wen, inner_tf))
        walls = cavity(enclosure)
        box = [v * frame_tf.xx for v in (walls[0], walls[1], walls[2], walls[3])]
        b = inner['bounds']
        clearance = min(b[0] - box[0], b[1] - box[1], box[2] - b[2], box[3] - b[3])
        if gap < MIN_PART_GAP or clearance < MIN_PART_GAP:
            raise ValueError(f'The 文 is too close to the enclosure: distance {gap:.1f}, clearance {clearance:.1f}')
    others = []
    for old in audit['fonts_before'][1:]:
        current = facts(ROOT/old['path'])
        assert not current['contains_E719']
        if old['path'].endswith('guji-large.ttf'):
            # Another operation may have the large font in flight in the shared tree;
            # it is recorded, not asserted.
            current['unchanged_since_baseline'] = current['sha256'] == old['sha256']
            others.append(current)
            continue
        assert current['sha256'] == old['sha256']
        others.append(current)
    registry = json.loads((ROOT/'guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E719')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0)
    ver = recipe['verification']
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'operation': entry['history'][-1], 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'preserved_glyphs': baseline['glyph_order'], 'all_previous_glyphs_and_metrics_unchanged': True,
              'other_fonts': others, 'complete_donor_contours': True,
              'component_distance_units': round(gap, 2), 'cavity_clearance_units': round(clearance, 2),
              'component_boxes': {'enclosure_⿱⺊冂': [round(v, 2) for v in frame['bounds']], 'wen_文': [round(v, 2) for v in b]},
              'scales': {'common': [round(frame_tf.xx, 4), round(frame_tf.yy, 4)], 'wen_shift_native_units': [round((inner_tf.dx - frame_tf.dx) / frame_tf.xx, 2), round((inner_tf.dy - frame_tf.dy) / frame_tf.yy, 2)]},
              'structure': 'Enclosure composition at native sizes: the ⿱⺊冂 outline of 𠧜 with the 文 of 閔 centred in its cavity, at least 16 units from the enclosure everywhere and from every cavity wall.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'rollback': audit['rollback']}
    record_path = OUT/'patch-verification.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    old = (LOCAL/'0732.gj.before').read_text()
    new = ANNOTATION.read_text()
    assert old.count(OLD) == OCCURRENCES
    assert new == old.replace(OLD, NEW)
    write(OUT/'annotation.json', {'checked_at': result['checked_at'],
                                  'page': 732, 'path': str(ANNOTATION.relative_to(ROOT)),
                                  'sha256_before': audit['annotation_before']['sha256'], 'sha256_after': sha(ANNOTATION),
                                  'old': OLD, 'old_codepoints': ['U+FF1F', 'U+FF1F'],
                                  'new': 'U+E719', 'replacements': OCCURRENCES,
                                  'where': ['text: 亦作⿵⿱⺊冂文。', 'comment: //：⿵⿱⺊冂文字原从文，不从女。'],
                                  'E719_count': new.count(NEW), 'other_text_unchanged': True,
                                  'placeholder_remaining': new.count(OLD),
                                  'git_scope': 'Two placeholders on one line of the untracked, user-edited draft page; left for the proofreading batch, not included in the font commit.'})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    args = parser.parse_args()
    capture() if args.capture else verify()
