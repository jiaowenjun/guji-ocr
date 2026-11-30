#!/usr/bin/env python3
"""Capture the U+2C1CC baseline or verify its recorded insertion into guji-large.

The glyph is the second of the five guwen forms of 厥 on @752 (⿱氏可). The
station indexes it as K0000 (no glyph in its own font), but its detail record
for 厥 writes the forms as 「氒、𬇌、𨈑、𨈐、𣅞」, so this is a standard
codepoint, not a PUA slot. guji-large carries BMP and Ext-B only; Ext E is a
range the font had never been written to before.

Source is the station's K0000 head SVG, placed through kangxi_font_patch.py by
a same-page anchor from the target's print-size class. Under
docs/font-replenishment-spec.md v2 the same-form search (checkpoints A and B,
evidence shape-sweep-A/B/B-planef40.json) comes before any calibration; this
script only reads those files and carries the review notes into audit.json.

Adapted from verify_u20aa5.py. Differences: the local IDS lookup accepts both
key forms of the CHISE files (BMP files use U+XXXX, Ext-B files U-XXXXXX); a
hidden-glyph check is written into the audit; the deepened planef ranking is
carried alongside B; every sentence about the headword's print class is read
off the table.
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
OUT = ROOT / 'docs/research/evidence/u2c1cc'
FIGURES = ROOT / 'docs/research/figures/u2c1cc'
SRC = ROOT / 'tools/fonts/sources/u2c1cc-0752'
TARGET = SRC / 'target-0752-14-K0000.svg'
# Every same-page glyph that guji-large carries and the station has an SVG for:
# the eleven encoded headwords plus five K0000 forms (four guwen of 厥 and the
# guwen of 厠, which the station's detail record writes as U+2855F).
ANCHORS = {'20A78': 'anchor-0752-01-02365-20A78.svg', '20A79': 'anchor-0752-02-02366-20A79.svg',
           '53A0': 'anchor-0752-03-02367-53A0.svg', '2855F': 'anchor-0752-04-K0000.svg',
           '53A1': 'anchor-0752-05-02368-53A1.svg', '20A7A': 'anchor-0752-06-02369-20A7A.svg',
           '20A7B': 'anchor-0752-07-02370-20A7B.svg', '20A7C': 'anchor-0752-08-02371-20A7C.svg',
           '20A7D': 'anchor-0752-09-02372-20A7D.svg', '53A4': 'anchor-0752-10-02373-53A4.svg',
           '539C': 'anchor-0752-11-02374-539C.svg', '53A5': 'anchor-0752-12-02375-53A5.svg',
           '6C12': 'anchor-0752-13-K0000.svg', '28211': 'anchor-0752-15-K0000.svg',
           '28210': 'anchor-0752-16-K0000.svg', '2315E': 'anchor-0752-17-K0000.svg'}
PRIMARY = '20A7A'  # checked at capture time: the only member of the target's print-size class (95×113 px for a 97×109 px target)
CLASS_TOL = 0.05  # both print dimensions within 5 % of the target's
PRINT_TOL = 5  # pixels: a station SVG's ink box vs the ink measured on the page scan
MIN_PEAK = 0.75  # normalized correlation peak of an SVG on the page scan
RELIABLE_CHAMFER, RELIABLE_ANISO = 0.1, 0.03
HEADWORD = 0x53A5  # 厥
GUWEN = (0x6C12, 0x2C1CC, 0x28211, 0x28210, 0x2315E)  # the five guwen forms, station order; the target is the second
OTHER_K0000 = 0x2855F  # 𨕟, guwen of 厠 (0752-04-K0000)
PAGE_NO = 752
PAGE = Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/0752.jpg')
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/0000s/0752-14-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0x2C1CC
NAME = 'u2C1CC'
IDS_TEXT = '⿱氏可'
GATE = 0.15
BEFORE_SHA = '0bd322b87ef22b88e41911310e30bdc1f6f0b36426a98e38decdf25694c85250'
SPECK_AREA = 2000  # SVG units²; an isolated ink island this small is a scan speck (holes are negative)
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']
CACHE_VERSION = '001021-2bd6e-2e85-2023f-23c9d-201dd-20aa5-2c1cc'
CTEXT_KANGXI = {'url': 'https://ctext.org/dictionary.pl?if=gb&char=厥',
                'text': '厥：〔古文〕氒〈氏下可〉𨈑𨈐𣅞《唐韻》《集韻》《韻會》𠀤居月切，音蕨。……因爲國號。',
                'note': 'ctext 把第二个古文写成描述式〈氏下可〉；条末无考證按语（2026-11-26 抓原始页面逐字核对）'}
# Part-by-part review of every candidate the sweeps listed (spec v2 §3.1). Descriptions
# not backed by a local IDS line are what the magnified sheet shows; no character is named there.
SWEEP_NOTES = {
    'A': {'U+F4805': '篆体：左竖两横，右边草头形与两层圆框，无 氏／可 结构',
          'U+FC71C': '篆体：弧顶下交叉笔画，下接流线',
          'U+F3D33': '篆体：左长竖带钩，右网格与卷曲',
          'U+F3E05': '篆体：多道横画夹网格，底部两腿',
          'U+F4521': '篆体：左「車」形方框，右交叉笔画'},
    'B': {
        'guji-plane0.ttf': {
            'U+671E': '⿱其月（朞）', 'U+FE52': '实心圆点（小句号）', 'U+FF0E': '实心圆点（全角句号）',
            'U+311E': '注音符号 ㄗ', 'U+BE14': '谚文音节：ㅡㅂ 下 ㄷ', 'U+BE21': '谚文音节，与 U+BE14 近形',
            'U+5BFD': '⿱爫寸（寽）', 'U+7737': '⿱龹目（眷）', 'U+B958': '谚文音节', 'U+8AC5': '⿱其言（諅）',
            'U+4275': '竹头下横画、目形与月形密笔（目测）', 'U+98EC': '⿱龹良（飬）',
            'U+440C': '卝头下月形（目测）', 'U+BD88': '谚文音节', 'U+310C': '注音符号 ㄌ',
            'U+43B9': '爫米头下 𠂤 形密笔（目测）', 'U+2FB9': '康熙部首 139（香）', 'U+9999': '⿱禾日（香）',
            'U+84C7': '⿱艹骨（蓇）', 'U+8B7D': '⿱與言（譽）'},
        'guji-plane2.ttf': {
            'U+2C1CC': '同一字符的宋体形——plane2 自带的标准码位字形，不是别的码位下的刻形',
            'U+22352': '⿱&CDP-8759;廾（𢍒）', 'U+26D7E': '草头下 老 形',
            'U+2B260': '草头下撇捺与 曾 形', 'U+2C776': '草头下 昔', 'U+20336': '⿱𠂹亏（𠌶）',
            'U+2684C': '齿形一对下 月', 'U+269A5': '齿形一对（内有 ㄈ）下 月', 'U+2578C': '禾旁下 百',
            'U+2576F': '禾旁下 丌 形', 'U+26304': '⿱罒𦥑 下 曶 形', 'U+2B26B': '草头龵下 甘',
            'U+2C729': '草头下 香', 'U+2E624': '廿形头下 言 形', 'U+26E5B': '草头𦥑下 弓',
            'U+29A58': '撇捺一对下 骨 形', 'U+115C4': '实心菱形（悉昙文字）', 'U+115D6': '圆圈组合符号（悉昙文字）',
            'U+2C464': '草头下 眷', 'U+2E9FC': '其形头下 丌 形'},
        'guji-planef.ttf': {
            'U+F4805': '篆体：左竖两横，右边草头形与两层圆框', 'U+FC71C': '篆体：弧顶下交叉笔画，下接流线',
            'U+F3D33': '篆体：左长竖带钩，右网格与卷曲', 'U+F4521': '篆体：左「車」形方框，右交叉笔画',
            'U+F3E05': '篆体：多道横画夹网格，底部两腿',
            'U+F4E80': '篆体：左 方 形加方框，右两个叠环与交叉线', 'U+F3ACE': '篆体：木形与椭圆眼状、弯曲身尾',
            'U+F39C6': '篆体：数条竖笔带 卅 形尖叉', 'U+F4D95': '篆体：左 韭 形叠横，右流线',
            'U+F5745': '篆体：与 U+F4D95 近形', 'U+F4A5C': '篆体：横画下螺旋与两足',
            'U+F92CC': '篆体：丅形双茎下两个圆圈', 'U+F526A': '篆体：左 馬 形网格，右三角顶',
            'U+F48DA': '篆体：左 馬 形网格，右两个圆环', 'U+F537F': '篆体：竖笔、网格与弯钩',
            'U+F5380': '篆体：与 U+F537F 近形', 'U+F395A': '篆体：竖笔下一个环',
            'U+F552E': '篆体：两个田形网格下两条弯腿', 'U+F57B0': '篆体：大网格下交叉与两腿',
            'U+F39E9': '篆体：竖笔、小环与交叉'},
        'guji-large.ttf': {
            'U+660F': '⿱氏日（昏）——上部同 氏，下部是 日 不是 可：近亲，不是同形',
            'U+8073': '⿱從耳（聳）', 'U+24BC1': '上 氏、下三横两竖（目测）——近亲，不是同形',
            'U+3C52': '上 出 下 可（目测）——下部同 可，上部不是 氏：近亲，不是同形', 'U+26817': '忄旁下目形（目测）',
            'U+7540': 'IDS 原文 ⿱田丌', 'U+662C': '⿱民日（昬）——上部近 氏，下部是 日：近亲，不是同形',
            'U+8072': '⿱殸耳（聲）', 'U+4441': '一对 又 形头下 育 形（目测）', 'U+440C': '卝头下月形（目测）',
            'U+24C33': '横下 不 形与 田（目测）', 'U+265A8': '制 形加刂（目测）', 'U+84C7': '⿱艹骨（蓇）',
            'U+43FF': '草头下 宀 形密笔（目测）', 'U+8071': '⿱敖耳（聱）', 'U+2888B': '一对 埶 头下 曶 形（目测）',
            'U+25BFD': '埶 形头下 可（目测）——下部同 可，上部不是 氏：近亲，不是同形', 'U+22419': '⿱殸弓（𢐙）',
            'U+267DD': '癸 形头下 骨 形（目测）', 'U+2671A': '埶 形头下 骨 形（目测）'}},
    'B40': {  # planef, ranks 21-40
        'U+F4B95': '篆体：上部两个网格，下部大弧', 'U+F4F17': '篆体：带叉的竖茎、椭圆网格与两足',
        'U+F48F0': '篆体：馬形网格、田字框与皿形底', 'U+F3460': '篆体：三个出字形尖顶下交叉',
        'U+F49B7': '篆体：网格与长弧', 'U+F9428': '篆体：双茎、方框与带足椭圆',
        'U+F527E': '篆体：三个 埶 头形尖叉', 'U+F4806': '篆体：茎、网格与钩',
        'U+F4C68': '篆体：叠环与横条（壽 形）', 'U+F47F9': '篆体：韋形网格与弯曲的 申 形',
        'U+F5288': '篆体：带叉网格与弯线', 'U+F93A5': '篆体：叉尖、椭圆与梳齿',
        'U+F4F16': '篆体：带叉竖茎与梯格', 'U+F43E4': '篆体：椭圆与叠横',
        'U+F451F': '篆体：車形网格与环', 'U+F43E0': '篆体：横条、环与椭圆',
        'U+F48BF': '篆体：馬形网格、椭圆与竖茎', 'U+F4C01': '篆体：网格与折线',
        'U+F5247': '篆体：叠横与弯线', 'U+F4703': '篆体：叉尖与网格'}}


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
    db = sqlite3.connect(CRAWL_DB)
    columns = ('page', 'ord', 'page_seq', 'entry_no', 'k_code', 'codepoint', 'char', 'svg')
    out = {'page_chars': [dict(zip(columns, row)) for row in db.execute(
        f'SELECT {", ".join(columns)} FROM page_chars WHERE page={PAGE_NO} ORDER BY ord')]}
    wanted = [('headword_jue', HEADWORD), ('si_53A0_guwen_is_2855F', 0x53A0), ('guwen_2855F', OTHER_K0000),
              ('guwen_6C12', GUWEN[0]), ('guwen_28211', GUWEN[2]), ('guwen_28210', GUWEN[3]), ('guwen_2315E', GUWEN[4])]
    out['entry_rows'] = {}
    for key, cp in wanted:
        out['entry_rows'][key] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (cp,)).fetchone()[0]
        row = db.execute('SELECT record_json, fetched_at FROM entries WHERE codepoint=?', (cp,)).fetchone()
        if row:
            record = json.loads(row[0])
            out[key] = {k: record.get(k) for k in ('sword', 'unicode', 'guwen', 'radical', 'total_strokes', 'pinyin',
                                                   'tongwen_edition', 'wuying_edition', 'pua_other', 'source')}
            out[key]['text_paragraphs'] = record.get('text_paragraphs')
            out[key]['fetched_at'] = row[1]
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0]
    db.close()
    return out


def unihan_identity():
    fields = {'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource'),
              'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu', 'kMorohashi'),
              'Unihan_Variants.txt': ('kSemanticVariant',),
              'Unihan_Readings.txt': ('kDefinition', 'kMandarin', 'kJapanese')}
    wanted = {f'U+{cp:04X}' for cp in (CP, HEADWORD, *GUWEN, OTHER_K0000)}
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
            # BMP files key their lines U+XXXX; the Ext-B files U-XXXXXX
            if line[:2] not in ('U+', 'U-'):
                continue
            try:
                cp = int(line[2:].split('\t')[0], 16)
            except ValueError:
                continue
            parts = line.split('\t')
            if len(parts) == 3 and cp in {CP, HEADWORD, *GUWEN, OTHER_K0000}:
                ids[f'U+{cp:04X}'] = {'char': parts[1], 'IDS': parts[2]}
            rows += 1
        files.append({'file': path.name, 'rows': rows})
    out['IDS'] = ids
    out['IDS_files'] = files
    out['IDS_boundary'] = ('本地 CHISE IDS 快照只有 Basic 与 Ext-B 的 U+20000–U+23FFF 两段；U+2C1CC 属 Ext E，'
                           '不在快照里。它的结构取自 ctext 的描述式〈氏下可〉、Unihan kRSUnicode 83.5（氏部五画，'
                           '与 kTotalStrokes 9 相合）和原页刻形。')
    return out


def sweep_review():
    """The same-form searches, with every listed candidate's part-by-part review."""
    out = {}
    for mark in ('A', 'B'):
        data = json.loads((OUT / f'shape-sweep-{mark}.json').read_text())
        fonts = []
        for found in data['fonts']:
            (query, top), = found['top'].items()
            notes = SWEEP_NOTES[mark] if mark == 'A' else SWEEP_NOTES[mark][found['font']]
            fonts.append({'font': found['font'], 'path': found['path'], 'sha256': found['sha256'],
                          'swept': found['swept'], 'query': query, 'reviewed': len(top),
                          'candidates': [{'rank': rank, 'cp': c['cp'], 'distance': c['score'], 'parts': notes[c['cp']]}
                                         for rank, c in enumerate(top, 1)]})
        out[mark] = {'generated_at': data['generated_at'], 'seconds': data['seconds'], 'fonts': fonts,
                     'review_sheets': data['review_sheets']}
    deep = json.loads((OUT / 'shape-sweep-B-planef40.json').read_text())
    (found,) = deep['fonts']
    (query, top), = found['top'].items()
    out['B_planef_deep'] = {
        'generated_at': deep['generated_at'], 'seconds': deep['seconds'], 'review_sheets': deep['review_sheets'],
        'why': 'planef 的头名不领先（B 的第 1 名与第 2 名相距不到 0.1），按 E718 一轮的做法加深到前 40 名',
        'fonts': [{'font': found['font'], 'path': found['path'], 'sha256': found['sha256'], 'swept': found['swept'],
                   'query': query, 'reviewed': len(top),
                   'candidates': [{'rank': rank, 'cp': c['cp'], 'distance': c['score'],
                                   'parts': (SWEEP_NOTES['B']['guji-planef.ttf'] if rank <= 20 else SWEEP_NOTES['B40'])[c['cp']]}
                                  for rank, c in enumerate(top, 1)]}]}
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
                  'contours': len(contour_facts(TARGET)), 'print_wh': printed[f'U+{CP:04X}']['print_ink_wh']}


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
    head_key = f'{HEADWORD:04X}'
    head = anchors[head_key]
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
    area = target['print_wh'][0] * target['print_wh'][1]
    fitted = float(intercept + slope * area)
    outside = not min(areas) <= area <= max(areas)
    if head_key in members:
        head_txt = (f'字头 {head["char"]} 本身也在同档（原刻 {head["print_wh"][0]}×{head["print_wh"][1]} px，'
                    f'scale {head["scale_ink"]:.4f}）。')
    elif head['reliable']:
        head_txt = (f'字头 {head["char"]} 本身在原刻 {head["print_wh"][0]}×{head["print_wh"][1]} px（scale {head["scale_ink"]:.4f}），'
                    f'宽高至少一项与目标相差超过 {CLASS_TOL:.0%}，不在同档。')
    else:
        head_txt = (f'字头 {head["char"]} 本身不可靠（字形一致性 chamfer {head["shape_chamfer"]}，原刻 '
                    f'{head["print_wh"][0]}×{head["print_wh"][1]} px），不在同档。')
    return (
        f'SVG 坐标系与原刻一致：{len(anchors) + 1} 个字形在原页扫描上各命中一处（相关峰 {peaks[0]:.2f}–{peaks[-1]:.2f}），'
        + (f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px）。' if not off else
           f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px），例外是 ' + '、'.join(
               f"{chr(CP) if key == f'U+{CP:04X}' else anchors[key[2:]]['char']}（{key}；SVG {svg_px[key][0]:.0f}×{svg_px[key][1]:.0f} px，原刻量得 "
               f"{printed[key]['print_ink_wh'][0]}×{printed[key]['print_ink_wh'][1]} px，相关峰 {printed[key]['ncc_peak']:.2f}）"
               for key in off) + '。')
        + f'可靠的 {len(reliable)} 个锚字 scale 从 {reliable[low]["scale_ink"]:.4f}（{reliable[low]["char"]}）到 '
        f'{reliable[high]["scale_ink"]:.4f}（{reliable[high]["char"]}）——字体把每个字重新装进高度约 '
        f'{heights[len(heights) // 2]} 的框（纵心约 {center_y[len(center_y) // 2]:.0f}），原刻刻得小的字比例大。'
        + head_txt
        + f'目标在原刻 {target["print_wh"][0]}×{target["print_wh"][1]} px。同档＝原刻宽高都与目标相差不超过 '
        f'{CLASS_TOL:.0%} 且写法可靠的锚字，共 {len(members)} 个；取其中 scale 居中的 {main["char"]} U+{median} 为主锚'
        f'（原刻 {main["print_wh"][0]}×{main["print_wh"][1]} px，scale {main["scale_ink"]:.4f}）。'
        + (('同档其余：' + '；'.join(
            f"{anchors[key]['char']} U+{key} {anchors[key]['scale_ink']:.4f}（{(anchors[key]['scale_ink'] - main['scale_ink']) / main['scale_ink']:+.1%}）"
            for key in others) + '。') if others else '')
        + f'旁证：{len(reliable)} 个可靠锚字 scale 的均值 {np.mean(scales):.4f}，按原刻面积线性拟合在目标处的预测 {fitted:.4f}'
        + ('（外推：目标的原刻面积不在可靠锚字的范围 ' + '–'.join(str(a) for a in (min(areas), max(areas))) + ' 之内，这个数只作参考）。'
           if outside else '。')
        + f'不可靠的锚字：' + '；'.join(
            f"{row['char']} U+{key}（字形一致性 chamfer {row['shape_chamfer']}"
            + (f'，横纵 scale 相对差 {row["anisotropy"]:.1%}' if abs(row['scale_x'] - row['scale_y']) / row['scale_ink'] > RELIABLE_ANISO else '')
            + '）' for key, row in anchors.items() if not row['reliable']) + '，只作旁证。')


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
    """The target in its .gj line (the five guwen forms, then 厥), same size and baseline."""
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


