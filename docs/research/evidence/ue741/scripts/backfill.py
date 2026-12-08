# -*- coding: utf-8 -*-
"""After the commit (only when the user says 提交): write its hash back into the records — the commit cannot know its own hash.

    python3 backfill.py <commit>
<commit> is the commit that holds the font, the frozen recipe, the evidence and the first version of the documents.
It writes `git_commits.font_and_evidence` into patch-verification.json and replaces the two 「待提交」 placeholders of this
event — the closing line of its block in the Changelog and the commit cell of its row in the register (row 54). Then run
verify_font.py again (it keeps `git_commits`) and report.py (which writes the hash into the report's first line and
into the last item of its checklist), then links_check.py.
Refuses a commit that does not hold this event's font or report, and a placeholder that is not there exactly once each;
running it twice with the same hash changes nothing.

The page and its history (3209.gj, 3209.jsonl) are the add workflow's untracked files: they are not necessarily in that
commit; what is checked is that the working tree still holds the replaced page the records describe."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, RIGHT, T  # noqa: E402

CHANGELOG = 'docs/font-changelog.md'
REGISTER = 'docs/font-operations.md'
ROW = 54                                     # the register row docs_sync.py gave this event; links_check.py reads the same row
REPORT = 'research/2026-12-08-U+E741火' + RIGHT + '补录报告.md'
FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
RECIPE = T['recipe']
PENDING_PHRASE = '字体提交与文档回填提交：**待提交**。'
PENDING_CELL = f'| 待提交 | [补录报告]({REPORT}) |'
HEAD_MARK = '— 新增 U+E741〈⿰火' + RIGHT + '〉小字（@3209 草稿页描述式生僻字，D 类单字）\n'
assert ord(RIGHT) == 0x22029


def git(*a):
    return subprocess.run(['git', *a], cwd=str(REPO), capture_output=True, check=True).stdout


def main():
    assert len(sys.argv) == 2, __doc__
    commit = git('rev-parse', '--verify', sys.argv[1] + '^{commit}').decode().strip()
    git('merge-base', '--is-ancestor', commit, 'HEAD')
    verify = json.loads((EVID / 'patch-verification.json').read_text(encoding='utf-8'))
    assert verify['all_passed'], 'verify_font.py has not passed'
    # the commit must be the one that holds this event's font and recipe
    font_in_commit = hashlib.sha256(git('show', f'{commit}:{FONT}')).hexdigest()
    assert font_in_commit == verify['checks']['sha256_after'], ('the font in that commit is not the one this event verified', font_in_commit)
    assert hashlib.sha256(git('show', f'{commit}:{RECIPE}')).hexdigest() == hashlib.sha256((REPO / RECIPE).read_bytes()).hexdigest(), 'the frozen recipe in that commit differs'
    git('show', f'{commit}:docs/{REPORT}')                                  # the report is in it as well
    changed = []
    entered = (verify.get('git_commits') or {}).get('font_and_evidence')
    if entered != commit:
        assert entered is None, ('another commit is already entered', entered)
        verify['git_commits'] = {'font_and_evidence': commit}
        (EVID / 'patch-verification.json').write_text(json.dumps(verify, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        changed.append('patch-verification.json')
    phrase = f'字体提交：`{commit}`；文档回填提交为回填提交自身（不自引）。'
    cell = f'| `{commit}` | [补录报告]({REPORT}) |'
    # the Changelog: only inside this event's block (from its heading to the next heading)
    text = (REPO / CHANGELOG).read_text(encoding='utf-8')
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
    # the register: only this event's row
    lines = (REPO / REGISTER).read_text(encoding='utf-8').split('\n')
    rows = [i for i, l in enumerate(lines) if l.startswith(f'| {ROW} |')]
    assert len(rows) == 1, ('row', ROW, 'is not in the register exactly once')
    assert 'U+E741' in lines[rows[0]], ('row', ROW, 'does not name this event\'s slot')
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
    print('next: verify_font.py (it keeps git_commits), then report.py, then links_check.py')


if __name__ == '__main__':
    main()
