#!/usr/bin/env python3
"""Local human corner review: immutable source, pixel aids, versioned revisions.

JSON request on stdin; JSON response on stdout. Never promotes machine proposals
to human labels. Used by the Vite /dataset/frame-review bridge.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timezone

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = ROOT/'datasets/kangxi-gold/frame-geometry-eval-v1'
DEFAULT_REVIEWS = ROOT/'datasets/kangxi-gold/frame-geometry-human-v1'


class Conflict(ValueError):
    pass


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def valid_quad(value, width, height):
    q = np.asarray(value, float)
    if q.shape != (4, 2) or not np.isfinite(q).all():
        raise ValueError('四角必须为有限坐标，顺序为左上、右上、右下、左下')
    if (q < 0).any() or (q >= [width, height]).any():
        raise ValueError('角点超出原图范围')
    v = np.roll(q, -1, axis=0)-q
    w = np.roll(v, -1, axis=0)
    if not (v[:, 0]*w[:, 1]-v[:, 1]*w[:, 0] > 0).all():
        raise ValueError('四角不可交叉或重合')
    if not (q[0, 0] < q[1, 0] and q[3, 0] < q[2, 0] and q[0, 1] < q[3, 1] and q[1, 1] < q[2, 1]):
        raise ValueError('四角顺序不正确')
    return q.round(3).tolist()


def pixel_lines(gray, center, radius=150):
    """Multiple nearby ink edges, not a semantic decision about the inner frame.

