"""Replace the 47 descriptive forms 〈…〉 on 44 draft pages with the characters they stand for — in the real annotations
(this is what the user asked for on 2026-12-07: 「正文更換字位，頁面上显示新字」).

    python3 apply_text.py --dry-run    patched copies → /tmp/dc-apply/gj-after/, a diff per page → <event>/gj/NNNN.diff,
                                       the plan → <event>/gj/plan.json; the real files are only read
    python3 apply_text.py --write      the real files (atomic replace), one history record per page with every replacement
                                       as an op (datasets/kangxi-gold/edit-history/NNNN.jsonl, format in its README), and
                                       <event>/annotation.json (before / after hash of every page, the replacements, the records)
    python3 apply_text.py --verify     replay every page's history with the dataset's own edit_history.py, compare the
                                       files with the plan, no placeholder left; the result goes into annotation.json,
                                       which also keeps what --write recorded (an early version of --verify overwrote
                                       it with the dry run's plan.json; the lost record was derived back from the
                                       history files and is marked `derived`)

The replacements come from the simulation (docs/research/evidence/2026-12-04-descriptive-chars-sim/gj/patch-index.json:
the user reviewed them there on 2026-12-04). Every one is re-read from the current file at the recorded position; a page
edited since is detected (the token is looked for elsewhere on the page, and that is recorded) instead of being patched at
a stale position. Before writing, every replacement character must be in the production fonts (plane0 for the PUA,
plane2 for the other replenished code points). Pages stay drafts: nothing is formatted, no status is changed, the
manifest is not touched."""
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

REPO = Path('/Users/jwj/workspace/guji-ocr')
EVID = REPO / 'docs/research/evidence/2026-12-07-descriptive-chars-copy'
ANN = REPO / 'datasets/kangxi-gold/annotations'
HIST = REPO / 'datasets/kangxi-gold/edit-history'
FONTS = REPO / 'apps/guji-preview-grid/public/fonts'
INDEX = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-sim/gj/patch-index.json'
SCRATCH = Path('/tmp/dc-apply/gj-after')
EVENT = 'script.descriptive-chars'
PAT = re.compile(r'〈[^〈〉\n]*〉')
sys.path.insert(0, str(REPO / 'datasets/kangxi-gold/scripts'))
import edit_history as H  # noqa: E402  (the dataset's own reader: utf16, text_hash, apply_ops, replay)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def u16len(s):
    return len(s.encode('utf-16-le')) // 2


def font_of(ch):
    cp = ord(ch)
    for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf'):
        if cp in CMAPS[name]:
            return name
    return None


