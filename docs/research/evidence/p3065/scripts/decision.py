# -*- coding: utf-8 -*-
"""The user's decision on the page-3065 form, entered where the pending state had been recorded.

用户 2026-12-08：「3065採用現成碼位 plane15 的 U+F7D39，我已把 3065.gj 第 29 行的描述式換成 U+F7D39」.
So the vendor's code point is adopted: no glyph was written and no slot was opened (U+E741, the slot this event would have
opened, went to the @3209 form on the same day). The dry run of apply_text.py was never written (--write was not run):
the user replaced the form in the proofreading app. This script checks the page, its history and the font against the
decision and writes
    <event>/decision.json                 the record
    <event>/annotation.json               authorization = the decision (the pending text kept as authorization_before_decision)
    docs/font-changelog.md and docs/research/evidence/README.md   the event's two index lines: 未补录 → 未补录·采用现成码位
Running it twice changes nothing the second time. Characters outside the Basic Multilingual Plane are never literals here.

    var/venvs/scan-grid/bin/python decision.py"""
import json
import subprocess
import sys
from pathlib import Path

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FONTS, REGISTRY, REPO, T, load  # noqa: E402

sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402  (the dataset's own reader)

USER_TEXT = '3065採用現成碼位 plane15 的 U+F7D39，我已把 3065.gj 第 29 行的描述式換成 U+F7D39'
ON = '2026-12-08'
V = chr(T['vendor_cp'])
L_OPEN, L_CLOSE = chr(0x3008), chr(0x3009)
assert f'U+{ord(V):05X}' == T['vendor'] == 'U+F7D39' and T['page'] == 3065 and T['name'] == 'p3065'
assert not [c for c in Path(__file__).read_text(encoding='utf-8') if ord(c) > 0xFFFF]
CHANGELOG, EV_INDEX = REPO / 'docs/font-changelog.md', REPO / 'docs/research/evidence/README.md'
CL_OLD = '；**未补录**：按规范 §3.1 停止，字体、注册表、缓存戳、草稿都没动，采用现成码位还是另开项目字位待用户决定（2026-12-07）。搜索记录在 [evidence/p3065/](research/evidence/p3065/)。'
EV_OLD_LABEL = '同形字搜索证据（**未补录**）：**@3065 '
EV_NEW_LABEL = '同形字搜索证据（**未补录·采用现成码位**）：**@3065 '
EV_OLD = '——按 §3.1 停止：字体、注册表、草稿都没动，**采用现成码位还是另开项目字位待用户决定**），证据在 [p3065/](p3065/)：'


def sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


def main():
    page, hist = REPO / T['gj'], REPO / T['history']
    raw = page.read_bytes()
    text = raw.decode('utf-8')
    lines = text.split('\n')
    where = [(i + 1, l.index(V) + 1) for i, l in enumerate(lines) if V in l]
    assert text.count(V) == 1 and len(where) == 1 and text.count(L_OPEN) == text.count(L_CLOSE) == 0, where
    line_no, col_no = where[0]
    assert line_no == 29 and T['headword'] in lines[line_no - 1] and lines[line_no - 1].index(T['headword']) == lines[line_no - 1].index(V) + 1, lines[line_no - 1]
    status = next(p.get('status') for p in json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))['pages'] if p['page'] == T['page'])
    states = H.replay(hist)
    events = [s['record'].get('event') or s['record']['k'] for s in states]
    assert states[-1]['text'] == text and states[-1]['record']['hash'] == sha(raw) and T['event_name'] not in events, ('the history does not end at the file, or this event\'s dry run was written after all', events[-3:])
    run = subprocess.run([sys.executable, '-I', str(REPO / 'datasets/kangxi-gold/scripts/edit_history.py'), '--pages', str(T['page'])], capture_output=True, text=True, cwd=str(REPO))
    assert run.returncode == 0, run.stdout[-300:] + run.stderr[-300:]
    with TTFont(str(FONTS / T['vendor_font']), lazy=True) as f:
        maps = T['vendor_cp'] in f.getBestCmap()
    assert maps
    registry = json.loads(REGISTRY.read_text(encoding='utf-8'))
    slot_entry = next(g for g in registry['glyphs'] if g['cp'] == 'E741')
    assert '@3209' in slot_entry['first_seen'] and not [g for g in registry['glyphs'] if '3065' in g.get('first_seen', '')], slot_entry['first_seen']
    tracked = subprocess.run(['git', 'ls-files', '--error-unmatch', T['gj']], cwd=str(REPO), capture_output=True).returncode == 0
    # ------------------------------------------------------------------ the record
    plan = load('annotation.json')
    assert plan['planned_choice']['code'] == T['vendor'] and 'applied' not in plan and plan['after_sha256'] != sha(raw)
    rec = dict(
        event=EVID.name, decision=dict(by='user', on=ON, text=f'「{USER_TEXT}」', choice=f"the vendor's code point {T['vendor']} in {T['vendor_font']} (the same-form glyph of the same-form search); no glyph written, no slot opened",
                                       slot_note='U+E741, the slot this event would have opened, went to the @3209 form on the same day (register row 54); the next free slot is U+E742'),
        page=dict(file=T['gj'], status=status, tracked_in_git=tracked, sha256=sha(raw), bytes=len(raw), vendor_code_points=text.count(V), line_1based=line_no, column_1based=col_no,
                  line_text=lines[line_no - 1], brackets_left=text.count(L_OPEN)),
        applied_by='the user, in the proofreading app (the page\'s own edit records; the chain ends at the file)', dry_run_of_this_event_written=False,
        history=dict(file=T['history'], records=len(states), events=events, replays_to_file=True,
                     edit_history_py=dict(command=f'python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages {T["page"]}', exit=run.returncode, output=run.stdout.strip()[-300:])),
        font=dict(**{T['vendor_font']: f'cmap maps {T["vendor"]}'}, fonts_of_the_app_stack_that_map_it=plan['planned_choice']['fonts_of_the_app_stack_that_map_it']),
        registry=dict(entry_of_the_slot=f'E741: {slot_entry["first_seen"]}', entries_naming_this_page=0),
        documents=['docs/font-changelog.md (the event\'s line under 已核验但未补录)', 'docs/research/evidence/README.md (the event\'s paragraph)'],
        note='nothing was written to any font, to the registry or to the cache stamps; the page and its history are the add workflow\'s files, not yet in git')
    rec_path = EVID / 'decision.json'
    was_there = rec_path.exists()
    if was_there:
        old = json.loads(rec_path.read_text(encoding='utf-8'))
        assert all(old[k] == rec[k] for k in rec), 'decision.json is there with another content: bring this script and the record to the same text by hand'
    rec_path.write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    # ------------------------------------------------------------------ annotation.json: the dry-run plan, marked superseded
    if 'decision' not in plan:
        plan['authorization_before_decision'] = plan['authorization']
        plan['authorization'] = f'用户 {ON}：「{USER_TEXT}」'
        plan['decision'] = dict(record='decision.json', choice=T['vendor'], written_by_this_event=False,
                                note='this plan was a dry run and was never written: the user replaced the form in the editor; the page now differs from after_sha256 (see decision.json)')
        (EVID / 'annotation.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    # ------------------------------------------------------------------ the two index lines
    cl_new = (f'；**未补录·采用现成码位**：按规范 §3.1 停止，字体、注册表、缓存戳都没动；**用户 {ON} 定采用 plane15 现成码位 {T["vendor"]}**，'
              f'并自己在编辑器里把 3065.gj 第 {line_no} 行的描述式换成了它（没开项目字位、没写字体；原拟的 U+E741 之后给了 @3209 的字）。'
              f'搜索记录与[决定记录](research/evidence/p3065/decision.json)在 [evidence/p3065/](research/evidence/p3065/)。')
    ev_new = (f'——按 §3.1 停止：字体、注册表都没动；**用户 {ON} 定采用现成码位 {T["vendor"]}**，并自己把 3065.gj 第 {line_no} 行的描述式换成了它'
              f'（没开项目字位、没写字体，见[决定记录](p3065/decision.json)）），证据在 [p3065/](p3065/)：')
    changed = []
    for path, pairs in ((CHANGELOG, [(CL_OLD, cl_new)]), (EV_INDEX, [(EV_OLD_LABEL, EV_NEW_LABEL), (EV_OLD, ev_new)])):
        was = text_ = path.read_text(encoding='utf-8')
        for old, new in pairs:
            if new in text_:
                assert text_.count(new) == 1 and old not in text_, (path.name, 'both the old and the new text are there')
            else:
                assert text_.count(old) == 1, (path.name, 'the pending text is not there exactly once', text_.count(old))
                text_ = text_.replace(old, new)
        if text_ != was:
            path.write_text(text_, encoding='utf-8')
            changed.append(path.relative_to(REPO).as_posix())
    links = [l for l in ('research/evidence/p3065/decision.json',) if not (REPO / 'docs' / l).exists()]
    assert not links, links
    print(f'@{T["page"]}: {T["vendor"]} once, line {line_no} column {col_no}; history {len(states)} records, ends at the file; planef maps it; '
          f'record {"confirmed" if was_there else "written"}; documents changed: {changed or "nothing (already entered)"}')


if __name__ == '__main__':
    main()
