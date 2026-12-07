"""Copy recipes for the three targets: the whole donor glyph — every contour with its points, flags and TrueType
instructions — frozen in the schema of tools/fonts/guji_pua_patch.py build_compose (scheme compose, one component of kind
'copy'), so that tools/fonts/guji_std_patch.py writes it unchanged. Nothing here touches the production fonts.

    python3 build_copies.py
Writes <event>/packages/<key>/{recipe.json, glyph.svg, glyph-{220,72,40,24}.png}, <event>/build-log.json and
<figures>/copy-review-1.png (print | donor glyph from the donor font | the copy from a temporary copy of the target
font with the glyph added | the copy at 72 / 40 / 24 px).
Checks per copy: the glyph rebuilt from the recipe compiles to the same bytes as the donor's glyph in the donor font
(outline, point order, flags, instructions); the donor's advance and left side bearing are what the writer sets (1024
and xMin); rendered from that temporary copy of the target font it gives the same pixels at 220 / 72 / 40 / 24 px as the
donor font does. The gate reading is computed exactly as the writer does (its own patch_font and rendering)."""
import copy
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.ttProgram import Program
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, DONOR, EVID, FIG, PREV, FONTS, REPO, SOURCES, TARGET_FONT, USER_DECISION  # noqa: E402

sys.path.insert(0, str(PREV / 'scripts'))
import build_glyphs as B  # noqa: E402  (path_of, image_of, contours — the previous event's rendering helpers)
import specs  # noqa: E402
sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import build_compose, norm_ink, chamfer  # noqa: E402
from guji_std_patch import patch_font  # noqa: E402

SCRATCH = Path('/tmp/dc-apply/build')
SIZES = (220, 72, 40, 24)
PLANE = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}


def glyph_bytes_equal(a, b):
    return bytes(a) == bytes(b)


def render_ink(font_path, ch, px):
    """the glyph's bitmap and bounding box as Pillow places it (bearing included)"""
    face = ImageFont.truetype(str(font_path), px)
    return face.getbbox(ch), bytes(face.getmask(ch, mode='L'))


