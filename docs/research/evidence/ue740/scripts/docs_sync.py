# -*- coding: utf-8 -*-
"""Enter this event in the documents (简体，仓库文档的惯例): the Changelog (a status row and an event block), the register
(header count, row 52, the plane0 hash baseline), the documentation index, the evidence index and the app's README. Every
number is read from the records; the commit hash is not known yet, so the two places that name it carry the placeholder
「待提交」 (a backfill script replaces it after the commit). Each insertion is anchored on text that must be there exactly
once, and a second run finds its own text and changes nothing.

    python3 docs_sync.py          (after regression.py: the documents quote its numbers)"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, REPO, T  # noqa: E402

CHANGELOG = REPO / 'docs/font-changelog.md'
REGISTER = REPO / 'docs/font-operations.md'
DOCS_INDEX = REPO / 'docs/README.md'
EVID_INDEX = REPO / 'docs/research/evidence/README.md'
APP_README = REPO / 'apps/guji-preview-grid/README.md'
REPORT_REL = 'research/2026-12-07-U+E740氏攵补录报告.md'
HEAD = '\U00023D8C'
KIN_PU, KIN_QIAN, LEFT_SRC, RIGHT_SRC = '\U00022F15', '\U0002388E', '\U0002654C', '\U00003A7F'
assert [ord(c) for c in (HEAD, KIN_PU, KIN_QIAN, LEFT_SRC, RIGHT_SRC)] == [0x23D8C, 0x22F15, 0x2388E, 0x2654C, 0x3A7F]
ROW = 52
PENDING_PHRASE = '字体提交与文档回填提交：**待提交**。'
PENDING_CELL = f'| 待提交 | [补录报告]({REPORT_REL}) |'
EV = 'research/evidence/ue740'


def load(name):
    return json.loads((EVID / name).read_text(encoding='utf-8'))


def recs(name):
    return [json.loads(l) for l in (EVID / name).read_text(encoding='utf-8').splitlines() if l.strip()]


def k(n):
    return f'{n:,}'


def once(text, anchor):
    assert text.count(anchor) == 1, ('anchor not exactly once', anchor[:60], text.count(anchor))
    return text.index(anchor)


def insert_after(text, anchor, block):
    if block in text:
        return text, False
    i = once(text, anchor) + len(anchor)
    return text[:i] + block + text[i:], True


def insert_before(text, anchor, block):
    if block in text:
        return text, False
    i = once(text, anchor)
    return text[:i] + block + text[i:], True


def regression_lines():
    r = load('regression.json')
    assert r.get('all_steps_ran') and r.get('summary'), 'regression.py has not run all its steps'
    s = r['summary']
    tools, app, lint, build, idst, ds, js, dc, cp = (r.get(n) or {} for n in ('tools_tests', 'app_tests', 'lint', 'build', 'ids_font_tools', 'dataset_verifier', 'json', 'diff_check', 'codepoints'))
    app_txt = (f"应用 vitest {app.get('tests')}，失败 {len(app.get('failed', []))} 条：基点既有（1111／1604／1740 三页，`comment-out.spec.ts`，在 HEAD 的导出上同样失败）{len(app.get('known_failures', []))} 条")
    if app.get('other_pages'):
        pages = sorted({p for f in app['other_pages'] for p in __import__('re').findall(r'\d{4}\.gj', f['case'])})
        app_txt += f"、点名其他页 {len(app['other_pages'])} 条（{'／'.join(pages)}，加页流程未入库的新页，不是本事件的）"
    app_txt += f"、本事件须负责的 {len(app.get('new_failures', []))} 条"
    if r.get('vitest_timeout_rerun'):
        app_txt += f"；全语料那条单独重跑{'通过' if r['vitest_timeout_rerun'].get('passed') else '未通过'}"
    parts = [f"tools 测试（scan-grid venv，unittest）{k(tools['ran'])} 条{'全过' if tools.get('passed') else tools.get('result')}",
             app_txt, f"oxlint {lint.get('result')}",
             f"`tsc -b && vite build` {'通过（dist 的 CSS 里有新缓存戳）' if build.get('passed') else '未通过'}",
             f"ids-font-tools 测试{'与构建通过' if idst.get('passed') else '或构建未通过'}（它的 plane0 范围 U+E701-E864 已覆盖 E740，`gujiRanges.ts` 未重生成）",
             f"生产解析器对页面清单快照（{k(ds['snapshot']['pages'])} 页，含本事件改的 3010 页）解析{'通过' if ds.get('parser', {}).get('exit') == 0 else '未通过'}，数据集自检 `verify_dataset.py` 在快照上除 {ds.get('one_line_pages')} 个空白页的「派生为空」外{'全部通过' if ds.get('passed') else '未全部通过'}",
             f"JSON／JSONL {js.get('files')} 份（JSONL {k(js.get('jsonl_records', 0))} 条记录）校验{'通过' if js.get('passed') else '未通过'}",
             f"`git diff --check` {'通过' if dc.get('passed') else '未通过'}",
             f"码位审计{'通过' if cp.get('passed') else '未通过'}（本事件自己写的文字与记录里，增补平面的字只有本字的四个相关字和该页站方登记的其他字头，没有形近的那个错字；3010.gj 的私有区字只有 U+E740、描述式括号 0 个）"]
    line = '；'.join(parts)
    if not r.get('all_passed'):
        failed = [n for n, ok in s.items() if not ok]
        line += f"。**未通过的步骤：{'、'.join(failed)}**"
    return line, r


def main():
    audit, build, sweep, ver, browser, ann, cmp_ = load('audit.json'), load('build-log.json'), load('sweep-review.json'), load('patch-verification.json'), load('browser.json'), load('annotation.json'), load('app-check-compare.json')
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E740')
    tool = recs('patch-results.jsonl')[-1]['result']
    dry = recs('dry-run.jsonl')
    before = audit['coverage_before']['guji-plane0.ttf']
    chk, c = ver['checks'], build['checks']
    occ = cmp_['occurrences'][0]
    reg_line, regress = regression_lines()
    assert ver['all_passed'] and browser['check']['passed'] == 1 and ann['verification']['all_passed'] and cmp_['all_passed']
    stamp = entry['history'][-1]['cache_version']
    at = entry['history'][-1]['at']
    date_cell = at                                     # 2026-12-07T20:50:10+08:00, as row 51 writes it
    blob = subprocess.run(['git', 'ls-tree', 'HEAD', 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=str(REPO), capture_output=True, text=True, check=True).stdout.split()[2]
    assert blob == 'cc98bd2246b5830e170278bb8acff093878b075b', blob            # HEAD cf43183c's pre-event blob
    left, right = build['components']
    changed, files = [], []

    def save(path, text, was):
        if text != was:
            path.write_text(text, encoding='utf-8')
            changed.append(path.relative_to(REPO).as_posix())

    # ------------------------------------------------------------------ Changelog
    was = text = CHANGELOG.read_text(encoding='utf-8')
    status_row = (f"| **PUA U+E740** | @{T['page']} {HEAD} U+23D8C 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}；本地 CHISE 无此 IDS（近亲 {KIN_PU} U+22F15 是 ⿰氐攵、多一笔底横，{KIN_QIAN} U+2388E 是 ⿰氏欠）；"
                  f"按规范 v2 做了两个检查点的同形字搜索（{sweep['conclusion']['reviewed_code_points']} 个候选逐个复核），三份小字字体未发现同形字；**仅 guji-plane0**，登记 v{entry['version']}；字形＝{left['summary']}；{right['summary']}；"
                  f"**字位是助手在 E739 之后取的下一个空闲位，用户尚未审** | [补录报告]({REPORT_REL}) |\n")
    text, did = insert_after(text, '| 字位 | 来源及当前状态 | 详报 |\n| --- | --- | --- |\n', status_row)
    block = f"""### {at[:19].replace('T', ' ')} — 新增 U+E740〈⿰氏攵〉小字（@3010 草稿页描述式生僻字，D 类单字）

