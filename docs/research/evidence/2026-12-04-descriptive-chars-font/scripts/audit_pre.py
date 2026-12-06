"""audit.json — identity, encoding, font coverage and search scope before anything is written (spec §2.4 / §3 checklist
items 1–3 and 8). Read-only on the production fonts.

    var/venvs/scan-grid/bin/python audit_pre.py
Per target: where it is (page, cell, .gj line, headword, the site's record), the structure read from the print, the target
code point (the user's slot decision of 2026-12-04), what the IDS index holds (exact structures, same-leaf characters),
coverage of the four project fonts before the event, the donors with the hash of each donor glyph, and the first rough
composition (contours, points, bounds). Per font: SHA-256, bytes, cmap and glyphOrder sizes, unmapped glyphs, cmap
subtables and GSUB features. The unmapped glyphs of plane0 (not reached by the sweep, which goes by code point) are
rendered from a scratch copy and scored against every target's rough composition and print mask, and put on one contact
sheet (figures/<event>/unmapped-plane0.png); the reading of that sheet is the assistant's and is stored with it.
"""
import hashlib
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, FONTS, SCRATCH, SIM, SURVEY, REPO, PUA, STD

sys.path.insert(0, str(SURVEY / 'scripts'))
import idslib as L
sys.path.insert(0, str(REPO / 'tools/fonts'))
from guji_pua_patch import norm_ink, chamfer  # the patcher's own ruler

FONTS_ALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf', 'guji-large.ttf')


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def leaves(tree):
    return [tree] if isinstance(tree, str) else [x for c in tree[1:] for x in leaves(c)]


def expanded(tree, seen):
    """the IDS tree with every component replaced by its own IDS (same expansion as the survey's searches)"""
    if isinstance(tree, str):
        cp = ord(tree)
        ts = L.IDS.get(cp)
        if cp in seen or not ts:
            return tree
        return expanded(ts[0], seen | {cp})
    return (tree[0],) + tuple(expanded(c, seen) for c in tree[1:])


def index_answer(ids):
    tree = L.parse_ids(ids)
    want = sorted(L.norm_leaf(x) for x in leaves(expanded(tree, frozenset())))
    exact = [cp for cp, ts in L.IDS.items() if any(t == tree for t in ts)]
    same = [cp for cp, ts in L.IDS.items() if cp not in exact and sorted(L.norm_leaf(x) for x in leaves(expanded(ts[0], frozenset([cp])))) == want]
    return dict(ids=ids, exact=[L.ustr(c) for c in exact], same_leaves=[dict(cp=L.ustr(c), ids=L.show(L.IDS[c][0])) for c in same][:12])


def font_facts(name):
    path = FONTS / name
    with TTFont(str(path), lazy=False, recalcTimestamp=False) as f:
        cmap = f.getBestCmap()
        order = f.getGlyphOrder()
        used = set(cmap.values())
        unmapped = [g for g in order if g not in used and g != '.notdef']
        sub = [dict(platform=st.platformID, encoding=st.platEncID, format=st.format, entries=len(st.cmap) if hasattr(st, 'cmap') and st.format != 14 else None) for st in f['cmap'].tables]
        gsub = []
        if 'GSUB' in f:
            for sr in f['GSUB'].table.ScriptList.ScriptRecord:
                for fr in f['GSUB'].table.FeatureList.FeatureRecord:
                    gsub.append(f"{sr.ScriptTag}/{fr.FeatureTag}")
        facts = dict(path=str(path.relative_to(REPO)), sha256=sha256(path), bytes=path.stat().st_size, cmap=len(cmap), glyph_order=len(order),
                     units_per_em=f['head'].unitsPerEm, has_vmtx='vmtx' in f, unmapped_glyphs=len(unmapped), unmapped_names=unmapped if len(unmapped) <= 200 else unmapped[:20] + ['…'],
                     cmap_subtables=sub, gsub_features=sorted(set(gsub)), glyphs_sha256={})
        for t in TARGETS:
            cp = int(t['code'][2:], 16)
            # the font this event writes for the target must not carry the code point yet; the large font may (it is not written)
            own = 'guji-plane0.ttf' if t['cat'] == 'D' else 'guji-plane2.ttf'
            if name == own:
                assert cp not in cmap, (name, t['code'])
        for t in TARGETS:
            for part in t['parts']:
                ch = part[0]
                if L.plane(ord(ch)).replace('guji-', '').replace('.ttf', '') == name.replace('guji-', '').replace('.ttf', '') or True:
                    src_font = 'guji-' + part[1] + '.ttf'
                    if src_font == name and ord(ch) in cmap and part[0] not in facts['glyphs_sha256']:
                        g = cmap[ord(ch)]
                        facts['glyphs_sha256'][f'{part[0]} U+{ord(ch):04X}'] = hashlib.sha256(f['glyf'][g].compile(f['glyf'])).hexdigest()
        return facts, unmapped


