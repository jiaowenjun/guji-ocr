# -*- coding: utf-8 -*-
"""The one paragraph this event adds to the documentation: in the evidence index (docs/research/evidence/README.md), before
the newest paragraph there, with the facts read from the records. No font was written, so the Changelog, the register, the
application's README and the cache stamps are not touched (spec v2 §5 is about font operations).

    python3 docs_sync.py        inserts the paragraph unless it is there (then changes nothing, after checking that the
                                paragraph in the index is this text); checks that every link of the paragraph resolves;
                                writes <event>/index.json"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import CH, CHENG, EVID, HEAD, REPO, T  # noqa: E402

EVID_INDEX = REPO / 'docs/research/evidence/README.md'
MARK = f"只换码位证据（**未补录·B 类**）：**@{T['page']} `{T['token']}`**"
ANCHOR = "新增字体证据：**[U+E741 补录报告]"
assert ord(CH) == 0x2DE46 and T['code'] == 'U+2DE46' and not [c for c in Path(__file__).read_text(encoding='utf-8') if ord(c) > 0xFFFF]


def main():
    audit = json.loads((EVID / 'audit.json').read_text(encoding='utf-8'))
    ann = json.loads((EVID / 'annotation.json').read_text(encoding='utf-8'))
    cmp_ = json.loads((EVID / 'app-check-compare.json').read_text(encoding='utf-8'))
    reg = json.loads((EVID / 'regression.json').read_text(encoding='utf-8'))
    crops = json.loads((EVID / 'crops.json').read_text(encoding='utf-8'))
    uni = audit['encoding']['unihan']['fields']
    o = cmp_['occurrences'][0]
    occ = audit['position']['occurrence']
    dist = audit['identity']['distances']
    assert ann['verification']['all_passed'] and cmp_['all_passed'] and reg['all_steps_ran'] and reg['all_passed'] and audit['fonts']['production_glyph_is_the_vendor_s']
    assert uni['kRSUnicode'] == '96.6' and uni['kTotalStrokes'] == '10' and uni['kIRG_KSource'] == 'KC-02490'
    assert occ['band'] == 4 and occ['minor'] == 'left' and occ['row_0_based'] == 7
    para = (f"只换码位证据（**未补录·B 类**）：**@{T['page']} `{T['token']}`**（{HEAD} U+{ord(HEAD):X} 条「{T['site_para']}」里站方写成描述式的 {T['ids']}，"
            f"用户 2026-12-08：「處理{T['page']}頁草稿生僻字{T['token']}」（附草稿文字与原刻截图）；"
            f"**Unicode 已编码：U+2DE46（{CH}）**，IDS 索引与回退表都是这个结构（Unihan 玉部 {uni['kRSUnicode'].split('.')[1]} 画、共 {uni['kTotalStrokes']} 画，{uni['kIRG_KSource']}），"
            f"小字 guji-plane2 本来就映射这个码位、字形与原厂第二平面逐字节相同——所以**不写字体、不进注册表、不动缓存戳**，只把草稿的描述式换成码位（盘点口径里的 B 类）。"
            f"原刻那格（自右数第 {occ['band'] + 1} 带的左小列、自上而下第 {occ['row_0_based'] + 1} 格，墨迹框 {occ['ink_box_on_original']}）与 plane2、HanaMinB、原厂第二平面的字形逐部件相同；"
            f"近亲 {CHENG} U+{ord(CHENG):X} 右上是口，是另一个字（距离分不出同形与近亲：大字 {CHENG} 对原刻 {dist[f'guji-large U+{ord(CHENG):04X}']['chamfer_to_the_print']}，"
            f"比本字的小字形 {dist['guji-plane2 U+2DE46']['chamfer_to_the_print']} 还近）。"
            f"真实应用 @{T['page']} 一处核对通过（归一化互相关 {o['ncc_own']}，最近的别的字 {o['best_other']['codepoint']} {o['best_other']['ncc']}，浏览器自报由 {o['font_expected']} 绘制）；"
            f"四份字体、注册表与 `index.css` 跟审计时逐字节相同；生产解析器跑过 {reg['dataset_verifier']['snapshot']['pages']:,} 页的快照、数据集自检通过。"
            f"3500 页与它的历史文件是加页流程未入库的新页，这次替换留在工作区。"
            f"对应 [审计]({EVID.name}/audit.json)、[裁片]({EVID.name}/crops.json)、[身份比对]({EVID.name}/identity.json)、[页面网格]({EVID.name}/grid-3500.json)、"
            f"[替换记录]({EVID.name}/annotation.json) 与 [diff]({EVID.name}/3500.diff)、[真实应用核对]({EVID.name}/app-check-compare.json)、[检查记录]({EVID.name}/regression.json)，"
            f"图在 [figures/p3500](../figures/p3500/)。\n")
    assert para.count(CH) == 1 and 'U+2DE46' in para
    was = text = EVID_INDEX.read_text(encoding='utf-8')
    assert text.count(ANCHOR) == 1, 'the anchor paragraph (the U+E741 event) is not there exactly once'
    changed = False
    if MARK not in text:
        text = text.replace(ANCHOR, para + ANCHOR, 1)
        changed = True
    else:
        old = next(l for l in text.split('\n') if l.startswith(MARK))
        assert old == para.rstrip('\n'), 'the paragraph is there with another text: bring this script and the index to the same text by hand'
    if changed:
        EVID_INDEX.write_text(text, encoding='utf-8')
    links = re.findall(r'\]\(([^)#\s]+)(?:#[^)]*)?\)', para)
    missing = [l for l in links if not (EVID_INDEX.parent / l).exists()]
    out = dict(document=str(EVID_INDEX.relative_to(REPO)), anchor=ANCHOR, inserted=changed, paragraph=para.rstrip('\n'), links=len(links), missing=missing, passed=not missing,
               note='no font was written: the Changelog, the register, the application README and the cache stamps are not touched (spec v2 §5 is about font operations)')
    (EVID / 'index.json').write_text(json.dumps(out, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('changed' if changed else 'nothing (already entered)', '| links', len(links), 'missing', missing)
    raise SystemExit(0 if not missing else 1)


if __name__ == '__main__':
    main()
