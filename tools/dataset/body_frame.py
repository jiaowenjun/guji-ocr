"""Pluggable body-frame localization, independent of OCR and downstream cell detection.

Providers return TL/TR/BR/BL in original pixels. Only server configuration can choose
weight files; request JSON selects registered providers, never arbitrary Python or paths.
"""
from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import dataclass, field
from functools import lru_cache
import hashlib
from importlib.metadata import version, PackageNotFoundError
import json
import os
from pathlib import Path
import sys
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_WEIGHTS = ROOT/'var/models/frame-full/body-frame-full-v1.pt'


class FrameUnavailable(ValueError):
    """A provider could not produce an acceptable frame; eligible for explicit fallback."""


@dataclass
class FrameContext:
    gray: np.ndarray
    image_path: Path | None = None
    rule_locator: Callable | None = None


@dataclass
class BodyFrame:
    quad: list
    provider: str
    boundary_policy: str
    confidence: float | None = None
    diagnostics: dict = field(default_factory=dict)
    # Rules historically solve frame selection and columns jointly. Retain that
    # solution instead of fitting it a second time and changing existing output.
    legacy_grid: dict | None = field(default=None, repr=False)

    def public(self):
        return {'quad': self.quad, 'point_order': ['TL', 'TR', 'BR', 'BL'],
                'provider': self.provider, 'boundary_policy': self.boundary_policy,
                'confidence': self.confidence, 'diagnostics': self.diagnostics}


_PROVIDERS = {}


def register_provider(name, detect, *, fingerprint, normalize):
    """Register a trusted Python provider (including a hybrid), with cache identity.

    detect(context, normalized_options) -> BodyFrame; raise FrameUnavailable for
    expected failures. Re-registration replaces it at runtime; change fingerprint
    when implementation/model changes. HTTP cannot register code.
    """
    if not isinstance(name, str) or not name or name == 'fallback':
        raise ValueError('Invalid/reserved frame provider name')
    _PROVIDERS[name] = (detect, fingerprint, normalize)


def normalize_spec(spec=None, _depth=0):
    if _depth > 4:
        raise ValueError('Frame strategy nesting is too deep')
    if spec is None:
        spec = 'rules'
    if isinstance(spec, str):
        if spec == 'yolo-rules':
            spec = {'type': 'fallback', 'providers': ['yolo', 'rules']}
        else:
            spec = {'type': spec}
    if not isinstance(spec, dict) or not isinstance(spec.get('type'), str):
        raise ValueError('frame must be a provider name or strategy object')
    kind = spec['type']
    if kind == 'fallback':
        children = spec.get('providers')
        if set(spec) != {'type', 'providers'} or not isinstance(children, list) or not 2 <= len(children) <= 4:
            raise ValueError('fallback requires 2–4 ordered providers')
        return {'type': kind, 'providers': [normalize_spec(s, _depth+1) for s in children]}
    if kind not in _PROVIDERS:
        raise ValueError(f'Unknown frame provider: {kind}')
    return {'type': kind, **_PROVIDERS[kind][2]({k: v for k, v in spec.items() if k != 'type'})}


def validate_quad(quad, shape, *, allow_clipped=False):
    q = np.asarray(quad, dtype=float)
    if q.shape != (4, 2) or not np.isfinite(q).all():
        raise FrameUnavailable('Frame must contain four finite points')
    edges = np.roll(q, -1, axis=0)-q
    cross = edges[:, 0]*np.roll(edges, -1, axis=0)[:, 1]-edges[:, 1]*np.roll(edges, -1, axis=0)[:, 0]
    if not (cross > 0).all() or not (q[:2, 1].max() < q[2:, 1].min() and q[[0, 3], 0].max() < q[[1, 2], 0].min()):
        raise FrameUnavailable('Frame must be convex and ordered TL/TR/BR/BL')
    height, width = shape
    margin = np.array([width, height])*.15 if allow_clipped else 0
    if (q < -margin).any() or (q > np.array([width, height])+margin).any():
        raise FrameUnavailable('Frame is outside the scan')
    if np.mean(q[[1, 2], 0]-q[[0, 3], 0]) < 16 or np.mean(q[2:, 1]-q[[1, 0], 1]) < 24:
        raise FrameUnavailable('Frame is too small for the 16×24 layout')
    return q.tolist()


