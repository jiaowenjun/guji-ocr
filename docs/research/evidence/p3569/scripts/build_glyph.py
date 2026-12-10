# -*- coding: utf-8 -*-
"""The glyph of U+E741, built with the functions of the 2026-12-04 batch's build_glyphs.py (imported): each part is taken,
at scale 1 and in place, from a real compound glyph in which it has the same role (forms.json); the two are laid between the
face edges with 20 units between them; when the natural sizes do not fit, every candidate split is condensed and scored and
the least costly wins. Writes <event>/package/ (recipe.json in the schema of tools/fonts/guji_pua_patch.py build_compose,
glyph.svg, glyph-{220,72,40,24}.png) and <event>/build-log.json. Nothing here touches the production fonts or the registry;
the recipe is copied to tools/fonts/sources/ by freeze.py.

    var/venvs/scan-grid/bin/python build_glyph.py"""
import json
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REPO, RIGHT, SPEC, T  # noqa: E402
import common  # noqa: E402

common.add_paths()
import build_glyphs as BG  # noqa: E402

LABEL = ImageFont.truetype('/System/Library/Fonts/Hiragino Sans GB.ttc', 20)
KIN = '\U000243EF'        # the nearest encoded form: fire on the left, an enclosure with crossed strokes inside over 土 on the right
assert f'U+{ord(KIN):X}' == 'U+243EF' and f'U+{ord(RIGHT):X}' == 'U+22029' and T['code'] == 'U+E741'


def review(out):
    """the print crop, the built glyph at four sizes, and for contrast the right part alone and the nearest kin"""
    tiles = []
    crop = Image.open(REPO / T['scan_original']).convert('L')
    k = 260 / crop.height
    crop = crop.resize((round(crop.width * k), 260), Image.LANCZOS)
    tiles.append(('原刻', crop.convert('RGB')))
    for px in (220, 72, 40, 24):
        im = Image.new('RGB', (280, 280), 'white')
        g = Image.open(EVID / 'package' / f'glyph-{px}.png').convert('L')
        im.paste(g.convert('RGB'), ((280 - g.width) // 2, (280 - g.height) // 2))
        tiles.append((f"{T['code']} {px}px", im))
    # the label font has no glyph for the IDS operator: the kin are described in words
    for label, cp in ((f'右部件 {RIGHT}（plane2 单字）\nU+{ord(RIGHT):05X}', ord(RIGHT)), (f'近亲：右半是 㢴下土\nU+{ord(KIN):05X}', ord(KIN))):
        im = Image.new('RGB', (280, 280), 'white')
        face = ImageFont.truetype(str(FONTS / 'guji-plane2.ttf'), 200)
        ImageDraw.Draw(im).text((140, 150), chr(cp), font=face, fill=0, anchor='mm')
        tiles.append((label, im))
    W = sum(t[1].width + 16 for t in tiles) + 16
    H = 280 + 70
    sheet = Image.new('RGB', (W, H), (245, 245, 245))
    d = ImageDraw.Draw(sheet)
    x = 16
    for label, im in tiles:
        sheet.paste(im, (x, 20 + (280 - im.height) // 2))
        d.multiline_text((x, 310), label, font=LABEL, fill=0)
        x += im.width + 16
    sheet.save(out)


def main():
    pairs = json.loads((EVID / 'forms.json').read_text(encoding='utf-8'))['pairs']
    assert [(p['ids'], p['role']) for p in pairs] == [(SPEC['parts'][0], 'left'), (SPEC['parts'][1], 'right')] and all(p['ok'] for p in pairs)
    forms = {(r['ids'], r['role']): r for r in pairs}
    b = BG.Builder(forms)
    out = EVID / 'package'
    if out.exists():
        shutil.rmtree(out)
    recipe, _pens = BG.package(b, T, SPEC, out)
    # the provenance of this package (the batch's package() writes its own event's paths)
    recipe['generator'] = 'docs/research/evidence/ue741/scripts/build_glyph.py'
    recipe['generator_inputs'] = dict(geometry='docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/build_glyphs.py (Builder, side_by_side, fit, package), imported',
                                      forms='docs/research/evidence/ue741/forms.json', structure='docs/research/evidence/ue741/scripts/common.py (SPEC)')
    recipe['description'] = (f"{T['code']}：康熙字典 @{T['page']} {T['headword']} {T['headword_cp']} 条「{T['site_para']}」里的 {T['ids']}"
                             f"（站方写成描述式 {T['token_one_line']}）；项目私有区字位，仅小字字体，完整构形不得用描述式代替。")
    (out / 'recipe.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    c = recipe['checks']
    log = dict(assembly_log=recipe['assembly_log'], checks=c, verification=recipe['verification'], components=[dict(summary=x['summary'], how=x['how'], box=x['box'], kind=x['kind'], source_char=x['source_char'], codepoint=x['codepoint'], source_font=x['source_font'], contours=x['contours'], analog=x['analog']) for x in recipe['components']],
               metrics=recipe['metrics'])
    (EVID / 'build-log.json').write_text(json.dumps(log, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    FIG.mkdir(parents=True, exist_ok=True)
    review(FIG / 'review.png')
    print('contours', c['contours'], 'points', c['points'], 'box', c['box'], '| part distances', c['part_distances'], '| iou', c['union_iou'])
    print('chamfer to the print', c['chamfer_to_print'], 'gate', recipe['verification']['max_chamfer'], '(tool score', c['chamfer_to_print_gate'], ')')
    for line in recipe['assembly_log']:
        print('  ', line)
    for x in recipe['components']:
        print('  ', x['summary'], '|', x['how'])


if __name__ == '__main__':
    main()
