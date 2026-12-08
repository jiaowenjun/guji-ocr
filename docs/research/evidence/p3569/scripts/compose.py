"""Rebuild the 3569 small glyph from the font's native stacked components."""
import json

from common import BOTTOM, EVID, FIG, T, TOP, add_paths

add_paths()
import build_glyphs as builder
import forms


def main():
    pairs = []
    records = []
    for char, role in ((TOP, 'above'), (BOTTOM, 'below')):
        result = forms.form(char, role)
        pairs.append(result)
        records.append({key: result[key] for key in ('ids', 'role', 'ok', 'n_analogs', 'tried')} | {
            'groups': [[forms.record(part) for part in group] for group in result['groups']],
        })

    (EVID / 'forms.json').write_text(json.dumps(records, ensure_ascii=False, indent=2) + '\n')
    forms.sheet(pairs, str(FIG / 'components'), px=240)
    by_role = {(record['ids'], record['role']): record for record in records}
    spec = {'structure': 'tb', 'parts': [TOP, BOTTOM]}
    output = EVID / 'package'
    recipe, _ = builder.package(builder.Builder(by_role), T, spec, output)
    recipe['generator'] = 'docs/research/evidence/p3569/scripts/compose.py'
    recipe['generator_inputs'] = {
        'forms': 'docs/research/evidence/p3569/forms.json',
        'geometry': 'docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/build_glyphs.py',
    }
    recipe['description'] = '康熙字典 @3569 瓥條「奇字韻韻會補作」後的 ⿱㼌䖵。'
    (output / 'recipe.json').write_text(json.dumps(recipe, ensure_ascii=False, indent=2) + '\n')
    for part in recipe['components']:
        print(part['how'])
    print(recipe['checks'], recipe['metrics'])


if __name__ == '__main__':
    main()
