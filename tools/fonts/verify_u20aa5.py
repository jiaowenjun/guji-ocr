#!/usr/bin/env python3
"""Capture the U+20AA5 baseline or verify its recorded insertion into guji-large.

The glyph is the first of the three guwen forms of 原 on @750. The station
indexes it as K0000 (no glyph in its own font), but its detail record for 原
writes the form as U+20AA5, so this is a standard codepoint, not a PUA slot.

Source is the station's K0000 head SVG, placed through kangxi_font_patch.py by
a same-page anchor from the target's print-size class. Under
docs/font-replenishment-spec.md v2 the same-form search (checkpoints A and B,
evidence shape-sweep-A/B.json) comes before any calibration; this script only
reads those files and carries the review notes into audit.json.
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
OUT = ROOT / 'docs/research/evidence/u20aa5'
FIGURES = ROOT / 'docs/research/figures/u20aa5'
SRC = ROOT / 'tools/fonts/sources/u20aa5-0750'
TARGET = SRC / 'target-0750-12-K0000.svg'
# Every same-page glyph that guji-large carries and the station has an SVG for:
# the eleven encoded headwords plus the two sibling guwen forms.
ANCHORS = {'20A67': 'anchor-0750-01-02350-20A67.svg', '20A68': 'anchor-0750-02-02351-20A68.svg',
           '354C': 'anchor-0750-03-02352-354C.svg', '20A69': 'anchor-0750-04-02353-20A69.svg',
           '20A6A': 'anchor-0750-05-02354-20A6A.svg', '20A6B': 'anchor-0750-06-02355-20A6B.svg',
           '20A6C': 'anchor-0750-07-02356-20A6C.svg', '539E': 'anchor-0750-08-02357-539E.svg',
           '20A6D': 'anchor-0750-09-02358-20A6D.svg', '354D': 'anchor-0750-10-02359-354D.svg',
           '539F': 'anchor-0750-11-02360-539F.svg', '28621': 'anchor-0750-13-K0000.svg',
           '20AB0': 'anchor-0750-14-K0000.svg'}
PRIMARY = '20A6D'  # checked at capture time: the median-scale member of the print-size class
CLASS_TOL = 0.05  # both print dimensions within 5 % of the target's
PRINT_TOL = 5  # pixels: a station SVG's ink box vs the ink measured on the page scan
RELIABLE_CHAMFER, RELIABLE_ANISO = 0.1, 0.03
HEADWORD = 0x539F  # 原
GUWEN = (0x20AA5, 0x28621, 0x20AB0)  # the three guwen forms, station order
PAGE_NO = 750
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0750.jpg')
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/0000s/0750-12-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0x20AA5
NAME = 'u20AA5'
GATE = 0.15
BEFORE_SHA = '11e885271099b2c806c9397d7c6e8250e6e5714cd91c2ac30b4219dce968c1ea'
SPECK_AREA = 2000  # SVG units²; an isolated ink island this small is a scan speck (holes are negative)
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']
CACHE_VERSION = '001020-2bd6e-2e85-2023f-23c9d-201dd-20aa5'
# Part-by-part review of every candidate the two sweeps listed (spec v2 §3.1).
SWEEP_NOTES = {
    'A': {'U+F43ED': '篆体：顶上两道横、中间椭圆纹样、下垂构件，无 厂／白 结构',
          'U+F5092': '篆体：左侧一竖加两横，右侧方框加下部田字网格',
          'U+F103F': '实心的三峰冠形符号',
          'U+F5042': '篆体：左侧三条竖笔，右侧梳齿加钩',
          'U+F0D89': '三条长竖，中竖带一斜叉'},
    'B': {
        'guji-plane0.ttf': {
            'U+77D7': '两个「直」形上下相叠的密笔字', 'U+883F': '丝字形下两个虫形',
            'U+4190': '三个「秦」形叠砌', 'U+9B1E': '长撇捺下一个辰形',
            'U+7E64': '草头下的密笔字', 'U+4D75': '竹头密笔，下接横笔与撇捺',
            'U+426D': '竹头密笔', 'U+7673': '疒头下田形',
            'U+3CB5': '气形包着方框', 'U+5B64': '子旁加瓜形',
            'U+9E01': '亠与口下带鸟形', 'U+7C6C': '龠形密笔',
            'U+81DD': '月旁下重叠密笔', 'U+96E5': '两个隹并立',
            'U+4864': '角旁加丰形密笔', 'U+9A58': '马旁加田与心形密笔',
            'U+7E9B': '糸与田、累形的密笔', 'U+7C5F': '竹头下橘形',
            'U+7C6F': '竹头下赖形', 'U+7C4F': '竹头下颇形'},
        'guji-plane2.ttf': {
            'U+27B68': '厂头下多排短横与短撇的密笔字', 'U+2E18D': '两个竹字头下带撇捺的方框',
            'U+25D1A': '竹字头下叠着方框与十形', 'U+24531': '竹字头下两重方框加田形',
            'U+25DA2': '竹字头下交叉与方框、底部四点', 'U+25F0B': '禾旁加殳，下加米形',
            'U+2091E': '匕部与方框、田形相接', 'U+2B279': '草头下田与冉形',
            'U+25E16': '竹头方框下一个叟形', 'U+2B3A3': '广头下带弯钩的方框',
            'U+283C9': '竹头下一个扇形', 'U+2BD28': '宝盖下束与冂形',
            'U+2E356': '白下多道斜笔', 'U+2DA12': '品形方框下森形',
            'U+21505': '爫头下墨形', 'U+29CC8': '白下一个鬼形',
            'U+2EB8D': '广下麻形密笔', 'U+20186': '亠口层层叠压，下有干形',
            'U+268C9': '亡目下风形', 'U+27183': '草头下一重方框加瓣形'},
        'guji-planef.ttf': {
            'U+F43ED': '篆体：顶上两道横、中间椭圆纹样、下垂构件', 'U+F5042': '篆体：三条竖笔加梳齿',
            'U+F5092': '篆体：一竖加两横，方框加田字网格', 'U+F103F': '实心的三峰冠形符号',
            'U+F950E': '篆体：合形顶下井格，右侧曲笔', 'U+F4F27': '篆体：竖笔下带钩的屮形',
            'U+F0D89': '三条长竖，中竖带一斜叉', 'U+F53A0': '篆体：水旁加斜线网格与术形',
            'U+F470B': '篆体：食形', 'U+F438E': '篆体：西形加方格',
            'U+F4880': '篆体：合形顶下数条流线', 'U+F43E9': '篆体：西形加密笔',
            'U+F3EDF': '篆体：卜形并排韭形', 'U+F43DA': '篆体：西形并排象形',
            'U+F4C5A': '篆体：西形加阑形方框', 'U+F430F': '篆体：曲笔下接方框',
            'U+F37B4': '篆体：木形加雨形', 'U+F4C7A': '篆体：西形加阑形方框',
            'U+F53D9': '篆体：鱼形并排马形', 'U+F46E0': '篆体：合形顶下食形'},
        'guji-large.ttf': {
            'U+21C7C': '⿸尸果（尸下田木；田内两笔、顶横右端带钩）——近亲，不是同形',
            'U+21C2D': '尸下两条弯腿', 'U+260E2': '厂头下密集笔画', 'U+20A31': '厂下也（⿸厂也）',
            'U+5C5F': '尸下水（尿），没有白', 'U+53A1': '厡（厂下白，白下只有三笔，没有水）——近亲，不是同形',
            'U+20A69': '厂下白，底部两条大弯腿（⿸厂𣅳）', 'U+5398': '厂下里（厘）',
            'U+53A6': '厂下夏（厦）', 'U+27FC3': '尸下又一个尸形', 'U+241F4': '顶横下四点、底部四滴',
            'U+20A8A': '厂下兼（⿸厂兼）', 'U+20A93': '厂下糸形密笔（⿸厂䋈）',
            'U+2383F': '竹字头下一个束形', 'U+2A2DC': '广下鹿形密笔', 'U+8703': '厂下虫与辰形（蜃）',
            'U+27C9B': '草头下虞形密笔', 'U+27802': '雨头下辰形', 'U+20A7B': '厂下段（⿸厂段）',
            'U+3796': '⿸尸木（尸下木）——近亲，不是同形'}}}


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


def annotation_now():
    """The page annotation and whether git tracks it."""
    path = ROOT / f'datasets/kangxi-gold/annotations/{PAGE_NO:04d}.gj'
    rel = str(path.relative_to(ROOT))
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', rel], cwd=ROOT, capture_output=True).returncode == 0
    return {'path': rel, 'exists': path.exists(), 'sha256': sha(path) if path.exists() else None, 'tracked': tracked,
            'head_blob': subprocess.check_output(['git', 'rev-parse', f'HEAD:{rel}'], cwd=ROOT, text=True).strip() if tracked else None,
            'target_occurrences': path.read_text().count(chr(CP)) if path.exists() else None}


def site_records():
    db = sqlite3.connect(CRAWL_DB)
    columns = ('page', 'ord', 'page_seq', 'entry_no', 'k_code', 'codepoint', 'char', 'svg')
    out = {'page_chars': [dict(zip(columns, row)) for row in db.execute(
        f'SELECT {", ".join(columns)} FROM page_chars WHERE page={PAGE_NO} ORDER BY ord')]}
    wanted = [('headword_yuan', HEADWORD), ('primary_anchor_20A6D', int(PRIMARY, 16)),
              ('sibling_28621', 0x28621), ('sibling_20AB0', 0x20AB0)]
    out['entry_rows'] = {}
    for key, cp in wanted:
        out['entry_rows'][key] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (cp,)).fetchone()[0]
        row = db.execute('SELECT record_json, fetched_at FROM entries WHERE codepoint=?', (cp,)).fetchone()
        if row:
            record = json.loads(row[0])
            out[key] = {k: record.get(k) for k in ('sword', 'unicode', 'guwen', 'radical', 'total_strokes', 'pinyin',
                                                   'tongwen_edition', 'wuying_edition', 'pua_other', 'source')}
            out[key]['fetched_at'] = row[1]
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0] == 1
    db.close()
    return out


def unihan_identity():
    fields = {'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource'),
              'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu', 'kMorohashi'),
              'Unihan_Variants.txt': ('kSemanticVariant',),
              'Unihan_Readings.txt': ('kDefinition', 'kMandarin', 'kJapanese')}
    wanted = {f'U+{cp:04X}' for cp in (CP, HEADWORD, *GUWEN)}
    out = {}
    with zipfile.ZipFile(UNIHAN / 'Unihan.zip') as archive:
        for name, keys in fields.items():
            for line in archive.read(name).decode().splitlines():
                parts = line.split('\t')
                if len(parts) == 3 and parts[0] in wanted and parts[1] in keys:
                    out.setdefault(parts[0], {})[parts[1]] = parts[2]
    ids = {}
    for path in sorted(UNIHAN.glob('IDS-UCS-*.txt')):
        for line in path.read_text().splitlines():
            parts = line.split('\t')
            if len(parts) == 3 and parts[0].startswith('U-') and int(parts[0][2:], 16) in {CP, *GUWEN}:
                ids[parts[0]] = parts[2]
    out['IDS'] = ids
    return out


def sweep_review():
    """The two same-form searches, with every listed candidate's part-by-part review."""
    out = {}
    for mark in ('A', 'B'):
        data = json.loads((OUT / f'shape-sweep-{mark}.json').read_text())
        fonts = []
        for found in data['fonts']:
            (query, top), = found['top'].items()
            notes = SWEEP_NOTES[mark] if mark == 'A' else SWEEP_NOTES[mark][found['font']]
            fonts.append({'font': found['font'], 'path': found['path'], 'sha256': found['sha256'],
                          'swept': found['swept'], 'query': query, 'reviewed': len(top),
                          'candidates': [{'cp': c['cp'], 'distance': c['score'], 'parts': notes[c['cp']]} for c in top]})
        out[mark] = {'generated_at': data['generated_at'], 'seconds': data['seconds'], 'fonts': fonts,
                     'review_sheets': data['review_sheets']}
    return out