def detect_frame(context, spec=None):
    spec = normalize_spec(spec)
    if spec['type'] == 'fallback':
        attempts = []
        for child in spec['providers']:
            try:
                result = detect_frame(context, child)
            except FrameUnavailable as error:
                attempts.append({'strategy': child, 'ok': False, 'error': str(error)})
                continue
            attempts.append({'strategy': child, 'ok': True, 'provider': result.provider})
            result.diagnostics = {**result.diagnostics, 'attempts': attempts,
                                  'fallback_used': len(attempts) > 1 or result.diagnostics.get('fallback_used', False)}
            return result
        raise FrameUnavailable('All frame providers failed: '+json.dumps(attempts, ensure_ascii=False))
    result = _PROVIDERS[spec['type']][0](context, spec)
    result.quad = validate_quad(result.quad, context.gray.shape, allow_clipped=result.provider == 'rules')
    return result


def fingerprint(spec=None):
    """Model contents + options + runtime + provider version, including unavailable states."""
    spec = normalize_spec(spec)
    if spec['type'] == 'fallback':
        identity = [fingerprint(child) for child in spec['providers']]
    else:
        identity = _PROVIDERS[spec['type']][1](spec)
    return hashlib.sha256(json.dumps([spec, identity], sort_keys=True).encode()).hexdigest()


def _no_options(options):
    if options:
        raise ValueError('rules accepts no options')
    return {}


def _rules(context, spec):
    import ocr_scan
    locator = context.rule_locator or ocr_scan.detect_grid
    try:
        grid = locator((context.gray < ocr_scan.segmentation.DARK_THR).astype(float))
    except ValueError as error:
        raise FrameUnavailable(str(error)) from error
    left, top, right, bottom = grid['block']
    majors = grid['majors']
    centers = [(m['x1']+m['x2'])/2 for m in majors]
    def edge(key, default):
        if all(key in m for m in majors):
            a, b = np.polyfit(centers, [m[key] for m in majors], 1)
            return [float(a*left+b), float(a*right+b)]
        return [float(default)]*2
    upper, lower = edge('y1', top), edge('y2', bottom)
    return BodyFrame([[left, upper[0]], [right, upper[1]], [right, lower[1]], [left, lower[0]]],
                     'rules', 'legacy_body_grid_bounds', legacy_grid=grid,
                     diagnostics={'lines_evidence': grid.get('lines_evidence'),
                                  'note': 'Legacy bounds are not independently measured coarse inner-edge gold.'})


def _yolo_options(options):
    if set(options)-{'device', 'imgsz', 'min_confidence'}:
        raise ValueError('Unknown YOLO option; configure weights on the server')
    result = {'device': 'cpu', 'imgsz': 960, 'min_confidence': .1, **options}
    if result['device'] not in ('cpu', 'mps', '0', '1'):
        raise ValueError('Unsupported YOLO device')
    if type(result['imgsz']) is not int or not 320 <= result['imgsz'] <= 2048 or result['imgsz'] % 32:
        raise ValueError('imgsz must be a multiple of 32 in [320, 2048]')
    c = result['min_confidence']
    if type(c) not in (int, float) or not np.isfinite(c) or not 0 < c <= 1:
        raise ValueError('min_confidence must be in (0, 1]')
    return result


def weight_path():
    return Path(os.environ.get('GUJI_FRAME_WEIGHTS', str(DEFAULT_WEIGHTS))).resolve()


def _yolo_identity(spec):
    p = weight_path()
    libraries = {}
    for name in ('torch', 'ultralytics'):
        try:
            libraries[name] = version(name)
        except PackageNotFoundError:
            libraries[name] = 'unavailable'
    return {'weights': str(p), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else 'missing',
            'libraries': libraries, 'inference': 'nms=False,rect=True,FP32/v1'}


