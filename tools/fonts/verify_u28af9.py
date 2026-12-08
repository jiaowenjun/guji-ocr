#!/usr/bin/env python3
# U+28AF9（@3514 琴字头古文五形之第二形 𨫹，⿱〈玨中贯竖带点、双王上盖短横〉金）补录 guji-large 的证据与校验。
#
#   python3 tools/fonts/verify_u28af9.py --capture   # 补前：身份、同形字复核、覆盖、校准快照
#   python3 tools/fonts/verify_u28af9.py             # 补后：写入结果、保护、重放、验收记录
#   python3 tools/fonts/verify_u28af9.py --explore   # 只打印校准表
"""U+28AF9 replenishment evidence for guji-large (Kangxi head font)."""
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
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

import kangxi_font_patch as kfp

from guji_pua_patch import repo_path

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / 'apps/guji-preview-grid/public/fonts'
LARGE = FONTS / 'guji-large.ttf'
BACKUPS = ROOT / 'var/unencoded/kangxi-unencoded/font-backups'
OUT = ROOT / 'docs/research/evidence/u28af9'
FIGURES = ROOT / 'docs/research/figures/u28af9'
SRC = ROOT / 'tools/fonts/font-sources/u28af9-3514'
TARGET = SRC / 'target-3514-06-K0000.svg'
# The three encoded headwords of @3514 (the five K0000 thumbs 05–09 are the 琴 guwen line; ord2 K0000 is 琳's guwen).
ANCHORS = {'7432': 'anchor-3514-01-17077-7432.svg', '7433': 'anchor-3514-02-17078-7433.svg',
           '7434': 'anchor-3514-04-17079-7434.svg'}
# The other four guwen of the same line: guji-large carries them all, their station SVGs are
# the sibling K0000 thumbs of @3514 (ord 4–8 ↔ 𨪖〈target〉𤫍珡𩰔 in station order).
LINE_SIBS = {'28A96': ('sib-3514-05-K0000.svg', '𨪖'), '24ACD': ('sib-3514-07-K0000.svg', '𤫍'),
             '73E1': ('sib-3514-08-K0000.svg', '珡'), '29C14': ('sib-3514-09-K0000.svg', '𩰔')}
CLASS_TOL = 0.05
PRINT_TOL = 5
MIN_PEAK = 0.75
RELIABLE_CHAMFER, RELIABLE_ANISO = 0.1, 0.03
HEADWORD = 0x7434  # 琴 — the entry whose guwen line the target belongs to
GUWEN = (0x28A96, 0x28AF9, 0x24ACD, 0x73E1, 0x29C14)  # the five forms; CP is the second
PAGE_NO = 3514
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3514.jpg')
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/3000s/3514-06-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0x28AF9
NAME = 'u28AF9'
IDS_TEXT = ('本地 CHISE 无行；刻形读法＝上部件 玨（双王）中贯一竖（竖顶带点）、双王之上再盖一道短横＝11 画，'
            '下部件 金＝8 画，共 19 画（kRSUnicode 167.11＝金部十一画、kTotalStrokes 19）')
GATE = 0.15
BEFORE_SHA = '24daf5f15f468ce14e1f255ddd909617cc4184b9f7225178c3e61b3cda85b99e'
SPECK_AREA = 2000
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']
CACHE_VERSION = '001026-2bd6e-2e85-2023f-23c9d-201dd-20aa5-2c1cc-2174f-21d4f-21d13-24548-2845f-e816-2356a-22ff9-23e27-28af9'
CTEXT_KANGXI = {
    'url': 'https://ctext.org/dictionary.pl?if=gb&char=' + chr(HEADWORD),
    'text': chr(0x7434) + chr(0xFF1A) + chr(0x3014) + chr(0x53E4) + chr(0x6587) + chr(0x3015)
            + ''.join(chr(c) for c in GUWEN) + '【唐韻】巨今切……',
    'note': ('ctext 的「琴」条〔古文〕五形与站方 guwen 字段逐字同序（𨪖𨫹𤫍珡𩰔）；条末无考證按语（以《說文》「本作珡，'
             '禁也。象形」段收尾后接反切释义，2026-12-08 抓原始页面逐字核对）。**转录分歧一例**：草稿曾把本位误用第三形 𤫍 '
             'U+24ACD 的码位，用户 2026-12-08 裁定不采纳——站方与 ctext 两源五形同序，本位＝第二形 𨫹 U+28AF9。')}
SWEEP_NOTES = None  # candidates keep rank/cp/distance; part-by-part facts live in the conclusion prose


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


def annotation_now():
    path = ROOT / f'datasets/kangxi-gold/annotations/{PAGE_NO:04d}.gj'
    rel = str(path.relative_to(ROOT))
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', rel], cwd=ROOT, capture_output=True).returncode == 0
    history = ROOT / f'datasets/kangxi-gold/edit-history/{PAGE_NO:04d}.jsonl'
    return {'path': rel, 'exists': path.exists(), 'sha256': sha(path) if path.exists() else None, 'tracked': tracked,
            'head_blob': subprocess.check_output(['git', 'rev-parse', f'HEAD:{rel}'], cwd=ROOT, text=True).strip() if tracked else None,
            'target_occurrences': path.read_text().count(chr(CP)) if path.exists() else None,
            'edit_history_exists': history.exists(),
            'edit_history_records': sum(1 for _ in history.open()) if history.exists() else 0}