class ContourPen(BasePen):
    """Per contour: exact bounds (BoundsPen) and signed control-polygon area.

    BasePen resolves relative moveto and feeds each quadratic segment to
    _qCurveToOne separately, so the BoundsPen sees the same curve as a rasterizer.
    """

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
    """Bounds and signed shoelace area of every contour of a station SVG."""
    pen = ContourPen()
    parse_path(kfp.svg_path_d(str(svg)), pen)
    facts = []
    for points, bounds in pen.contours:
        area = 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
        facts.append({'bbox': bounds, 'area': round(area)})
    return facts


def specks_of(svg):
    """Scan specks: isolated ink islands, i.e. tiny contours with positive area.

    Counters inside the ink have negative area and are never specks.
    """
    return [c for c in contour_facts(svg) if 0 < c['area'] < SPECK_AREA]


def ink_bounds(svg):
    """Union of the contours that are not scan specks."""
    specks = [c['bbox'] for c in specks_of(svg)]
    kept = [c['bbox'] for c in contour_facts(svg) if c['bbox'] not in specks]
    return [min(b[0] for b in kept), min(b[1] for b in kept), max(b[2] for b in kept), max(b[3] for b in kept)]


def shape_chamfer(font_path, cp, svg):
    """Normalized distance between a station SVG and the font's own glyph."""
    reference = kfp.norm_ink(kfp.rasterize_svg(str(svg)))
    return round(float(kfp.chamfer(reference, kfp.norm_ink(render(font_path, chr(cp))))), 3)


