# -*- coding: utf-8 -*-
"""Replace the descriptive form 〈氵\U000262B4〉 (one line) on draft page 3065 by one character, in the real annotation. Which
character is the user's decision (spec §3.1: the same-form glyph of planef U+F7D39, or a project slot U+E741 that would
first have to be written) — so the code point is an argument and nothing is written without the authorization on record:

    python3 apply_text.py --dry-run --cp F7D39      the patched text → <event>/annotation.json (plan) and the diff →
                                                   <event>/3065.diff; the real file is only read (no authorization needed)
    python3 apply_text.py --write --cp F7D39 --authorization "<what the user decided, with the date>"
                                                   the real file (atomic replace) and one history record for the change
                                                   (datasets/kangxi-gold/edit-history/3065.jsonl, format in its README: a baseline
                                                   first if the chain does not end at the file); what was written goes into annotation.json
    python3 apply_text.py --verify                 replay the history with the dataset's own edit_history.py, compare the file with the plan
Derived from the 2026-12-07 events' apply_text.py (the copy event and ue740); here the token is on one line, so one
line stays one line:
    切，\U00020024音䎎。〈氵\U000262B4〉\U00023E75，      →      切，\U00020024音䎎。\\U000F7D39\U00023E75，
The page stays a draft; nothing is formatted and the manifest is not touched."""
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, EVENT_NAME, FONTS, REPO, SMALL, T  # noqa: E402

