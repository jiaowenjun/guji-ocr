# -*- coding: utf-8 -*-
"""The remaining documents of this event: rows and notes inserted at fixed anchors, nothing else touched.

    python3 docs_sync.py                  the working tree
    python3 docs_sync.py --head-blob DIR  the two shared index files on HEAD's versions instead, written into DIR
docs/README.md and docs/research/evidence/README.md are shared with another session (that session committed its own
lines in b1404123); apps/guji-preview-grid/README.md, the spec and the report of 2026-12-04 are not. The Changelog and
the register are not touched here: changelog_entry.py filled them, and that session's commit b1404123 carried them
into HEAD whole (with this event's rows in them) before the rest of this event was committed. Idempotent: what is already there is left as it is.
The note in the report of 2026-12-04 is written into the file itself (that report has a generator of its own; rerunning
it would drop the note)."""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import REPO  # noqa: E402

NAME = '2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告'
REPORT = f'research/{NAME}.md'
EV = '2026-12-07-descriptive-chars-copy'
SHARED = ['docs/README.md', 'docs/research/evidence/README.md']
OWN = ['apps/guji-preview-grid/README.md', 'docs/font-replenishment-spec.md', 'docs/research/2026-12-04-草稿頁描述式生僻字補錄報告.md']

ROW_OLD = '另 3 个因找到同形字未写；正文尚未替换 |'
ROW_NEW = '另 3 个因找到同形字未写（2026-12-07 已补，见下一行）；正文当时未替换（2026-12-07 已替换，见下一行） |'
ROW_ADD = (f'| 查草稿页描述式生僻字的收尾：3 个因找到同形字停下的 C 类字（U+32746、U+317AB、U+30007）按用户决定把现成字形整字复制到标准码位（与供体字形逐字节相同）；'
           f'44 页正文里的 47 处描述式换成字位、edit-history 逐页记录；在校对应用里逐处核对页面显示（47／47） | [草稿页描述式生僻字同形字复制与正文替换报告]({REPORT}) |')
EV_OLD = ('另 3 个 C 类字有同形字、未写；', '正文未改；提交号见补录报告开头')
EV_NEW = ('另 3 个 C 类字有同形字、未写（2026-12-07 已复制补上）；', '正文未改（2026-12-07 已替换，见下一段）；提交号见补录报告开头')
EV_ADD = (f'复制与替换证据：**[草稿页描述式生僻字同形字复制与正文替换报告](../{REPORT})**（3 个 C 类字在 2026-12-04 找到同形字而停下，2026-12-07 按用户决定把现成字形整字复制到标准码位 '
          f'U+32746／U+317AB／U+30007（plane2，字形与供体逐字节相同）；同日把 44 页草稿正文里的 47 处描述式换成字位，edit-history 逐页记 `script.descriptive-chars`；'
          f'在校对应用里 47／47 处核对页面显示），证据在 [{EV}/]({EV}/README.md)：[补前审计]({EV}/audit.json)、[同形字复核]({EV}/shape-sweep-recheck.json)、'
          f'[写入核验]({EV}/patch-verification.json)、[正文替换]({EV}/annotation.json)、[真实应用核对]({EV}/app-check-compare.json)、[测试与构建]({EV}/regression.json)。')
README_ROW_OLD = '**U+31ECB v1**〈⿰羊毛〉（@2841） |'
README_ROW_NEW = '**U+31ECB v1**〈⿰羊毛〉（@2841）、**U+32746 v1**〈⿰山不〉（@1473）、**U+317AB v1**〈⿰忄柬〉（@1945）、**U+30007 v1**〈⿰丂丂〉（@2766） |'
README_WHY_OLD = '后五个是 2026-12-05 草稿页描述式生僻字的 C 类字（Unicode 已收、四份字体都没有字形） |'
README_WHY_NEW = ('U+2EC1F 至 U+31ECB 五个是 2026-12-05 草稿页描述式生僻字的 C 类字（Unicode 已收、四份字体都没有字形）；'
                  '后三个是同一批里找到同形字的 C 类字，2026-12-07 按用户决定把现成字形整字复制过来（与供体字形逐字节相同） |')
README_TEXT_OLD = '**正文尚未替换**：这 47 处描述式仍在草稿 `.gj` 里，渲染图上仍占格。同一批的 U+30007、U+32746、U+317AB 因找到同形字未写。'
README_TEXT_NEW = (f'**正文已于 2026-12-07 替换**：47 处描述式换成了上述字位（页仍是草稿，逐页记在 edit-history 里），并在校对应用里逐处核对过页面显示；'
                   f'同一批的 U+30007、U+32746、U+317AB 在 2026-12-04 因找到同形字未写，2026-12-07 按用户决定把现成字形整字复制到 plane2 的标准码位（见上表）。'
                   f'见 [同形字复制与正文替换报告](../../docs/{REPORT})。')
