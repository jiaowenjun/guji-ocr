"""Independent check of the written font against the backup taken before the event, the donor fonts and the frozen recipes.
Writes <event>/patch-verification.json (the writer's own results and this check).

    python3 verify_fonts.py
Layers (spec §4.3): font structure — every glyph, metric and cmap entry that existed before is byte-identical, the new
code points are exactly the three targets and nothing else was added; glyph quality — every new glyph is byte-identical
to its donor's glyph (outline, point order, flags, instructions), which is stronger than replaying the recipe; the
replay, the recipe's metrics and the writer's gate are checked as well."""
import hashlib
import json
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, DONOR, EVID, FONTS, REPO, TARGET_FONT  # noqa: E402

sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import build_compose  # noqa: E402

REL = f'apps/guji-preview-grid/public/fonts/{TARGET_FONT}'


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def glyph_sha(font, name):
    return hashlib.sha256(font['glyf'][name].compile(font['glyf'])).hexdigest()


def load(rec):
    p = EVID / rec
    return [json.loads(line) for line in p.read_text().splitlines() if line.strip()] if p.exists() else []


def main():
    audit = json.loads((EVID / 'audit.json').read_text())
    before = audit['fonts_before'][TARGET_FONT]
    backup = REPO / 'var/unencoded/kangxi-unencoded/font-backups' / f"{TARGET_FONT}.{before['sha256']}.ttf"
    assert backup.exists() and sha_file(backup) == before['sha256'], backup
    written = {r['code']: r for r in load('patch-results.jsonl') if r['returncode'] == 0 and r['result']}
    out = dict(event=EVID.name, spec='docs/font-replenishment-spec.md §4.3', font=REL, backup=str(backup.relative_to(REPO)), targets={}, all_passed=True)
    old, new = TTFont(str(backup), recalcTimestamp=False), TTFont(str(REPO / REL), recalcTimestamp=False)
    oc, nc = old.getBestCmap(), new.getBestCmap()
    og, ng = old.getGlyphOrder(), new.getGlyphOrder()
    added = sorted(set(nc) - set(oc))
    want = sorted(int(t['code'][2:], 16) for t in COPIES)
    appended = ng[len(og):] if ng[:len(og)] == og else []
    same = all(old['glyf'][n].compile(old['glyf']) == new['glyf'][n].compile(new['glyf']) for n in og)
    checks = dict(sha256_after=sha_file(REPO / REL), bytes_after=(REPO / REL).stat().st_size,
                  cmap_before=len(oc), cmap_after=len(nc), glyph_order_before=len(og), glyph_order_after=len(ng),
                  added_code_points=[f'U+{c:X}' for c in added], added_are_exactly_the_targets=added == want,
                  glyph_order_is_old_plus_new_names=sorted(appended) == sorted(nc[c] for c in added), appended_glyph_names_in_write_order=appended,
                  existing_glyphs_byte_identical=same, existing_metrics_identical=all(old['hmtx'][n] == new['hmtx'][n] for n in og),
                  existing_cmap_entries_kept=all(nc.get(k) == v for k, v in oc.items()), tables_unchanged=sorted(old.keys()) == sorted(new.keys()),
                  units_per_em=new['head'].unitsPerEm, num_glyphs_equals_order=new['maxp'].numGlyphs == len(ng))
    # donor fonts must be the files the audit saw (planef) / the pre-event file (the donor inside the target font itself)
    donors = {}
    for name in sorted({d['font'] for d in DONOR.values()}):
        donors[name] = TTFont(str(backup if name == TARGET_FONT else FONTS / name), recalcTimestamp=False)
        if name != TARGET_FONT:
            assert sha_file(FONTS / name) == audit['fonts_before'][name]['sha256'], (name, 'the donor font changed since the audit')
    ok = True
    glyphs = {}
    for t in COPIES:
        cp, d = int(t['code'][2:], 16), DONOR[t['code']]
        recipe = json.loads((REPO / t['recipe']).read_text())
        g = build_compose(old, recipe)
        now = new['glyf'][nc[cp]]
        donor_name = donors[d['font']].getBestCmap()[d['cp']]
        same_as_donor = bytes(now.compile(new['glyf'])) == bytes(donors[d['font']]['glyf'][donor_name].compile(donors[d['font']]['glyf']))
        replay = bytes(g.compile(old['glyf'])) == bytes(now.compile(new['glyf']))
        metrics_ok = list(new['hmtx'][nc[cp]]) == recipe['metrics']['hmtx'] == list(donors[d['font']]['hmtx'][donor_name])
        frozen_is_package = (REPO / t['recipe']).read_bytes() == (EVID / 'packages' / t['key'] / 'recipe.json').read_bytes()
        tool = written.get(t['code'], {}).get('result') or {}
        gate_ok = tool.get('chamfer', 99) <= tool.get('chamfer_gate', 0) and tool.get('font') == REL
        ok &= same_as_donor and replay and metrics_ok and frozen_is_package and gate_ok
        glyphs[t['code']] = dict(name=nc[cp], ids=t['ids'], donor=f"{d['font']} U+{d['cp']:X}", donor_glyph_name=donor_name,
                                 contours=int(now.numberOfContours), points=int(len(now.coordinates)),
                                 instruction_bytes=len(now.program.getBytecode()), box=[int(now.xMin), int(now.yMin), int(now.xMax), int(now.yMax)],
                                 hmtx=list(new['hmtx'][nc[cp]]), glyph_sha256=glyph_sha(new, nc[cp]), donor_glyph_sha256=glyph_sha(donors[d['font']], donor_name),
                                 byte_identical_to_donor_glyph=same_as_donor, replay_from_recipe_identical=replay, metrics_as_recipe_and_donor=metrics_ok,
                                 frozen_recipe_equals_package=frozen_is_package, chamfer=tool.get('chamfer'), chamfer_gate=tool.get('chamfer_gate'), gate_held=gate_ok)
    checks['new_glyphs'] = glyphs
    checks['every_new_glyph_is_its_donor_glyph'] = ok
    recs = [r for r in load('patch-results.jsonl') if r['returncode'] == 0]
    checks['final_file_is_the_last_write'] = bool(recs) and recs[-1]['result']['sha256_after'] == checks['sha256_after']
    checks['writes_in_page_order'] = [r['code'] for r in recs] == [t['code'] for t in COPIES]
    checks['passed'] = all(v for k, v in checks.items() if isinstance(v, bool))
    out['all_passed'] = checks['passed'] and len(recs) == len(COPIES)
    out.update(checks)
    out['tool_results'] = {mode: load(f'{mode}.jsonl') for mode in ('dry-run', 'patch-results')}
    out['all_passed'] &= len(out['tool_results']['dry-run']) == len(COPIES) and all(r['returncode'] == 0 for r in out['tool_results']['dry-run'])
    out['sha256_before'], out['bytes_before'] = before['sha256'], before['bytes']
    prev = EVID / 'patch-verification.json'
    if prev.exists():          # the commit hash is entered by backfill.py after the commit; a rerun must not drop it
        entered = json.loads(prev.read_text()).get('git_commits')
        if entered:
            out['git_commits'] = entered
    prev.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    print({k: v for k, v in checks.items() if isinstance(v, bool)}, checks['sha256_after'][:12], checks['bytes_after'])
    for code, g in glyphs.items():
        print(code, g['donor'], g['contours'], 'contours', g['points'], 'points', g['instruction_bytes'], 'instr | == donor', g['byte_identical_to_donor_glyph'], '| replay', g['replay_from_recipe_identical'], '| hmtx', g['hmtx'], '| gate', g['chamfer'], g['chamfer_gate'])
    print('ALL PASSED' if out['all_passed'] else 'NOT PASSED')


if __name__ == '__main__':
    main()
