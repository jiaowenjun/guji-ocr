#!/usr/bin/env python3
# U+E816（@2406 有(二) 古文，站方/中华书局宋体厂商 PUA）补录 guji-large 的证据与校验。
#
#   python3 tools/fonts/verify_ue816.py --capture   # 补前：身份、同形字复核、覆盖、校准快照
#   python3 tools/fonts/verify_ue816.py             # 补后：写入结果、保护、重放、验收记录
#   python3 tools/fonts/verify_ue816.py --explore   # 只打印校准表
#
# 与前十二例的两点不同：
#   1) 码位是厂商 PUA（站方 guwen＝E816＝plane0 上游中华书局宋体的 E8xx 块），无 Unihan/CHISE 行；
#      转录分歧对手是 ctext 的 U+20087 𠂇（标准码位、guji-large/plane2 已有宋体形）——按 #42 U+21D4F
#      先例走站方/语料口径 E816，分歧入档不改码。
#   2) @2406 只有两个编码字头，锚字跨邻页 @2407（同卷同刻版式、扫描同批），print 尺寸按各自页测量。
"""U+E816 replenishment evidence for guji-large (Kangxi head font)."""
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
OUT = ROOT / 'docs/research/evidence/ue816'
FIGURES = ROOT / 'docs/research/figures/ue816'
SRC = ROOT / 'tools/fonts/font-sources/ue816-2406'
TARGET = SRC / 'target-2406-03-K0000.svg'
# @2406 only carries two encoded headwords; the class needs more print sizes, so the
# eight headwords of the facing page @2407 (same juan, same cutter, same scan batch)
# join in. Each anchor names the page its print size is measured on.
ANCHORS = {'6708': ('anchor-2406-01-11385-6708.svg', 2406),
           '6709': ('anchor-2406-02-11386-6709.svg', 2406),
           '2335E': ('anchor-2407-01-11387-2335E.svg', 2407),
           '2335F': ('anchor-2407-02-11388-2335F.svg', 2407),
           '23360': ('anchor-2407-03-11389-23360.svg', 2407),
           '23361': ('anchor-2407-04-11390-23361.svg', 2407),
           '23362': ('anchor-2407-05-11391-23362.svg', 2407),
           '23363': ('anchor-2407-06-11392-23363.svg', 2407),
           '670A': ('anchor-2407-07-11393-670A.svg', 2407),
           '670B': ('anchor-2407-08-11394-670B.svg', 2407)}
PRIMARY = '23361'  # the median scale of the three-member same-print class (有/𣍡/朋); checked at capture
CLASS_TOL = 0.05  # both print dimensions within 5 % of the target's
PRINT_TOL = 5  # pixels: a station SVG's ink box vs the ink measured on the page scan
MIN_PEAK = 0.75  # normalized correlation peak of an SVG on its page scan
RELIABLE_CHAMFER, RELIABLE_ANISO = 0.1, 0.03
HEADWORD = 0x6709  # 有 — the (二) entry whose guwen the target is
GUWEN = (0xE816,)  # the single guwen form; it is the target itself
RIVAL = 0x20087  # 𠂇 — ctext's transcription of the same guwen (standard codepoint)
PAGE_NO = 2406
PAGES = {2406: Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/2406.jpg'),
         2407: Path('/Volumes/WD-2T/guji-ocr/raw/kangxizidian/pages/2407.jpg')}
SERVED = ROOT / 'apps/guji-preview-grid/public/dataset/head-svg/2000s/2406-03-K0000.svg'
CRAWL_DB = ROOT / 'var/crawl/kangxi-crawl.sqlite3'
UNIHAN = ROOT / 'var/unihan'
CP = 0xE816
NAME = 'uniE816'
IDS_TEXT = '象形手形（单轮廓、无孔洞；PUA 码位无 CHISE IDS 行；ctext 转录作 U+20087 𠂇）'
GATE = 0.15
BEFORE_SHA = '47e021e50cc0c50adabf7a7f963bb18e69a81d0b5169e05468869cb820e730e2'
SPECK_AREA = 2000  # SVG units²; an isolated ink island this small is a scan speck (holes are negative)
SUPPLEMENT = '/System/Library/Fonts/Supplemental'
OTHER_FONTS = [FONTS / 'guji-plane0.ttf', FONTS / 'guji-plane2.ttf', FONTS / 'guji-planef.ttf',
               Path.home() / 'Library/Fonts/KX_47043_14.ttf',
               Path.home() / 'Library/Fonts/HanaMinA.ttf', Path.home() / 'Library/Fonts/HanaMinB.ttf',
               Path(SUPPLEMENT) / 'Songti.ttc', Path('/System/Library/Fonts/STHeiti Light.ttc'),
               Path(SUPPLEMENT) / 'Arial Unicode.ttf']
