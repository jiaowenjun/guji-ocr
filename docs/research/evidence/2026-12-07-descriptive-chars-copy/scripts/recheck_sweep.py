"""Same-form search run again right before the write (the small fonts changed on 2026-12-05: 31 glyphs were added after the
checkpoints of 2026-12-04/05), for the three targets only. Queries: each target's print crop (as in checkpoint A) and its
first rough composition (as in checkpoint B); fonts: the three small fonts; top 10 per font and query.

    var/venvs/scan-grid/bin/python recheck_sweep.py
Outputs <event>/shape-sweep-recheck.json and sweep-plan-recheck.json."""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, DONOR, EVID, FONTS, SIM, SOURCES, REPO, SMALL  # noqa: E402

PY = REPO / 'var/venvs/scan-grid/bin/python'
queries, plan = [], dict(checkpoint='recheck before the copy (2026-12-07)', fonts=list(SMALL), top=10, queries={})
for t in COPIES:
    rough = SIM / 'packages' / t['key'] / 'rough.png'
    crop = SOURCES / f"{t['name']}-scan-original.png"
    assert rough.exists() and crop.exists(), (rough, crop)
    named = Path('/tmp/dc-apply/q') / f"{t['name']}-rough.png"      # the sweep tool keys queries by file stem: every rough.png is called "rough"
    named.parent.mkdir(parents=True, exist_ok=True)
    named.write_bytes(rough.read_bytes())
    queries += [crop, named]
    plan['queries'][t['name']] = dict(key=t['key'], ids=t['ids'], crop=str(crop.relative_to(REPO)), rough=str(rough.relative_to(REPO)),
                                      same_form={k: f"{v['font']} U+{v['cp']:X} ({v['distance']})" for k, v in DONOR.items() if k == t['code']})
cmd = [str(PY), str(REPO / 'tools/fonts/guji_font_sweep.py'), *[str(q) for q in queries], '--top', '10', '--jobs', '3',
       '--output', str(EVID / 'shape-sweep-recheck.json')]
(EVID / 'sweep-plan-recheck.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
subprocess.run(cmd, check=True, cwd=str(REPO))
res = json.loads((EVID / 'shape-sweep-recheck.json').read_text())
for f in res['fonts']:
    for q, rows in f['top'].items():
        print(f['font'], q, ' | '.join(f"{r['cp']} {r['score']}" for r in rows[:5]))
