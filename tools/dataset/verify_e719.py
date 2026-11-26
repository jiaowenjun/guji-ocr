#!/usr/bin/env python3
"""Capture the E719 baseline or verify its recorded insertion and donor recipe.

--revision 1 is the history of the insertion. --capture wrote audit.json before anything
was written; verify() checked the insertion against it. It refuses to run once E719 has
moved past version 1.

--revision 2 (the default) covers the replacement of v1 by v2. v1 drew the 文 inside the
enclosure without its dot: 閔 keeps the 文 as two contours inside the 門 (the bar with the
crossing strokes, and the dot above them) and v1 took one of them while describing it as
the whole 文. The user reported the missing dot from the app. --capture writes
audit-v2.json while v1 is still in production; verify() checks the replacement: only the
E719 outline changed, it reproduces from the frozen recipe and the native donors, the 文
inside the 門 of the donor is exactly what the glyph holds, and an ink probe in the place
of the dot separates v1 from v2.

Enclosure composition with one external donor (𠧜, plane2: the frame) and one
internal one (閔, plane0: the 文 inside the 門). The station paragraph and ctext
print the form as its encoded neighbour 𠧜 (「亦作𠧜」); the user rejected that
substitution. The woodblock of @732 prints one glyph the size of a small
character, under 亦作 in the 𠧜 entry. The same-form search of spec v2
(docs/font-replenishment-spec.md §3.1) ran at both checkpoints for v1 and was
repeated at checkpoint B for the v2 composition.
"""
import argparse
import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.misc.transform import Transform
from fontTools.ttLib import TTFont

from guji_bu_jiong_wen_components import (ROOT, FONT0, FONT2, RECIPES, RECIPE, SCAN, MASK, CP, MIN_PART_GAP, VERSION,
                                          WEN_CONTOURS, ENCLOSURE_CONTOURS, build, make_recipe, cavity, pieces, inner_contours,
                                          enclosure_piece, wen_piece, v1_glyph, scratch_bytes, _distance)
from guji_pua_patch import build_compose, verify_addition, verify_replacement
from guji_songti_components import bbox, moved

OUT = ROOT/'docs/research/evidence/e719'
LOCAL = ROOT/'var/font-audit/0732-e719'
ANNOTATION = ROOT/'kangxi-gold/annotations/0732.gj'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0732.jpg')
CRAWL_DB = ROOT/'var/crawl/kangxi-crawl.sqlite3'
REVISION = VERSION
SUFFIX = f'-v{REVISION}'
LOCAL_V2 = ROOT/f'var/font-audit/0732-e719{SUFFIX}'
USER_REPORT = OUT/f'user-report{SUFFIX}.png'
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
    # Read on the v2 sheets (2026-11-26): candidates the v2 composition brought into the lists.
    'U+F77EF': '門字框内存免一类（目测）', 'U+F6F3D': '同一个框（上横之上升出一竖），框内是离一类（目测）',
    'U+F6F3E': '同一个框（上横之上升出一竖），框内是馬一类（目测）', 'U+F2663': '⿰氵上⋯隹一类（密笔，目测）',
    'U+F7113': '⿸户夾一类（目测）', 'U+F0424': '曠一类（目测）', 'U+F1C92': '⿸虍瓦一类（目测）',
    'U+FC674': '粗线符号（两竖之间夹火形，目测）', 'U+F995A': '⿰彳盾一类（目测）', 'U+F1CCB': '⿰魚可一类（目测）', 'U+F2C1C': '海（目测）',
    'U+2F71': '⿸疒丸一类（目测；IDS 快照未收；plane0 第 14 名）',
}
SAME_FRAME = {'U+F15B6', 'U+F95B5', 'U+F0A79', 'U+F925E', 'U+F0D7E', 'U+F9906', 'U+F1B7F', 'U+F8A55', 'U+F5ADF', 'U+F5B51', 'U+F5E56',
              'U+F6A49', 'U+FC8F5', 'U+F08FD', 'U+F66EA', 'U+F296F', 'U+F8611', 'U+F8E83', 'U+F6F3D', 'U+F6F3E'}
