# -*- coding: utf-8 -*-
"""Replace the descriptive form 〈氏⏎攵〉 on draft page 3010 with U+E740, in the real annotation (the 2026-12-07 copy event's
apply_text.py, for one page and a token that spans two lines).

    python3 apply_text.py --dry-run    the patched text → <event>/annotation.json (plan) and the diff → <event>/3010.diff;
                                       the real file is only read
    python3 apply_text.py --write      the real file (atomic replace) and one history record for the change
                                       (datasets/kangxi-gold/edit-history/3010.jsonl, format in its README: a baseline first
                                       if the chain does not end at the file); what was written goes into annotation.json
    python3 apply_text.py --verify     replay the history with the dataset's own edit_history.py, compare the file with the plan

The station's line break is the print's column break (original 06_0068_L.jpg: the band's right minor column reads
【集韻】汶或从, its left minor column starts with the target cell), so the two lines stay two lines:
    【集韻】汶或从〈氏      →      【集韻】汶或从
    攵〉。詳汶字註。                \ue740。詳汶字註。
i.e. the token 〈氏⏎攵〉 (5 UTF-16 units) is replaced by ⏎ + U+E740. Merging the two lines into one was considered and
rejected: a .gj line is one column of the page (the assistant's reading of the print, 2026-12-07). The page stays a
draft; nothing is formatted and the manifest is not touched."""
import difflib
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, EVENT_NAME, REPO, T  # noqa: E402

ANN = REPO / 'datasets/kangxi-gold/annotations'
HIST = REPO / 'datasets/kangxi-gold/edit-history'
sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402  (the dataset's own reader: utf16, text_hash, apply_ops, replay)

PAGE = T['page']
NEW = '\n' + chr(T['cp'])
PAT = '\u3008[^\u3008\u3009\n]*\u3009'           # 〈…〉 on one line — nothing of the kind may be left on the page


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u16len(s):
    return len(s.encode('utf-16-le')) // 2


def plan_page(text, audit):
    """the patched text and the op that turns the current text into it; the token must be where the audit saw it"""
    lines = text.split('\n')
    hits = [i for i, ln in enumerate(lines) if ln.endswith(T['token'].split('\n')[0]) and i + 1 < len(lines) and lines[i + 1].startswith(T['token'].split('\n')[1])]
    if hits != [audit['draft']['token_line0']]:
        raise SystemExit(f'@{PAGE}: the token is on lines {hits}, not on line {audit["draft"]["token_line0"]} (0-based) as audited; left untouched')
    li = hits[0]
    start = sum(len(ln) + 1 for ln in lines[:li]) + lines[li].index(T['token'].split('\n')[0])
    assert text[start:start + len(T['token'])] == T['token'] and text.count(T['token']) == 1
    new_text = text[:start] + NEW + text[start + len(T['token']):]
    ops = [dict(**{'from': u16len(text[:start])}, **{'to': u16len(text[:start + len(T['token'])])}, insert=NEW)]
    assert H.text_hash(H.apply_ops(H.utf16(text), ops)) == sha(new_text.encode('utf-8')), PAGE
    new_lines = new_text.split('\n')
    assert new_lines[li] == T['site_para'].split('\u3008')[0] and new_lines[li + 1] == chr(T['cp']) + T['site_para'].split('\u3009')[1], (new_lines[li], new_lines[li + 1])
    assert len(new_lines) == len(lines)                                   # two lines stay two lines
    import re
    left = [(i + 1, m.group(0)) for i, ln in enumerate(new_lines) for m in re.finditer(PAT, ln)]
    assert not left, left
    return new_text, ops, dict(line_1based=li + 1, column_1based=lines[li].index('\u3008') + 1, before=T['token'], after=NEW,
                               before_display=T['token_one_line'] + ' (the station broke the line after 氏)', after_display=f'line break + {T["code"]}',
                               codepoint=T['code'], ids=T['ids'], lines_before=[lines[li], lines[li + 1]], lines_after=[new_lines[li], new_lines[li + 1]])


def atomic_write(path, data):
    tmp = path.with_name(f'{path.name}.tmp-{os.getpid()}')
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main():
    mode = sys.argv[1]
    assert mode in ('--dry-run', '--write', '--verify'), __doc__
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    path, hist = ANN / f'{PAGE:04d}.gj', HIST / f'{PAGE:04d}.jsonl'
    ann_path = EVID / 'annotation.json'
    raw = path.read_bytes()
    text = raw.decode('utf-8')
    status = next(p.get('status') for p in json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text(encoding='utf-8'))['pages'] if p['page'] == PAGE)
    cmap = TTFont(str(REPO / 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'), lazy=True).getBestCmap()
    if mode == '--dry-run':
        assert sha(raw) == audit['draft']['sha256'], 'the page changed since the audit: audit it again before replacing'
        assert status == 'draft' and T['cp'] in cmap, (status, T['cp'] in cmap)
        new_text, ops, rep = plan_page(text, audit)
        new_raw = new_text.encode('utf-8')
        (EVID / f'{PAGE:04d}.diff').write_text('\n'.join(difflib.unified_diff(text.split('\n'), new_text.split('\n'), fromfile=f'annotations/{path.name}', tofile=f'after/{path.name}', lineterm='', n=2)) + '\n', encoding='utf-8')
        states = H.replay(hist)
        last = states[-1]['record'] if hist.exists() else None
        plan = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), page=PAGE, file=str(path.relative_to(REPO)), status=status,
                    authorization='用户 2026-12-07：「处理3010页草稿生僻字〈氏攵〉」（附原刻截图）', event_name=EVENT_NAME, glyph_font={T['code']: 'guji-plane0.ttf'},
                    before_sha256=sha(raw), after_sha256=sha(new_raw), bytes_before=len(raw), bytes_after=len(new_raw), chars_before=len(text), chars_after=len(new_text),
                    replacement=rep, ops=ops, lines_kept='two (the print has two columns here; see the module docstring)',
                    history=dict(file=str(hist.relative_to(REPO)), exists=hist.exists(), records=len(states) if hist.exists() else 0,
                                 last_hash=last.get('hash') if last else None, chain_matches_file=bool(last and last.get('hash') == sha(raw)),
                                 last_events=[s['record'].get('event') or s['record']['k'] for s in states]))
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'@{PAGE} {status} {T["token_one_line"]} → {T["code"]} | lines {rep["lines_before"]} → {rep["lines_after"]} | history {plan["history"]["records"]} records, chain {"ok" if plan["history"]["chain_matches_file"] else "≠ file"}')
        print((EVID / f'{PAGE:04d}.diff').read_text(encoding='utf-8'))
        return
    plan = json.loads(ann_path.read_text(encoding='utf-8'))
    if mode == '--write':
        assert 'applied' not in plan, 'already applied'
        assert status == 'draft' and T['cp'] in cmap
        if sha(raw) != plan['before_sha256'] or sha(raw) != audit['draft']['sha256']:
            raise SystemExit(f'@{PAGE}: the file changed since the dry run; stopped (nothing written)')
        new_text, ops, rep = plan_page(text, audit)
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
