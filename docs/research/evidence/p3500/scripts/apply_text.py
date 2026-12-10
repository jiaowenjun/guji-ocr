# -*- coding: utf-8 -*-
"""Replace the descriptive form 〈王任〉 on draft page 3500 with its code point U+2DE46, in the real annotation (the
apply_text.py of the 2026-12-07／08 events, for one page and one token). Nothing is written to any font: the small font
guji-plane2.ttf already maps the code point (audit.json).

    python3 apply_text.py --dry-run    the patched text → <event>/annotation.json (plan) and the diff → <event>/3500.diff;
                                       the real file is only read
    python3 apply_text.py --write      the real file (atomic replace) and one history record carrying the change
                                       (datasets/kangxi-gold/edit-history/3500.jsonl, format in its README: a baseline first
                                       if the chain does not end at the file); what was written goes into annotation.json
    python3 apply_text.py --verify     replay the history with the dataset's own edit_history.py, compare the file with the plan

The form (common.OCC) stands whole on one draft line — line 29, 「珵。毛氏曰：俗作〈王任〉，誤。」 — and the token (4 UTF-16
units) is replaced by the code point (2 UTF-16 units):
    珵。毛氏曰：俗作〈王任〉，誤。        →        珵。毛氏曰：俗作\\U0002DE46，誤。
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
from common import CH, EVID, EVENT_NAME, OCC, REPO, T, TARGET_FONT  # noqa: E402

ANN = REPO / 'datasets/kangxi-gold/annotations'
HIST = REPO / 'datasets/kangxi-gold/edit-history'
sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402  (the dataset's own reader: utf16, text_hash, apply_ops, replay)

PAGE = T['page']
PAT = '\u3008[^\u3008\u3009\n]*\u3009'           # 〈…〉 on one line — nothing of the kind may be left on the page
AUTHORIZATION = f"用户 2026-12-08：「處理3500頁草稿生僻字{T['token']}」（附草稿文字与原刻截图）；只换码位、不写字体"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u16len(s):
    return len(s.encode('utf-16-le')) // 2


def maps_the_code_point():
    with TTFont(str(REPO / 'apps/guji-preview-grid/public/fonts' / TARGET_FONT), lazy=True) as f:
        return T['cp'] in f.getBestCmap()


def plan_page(text, audit):
    """the patched text and the op that turns the current text into it; the token must be where the audit saw it"""
    lines = text.split('\n')
    assert text.count(CH) == 0 and text.count(T['token']) == 1 and text.count('\u3008') == text.count('\u3009') == len(OCC) == 1
    occ, seen = OCC[0], audit['draft']['occurrences'][0]
    i, col, tok = occ['line0'], occ['column0'], occ['text']
    assert (i + 1, col + 1) == (seen['line_1based'], seen['column_1based']) and not occ['spans_two_lines'], ((i + 1, col + 1), seen['line_1based'], seen['column_1based'])
    start = sum(len(ln) + 1 for ln in lines[:i]) + col
    assert text[start:start + len(tok)] == tok and len(tok) == len(tok.encode('utf-16-le')) // 2, text[start:start + len(tok)]
    ops = [dict(**{'from': u16len(text[:start])}, **{'to': u16len(text[:start + len(tok)])}, insert=occ['new'])]
    cur = text[:start] + occ['new'] + text[start + len(tok):]
    assert H.text_hash(H.apply_ops(H.utf16(text), ops)) == sha(cur.encode('utf-8')), PAGE
    new_lines = cur.split('\n')
    assert len(new_lines) == len(lines)                                       # the lines stay as many as they were
    assert T['site_para'].replace(T['token'], CH) in ''.join(new_lines[i - 1:i + 1]) and cur.count(CH) == 1 and '\u3008' not in cur and '\u3009' not in cur
    left = [(k + 1, m.group(0)) for k, ln in enumerate(new_lines) for m in re.finditer(PAT, ln)]
    assert not left, left
    rep = dict(n=1, line_1based=i + 1, column_1based=col + 1, before=tok, after=T['code'], codepoint=T['code'], ids=T['ids'], reading=occ['reading'],
               lines_before=[lines[i]], lines_after=[new_lines[i]])
    return cur, ops, [rep]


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
    if mode == '--dry-run':
        assert sha(raw) == audit['draft']['sha256'], 'the page changed since the audit: audit it again before replacing'
        assert status == 'draft' and maps_the_code_point(), (status,)
        new_text, ops, reps = plan_page(text, audit)
        new_raw = new_text.encode('utf-8')
        (EVID / f'{PAGE:04d}.diff').write_text('\n'.join(difflib.unified_diff(text.split('\n'), new_text.split('\n'), fromfile=f'annotations/{path.name}', tofile=f'after/{path.name}', lineterm='', n=2)) + '\n', encoding='utf-8')
        states = H.replay(hist)
        last = states[-1]['record'] if hist.exists() else None
        plan = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), page=PAGE, file=str(path.relative_to(REPO)), status=status,
                    authorization=AUTHORIZATION, event_name=EVENT_NAME, glyph_font={T['code']: TARGET_FONT}, font_written=False,
                    before_sha256=sha(raw), after_sha256=sha(new_raw), bytes_before=len(raw), bytes_after=len(new_raw), chars_before=len(text), chars_after=len(new_text),
                    replacements=reps, ops=ops, lines_kept='as they were: the form stands whole on one line',
                    history=dict(file=str(hist.relative_to(REPO)), exists=hist.exists(), records=len(states) if hist.exists() else 0,
                                 last_hash=last.get('hash') if last else None, chain_matches_file=bool(last and last.get('hash') == sha(raw)),
                                 last_events=[s['record'].get('event') or s['record']['k'] for s in states]))
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'@{PAGE} {status} {T["token"]} → {T["code"]} | history {plan["history"]["records"]} records, chain {"ok" if plan["history"]["chain_matches_file"] else "≠ file"}')
        print((EVID / f'{PAGE:04d}.diff').read_text(encoding='utf-8'))
        return
    plan = json.loads(ann_path.read_text(encoding='utf-8'))
    if mode == '--write':
        assert 'applied' not in plan, 'already applied'
        assert status == 'draft' and maps_the_code_point()
        if sha(raw) != plan['before_sha256'] or sha(raw) != audit['draft']['sha256']:
            raise SystemExit(f'@{PAGE}: the file changed since the dry run; stopped (nothing written)')
        new_text, ops, reps = plan_page(text, audit)
        new_raw = new_text.encode('utf-8')
        assert ops == plan['ops'] and reps == plan['replacements'] and sha(new_raw) == plan['after_sha256']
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
          and bool(mine) and mine[-1]['record']['ops'] == plan['ops'] and raw.decode('utf-8').count(CH) == 1 and '\u3008' not in raw.decode('utf-8'))
    run = subprocess.run([sys.executable, '-I', str(REPO / 'datasets/kangxi-gold/scripts/edit_history.py'), '--pages', str(PAGE)], capture_output=True, text=True, cwd=str(REPO))
    plan['verification'] = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), file_equals_plan=sha(raw) == plan['after_sha256'],
                                history_replays_to_file=states[-1]['record']['hash'] == sha(raw), records=len(states), script_records=len(mine),
                                ops_of_last_script_record=mine[-1]['record']['ops'] if mine else None, code_points_in_file=raw.decode('utf-8').count(CH), brackets_left=raw.decode('utf-8').count('\u3008'),
                                edit_history_py=dict(command=f'python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages {PAGE}', exit=run.returncode, output=run.stdout.strip()[-300:]),
                                all_passed=ok and run.returncode == 0)
    ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'@{PAGE} {"ok" if ok else "FAIL"} | history {len(states)} records, script record ops {len(mine[-1]["record"]["ops"]) if mine else None} | edit_history.py exit {run.returncode}: {run.stdout.strip()[-200:]}')
    raise SystemExit(0 if plan['verification']['all_passed'] else 1)


if __name__ == '__main__':
    main()
