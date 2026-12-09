"""Freeze a small-font ⿰女𡴋 form for the two 姆 entries."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVENT = ROOT / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
sys.path.insert(0, str(EVENT / 'scripts'))
import build_glyphs as glyphs

FONT_SOURCES = ROOT / 'tools/fonts/sources'
REGISTRY_ENTRY = dict(name='e755', key='p1218-0', page=1218, occurrence=1, cat='D',
                      ids='⿰女𡴋', code='U+E755', token='女𡴋', headword='娒',
                      site_para='別作母娒〈女𡴋〉。')


def build(name, key, page, occurrence, headword, code, ids, token, site_para):
    glyphs.SOURCES.mkdir(parents=True, exist_ok=True)
    builder = glyphs.Builder({(row['ids'], row['role']): row for row in json.loads((EVENT / 'forms.json').read_text())['pairs']})
    target = dict(name=name, key=key, page=page, occurrence=occurrence, cat='D', ids=ids,
                  code=code, token=token, headword=headword, site_para=site_para)
    spec = dict(structure='lr' if ids.startswith('⿰') else 'tb', parts=list(ids[1:]))
    mask = FONT_SOURCES / f'{name}-scan-mask.png'
    from PIL import Image
    Image.open(FONT_SOURCES / f'{name}-scan-original.png').convert('L').point(lambda value: 0 if value < 128 else 255).save(mask)
    recipe, pens = glyphs.package(builder, target, spec, ROOT / 'docs/research/evidence' / name / 'package')
    source_path = FONT_SOURCES / f'{name}-songti-v1.json'
    source_path.write_text(json.dumps(recipe, ensure_ascii=False, indent=1) + '\n')
    print(name, recipe['checks'], recipe['assembly_log'])


build(REGISTRY_ENTRY['name'], REGISTRY_ENTRY['key'], REGISTRY_ENTRY['page'],
      REGISTRY_ENTRY['occurrence'], REGISTRY_ENTRY['headword'], REGISTRY_ENTRY['code'],
      REGISTRY_ENTRY['ids'], REGISTRY_ENTRY['token'], REGISTRY_ENTRY['site_para'])