CMAPS = {name: TTFont(str(FONTS / name), lazy=True).getBestCmap() for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')}


def plan_page(page, recs, text):
    """the patched text of one page and the ops that turn the current text into it (UTF-16 offsets, applied from the end)"""
    lines = text.split('\n')
    starts = [0]
    for ln in lines:
        starts.append(starts[-1] + len(ln) + 1)
    edits, relocated = [], []
    for r in recs:
        li, a, tok, new = r['line'] - 1, r['column'] - 1, r['before'], r['after']
        if not (0 <= li < len(lines) and lines[li][a:a + len(tok)] == tok):
            cands = [(i, m.start()) for i, ln in enumerate(lines) for m in PAT.finditer(ln) if m.group(0) == tok]
            if len(cands) != 1:
                raise SystemExit(f"@{page}: {tok} is not at the recorded position and not found once elsewhere; left untouched")
            li, a = cands[0]
            relocated.append(dict(token=tok, recorded=[r['line'], r['column']], now=[li + 1, a + 1]))
        edits.append((li, a, tok, new, r))
    new_lines = list(lines)
    for li, a, tok, new, r in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        new_lines[li] = new_lines[li][:a] + new + new_lines[li][a + len(tok):]
    new_text = '\n'.join(new_lines)
    ops = [dict(**{'from': u16len(text[:starts[li] + a])}, **{'to': u16len(text[:starts[li] + a + len(tok)])}, insert=new) for li, a, tok, new, r in edits]
    ops.sort(key=lambda op: op['from'], reverse=True)
    assert H.text_hash(H.apply_ops(H.utf16(text), ops)) == sha(new_text.encode('utf-8')), page
    left = [(i + 1, m.group(0)) for i, ln in enumerate(new_lines) for m in PAT.finditer(ln)]
    assert not left, (page, left)
    reps = sorted((dict(line=li + 1, column=a + 1, before=tok, after=new, codepoint=f'U+{ord(new):04X}', category=r['category'], ids=r.get('ids_print'),
                        context_after=new_lines[li][max(0, a - 10):a + len(new) + 10]) for li, a, tok, new, r in edits), key=lambda e: (e['line'], e['column']))
    return new_text, ops, reps, relocated


def atomic_write(path, data):
    tmp = path.with_name(f'{path.name}.tmp-{os.getpid()}')
    with open(tmp, 'wb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def main():
    mode = sys.argv[1]
    index = json.loads(INDEX.read_text())
    manifest = json.loads((REPO / 'datasets/kangxi-gold/manifest.json').read_text())
    status = {p['page']: p.get('status') for p in manifest['pages']}
    by_page = {}
    for r in index['replacements']:
        by_page.setdefault(r['page'], []).append(r)
    pages = sorted(by_page)
    need = {}
    for r in index['replacements']:
        need.setdefault(r['after'], font_of(r['after']))
    ann_path = EVID / 'annotation.json'
    if mode == '--dry-run':
        assert ann_path.exists() is False or json.loads(ann_path.read_text()).get('pages') == [], 'annotation.json already has the application record; a new dry run would make plan.json and annotation.json disagree'
        assert all(need.values()), {f'U+{ord(c):04X}': f for c, f in need.items() if f is None}
        SCRATCH.mkdir(parents=True, exist_ok=True)
        (EVID / 'gj').mkdir(parents=True, exist_ok=True)
        plan = dict(event=EVID.name, generated_at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), source_index=str(INDEX.relative_to(REPO)),
                    authorization='用户 2026-12-07：「2. 正文更換字位，頁面上显示新字」', event_name=EVENT,
                    glyph_font={f'U+{ord(c):04X}': f for c, f in need.items()}, pages=[])
        for page in pages:
            path = ANN / f'{page:04d}.gj'
            raw = path.read_bytes()
            text = raw.decode('utf-8')
            new_text, ops, reps, relocated = plan_page(page, by_page[page], text)
            new_raw = new_text.encode('utf-8')
            (SCRATCH / path.name).write_bytes(new_raw)
            diff = difflib.unified_diff(text.split('\n'), new_text.split('\n'), fromfile=f'annotations/{path.name}', tofile=f'after/{path.name}', lineterm='', n=1)
            (EVID / 'gj' / f'{page:04d}.diff').write_text('\n'.join(diff) + '\n', encoding='utf-8')
            hist = HIST / f'{page:04d}.jsonl'
            last = H.replay(hist)[-1]['record'] if hist.exists() else None
            sim = REPO / 'var/scratch/descriptive-chars-sim/annotations' / path.name
            plan['pages'].append(dict(page=page, file=str(path.relative_to(REPO)), status=status.get(page), before_sha256=sha(raw), after_sha256=sha(new_raw),
                                      bytes_before=len(raw), bytes_after=len(new_raw), chars_before=len(text), chars_after=len(new_text),
                                      replacements=reps, relocated=relocated, ops=ops,
                                      history=dict(file=str(hist.relative_to(REPO)), exists=hist.exists(), records=len(H.replay(hist)) if hist.exists() else 0,
                                                   last_hash=last.get('hash') if last else None, chain_matches_file=bool(last and last.get('hash') == sha(raw)))))
            print(f"@{page} {status.get(page)} {len(reps)} → {', '.join(r['before'] + '→' + r['codepoint'] for r in reps)} | history {'none' if not hist.exists() else ('ok' if last.get('hash') == sha(raw) else 'CHAIN≠FILE')}"
                  f"{' | same as simulation' if sim.exists() and sim.read_bytes() == new_raw else ' | DIFFERS FROM SIMULATION' if sim.exists() else ''}", flush=True)
        (EVID / 'gj' / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n')
        cats = {}
        for p in plan['pages']:
            for r in p['replacements']:
                cats[r['category']] = cats.get(r['category'], 0) + 1
        print(len(plan['pages']), 'pages', sum(len(p['replacements']) for p in plan['pages']), 'replacements', cats, '| relocated', sum(len(p['relocated']) for p in plan['pages']),
              '| pages without history', sum(1 for p in plan['pages'] if not p['history']['exists']), '| chain ≠ file', sum(1 for p in plan['pages'] if p['history']['exists'] and not p['history']['chain_matches_file']))
        return
    plan = json.loads((EVID / 'gj' / 'plan.json').read_text())
    # what --write recorded lives in annotation.json (the dry run's plan.json has none of it); an earlier --verify used to
    # write annotation.json from plan.json alone and lost it — it is then derived again from the history files below
    if mode == '--verify' and ann_path.exists():
        ann = json.loads(ann_path.read_text())
        if [q['page'] for q in ann['pages']] == [q['page'] for q in plan['pages']]:
            for q, r in zip(plan['pages'], ann['pages']):
                if 'applied' in r:
                    q['applied'] = r['applied']
    git = subprocess.run(['git', 'status', '--short', '--', 'datasets/kangxi-gold'], capture_output=True, text=True, cwd=str(REPO)).stdout
    dirty = {l[3:].strip('"') for l in git.splitlines()}
    untracked = {l[3:].strip('"') for l in git.splitlines() if l.startswith('??')}     # files git does not track (yet)
    if mode == '--write':
        assert all(need.values())
        for p in plan['pages']:
            page = p['page']
            path, hist = REPO / p['file'], REPO / p['history']['file']
            raw = path.read_bytes()
            text = raw.decode('utf-8')
            new_text, ops, reps, relocated = plan_page(page, by_page[page], text)
            if sha(raw) != p['before_sha256']:
                raise SystemExit(f"@{page}: the file changed since the dry run; stopped (nothing of this page written)")
            if status.get(page) != 'draft':
                raise SystemExit(f"@{page}: status is {status.get(page)!r}, not draft")
            now = int(time.time() * 1000)
            records = []
            last = H.replay(hist)[-1]['record'] if hist.exists() else None
            if not last or last.get('hash') != sha(raw):          # a chain starts from the text that is on disk (README of edit-history)
                records.append(dict(v=1, k='baseline', t=now, hash=sha(raw), text=text))
            records.append(dict(v=1, k='edit', t=now, event=EVENT, ops=ops, hash=sha(new_text.encode('utf-8'))))
            atomic_write(path, new_text.encode('utf-8'))
            hist.parent.mkdir(parents=True, exist_ok=True)
            with hist.open('a', encoding='utf-8') as f:
                for rec in records:
                    f.write(json.dumps(rec, ensure_ascii=False, separators=(',', ':')) + '\n')
            p['applied'] = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), records_appended=[r['k'] for r in records],
                                gj_untracked_in_git=p['file'] in untracked, history_untracked_in_git=p['history']['file'] in untracked)
            print(f"@{page} written; history +{len(records)} ({', '.join(r['k'] for r in records)})", flush=True)
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n')
        print('annotation.json written')
        return
    if mode == '--verify':
        bad = []
        for p in plan['pages']:
            path, hist = REPO / p['file'], REPO / p['history']['file']
            raw = path.read_bytes()
            states = H.replay(hist)
            if 'applied' not in p or 'derived' in p['applied']:     # lost by an earlier --verify: the script's own record in the history file has it
                i = max(i for i, s in enumerate(states) if s['record'].get('event') == EVENT)
                rec, prev = states[i]['record'], (states[i - 1]['record'] if i else None)
                p['applied'] = dict(at=datetime.fromtimestamp(rec['t'] / 1000, ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
                                    records_appended=(['baseline'] if prev and prev['k'] == 'baseline' and prev.get('t') == rec['t'] and prev['hash'] == p['before_sha256'] else []) + ['edit'],
                                    gj_untracked_in_git=p['file'] in untracked, history_untracked_in_git=p['history']['file'] in untracked,
                                    derived='从 edit-history 文件里的 script.descriptive-chars 记录推回（apply_text.py 早期的 --verify 用干跑的 plan.json 覆盖了 annotation.json，--write 记下的这一块丢失；时间＝该记录的 t，两个 untracked 标志是核对当时 git 的状态，每次核对都会重取）')
            ok = sha(raw) == p['after_sha256'] and states[-1]['record']['hash'] == sha(raw) and states[-1]['text'] == raw.decode('utf-8')
            left = [(i + 1, m.group(0)) for i, ln in enumerate(raw.decode('utf-8').split('\n')) for m in PAT.finditer(ln)]
            mine = [s for s in states if s['record'].get('event') == EVENT]
            ok_ops = bool(mine) and len(mine[-1]['record']['ops']) == len(p['replacements'])
            p['verification'] = dict(file_equals_plan=sha(raw) == p['after_sha256'], history_replays_to_file=states[-1]['record']['hash'] == sha(raw),
                                     placeholders_left=left, script_records=len(mine), ops_of_last_script_record=len(mine[-1]['record']['ops']) if mine else 0)
            if not (ok and not left and ok_ops):
                bad.append(p['page'])
            print(f"@{p['page']} {'ok' if ok and not left and ok_ops else 'FAIL'} history {len(states)} records, script record {len(mine[-1]['record']['ops']) if mine else 0} ops", flush=True)
        run = subprocess.run([sys.executable, '-I', str(REPO / 'datasets/kangxi-gold/scripts/edit_history.py'), '--pages', ','.join(str(p) for p in pages)], capture_output=True, text=True, cwd=str(REPO))
        plan['verification'] = dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'), failed_pages=bad,
                                    edit_history_py=dict(command="python3 -I datasets/kangxi-gold/scripts/edit_history.py --pages <44 pages>", exit=run.returncode, lines=len(run.stdout.splitlines())),
                                    all_passed=not bad and run.returncode == 0)
        ann_path.write_text(json.dumps(plan, ensure_ascii=False, indent=1) + '\n')
        print('edit_history.py exit', run.returncode, '| failed pages', bad)
        raise SystemExit(1 if bad or run.returncode else 0)


if __name__ == '__main__':
    main()
