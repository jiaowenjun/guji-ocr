#!/usr/bin/env python3
# U+23E27（@3014 深字头古文 𣸧，⿰氵⿱㓁𡗜）补录 guji-large 的证据与校验。
#
#   python3 tools/fonts/verify_u23e27.py --capture   # 补前：身份、同形字复核、覆盖、校准快照
#   python3 tools/fonts/verify_u23e27.py             # 补后：写入结果、保护、重放、验收记录
#   python3 tools/fonts/verify_u23e27.py --explore   # 只打印校准表
"""U+23E27 replenishment evidence for guji-large (Kangxi head font)."""
import argparse
import hashlib
import json
import sqlite3
import struct
import subprocess
import sys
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
OUT = ROOT / 'docs/research/evidence/u23e27'
FIGURES = ROOT / 'docs/research/figures/u23e27'
SRC = ROOT / 'tools/fonts/font-sources/u23e27-3014'
TARGET = SRC / 'target-3014-03-K0000.svg'
# The five encoded headwords of @3014 (the target K0000 at ord 2 sits right after 深; ord 6 is 淳's guwen 𤂸).
ANCHORS = {'3D09': 'anchor-3014-01-14299-3D09.svg', '6DF1': 'anchor-3014-02-14300-6DF1.svg',
           '23D91': 'anchor-3014-04-14301-23D91.svg', '6DF2': 'anchor-3014-05-14302-6DF2.svg',
           '6DF3': 'anchor-3014-06-14303-6DF3.svg'}
PRIMARY = '6DF2'  # 淲 — odd class of five: the scale_ink median; checked at capture
CLASS_TOL = 0.05  # both print dimensions within 5 % of the target's
PRINT_TOL = 5  # pixels: a station SVG's ink box vs the ink measured on the page scan
MIN_PEAK = 0.75  # normalized correlation peak of an SVG on the page scan
RELIABLE_CHAMFER, RELIABLE_ANISO = 0.1, 0.03
HEADWORD = 0x6DF1  # 深 — the entry whose guwen the target is
GUWEN = (0x23E27,)  # the single guwen form; it is the target itself
PAGE_NO = 3014
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/3014.jpg')
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/3000s/3014-03-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0x23E27
NAME = 'u23E27'
IDS_TEXT = '⿰氵⿱㓁𡗜（CHISE 行；kRSUnicode 85.9＝水部九画、kTotalStrokes 12）'
GATE = 0.15
BEFORE_SHA = 'f77c64c1eabbfc7020c032508a9cf1c2f81aeb0c64ba3d1f3ef32255490cdc63'
SPECK_AREA = 2000  # SVG units²; an isolated ink island this small is a scan speck (holes are negative)
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']
CACHE_VERSION = '001026-2bd6e-2e85-2023f-23c9d-201dd-20aa5-2c1cc-2174f-21d4f-21d13-24548-2845f-e816-2356a-22ff9-23e27'
CTEXT_KANGXI = {
    'url': 'https://ctext.org/dictionary.pl?if=gb&char=' + chr(HEADWORD),
    'text': chr(0x6DF1) + chr(0xFF1A) + chr(0x3014) + chr(0x53E4) + chr(0x6587) + chr(0x3015)
            + chr(0x23E27) + '【唐韻】【集韻】【韻會】【正韻】𠀤式針切，音𦸂。……',
    'note': ('ctext 的「深」条古文＝𣸧（与站方 guwen、语料逐字同，条目仅此一个古文形）；条末无考證按语（2026-12-07 '
             '抓原始页面逐字核对，条目以「又《廣韻》…式禁切，音諗。度淺深曰深。《周禮·地官》以土圭測土深」收尾）。'
             'ctext 另把 𣸧 收作同义字条（dictionary.pl?char=𣸧，标注 U+23E27, Kangxi，回指深）——双向互证。'
             '本轮无转录分歧。')}
