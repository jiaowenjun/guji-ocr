"""Rebuild the approved batch outlines in isolation from the archived masks and donors."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image

EVENT = Path(__file__).resolve().parent
ROOT = EVENT.parents[3]
SOURCES = ROOT / 'tools/fonts/sources'
FONTS = ROOT / 'apps/guji-preview-grid/public/fonts'
PRIOR = EVENT.parent / '2026-12-08-all-draft-replenishment'
sys.path.insert(0, str(PRIOR))
from build import builder, outline_ink  # noqa: E402
from guji_pua_patch import build_compose  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font-directory', type=Path, default=FONTS)
    args = parser.parse_args()
    evidence = json.loads((EVENT / 'annotation.json').read_text())
    recipes = {}
    for page in evidence['pages']:
        for item in page['edits']:
            if item['status'] != 'new-glyph' or item['id'] != item['primary']:
                continue
            code = int(item['codepoint'][2:], 16)
            stem = ('u' if code > 0xFFFF else '') + f'{code:x}'
            recipes[code] = json.loads((SOURCES / f'{stem}-songti-v1.json').read_text())
    fonts = {name: TTFont(args.font_directory / name, recalcTimestamp=False)
             for name in {recipe['font'] for recipe in recipes.values()} | {'guji-planef.ttf'}}
    try:
        for code, recipe in recipes.items():
            font = fonts[recipe['font']]
            glyf = font['glyf']
            if recipe['construction'] == 'outline-v1':
                mask_path = ROOT / recipe['scan_source'].replace('scan-original', 'scan-mask')
                mask = np.asarray(Image.open(mask_path).convert('L')) < 128
                outline, _ = outline_ink(mask, (58, -116, 966, 833))
                reconstructed = builder.to_glyph([outline], glyf)
            elif recipe['construction'] == 'copy-glyph-v1':
                donor = fonts['guji-planef.ttf']
                donor_table = donor['glyf']
                donor_code = ord(recipe['components'][0]['source_char'])
                reconstructed = donor_table[donor.getBestCmap()[donor_code]]
                reconstructed.expand(donor_table)
            else:
                reconstructed = build_compose(font, recipe)
            assert sha256(reconstructed.compile(glyf)).hexdigest() == recipe['approved_glyph']['compiled_sha256'], f'U+{code:X}'
        print(f'{len(recipes)} recipes reproduced')
    finally:
        for font in fonts.values():
            font.close()


if __name__ == '__main__':
    main()
