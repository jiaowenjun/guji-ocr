# -*- coding: utf-8 -*-
"""Put the built package where the patch tool reads it: the frozen recipe into tools/fonts/sources/ and the PUA entry
U+E740 into the registry (version 0 = registered, not yet written; guji_pua_patch.py raises it). Every text is composed
from the records of the event (common.py, audit.json, crops.json, sweep-review.json, the package recipe); what was the
assistant's to choose says so. Characters outside the BMP are written as escapes (a look-alike literal slipped in once).

    var/venvs/scan-grid/bin/python freeze.py"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REGISTRY, REPO, SOURCES, T, load  # noqa: E402

HEAD = '\U00023D8C'            # the headword of the entry
LEFT_SOURCE = '\U0002654C'     # 𦕌 ⿰氏耳, the compound the left form is taken from
KIN_PU = '\U00022F15'          # 𢼕 ⿰氐攵
KIN_QIAN = '\U0002388E'        # 𣢎 ⿰氏欠
REPORT = 'docs/research/2026-12-07-U+E740氏攵补录报告.md'
USER_DECISION = ('「处理3010页草稿生僻字〈氏攵〉」（2026-12-07，附原刻截图）。构形与取法沿用用户 2026-12-04 审核模拟后定的两条——'
                 '「字形以模拟的粗组合为起点，再按补录规范 v2 往下做」「D 类 26 字的私有区字位按 U+E720–E739 的页序分配」；'
                 '本字取 E739 之后的下一个空闲位 U+E740 是助手定的，用户尚未审。')
ASSISTANT = ('取法与数是助手定的、与 2026-12-05 的 E720–E739 同一套：部件形取同形类比字里最大的那一组的第一个；两部件放不进字面时沿一个轴压缩、承笔画的单位尽量不缩'
             '（k_white 下限 0.20）、分摊由搜索取「变细与拥挤」最少的一种（白的权重 0.6、每部件不少于三分之一字面）；字面 36–1004×−130–848、部件间距 20。')
CN = {'left': '左', 'right': '右'}
CN_FONT = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}
assert [f'U+{ord(c):04X}' for c in HEAD] == ['U+23D8C'] and ord(LEFT_SOURCE) == 0x2654C and ord(KIN_PU) == 0x22F15 and ord(KIN_QIAN) == 0x2388E


def main():
    audit, crop, sweep, rec = load('audit.json'), load('crops.json'), load('sweep-review.json'), json.loads((EVID / 'package' / 'recipe.json').read_text(encoding='utf-8'))
    assert rec['descriptive_ids'] == T['ids'] and rec['font'] == 'guji-plane0.ttf' and audit['encoding']['verdict'].startswith('not encoded')
    dst = SOURCES / 'e740-songti-v1.json'
    src = EVID / 'package' / 'recipe.json'
    if dst.exists():
        raise SystemExit(f'{dst} already exists: a frozen recipe is not rewritten')
    shutil.copyfile(src, dst)
    reg = json.loads(REGISTRY.read_text(encoding='utf-8'))
    assert all(g['cp'] != 'E740' for g in reg['glyphs']) and max(int(g['cp'], 16) for g in reg['glyphs']) == 0xE739
    comps = rec['components']
    how = '；'.join(c['how'] for c in comps)
    related = [dict(char=HEAD, cp='23D8C', relation=f'本条字头（{T["headword_ids"]}，「汶」的异体）：目标是他右边那半个单独成字；不是目标，不得代替')]
    for c in comps:
        a = c['analog']
        related.append(dict(char=c['source_char'], cp=c['codepoint'][2:], relation=(
            f"{CN[c['role']]}部件形的来源字（{CN_FONT[c['source_font']]}，IDS {a['ids']}）：取其中第 {','.join(str(i) for i in a['taken'])} 条轮廓（共 {a['of']} 条），同形的类比字 {a['agreeing']} 个；不是目标，不得代替")))
    related.append(dict(char=KIN_PU, cp='22F15', relation='近亲 ⿰氐攵（Unicode 已收，plane2 有字形）：左半多一笔底横，是另一个字；不得代替'))
    related.append(dict(char=KIN_QIAN, cp='2388E', relation='近亲 ⿰氏欠（Unicode 已收）：右半是 欠；不得代替'))
    d = audit['draft']
    entry = {
        'cp': 'E740',
        'char': T['ids'],
        'description': (f"康熙 @{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}。"
                        f"本地 CHISE 快照里没有 IDS 为 {T['ids']} 的编码字，同部件的近亲各有不同：{KIN_PU} U+22F15（⿰氐攵，多一笔底横）、{KIN_QIAN} U+2388E（⿰氏欠）。"
                        f"按规范 v2 在写入前做了两个检查点的同形字搜索（本字 A 的 15 个、B 的 60 个候选逐个复核），未发现同形字。"
                        f"**站方把它写成描述式 {T['token_one_line']}；{USER_DECISION}**"
                        f"**与字头的关系：字头 {HEAD}（CHISE 记作 {T['headword_ids']}）是「汶」的异体，本形是它右半单独成字；字头不是目标，不得代替。**"
                        f"**原刻在字头左半下方第一个小字格（原始图 06_0068_L.jpg，自右数第 2 带左小列，字头占第 3–4 行、本格在第 5 行）。**"),
        'first_seen': f"kangxi-gold @{T['page']} {HEAD}条",
        'scheme': 'compose',
        'version': 0,
        'source': T['recipe'],
        'source_note': how + '。' + ASSISTANT,
        'verify_image': T['scan_mask'],
        'verify_note': (f"原刻字格的灰度裁片（raw/kangxizidian/pages_original/06.巳集/06_0068_L.jpg，字格框 {crop['cell_box']}）经阈值 128 二值化、去小于 8 像素的孤立墨点"
                        f"（2026-12-04 批次的 prep_crops.extract，由 ue740/scripts/prep_crop.py 调用）。本版字形对裁片 {rec['verification']['chamfer_to_print_gate']:.3f}（作曲时按写入工具的算法量得，闸值由此定；工具干跑与写入时的读数见 history），"
                        f"闸 {rec['verification']['max_chamfer']} 只作回归绊线"
                        f"（闸值＝本版读数加 0.25 后上取到 0.5）。字形以小字字体自己的部件形为准，不拟合木刻。"),
        'fonts': [f"apps/guji-preview-grid/public/fonts/{rec['font']}"],
        'usage': 'small-only',
        'usage_note': (f"仅用于{T['page']}页小字正文一处，不写大字、plane2、planeF或系统字体；不得用描述式 {T['token_one_line']} 代替，也不得用字头 {HEAD}、"
                       f"近亲 {KIN_PU}（⿰氐攵）、{KIN_QIAN}（⿰氏欠）或分开写的部件「{''.join(T['donors'])}」代替。"),
        'unicode_status': rec['unicode_status'],
        'station_record': (f"站方 {HEAD} {T['headword_cp']} 词条 pua_other={audit['identity']['station_record']['pua_other']}，段落原文「{T['site_para']}」——原刻的一个字格被站方写成带括号的描述式 {T['token_one_line']}。"
                           f"原刻 @{T['page']} 字头左半下方第一个小字格（.gj 第 {d['token_line0'] + 1} 行第 {d['token_column0'] + 1} 字起、跨到第 {d['token_line0'] + 2} 行第 1 字：第 {d['token_line0'] + 1} 行是带内右小列、"
                           f"第 {d['token_line0'] + 2} 行是左小列，站方的断行处就是原刻的断列处），一个小字格。"),
        'user_decision': USER_DECISION,
        'related_characters': related,
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md §3.1',
            'tool': 'tools/fonts/guji_font_sweep.py',
            'checkpoint_A': dict(font='guji-planef.ttf', swept=sweep['checkpoints']['A']['fonts']['guji-planef.ttf'], queries=['e740-scan-original', 'donor-U+6C0F', 'donor-U+6535'],
                                 reviewed='the top 5 of each (the grey print crop and every character the description names)', result=sweep['conclusion']['A'],
                                 evidence=['docs/research/evidence/ue740/shape-sweep-A.json', 'docs/research/evidence/ue740/sweep-review.json']),
            'checkpoint_B': dict(fonts=sweep['checkpoints']['B']['fonts'], query='docs/research/evidence/ue740/queries/rough-first.png (the first rough composition of ids_font_compose)',
                                 reviewed='the top 20 of each of the three small fonts; nothing refined between the rough composition and this checkpoint', result=sweep['conclusion']['B'],
                                 evidence=['docs/research/evidence/ue740/shape-sweep-B.json', 'docs/research/evidence/ue740/sweep-review.json']),
            'reviewed_code_points': sweep['conclusion']['reviewed_code_points'],
        },
        'report': REPORT,
        'allocation_note': 'E740：2026-12-07 单字补录（草稿页描述式生僻字 D 类，E720–E739 之后分配）。',
    }
    reg['glyphs'].append(entry)
    REGISTRY.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('recipe', dst.relative_to(REPO), '| registry entries', len(reg['glyphs']), '| E740 version', entry['version'])


if __name__ == '__main__':
    main()