- 来源：@{T['page']} {HEAD} U+23D8C 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}——用户 2026-12-07：「处理{T['page']}页草稿生僻字〈氏攵〉」（附原刻截图）。不在 2026-12-05 批次（#49）的 49 处盘点之内（3010 是之后加页流程新加的页）。本地 CHISE 快照与 IDS 索引里都没有 IDS 为 ⿰氏攵（或 ⿰氏攴）的编码字；近亲 {KIN_PU} U+22F15（⿰氐攵，多一笔底横）、{KIN_QIAN} U+2388E（⿰氏欠）各是另一个字。
- 同形字搜索（规范 v2 §3.1，写入之前）：检查点 A（planef 42,520 码；原刻灰度裁片＋部件 氏、攵，各前 5，15 个）、检查点 B（plane0 29,044／plane2 61,128／planef 42,520 码；作曲器第一版粗组合各前 20，60 个），75 个候选逐个记了读法，未发现同形字；码位搜索看不到的另查了：GSUB（plane0 与大字只有 `vert`，不触及部件与字头）、format-14 cmap（没有）、plane0 的 95 个无码字形（最近 2.589）。
- 字形：{left['how']}；{right['how']}。{c['contours']} 条轮廓、{c['points']} 个点，框 {c['box']}，hmtx {chk['metrics']['hmtx']}、vmtx {chk['metrics']['vmtx']}。取法与数与 U+E720–E739 同一套（助手定的）。**字位 U+E740 是助手在 E739 之后取的下一个空闲位，用户尚未审。**
- 仅 guji-plane0，不写大字、plane2、planef，系统字体不同步：`{tool['sha256_before'][:12]}…`→`{tool['sha256_after']}`，{k(tool['bytes_before'])}→{k(tool['bytes_after'])} B，cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}、glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}。按哈希备份 `{ver['backup']}`，机器流水已记。
- 干跑 {len(dry)} 次全过（第一次在冻结配方更正之前、第二次之后，读数相同）；正式写入 {at}（`guji_pua_patch.py --cp E740 --cache-version …-e740-1`：按哈希备份、`verify_addition`、原子替换、流水）。chamfer {tool['chamfer']}（闸＝作曲读数 {build['verification']['chamfer_to_print_gate']} 加 0.25 上取 0.5，只作回归绊线——字形以字体自己的部件形为准，不拟合木刻）。写入后独立检查（对按哈希命名的补前备份）：{k(chk['glyph_order_before'])} 个既有字形／度量逐字节相同，字节有变的表只有 {', '.join(chk['tables_whose_bytes_changed'])}；新字形与冻结轮廓逐点相同、重放相同；闸分重算仍是 {chk['gate']['chamfer_recomputed']}；全部通过。
- 应用渲染（无头 Chrome，对着应用自己的 `@font-face` 与新缓存戳）：1/1。缓存戳 plane0 `?v=…{stamp[-22:]}`。真实应用（用户的 dev server，只读）：@3010 的 U+E740 在渲染矩阵里 1/1，与字体字形的归一化互相关 {occ['ncc_own']}（最近的别的字 {occ['best_other']['ncc']}），浏览器自报由 plane0 网络字体绘制。
- 正文替换：3010.gj 的 `〈氏⏎攵〉` 换成 U+E740，**保留两行**——原刻右小列到「从」止、目标字格是左小列的第一格，站方的断行处就是原刻的断列处：第 12 行「{ann['replacement']['lines_after'][0]}」、第 13 行以 U+E740 起；页仍是草稿，清单不动。先替换 `.gj`（sha256 `{ann['before_sha256'][:12]}…`→`{ann['after_sha256']}`），再往 edit-history 追加 1 条（`script.descriptive-chars`，ops 的 insert 是换行加字位），`edit_history.py --pages 3010` 重放通过。3010.gj 与其历史文件是加页流程未入库的新页，这次改动留在工作区。
- 工程回归：{reg_line}。
- 本轮抓到并更正的三处（另：链接检查发现证据索引里 9 个报告链接多写了一层 `research/`，其中 8 个是此前各次留下的，一并改正）：冻结配方里字头曾写成形近的 U+2368C（重建配方包、与冻结文件比对时抓到，写入前重新冻结）；审计的行号字段起初差一位（注册表的 station_record 跟着更正）；曾设想把跨两行的描述式并成一行，对原刻放大核对后否决。
- {PENDING_PHRASE}
- **[完整报告]({REPORT_REL})** · [补前审计]({EV}/audit.json) · [同形字复核]({EV}/sweep-review.json) · [写入核验]({EV}/patch-verification.json) · [浏览器验收]({EV}/browser.json) · [正文替换]({EV}/annotation.json) · [真实应用核对]({EV}/app-check-compare.json) · [测试与构建]({EV}/regression.json)