def page_context(ink_bbox, margins=(60, 375, 70, 365)):
    """The 厥 headword with 古文 and the five guwen forms; the target framed in red."""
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
    """What each project font carries above Ext-B (Ext E itself is U+2B820–U+2CEA1, 5,762 codepoints)."""
    blocks = [('Ext-C', 0x2A700, 0x2B73F), ('Ext-D', 0x2B740, 0x2B81F), ('Ext-E', 0x2B820, 0x2CEA1),
              ('Ext-F', 0x2CEB0, 0x2EBEF), ('CompatSup', 0x2F800, 0x2FA1F), ('Ext-G', 0x30000, 0x3134F),
              ('Ext-H', 0x31350, 0x323AF)]
    out = {}
    for name in ('guji-large', 'guji-plane0', 'guji-plane2', 'guji-planef'):
        keys = sorted(TTFont(FONTS / f'{name}.ttf', lazy=True).getBestCmap())
        row = {'ext_e_codepoints': len([c for c in keys if 0x2B820 <= c <= 0x2CEA1])}
        if name == 'guji-large':
            above = [c for c in keys if c > 0x2A6DF]
            row['above_ext_b_count'] = len(above)
            row['above_ext_b'] = {label: [f'U+{c:04X}' for c in above if lo <= c <= hi] for label, lo, hi in blocks}
            row['unlisted_above_ext_b'] = [f'U+{c:04X}' for c in above if not any(lo <= c <= hi for _, lo, hi in blocks)]
        out[name] = row
    return out