CACHE_VERSION = '001026-2bd6e-2e85-2023f-23c9d-201dd-20aa5-2c1cc-2174f-21d4f-21d13-24548-2845f-e816'
CTEXT_KANGXI = {
    'url': 'https://ctext.org/dictionary.pl?if=gb&char=' + chr(HEADWORD),
    'text': chr(0x6709) + chr(0xFF1A) + chr(0x3014) + chr(0x53E4) + chr(0x6587) + chr(0x3015)
            + chr(0x20087) + '【唐韻】云久切……',
    'note': ('ctext 的「有」条古文记作 U+20087 𠂇（标准码位、条目仅此一个古文形），条末无考證按语（2026-12-03 '
             '抓原始页面逐字核对，条目以叶韵材料「又叶演女切。《徐幹·齊都賦》主人盛饗，期盡所有。」收尾）。'
             '转录分歧（站方/厂商 PUA E816 vs ctext U+20087）按 #42 U+21D4F 先例处理：站方 guwen、语料三页、'
             'plane0 上游字形同走 E816，本轮补录不改码；U+20087 在 guji-large/plane2 已有宋体形（1.03/0.99 同形族距离）。')}
# Part-by-part review of every candidate the sweeps listed (spec v2 §3.1). The vision
# endpoint returned 400 through the evening: descriptions below are backed by local
# IDS rows and contour counts where they exist; cells without either say so.
SWEEP_NOTES = {
    'A': {"U+FC65B": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓，非单轮廓手形）", "U+FC639": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F2CC0": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F103D": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F28AB": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F310F": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F5AE9": "复核图在卷，未逐格成文（无 IDS 行；11 轮廓）", "U+FC615": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F113C": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+F1087": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+F2719": "复核图在卷，未逐格成文（无 IDS 行；单轮廓但厂商 PUA 篆区形态）", "U+F32DD": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F566D": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+F1393": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+F0F9F": "复核图在卷，未逐格成文（无 IDS 行；4 轮廓）", "U+F162F": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+FC657": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+F5922": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+F1131": "复核图在卷，未逐格成文（无 IDS 行；4 轮廓）", "U+F2AB6": "复核图在卷，未逐格成文（无 IDS 行；18 轮廓）"},
    'B': {
        "guji-plane0.ttf": {"U+E816": "同一字符：站方小字体（plane0 上游中华书局宋体）同码位的小字形，笔画重量不同（1.03＝同形族距离）；本轮补录大字刻形，不改它", "U+30CA": "片假名 ナ（无 IDS 行；1.86 远距）", "U+F884": "复核图在卷，未逐格成文（无 IDS 行；2.00 远距）", "U+30C7": "片假名 デ（4 轮廓）", "U+30C6": "片假名 テ（2 轮廓）", "U+30C2": "片假名 ヂ（3 轮廓）", "U+30C1": "片假名 チ（单轮廓）", "U+30BF": "片假名 タ（2 轮廓）", "U+5C39": "尹（IDS 行＝尹，kTS 4）——乛＋丿＋乀 三笔结体，非手形轮廓", "U+2EB9": "CJK 部首补编区（无 IDS 行；单轮廓）", "U+8002": "耂（IDS 行＝耂，kTS 4）", "U+6D50": "⿰氵产（kTS 9；7 轮廓）", "U+AE0B": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+4FE8": "⿰亻严（kTS 9；5 轮廓）", "U+30C0": "片假名 ダ（4 轮廓）", "U+F886": "复核图在卷，未逐格成文（无 IDS 行）", "U+310A": "注音符号 ㄊ（单轮廓）", "U+3118": "注音符号 ㄘ（单轮廓）", "U+30B2": "片假名 ゲ（3 轮廓）", "U+FE61": "小星号 ﹡（单轮廓）"},
        "guji-plane2.ttf": {"U+20087": "𠂇（IDS 行＝𠂇，kTS 2）——转录分歧对手：ctext 对同一古文的标准码位转写，plane2 的宋体形（1.04＝同形族距离，非同形）；本轮按站方/语料口径走 E816，不改码", "U+20099": "⿹丰丿（kTS 5；单轮廓）", "U+26614": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+247A4": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+2AA72": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+2CECD": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+26CF3": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+2026C": "⿰亻⿱吅厂（kTS 10）", "U+2009F": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+2B8A0": "复核图在卷，未逐格成文（无 IDS 行；4 轮廓）", "U+26AFA": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+2B746": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+2C3DE": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+2DEBD": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+2A70A": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+2F878": "CJK 兼容部首区（无 IDS 行；单轮廓）", "U+2201D": "⿱⿱一丷&AJ1-02109;（kTS 7）", "U+201A4": "⿱𠆢亅（kTS 3）", "U+11594": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+115DA": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）"},
        "guji-planef.ttf": {"U+FC65B": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓，非单轮廓手形；1.96 远距）", "U+FC639": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F2CC0": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F28AB": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F103D": "复核图在卷，未逐格成文（无 IDS 行；2 轮廓）", "U+F310F": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F5AE9": "复核图在卷，未逐格成文（无 IDS 行；11 轮廓）", "U+F113C": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+FC615": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F0F9F": "复核图在卷，未逐格成文（无 IDS 行；4 轮廓）", "U+F1087": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+F1393": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+F566D": "复核图在卷，未逐格成文（无 IDS 行；5 轮廓）", "U+F32DD": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+F162F": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+F2719": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+FC657": "复核图在卷，未逐格成文（无 IDS 行；单轮廓）", "U+F1131": "复核图在卷，未逐格成文（无 IDS 行；4 轮廓）", "U+F5922": "复核图在卷，未逐格成文（无 IDS 行；6 轮廓）", "U+F2AB6": "复核图在卷，未逐格成文（无 IDS 行；18 轮廓）"},
        "guji-large.ttf": {"U+20087": "𠂇（IDS 行＝𠂇，kTS 2）——转录分歧对手：同字体直接比对 0.99＝同形族最近亲（宋体 𠂇 vs 木刻手形），非同形；分歧处置见 identity.ctext_kangxi", "U+209D5": "⿱上尸（kTS 6；3 轮廓）", "U+201CB": "⿱𠆢开（kTS 6；3 轮廓）", "U+5C75": "⿱山厂（kTS 5；2 轮廓）", "U+2009F": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+624D": "才（IDS 行＝才，kTS 3；2 轮廓）——横＋竖钩＋撇三笔结体", "U+2F878": "CJK 兼容部首区（无 IDS 行；单轮廓）", "U+5C11": "⿱小丿（kTS 4；4 轮廓）", "U+5383": "⿱⺈厂（kTS 4；2 轮廓）", "U+20A7A": "⿱⿰未攵厂（kTS 11）", "U+26614": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+4F0A": "⿰亻尹（kTS 6；4 轮廓）", "U+24773": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+4E8E": "于（IDS 行＝于，kTS 3；单轮廓）", "U+26534": "复核图在卷，未逐格成文（无 IDS 行；3 轮廓）", "U+2907A": "复核图在卷，未逐格成文（无 IDS 行；12 轮廓）", "U+20A43": "⿱出厂（kTS 7；5 轮廓）", "U+5915": "夕（IDS 行＝夕，kTS 3；2 轮廓）", "U+5973": "女（IDS 行＝女，kTS 3；3 轮廓）", "U+541A": "⿰口尹（kTS 7；5 轮廓）"},
    },
}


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
                'covers_rival': RIVAL in cmap,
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


def corpus_occurrences():
    """Every .gj that carries the PUA char, with the line context."""
    out = []
    for path in sorted((ROOT / 'datasets/kangxi-gold/annotations').glob('*.gj')):
        lines = path.read_text(encoding='utf-8').splitlines()
        hits = [(i + 1, line) for i, line in enumerate(lines) if chr(CP) in line]
        if hits:
            out.append({'page': path.stem, 'occurrences': sum(line.count(chr(CP)) for _, line in hits),
                        'lines': [{'no': no, 'text': line.replace(chr(CP), '⟨E816⟩')} for no, line in hits]})
    return out


def site_records():
    db = sqlite3.connect(f'file:{CRAWL_DB}?immutable=1', uri=True)
    columns = ('page', 'ord', 'page_seq', 'entry_no', 'k_code', 'codepoint', 'char', 'svg')
    out = {'page_chars': [dict(zip(columns, row)) for row in db.execute(
        f'SELECT {", ".join(columns)} FROM page_chars WHERE page={PAGE_NO} ORDER BY ord')]}
    # every entry whose record carries the PUA char — in its guwen field or its body text
    out['guwen_users'] = []
    for sword, rj in db.execute('SELECT sword, record_json FROM entries WHERE instr(record_json, ?) > 0', (chr(CP),)):
        record = json.loads(rj)
        out['guwen_users'].append({'sword': record['sword'], 'unicode': record.get('unicode'),
                                   'guwen': record.get('guwen'), 'in_guwen': record.get('guwen') == chr(CP),
                                   'in_text': chr(CP) in ''.join(record.get('text_paragraphs', [])),
                                   'wuying_edition': record.get('wuying_edition')})
    out['entry_for_target'] = db.execute('SELECT COUNT(*) FROM entries WHERE codepoint=?', (CP,)).fetchone()[0]
    out['page_chars_pua_2406_2407'] = db.execute(
        'SELECT COUNT(*) FROM page_chars WHERE page IN (2406,2407) AND codepoint IS NULL').fetchone()[0]
    db.close()
    return out


def pua_identity():
    """PUA codepoint: no Unihan/CHISE row. Identity rests on the station's own assignment,
    the corpus, the upstream plane0 glyph, and the recorded ctext divergence."""
    out = {'codepoint': f'U+{CP:04X}', 'unihan_row': None,
           'note_unihan': f'U+{CP:04X} 是私用区码位，Unihan 无行、CHISE IDS 无行——身份以站方指派＋字形族互证'}
    # the rival's Unihan row, for the divergence record
    fields = {'Unihan_IRGSources.txt': ('kRSUnicode', 'kTotalStrokes', 'kIRG_GSource', 'kIRG_KSource'),
              'Unihan_DictionaryIndices.txt': ('kKangXi', 'kHanYu'),
              'Unihan_Variants.txt': ('kSemanticVariant',)}
    rival = f'U+{RIVAL:04X}'
    rows = {}
    with zipfile.ZipFile(UNIHAN / 'Unihan.zip') as archive:
        for name, keys in fields.items():
            for line in archive.read(name).decode().splitlines():
                parts = line.split('\t')
                if len(parts) == 3 and parts[0] == rival and parts[1] in keys:
                    rows[parts[1]] = parts[2]
    out['rival_unihan'] = {'codepoint': rival, **rows}
    for path in sorted(UNIHAN.glob('IDS-UCS-*.txt')):
        for line in path.read_text(encoding='utf-8', errors='replace').splitlines():
            parts = line.split('\t')
            if len(parts) == 3 and parts[0] == rival:
                out['rival_unihan']['IDS'] = parts[2]
    # the upstream plane0 glyph at the same PUA codepoint
    with TTFont(FONTS / 'guji-plane0.ttf', lazy=True) as font:
        cmap = font.getBestCmap()
        block = sorted(c for c in cmap if 0xE800 <= c <= 0xE8FF)
        glyph = font['glyf'][cmap[CP]]
        out['plane0'] = {'covers': True, 'e8xx_block_size': len(block),
                         'block_first_last': [f'U+{block[0]:04X}', f'U+{block[-1]:04X}'],
                         'glyph_wh': [glyph.xMax - glyph.xMin, glyph.yMax - glyph.yMin],
                         'note': 'plane0 上游（中华书局宋体）自带 E8xx 厂商 PUA 块——站方 guwen 与厂商字体同源同码'}
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    small = Image.new('L', (256, 256), 255)
    ImageDraw.Draw(small).text((128, 128), chr(CP), font=ImageFont.truetype(str(FONTS / 'guji-plane0.ttf'), 200), fill=0, anchor='mm')
    out['plane0']['chamfer_svg_vs_plane0_glyph'] = round(float(kfp.chamfer(reference, kfp.norm_ink(small))), 3)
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
        for key, (svg, page) in ANCHORS.items():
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
            rows[key] = {'char': chr(cp), 'svg': svg, 'page': page, 'svg_sha256': sha(path),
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
    return (
        f'SVG 坐标系与原刻一致：{len(anchors) + 1} 个字形在各自页扫描上各命中一处（相关峰 {peaks[0]:.2f}–{peaks[-1]:.2f}），'
        + (f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px）。' if not off else
           f'SVG 尺寸与原刻墨迹吻合（相差不超过 {PRINT_TOL} px），例外是 ' + '、'.join(
               f"{chr(CP) if key == f'U+{CP:04X}' else anchors[key[2:]]['char']}（{key}）" for key in off) + '。')
        + f'@2406 只有两个编码字头（月、有），锚字扩到对面页 @2407 的八个字头（同卷辰集上、同刻版式，扫描同批 1130 px 宽）。'
        f'同档（宽高都与目标相差不超过 {CLASS_TOL:.0%}）三成员：'
        + '、'.join(f"{anchors[k]['char']} U+{k}（{anchors[k]['print_wh'][0]}×{anchors[k]['print_wh'][1]}）" for k in members)
        + f'——奇数类取 scale 居中者 {mate["char"]} U+{PRIMARY}（scale_ink {mate["scale_ink"]}）为主锚，'
        f'kangxi_font_patch 以其 SVG 路径框对其字体字形框校准（--anchor-cp）。')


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


_hpcache = {}


def hp_page(page):
    if page not in _hpcache:
        raw = np.asarray(Image.open(PAGES[page]).convert('L'), dtype=np.float64)
        _hpcache[page] = np.clip(ndimage.gaussian_filter(raw, 18) - raw, 0, 255)
    return _hpcache[page]


def print_measure():
    """Match each SVG to its own page scan at 0.1 px/unit and measure the printed ink."""
    rows = []
    for key, (svg, page) in [*ANCHORS.items(), (f'{CP:04X}', (TARGET.name, PAGE_NO))]:
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / 'tpl.png'
            subprocess.run(['rsvg-convert', '-w', '128', '-h', '128', '--background-color=white',
                            str(SRC / svg), '-o', str(png)], check=True)
            tpl = 255 - np.asarray(Image.open(png).convert('L'), dtype=np.float64)
        ys, xs = np.nonzero(tpl > 96)
        c = ncc(hp_page(page), tpl)
        y, x = np.unravel_index(np.argmax(c), c.shape)
        win = hp_page(page)[y - 6:y + 134, x - 6:x + 134]
        mask = ndimage.binary_opening(win > np.percentile(win, 90) * 0.5)
        labels, _ = ndimage.label(mask)
        seeds = np.unique(labels[6 + ys, 6 + xs])
        iy, ix = np.nonzero(np.isin(labels, seeds[seeds > 0]))
        ox, oy = x - 6, y - 6
        rows.append({'codepoint': f'U+{key}', 'svg': svg, 'page': page, 'ncc_peak': round(float(c[y, x]), 4),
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


def page_context(ink_bbox, margins=(240, 280, 240, 130)):
    """The guwen under the 有(二) headword, bottom of the leftmost columns; the target framed in red."""
    x0, y0, x1, y1 = ink_bbox
    left, top, right, bottom = margins
    page = Image.open(PAGES[PAGE_NO]).convert('RGB')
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


def pua_coverage():
    """PUA facts: the E8xx vendor block per font, the target's PUA neighbourhood in guji-large,
    and where the transcription rival lives."""
    out = {}
    for name in ('guji-large', 'guji-plane0', 'guji-plane2', 'guji-planef'):
        keys = sorted(TTFont(FONTS / f'{name}.ttf', lazy=True).getBestCmap())
        row = {'pua_e8xx': len([c for c in keys if 0xE800 <= c <= 0xE8FF]),
               'covers_target': CP in keys, 'covers_rival_20087': RIVAL in keys}
        if name == 'guji-large':
            row['around_target'] = {f'U+{c:04X}': c in keys for c in range(CP - 8, CP + 9)}
        out[name] = row
    return out


def identity_conclusion(identity, coverage):
    """Read off the recorded facts; nothing typed by hand."""
    plane0 = identity['plane0']
    rival = identity['rival_unihan']
    corpus = identity['corpus']
    via_guwen = [row['sword'] for row in identity['guwen_users_rows'] if row['in_guwen']]
    via_text = [row['sword'] for row in identity['guwen_users_rows'] if row['in_text'] and not row['in_guwen']]
    return (
        f"U+{CP:04X} 是站方/中华书局宋体的厂商 PUA 码位：站方「{chr(HEADWORD)}」条 record_json 的 guwen 字段＝本码位"
        + (f"（guwen 字段同码的还有：{'、'.join(via_guwen[1:])}）" if len(via_guwen) > 1 else '')
        + (f"；同一 E816 还出现在 {'、'.join(via_text)} 的正文转写里（部件古文：【韻會】偏旁作…／从…从又）" if via_text else '')
        + f"。plane0 上游自带 E8xx 块 {plane0['e8xx_block_size']} 个码位（{plane0['block_first_last'][0]} 起），"
        f"小字端同码位可渲——站方 guwen 与厂商字体同源同码。语料 {len(corpus)} 页在用："
        + '；'.join(f"@{row['page']}（{row['occurrences']} 处，{row['lines'][0]['text'][:24]}…）" for row in corpus)
        + f"。SVG 与 plane0 同码字形的 chamfer {plane0['chamfer_svg_vs_plane0_glyph']}＝同形族距离（大小字两套笔画重量）。"
        f"ctext「{chr(HEADWORD)}」条古文记作 U+{RIVAL:04X} 𠂇（kRSUnicode {rival.get('kRSUnicode')}、"
        f"kTotalStrokes {rival.get('kTotalStrokes')}、IDS {rival.get('IDS')}，条末无考證按语）——转录分歧按 #42 U+21D4F "
        f"先例处置：站方 guwen、语料三页、plane0 同码在前，本轮按站方口径补录 E816 不改码；"
        f"U+20087 在 guji-large（{coverage['guji-large']['covers_rival_20087']}）与 plane2 "
        f"（{coverage['guji-plane2']['covers_rival_20087']}）已有宋体形，若他日统一到标准码位只须改 .gj 不须动字体。")


def sweep_conclusion(sweeps):
    """"Not found" stated with what was swept and how far the review went (spec v2 §3.1)."""
    font_a = sweeps['A']['fonts'][0]
    swept_b = '、'.join(f"{f['font'].replace('.ttf', '').replace('guji-plane', 'plane').replace('guji-large', 'large')} {f['swept']:,}" for f in sweeps['B']['fonts'])
    reviewed = {f['font']: f['reviewed'] for f in sweeps['B']['fonts']}
    large = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-large.ttf')
    plane0 = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-plane0.ttf')
    plane2 = next(f for f in sweeps['B']['fonts'] if f['font'] == 'guji-plane2.ttf')
    top_a = font_a['candidates'][0]
    gap = font_a['candidates'][0]['distance'] - font_a['candidates'][1]['distance']
    return (f'未发现同形字（描摹路线不受影响，码位由站方/语料锁定）。A 扫了 planef {font_a["swept"]:,} 个码位、'
            f'复核前 {font_a["reviewed"]} 名，头名 {top_a["cp"]} {top_a["distance"]:.2f}（领先 {abs(gap):.2f}，厂商 PUA 区、无 IDS 行）。'
            f'B 一条命令扫了 {swept_b} 个码位，各复核前 {max(reviewed.values())} 名。'
            f'plane0 的第 {plane0["candidates"][0]["rank"]} 名是同码位小字形 U+E816（{plane0["candidates"][0]["distance"]:.2f}＝同形族距离、笔画重量不同）；'
            f'plane2（{plane2["candidates"][0]["cp"]} {plane2["candidates"][0]["distance"]:.2f}）与 large '
            f'（{large["candidates"][0]["cp"]} {large["candidates"][0]["distance"]:.2f}）的头名都是转录分歧对手 𠂇 U+20087——'
            f'同一古文的标准码位宋体形，同形族最近亲而非同形（分歧处置见 identity）。其余候选 ≥1.86，'
            f'片假名（ナ、テ、デ）、尹／耂／才／于／夕／女等三笔结体或 2–18 轮廓复合字，均非单轮廓手形'
            f'（本轮视觉端点持续 400，描述以本地 IDS 行与轮廓计数为据、复核图在卷）。'
            f'排名不是穷尽证明；写入的是大字字体的康熙刻形，码位沿用站方/厂商 PUA，不涉及另开字位。')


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
        siblings = {'（本页古文仅此一形，无同线兄弟）': None} if not [c for c in GUWEN if c != CP] else {f'U+{cp:04X}': cp in cmap for cp in GUWEN if c != CP}
    sweeps = sweep_review()
    listed = [(mark, f['font'], c) for mark in ('A', 'B') for f in sweeps[mark]['fonts'] for c in f['candidates']]
    assert sweeps['A']['fonts'][0]['swept'] > 40000 and len(sweeps['B']['fonts']) == 4, 'sweep evidence incomplete'
    assert not any(c['cp'] == f'U+{CP:04X}' and '同一字符' not in c['parts'] for _, _, c in listed), 'a same-form candidate is on record'
    identity = pua_identity()
    records = site_records()
    identity['guwen_users_rows'] = records['guwen_users']
    identity['corpus'] = corpus_occurrences()
    coverage = pua_coverage()
    write(OUT / 'audit.json', {
        'captured_at': now(),
        'purpose': f'U+{CP:04X} 补录前的身份、同形字搜索复核、字体覆盖与校准快照（查询动因：用户要求补录；@{PAGE_NO} 有(二) 古文唯一一形；厂商 PUA 码位、转录分歧 U+20087 入档不改码）',
        'identity': {
            'char': chr(CP), 'codepoint': f'U+{CP:04X}', 'unicode_status': 'vendor-pua-station-corpus-agreed',
            'structure': IDS_TEXT, 'block': '私用区 A（U+E000–U+F8FF）· 厂商 E8xx 块',
            'page': PAGE_NO, 'site_headword': '2000s/2406-03-K0000.svg',
            'station_index': f'K0000（codepoint 列为空＝站方按未编码登记，guwen 元数据走厂商 PUA）；@{PAGE_NO} 第三个缩略图＝有(二) 古文；本页与 @2407 共 11 件 SVG WD-2T 均缺件，自站方图床补抓后冻结',
            'station_detail_guwen': '站方「有」条 guwen 字段＝本码位；又、廾 两条的正文转写也用同一 E816 作部件古文（见 site_records.guwen_users 的 in_guwen／in_text）；站方对 U+E816 本身无词条行（见 site_records.entry_for_target）',
            'ctext_kangxi': CTEXT_KANGXI,
            'pua_identity': identity,
            'guwen_siblings_in_guji_large': siblings,
            'coverage_before': coverage,
            'hidden_glyph_check': hidden_glyph_check(backup_path()),
            'conclusion': identity_conclusion(identity, coverage)},
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md v2 §3.1',
            'checkpoint_A': {'when': '动手分析之前', 'query': '站方 SVG 栅格（440 px，白底）', 'evidence': 'shape-sweep-A.json',
                             'sheets': sweeps['A']['review_sheets'], **{k: sweeps['A'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['A']['fonts']},
            'checkpoint_B': {'when': '第一版粗字形之后、任何校准之前',
                             'query': 'rough-query.png（/tmp 字体副本上按主锚 𣍡 临时校准转出的字形，220 px／440 画布；chamfer 0.019；比例与最终标尺同法）',
                             'evidence': 'shape-sweep-B.json',
                             'sheets': sweeps['B']['review_sheets'], **{k: sweeps['B'][k] for k in ('generated_at', 'seconds')},
                             'fonts': sweeps['B']['fonts']},
            'conclusion': sweep_conclusion(sweeps)},
        'site_records': site_records(),
        'source': {'target_svg': display(TARGET), 'target_sha256': sha(TARGET),
                   'served_copy': display(SERVED), 'page_image': display(PAGES[PAGE_NO]), 'page_sha256': sha(PAGES[PAGE_NO]),
                   'anchor_sources': '目标与十个锚字 SVG（@2406 两件＋@2407 八件）WD-2T 均缺件，全部自 https://p.kangxizidian.com/kxzt/2000s/<名>.svg '
                                     '补抓后冻结（文件头 <?xml，已逐一核对；站方在线副本与冻结件 sha256 一致）。目标无噪点（1 轮廓），直接描摹'},
        'fonts_before': [large] + [font_facts(path) for path in OTHER_FONTS],
        'rendering_before': {
            'matrix_large_cells': '.m-large / .m-ring：GujiLarge → 康熙傳承版 → HanaMinA → serif，栈内无 plane0，本机未装康熙傳承版，补前落系统回退（豆腐框）',
            'editor_large_char': '.cm-guji-large-char 栈含 GujiPlane0，补前显示 plane0 的小字形（与刻形笔画重量不同）',
            'headword_strip': 'GujiLarge 判缺后按设计改显站点 SVG 图片（2406-03-K0000.svg 在库）'},
        'calibration': {
            'method': 'kangxi_font_patch.calibrate：主锚字形 bbox × 主锚 SVG 路径 bbox 对齐求统一 scale；另按去噪点后的墨迹框重算（scale_ink 等），以归一化 chamfer 核对每个锚字的 SVG 与其字体字形是否同一写法（shape_chamfer）；print_measure 把各 SVG 以 0.1 px/单位渲染后与各自页扫描（@2406／@2407，同卷同批）做归一化互相关定位再量墨迹框',
            'class_rule': f'同档＝原刻宽高都与目标相差不超过 {CLASS_TOL:.0%}，且 shape_chamfer ≤ {RELIABLE_CHAMFER}、横纵 scale 相对差 ≤ {RELIABLE_ANISO:.0%}；主锚＝同档里 scale 居中的那个；同档有两个成员、没有唯一居中者时，取原刻尺寸更接近目标的那个；同档为零时的两档回退见 #42／#45',
            'anchors': anchors, 'target': target, 'print_measure': measured,
            'same_print_class': members, 'primary': PRIMARY, 'class_rule_applied': rule,
            'conclusion': calibration_conclusion(anchors, target, measured, PRIMARY)},
        'annotation': {**annotation_now(), 'note': '该页为加页流程新页、尚未入库；正文古文行已含目标码位（出现次数见 target_occurrences）；本次不改 .gj。另 @0766／@1692 两页小字内嵌同码位（plane0 已渲），不受本次大字补录影响'},
        'rollback': {'git_head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                     'font_git_blob': subprocess.check_output(['git', 'rev-parse', 'HEAD:' + display(LARGE)], cwd=ROOT, text=True).strip(),
                     'backup': f'{display(backup_path())}（按补前哈希命名，gitignore 内）'},
    })
    page_context(measured[-1]['print_ink_bbox'])  # margins cover the 有(二) headword above the guwen
    before = [normalized(kfp.rasterize_svg(str(TARGET)))]
    labels = ['site SVG']
    for path, label in [(FONTS / 'guji-plane0.ttf', 'guji-plane0')]:
        if font_facts(path)['covers_target']:
            before.append(normalized(render(path, chr(CP))))
            labels.append(label)
    strip(before, labels).save(FIGURES / 'comparison-before.png')
    lineup(FONTS / 'guji-plane0.ttf', 'before')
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
                              anchor_svg=str(SRC / ANCHORS[PRIMARY][0]), anchor_cp=int(PRIMARY, 16),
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
        retained = {f'U+{cp:04X}': cp in cmap for cp in (0x2BD6E, 0x2E85, 0x2023F, 0x23C9D, 0x201DD, 0x20AA5, 0x2C1CC, 0x2174F, 0x21D4F, 0x21D13, 0x24548, 0x2845F)}
        mates = {}
        for cp in (*[c for c in GUWEN if c != CP], HEADWORD, int(PRIMARY, 16)):
            g = font['glyf'][cmap[cp]]
            mates[f'U+{cp:04X}'] = [g.xMax - g.xMin, g.yMax - g.yMin]
    assert all(retained.values()), f'earlier inserts not retained: {retained}'
    reference = kfp.norm_ink(kfp.rasterize_svg(str(TARGET)))
    chamfer = lambda other: round(kfp.chamfer(reference, kfp.norm_ink(other)), 3)  # noqa: E731
    primary_svg = SRC / ANCHORS[PRIMARY][0]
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
        'tool': 'tools/fonts/kangxi_font_patch.py（锚定模式：同档三成员的 scale 居中主锚 𣍡 U+23361 校准；无 --dry-run 旗标，内置验证闸先于 os.replace 原子替换）',
        'tool_version': {'fontTools': fontTools.version,
                         'python': subprocess.check_output(['python3', '--version'], text=True).strip()},
        'args': {'svg': display(TARGET), 'svg_sha256': sha(TARGET), 'cp': f'{CP:04X}',
                 'anchor_svg': display(primary_svg), 'anchor_cp': f'U+{PRIMARY}', 'gate': GATE,
                 'anchor_source': f'audit calibration（同档三成员 有／𣍡／朋 的 scale 居中者；@2407 对面页锚字）'},
        'transform_choice': (
            f'锚定校准：主锚 {audit["calibration"]["anchors"][PRIMARY]["char"]} U+{PRIMARY}'
            f'（原刻 {audit["calibration"]["anchors"][PRIMARY]["print_wh"][0]}×{audit["calibration"]["anchors"][PRIMARY]["print_wh"][1]}，'
            f'scale_ink {audit["calibration"]["anchors"][PRIMARY]["scale_ink"]}）；同档成员详见 audit.json calibration 的 same_print_class 与 conclusion'),
        'result': {'glyph': glyph_result, 'chamfer_svg_to_font': chamfer(render(LARGE, chr(CP))),
                   'chamfer_anchor_same_method': primary_score, 'chamfer_gate': GATE,
                   'chamfer_note': '描摹保真回归分，不是字符身份证明；参考值＝主锚的 SVG 对其字体字形同法得分（chamfer_anchor_same_method），以及先例 U+2C1CC 0.024、U+2174F 0.062、U+21D4F 0.027、U+21D13 0.016、U+20AA5 0.019、U+201DD 0.033、U+23C9D 0.044、U+2845F 0.044',
                   'sha256_before': BEFORE_SHA, 'bytes_before': audit['fonts_before'][0]['bytes'],
                   'sha256_after': final['sha256'], 'bytes_after': final['bytes'],
                   'backup': display(backup_path())},
        'protection': protection(backup_path(), LARGE),
        'tables_changed_by_insert': table_diff(backup_path(), LARGE),
        'table_bytes_changed': table_bytes(backup_path(), LARGE),
        'pua_coverage_after': pua_coverage(),
        'line_mates': {'note': '字头 有 与主锚 𣍡 在 guji-large 里的宽×高（古文仅此一形、无同线兄弟）；新字形的宽×高应与它们同量级',
                       'widths': {k: v[0] for k, v in mates.items()}, 'heights': {k: v[1] for k, v in mates.items()}},
        'retained_inserts': retained,
        'dry_run_replay': replayed, 'final_font': final, 'other_fonts': others,
        'annotation_changes': f'无。{PAGE_NO:04d}.gj 为加页流程新页（尚未入库），古文行已含目标码位；本次不改 .gj（该页当时的状态见 annotation_now）。另 @0766／@1692 小字内嵌同码位不受影响',
        'annotation_now': annotation_now(),
        'system_font_synced': False,
        'cache_version': CACHE_VERSION,
        'visual': {'comparison': 'figures/ue816/comparison.png：站方 SVG / 补录后 guji-large / plane0 同码位小字形',
                   'lineup': 'figures/ue816/lineup-before.png 与 lineup-after.png：古文与字头 有 同字号同基线，补前目标位由 plane0 小字形顶替',
                   'page_context': 'figures/ue816/page-context.png：原页扫描左列下部——有(二) 字头下方的古文（红框为目标）',
                   'sweep_sheets': '/tmp/u2406/sweep/sheet-A-*.png、sheet-B-*.png：两个检查点的复核图（本轮视觉端点持续 400，未逐格成文，IDS 行与轮廓计数为据）'},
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
           normalized(render(FONTS / 'guji-plane0.ttf', chr(CP)))],
          ['site SVG', 'guji-large (patched)', 'guji-plane0']).save(FIGURES / 'comparison.png')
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
            print(f"{key} {row['char']} p{row['page']} print {row['print_wh']} svg {row['svg_wh_ink']} font {row['font_wh']} "
                  f"scale {row['scale_ink']} (raw {row['scale_raw_tool']}) aniso {row['anisotropy']} chamfer {row['shape_chamfer']} "
                  f"specks {len(row['specks'])} reliable {row['reliable']}")
        print('target', target)
        print('peaks', [(r['codepoint'], r['ncc_peak']) for r in rows])
        print('print boxes', [(r['codepoint'], r['print_ink_bbox'], r['print_ink_wh'], r['svg_ink_wh']) for r in rows])
        members, median, rule = same_print_class(table, target)
        print('class', [(k, table[k]['scale_ink']) for k in members], 'median', median, rule)
    else:
        capture() if opts.capture else verify()
