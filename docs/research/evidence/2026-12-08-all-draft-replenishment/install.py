"""Trial or publish this batch with the existing small-font patchers."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[3]
WORK = ROOT / 'var/scratch/all-draft-replenishment'
AUDIT = EVIDENCE.parent / '2026-12-08-all-draft-markers/inventory.json'
APP = ROOT / 'apps/guji-preview-grid'
FONTS = APP / 'public/fonts'
REGISTRY = APP / 'src/pua-registry.json'
CSS = APP / 'src/index.css'
LOG = ROOT / 'var/unencoded/kangxi-unencoded/font-patches.jsonl'
REPORT = 'docs/research/2026-12-08-全庫未初校草稿生僻字補錄報告.md'
TARGETS = ('guji-plane0.ttf', 'guji-plane2.ttf')

sys.path.insert(0, str(ROOT / 'tools/fonts'))
import guji_pua_patch as pua
import guji_std_patch as standard

PLAN = json.loads((EVIDENCE / 'plan.json').read_text())
INVENTORY = json.loads(AUDIT.read_text())
ROWS = {row['id']: row for row in INVENTORY['rows'] if 'id' in row}


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()


def file_sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def recipe_path(code):
    lower = code.lower()
    stem = lower if lower.startswith('e') else 'u' + lower
    return ROOT / 'tools/fonts/sources' / f'{stem}-songti-v1.json'


def snapshot(path):
    with TTFont(path, lazy=True) as font:
        return dict(sha256=file_sha(path), bytes=path.stat().st_size,
                    cmap=len(font.getBestCmap()), glyph_order=len(font.getGlyphOrder()),
                    git_blob=hashlib.sha1(f'blob {path.stat().st_size}\0'.encode() + path.read_bytes()).hexdigest())


def baseline():
    fonts = {path: snapshot(ROOT / path) for path in INVENTORY['fonts']}
    for path, found in fonts.items():
        assert found['sha256'] == INVENTORY['fonts'][path]['sha256'], path
    files = {str(p.relative_to(ROOT)): file_sha(p) for p in (REGISTRY, CSS)}
    stamps = {}
    for name in TARGETS:
        current = re.search(rf'{re.escape(name)}\?v=([^"]+)"', CSS.read_text())[1]
        additions = '-'.join(
            recipe_path(row['cp']).name.split('-')[0] + '-1'
            for row in PLAN.values() if row.get('method') and (row['cp'].startswith('E') == (name == TARGETS[0]))
        )
        stamps[name] = [current, current + '-' + additions]
    return dict(fonts=fonts, files=files, stamps=stamps)


def seed_registry():
    registry = json.loads(REGISTRY.read_text())
    known = {g['cp'] for g in registry['glyphs']}
    for key, spec in PLAN.items():
        code = spec['cp']
        if not (code.startswith('E') and 'method' in spec):
            continue
        assert code not in known
        row = ROWS[key]
        recipe = recipe_path(code)
        data = json.loads(recipe.read_text())
        related = {row['headword']: '所屬條目字頭'} | spec.get('related_characters', {})
        for component in data['components']:
            if 'source_char' in component:
                related.setdefault(component['source_char'], '構形部件來源')
        registry['glyphs'].append(dict(
            cp=code, char=spec['shape'], description=data['description'],
            first_seen=f'kangxi-gold @{row["page"]} {row["headword"]}條',
            scheme='compose', version=0, source=str(recipe.relative_to(ROOT)),
            verify_image=str(recipe.with_name(recipe.name.replace('songti-v1.json', 'scan-mask.png')).relative_to(ROOT)),
            source_note=spec.get('shape_note', '以武英殿本原刻字格核定，構形來源見配方。'),
            fonts=[str((FONTS / TARGETS[0]).relative_to(ROOT))], usage='small-only',
            unicode_status=data['unicode_status'], related_characters=[
                dict(char=char, cp=f'{ord(char):X}', relation=relation) for char, relation in related.items()],
            shape_sweep=dict(audit=str((EVIDENCE / 'plan.json').relative_to(ROOT)), page=row['page']),
            report=REPORT, allocation_note='按本批原刻異體的頁序使用 U+E749–E753。'))
    return registry


def run_patcher(module, args):
    from contextlib import redirect_stdout
    from io import StringIO
    output = StringIO()
    sys.argv = [module.__name__, *args]
    with redirect_stdout(output):
        module.main()
    return json.loads(output.getvalue().splitlines()[0])


def trial():
    WORK.mkdir(parents=True, exist_ok=True)
    old = baseline()
    stage = WORK / 'trial'
    stage.mkdir(exist_ok=False)
    for name in TARGETS:
        shutil.copy2(FONTS / name, stage / name)
    registry = stage / REGISTRY.name
    registry.write_bytes(json_bytes(seed_registry()))
    repo_path = pua.repo_path

    def isolated_path(value):
        original = Path(repo_path(value))
        return stage / original.name if original.parent == FONTS and original.name in TARGETS else original

    pua.repo_path = standard.repo_path = isolated_path
    pua.REGISTRY = str(registry)
    pua.PATCH_LOG = standard.PATCH_LOG = str(stage / LOG.name)
    records = []
    for spec in PLAN.values():
        if 'method' not in spec:
            continue
        cp = spec['cp']
        is_pua = cp.startswith('E')
        name = TARGETS[0] if is_pua else TARGETS[1]
        module = pua if is_pua else standard
        args = ['--cp', cp, '--cache-version', old['stamps'][name][1]]
        if not is_pua:
            args += ['--font', str((FONTS / name).relative_to(ROOT)),
                     '--source', str(recipe_path(cp).relative_to(ROOT))]
        dry = run_patcher(module, [*args, '--dry-run'])
        result = run_patcher(module, args)
        assert result == dry, cp
        records.append(dict(result, cp='U+' + cp))
        print(cp, result['chamfer'], '/', result['chamfer_gate'], flush=True)
    after = {name: snapshot(stage / name) for name in TARGETS}
    (EVIDENCE / 'dry-run.json').write_bytes(json_bytes(dict(baseline=old, results=records, after=after)))


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.' + path.name + '.', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with temporary.open('wb') as stream:
            if isinstance(content, Path):
                with content.open('rb') as source:
                    shutil.copyfileobj(source, stream)
            else:
                stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def publish():
    stage = WORK / 'trial'
    dry = json.loads((EVIDENCE / 'dry-run.json').read_text())
    validated = json.loads((EVIDENCE / 'font-validation.json').read_text())
    browser = json.loads((EVIDENCE / 'browser.json').read_text())
    assert all(row['pass'] for row in browser['rows']) and len(browser['rows']) == len(dry['results'])
    assert baseline() == dry['baseline']
    for name, after in dry['after'].items():
        assert snapshot(stage / name) == after
        assert validated['font_paths'][str((FONTS / name).relative_to(ROOT))]['after_sha256'] == after['sha256']
    record_path = EVIDENCE / 'patch-verification.json'
    assert not record_path.exists()
    backup_dir = LOG.parent / 'font-backups'
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_map = {}
    events = [json.loads(line) for line in (stage / LOG.name).read_text().splitlines()]
    assert len(events) == len(dry['results'])
    for event in events:
        for result in event.get('results', [event]):
            old = result['backup']
            src = ROOT / old
            dest = backup_dir / src.name
            if not dest.exists():
                shutil.copy2(src, dest)
            assert file_sha(dest) == result['sha256_before']
            result['backup'] = backup_map[old] = str(dest.relative_to(ROOT))
    registry = json.loads((stage / REGISTRY.name).read_text())
    for entry in registry['glyphs']:
        if entry['cp'] in {code['cp'][2:] for code in dry['results']}:
            for event in entry['history']:
                for result in event['results']:
                    result['backup'] = backup_map[result['backup']]
        if str((FONTS / TARGETS[0]).relative_to(ROOT)) in entry['fonts']:
            assert entry['sha256_after'][TARGETS[0]] == dry['after'][TARGETS[0]]['sha256']
    css = updated_css(CSS.read_text(), dry['baseline']['stamps'])
    changes = {FONTS / name: stage / name for name in TARGETS}
    changes.update({REGISTRY: json_bytes(registry), CSS: css.encode()})
    assert baseline() == dry['baseline']
    originals = {path: path.read_bytes() for path in changes}
    published = []
    try:
        for path, value in changes.items():
            atomic_write(path, value)
            published.append(path)
        with LOG.open('a', encoding='utf-8') as stream:
            for event in events:
                stream.write(json.dumps(event, ensure_ascii=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
    except BaseException:
        for path in reversed(published):
            atomic_write(path, originals[path])
        raise
    record_path.write_bytes(json_bytes(dict(at=datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds'),
                                            baseline=dry['baseline'], after=dry['after'], records=events)))


def updated_css(css, stamps):
    for name, (old, new) in stamps.items():
        previous = f'{name}?v={old}"'
        assert css.count(previous) == 1
        css = css.replace(previous, f'{name}?v={new}"')
    for family, note in (
        ('GujiPlane0', 'U+E749–E753，未初校草稿十一個原刻小字。'),
        ('GujiPlane2', 'U+32B95，@3396 狤條小字。'),
    ):
        declaration = f'    font-family: "{family}";\n'
        assert css.count(declaration) == 1
        css = css.replace(declaration, declaration + f'    /* {note} */\n')
    return css


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['trial', 'publish'])
    {'trial': trial, 'publish': publish}[parser.parse_args().action]()
