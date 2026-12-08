# -*- coding: utf-8 -*-
"""Put the built package where the patch tool reads it: the frozen recipe into tools/fonts/sources/ and the PUA entry
U+E741 into the registry (version 0 = registered, not yet written; guji_pua_patch.py raises it). Every text is composed
from the records of the event (common.py, audit.json, crops.json, sweep-review.json, the package recipe); what was the
assistant's to choose says so. Characters outside the BMP are written as escapes (a look-alike literal slipped in once).

    var/venvs/scan-grid/bin/python freeze.py"""
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, HEAD, REGISTRY, REPO, RIGHT, SOURCES, T, ZHA, extension_reviewed, load  # noqa: E402

KIN = '\U000243EF'            # the nearest encoded form
REPORT = 'docs/research/2026-12-08-U+E741火' + RIGHT + '补录报告.md'
USER_DECISION = ('「處理3209頁草稿生僻字〈火' + RIGHT + '〉」（2026-12-08，附草稿文字与原刻截图）。构形与取法沿用用户 2026-12-04 审核模拟后定的两条——'
                 '「字形以模拟的粗组合为起点，再按补录规范 v2 往下做」「D 类 26 字的私有区字位按 U+E720–E739 的页序分配」；'
                 '本字取 E740 之后的下一个空闲位 U+E741 是助手定的，用户尚未审。')
ASSISTANT = ('取法与数是助手定的、与 2026-12-05 的 E720–E739 及 2026-12-07 的 E740 同一套：部件形取同形类比字里最大的那一组的第一个；两部件放不进字面时沿一个轴压缩、承笔画的单位尽量不缩'
             '（k_white 下限 0.20）、分摊由搜索取「变细与拥挤」最少的一种（白的权重 0.6、每部件不少于三分之一字面）；字面 36–1004×−130–848、部件间距 20。')
CN = {'left': '左', 'right': '右'}
CN_FONT = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}
assert [f'U+{ord(c):X}' for c in (HEAD, RIGHT, ZHA, KIN)] == ['U+24229', 'U+22029', 'U+3DE2', 'U+243EF'] and T['code'] == 'U+E741'


