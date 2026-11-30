#!/usr/bin/env python3
"""Capture the U+23C9D baseline or verify its recorded insertion into guji-large.

The glyph is the guwen form of 冰 on @604. The station indexes that form as
K0000 (its own font has no glyph), but its detail record for 冰 writes the
form as U+23C9D, so this is a standard codepoint, not a PUA slot.

Source is the station's K0000 head SVG, placed through kangxi_font_patch.py
by the same-page anchor 冭 U+51AD. The adjacent headword 冰 is not a usable
anchor: the font enlarges small-print glyphs to its design box, so anchors
split into print-size classes (see the calibration below).
"""
import argparse
import hashlib
import json
import sqlite3
import struct
import subprocess
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import fontTools
import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

import kangxi_font_patch as kfp

from guji_pua_patch import repo_path

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / 'apps/guji-preview-grid/public/fonts'
LARGE = FONTS / 'guji-large.ttf'
BACKUPS = ROOT / 'var/unencoded/kangxi-unencoded/font-backups'
OUT = ROOT / 'docs/research/evidence/u23c9d'
FIGURES = ROOT / 'docs/research/figures/u23c9d'
SRC = ROOT / 'tools/fonts/sources/u23c9d-0604'
TARGET = SRC / 'target-0604-11-K0000.svg'
# Same-page encoded headwords in station order; 冭 is the headword right before 冰.
ANCHORS = {'51AB': 'anchor-0604-01-51AB.svg', '34C5': 'anchor-0604-02-34C5.svg',
           '51AC': 'anchor-0604-03-51AC.svg', '51AD': 'anchor-0604-09-51AD.svg',
           '51B0': 'anchor-0604-10-51B0.svg'}
PRIMARY = '51AD'
CROSS = '51AC'
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0604.jpg')
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/0000s/0604-11-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0x23C9D
NAME = 'u23C9D'
GATE = 0.15
BEFORE_SHA = '447a77da5078b9654499c954df651d821b7e1a284606022fa03eaa69d4f8f199'
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def now():
    return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')


def display(path):
    path = Path(path)
    for base, prefix in ((ROOT, ''), (Path.home(), '~/')):
        if path.is_relative_to(base):
            return prefix + str(path.relative_to(base))
    return str(path)


def resolve(label):
    path = Path(label).expanduser()
    return path if path.exists() else repo_path(path)


def ttc_face_count(path):
    with open(path, 'rb') as handle:
        head = handle.read(12)
    assert head[:4] == b'ttcf', f'{path} is not a collection'
    return struct.unpack('>I', head[8:12])[0]


def font_facts(path):
    """Coverage facts; a .ttc reports its faces separately."""
    path = Path(path)
    base = {'path': display(path), 'sha256': sha(path), 'bytes': path.stat().st_size}
    if path.suffix.lower() == '.ttc':
        faces = []
        for index in range(ttc_face_count(path)):
            with TTFont(path, fontNumber=index, lazy=True) as font:
                faces.append({'name': font['name'].getDebugName(1), 'covers_target': CP in font.getBestCmap()})
        return {**base, 'covers_target': any(f['covers_target'] for f in faces), 'faces': faces}
    with TTFont(path, lazy=True) as font:
        cmap = font.getBestCmap()
        order = font.getGlyphOrder()
        return {**base, 'cmap': len(cmap), 'glyph_order': len(order), 'num_glyphs': font['maxp'].numGlyphs,
                'covers_target': CP in cmap, 'target_glyph': cmap.get(CP),
                'unmapped_count': len(set(order) - set(cmap.values()))}


def backup_path():
    return BACKUPS / f'guji-large.ttf.{BEFORE_SHA}.ttf'


def site_records():
    db = sqlite3.connect(CRAWL_DB)
    columns = ('page', 'ord', 'page_seq', 'entry_no', 'k_code', 'codepoint', 'char', 'svg')
    out = {'page_chars': [dict(zip(columns, row)) for row in db.execute(
        f'SELECT {", ".join(columns)} FROM page_chars WHERE page=604 ORDER BY ord')]}
    for key, cp in (('headword_bing', 0x51B0), ('anchor_51AD', 0x51AD), ('anchor_51AC', 0x51AC)):
        row = db.execute('SELECT record_json, fetched_at FROM entries WHERE codepoint=?', (cp,)).fetchone()
        record = json.loads(row[0])
        out[key] = {k: record[k] for k in ('sword', 'unicode', 'guwen', 'radical', 'total_strokes', 'pinyin',
                                           'tongwen_edition', 'wuying_edition', 'pua_other', 'source')}
        out[key]['fetched_at'] = row[1]
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0] == 1
    db.close()
    return out


