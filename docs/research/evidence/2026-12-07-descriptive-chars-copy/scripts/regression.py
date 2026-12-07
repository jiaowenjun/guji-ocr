"""Engineering regression after the event, run on the working tree (which also carries other sessions' uncommitted
dataset changes). What is this event's own is listed in `own_changes`; the app's TypeScript is not among it.

    python3 regression.py            everything, about ten minutes
    python3 regression.py lint json  only the named steps
Steps: tools tests (scan-grid venv), app vitest, oxlint, app build, ids-font-tools tests and build, the dataset's own
verifier, JSON / JSONL parse, git diff --check. Writes <event>/regression.json; the raw output of every step goes to
logs/<event>/ in the project root (not to the evidence directory)."""
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

EVID = Path(__file__).resolve().parent.parent
REPO = EVID.parents[3]
LOGS = REPO / 'logs' / EVID.name
VENV = REPO / 'var/venvs/scan-grid/bin/python'
SNAPSHOT = Path('/tmp/dc-apply/ds-snapshot')            # the copy of the page list the parser and the verifier run on
# what this event itself changed in the working tree (everything else uncommitted there is other sessions' work)
OWN_CHANGES = ['apps/guji-preview-grid/public/fonts/guji-plane2.ttf (3 glyphs: U+32746, U+317AB, U+30007)',
               'apps/guji-preview-grid/src/index.css (cache stamp of plane2)', 'apps/ids-font-tools/web/src/core/gujiRanges.ts (regenerated: plane2 16 → 18 ranges)',
               'tools/fonts/sources/u32746-songti-v1.json, u317ab-songti-v1.json, u30007-songti-v1.json',
               'datasets/kangxi-gold/annotations/*.gj: 44 pages (42 tracked, modified; 2841.gj and 2937.gj untracked new pages), 47 replacements, all still drafts',
               'datasets/kangxi-gold/edit-history/*.jsonl: 29 new files, 15 appended (14 tracked, modified; 2841.jsonl untracked)', 'datasets/kangxi-gold/edit-history/README.md',
               'docs/font-changelog.md, docs/font-operations.md, docs/font-replenishment-spec.md, docs/README.md, docs/research/evidence/README.md, apps/guji-preview-grid/README.md',
               'docs/research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md, docs/research/evidence/2026-12-07-descriptive-chars-copy/, docs/research/figures/2026-12-07-descriptive-chars-copy/',
               'not touched: manifest.json, the 46 gold pages\' derived json/txt snapshots, the registry (standard code points are not registered)']
# the failures vitest had before this event (regression.json of 2026-12-04-descriptive-chars-font): three pages fail at
# HEAD f4987a9 as well; 2862.gj is another session's untracked page
BASELINE_FAILED_PAGES = ['1111.gj', '1604.gj', '1740.gj', '2862.gj']
ANSI = re.compile(r'\x1b\[[0-9;]*m')


def run(name, cmd, cwd=REPO, timeout=1800, stdin=None):
    LOGS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, input=stdin)
    out = ANSI.sub('', p.stdout + ('\n--- stderr ---\n' + p.stderr if p.stderr.strip() else ''))
    (LOGS / f'{name}.log').write_text('$ ' + ' '.join(cmd) + '\n' + out)
    return dict(command=' '.join(cmd), exit=p.returncode, seconds=round(time.time() - started, 1), log=str((LOGS / f'{name}.log').relative_to(REPO))), out


def tools_tests():
    rec, out = run('tools-tests', [str(VENV), '-m', 'unittest', 'discover', '-s', 'tools/tests'])
    ran, verdict = re.search(r'^Ran (\d+) tests? in', out, re.M), re.search(r'^(OK|FAILED)( \(.*\))?', out, re.M)
    rec.update(ran=int(ran.group(1)) if ran else None, result=verdict.group(0) if verdict else None)
    rec['passed'] = rec['exit'] == 0 and rec['result'] == 'OK'
    return rec


