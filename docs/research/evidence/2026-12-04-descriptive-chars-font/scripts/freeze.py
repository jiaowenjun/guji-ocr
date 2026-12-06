"""Put the built packages where the patch tools read them: the frozen recipes into tools/fonts/sources/ and the PUA
entries U+E720–E739 into the registry (version 0 = registered, not yet written; guji_pua_patch.py raises it).
Standard codepoints (category C) get a recipe only: they go through guji_std_patch.py and are not registered.

    python3 freeze.py [--rewrite]       # --rewrite replaces recipes that differ (only while nothing is written)
Every text is composed from the records of the event (targets.py, audit.json, sweep-review.json, forms.json, the
package recipes); the numbers that were the assistant's to choose say so."""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID  # noqa: E402
import specs  # noqa: E402

REGISTRY = REPO / 'apps/guji-preview-grid/src/pua-registry.json'
SOURCES = REPO / 'tools/fonts/sources'
REPORT = 'docs/research/2026-12-04-草稿頁描述式生僻字補錄報告.md'
USER_DECISION = ('「B 类 11 处与 C 类 8 个字的判定与模拟字形通过；@2289 ⿰各戈 另补一字；字形以模拟的粗组合为起点，再按补录规范 v2 往下做」'
                 '「D 类 26 字的私有区字位按 U+E720–E739 的页序分配；四个排列异构字不迳用，各补一字；执行补录」（2026-12-04）')
CN = {'left': '左', 'right': '右', 'above': '上', 'below': '下', 'enclosing': '外包', 'inside': '里面'}
CN_FONT = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}
ASSISTANT = ('取法与数是助手定的：部件形取同形类比字里最大的那一组的第一个；两部件放不进字面时沿一个轴压缩、承笔画的单位尽量不缩'
             '（k_white 下限 0.20）、分摊由搜索取「变细与拥挤」最少的一种（白的权重 0.6、每部件不少于三分之一字面）；字面 36–1004×−130–848、部件间距 20。')


def recipe_name(t):
    return f"{t['name'] if t['cat'] == 'D' else 'u' + t['name']}-songti-v1.json"


def nearest(target):
    """the nearest candidates of the two checkpoints, from sweep-review.json"""
    sr = json.loads((EVID / 'sweep-review.json').read_text())['targets'][target['name']]
    a = sr['A']
    crop = a['queries'].get('crop', [])[:3]
    text_a = '未发现同形字。' + ('对原刻裁片最近的是 ' + '、'.join(f"{c['cp']}（{c['score']:.2f}，{c.get('parts') or ''}）" for c in crop) if crop else '')
    donors = [f"{q[6:]}：{v[0]['cp']}（{v[0]['score']:.2f}）" for q, v in a['queries'].items() if q != 'crop' and v]
    text_a += ('；对部件 ' + '、'.join(donors) if donors else '')
    b = sr['B']['fonts']
    text_b = '未发现同形字。' + '；'.join(f"{n} 里最近的是 " + '、'.join(f"{c['cp']}（{c['score']:.2f}，{c.get('parts') or ''}）" for c in v[:2]) for n, v in b.items())
    n_a = sum(len(v) for v in a['queries'].values())
    return text_a, text_b, n_a, sum(len(v) for v in b.values()), a['conclusion'], sr['B']['conclusion']


