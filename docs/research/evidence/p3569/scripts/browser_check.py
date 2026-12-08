# -*- coding: utf-8 -*-
"""Chrome's rendering of the event's code point (U+E741) against the font file, read-only and away from the dev server: the 2026-12-04 batch's
browser_check.mjs is run unchanged (a static server of apps/guji-preview-grid/public and one check page whose <style>
holds the four @font-face blocks copied from index.css, so URLs and cache stamps are the app's; a headless Chrome of its
own), after this script has rendered the expected ink from the written font file with Pillow.

    var/venvs/scan-grid/bin/python browser_check.py
Outputs: <event>/browser-expected-ink.json, <event>/browser.json and docs/research/figures/ue741/browser-page.png."""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, FONTS, REPO, T  # noqa: E402

BATCH = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font/scripts/browser_check.mjs'


def main():
    cp = T['cp']
    im = Image.new('L', (480, 480), 255)
    ImageDraw.Draw(im).text((240, 240), chr(cp), font=ImageFont.truetype(str(FONTS / 'guji-plane0.ttf'), 220), fill=0, anchor='mm')
    a = np.asarray(im) < 160
    ys, xs = np.where(a)
    sub = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = sub.shape
    sc = min(120 / h, 120 / w)
    r = Image.fromarray(sub.astype('uint8') * 255).resize((max(1, round(w * sc)), max(1, round(h * sc))), Image.BILINEAR)
    rb = np.asarray(r) > 96
    canvas = np.zeros((128, 128), bool)
    oy, ox = (128 - rb.shape[0]) // 2, (128 - rb.shape[1]) // 2
    canvas[oy:oy + rb.shape[0], ox:ox + rb.shape[1]] = rb
    expected = EVID / 'browser-expected-ink.json'
    expected.write_text(json.dumps({T['code']: ''.join('1' if v else '0' for v in canvas.ravel())}))
    out, prefix = EVID / 'browser.json', FIG / 'browser'
    FIG.mkdir(parents=True, exist_ok=True)
    subprocess.run(['node', str(BATCH), str(expected), str(out), str(prefix), f'{cp:X}'], cwd=str(REPO), check=True)


if __name__ == '__main__':
    main()
