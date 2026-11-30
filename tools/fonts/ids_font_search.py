#!/usr/bin/env python3
"""Durable A/B same-form search jobs for the IDS authoring workspace.

Search uses the existing full-font chamfer sweep. Rankings are cached by query,
font bytes and ruler implementation; reviews are never copied from the cache.
No production font, registry or annotation writes occur here.
"""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime
import fcntl
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import tempfile
import time
import zipfile
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import guji_font_sweep as sweep
from ids_font_compose import Composer, FONT_NAMES, ROOT, file_hash, write_package, validate_ids

SCHEMA = 'guji-ids-shape-search/1'
JOBS = ROOT/'var/font-authoring/search-jobs'
JOB_ID = re.compile(r'^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$')


def stamp():
    return datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds')


def atomic_json(path, value):
    path = Path(path)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False, prefix='.json-') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')
        temp = f.name
    os.replace(temp, path)


def read_json(path):
    return json.loads(Path(path).read_text())


def fonts_snapshot(root):
    directory = Path(root)/'apps/guji-preview-grid/public/fonts'
    return {name: file_hash(directory/name) for name in FONT_NAMES}


def assert_current(search, root=ROOT):
    if fonts_snapshot(root) != search['source_fonts']:
        raise ValueError('源字体已变化，本次证据已过期，请重新搜索')


def verified_search(job, root=ROOT):
    search = read_json(job/'search.json')
    evidence = read_json(job/'evidence.json')
    if evidence['search_sha256'] != file_hash(job/'search.json'):
        raise ValueError('搜索证据已被改动')
    for name, digest in evidence['files'].items():
        path = job/name
        if not path.resolve().is_relative_to(job.resolve()) or file_hash(path) != digest:
            raise ValueError('搜索图像或构字包已被改动')
    assert_current(search, root)
    return search


def read_reviews(job, search):
    if (job/'reviews.json').exists():
        reviews = read_json(job/'reviews.json')
        if reviews.get('search_sha256') != file_hash(job/'search.json'):
            raise ValueError('复核记录不属于当前搜索证据')
        return reviews
    return {'revision': 0, 'search_sha256': file_hash(job/'search.json'), 'decisions': {}}


def review_summary(search, reviews):
    expected = {c['key'] for c in search['candidates']}
    decisions = {k: v for k, v in reviews['decisions'].items() if k in expected}
    matches = [k for k, v in decisions.items() if v['decision'] == 'same']
    uncertain = [k for k, v in decisions.items() if v['decision'] == 'uncertain']
    remaining = len(expected)-len(decisions)
    state = ('same-form-found' if matches else 'incomplete' if remaining else
             'uncertain' if uncertain else 'not-found-in-reviewed-candidates')
    return {'state': state, 'reviewed': len(decisions), 'total': len(expected),
            'remaining': remaining, 'same': matches, 'uncertain': uncertain,
            'production_ready': False,
            'note': '发现同形字时停止新增补录，另行决定采用现成码位或项目字位；未发现仅限本次复核范围。'}


def png_data(path):
    return 'data:image/png;base64,'+base64.b64encode(Path(path).read_bytes()).decode('ascii')


def snapshot(job, root=ROOT):
    job = Path(job)
    status = read_json(job/'status.json')
    if status['state'] != 'complete':
        return {'job_id': job.name, **status}
    search = verified_search(job, root)
    reviews = read_reviews(job, search)
    display = json.loads(json.dumps(search))
    for item in display['queries'] + display['candidates']:
        item['image_url'] = png_data(job/item['image'])
    return {'job_id': job.name, **status, 'search': display,
            'reviews': reviews, 'summary': review_summary(search, reviews)}


