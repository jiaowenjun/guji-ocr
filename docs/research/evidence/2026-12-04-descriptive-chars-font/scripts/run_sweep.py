"""Run the two same-form search checkpoints of the spec (docs/font-replenishment-spec.md §3.1) for all 34 targets in one
sweep each, with the sweep tool unchanged (every font is rendered once and scored against every query):

    python3 run_sweep.py A     planef only; queries = each target's print crop + every character the descriptions name
                              (a donor is passed once however many targets name it); top 5 per font and query
    python3 run_sweep.py B     the three small fonts; queries = the first rough composition of each target (the simulation's
                              packages, the user's designated starting point); top 20 per font and query
Outputs: <event>/shape-sweep-A.json / shape-sweep-B.json and <event>/sweep-plan-<A|B>.json (which query belongs to which
target, which donors were passed and which font rendered each). Review sheets are made afterwards by sweep_sheets.py.
A third argument "plan-only" rewrites the plan from targets.py without running the sweep (the plans carry the structure as
read at the time; they were rewritten this way after the fifth correction, @1708 ⿰丸弓, and checked against the sha256 of
every query in the sweep outputs).
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, EVID, SCRATCH, SIM, FONTS, REPO

PY = REPO / 'var/venvs/scan-grid/bin/python'
SMALL = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')


def main():
    which = sys.argv[1]
    # the packages hold the first rough compositions; the default is the simulation's evidence copy, a fresh run passes its own
    plan_only = len(sys.argv) > 2 and sys.argv[2] == 'plan-only'
    packages = Path(sys.argv[2]) if len(sys.argv) > 2 and not plan_only else SIM / 'packages'
    script = REPO / 'tools/fonts/guji_font_sweep.py'
    if which == 'A':
        from fontTools.ttLib import TTFont
        cmaps = {n: TTFont(str(FONTS / n), lazy=True).getBestCmap() for n in SMALL}
        donors, seen, missing = [], set(), {}
        for t in TARGETS:
            for ch in t['donors']:
                if ch in seen:
                    continue
                seen.add(ch)
                font = next((n for n in SMALL if ord(ch) in cmaps[n]), None)
                if font is None:
                    missing.setdefault(t['key'], []).append(ch)
                else:
                    donors.append((ch, font))
        query_dir = SCRATCH / 'qA'
        queries = sorted(query_dir.glob('*.png'))
        assert len(queries) == len(TARGETS), (len(queries), len(TARGETS))
        cmd = [str(PY), str(script), *[str(q) for q in queries], *[x for ch, _ in donors for x in ('--donor', ch)],
               '--top', '5', '--font', str(FONTS / 'guji-planef.ttf'), '--jobs', '1',
               '--output', str(EVID / 'shape-sweep-A.json')]
        plan = dict(checkpoint='A', font='guji-planef.ttf', top=5, queries={t['name']: dict(key=t['key'], ids=t['ids'], file=str((query_dir / f"{t['name']}.png").relative_to(SCRATCH)), donors=t['donors']) for t in TARGETS},
                    donors={f'donor-U+{ord(ch):04X}': dict(char=ch, rendered_from=font) for ch, font in donors},
                    donors_in_no_small_font=missing)
    elif which == 'B':
        query_dir = SCRATCH / 'qB'
        query_dir.mkdir(parents=True, exist_ok=True)
        queries = []
        for t in TARGETS:
            src = packages / t['key'] / 'rough.png'
            dst = query_dir / f"{t['name']}.png"
            dst.write_bytes(src.read_bytes())
            queries.append(dst)
        cmd = [str(PY), str(script), *[str(q) for q in queries], '--top', '20', '--jobs', '3',
               '--output', str(EVID / 'shape-sweep-B.json')]
        plan = dict(checkpoint='B', fonts=list(SMALL), top=20,
                    queries={t['name']: dict(key=t['key'], ids=t['ids'], file=str((query_dir / f"{t['name']}.png").relative_to(SCRATCH)), rough=str(packages / t['key'] / 'rough.png')) for t in TARGETS})
    else:
        raise SystemExit('A or B')
    (EVID / f'sweep-plan-{which}.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
    if plan_only:
        print('plan only:', len(queries), 'query images,', sum(1 for x in cmd if x == '--donor'), 'donors')
        return
    print(' '.join(cmd[:3]), '…', len(queries), 'query images,', len(cmd) and sum(1 for x in cmd if x == '--donor'), 'donors')
    subprocess.run(cmd, check=True, cwd=str(REPO))


if __name__ == '__main__':
    main()