def calibration(font_path, measured):
    """Per-anchor facts and where each anchor would put the target.

    scale_raw_tool is what kangxi_font_patch.calibrate computes (whole path
    bbox, specks included); the ink-based values exclude specks. An anchor is a
    sound calibration pair only if its station SVG and its font glyph are the
    same drawing (shape_chamfer small) scaled uniformly (anisotropy small).
    """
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
                  'print_wh': printed[f'U+{CP:04X}']['print_ink_wh']}


def same_print_class(anchors, target):
    """Anchors cut at about the target's print size and drawn like their font glyph.

    Returns the class sorted by scale; the primary anchor is its median member.
    """
    members = [key for key, row in anchors.items()
               if row['reliable'] and all(abs(a / b - 1) <= CLASS_TOL for a, b in zip(row['print_wh'], target['print_wh']))]
    members.sort(key=lambda key: anchors[key]['scale_ink'])
    assert len(members) % 2 == 1, f'even class; no single median member: {members}'
    return members, members[len(members) // 2]


def calibration_conclusion(anchors, target, measured):
    """The prose reads its numbers off the table; none are typed by hand."""
    members, median = same_print_class(anchors, target)
    reliable = {key: row for key, row in anchors.items() if row['reliable']}
    low = min(reliable, key=lambda k: reliable[k]['scale_ink'])
    high = max(reliable, key=lambda k: reliable[k]['scale_ink'])
    head = anchors[f'{HEADWORD:04X}']
    main = anchors[median]
    others = [key for key in members if key != median]
    heights = sorted(row['font_wh'][1] for row in reliable.values())
    center_y = sorted(row['font_center'][1] for row in reliable.values())
    printed = {row['codepoint']: row for row in measured}
    peaks = sorted(row['ncc_peak'] for row in measured)
    # A station SVG's ink box (SVG units / 10 = print pixels) should match the ink measured on the page.
    svg_px = {f'U+{key}': [v / 10 for v in row['svg_wh_ink']] for key, row in anchors.items()}
    svg_px[f'U+{CP:04X}'] = [(target['ink'][2] - target['ink'][0]) / 10, (target['ink'][3] - target['ink'][1]) / 10]
    off = [key for key in printed
           if max(abs(a - b) for a, b in zip(printed[key]['print_ink_wh'], svg_px[key])) > PRINT_TOL]
    areas = [row['print_wh'][0] * row['print_wh'][1] for row in reliable.values()]
    scales = [row['scale_ink'] for row in reliable.values()]
    slope, intercept = np.polyfit(areas, scales, 1)
    fitted = float(intercept + slope * target['print_wh'][0] * target['print_wh'][1])
    return (
        f'SVG 坐标系与原刻一致：{len(anchors) + 1} 个字形在原页扫描上各命中一处（相关峰 {peaks[0]:.2f}–{peaks[-1]:.2f}），'
        + (f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px）。' if not off else
           f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px），例外是 ' + '、'.join(
               f"{key[2:]}（{key}；SVG {svg_px[key][0]:.0f}×{svg_px[key][1]:.0f} px，原刻量得 "
               f"{printed[key]['print_ink_wh'][0]}×{printed[key]['print_ink_wh'][1]} px，相关峰 {printed[key]['ncc_peak']:.2f}）"
               for key in off) + '。')
        + f'可靠的 {len(reliable)} 个锚字 scale 从 {reliable[low]["scale_ink"]:.4f}（{reliable[low]["char"]}）到 '
        f'{reliable[high]["scale_ink"]:.4f}（{reliable[high]["char"]}）——字体把每个字重新装进高度约 '
        f'{heights[len(heights) // 2]} 的框（纵心约 {center_y[len(center_y) // 2]:.0f}），原刻刻得小的字比例大。字头 {head["char"]} 本身在原刻只有 '
        f'{head["print_wh"][0]}×{head["print_wh"][1]} px（scale {head["scale_ink"]:.4f}），比目标小，不在同档。'
        f'目标在原刻 {target["print_wh"][0]}×{target["print_wh"][1]} px。同档＝原刻宽高都与目标相差不超过 '
        f'{CLASS_TOL:.0%} 且写法可靠的锚字，共 {len(members)} 个；取其中 scale 居中的 {main["char"]} U+{median} 为主锚'
        f'（原刻 {main["print_wh"][0]}×{main["print_wh"][1]} px，scale {main["scale_ink"]:.4f}）。'
        f'同档其余：' + '；'.join(
            f"{anchors[key]['char']} U+{key} {anchors[key]['scale_ink']:.4f}（{(anchors[key]['scale_ink'] - main['scale_ink']) / main['scale_ink']:+.1%}）"
            for key in others)
        + f'。旁证：{len(reliable)} 个可靠锚字 scale 的均值 {np.mean(scales):.4f}，按原刻面积线性拟合在目标处的预测 {fitted:.4f}。'
        f'不可靠的锚字：' + '；'.join(
            f"{row['char']} U+{key}（字形一致性 chamfer {row['shape_chamfer']}）"
            for key, row in anchors.items() if not row['reliable']) + '，只作旁证。')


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
    for key, svg in [*ANCHORS.items(), (f'{CP:04X}', TARGET.name)]:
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
        ox, oy = x - 6, y - 6
        rows.append({'codepoint': f'U+{key}', 'svg': svg, 'ncc_peak': round(float(c[y, x]), 4),
                     'svg_ink_wh': [int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)],
                     'print_ink_wh': [int(ix.max() - ix.min() + 1), int(iy.max() - iy.min() + 1)],
                     'print_ink_bbox': [int(ox + ix.min()), int(oy + iy.min()), int(ox + ix.max() + 1), int(oy + iy.max() + 1)]})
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
    """The target in its .gj line (the three guwen forms, then 原), same size and baseline."""
    size, cell, base = 200, 300, 250
    family = ImageFont.truetype(str(backup_path()), size)
    target = ImageFont.truetype(str(target_font), size)
    img = Image.new('L', (cell * 4, 340), 255)
    draw = ImageDraw.Draw(img)
    for i, (char, face) in enumerate([(chr(CP), target), (chr(GUWEN[1]), family), (chr(GUWEN[2]), family),
                                      (chr(HEADWORD), family)]):
        x = i * cell + (cell - size) // 2
        draw.rectangle((x, base - size * 0.88, x + size, base + size * 0.12), outline=215)  # em box
        draw.line((i * cell, base, i * cell + cell, base), fill=170)  # baseline
        draw.text((x, base), char, font=face, fill=0, anchor='ls')
    img.crop((0, 20, img.width, 320)).save(FIGURES / f'lineup-{label}.png')