"""
    text, did2 = insert_after(text, '## 正式变更记录（由新到旧）\n\n', block)
    assert text.count('| **PUA U+E740** |') == 1 and text.count('— 新增 U+E740〈⿰氏攵〉小字') == 1, 'the status row and the block heading must each be there once'
    save(CHANGELOG, text, was)

    # ------------------------------------------------------------------ register
    was = text = REGISTER.read_text(encoding='utf-8')
    old_head = '按页序分配，2026-12-05）**，和标准码位小字'
    new_head = f'按页序分配，2026-12-05）、U+E740 v1〈⿰氏攵〉（@{T["page"]} 草稿页描述式生僻字单字，2026-12-07）**，和标准码位小字'
    if new_head not in text:
        text = text.replace(old_head, new_head)
        once(text, new_head)
    old_count, new_count = '当前正式补录共七十四项：', '当前正式补录共七十五项：'
    if new_count not in text:
        assert text.count(old_count) == 1
        text = text.replace(old_count, new_count)
    row = (f"| {ROW} | {date_cell} | 新增小字 PUA **U+E740 v1〈⿰氏攵〉**（@{T['page']} {HEAD} U+23D8C 条「{T['site_para']}」里的描述式；草稿页描述式生僻字 D 类单字，不在 #49 的 26 字之内；"
           f"**字位是助手在 E739 之后取的下一个空闲位，用户尚未审**）；同形字搜索 A 15／B 60 个候选逐个复核；字形＝字体自己的部件形（左取 plane2 {LEFT_SRC} U+2654C 的氏，沿 x 434→430；右取 plane0 {RIGHT_SRC} U+3A7F 的攵，沿 x 578→518）；"
           f"同日把 3010.gj 里的描述式换成字位（edit-history 记 `script.descriptive-chars`，保留原刻的两行；该页与它的历史文件是加页流程尚未入库的新页）；缓存戳 plane0 `?v=…{stamp[-22:]}` "
           f"| guji-plane0.ttf；系统未同步；SHA `{tool['sha256_before']}`→`{tool['sha256_after']}`，{k(tool['bytes_before'])}→{k(tool['bytes_after'])} B "
           f"| chamfer {tool['chamfer']}（闸＝作曲读数 {build['verification']['chamfer_to_print_gate']}＋0.25 上取 0.5，回归绊线）；cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}、glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}；"
           f"既有字形／度量逐字节相同（对按哈希命名的补前备份）；新字形与冻结轮廓逐点相同、重放相同；干跑 {len(dry)}／{len(dry)}；无头 Chrome 1/1；真实应用 1/1；{reg_line}。 {PENDING_CELL} |\n")
    anchor51 = next(l for l in text.split('\n') if l.startswith('| 51 | 2026-12-07T13:38:38+08:00 |')) + '\n'
    text, _ = insert_before(text, anchor51, row)
    old_base = f"- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（{k(before['bytes'])} B，#49 新增 U+E720–E739（26 个），保留下列全部；"
    new_base = f"- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（{k(tool['bytes_after'])} B，#{ROW} 新增 U+E740 v1，#49 新增 U+E720–E739（26 个），保留下列全部；"
    if new_base not in text:
        text = text.replace(old_base, new_base)
        once(text, new_base)
    old_hash = f"\n  `{before['sha256']}`\n  （#49 前："
    new_hash = (f"\n  `{tool['sha256_after']}`\n  （#{ROW} 前：`{before['sha256']}`，{k(before['bytes'])} B；补前 blob `{blob}`；按哈希备份与完整证据见 #{ROW} 详报）\n  （#49 前：")
    if new_hash not in text:
        assert text.count(old_hash) == 1
        text = text.replace(old_hash, new_hash)
    save(REGISTER, text, was)

    # ------------------------------------------------------------------ documentation index
    was = text = DOCS_INDEX.read_text(encoding='utf-8')
    row = (f"| 查 @{T['page']} 草稿页描述式生僻字〈氏攵〉的处理（原刻 ⿰氏攵、未编码 → 小字 PUA U+E740；两个检查点 75 个候选无同形字；"
           f"**原刻的换列处就是站方的断行处，正文替换保留两行**；形近字面值写错码位的教训） | [U+E740 补录报告]({REPORT_REL}) |\n")
    anchor = f"[草稿页描述式生僻字同形字复制与正文替换报告](research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md) |\n"
    text, _ = insert_after(text, anchor, row)
    tree_old = "    ├── 2026-12-07-U+23E27𣸧补录报告.md           @3014 深字头古文的大字补录（同档五成员；㴱甄别否证视觉误判）\n"
    tree_new = f"    ├── 2026-12-07-U+E740氏攵补录报告.md           @{T['page']} 草稿页描述式生僻字 ⿰氏攵 的小字补录（D 类单字；原刻断列处即站方断行处）\n"
    text, _ = insert_before(text, tree_old, tree_new)
    save(DOCS_INDEX, text, was)

    # ------------------------------------------------------------------ evidence index
    was = text = EVID_INDEX.read_text(encoding='utf-8')
    para = (f"新增字体证据：**[U+E740 补录报告](../{REPORT_REL.replace('research/', '', 1)})**（@{T['page']} {HEAD} U+23D8C 条「{T['site_para']}」里站方写成描述式的 ⿰氏攵，小字 PUA，草稿页描述式生僻字 D 类单字；"
            f"**原刻的换列处就是站方的断行处**——正文替换保留两行；**冻结配方里字头曾写成形近的 U+2368C、重建配方包时抓到**；字位 E740 是助手取的、用户尚未审），"
            f"对应 [补前快照]({EVID.name}/audit.json)、[裁片]({EVID.name}/crops.json)、[同形字搜索 A]({EVID.name}/shape-sweep-A.json)／[B]({EVID.name}/shape-sweep-B.json) 与 [复核]({EVID.name}/sweep-review.json)、"
            f"[部件形]({EVID.name}/forms.json) 与 [构形]({EVID.name}/build-log.json)、[干跑]({EVID.name}/dry-run.jsonl)、[写入]({EVID.name}/patch-results.jsonl)、[写入核验]({EVID.name}/patch-verification.json)、"
            f"[浏览器验收]({EVID.name}/browser.json)、[正文替换]({EVID.name}/annotation.json)、[真实应用核对]({EVID.name}/app-check-compare.json)、[测试与构建]({EVID.name}/regression.json)，复核图与字格截图在 [figures/ue740](../figures/ue740/)。\n")
    anchor = "新增字体证据：**[U+23E27 𣸧 补录报告]"
    if '新增字体证据：**[U+E740 补录报告]' not in text:          # the paragraph's opening, whichever version of it is there
        text, _ = insert_before(text, anchor, para)
    # the report links of this index: it lives in docs/research/evidence/, the reports in docs/research/ — eight paragraphs written since
    # 2026-12-02 (several sessions) and the first version of this one wrote `../research/<report>`, which resolves to a
    # directory that does not exist; found by links_check.py on 2026-12-07 and corrected here in the same pass
    fixed = []
    for link in sorted(set(re.findall(r'\]\((\.\./research/[^)#\s]+)\)', text))):
        good = link.replace('../research/', '../', 1)
        if not (EVID_INDEX.parent / link).exists() and (EVID_INDEX.parent / good).exists():
            text = text.replace(f']({link})', f']({good})')
            fixed.append(good)
    out_index_fixed = fixed
    save(EVID_INDEX, text, was)

    # ------------------------------------------------------------------ the app's README
    was = text = APP_README.read_text(encoding='utf-8')
    old = "**U+E720–E739 v1**（草稿页描述式生僻字 26 字，2026-12-05） | 仅项目小字；四十九项都须随本字体与 PUA 登记使用，不同步系统字体 |"
    new = f"**U+E720–E739 v1**（草稿页描述式生僻字 26 字，2026-12-05）、**U+E740 v1**〈⿰氏攵〉（@{T['page']}，2026-12-07） | 仅项目小字；五十项都须随本字体与 PUA 登记使用，不同步系统字体 |"
    if new not in text:
        assert text.count(old) == 1
        text = text.replace(old, new)
    para = (f"U+E740 保存 @{T['page']}「{HEAD}」条「{T['site_para']}」里「从」之后那个形的 `{T['ids']}`：氏取 plane2 {LEFT_SRC} U+2654C（⿰氏耳）的氏部件形（原位原尺寸，沿 x 434→430），"
            f"攵取 plane0 {RIGHT_SRC} U+3A7F（⿰乞攴）的攵部件形（沿 x 578→518）。合体无标准码位（本地 CHISE 快照里没有 IDS 为 ⿰氏攵 的编码字；近亲 {KIN_PU} U+22F15 是 ⿰氐攵、多一笔底横，{KIN_QIAN} U+2388E 是 ⿰氏欠，都不能代替）；"
            f"两个检查点的同形字搜索（{sweep['conclusion']['reviewed_code_points']} 个候选逐个复核）未发现同形字。**站方与草稿把它写成描述式〈氏攵〉**，不得以描述式代替，也不得用字头 {HEAD}、近亲或「氏攵」两字连用代替。"
            f"字位 E740 是助手在 E739 之后取的下一个空闲位、用户尚未审；构形与取法同 U+E720–E739 那一批。**草稿 {T['page']} 页的描述式已换成字位，保留原刻的两行**（右小列「{ann['replacement']['lines_after'][0]}」、左小列以 U+E740 起：站方的断行处就是原刻的断列处）。"
            f"见 [U+E740 补录报告](../../docs/{REPORT_REL})。\n\n")
    anchor = "U+E720–E739 保存草稿页里 26 处站方写成描述式的生僻字（2026-12-05 批量补录"
    text, _ = insert_before(text, anchor, para)
    save(APP_README, text, was)
    print('changed:', changed or 'nothing (already entered)', '| report links corrected in the evidence index:', len(out_index_fixed))
    print('placeholders:', CHANGELOG.read_text(encoding='utf-8').count(PENDING_PHRASE), REGISTER.read_text(encoding='utf-8').count(PENDING_CELL))


if __name__ == '__main__':
    main()
