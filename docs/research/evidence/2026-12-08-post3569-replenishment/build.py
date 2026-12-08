"""Build the eight frozen small-font recipes from the audited printed forms."""
import json
from pathlib import Path
import sys

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageOps
from scipy import ndimage

EVID = Path(__file__).resolve().parent
REPO = EVID.parents[3]
AUDIT = EVID.parent / '2026-12-08-post3569-descriptive-chars'
PREVIOUS = EVID.parent / '2026-12-04-descriptive-chars-font' / 'scripts'
SOURCES = REPO / 'tools/fonts/sources'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
FIG = EVID.parents[1] / 'figures' / EVID.name
sys.path[:0] = [str(PREVIOUS), str(REPO / 'tools/fonts')]
import build_glyphs as builder
import forms
from guji_pua_patch import build_compose, chamfer, norm_ink
from guji_std_patch import patch_font

TARGETS = {
    3593: ('E743', '革產'),
    3747: ('303D4', None),
    3778: ('E744', '木遠'),
    3812: ('E745', '目𧆨'),
    3856: ('E746', '目尒'),
    3889: ('E747', '盾叐'),
    3904: ('30980', '目眷'),
    3978: ('E748', '友月'),
}


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def prepare_scan(record, stem):
    image = Image.open(AUDIT / record['scan']['crop']).convert('L')
    source = SOURCES / f'{stem}-scan-original.png'
    image.save(source)
    gray = np.asarray(image)
    # The cell can touch the book-title frame. Ignore the margin and shadows in the paper.
    ink = gray < 122
    if record['page'] in (3778, 3812, 3904):
        ink[:, :5] = False
        ink[:, -5:] = False
    labels, _ = ndimage.label(ink, structure=np.ones((3, 3), dtype=int))
    counts = np.bincount(labels.ravel())
    ink &= counts[labels] >= 4
    Image.fromarray(np.where(ink, 0, 255).astype(np.uint8)).save(SOURCES / f'{stem}-scan-mask.png')
    return str(source.relative_to(REPO)), ink


def copy_303d4(record, source, mask, trial):
    donor_path, target_path = FONTS / 'guji-planef.ttf', FONTS / 'guji-plane2.ttf'
    with TTFont(donor_path, recalcTimestamp=False) as donor, TTFont(target_path, recalcTimestamp=False) as target:
        tables = {k: donor.getTableData(k) == target.getTableData(k) for k in ('fpgm', 'prep', 'cvt ')}
        assert all(tables.values()) and donor['head'].unitsPerEm == target['head'].unitsPerEm == 1024
        donor_name = donor.getBestCmap()[0xF5DDA]
        glyph = donor['glyf'][donor_name]
        assert glyph.numberOfContours > 0 and not glyph.isComposite()
        frozen = builder.freeze(glyph, donor['glyf'])
        box = [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax]
        assert donor['hmtx'][donor_name] == (1024, box[0])
        pens = builder.contours(donor, chr(0xF5DDA))
        recipe = dict(schema=2, scheme='compose', construction='copy-glyph-v1', revision=1,
                      description='@3747 𤼍條「音」後的 𰏔。', descriptive_ids=record['ids'], font=target_path.name,
                      units_per_em=1024, unicode_status='standard-codepoint-confirmed',
                      components=[dict(role='whole', kind='copy', source_char=chr(0xF5DDA), codepoint='U+F5DDA', source_font=donor_path.name,
                                       contours=glyph.numberOfContours, box=box, path=builder.path_of(pens))], donor_glyph_sha256={},
                      external_donors=[dict(font=str(donor_path.relative_to(REPO)), glyph_sha256={'F5DDA': frozen['compiled_sha256']})],
                      approved_glyph=frozen, metrics={'hmtx': [1024, box[0]]}, scan_source=source)
        rebuilt = build_compose(target, recipe)
        assert rebuilt.compile(target['glyf']) == glyph.compile(donor['glyf'])
        patch_font(str(target_path), 0x303D4, rebuilt, str(trial))
        pixels = {}
        for size in (24, 40, 72, 220):
            da, ta = ImageFont.truetype(donor_path, size), ImageFont.truetype(trial, size)
            pixels[size] = da.getbbox(chr(0xF5DDA)) == ta.getbbox('𰏔') and bytes(da.getmask(chr(0xF5DDA))) == bytes(ta.getmask('𰏔'))
        assert all(pixels.values())
        img = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(img).text((44, 44), '𰏔', font=ImageFont.truetype(trial, 220), fill=0)
        score = float(chamfer(norm_ink(np.asarray(img) < 128), norm_ink(mask)))
        recipe['checks'] = dict(box=box, contours=glyph.numberOfContours, points=len(glyph.coordinates), hinting_tables=tables,
                                identical_donor_pixels=pixels, chamfer_to_print_gate=round(score, 3))
        recipe['verification'] = dict(max_chamfer=float(np.ceil((score + .25) * 2) / 2))
        return recipe, pens