# Part-by-part facts of the sweep candidates live in sweep_conclusion's prose (read off the
# local IDS rows); the JSON keeps rank/cp/distance only (spec v2 §3.1).
SWEEP_NOTES = None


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
                       'radical': record.get('radical'), 'total_strokes': record.get('total_strokes'),
                       'juan': record.get('juan'), 'wuying_edition': record.get('wuying_edition'),
                       'fetched_at': row[1]}
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0]
    out['page_chars_for_target'] = db.execute('SELECT COUNT(*) FROM page_chars WHERE codepoint=?', (CP,)).fetchone()[0]
    out['entries_referencing_char'] = [r[0] for r in db.execute(
        'SELECT sword FROM entries WHERE instr(record_json, ?) > 0', (chr(CP),))]
    db.close()
    return out


def unihan_identity():
    fields = {'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource', 'kIRG_KSource'),
              'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu', 'kMorohashi'),
              'Unihan_Variants.txt': ('kSemanticVariant', 'kTraditionalVariant', 'kSimplifiedVariant'),
              'Unihan_Readings.txt': ('kDefinition', 'kMandarin', 'kJapanese')}
    family = (CP, HEADWORD)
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
    """The same-form searches; candidates keep rank/cp/distance, facts go in the conclusion prose."""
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
    """Per contour: exact bounds (BoundsPen) and signed control-polygon area."""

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
    """Scan specks: isolated ink islands, i.e. tiny contours with positive area."""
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
    """Per-anchor facts and where each anchor would put the target."""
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
    """Anchors cut at about the target's print size and drawn like their font glyph."""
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


def calibration_conclusion(anchors, target, measured, primary):
    """The prose reads its numbers off the table; none are typed by hand."""
    members, median, rule = same_print_class(anchors, target)
    assert members and median == PRIMARY, f'class rule picked U+{median}, not U+{PRIMARY} ({members})'
    mate = anchors[median]
    printed = {row['codepoint']: row for row in measured}
    peaks = sorted(row['ncc_peak'] for row in measured)
    svg_px = {f'U+{key}': [v / 10 for v in row['svg_wh_ink']] for key, row in anchors.items()}
    svg_px[f'U+{CP:04X}'] = [(target['ink'][2] - target['ink'][0]) / 10, (target['ink'][3] - target['ink'][1]) / 10]
    off = [key for key in printed
           if max(abs(a - b) for a, b in zip(printed[key]['print_ink_wh'], svg_px[key])) > PRINT_TOL]
    def off_name(key):
        if key == f'U+{CP:04X}':
            return f'{chr(CP)}（目标，{key}）'
        return f"{anchors[key[2:]]['char']}（{key}）"
    return (
        f'SVG 坐标系与原刻一致：{len(anchors) + 1} 个字形在原页扫描上各命中一处（相关峰 {peaks[0]:.2f}–{peaks[-1]:.2f}），'
        + (f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px）。' if not off else
           f'SVG 尺寸与原刻墨迹大体吻合，例外（相差超过 {PRINT_TOL} px，站方矢量墨框比页上测得略宽，'
           '定位与墨迹框测量不受影响）是 ' + '、'.join(off_name(key) for key in off) + '。')
        + f'本页五个编码字头全部可靠（chamfer '
        + '、'.join(f"{row['char']} {row['shape_chamfer']}" for key, row in sorted(anchors.items()))
        + f'）。目标原刻 {printed[f"U+{CP:04X}"]["print_ink_wh"][0]}×{printed[f"U+{CP:04X}"]["print_ink_wh"][1]} px。'
        f'同档（宽高都与目标相差不超过 {CLASS_TOL:.0%}）'
        + (f'恰 {len(members)} 成员：'
           + '、'.join(f"{anchors[k]['char']} U+{k}（{anchors[k]['print_wh'][0]}×{anchors[k]['print_wh'][1]}）" for k in members)
           + (f'——奇数类、取 scale_ink 居中的 {mate["char"]} U+{PRIMARY}（scale_ink {mate["scale_ink"]}）为主锚'
              if len(members) % 2 else
              f'——偶数类、无唯一居中者，取原刻尺寸更接近目标的 {mate["char"]} U+{PRIMARY}（scale_ink {mate["scale_ink"]}）为主锚')
           if len(members) != 1 else
           f'只有 {anchors[members[0]]["char"]} U+{members[0]}（{anchors[members[0]]["print_wh"][0]}×{anchors[members[0]]["print_wh"][1]}）')
        + '，kangxi_font_patch 以其 SVG 路径框对其字体字形框校准（--anchor-cp）。')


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
    """The target in its .gj line (the single guwen form, then the headword), same size and baseline."""
    size, cell, base = 200, 260, 250
    family = ImageFont.truetype(str(backup_path()), size)
    target = ImageFont.truetype(str(target_font), size)
    chars = [*GUWEN, HEADWORD]
    img = Image.new('L', (cell * len(chars), 340), 255)
    draw = ImageDraw.Draw(img)
    for i, cp in enumerate(chars):
        x = i * cell + (cell - size) // 2
        face = target if cp == CP else family
        draw.rectangle((x, base - size * 0.88, x + size, base + size * 0.12), outline=215)  # em box
        draw.line((i * cell, base, i * cell + cell, base), fill=170)  # baseline
        draw.text((x, base), chr(cp), font=face, fill=0, anchor='ls')
    img.crop((0, 20, img.width, 320)).save(FIGURES / f'lineup-{label}.png')


