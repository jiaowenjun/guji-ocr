#!/usr/bin/env python3
"""书脑（鱼尾栏）下半格的离线核对：裁原书脑、并排画推导值，生成对照图；能拿手工读数逐项比。

原书下半格（卷名、部首、余画、页码）只在偶数页印，所以只核对偶数页。每个偶数页一格：左边是原书
书脑从鱼尾以下到粗下线的裁片，右边是 register_info 从 .gj 推出的四项竖排。

    python3 tools/dataset/register_check.py                        # 全部初校页（manifest 的 first）
    python3 tools/dataset/register_check.py --pages 536 538 540    # 指定页
    python3 tools/dataset/register_check.py --db --sample 4        # 没有初校文本的页：按爬取库推，每卷抽 4 叶
    python3 tools/dataset/register_check.py --compare readings.tsv # 与手工读数比

输出（默认 var/scratch/register-check/）：sheet-NNN.png 对照图、index.json 每页推导值、readings.tsv 读数表
（已填推导值；把读到的原书改上去再 --compare）。读数表每行：页<TAB>卷<TAB>部<TAB>余画<TAB>页码，
不核对的项留空。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kangxi_page_tool as kpt
import register_info as ri
import scan_source
from scan_source import paths

ROOT = paths.REPO_ROOT
FONTS = [ROOT / 'apps/guji-preview-grid/public/fonts' / name for name in ('guji-plane0.ttf', 'guji-plane2.ttf', 'guji-planef.ttf')]
CROP_H = 720
CELL_GAP = 10


def load_pages():
    directory = paths.GOLD_DIR / 'annotations'
    return {int(f.stem): f.read_text(encoding='utf-8') for f in sorted(directory.glob('*.gj'))}


def manifest_status():
    manifest = json.loads((paths.GOLD_DIR / 'manifest.json').read_text(encoding='utf-8'))
    return {entry['page']: entry['status'] for entry in manifest['pages']}


def db_strokes():
    """爬取库的字头余画查询 strokes(字头, 页号)：按字头＋页位选来源卡（kangxi_page_tool.head_strokes——
    库里存的顶层字段是搜索页上第一张卡的，搜索字与异体同页、或同一字头几处收录时不对）；库里没有这个字
    返回 None。库打不开就返回 None。"""
    store = kpt.kangxi_store.KangxiStore(paths.CRAWL_DB, readonly=True)
    try:
        store.get_entry(ord('互'))
    except sqlite3.Error:
        return None

    def strokes(char, page):
        record = kpt.head_strokes(store, ord(char[0]), page=page)
        return record['extra_strokes'] if record else None
    return strokes


def db_ranges():
    """爬取库里各卷的正文页范围。按字头的卷名归卷时个别字头标错了卷（离群几百页），所以每卷取
    相邻页距不超过 40 的最长稠密段，卷首页就是它的起点（都是偶数页，即 b 面）。返回 卷名 → (首页, 末页, 字头数)。"""
    con = sqlite3.connect(f'file:{paths.CRAWL_DB}?mode=ro', uri=True)
    juan_pages = defaultdict(list)
    for (js,) in con.execute('select record_json from entries'):
        r = json.loads(js)
        page = (r.get('wuying_edition') or {}).get('page')
        if r.get('juan') and page:
            juan_pages[r['juan'].strip('〈〉').replace(' ', '')].append(page)
    ranges = {}
    for juan, pages in juan_pages.items():
        pages.sort()
        best = cur = (pages[0], pages[0])
        for a, b in zip(pages, pages[1:]):
            cur = (cur[0], b) if b - a <= 40 else (b, b)
            if cur[1] - cur[0] > best[1] - best[0]:
                best = cur
        ranges[juan] = (*best, len(pages))
    return ranges


def db_info(sample: int = 0):
    """没有 .gj 的页按爬取库推：page_chars 给页上的字头，entries 给部首、余画；卷名与页码按 db_ranges
    的卷页范围定。返回 (页号 → 信息, 抽样页列表)。"""
    con = sqlite3.connect(f'file:{paths.CRAWL_DB}?mode=ro', uri=True)
    cur = con.cursor()
    # 页上各字头的记录：按字头＋页位选过来源卡（同一字头几处收录时部首、余画随页而异）。整行连存档 HTML 一起
    # 逐行取，不整库读进内存
    joined = con.cursor()
    joined.row_factory = sqlite3.Row
    pages = defaultdict(list)
    for row in joined.execute('select pc.page page, pc.char char, pc.codepoint codepoint, e.record_json record_json, '
                              'e.raw_html raw_html from page_chars pc left join entries e on e.codepoint = pc.codepoint '
                              'order by pc.page, pc.ord'):
        if row['char'] and row['record_json'] is not None:
            pages[row['page']].append(kpt.entry_card(row, row['codepoint'], page=row['page']))
    ranges = db_ranges()
    out = {}
    for page in sorted(pages):
        recs = pages[page]
        r0 = recs[0]
        inside = [j for j, (a, b, _n) in ranges.items() if a <= page <= b]
        key = max(inside, key=lambda j: ranges[j][2]) if inside else r0['juan'].strip('〈〉').replace(' ', '')
        juan = key
        if key[:2] in ('補遺', '備考') and len(key) == 4:
            juan = key[2:] + key[:2]         # 原书写「子集補遺」「寅集備考」：集名在前
        info = dict(kind='text', juan=juan, radical=r0['radical'] + '部', leaf=None, strokes=None,
                    lo=None, hi=None, groups=[], flags=['按爬取库'])
        start = ranges[key][0] if key in ranges else None
        if start is not None and page >= start and (page - start) % 2 == 0:
            info['leaf'] = (page - start) // 2 + 1
        if page % 2 == 0:
            prev = pages.get(page - 1, [])
            same = bool(prev) and prev[0]['radical'] == r0['radical'] and prev[0]['juan'] == r0['juan']
            groups = ([prev[-1]['extra_strokes']] if same else []) + [r['extra_strokes'] for r in recs]
            positive = [g for g in groups if g]
            if positive:
                info['groups'] = sorted(set(positive))
                info['lo'], info['hi'] = min(positive), max(positive)
                info['strokes'] = ri.strokes_text(positive)
        out[page] = info
    sampled = []
    if sample:
        by_juan = defaultdict(list)
        for page, info in out.items():
            if page % 2 == 0 and info['leaf']:
                by_juan[info['juan']].append(page)
        for juan in sorted(by_juan, key=lambda j: ranges[j][0]):
            candidates = by_juan[juan]
            step = max(1, len(candidates) // sample)
            sampled.extend(candidates[::step][:sample])
    return out, sorted(sampled)


def crop_register(page: int) -> Image.Image | None:
    """偶数页原书左缘的书脑，从鱼尾以下到粗下线。找不到线就按整条书脑给。"""
    path, source = scan_source.resolve_source(page, allow_unlisted=True)
    # 书衣／扉页（plain 开）没有书脑；本地存的那一面现在也走原图，按开表挡掉
    if source['kind'] != 'original' or scan_source.original_spreads()[(page - 1) // 2]['kind'] == 'plain':
        return None
    im = Image.open(path).convert('L')
    g = np.asarray(im).astype(float)
    H, W = g.shape
    bg = float(np.median(g))
    k = W / 1904
    colmed = np.median(g[int(750 * H / 3286):int(2850 * H / 3286), :], axis=0)
    # 细竖线：左缘起第一条贯串正文的竖线，很淡（中位数只比纸面暗 5% 左右）。取 3 列滑动最小值里最暗的列；
    # 窗口从 45 起，避开扫描左缘的黑色噪点
    lo, hi = int(45 * k), int(150 * k)
    if hi < W:
        window = colmed[lo:hi]
        smoothed = np.minimum.reduce([window[i:len(window) - 2 + i] for i in range(3)])
        vx = lo + int(np.argmin(smoothed)) + 1
    else:
        vx = 88
    x0, x1 = 0, min(W, vx + 5)
    cx0, cx1 = int(150 * k), W - int(150 * k)
    rowmed = np.median(g[:, cx0:cx1], axis=1)
    dark = np.flatnonzero(rowmed < bg * 0.5)
    runs = []
    for y in dark:
        if runs and y - runs[-1][1] <= 1:
            runs[-1][1] = y
        else:
            runs.append([y, y])
    thick = [r for r in runs if r[1] - r[0] >= 10]
    bottom = thick[-1][0] - 4 if thick else int(2935 * H / 3286)
    # 鱼尾黑块：书脑栏里连续 25 行以上几乎全黑的行段，取中心最接近页高 36% 的那一段（书名、卷名里的
    # 密字也可能某几行很黑，但连不成这么长）
    y_lo, y_hi = int(650 * H / 3286), int(2000 * H / 3286)
    strip = g[y_lo:y_hi, 14:max(15, x1 - 6)]
    frac = (strip < bg * 0.6).mean(axis=1)
    runs = []
    for y in np.flatnonzero(frac > 0.9):
        if runs and y - runs[-1][1] <= 2:
            runs[-1][1] = y
        else:
            runs.append([y, y])
    runs = [r for r in runs if r[1] - r[0] >= 25 * H / 3286]
    top = int(1245 * H / 3286)
    if runs:
        target = 0.362 * H - y_lo
        best = min(runs, key=lambda r: abs((r[0] + r[1]) / 2 - target))
        top = y_lo + best[1] + int(26 * H / 3286)
    if bottom - top < 60 * H / 3286 or x1 <= x0:
        top, bottom, x0, x1 = int(1245 * H / 3286), int(2935 * H / 3286), 0, min(W, int(95 * k))
    return im.crop((x0, top, x1, bottom))


class Painter:
    def __init__(self, size: int):
        self.size = size
        self.fonts = []
        for path in FONTS:
            if path.is_file():
                self.fonts.append(ImageFont.truetype(str(path), size))

    def font_for(self, ch: str):
        for font in self.fonts:
            box = font.getbbox(ch)
            if box and box[3] > box[1]:
                return font
        return self.fonts[0] if self.fonts else None

    def column(self, text: str, width: int, color=(28, 28, 28)) -> Image.Image:
        """一列竖排的字：每字一格。"""
        cell = self.size + 4
        img = Image.new('RGB', (width, cell * len(text) + 2), (252, 244, 224))
        d = ImageDraw.Draw(img)
        for i, ch in enumerate(text):
            font = self.font_for(ch)
            if font is None:
                continue
            box = font.getbbox(ch)
            w = box[2] - box[0]
            d.text(((width - w) // 2 - box[0], i * cell - box[1]), ch, fill=color, font=font)
        return img


def render_cell(crop: Image.Image | None, info: dict, page: int) -> Image.Image:
    crop_h = CROP_H
    crop_w = max(12, int(crop.width * crop_h / crop.height)) if crop is not None else 40
    small = Painter(15)
    big = Painter(19)
    parts = []
    if info['kind'] == 'mulu':
        parts.append((big, info['juan'] or '?'))
        if info['leaf']:
            parts.append((small, ri.cn(info['leaf'])))
    else:
        parts.append((big, info['juan'] or '?'))
        parts.append((big, info['radical'] or '?'))
        if info['strokes']:
            parts.append((big, info['strokes']))
        elif '余画推不出' in info['flags']:
            parts.append((small, '余画?'))
        if info['leaf']:
            parts.append((small, ri.cn(info['leaf'])))
    col_w = 30
    derived = Image.new('RGB', (col_w, crop_h), (252, 244, 224))
    y = 2
    for painter, text in parts:
        col = painter.column(text, col_w)
        if y + col.height > crop_h:
            break
        derived.paste(col, (0, y))
        y += col.height + 8
    cell_w = crop_w + 6 + col_w
    cell = Image.new('RGB', (cell_w, crop_h + 22), (255, 255, 255))
    if crop is not None:
        cell.paste(crop.resize((crop_w, crop_h), Image.LANCZOS).convert('RGB'), (0, 22))
    cell.paste(derived, (crop_w + 6, 22))
    caption = f"@{page}" + (''.join('!' if f in ('余画推不出', '缺上一页') else '' for f in info['flags']))
    ImageDraw.Draw(cell).text((2, 4), caption, fill=(0, 0, 0))
    return cell


def write_sheets(cells, out: Path, per_sheet: int):
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob('sheet-*.png'):
        old.unlink()
    for i in range(0, len(cells), per_sheet):
        group = cells[i:i + per_sheet]
        width = sum(c.width for c in group) + CELL_GAP * (len(group) - 1)
        height = max(c.height for c in group)
        sheet = Image.new('RGB', (width, height), (255, 255, 255))
        x = 0
        for c in group:
            sheet.paste(c, (x, 0))
            x += c.width + CELL_GAP
        sheet.save(out / f'sheet-{i // per_sheet + 1:03d}.png')


def write_readings(infos, out: Path, pages):
    lines = ['页\t卷\t部\t余画\t页码']
    for page in pages:
        info = infos[page]
        if info['kind'] == 'mulu':
            lines.append(f"{page}\t{info['juan'] or ''}\t\t\t{ri.cn(info['leaf']) if info['leaf'] else ''}")
        elif info['kind'] == 'text':
            lines.append(f"{page}\t{info['juan'] or ''}\t{info['radical'] or ''}\t{info['strokes'] or ''}\t{ri.cn(info['leaf']) if info['leaf'] else ''}")
    (out / 'readings.tsv').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def compare(infos, path: Path):
    """读数表与推导值逐项比。读数表的项留空表示不核。"""
    rows = [line.split('\t') for line in path.read_text(encoding='utf-8').splitlines()
            if line.strip() and not line.startswith('#') and not line.startswith('页\t')]
    stats = defaultdict(Counter)
    mismatches = []
    for row in rows:
        page = int(row[0])
        read = (row + [''] * 5)[:5]
        info = infos.get(page)
        if info is None:
            mismatches.append((page, '不在范围'))
            continue
        got = [info['juan'] or '', info['radical'] or '', info['strokes'] or '', ri.cn(info['leaf']) if info['leaf'] else '']
        if info['kind'] == 'mulu':
            got[1] = got[2] = ''
        names = ('卷', '部', '余画', '页码')
        bad = []
        for name, r, g in zip(names, read[1:], got):
            r = r.strip()
            if not r:
                continue
            stats[name]['对' if r == g else '错'] += 1
            if r != g:
                bad.append(f'{name}: 原书 {r} / 推导 {g or "—"}')
        if bad:
            mismatches.append((page, '；'.join(bad)))
    for name in ('卷', '部', '余画', '页码'):
        c = stats[name]
        print(f'{name}: 对 {c["对"]}  错 {c["错"]}')
    for page, text in mismatches:
        print(f'  @{page}  {text}')
    return sum(c['错'] for c in stats.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--pages', type=int, nargs='*', help='只核这些页（奇数页自动跳过）')
    parser.add_argument('--status', default='first', choices=('first', 'draft', 'all'), help='按 manifest 的页标签选页（默认初校 first）')
    parser.add_argument('--db', action='store_true', help='不用 .gj，按爬取库推（给没有初校文本的页）')
    parser.add_argument('--sample', type=int, default=0, help='配合 --db：每卷抽几叶')
    parser.add_argument('--out', type=Path, default=paths.VAR_DIR / 'scratch' / 'register-check')
    parser.add_argument('--per-sheet', type=int, default=14)
    parser.add_argument('--compare', type=Path, help='读数表（tsv）：与推导值逐项比，只比不画')
    parser.add_argument('--no-sheets', action='store_true')
    args = parser.parse_args()

    if args.db:
        infos, sampled = db_info(args.sample)
        pages = sorted(set(args.pages) & set(infos)) if args.pages else sampled
    else:
        infos = ri.register_info(load_pages(), strokes=db_strokes())
        status = manifest_status()
        if args.pages:
            pages = sorted(set(args.pages) & set(infos))
        else:
            pages = [n for n in sorted(infos) if status.get(n) == args.status or args.status == 'all']
    pages = [n for n in pages if n % 2 == 0 and infos[n]['kind'] in ('text', 'mulu')]
    if args.compare:
        return 1 if compare(infos, args.compare) else 0
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'index.json').write_text(json.dumps(
        {str(n): {k: v for k, v in infos[n].items() if k != 'seq'} for n in pages}, ensure_ascii=False, indent=1), encoding='utf-8')
    write_readings(infos, args.out, pages)
    kinds = Counter(infos[n]['kind'] for n in pages)
    flags = Counter(f for n in pages for f in infos[n]['flags'])
    print(f'核对 {len(pages)} 个偶数页：{dict(kinds)}；情况：{dict(flags)}')
    if not args.no_sheets:
        cells = []
        for n in pages:
            try:
                crop = crop_register(n)
            except Exception as error:  # 裁不出就只画推导值，不让整批停
                print(f'@{n} 裁书脑失败：{error}')
                crop = None
            cells.append(render_cell(crop, infos[n], n))
        write_sheets(cells, args.out, args.per_sheet)
        print(f'对照图 {len(cells)} 格 → {args.out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
