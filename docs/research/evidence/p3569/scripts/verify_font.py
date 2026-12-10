# -*- coding: utf-8 -*-
"""Independent check of the written font against the backup taken before the event (the patch tool's own, named by the
pre-event hash), the frozen recipe, the package that was reviewed, and the registry. Writes <event>/patch-verification.json.

    var/venvs/scan-grid/bin/python verify_font.py
Layers (spec §4.3):
font structure — the backup is the file the audit saw; every glyph, metric and cmap entry that existed before is
    byte-identical; exactly one code point was added, the event's (U+{T['cp']:X})); only the tables a glyph insertion can touch differ;
glyph — the glyph in the font is the reviewed outline point by point (coordinates, on-curve flags, contour ends,
    instructions; read directly, not through the patch tool's builder), its compiled bytes carry the frozen hash; a
    replay through the patch tool's builder from the backup and the frozen recipe gives the same bytes; the frozen recipe
    is the reviewed package; the donor glyphs the parts came from are still the ones the recipe hashed; the metrics are the
    recipe's; the dry run and the write produced the same bytes; the gate score recomputed here from the written file;
raster — the glyph rendered from the written font at 220 px against the package's 220 px picture (drawn from the outlines
    before any font held them);
records — registry entry (version, history, hashes), the baselines of the other entries sharing the font, the cache stamp.
A `git_commits` field already in the record (written by scripts/backfill.py after the commit) is kept across a rerun;
everything else of the record is rebuilt from the files."""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FONTS, REGISTRY, REPO, T  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import build_compose, chamfer, norm_ink  # noqa: E402  (the writer's gate, recomputed)

FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
CP = T['cp']
RASTER_IOU_MIN = 0.95          # ink overlap of the written font's 220 px rendering with the package's picture, shifts of at most 2 px allowed


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def records(name):
    p = EVID / name
    return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]


def glyph_facts(g):
    return dict(number_of_contours=int(g.numberOfContours), coordinates=[[int(x), int(y)] for x, y in g.coordinates],
                end_points=[int(v) for v in g.endPtsOfContours], flags=[int(f) for f in g.flags],
                instructions=list(g.program.getBytecode()))


def ink_image(face, ch):
    """the glyph drawn from a font at its size into a white canvas, cut to its ink with a 2 px margin (build_glyphs.image_of's rule)"""
    px = face.size
    im = Image.new('L', (int(px * 1.3), int(px * 1.3)), 255)
    ImageDraw.Draw(im).text((px * 0.15, px * 0.15 + px * 0.86), ch, font=face, fill=0, anchor='ls')
    a = np.asarray(im)
    ys, xs = np.where(a < 250)
    return im.crop((xs.min() - 2, ys.min() - 2, xs.max() + 3, ys.max() + 3))