def unihan_identity():
    fields = {'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu', 'kMorohashi'),
              'Unihan_Variants.txt': ('kSemanticVariant',),
              'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource'),
              'Unihan_Readings.txt': ('kDefinition', 'kCantonese')}
    out = {}
    with zipfile.ZipFile(UNIHAN / 'Unihan.zip') as archive:
        for name, keys in fields.items():
            for line in archive.read(name).decode().splitlines():
                parts = line.split('\t')
                if len(parts) == 3 and parts[0] in ('U+23C9D', 'U+51B0') and parts[1] in keys:
                    out.setdefault(parts[0], {})[parts[1]] = parts[2]
    out['IDS'] = sorted({line.split('\t')[2] for path in UNIHAN.glob('IDS-UCS-Ext-B*.txt')
                         for line in path.read_text().splitlines() if line.startswith('U-00023C9D\t')})
    return out


def calibration(font_path):
    """Per-anchor affine (SVG units -> font units) and where it puts the target."""
    target = kfp.path_bounds(kfp.svg_path_d(str(TARGET)))
    rows = {}
    with TTFont(font_path, lazy=True) as font:
        cmap = font.getBestCmap()
        for key, svg in ANCHORS.items():
            bounds = kfp.path_bounds(kfp.svg_path_d(str(SRC / svg)))
            s, tx, ty = kfp.calibrate(font, int(key, 16), str(SRC / svg))
            glyph = font['glyf'][cmap[int(key, 16)]]
            box = (glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax)
            rows[key] = {'char': chr(int(key, 16)), 'svg': svg, 'svg_sha256': sha(SRC / svg),
                         'svg_wh': [round(bounds[2] - bounds[0]), round(bounds[3] - bounds[1])],
                         'font_bbox': list(box),
                         'font_wh': [box[2] - box[0], box[3] - box[1]],
                         'scale_x': round((box[2] - box[0]) / (bounds[2] - bounds[0]), 4),
                         'scale_y': round((box[3] - box[1]) / (bounds[3] - bounds[1]), 4),
                         'scale': round(s, 4), 'translate': [round(tx, 2), round(ty, 2)],
                         'target_bbox_if_used': [round(s * v + o) for v, o in zip(target, (tx, ty, tx, ty))]}
    return rows, [round(v, 1) for v in target]


def ncc(img, tpl):
    """Normalized cross correlation of a zero-mean template over img (FFT)."""
    t = tpl - tpl.mean()
    th, tw = t.shape
    H, W = img.shape
    shape = (H + th, W + tw)
    F = np.fft.rfft2(img, shape)
    T = np.fft.rfft2(t[::-1, ::-1], shape)
    O = np.fft.rfft2(np.ones(t.shape)[::-1, ::-1], shape)
    window = (slice(th - 1, H), slice(tw - 1, W))
    corr = np.fft.irfft2(F * T, shape)[window]
    s1 = np.fft.irfft2(F * O, shape)[window]
    s2 = np.fft.irfft2(np.fft.rfft2(img ** 2, shape) * O, shape)[window]
    return corr / (np.sqrt(np.maximum(s2 - s1 ** 2 / t.size, 1e-9)) * np.sqrt((t ** 2).sum()))