def main():
    import tempfile

    FIG.mkdir(parents=True, exist_ok=True)
    inventory = json.loads((AUDIT / 'inventory.json').read_text())
    records = {r['page']: r for r in inventory['rows']}
    by_page = {}
    pairs = {}
    labels = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 17)
    with tempfile.TemporaryDirectory() as scratch:
        scratch = Path(scratch)
        for page, (code, parts) in TARGETS.items():
            rec = records[page]
            stem = code.lower() if code.startswith('E') else 'u' + code.lower()
            source, mask = prepare_scan(rec, stem)
            if parts is None:
                recipe, pens = copy_303d4(rec, source, mask, scratch / 'copy.ttf')
            else:
                structure = 'tb' if rec['ids'].startswith('⿱') else 'lr'
                roles = ('above', 'below') if structure == 'tb' else ('left', 'right')
                for part, role in zip(parts, roles):
                    key = part, role
                    if key not in pairs:
                        result = forms.form(part, role)
                        pairs[key] = {k: result[k] for k in ('ids', 'role', 'ok', 'n_analogs', 'tried')} | {
                            'groups': [[forms.record(item) for item in group] for group in result['groups']],
                        }
                params = dict(structure=structure, parts=list(parts))
                target = dict(code='U+'+code, name=stem, cat='D' if code.startswith('E') else 'C', page=page, headword=rec['headword'],
                              site_para=''.join(rec['context']), ids=rec['ids'], token=rec['token'].replace('\n', ''))
                recipe, pens = builder.package(builder.Builder(pairs), target, params, scratch / stem)
                recipe['description'] = f'武英殿本 @{page} {rec["headword"]}條 {rec["ids"]}。'
                for component in recipe['components']:
                    if component['kind'] == 'standalone':
                        component['source_contour_indices'] = list(range(component['contours']))
                recipe['generator_inputs'] = dict(forms=str((EVID / 'component-forms.json').relative_to(REPO)), params=params)
            recipe['generator'] = str(Path(__file__).resolve().relative_to(REPO))
            recipe['inventory'] = str((AUDIT / 'inventory.json').relative_to(REPO))
            recipe['page'] = page
            dump(SOURCES / f'{stem}-songti-v1.json', recipe)
            by_page[page] = (code, recipe, pens, source)
            print(page, code, recipe['checks'], [c.get('summary', c['source_char']) for c in recipe['components']], flush=True)
        dump(EVID / 'component-forms.json', list(pairs.values()))
        cell_w, cell_h = 154, 154
        sheet = Image.new('L', (4 * cell_w, 4 + len(by_page) * cell_h), 242)
        draw = ImageDraw.Draw(sheet)
        for row, (page, (code, _, pens, source)) in enumerate(by_page.items()):
            tiles = [Image.open(REPO / source).convert('L'), *(builder.image_of(pens, size) for size in (132, 40, 24))]
            for col, (tile, label) in enumerate(zip(tiles, (f'{page} original', f'U+{code}', '40 px', '24 px'))):
                x, y = col * cell_w, row * cell_h
                tile = ImageOps.contain(tile, (133, 125))
                sheet.paste(tile, (x + (cell_w - tile.width) // 2, y + 2 + (125 - tile.height) // 2))
                draw.text((x + 12, y + 128), label, font=labels, fill=0)
        sheet.save(FIG / 'glyph-review.png')


if __name__ == '__main__':
    main()
