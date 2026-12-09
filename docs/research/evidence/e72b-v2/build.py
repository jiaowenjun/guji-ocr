"""Freeze a revised small-font ⿱丸弓 form for the @1708 line."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
EVENT = ROOT / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
sys.path.insert(0, str(EVENT / 'scripts'))
import build_glyphs as glyphs

builder = glyphs.Builder({(row['ids'], row['role']): row for row in json.loads((EVENT / 'forms.json').read_text())['pairs']})
target = dict(name='e72b', key='p1708-0', page=1708, occurrence=1, cat='D', ids='⿱丸弓',
              code='U+E72B', token='丸下弓', headword='𢎫', site_para='【玉篇】亦作〈丸下弓〉。')
spec = dict(structure='tb', parts=['丸', '弓'])
mask = Path('tools/fonts/sources/e72b-v2-scan-original.png')
from PIL import Image
Image.open(mask).convert('L').point(lambda value: 0 if value < 128 else 255).save('tools/fonts/sources/e72b-v2-scan-mask.png')
recipe, pens = glyphs.package(builder, target, spec, Path('docs/research/evidence/e72b-v2/package'))
recipe['revision'] = 2
recipe['construction'] = 'arrangement-correction-v2'
recipe['description'] = 'U+E72B v2：康熙字典 @1708 𢎫條「【玉篇】亦作〈丸下弓〉。」原刻小字，修訂為 ⿱丸弓（上丸下弓）。'
recipe['generator'] = 'docs/research/evidence/e72b-v2/build.py'
recipe['scan_source'] = 'tools/fonts/sources/e72b-v2-scan-original.png'
recipe['scan_sha256'] = __import__('hashlib').sha256(mask.read_bytes()).hexdigest()
Path('tools/fonts/sources/e72b-songti-v2.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=1) + '\n')
print('e72b-v2', recipe['checks'], recipe['assembly_log'])
