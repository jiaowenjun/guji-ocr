"""Freeze, dry run and formal write of the three copies with tools/fonts/guji_std_patch.py, in page order.

    python3 patch_all.py --freeze      copy the package recipes to tools/fonts/sources/u<code>-songti-v1.json (refuses to overwrite a different file)
    python3 patch_all.py --dry-run     dry-run.jsonl — the writer's own output per target; writes nothing shared
    python3 patch_all.py --write       patch-results.jsonl — the formal write (backup, verify_addition, atomic replace, machine log), stops at the first failure
The cache stamp segment recorded with each write is the segment appended to the plane2 URL of index.css."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, EVID, REPO, SOURCES, TARGET_FONT  # noqa: E402

STAMP = '-'.join(f"{t['name']}-1" for t in COPIES)
FONT_REL = f'apps/guji-preview-grid/public/fonts/{TARGET_FONT}'


def run(mode):
    out = EVID / ('dry-run.jsonl' if mode == 'dry-run' else 'patch-results.jsonl')
    done = {r['code'] for r in (json.loads(l) for l in out.read_text().splitlines() if l.strip()) if r['returncode'] == 0} if out.exists() else set()
    for t in COPIES:
        if t['code'] in done:
            print(t['code'], 'already written, skipped', flush=True)
            continue
        recipe = REPO / t['recipe']
        assert recipe.read_bytes() == (EVID / 'packages' / t['key'] / 'recipe.json').read_bytes(), 'the frozen recipe differs from the package'
        cmd = ['python3', 'tools/fonts/guji_std_patch.py', '--cp', t['code'][2:].upper(), '--font', FONT_REL, '--source', t['recipe'], '--cache-version', STAMP]
        if mode == 'dry-run':
            cmd.append('--dry-run')
        p = subprocess.run(cmd, cwd=str(REPO), capture_output=True, text=True)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        result = None
        for l in lines:
            try:
                result = json.loads(l)
                break
            except json.JSONDecodeError:
                continue
        if result is not None:
            result['code'] = result.pop('cp')
        rec = dict(name=t['name'], code=t['code'], ids=t['ids'], page=t['page'], mode=mode, cmd=' '.join(cmd), returncode=p.returncode, result=result,
                   tail=lines[-2:], stderr=p.stderr.strip()[-2000:])
        with out.open('a') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        r = rec['result'] or {}
        print(t['code'], 'ok' if p.returncode == 0 else 'FAILED', r.get('chamfer'), r.get('chamfer_gate'), (r.get('sha256_after') or '')[:12], flush=True)
        if p.returncode != 0:
            print(p.stdout[-2000:], p.stderr[-2000:])
            raise SystemExit(f"{t['code']} failed; stopped")


def freeze():
    SOURCES.mkdir(parents=True, exist_ok=True)
    for t in COPIES:
        dst, src = REPO / t['recipe'], EVID / 'packages' / t['key'] / 'recipe.json'
        if dst.exists() and dst.read_bytes() != src.read_bytes():
            raise SystemExit(f'{dst} exists with other content; not overwritten')
        dst.write_bytes(src.read_bytes())
        print('frozen', t['recipe'])


if __name__ == '__main__':
    mode = sys.argv[1]
    freeze() if mode == '--freeze' else run(mode[2:])
