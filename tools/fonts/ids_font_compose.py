#!/usr/bin/env python3
"""IDS authoring: native components → reproducible recipe, SVG and scratch font.

All outputs are candidates. Production fonts and the PUA registry are read-only.
Use `build --ids ... --output ...`, or `stage PACKAGE --cp ... --output ...`
to exercise full-font insertion and preservation checks in an isolated directory.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import tempfile
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from fontTools.fontBuilder import FontBuilder
from fontTools.misc.transform import Transform
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dataset.build_ids_reference_dataset import parse_ids
from paths import repo_path
from guji_pua_patch import build_compose, verify_addition
from guji_songti_components import bbox, moved

ROOT = Path(__file__).resolve().parents[2]
FONT_DIR = ROOT / 'apps/guji-preview-grid/public/fonts'
SCHEMA = 'guji-ids-authoring/1'
FONT_NAMES = ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')
FACE = (48, -130, 976, 848)
SCRATCH_CP = 0xE000
SPLITS = {'⿰': ('left', 'right'), '⿱': ('above', 'below'),
          '⿲': ('left', 'middle', 'right'), '⿳': ('above', 'middle', 'below')}

# Explicit semantic labels for complete components already reviewed in recipes.
# Avoid guessing semantics from contour position or from prose in the registry.
SEEDS = [
    ('e705', '口', 'left', [0]), ('e705', '𠂹', 'right', [1]),
    ('e707', '貝', 'left', [0]), ('e707', '司', 'right', [1]),
    ('e708', '彳', 'left', [0]), ('e708', '𢾕', 'right', [1]),
    ('e709', '亻', 'left', [0]), ('e709', '亨', 'right', [1]),
    ('e710', '𠦝', 'left', [0]), ('e710', '一', 'right', [1]),
    ('e711', '亻', 'left', [0]), ('e711', '𠨟', 'right', [1]),
    ('e712', '亻', 'left', [0]), ('e712', '𫇮', 'right', [1]),
    ('e713', '忄', 'left', [0]), ('e713', '棠', 'right', [1]),
    ('e714', '谷', 'left', [0]), ('e714', '几', 'right', [1]),
    ('e715', '亻', 'left', [0]), ('e715', '𡿺', 'right', [1]),
    ('e716', '丷', 'above', [0]), ('e716', '丁', 'below', [1]),
    ('e717', '共', 'above', [0]), ('e717', '巾', 'below', [1]),
    ('e718', '革', 'left', [0]), ('e718', '鼻', 'right', [1]),
    ('e719', '⿱⺊冂', 'outside', [0]), ('e719', '文', 'inside', [1]),
    ('e71a', '⿱⺊日', 'above', [0]), ('e71a', '上', 'below', [1]),
    ('e71b', '𠀁', 'below', [1]), ('e71c', '卤', 'above', [0]),
    ('e71c', '𫶧', 'below', [1]), ('e71f', '咢', 'left', [0]),
    ('e71f', '卪', 'right', [1, 2]),
]


def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def json_write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def recording(path):
    pen = RecordingPen()
    parse_path(path, pen)
    if any(op == 'curveTo' for op, _ in pen.value):
        raise ValueError('当前配方只接受字体原生二次曲线，不接受未转换的三次曲线')
    return pen


def path_of(rec):
    pen = SVGPathPen(None)
    rec.replay(pen)
    return pen.getCommands()


def freeze(glyph, glyf):
    return {'number_of_contours': glyph.numberOfContours,
            'coordinates': [list(p) for p in glyph.coordinates],
            'end_points': list(glyph.endPtsOfContours), 'flags': list(glyph.flags),
            'instructions': list(glyph.program.getBytecode()),
            'compiled_sha256': sha256(glyph.compile(glyf)).hexdigest()}


def tree_string(node):
    if 'char' in node:
        return node['char']
    return node['operator'] + ''.join(tree_string(n) for n in node['children'])


def validate_ids(value):
    if not isinstance(value, str) or not value or len(value) > 96:
        raise ValueError('请输入 1–96 个字符的 IDS')
    if any(c.isspace() for c in value):
        raise ValueError('IDS 内不能包含空白')
    parsed = parse_ids(value)
    if parsed['status'] not in ('supported_tree', 'atomic_reference'):
        raise ValueError('IDS 不完整，或使用了暂不支持的运算符')

    def walk(n, depth=0):
        if depth > 12 or 'entity' in n:
            raise ValueError('构形过深或含未解析部件实体')
        if 'char' in n:
            cp = ord(n['char'])
            if cp < 0x2E80 or 0xD800 <= cp <= 0xDFFF or cp >= 0x10FFFE:
                raise ValueError('部件必须是可取轮廓的汉字、部首、笔画或私用区字符')
        else:
            for child in n['children']:
                walk(child, depth + 1)
    walk(parsed['tree'])
    return parsed['tree']


def finite_number(value, low, high, label):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError(f'{label}必须是有限数值')
    if not low <= value <= high:
        raise ValueError(f'{label}须在 {low}–{high} 之间')
    return float(value)


class Composer:
    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.font_dir = self.root / 'apps/guji-preview-grid/public/fonts'
        self.fonts = {}
        self.baselines = {}
        self.recipes = {}
        self.exact = {}
        self.catalog = []
        reg = json.loads((self.root / 'apps/guji-preview-grid/src/pua-registry.json').read_text())
        for entry in reg['glyphs']:
            source = entry.get('font_overrides', {}).get('guji-plane0.ttf', {}).get('source', entry['source'])
            source = str(repo_path(source, self.root).relative_to(self.root))
            recipe = json.loads((self.root / source).read_text())
            self.recipes[entry['cp'].lower()] = (source, recipe)
            if recipe.get('descriptive_ids'):
                self.exact.setdefault(recipe['descriptive_ids'], []).append(entry['cp'])
        std = self.root / 'tools/fonts/sources/u313bc-songti-v1.json'
        if std.exists():
            recipe = json.loads(std.read_text())
            self.recipes['313bc'] = (str(std.relative_to(self.root)), recipe)
            self.exact.setdefault(recipe['descriptive_ids'], []).append('313BC')
        for key, ids, role, indices in SEEDS:
            if key not in self.recipes:
                continue
            source, recipe = self.recipes[key]
            parts = [recipe['components'][i] for i in indices]
            self.catalog.append({'id': f'{key}-{role}', 'ids': ids, 'role': role,
                                 'source': source, 'recipe_key': key, 'indices': indices,
                                 'label': '＋'.join(dict.fromkeys(p['source_char'] for p in parts)) + ' · ' + parts[0]['role']})
        idx = self.root / 'apps/ids-font-tools/web/public/ids-unicode-index.json'
        self.index = json.loads(idx.read_text())['index'] if idx.exists() else {}
        pua = self.root / 'apps/ids-font-tools/web/public/guji-pua-ids.json'
        self.pua = json.loads(pua.read_text())['index'] if pua.exists() else {}
        self.validated_recipes = set()

    def font(self, name):
        if name not in FONT_NAMES:
            raise ValueError('仅支持三份项目小字字体')
        if name not in self.fonts:
            path = self.font_dir / name
            self.baselines[name] = file_hash(path)
            self.fonts[name] = TTFont(path, recalcTimestamp=False)
            if self.fonts[name]['head'].unitsPerEm != 1024:
                raise ValueError('当前构形器需要 1024 UPM 小字字体')
        return self.fonts[name]

    def unchanged(self):
        for name, digest in self.baselines.items():
            if file_hash(self.font_dir / name) != digest:
                raise ValueError('生成期间源字体发生变化，请重新生成')

    def locate(self, char):
        for name in FONT_NAMES:
            font = self.font(name)
            if ord(char) in font.getBestCmap():
                return name, font, font.getBestCmap()[ord(char)]
        raise ValueError(f'部件 {char}（U+{ord(char):X}）在小字字体中没有轮廓；请改用可用部件')

    def validate_recipe(self, key):
        source, recipe = self.recipes[key]
        font = self.font(recipe['font'])
        # Use the same digest checks as the production builder, with cached fonts.
        donors = [(recipe['font'], recipe['donor_glyph_sha256'])]
        donors += [(Path(d['font']).name, d['glyph_sha256']) for d in recipe.get('external_donors', [])]
        if key not in self.validated_recipes:
            for name, hashes in donors:
                f = self.font(name)
                for code, digest in hashes.items():
                    gn = f.getBestCmap().get(int(code, 16))
                    if gn is None or sha256(f['glyf'][gn].compile(f['glyf'])).hexdigest() != digest:
                        raise ValueError(f'{source} 的供体已变化，需重新审定')
            # External donors already verified above; don't reopen large fonts.
            check = {**recipe, 'external_donors': []}
            build_compose(font, check)
            self.validated_recipes.add(key)
        return recipe

    def identity(self, ids):
        codes = {cp for cp, _ in self.index.get(ids, [])}
        codes.update(self.pua.get(ids, []))
        codes.update(self.exact.get(ids, []))
        if len(ids) == 1:
            codes.add(f'{ord(ids):X}')
        candidates = []
        for cp in sorted(codes, key=lambda c: int(c, 16)):
            number = int(cp, 16)
            names = [name for name in FONT_NAMES if number in self.font(name).getBestCmap()]
            candidates.append({'cp': f'{number:X}', 'char': chr(number), 'fonts': names,
                               'project_recipe': f'{number:x}' in self.recipes})
        return {'candidates': candidates, 'shape_search': 'pending',
                'note': 'IDS 索引命中需核对实际字形；未命中不证明缺字。plane F 同形字搜索尚未完成。'}

    def options(self, ids, role):
        result = [dict(c) for c in self.catalog if c['ids'] == ids and c['role'] == role]
        if len(ids) == 1:
            # A whole glyph is an explicit fallback; do not silently omit missing ink.
            name, _, _ = self.locate(ids)
            result.append({'id': f'whole-{ord(ids):X}', 'ids': ids, 'role': role,
                           'label': f'{ids} · 完整字形（{name}）'})
        return result

    def piece(self, option):
        if option['id'].startswith('whole-'):
            char = option['ids']
            name, font, gn = self.locate(char)
            gs = font.getGlyphSet()
            pen = SVGPathPen(gs)
            gs[gn].draw(pen)
            rec = recording(pen.getCommands())
            if not bbox(rec):
                raise ValueError(f'部件 {char} 是空字形')
            return [{'source_char': char, 'codepoint': f'U+{ord(char):X}',
                     'source_font': name, 'role': option['role'],
                     'source_path': path_of(rec), 'path': path_of(rec),
                     'transform': [1, 0, 0, 1, 0, 0], 'contours': 'all',
                     'donor_sha256': sha256(font['glyf'][gn].compile(font['glyf'])).hexdigest()}]
        recipe = self.validate_recipe(option['recipe_key'])
        parts = deepcopy([recipe['components'][i] for i in option['indices']])
        for part in parts:
            font = self.font(part['source_font'])
            gn = font.getBestCmap()[int(part['codepoint'].removeprefix('U+'), 16)]
            part['donor_sha256'] = sha256(font['glyf'][gn].compile(font['glyf'])).hexdigest()
            # Compare transformed native contours against the reviewed component.
            from guji_songti_components import contours
            native = RecordingPen()
            outlines = contours(font, part['source_char'])
            for index in part['contours']:
                outlines[index].replay(native)
            if part.get('transform') is None:
                transforms = part.get('transforms', [])
                if not transforms or any(t != transforms[0] for t in transforms):
                    raise ValueError('该部件含多个不同变换，暂不能作为整体自动复用')
                part['transform'] = transforms[0]
            part.pop('transforms', None)
            expected = moved(native, Transform(*part['transform']))
            pens = [TTGlyphPen(None), TTGlyphPen(None)]
            expected.replay(pens[0])
            recording(part['path']).replay(pens[1])
            if pens[0].glyph().compile(font['glyf']) != pens[1].glyph().compile(font['glyf']):
                raise ValueError(f'{option["label"]} 不是完整原生部件，不能自动提取')
            part['catalog_id'] = option['id']
            part['catalog_source'] = option['source']
        return parts

    def compose(self, request):
        if not isinstance(request, dict):
            raise ValueError('构字请求须为 JSON 对象')
        # The evidence identity must not depend on which fonts this Composer
        # instance happened to load for earlier candidates or template matching.
        source_fonts = {name: file_hash(self.font_dir/name) for name in FONT_NAMES}
        ids = request.get('ids')
        tree = validate_ids(ids)
        allowed = {'ids', 'use_recipe', 'gap', 'ratio', 'choices', 'adjustments'}
        if set(request) - allowed:
            raise ValueError('请求包含未知构形参数')
        gap = finite_number(request.get('gap', 24), 0, 120, '间距')
        ratio = request.get('ratio')
        if ratio is not None:
            ratio = finite_number(ratio, 0.15, 0.85, '首部比例')
        choices, adjustments = request.get('choices', {}), request.get('adjustments', {})
        if not isinstance(choices, dict) or not isinstance(adjustments, dict):
            raise ValueError('部件选择与调整参数须为对象')
        nodes, warnings = [], []
        identity = self.identity(ids)
        exact = self.exact.get(ids, [])
        use_recipe = request.get('use_recipe', True)
        if not isinstance(use_recipe, bool):
            raise ValueError('use_recipe 须为布尔值')
        if exact and use_recipe:
            if choices or adjustments or ratio is not None or gap != 24:
                raise ValueError('使用审定配方时不能同时调整布局；请切换到重新组合')
            key = exact[0].lower()
            recipe = deepcopy(self.validate_recipe(key))
            recipe['review_status'] = 'existing-reviewed-recipe'
            recipe['authoring_source'] = self.recipes[key][0]
            glyph = build_compose(self.font(recipe['font']), {**recipe, 'external_donors': []})
            mode, existing_cp = 'reviewed-recipe', exact[0]
        else:
            used_choices, addresses = set(), set()

            def layout(n, role='root', address='0', depth=0):
                addresses.add(address)
                sequence = tree_string(n)
                options = self.options(sequence, role)
                if options:
                    selected = choices.get(address, options[0]['id'])
                    if address in choices:
                        used_choices.add(address)
                    option = next((o for o in options if o['id'] == selected), None)
                    if option is None:
                        raise ValueError(f'{address} 的供体选择不适用于当前部件')
                    parts = self.piece(option)
                    for part in parts:
                        part['node_address'] = address
                    nodes.append({'address': address, 'ids': sequence, 'role': role,
                                  'selected': selected, 'options': options})
                    if selected.startswith('whole-') and role != 'root':
                        warnings.append(f'{sequence} 使用独体轮廓；请核对压缩后的笔画和位置变体')
                else:
                    op = n.get('operator')
                    if op not in SPLITS:
                        raise ValueError(f'{sequence} 暂无可复用部件；新组合目前支持左右、上下及三分结构，包围／叠加请使用审定配方')
                    roles = SPLITS[op]
                    groups = [layout(child, roles[i], f'{address}.{i}', depth + 1)
                              for i, child in enumerate(n['children'])]
                    parts = arrange(groups, op, gap, ratio if depth == 0 else None)
                return parts

            parts = layout(tree)
            if set(choices) != used_choices or set(adjustments) - addresses:
                raise ValueError('部件参数引用了不存在的节点，请重新选择')
            # Apply offsets in final font coordinates, after parent fitting, so a
            # translation is not silently cancelled when the parent centres ink.
            for address in sorted(adjustments, key=lambda a: (a.count('.'), a)):
                adj = adjustments[address]
                if not isinstance(adj, dict) or set(adj) - {'dx', 'dy', 'sx', 'sy'}:
                    raise ValueError('部件调整仅支持 dx、dy、sx、sy')
                dx = finite_number(adj.get('dx', 0), -256, 256, '横移')
                dy = finite_number(adj.get('dy', 0), -256, 256, '纵移')
                sx = finite_number(adj.get('sx', 1), 0.5, 1.5, '横向缩放')
                sy = finite_number(adj.get('sy', 1), 0.5, 1.5, '纵向缩放')
                indices = [i for i, p in enumerate(parts) if p['node_address'] == address or p['node_address'].startswith(address+'.')]
                selected_parts = [parts[i] for i in indices]
                a, b, c, d = parts_bounds(selected_parts)
                cx, cy = (a+c)/2, (b+d)/2
                changed = transform_parts(selected_parts, Transform(sx, 0, 0, sy, dx+cx*(1-sx), dy+cy*(1-sy)))
                for i, part in zip(indices, changed):
                    parts[i] = part
            # Avoid stretching atomic glyphs to a full square.
            if 'operator' not in tree:
                parts = fit_parts(parts, FACE, uniform=True)
            target = self.font('guji-plane0.ttf')
            pen = TTGlyphPen(None)
            for part in parts:
                recording(part['path']).replay(pen)
            glyph = pen.glyph()
            glyph.recalcBounds(target['glyf'])
            if glyph.numberOfContours <= 0 or len(glyph.coordinates) > 32760:
                raise ValueError('候选轮廓为空或点数超过支持范围')
            if glyph.xMin < 0 or glyph.xMax > 1024 or glyph.yMin < -176 or glyph.yMax > 1024:
                raise ValueError('候选超出预览字框，请减少位移或缩放，避免导出时裁掉笔画')
            donors = {}
            for part in parts:
                donors.setdefault(part['source_font'], {})[part['codepoint'][2:]] = part['donor_sha256']
            recipe = {'schema': 2, 'scheme': 'compose', 'construction': 'ids-native-components-v1',
                      'review_status': 'proposed', 'description': f'IDS 工坊候选：{ids}',
                      'descriptive_ids': ids, 'font': 'guji-plane0.ttf', 'units_per_em': 1024,
                      'generator': 'tools/fonts/ids_font_compose.py', 'components': parts,
                      'donor_glyph_sha256': donors.pop('guji-plane0.ttf', {}),
                      'external_donors': [{'font': f'apps/guji-preview-grid/public/fonts/{name}', 'glyph_sha256': hashes}
                                          for name, hashes in donors.items()],
                      'approved_glyph': freeze(glyph, target['glyf']),
                      'metrics': {'hmtx': [1024, glyph.xMin]},
                      'verification': {'note': '候选仅通过工程检查，需完成同形字搜索、字形审阅及原图验证后正式补录'}}
            if 'vmtx' in target:
                recipe['metrics']['vmtx'] = [1024, 870-glyph.yMax]
            mode, existing_cp = 'composed', None
        glyph_font = self.font(recipe['font'])
        rec = RecordingPen()
        glyph.draw(rec, glyph_font['glyf'])
        outline = path_of(rec)
        self.unchanged()
        if source_fonts != {name: file_hash(self.font_dir/name) for name in FONT_NAMES}:
            raise ValueError('生成期间源字体发生变化，请重新生成')
        return {'schema': SCHEMA, 'generated_at': datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='milliseconds'),
                'ids': ids, 'mode': mode, 'existing_cp': existing_cp,
                'identity': identity, 'nodes': nodes, 'warnings': list(dict.fromkeys(warnings)),
                'request': deepcopy(request), 'recipe': recipe, 'outline': outline,
                'bounds': [glyph.xMin, glyph.yMin, glyph.xMax, glyph.yMax],
                'source_fonts': source_fonts, 'svg': svg_document(outline, ids),
                'checks': {'contours': glyph.numberOfContours, 'points': len(glyph.coordinates),
                           'missing_components': 0, 'source_fonts_unchanged': True,
                           'production_ready': False},
                'next_steps': ['核对原刻／选用构形与编码身份', '完成规范 §3.1 同形字搜索及候选复核',
                               '审阅关键笔画、留白与小字号横竖排', '按补录规范发布并生成正式留痕']}


def parts_bounds(parts):
    boxes = [bbox(recording(p['path'])) for p in parts]
    if not boxes or any(b is None for b in boxes):
        raise ValueError('部件缺少有效墨迹')
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def transform_parts(parts, transform):
    out = deepcopy(parts)
    for p in out:
        p['path'] = path_of(moved(recording(p['path']), transform))
        p['transform'] = list(transform.transform(Transform(*p['transform'])))
        p['bounds'] = list(bbox(recording(p['path'])))
    return out


def fit_parts(parts, box, uniform=False):
    a, b, c, d = parts_bounds(parts)
    x0, y0, x1, y1 = box
    sx, sy = (x1-x0)/(c-a), (y1-y0)/(d-b)
    if uniform:
        sx = sy = min(sx, sy, 1.0)
    else:
        # Don't turn a horizontal stroke into a thick rectangle.
        small = min(sx, sy)
        sx, sy = min(sx, small*2), min(sy, small*2)
    return transform_parts(parts, Transform(sx, 0, 0, sy, (x0+x1-sx*(a+c))/2, (y0+y1-sy*(b+d))/2))


def arrange(groups, op, gap, ratio):
    horizontal = op in ('⿰', '⿲')
    x0, y0, x1, y1 = FACE
    sizes = []
    for group in groups:
        a, b, c, d = parts_bounds(group)
        sizes.append((c-a) if horizontal else (d-b))
    weights = [s/sum(sizes) for s in sizes]
    if ratio is not None:
        rest = sum(weights[1:])
        weights = [ratio] + [(1-ratio)*w/rest for w in weights[1:]]
    span = (x1-x0 if horizontal else y1-y0) - gap*(len(groups)-1)
    cursor, parts = (x0 if horizontal else y1), []
    for group, weight in zip(groups, weights):
        size = span*weight
        box = (cursor, y0, cursor+size, y1) if horizontal else (x0, cursor-size, x1, cursor)
        parts += fit_parts(group, box)
        cursor += size+gap if horizontal else -(size+gap)
    return parts


def svg_document(path, title):
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1200">'
            f'<title>{escape(title)}</title><g transform="translate(0 1024) scale(1 -1)">'
            f'<path d="{escape(path)}" fill="currentColor"/></g></svg>')


def scratch_font(result):
    # A distinct one-glyph family avoids any collision with production fonts/cmap.
    fb = FontBuilder(1024, isTTF=True)
    pen = TTGlyphPen(None)
    recording(result['outline']).replay(pen)
    glyph = pen.glyph()
    blank = TTGlyphPen(None).glyph()
    fb.setupGlyphOrder(['.notdef', 'candidate'])
    fb.setupCharacterMap({SCRATCH_CP: 'candidate'})
    fb.setupGlyf({'.notdef': blank, 'candidate': glyph})
    fb.setupHorizontalMetrics({'.notdef': (1024, 0), 'candidate': (1024, glyph.xMin)})
    fb.setupHorizontalHeader(ascent=1024, descent=-176)
    fb.setupVerticalMetrics({'.notdef': (1024, 0), 'candidate': (1024, 870-glyph.yMax)})
    fb.setupVerticalHeader(ascent=870, descent=-154)
    fb.setupOS2(sTypoAscender=1024, sTypoDescender=-176, usWinAscent=1024, usWinDescent=176)
    fb.setupNameTable({'familyName': 'Guji IDS Candidate', 'styleName': 'Regular',
                       'uniqueFontIdentifier': sha256(result['outline'].encode()).hexdigest()[:16],
                       'fullName': 'Guji IDS Candidate', 'psName': 'GujiIDSCandidate'})
    fb.setupPost()
    fb.setupMaxp()
    stream = BytesIO()
    fb.save(stream)
    return stream.getvalue()


def write_package(result, output):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('输出目录已存在，请使用新的目录')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ids-build-', dir=output.parent) as tmp:
        folder = Path(tmp) / 'package'
        folder.mkdir()
        json_write(folder/'request.json', result['request'])
        json_write(folder/'recipe.json', result['recipe'])
        json_write(folder/'result.json', result)
        (folder/'glyph.svg').write_text(result['svg'])
        font_bytes = scratch_font(result)
        (folder/'preview.ttf').write_bytes(font_bytes)
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(SCRATCH_CP),
                                  font=ImageFont.truetype(BytesIO(font_bytes), 220), fill=0)
        if image.getextrema()[0] == 255:
            raise ValueError('试用字体渲染为空')
        image.save(folder/'rough.png')
        (folder/'report.md').write_text(
            f'# IDS 构字候选：{result["ids"]}\n\n'
            f'生成时间：{datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")}\n\n'
            f'模式：{result["mode"]}；轮廓 {result["checks"]["contours"]}；点数 {result["checks"]["points"]}。\n\n'
            'SVG 与试用字体来自同一轮廓。preview.ttf 的 U+E000 仅供本包试用，不是生产码位。\n\n'
            '## 正式入库前\n\n' + ''.join(f'- {s}\n' for s in result['next_steps']) + '\n'
            '同形字搜索可用 rough.png；字体、配方与搜索的哈希须冻结并记录。'
            '候选未完成正式补录验收，不会修改生产字体、注册表或正文。\n')
        files = {p.name: file_hash(p) for p in folder.iterdir()}
        json_write(folder/'manifest.json', {'schema': SCHEMA, 'files': files, 'source_fonts': result['source_fonts']})
        folder.rename(output)
    return output


def stage_package(package, cp, output, root=ROOT):
    """Insert a reviewed candidate into a disposable full font, never the source."""
    package, output, root = Path(package).resolve(), Path(output).resolve(), Path(root)
    if output.exists():
        raise ValueError('暂存目录已存在')
    if not (0xE700 <= cp <= 0xE7FF):
        raise ValueError('第一版暂存入库仅支持项目 PUA U+E700–U+E7FF；标准码位使用专用写入器')
    manifest = json.loads((package/'manifest.json').read_text())
    if manifest.get('schema') != SCHEMA:
        raise ValueError('不是受支持的构字包')
    for filename in ('recipe.json', 'result.json', 'glyph.svg', 'preview.ttf', 'rough.png'):
        if manifest['files'].get(filename) != file_hash(package/filename):
            raise ValueError(f'构字包 {filename} 已变化，请重新生成')
    recipe = json.loads((package/'recipe.json').read_text())
    if recipe['font'] != 'guji-plane0.ttf':
        raise ValueError('第一版 PUA 暂存写入仅支持 plane0')
    font_dir = root/'apps/guji-preview-grid/public/fonts'
    for name, digest in manifest['source_fonts'].items():
        if name not in FONT_NAMES or file_hash(font_dir/name) != digest:
            raise ValueError('源字体基线已变化，请重新生成构字包')
    source = font_dir/recipe['font']
    before = TTFont(source, recalcTimestamp=False)
    if cp in before.getBestCmap():
        raise ValueError(f'U+{cp:X} 已存在，不能覆盖')
    # Validation is allowed for proposed recipes only in this isolated stage.
    glyph = build_compose(before, {**recipe, 'review_status': 'staging-only'})
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ids-stage-', dir=output.parent) as tmp:
        folder = Path(tmp)/'stage'
        folder.mkdir()
        after = TTFont(source, recalcTimestamp=False)
        # Decompile metrics while maxp still reflects the original file size.
        for tag in ('hmtx', 'vmtx'):
            if tag in after:
                _ = after[tag].metrics
        name = f'uni{cp:04X}'
        if name in after.getGlyphOrder():
            raise ValueError('目标 glyph 名称已被未映射字形占用')
        after['glyf'].glyphs[name] = glyph
        after.setGlyphOrder(after.getGlyphOrder()+[name])
        after['maxp'].numGlyphs = len(after.getGlyphOrder())
        for tag, value in recipe['metrics'].items():
            after[tag][name] = tuple(value)
        for table in after['cmap'].tables:
            if table.isUnicode() and table.format in (4, 12):
                table.cmap[cp] = name
        staged_font = folder/recipe['font']
        after.save(staged_font)
        reopened = TTFont(staged_font, recalcTimestamp=False)
        verify_addition(before, reopened, cp)
        if sha256(reopened['glyf'][name].compile(reopened['glyf'])).hexdigest() != recipe['approved_glyph']['compiled_sha256']:
            raise ValueError('暂存写入轮廓与配方不一致')
        for tag, value in recipe['metrics'].items():
            if list(reopened[tag][name]) != value:
                raise ValueError('暂存写入度量与配方不一致')
        for font_name, digest in manifest['source_fonts'].items():
            if file_hash(font_dir/font_name) != digest:
                raise ValueError('暂存期间源字体发生变化')
        audit = {'operation': 'staging-only', 'cp': f'U+{cp:X}', 'font': recipe['font'],
                 'sha256_before': file_hash(source), 'sha256_after': file_hash(staged_font),
                 'cmap_before': len(before.getBestCmap()), 'cmap_after': len(reopened.getBestCmap()),
                 'other_glyphs_and_metrics_unchanged': True, 'production_written': False,
                 'recipe_sha256': file_hash(package/'recipe.json'),
                 'pending': ['身份与编码确认', '同形字搜索和复核', '字形与应用验收', '正式入库、台账、提交']}
        json_write(folder/'verification.json', audit)
        folder.rename(output)
    return audit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    build = sub.add_parser('build')
    build.add_argument('--ids')
    build.add_argument('--request', type=Path)
    build.add_argument('--output', type=Path, required=True)
    build.add_argument('--recompose', action='store_true')
    build.add_argument('--gap', type=float, default=24)
    build.add_argument('--ratio', type=float)
    api = sub.add_parser('json')
    api.add_argument('--request', required=True, help='JSON request; no shell interpolation')
    stage = sub.add_parser('stage')
    stage.add_argument('package', type=Path)
    stage.add_argument('--cp', required=True)
    stage.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'stage':
            answer = stage_package(args.package, int(args.cp.removeprefix('U+'), 16), args.output)
        else:
            request = json.loads(args.request) if args.command == 'json' else (
                json.loads(args.request.read_text()) if args.request else
                {'ids': args.ids, 'use_recipe': not args.recompose, 'gap': args.gap, 'ratio': args.ratio})
            result = Composer().compose(request)
            if args.command == 'json':
                import base64
                import zipfile
                result['preview_font'] = base64.b64encode(scratch_font(result)).decode('ascii')
                with tempfile.TemporaryDirectory(prefix='ids-download-') as tmp:
                    folder = write_package({k: v for k, v in result.items() if k != 'preview_font'}, Path(tmp)/'candidate')
                    archive = BytesIO()
                    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as z:
                        for p in sorted(folder.iterdir()):
                            z.write(p, p.name)
                    result['archive'] = base64.b64encode(archive.getvalue()).decode('ascii')
                answer = result
            else:
                output = write_package(result, args.output)
                answer = {'output': str(output), 'mode': result['mode'], 'checks': result['checks']}
        print(json.dumps(answer, ensure_ascii=False, allow_nan=False))
    except (ValueError, KeyError, FileNotFoundError) as exc:
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