def app_tests():
    rec, out = run('app-tests', ['pnpm', '--dir', 'apps/guji-preview-grid', 'test'])
    lines = out.splitlines()
    failed, seen = [], set()
    for i, line in enumerate(lines):
        m = re.match(r'\s*FAIL\s+(test/\S+)\s*>\s*(.+)$', line)
        if m and (m.group(1), m.group(2)) not in seen:
            seen.add((m.group(1), m.group(2)))
            why = next((lines[j].strip() for j in range(i + 1, min(i + 6, len(lines))) if re.match(r'\s*(AssertionError|Error|TypeError)\b', lines[j])), None)
            failed.append(dict(test=m.group(1), case=m.group(2), assertion=why))
    rec.update(failed=failed,
               files=next((l.strip() for l in lines if l.strip().startswith('Test Files')), None),
               tests=next((l.strip() for l in lines if l.strip().startswith('Tests')), None))
    # a failure is "known" when one of the baseline pages is named in its case
    rec['known_failures'] = [f for f in failed if any(page in f['case'] for page in BASELINE_FAILED_PAGES)]
    rec['new_failures'] = [f for f in failed if f not in rec['known_failures']]
    rec['passed'] = not rec['new_failures']
    return rec


def lint():
    rec, out = run('lint', ['npm', '--prefix', 'apps/guji-preview-grid', 'run', 'lint'])
    rec['result'] = next((l.strip() for l in out.splitlines() if 'Found' in l and 'warning' in l), None)
    rec['warning_files'] = sorted({m.group(1) for m in re.finditer(r'\[(\S+\.(?:ts|tsx)):\d+:\d+\]', out)})
    rec['passed'] = rec['exit'] == 0
    return rec


def build():
    rec, out = run('app-build', ['pnpm', '--dir', 'apps/guji-preview-grid', 'build'])
    css = sorted((REPO / 'apps/guji-preview-grid/dist/assets').glob('*.css'))
    text = '\n'.join(c.read_text() for c in css)
    rec['dist_css'] = [c.name for c in css]
    rec['plane2_stamp_in_dist_css'] = 'u32746-1-u317ab-1-u30007-1' in text
    rec['passed'] = rec['exit'] == 0 and rec['plane2_stamp_in_dist_css']
    return rec


def ids_font_tools():
    test, _ = run('ids-font-tools-test', ['npm', '--prefix', 'apps/ids-font-tools/web', 'test'])
    build_, _ = run('ids-font-tools-build', ['npm', '--prefix', 'apps/ids-font-tools/web', 'run', 'build'])
    src = (REPO / 'apps/ids-font-tools/web/src/core/gujiRanges.ts').read_text()
    plane2 = re.search(r"file: 'guji-plane2\.ttf', ranges: \"([^\"]*)\"", src)
    rec = dict(tests=test, build=build_, plane2_runs=len(plane2.group(1).split(', ')) if plane2 else None)
    rec['passed'] = test['exit'] == 0 and build_['exit'] == 0
    return rec


