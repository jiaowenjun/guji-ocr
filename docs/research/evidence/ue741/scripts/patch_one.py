# -*- coding: utf-8 -*-
"""Run the patch tool for this event's one target and keep its output (the 2026-12-04 batch's patch_all.py, for a single glyph).

    var/venvs/scan-grid/bin/python patch_one.py --dry-run   # the tool only builds a temporary font and verifies it; nothing is written
    var/venvs/scan-grid/bin/python patch_one.py --write     # the formal write (backup, atomic replace, machine log); the registry entry
                                                        # goes from version 0 to 1, the cache stamp in index.css is changed afterwards
Outputs: <event>/dry-run.jsonl and <event>/patch-results.jsonl — one record with the tool's own JSON line. --write refuses to run a second
time once patch-results.jsonl holds a successful record (the font would then no longer be the pre-event file the record describes)."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, T  # noqa: E402

PY = sys.executable
HEXCP = f"{T['cp']:X}"


def main():
    mode = 'dry-run' if '--dry-run' in sys.argv else 'write'
    assert ('--dry-run' in sys.argv) != ('--write' in sys.argv), 'give exactly one of --dry-run / --write'
    out = EVID / ('dry-run.jsonl' if mode == 'dry-run' else 'patch-results.jsonl')
    cmd = [PY, 'tools/fonts/guji_pua_patch.py', '--cp', HEXCP] + (['--dry-run'] if mode == 'dry-run' else ['--cache-version', sys.argv[sys.argv.index('--stamp') + 1]])
    if mode == 'write':
        assert '--stamp' in sys.argv, '--write needs --stamp <plane0 cache stamp>'
        done = [json.loads(line) for line in out.read_text().splitlines()] if out.exists() else []
        assert not done, 'already written; the tool would not find the pre-event font'
        dry = [json.loads(line) for line in (EVID / 'dry-run.jsonl').read_text().splitlines()]
        assert dry and all(r['returncode'] == 0 and r['result'] for r in dry), 'the dry run has not passed'
        # the last dry run must describe the font that is on disk now and the glyph that is about to be written
        import hashlib
        assert dry[-1]['result']['sha256_before'] == hashlib.sha256((REPO / 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf').read_bytes()).hexdigest()
    r = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
    lines = [line for line in r.stdout.splitlines() if line.startswith('{')]
    rec = dict(name=T['name'], code=T['code'], ids=T['ids'], mode=mode, returncode=r.returncode, cmd=' '.join(cmd[1:]),
               result=json.loads(lines[0]) if lines else None, tail=r.stdout.splitlines()[-1:], stderr=r.stderr.strip()[-600:])
    with out.open('a') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print(T['code'], mode, 'ok' if r.returncode == 0 and rec['result'] else 'FAILED', (rec['result'] or {}).get('chamfer'), (rec['result'] or {}).get('chamfer_gate'), '->', out.name)
    if r.returncode != 0 or not rec['result']:
        print(r.stdout[-1500:], r.stderr[-1500:])
        raise SystemExit(f'{T["code"]} failed; stopped')


if __name__ == '__main__':
    main()
