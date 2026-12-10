"""Build both small-font files in isolation and verify every untouched glyph."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
from fontTools.ttLib import TTFont
from PIL import Image, ImageFont, ImageDraw

ROOT = Path.cwd()
EVENT = Path('docs/research/evidence/2026-12-10-pages-4694-5524')
FONTS = Path('apps/guji-preview-grid/public/fonts')
REG = Path('apps/guji-preview-grid/src/pua-registry.json')
CSS = Path('apps/guji-preview-grid/src/index.css')
SOURCES = Path('tools/fonts/sources')
NAMES = ('guji-plane0.ttf', 'guji-plane2.ttf')
sys.path.insert(0, str(ROOT/'tools/fonts'))
from guji_pua_patch import build_compose, chamfer, norm_ink

def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n')

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def stats(path):
    with TTFont(path, lazy=True) as font:
        return dict(sha256=sha(path), bytes=path.stat().st_size, cmap=len(font.getBestCmap()),
                    glyph_order=len(font.getGlyphOrder()))

def stem(codepoint):
    return ('u' if codepoint > 0xFFFF else '') + f'{codepoint:x}'

def recipe_path(codepoint):
    return SOURCES/f'{stem(codepoint)}-songti-v1.json'

def build(before, output, recipes):
    with TTFont(before, lazy=True, recalcTimestamp=False) as font:
        order = font.getGlyphOrder()
        cmap = font.getBestCmap()
        glyf = font['glyf']
        maps = [table for table in font['cmap'].tables if table.isUnicode() and
                (table.format == 12 or (table.format == 4 and before.name == NAMES[0]))]
        assert maps
        original_codepoints = set(cmap)
        for cp, recipe in recipes.items():
            assert cp not in original_codepoints
            name = f'{"uni" if cp <= 0xFFFF else "u"}{cp:04X}'
            assert name not in glyf.glyphs
            glyph = build_compose(font, recipe)
            glyf[name] = glyph
            assert order[-1] == name
            for metric, values in recipe['metrics'].items():
                font[metric][name] = tuple(values)
            for table in maps:
                table.cmap[cp] = name
        font['maxp'].numGlyphs = len(order)
        font.save(output)

def verify(before, after, recipes):
    checks = {}
    with TTFont(before, lazy=True, recalcTimestamp=False) as a, TTFont(after, lazy=True, recalcTimestamp=False) as b:
        ao, bo = a.getGlyphOrder(), b.getGlyphOrder()
        new_names = [f'{"uni" if cp <= 0xFFFF else "u"}{cp:04X}' for cp in recipes]
        assert bo == ao+new_names
        assert b.getBestCmap() == a.getBestCmap() | dict(zip(recipes,new_names))
        for old, new in zip(a['cmap'].tables, b['cmap'].tables):
            assert (old.platformID,old.platEncID,old.format)==(new.platformID,new.platEncID,new.format)
            changes={cp:name for cp,name in zip(recipes,new_names) if cp in new.cmap}
            assert new.cmap == old.cmap | changes
        ad, bd = a.getTableData('glyf'), b.getTableData('glyf')
        al, bl = a['loca'].locations, b['loca'].locations
        assert len(al) == len(ao)+1 and len(bl) == len(bo)+1
        for i,name in enumerate(ao):
            left = ad[al[i]:al[i+1]]
            right = bd[bl[i]:bl[i+1]]
            # TTFont may change alignment padding. Compare compiled outlines if the packed bytes differ.
            if left.rstrip(b'\0') != right.rstrip(b'\0'):
                assert a['glyf'][name].compile(a['glyf']) == b['glyf'][name].compile(b['glyf']), name
            assert a['hmtx'][name] == b['hmtx'][name], name
            if 'vmtx' in a:
                assert a['vmtx'][name] == b['vmtx'][name], name
        for tag in ('fpgm', 'prep', 'cvt ', 'GSUB', 'GPOS'):
            assert (tag in a) == (tag in b) and (tag not in a or a.getTableData(tag)==b.getTableData(tag)), tag
        face=ImageFont.truetype(str(after), 220)
        for cp, name in zip(recipes,new_names):
            recipe = recipes[cp]
            g=b['glyf'][name]
            identity=hashlib.sha256(g.compile(b['glyf'])).hexdigest()
            assert identity == recipe['approved_glyph']['compiled_sha256'], name
            assert all(list(b[tag][name]) == value for tag,value in recipe['metrics'].items())
            mask=np.asarray(Image.open(recipe['scan_source'].replace('scan-original','scan-mask')).convert('L'))<128
            im=Image.new('L',(440,440),255)
            ImageDraw.Draw(im).text((44,44),chr(cp),font=face,fill=0)
            level=chamfer(norm_ink(np.asarray(im)<128),norm_ink(mask))
            gate=recipe['verification']['max_chamfer']
            assert level<=gate,(name,level,gate)
            checks[f'U+{cp:X}']=dict(glyph=name,bbox=[g.xMin,g.yMin,g.xMax,g.yMax],
              metrics=recipe['metrics'],compiled_sha256=identity,source=str(recipe_path(cp)),
              chamfer=round(float(level),3),gate=gate)
        return checks

def assemble(output):
    report = 'docs/research/2026-12-10-第4694至5524頁生僻字補錄報告.md'
    output.mkdir(parents=True,exist_ok=False)
    now=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')
    ann=json.loads((EVENT/'annotation.json').read_text())
    new={int(edit['codepoint'][2:],16):edit for page in ann['pages'] for edit in page['edits']
         if edit['status']=='new-glyph' and edit['id']==edit['primary']}
    before={n:stats(FONTS/n) for n in NAMES}
    assets=[REG,CSS,*(FONTS/n for n in NAMES)]
    baseline={str(path):sha(path) for path in assets}
    css=CSS.read_text()
    registry=json.loads(REG.read_text())
    fonts={}
    for name in NAMES:
        path=FONTS/name
        codes=[cp for cp in new if (cp<=0xFFFF)==(name==NAMES[0])]
        recipes={cp:json.loads(recipe_path(cp).read_text()) for cp in codes}
        if not recipes:
            continue
        assert all(d['font']==name for d in recipes.values())
        assert all(sha(Path(d['scan_source']))==d['scan_sha256'] for d in recipes.values())
        dry=output/f'dry-{name}'
        destination=output/name
        print(name,len(recipes),'dry run',flush=True)
        build(path,dry,recipes)
        checks=verify(path,dry,recipes)
        print(name,len(recipes),'checked; rebuilding',flush=True)
        build(path,destination,recipes)
        assert sha(dry)==sha(destination)
        recorded=stats(destination)
        old_stamp=re.search(rf'{re.escape(name)}\?v=([^"]+)"',css)[1]
        stamp=old_stamp+'-pages5524-1'
        css=css.replace(f'{name}?v={old_stamp}"',f'{name}?v={stamp}"')
        history=dict(font=str(path),before=before[name],after=recorded,
                    sha256_before=before[name]['sha256'],sha256_after=recorded['sha256'],
                    bytes_before=before[name]['bytes'],bytes_after=recorded['bytes'],
                    cmap_before=before[name]['cmap'],cmap_after=recorded['cmap'],
                    other_glyphs_and_metrics_unchanged=True)
        backup=Path('var/unencoded/kangxi-unencoded/font-backups')/f"{name}.{before[name]['sha256']}.ttf"
        history['backup']=str(backup)
        fonts[name]=dict(before=before[name],after=recorded,checked_unchanged=before[name]['glyph_order'],
                         identical_rebuild=True,checks=checks,cache_version=stamp,backup=str(backup))
        if name==NAMES[0]:
            for entry in registry['glyphs']:
                if str(path) in entry['fonts']:
                    entry.setdefault('sha256_after',{})[name]=recorded['sha256']
            for cp in codes:
                data=new[cp]
                r=recipes[cp]
                check=checks[f'U+{cp:X}']
                assert not any(g['cp']==f'{cp:X}' for g in registry['glyphs'])
                registry['glyphs'].append(dict(
                    cp=f'{cp:X}',char=data['ids'],description=r['description'],
                    first_seen=f"kangxi-gold @{r['page']}" if 'page' in r else f"kangxi-gold @{data['id'].split('-')[0]}",
                    scheme='compose',version=1,source=str(recipe_path(cp)),verify_image=r['scan_source'].replace('scan-original','scan-mask'),
                    fonts=[str(path)],usage='small-only',unicode_status='independent-codepoint-not-confirmed',
                    related_characters=[dict(char=data['related'],cp=f"{ord(data['related']):X}",relation='相關字條或字形')],
                    font_versions={name:1},sha256_after={name:recorded['sha256']},patched_at=now[:10],
                    shape_sweep=dict(audit=str(EVENT/'shape-sweep-B.json'),query=data['id']),report=report,
                    history=[dict(version=1,at=now,operation='insert',cache_version=stamp,
                      results=[history | dict(source=check['source'],scheme='compose',chamfer=check['chamfer'],chamfer_gate=check['gate'])])]))
        print(name,recorded['sha256'],flush=True)
    for i, family in enumerate(('GujiPlane0', 'GujiPlane2')):
        if NAMES[i] in fonts:
            line = f'    font-family: "{family}";\n'
            codes = '、'.join(fonts[NAMES[i]]['checks'])
            css = css.replace(line, line + f'    /* 第 4694 至 5524 頁補錄 {codes}。 */\n', 1)
    dump(output/REG.name,registry)
    (output/CSS.name).write_text(css)
    dump(output/'patch-verification.json',dict(at=now,tool=str(EVENT/'build-fonts.py'),fonts=fonts,baseline=baseline))
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='New directory for the trial and independently rebuilt fonts')
    assemble(parser.parse_args().directory)