def identity_conclusion(identity, coverage):
    """Read off the Unihan fields and the block counts; nothing typed by hand."""
    mine, head = identity[f'U+{CP:04X}'], identity[f'U+{HEADWORD:04X}']
    large = coverage['guji-large']
    ext_e = large['above_ext_b']['Ext-E']
    return (f"Unihan kKangXi {mine['kKangXi']}、kIRG_GSource {mine['kIRG_GSource']}，紧随 厥 的 {head['kKangXi']}；"
            f"kRSUnicode {mine['kRSUnicode']}、kTotalStrokes {mine['kTotalStrokes']}；Unihan 没有给这个字 kSemanticVariant。"
            "站方详情元数据、ctext 的描述式〈氏下可〉（条末无考證按语）、Unihan 的部首笔画与原页刻形四者一致：上 氏 下 可。"
            f"guji-large 的码位以 BMP、Ext-A、Ext-B 为主，Ext-B 以上只有 {large['above_ext_b_count']} 个零星码位，"
            f"其中 Ext E 有 {len(ext_e)} 个（{'、'.join(ext_e)}；U+2BD6E 是此前补入的）；U+2C1CC 不在其中，"
            "属整段基本未收而非 v14 个案缺口。"
            "同行另三形 𨈑 U+28211、𨈐 U+28210、𣅞 U+2315E 与 氒 U+6C12 均已在库，唯缺此字。")


