"""Apply the audited token replacements while preserving .gj line breaks and history."""
import argparse
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[3]
DATASET = ROOT / 'datasets/kangxi-gold'
WORK = ROOT / 'var/scratch/all-draft-replenishment'
AUDIT = EVIDENCE.parent / '2026-12-08-all-draft-markers/inventory.json'
sys.path.insert(0, str(DATASET / 'scripts'))
from edit_history import apply_ops, replay, utf16

PLAN = json.loads((EVIDENCE / 'plan.json').read_text())
INVENTORY = json.loads(AUDIT.read_text())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def dump(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def statuses():
    return {r['page']: r['status'] for r in json.loads((DATASET / 'manifest.json').read_text())['pages']}


def target_rows():
    rows = {r['id']: r for r in INVENTORY['rows'] if 'id' in r}
    extra = INVENTORY['extra_matching_occurrence']
    rows['3354-first'] = dict(extra, id='3354-first', file='datasets/kangxi-gold/annotations/3354.gj',
                              column=extra['context'].index(extra['marker']) + 1)
    by_page = defaultdict(list)
    for id_, decision in PLAN.items():
        row = rows[id_] | decision
        by_page[row['page']].append(row)
    return by_page


def span(row, text, before_hash):
    marker = row['marker'].replace('\\n', '\n')
    if before_hash != INVENTORY['draft_sha256'][str(row['page'])]:
        if row['id'] != '3978-1' or text.count(row['context']) != 1:
            raise ValueError(f'@{row["page"]} source drift')
        start = text.index(row['context']) + row['context'].index(marker)
    else:
        start = sum(len(line) for line in text.splitlines(keepends=True)[:row['line'] - 1]) + row['column'] - 1
    if text[start:start + len(marker)] != marker:
        raise ValueError((row['id'], start, marker, text[start:start + len(marker)]))
    return start, marker


def prepare():
    prepared = []
    status = statuses()
    now = int(datetime.now().timestamp() * 1000)
    for page, rows in sorted(target_rows().items()):
        assert status[page] == 'draft'
        path = ROOT / rows[0]['file']
        source = path.read_bytes().decode()
        before = digest(source)
        assert source.startswith(f'@{page}\n') and '\r' not in source
        history = DATASET / 'edit-history' / f'{page}.jsonl'
        prior = history.read_bytes().decode() if history.exists() else ''
        states = replay(history) if prior else []
        changes = []
        for row in rows:
            start, old = span(row, source, before)
            char = chr(int(row['cp'], 16))
            # Keep the glyph on the line containing the first component of the description.
            initial_break = old.startswith('〈\n')
            insert = '\n' * initial_break + char + '\n' * (old.count('\n') - initial_break)
            changes.append((start, old, insert, row))
        operations = []
        substitutions = []
        for start, marker, insert, row in sorted(changes, reverse=True):
            left = len(utf16(source[:start])) // 2
            operations.append({'from': left, 'to': left + len(utf16(marker)) // 2, 'insert': insert})
            substitutions.append(dict(id=row['id'], line=source.count('\n', 0, start) + 1,
                                      cp='U+' + row['cp'], before=marker, after=insert))
        source_after = apply_ops(utf16(source), operations).decode('utf-16-le')
        assert source_after.count('\n') == source.count('\n')
        records = []
        if not states or states[-1]['text'] != source:
            records.append(dict(v=1, k='baseline', t=now, hash=before, text=source))
        after = digest(source_after)
        records.append(dict(v=1, k='edit', t=now, event='script.all-draft-replenishment', ops=operations, hash=after))
        prepared.append(dict(page=page, source=str(path.relative_to(ROOT)), history=str(history.relative_to(ROOT)),
                             before_sha256=before, after_sha256=after, history_before_sha256=digest(prior),
                             replacements=list(reversed(substitutions)), records=records, text=source_after))
    assert len(prepared) == 18 and sum(len(r['replacements']) for r in prepared) == 22
    dump(WORK / 'repair-plan.json', prepared)


def installed_codepoints():
    mapped = set()
    for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf'):
        with TTFont(ROOT / 'apps/guji-preview-grid/public/fonts' / name, lazy=True) as font:
            mapped.update(font.getBestCmap())
    return mapped


def checked_paths(row, status):
    path, history = (ROOT / row[key] for key in ('source', 'history'))
    prior = history.read_bytes().decode() if history.exists() else ''
    assert status[row['page']] == 'draft'
    assert digest(path.read_bytes().decode()) == row['before_sha256'], path
    assert digest(prior) == row['history_before_sha256'] and (not prior or prior.endswith('\n')), history
    return path, history


def publish():
    prepared = json.loads((WORK / 'repair-plan.json').read_text())
    status, mapped = statuses(), installed_codepoints()
    for row in prepared:
        checked_paths(row, status)
        assert all(int(edit['cp'][2:], 16) in mapped for edit in row['replacements'])
    for row in prepared:
        path, history = checked_paths(row, statuses())
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name + '.', delete=False) as stream:
            temp = Path(stream.name)
            stream.write(row.pop('text').encode())
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.chmod(temp, path.stat().st_mode & 0o777)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        with history.open('a', encoding='utf-8') as stream:
            for record in row['records']:
                stream.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
                record.pop('text', None)
            stream.flush()
            os.fsync(stream.fileno())
        assert replay(history)[-1]['text'] == path.read_bytes().decode()
        row['history_after_sha256'] = digest(history.read_bytes().decode())
        print(f'@{row["page"]} ' + ', '.join(edit['cp'] for edit in row['replacements']), flush=True)
    dump(EVIDENCE / 'annotation.json', dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
                                            pages=prepared))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare', 'publish'])
    {'prepare': prepare, 'publish': publish}[parser.parse_args().action]()
