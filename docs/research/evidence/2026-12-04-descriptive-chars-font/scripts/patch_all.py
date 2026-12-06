"""Run the two patch tools for every built target, in page order, and keep their output.

    python3 patch_all.py --dry-run     # tools only build temporary fonts and verify them; nothing is written
    python3 patch_all.py --write       # the formal write (backup, atomic replace, registry, machine log) for each target
Outputs: <event>/dry-run.jsonl and <event>/patch-results.jsonl — one record per target with the tool's own JSON line.
Stops at the first failure (a target already written is skipped by --write, so an interrupted run can be continued).
    python3 patch_all.py --dry-run --out <file> <target …>     # a subset, with its own output file: dry runs do not write
                                                            # anything shared, so several can run at once; --write cannot"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID  # noqa: E402
import specs  # noqa: E402

PY = sys.executable
PLANE0 = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
PLANE2 = 'apps/guji-preview-grid/public/fonts/guji-plane2.ttf'


def name_of(t):
    return t['name'] if t['cat'] == 'D' else 'u' + t['name']


def main():
    mode = 'dry-run' if '--dry-run' in sys.argv else 'write'
    only = {a for a in sys.argv[1:] if not a.startswith('--')}
    stamp = {PLANE0: '-'.join(f"{t['name']}-1" for t in TARGETS if t['cat'] == 'D' and t['name'] in specs.SPECS),
             PLANE2: '-'.join(f"u{t['name']}-1" for t in TARGETS if t['cat'] == 'C' and t['name'] in specs.SPECS)}
    out = Path(sys.argv[sys.argv.index('--out') + 1]) if '--out' in sys.argv else EVID / ('dry-run.jsonl' if mode == 'dry-run' else 'patch-results.jsonl')
    done = [json.loads(line)['name'] for line in out.read_text().splitlines()] if out.exists() else []
    n = 0
    for t in TARGETS:
        if t['name'] not in specs.SPECS or (only and t['name'] not in only) or t['name'] in done:
            continue
        source = f"tools/fonts/sources/{name_of(t)}-songti-v1.json"
        hexcp = t['code'][2:]
        if t['cat'] == 'D':
            cmd = [PY, 'tools/fonts/guji_pua_patch.py', '--cp', hexcp, '--dry-run'] if mode == 'dry-run' else \
                  [PY, 'tools/fonts/guji_pua_patch.py', '--cp', hexcp, '--cache-version', stamp[PLANE0]]
        else:
            cmd = [PY, 'tools/fonts/guji_std_patch.py', '--cp', hexcp, '--font', PLANE2, '--source', source, '--dry-run'] if mode == 'dry-run' else \
                  [PY, 'tools/fonts/guji_std_patch.py', '--cp', hexcp, '--font', PLANE2, '--source', source, '--cache-version', stamp[PLANE2]]
        r = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
        lines = [line for line in r.stdout.splitlines() if line.startswith('{')]
        rec = dict(name=t['name'], code=t['code'], ids=t['ids'], mode=mode, returncode=r.returncode, cmd=' '.join(cmd[1:]),
                   result=json.loads(lines[0]) if lines else None, tail=r.stdout.splitlines()[-1:] , stderr=r.stderr.strip()[-600:])
        with out.open('a') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        n += 1
        print(t['code'], 'ok' if r.returncode == 0 and rec['result'] else 'FAILED', (rec['result'] or {}).get('chamfer'), (rec['result'] or {}).get('chamfer_gate'), flush=True)
        if r.returncode != 0 or not rec['result']:
            print(r.stdout[-1500:], r.stderr[-1500:])
            raise SystemExit(f'{t["code"]} failed; stopped')
    print(n, 'targets', 'dry-run' if mode == 'dry-run' else 'written')


if __name__ == '__main__':
    main()