def sweep_conclusion(sweeps):
    """"Not found" stated with what was swept and how far the review went (spec v2 §3.1)."""
    font_a = sweeps['A']['fonts'][0]
    swept_b = '、'.join(f"{f['font'].replace('.ttf', '').replace('guji-plane', 'plane')} {f['swept']:,}" for f in sweeps['B']['fonts'])
    reviewed = {f['font']: f['reviewed'] for f in sweeps['B']['fonts']}
    large = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-large.ttf')
    relatives = [c for c in large['candidates'] if '近亲' in c['parts']]
    relative_txt = '、'.join(f"{c['parts'].split('——')[0]} {c['cp']}（{c['distance']:.2f}）" for c in relatives)
    plane2 = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-plane2.ttf')
    own = next((c['rank'] for c in plane2['candidates'] if c['cp'] == f'U+{CP:04X}'), None)
    deep = sweeps['B_planef_deep']['fonts'][0]
    planef = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-planef.ttf')
    gap = planef['candidates'][0]['distance'] - planef['candidates'][1]['distance']
    return (f'未发现同形字。A 扫了 planef {font_a["swept"]:,} 个码位、复核前 {font_a["reviewed"]} 名，全是篆体字形。'
            f'B 扫了 {swept_b} 个码位，各复核前 {max(reviewed.values())} 名；planef 的头名不领先（第 1 名与第 2 名相差 '
            f'{abs(gap):.2f}），加深到前 {deep["reviewed"]} 名。逐个放大对照部件，无一是 {IDS_TEXT}。'
            f'plane2 的' + (f'第 {own} 名是同一字符的宋体形 U+{CP:04X}——小字栈原有的标准码位字形，不是别的码位下的刻形' if own else
                           f'前 {planef["reviewed"]} 名里没有 U+{CP:04X}') + '。'
            f'大字字体里的近亲（不是同形）：{relative_txt}。'
            '木刻查询与宋体设计距离远，排名不是穷尽证明。本次写入的是大字字体的康熙刻形，属标准码位，不涉及另开字位。')


