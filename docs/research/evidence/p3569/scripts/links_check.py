# -*- coding: utf-8 -*-
"""Every relative link of the report, and of the lines this event added to the Changelog, the register, the two indexes and
the app's README, must point at a file that exists (links are relative to the document, the report lives under docs/research/).
Also checks that the documents agree with the records on the facts a reader would look up first: the hashes, the counts,
the cache stamp, the slot, the page lines, and whether the documents name the commit (before the backfill: the
placeholders; after it: the hash, which must be an ancestor of HEAD and hold this event's font).
The 2026-12-07 event's links_check.py with this event's marks, row and page lines (two occurrences; the report writes the
slot as its code inside the quoted lines).

    python3 links_check.py        writes <event>/links.json"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, RIGHT, T, extension_reviewed  # noqa: E402

REPORT = REPO / ('docs/research/2026-12-08-U+E741火' + RIGHT + '补录报告.md')
DOCS = ['docs/font-changelog.md', 'docs/font-operations.md', 'docs/README.md', 'docs/research/evidence/README.md', 'apps/guji-preview-grid/README.md']
MARKS = ('U+E741', 'E741', 'ue741')          # a line of a shared document belongs to this event when it names the code point or the evidence directory
ROW = 54                                      # the register row docs_sync.py gave this event (after the other session's row 53)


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
        lines_ = [l for l in path.read_text(encoding='utf-8').split('\n') if any(m in l for m in MARKS) or 'U+E741' in l]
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
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E741')
    after, before = ver['checks']['sha256_after'], ver['backup_sha256']
    landed = (ver.get('git_commits') or {}).get('font_and_evidence')     # entered by scripts/backfill.py after the first commit
    FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
    report = REPORT.read_text(encoding='utf-8')
    changelog = (REPO / 'docs/font-changelog.md').read_text(encoding='utf-8')
    register = (REPO / 'docs/font-operations.md').read_text(encoding='utf-8')
    block = changelog[changelog.index('— 新增 U+E741'):]
    block = block[:block.index('\n### ')] if '\n### ' in block else block
    row = next(l for l in register.split('\n') if l.startswith(f'| {ROW} |'))
    rep1, rep2 = ann['replacements']
    page = (REPO / T['gj']).read_text(encoding='utf-8')
    q1 = rep1['lines_after'][-1].replace(chr(T['cp']), T['code'])
    q2 = rep2['lines_after'][-1].replace(chr(T['cp']), T['code'])
    rows = [int(m.group(1)) for l in register.split('\n') for m in [re.match(r'\| (\d+) \| ', l)] if m and '新增小字 PUA **U+E741 v1' in l]
    # the extension's "not listed by A or B": recomputed from the candidate lists by font and code point (whatever the query)
    sweep = json.loads((EVID / 'sweep-review.json').read_text(encoding='utf-8'))
    listed = {(c['font'], c['cp']) for t in ('A', 'B') for c in sweep['checkpoints'][t]['candidates']}
    fresh = [c for c in sweep['checkpoints']['B50']['candidates'] if (c['font'], c['cp']) not in listed]
    n_rows, n_cp = len(fresh), len({c['cp'] for c in fresh})
    conc = sweep['conclusion']
    facts = {
        'font hash after, in full: report, Changelog block, register row': all(after in t for t in (report, block, row)),
        'hash before, in full: register baseline line, report (first 12), Changelog (first 12)': (f"（#{ROW} 前：`{before}`" in register) and all(before[:12] in t for t in (report, block)),
        'page hash after, in full: report, Changelog block': all(ann['after_sha256'] in t for t in (report, block)),
        'registry version 1 with the new hash': entry['version'] == 1 and entry['sha256_after']['guji-plane0.ttf'] == after,
        'cache stamp ends -e740-1-e741-1 in index.css and in the Changelog block': entry['history'][-1]['cache_version'].endswith('-e739-1-e740-1-e741-1') and entry['history'][-1]['cache_version'][-22:] in block and f"?v={entry['history'][-1]['cache_version']}" in (REPO / 'apps/guji-preview-grid/src/index.css').read_text(encoding='utf-8'),
        'register header counts seventy-seven and names E741': '当前正式补录共七十七项：' in register and 'U+E741 v1〈⿰火' + RIGHT + '〉' in register,
        'register has rows 52, 53 and 54 once each, and the row that names this slot is 54': all(sum(1 for l in register.split('\n') if l.startswith(f'| {n} |')) == 1 for n in (52, 53, 54)) and rows == [ROW],
        'Changelog status row and block heading once each': changelog.count('| **PUA U+E741** |') == 1 and changelog.count('— 新增 U+E741〈⿰火' + RIGHT + '〉小字') == 1,
        # before the backfill: the placeholders (the Changelog block and the register row by docs_sync.py, the report by report.py); after it: the hash in each
        'commit named in the documents: before the backfill 「待提交」 once in the Changelog block and once in the register row and 「待回填」 twice in the report (its first line and the last item of the checklist); after it the hash once in the Changelog block, once in the register row, twice in the report, and no placeholder left':
            (landed is None and block.count('**待提交**') == 1 and row.count('| 待提交 |') == 1 and report.count('`待回填`') == 2
             and '**待提交**' not in report and '[x] 兩段式提交' not in report)
            or (landed is not None and block.count(f'`{landed}`') == 1 and row.count(f'| `{landed}` |') == 1 and report.count(f'`{landed}`') == 2
                and all('待提交' not in t and '待回填' not in t for t in (block, row, report)) and '[x] 兩段式提交與登記簿回填' in report),
        'the commit entered is an ancestor of HEAD and holds this event\'s font (nothing to check before the backfill)':
            landed is None or (subprocess.run(['git', 'merge-base', '--is-ancestor', landed, 'HEAD'], cwd=REPO, capture_output=True).returncode == 0
                               and hashlib.sha256(subprocess.run(['git', 'show', f'{landed}:{FONT}'], cwd=REPO, capture_output=True, check=True).stdout).hexdigest() == after),
        'the two page lines the report quotes are the page\'s two lines, with the slot written as its code there': all(q in report for q in (q1, q2)) and rep1['lines_after'][-1] in page and rep2['lines_after'][-1] in page and chr(T['cp']) not in report,
        'the extension\'s "not listed by A or B" (by font and code point): recomputed from the candidate lists = the record = the report lead-in = the Changelog block; the registry entry quotes the record\'s conclusions':
            conc['counts']['rows_in_B50_not_listed_by_A_or_B'] == n_rows and conc['counts']['code_points']['new_in_B50'] == n_cp
            and conc['counts']['when_the_query_must_also_match'] == dict(rows=250, code_points=229) and conc['counts']['rows']['total'] == len(sweep['checkpoints']['A']['candidates']) + len(sweep['checkpoints']['B']['candidates']) + len(sweep['checkpoints']['B50']['candidates'])
            and conc['B50'] == entry['shape_sweep']['extension']['result'] and entry['shape_sweep']['extension']['reviewed'] == extension_reviewed(conc['counts'])
            and conc['A'] == entry['shape_sweep']['checkpoint_A']['result'] and conc['B'] == entry['shape_sweep']['checkpoint_B']['result']
            and f"其中 {n_rows} 行、{n_cp} 个码位是 A、B 没列过的（按字体与码位计、不问查询）" in conc['B50']
            and f"其中 {n_rows} 行的字形（字体与码位）是 A、B 没列过的" in block and f"其中 {n_rows} 行的字形（字體與碼位）是 A、B 沒列過的" in report,
        'no other 「待提交」 left in the app README and the indexes for this event': all('待提交' not in l for d in ('docs/README.md', 'docs/research/evidence/README.md', 'apps/guji-preview-grid/README.md') for l in (REPO / d).read_text(encoding='utf-8').split('\n') if 'E741' in l),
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