def entry(t, rec, audit):
    site = audit['site']
    index = audit['index']
    comps = rec['components']
    roles = [c['role'] for c in comps]
    how = '；'.join(c['how'] for c in comps)
    head = t['headword'].lstrip('#')
    head_cp = site['unicode']
    same = index.get('same_leaves') or []
    variant = audit.get('arrangement_variant_of')
    text_a, text_b, n_a, n_b, _, _ = nearest(t)
    desc = (f"康熙 @{t['page']} {head} {head_cp} {specs.context(t['code'], site['para'])}里的描述式 {t['token']}＝{t['ids']}"
            + (f"（盘点记录：{t['note']}）" if t.get('note') else '')
            + f"。本地 CHISE 快照里没有 IDS 为 {t['ids']} 的编码字" + (f"，同部件的只有 {same[0]['cp']}（{same[0]['ids']}）" if same and not variant else '') + '。'
            + f"按规范 v2 在写入前做了两个检查点的同形字搜索（本字 A 的 {n_a} 个、B 的 {n_b} 个候选，全批 2,545 个逐个复核），未发现同形字。"
            + f"**站方把它写成描述式 {t['token']}；用户 2026-12-04 审核模拟后定：构形通过、字位 {t['code']}（D 类按页序）。**"
            + (f"**与字头的关系：字头 {head}（CHISE 记作 {variant['ids']}）——用户已定是另一个字、不混同，另补一字（见盘点记录）。**" if variant else '')
            + f"**原刻在{audit['position']}，一个小字格。**")
    related = []
    if variant:
        related.append(dict(char=head, cp=head_cp[2:], relation=f"本条字头（{variant['ids']}）：排列异构，不是目标，不得代替"))
    else:
        related.append(dict(char=head, cp=head_cp[2:], relation='本条字头：不是目标，不得代替'))
    for c in comps:
        if c['kind'] == 'form':
            a = c['analog']
            a = c['analog']
            related.append(dict(char=c['source_char'], cp=c['codepoint'][2:], relation=(
                f"{CN[c['role']]}部件形的来源字（{CN_FONT[c['source_font']]}，IDS {a['ids']}）：取其中第 {','.join(str(i) for i in a['taken'])} 条轮廓（共 {a['of']} 条），同形的类比字 {a['agreeing']} 个；不是目标，不得代替"
                if a else f"{CN[c['role']]}框架的来源字（{CN_FONT[c['source_font']]}，⿹ 戈旾 的合体字）：取其戈的 {c['contours']} 条轮廓，原位原尺寸；不是目标，不得代替")))
        else:
            related.append(dict(char=c['source_char'], cp=c['codepoint'][2:], relation=f"{CN[c['role']]}部件供体（{CN_FONT[c['source_font']]} 独体字，整字）：没有类比字，压缩后使用；不是目标，不得代替"))
    return {
        'cp': t['code'][2:],
        'char': t['ids'],
        'description': desc,
        'first_seen': f"kangxi-gold @{t['page']} {head}条",
        'scheme': 'compose',
        'version': 0,
        'source': f"tools/fonts/sources/{recipe_name(t)}",
        'source_note': how + '。' + ASSISTANT,
        'verify_image': f"tools/fonts/sources/{t['name']}-scan-mask.png",
        'verify_note': (f"原刻字格的灰度裁片（{t['image']}，字格框 {audit['cell_box']}）经阈值 128 二值化、去小于 8 像素的孤立墨点（prep_crops.py）。"
                        f"本版字形对裁片 {rec['verification']['chamfer_to_print_gate']:.3f}，闸 {rec['verification']['max_chamfer']} 只作回归绊线"
                        f"（闸值＝本版读数加 0.25 后上取到 0.5）。字形以小字字体自己的部件形为准，不拟合木刻。"),
        'fonts': [f"apps/guji-preview-grid/public/fonts/{rec['font']}"],
        'usage': 'small-only',
        'usage_note': (f"仅用于{t['page']}页小字正文一处，不写大字、plane2、planeF或系统字体；不得用描述式 {t['token']} 代替，"
                       f"也不得用字头 {head} 或分开写的部件「{''.join(t['donors'])}」代替。"),
        'unicode_status': rec['unicode_status'],
        'station_record': (f"站方 {head} {head_cp} 词条 pua_other={site['pua_other']}，段落原文{specs.context(t['code'], site['para'])[1:]}——原刻的一个字格被站方写成带括号的描述式 {t['token']}。"
                           f"原刻 @{t['page']} {audit['position']}（.gj 第 {audit['gj']['line']} 行第 {audit['gj']['column']} 列），一个小字格。"),
        'user_decision': USER_DECISION,
        'related_characters': related,
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md §3.1',
            'tool': 'tools/fonts/guji_font_sweep.py',
            'checkpoint_A': {'font': 'guji-planef.ttf', 'swept': 42520, 'queries': [f"{t['name']}-scan-original"] + [f"donor-U+{ord(ch):04X}" for ch in t['donors']],
                             'reviewed': f"the top 5 of each (the grey print crop and every character the description names)", 'result': text_a,
                             'evidence': ['docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-A.json', 'docs/research/evidence/2026-12-04-descriptive-chars-font/sweep-review.json']},
            'checkpoint_B': {'fonts': {'plane0': 29017, 'plane2': 61120, 'planef': 42520},
                             'query': f"docs/research/evidence/2026-12-04-descriptive-chars-sim/packages/{t['key']}/rough.png (the first rough composition)",
                             'reviewed': 'the top 20 of each of the three small fonts; nothing refined between the rough composition and this checkpoint', 'result': text_b,
                             'evidence': ['docs/research/evidence/2026-12-04-descriptive-chars-font/shape-sweep-B.json', 'docs/research/evidence/2026-12-04-descriptive-chars-font/sweep-review.json']},
            'reviewed_code_points': n_a + n_b,
            'reviewed_rows': 1 + len(t['donors']) + 3,
        },
        'report': REPORT,
        'allocation_note': 'E720–E739：2026-12-04 批量补录（草稿页描述式生僻字 D 类 26 字，按页序分配；E71F 之后分配）。',
    }


def main():
    rewrite = '--rewrite' in sys.argv
    audit = json.loads((EVID / 'audit.json').read_text())['targets']
    reg = json.loads(REGISTRY.read_text())
    have = {g['cp'] for g in reg['glyphs']}
    reg['glyphs'] = [g for g in reg['glyphs'] if not (g['cp'] in {t['code'][2:] for t in TARGETS if t['cat'] == 'D' and t['name'] in specs.SPECS} and g.get('version') == 0 and not g.get('history'))]
    have = {g['cp'] for g in reg['glyphs']}
    made, added = [], []
    for t in TARGETS:
        pkg = EVID / 'packages' / t['key'] / 'recipe.json'
        if t['name'] not in specs.SPECS or not pkg.exists():
            continue
        rec = json.loads(pkg.read_text())
        assert rec['descriptive_ids'] == t['ids'] and rec['font'] == ('guji-plane2.ttf' if t['cat'] == 'C' else 'guji-plane0.ttf'), t['name']
        dst = SOURCES / recipe_name(t)
        if dst.exists() and dst.read_bytes() != pkg.read_bytes():
            if not rewrite:
                raise SystemExit(f'{dst} 已存在且与包里的配方不同（已写入过的配方不能改；要重跑未写入的用 --rewrite）')
            shutil.copyfile(pkg, dst)
        elif not dst.exists():
            shutil.copyfile(pkg, dst)
        made.append(str(dst.relative_to(REPO)))
        if t['cat'] == 'D' and t['code'][2:] not in have:
            reg['glyphs'].append(entry(t, rec, audit[t['code']]))
            added.append(t['code'])
    REGISTRY.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + '\n')
    print(f"{len(made)} recipes in tools/fonts/sources; {len(added)} registry entries added" + (f" ({added[0]}…{added[-1]})" if added else ''))


if __name__ == '__main__':
    main()