def save_review(job, payload, root=ROOT):
    job = Path(job)
    if not isinstance(payload, dict) or set(payload) != {'revision', 'candidate', 'decision', 'note', 'reviewer'}:
        raise ValueError('复核请求字段不完整')
    if payload['decision'] not in ('same', 'different', 'uncertain'):
        raise ValueError('无效的复核结论')
    for key, limit in [('reviewer', 80), ('note', 1200)]:
        if not isinstance(payload[key], str) or not payload[key].strip() or len(payload[key]) > limit:
            raise ValueError('请填写复核人和部件对照说明')
    with (job/'.review.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        search = verified_search(job, root)
        if payload['candidate'] not in {c['key'] for c in search['candidates']}:
            raise ValueError('候选不属于本次搜索')
        reviews = read_reviews(job, search)
        if type(payload['revision']) is not int or payload['revision'] != reviews['revision']:
            raise ValueError('复核记录已由其他窗口更新，请刷新后重试')
        entry = {k: payload[k].strip() for k in ('decision', 'note', 'reviewer')}
        entry['at'] = stamp()
        reviews['decisions'][payload['candidate']] = entry
        reviews['revision'] += 1
        # Keep prior decisions recoverable; each change is an event, not a silent overwrite.
        reviews.setdefault('history', []).append({'candidate': payload['candidate'], 'revision': reviews['revision'], **entry})
        atomic_json(job/'reviews.json', reviews)
    return {'reviews': reviews, 'summary': review_summary(search, reviews)}


def prepare_queries(job, request, root):
    checkpoint = request.get('checkpoint')
    if checkpoint == 'A':
        if set(request) - {'checkpoint', 'ids', 'screenshot', 'donors'}:
            raise ValueError('未知的检查点 A 参数')
        ids = request.get('ids', '')
        if ids:
            validate_ids(ids)
        encoded = request.get('screenshot', '')
        if not isinstance(encoded, str) or len(encoded) > 6_000_000:
            raise ValueError('截图过大，最大约 4MB')
        try:
            raw = base64.b64decode(encoded, validate=True)
            with Image.open(BytesIO(raw)) as source:
                if source.format not in ('PNG', 'JPEG', 'WEBP') or source.width*source.height > 4_194_304:
                    raise ValueError('请提供不超过 4 百万像素的 PNG／JPEG／WebP 单字截图')
                image = sweep.flatten(source)
        except (OSError, ValueError) as exc:
            raise ValueError(f'截图不能读取：{exc}') from exc
        sweep.ink_mask(image)
        (job/'source-image.bin').write_bytes(raw)
        image.save(job/'scan.png')
        images = [sweep.image_query('scan', job/'scan.png')]
        donors = request.get('donors', '')
        if not isinstance(donors, str) or len(donors) > 8:
            raise ValueError('供体最多 8 个字符')
        fonts = [Path(root)/'apps/guji-preview-grid/public/fonts'/n for n in FONT_NAMES]
        for ch in dict.fromkeys(donors):
            if ch.isspace():
                continue
            validate_ids(ch)
            images.append(sweep.donor_query(ch, fonts))
        return ids, images, [fonts[-1]], 5, None
    if checkpoint == 'B':
        allowed = {'checkpoint', 'composition', 'expected_glyph', 'expected_fonts', 'candidate_generated_at', 'checkpoint_a', 'expected_scan_sha256'}
        if set(request) - allowed:
            raise ValueError('未知的检查点 B 参数')
        composer = Composer(root)
        result = composer.compose(request.get('composition'))
        if result['recipe']['approved_glyph']['compiled_sha256'] != request.get('expected_glyph'):
            raise ValueError('构字轮廓已变化，请重新生成后搜索')
        if result['source_fonts'] != request.get('expected_fonts'):
            raise ValueError('源字体已变化，请重新生成后搜索')
        write_package(result, job/'candidate')
        image = sweep.image_query('rough', job/'candidate/rough.png')
        return result['ids'], [image], [composer.font_dir/n for n in FONT_NAMES], 20, result
    raise ValueError('检查点必须为 A 或 B')


def sweep_cached(font_path, queries, top, cache_dir):
    ruler_files = [Path(sweep.__file__), ROOT/'tools/fonts/guji_pua_patch.py', Path(__file__)]
    fingerprint = {'font': file_hash(font_path), 'font_path': str(Path(font_path).resolve()), 'top': top,
                   'queries': [[q[0], sha256(q[1].tobytes()).hexdigest()] for q in queries],
                   'ruler': [file_hash(p) for p in ruler_files]}
    # Library changes can change rasterization/distance values too.
    import PIL, scipy, fontTools
    fingerprint['runtime'] = [PIL.__version__, scipy.__version__, np.__version__, fontTools.__version__]
    key = sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir/(key+'.json')
    if path.exists():
        cached = read_json(path)
        if cached['fingerprint'] == fingerprint:
            return cached['entry'], True
    entry, _ = sweep.sweep_font(font_path, queries, top)
    atomic_json(path, {'fingerprint': fingerprint, 'entry': entry})
    return entry, False


def linked_checkpoint_a(job, request, ids, fonts, root):
    link = request.get('checkpoint_a')
    if not link:
        return {'state': 'missing', 'note': '未关联构字前的检查点 A，本次 B 不能代替 A。'}
    if not isinstance(link, str) or not JOB_ID.fullmatch(link):
        raise ValueError('无效的检查点 A 标识')
    source = job.parent/link
    search = verified_search(source, root)
    # A screenshot-first job cannot know its IDS before A. Bind that case to the
    # exact uploaded bytes instead; an empty IDS alone never grants a match.
    image_bound = (not search['ids'] and request.get('expected_scan_sha256') == file_hash(source/'source-image.bin'))
    if search['checkpoint'] != 'A' or (search['ids'] != ids and not image_bound) or search['source_fonts'] != fonts:
        raise ValueError('检查点 A 的目标 IDS 或字体版本与当前候选不一致')
    generated = request.get('candidate_generated_at')
    try:
        if datetime.fromisoformat(search['finished_at']) > datetime.fromisoformat(generated):
            raise ValueError('检查点 A 晚于候选生成；请先完成 A，再重新生成粗组合')
    except (TypeError, KeyError):
        raise ValueError('候选缺少有效生成时间，请重新生成')
    reviews = read_reviews(source, search)
    summary = review_summary(search, reviews)
    if summary['same']:
        raise ValueError('检查点 A 已发现同形字，请先决定采用的码位，停止新增补录')
    return {'state': summary['state'], 'job_id': link, 'search_sha256': file_hash(source/'search.json'),
            'review_revision': reviews['revision'], 'summary': summary}


def run_job(job, root=ROOT, parallel=True):
    job = Path(job).resolve()
    request = read_json(job/'request.json')
    if not isinstance(request, dict):
        raise ValueError('搜索请求须为 JSON 对象')
    if (job/'search.json').exists():
        raise ValueError('此搜索已完成，请新建任务')
    started = time.monotonic()
    status = {'state': 'running', 'started_at': stamp(), 'completed_fonts': [], 'message': '准备查询图与字体基线'}
    atomic_json(job/'status.json', status)
    baseline = fonts_snapshot(root)
    ids, images, font_paths, top, composition = prepare_queries(job, request, root)
    linked = linked_checkpoint_a(job, request, ids, baseline, root) if request['checkpoint'] == 'B' else None
    records = [record for record, _ in images]
    queries = []
    assets = job/'images'
    assets.mkdir()
    for record, image in images:
        image_path = f'images/query-{record[0]}.png'
        sweep.fit(image).save(job/image_path)
        queries.append({'name': record[0], 'ink_box': record[2], 'source': record[3],
                        'normalized_sha256': sha256(record[1].tobytes()).hexdigest(), 'image': image_path})
    status.update({'message': '全量扫描映射字形', 'total_fonts': len(font_paths), 'checkpoint': request['checkpoint']})
    atomic_json(job/'status.json', status)
    entries, cache_hits = [], []
    cache = Path(root)/'var/font-authoring/search-cache'

    def collect(font_path, pair):
        entry, hit = pair
        entries.append(entry)
        if hit:
            cache_hits.append(font_path.name)
        status['completed_fonts'].append(font_path.name)
        atomic_json(job/'status.json', status)

    if parallel and len(font_paths) > 1:
        with ProcessPoolExecutor(max_workers=min(3, len(font_paths))) as pool:
            futures = {pool.submit(sweep_cached, p, records, top, cache): p for p in font_paths}
            for future in as_completed(futures):
                collect(futures[future], future.result())
    else:
        for path in font_paths:
            collect(path, sweep_cached(path, records, top, cache))
    entries.sort(key=lambda e: FONT_NAMES.index(e['font']))
    candidates = []
    for entry in entries:
        font_path = Path(root)/'apps/guji-preview-grid/public/fonts'/entry['font']
        face = ImageFont.truetype(str(font_path), sweep.FONT_PX*2)
        for query, rows in entry['top'].items():
            for rank, row in enumerate(rows, 1):
                key = f'{entry["font"]}:{query}:{row["cp"]}'
                image_path = f'images/{Path(entry["font"]).stem}-{row["cp"][2:]}.png'
                if not (job/image_path).exists():
                    image = Image.new('L', (880, 880), 255)
                    ImageDraw.Draw(image).text((88, 88), row['char'], font=face, fill=0)
                    sweep.fit(image).save(job/image_path)
                candidates.append({**row, 'key': key, 'font': entry['font'], 'query': query,
                                   'rank': rank, 'image': image_path})
    if fonts_snapshot(root) != baseline:
        raise ValueError('搜索期间源字体发生变化，结果作废，请重新搜索')
    search = {'schema': SCHEMA, 'checkpoint': request['checkpoint'], 'ids': ids,
              'started_at': status['started_at'], 'finished_at': stamp(), 'source_fonts': baseline,
              'ruler': 'guji_font_sweep: norm_ink128 + symmetric chamfer; cp >= U+2E80',
              'top_per_font_per_query': top, 'queries': queries, 'fonts': entries, 'candidates': candidates,
              'cache_hits': cache_hits, 'checkpoint_a': linked,
              'candidate_glyph_sha256': composition['recipe']['approved_glyph']['compiled_sha256'] if composition else None,
              'candidate_generated_at': request.get('candidate_generated_at'),
              'expected_scan_sha256': request.get('expected_scan_sha256'),
              'scope': '已映射非空字形；未映射字形、GSUB 与 format-14 仍需另查',
              'note': '排名不是身份结论。逐项放大对照；未发现仅限本次查询和复核范围。'}
    atomic_json(job/'search.json', search)
    files = {str(p.relative_to(job)): file_hash(p) for p in job.rglob('*')
             if p.is_file() and (p.parent == assets or 'candidate' in p.relative_to(job).parts or p.name in ('scan.png', 'source-image.bin'))}
    atomic_json(job/'evidence.json', {'search_sha256': file_hash(job/'search.json'), 'files': files})
    status.update({'state': 'complete', 'finished_at': search['finished_at'],
                   'seconds': round(time.monotonic()-started, 2), 'message': '搜索完成，待逐项复核'})
    atomic_json(job/'status.json', status)
    return status


def export_job(job, root=ROOT):
    job = Path(job)
    with (job/'.review.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        search = verified_search(job, root)
        reviews = read_reviews(job, search)
        summary = review_summary(search, reviews)
        files = {}
        for name in ('search.json', 'evidence.json'):
            files['search/'+name] = (job/name).read_bytes()
        files['search/reviews.json'] = json.dumps(reviews, ensure_ascii=False, indent=2).encode()
        for name in read_json(job/'evidence.json')['files']:
            archive_path = name if name.startswith('candidate/') else 'search/'+name
            files[archive_path] = (job/name).read_bytes()
        linked = search.get('checkpoint_a')
        a_status = {'state': 'missing'}
        if linked and linked.get('job_id'):
            a_job = job.parent/linked['job_id']
            a_search = verified_search(a_job, root)
            if file_hash(a_job/'search.json') != linked['search_sha256']:
                raise ValueError('关联 A 证据已变化')
            a_reviews = read_reviews(a_job, a_search)
            a_status = review_summary(a_search, a_reviews)
            files['checkpoint-A/search.json'] = (a_job/'search.json').read_bytes()
            files['checkpoint-A/reviews.json'] = json.dumps(a_reviews, ensure_ascii=False, indent=2).encode()
            for name in read_json(a_job/'evidence.json')['files']:
                files['checkpoint-A/'+name] = (a_job/name).read_bytes()
        status = {'checkpoint': search['checkpoint'], 'review': summary, 'checkpoint_a': a_status,
                  'production_ready': False, 'exported_at': stamp(),
                  'pending': ['编码身份及字形质量验收', '未映射字形／GSUB／format-14 检查', '正式发布与台账']}
        files['review-summary.json'] = json.dumps(status, ensure_ascii=False, indent=2).encode()
        files['README.md'] = (f'# 同形字搜索证据：{search["ids"]}\n\n'
            f'检查点 {search["checkpoint"]}；{summary["reviewed"]}/{summary["total"]} 项已复核。\n\n'
            f'结论状态：{summary["state"]}。排名不是身份结论。\n\n'
            '仅表示已搜索和已记录的复核范围，不证明不存在同形字，也不表示正式补录验收完成。\n'
            '发现同形字时，先决定采用现成码位或项目字位。生产字体未修改。\n').encode()
        files['evidence-manifest.json'] = json.dumps({name: sha256(data).hexdigest() for name, data in files.items()}, indent=2).encode()
        out = BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in files.items():
                z.writestr(name, data)
    return {'archive': base64.b64encode(out.getvalue()).decode('ascii'), 'summary': status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'status', 'review', 'export'))
    parser.add_argument('job', type=Path)
    parser.add_argument('--review', help='JSON decision with expected revision')
    args = parser.parse_args()
    try:
        if args.command == 'run':
            result = run_job(args.job)
        elif args.command == 'status':
            result = snapshot(args.job)
        elif args.command == 'review':
            result = save_review(args.job, json.loads(args.review))
        else:
            result = export_job(args.job)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
    except Exception as exc:
        if args.command == 'run' and args.job.is_dir():
            status_path = args.job/'status.json'
            current = read_json(status_path) if status_path.exists() else {}
            if current.get('state') != 'complete':
                atomic_json(status_path, {'state': 'failed', 'message': str(exc), 'finished_at': stamp()})
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
