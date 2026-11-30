#!/usr/bin/env python3
"""Unattended screenshot -> IDS hypotheses -> native glyph -> complete trial font.

This local recognizer is a bounded template decoder, not a general OCR model.
It never fabricates human reviews or promotes geometric scores to identity proofs.
New glyphs enter a durable trial library; production fonts remain unchanged.
"""
from __future__ import annotations

import argparse
import base64
import fcntl
from hashlib import sha256
from io import BytesIO
import itertools
import json
import math
from pathlib import Path
import uuid
import zipfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

import guji_font_sweep as sweep
from guji_pua_patch import chamfer, norm_ink
from ids_font_compose import (Composer, FONT_NAMES, ROOT, SCRATCH_CP, file_hash,
                              scratch_font, stage_package, validate_ids, write_package)
from ids_font_search import atomic_json, fonts_snapshot, read_json, run_job, stamp, verified_search
from paths import repo_path

SCHEMA = 'guji-font-auto/1'
# These only decide whether to emit a trial font. They are deliberately not
# interpreted as calibrated semantic accuracy or a production publication gate.
MAX_TEMPLATE_DISTANCE = .5
MIN_TEMPLATE_MARGIN = .25
ATOMS = '一丨丶丿乙亅二亠人入八冂冖冫几凵刀力勹匕匚十卜卩厂厶又口囗土士夂夊夕大女子宀寸小尢尸屮山巛工己巾干幺广廴廾弋弓彐彡心戈戶手支攴文斗斤方无日曰月木欠止歹殳毋比毛氏气水火爪父爻爿片牙牛犬玄玉瓜瓦甘生用田疋疒癶白皮皿目矛矢石示禾穴立竹米糸缶网羊羽老而耒耳聿肉臣自至臼舌舟艮色艸虍虫血行衣西見角言谷豆豕豸貝赤走足身車辛辰辵邑酉釆里金長門阜隶隹雨青非面革韋韭音頁風飛食首香馬骨高髟鬥鬯鬲鬼魚鳥鹵鹿麥麻黃黍黑黹黽鼎鼓鼠鼻齊齒龍龜龠氵扌亻忄艹丷丁司亨'


def image_digest(image):
    image = sweep.flatten(image)
    return sha256(str(image.size).encode()+image.tobytes()).hexdigest()


def cropped(mask):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        raise ValueError('图片没有可识别墨迹')
    return mask[ys.min():ys.max()+1, xs.min():xs.max()+1]


def render_outline(outline):
    data = scratch_font({'outline': outline})
    image = Image.new('L', (440, 440), 255)
    ImageDraw.Draw(image).text((44, 44), chr(SCRATCH_CP), font=ImageFont.truetype(BytesIO(data), 220), fill=0)
    return image