def dataset_verifier():
    """the dataset's own verifier on a snapshot of the page list. While the add workflow of another session runs it
    rewrites manifest.json every few seconds (a page every 6 s on 2026-12-07), and the production parser refuses a page
    list that changed while it read it — on the live dataset it could not finish; whole-list attempts are recorded."""
    live = []
    for i in range(3):
        derive, dout = run('derive-live' if i == 0 else f'derive-live-retry-{i}', ['node', 'tools/dataset/annotation_source.mjs'],
                           stdin=json.dumps({'manifest': str(REPO / 'datasets/kangxi-gold/manifest.json')}))
        live.append(dict(exit=derive['exit'], pages=len(json.loads(dout)) if derive['exit'] == 0 else None,
                         changed=re.findall(r'Source changed during derivation: (.*)', dout)[:1], seconds=derive['seconds'], log=derive['log']))
        if derive['exit'] == 0:
            break
    # the snapshot: manifest, dataset config and the .gj of every listed page, copied; a page listed whose file is not
    # there yet is left out (and named)
    if SNAPSHOT.exists():
        shutil.rmtree(SNAPSHOT)
    (SNAPSHOT / 'annotations').mkdir(parents=True)
    ds = REPO / 'datasets/kangxi-gold'
    for attempt in range(5):
        try:
            manifest = json.loads((ds / 'manifest.json').read_bytes())
            break
        except ValueError:                                   # rewritten at this instant
            time.sleep(1)
    skipped = []
    for e in manifest['pages']:
        src = ds / 'annotations' / e['annotations']['gj']
        if src.exists():
            shutil.copyfile(src, SNAPSHOT / 'annotations' / e['annotations']['gj'])
        else:
            skipped.append(e['page'])
    manifest['pages'] = [e for e in manifest['pages'] if e['page'] not in skipped]
    (SNAPSHOT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False))
    shutil.copyfile(ds / 'dataset-config.json', SNAPSHOT / 'dataset-config.json')
    snap = dict(taken_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), pages=len(manifest['pages']), listed_without_file=skipped, dir=str(SNAPSHOT))
    derive, dout = run('derive-snapshot', ['node', 'tools/dataset/annotation_source.mjs'], stdin=json.dumps({'manifest': str(SNAPSHOT / 'manifest.json')}))
    rec, out = run('verify-dataset-snapshot', ['python3', '-I', str(ds / 'scripts/verify_dataset.py'), '--root', str(SNAPSHOT)])
    # the verifier reports every blank page (a page whose .gj holds nothing but its page line: blank leaves, covers) as
    # "empty derived text" and exits 1 for them; those are the dataset's known blank pages, anything else is a failure
    fails = [l for l in out.splitlines() if l.startswith('✗ ') and not l.startswith('✗ 失败')]
    empty = [l for l in fails if l.endswith(': empty derived text')]
    one_line = sum(1 for e in manifest['pages'] if not '\n'.join((SNAPSHOT / 'annotations' / e['annotations']['gj']).read_text().split('\n')[1:]).strip())
    rec.update(snapshot=snap,
               parser=dict(exit=derive['exit'], pages=len(json.loads(dout)) if derive['exit'] == 0 else None, log=derive['log']),
               live_attempts=live, failures=len(fails), categories={c: sum(1 for l in fails if l.endswith(c)) for c in sorted({l.split(': ', 1)[1] for l in fails})},
               one_line_pages=one_line, other_failures=[l for l in fails if not l.endswith(': empty derived text')][:20], tail=out.strip().splitlines()[-3:])
    rec['passed'] = derive['exit'] == 0 and rec['exit'] in (0, 1) and not rec['other_failures'] and len(empty) == one_line
    rec['passed_note'] = ('passed = the production parser ran over the snapshot of the whole page list and the verifier reports nothing but '
                          '"empty derived text", once per one-line page; the verifier exits 1 for those blank pages')
    return rec


def vitest_timeout_rerun():
    """the spec whose full-corpus test timed out in the app run, run alone"""
    rec, out = run('vitest-timeout-rerun', ['pnpm', '--dir', 'apps/guji-preview-grid', 'exec', 'vitest', 'run', 'test/format-document.spec.ts'])
    rec['tests'] = next((l.strip() for l in out.splitlines() if l.strip().startswith('Tests')), None)
    rec['sample_pages_test'] = [l.strip() for l in out.splitlines() if '样例 17 页全文' in l]
    rec['passed'] = rec['exit'] == 0
    return rec


def json_check():
    files = [REPO / 'apps/guji-preview-grid/src/pua-registry.json', *sorted((REPO / 'tools/fonts/sources').glob('*.json')),
             *sorted(p for p in EVID.rglob('*') if p.suffix in ('.json', '.jsonl')), *sorted((REPO / 'datasets/kangxi-gold/edit-history').glob('*.jsonl'))]
    bad, records = [], 0
    for f in files:
        try:
            if f.suffix == '.json':
                json.loads(f.read_text())
            else:
                for line in f.read_text().splitlines():
                    if line.strip():
                        json.loads(line)
                        records += 1
        except (ValueError, UnicodeDecodeError) as e:
            bad.append(dict(file=str(f.relative_to(REPO)), error=str(e)[:200]))
    return dict(scope=['apps/guji-preview-grid/src/pua-registry.json', 'tools/fonts/sources/*.json', f'{EVID.name}/**/*.json|jsonl', 'datasets/kangxi-gold/edit-history/*.jsonl'],
                files=len(files), jsonl_records=records, bad=bad, passed=not bad)


