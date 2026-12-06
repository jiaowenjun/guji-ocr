"""The ink browser_check.mjs compares Chrome's rendering with: every target rendered from the font FILE on disk with
Pillow at 220 px into a 480 × 480 canvas, cut to its ink box and put on a 128 × 128 bitmap (long side 120, centred) —
the same normalisation as the write gate's norm_ink. Run after the write (it reads the production fonts).

    python3 browser_expected.py <out.json> <hex cp>…"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import FONTS  # noqa: E402

cp_args = [int(a, 16) for a in sys.argv[2:]]
out = {}
for cp in cp_args:
    path = FONTS / ('guji-plane2.ttf' if cp > 0xFFFF else 'guji-plane0.ttf')      # plane2 carries the supplementary planes
    im = Image.new('L', (480, 480), 255)
    ImageDraw.Draw(im).text((240, 240), chr(cp), font=ImageFont.truetype(str(path), 220), fill=0, anchor='mm')
    a = np.asarray(im) < 160
    ys, xs = np.where(a)
    if not len(xs):
        continue
    sub = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = sub.shape
    sc = min(120 / h, 120 / w)
    r = Image.fromarray(sub.astype('uint8') * 255).resize((max(1, round(w * sc)), max(1, round(h * sc))), Image.BILINEAR)
    rb = np.asarray(r) > 96
    canvas = np.zeros((128, 128), bool)
    oy, ox = (128 - rb.shape[0]) // 2, (128 - rb.shape[1]) // 2
    canvas[oy:oy + rb.shape[0], ox:ox + rb.shape[1]] = rb
    out[f'U+{cp:X}'] = ''.join('1' if v else '0' for v in canvas.ravel())
Path(sys.argv[1]).write_text(json.dumps(out))
print(len(out), 'bitmaps →', sys.argv[1])