def main():
    comp = {t['key']: t for t in json.loads((SIM / 'compose.json').read_text()) if 'error' not in t}
    crops = json.loads((EVID / 'crops.json').read_text())['targets']
    tokens = {(r['page'], r['occurrence']): r for r in json.loads((SURVEY / 'tokens.json').read_text())}
    fonts, unmapped_all = {}, {}
    for name in FONTS_ALL:
        facts, unmapped = font_facts(name)
        fonts[name] = facts
        unmapped_all[name] = unmapped
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text())
    targets = {}
    for t in TARGETS:
        r = tokens[(t['page'], t['occurrence'])]
        c = comp[t['key']]
        entry = dict(key=t['key'], page=t['page'], occurrence=t['occurrence'], category=t['cat'], token=t['token'], ids=t['ids'], codepoint=t['code'],
                     slot_decision='用戶 2026-12-04：D 類按 U+E720–E739 的頁序分配；排列異構字不逕用' if t['cat'] == 'D' else '標準碼位',
                     gj=dict(line=r['line'], column=r['column'], line_text=r['line_text']), position=r['position'], cell_box=r['pixel_box'],
                     page_image=r['image'], headword=r['headword'], head_page=r['head_page'],
                     site=dict(unicode=r['site_unicode'], kangxi_page=r['site_kangxi_page'], pua_other=r['site_pua_other'], match=r['site_match'], para=r['site_para']),
                     note=r['note'], coverage_before=r.get('coverage', '私有區字位，補前無字形'), index=index_answer(t['ids']),
                     rough=dict(package=f"packages/{t['key']}", contours=c.get('contours'), points=c.get('points'), bounds=c.get('bounds'),
                                parts=[dict(char=p[0], font=p[1], role=p[2], how=p[3], transform=[round(v, 4) for v in p[4]] if isinstance(p[4], list) else p[4]) for p in c['parts']],
                                warnings=c.get('warnings')),
                     crop=dict(cell_box=crops[t['code']]['cell_box'], ink_crop=crops[t['code']]['ink_crop'], scan_mask=crops[t['code']]['scan_mask']['path']))
        if t['cat'] == 'C':
            entry['unihan'] = {k: r.get(k) for k in ('kRSUnicode', 'kKangXi', 'kIRG_GSource', 'kTotalStrokes', 'plane', 'block')}
        if t['cat'] == 'D' and r.get('alt_codepoint'):
            entry['arrangement_variant_of'] = dict(cp=r['alt_codepoint'], ids=r['alt_ids'], ruling='用戶已定不混同、另補一字')
        targets[t['code']] = entry
    # the unmapped glyphs of plane0, rendered from a scratch copy, against every target's rough composition and print mask
    unm = unmapped_all['guji-plane0.ttf']
    check = {}
    if unm:
        with TTFont(str(FONTS / 'guji-plane0.ttf'), lazy=False, recalcTimestamp=False) as f:
            for i, g in enumerate(unm):
                # the scratch copy addresses the unmapped glyphs at unused BMP private-use codes (format 4 cannot take plane-15 codes)
                assert 0xE100 + i not in f.getBestCmap(), (i, 'E100+i already mapped')
                for st in f['cmap'].tables:
                    if st.isUnicode() and st.format in (4, 12):
                        st.cmap[0xE100 + i] = g
            scratch = SCRATCH / 'plane0-unmapped-scratch.ttf'
            f.save(str(scratch))
        face = ImageFont.truetype(str(scratch), 440)
        masks = {t['code']: norm_ink(np.asarray(Image.open(REPO / crops[t['code']]['scan_mask']['path']).convert('L')) < 128) for t in TARGETS}
        roughs = {t['code']: norm_ink(np.asarray(Image.open(SIM / 'packages' / t['key'] / 'rough.png').convert('L')) < 128) for t in TARGETS}
        for code, q in list(masks.items()):
            best_m, best_r = [], []
            for i, g in enumerate(unm):
                image = Image.new('L', (900, 900), 255)
                ImageDraw.Draw(image).text((40, 40), chr(0xE100 + i), font=face, fill=0)
                ink = np.asarray(image) < 128
                if not ink.any():
                    continue
                n = norm_ink(ink)
                best_m.append((round(float(chamfer(n, q)), 3), g))
                best_r.append((round(float(chamfer(n, roughs[code])), 3), g))
            check[code] = dict(nearest_to_print=sorted(best_m)[:3], nearest_to_rough=sorted(best_r)[:3])
        # every unmapped glyph on one contact sheet (read off it: none is an ideograph)
        sheet_path = REPO / 'docs/research/figures' / EVID.name / 'unmapped-plane0.png'
        tile, cols = 130, 10
        small = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 12)
        rows = (len(unm) + cols - 1) // cols
        sheet = Image.new('L', (cols * tile, rows * (tile + 18)), 255)
        draw = ImageDraw.Draw(sheet)
        for i, g in enumerate(unm):
            image = Image.new('L', (tile, tile), 255)
            ImageDraw.Draw(image).text((5, 0), chr(0xE100 + i), font=ImageFont.truetype(str(scratch), 120), fill=0)
            x, y = (i % cols) * tile, (i // cols) * (tile + 18)
            sheet.paste(image, (x, y + 18))
            draw.text((x + 4, y + 2), str(i), font=small, fill=0)
        sheet.save(str(sheet_path))
        reading = dict(sheet=str(sheet_path.relative_to(REPO)), tiles='index = position in unmapped_names; 130 px',
                       parts='拉丁字母帶附加符號（Ġ Ĥ ĥ Ŝ ŝ Ĵ Ŷ…）、中央元音與國際音標字母、箭頭與幾何形、角號與點框、平假名與片假名、標點；沒有一個是漢字',
                       min_distance=dict(to_print=min(v['nearest_to_print'][0][0] for v in check.values()), to_rough=min(v['nearest_to_rough'][0][0] for v in check.values())),
                       conclusion='沒有同形字（部件讀法是助手從接觸表讀的）')
    audit = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
                 head=subprocess.run(['git', 'rev-parse', 'HEAD'], capture_output=True, text=True, cwd=str(REPO)).stdout.strip(),
                 fonts_before=fonts, registry_before=dict(glyphs=len(reg['glyphs']), cps=[g['cp'] for g in reg['glyphs']]),
                 search_scope=dict(checkpoint_A='guji-planef.ttf only; queries = 34 print crops + every character the descriptions name; top 5',
                                   checkpoint_B='guji-plane0, plane2, planef; query = each first rough composition; top 20',
                                   unmapped_glyphs='plane0: rendered from a scratch copy and scored against every target (below); plane2／planef have none; large has only .null and nonmarkingreturn'),
                 unmapped_plane0=dict(count=len(unm), scored=len(check), nearest=check, **(reading if unm else {})), targets=targets)
    (EVID / 'audit.json').write_text(json.dumps(audit, ensure_ascii=False, indent=1) + '\n')
    print('audit.json:', len(targets), 'targets;', {n: (fonts[n]['sha256'][:12], fonts[n]['cmap'], fonts[n]['glyph_order'], fonts[n]['unmapped_glyphs']) for n in FONTS_ALL})
    for code, v in check.items():
        print(code, 'unmapped nearest to rough', v['nearest_to_rough'][:2], 'to print', v['nearest_to_print'][:1])


if __name__ == '__main__':
    main()