Hough segments retain their observed support extent; the browser renders their
extensions separately. Parallel coarse/fine edges deliberately remain choices.
"""
    h, w = gray.shape
    x, y = center
    x0, y0 = max(0, int(x)-radius), max(0, int(y)-radius)
    x1, y1 = min(w, int(x)+radius), min(h, int(y)+radius)
    crop = gray[y0:y1, x0:x1]
    if not crop.size:
        return []
    edges = cv2.Canny(crop, 45, 110)
    found = cv2.HoughLinesP(edges, 1, np.pi/720, threshold=24, minLineLength=35, maxLineGap=14)
    if found is None:
        return []
    choices = []
    for ax, ay, bx, by in np.asarray(found).reshape(-1, 4):
        ax, ay, bx, by = float(ax+x0), float(ay+y0), float(bx+x0), float(by+y0)
        dx, dy = bx-ax, by-ay
        axis = 'horizontal' if abs(dx) > 7*abs(dy) else 'vertical' if abs(dy) > 7*abs(dx) else None
        if not axis:
            continue
        i = 0 if axis == 'horizontal' else 1
        a, b = np.array([ax, ay]), np.array([bx, by])
        if a[i] > b[i]:
            a, b = b, a
        slope = (b[1-i]-a[1-i])/(b[i]-a[i])
        intercept = a[1-i]-slope*a[i]
        distance = abs(center[1-i]-(slope*center[i]+intercept))/np.hypot(1, slope)
        if distance > 90:
            continue
        choices.append({'axis': axis, 'a': a.tolist(), 'b': b.tolist(),
                        'slope': float(slope), 'intercept': float(intercept),
                        'distance': float(distance), 'length': float(np.linalg.norm(b-a)),
                        'source': 'pixels', 'label': '原图墨线候选'})
    # Keep well-supported nearby alternatives, merging duplicate fragments of
    # the same edge. Do not merge opposite edges of a thick stroke.
    result = []
    for axis in ('horizontal', 'vertical'):
        kept = []
        for c in sorted((c for c in choices if c['axis'] == axis), key=lambda c: c['distance']*.7-c['length']*.15):
            i = 0 if axis == 'horizontal' else 1
            if any(abs(c['slope']-k['slope']) < .025 and
                   abs((c['slope']-k['slope'])*center[i]+c['intercept']-k['intercept']) < 2 for k in kept):
                continue
            kept.append(c)
            if len(kept) == 6:
                break
        result.extend(kept)
    for i, c in enumerate(result):
        c['id'] = f'pixel-{i}'
        for key in ('slope', 'intercept', 'length', 'distance'):
            c.pop(key)
    return result


class ReviewService:
    def __init__(self, data=DEFAULT_DATA, output=DEFAULT_REVIEWS, images=None):
        self.data, self.output = Path(data), Path(output)
        self.annotation_hash = sha(self.data/'annotations.json')
        self.dataset = json.loads((self.data/'annotations.json').read_text())
        self.rows = {r['page']: r for r in self.dataset['pages']}
        if self.dataset.get('review_context') == 'training_label_audit':
            parent = ROOT/'datasets/kangxi-gold/frame-full-v1/annotations.json'
            if self.dataset.get('source_annotations_sha256') != sha(parent):
                raise ValueError('训练抽查批次绑定的原始训练标注已经变化')
            source = {r['page']: r for r in json.loads(parent.read_text())['pages']}
            for row in self.rows.values():
                original = source.get(row['page'])
                if (original is None or original['split'] != 'train' or row.get('split') != 'train' or
                        row.get('training_allowed') is not False or
                        row.get('image_sha256') != original['image_sha256'] or
                        row.get('body_quad') != original['body_quad']):
                    raise ValueError('训练抽查批次含有变更、非训练或可训练页面')
                record_hash = hashlib.sha256(json.dumps(original, ensure_ascii=False, sort_keys=True,
                                                        separators=(',', ':')).encode()).hexdigest()
                if row.get('source_record_sha256') != record_hash:
                    raise ValueError(f'训练抽查源标注校验失败：{row["page"]}')
        self.audits = {}
        for kind in ('blind', 'assisted'):
            path = self.data/f'evidence/{kind}/audit.json'
            payload = json.loads(path.read_text()) if path.exists() else {'pages': []}
            self.audits[kind] = {r['page']: r.get('audit') for r in payload['pages']}
        if images is None:
            manifest = ROOT/'datasets/kangxi-gold/manifest.json'
            images = (manifest.parent/json.loads(manifest.read_text())['images_dir']).resolve()
        self.images = Path(images)

    def row(self, page):
        if type(page) is not int or page not in self.rows:
            raise ValueError('页码不在当前内容框复核清单内')
        return self.rows[page]

    def image(self, row):
        path = (self.images/row['image']).resolve()
        if path.parent != self.images.resolve() or sha(path) != row['image_sha256']:
            raise ValueError('原图身份改变，请重新生成复核资料')
        return np.asarray(Image.open(path).convert('L'))

    def saved(self, page):
        path = self.output/'pages'/f'{page:04d}.json'
        if not path.exists():
            return None
        saved = json.loads(path.read_text())
        if saved['source_annotations_sha256'] != self.annotation_hash or saved['image_sha256'] != self.row(page)['image_sha256']:
            raise Conflict('人工修订对应的源版本不同，请先迁移核对')
        return saved

    def index(self):
        rows = []
        priorities = {}
        if self.dataset.get('review_context') == 'training_label_audit':
            audit_path = self.data/'pixel-audit/audit.json'
            if audit_path.exists():
                audit = json.loads(audit_path.read_text())
                if audit.get('batch_annotations_sha256') != self.annotation_hash:
                    raise ValueError('训练抽查优先级报告与当前批次不匹配')
                priorities = {r['page']: r['pixel_audit']['priority'] for r in audit['pages']}
        for row in self.rows.values():
            saved = self.saved(row['page'])
            rows.append({k: row[k] for k in ('page', 'tier', 'split', 'review_note')})
            rows[-1].update(status=saved['status'] if saved else 'unreviewed', revision=saved['revision'] if saved else 0)
            if row['page'] in priorities:
                rows[-1]['audit_priority'] = priorities[row['page']]
        if priorities:
            priority_order = {'high': 0, 'medium': 1, 'low': 2}
            rows.sort(key=lambda row: (priority_order.get(row.get('audit_priority'), 3), row['page']))
        return {'pages': rows, 'source_annotations_sha256': self.annotation_hash,
                'dataset_id': self.dataset['dataset_id']}

    def aids(self, row, corner, center):
        if type(corner) is not int or corner not in range(4):
            raise ValueError('角点索引无效')
        center = np.asarray(center, float)
        if center.shape != (2,) or not np.isfinite(center).all() or (center < 0).any() or (center >= [row['width'], row['height']]).any():
            raise ValueError('搜索中心超出原图范围')
        lines = pixel_lines(self.image(row), center)
        points = []
        source_label = '当前训练标签' if self.dataset.get('review_context') == 'training_label_audit' else '银标参考'
        for key, label in (('body_quad', source_label), ('candidate_quad', '待复核提案'), ('original_reference_quad', '旧参考')):
            if row.get(key):
                p = row[key][corner]
                if not any(np.linalg.norm(np.array(x['point'])-p) < .2 for x in points):
                    points.append({'id': key, 'point': p, 'label': label, 'source': key})
        adjacent = [('top', 0, 'left', 0), ('top', 1, 'right', 0), ('bottom', 1, 'right', 1), ('bottom', 0, 'left', 1)][corner]
        for source in ('blind', 'assisted'):
            audit = self.audits[source].get(row['page'])
            if not audit:
                continue
            # Rejected independent proposals (e.g. page 497) must not appear as
            # equally recommended snapping targets. Use the reviewed path only.
            if source != row['evidence_source']:
                continue
            for name, end in zip(adjacent[::2], adjacent[1::2]):
                edge = audit['edges'][name]
                nominal = edge['nominal']
                line = nominal['endpoints'][end]['line']
                lo, hi = edge['span']
                near = max(60, (hi-lo)*(.12 if source == 'assisted' else .16))
                lo, hi = (lo, min(hi, lo+near)) if end == 0 else (max(lo, hi-near), hi)
                coords = [[t, line[0]*t+line[1]] for t in (lo, hi)]
                if edge['axis'] == 'vertical':
                    coords = [p[::-1] for p in coords]
                lines.append({'id': f'{source}-{name}', 'axis': edge['axis'], 'a': coords[0], 'b': coords[1],
                              'source': 'fit', 'label': ('条件' if source == 'assisted' else '独立')+'内缘拟合（推定）'})
        return {'corner': corner, 'center': center.tolist(), 'lines': lines, 'points': points}

    def detail(self, page):
        row = self.row(page)
        self.image(row)
        saved = self.saved(page)
        initial = (saved or {}).get('body_quad') or row.get('body_quad') or row.get('candidate_quad') or row['original_reference_quad']
        return {'row': row, 'review': saved, 'initial_quad': initial,
                'source_annotations_sha256': self.annotation_hash,
                'aids': [self.aids(row, i, p) for i, p in enumerate(initial)]}

    def save(self, request):
        row = self.row(request.get('page'))
        if request.get('source_annotations_sha256') != self.annotation_hash or request.get('image_sha256') != row['image_sha256']:
            raise Conflict('源图或标签版本已改变，请重新载入后复核')
        self.image(row)
        quad = valid_quad(request.get('body_quad'), row['width'], row['height'])
        checked = request.get('corner_confirmed')
        if not isinstance(checked, list) or len(checked) != 4 or any(type(x) is not bool for x in checked):
            raise ValueError('必须提供四角确认状态')
        status = request.get('status')
        reviewer = request.get('reviewer', '')
        note = request.get('note', '')
        if status not in ('draft', 'confirmed', 'deferred'):
            raise ValueError('复核状态无效')
        if not isinstance(reviewer, str) or len(reviewer) > 80 or not isinstance(note, str) or len(note) > 3000:
            raise ValueError('复核人或备注过长')
        if status == 'confirmed' and not all(checked):
            raise ValueError('请逐角确认后再完成复核')
        if request.get('spine_side') not in ('left', 'right'):
            raise ValueError('请选择鱼尾栏所在侧')
        self.output.mkdir(parents=True, exist_ok=True)
        # Serialize separate Python requests from multiple browser tabs.
        with (self.output/'.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            old = self.saved(row['page'])
            revision = old['revision'] if old else 0
            if type(request.get('base_revision')) is not int or request['base_revision'] != revision:
                raise Conflict('另一窗口已保存本页；请重新载入后合并，当前修订未覆盖')
            now = datetime.now(timezone.utc).isoformat()
            record = {'revision': revision+1, 'saved_at': now, 'body_quad': quad,
                      'spine_side': request['spine_side'], 'corner_confirmed': checked,
                      'status': status, 'reviewer': reviewer.strip(), 'note': note.strip()}
            saved = {'schema_version': 1, 'page': row['page'], 'image': row['image'],
                     'image_sha256': row['image_sha256'], 'source_annotations_sha256': self.annotation_hash,
                     'boundary_policy': self.dataset['boundary_policy'], 'split': row['split'],
                     'source_group': row['source_group'], 'training_allowed': False,
                     **record, 'history': (old['history'] if old else [])+[record]}
            target = self.output/'pages'/f"{row['page']:04d}.json"
            target.parent.mkdir(exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=target.parent, prefix='.review-')
            try:
                with os.fdopen(fd, 'w') as f:
                    json.dump(saved, f, ensure_ascii=False, indent=2, allow_nan=False)
                    f.write('\n');f.flush();os.fsync(f.fileno())
                os.replace(tmp, target)
            finally:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            return {'review': saved}

    def dispatch(self, request):
        action = request.get('action')
        if action == 'index':
            return self.index()
        if action == 'page':
            return self.detail(request.get('page'))
        if action == 'aids':
            return self.aids(self.row(request.get('page')), request.get('corner'), request.get('center'))
        if action == 'save':
            return self.save(request)
        raise ValueError('未知复核操作')


if __name__ == '__main__':
    try:
        request = json.load(sys.stdin)
        scope = request.pop('scope', 'geometry-eval-v1')
        if scope == 'geometry-eval-v1':
            service = ReviewService()
        elif scope == 'training-audit-v1':
            data = ROOT/'datasets/kangxi-gold/frame-training-audit-v1'
            service = ReviewService(data, data/'reviews')
        else:
            raise ValueError('未知内容框复核范围')
        result = service.dispatch(request)
        print(json.dumps({'ok': True, **result}, ensure_ascii=False, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'ok': False, 'error': str(error), 'conflict': isinstance(error, Conflict)}, ensure_ascii=False))
        sys.exit(1)