ANN = REPO / 'datasets/kangxi-gold/annotations'
HIST = REPO / 'datasets/kangxi-gold/edit-history'
sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402  (the dataset's own reader: utf16, text_hash, apply_ops, replay)

PAGE = T['page']
CHOICES = {'F7D39': dict(cp=T['vendor_cp'], font=T['vendor_font'], what='the vendor\'s code of the same-form glyph (planef), adopted — no glyph written'),
           'E741': dict(cp=T['slot_cp'], font='guji-plane0.ttf', what='a project slot, written first by a replenishment of its own')}
PAT = '\u3008[^\u3008\u3009\n]*\u3009'           # 〈…〉 on one line — nothing of the kind may be left on the page


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u16len(s):
    return len(s.encode('utf-16-le')) // 2


def plan_page(text, audit, new):
    """the patched text and the op that turns the current text into it; the token must be where the audit saw it"""
    lines = text.split('\n')
    hits = [i for i, ln in enumerate(lines) if T['token'] in ln]
    if hits != [audit['draft']['token_line0']]:
        raise SystemExit(f'@{PAGE}: the token is on lines {hits}, not on line {audit["draft"]["token_line0"]} (0-based) as audited; left untouched')
    li = hits[0]
    start = sum(len(ln) + 1 for ln in lines[:li]) + lines[li].index(T['token'])
    assert text[start:start + len(T['token'])] == T['token'] and text.count(T['token']) == 1
    new_text = text[:start] + new + text[start + len(T['token']):]
    ops = [dict(**{'from': u16len(text[:start])}, **{'to': u16len(text[:start + len(T['token'])])}, insert=new)]
    assert H.text_hash(H.apply_ops(H.utf16(text), ops)) == sha(new_text.encode('utf-8')), PAGE
    new_lines = new_text.split('\n')
    assert new_lines[li] == lines[li].replace(T['token'], new)
    # the two entry lines of the draft are the station's paragraph up to 水貌 (the last words are the next two cells)
    assert lines[li - 1] + lines[li] == T['site_para'].rsplit('\u6c34\u8c8c\u3002', 1)[0] and new_lines[li - 1] + new_lines[li] == T['site_para'].replace(T['token'], new).rsplit('\u6c34\u8c8c\u3002', 1)[0], (lines[li - 1] + lines[li])
    assert len(new_lines) == len(lines)                                   # one line stays one line
    left = [(i + 1, m.group(0)) for i, ln in enumerate(new_lines) for m in re.finditer(PAT, ln)]
    assert not left, left
    return new_text, ops, dict(line_1based=li + 1, column_1based=lines[li].index('\u3008') + 1, before=T['token'], after=new, codepoint=f'U+{ord(new):04X}', ids=T['ids'],
                               before_display=T['token_one_line'], after_display=f'U+{ord(new):04X}', lines_before=[lines[li]], lines_after=[new_lines[li]])


def atomic_write(path, data):
    tmp = path.with_name(f'{path.name}.tmp-{os.getpid()}')
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def in_app_fonts(cp):
    return [n for n in SMALL if cp in TTFont(str(FONTS / n), lazy=True).getBestCmap()]


def main():
    args = sys.argv[1:]
    mode = args[0]
    assert mode in ('--dry-run', '--write', '--verify'), __doc__
    rest = args[1:]
    cp_arg = rest[rest.index('--cp') + 1] if '--cp' in rest else None
    auth = rest[rest.index('--authorization') + 1] if '--authorization' in rest else None
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    path, hist = ANN / f'{PAGE:04d}.gj', HIST / f'{PAGE:04d}.jsonl'
    ann_path = EVID / 'annotation.json'
    raw = path.read_bytes()
    text = raw.decode('utf-8')
    status = next(p.get('status') for p in json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))['pages'] if p['page'] == PAGE)
    if mode == '--dry-run':
        assert cp_arg in CHOICES, 'name the code point: --cp F7D39 (the vendor\'s) or --cp E741 (a project slot)'
        choice = CHOICES[cp_arg]
        new = chr(choice['cp'])
        assert sha(raw) == audit['draft']['sha256'], 'the page changed since the audit: audit it again before replacing'
        assert status == 'draft', status
        new_text, ops, rep = plan_page(text, audit, new)
        new_raw = new_text.encode('utf-8')
        (EVID / f'{PAGE:04d}.diff').write_text('\n'.join(difflib.unified_diff(text.split('\n'), new_text.split('\n'), fromfile=f'annotations/{path.name}', tofile=f'after/{path.name}', lineterm='', n=2)) + '\n', encoding='utf-8')
        states = H.replay(hist)
        last = states[-1]['record'] if hist.exists() else None
        plan = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), page=PAGE, file=str(path.relative_to(REPO)), status=status,
                    authorization='pending: the user has not yet decided between the vendor\'s code and a project slot (spec §3.1)',
                    planned_choice=dict(code=rep['codepoint'], what=choice['what'], font_that_draws_it=choice['font'], fonts_of_the_app_stack_that_map_it=in_app_fonts(choice['cp'])),
                    event_name=EVENT_NAME,
                    before_sha256=sha(raw), after_sha256=sha(new_raw), bytes_before=len(raw), bytes_after=len(new_raw), chars_before=len(text), chars_after=len(new_text),
                    replacement=rep, ops=ops, lines_kept='one (the token is on one line)',
                    history=dict(file=str(hist.relative_to(REPO)), exists=hist.exists(), records=len(states) if hist.exists() else 0,
                                 last_hash=last.get('hash') if last else None, chain_matches_file=bool(last and last.get('hash') == sha(raw)),
                                 last_events=[s['record'].get('event') or s['record']['k'] for s in states]))
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'@{PAGE} {status} {T["token_one_line"]} → {rep["codepoint"]} | line {rep["line_1based"]} col {rep["column_1based"]} | mapped by {plan["planned_choice"]["fonts_of_the_app_stack_that_map_it"]} | history {plan["history"]["records"]} records, chain {"ok" if plan["history"]["chain_matches_file"] else "≠ file"}')
        print((EVID / f'{PAGE:04d}.diff').read_text(encoding='utf-8'))
        return
    plan = json.loads(ann_path.read_text(encoding='utf-8'))
    new = plan['replacement']['after']
    if mode == '--write':
        assert 'applied' not in plan, 'already applied'
        assert auth and len(auth) >= 12, 'nothing is written without the user\'s decision on record: --authorization "<what the user decided, with the date>"'
        assert cp_arg == f'{ord(new):04X}', 'name the planned code point: --cp ' + f'{ord(new):04X}'
        assert status == 'draft'
        if not in_app_fonts(ord(new)):
            raise SystemExit(f'@{PAGE}: U+{ord(new):04X} is mapped by none of the app\'s fonts ({", ".join(SMALL)}); stopped (nothing written)')
        if sha(raw) != plan['before_sha256'] or sha(raw) != audit['draft']['sha256']:
            raise SystemExit(f'@{PAGE}: the file changed since the dry run; stopped (nothing written)')
        new_text, ops, rep = plan_page(text, audit, new)
        new_raw = new_text.encode('utf-8')
        assert ops == plan['ops'] and sha(new_raw) == plan['after_sha256']
        now = int(time.time() * 1000)
        records = []
        last = H.replay(hist)[-1]['record'] if hist.exists() else None
        if not last or last.get('hash') != sha(raw):          # a chain starts from the text that is on disk (README of edit-history)
            records.append(dict(v=1, k='baseline', t=now, hash=sha(raw), text=text))
        records.append(dict(v=1, k='edit', t=now, event=EVENT_NAME, ops=ops, hash=sha(new_raw)))
        atomic_write(path, new_raw)
        with hist.open('a', encoding='utf-8') as f:
            for rec in records:
                f.write(json.dumps(rec, ensure_ascii=False, separators=(',', ':')) + '\n')
        git = subprocess.run(['git', 'status', '--short', '--', str(path), str(hist)], capture_output=True, text=True, cwd=str(REPO)).stdout
        plan['authorization'] = auth
        plan['applied'] = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), records_appended=[r['k'] for r in records],
                               git_status_at_write=[l[:2] for l in git.splitlines()],
                               note='the page and its history are the add workflow\'s files, not yet in git: they stay in the working tree with this change')
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'@{PAGE} written; history +{len(records)} ({", ".join(r["k"] for r in records)}) | git status of the two files: {plan["applied"]["git_status_at_write"]}')
        return
    # --verify
    states = H.replay(hist)
    mine = [s for s in states if s['record'].get('event') == EVENT_NAME]
    ok = ('applied' in plan and sha(raw) == plan['after_sha256'] and states[-1]['record']['hash'] == sha(raw) and states[-1]['text'] == raw.decode('utf-8')
          and bool(mine) and mine[-1]['record']['ops'] == plan['ops'] and T['token'] not in raw.decode('utf-8'))
    run = subprocess.run([sys.executable, '-I', str(REPO / 'datasets/kangxi-gold/scripts/edit_history.py'), '--pages', str(PAGE)], capture_output=True, text=True, cwd=str(REPO))
    plan['verification'] = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), file_equals_plan=sha(raw) == plan['after_sha256'],
                                history_replays_to_file=states[-1]['record']['hash'] == sha(raw), records=len(states), script_records=len(mine),
                                ops_of_last_script_record=mine[-1]['record']['ops'] if mine else None, token_left=T['token'] in raw.decode('utf-8'),
                                edit_history_py=dict(command=f'python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages {PAGE}', exit=run.returncode, output=run.stdout.strip()[-300:]),
                                all_passed=ok and run.returncode == 0)
    ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'@{PAGE} {"ok" if ok else "FAIL"} | history {len(states)} records, script record ops {json.dumps(mine[-1]["record"]["ops"], ensure_ascii=False) if mine else None} | edit_history.py exit {run.returncode}: {run.stdout.strip()[-200:]}')
    raise SystemExit(0 if plan['verification']['all_passed'] else 1)


if __name__ == '__main__':
    main()