def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    audit = json.loads((EVID / 'audit.json').read_text())
    target = TTFont(str(FONTS / TARGET_FONT), recalcTimestamp=False)
    rows, log = [], {}
    for t in COPIES:
        d = DONOR[t['code']]
        cp, dcp = int(t['code'][2:], 16), d['cp']
        donor = TTFont(str(FONTS / d['font']), recalcTimestamp=False)
        g = donor['glyf'][donor.getBestCmap()[dcp]]
        assert not g.isComposite() and cp not in target.getBestCmap()
        g.recalcBounds(donor['glyf'])
        donor_sha = hashlib.sha256(g.compile(donor['glyf'])).hexdigest()
        frozen = dict(number_of_contours=int(g.numberOfContours), coordinates=[[int(x), int(y)] for x, y in g.coordinates],
                      end_points=[int(v) for v in g.endPtsOfContours], flags=[int(f) for f in g.flags],
                      instructions=[int(b) for b in g.program.getBytecode()], compiled_sha256=donor_sha)
        box = [int(g.xMin), int(g.yMin), int(g.xMax), int(g.yMax)]
        n = int(g.numberOfContours)
        external = d['font'] != TARGET_FONT
        hm = donor['hmtx'][donor.getBestCmap()[dcp]]          # (advance, left side bearing) of the donor
        comp = dict(role='whole', kind='copy', source_char=chr(dcp), codepoint=f'U+{dcp:04X}', source_font=d['font'], analog=None, contours=n, box=box,
                    how=(f"整字：{PLANE[d['font']]} 的 {chr(dcp)} U+{dcp:04X} 的全部 {n} 条轮廓、{len(g.coordinates)} 个点和 {len(frozen['instructions'])} 字节 TrueType 指令，"
                         f"坐标、点序、标志逐一相同；不平移、不缩放（供体的 advance {hm[0]}、左轴承 {hm[1]}＝xMin，与写入器所设相同）"),
                    summary=f"整字复制自 {PLANE[d['font']]} U+{dcp:04X}", points_kept_from_source=True,
                    contours_identical_to_source_when_untouched=[True] * n, path=None)
        recipe = dict(schema=2, scheme='compose', construction='copy-glyph-v1', revision=1,
                      description=(f"{t['code']}：康熙字典 @{t['page']} {t['headword'].lstrip('#')} {specs.context(t['code'], t['site_para'])}里的 {t['ids']}"
                                   f"（站方写成描述式 {t['token']}）；标准码位，仅小字字体；字形整字复制自 {PLANE[d['font']]} U+{dcp:04X}"
                                   f"（{d['found']}；用户 2026-12-07 定「按建議把現成字形複製到標準碼位」），不得用描述式代替。"),
                      descriptive_ids=t['ids'], font=TARGET_FONT, units_per_em=1024,
                      generator='docs/research/evidence/2026-12-07-descriptive-chars-copy/scripts/build_copies.py',
                      generator_inputs=dict(audit='docs/research/evidence/2026-12-07-descriptive-chars-copy/audit.json',
                                           same_form_search=['docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-A.json',
                                                             'docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-B.json',
                                                             'docs/research/evidence/2026-12-07-descriptive-chars-copy/shape-sweep-recheck.json'],
                                           decision=USER_DECISION),
                      unicode_status='standard-codepoint-confirmed', components=[comp],
                      donor_glyph_sha256={} if external else {f'{dcp:04X}': donor_sha},
                      external_donors=[dict(font=f"apps/guji-preview-grid/public/fonts/{d['font']}", font_sha256=audit['fonts_before'][d['font']]['sha256'],
                                            glyph_sha256={f'{dcp:04X}': donor_sha})] if external else [],
                      approved_glyph=frozen, metrics={'hmtx': [1024, box[0]]},
                      scan_source=f"tools/fonts/sources/{t['name']}-scan-original.png", verification={}, checks={}, assembly_log=[],
                      note=("字形不是合成的：同形字搜索（规范 v2 §3.1 的两个检查点）找到字体里已有的同形字，按规范停下、报给用户；用户 2026-12-07 决定把这个现成字形"
                            "整字复制到标准码位。配方的 approved_glyph 就是供体字形的轮廓数据（含指令），build_compose 重建后的编译字节与供体字形相同；"
                            "供体字体与目标字体的 fpgm／prep／cvt 表逐字节相同（audit.json），所以指令在目标字体里的含义不变。与原刻裁片的 chamfer 只作回归绊线。"))
        # 1. the glyph rebuilt from the recipe is the donor's glyph, byte for byte
        glyph = build_compose(target, recipe)
        rebuilt = hashlib.sha256(glyph.compile(target['glyf'])).hexdigest()
        assert rebuilt == donor_sha, (t['code'], 'the rebuilt glyph differs from the donor')
        # 2. a temporary copy of the target font with the glyph added — the writer's own patch_font — for the gate reading and the renders
        tmp = SCRATCH / f"{t['name']}-{TARGET_FONT}"
        patch_font(str(FONTS / TARGET_FONT), cp, glyph, str(tmp))
        mask_path = SOURCES / f"{t['name']}-scan-mask.png"
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=ImageFont.truetype(str(tmp), 220), fill=0)
        score = float(chamfer(norm_ink(np.asarray(image) < 128), norm_ink(np.asarray(Image.open(mask_path).convert('L')) < 128)))
        gate = float(np.ceil((score + 0.25) * 2) / 2)
        recipe['verification'] = dict(max_chamfer=gate, chamfer_to_print_gate=round(score, 3),
                                      note='与原刻裁片的 chamfer 只作回归绊线（闸值＝本版读数加 0.25 后上取到 0.5），不是字形身份的证明；字形是字体自己的同形字，不拟合木刻。')
        # 3. the copy renders exactly as the donor does, at the sizes the app uses
        same_px = {}
        for px in SIZES:
            same_px[px] = render_ink(FONTS / d['font'], chr(dcp), px) == render_ink(tmp, chr(cp), px)
        assert all(same_px.values()), (t['code'], same_px)
        assert list(hm) == [1024, box[0]], (t['code'], hm, box)
        with TTFont(str(tmp), recalcTimestamp=False) as tf:
            assert list(tf['hmtx'][tf.getBestCmap()[cp]]) == list(hm)
            pens = B.contours(tf, chr(cp))
        recipe['checks'] = dict(contours=n, points=int(len(g.coordinates)), box=box, instruction_bytes=len(frozen['instructions']),
                               compiled_equals_donor_glyph=rebuilt == donor_sha, donor_glyph_sha256=donor_sha,
                               donor_font_hinting_tables_identical_to_target=audit['hinting_tables_planef_vs_plane2_identical'] if external else 'same font',
                               hmtx_donor=list(hm), hmtx_as_written=list(hm), renders_identical_to_donor_at_px={str(k): v for k, v in same_px.items()},
                               chamfer_to_print_gate=round(score, 3), max_chamfer=gate)
        out = EVID / 'packages' / t['key']
        out.mkdir(parents=True, exist_ok=True)
        comp['path'] = B.path_of(pens)
        (out / 'recipe.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=1) + '\n')
        (out / 'glyph.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1200"><g transform="translate(0 1024) scale(1 -1)"><path d="' + comp['path'] + '" fill="currentColor"/></g></svg>')
        for px in SIZES:
            B.image_of(pens, px).save(out / f'glyph-{px}.png')
        rows.append((t, d, cp, dcp, tmp, score, gate))
        log[t['name']] = dict(code=t['code'], donor_font=d['font'], donor_cp=f'U+{dcp:04X}', contours=n, points=int(len(g.coordinates)),
                              instruction_bytes=len(frozen['instructions']), box=box, donor_glyph_sha256=donor_sha, rebuilt_equals_donor=True,
                              renders_identical_at_px=same_px, chamfer_to_print_gate=round(score, 3), gate=gate)
        print(t['code'], '←', d['font'], f'U+{dcp:04X}', n, 'contours', len(g.coordinates), 'points', len(frozen['instructions']), 'instr bytes',
              '| compiled == donor', '| renders identical', all(same_px.values()), '| gate', round(score, 3), '/', gate, flush=True)
    (EVID / 'build-log.json').write_text(json.dumps(log, ensure_ascii=False, indent=1) + '\n')
    # review sheet: one row per copy
    cell, label_h = 250, 24
    small = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 15)
    cjk = ImageFont.truetype(str(FONTS / 'guji-plane0.ttf'), 20)
    cols = ['print @page', 'print mask', 'donor (its font), 220 px', 'copy (plane2 + glyph), 220 px', 'copy 72 px', 'copy 40 px', 'copy 24 px']
    sheet = Image.new('L', (7 * cell + 8, len(rows) * (cell + label_h) + label_h + 8), 255)
    draw = ImageDraw.Draw(sheet)
    for i, c in enumerate(cols):
        draw.text((i * cell + 6, 4), c, fill=0, font=small)
    for r, (t, d, cp, dcp, tmp, score, gate) in enumerate(rows):
        y = label_h + r * (cell + label_h) + 4
        draw.text((6, y), f"{t['code']} (print @{t['page']})  <-  {PLANE[d['font']]} U+{dcp:04X}   chamfer {score:.3f} / gate {gate}", fill=0, font=small)
        for i, im in enumerate((Image.open(SOURCES / f"{t['name']}-scan-original.png").convert('L'), Image.open(SOURCES / f"{t['name']}-scan-mask.png").convert('L'))):
            im = im.copy(); im.thumbnail((cell - 10, cell - 10)); sheet.paste(im, (i * cell + 5, y + label_h - 4))
        for i, (path, ch) in enumerate(((FONTS / d['font'], chr(dcp)), (tmp, chr(cp)))):
            tile = Image.new('L', (cell, cell), 255)
            ImageDraw.Draw(tile).text((cell // 2, cell // 2), ch, font=ImageFont.truetype(str(path), 220), fill=0, anchor='mm')
            sheet.paste(tile, ((2 + i) * cell, y + label_h - 4))
        for i, px in enumerate(SIZES[1:]):
            tile = Image.new('L', (cell, cell), 255)
            ImageDraw.Draw(tile).text((cell // 2, cell // 2), chr(cp), font=ImageFont.truetype(str(tmp), px), fill=0, anchor='mm')
            sheet.paste(tile, ((4 + i) * cell, y + label_h - 4))
    sheet.save(FIG / 'copy-review-1.png')
    print('review sheet', FIG / 'copy-review-1.png', sheet.size)


if __name__ == '__main__':
    main()
