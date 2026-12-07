# -*- coding: utf-8 -*-
"""After the commit: write its hash back into the records (the commit cannot know its own hash).

    python3 backfill.py <commit>
<commit> is the commit that holds the font, the replaced pages, the evidence and the first version of the documents.
It writes `git_commits.font_and_evidence` into patch-verification.json and replaces the two "待提交" placeholders of
this event — the closing line of its block in the Changelog and the commit cell of row 51 in the register. Then run
verify_fonts.py (it keeps `git_commits`) and report.py (they read the hash from patch-verification.json).
Refuses a commit that does not hold this event's font or whose placeholder is not there exactly once each; running it
twice with the same hash changes nothing."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import EVID, REPO, TARGET_FONT  # noqa: E402

CHANGELOG = 'docs/font-changelog.md'
REGISTER = 'docs/font-operations.md'
ROW = 51
REPORT = 'research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md'
FONT = f'apps/guji-preview-grid/public/fonts/{TARGET_FONT}'
PENDING_PHRASE = '字体提交与文档回填提交：**待提交**。'
PENDING_CELL = f'| 待提交 | [补录报告]({REPORT}) |'
HEAD_MARK = '— 同形字复制到 3 个标准码位（U+32746、U+317AB、U+30007），44 页正文的 47 处描述式换成字位\n'


def git(*a):
    return subprocess.run(['git', *a], cwd=str(REPO), capture_output=True, check=True).stdout


def main():
    assert len(sys.argv) == 2, __doc__
    commit = git('rev-parse', '--verify', sys.argv[1] + '^{commit}').decode().strip()
    git('merge-base', '--is-ancestor', commit, 'HEAD')
    verify = json.loads((EVID / 'patch-verification.json').read_text())
    assert verify['all_passed'], 'verify_fonts.py has not passed'
    # the commit must be the one that holds this event's font
    font_in_commit = hashlib.sha256(git('show', f'{commit}:{FONT}')).hexdigest()
    assert font_in_commit == verify['sha256_after'], ('the font in that commit is not the one this event verified', font_in_commit)
    git('show', f'{commit}:{REPORT}')                                   # the report is in it as well

    changed = []
    entered = (verify.get('git_commits') or {}).get('font_and_evidence')
    if entered != commit:
        assert entered is None, ('another commit is already entered', entered)
        verify['git_commits'] = {'font_and_evidence': commit}
        (EVID / 'patch-verification.json').write_text(json.dumps(verify, ensure_ascii=False, indent=1) + '\n')
        changed.append('patch-verification.json')

    phrase = f'字体提交：`{commit}`；文档回填提交为回填提交自身（不自引）。'
    cell = f'| `{commit}` | [补录报告]({REPORT}) |'
    # the Changelog: only inside this event's block (from its heading to the next heading)
    text = (REPO / CHANGELOG).read_text()
    assert text.count(HEAD_MARK) == 1, 'the heading of this event is not in the Changelog exactly once'
    start = text.index(HEAD_MARK)
    end = text.find('\n### ', start + len(HEAD_MARK))
    end = len(text) if end < 0 else end
    block = text[start:end]
    if PENDING_PHRASE in block:
        assert block.count(PENDING_PHRASE) == 1 and phrase not in block
        text = text[:start] + block.replace(PENDING_PHRASE, phrase) + text[end:]
        (REPO / CHANGELOG).write_text(text, encoding='utf-8')
        changed.append(CHANGELOG)
    else:
        assert phrase in block, 'the Changelog block of this event has neither the placeholder nor this commit'
    # the register: only row 51
    lines = (REPO / REGISTER).read_text().split('\n')
    rows = [i for i, l in enumerate(lines) if l.startswith(f'| {ROW} |')]
    assert len(rows) == 1, ('row', ROW, 'is not in the register exactly once')
    i = rows[0]
    if PENDING_CELL in lines[i]:
        assert cell not in lines[i]
        lines[i] = lines[i].replace(PENDING_CELL, cell)
        (REPO / REGISTER).write_text('\n'.join(lines), encoding='utf-8')
        changed.append(REGISTER)
    else:
        assert cell in lines[i], f'row {ROW} has neither the placeholder nor this commit'
    print('commit', commit)
    print('changed:', changed or 'nothing (already entered)')
    print('next: verify_fonts.py, then report.py')


if __name__ == '__main__':
    main()
