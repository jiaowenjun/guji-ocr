#!/usr/bin/env python3
'''Subset the guji small fonts to the characters one audit sheet shows, so review.html renders
rare characters offline from its own directory. Read-only on the source fonts and samples.

Plane 0 wins overlapping code points, matching apps/ids-font-tools/web/src/core/gujiFont.ts.
Characters that no small font covers are listed in fonts/subset.json and fall back to system fonts.
'''
from __future__ import annotations

import argparse
import json
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

FONTS = [('0', 'guji-plane0.ttf'), ('2', 'guji-plane2.ttf')]
FAMILY = 'Guji-Audit'
LINK = '<link rel="stylesheet" href="fonts/guji-audit.css">'


def unicode_range(codepoints):
    spans, start, previous = [], None, None
    for cp in sorted(codepoints):
        if start is None:
            start = previous = cp
        elif cp == previous + 1:
            previous = cp
        else:
            spans.append((start, previous))
            start = previous = cp
    if start is not None:
        spans.append((start, previous))
    return ', '.join('U+%X' % a if a == b else 'U+%X-%X' % (a, b) for a, b in spans)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audit', type=Path, required=True, help='audit directory that holds samples.jsonl and review.html')
    parser.add_argument('--fonts', type=Path, default=Path('apps/guji-preview-grid/public/fonts'))
    args = parser.parse_args()
    out = args.audit / 'fonts'
    out.mkdir(exist_ok=False)
    samples = [json.loads(line) for line in (args.audit / 'samples.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    wanted = {ord(ch) for s in samples for c in s['candidates'] for ch in c['ids']}
    cmaps = {tag: set(TTFont(args.fonts / name, lazy=True).getBestCmap()) for tag, name in FONTS}
    assigned, missing = {tag: set() for tag, _ in FONTS}, []
    for cp in sorted(wanted):
        for tag, _ in FONTS:
            if cp in cmaps[tag]:
                assigned[tag].add(cp)
                break
        else:
            missing.append(cp)
    css, report = [], {'characters': len(wanted), 'missing': ['U+%X' % cp for cp in missing], 'files': {}}
    for tag, name in FONTS:
        if not assigned[tag]:
            continue
        options = subset.Options()
        options.notdef_outline = True
        font = subset.load_font(str(args.fonts / name), options)
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=sorted(assigned[tag]))
        subsetter.subset(font)
        target = out / ('guji-audit-%s.ttf' % tag)
        subset.save_font(font, str(target), options)
        report['files'][target.name] = {'source': name, 'characters': len(assigned[tag]), 'bytes': target.stat().st_size}
        css.append("@font-face { font-family: '%s'; src: url(%s) format('truetype'); unicode-range: %s; }" % (FAMILY, target.name, unicode_range(assigned[tag])))
    css.append("label.opt span, .code { font-family: '%s', 'PingFang SC', 'Hiragino Sans GB', sans-serif; }" % FAMILY)
    (out / 'guji-audit.css').write_text('\n'.join(css) + '\n', encoding='utf-8')
    (out / 'subset.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    page = args.audit / 'review.html'
    html = page.read_text(encoding='utf-8')
    if LINK not in html:
        if html.count('</head>') != 1:
            raise SystemExit('Unexpected review.html structure')
        page.write_text(html.replace('</head>', LINK + '\n</head>'), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