# Ink probe for the dot, tied to the user's report: the top 70 units of the dot's box, four
# units in from its sides, counted on a rendering anchored on a known baseline. In v1 nothing
# lies in that window (its bar ends below it); in v2 the dot fills it.
PROBE = {'window_units': 70.0, 'inset_units': 4.0, 'present_from_px2': 40, 'absent_up_to_px2': 5, 'size_px': 220, 'origin_xy': [44, 320]}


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


# --- revision 1: the insertion -------------------------------------------------------------------------------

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
    registry = json.loads((ROOT/'guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E719')
    if entry['version'] != 1:
        raise SystemExit(f'E719 is at registry version {entry["version"]}; the insertion check applies to version 1 only')
    audit = json.loads((OUT/'audit.json').read_text())
    recipe = json.loads(RECIPES[1].read_text())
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
            enclosure, wen = enclosure_piece(donor), wen_piece(after, (2,))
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


# --- revision 2: the dot -------------------------------------------------------------------------------------

def ink_probe(font_bytes, window):
    """Ink inside a window given in glyph units, on a rendering anchored on a known baseline."""
    size, (ox, oy) = PROBE['size_px'], PROBE['origin_xy']
    s = size / 1024
    image = Image.new('L', (size * 2, size * 2), 255)
    face = ImageFont.truetype(BytesIO(font_bytes), size)
    ImageDraw.Draw(image).text((ox, oy), chr(CP), font=face, fill=0, anchor='ls')
    px = (round(ox + window[0] * s), round(oy - window[3] * s), round(ox + window[2] * s), round(oy - window[1] * s))
    region = np.asarray(image.crop(px)) < 128
    buffer = BytesIO()
    image.save(buffer, format='PNG')
    return {'window_glyph_units': [round(v, 2) for v in window], 'window_px': list(px),
            'ink_px2': int(region.sum()), 'rendering_png_sha256': hashlib.sha256(buffer.getvalue()).hexdigest()}


def probe_window(dot_bounds):
    """The top of the dot's box, a little in from its sides: the dot fills it in v2."""
    x0, _y0, x1, y1 = dot_bounds
    i, h = PROBE['inset_units'], PROBE['window_units']
    return (x0 + i, y1 - h, x1 - i, y1 - i)


def reviewed_v2(name, ids):
    """Candidates of one v2 sweep file with what the review made of each. E719 itself now
    sits in plane0 (v1): the same enclosure over a 文 without its dot."""
    data = json.loads((OUT/name).read_text())
    out = []
    for font in data['fonts']:
        for query, rows in font['top'].items():
            for row in rows:
                cp = row['cp']
                if cp == 'U+E719':
                    out.append({'font': font['font'], 'query': query, 'cp': cp, 'score': row['score'],
                                'ids_or_reading': 'E719 v1 本字位的旧版：同一个框，框内的文没有点（被替换的对象）',
                                'same_form': False, 'class': 'the slot itself, previous revision: dotless 文'})
                    continue
                note = PLANEF_NOTES.get(cp)
                if note is None:
                    note = '／'.join(dict.fromkeys(ids.get(int(cp[2:], 16), [])))
                    if not note:
                        raise ValueError(f'No IDS and no reading for {cp}')
                out.append({'font': font['font'], 'query': query, 'cp': cp, 'score': row['score'],
                            'ids_or_reading': note, 'same_form': False,
                            'class': 'same enclosure ⿱⺊冂, something else inside' if cp in SAME_FRAME else None})
    return {'file': f'docs/research/evidence/e719/{name}', 'tool_sha256': data['tool_sha256'],
            'generated_at': data['generated_at'],
            'queries': [{'name': q['name'], 'ink_box': q['ink_box'], 'path': q.get('path')} for q in data['queries']],
            'fonts': [{'font': f['font'], 'sha256': f['sha256'], 'swept': f['swept'], 'blank': f['blank']} for f in data['fonts']],
            'review_sheets': len(data['review_sheets']), 'candidates': out,
            'reviewed': 'every candidate new to the v2 lists was rendered at about 330 px next to the query and described part by part; the other listed code points are the ones read on the v1 sheets, in the same fonts (plane0 differs from the v1 sweep only by the E719 insertion, which the patcher checked glyph for glyph), so those readings carry over',
            'result': '未发现同形字'}


def capture_v2():
    if (OUT/f'audit{SUFFIX}.json').exists():
        raise SystemExit(f'Baseline for v{REVISION} already captured; refusing to overwrite historical evidence')
    LOCAL_V2.mkdir(parents=True, exist_ok=True)
    registry = json.loads((ROOT/'guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E719')
    if entry['version'] != 1 or entry['history'][-1]['operation'] != 'insert':
        raise SystemExit(f'Expected E719 at registry version 1 (inserted once); found version {entry["version"]}')
    v1_recipe = json.loads(RECIPES[1].read_text())
    font_facts = [facts(ROOT/'guji-preview-grid/public/fonts'/name) for name in
                  ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')]
    if font_facts[0]['sha256'] != entry['sha256_after']['guji-plane0.ttf']:
        raise ValueError('plane0 in the tree is not the version the registry records for E719')
    with TTFont(FONT0, recalcTimestamp=False) as font0, TTFont(FONT2, recalcTimestamp=False) as font2:
        name = font0.getBestCmap()[CP]
        v1_glyph_sha = hashlib.sha256(font0['glyf'][name].compile(font0['glyf'])).hexdigest()
        if v1_glyph_sha != v1_recipe['approved_glyph']['compiled_sha256']:
            raise ValueError('Production E719 is not the frozen v1 glyph')
        v1_contours = font0['glyf'][name].numberOfContours
        inner, inventory = inner_contours(font0)
        glyph, parts, (distance, clearance, walls), _donor_facts, (dy, g_dot, g_body) = build(font0, font2)
        enclosure, wen, body, dot, _ = pieces(font0, font2)
        inner_tf = Transform(*parts[1]['transform'])
        window = probe_window(bbox(moved(dot, inner_tf)))
        body_top = bbox(moved(body, inner_tf))[3]
        if not (window[1] > body_top + 16):
            raise ValueError('The probe window overlaps the bar of the 文; it would not isolate the dot')
        v2_contours, v2_points = glyph.numberOfContours, len(glyph.coordinates)
        v2_sha = hashlib.sha256(glyph.compile(font0['glyf'])).hexdigest()
    v1_bytes, v2_bytes = FONT0.read_bytes(), scratch_bytes(CP, glyph)
    before, after = ink_probe(v1_bytes, window), ink_probe(v2_bytes, window)
    if before['ink_px2'] > PROBE['absent_up_to_px2'] or after['ink_px2'] < PROBE['present_from_px2']:
        raise ValueError(f'The probe does not separate v1 from v2: v1 {before["ink_px2"]} px2, v2 {after["ink_px2"]} px2')
    ids = ids_index()
    sweeps = {'checkpoint_B_v2': reviewed_v2('shape-sweep-B-v2.json', ids),
              'checkpoint_B_v2_planef_deepened': reviewed_v2('shape-sweep-B-v2-planef40.json', ids)}
    committed = subprocess.check_output(['git', 'show', 'HEAD:kangxi-gold/annotations/0732.gj'], cwd=ROOT).decode('utf-8')
    if committed.count(NEW) != OCCURRENCES or OLD in committed:
        raise ValueError('The committed draft of page 732 is not in the state this revision assumes')
    report_source = Path('/Users/jwj/.zcode/cli/image-cache/sess_33e729de-59c7-4dc3-8b96-0b542bba10b0/image-d48aa2ce0e78cf287af976d086a20fdc.png')
    if report_source.exists():
        shutil.copy2(report_source, USER_REPORT)
    write(OUT/f'audit{SUFFIX}.json', {
        'captured_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
        'revision': {'from': 1, 'to': REVISION, 'operation': 'replace', 'codepoint_unchanged': 'E719'},
        'page': 732, 'headword': '𠧜', 'headword_codepoint': 'U+209DC', 'target_ids': '⿵⿱⺊冂文',
        'why': {
            'reported_by_user': '2026-11-26，应用内截图：「合成的字符内部的`文`漏了上面的点」',
            'report_screenshot': str(USER_REPORT.relative_to(ROOT)) if USER_REPORT.exists() else None,
            'defect': f'v1 took contour {v1_recipe["components"][1]["contours"]} of 閔 and described it as the whole 文 (dot, bar and crossing strokes). 閔 keeps the 文 as contours {list(inner)} between the halves of the 門: the bar with the crossing strokes, and above it the dot. v1 has {v1_contours} contours (the enclosure and the bar), so the 文 was drawn without its dot.',
            'how_it_slipped': 'The contour index was hand-picked in a comment ("the only contour between the two halves of the 門") and nothing counted the donor\'s inner contours or checked the result stroke by stroke at a size where the dot could be seen; the components figure showed the dotless 文 and was not read against 閔.',
            'fix': f'v{REVISION} takes every contour inside the 門 ({list(inner)}), derived from the donor and asserted (inner_contours); the built glyph must have one contour per contour taken. The 文 keeps its size and stays centred across; it stands where its dot is as far below the top bar as its right leg is above the foot of the right wall.',
        },
        'donor_inventory_閔': inventory,
        'v1_in_production': {'glyph_sha256': v1_glyph_sha, 'contours': v1_contours,
                             'recipe': 'tools/dataset/font-sources/e719-songti-v1.json',
                             'committed_with': 'cacf014', 'draft_use_committed_with': 'ed19192'},
        'v2_planned': {'glyph_sha256': v2_sha,
                       'contours': v2_contours, 'points': v2_points,
                       'wen_contours': list(inner), 'wen_shift_native_units': round(dy, 2),
                       'dot_to_top_bar_native_units': round(g_dot, 2), 'body_to_wall_foot_native_units': round(g_body, 2),
                       'min_component_distance_units': round(distance, 2), 'cavity_clearance_units': round(clearance, 2)},
        'dot_probe': {'rule': 'ink inside the top of the dot\'s box, four units in from its sides, on a 220 px rendering anchored on a known baseline',
                      **PROBE, 'body_top_glyph_units': round(body_top, 2),
                      'v1': before, 'v2_scratch': after},
        'fonts_before': font_facts,
        'shape_search': {'spec': 'docs/font-replenishment-spec.md §3.1 (v2)', 'tool': 'tools/dataset/guji_font_sweep.py',
                         'checkpoint_A': 'not repeated: its queries (the user\'s screenshot and the donors 𠧜 and 閔) did not change since v1; see audit.json',
                         'checkpoint_B': f'repeated with the v{REVISION} composition as the query: docs/research/evidence/e719/rough-query{SUFFIX}.png',
                         'note_on_order': 'The vertical position of the 文 had to be solved before the sweep, because the separation gate rejects the box-centred placement (the right leg 10.4 units from the foot of the right wall); no other refinement preceded the sweep.',
                         'limitation': 'Ranking plus review of the listed candidates; not proof that no same-form glyph exists anywhere, and unmapped glyphs, GSUB and format-14 alternates are not swept.',
                         **sweeps},
        'identity_and_transcription': 'unchanged since audit.json (target IDS, station substitution rejected by the user, IDS search, IRG lookup)',
        'annotation': {'path': str(ANNOTATION.relative_to(ROOT)),
                       'committed_sha256': hashlib.sha256(committed.encode('utf-8')).hexdigest(),
                       'committed_E719_count': committed.count(NEW), 'committed_placeholder_count': committed.count(OLD),
                       'needed_change': 'none: the code point stays E719, only its glyph changes'},
        'user_rule': '2026-11-26：不应该追求与截图字形绝对相似，而是应该与小字字体的风格保持一致。Both parts keep their native size.',
        'rollback': {'git_head': subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git','rev-parse','HEAD:guji-preview-grid/public/fonts/guji-plane0.ttf'],cwd=ROOT,text=True).strip()},
    })
    print(f'Captured the v1 baseline for the replacement: dot probe v1 {before["ink_px2"]} px2, v2 {after["ink_px2"]} px2')


def verify_v2():
    audit = json.loads((OUT/f'audit{SUFFIX}.json').read_text())
    recipe = json.loads(RECIPE.read_text())
    baseline = audit['fonts_before'][0]
    backup = ROOT/'var/unencoded/kangxi-unencoded/font-backups'/f"guji-plane0.ttf.{baseline['sha256']}.ttf"
    if sha(backup) != baseline['sha256']:
        raise ValueError('Backup hash differs from the captured v1 baseline')
    window = tuple(audit['dot_probe']['v2_scratch']['window_glyph_units'])
    with TTFont(backup, recalcTimestamp=False) as before, TTFont(FONT0, recalcTimestamp=False) as after:
        verify_replacement(before, after, CP)
        with TTFont(FONT2, recalcTimestamp=False) as donor:
            rebuilt = make_recipe(after, donor)
            if rebuilt != recipe:
                raise ValueError('Frozen recipe does not reproduce from native donors')
            built = build_compose(after, recipe)
            inner, inventory = inner_contours(after)
            enclosure, wen, body, dot, _ = pieces(after, donor)
        name = after.getBestCmap()[CP]
        glyph = after['glyf'][name]
        if built.compile(after['glyf']) != glyph.compile(after['glyf']):
            raise ValueError('Production outline differs from the frozen recipe')
        for tag, expected in recipe['metrics'].items():
            assert list(after[tag][name]) == expected
        # The 文 in the glyph is exactly what lies inside the 門 of the donor, every contour of it.
        if inner != WEN_CONTOURS or list(recipe['components'][1]['contours']) != list(inner):
            raise ValueError(f'The 文 inside 閔 is {inner} but the glyph holds {recipe["components"][1]["contours"]}')
        if glyph.numberOfContours != len(ENCLOSURE_CONTOURS) + len(inner):
            raise ValueError(f'The glyph has {glyph.numberOfContours} contours, expected {len(ENCLOSURE_CONTOURS) + len(inner)}')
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
        glyph_result = {'name': name, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                        'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                        'hmtx': list(after['hmtx'][name]), 'vmtx': list(after['vmtx'][name]),
                        'compiled_sha256': hashlib.sha256(glyph.compile(after['glyf'])).hexdigest()}
        frame, inner_part = recipe['components']
        frame_tf, inner_tf = Transform(*frame['transform']), Transform(*inner_part['transform'])
        gap = _distance(moved(enclosure, frame_tf), moved(wen, inner_tf))
        walls = cavity(enclosure)
        box = [v * frame_tf.xx for v in (walls[0], walls[1], walls[2], walls[3])]
        b = inner_part['bounds']
        clearance = min(b[0] - box[0], b[1] - box[1], box[2] - b[2], box[3] - b[3])
        if gap < MIN_PART_GAP or clearance < MIN_PART_GAP:
            raise ValueError(f'The 文 is too close to the enclosure: distance {gap:.1f}, clearance {clearance:.1f}')
        dot_gap = _distance(moved(dot, inner_tf), moved(enclosure, frame_tf))
        body_gap = _distance(moved(body, inner_tf), moved(enclosure, frame_tf))
        if abs(dot_gap - body_gap) > 0.05:
            raise ValueError(f'The 文 is not at equal clearance: dot {dot_gap:.2f}, body {body_gap:.2f}')
    # The dot, in the window fixed before the replacement: absent in the v1 backup, present in production.
    was, now = ink_probe(backup.read_bytes(), window), ink_probe(FONT0.read_bytes(), window)
    if was['ink_px2'] > PROBE['absent_up_to_px2'] or now['ink_px2'] < PROBE['present_from_px2']:
        raise ValueError(f'Dot probe: v1 {was["ink_px2"]} px2, production {now["ink_px2"]} px2')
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
        assert current['sha256'] == old['sha256'], f'{old["path"]} changed during the replacement'
        others.append(current)
    registry = json.loads((ROOT/'guji-preview-grid/src/pua-registry.json').read_text())
    entry = next(g for g in registry['glyphs'] if g['cp'] == 'E719')
    last = entry['history'][-1]
    if (entry['version'] != REVISION or last['operation'] != 'replace' or last['version'] != REVISION
            or last['results'][0]['sha256_after'] != sha(FONT0) or last['results'][0]['source'] != entry['source']
            or entry['font_versions']['guji-plane0.ttf'] != REVISION):
        raise ValueError('The registry does not record this replacement as it happened')
    if len(entry['history']) != 2 or entry['history'][0]['operation'] != 'insert':
        raise ValueError('The v1 history of E719 is not intact')
    for g in registry['glyphs']:
        if str(FONT0.relative_to(ROOT)) in g['fonts']:
            assert g['sha256_after'][FONT0.name] == sha(FONT0), f'stale plane0 hash on {g["cp"]}'
    committed = subprocess.check_output(['git', 'show', 'HEAD:kangxi-gold/annotations/0732.gj'], cwd=ROOT).decode('utf-8')
    if hashlib.sha256(committed.encode('utf-8')).hexdigest() != audit['annotation']['committed_sha256']:
        raise ValueError('The committed draft of page 732 changed since the v2 capture')
    ver = recipe['verification']
    result = {'checked_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
              'revision': REVISION, 'operation': last, 'final_font': facts(FONT0), 'final_glyph': glyph_result,
              'replaced_glyph_sha256': audit['v1_in_production']['glyph_sha256'],
              'preserved_glyphs': baseline['glyph_order'], 'all_other_glyphs_and_metrics_unchanged': True,
              'cmap_and_glyph_order_unchanged': True, 'advance_unchanged': True,
              'other_fonts': others,
              'wen_is_every_contour_inside_the_門': {'inside': list(inner), 'taken': list(recipe['components'][1]['contours']),
                                                     'glyph_contours': glyph.numberOfContours},
              'dot_probe': {'window_glyph_units': list(window), 'v1_backup_px2': was['ink_px2'], 'production_px2': now['ink_px2'],
                            'present_from_px2': PROBE['present_from_px2'], 'absent_up_to_px2': PROBE['absent_up_to_px2']},
              'component_distance_units': round(gap, 2), 'cavity_clearance_units': round(clearance, 2),
              'clearances_units': {'dot_to_top_bar': round(dot_gap, 2), 'body_to_wall_foot': round(body_gap, 2)},
              'component_boxes': {'enclosure_⿱⺊冂': [round(v, 2) for v in frame['bounds']], 'wen_文': [round(v, 2) for v in b]},
              'scales': {'common': [round(frame_tf.xx, 4), round(frame_tf.yy, 4)],
                         'wen_shift_native_units': [round((inner_tf.dx - frame_tf.dx) / frame_tf.xx, 2), round((inner_tf.dy - frame_tf.dy) / frame_tf.yy, 2)]},
              'structure': 'Enclosure composition at native sizes: the ⿱⺊冂 outline of 𠧜 with the 文 of 閔 (bar with crossing strokes, and its dot) centred across its cavity and at equal clearance vertically: the dot below the top bar, the right leg above the foot of the right wall.',
              'rebuild_matches_production': True, 'corruption_rejected': rejected,
              'registry_shared_hashes_match': True, 'registry_history_intact': True,
              'annotation': {**audit['annotation'], 'changed_by_this_revision': False},
              'rollback': {'to_v1': {'backup': str(backup.relative_to(ROOT)), 'sha256': baseline['sha256']},
                           'git_head_before': audit['rollback']['git_head'], 'font_git_blob_before': audit['rollback']['font_git_blob']}}
    record_path = OUT/f'patch-verification{SUFFIX}.json'
    if record_path.exists():
        commits = json.loads(record_path.read_text()).get('git_commits')
        if commits:
            result['git_commits'] = commits
    write(record_path, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--revision', type=int, default=REVISION, choices=(1, REVISION))
    args = parser.parse_args()
    if args.revision == 1:
        capture() if args.capture else verify()
    else:
        capture_v2() if args.capture else verify_v2()