def diff_check():
    tracked, _ = run('git-diff-check', ['git', 'diff', '--check', '--', '.', ':!*.ttf'])
    # untracked files of this event are not in git diff: check them against /dev/null
    untracked, out2 = run('git-diff-check-untracked', ['git', 'ls-files', '--others', '--exclude-standard', '--', str(EVID.relative_to(REPO)), 'tools/fonts/sources', 'datasets/kangxi-gold/edit-history'])
    # scripts, records and documents of this event that are not in git yet; the .diff files are exempt (they are diffs)
    text = {'.py', '.mjs', '.md', '.json', '.jsonl', '.ts', '.css', '.svg', '.txt'}
    names = [l for l in out2.splitlines() if l.strip() and Path(l).suffix in text]
    problems = []
    for name in names:
        q = subprocess.run(['git', 'diff', '--no-index', '--check', '/dev/null', name], cwd=str(REPO), capture_output=True, text=True)
        if q.stdout.strip() or q.stderr.strip():
            problems.append(dict(file=name, output=(q.stdout + q.stderr).strip()[:300]))
    return dict(tracked=tracked, untracked_files=len(names), untracked_scope='scripts, records and documents of the event that are not in git yet (gj/*.diff are diffs and exempt)',
                untracked_problems=problems, passed=tracked['exit'] == 0 and not problems)


def main():
    want = sys.argv[1].split(',') if len(sys.argv) > 1 else ['tools', 'app', 'lint', 'build', 'idst', 'dataset', 'json', 'diff', 'timeout']
    path = EVID / 'regression.json'
    out = json.loads(path.read_text()) if path.exists() else {}
    out.update(ran_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), own_changes=OWN_CHANGES,
               baseline_failed_pages=BASELINE_FAILED_PAGES,
               baseline_note='1111／1604／1740 三页的失败在 HEAD f4987a9 的导出上同样出现（2026-12-06 的 regression.json 记的），是既有问题；2862.gj 是别的会话未提交的新页。都没有修',
               note='在工作区（含别的会话未提交的数据集改动）上跑；本事件自己的改动见 own_changes。原始输出在 logs/<event>/。')
    steps = dict(tools=('tools_tests', tools_tests), app=('app_tests', app_tests), lint=('lint', lint), build=('build', build), idst=('ids_font_tools', ids_font_tools),
                 dataset=('dataset_verifier', dataset_verifier), json=('json', json_check), diff=('diff_check', diff_check), timeout=('vitest_timeout_rerun', vitest_timeout_rerun))
    for key in want:
        name, fn = steps[key]
        rec = fn()
        out[name] = rec
        shown = ('exit', 'ran', 'result', 'tests', 'passed', 'plane2_runs', 'snapshot', 'parser', 'failures', 'categories', 'one_line_pages', 'other_failures', 'sample_pages_test') if name != 'json' else ('files', 'jsonl_records', 'bad', 'passed')
        print(name, {k: rec[k] for k in shown if k in rec}, flush=True)
        if name == 'app_tests':
            print('  failed:', [(f['case'][:60], (f['assertion'] or '')[:70]) for f in rec['failed']], flush=True)
    # the app's vitest: its full-corpus test may time out under load; the spec rerun alone decides whether that is all it was
    if 'app_tests' in out and 'vitest_timeout_rerun' in out:
        only_timeouts = bool(out['app_tests']['new_failures']) and all(f['assertion'] == 'Error: Test timed out in 5000ms.' and 'format-document.spec.ts' in f['test'] for f in out['app_tests']['new_failures'])
        out['app_tests']['passed'] = not out['app_tests']['new_failures'] or (only_timeouts and out['vitest_timeout_rerun']['passed'])
        out['app_tests']['passed_note'] = 'passed = no failure beyond the baseline pages; a timeout of the full-corpus test counts as none when its spec passes rerun alone'
    out['summary'] = {name: out[name]['passed'] for name, _ in steps.values() if name in out and name != 'vitest_timeout_rerun'}
    out['all_steps_ran'] = all(name in out for name, _ in steps.values())
    out['all_passed'] = all(out['summary'].values()) if out['summary'] else None
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n')
    print(out['summary'], '| all passed:', out['all_passed'])


if __name__ == '__main__':
    main()
