# -*- coding: utf-8 -*-
"""Every relative link of the report, and of the lines this event added to the Changelog, the register, the two indexes and
the app's README, must point at a file that exists (links are relative to the document, the report lives under docs/research/).
Also checks that the documents agree with the records on the facts a reader would look up first: the hashes, the counts,
the cache stamp, the slot, the page lines, and whether the documents name the commit (before the backfill: the
placeholders; after it: the hash, which must be an ancestor of HEAD and hold this event's font).

    python3 links_check.py        writes <event>/links.json"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, T  # noqa: E402

REPORT = REPO / 'docs/research/2026-12-07-U+E740氏攵补录报告.md'
DOCS = ['docs/font-changelog.md', 'docs/font-operations.md', 'docs/README.md', 'docs/research/evidence/README.md', 'apps/guji-preview-grid/README.md']
MARKS = ('U+E740', 'E740', 'ue740')          # a line of a shared document belongs to this event when it names the code point or the evidence directory


def links(text):
    return re.findall(r'\]\(([^)#\s]+)(?:#[^)]*)?\)', text)


def main():
    out = dict(report=None, documents=[], missing=[], passed=True)
    rl = links(REPORT.read_text(encoding='utf-8'))
    for l in rl:
        if l.startswith('http'):
            continue
        if not (REPORT.parent / l).exists():
            out['missing'].append(dict(document=REPORT.relative_to(REPO).as_posix(), link=l))
    out['report'] = dict(links=len(rl))
    for d in DOCS:
        path = REPO / d
        lines_ = [l for l in path.read_text(encoding='utf-8').split('\n') if any(m in l for m in MARKS) or 'U+E740' in l]
        n = 0
        for l in lines_:
            for link in links(l):
                if link.startswith('http'):
                    continue
                n += 1
                if not (path.parent / link).exists():
                    out['missing'].append(dict(document=d, link=link, line=l[:80]))
        out['documents'].append(dict(document=d, lines=len(lines_), links=n))
    # the facts, read from the records and looked for in the documents
    ver = json.loads((EVID / 'patch-verification.json').read_text(encoding='utf-8'))
    ann = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E740')
    after, before = ver['checks']['sha256_after'], ver['backup_sha256']
    landed = (ver.get('git_commits') or {}).get('font_and_evidence')     # entered by scripts/backfill.py after the first commit
    FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
    report = REPORT.read_text(encoding='utf-8')
    changelog = (REPO / 'docs/font-changelog.md').read_text(encoding='utf-8')
    register = (REPO / 'docs/font-operations.md').read_text(encoding='utf-8')
    block = changelog[changelog.index('— 新增 U+E740'):]
    block = block[:block.index('\n### ')] if '\n### ' in block else block
    row = next(l for l in register.split('\n') if l.startswith('| 52 |'))
    facts = {
        'font hash after, in full: report, Changelog block, register row': all(after in t for t in (report, block, row)),
        'hash before, in full: register baseline line, report (first 12), Changelog (first 12)': (f"（#{52} 前：`{before}`" in register) and all(before[:12] in t for t in (report, block)),
        'page hash after, in full: report, Changelog block': all(ann['after_sha256'] in t for t in (report, block)),
        'registry version 1 with the new hash': entry['version'] == 1 and entry['sha256_after']['guji-plane0.ttf'] == after,
        'cache stamp ends -e740-1 in index.css and in the Changelog block': entry['history'][-1]['cache_version'].endswith('-e739-1-e740-1') and entry['history'][-1]['cache_version'][-22:] in block and f"?v={entry['history'][-1]['cache_version']}" in (REPO / 'apps/guji-preview-grid/src/index.css').read_text(encoding='utf-8'),
        'register header counts seventy-five and names E740': '当前正式补录共七十五项：' in register and 'U+E740 v1〈⿰氏攵〉' in register,
        'register has rows 50, 51 and 52 once each': all(sum(1 for l in register.split('\n') if l.startswith(f'| {n} |')) == 1 for n in (50, 51, 52)),
        'Changelog status row and block heading once each': changelog.count('| **PUA U+E740** |') == 1 and changelog.count('— 新增 U+E740〈⿰氏攵〉小字') == 1,
        # before the backfill: the placeholders (the Changelog block and row 52 by docs_sync.py, the report by report.py); after it: the hash in each
        'commit named in the documents: before the backfill 「待提交」 once in the Changelog block and once in row 52 and 「待回填」 twice in the report (its first line and the last item of the checklist); after it the hash once in the Changelog block, once in row 52, twice in the report, and no placeholder left':
            (landed is None and block.count('**待提交**') == 1 and row.count('| 待提交 |') == 1 and report.count('`待回填`') == 2
             and '**待提交**' not in report and '[x] 兩段式提交' not in report)
            or (landed is not None and block.count(f'`{landed}`') == 1 and row.count(f'| `{landed}` |') == 1 and report.count(f'`{landed}`') == 2
                and all('待提交' not in t and '待回填' not in t for t in (block, row, report)) and '[x] 兩段式提交與登記簿回填' in report),
        'the commit entered is an ancestor of HEAD and holds this event\'s font (nothing to check before the backfill)':
            landed is None or (subprocess.run(['git', 'merge-base', '--is-ancestor', landed, 'HEAD'], cwd=REPO, capture_output=True).returncode == 0
                               and hashlib.sha256(subprocess.run(['git', 'show', f'{landed}:{FONT}'], cwd=REPO, capture_output=True, check=True).stdout).hexdigest() == after),
        'the two page lines quoted in the documents are the page\\s': all(ann['replacement']['lines_after'][0] in t for t in (report, block, row)) and '\ue740。詳汶字註。' in (REPO / T['gj']).read_text(encoding='utf-8'),
        'no other 「待提交」 left in the app README and the indexes for this event': all('待提交' not in l for d in ('docs/README.md', 'docs/research/evidence/README.md', 'apps/guji-preview-grid/README.md') for l in (REPO / d).read_text(encoding='utf-8').split('\n') if 'E740' in l),
    }
    out['facts'] = facts
    out['commit'] = 'not entered yet (placeholders checked)' if landed is None else landed
    out['passed'] = not out['missing'] and all(facts.values())
    (EVID / 'links.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    for k, v in facts.items():
        print(('ok   ' if v else 'FAIL ') + k)
    print('links: report', out['report'], '| documents', [(d['document'].split('/')[-1], d['links']) for d in out['documents']], '| missing', out['missing'])
    print('ALL PASSED' if out['passed'] else 'NOT PASSED')
    raise SystemExit(0 if out['passed'] else 1)


if __name__ == '__main__':
    main()