def main():
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    before = audit['coverage_before']['guji-plane0.ttf']
    written = records('patch-results.jsonl')
    dry = records('dry-run.jsonl')
    assert len(written) == 1 and written[0]['returncode'] == 0 and written[0]['result'], 'one successful write'
    tool = written[0]['result']
    reg = json.loads(REGISTRY.read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == f'{CP:X}')      # the registry keys code points without the U+
    backup = REPO / entry['history'][-1]['results'][0]['backup']
    out = dict(event=EVID.name, spec='docs/font-replenishment-spec.md §4.3', font=FONT, backup=backup.relative_to(REPO).as_posix(), target=T['code'], ids=T['ids'], checks={})
    c = out['checks']

    # ------------------------------------------------------------------ font structure
    font_path = REPO / FONT
    c['backup_is_the_audited_file'] = sha_file(backup) == before['sha256'] == tool['sha256_before'] and backup.stat().st_size == before['bytes']
    old, new = TTFont(str(backup), recalcTimestamp=False), TTFont(str(font_path), recalcTimestamp=False)
    oc, nc = old.getBestCmap(), new.getBestCmap()
    og, ng = old.getGlyphOrder(), new.getGlyphOrder()
    added = sorted(set(nc) - set(oc))
    c['sha256_after'] = sha_file(font_path)
    c['sha256_after_is_the_written_one'] = c['sha256_after'] == tool['sha256_after'] == entry['sha256_after']['guji-plane0.ttf']
    c['bytes_before'], c['bytes_after'] = backup.stat().st_size, font_path.stat().st_size
    c['cmap_before'], c['cmap_after'] = len(oc), len(nc)
    c['glyph_order_before'], c['glyph_order_after'] = len(og), len(ng)
    c['added_code_points'] = [f'U+{v:X}' for v in added]
    c['added_are_exactly_the_target'] = added == [CP]
    appended = ng[len(og):]
    c['glyph_order_is_old_plus_the_new_name'] = ng[:len(og)] == og and appended == [nc[CP]]
    c['existing_glyphs_byte_identical'] = all(old['glyf'][n].compile(old['glyf']) == new['glyf'][n].compile(new['glyf']) for n in og)
    c['existing_metrics_identical'] = all(old['hmtx'][n] == new['hmtx'][n] and old['vmtx'][n] == new['vmtx'][n] for n in og)
    c['existing_cmap_entries_kept'] = all(nc.get(k) == v for k, v in oc.items())
    changed = sorted(tag for tag in old.reader.keys() if tag in new.reader and old.reader[tag] != new.reader[tag])   # real tables (keys() lists GlyphOrder as well)
    c['tables_before_and_after_the_same_set'] = sorted(old.reader.keys()) == sorted(new.reader.keys())
    c['tables_whose_bytes_changed'] = changed
    c['only_insertion_tables_changed'] = set(changed) <= {'glyf', 'loca', 'cmap', 'hmtx', 'vmtx', 'maxp', 'head'}
    # head changes with every save: checkSumAdjustment covers the whole file; nothing else in it may differ
    c['head_differs_in_checkSumAdjustment_only'] = [k for k in old['head'].__dict__ if getattr(old['head'], k) != getattr(new['head'], k)] == ['checkSumAdjustment']
    sub = lambda f: [(t.platformID, t.platEncID, t.format) for t in f['cmap'].tables]
    c['cmap_subtables_unchanged_in_kind'] = sub(old) == sub(new) and all(t.format != 14 for t in new['cmap'].tables)
    c['num_glyphs_equals_order'] = new['maxp'].numGlyphs == len(ng)
    c['units_per_em'] = new['head'].unitsPerEm
    c['font_wide_tables_unchanged'] = all(old.reader[tag] == new.reader[tag] for tag in ('hhea', 'OS/2', 'post', 'name', 'fpgm', 'prep', 'cvt ') if tag in old)

    # ------------------------------------------------------------------ the new glyph
    recipe_path = REPO / T['recipe']
    recipe = json.loads(recipe_path.read_text(encoding='utf-8'))
    g = new['glyf'][nc[CP]]
    frozen = dict(number_of_contours=recipe['approved_glyph']['number_of_contours'], coordinates=recipe['approved_glyph']['coordinates'],
                  end_points=recipe['approved_glyph']['end_points'], flags=recipe['approved_glyph']['flags'], instructions=recipe['approved_glyph']['instructions'])
    c['glyph_in_font_is_the_frozen_outline'] = glyph_facts(g) == frozen
    compiled = hashlib.sha256(g.compile(new['glyf'])).hexdigest()
    c['compiled_sha256'] = compiled
    c['compiled_bytes_carry_the_frozen_hash'] = compiled == recipe['approved_glyph']['compiled_sha256']
    replay = build_compose(old, recipe)                                   # the patch tool's builder, from the backup and the frozen recipe
    c['replay_from_backup_and_frozen_recipe_identical'] = bytes(replay.compile(old['glyf'])) == bytes(g.compile(new['glyf']))
    c['frozen_recipe_is_the_reviewed_package'] = recipe_path.read_bytes() == (EVID / 'package' / 'recipe.json').read_bytes()
    c['recipe_describes_the_target'] = recipe['descriptive_ids'] == T['ids'] and recipe['font'] == 'guji-plane0.ttf' and recipe['scheme'] == 'compose'
    donors = {}
    plane2 = TTFont(str(FONTS / 'guji-plane2.ttf'), recalcTimestamp=False, lazy=True)
    for cp, expected in recipe['donor_glyph_sha256'].items():
        name = oc.get(int(cp, 16))
        donors[f'plane0 U+{int(cp, 16):X}'] = dict(glyph=name, still_the_hashed_glyph=bool(name) and hashlib.sha256(old['glyf'][name].compile(old['glyf'])).hexdigest() == expected
                                                   and hashlib.sha256(new['glyf'][name].compile(new['glyf'])).hexdigest() == expected)
    for d in recipe['external_donors']:
        donors[d['font']] = dict(font_unchanged_since_the_audit=sha_file(REPO / d['font']) == audit['coverage_before'][Path(d['font']).name]['sha256'])
        for code, expected in d['glyph_sha256'].items():
            name = plane2.getBestCmap().get(int(code, 16))
            donors[d['font']][f'U+{int(code, 16):X}'] = dict(glyph=name, still_the_hashed_glyph=bool(name) and hashlib.sha256(plane2['glyf'][name].compile(plane2['glyf'])).hexdigest() == expected)
    c['donors'] = donors
    c['donors_unchanged'] = all(all(v is True or isinstance(v, str) or (isinstance(v, dict) and v.get('still_the_hashed_glyph')) for v in d.values()) for d in donors.values())
    c['metrics'] = dict(hmtx=list(new['hmtx'][nc[CP]]), vmtx=list(new['vmtx'][nc[CP]]))
    c['metrics_are_the_recipe_s'] = all(list(new[tag][nc[CP]]) == recipe['metrics'][tag] for tag in ('hmtx', 'vmtx'))
    c['dry_run_and_write_made_the_same_bytes'] = bool(dry) and all(r['returncode'] == 0 for r in dry) and all(r['result']['sha256_after'] == c['sha256_after'] for r in dry)
    c['box'] = [int(g.xMin), int(g.yMin), int(g.xMax), int(g.yMax)]

    # the writer's gate, recomputed here from the written file and the verify image
    verify = np.asarray(Image.open(REPO / T['scan_mask']).convert('L')) < 128
    face = ImageFont.truetype(str(font_path), 220)
    canvas = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(canvas).text((44, 44), chr(CP), font=face, fill=0)
    score = float(chamfer(norm_ink(np.asarray(canvas) < 128), norm_ink(verify)))
    c['gate'] = dict(chamfer_recomputed=round(score, 3), chamfer_by_the_tool=tool['chamfer'], chamfer_gate=tool['chamfer_gate'])
    c['gate_held'] = score <= tool['chamfer_gate'] and tool['chamfer'] <= tool['chamfer_gate'] == recipe['verification']['max_chamfer']
    c['gate_recomputation_agrees'] = round(score, 3) == tool['chamfer']

    # the glyph as the written font draws it against the reviewed package picture. The package was drawn from a scratch font
    # without the font's hinting programs (fpgm, prep, cvt), the written font renders with them: the two pictures come out a
    # pixel apart, so the comparison allows a shift of up to 2 px and reports where the best overlap lies.
    now = np.asarray(ink_image(face, chr(CP)))
    pic = np.asarray(Image.open(EVID / 'package' / 'glyph-220.png').convert('L'))
    h, w = max(now.shape[0], pic.shape[0]) + 8, max(now.shape[1], pic.shape[1]) + 8
    a = np.zeros((h, w), bool); b = np.zeros((h, w), bool)
    a[4:4 + now.shape[0], 4:4 + now.shape[1]] = now < 128
    b[4:4 + pic.shape[0], 4:4 + pic.shape[1]] = pic < 128
    best = max(((float((a & np.roll(np.roll(b, dy, 0), dx, 1)).sum() / (a | np.roll(np.roll(b, dy, 0), dx, 1)).sum()), (dx, dy)) for dy in range(-3, 4) for dx in range(-3, 4)))
    c['raster_220'] = dict(font_ink_box=[int(now.shape[1]), int(now.shape[0])], package_ink_box=[int(pic.shape[1]), int(pic.shape[0])],
                           iou_as_cut=round(float((a & b).sum() / (a | b).sum()), 4), best_iou=round(best[0], 4), best_shift=list(best[1]),
                           iou_min=RASTER_IOU_MIN, shift_max=2)
    c['raster_220_agrees_with_the_package'] = best[0] >= RASTER_IOU_MIN and max(abs(v) for v in best[1]) <= 2

    # ------------------------------------------------------------------ records
    hist = entry['history']
    c['registry'] = dict(version=entry['version'], history_events=len(hist), operation=hist[-1]['operation'] if hist else None,
                         history_result_is_the_tool_record=bool(hist) and hist[-1]['results'][0].get('chamfer') == tool['chamfer'] and hist[-1]['results'][0]['sha256_after'] == tool['sha256_after'],
                         source_is_the_frozen_recipe=entry['source'] == T['recipe'], verify_image=T['scan_mask'])
    c['registry_entry_at_version_1_with_one_insert'] = entry['version'] == 1 and len(hist) == 1 and hist[-1]['operation'] == 'insert' and c['registry']['history_result_is_the_tool_record']
    sharers = [g for g in reg['glyphs'] if FONT in g['fonts']]
    c['entries_sharing_the_font'] = len(sharers)
    c['their_baselines_point_at_the_new_file'] = all(g['sha256_after']['guji-plane0.ttf'] == c['sha256_after'] for g in sharers)
    css = (REPO / 'apps/guji-preview-grid/src/index.css').read_text(encoding='utf-8')
    c['cache_stamp_in_css_is_the_recorded_one'] = css.count(f'/fonts/guji-plane0.ttf?v={hist[-1]["cache_version"]}")') == 1
    out['all_passed'] = all(v for v in c.values() if isinstance(v, bool)) and c['donors_unchanged']
    out['tool_results'] = dict(dry_run=dry, patch_results=written)
    out['backup_sha256'] = before['sha256']
    path = EVID / 'patch-verification.json'
    if path.exists():
        entered = json.loads(path.read_text(encoding='utf-8')).get('git_commits')      # entered by scripts/backfill.py after the commit: a rerun keeps it
        if entered:
            assert set(entered) == {'font_and_evidence'} and isinstance(entered['font_and_evidence'], str) and len(entered['font_and_evidence']) == 40, entered
            out['git_commits'] = entered
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for k, v in c.items():
        print(f'{k}: {v if not isinstance(v, (list, dict)) or len(json.dumps(v)) < 150 else json.dumps(v, ensure_ascii=False)[:150] + "…"}')
    print('ALL PASSED' if out['all_passed'] else 'NOT PASSED')


if __name__ == '__main__':
    main()