class LocalRecognizer:
    """Reuse exact archived sources; otherwise beam-search known native parts.

    Every pixel is retained. Whitespace and low-ink projection cuts are only
    hypotheses, with a crossing penalty; no stroke is deleted or "repaired".
    """
    def __init__(self, composer):
        self.composer = composer
        self.templates = []
        self.source_references = []
        reg = read_json(composer.root/'apps/guji-preview-grid/src/pua-registry.json')
        self.registry = {e['cp'].lower(): e for e in reg['glyphs']}

    def references(self, image):
        wanted = image_digest(image)
        matches = []
        for key, (source, recipe) in self.composer.recipes.items():
            ids = recipe.get('descriptive_ids')
            if not ids:
                continue
            paths = {recipe.get('scan_source'), self.registry.get(key, {}).get('verify_image')}
            for relative in sorted(p for p in paths if isinstance(p, str)):
                path = repo_path(relative, self.composer.root)
                if path.suffix.lower() not in ('.png', '.jpg', '.jpeg', '.webp') or not path.is_file():
                    continue
                with Image.open(path) as original:
                    if image_digest(original) == wanted:
                        self.composer.validate_recipe(key)
                        matches.append({'ids': ids, 'request': {'ids': ids, 'use_recipe': True},
                            'origin': 'archived-source-replay', 'source': str(path.relative_to(self.composer.root)),
                            'source_sha256': file_hash(path), 'recipe': source,
                            'recipe_sha256': file_hash(self.composer.root/source), 'cp': key.upper(),
                            'note': '精确匹配历史图像；沿用既有选用构形，不是对任意新截图的识别准确率。'})
        return list({m['ids']: m for m in matches}.values())

    def build_templates(self):
        for option in self.composer.catalog:
            parts = self.composer.piece(option)
            outline = ''.join(p['path'] for p in parts)
            self.add_template(option['ids'], option['id'], option['role'], render_outline(outline))
        for char in dict.fromkeys(ATOMS):
            try:
                name, _, _ = self.composer.locate(char)
                image = sweep.render(ord(char), ImageFont.truetype(str(self.composer.font_dir/name), 220))
                self.add_template(char, f'whole-{ord(char):X}', 'any', image)
            except ValueError:
                continue

    def add_template(self, ids, choice, role, image):
        mask = cropped(np.asarray(image) < 128)
        norm = norm_ink(mask)
        self.templates.append({'ids': ids, 'choice': choice, 'role': role, 'mask': norm,
                               'distance': ndimage.distance_transform_edt(~norm),
                               'aspect': mask.shape[1]/mask.shape[0]})

    def decode(self, image, limit=8):
        exact = self.references(image)
        if exact:
            return {'method': 'archived-source-replay', 'hypotheses': exact,
                    'ambiguous': len(exact) != 1, 'general_ocr': False}
        self.build_templates()
        mask = cropped(np.asarray(sweep.flatten(image)) < 128)
        # Keep the search bounded for large scans, with no destructive denoising.
        scale = min(1, 256/max(mask.shape))
        if scale < 1:
            mask = np.asarray(Image.fromarray(mask).resize(
                (max(1, round(mask.shape[1]*scale)), max(1, round(mask.shape[0]*scale))), Image.Resampling.NEAREST))
        memo = {}

        def visit(piece, role, depth):
            piece = cropped(piece)
            key = (piece.shape, piece.tobytes(), role, depth)
            if key in memo:
                return memo[key]
            norm = norm_ink(piece)
            distance = ndimage.distance_transform_edt(~norm)
            ranked = []
            for t in self.templates:
                if t['role'] not in (role, 'any'):
                    continue
                fit = .5*(t['distance'][norm].mean()+distance[t['mask']].mean())
                fit += .15*abs(math.log((piece.shape[1]/piece.shape[0])/t['aspect']))
                ranked.append({'ids': t['ids'], 'fit': float(fit), 'choices': {'': t['choice']}, 'leaves': 1})
            ranked.sort(key=lambda r: (r['fit'], r['ids']))
            proposals = ranked[:3]
            if depth < 2:
                for axis, operator, roles in [(1, '⿰', ('left', 'right')), (0, '⿱', ('above', 'below'))]:
                    projection = piece.sum(axis=1-axis)
                    empty = np.flatnonzero(projection == 0)
                    runs = np.split(empty, np.flatnonzero(np.diff(empty) > 1)+1)
                    cuts = [int(r[len(r)//2]) for r in runs if len(r) and .15*len(projection) < r[len(r)//2] < .85*len(projection)]
                    # Woodblock strokes frequently touch across the component
                    # boundary. Search a few low-ink cuts too, without discarding
                    # their crossing pixels or treating the cut as ground truth.
                    low, high = max(1, round(.2*len(projection))), round(.8*len(projection))
                    for cut in sorted(range(low, high), key=lambda c: (projection[c], abs(c/len(projection)-.5))):
                        if all(abs(cut-existing) >= .16*len(projection) for existing in cuts):
                            cuts.append(cut)
                        if len(cuts) >= 3:
                            break
                    for cut in sorted(cuts, key=lambda c: (projection[c], abs(c/len(projection)-.5)))[:3]:
                        slices = (piece[:, :cut], piece[:, cut:]) if axis == 1 else (piece[:cut], piece[cut:])
                        if any(not p.any() for p in slices):
                            continue
                        children = [visit(p, roles[i], depth+1)[:2] for i, p in enumerate(slices)]
                        for left, right in itertools.product(*children):
                            count = left['leaves']+right['leaves']
                            choices = {f'.{i}{address}': option for i, child in enumerate((left, right))
                                       for address, option in child['choices'].items()}
                            proposals.append({'ids': operator+left['ids']+right['ids'],
                                'fit': (left['fit']*left['leaves']+right['fit']*right['leaves'])/count+.18+
                                       float(projection[cut])/piece.shape[1-axis],
                                'choices': choices, 'leaves': count})
            distinct = {}
            for item in sorted(proposals, key=lambda r: (r['fit'], r['ids'])):
                distinct.setdefault(item['ids'], item)
            memo[key] = list(distinct.values())[:limit]
            return memo[key]

        hypotheses = []
        for candidate in visit(mask, 'root', 0):
            # Whole glyph / native part choices use the same semantic addresses as Composer.
            choices = {'0'+address: value for address, value in candidate['choices'].items()}
            hypotheses.append({'ids': candidate['ids'], 'origin': 'local-template-beam',
                'component_distance': round(candidate['fit'], 4),
                'request': {'ids': candidate['ids'], 'use_recipe': True} if candidate['ids'] in self.composer.exact else
                           {'ids': candidate['ids'], 'use_recipe': False, 'choices': choices},
                'note': '有限原生部件库的几何候选，距离不是识别概率；未知部件和接笔构形可能不能识别。'})
        return {'method': 'local-template-beam', 'hypotheses': hypotheses,
                'template_count': len(self.templates), 'general_ocr': False}


def auto_review(search_job, root, expected_glyph=None):
    """Machine observations are separate from human reviews.json, never all-clear."""
    search = verified_search(search_job, root)
    fonts, records = {}, []
    from fontTools.ttLib import TTFont
    try:
        for candidate in search['candidates']:
            name = candidate['font']
            if name not in fonts:
                fonts[name] = TTFont(Path(root)/'apps/guji-preview-grid/public/fonts'/name, recalcTimestamp=False)
            font = fonts[name]
            glyph_name = font.getBestCmap()[int(candidate['cp'][2:], 16)]
            digest = sha256(font['glyf'][glyph_name].compile(font['glyf'])).hexdigest()
            records.append({'candidate': candidate['key'], 'cp': candidate['cp'], 'font': name,
                'rank': candidate['rank'], 'query': candidate['query'], 'distance': candidate['score'],
                'glyph_sha256': digest,
                'observation': 'exact-outline-match' if digest == expected_glyph else 'ranked-geometric-candidate',
                'semantic_identity_verified': False})
    finally:
        for font in fonts.values():
            font.close()
    result = {'actor': 'machine', 'method': 'ranking-and-compiled-outline-equality',
        'at': stamp(), 'search_sha256': file_hash(search_job/'search.json'), 'records': records,
        'human_reviewed': 0, 'absence_proven': False}
    atomic_json(search_job/'machine-review.json', result)
    return result


def reserve_trial_cp(root, glyph_hash, job_id):
    directory = Path(root)/'var/font-authoring'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory/'auto-library.json'
    with (directory/'.library.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        library = read_json(path) if path.exists() else {'schema': SCHEMA, 'entries': {}}
        from fontTools.ttLib import TTFont
        used, names = set(), set()
        for name in FONT_NAMES:
            with TTFont(Path(root)/'apps/guji-preview-grid/public/fonts'/name, lazy=True) as font:
                used.update(font.getBestCmap())
                names.update(font.getGlyphOrder())
        registered = {int(e['cp'], 16) for e in read_json(Path(root)/'apps/guji-preview-grid/src/pua-registry.json')['glyphs']}
        used.update(registered)
        previous = library['entries'].get(glyph_hash)
        if previous and int(previous['cp'], 16) not in used and f"uni{previous['cp']}" not in names:
            return int(previous['cp'], 16)
        used.update(int(e['cp'], 16) for e in library['entries'].values())
        start = max([0xE6FF, *[cp for cp in registered if 0xE700 <= cp <= 0xE7FF]])+1
        cp = next((cp for cp in range(start, 0xE800) if cp not in used and f'uni{cp:04X}' not in names), None)
        if cp is None:
            raise ValueError('候选字库的项目 PUA 已用尽')
        library['entries'][glyph_hash] = {'cp': f'{cp:04X}', 'job': job_id, 'at': stamp(),
                                        'scope': 'trial-font-only', 'production_written': False}
        atomic_json(path, library)
        return cp


def verify_renders(result):
    data = scratch_font(result)
    measurements = []
    for size in (16, 24, 32, 48):
        face = ImageFont.truetype(BytesIO(data), size)
        image = Image.new('L', (size*3, size*3), 255)
        ImageDraw.Draw(image).text((size, size//2), chr(SCRATCH_CP), font=face, fill=0)
        mask = np.asarray(image) < 128
        measurements.append({'size': size, 'ink_pixels': int(mask.sum()),
            'connected_components': int(ndimage.label(mask)[1]),
            'touches_canvas': bool(mask[0].any() or mask[-1].any() or mask[:, 0].any() or mask[:, -1].any())})
    if any(not m['ink_pixels'] or m['touches_canvas'] for m in measurements):
        raise ValueError('小字号渲染为空或超出画布')
    return {'renders': measurements, 'semantic_quality_verified': False,
            'note': '工程渲染检查通过，不等同于缺笔、误接笔或排印质量验收。'}


def build_archive(job):
    files = {str(p.relative_to(job)): file_hash(p) for p in job.rglob('*') if p.is_file()
             and p.name not in ('status.json', 'bundle.zip', 'bundle.tmp', 'manifest.json')
             and (p.name != 'request.json' or (p.parent != job and (p.parent/'manifest.json').is_file()))
             and not p.name.startswith('.')}
    # Include inner manifests too; only the root manifest is generated here.
    for p in job.glob('**/manifest.json'):
        if p.parent != job:
            files[str(p.relative_to(job))] = file_hash(p)
    atomic_json(job/'manifest.json', {'schema': SCHEMA, 'files': files})
    with zipfile.ZipFile(job/'bundle.tmp', 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            archive.write(job/name, name)
        archive.write(job/'manifest.json', 'manifest.json')
    (job/'bundle.tmp').replace(job/'bundle.zip')


def run_auto(job, root=ROOT, search_runner=run_job):
    job, root = Path(job), Path(root)
    if (job/'result.json').exists():
        raise ValueError('任务已完成，请新建任务')
    request = read_json(job/'request.json')
    if not isinstance(request, dict) or set(request)-{'screenshot', 'ids', 'donors'}:
        raise ValueError('自动流程只接受截图、可选 IDS 和供体')
    if not isinstance(request.get('ids', ''), str):
        raise ValueError('可选 IDS 必须是字符串')
    hint = request.get('ids', '').strip()
    if hint:
        validate_ids(hint)
    baseline = fonts_snapshot(root)
    progress = []

    def update(step, message):
        progress.append({'step': step, 'message': message, 'at': stamp()})
        atomic_json(job/'status.json', {'state': 'running', 'message': message, 'step': step, 'progress': progress})

    workspace = root/'var/font-authoring'
    workspace.mkdir(parents=True, exist_ok=True)
    with (workspace/'.auto.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            atomic_json(job/'status.json', {'state': 'queued', 'message': '等待上一自动字体任务完成，随后自动继续'})
            fcntl.flock(lock, fcntl.LOCK_EX)
        update('search-A', '自动执行构字前截图／供体查重')
        searches = job/'searches'; searches.mkdir()
        a = searches/str(uuid.uuid4()); a.mkdir()
        atomic_json(a/'request.json', {'checkpoint': 'A', 'ids': hint, 'screenshot': request.get('screenshot'), 'donors': request.get('donors', '')})
        search_runner(a, root=root)
        (job/'input.png').write_bytes((a/'scan.png').read_bytes())
        auto_review(a, root)
        update('recognize', '自动生成 IDS 候选并选择可重建的原生部件')
        composer = Composer(root)
        with Image.open(job/'input.png') as source:
            image = source.copy()
        recognition = {'method': 'provided-ids', 'general_ocr': False, 'hypotheses': [
            {'ids': hint, 'origin': 'provided-ids', 'request': {'ids': hint, 'use_recipe': True}}]} if hint else LocalRecognizer(composer).decode(image)
        norm = norm_ink(np.asarray(image) < 128)
        built, rejected = [], []
        for hypothesis in recognition['hypotheses']:
            try:
                result = composer.compose(hypothesis['request'])
                distance = float(chamfer(norm_ink(np.asarray(render_outline(result['outline'])) < 128), norm))
                built.append((distance, hypothesis, result))
            except (ValueError, KeyError) as exc:
                rejected.append({'ids': hypothesis['ids'], 'error': str(exc)})
        built.sort(key=lambda item: (item[0], item[1]['ids']))
        recognition['ranked'] = [{'ids': h['ids'], 'origin': h['origin'], 'render_distance': round(score, 4), 'request': h['request']}
                                 for score, h, _ in built]
        recognition['rejected'] = rejected
        margin = built[1][0]-built[0][0] if len(built)>1 else None
        source_replay = recognition['method'] == 'archived-source-replay' and len(recognition['hypotheses']) == 1
        template_gate = recognition['method'] == 'local-template-beam' and bool(built) and built[0][0] <= MAX_TEMPLATE_DISTANCE and (margin is None or margin >= MIN_TEMPLATE_MARGIN)
        acceptable = bool(built) and bool(hint or source_replay or template_gate)
        recognition['acceptance'] = {'trial_output_allowed': acceptable, 'production_publication_allowed': False,
            'max_template_distance': MAX_TEMPLATE_DISTANCE, 'min_template_margin': MIN_TEMPLATE_MARGIN,
            'observed_margin': margin, 'calibrated_probability': False,
            'basis': 'provided-ids' if hint else 'unique-archived-source' if source_replay else 'bounded-template-roundtrip'}
        atomic_json(job/'recognition.json', recognition)
        if not acceptable:
            for index, (_, _, proposed) in enumerate(built[:3], 1):
                write_package(proposed, job/'diagnostics'/f'candidate-{index}')
            final = {'schema': SCHEMA, 'outcome': 'abstained', 'message': '未找到足够接近的可重建候选；已保存诊断和查重证据。',
                     'production_written': False, 'source_fonts': baseline, 'recognition': recognition,
                     'reason': 'no-reconstructible-hypothesis' if not built else 'local-template-evidence-insufficient',
                     'input_sha256': file_hash(job/'input.png'), 'at': stamp()}
        else:
            score, hypothesis, result = built[0]
            write_package(result, job/'candidate')
            update('search-B', '自动执行粗组合的三字体查重与轮廓比对')
            b = searches/str(uuid.uuid4()); b.mkdir()
            atomic_json(b/'request.json', {'checkpoint': 'B', 'composition': result['request'],
                'expected_glyph': result['recipe']['approved_glyph']['compiled_sha256'], 'expected_fonts': result['source_fonts'],
                'candidate_generated_at': result['generated_at'], 'checkpoint_a': a.name,
                'expected_scan_sha256': file_hash(a/'source-image.bin')})
            search_runner(b, root=root)
            machine_review = auto_review(b, root, result['recipe']['approved_glyph']['compiled_sha256'])
            matches = [r for r in machine_review['records'] if r['observation'] == 'exact-outline-match']
            update('font-output', '检查小字号渲染并自动生成字体输出与记录')
            checks = verify_renders(result)
            known_replay = hypothesis['origin'] == 'archived-source-replay' and len(recognition['hypotheses']) == 1
            if matches:
                preferred = next((r for r in matches if r['cp'] == 'U+'+str(result.get('existing_cp'))), matches[0])
                cp, font = preferred['cp'], preferred['font']
                outcome = 'reused-existing'
                trial = None
            else:
                cp_num = reserve_trial_cp(root, result['recipe']['approved_glyph']['compiled_sha256'], job.name)
                trial = stage_package(job/'candidate', cp_num, job/'font', root=root)
                cp, font, outcome = f'U+{cp_num:04X}', 'guji-plane0.ttf', 'trial-font-created'
            final = {'schema': SCHEMA, 'outcome': outcome,
                'message': '已复用字体内相同轮廓，无须重复补字' if matches else '已自动生成含新字的完整小字试用字体',
                'ids': result['ids'], 'cp': cp, 'font': font, 'production_written': False,
                'identity_status': 'archived-source-replay' if known_replay else 'machine-proposed',
                'render_distance': round(score, 4), 'checks': checks, 'trial': trial,
                'existing_outline_matches': matches, 'searches': {'A': a.name, 'B': b.name},
                'source_fonts': baseline, 'recognition': recognition,
                'input_sha256': file_hash(job/'input.png'), 'at': stamp(),
                'limits': ['机器比对记录不冒充人工复核；相同轮廓不自动证明语义身份',
                           '新字仅写入完整试用字体；生产发布需要独立的结构／编码依据',
                           '本地识别限于已归档来源与有限部件库，未接入通用视觉模型']}
        if fonts_snapshot(root) != baseline:
            raise ValueError('源字体已变化，本次输出作废，请重新运行')
        atomic_json(job/'result.json', final)
        (job/'report.md').write_text(f'# 自动构字结果\n\n{final["message"]}\n\n'
            f'- 结果：{final["outcome"]}\n- IDS：{final.get("ids", "未确定")}\n- 字位：{final.get("cp", "未分配")}\n'
            '- 生产字体：未修改\n- 人工逐项复核：未执行\n\n'
            '本地模板给出可重建候选，不承诺任意截图识别准确。距离只作候选排序。'
            '新字完整字体位于 font/；复用字在现有字体内，candidate/preview.ttf 另供独立试用。'
            'searches/ 保存两次查重和明确标为机器生成的观察记录。\n')
        build_archive(job)
        atomic_json(job/'status.json', {'state': 'complete', 'step': 'complete', 'message': final['message'], 'progress': progress})
        return final


def snapshot(job):
    job = Path(job)
    status = read_json(job/'status.json')
    out = {'job_id': job.name, **status}
    if status['state'] == 'complete':
        result = read_json(job/'result.json')
        result['source_fonts_current'] = fonts_snapshot(ROOT) == result['source_fonts']
        out['result'] = result
        if (job/'candidate/glyph.svg').is_file():
            out['svg'] = (job/'candidate/glyph.svg').read_text()
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('run', 'status', 'image'))
    parser.add_argument('path', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--ids', default='')
    args = parser.parse_args()
    job = args.path
    try:
        if args.command == 'image':
            job = args.output or ROOT/'var/font-authoring/auto-jobs'/str(uuid.uuid4())
            job.mkdir(parents=True, exist_ok=False)
            atomic_json(job/'request.json', {'screenshot': base64.b64encode(args.path.read_bytes()).decode(), 'ids': args.ids})
        answer = snapshot(job) if args.command == 'status' else run_auto(job)
        print(json.dumps({'job': str(job), **answer}, ensure_ascii=False, allow_nan=False))
    except Exception as exc:
        if args.command != 'status' and job.is_dir():
            current = read_json(job/'status.json') if (job/'status.json').exists() else {}
            if current.get('state') != 'complete':
                atomic_json(job/'status.json', {'state': 'failed', 'message': str(exc), 'at': stamp()})
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
