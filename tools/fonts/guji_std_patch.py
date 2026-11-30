#!/usr/bin/env python3
"""标准码位字形写入器：把 compose 冻结配方写入正式 Unicode 码位（规范第 2 条：
标准码位走正式 cmap，不入 PUA 注册表）。首例：U+313BC（Ext-G/TIP）→ guji-plane2。

与 guji_pua_patch.py 的差异：
- 不读 PUA 注册表；码位与配方由参数显式给出；
- 目标字体可以无 vmtx、无锚字㐺（plane2 即如此）：advance 采用全库 1024 约定并断言校验；
- 仅向 format-12 子表注入（BMP format-4 容不下 plane-3 码位）；
- 备份／原子替换／机器流水（font-patches.jsonl, tool=guji_std_patch）与 PUA 路线同轨。

用法（自仓库根）：
  python3 tools/fonts/guji_std_patch.py --cp 313BC \
    --font apps/guji-preview-grid/public/fonts/guji-plane2.ttf \
    --source tools/fonts/sources/u313bc-songti-v1.json \
    [--dry-run] [--cache-version u313bc-1]
"""
import argparse
import hashlib
import json
import os
import shutil
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

from fontTools.ttLib import TTFont

from guji_pua_patch import REPO, PATCH_LOG, build_compose, verify_addition, sha256
from guji_pua_patch import repo_path

ADVANCE = 1024  # 全库设计约定；写入前断言抽检


def assert_advance(font):
    cmap = font.getBestCmap()
    cjk = [name for cp, name in cmap.items() if cp >= 0x3400]
    if not cjk:
        raise ValueError('目标字体无 CJK 字形可供 advance 抽检')
    import itertools
    for name in itertools.islice(cjk, 0, len(cjk), max(1, len(cjk)//12)):
        w = font['hmtx'][name][0]
        if w != ADVANCE:
            raise ValueError(f'advance 约定被打破：{name} advance={w}')


def patch_font(font_path, cp, glyph, output_path=None):
    font = TTFont(font_path, recalcTimestamp=False)
    cmap = font.getBestCmap()
    if cp in cmap:
        raise SystemExit(f'U+{cp:X} 已在 {font_path}，标准码位重写须显式 --replace 流程')
    name = f'uni{cp:04X}'
    if any(code != cp and mapped == name for code, mapped in cmap.items()):
        raise ValueError(f'{name} 被其他码位共用，拒绝写入')
    assert_advance(font)
    glyf = font['glyf']
    glyf.glyphs[name] = glyph
    glyph.recalcBounds(glyf)
    font.glyphOrder.append(name)
    font['maxp'].numGlyphs = len(font.glyphOrder)
    font['hmtx'][name] = (ADVANCE, glyph.xMin)
    font['hhea'].numberOfHMetrics = len(font['hmtx'].metrics)
    if 'vmtx' in font:
        raise ValueError('目标字体含 vmtx，本工具未实现竖排度量；改用带锚字的写入路径')
    hit = 0
    for st in font['cmap'].tables:
        if st.isUnicode() and st.format == 12:
            st.cmap[cp] = name
            hit += 1
    if hit == 0:
        raise SystemExit(f'{font_path} 无 format-12 cmap 子表，无法承载 plane-3 码位')
    tmp = output_path or font_path + '.tmp'
    font.save(tmp)
    return tmp


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--cp', required=True, help='标准码位（十六进制），如 313BC')
    ap.add_argument('--font', required=True, help='仓库相对字体路径')
    ap.add_argument('--source', required=True, help='compose 冻结配方 JSON 路径')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--cache-version', help='记录本次配套 CSS 缓存戳')
    args = ap.parse_args()
    cp = int(args.cp, 16)
    path = str(repo_path(args.font))
    stamp = datetime.now(ZoneInfo('Asia/Shanghai')).isoformat(timespec='seconds')
    before_hash, before_bytes = sha256(path), os.path.getsize(path)
    with open(repo_path(args.source)) as f:
        recipe = json.load(f)
    if recipe.get('font') != os.path.basename(args.font):
        raise SystemExit('compose 配方不适用于目标字体')
    gate = recipe.get('verification', {}).get('max_chamfer', 0.5)
    with tempfile.TemporaryDirectory(prefix='guji-std-') as temp:
        font = TTFont(path, recalcTimestamp=False)
        glyph = build_compose(font, recipe)
        tmp = patch_font(path, cp, glyph, os.path.join(temp, os.path.basename(path)))
        after = TTFont(tmp, recalcTimestamp=False)
        verify_addition(font, after, cp)
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from guji_pua_patch import norm_ink, chamfer
        verify_path = repo_path(recipe['scan_source'].replace('scan-original', 'scan-mask'))
        verify = np.asarray(Image.open(verify_path).convert('L')) < 128
        image = Image.new('L', (440, 440), 255)
        ImageDraw.Draw(image).text((44, 44), chr(cp), font=ImageFont.truetype(tmp, 220), fill=0)
        score = chamfer(norm_ink(np.asarray(image) < 128), norm_ink(verify))
        if score > gate:
            raise SystemExit(f'{args.font} chamfer={score:.3f} 超出 {gate}')
        result = {'font': args.font, 'scheme': 'compose', 'source': args.source,
                  'cp': f'U+{cp:X}', 'sha256_before': before_hash, 'sha256_after': sha256(tmp),
                  'bytes_before': before_bytes, 'bytes_after': os.path.getsize(tmp),
                  'chamfer': round(float(score), 3), 'chamfer_gate': gate,
                  'cmap_before': len(font.getBestCmap()), 'cmap_after': len(after.getBestCmap()),
                  'other_glyphs_and_metrics_unchanged': True}
        print(json.dumps(result, ensure_ascii=False))
        if args.dry_run:
            print('干跑通过；字体与流水均未写入。')
            return
        if sha256(path) != before_hash:
            raise SystemExit(f'{path} 在验证期间发生变化，拒绝覆盖')
        backup_root = os.path.join(os.path.dirname(PATCH_LOG), 'font-backups')
        os.makedirs(backup_root, exist_ok=True)
        backup = os.path.join(backup_root, os.path.basename(path)+'.'+before_hash+'.ttf')
        if not os.path.exists(backup):
            shutil.copy2(path, backup)
        if sha256(backup) != before_hash:
            raise ValueError('回滚备份校验失败')
        result['backup'] = os.path.relpath(backup, REPO)
        os.replace(tmp, path)
        os.makedirs(os.path.dirname(PATCH_LOG), exist_ok=True)
        event = {'at': stamp, 'operation': 'insert-standard-cp'}
        if args.cache_version:
            event['cache_version'] = args.cache_version
        with open(PATCH_LOG, 'a') as f:
            f.write(json.dumps({'tool': 'guji_std_patch', **result, **event}, ensure_ascii=False)+'\n')
        print(f'已写入 {args.font}（标准码位 U+{cp:X}）；机器流水已追加。')


if __name__ == '__main__':
    main()
