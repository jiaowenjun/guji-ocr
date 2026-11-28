"""Render saved audit/results only; never select checkpoints or inspect test to tune."""
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def font(size):
    try:
        return ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', size)
    except OSError:
        return ImageFont.load_default()


def corrections():
    data = json.loads((HERE/'training-label-audit.json').read_text())
    rows = sorted(data['pages'], key=lambda r:r['max_corner_delta_px'], reverse=True)[:6]
    canvas = Image.new('RGB', (1080, 870), '#f4f6f8')
    draw = ImageDraw.Draw(canvas)
    draw.text((18, 14), 'Largest training-label corrections (2x crops)', fill='#243141', font=font(24))
    draw.text((18, 48), 'Blue: original labels   Green: human confirmation   Dots: corner points',
              fill='#243141', font=font(17))
    for i, row in enumerate(rows):
        old, human = np.array(row['original_quad']), np.array(row['human_quad'])
        j = int(np.argmax(row['corner_distances_px']))
        im = Image.open(ROOT/f'var/datasets/kangxi-frame-full-human30-v2/images/train/{row["page"]:04d}.jpg').convert('RGB')
        center = (old[j]+human[j])/2
        x0 = min(max(0, int(center[0]-80)), im.width-160)
        y0 = min(max(0, int(center[1]-80)), im.height-160)
        crop = im.crop((x0,y0,x0+160,y0+160)).resize((320,320), Image.Resampling.NEAREST)
        pen = ImageDraw.Draw(crop)
        for q, color in ((old, '#2674e8'),(human, '#00a65a')):
            pts = [tuple(2*(p-[x0,y0])) for p in q]
            pen.line(pts+[pts[0]], fill=color, width=2)
            x,y = pts[j]
            pen.ellipse((x-5,y-5,x+5,y+5), outline=color, width=3)
        x,y=20+(i%3)*360,95+(i//3)*385
        draw.text((x,y), f'@{row["page"]}  {("TL","TR","BR","BL")[j]}  delta {row["max_corner_delta_px"]:.2f}px',
                  fill='#243141', font=font(18))
        canvas.paste(crop,(x,y+32))
    canvas.save(HERE/'training-corrections.png')


def curve():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    baseline = json.loads((HERE/'baseline.json').read_text())
    records = [json.loads(p.read_text()) for p in sorted((HERE/'geometry').glob('epoch-*.json'))]
    fig, ax = plt.subplots(figsize=(8,4.5), dpi=160)
    for tier,color in [('core','#2563eb'),('challenge','#d97706')]:
        epochs = [0]+[r['epoch'] for r in records]
        values = [baseline['summaries'][tier]['corner_mean_px']]+[r['summaries'][tier]['corner_mean_px'] for r in records]
        n=baseline['summaries'][tier]['body_pages']
        ax.plot(epochs,values,marker='o',color=color,label=f'{tier} ({n} human-confirmed pages)')
        ax.axhline(values[0],color=color,linestyle=':',alpha=.6)
    ax.set(xlabel='Additional fine-tuning epochs',ylabel='Mean corner error (original-image px)',
           title='Human30 fine-tune: held-out validation geometry')
    ax.set_xticks(epochs)
    ax.grid(axis='y',alpha=.2);ax.legend();fig.tight_layout();fig.savefig(HERE/'validation-curve.png');plt.close(fig)


if __name__ == '__main__':
    corrections()
    if (HERE/'baseline.json').exists() and (HERE/'geometry').is_dir():
        curve()
