# -*- coding: utf-8 -*-
"""The checks of this event after the replacement — the light ones, since no source file and no font was touched (the
2026-12-08 U+E741 event's regression.py, with the steps that apply here):

    var/venvs/scan-grid/bin/python regression.py            (default: every step)
steps (a comma-separated list selects some of them):
  dataset   the production parser over a snapshot of the whole page list, and the dataset's own verifier on it; and the
            verifier's lines that name page 3500
  page      the page on disk is the plan's text, the history replays to it with the dataset's own reader, the token is gone
  fonts     the four project fonts and the registry are byte for byte what audit.json recorded: this event wrote none of them
  json      every JSON／JSONL of the event, of the registry, of tools/fonts/sources and of the edit histories parses
  diff      git diff --check on the tracked changes; the event's untracked text files against /dev/null (.diff files exempt)
  cp        code-point audit: no supplementary-plane literal in any script of the event; in the event's records the
            supplementary-plane characters are the target and the page's headwords as the station lists them
Writes <event>/regression.json; raw outputs in logs/p3500/ (not kept in git)."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALL_FONTS, CH, EVID, FONTS, REPO, REGISTRY, T  # noqa: E402

sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402

LOGS = REPO / 'logs/p3500'
SNAPSHOT = Path('/tmp/dc-3500/ds-snapshot')
DS = REPO / 'datasets/kangxi-gold'
OWN_PAGE = f"{T['page']:04d}.gj"
ANSI = re.compile(r'\x1b\[[0-9;]*m')
assert ord(CH) == 0x2DE46 and not [c for c in Path(__file__).read_text(encoding='utf-8') if ord(c) > 0xFFFF]


def run(name, cmd, cwd=REPO, timeout=1800, stdin=None):
    LOGS.mkdir(parents=True, exist_ok=True)
    started = time.time()
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout, input=stdin)
    out = ANSI.sub('', p.stdout + ('\n--- stderr ---\n' + p.stderr if p.stderr.strip() else ''))
    (LOGS / f'{name}.log').write_text('$ ' + ' '.join(cmd) + '\n' + out, encoding='utf-8')
    return dict(exit=p.returncode, seconds=round(time.time() - started, 1), log=str((LOGS / f'{name}.log').relative_to(REPO))), out


def sha(b):
    return hashlib.sha256(b).hexdigest()


def dataset_verifier():
    """the production parser and the dataset's own verifier on a snapshot of the page list (the add workflow of another
    session rewrites manifest.json every few seconds, so the live list cannot be read in one go — see the U+E741 event)"""
    if SNAPSHOT.exists():
        shutil.rmtree(SNAPSHOT)
    (SNAPSHOT / 'annotations').mkdir(parents=True)
    for attempt in range(5):
        try:
            manifest = json.loads((DS / 'manifest.json').read_bytes())
            break
        except ValueError:
            time.sleep(1)
    skipped = []
    for e in manifest['pages']:
        src = DS / 'annotations' / e['annotations']['gj']
        if src.exists():
            shutil.copyfile(src, SNAPSHOT / 'annotations' / e['annotations']['gj'])
        else:
            skipped.append(e['page'])
    manifest['pages'] = [e for e in manifest['pages'] if e['page'] not in skipped]
    (SNAPSHOT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False))
    shutil.copyfile(DS / 'dataset-config.json', SNAPSHOT / 'dataset-config.json')
    snap = dict(taken_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), pages=len(manifest['pages']), listed_without_file=skipped, dir=str(SNAPSHOT))
    derive, dout = run('derive-snapshot', ['node', 'tools/dataset/annotation_source.mjs'], stdin=json.dumps({'manifest': str(SNAPSHOT / 'manifest.json')}))
    rec, out = run('verify-dataset-snapshot', ['python3', '-I', str(DS / 'scripts/verify_dataset.py'), '--root', str(SNAPSHOT)])
    fails = [l for l in out.splitlines() if l.startswith('✗ ') and not l.startswith('✗ 失败')]
    empty = [l for l in fails if l.endswith(': empty derived text')]
    one_line = sum(1 for e in manifest['pages'] if not '\n'.join((SNAPSHOT / 'annotations' / e['annotations']['gj']).read_text().split('\n')[1:]).strip())
    # what the parser made of this page: the target once, the descriptive marks not at all
    derived = json.loads(dout) if derive['exit'] == 0 else []
    # what the parser made of this page: its object holds the page's text twice, as the intermediate representation (ir) and as text; in each the target once
    mine = [p for p in derived if str(p.get('page')) == str(T['page'])] if isinstance(derived, list) else []
    fields = {k: json.dumps(mine[0][k], ensure_ascii=False) for k in ('ir', 'text')} if mine else {}
    rec.update(snapshot=snap, parser=dict(exit=derive['exit'], pages=len(derived) if isinstance(derived, list) else None, log=derive['log']),
               failures=len(fails), categories={c: sum(1 for l in fails if l.split(': ', 1)[-1] == c) for c in sorted({l.split(': ', 1)[-1] for l in fails})},
               one_line_pages=one_line, other_failures=[l for l in fails if not l.endswith(': empty derived text')][:20], tail=out.strip().splitlines()[-3:],
               lines_naming_this_page=[l for l in out.splitlines() if str(T['page']) in l],
               this_page=dict(in_the_parser_output=bool(mine), fields=list(fields), target_in_each_field={k: v.count(CH) for k, v in fields.items()},
                             descriptive_marks_in_each_field={k: v.count('\u3008') + v.count('\u3009') for k, v in fields.items()},
                             source_sha256_from_the_parser=mine[0].get('source_sha256') if mine else None,
                             source_sha256_of_the_file=sha((SNAPSHOT / 'annotations' / OWN_PAGE).read_bytes())))
    rec['passed'] = derive['exit'] == 0 and rec['exit'] in (0, 1) and not rec['other_failures'] and len(empty) == one_line and bool(mine) \
        and sorted(rec['this_page']['target_in_each_field'].values()) == [1, 1] and not any(rec['this_page']['descriptive_marks_in_each_field'].values()) \
        and rec['this_page']['source_sha256_from_the_parser'] == rec['this_page']['source_sha256_of_the_file']
    rec['passed_note'] = ('passed = the production parser ran over the snapshot of the whole page list; its output holds this page with the target once in each of its two '
                          'text fields (ir, text) and no descriptive mark; the verifier reports nothing but "empty derived text", once per one-line page (it exits 1 for those blank pages)')
    return rec


def page_check():
    path, hist = DS / 'annotations' / OWN_PAGE, DS / 'edit-history' / f"{T['page']:04d}.jsonl"
    plan = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
    raw = path.read_bytes()
    text = raw.decode('utf-8')
    states = H.replay(hist)
    run_, out = run('edit-history', ['python3', '-I', str(DS / 'scripts/edit_history.py'), '--pages', str(T['page'])])
    rec = dict(file=str(path.relative_to(REPO)), sha256=sha(raw), equals_plan=sha(raw) == plan['after_sha256'], status=plan['status'],
               history_replays_to_file=states[-1]['record']['hash'] == sha(raw) and states[-1]['text'] == text, history_records=len(states),
               script_records=sum(1 for s in states if s['record'].get('event') == 'script.descriptive-chars'),
               target_in_file=text.count(CH), descriptive_marks_in_file=text.count('\u3008') + text.count('\u3009'),
               line_29=text.split('\n')[plan['replacements'][0]['line_1based'] - 1].replace(CH, T['code']),
               edit_history_py=dict(exit=run_['exit'], output=out.strip()[-300:]))
    rec['passed'] = rec['equals_plan'] and rec['history_replays_to_file'] and rec['script_records'] == 1 and rec['target_in_file'] == 1 and rec['descriptive_marks_in_file'] == 0 and run_['exit'] == 0
    return rec


def fonts_untouched():
    """the fonts, the registry and index.css are compared with the audit (taken after the replacement, so the registry and the
    style sheet are also checked against the time this event began: neither was modified since)"""
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    now = {n: sha((FONTS / n).read_bytes()) for n in ALL_FONTS}
    began = os.stat(EVID / 'scripts/common.py').st_birthtime          # macOS: the creation of this event's first file
    others = {str(p.relative_to(REPO)): dict(sha256=sha(p.read_bytes()), modified=os.stat(p).st_mtime, before_this_event=os.stat(p).st_mtime < began)
              for p in (REGISTRY, REPO / 'apps/guji-preview-grid/src/index.css')}
    rec = dict(audited_at=audit['generated_at'], event_began=datetime.fromtimestamp(began, ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
               fonts={n: dict(audit=audit['fonts']['project'][n]['sha256'], now=now[n], same=audit['fonts']['project'][n]['sha256'] == now[n]) for n in ALL_FONTS},
               registry_and_index_css=others)
    rec['registry_and_index_css'][str(REGISTRY.relative_to(REPO))]['audit'] = audit['registry']['sha256']
    rec['registry_and_index_css']['apps/guji-preview-grid/src/index.css']['audit'] = audit['fonts']['index_css_sha256']
    rec['passed'] = all(f['same'] for f in rec['fonts'].values()) and all(o['before_this_event'] and o['audit'] == o['sha256'] for o in others.values())
    return rec


def json_check():
    files = [REGISTRY, *sorted((REPO / 'tools/fonts/sources').glob('*.json')), *sorted(p for p in EVID.rglob('*') if p.suffix in ('.json', '.jsonl')),
             *sorted((DS / 'edit-history').glob('*.jsonl'))]
    bad, records = [], 0
    for f in files:
        try:
            if f.suffix == '.json':
                json.loads(f.read_text(encoding='utf-8'))
            else:
                for line in f.read_text(encoding='utf-8').splitlines():
                    if line.strip():
                        json.loads(line)
                        records += 1
        except ValueError as e:
            bad.append(dict(file=str(f.relative_to(REPO)), error=str(e)[:200]))
    return dict(files=len(files), jsonl_records=records, bad=bad, passed=not bad)


def diff_check():
    tracked, _ = run('git-diff-check', ['git', 'diff', '--check', '--', '.', ':!*.ttf'])
    untracked, out2 = run('git-diff-check-untracked', ['git', '-c', 'core.quotepath=false', 'ls-files', '--others', '--exclude-standard', '--', str(EVID.relative_to(REPO)), 'docs/research/figures/p3500'])
    text = {'.py', '.mjs', '.md', '.json', '.jsonl', '.txt'}            # .diff files are exempt: an unchanged empty line is a lone space in a unified diff
    names = [l for l in out2.splitlines() if l.strip() and Path(l).suffix in text]
    assert not any(l.startswith('"') for l in out2.splitlines() if l.strip()), 'git still quotes paths: the check would skip them'
    problems = []
    for name in names:
        q = subprocess.run(['git', 'diff', '--no-index', '--check', '/dev/null', name], cwd=str(REPO), capture_output=True, text=True)
        if q.stdout.strip() or q.stderr.strip():
            problems.append(dict(file=name, output=(q.stdout + q.stderr).strip()[:300]))
    return dict(tracked=tracked, untracked_files=len(names), untracked_scope='the scripts and records of the event', problems=problems, passed=tracked['exit'] == 0 and not problems)


def codepoint_audit():
    """scripts of the event: no supplementary-plane literal at all; records: the only supplementary-plane character is the target"""
    scripts = sorted((EVID / 'scripts').glob('*.py'))
    literal = {p.name: sum(1 for ch in p.read_text(encoding='utf-8') if ord(ch) > 0xFFFF) for p in scripts}
    seen = {}
    for p in sorted(EVID.rglob('*')):
        if p.suffix not in ('.json', '.jsonl', '.diff', '.md') or '__pycache__' in p.parts:
            continue
        t = p.read_text(encoding='utf-8')
        for ch in t:
            if ord(ch) > 0xFFFF:
                seen.setdefault(f'U+{ord(ch):05X}', []).append(p.name)
    page = (DS / 'annotations' / OWN_PAGE).read_text(encoding='utf-8')
    # the characters the records may hold beyond the BMP, each from the sources' own bytes as the audit quotes them: the target; the station's page_chars
    # and the text of its entries; the IDS lines of the raw CHISE files; the @font-face block of index.css. Nothing typed here
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    ident = audit['identity']
    sources = {'the target': [CH], 'page_chars of the station': [c['char'] for c in ident['page_chars_of_page']]}
    sources['the station\'s text for the entry'] = [c for para in ident['station_record']['text_paragraphs'] for c in para]
    sources['the station\'s text for 珵'] = [c for para in ident['vulgar_form_of']['station_entry']['text_paragraphs'] for c in para]
    sources['IDS lines of the raw CHISE files'] = [c for r in (ident['headword']['chise_ids'] + ident['vulgar_form_of']['chise_ids'] + audit['encoding']['fallback']['raw_chise_equal_to_the_ids']) for c in r['ids'] + r['char']]
    sources['the @font-face block of index.css'] = [c for c in audit['fonts']['app_font_face']]
    allowed = {}
    for why, chars in sources.items():
        for c in chars:
            if ord(c) > 0xFFFF:
                allowed.setdefault(f'U+{ord(c):05X}', why)
    rec = dict(scripts=len(scripts), script_literals={k: v for k, v in literal.items() if v}, records_non_bmp={k: dict(count=len(v), files=sorted(set(v)), allowed=allowed.get(k)) for k, v in sorted(seen.items())},
               page=dict(file=OWN_PAGE, target=page.count(CH), descriptive_marks_left=page.count('\u3008') + page.count('\u3009')))
    rec['passed'] = not rec['script_literals'] and set(seen) <= set(allowed) and 'U+2DE46' in seen and rec['page']['target'] == 1 and rec['page']['descriptive_marks_left'] == 0
    return rec


STEPS = dict(dataset=('dataset_verifier', dataset_verifier), page=('page', page_check), fonts=('fonts_untouched', fonts_untouched), json=('json', json_check),
             diff=('diff_check', diff_check), cp=('codepoints', codepoint_audit))


def main():
    want = sys.argv[1].split(',') if len(sys.argv) > 1 else list(STEPS)
    assert all(w in STEPS for w in want), want
    path = EVID / 'regression.json'
    out = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    now = datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')
    if len(want) == len(STEPS):
        out['ran_at'] = now
    elif path.exists():
        out.setdefault('reruns', []).append(dict(steps=want, at=now, note='run again later; the other steps keep the records of the run started at ran_at'))
    for key in want:
        name, fn = STEPS[key]
        rec = fn()
        out[name] = rec
        print(name, {k: rec[k] for k in ('exit', 'passed', 'files', 'pages', 'parser', 'snapshot', 'this_page', 'untracked_files', 'problems', 'script_literals', 'records_non_bmp', 'page', 'equals_plan', 'history_replays_to_file') if k in rec}, flush=True)
    out['note'] = ('no source file and no font was touched by this event: the steps of the font events that build and test the app were not run (the last full run is the '
                   'U+E741 event\'s regression.json of the same day); the dataset step runs over a snapshot that holds the other sessions\' uncommitted pages as well')
    out['development_notes'] = ('the first partial run (see reruns) did not pass: diff stopped on a lone space in 3500.diff (an unchanged empty line of a unified diff; .diff files are exempt since), '
                                'and cp found hand-typed supplementary-plane characters — in the docstrings of common.py and identity.py and in the reading text of audit_pre.py (the top-left stroke of 任, the jade form of the radical); '
                                'they were replaced by words, the near kin\'s IDS is taken from the index since, and audit.json was regenerated from the edit history. '
                                'The first full run\'s dataset step did not pass for a fault of the check itself: it counted the target over the whole page object, in which the parser holds the text twice (ir and text)')
    out['summary'] = {name: out[name]['passed'] for name, _ in STEPS.values() if name in out}
    out['all_steps_ran'] = all(name in out for name, _ in STEPS.values())
    out['all_passed'] = all(out['summary'].values()) if out['summary'] else None
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(out['summary'], '| all passed:', out['all_passed'])


if __name__ == '__main__':
    main()