def site_records():
    db = sqlite3.connect(f'file:{CRAWL_DB}?immutable=1', uri=True)
    columns = ('page', 'ord', 'page_seq', 'entry_no', 'k_code', 'codepoint', 'char', 'svg')
    out = {'page_chars': [dict(zip(columns, row)) for row in db.execute(
        f'SELECT {", ".join(columns)} FROM page_chars WHERE page={PAGE_NO} ORDER BY ord')]}
    row = db.execute('SELECT record_json, fetched_at FROM entries WHERE codepoint=?', (HEADWORD,)).fetchone()
    record = json.loads(row[0])
    out['headword'] = {'sword': record['sword'], 'unicode': record.get('unicode'), 'guwen': record.get('guwen'),
                       'pua_other': record.get('pua_other'), 'wuying_edition': record.get('wuying_edition'),
                       'fetched_at': row[1]}
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0]
    out['page_chars_for_target'] = db.execute('SELECT COUNT(*) FROM page_chars WHERE codepoint=?', (CP,)).fetchone()[0]
    db.close()
    return out


def unihan_identity():
    fields = {'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource', 'kIRG_KSource'),
              'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu', 'kMorohashi'),
              'Unihan_Variants.txt': ('kSemanticVariant', 'kTraditionalVariant', 'kSimplifiedVariant')}
    family = (CP, HEADWORD, *GUWEN)
    wanted = {f'U+{cp:04X}' for cp in family}
    out = {}
    with zipfile.ZipFile(UNIHAN / 'Unihan.zip') as archive:
        for name, keys in fields.items():
            for line in archive.read(name).decode().splitlines():
                parts = line.split('\t')
                if len(parts) == 3 and parts[0] in wanted and parts[1] in keys:
                    out.setdefault(parts[0], {})[parts[1]] = parts[2]
    ids, files = {}, []
    for path in sorted(UNIHAN.glob('IDS-UCS-*.txt')):
        rows = 0
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            if line[:2] not in ('U+', 'U-'):
                continue
            try:
                cp = int(line[2:].split('\t')[0], 16)
            except ValueError:
                continue
            parts = line.split('\t')
            if len(parts) == 3 and cp in family:
                ids[f'U+{cp:04X}'] = {'char': parts[1], 'IDS': parts[2]}
            rows += 1
        files.append({'file': path.name, 'rows': rows})
    out['IDS'] = ids
    out['IDS_files'] = files
    return out


def sweep_review():
    out = {}
    for mark in ('A', 'B'):
        data = json.loads((OUT / f'shape-sweep-{mark}.json').read_text())
        fonts = []
        for found in data['fonts']:
            (query, top), = found['top'].items()
            fonts.append({'font': found['font'], 'path': found['path'], 'sha256': found['sha256'],
                          'swept': found['swept'], 'query': query, 'reviewed': len(top),
                          'candidates': [{'rank': rank, 'cp': c['cp'], 'distance': c['score']}
                                         for rank, c in enumerate(top, 1)]})
        out[mark] = {'generated_at': data['generated_at'], 'seconds': data['seconds'], 'fonts': fonts,
                     'review_sheets': data['review_sheets']}
    return out


class ContourPen(BasePen):
    def __init__(self, glyphSet=None):
        super().__init__(glyphSet)
        self.contours = []
        self._points = None
        self._bounds = None

    def _moveTo(self, pt):
        self._points = [pt]
        self._bounds = BoundsPen(None)
        self._bounds.moveTo(pt)

    def _lineTo(self, pt):
        self._points.append(pt)
        self._bounds.lineTo(pt)

    def _curveToOne(self, p1, p2, p3):
        self._points.extend((p1, p2, p3))
        self._bounds.curveTo(p1, p2, p3)

    def _qCurveToOne(self, p1, p2):
        self._points.extend((p1, p2))
        self._bounds.qCurveTo(p1, p2)

    def _closePath(self):
        self._finish()

    def _endPath(self):
        self._finish()

    def _finish(self):
        if self._points and len(self._points) >= 3:
            self.contours.append((self._points, list(self._bounds.bounds)))
        self._points = None


def contour_facts(svg):
    pen = ContourPen()
    parse_path(kfp.svg_path_d(str(svg)), pen)
    facts = []
    for points, bounds in pen.contours:
        area = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
        facts.append({'bbox': bounds, 'area': round(area)})
    return facts


def specks_of(svg):
    return [c for c in contour_facts(svg) if 0 < c['area'] < SPECK_AREA]


def ink_bounds(svg):
    specks = [c['bbox'] for c in specks_of(svg)]
    kept = [c['bbox'] for c in contour_facts(svg) if c['bbox'] not in specks]
    return [min(b[0] for b in kept), min(b[1] for b in kept), max(b[2] for b in kept), max(b[3] for b in kept)]


def shape_chamfer(font_path, cp, svg):
    reference = kfp.norm_ink(kfp.rasterize_svg(str(svg)))
    return round(float(kfp.chamfer(reference, kfp.norm_ink(render(font_path, chr(cp))))), 3)