def page_context(ink_bbox, margins=(240, 200, 240, 240)):
    """The guwen under the 深 headword, middle of the page; the target framed in red."""
    x0, y0, x1, y1 = ink_bbox
    left, top, right, bottom = margins
    page = Image.open(PAGE).convert('RGB')
    box = (max(0, x0 - left), max(0, y0 - top), min(page.width, x1 + right), min(page.height, y1 + bottom))
    im = page.crop(box)
    draw = ImageDraw.Draw(im)
    draw.rectangle((x0 - box[0] - 6, y0 - box[1] - 6, x1 - box[0] + 6, y1 - box[1] + 6), outline='#c43b32', width=2)
    im.resize((round(im.width * 1.6), round(im.height * 1.6)), Image.LANCZOS).save(FIGURES / 'page-context.png')


def hidden_glyph_check(font_path):
    """Is the form reachable in the font without a cmap entry?"""
    with TTFont(font_path, lazy=False) as font:
        cmap = font.getBestCmap()
        order = font.getGlyphOrder()
        return {'cmap_subtables': [{'subtable': [t.platformID, t.platEncID, t.format], 'entries': len(t.cmap),
                                    'has_target': CP in t.cmap} for t in font['cmap'].tables],
                'unmapped_glyphs': sorted(set(order) - set(cmap.values())),
                'has_format_14': any(t.format == 14 for t in font['cmap'].tables),
                'has_GSUB': 'GSUB' in font}


def block_coverage():
    """Ext-B facts for guji-large: how much of the block it carries, and the target's run of neighbours."""
    out = {}
    for name in ('guji-large', 'guji-plane0', 'guji-plane2', 'guji-planef'):
        keys = sorted(TTFont(FONTS / f'{name}.ttf', lazy=True).getBestCmap())
        row = {'ext_b_codepoints': len([c for c in keys if 0x20000 <= c <= 0x2A6DF])}
        if name == 'guji-large':
            row['around_target'] = {f'U+{c:04X}': c in keys for c in range(CP - 8, CP + 9)}
        out[name] = row
    return out


def identity_conclusion(identity, coverage):
    """Read off the Unihan fields and the coverage facts; nothing typed by hand."""
    mine, head = identity[f'U+{CP:04X}'], identity[f'U+{HEADWORD:04X}']
    ids_text = identity['IDS'].get(f'U+{CP:04X}', {}).get('IDS', IDS_TEXT)
    around = coverage['guji-large']['around_target']
    present = [k for k, v in around.items() if v]
    missing = [k for k, v in around.items() if not v]
    return (f"Unihan kKangXi {mine['kKangXi']}（𣸧 在字典正文的位置，与深条 {head['kKangXi']} 同页相邻一列——"
            f"kSemanticVariant {mine['kSemanticVariant']} 与深条的 {head['kSemanticVariant']} 同向互证；"
            f"站方全库仅深条一处用本字、page_chars 无独立行，如实两记）；kRSUnicode {mine['kRSUnicode']}、"
            f"kTotalStrokes {mine['kTotalStrokes']}、CHISE {ids_text}。"
            f"站方「深」条 record_json 的 guwen 字段＝𣸧（单形）、语料 {PAGE_NO}.gj 古文行、ctext（同字，条末无考證按语，"
            f"另收 𣸧 为同义字条回指深）与原页刻形位置一致：深 字头下唯一一个「古文」字形。"
            f"guji-large 收 Ext-B {coverage['guji-large']['ext_b_codepoints']:,} 个码位；"
            f"在目标前后各 8 个码位里，在库的有 {'、'.join(present)}，缺的有 {'、'.join(missing)}——零散缺口。"
            f"plane2 已有同码位宋体形（对站方 SVG 的 chamfer 见 shape_sweep，宋体写法与木刻刻形不同），"
            f"渲染图大字栈不含 plane2 故补前落豆腐。本轮无转录分歧。")