def print_measure():
    """Match each SVG to the page scan at 0.1 px/unit and measure the printed ink."""
    page = np.asarray(Image.open(PAGE).convert('L'), dtype=np.float64)
    hp = np.clip(ndimage.gaussian_filter(page, 18) - page, 0, 255)  # ink-positive, stain removed
    rows = []
    for key, svg in [*ANCHORS.items(), ('23C9D', TARGET.name)]:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / 'tpl.png'
            subprocess.run(['rsvg-convert', '-w', '128', '-h', '128', '--background-color=white',
                            str(SRC / svg), '-o', str(png)], check=True)
            tpl = 255 - np.asarray(Image.open(png).convert('L'), dtype=np.float64)
        ys, xs = np.nonzero(tpl > 96)
        c = ncc(hp, tpl)
        y, x = np.unravel_index(np.argmax(c), c.shape)
        win = hp[y - 6:y + 134, x - 6:x + 134]
        mask = ndimage.binary_opening(win > np.percentile(win, 90) * 0.5)
        labels, _ = ndimage.label(mask)
        seeds = np.unique(labels[6 + ys, 6 + xs])
        iy, ix = np.nonzero(np.isin(labels, seeds[seeds > 0]))
        rows.append({'codepoint': f'U+{key}', 'char': chr(int(key, 16)), 'svg': svg,
                     'ncc_peak': round(float(c[y, x]), 4), 'match_xy': [int(x - 6), int(y - 6)],
                     'svg_ink_wh': [int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
                     'print_ink_wh': [int(ix.max() - ix.min() + 1), int(iy.max() - iy.min() + 1)]})
    return rows


def render(path, text, size=200):
    img = Image.new('L', (256, 256), 255)
    ImageDraw.Draw(img).text((128, 128), text, font=ImageFont.truetype(str(path), size), fill=0, anchor='mm')
    return img


def normalized(img):
    """Ink cropped to its bbox and fitted into a 192 px box (aspect kept)."""
    ys, xs = np.nonzero(np.asarray(img) < 128)
    sub = img.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    scale = 176 / max(sub.size)
    sub = sub.resize((max(1, round(sub.width * scale)), max(1, round(sub.height * scale))), Image.LANCZOS)
    out = Image.new('L', (192, 192), 255)
    out.paste(sub, ((192 - sub.width) // 2, (192 - sub.height) // 2))
    return out


def strip(panels, labels):
    sheet = Image.new('L', (len(panels) * 232 + 16, 236), 255)
    draw = ImageDraw.Draw(sheet)
    for i, (img, label) in enumerate(zip(panels, labels)):
        sheet.paste(img, (16 + i * 232, 12))
        draw.text((112 + i * 232, 212), label, fill=0, anchor='mt')
    return sheet


def lineup(target_font, label):
    """The target next to its same-page family from guji-large, same size and baseline."""
    size, cell, base = 200, 300, 250
    family = ImageFont.truetype(str(backup_path()), size)
    target = ImageFont.truetype(str(target_font), size)
    img = Image.new('L', (cell * 4, 340), 255)
    draw = ImageDraw.Draw(img)
    for i, (char, face) in enumerate([('冭', family), ('冬', family), (chr(CP), target), ('冰', family)]):
        x = i * cell + (cell - size) // 2
        draw.rectangle((x, base - size * 0.88, x + size, base + size * 0.12), outline=215)  # em box
        draw.line((i * cell, base, i * cell + cell, base), fill=170)  # baseline
        draw.text((x, base), char, font=face, fill=0, anchor='ls')
    img.crop((0, 20, img.width, 320)).save(FIGURES / f'lineup-{label}.png')


def page_context():
    box = (120, 960, 330, 1450)
    im = Image.open(PAGE).convert('RGB').crop(box)
    draw = ImageDraw.Draw(im)
    draw.rectangle((194 - box[0] - 6, 1323 - box[1] - 6, 302 - box[0] + 6, 1426 - box[1] + 6), outline='#c43b32', width=2)
    im.resize((im.width * 2, im.height * 2), Image.LANCZOS).save(FIGURES / 'page-context.png')


def annotation_now():
    """The page annotation and whether git tracks it (it was an untracked draft at capture)."""
    path = ROOT / 'datasets/kangxi-gold/annotations/0604.gj'
    rel = str(path.relative_to(ROOT))
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', rel], cwd=ROOT, capture_output=True).returncode == 0
    return {'path': rel, 'sha256': sha(path), 'tracked': tracked,
            'head_blob': subprocess.check_output(['git', 'rev-parse', f'HEAD:{rel}'], cwd=ROOT, text=True).strip() if tracked else None,
            'target_occurrences': path.read_text().count(chr(CP))}


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    FIGURES.mkdir(parents=True, exist_ok=True)
    large = font_facts(LARGE)
    assert not large['covers_target'] and large['sha256'] == BEFORE_SHA, 'unexpected guji-large baseline'
    assert sha(backup_path()) == BEFORE_SHA, 'hash-named backup of the pre-patch font is missing'
    assert sha(SERVED) == sha(TARGET), 'served copy differs from the frozen target SVG'
    anchors, target_bbox = calibration(LARGE)
    annotation = annotation_now()
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': 'U+23C9D 𣲝 补录前的身份、字体覆盖与校准快照（查询动因：用户问大字字体是否含该字；@604 冰字头的古文写法）',
        'identity': {
            'char': '𣲝', 'codepoint': 'U+23C9D', 'unicode_status': 'standard-codepoint-confirmed',
            'page': 604, 'site_headword': '0000s/0604-11-K0000.svg',
            'station_index': 'K0000（无 entry_no，站方自家字体无此字形）；其前一字头 冰 U+51B0 为 0604-10-01258',
            'station_detail_guwen': '站方 冰 词条 record_json 的 guwen 字段本身写作 U+23C9D（见 site_records.headword_bing）',
            'unihan': unihan_identity(),
            'conclusion': 'Unihan kSemanticVariant U+51B0<kKangXi:TZ>、kKangXi 0131.250 紧随 冰 的 0131.240（ tongwen 第 131 页＝站点 @604 ）；kRSUnicode 85.4、kTotalStrokes 7、kCantonese bing1、kDefinition "ice; ice-cold"；CHISE IDS ⿰仌水。站方详情元数据、Unihan 与原图刻形（page-context.png）三者一致。'},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGE), 'page_sha256': sha(PAGE)},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，上列字体全缺，补前落系统回退（豆腐块）',
            'headword_strip': 'GujiLarge 判缺后改显站点 SVG 图片（/dataset/head-svg/0000s/0604-11-K0000.svg）',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane2，补前显示 plane2 的宋体形'},
        'calibration': {
            'method': 'kangxi_font_patch.calibrate：锚字字形 bbox × 锚字 SVG bbox 对齐求统一 scale；print_measure 把各 SVG 以 0.1 px/单位渲染后与原页扫描做归一化互相关定位，再量墨迹框',
            'anchors': anchors, 'target_svg_bbox': target_bbox, 'print_measure': print_measure(),
            'conclusion': 'SVG 坐标系与原刻一致：六个字全部一次命中，SVG 尺寸与原刻墨迹尺寸逐一吻合。原刻 冭／冬／𣲝 同档（约 113×109、112×107、111×103 px），冰／㓅 刻得较小（94×101、90×87），而字体把小字放大到统一设计框（锚 冰 0.9500、㓅 0.9679 对 冭 0.7765、冬 0.7799）。目标与 冭／冬 同档，故取 冭 为主锚、冬 为交叉验证（互差 0.4%）；若锚 冰 则宽 1054 超出 em 框且左旁距为负。'},
        'annotation': {**annotation, 'note': '正文已是 #𣲝；本次不改 .gj'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context()
    strip([normalized(kfp.rasterize_svg(str(TARGET))),
           normalized(render(FONTS / 'guji-plane2.ttf', chr(CP))),
           normalized(render(Path.home() / 'Library/Fonts/HanaMinB.ttf', chr(CP)))],
          ['site SVG', 'guji-plane2', 'HanaMinB']).save(FIGURES / 'comparison-before.png')
    lineup(FONTS / 'guji-plane2.ttf', 'before')
    print('Captured identity, coverage and calibration baseline')


def protection(before_path, after_path):
    """Everything except the appended glyph must be byte-identical."""
    with TTFont(before_path, lazy=False) as f0, TTFont(after_path, lazy=False) as f1:
        o0, o1 = f0.getGlyphOrder(), f1.getGlyphOrder()
        assert o1[-1] == NAME and o1[:-1] == o0, 'glyphOrder changed beyond the append'
        g0, g1 = f0['glyf'], f1['glyf']
        for name in o0:
            assert g0[name].compile(g0) == g1[name].compile(g1), f'outline changed: {name}'
        m0, m1 = f0['hmtx'].metrics, f1['hmtx'].metrics
        assert len(m1) == len(m0) + 1 and all(m1[n] == v for n, v in m0.items()), 'hmtx changed'
        c0, c1 = f0.getBestCmap(), f1.getBestCmap()
        assert all(c1[c] == n for c, n in c0.items()) and set(c1) - set(c0) == {CP}, 'cmap changed'
        assert len(f0['cmap'].tables) == len(f1['cmap'].tables)
        subs = [[t0.platformID, t0.platEncID, t0.format, len(t0.cmap), len(t1.cmap), CP in getattr(t1, 'cmap', {})]
                for t0, t1 in zip(f0['cmap'].tables, f1['cmap'].tables)]
        assert f1['maxp'].numGlyphs == len(o1)
        head0, head1 = f0['head'], f1['head']
        return {'glyphs_preserved': len(o0), 'hmtx_preserved': True, 'cmap_preserved': True,
                'cmap_before': len(c0), 'cmap_after': len(c1),
                'glyph_order_before': len(o0), 'glyph_order_after': len(o1), 'num_glyphs_maxp': f1['maxp'].numGlyphs,
                'hhea_number_of_h_metrics': [f0['hhea'].numberOfHMetrics, f1['hhea'].numberOfHMetrics],
                'hhea_advance_width_max': [f0['hhea'].advanceWidthMax, f1['hhea'].advanceWidthMax],
                'has_vmtx': 'vmtx' in f1, 'upem': f1['head'].unitsPerEm,
                'tables_before': sorted(f0.keys()), 'tables_after': sorted(f1.keys()),
                'cmap_subtables': [{'subtable': s[:3], 'before': s[3], 'after': s[4], 'has_target': s[5]} for s in subs],
                'head_field_changes': {k: [getattr(head0, k), getattr(head1, k)] for k in ('checkSumAdjustment', 'modified')
                                       if getattr(head0, k) != getattr(head1, k)},
                'x_min_max': [f1['head'].xMin, f1['head'].yMin, f1['head'].xMax, f1['head'].yMax]}


def table_diff(a_path, b_path):
    """Tags whose compiled bytes differ between two fonts."""
    with TTFont(a_path, recalcTimestamp=False, lazy=True) as a, TTFont(b_path, recalcTimestamp=False, lazy=True) as b:
        assert sorted(a.reader.keys()) == sorted(b.reader.keys()), 'table set differs'
        return sorted(tag for tag in b.reader.keys() if a.reader[tag] != b.reader[tag])


def replay(directory):
    """Re-run the same tool path on the backup and compare compiled tables with production."""
    copy = Path(directory) / 'guji-large.ttf'
    copy.write_bytes(backup_path().read_bytes())
    args = argparse.Namespace(cp=CP, svg=str(TARGET), anchor_svg=str(SRC / ANCHORS[PRIMARY]),
                              anchor_cp=int(PRIMARY, 16), gate=GATE)
    result = kfp.patch_font(str(copy), args)
    differing = table_diff(copy, LARGE)
    with TTFont(copy, lazy=True) as a, TTFont(LARGE, lazy=True) as b:
        tags = sorted(a.reader.keys())
        head = {k: [getattr(a['head'], k), getattr(b['head'], k)] for k in ('checkSumAdjustment', 'modified')}
    assert set(differing) <= {'head'}, f'unexpected replay difference: {differing}'
    return {'method': '对补前哈希备份的临时副本重放 kangxi_font_patch.patch_font（同一函数路径、含验证闸），逐表比较编译字节',
            'chamfer_replay': result['chamfer'], 'scale_replay': result['scale'],
            'bbox_replay': result['bbox'], 'bytes_replay': copy.stat().st_size, 'sha256_replay': sha(copy),
            'tables_byte_identical': [t for t in tags if t not in differing],
            'differing_tables': differing, 'head_field_changes_replay_vs_production': head,
            'whole_file_sha256_identical': sha(copy) == sha(LARGE)}


def verify():
    audit = json.loads((OUT / 'audit.json').read_text())
    assert sha(backup_path()) == audit['fonts_before'][0]['sha256'] == BEFORE_SHA, 'Backup differs from the captured baseline'
    final = font_facts(LARGE)
    assert final['covers_target'] and final['target_glyph'] == NAME, 'target glyph not in production font'
    FIGURES.mkdir(parents=True, exist_ok=True)
    with TTFont(LARGE, lazy=True) as font:
        glyph = font['glyf'][NAME]
        cmap = font.getBestCmap()
        glyph_result = {'name': NAME, 'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                        'bbox': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                        'width_height': [glyph.xMax - glyph.xMin, glyph.yMax - glyph.yMin],
                        'hmtx': list(font['hmtx'][NAME]),
                        'family_hmtx': {f'U+{cp:04X}': list(font['hmtx'][cmap[cp]]) for cp in (0x51AB, 0x34C5, 0x51AC, 0x51AD, 0x51B0)},
                        'compiled_sha256': hashlib.sha256(glyph.compile(font['glyf'])).hexdigest()}
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F)}
    assert all(retained.values()), f'earlier inserts not retained: {retained}'
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    chamfer = lambda other: round(kfp.chamfer(reference, kfp.norm_ink(other)), 3)  # noqa: E731
    anchor_svg = SRC / ANCHORS[PRIMARY]
    anchor_score = round(kfp.chamfer(kfp.norm_ink(kfp.rasterize_svg(str(anchor_svg))),
                                     kfp.norm_ink(render(LARGE, chr(int(PRIMARY, 16))))), 3)
    cross = audit['calibration']['anchors'][CROSS]
    primary = audit['calibration']['anchors'][PRIMARY]
    with tempfile.TemporaryDirectory() as directory:
        replayed = replay(directory)
    others = []
    for old in audit['fonts_before'][1:]:
        current = font_facts(resolve(old['path']))
        assert current['sha256'] == old['sha256'], f"{old['path']} changed since capture"
        assert current['covers_target'] == old['covers_target'], f"coverage of {old['path']} changed"
        others.append({'path': old['path'], 'sha256_unchanged_since_capture': True,
                       'covers_target': current['covers_target']})
    result = {
        'checked_at': now(),
        'command': ('python3 tools/fonts/kangxi_font_patch.py --font apps/guji-preview-grid/public/fonts/guji-large.ttf '
                    f'--svg {display(TARGET)} --cp 23C9D --anchor-svg {display(anchor_svg)} --anchor-cp 51AD'),
        'tool': 'tools/fonts/kangxi_font_patch.py（HEAD 版本；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': '23C9D',
                 'anchor_svg': display(anchor_svg), 'anchor_sha256': sha(anchor_svg), 'anchor_cp': PRIMARY, 'gate': GATE},
        'anchor_choice': f'冭 U+{PRIMARY}：@604 紧邻 冰 之前一字头，与目标在原刻同档（audit.json calibration）；'
                         f'冬 U+{CROSS} 交叉验证 scale {cross["scale"]}（互差 {abs(cross["scale"] - primary["scale"]) / primary["scale"]:.1%}）',
        'result': {'glyph': glyph_result, 'scale': primary['scale'], 'translate': primary['translate'],
                   'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_anchor_same_method': anchor_score, 'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；参考值＝锚字 冭 的 SVG 对其字体字形同法得分，以及先例 U+2023F 0.033、U+2BD6E 0.029',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': '无。0604.gj 正文已是 #𣲝（U+23C9D），本次不改 .gj；采集时为未跟踪草稿，其后由用户的页面批次入库（见 annotation_now）',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': '001018-2bd6e-2e85-2023f-23c9d',
        'visual': {'comparison': 'figures/u23c9d/comparison.png：站方 SVG / 补录后 guji-large / plane2',
                   'lineup': 'figures/u23c9d/lineup-before.png 与 lineup-after.png：冭、冬、𣲝、冰 同字号同基线，补前目标位由 plane2 顶替',
                   'page_context': 'figures/u23c9d/page-context.png：原页扫描中的 冰 字头与古文字形（红框）'},
        'rollback': audit['rollback'],
    }
    record = OUT / 'patch-verification.json'
    if record.exists():
        for key in ('git_commits', 'engineering_regression', 'browser'):
            value = json.loads(record.read_text()).get(key)
            if value is not None:
                result[key] = value
    write(record, result)
    strip([normalized(kfp.rasterize_svg(str(TARGET))), normalized(render(LARGE, chr(CP))),
           normalized(render(FONTS / 'guji-plane2.ttf', chr(CP)))],
          ['site SVG', 'guji-large (patched)', 'guji-plane2']).save(FIGURES / 'comparison.png')
    lineup(LARGE, 'after')
    print(json.dumps({k: result[k] for k in ('result', 'tables_changed_by_insert', 'dry_run_replay')}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    opts = parser.parse_args()
    capture() if opts.capture else verify()