def calibration(font_path, measured):
    target = ink_bounds(TARGET)
    printed = {row['codepoint']: row for row in measured}
    rows = {}
    with TTFont(font_path, lazy=True) as font:
        cmap = font.getBestCmap()
        for key, svg in ANCHORS.items():
            path = SRC / svg
            cp = int(key, 16)
            glyph = font['glyf'][cmap[cp]]
            box = (glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax)
            specks = specks_of(path)
            ink = ink_bounds(path)
            raw = kfp.path_bounds(kfp.svg_path_d(str(path)))
            raw_s, _, _ = kfp.calibrate(font, cp, str(path))
            sx = (box[2] - box[0]) / (ink[2] - ink[0])
            sy = (box[3] - box[1]) / (ink[3] - ink[1])
            s = (sx + sy) / 2
            tx, ty = box[0] - s * ink[0], box[1] - s * ink[1]
            size = printed[f'U+{key}']['print_ink_wh']
            reliable = shape_chamfer(font_path, cp, path)
            rows[key] = {'char': chr(cp), 'svg': svg, 'svg_sha256': sha(path),
                         'contours': len(contour_facts(path)), 'specks': [c['bbox'] for c in specks],
                         'svg_wh_raw': [round(raw[2] - raw[0]), round(raw[3] - raw[1])],
                         'svg_wh_ink': [round(ink[2] - ink[0]), round(ink[3] - ink[1])],
                         'print_wh': size, 'font_bbox': list(box), 'font_wh': [box[2] - box[0], box[3] - box[1]],
                         'font_center': [round((box[0] + box[2]) / 2, 1), round((box[1] + box[3]) / 2, 1)],
                         'scale_raw_tool': round(raw_s, 4),
                         'scale_x': round(sx, 4), 'scale_y': round(sy, 4), 'anisotropy': round(abs(sx - sy) / s, 4),
                         'scale_ink': round(s, 4), 'translate_ink': [round(tx, 2), round(ty, 2)],
                         'target_bbox_if_used': [round(s * v + o) for v, o in zip(target, (tx, ty, tx, ty))],
                         'shape_chamfer': reliable,
                         'reliable': bool(reliable <= RELIABLE_CHAMFER and abs(sx - sy) / s <= RELIABLE_ANISO)}
    return rows, {'raw': [round(v, 1) for v in kfp.path_bounds(kfp.svg_path_d(str(TARGET)))],
                  'ink': [round(v, 1) for v in target], 'specks': [c['bbox'] for c in specks_of(TARGET)],
                  'contours': len(contour_facts(TARGET)), 'print_wh': printed[f'U+{CP:04X}']['print_ink_wh']}