@lru_cache(maxsize=1)
def _load_model(path, digest, device):
    # Missing files are rejected before Ultralytics can attempt a download.
    with redirect_stdout(sys.stderr):
        import torch
        from ultralytics import YOLO
        torch.set_num_threads(4)
        return YOLO(path)


def _yolo(context, spec):
    identity = _yolo_identity(spec)
    if identity['sha256'] == 'missing':
        raise FrameUnavailable(f"YOLO weights unavailable: {identity['weights']}")
    if context.image_path is None:
        raise FrameUnavailable('YOLO needs the original RGB scan path')
    try:
        with redirect_stdout(sys.stderr):
            model = _load_model(identity['weights'], identity['sha256'], spec['device'])
            r = model.predict(str(context.image_path), imgsz=spec['imgsz'], device=spec['device'],
                              conf=spec['min_confidence'], max_det=5, nms=False, rect=True, verbose=False)[0]
        if not len(r.boxes) or r.keypoints is None:
            raise FrameUnavailable('YOLO produced no body frame')
        i = int(r.boxes.conf.argmax())
        quad = r.keypoints.xy[i].cpu().numpy().tolist()
        return BodyFrame(quad, 'yolo', 'coarse_inner_minus_spine_v1', float(r.boxes.conf[i]),
                         {'weights_sha256': identity['sha256'], 'imgsz': spec['imgsz'],
                          'device': spec['device'], 'nms': False, 'needs_review': True})
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        raise FrameUnavailable(f'YOLO unavailable: {error}') from error


register_provider('rules', _rules, fingerprint=lambda spec: 'legacy-rules/v1', normalize=_no_options)
register_provider('yolo', _yolo, fingerprint=_yolo_identity, normalize=_yolo_options)


def grid_from_frame(dark, frame):
    """Adapt frame geometry to the existing 8-band rule-based downstream pipeline.

    No second page-frame search for YOLO. Use the existing valley fitter only inside
    its frame, retain all 16 slots on sparse scans, and interpolate independent
    top/bottom slopes at each band's centre. No image warp or new OCR is involved.
    """
    if frame.legacy_grid is not None:
        return frame.legacy_grid
    import ocr_scan
    seg = ocr_scan.segmentation
    q = np.asarray(frame.quad)
    left, right = float(q[[0, 3], 0].mean()), float(q[[1, 2], 0].mean())
    top, bottom = float(q[:2, 1].mean()), float(q[2:, 1].mean())
    height, width = dark.shape
    # _fit_for_block insets legacy strokes by 6 px. Here the model already
    # predicts the inner edge, so cancel that inset rather than applying it twice.
    box = (max(0, round(left)-6), max(0, round(top)-6), min(width, round(right)+6), min(height, round(bottom)+6))
    fit = seg._fit_for_block(dark, box, seg.PITCH_RANGE, frame_bounds=True)
    pitch = (right-left)/16
    boundaries = np.linspace(right, left, 17)
    evidence = [False]*17
    if fit is not None:
        proposed = np.array(fit['lines'])+fit['bx0']
        # A text-only fit must not shrink sparse body regions or absorb a spine.
        if abs(proposed[0]-right) <= pitch*.5 and abs(proposed[-1]-left) <= pitch*.5:
            bounded = np.clip(proposed, left, right)
            if (np.diff(bounded) < -pitch*.25).all():
                boundaries, evidence = bounded, fit['evidence']
    def edge(a, b, x):
        return float(a[1]+(b[1]-a[1])*(x-a[0])/(b[0]-a[0]))
    majors = []
    for j in range(8):
        x1, x2 = map(float, (boundaries[2*j+2], boundaries[2*j]))
        x = (x1+x2)/2
        majors.append({'x1': x1, 'x2': x2, 'y1': edge(q[0], q[1], x), 'y2': edge(q[3], q[2], x),
                       'minors': [{'bound': 'detected' if evidence[k] and evidence[k+1] else 'grid'} for k in (2*j, 2*j+1)]})
    return {'block': [left, top, right, bottom], 'block_src': frame.provider,
            'pitch': pitch, 'lines_evidence': f'{sum(evidence)}/17', 'majors': majors}
