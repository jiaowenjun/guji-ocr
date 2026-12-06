"""Independent check of the written fonts, against the backups taken before the event and the frozen recipes.
Writes <event>/patch-verification.json: the tools' own results (patch-results.jsonl, dry-run.jsonl) and this check.

    python3 verify_fonts.py
Layers (spec §4.3): font structure — every glyph, metric and cmap entry that existed before is byte-identical, the new
code points are exactly the built ones and nothing else was added; glyph quality — every new glyph is byte-identical to
what its frozen recipe rebuilds from the pre-event font, with the recipe's metrics, and the tool's gate held."""
import hashlib
import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools.svgLib.path import parse_path
from fontTools.pens.recordingPen import RecordingPen
from xml.sax.saxutils import unescape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID, FONTS  # noqa: E402
import specs  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import build_compose  # noqa: E402

FONTS_REL = {'guji-plane0.ttf': 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf', 'guji-plane2.ttf': 'apps/guji-preview-grid/public/fonts/guji-plane2.ttf'}


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def glyph_sha(font, name):
    return hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()


def load(rec):
    return [json.loads(line) for line in (EVID / rec).read_text().splitlines() if line.strip()] if (EVID / rec).exists() else []


def main():
    audit = json.loads((EVID / 'audit.json').read_text())
    written = {r['code']: r for r in load('patch-results.jsonl') if r['returncode'] == 0 and r['result']}
    out = dict(event='2026-12-04-descriptive-chars-font', spec='docs/font-replenishment-spec.md §4.3',
               fonts={}, targets={}, all_passed=True)
    for basename, rel in FONTS_REL.items():
        before = audit['fonts_before'][basename]
        backup = REPO / 'var/unencoded/kangxi-unencoded/font-backups' / f"{basename}.{before['sha256']}.ttf"
        rec = dict(path=rel, sha256_before=before['sha256'], bytes_before=before['bytes'], backup=str(backup.relative_to(REPO)), backup_exists=backup.exists())
        if not backup.exists():
            rec['error'] = 'no backup of the pre-event font'
            out['fonts'][basename] = rec
            out['all_passed'] = False
            continue
        assert sha_file(backup) == before['sha256']
        old, new = TTFont(str(backup), recalcTimestamp=False), TTFont(str(REPO / rel), recalcTimestamp=False)
        oc, nc = old.getBestCmap(), new.getBestCmap()
        want = sorted(int(t['code'][2:], 16) for t in TARGETS if t['name'] in specs.SPECS and (basename == 'guji-plane0.ttf') == (t['cat'] == 'D'))
        added = sorted(set(nc) - set(oc))
        og, ng = old.getGlyphOrder(), new.getGlyphOrder()
        # the glyphs were appended in page order, which is the numeric order only for plane0 (its slots were allocated by page)
        appended = ng[len(og):] if ng[:len(og)] == og else []
        same = all(old['glyf'][n].compile(old['glyf']) == new['glyf'][n].compile(new['glyf']) for n in og)
        same_metrics = all(old[tag][n] == new[tag][n] for tag in ('hmtx', 'vmtx') if tag in old for n in og)
        checks = dict(sha256_after=sha_file(REPO / rel), bytes_after=(REPO / rel).stat().st_size,
                      cmap_before=len(oc), cmap_after=len(nc), glyph_order_before=len(og), glyph_order_after=len(ng),
                      added_code_points=[f'U+{c:X}' for c in added], added_are_exactly_the_targets=added == want,
                      glyph_order_is_old_plus_new_names=sorted(appended) == sorted(nc[c] for c in added),
                      appended_glyph_names_in_write_order=appended,
                      existing_glyphs_byte_identical=same, existing_metrics_identical=same_metrics,
                      existing_cmap_entries_kept=all(nc.get(k) == v for k, v in oc.items()),
                      tables_unchanged=sorted(old.keys()) == sorted(new.keys()), units_per_em=new['head'].unitsPerEm,
                      maxp_num_glyphs=new['maxp'].numGlyphs, num_glyphs_equals_order=new['maxp'].numGlyphs == len(ng))
        # replay: every frozen recipe rebuilt from the pre-event font must give the glyph that is in the font now,
        # with the recipe's metrics; the frozen recipe must be the package's; the tool's own gate must have held
        new_glyphs, ok = {}, True
        for cp in added:
            t = next(x for x in TARGETS if int(x['code'][2:], 16) == cp)
            recipe_name = f"{t['name'] if t['cat'] == 'D' else 'u' + t['name']}-songti-v1.json"
            recipe = json.loads((REPO / 'tools/fonts/sources' / recipe_name).read_text())
            g = build_compose(old, recipe)
            now = new['glyf'][nc[cp]]
            same_glyph = bytes(g.compile(old['glyf'])) == bytes(now.compile(new['glyf']))
            metrics_ok = all(list(new[tag][nc[cp]]) == recipe['metrics'][tag] for tag in recipe['metrics'])
            frozen_is_package = (REPO / 'tools/fonts/sources' / recipe_name).read_bytes() == (EVID / 'packages' / t['key'] / 'recipe.json').read_bytes()
            tool = written.get(t['code'], {}).get('result') or {}
            gate_ok = tool.get('font') == rel and tool.get('chamfer', 99) <= tool.get('chamfer_gate', 0)
            ok &= same_glyph and metrics_ok and frozen_is_package and gate_ok
            new_glyphs[t['code']] = dict(name=nc[cp], ids=t['ids'], contours=int(now.numberOfContours), points=int(len(now.coordinates)),
                                         box=[int(now.xMin), int(now.yMin), int(now.xMax), int(now.yMax)],
                                         hmtx=list(new['hmtx'][nc[cp]]), vmtx=list(new['vmtx'][nc[cp]]) if 'vmtx' in new else None,
                                         chamfer=tool.get('chamfer'), chamfer_gate=tool.get('chamfer_gate'), gate_held=gate_ok,
                                         replay_from_recipe_identical=same_glyph, metrics_as_recipe=metrics_ok, frozen_recipe_equals_package=frozen_is_package,
                                         glyph_sha256=glyph_sha(new, nc[cp]))
        checks['new_glyphs'] = new_glyphs
        checks['every_new_glyph_replays_from_its_recipe'] = ok
        last = [r for r in load('patch-results.jsonl') if (r.get('result') or {}).get('font') == rel and r['returncode'] == 0]
        checks['final_file_is_the_last_write'] = bool(last) and last[-1]['result']['sha256_after'] == checks['sha256_after']
        checks['writes_in_page_order'] = [r['code'] for r in last] == [t['code'] for t in TARGETS if t['name'] in specs.SPECS and (basename == 'guji-plane0.ttf') == (t['cat'] == 'D')]
        checks['passed'] = all(v for k, v in checks.items() if isinstance(v, bool))
        out['all_passed'] &= checks['passed']
        rec.update(checks)
        out['fonts'][basename] = rec
    out['tool_results'] = {mode: load(f'{mode}.jsonl') for mode in ('dry-run', 'patch-results')}
    out['all_passed'] &= all(r['returncode'] == 0 for r in out['tool_results']['dry-run']) and len(out['tool_results']['dry-run']) == 31 \
        and all(r['returncode'] == 0 for r in out['tool_results']['patch-results']) and len(out['tool_results']['patch-results']) == 31
    prev = EVID / 'patch-verification.json'
    if prev.exists():          # the commit hashes are entered by hand after the commit; a rerun must not drop them
        out['git_commits'] = json.loads(prev.read_text()).get('git_commits')
    prev.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    for b, r in out['fonts'].items():
        print(b, {k: v for k, v in r.items() if isinstance(v, bool)}, r.get('sha256_after', '')[:12], r.get('bytes_after'))
    print('dry-run records', len(out['tool_results']['dry-run']), 'write records', len(out['tool_results']['patch-results']), 'ALL PASSED' if out['all_passed'] else 'NOT PASSED')


if __name__ == '__main__':
    main()