def sweep_conclusion(sweeps):
    """"Not found" stated with what was swept and how far the review went (spec v2 §3.1)."""
    font_a = sweeps['A']['fonts'][0]
    swept_b = '、'.join(f"{f['font'].replace('.ttf', '').replace('guji-plane', 'plane').replace('guji-large', 'large')} {f['swept']:,}" for f in sweeps['B']['fonts'])
    reviewed = {f['font']: f['reviewed'] for f in sweeps['B']['fonts']}
    plane2 = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-plane2.ttf')
    large = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-large.ttf')
    own = next((c['rank'] for c in plane2['candidates'] if c['cp'] == f'U+{CP:04X}'), None)
    top_a = font_a['candidates'][0]
    gap = font_a['candidates'][0]['distance'] - font_a['candidates'][1]['distance']
    water_family = [c for c in large['candidates'] if c['distance'] <= 1.32]
    kin = json.loads((OUT / 'kin-u3d31.json').read_text())
    return (f'未发现同形字。A 扫了 planef {font_a["swept"]:,} 个码位、复核前 {font_a["reviewed"]} 名，'
            f'头名 {top_a["cp"]} {top_a["distance"]:.2f}（领先 {abs(gap):.2f}，厂商 PUA 区无 IDS 行）。'
            f'B 一条命令扫了 {swept_b} 个码位，各复核前 {max(reviewed.values())} 名；逐个对照部件'
            f'（本轮视觉端点恢复可用：两判与叠图矛盾处按既往教训以客观通道定谳，甄别记录 evidence/u23e27/kin-u3d31.json）。'
            f'plane2 的' + (f'第 {own} 名是同一字符的宋体形 U+{CP:04X}' if own else
                           f'前 {reviewed["guji-plane2.ttf"]} 名里没有 U+{CP:04X}——宋体写法与木刻刻形不同'
                           '（同码跨体叠图 0.269，见 kin-u3d31.json 的 cross_style_same_char），同码不同形不算同形字命中。')
            + f'plane0／plane2 候选是 ⿰氵X 左右系远亲（羗、畫、賓、鳧、𡕩…右部件均非 ⿱㓁𡗜）。'
            f'大字头名 U+3D64（{water_family[0]["distance"]:.2f}，无本地 IDS 行，Unihan「to overflow」shà，水部远亲）；次名 U+3D31 㴱'
            f'（{water_family[1]["distance"]:.2f}）是深系近亲（Unihan kDefinition「ancient form of 深」，站方另立字头 @3059），'
            f'同源叠图 {kin["same_lineage"]["station_23e27_vs_station_3d31_3059"]} 落异字区段（同字定标 '
            f'{min(kin["same_lineage"]["station_svg_vs_own_glyph_anchors"]):.3f}＋、异字同部 '
            f'{kin["same_lineage"]["station_shen_vs_station_fu_crosschar"]}）——视觉模型两次判同被否证，近亲而非同形；'
            f'其后 U+7042 ⿰氵爵、U+2411A（无本地 IDS 行）、U+7037 ⿰氵翼、U+7051 ⿰氵麗 等（'
            + '、'.join(f"{c['cp']} {c['distance']:.2f}" for c in water_family[3:7])
            + '）同为水部远亲。'
            f'排名不是穷尽证明。本次写入的是大字字体的康熙刻形，属标准码位，不涉及另开字位。')


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    assert PRIMARY in ANCHORS, 'PRIMARY not set'
    FIGURES.mkdir(parents=True, exist_ok=True)
    large = font_facts(LARGE)
    assert not large['covers_target'] and large['sha256'] == BEFORE_SHA, 'unexpected guji-large baseline'
    assert sha(backup_path()) == BEFORE_SHA, 'hash-named backup of the pre-patch font is missing'
    assert sha(SERVED) == sha(TARGET), 'served copy differs from the frozen target SVG'
    measured = print_measure()
    assert min(row['ncc_peak'] for row in measured) >= MIN_PEAK, f'weak match on the page scan: {measured}'
    anchors, target = calibration(LARGE, measured)
    members, median, rule = same_print_class(anchors, target)
    assert members and median == PRIMARY, f'class rule picked {median}, not {PRIMARY} ({members})'
    assert not target['specks'], 'target carries specks'
    with TTFont(LARGE, lazy=True) as font:
        cmap = font.getBestCmap()
        siblings = ({'（本页古文仅此一形，无同线兄弟）': None} if not [c for c in GUWEN if c != CP]
                    else {f'U+{cp:04X}': cp in cmap for cp in GUWEN if cp != CP})
        siblings['同页另一古文 U+240B8 𤂸（淳条，ord6）在库'] = 0x240B8 in cmap
    sweeps = sweep_review()
    assert sweeps['A']['fonts'][0]['swept'] > 40000 and len(sweeps['B']['fonts']) == 4, 'sweep evidence incomplete'
    assert not any(c['cp'] == f'U+{CP:04X}' for f in sweeps['B']['fonts'] for c in f['candidates']), \
        'the target codepoint itself ranked in a sweep — revisit the conclusion prose before capturing'
    identity = unihan_identity()
    coverage = block_coverage()
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': f'U+{CP:04X} 补录前的身份、同形字搜索复核、字体覆盖与校准快照（查询动因：用户要求补录；@{PAGE_NO} 深字头古文唯一一形；四源一致、无转录分歧）',
        'identity': {
            'char': chr(CP), 'codepoint': f'U+{CP:04X}', 'unicode_status': 'standard-codepoint-confirmed',
            'structure': IDS_TEXT, 'block': 'CJK Ext B（U+20000–U+2A6DF）',
            'page': PAGE_NO, 'site_headword': '3000s/3014-03-K0000.svg',
            'station_index': f'K0000（codepoint 列为空）；@{PAGE_NO} 第三枚缩略图（ord 2，紧跟 深）即本字形——深 的古文；'
                             '本页五个编码字头的 SVG 与目标 WD-2T 均缺件，五锚字自站方图床补抓、目标自已服务副本复制后冻结',
            'station_detail_guwen': '站方 深 词条 record_json 的 guwen 字段＝𣸧（单形）；站方全库仅此一处用本字（entries 无本字词条行、page_chars 无独立行）',
            'ctext_kangxi': CTEXT_KANGXI,
            'unihan': identity,
            'guwen_siblings_in_guji_large': siblings,
            'ext_b_coverage_before': coverage,
            'hidden_glyph_check': hidden_glyph_check(backup_path()),
            'kin_disambiguation': 'evidence/u23e27/kin-u3d31.json（B 扫查次名 U+3D31 㴱 与目标的同形甄别：叠图定谳不同形，视觉两判被否证）',
            'conclusion': identity_conclusion(identity, coverage)},
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md v2 §3.1',
            'checkpoint_A': {'when': '动手分析之前', 'query': '站方 SVG 栅格（440 px，白底）', 'evidence': 'shape-sweep-A.json',
                             'sheets': sweeps['A']['review_sheets'], **{k: sweeps['A'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['A']['fonts']},
            'checkpoint_B': {'when': '第一版粗字形之后、任何校准之前',
                             'query': 'rough-query.png（/tmp 字体副本上按主锚 淲 临时校准转出的字形，220 px／440 画布；干跑记录 dry-run.json；比例与最终标尺同法）',
                             'dry_run': 'dry-run.json', 'evidence': 'shape-sweep-B.json',
                             'sheets': sweeps['B']['review_sheets'], **{k: sweeps['B'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['B']['fonts']},
            'conclusion': sweep_conclusion(sweeps)},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGE), 'page_sha256': sha(PAGE),
                   'anchor_sources': '本页七件 SVG：目标 K0000 自已服务副本复制（3000s 已部署）；五个编码字头与近亲甄别件 '
                                     '（@3059 㴱）自站方图床补抓后冻结（文件头 <?xml 已逐一核对；目标与已服务副本 sha256 一致）'},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，栈内无 plane2，补前落系统回退（豆腐框）',
            'headword_strip': 'GujiLarge 判缺后按设计改显站点 SVG 图片（3014-03-K0000.svg 在库）',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane2，补前显示 plane2 的宋体形'},
        'calibration': {
            'method': 'kangxi_font_patch.calibrate：主锚字形 bbox × 主锚 SVG 路径 bbox 对齐求统一 scale；另按去噪点后的墨迹框重算（scale_ink 等），以归一化 chamfer 核对每个锚字的 SVG 与其字体字形是否同一写法（shape_chamfer）；print_measure 把各 SVG 以 0.1 px/单位渲染后与原页扫描做归一化互相关定位，再量墨迹框',
            'class_rule': f'同档＝原刻宽高都与目标相差不超过 {CLASS_TOL:.0%}，且 shape_chamfer ≤ {RELIABLE_CHAMFER}、横纵 scale 相对差 ≤ {RELIABLE_ANISO:.0%}；主锚＝同档里 scale 居中的那个；同档有两个成员、没有唯一居中者时，取原刻尺寸更接近目标的那个；同档为零的两档回退见 #42／#45',
            'anchors': anchors, 'target': target, 'print_measure': measured,
            'same_print_class': members, 'primary': PRIMARY, 'class_rule_applied': rule,
            'conclusion': calibration_conclusion(anchors, target, measured, PRIMARY)},
        'annotation': {**annotation_now(), 'note': '该页为加页流程新页、尚未入库；正文古文行已含目标码位（出现次数见 target_occurrences）；本次不改 .gj'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context(measured[-1]['print_ink_bbox'])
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


def table_bytes(a_path, b_path):
    """Compiled size of each table before and after."""
    with TTFont(a_path, recalcTimestamp=False, lazy=True) as a, TTFont(b_path, recalcTimestamp=False, lazy=True) as b:
        return {tag: [len(a.reader[tag]), len(b.reader[tag])] for tag in sorted(b.reader.keys()) if a.reader[tag] != b.reader[tag]}


def replay(directory):
    """Re-run the same tool path on the backup and compare compiled tables with production."""
    copy = Path(directory) / 'guji-large.ttf'
    copy.write_bytes(backup_path().read_bytes())
    args = argparse.Namespace(cp=CP, svg=str(TARGET),
                              anchor_svg=str(SRC / ANCHORS[PRIMARY]), anchor_cp=int(PRIMARY, 16),
                              transform=None, gate=GATE)
    result = kfp.patch_font(str(copy), args)
    differing = table_diff(copy, LARGE)
    with TTFont(copy, lazy=True) as a, TTFont(LARGE, lazy=True) as b:
        tags = sorted(a.reader.keys())
        head = {k: [getattr(a['head'], k), getattr(b['head'], k)] for k in ('checkSumAdjustment', 'modified')}
    assert set(differing) <= {'head'}, f'unexpected replay difference: {differing}'
    return {'method': '对补前哈希备份的临时副本重放 kangxi_font_patch.patch_font（同一锚定函数路径、含验证闸），逐表比较编译字节',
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
                        'line_hmtx': {f'U+{cp:04X}': list(font['hmtx'][cmap[cp]]) for cp in (*[c for c in GUWEN if c != CP], HEADWORD)},
                        'compiled_sha256': hashlib.sha256(glyph.compile(font['glyf'])).hexdigest()}
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD, 0x20AA5, 0x2C1CC, 0x2174F, 0x21D4F, 0x21D13, 0x24548, 0x2845F, 0xE816, 0x2356A, 0x22FF9)}
        mates = {}
        for cp in (*[c for c in GUWEN if c != CP], HEADWORD, int(PRIMARY, 16)):
            g = font['glyf'][cmap[cp]]
            mates[f'U+{cp:04X}'] = [g.xMax - g.xMin, g.yMax - g.yMin]
    assert all(retained.values()), f'earlier inserts not retained: {retained}'
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    chamfer = lambda other: round(kfp.chamfer(reference, kfp.norm_ink(other)), 3)  # noqa: E731
    primary_svg = SRC / ANCHORS[PRIMARY]
    primary_score = round(kfp.chamfer(kfp.norm_ink(kfp.rasterize_svg(str(primary_svg))),
                                       kfp.norm_ink(render(LARGE, chr(int(PRIMARY, 16))))), 3)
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
                    f'--svg {display(TARGET)} --cp {CP:04X} '
                    f'--anchor-svg {display(primary_svg)} --anchor-cp {PRIMARY}'),
        'tool': 'tools/fonts/kangxi_font_patch.py（锚定模式：同档五成员中 scale_ink 居中的 淲 U+6DF2 校准；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': f'{CP:04X}',
                 'anchor_svg': display(primary_svg), 'anchor_cp': f'U+{PRIMARY}', 'gate': GATE,
                 'anchor_source': 'audit calibration（同档五成员 㴉／深／𣶑／淲／淳 的 scale_ink 居中者）'},
        'transform_choice': (
            f'锚定校准：主锚 {audit["calibration"]["anchors"][PRIMARY]["char"]} U+{PRIMARY}'
            f'（原刻 {audit["calibration"]["anchors"][PRIMARY]["print_wh"][0]}×{audit["calibration"]["anchors"][PRIMARY]["print_wh"][1]}，'
            f'scale_ink {audit["calibration"]["anchors"][PRIMARY]["scale_ink"]}）；同档成员详见 audit.json calibration 的 same_print_class 与 conclusion'),
        'result': {'glyph': glyph_result, 'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_anchor_same_method': primary_score, 'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；参考值＝主锚的 SVG 对其字体字形同法得分（chamfer_anchor_same_method），以及先例 U+2C1CC 0.024、U+2174F 0.062、U+21D4F 0.027、U+21D13 0.016、U+20AA5 0.019、U+201DD 0.033、U+23C9D 0.044、U+2845F 0.044、U+E816 0.019、U+2356A 0.075、U+22FF9 0.033',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'table_bytes_changed': table_bytes(backup_path(), LARGE),
        'ext_b_coverage_after': block_coverage(),
        'line_mates': {'note': '字头 深 与主锚 淲 在 guji-large 里的宽×高（古文仅此一形、无同线兄弟；同页另一古文 𤂸 亦在库）；新字形的宽×高应与它们同量级',
                       'widths': {k: v[0] for k, v in mates.items()}, 'heights': {k: v[1] for k, v in mates.items()}},
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': f'无。{PAGE_NO:04d}.gj 为加页流程新页（尚未入库），古文行已含目标码位；本次不改 .gj（该页当时的状态见 annotation_now）',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': CACHE_VERSION,
        'visual': {'comparison': 'figures/u23e27/comparison.png：站方 SVG / 补录后 guji-large / plane2 同码位',
                   'lineup': 'figures/u23e27/lineup-before.png 与 lineup-after.png：古文与字头 深 同字号同基线，补前目标位由 plane2 顶替',
                   'page_context': 'figures/u23e27/page-context.png：原页扫描——深 字头下方的古文（红框为目标）',
                   'sweep_sheets': 'figures/u23e27/sheet-A-*.png、sheet-B-*.png：两个检查点的复核图（视觉端点本轮可用；其同形误判与叠图定谳见 evidence/u23e27/kin-u3d31.json）',
                   'kin_disambiguation': 'evidence/u23e27/kin-u3d31.json：B 次名 U+3D31 㴱 的同形甄别（叠图 0.438 异字区段、轮廓 13 vs 8、站方分立字头）'},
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
                  f"scale {row['scale_ink']} (raw {row['scale_raw_tool']}) aniso {row['anisotropy']} chamfer {row['shape_chamfer']} "
                  f"specks {len(row['specks'])} reliable {row['reliable']}")
        print('target', target)
        print('peaks', [(r['codepoint'], r['ncc_peak']) for r in rows])
        members, median, rule = same_print_class(table, target)
        print('class', [(k, table[k]['scale_ink']) for k in members], 'primary', median, rule)
    else:
        capture() if opts.capture else verify()
