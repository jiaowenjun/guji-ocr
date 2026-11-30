import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from PIL import Image

from tools.dataset.build_ids_font_pairs import assign_splits, build_font_pairs, label_options
from tools.dataset.build_ids_reference_dataset import parse_ids


def candidate(ids):
    parsed = parse_ids(ids)
    return {'ids': ids, 'source_id': 'fixture', 'status': parsed['status'],
            'tree': parsed.get('tree'), 'operator_count': parsed.get('operators')}


def sample(n, ids=None, raster=None):
    cp = 0x4E00 + n
    ids = ids or f'⿰木{chr(cp)}'
    leaves = sorted(set(ids[1:]))
    return {'sample_id': f'font0-U{cp:04X}', 'codepoint': f'U+{cp:04X}',
            'raster_sha256': raster or str(n), 'target_ids': [ids], 'leaf_tokens': leaves,
            'ids_references': [{'ids': ids, 'leaf_tokens': leaves}]}


def make_font(path, cps):
    builder = FontBuilder(1024, isTTF=True)
    order = ['.notdef'] + [f'g{i}' for i in range(len(cps))]
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({cp: order[i + 1] for i, cp in enumerate(cps)})
    glyphs = {}
    for i, name in enumerate(order):
        pen = TTGlyphPen(None)
        # Different notch locations survive tight-box normalization.
        if i:
            x = 80 + (i % 60) * 12
            y = 90 + (i // 60) * 80
            pen.moveTo((30, 30)); pen.lineTo((900, 30)); pen.lineTo((900, 900))
            pen.lineTo((x + 10, 900)); pen.lineTo((x + 10, y)); pen.lineTo((x, y))
            pen.lineTo((x, 900)); pen.lineTo((30, 900)); pen.closePath()
        glyphs[name] = pen.glyph()
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (1024, 0) for name in order})
    builder.setupHorizontalHeader(ascent=1000, descent=-24)
    builder.setupNameTable({'familyName': 'Fixture', 'styleName': 'Regular'})
    builder.setupOS2(sTypoAscender=1000, sTypoDescender=-24, usWinAscent=1000, usWinDescent=24)
    builder.setupPost(); builder.setupMaxp()
    builder.save(path)


class FontIdsTests(unittest.TestCase):
    def test_unresolved_labels_are_audited_without_dropping_resolved_alternatives(self):
        accepted, rejected = label_options({'ids_candidates': [
            candidate('⿰木木'), candidate('⿱一③'), candidate('⿰木&CDP-X;'), candidate('⿰木\ue000'),
        ]})
        self.assertEqual([c['ids'] for c in accepted], ['⿰木木'])
        self.assertEqual(len(rejected), 3)
        self.assertTrue(all(c['reason'] == 'unresolved_leaf' for c in rejected))

    def test_transitive_groups_prevent_ids_raster_and_alias_leakage(self):
        rows = [sample(i) for i in range(200)]
        rows[1] = sample(1, ids=rows[0]['target_ids'][0])
        rows[2]['raster_sha256'] = rows[1]['raster_sha256']
        # Compatibility ideograph U+F900 normalizes to U+8C48.
        rows.extend([dict(sample(210), codepoint='U+F900'), dict(sample(211), codepoint='U+8C48')])
        summary = assign_splits(rows, 20261128)
        self.assertEqual(len({r['split_group'] for r in rows[:3]}), 1)
        self.assertEqual(rows[-1]['split_group'], rows[-2]['split_group'])
        self.assertTrue(all(summary['splits'][s]['samples'] for s in ('train', 'validation', 'test')))
        for field in ('raster_sha256', 'split_group'):
            owners = {}
            for row in rows:
                self.assertEqual(owners.setdefault(row[field], row['split']), row['split'])
        ids_owners = {}
        for row in rows:
            for ids in row['target_ids']:
                self.assertEqual(ids_owners.setdefault(ids, row['split']), row['split'])
        reversed_rows = list(reversed([dict(row) for row in rows]))
        assign_splits(reversed_rows, 20261128)
        self.assertEqual({r['sample_id']: r['split'] for r in rows},
                         {r['sample_id']: r['split'] for r in reversed_rows})

    def test_font_export_separates_prediction_reference_check_and_training(self):
        with tempfile.TemporaryDirectory() as temp_name:
            root = Path(temp_name)
            fonts = {tag: root / f'{tag}.ttf' for tag in ('0', '2', 'f')}
            cps = list(range(0x4E00, 0x4E00 + 200))
            make_font(fonts['0'], cps[:110] + [0xE701])
            make_font(fonts['2'], cps[100:])  # Same codepoints route to plane 0.
            make_font(fonts['f'], [0x20, 0xF0001, 0xF0002])
            index, pua = root / 'index.json', root / 'pua.json'
            index.write_text(json.dumps({'index': {f'⿰木{chr(cp)}': [[f'{cp:X}', 1]] for cp in cps}}))
            pua.write_text(json.dumps({'index': {'⿱一木': ['F0001']}}))
            out = root / 'output'
            with contextlib.redirect_stdout(io.StringIO()):
                manifest = build_font_pairs(fonts, index, pua, out)
            self.assertEqual(manifest['summary']['labeled_samples'], 200)
            self.assertEqual(manifest['summary']['prediction_samples'], 1)
            self.assertEqual(manifest['summary']['plane_f_reference_checks'], 1)
            pairs = [json.loads(line) for line in (out / 'pairs.jsonl').read_text().splitlines()]
            self.assertTrue(all(r['font_plane'] != 'f' for r in pairs))
            self.assertEqual(len({r['codepoint'] for r in pairs}), 200)
            target = json.loads((out / 'targets-planef.jsonl').read_text())
            self.assertEqual(target['codepoint'], 'U+F0002')
            self.assertEqual(target['target_ids'], [])
            self.assertEqual(target['split'], 'prediction')
            vocab = json.loads((out / 'vocabulary.json').read_text())['tokens']
            expected_leaves = {x for r in pairs if r['split'] == 'train' for x in r['leaf_tokens']}
            self.assertEqual({x for x in vocab if not x.startswith('[') and not 0x2FF0 <= ord(x) <= 0x2FFF}, expected_leaves)
            for row in pairs + [target]:
                path = out / row['image']
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row['image_sha256'])
                with Image.open(path) as image:
                    self.assertEqual(image.size, (128, 128))
                    self.assertLess(image.getextrema()[0], 255)
            with self.assertRaisesRegex(ValueError, 'already exists'):
                build_font_pairs(fonts, index, pua, out)


if __name__ == '__main__':
    unittest.main()