def capture():
    if (OUT / 'audit.json').exists():
        raise SystemExit('Baseline already captured; refusing to overwrite historical evidence')
    assert PRIMARY != 'TBD', 'PRIMARY not set'
    FIGURES.mkdir(parents=True, exist_ok=True)
    large = font_facts(LARGE)
    assert not large['covers_target'] and large['sha256'] == BEFORE_SHA, 'unexpected guji-large baseline'
    assert sha(backup_path()) == BEFORE_SHA, 'hash-named backup of the pre-patch font is missing'
    assert sha(SERVED) == sha(TARGET), 'served copy differs from the frozen target SVG'
    measured = print_measure()
    assert min(row['ncc_peak'] for row in measured) >= MIN_PEAK, f'weak match on the page scan: {measured}'
    anchors, target = calibration(LARGE, measured)
    members, median = same_print_class(anchors, target)
    assert median == PRIMARY, f'the median member of the print-size class is U+{median}, not U+{PRIMARY}'
    assert not anchors[PRIMARY]['specks'] and not target['specks'], 'primary anchor or target carries specks'
    with TTFont(LARGE, lazy=True) as font:
        cmap = font.getBestCmap()
        siblings = {f'U+{cp:04X}': cp in cmap for cp in (GUWEN[0], *GUWEN[2:])}  # the four other guwen forms
    sweeps = sweep_review()
    listed = [(mark, f['font'], c) for mark in ('A', 'B') for f in sweeps[mark]['fonts'] for c in f['candidates']]
    assert sweeps['A']['fonts'][0]['swept'] > 40000 and len(sweeps['B']['fonts']) == 4, 'sweep evidence incomplete'
    assert sweeps['B_planef_deep']['fonts'][0]['reviewed'] == 40, 'deepened planef sweep incomplete'
    assert not any(c['cp'] == f'U+{CP:04X}' and '同一字符' not in c['parts'] for _, _, c in listed), 'a same-form candidate is on record'
    identity = unihan_identity()
    coverage = block_coverage()
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': 'U+2C1CC 𬇌 补录前的身份、同形字搜索复核、字体覆盖与校准快照（查询动因：用户问大字字体是否含该字；@752 厥字头古文五形的第二形）',
        'identity': {
            'char': '𬇌', 'codepoint': 'U+2C1CC', 'unicode_status': 'standard-codepoint-confirmed',
            'structure': IDS_TEXT, 'block': 'CJK Ext E（U+2B820–U+2CEA1）',
            'page': PAGE_NO, 'site_headword': '0000s/0752-14-K0000.svg',
            'station_index': 'K0000（无 entry_no，站方自家字体无此字形）；@752 厥 之后五个 K0000 自上而下为 厥 的五个古文，本字形居第二',
            'station_detail_guwen': '站方 厥 词条 record_json 的 guwen 字段写作「氒、𬇌、𨈑、𨈐、𣅞」，第二个即 U+2C1CC（见 site_records.headword_jue）',
            'ctext_kangxi': CTEXT_KANGXI,
            'unihan': identity,
            'guwen_siblings_in_guji_large': siblings,
            'ext_e_coverage_before': coverage,
            'hidden_glyph_check': hidden_glyph_check(backup_path()),
            'conclusion': identity_conclusion(identity, coverage)},
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md v2 §3.1',
            'checkpoint_A': {'when': '动手分析之前', 'query': '站方 SVG 栅格（440 px，白底）', 'evidence': 'shape-sweep-A.json',
                             'sheets': sweeps['A']['review_sheets'], **{k: sweeps['A'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['A']['fonts']},
            'checkpoint_B': {'when': '第一版粗字形之后、任何校准之前',
                             'query': 'rough-query.png（/tmp 字体副本上以字头 厥 为临时锚字转出的字形，220 px／440 画布；比例与最终校准无关）',
                             'dry_run': 'dry-run.json', 'evidence': 'shape-sweep-B.json',
                             'sheets': sweeps['B']['review_sheets'], **{k: sweeps['B'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['B']['fonts']},
            'checkpoint_B_planef_deep': {'evidence': 'shape-sweep-B-planef40.json', 'why': sweeps['B_planef_deep']['why'],
                                         'sheets': sweeps['B_planef_deep']['review_sheets'],
                                         **{k: sweeps['B_planef_deep'][k] for k in ('generated_at', 'seconds')},
                                         'fonts': sweeps['B_planef_deep']['fonts']},
            'conclusion': sweep_conclusion(sweeps)},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGE), 'page_sha256': sha(PAGE),
                   'anchor_sources': 'K0000 五件取自 WD-2T 本地缓存（与 dev server 提供的副本同哈希）；十一个编码字头的两段名 SVG 取自站方图床 '
                                     'https://p.kangxizidian.com/kxzt/0000s/<名>.svg（文件头 <?xml，已逐一核对）'},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，上列字体全缺，补前落系统回退（豆腐框）',
            'headword_strip': 'GujiLarge 判缺后改显站点 SVG 图片；本页五个 K0000 在爬取库里无字符，按设计直接以图片呈现',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane2，补前显示 plane2 的宋体形'},
        'calibration': {
            'method': 'kangxi_font_patch.calibrate：锚字字形 bbox × 锚字 SVG 路径 bbox 对齐求统一 scale（scale_raw_tool）；另按去噪点后的墨迹框重算（scale_ink 等），以归一化 chamfer 核对每个锚字的 SVG 与其字体字形是否同一写法（shape_chamfer）；print_measure 把各 SVG 以 0.1 px/单位渲染后与原页扫描做归一化互相关定位，再量墨迹框',
            'class_rule': f'同档＝原刻宽高都与目标相差不超过 {CLASS_TOL:.0%}，且 shape_chamfer ≤ {RELIABLE_CHAMFER}、横纵 scale 相对差 ≤ {RELIABLE_ANISO:.0%}；主锚＝同档里 scale 居中的那个',
            'anchors': anchors, 'target': target, 'print_measure': measured,
            'same_print_class': members, 'primary': f'U+{PRIMARY}',
            'conclusion': calibration_conclusion(anchors, target, measured)},
        'annotation': {**annotation_now(), 'note': f'正文已写作 #氒𬇌𨈑𨈐𣅞（U+2C1CC 出现于该行）；本次不改 .gj'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context(measured[-1]['print_ink_bbox'])
    before = [normalized(kfp.rasterize_svg(str(TARGET)))]
    labels = ['site SVG']
    for path, label in ((FONTS / 'guji-plane2.ttf', 'guji-plane2'), (Path.home() / 'Library/Fonts/HanaMinB.ttf', 'HanaMinB')):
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
                        'line_hmtx': {f'U+{cp:04X}': list(font['hmtx'][cmap[cp]]) for cp in (*[c for c in GUWEN if c != CP], HEADWORD)},
                        'compiled_sha256': hashlib.sha256(glyph.compile(font['glyf'])).hexdigest()}
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD, 0x20AA5)}
        mates = {}
        for cp in (*[c for c in GUWEN if c != CP], HEADWORD):
            g = font['glyf'][cmap[cp]]
            mates[f'U+{cp:04X}'] = [g.xMax - g.xMin, g.yMax - g.yMin]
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
                    f'--svg {display(TARGET)} --cp 2C1CC --anchor-svg {display(anchor_svg)} --anchor-cp {PRIMARY}'),
        'tool': 'tools/fonts/kangxi_font_patch.py（HEAD 版本；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': f'{CP:04X}',
                 'anchor_svg': display(anchor_svg), 'anchor_sha256': sha(anchor_svg), 'anchor_cp': PRIMARY, 'gate': GATE},
        'anchor_choice': (
            f'{primary["char"]} U+{PRIMARY}：@{PAGE_NO} 第 '
            + str(next(r['page_seq'] for r in audit['site_records']['page_chars']
                       if r['svg'] and r['svg'].endswith(primary['svg'].replace('anchor-', ''))))
            + f' 个缩略图，原刻 {primary["print_wh"][0]}×{primary["print_wh"][1]} px，与目标同档，同档 '
            f'{len(audit["calibration"]["same_print_class"])} 个锚字里 scale 居中（audit.json calibration）；同档其余与旁证见那里的 conclusion'),
        'result': {'glyph': glyph_result, 'scale': primary['scale_ink'], 'translate': primary['translate_ink'],
                   'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_anchor_same_method': anchor_score, 'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；参考值＝主锚的 SVG 对其字体字形同法得分，以及先例 U+20AA5 0.019、U+201DD 0.033、U+23C9D 0.044',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'table_bytes_changed': table_bytes(backup_path(), LARGE),
        'ext_e_coverage_after': block_coverage(),
        'line_mates': {'note': '同一行其余四形与字头在 guji-large 里的宽×高；新字形的宽×高应与它们同量级',
                       'widths': {k: v[0] for k, v in mates.items()}, 'heights': {k: v[1] for k, v in mates.items()}},
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': f'无。{PAGE_NO:04d}.gj 正文已是 #氒𬇌𨈑𨈐𣅞；本次不改 .gj（该页当时的状态见 annotation_now）',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': CACHE_VERSION,
        'visual': {'comparison': 'figures/u2c1cc/comparison.png：站方 SVG / 补录后 guji-large / plane2',
                   'lineup': 'figures/u2c1cc/lineup-before.png 与 lineup-after.png：氒、𬇌、𨈑、𨈐、𣅞、厥 同字号同基线，补前目标位由 plane2 顶替',
                   'page_context': 'figures/u2c1cc/page-context.png：原页扫描中的 厥 字头与五个古文（红框为目标）',
                   'sweep_sheets': 'figures/u2c1cc/sweep-A-*.png、sweep-B-*.png、sweep-B-planef40-*.png：两个检查点的复核图'},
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
        print('print boxes', [(r['codepoint'], r['print_ink_bbox'], r['print_ink_wh'], r['svg_ink_wh']) for r in rows])
        reliable = {k: r for k, r in table.items() if r['reliable']}
        members = sorted((k for k, r in reliable.items()
                          if all(abs(a / b - 1) <= CLASS_TOL for a, b in zip(r['print_wh'], target['print_wh']))),
                         key=lambda k: table[k]['scale_ink'])
        print('class', [(k, table[k]['scale_ink']) for k in members], 'median', members[len(members) // 2] if members else None)
    else:
        capture() if opts.capture else verify()