def page_context(ink_bbox):
    """The 原 headword with 古文 and the three guwen forms; the target framed in red."""
    x0, y0, x1, y1 = ink_bbox
    box = (max(0, x0 - 120), max(0, y0 - 270), x1 + 90, y1 + 330)
    im = Image.open(PAGE).convert('RGB').crop(box)
    draw = ImageDraw.Draw(im)
    draw.rectangle((x0 - box[0] - 6, y0 - box[1] - 6, x1 - box[0] + 6, y1 - box[1] + 6), outline='#c43b32', width=2)
    im.resize((round(im.width * 1.6), round(im.height * 1.6)), Image.LANCZOS).save(FIGURES / 'page-context.png')


def sweep_conclusion(sweeps):
    """"Not found" stated with what was swept and how far the review went (spec v2 §3.1)."""
    font_a = sweeps['A']['fonts'][0]
    swept_b = '、'.join(f"{f['font'].replace('.ttf', '')} {f['swept']:,}" for f in sweeps['B']['fonts'])
    large = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-large.ttf')
    relatives = [c for c in large['candidates'] if '近亲' in c['parts']]
    relative_txt = '、'.join(f"{c['parts'].split('——')[0]} {c['cp']}（{c['distance']:.2f}）" for c in relatives)
    own = any(c['cp'] == f'U+{CP:04X}' for f in sweeps['B']['fonts'] for c in f['candidates'])
    return (f'未发现同形字。A 扫了 planef {font_a["swept"]:,} 个码位、复核前 {font_a["reviewed"]} 名；'
            f'B 扫了 {swept_b} 个码位，各复核前 {sweeps["B"]["fonts"][0]["reviewed"]} 名，逐个放大对照部件，无一是 ⿸原水。'
            f'大字字体里的近亲（不是同形）：{relative_txt}。'
            f'plane2 自带同一字符的宋体形 U+{CP:04X}（小字栈原有的标准码位字形），'
            + ('它' if own else '它不在任何一份字体的前 20 名里') + '——木刻查询与宋体设计距离远，排名不是穷尽证明。'
            '本次写入的是大字字体的康熙刻形，属标准码位，不涉及另开字位。')


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    FIGURES.mkdir(parents=True, exist_ok=True)
    large = font_facts(LARGE)
    assert not large['covers_target'] and large['sha256'] == BEFORE_SHA, 'unexpected guji-large baseline'
    assert sha(backup_path()) == BEFORE_SHA, 'hash-named backup of the pre-patch font is missing'
    assert sha(SERVED) == sha(TARGET), 'served copy differs from the frozen target SVG'
    measured = print_measure()
    anchors, target = calibration(LARGE, measured)
    members, median = same_print_class(anchors, target)
    assert median == PRIMARY, f'the median member of the print-size class is U+{median}, not U+{PRIMARY}'
    assert not anchors[PRIMARY]['specks'] and not target['specks'], 'primary anchor or target carries specks'
    with TTFont(LARGE, lazy=True) as font:
        cmap = font.getBestCmap()
        siblings = {f'U+{cp:04X}': cp in cmap for cp in range(0x20AA2, 0x20AA9)}
    sweeps = sweep_review()
    assert sweeps['A']['fonts'][0]['swept'] > 40000 and len(sweeps['B']['fonts']) == 4, 'sweep evidence incomplete'
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': 'U+20AA5 𠪥 补录前的身份、同形字搜索复核、字体覆盖与校准快照（查询动因：用户问大字字体是否含该字；@750 原字头古文三形的第一形）',
        'identity': {
            'char': '𠪥', 'codepoint': 'U+20AA5', 'unicode_status': 'standard-codepoint-confirmed',
            'page': PAGE_NO, 'site_headword': '0000s/0750-12-K0000.svg',
            'station_index': 'K0000（无 entry_no，站方自家字体无此字形）；@750 三个 K0000 自上而下为 原 的三个古文，本字形居第一',
            'station_detail_guwen': '站方 原 词条 record_json 的 guwen 字段写作「𠪥、𨘡、𠪰」，第一个即 U+20AA5（见 site_records.headword_yuan）',
            'unihan': unihan_identity(),
            'guwen_siblings_in_guji_large': {f'U+{cp:04X}': cp in cmap for cp in GUWEN[1:]},
            'codepoint_neighbours_in_guji_large': siblings,
            'conclusion': 'Unihan kSemanticVariant U+539F<kKangXi:TZ>、kKangXi 0162.040 紧随 原 的 0162.030（tongwen 第 162 页＝站点 @750）；kRSUnicode 27.12、kTotalStrokes 14；CHISE IDS ⿸原水。站方详情元数据、Unihan 与原页刻形（page-context.png）三者一致；同行另两形 𨘡 U+28621、𠪰 U+20AB0 均已在库，唯缺本字。'},
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md v2 §3.1',
            'checkpoint_A': {'when': '动手分析之前', 'query': '站方 SVG 栅格（440 px，白底）', 'evidence': 'shape-sweep-A.json',
                             'sheets': sweeps['A']['review_sheets'], **{k: sweeps['A'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['A']['fonts']},
            'checkpoint_B': {'when': '第一版粗字形之后、任何校准之前', 'query': 'rough-query.png（/tmp 字体副本上以字头 原 为临时锚字转出的字形，220 px／440 画布；比例与最终校准无关）',
                             'dry_run': 'dry-run.json', 'evidence': 'shape-sweep-B.json',
                             'sheets': sweeps['B']['review_sheets'], **{k: sweeps['B'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['B']['fonts']},
            'conclusion': sweep_conclusion(sweeps)},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGE), 'page_sha256': sha(PAGE)},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，上列字体全缺，补前落系统回退（豆腐框）',
            'headword_strip': 'GujiLarge 判缺后改显站点 SVG 图片；本页三个 K0000 在爬取库里无字符，按设计直接以图片呈现',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane2，补前显示 plane2 的宋体形'},
        'calibration': {
            'method': 'kangxi_font_patch.calibrate：锚字字形 bbox × 锚字 SVG 路径 bbox 对齐求统一 scale（scale_raw_tool）；另按去噪点后的墨迹框重算（scale_ink 等），以归一化 chamfer 核对每个锚字的 SVG 与其字体字形是否同一写法（shape_chamfer）；print_measure 把各 SVG 以 0.1 px/单位渲染后与原页扫描做归一化互相关定位，再量墨迹框',
            'class_rule': f'同档＝原刻宽高都与目标相差不超过 {CLASS_TOL:.0%}，且 shape_chamfer ≤ {RELIABLE_CHAMFER}、横纵 scale 相对差 ≤ {RELIABLE_ANISO:.0%}；主锚＝同档里 scale 居中的那个',
            'anchors': anchors, 'target': target, 'print_measure': measured,
            'same_print_class': members, 'primary': f'U+{PRIMARY}',
            'conclusion': calibration_conclusion(anchors, target, measured)},
        'annotation': {**annotation_now(), 'note': '正文已写作 #𠪥𨘡𠪰；本次不改 .gj'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context(measured[-1]['print_ink_bbox'])
    strip([normalized(kfp.rasterize_svg(str(TARGET))),
           normalized(render(FONTS / 'guji-plane2.ttf', chr(CP))),
           normalized(render(Path.home() / 'Library/Fonts/HanaMinB.ttf', chr(CP)))],
          ['site SVG', 'guji-plane2', 'HanaMinB']).save(FIGURES / 'comparison-before.png')
    lineup(FONTS / 'guji-plane2.ttf', 'before')
    print('Captured identity, sweep review, coverage and calibration baseline')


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
                                       if getattr(head0, k) != getattr(head1, k)}}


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
                        'line_hmtx': {f'U+{cp:04X}': list(font['hmtx'][cmap[cp]]) for cp in (GUWEN[1], GUWEN[2], HEADWORD)},
                        'compiled_sha256': hashlib.sha256(glyph.compile(font['glyf'])).hexdigest()}
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD)}
    assert all(retained.values()), f'earlier inserts not retained: {retained}'
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    chamfer = lambda other: round(kfp.chamfer(reference, kfp.norm_ink(other)), 3)  # noqa: E731
    anchor_svg = SRC / ANCHORS[PRIMARY]
    anchor_score = round(kfp.chamfer(kfp.norm_ink(kfp.rasterize_svg(str(anchor_svg))),
                                     kfp.norm_ink(render(LARGE, chr(int(PRIMARY, 16))))), 3)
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
                    f'--svg {display(TARGET)} --cp 20AA5 --anchor-svg {display(anchor_svg)} --anchor-cp {PRIMARY}'),
        'tool': 'tools/fonts/kangxi_font_patch.py（HEAD 版本；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': f'{CP:04X}',
                 'anchor_svg': display(anchor_svg), 'anchor_sha256': sha(anchor_svg), 'anchor_cp': PRIMARY, 'gate': GATE},
        'anchor_choice': (f'𠩭 U+{PRIMARY}：@750 第 9 字头，原刻 99×99 px 与目标同档，同档 {len(audit["calibration"]["same_print_class"])} 个锚字里 scale 居中'
                          '（audit.json calibration）；同档其余与旁证见那里的 conclusion'),
        'result': {'glyph': glyph_result, 'scale': primary['scale_ink'], 'translate': primary['translate_ink'],
                   'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_anchor_same_method': anchor_score, 'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；参考值＝锚字 𠩭 的 SVG 对其字体字形同法得分，以及先例 U+201DD 0.033、U+23C9D 0.044',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': '无。0750.gj 正文已是 #𠪥𨘡𠪰；本次不改 .gj（当前入库状态见 annotation_now）',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': CACHE_VERSION,
        'visual': {'comparison': 'figures/u20aa5/comparison.png：站方 SVG / 补录后 guji-large / plane2',
                   'lineup': 'figures/u20aa5/lineup-before.png 与 lineup-after.png：𠪥、𨘡、𠪰、原 同字号同基线，补前目标位由 plane2 顶替',
                   'page_context': 'figures/u20aa5/page-context.png：原页扫描中的 原 字头与三个古文（红框为目标）',
                   'sweep_sheets': 'figures/u20aa5/sweep-A-*.png、sweep-B-*.png：两个检查点的复核图'},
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
