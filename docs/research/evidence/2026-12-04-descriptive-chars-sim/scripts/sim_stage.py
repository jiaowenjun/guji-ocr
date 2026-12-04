"""Simulated replenishment, step 2: stage every candidate into DISPOSABLE full copies of the production fonts.
plane0 copy gets the D-class PUA glyphs (one insertion at a time, each verified with the production verify_addition),
plane2 copy gets the C-class standard codepoints (mirrors guji_std_patch.patch_font: no vmtx, advance 1024, format-12 cmap).
Production fonts are only read; their hashes are checked before and after. Nothing is written to the registry or the patch log."""
import sys, json, os, hashlib, shutil, tempfile
from pathlib import Path
REPO = Path('/Users/jwj/workspace/guji-ocr')
sys.path.insert(0, str(REPO/'tools/fonts'))
from fontTools.ttLib import TTFont
from guji_pua_patch import build_compose, verify_addition, sha256
import guji_std_patch

RUN = Path(sys.argv[1]); FONTS_OUT = Path(sys.argv[2]); PHASES = sys.argv[3].split(',') if len(sys.argv) > 3 else ['plane0', 'plane2']; FONTS_OUT.mkdir(parents=True, exist_ok=True)
PROD = REPO/'apps/guji-preview-grid/public/fonts'
targets = [t for t in json.load(open(RUN/'compose.json')) if 'error' not in t]
prod_before = {n: sha256(PROD/n) for n in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')}

def retarget(recipe, target_font):
    """Move a composer recipe (always written for plane0) to another target font, keeping every donor hash."""
    donors = {recipe['font']: dict(recipe['donor_glyph_sha256'])}
    for d in recipe.get('external_donors', []):
        donors.setdefault(Path(d['font']).name, {}).update(d['glyph_sha256'])
    out = json.loads(json.dumps(recipe))
    out['font'] = target_font
    out['donor_glyph_sha256'] = donors.get(target_font, {})
    out['external_donors'] = [{'font': f'apps/guji-preview-grid/public/fonts/{n}', 'glyph_sha256': h} for n, h in donors.items() if n != target_font]
    out['metrics'] = {'hmtx': recipe['metrics']['hmtx']} if target_font == 'guji-plane2.ttf' else recipe['metrics']
    return out

def phase(name, font_name, items, insert):
    """insert(font, cp, recipe, step_path) writes the next disposable copy; each step is verified with the production verifier"""
    prev = PROD/font_name; entries = []
    with tempfile.TemporaryDirectory(prefix='sim-stage-') as tmp:
        for i, t in enumerate(items):
            cp = int(t['code'][2:], 16)
            recipe, recipe_path = insert['recipe'](t)
            font = TTFont(prev, recalcTimestamp=False)
            if cp in font.getBestCmap(): raise SystemExit(f'U+{cp:04X} already mapped')
            glyph = build_compose(font, insert['prepare'](recipe))
            insert['write'](prev, font, cp, glyph, recipe, Path(tmp)/f'{name}-{i:02d}.ttf', i)
            step = Path(tmp)/f'{name}-{i:02d}.ttf'
            before = TTFont(prev, recalcTimestamp=False); after = TTFont(step, recalcTimestamp=False)
            verify_addition(before, after, cp)
            gname = after.getBestCmap()[cp]          # plane2's post table carries no names: the reloaded name is cmap-derived
            if hashlib.sha256(after['glyf'][gname].compile(after['glyf'])).hexdigest() != recipe['approved_glyph']['compiled_sha256']: raise SystemExit('outline differs from recipe')
            for tag, value in recipe['metrics'].items():
                if list(after[tag][gname]) != value: raise SystemExit('metrics differ from recipe')
            entries.append({'cp': f'U+{cp:04X}', 'ids': t['ids'], 'key': t['key'], 'package': f"pkgs/{t['key']}", 'recipe': recipe_path,
                            'recipe_sha256': sha256(RUN/recipe_path), 'glyph_sha256': recipe['approved_glyph']['compiled_sha256'],
                            'contours': glyph.numberOfContours, 'verify_addition': 'passed'})
            prev = step
        shutil.copy2(prev, FONTS_OUT/font_name)
    b = TTFont(PROD/font_name, recalcTimestamp=False); a = TTFont(FONTS_OUT/font_name, recalcTimestamp=False)
    info = {'production': f'apps/guji-preview-grid/public/fonts/{font_name}', 'scratch': str(FONTS_OUT/font_name),
            'sha256_before': sha256(PROD/font_name), 'sha256_after': sha256(FONTS_OUT/font_name),
            'bytes_before': (PROD/font_name).stat().st_size, 'bytes_after': (FONTS_OUT/font_name).stat().st_size,
            'cmap_before': len(b.getBestCmap()), 'cmap_after': len(a.getBestCmap()),
            'glyph_order': f"{len(b.getGlyphOrder())} -> {len(a.getGlyphOrder())}"}
    json.dump({'font': info, 'entries': entries}, open(RUN/f'stage-audit-{name}.json', 'w'), ensure_ascii=False, indent=1)
    return info

def pua_write(prev, font, cp, glyph, recipe, step, i):
    for tag in ('hmtx', 'vmtx'):            # decompile metrics while maxp still reflects the original glyph count
        if tag in font: _ = font[tag].metrics
    name = f'uni{cp:04X}'
    if name in font.getGlyphOrder(): raise SystemExit('glyph name taken')
    font['glyf'].glyphs[name] = glyph; font.setGlyphOrder(font.getGlyphOrder()+[name]); font['maxp'].numGlyphs = len(font.getGlyphOrder())
    for tag, value in recipe['metrics'].items(): font[tag][name] = tuple(value)
    for st in font['cmap'].tables:
        if st.isUnicode() and st.format in (4, 12): st.cmap[cp] = name
    font.save(step)

def std_recipe(t):
    src = RUN/'pkgs'/t['key']/'recipe.json'; dst = RUN/'pkgs'/t['key']/'recipe-plane2.json'
    dst.write_text(json.dumps(retarget(json.load(open(src)), 'guji-plane2.ttf'), ensure_ascii=False, indent=2)+'\n')
    return json.load(open(dst)), f"pkgs/{t['key']}/recipe-plane2.json"
def plain_recipe(t):
    p = f"pkgs/{t['key']}/recipe.json"; return json.load(open(RUN/p)), p

audit = {'operation': 'simulation-only', 'production_written': False, 'production_sha256_before': prod_before}
if 'plane0' in PHASES:      # a phase name that is neither ('none') only merges the per-phase audits
    phase('plane0', 'guji-plane0.ttf', [t for t in targets if t['cat'] == 'D'], dict(recipe=plain_recipe, prepare=lambda r: {**r, 'review_status': 'staging-only'}, write=pua_write))
if 'plane2' in PHASES:
    phase('plane2', 'guji-plane2.ttf', [t for t in targets if t['cat'] == 'C'], dict(recipe=std_recipe, prepare=lambda r: r, write=lambda prev, font, cp, glyph, recipe, step, i: guji_std_patch.patch_font(prev, cp, glyph, step)))
for sec in ('plane0', 'plane2'):
    if (RUN/f'stage-audit-{sec}.json').exists():
        a = json.load(open(RUN/f'stage-audit-{sec}.json')); audit[sec] = a['entries']; audit[sec+'_font'] = a['font']
audit['production_sha256_after'] = {n: sha256(PROD/n) for n in prod_before}
for sec, name in (('plane0', 'guji-plane0.ttf'), ('plane2', 'guji-plane2.ttf')):
    # a copy staged from a production font that has since changed would be stale
    if audit.get(sec+'_font'): audit[sec+'_font']['production_unchanged_since_phase'] = audit[sec+'_font']['sha256_before'] == audit['production_sha256_after'][name]
json.dump(audit, open(RUN/'stage-audit.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps({k: audit.get(k+'_font') for k in ('plane0', 'plane2') if audit.get(k+'_font')}, ensure_ascii=False, indent=1))
if not all(audit[s+'_font']['production_unchanged_since_phase'] for s in ('plane0', 'plane2') if audit.get(s+'_font')): print('WARNING: a production font changed after its phase was staged')
