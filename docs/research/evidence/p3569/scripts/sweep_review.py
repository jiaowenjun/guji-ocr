# -*- coding: utf-8 -*-
"""The review of the same-form search: every candidate of the two checkpoints and of the extension with its structure and
the assistant's verdict, read off the labelled sheets (figures/ue741/review-*.png: every candidate of a font and query
in one row with its IDS spelled out) and, for the nearest ones, off figures/ue741/kin-*.png (360 px beside the carving,
the right part and fire). The search itself was run before any layout work with tools/fonts/guji_font_sweep.py:

    A    (planef, top 5 per query):  guji_font_sweep.py <query> --donor 火 --donor \\U00022029 --top 5 --font guji-planef.ttf
    B    (three small fonts, top 20):  guji_font_sweep.py <first rough composition> --top 20
    B50  (planef and plane2, top 50):  the same three queries as A without the parts --top 50 (the assistant's extension)
The tool's records are shape-sweep-A.json / -B.json / -B50.json (written to a scratch directory and copied here unchanged;
their query paths are that directory — the same bytes are kept under <event>/queries/ and tools/fonts/sources/); its own
380 px sheets of A and B are figures/ue741/sweep-*.png.
Result: no same-form glyph. Writes <event>/sweep-review.json and <event>/sweep-plan.json.

    var/venvs/scan-grid/bin/python sweep_review.py"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REGISTRY, REPO, RIGHT, SOURCES, T, extension_reviewed, sha_file  # noqa: E402
from review_sheet import ids_of, label_ids  # noqa: E402

INDEX = REPO / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
FALLBACK = REPO / 'apps/ids-font-tools/web/public/chise-fallback.json'
HANA_B = Path.home() / 'Library/Fonts/HanaMinB.ttf'
LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 15)
KIN_CP = '\U000243EF'      # ⿰火⿱㢴土: the nearest encoded form
TOP_CP = '\U000200B9'      # the top component of the right part
assert f'U+{ord(KIN_CP):X}' == 'U+243EF' and f'U+{ord(TOP_CP):X}' == 'U+200B9'
# the assistant's reading of every candidate that has no IDS (sheets review-*.png; the nearest also at 360 px, kin-*.png),
# and of the nearest encoded ones. Only characters of the Basic Multilingual Plane are written as literals.
READ = {
    # ---- A: planef, the user's crop
    'U+F2CF3': 'a solid disk',
    'U+F1411': 'a dense seal-script tangle (no readable parts)',
    'U+F1220': 'a dense seal-script glyph with a framed net-like top',
    'U+F4C5A': 'seal script: a vase-like part on the left, a flute-like part with long teeth on the right',
    'U+F234E': 'a concentric target symbol',
    # ---- A: planef, the print crops
    'U+F3923': 'seal script: three curved strokes beside a framed box',
    'U+F438E': 'seal script: a vase-like part on the left, a comb-like part with long teeth on the right',
    'U+F28B7': 'a cursive glyph of two curled parts',
    'U+F180D': 'a grass-like top with a loop over a 凵-like bottom',
    'U+FC6BA': 'a solid blob with one hole',
    # ---- A: planef, the part 火 as the query
    'U+F21AB': '火 in a heavy face: fire alone',
    'U+F02EB': '火 with its two dots drawn as short bars: fire alone',
    'U+F92B0': '火 crossed by a long horizontal',
    'U+F1479': 'fire between two angle brackets with dots',
    'U+F9052': 'a 韦-like form: no fire',
    # ---- A: planef, the right part as the query — the three nearest of the whole search
    'U+F1E30': 'the top of the right part over 鬼 (with the 儿 legs): the bottom is not ⿸丆工 — not the right part',
    'U+F632F': 'the top of the right part over a 口-like box: no 丆, no 工 — not the right part',
    'U+F6D1A': 'the top of the right part over a horizontal with a left-falling stroke and 土: one horizontal fewer than the 工 of the right part — near, not the same; and no fire',
    'U+F96DE': 'a long 髟-like top over a 壬-like bottom',
    'U+F1228': 'a solid symbol: uprights over an oval',
    # ---- B: planef, the rough composition
    'U+F8859': '⿰火室-like: fire on the left, a cover over 至-like strokes on the right',
    'U+F9728': 'fire on the left, 丷 over 业-like strokes on the right',
    'U+F030B': '⿰火亘: fire on the left, 一 over 日 on the right',
    'U+F206D': 'fire on the left, a 美-like form (丷, bars, 大) on the right',
    'U+F6178': '⿰火重',
    'U+F1528': '魁: 鬼 on the left, 斗 on the right',
    'U+F10B9': 'a small cursive two-part glyph',
    'U+F2A85': '⿰鬼 with 㡭-like strokes',
    'U+F1ABB': '⿰鬼 with 刁-like strokes',
    'U+F2114': 'a 禾-like top over 鬼 (魏-like)',
    'U+F0591': '⿰火煮',
    'U+F85F1': '鬻-like: two 弓 flanking a 鬲-like form',
    'U+F67DA': '⿰户隹-like with a 卩 on the right',
    'U+F2325': '⿱廿⿰口口: the top of 燕',
    'U+F2406': 'two 合-like forms, one heavy, one cursive',
    'U+F8835': '金 on the left, 业-like strokes on the right',
    'U+F1C76': '⿰鬼 with 㒸-like strokes',
    'U+F7BCE': '⿰鬼斗: 魁 as the vendor draws it',
    'U+F1882': '⿰鬼 with dense 維-like strokes',
    'U+F01B2': 'fire on the left, a 喬-like form on the right',
    # ---- B50: planef, the rough composition, ranks 21–50
    'U+F602E': 'four 月-like shapes side by side',
    'U+F0D56': '甶 over 几 (a 鬼-like form)',
    'U+F15D3': 'a 襃-like form: a cover-like top over 衣',
    'U+FC6DD': '⿰火容: fire on the left, 容 on the right (熔)',
    'U+F1053': 'a cursive two-part glyph with a 火-like left: not legible as the form',
    'U+F1484': '米 on the left, 攵-like strokes over 又 on the right (a 敉-like form)',
    'U+F11E7': '⿰車龜',
    'U+FCEF6': '女 with 罒-like strokes on the right',
    'U+F74B7': '⿰九鳥-like (鳩)',
    'U+F026D': 'fire on the left, a cover over 大-like strokes on the right (奐-like)',
    'U+F1981': '⿰夫見 (規-like)',
    'U+F28D8': '⿰鬼 with a 罒-like top on the right',
    'U+F1AB8': '⿰亲見 (親-like)',
    'U+F8697': 'fire on the left, ⿱小冖口 (尚-like) on the right',
    'U+F9A6A': '金 on the left, ⿰氵皿-like strokes on the right',
    'U+F2240': 'a 虍-like top over 鳥-like strokes',
    'U+F597A': 'a 牛-like left part, 毎-like strokes on the right',
    'U+F9999': '⿰大單',
    'U+F27B4': 'a dense stacked form: 車 under a 髟-like top',
    'U+F121F': '馬 in a heavy face',
    'U+F20AB': '麥 with a ⺈-like part on the right',
    'U+F2234': '户 with 冊-like strokes below',
    'U+F7B26': '⿰走羽-like (翹-like)',
    'U+F15D5': '⿰鬼攵: 鬼 on the left, 攵 on the right',
    'U+F5C81': '⿰火莫-like: fire on the left, 莫 on the right',
    'U+F1209': 'a solid symbol: three uprights over an oval',
    'U+F1870': '⿰走 with 畢-like strokes',
    'U+F8A76': '⿰鬼異',
    'U+F1843': 'a small heavy glyph: slanting strokes over a 目-like form',
    # ---- B50: planef, the first print crop, ranks 6–50 (1–5 are checkpoint A\'s)
    'U+F3939': 'seal script: curved strokes beside a framed box (as U+F3923)',
    'U+F5B34': 'a heavy 木-like form with four radiating strokes and a 丷 top',
    'U+F53A0': 'seal script: curved strokes beside a dense flute-like part',
    'U+F0D60': 'a small 荚-like form: 艹 over 大 with two loops',
    'U+F3EDF': 'seal script: a vase-like left part beside a flute-like part with long teeth',
    'U+F36A6': 'seal script: a 卅/冊-like form with curled ends',
    'U+F470B': 'seal script: a dense 金-like left part beside a flute-like right part',
    'U+F46DA': 'seal script: 人 over 冊 (侖-like)',
    'U+F46A9': 'seal script: 入 over 冊 with extra strokes',
    'U+F46E0': 'seal script: a 侖-like left part beside long teeth',
    'U+F3EDE': 'seal script: a dense 鑿-like form',
    'U+F43ED': 'seal script: two stacked framed boxes',
    'U+F4C64': 'seal script: a dense framed form',
    'U+F4C75': 'seal script: two framed parts with teeth',
    'U+F103F': 'a solid cup-shaped blob',
    'U+F3CE7': 'seal script: 示-like',
    'U+F950E': 'a 合-like left part over a 齒-like right part',
    'U+F4C6D': 'seal script: a dense framed form',
    'U+F43DA': 'seal script: two stacked parts with 由-like boxes',
    'U+F1488': 'an ancient-script form: a man-like top over four dots',
    'U+F4C35': 'seal script: a 侖-like left part beside a flute-like right part',
    'U+FC712': 'a small 卄-like symbol with two dots',
    'U+F43A6': 'seal script: a vase-like left part beside a 齒-like right part with teeth',
    'U+F53DA': 'seal script: a dense framed form',
    'U+F4E22': 'seal script: 侖-like',
    'U+F53A1': 'seal script: curved strokes beside a dense flute-like part',
    'U+F4A61': 'seal script: a 合-like left part over a 齒-like right part',
    'U+F55E6': 'seal script: a 金-like dense form',
    'U+F53F0': 'seal script: two parts with 由-like boxes',
    'U+F37B4': 'seal script: a tree-like left part beside a 曲-like framed box',
    'U+F4DA2': 'seal script: a dense framed form',
    'U+F3794': 'seal script: ⿰木星-like (木 beside 日 over 生)',
    'U+F538E': 'seal script: curved strokes beside a dense part',
    'U+F43C3': 'seal script: 函-like (a framed 亡-like form)',
    'U+F39E5': 'seal script: a dense framed form',
    'U+F3CD5': 'seal script: ⺾ over 示 (宗-like)',
    'U+F53E7': 'seal script: two dense framed parts',
    'U+F4615': 'seal script: curved strokes beside a framed 㐅',
    'U+F5377': 'seal script: curved strokes beside framed boxes',
    # ---- B50: planef, the second print crop, ranks 6–50
    'U+F1489': 'a 山-like top with curled strokes over a long base line',
    'U+F46A4': 'seal script: 人 over 冊 with 釆-like strokes',
    'U+F7ED2': 'a dense cursive glyph of several parts',
    'U+F13CD': 'a 巾-like frame with crossed strokes inside',
    'U+F92D3': 'a cursive glyph: a 犭-like left part with 勹-like strokes',
    'U+F0D52': 'a ㇒/刀-like top over a 糸-like bottom',
    'U+F1952': 'a 釆-like left part with strokes over a 皿-like bottom',
    'U+F250A': 'a heavy 聖-like form (耳 and 又 over 土)',
    'U+F5966': 'a solid disk with a question mark: a placeholder sign',
    'U+F1226': 'a solid symbol: uprights over an oval',
    'U+F44D4': 'a cursive form with three 口-like loops in a row',
    'U+F045E': '麗-like: two hill-like tops over 鹿',
    'U+F6E84': '⺌-like strokes over 鹿-like strokes',
    'U+F195A': 'an arch over a 皿 with uprights (a 合-like symbol)',
    'U+F0D6A': 'two 人-like forms over 木: no fire, nothing of the right part',
    'U+F1844': 'a 釆-like left part with a 毋-like right part (繁-like)',
    'U+F1950': 'an arch over a 皿 with uprights, as U+F195A',
    'U+FCDA0': 'a 走-like bottom with 生-like strokes on top',
    'U+F1693': 'a 襾-like top over 皿 (需-like)',
    'U+F56A2': 'seal script: curved strokes beside a 齒-like part',
    'U+F17B9': 'a 走-like bottom with a 寅-like right part',
    'U+F0F27': 'a 旌-like form (a slanting man-like stroke and 方-like strokes beside a 氏-like part)',
    'U+F53D0': 'seal script: a vase-like left part beside a 齒-like right part with teeth',
    'U+F495D': 'seal script: a 侖-like left part beside long teeth',
    'U+F463B': 'seal script: a framed 壺-like form',
    'U+F57E0': 'seal script: a framed dense form',
    'U+F07C8': 'a dense cursive glyph',
    'U+F4BBD': 'a cursive glyph (絲-like)',
    'U+F9659': 'a 耂-like top over four dots',
    'U+F43C7': 'seal script: two dense framed parts',
    # ---- the encoded candidates that have no IDS
    'U+FFED': 'a solid square (a fullwidth blank form): no character',
    'U+115BD': 'a single dot (a Siddham sign that plane2 maps): no character — not the form',
    'U+115C0': 'a single dot (a Siddham sign that plane2 maps): no character — not the form',
    # ---- the nearest encoded ones: their IDS is taken from the index by verdict() and is not written here again
    # (eight code points and nine IDS strings first typed here were misread off the sheet labels; the record now carries
    # only what was seen, and every key must be a candidate of the records — asserted in main())
    'U+7159': 'fire on the left; the right part has a 覀-like top over 土 — not the form; the nearest of plane0 (2.11)',
    'U+714B': 'fire on the left, 星 on the right (煋)', 'U+71A4': 'fire on the left, 翌 on the right', 'U+7144': 'fire on the left, 重 on the right (煄)',
    'U+7143': 'fire on the left, 奎-like strokes on the right (煃)',
    'U+2E2C4': 'no fire: 夾 on the left, 羽 on the right; the nearest of plane2 (1.94)',
    'U+241F6': 'fire on the left, 丞 on the right', 'U+2429B': 'fire on the left, two 丑-like forms one over the other on the right',
    'U+24337': 'fire on the left; the right part is 恚-like — not the form', 'U+242E8': 'fire on the left, 左-like and 丑-like forms on the right',
    'U+24383': 'fire on the left; a tall right part with a 竹-like top over a frame — not the form',
    'U+24252': 'fire on the left, 豸-like strokes on the right',
    'U+24312': 'fire on the left; the right part has a 罒-like top — not the form',
    'U+2445A': 'fire on the left, 瑩-like strokes on the right',
    'U+2441F': 'fire on the left, a 有-like form over 冏 on the right',
}
# the nearest ones, shown again at 360 px beside the carving (kin-*.png)
KIN = ['U+F1E30', 'U+F632F', 'U+F6D1A', 'U+F4C5A', 'U+F2CF3', 'U+F8859', 'U+F9728', 'U+F030B', 'U+F206D', 'U+F6178', 'U+F01B2', 'U+FC6DD', 'U+F5C81',
       'U+7159', 'U+714B', 'U+71A4', 'U+2E2C4', 'U+241F6', 'U+242E8', 'U+24383', 'U+24312', 'U+24252', 'U+24266', 'U+2445A', 'U+2441F', 'U+F026D', 'U+F0591', 'U+F8697']
KIN_SHEETS = [  # (file, cells): a cell is (kind, what, label)
    ('kin-1.png', [('rough', None, 'rough composition'), ('print', 1, 'print, occurrence 1'), ('print', 2, 'print, occurrence 2'), ('cp', 'U+F1E30', 'planef U+F1E30'), ('cp', 'U+F632F', 'planef U+F632F')]),
    ('kin-2.png', [('cp', 'U+F6D1A', 'planef U+F6D1A'), ('ref', 'right', 'plane2 ' + f'U+{ord(RIGHT):05X} (the right part)'), ('hana', ord(RIGHT), f'HanaMinB U+{ord(RIGHT):05X}'),
                   ('ref', 'fire', 'plane0 火'), ('cp', 'U+' + f'{ord(KIN_CP):X}', 'plane2 ' + f'U+{ord(KIN_CP):05X} (near kin)')]),
    ('kin-3.png', [('cp', 'U+F4C5A', 'planef U+F4C5A'), ('cp', 'U+F2CF3', 'planef U+F2CF3'), ('cp', 'U+F8859', 'planef U+F8859'), ('cp', 'U+F9728', 'planef U+F9728'), ('cp', 'U+F030B', 'planef U+F030B')]),
    ('kin-4.png', [('cp', 'U+F206D', 'planef U+F206D'), ('cp', 'U+F6178', 'planef U+F6178'), ('cp', 'U+F01B2', 'planef U+F01B2'), ('cp', 'U+FC6DD', 'planef U+FC6DD'), ('cp', 'U+F5C81', 'planef U+F5C81')]),
    ('kin-5.png', [('cp', 'U+7159', 'plane0 U+7159'), ('cp', 'U+714B', 'plane0 U+714B'), ('cp', 'U+71A4', 'plane0 U+71A4'), ('cp', 'U+2E2C4', 'plane2 U+2E2C4'), ('cp', 'U+241F6', 'plane2 U+241F6')]),
    ('kin-6.png', [('cp', 'U+242E8', 'plane2 U+242E8'), ('cp', 'U+24383', 'plane2 U+24383'), ('cp', 'U+24312', 'plane2 U+24312'), ('cp', 'U+24252', 'plane2 U+24252'), ('cp', 'U+24266', 'plane2 U+24266')]),
    ('kin-7.png', [('cp', 'U+2445A', 'plane2 U+2445A'), ('cp', 'U+2441F', 'plane2 U+2441F'), ('cp', 'U+F026D', 'planef U+F026D'), ('cp', 'U+F0591', 'planef U+F0591'), ('cp', 'U+F8697', 'planef U+F8697')]),
]
_kin_cells = [c[1] for s in KIN_SHEETS for c in s[1] if c[0] == 'cp' and c[1] != f'U+{ord(KIN_CP):X}']      # the near kin itself is a reference, not a candidate
assert sorted(_kin_cells) == sorted(KIN) and len(set(KIN)) == len(KIN)
assert not [c for v in READ.values() for c in v if ord(c) > 0xFFFF], 'a literal outside the Basic Multilingual Plane'


_INV = _FB = None


def structure(cp):
    """the IDS of a code point in the index and its fallback (loaded once: the index is large)"""
    global _INV, _FB
    if _INV is None:
        idx = json.loads(INDEX.read_text(encoding='utf-8'))['index']
        _FB = json.loads(FALLBACK.read_text(encoding='utf-8'))
        _INV = {}
        for ids, v in idx.items():
            for e in v:
                _INV.setdefault(e[0], []).append(ids)
    return ids_of(_INV, _FB, cp)


def verdict(cp):
    ids = structure(int(cp[2:], 16))
    if T['ids'] in ids:
        raise SystemExit(f'{cp} has the IDS of the target: stop, a same-form glyph was found')
    note = READ.get(cp)
    if note:
        return ids, note, False
    if ids:
        return ids, 'IDS ' + ' / '.join(label_ids(ids).split(' / ')) + ': the parts are not fire and the right part (read on the labelled sheet)', False
    raise SystemExit(f'{cp} has neither an IDS nor a reading: review it before writing this record')


def drawn(font, cp, px):
    face = ImageFont.truetype(str(font), px)
    im = Image.new('L', (px + 40, px + 40), 255)
    ImageDraw.Draw(im).text((px / 2 + 20, px / 2 + 20 + px * 0.04), chr(cp), font=face, fill=0, anchor='mm')
    return im if im.getbbox() else None


def kin_sheets():
    px = 360
    rough = Image.open(EVID / 'queries' / 'rough-first.png').convert('L')
    for name, cells in KIN_SHEETS:
        pics = []
        for kind, what, label in cells:
            if kind == 'rough':
                k = round(px / max(rough.size))
                pic = rough.resize((rough.width * k, rough.height * k), Image.LANCZOS)
            elif kind == 'print':
                c = Image.open(EVID / 'queries' / f'occ{what}-scan-original.png').convert('L')
                k = round(px / max(c.size))
                pic = c.resize((c.width * k, c.height * k), Image.LANCZOS)
            elif kind == 'ref':
                pic = drawn(FONTS / ('guji-plane0.ttf' if what == 'fire' else 'guji-plane2.ttf'), 0x706B if what == 'fire' else ord(RIGHT), px)
            elif kind == 'hana':
                pic = drawn(HANA_B, what, px)
            else:
                cp = int(what[2:], 16)
                font = FONTS / ('guji-planef.ttf' if 0xF0000 <= cp <= 0xFFFFF else 'guji-plane0.ttf' if cp <= 0xFFFF else 'guji-plane2.ttf')
                pic = drawn(font, cp, px)
                assert pic is not None, (what, font.name)
            pics.append((pic, label))
        w = px + 60
        im = Image.new('L', (w * len(pics) + 10, px + 110), 235)
        d = ImageDraw.Draw(im)
        for i, (pic, label) in enumerate(pics):
            im.paste(pic, (10 + i * w + (w - 20 - pic.width) // 2, 10))
            d.text((10 + i * w, px + 50), label, font=LABEL, fill=0)
        im.save(FIG / name)
    print('kin sheets', len(KIN_SHEETS))


def reading_check(rec):
    """The readings were typed off the labels of the sheets, and labels are small: nine code points were misread before the
    record's assertions caught them. A misread key is caught when no candidate has that code; it would slip through only if
    it were the code of another candidate — most likely one whose code differs in one character. So every planef candidate
    that has such a neighbour is shown once more with the reading recorded for it (figures/ue741/check-*.png), to be looked
    at side by side. Returns what was checked."""
    cps = sorted({r['cp'] for res in rec.values() for f in res['fonts'] if f['font'] == 'guji-planef.ttf' for rows in f['top'].values() for r in rows})
    near = [(a, b) for i, a in enumerate(cps) for b in cps[i + 1:] if sum(x != y for x, y in zip(a, b)) == 1]
    involved = sorted({c for pair in near for c in pair})
    where = {}
    for tag, res in rec.items():
        for f in res['fonts']:
            for qname, rows in f['top'].items():
                for i, r in enumerate(rows):
                    where.setdefault(r['cp'], (tag, qname, i + 1))
    px, cols, per_col, lines = 170, 4, 5, 3
    face = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 16)
    big = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 22)
    cell_w, cell_h = 380, px + 44 + lines * 22
    sheets = []
    for k in range(0, len(involved), cols * per_col):
        group = involved[k:k + cols * per_col]
        rows_n = (len(group) + cols - 1) // cols
        im = Image.new('L', (cols * cell_w + 10, rows_n * cell_h + 10), 250)
        d = ImageDraw.Draw(im)
        for i, cp in enumerate(group):
            x, y = 10 + (i % cols) * cell_w, 10 + (i // cols) * cell_h
            pic = drawn(FONTS / 'guji-planef.ttf', int(cp[2:], 16), px)
            if pic is not None:
                im.paste(pic, (x, y))
            tag, qname, rank = where[cp]
            d.text((x + px + 20, y + 10), cp, font=big, fill=110)
            d.text((x + px + 20, y + 40), f'{tag} {qname.replace("-scan-original", "")[:14]}', font=face, fill=0)
            d.text((x + px + 20, y + 62), f'rank {rank}', font=face, fill=0)
            note = READ[cp]
            cut = [note[j:j + 21] for j in range(0, min(len(note), 21 * lines), 21)]
            for j, line in enumerate(cut):
                d.text((x + 4, y + px + 6 + j * 22), line, font=face, fill=0)
        name = f'check-{len(sheets) + 1}.png'
        im.save(FIG / name)
        sheets.append(dict(file=name, code_points=group, size=list(im.size)))
    return dict(planef_code_points=len(cps), pairs_one_character_apart=near, checked=len(involved), sheets=sheets)


def sync_registry(out):
    """the registry entry quotes this record's conclusions in its shape_sweep (written by freeze.py when the entry was registered):
    keep those texts equal to the record and change nothing else in the registry. Writes only when a text differs."""
    raw = REGISTRY.read_bytes()
    reg = json.loads(raw.decode('utf-8'))
    assert (json.dumps(reg, ensure_ascii=False, indent=2) + '\n').encode('utf-8') == raw, 'the registry is not in the formatting this script writes back'
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E741')
    sweep = entry['shape_sweep']
    want = {'checkpoint_A': out['conclusion']['A'], 'checkpoint_B': out['conclusion']['B'], 'extension': out['conclusion']['B50']}
    assert set(want) <= set(sweep) and all(set(sweep[k]) >= {'result', 'reviewed'} or k != 'extension' for k in want)
    differ = [k for k in want if sweep[k]['result'] != want[k]]
    reviewed_differs = sweep['extension']['reviewed'] != extension_reviewed(out['conclusion']['counts'])
    if not differ and not reviewed_differs:
        return 'registry entry: already quotes the record'
    before = json.loads(json.dumps(entry))
    for k in differ:
        sweep[k]['result'] = want[k]
    sweep['extension']['reviewed'] = extension_reviewed(out['conclusion']['counts'])
    again = json.loads(json.dumps(entry))
    changed = sorted(k for k in set(before) | set(again) if before.get(k) != again.get(k))
    assert changed == ['shape_sweep'] and entry['version'] == before['version'] == 1 and len(reg['glyphs']) == 51
    REGISTRY.write_bytes((json.dumps(reg, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return 'registry entry: ' + ', '.join(differ + (['extension.reviewed'] if reviewed_differs else [])) + ' brought equal to the record (only shape_sweep of the E741 entry changed)'


def main():
    rec = {tag: json.loads((EVID / f'shape-sweep-{tag}.json').read_text(encoding='utf-8')) for tag in ('A', 'B', 'B50')}
    q = {x['name']: x for r in rec.values() for x in r['queries']}
    assert q['occ1-scan-original']['sha256'] == sha_file(SOURCES / 'e741-scan-original.png') == sha_file(EVID / 'queries' / 'occ1-scan-original.png')
    assert q['occ2-scan-original']['sha256'] == sha_file(EVID / 'queries' / 'occ2-scan-original.png')
    assert q['user-crop']['sha256'] == sha_file(EVID / 'queries' / 'user-crop.png')
    assert q['rough']['sha256'] == sha_file(EVID / 'queries' / 'rough-first.png') == sha_file(EVID / 'rough-first' / 'rough.png')
    kin_sheets()
    check = reading_check(rec)
    out = dict(
        target=dict(code=T['code'], ids=T['ids'], page=T['page']), spec='docs/font-replenishment-spec.md §3.1', tool='tools/fonts/guji_font_sweep.py',
        order='A, then the first rough composition, then B — one after the other, before any component was looked at; nothing refined before B. '
              'B50 was run after the review of A and B had found nothing nearer than 2.1: the ranking was read 50 deep on the two fonts that carry the obscure forms',
        checkpoints={}, figures=dict(tool_sheets='figures/ue741/sweep-*.png (the tool\'s 380 px sheets of A and B, copied from the scratch directory the tool wrote to); of B50 not kept',
                                     labelled_sheets='figures/ue741/review-*.png (every candidate of a font and query in one picture, its IDS spelled out; review_sheet.py)',
                                     nearest='figures/ue741/kin-1.png … kin-7.png (the nearest 28 at 360 px beside the carving, the right part and fire)'),
        reading_check=check,
        scratch_paths='the tool recorded its queries and sheets under /private/tmp/dc-3209/formal/ and the two print crops under /private/tmp/dc-3209/crops/; '
                      'the query images are the bytes now kept under <event>/queries/ and tools/fonts/sources/, the sheets of A and B under figures/ue741/')
    n, all_cp, listed = 0, set(), {}
    for tag in ('A', 'B', 'B50'):
        res = rec[tag]
        cp = dict(fonts={f['font']: f['swept'] for f in res['fonts']}, queries=[x['name'] for x in res['queries']], seconds=res['seconds'],
                  generated_at=res['generated_at'], review_sheets=len(res['review_sheets']), candidates=[],
                  role={'A': 'checkpoint A: planef only, the print crops, the user\'s crop and the two parts as queries, top 5',
                        'B': 'checkpoint B: the three small fonts, the first rough composition, top 20',
                        'B50': 'extension (the assistant\'s): planef and plane2, top 50 of the rough composition and of the two print crops'}[tag])
        listed[tag] = set()
        for f in res['fonts']:
            for qname, rows in f['top'].items():
                for i, r in enumerate(rows):
                    ids, note, same = verdict(r['cp'])
                    cp['candidates'].append(dict(query=qname, font=f['font'], rank=i + 1, cp=r['cp'], score=r['score'], ids=ids, reading=note, same_form=same, nearest=r['cp'] in KIN))
                    listed[tag].add((f['font'], qname, r['cp']))
        cp['rows'] = len(cp['candidates'])
        cp['reviewed'] = cp['rows']
        cp['code_points'] = len({c['cp'] for c in cp['candidates']})
        out['checkpoints'][tag] = cp
        n += cp['rows']
        all_cp |= {c['cp'] for c in cp['candidates']}
    A, B, X = (out['checkpoints'][t] for t in ('A', 'B', 'B50'))
    assert (A['rows'], B['rows'], X['rows']) == (25, 60, 300) and len(A['queries']) == 5 and B['queries'] == ['rough'] and X['queries'] == ['rough', 'occ1-scan-original', 'occ2-scan-original']
    assert not [c for c in A['candidates'] + B['candidates'] + X['candidates'] if c['same_form']]
    # "not listed by A or B" is read by font and code point, whatever the query: a row shows the glyph of one font at one code
    # point, and A or B had already shown that glyph when any of their rows named it. (Until 2026-12-08 the comparison required
    # the same query as well and counted 10 rows and 8 code points more; found while the commit message was being written.
    # Both readings are kept in the record.)
    pairs_ab = {(c['font'], c['cp']) for t in ('A', 'B') for c in out['checkpoints'][t]['candidates']}
    new_rows = [c for c in X['candidates'] if (c['font'], c['cp']) not in pairs_ab]
    same_query = [c for c in X['candidates'] if (c['font'], c['query'], c['cp']) not in listed['A'] | listed['B']]
    same_query_cp = {c['cp'] for c in same_query}
    key = lambda c: (c['font'], c['query'], c['cp'])   # noqa: E731
    assert {key(c) for c in new_rows} <= {key(c) for c in same_query} and len(new_rows) != len(same_query), (len(new_rows), len(same_query))     # this record is the one the note above describes
    new_cp = {c['cp'] for c in new_rows}
    per_font = {}
    for c in X['candidates']:
        per_font.setdefault(c['font'][5:-4], {'rows': 0, 'code_points': set(), 'new_rows': 0, 'new_code_points': set()})
        per_font[c['font'][5:-4]]['rows'] += 1
        per_font[c['font'][5:-4]]['code_points'].add(c['cp'])
    for c in new_rows:
        per_font[c['font'][5:-4]]['new_rows'] += 1
        per_font[c['font'][5:-4]]['new_code_points'].add(c['cp'])
    ext = dict(fonts={k: dict(rows=v['rows'], code_points=len(v['code_points']), rows_not_listed_by_A_or_B=v['new_rows'], code_points_not_listed_by_A_or_B=len(v['new_code_points'])) for k, v in per_font.items()},
               rows_not_listed_by_A_or_B=len(new_rows), code_points_not_listed_by_A_or_B=len(new_cp),
               definition='a row or a code point of the extension counts as not listed by A or B when no row of A or B names the same font and code point, whatever its query',
               when_the_query_must_also_match=dict(rows=len(same_query), code_points=len(same_query_cp)))
    read_notes = [c for c in A['candidates'] + B['candidates'] + X['candidates'] if c['cp'] in READ]
    no_ids = [c for c in A['candidates'] + B['candidates'] + X['candidates'] if not c['ids']]
    assert all(c['cp'] in READ for c in no_ids) and all(c['cp'].startswith('U+F') or c['cp'] in ('U+FFED', 'U+115BD', 'U+115C0') for c in no_ids)
    swept = lambda cp_: '、'.join(f"{Path(f).name[5:-4]} {n:,}" for f, n in cp_['fonts'].items())   # noqa: E731
    near = lambda c, k: [f"{x['cp']}（{x['score']:.2f}）" for x in c if x['nearest']][:k]             # noqa: E731
    out['conclusion'] = dict(
        verdict='未发现同形字',
        A=f"未发现同形字（planef {list(A['fonts'].values())[0]:,} 个码位；查询：用户截图、原刻两处裁片、部件 火（U+706B）、部件 {RIGHT}（U+22029），各前 5 名，{A['rows']} 行、{A['code_points']} 个码位逐个看过）。"
          f"裁片的前 5 名是篆书字形、实心圆和同心圆符号；部件 火 的前 5 名是 火 的异形（其中 U+F9052 不是火）；部件 {RIGHT} 的前 5 名没有一个是它本身："
          '最近的是 U+F1E30（1.38，上部之下是 鬼）、U+F632F（1.47，上部之下是 口形框）、U+F6D1A（1.51，上部之下是 一、丿和 土，比 工 少一横）。',
        B=f"未发现同形字（{swept(B)} 个码位，粗组合查询各前 20 名，{B['rows']} 行逐个看过）。最近的是 planef U+F8859（2.11，⿰火室一类）、plane2 U+2E2C4（1.94，⿰夹羽）、plane0 煙 U+7159（2.11，⿰火里）；"
          '带 火 的候选右半分别是 里、星、翌、重、丞、室、容、莫——没有一个是目标',
        B50=f"未发现同形字（planef {X['fonts']['guji-planef.ttf']:,}、plane2 {X['fonts']['guji-plane2.ttf']:,} 个码位；粗组合与两处裁片三个查询各前 50 名，{X['rows']} 行、{X['code_points']} 个码位，"
          f"其中 {ext['rows_not_listed_by_A_or_B']} 行、{ext['code_points_not_listed_by_A_or_B']} 个码位是 A、B 没列过的（按字体与码位计、不问查询），都在带标签的大图上读过）。"
          'planef 第 21–50 名是 ⿰火容、⿰火莫 一类和 鬼、走 旁的密体字，裁片查询的名单是篆书字形和实心符号；plane2 按 IDS 逐个核对，带 火 的（⿰火凶、⿰火里、⿰火豕、⿰火委、⿰火聖、⿰火室）右半都不是目标',
        nearest=dict(A=near(A['candidates'], 6), B=near(B['candidates'], 12), B50=near(X['candidates'], 12)),
        counts=dict(rows=dict(A=A['rows'], B=B['rows'], B50=X['rows'], total=n), code_points=dict(A=A['code_points'], B=B['code_points'], B50=X['code_points'], A_or_B=len({c['cp'] for c in A['candidates'] + B['candidates']}),
                                                                                                 all=len(all_cp), **{'new_in_B50': ext['code_points_not_listed_by_A_or_B']}),
                   rows_in_B50_not_listed_by_A_or_B=ext['rows_not_listed_by_A_or_B'], per_font_of_B50=ext['fonts'],
                   without_ids=len(no_ids), with_a_written_reading=len(read_notes), with_an_ids_reading=n - len(read_notes),
                   definition=ext['definition'], when_the_query_must_also_match=ext['when_the_query_must_also_match']),
        correction=('the assistant first told the user "245 candidates"; that count was wrong. The counts here are computed from the three records: '
                    f'{n} rows, {len(all_cp)} distinct code points (A and B {len({c["cp"] for c in A["candidates"] + B["candidates"]})}, new in B50 {ext["code_points_not_listed_by_A_or_B"]}). '
                    'The second count was wrong in its turn: until 2026-12-08 the comparison required the same query and gave '
                    f'{len(same_query)} rows and {len(same_query_cp)} code points; by font and code point, whatever the query, it is {len(new_rows)} rows and {len(new_cp)} code points '
                    '(found while the commit message was being written; the record, the report, the Changelog and the registry entry were regenerated from this definition).'),
        note='A ranking is not proof of absence. What the code-point sweep cannot see is in audit.json (hidden_forms); the encoded forms that have no IDS in the index are screened in unihan-screen/.')
    (EVID / 'sweep-review.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    S = 'var/venvs/scan-grid/bin/python tools/fonts/guji_font_sweep.py'
    plan = dict(
        A=dict(command=f'{S} <queries/user-crop.png queries/occ1-scan-original.png queries/occ2-scan-original.png> --donor 火 --donor {RIGHT} --top 5 --font apps/guji-preview-grid/public/fonts/guji-planef.ttf --output shape-sweep-A.json --sheet sweep-A --jobs 3',
               query_images=dict(user_crop='queries/user-crop.png (the crop the user sent)', **{'occ1-scan-original': 'queries/occ1-scan-original.png = tools/fonts/sources/e741-scan-original.png (prep_crop.py)',
                                                                                                 'occ2-scan-original': 'queries/occ2-scan-original.png (prep_crop.py)'},
                                 donors={'U+706B': 'rendered by the tool from guji-plane0.ttf', 'U+22029': 'rendered by the tool from guji-plane2.ttf'})),
        B=dict(command=f'{S} <queries/rough-first.png> --top 20 --output shape-sweep-B.json --sheet sweep-B --jobs 3',
               query_images={'rough': 'queries/rough-first.png = rough-first/rough.png: the first composition of tools/fonts/ids_font_compose.py for ⿰火' + RIGHT +
                                      ' (both parts as standalone outlines, 火 from plane0 and the right part from plane2, squeezed to fit; nothing adjusted by hand)'}),
        B50=dict(command=f'{S} <queries/rough-first.png queries/occ1-scan-original.png queries/occ2-scan-original.png> --top 50 --font apps/guji-preview-grid/public/fonts/guji-planef.ttf --font apps/guji-preview-grid/public/fonts/guji-plane2.ttf --output shape-sweep-B50.json --sheet sweep-B50 --jobs 3',
                 query_images='the same three as A and B', note='the assistant\'s extension, run after the review of A and B; not a checkpoint of the spec'))
    (EVID / 'sweep-plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(sync_registry(out))
    print('rows', n, '| code points', len(all_cp), '| new in B50', ext, '| no IDS', len(no_ids), '| written readings', len(read_notes))
    assert not set(READ) - all_cp, ('a reading whose code point is not a candidate (misread off a label)', sorted(set(READ) - all_cp))


if __name__ == '__main__':
    main()