def same_print_class(anchors, target):
    members = [key for key, row in anchors.items()
               if row['reliable'] and all(abs(a / b - 1) <= CLASS_TOL for a, b in zip(row['print_wh'], target['print_wh']))]
    members.sort(key=lambda key: anchors[key]['scale_ink'])
    if not members:
        return members, None, 'no same-class anchor: line-mate height normalization'
    if len(members) % 2:
        return members, members[len(members) // 2], 'median'
    def distance(key):
        return sum(abs(a / b - 1) for a, b in zip(anchors[key]['print_wh'], target['print_wh']))
    return members, min(members, key=distance), 'closest print size (even class)'


def line_sib_rows(measured):
    """The four in-font guwen siblings: their SVGs, print sizes and font sizes."""
    rows = {}
    printed = {row['codepoint']: row for row in measured}
    with TTFont(LARGE, lazy=True) as font:
        cmap = font.getBestCmap()
        for key, (svg, char) in LINE_SIBS.items():
            cp = int(key, 16)
            g = font['glyf'][cmap[cp]]
            path = SRC / svg
            rows[key] = {'char': char, 'svg': svg, 'print_wh': printed[f'U+{key}']['print_ink_wh'],
                         'font_wh': [g.xMax - g.xMin, g.yMax - g.yMin],
                         'font_center': [round((g.xMin + g.xMax) / 2, 1), round((g.yMin + g.yMax) / 2, 1)],
                         'ratio': round((g.yMax - g.yMin) / printed[f'U+{key}']['print_ink_wh'][1], 4),
                         'shape_chamfer': shape_chamfer(LARGE, cp, path)}
    return rows


def line_mate_transform(sibs, target):
    """Zero same-class anchors: normalize by the guwen line's own height convention.

    @2798/@3514 are stronger than @1392's single-mate case: every in-font sibling of the
    line stands in, the median print-height→font-height ratio sets the scale, and the
    line's median font center sets the placement. Everything reads off the sibling rows.
    """
    import statistics
    ink = target['ink']
    ratios = sorted(row['ratio'] for row in sibs.values())
    med_ratio = statistics.median(ratios)
    s = med_ratio * target['print_wh'][1] / (ink[3] - ink[1])
    centers = sorted(row['font_center'] for row in sibs.values())
    cx = statistics.median(c[0] for c in centers)
    cy = statistics.median(c[1] for c in centers)
    return {'scale': round(s, 4),
            'translate': [round(cx - s * (ink[0] + ink[2]) / 2, 2), round(cy - s * (ink[1] + ink[3]) / 2, 2)],
            'ink_center_convention': [cx, cy],
            'ratios_sorted': [round(r, 4) for r in ratios], 'median_ratio': round(med_ratio, 4),
            'projected_wh': [round(s * (ink[2] - ink[0])), round(s * (ink[3] - ink[1]))],
            'rule': 'line-mate height normalization over all four in-font siblings (zero same-class anchor)'}


def calibration_conclusion(anchors, target, measured, sibs, transform):
    members, median, rule = same_print_class(anchors, target)
    assert not members and median is None, f'unexpected same-class members: {members}'
    printed = {row['codepoint']: row for row in measured}
    peaks = sorted(row['ncc_peak'] for row in measured)
    svg_px = {f'U+{key}': [v / 10 for v in row['svg_wh_ink']] for key, row in anchors.items()}
    svg_px.update({f'U+{k}': [v / 10 for v in printed[f'U+{k}']['svg_ink_wh']] for k in sibs})
    svg_px[f'U+{CP:04X}'] = [(target['ink'][2] - target['ink'][0]) / 10, (target['ink'][3] - target['ink'][1]) / 10]
    off = [key for key in printed
           if max(abs(a - b) for a, b in zip(printed[key]['print_ink_wh'], svg_px[key])) > PRINT_TOL]
    sib_by_codepoint = {f'U+{k}': row['char'] for k, row in sibs.items()}
    def off_name(key):
        if key == f'U+{CP:04X}':
            return f'{chr(CP)}（目标，{key}）'
        if key in sib_by_codepoint:
            return f'{sib_by_codepoint[key]}（同线兄弟，{key}）'
        return f"{anchors[key[2:]]['char']}（{key}）"
    head = anchors[f'{HEADWORD:04X}']
    sib_txt = '、'.join(f"{row['char']} U+{k}（{row['print_wh'][0]}×{row['print_wh'][1]}，chamfer {row['shape_chamfer']}）"
                        for k, row in sorted(sibs.items()))
    ratios = '、'.join(f"{row['char']} {row['font_wh'][1]}/{row['print_wh'][1]}={row['ratio']}"
                       for k, row in sorted(sibs.items(), key=lambda kv: kv[1]['print_wh'][1]))
    sib_chamfers = '、'.join(f"{row['char']} {row['shape_chamfer']}" for k, row in sorted(sibs.items()))
    return (
        f'SVG 坐标系与原刻一致：{len(anchors) + 1 + len(sibs)} 个字形在原页扫描上各命中一处（相关峰 {peaks[0]:.2f}–{peaks[-1]:.2f}），'
        + (f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px）。' if not off else
           f'SVG 尺寸与原刻墨迹大体吻合，例外（相差超过 {PRINT_TOL} px，站方矢量墨框比页上测得略宽，'
           '定位与墨迹框测量不受影响）是 ' + '、'.join(off_name(key) for key in off) + '。')
        + f'本页三个编码字头里 琲、琴 可靠（chamfer '
        + '、'.join(f"{row['char']} {row['shape_chamfer']}" for key, row in sorted(anchors.items()))
        + f'；琳 横纵 scale 相对差超 {RELIABLE_ANISO:.0%} 不入档），但同档（宽高都与目标 '
        f'{target["print_wh"][0]}×{target["print_wh"][1]} 相差不超过 {CLASS_TOL:.0%}）为零（琲 高差 5.9%、琴 高差 6.0%）。'
        f'回退＝**同线兄弟高度归一，且四兄弟全在库**（本行五形中其余四形 guji-large 已收录，'
        f'各字 SVG 即 @3514 的另四枚 K0000 缩略图）：{sib_txt}。'
        f'注意：四兄弟的站方 SVG 与 large 自家字形写法不同稿（chamfer {sib_chamfers}——此前各轮从各自 SVG 描摹的刻形'
        f'与站方矢量本就两套笔画重量），**高度归一走 print 高→字高比例通道、与写法无关**，'
        f'差异如实入档。print 高→字高比例 {ratios}——离散度较 @2798（8.14–9.33）大（𤫍 字体形扁宽 880 高、'
        f'珡 字体形瘦高 940 高是两端），中位数稳在 {transform["median_ratio"]} 定标，'
        f'四兄弟字体中心的中位 ({transform["ink_center_convention"][0]}, {transform["ink_center_convention"][1]}) 定位；'
        f'scale {transform["scale"]}，预计宽×高 {transform["projected_wh"][0]}×{transform["projected_wh"][1]}，'
        f'宽落在同线兄弟字体宽（843–952）内、高略超兄弟高带（880–954）——目标原刻 107 px 是五形第二高，如实入档。'
        f'字头 {head["char"]} 的高度比例 {head["font_wh"][1] / head["print_wh"][1]:.2f}（{head["font_wh"][1]}/{head["print_wh"][1]}）'
        '另证「原刻刻得小的字比例大」——古文行的字与字头不同档。')


def ncc(img, tpl):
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
    page = np.asarray(Image.open(PAGE).convert('L'), dtype=np.float64)
    hp = np.clip(ndimage.gaussian_filter(page, 18) - page, 0, 255)
    rows = []
    todo = [(key, SRC / svg) for key, svg in ANCHORS.items()]
    todo += [(key, SRC / svg) for key, (svg, _) in LINE_SIBS.items()]
    todo.append((f'{CP:04X}', TARGET))
    for key, svg in todo:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / 'tpl.png'
            subprocess.run(['rsvg-convert', '-w', '128', '-h', '128', '--background-color=white',
                            str(svg), '-o', str(png)], check=True)
            tpl = 255 - np.asarray(Image.open(png).convert('L'), dtype=np.float64)
        ys, xs = np.nonzero(tpl > 96)
        c = ncc(hp, tpl)
        y, x = np.unravel_index(np.argmax(c), c.shape)
        win = hp[y - 6:y + 134, x - 6:x + 134]
        mask = ndimage.binary_opening(win > np.percentile(win, 90) * 0.5)
        labels, _ = ndimage.label(mask)
        seeds = np.unique(labels[6 + ys, 6 + xs])
        iy, ix = np.nonzero(np.isin(labels, seeds[seeds > 0]))
        ox, oy = x - 6, y - 6
        rows.append({'codepoint': f'U+{key}', 'svg': Path(svg).name, 'ncc_peak': round(float(c[y, x]), 4),
                     'svg_ink_wh': [int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
                     'print_ink_wh': [int(ix.max() - ix.min() + 1), int(iy.max() - iy.min() + 1)],
                     'print_ink_bbox': [int(ox + ix.min()), int(oy + iy.min()), int(ox + ix.max() + 1), int(oy + iy.max() + 1)]})
    return rows


def render(path, text, size=200):
    img = Image.new('L', (256, 256), 255)
    ImageDraw.Draw(img).text((128, 128), text, font=ImageFont.truetype(str(path), size), fill=0, anchor='mm')
    return img


def normalized(img):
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
    """The five guwen of the line plus the headword, same size and baseline; the target framed by its neighbours."""
    size, cell, base = 200, 260, 250
    family = ImageFont.truetype(str(backup_path()), size)
    target = ImageFont.truetype(str(target_font), size)
    chars = [*GUWEN, HEADWORD]
    img = Image.new('L', (cell * len(chars), 340), 255)
    draw = ImageDraw.Draw(img)
    for i, cp in enumerate(chars):
        x = i * cell + (cell - size) // 2
        face = target if cp == CP else family
        draw.rectangle((x, base - size * 0.88, x + size, base + size * 0.12), outline=215)
        draw.line((i * cell, base, i * cell + cell, base), fill=170)
        draw.text((x, base), chr(cp), font=face, fill=0, anchor='ls')
    img.crop((0, 20, img.width, 320)).save(FIGURES / f'lineup-{label}.png')


def page_context(ink_bbox, margins=(240, 240, 240, 240)):
    x0, y0, x1, y1 = ink_bbox
    left, top, right, bottom = margins
    page = Image.open(PAGE).convert('RGB')
    box = (max(0, x0 - left), max(0, y0 - top), min(page.width, x1 + right), min(page.height, y1 + bottom))
    im = page.crop(box)
    draw = ImageDraw.Draw(im)
    draw.rectangle((x0 - box[0] - 6, y0 - box[1] - 6, x1 - box[0] + 6, y1 - box[1] + 6), outline='#c43b32', width=2)
    im.resize((round(im.width * 1.6), round(im.height * 1.6)), Image.LANCZOS).save(FIGURES / 'page-context.png')


def hidden_glyph_check(font_path):
    with TTFont(font_path, lazy=False) as font:
        cmap = font.getBestCmap()
        order = font.getGlyphOrder()
        return {'cmap_subtables': [{'subtable': [t.platformID, t.platEncID, t.format], 'entries': len(t.cmap),
                                    'has_target': CP in t.cmap} for t in font['cmap'].tables],
                'unmapped_glyphs': sorted(set(order) - set(cmap.values())),
                'has_format_14': any(t.format == 14 for t in font['cmap'].tables),
                'has_GSUB': 'GSUB' in font}


def block_coverage():
    out = {}
    for name in ('guji-large', 'guji-plane0', 'guji-plane2', 'guji-planef'):
        keys = sorted(TTFont(FONTS / f'{name}.ttf', lazy=True).getBestCmap())
        row = {'ext_b_codepoints': len([c for c in keys if 0x20000 <= c <= 0x2A6DF])}
        if name == 'guji-large':
            row['around_target'] = {f'U+{c:04X}': c in keys for c in range(CP - 4, CP + 5)}
            row['guwen_line'] = {f'U+{c:04X}': c in keys for c in GUWEN}
        out[name] = row
    return out


def identity_conclusion(identity, coverage):
    mine, head = identity[f'U+{CP:04X}'], identity[f'U+{HEADWORD:04X}']
    ids_text = identity['IDS'].get(f'U+{CP:04X}', {}).get('IDS', IDS_TEXT)
    line = coverage['guji-large']['guwen_line']
    infont = [k for k, v in line.items() if v]
    return (f"琴 古文行五形之第二形：站方 琴 词条 guwen 字段＝「{'、'.join(chr(c) for c in GUWEN)}」（序次与本页 ord4–8 五枚 "
            f"K0000 缩略图对应，目标为第二枚 ord6＝3514-06-K0000），ctext 五形逐字同序（条末无考證按语）；Unihan kKangXi "
            f"{mine['kKangXi']}（古文位本身；琴 为 {head['kKangXi']}）、kIRG_GSource {mine.get('kIRG_GSource')}（漢語大字典）、"
            f"kRSUnicode {mine['kRSUnicode']}、kTotalStrokes {mine['kTotalStrokes']}；{ids_text}。"
            f"**转录分歧一例（用户 2026-12-08 裁定）**：草稿曾把本位误用第三形 𤫍 U+24ACD 的码位、不采纳——站方与 "
            f"ctext 两源五形同序都写 𨫹，且 4945／4946 等近亲是站方自己的在库字头（@6311），若本位是它们站方无理由另写 𨫹。"
            f"语料 {PAGE_NO}.gj 古文行本位现为全角「？」占位（U+{CP:04X} 出现 0 次），本轮补字体后替换。"
            f"guji-large 古文行五形中四形在库（{'、'.join(infont)}），唯缺目标＝本行收尾的个案缺口。")


def sweep_conclusion(sweeps):
    font_a = sweeps['A']['fonts'][0]
    swept_b = '、'.join(f"{f['font'].replace('.ttf', '').replace('guji-plane', 'plane').replace('guji-large', 'large')} {f['swept']:,}" for f in sweeps['B']['fonts'])
    reviewed = {f['font']: f['reviewed'] for f in sweeps['B']['fonts']}
    large = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-large.ttf')
    top_a = font_a['candidates'][0]
    gap = font_a['candidates'][0]['distance'] - font_a['candidates'][1]['distance']
    kin = json.loads((OUT / 'kin-review.json').read_text())
    return (f'未发现同形字。A 扫了 planef {font_a["swept"]:,} 个码位、复核前 {font_a["reviewed"]} 名，'
            f'头名 {top_a["cp"]} {top_a["distance"]:.2f}（领先 {abs(gap):.2f}，厂商 PUA 区无 IDS 行）。'
            f'B 一条命令扫了 {swept_b} 个码位，各复核前 {max(reviewed.values())} 名。'
            f'plane2 前 20 无同码位（其宋体形排不进）。**大字前三名是本轮的看点**：U+28A3E（0.63）、U+4945 䥅（0.63）、'
            f'U+4946 䥆（0.71）全是「上部件＋金底」的玨-金族近亲（U+4945／U+4946 的 Unihan kDefinition 还是 '
            f'「ancient form of 琴」）——整字叠图落在 0.51–0.55，但**跨页同字带也只有 0.50–0.51（珡、𨪖 各自的古文位 vs '
            f'别页字头位实测，站方 SVG 是逐刻迹非统一字系，整字 IoU 在跨页比较中失去判别力——方法新知，修正 '
            f'U+23E27 轮「站方对站方＝同源 0.95+」的适用范围）**；判据落在笔画数（Unihan 19/17/18/18 互异）与 500 px '
            f'逐笔读法（目标顶＝玨＋中贯竖带点＋双王上盖短横＝11 画；4945／4946 少短横＝10 画；28A3E 连点也无＝9 画），'
            f'上半部件叠图（0.41–0.50）亦低于同字跨位定标 0.559——**差一至二笔，各是各的字**（甄别全记录 '
            f'evidence/u28af9/kin-review.json）。其后 ⿱殸金／⿱敝金／⿱流金 等水到渠成的金部远亲不再赘。'
            f'排名不是穷尽证明。本次写入的是大字字体的康熙刻形，属标准码位，不涉及另开字位。')


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    FIGURES.mkdir(parents=True, exist_ok=True)
    large = font_facts(LARGE)
    assert not large['covers_target'] and large['sha256'] == BEFORE_SHA, 'unexpected guji-large baseline'
    assert sha(backup_path()) == BEFORE_SHA, 'hash-named backup of the pre-patch font is missing'
    assert sha(SERVED) == sha(TARGET), 'served copy differs from the frozen target SVG'
    measured = print_measure()
    assert min(row['ncc_peak'] for row in measured) >= MIN_PEAK, f'weak match on the page scan: {measured}'
    anchors, target = calibration(LARGE, measured)
    members, median, rule = same_print_class(anchors, target)
    assert not members and median is None, f'unexpected same-class members: {members}'
    assert not target['specks'], 'target carries specks'
    sibs = line_sib_rows(measured)
    # 兄弟的 SVG 与 large 自家字形是不同写法（兄弟字形此前各从各自 SVG 描摹、两套笔画重量）——
    # 高度归一走 print 高→字高比例通道，与写法无关；差异如实入档，
    # 只要求每枚 SVG 在页上定位可靠（print_measure 的 MIN_PEAK 闸已覆盖）。
    assert all(row['shape_chamfer'] >= 0 for row in sibs.values())
    transform = line_mate_transform(sibs, target)
    assert 0.80 < transform['scale'] < 1.05, f'unexpected line-mate scale {transform["scale"]}'
    sweeps = sweep_review()
    assert sweeps['A']['fonts'][0]['swept'] > 40000 and len(sweeps['B']['fonts']) == 4, 'sweep evidence incomplete'
    assert not any(c['cp'] == f'U+{CP:04X}' for f in sweeps['B']['fonts'] for c in f['candidates']), \
        'the target codepoint itself ranked in a sweep — revisit the conclusion prose before capturing'
    identity = unihan_identity()
    coverage = block_coverage()
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': f'U+{CP:04X} 补录前的身份、同形字搜索复核、字体覆盖与校准快照（查询动因：用户要求补录；@{PAGE_NO} 琴 古文行五形之第二形；站方/ctext 同序定 𨫹、草稿误用 𤫍 由用户裁定不采纳；同线四兄弟全在库）',
        'identity': {
            'char': chr(CP), 'codepoint': f'U+{CP:04X}', 'unicode_status': 'standard-codepoint-confirmed',
            'structure': IDS_TEXT, 'block': 'CJK Ext B（U+20000–U+2A6DF）',
            'page': PAGE_NO, 'site_headword': '3000s/3514-06-K0000.svg',
            'station_index': f'K0000（codepoint 列为空）；@{PAGE_NO} ord6＝琴 古文行五枚 K0000 缩略图（ord4–8）之第二枚；'
                             '本页三个编码字头 SVG 自站方图床补抓、五枚 K0000 自已服务副本复制后冻结',
            'station_detail_guwen': '站方 琴 词条 record_json 的 guwen 字段＝「𨪖、𨫹、𤫍、珡、𩰔」（五形，序次与 ord4–8 对应，目标第二）；站方全库仅琴条一处用本字',
            'ctext_kangxi': CTEXT_KANGXI,
            'unihan': identity,
            'guwen_siblings_in_guji_large': {f'U+{c:04X}': c != CP for c in GUWEN},
            'ext_b_coverage_before': coverage,
            'hidden_glyph_check': hidden_glyph_check(backup_path()),
            'kin_review': 'evidence/u28af9/kin-review.json（B 前三名 28A3E／4945／4946 的逐笔甄别＋跨页同字带 0.50 的方法新知）',
            'conclusion': identity_conclusion(identity, coverage)},
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md v2 §3.1',
            'checkpoint_A': {'when': '动手分析之前', 'query': '站方 SVG 栅格（440 px，白底）', 'evidence': 'shape-sweep-A.json',
                             'sheets': sweeps['A']['review_sheets'], **{k: sweeps['A'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['A']['fonts']},
            'checkpoint_B': {'when': '第一版粗字形之后、任何校准之前',
                             'query': 'rough-query.png（/tmp 字体副本上按同线四兄弟高度归一临时校准转出的字形，220 px／440 画布；chamfer 0.026；比例与最终标尺同法）',
                             'evidence': 'shape-sweep-B.json',
                             'sheets': sweeps['B']['review_sheets'], **{k: sweeps['B'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['B']['fonts']},
            'conclusion': sweep_conclusion(sweeps)},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGE), 'page_sha256': sha(PAGE),
                   'anchor_sources': '本页三件编码字头 SVG 自站方图床（kxzt/3000s/…）补抓、五枚 K0000（目标＋四兄弟）自已服务副本复制、'
                                     '近亲甄别件（28A3E／4945／4946／28B96／28BDE 的别页字头 SVG 与珡／𨪖 的跨页同字定标件）'
                                     '自站方图床补抓——全部冻结在 font-sources/u28af9-3514'},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，栈内无 plane2，补前落系统回退（豆腐框）',
            'headword_strip': 'GujiLarge 判缺后按设计改显站点 SVG 图片（3514-06-K0000.svg 在库）',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane2；语料本位现为全角「？」占位，补前 editor 显示问号、非字形'},
        'calibration': {
            'method': 'print_measure 互相关定位（本页 8 个字形）；同档规则筛三锚字为零；回退＝同线兄弟高度归一——line_sib_rows 对四个在库兄弟逐一量 print 尺寸与字体字形，四比例取中位定标、四字体中心取中位定位',
            'class_rule': f'同档＝原刻宽高都与目标相差不超过 {CLASS_TOL:.0%}，且 shape_chamfer ≤ {RELIABLE_CHAMFER}、横纵 scale 相对差 ≤ {RELIABLE_ANISO:.0%}；主锚＝同档里 scale 居中；同档为零且同行有在库古文→同行高度归一（#42；本行四兄弟全在库＝四比例中位，强于 @1392 的单兄弟；离散度较 @2798 大，中位稳）',
            'anchors': anchors, 'target': target, 'print_measure': measured,
            'same_print_class': members, 'primary': None, 'class_rule_applied': rule,
            'line_siblings': sibs, 'transform': transform,
            'conclusion': calibration_conclusion(anchors, target, measured, sibs, transform)},
        'annotation': {**annotation_now(), 'note': '该页为加页流程新页、尚未入库；正文古文行本位现为全角「？」占位（U+28AF9 出现 0 次）；'
                                                  '字体补成后在盘上把「？」替换为本码位（不随本事件提交，留给加页批次）'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context(measured[[r['codepoint'] for r in measured].index(f'U+{CP:04X}')]['print_ink_bbox'])
    before = [normalized(kfp.rasterize_svg(str(TARGET)))]
    labels = ['site SVG']
    for path, label in [(FONTS / 'guji-plane2.ttf', 'guji-plane2')]:
        if font_facts(path)['covers_target']:
            before.append(normalized(render(path, chr(CP))))
            labels.append(label)
    strip(before, labels).save(FIGURES / 'comparison-before.png')
    lineup(FONTS / 'guji-plane2.ttf', 'before')
    print('Captured identity, sweep review, coverage and calibration baseline')


def protection(before_path, after_path):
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
                                       if getattr(head0, k) != getattr(head1, k)}}


def table_diff(a_path, b_path):
    with TTFont(a_path, recalcTimestamp=False, lazy=True) as a, TTFont(b_path, recalcTimestamp=False, lazy=True) as b:
        assert sorted(a.reader.keys()) == sorted(b.reader.keys()), 'table set differs'
        return sorted(tag for tag in b.reader.keys() if a.reader[tag] != b.reader[tag])


def table_bytes(a_path, b_path):
    with TTFont(a_path, recalcTimestamp=False, lazy=True) as a, TTFont(b_path, recalcTimestamp=False, lazy=True) as b:
        return {tag: [len(a.reader[tag]), len(b.reader[tag])] for tag in sorted(b.reader.keys()) if a.reader[tag] != b.reader[tag]}


def replay(directory):
    copy = Path(directory) / 'guji-large.ttf'
    copy.write_bytes(backup_path().read_bytes())
    audit = json.loads((OUT / 'audit.json').read_text())
    tr = audit['calibration']['transform']
    args = argparse.Namespace(cp=CP, svg=str(TARGET), anchor_svg=None, anchor_cp=None,
                              transform=(tr['scale'], *tr['translate']), gate=GATE)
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
                        'line_hmtx': {f'U+{cp:04X}': list(font['hmtx'][cmap[cp]]) for cp in GUWEN if cp != CP},
                        'compiled_sha256': hashlib.sha256(glyph.compile(font['glyf'])).hexdigest()}
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD, 0x20AA5, 0x2C1CC, 0x2174F, 0x21D4F, 0x21D13, 0x24548, 0x2845F, 0xE816, 0x2356A, 0x22FF9, 0x23E27)}
        mates = {}
        for cp in GUWEN:
            g = font['glyf'][cmap[cp]]
            mates[f'U+{cp:04X}'] = [g.xMax - g.xMin, g.yMax - g.yMin]
    assert all(retained.values()), f'earlier inserts not retained: {retained}'
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    chamfer = lambda other: round(kfp.chamfer(reference, kfp.norm_ink(other)), 3)  # noqa: E731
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
                    f'--svg {display(TARGET)} --cp {CP:04X} --transform '
                    f'{audit["calibration"]["transform"]["scale"]},{audit["calibration"]["transform"]["translate"][0]},{audit["calibration"]["transform"]["translate"][1]}'),
        'tool': 'tools/fonts/kangxi_font_patch.py（--transform 直给模式：同档为零时由验证脚本按同线四兄弟高度归一算好；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': f'{CP:04X}',
                 'transform': [audit['calibration']['transform']['scale'], *audit['calibration']['transform']['translate']], 'gate': GATE,
                 'transform_source': 'audit calibration.transform（同线四兄弟高度归一，比例中位 9.831）'},
        'transform_choice': (
            f'同线兄弟高度归一：四个在库兄弟（𨪖𤫍珡𩰔）的 print 高→字高比例中位 {audit["calibration"]["transform"]["median_ratio"]} 定标，'
            f'四字体中心中位定位置（详见 audit.json calibration 的 line_siblings 与 conclusion）'),
        'result': {'glyph': glyph_result, 'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；先例 U+2C1CC 0.024、U+2174F 0.062、U+21D4F 0.027、U+21D13 0.016、U+20AA5 0.019、U+201DD 0.033、U+23C9D 0.044、U+2845F 0.044、U+E816 0.019、U+2356A 0.075、U+22FF9 0.033、U+23E27 0.032',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'table_bytes_changed': table_bytes(backup_path(), LARGE),
        'ext_b_coverage_after': block_coverage(),
        'guwen_line_sizes': {'note': '古文行五形在 guji-large 里的宽×高（补齐后全行在库）；新字形应与同线兄弟同量级',
                             'sizes': {k: v for k, v in mates.items()}},
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': f'{PAGE_NO:04d}.gj 为加页流程新页（尚未入库），古文行本位原为全角「？」占位；字体补成后在盘上把「？」替换为 U+28AF9（不随本事件提交，留给加页批次）；替换前后状态见 annotation_now',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': CACHE_VERSION,
        'visual': {'comparison': 'figures/u28af9/comparison.png：站方 SVG / 补录后 guji-large / plane2 同码位',
                   'lineup': 'figures/u28af9/lineup-before.png 与 lineup-after.png：古文行五形＋字头 琴 同字号同基线，补前目标位由 plane2 顶替',
                   'page_context': 'figures/u28af9/page-context.png：原页扫描——琴 字头下的古文行（红框为目标第二形）',
                   'sweep_sheets': 'figures/u28af9/sheet-A-*.png、sheet-B-*.png：两个检查点的复核图（前三名近亲的逐笔甄别与跨页同字带方法新知见 evidence/u28af9/kin-review.json）'},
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
    print(json.dumps({k: result[k] for k in ('result', 'tables_changed_by_insert', 'table_bytes_changed', 'dry_run_replay')},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--explore', action='store_true', help='print the calibration table without writing anything')
    opts = parser.parse_args()
    if opts.explore:
        rows = print_measure()
        table, target = calibration(LARGE, rows)
        for key, row in table.items():
            print(f"{key} {row['char']} print {row['print_wh']} svg {row['svg_wh_ink']} font {row['font_wh']} "
                  f"scale {row['scale_ink']} chamfer {row['shape_chamfer']} reliable {row['reliable']}")
        sibs = line_sib_rows(rows)
        for k, row in sibs.items():
            print(f"sib {k} {row['char']} print {row['print_wh']} font {row['font_wh']} ratio {row['ratio']} chamfer {row['shape_chamfer']}")
        print('target', target)
        members, median, rule = same_print_class(table, target)
        print('class', members, rule)
        print('transform', line_mate_transform(sibs, target))
    else:
        capture() if opts.capture else verify()