def main():
    audit, crop, sweep = load('audit.json'), load('crops.json'), load('sweep-review.json')
    rec = json.loads((EVID / 'package' / 'recipe.json').read_text(encoding='utf-8'))
    assert rec['descriptive_ids'] == T['ids'] and rec['font'] == 'guji-plane0.ttf' and audit['encoding']['verdict'].startswith('not encoded') and sweep['conclusion']['verdict'] == '未发现同形字'
    dst = SOURCES / Path(T['recipe']).name
    if dst.exists():
        raise SystemExit(f'{dst} already exists: a frozen recipe is not rewritten')
    shutil.copyfile(EVID / 'package' / 'recipe.json', dst)
    reg = json.loads(REGISTRY.read_text(encoding='utf-8'))
    assert all(g['cp'] != 'E741' for g in reg['glyphs']) and max(int(g['cp'], 16) for g in reg['glyphs']) == 0xE740
    comps = rec['components']
    how = '；'.join(c['how'] for c in comps)
    kin_ids = audit['identity']['near_kin'][0]['index']
    right_ids = audit['identity']['right_part']['index']
    assert len(kin_ids) == 1 and len(right_ids) >= 1, (kin_ids, right_ids)
    related = [dict(char=HEAD, cp=f'{ord(HEAD):X}', relation=f'本条字头（站方：火部，{audit["identity"]["station_record"]["total_strokes"]} 画；本地 CHISE 快照没有它的 IDS）：目标是他正文里的俗字；字头不是目标，不得代替')]
    for c in comps:
        a = c['analog']
        related.append(dict(char=c['source_char'], cp=c['codepoint'][2:], relation=(
            f"{CN[c['role']]}部件形的来源字（{CN_FONT[c['source_font']]}，IDS {a['ids']}）：取其中第 {','.join(str(i) for i in a['taken'])} 条轮廓（共 {a['of']} 条），同形的类比字 {a['agreeing']} 个；不是目标，不得代替")))
    related.append(dict(char=RIGHT, cp=f'{ord(RIGHT):X}', relation=f'右部件单独成字（Unicode 已收，站方条目「{audit["identity"]["right_part"]["station_entry"]["text_paragraphs"][0]}」）：不是目标，不得代替'))
    related.append(dict(char=KIN, cp=f'{ord(KIN):X}', relation=f'近亲 {kin_ids[0]}（Unicode 已收，plane2 有字形）：右半是 㢴下土，是另一个字；不得代替'))
    related.append(dict(char=ZHA, cp=f'{ord(ZHA):X}', relation=f'本条末句所说「㷢字从{RIGHT}，作{RIGHT}下火」的正字（Unicode 已收）：目标是它的俗字；不得代替'))
    d = audit['draft']
    o1, o2 = d['occurrences']
    cnt = sweep['conclusion']['counts']
    ext = audit['encoding']
    cell = crop['occurrences'][0]
    entry = {
        'cp': 'E741',
        'char': T['ids'],
        'description': (f"康熙 @{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}。"
                        f"本地 CHISE 快照里没有 IDS 为 {T['ids']} 的编码字（含右部件 {RIGHT} U+{ord(RIGHT):X} 的 IDS 都配着别的左旁或包围部件），同部件的近亲 {KIN} U+{ord(KIN):X}（{kin_ids[0]}，右半不同）。"
                        f"按规范 v2 在写入前做了两个检查点的同形字搜索（本字 A 的 {cnt['rows']['A']} 行、B 的 {cnt['rows']['B']} 行，另把 planef 与 plane2 加扫到前 50 名、{cnt['rows']['B50']} 行；按码位去重 {cnt['code_points']['all']} 个逐个复核），未发现同形字。"
                        f"**站方把它写成描述式 {T['token_one_line']}；{USER_DECISION}**"
                        f"**与字头的关系：字头 {HEAD}（站方记火部 {audit['identity']['station_record']['total_strokes']} 画）是本条的字头，本形是它正文里两处「同…」「不作…」所说的字；字头不是目标，不得代替。**"
                        f"**原刻在 @{T['page']} 自右数第 {o1['band_0_based_from_right'] + 1} 带：右小列自上而下第 {o1['row_0_based'] + 1} 格（「正字通云同」之后）与左小列自上而下第 {o2['row_0_based'] + 1} 格（「不作」之后），两处同形；字头刻在自右数第 {audit['position']['headword']['band'] + 1} 带。**"),
        'first_seen': f"kangxi-gold @{T['page']} {HEAD}条",
        'scheme': 'compose',
        'version': 0,
        'source': T['recipe'],
        'source_note': how + '。' + ASSISTANT,
        'verify_image': T['scan_mask'],
        'verify_note': (f"原刻字格的灰度裁片（raw/kangxizidian/pages_original/06.巳集/06_0168_R.jpg，字格框 {cell['cell_box']}；同页另一处 {crop['occurrences'][1]['cell_box']} 的裁片在 queries/occ2-scan-original.png）经阈值 128 二值化、去小于 8 像素的孤立墨点"
                        f"（2026-12-04 批次的 prep_crops.extract，由 ue741/scripts/prep_crop.py 调用）。本版字形对裁片 {rec['verification']['chamfer_to_print_gate']:.3f}（作曲时按写入工具的算法量得，闸值由此定；工具干跑与写入时的读数见 history），"
                        f"闸 {rec['verification']['max_chamfer']} 只作回归绊线"
                        f"（闸值＝本版读数加 0.25 后上取到 0.5）。字形以小字字体自己的部件形为准，不拟合木刻。"),
        'fonts': [f"apps/guji-preview-grid/public/fonts/{rec['font']}"],
        'usage': 'small-only',
        'usage_note': (f"仅用于{T['page']}页小字正文两处，不写大字、plane2、planeF或系统字体；不得用描述式 {T['token_one_line']} 代替，也不得用字头 {HEAD}、"
                       f"右部件单字 {RIGHT}、近亲 {KIN}（{kin_ids[0]}）或分开写的部件「{''.join(T['donors'])}」代替。"),
        'unicode_status': rec['unicode_status'],
        'station_record': (f"站方 {HEAD} {T['headword_cp']} 词条 pua_other={audit['identity']['station_record']['pua_other']}，段落原文「{T['site_para']}」——原刻的两个字格被站方写成带括号的描述式 {T['token_one_line']}。"
                           f"原刻 @{T['page']} 第 {o1['band_0_based_from_right'] + 1} 带（自右数）右小列第 {o1['row_0_based'] + 1} 格（.gj 第 {o1['line_1based']} 行第 {o1['column_1based']} 字起，一行）"
                           f"与左小列第 {o2['row_0_based'] + 1} 格（.gj 第 {o2['line_1based']} 行行末的「〈」、跨到第 {o2['line_1based'] + 1} 行行首；草稿的 26 字换行不是原刻的换列处——原刻右小列到「㷢」止、左小列以「不作」起——两行保留为两行），各一个小字格。"),
        'user_decision': USER_DECISION,
        'related_characters': related,
        'shape_sweep': {
            'spec': 'docs/font-replenishment-spec.md §3.1',
            'tool': 'tools/fonts/guji_font_sweep.py',
            'checkpoint_A': dict(font='guji-planef.ttf', swept=sweep['checkpoints']['A']['fonts']['guji-planef.ttf'], queries=sweep['checkpoints']['A']['queries'],
                                 reviewed=f"the top 5 of each ({cnt['rows']['A']} rows: the user's crop, the two print crops, the two parts as queries)", result=sweep['conclusion']['A'],
                                 evidence=['docs/research/evidence/ue741/shape-sweep-A.json', 'docs/research/evidence/ue741/sweep-review.json']),
            'checkpoint_B': dict(fonts=sweep['checkpoints']['B']['fonts'], query='docs/research/evidence/ue741/queries/rough-first.png (the first rough composition of ids_font_compose)',
                                 reviewed=f"the top 20 of each of the three small fonts ({cnt['rows']['B']} rows); nothing refined between the rough composition and this checkpoint", result=sweep['conclusion']['B'],
                                 evidence=['docs/research/evidence/ue741/shape-sweep-B.json', 'docs/research/evidence/ue741/sweep-review.json']),
            'extension': dict(fonts=sweep['checkpoints']['B50']['fonts'], queries=sweep['checkpoints']['B50']['queries'],
                              reviewed=extension_reviewed(cnt), result=sweep['conclusion']['B50'],
                              evidence=['docs/research/evidence/ue741/shape-sweep-B50.json', 'docs/research/evidence/ue741/sweep-review.json']),
            'reviewed_code_points': cnt['code_points']['all'],
            'rows': cnt['rows'],
            'encoded_form_screening': 'docs/research/evidence/ue741/unihan-screen/ (fire radical, every character Unihan files there)',
        },
        'report': REPORT,
        'allocation_note': 'E741：2026-12-08 单字补录（草稿页描述式生僻字 D 类，E740 之后分配）。',
    }
    reg['glyphs'].append(entry)
    REGISTRY.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('recipe', dst.relative_to(REPO), '| registry entries', len(reg['glyphs']), '| E741 version', entry['version'], '| report', REPORT)


if __name__ == '__main__':
    main()