SPEC_ANCHOR = '- 采用现成码位：不写字体、不进注册表、不动缓存戳；保留本步的证据，在证据索引记一行“未补录·采用现成码位”，草稿按授权替换。\n'
SPEC_ADD = ('- 复制现成字形到目标码位（先例 2026-12-07：U+30007、U+32746、U+317AB，同形字在 planef 的厂商私有码位或另一个标准码位上，正文该用的是目标标准码位）：'
            '用户决定后，把同形字的字形整字复制到目标码位，不平移、不缩放。配方写成单部件的 compose（`construction: copy-glyph-v1`，部件 `kind: copy`，'
            '`approved_glyph` 取供体字形的轮廓数据、含 TrueType 指令），走 `guji_std_patch.py` 的标准流程（干跑、写入、四层验收、留痕）；跨字体复制前先核对两份字体的 '
            '`fpgm`／`prep`／`cvt ` 表逐字节相同，指令的含义才不变。与上一条不同：要写字体、动缓存戳；标准码位仍不进注册表，与原刻的 chamfer 只作回归绊线。\n')
PREV_HEAD = '版本：全部 compose v1。字體提交：`ca360e3d2a1d2090282e6e87bc12b6f4d6c652b9`；文檔回填提交為回填提交自身（不自引）。\n'
PREV_NOTE = (f'\n> **後記（2026-12-07）**：這裏說的「3 個字沒有寫」「正文沒有改」「頁面上還看不到這些字」都已成過去——3 個同形字已按用戶決定整字複製到標準碼位，'
             f'44 頁正文裏的 47 處描述式已換成字位，並在校對應用裏逐處核對過，見[同形字複製與正文替換報告]({NAME}.md)。下文保持 2026-12-05／06 的原貌。\n')


def once(text, old, new):
    assert text.count(old) == 1, (text.count(old), old[:40])
    return text.replace(old, new)


def after_line_with(text, start, addition):
    lines = text.split('\n')
    i = [k for k, l in enumerate(lines) if l.startswith(start)]
    assert len(i) == 1, (start, len(i))
    lines.insert(i[0] + 1, addition)
    return '\n'.join(lines)


def docs_index(text):
    if REPORT in text:
        return text
    text = once(text, ROW_OLD, ROW_NEW)
    return after_line_with(text, '| 查草稿页 49 处 `〈…〉` 描述式的正式补录：', ROW_ADD)


def evidence_index(text):
    if EV_ADD.split('**')[1] in text:
        return text
    for old, new in zip(EV_OLD, EV_NEW):
        text = once(text, old, new)
    return after_line_with(text, '补录证据：**[草稿页描述式生僻字补录报告]', EV_ADD)


def app_readme(text):
    if '**U+32746 v1**' in text:
        return text
    text = once(text, README_ROW_OLD, README_ROW_NEW)
    text = once(text, README_WHY_OLD, README_WHY_NEW)
    return once(text, README_TEXT_OLD, README_TEXT_NEW)


def spec(text):
    return text if '复制现成字形到目标码位' in text else once(text, SPEC_ANCHOR, SPEC_ANCHOR + SPEC_ADD)


def previous_report(text):
    return text if '後記（2026-12-07）' in text else once(text, PREV_HEAD, PREV_HEAD + PREV_NOTE)


def main():
    blob_dir = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == '--head-blob' else None
    assert len(sys.argv) == 1 or blob_dir, __doc__
    for path, fn in (('docs/README.md', docs_index), ('docs/research/evidence/README.md', evidence_index)):
        if blob_dir is None:
            (REPO / path).write_text(fn((REPO / path).read_text()), encoding='utf-8')
            print('written', path)
        else:
            base = subprocess.run(['git', 'show', f'HEAD:{path}'], cwd=str(REPO), capture_output=True, text=True, check=True).stdout
            out = blob_dir / Path(path).name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(fn(base), encoding='utf-8')
            print('blob', out)
    for path, fn in (('apps/guji-preview-grid/README.md', app_readme), ('docs/font-replenishment-spec.md', spec), ('docs/research/2026-12-04-草稿頁描述式生僻字補錄報告.md', previous_report)):
        if blob_dir is not None:
            continue                                             # no other session's lines in these three: the working tree is what gets committed
        (REPO / path).write_text(fn((REPO / path).read_text()), encoding='utf-8')
        print('written', path)


if __name__ == '__main__':
    main()
