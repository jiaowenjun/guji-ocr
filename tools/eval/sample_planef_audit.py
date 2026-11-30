#!/usr/bin/env python3
'''Blind, score-stratified plane F audit sample for human verification.

Draws a fixed-seed random sample from each Top-1 score band of the plane F predictions, copies the
source glyph images and writes a shuffled review sheet. Bands and scores stay out of the sheet so the
reviewer is not primed. Nothing here is written back to labels, the PUA map or training data.
'''
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import shutil

# (name, lower bound inclusive, upper bound exclusive) on the Top-1 rank_score.
BANDS = [('A', -0.056, None), ('B', -0.21, -0.056), ('C', -0.75, -0.21),
         ('D', -1.5, -0.75), ('E', None, -1.5)]


def band_of(score):
    for name, low, high in BANDS:
        if (low is None or score >= low) and (high is None or score < high):
            return name
    raise ValueError(score)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + chr(10) for r in rows), encoding='utf-8')


PAGE = '''<!doctype html>
<html lang='zh-CN'>
<head>
<meta charset='utf-8'>
<meta name='viewport' content='width=device-width, initial-scale=1'>
<title>Plane F 人工核验</title>
<style>
:root { color-scheme: light dark; --line: #8884; }
body { font: 14px system-ui, 'PingFang SC', sans-serif; margin: 0; }
header { position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; gap: 8px 20px; align-items: center; padding: 10px 20px; border-bottom: 1px solid var(--line); background: Canvas; }
header p { margin: 0; font-size: 12px; opacity: .75; flex-basis: 100%; }
main { max-width: 900px; margin: 0 auto; padding: 8px 20px 60px; }
article { display: grid; grid-template-columns: 140px 1fr; gap: 20px; padding: 16px 0; border-bottom: 1px solid var(--line); }
article img { width: 128px; height: 128px; background: #fff; border: 1px solid var(--line); object-fit: contain; }
.code { font: 12px ui-monospace, monospace; margin-top: 6px; }
label.opt { display: flex; gap: 8px; align-items: baseline; padding: 4px 0; cursor: pointer; }
label.opt span { font-size: 16px; overflow-wrap: anywhere; }
input.note { width: 100%; box-sizing: border-box; margin-top: 8px; padding: 6px 8px; font: inherit; }
button { font: inherit; padding: 6px 14px; cursor: pointer; }
</style>
</head>
<body>
<header>
<strong>Plane F 人工核验</strong><span id='progress'></span><button id='export'>导出判定 JSON</button>
<p>判定标准：以左图字形为准，不以字典为准。候选 IDS 正确描述了构件和位置即算对，按拆解式展开的等价写法（如 𠈇 = ⿰亻㐁）也算对。请选最靠前的正确候选。进度保存在本浏览器里，完成后点导出。</p>
</header>
<main id='list'></main>
<script id='data' type='application/json'>__DATA__</script>
<script>
const data = JSON.parse(document.getElementById('data').textContent);
const KEY = 'planef-audit-' + data.audit_id;
let state = {};
try { state = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { state = {}; }
function progress() {
  const done = Object.values(state).filter(x => x && x.verdict).length;
  document.getElementById('progress').textContent = done + ' / ' + data.samples.length;
}
function save() {
  try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* storage may be unavailable */ }
  progress();
}
const list = document.getElementById('list');
data.samples.forEach(sample => {
  const entry = state[sample.sample_id] || (state[sample.sample_id] = {verdict: null, note: ''});
  const article = document.createElement('article');
  const left = document.createElement('div');
  const img = document.createElement('img');
  img.src = sample.image; img.alt = sample.codepoint; img.loading = 'lazy';
  const code = document.createElement('div');
  code.className = 'code'; code.textContent = '#' + sample.review_index + ' ' + sample.codepoint;
  left.append(img, code);
  const right = document.createElement('div');
  const options = sample.candidates.map((c, i) => ['rank' + (i + 1), (i + 1) + '. ' + c.ids])
    .concat([['none', '五个候选都不对'], ['unsure', '无法判断']]);
  options.forEach(([value, text]) => {
    const label = document.createElement('label');
    label.className = 'opt';
    const input = document.createElement('input');
    input.type = 'radio'; input.name = sample.sample_id; input.value = value;
    input.checked = entry.verdict === value;
    input.onchange = () => { entry.verdict = value; save(); };
    const span = document.createElement('span');
    span.textContent = text;
    label.append(input, span);
    right.append(label);
  });
  const note = document.createElement('input');
  note.className = 'note'; note.type = 'text'; note.placeholder = '备注（可选）'; note.value = entry.note || '';
  note.oninput = () => { entry.note = note.value; save(); };
  right.append(note);
  article.append(left, right);
  list.append(article);
});
progress();
document.getElementById('export').onclick = () => {
  const out = data.samples.map(s => {
    const e = state[s.sample_id] || {};
    return {sample_id: s.sample_id, codepoint: s.codepoint, verdict: e.verdict || null, note: e.note || ''};
  });
  const blob = new Blob([JSON.stringify(out, null, 1)], {type: 'application/json'});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob); link.download = 'planef-audit-verdicts.json'; link.click();
};
</script>
</body>
</html>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--predictions', type=Path, required=True)
    parser.add_argument('--data', type=Path, required=True, help='frozen font dataset root that holds the images')
    parser.add_argument('--output', type=Path, required=True, help='new directory; existing ones are refused')
    parser.add_argument('--per-band', type=int, default=60)
    parser.add_argument('--seed', type=int, default=20261130)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit('Output exists: ' + str(args.output))
    rows = [json.loads(line) for line in args.predictions.read_text(encoding='utf-8').splitlines() if line.strip()]
    population = {name: [] for name, _, _ in BANDS}
    for row in rows:
        if row['status'] != 'proposed_unverified' or not row['candidates']:
            continue
        population[band_of(row['candidates'][0]['rank_score'])].append(row)
    rng = random.Random(args.seed)
    chosen = []
    for name, pool in population.items():
        pool = sorted(pool, key=lambda r: r['sample_id'])
        for row in rng.sample(pool, min(args.per_band, len(pool))):
            chosen.append((name, row))
    rng.shuffle(chosen)
    data_root = args.data.resolve()
    sources = []
    for name, row in chosen:
        source = (args.data / row['image']).resolve()
        if not source.is_relative_to(data_root) or digest(source) != row['image_sha256']:
            raise SystemExit('Unsafe image path or hash mismatch: ' + row['sample_id'])
        sources.append(source)
    args.output.mkdir(parents=True)
    (args.output / 'images').mkdir()
    samples = []
    for index, ((name, row), source) in enumerate(zip(chosen, sources), 1):
        image = 'images/' + row['codepoint'][2:] + '.png'
        shutil.copyfile(source, args.output / image)
        samples.append({'review_index': index, 'sample_id': row['sample_id'], 'codepoint': row['codepoint'],
                        'image': image, 'band': name,
                        'candidates': [{'ids': c['ids'], 'rank_score': c['rank_score']} for c in row['candidates']]})
    write_jsonl(args.output / 'samples.jsonl', samples)
    sheet = {'audit_id': args.output.name,
             'samples': [{'review_index': s['review_index'], 'sample_id': s['sample_id'],
                          'codepoint': s['codepoint'], 'image': s['image'],
                          'candidates': [{'ids': c['ids']} for c in s['candidates']]} for s in samples]}
    payload = json.dumps(sheet, ensure_ascii=False).replace('</', '<' + chr(92) + '/')
    (args.output / 'review.html').write_text(PAGE.replace('__DATA__', payload), encoding='utf-8')
    sampled = Counter(name for name, _ in chosen)
    manifest = {'schema': 'guji-planef-audit-sample/1', 'audit_id': args.output.name,
                'created_at': datetime.now(timezone.utc).isoformat(), 'seed': args.seed,
                'per_band': args.per_band,
                'bands': [{'name': n, 'min_score_inclusive': lo, 'max_score_exclusive': hi} for n, lo, hi in BANDS],
                'population': {n: len(v) for n, v in population.items()},
                'sampled': {n: sampled[n] for n in population},
                'predictions': str(args.predictions), 'predictions_sha256': digest(args.predictions),
                'status': 'unreviewed',
                'note': 'Blind review sheet; verdicts estimate per-band error on plane F and are never written back to labels, the PUA map or training data.'}
    (args.output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + chr(10), encoding='utf-8')
    print(json.dumps({'output': str(args.output), 'population': manifest['population'], 'sampled': manifest['sampled']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
