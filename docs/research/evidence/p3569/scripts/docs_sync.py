# -*- coding: utf-8 -*-
"""Enter this event in the documents (简体，仓库文档的惯例): the Changelog (a status row and an event block), the register
(header count, the next row, the plane0 hash baseline), the documentation index, the evidence index and the app's README.
Every number is read from the records; the commit hash is not known yet, so the two places that name it carry the
placeholder 「待提交」 (a backfill script replaces it after the commit). Each insertion is anchored on text that must be
there exactly once, and a second run finds its own text and changes nothing. Another session entered its own event
(U+28AF9, row 53) in the same documents earlier the same day: the row number here is the next free one, read from the file.

    python3 docs_sync.py          (after regression.py: the documents quote its numbers)"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, HEAD, REPO, RIGHT, T, load  # noqa: E402

CHANGELOG = REPO / 'docs/font-changelog.md'
REGISTER = REPO / 'docs/font-operations.md'
DOCS_INDEX = REPO / 'docs/README.md'
EVID_INDEX = REPO / 'docs/research/evidence/README.md'
APP_README = REPO / 'apps/guji-preview-grid/README.md'
REPORT_REL = 'research/2026-12-08-U+E741火' + RIGHT + '补录报告.md'
TOP, SOURCE_RIGHT, SOURCE_LEFT = '\U000200B9', '\U00021F91', '\u3DA4'
assert [ord(c) for c in (HEAD, RIGHT, TOP, SOURCE_RIGHT, SOURCE_LEFT)] == [0x24229, 0x22029, 0x200B9, 0x21F91, 0x3DA4]
PENDING_PHRASE = '字体提交与文档回填提交：**待提交**。'
PENDING_CELL = f'| 待提交 | [补录报告]({REPORT_REL}) |'
EV = 'research/evidence/ue741'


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
        pages = sorted({p for f in app['other_pages'] for p in re.findall(r'\d{4}\.gj', f['case'])})
        app_txt += f"、点名其他页 {len(app['other_pages'])} 条（{'／'.join(pages)}，加页流程未入库的新页，不是本事件的）"
    app_txt += f"、本事件须负责的 {len(app.get('new_failures', []))} 条"
    if r.get('vitest_timeout_rerun'):
        app_txt += f"；全语料那条单独重跑{'通过' if r['vitest_timeout_rerun'].get('passed') else '未通过'}"
    parts = [f"tools 测试（scan-grid venv，unittest）{k(tools['ran'])} 条{'全过' if tools.get('passed') else tools.get('result')}",
             app_txt, f"oxlint {lint.get('result')}",
             f"`tsc -b && vite build` {'通过（dist 的 CSS 里有新缓存戳）' if build.get('passed') else '未通过'}",
             f"ids-font-tools 测试{'与构建通过' if idst.get('passed') else '或构建未通过'}（它的 plane0 范围 U+E701-E864 已覆盖 E741，`gujiRanges.ts` 未重生成）",
             f"生产解析器对页面清单快照（{k(ds['snapshot']['pages'])} 页，含本事件改的 3209 页）解析{'通过' if ds.get('parser', {}).get('exit') == 0 else '未通过'}，数据集自检 `verify_dataset.py` 在快照上除 {ds.get('one_line_pages')} 个空白页的「派生为空」外{'全部通过' if ds.get('passed') else '未全部通过'}",
             f"JSON／JSONL {js.get('files')} 份（JSONL {k(js.get('jsonl_records', 0))} 条记录）校验{'通过' if js.get('passed') else '未通过'}",
             f"`git diff --check` {'通过' if dc.get('passed') else '未通过'}",
             f"码位审计{'通过' if cp.get('passed') else '未通过'}（脚本里增补平面的字全是转义、没有字面值；本事件自己写的记录里只有本字的五个相关字和该页站方登记的其他字头；3209.gj 的私有区字只有 U+E741、共 2 个，描述式括号 0 个）"]
    line = '；'.join(parts)
    if r.get('reruns'):
        names = {'json': 'JSON 校验', 'diff': '空白检查', 'cp': '码位审计'}
        done = sorted({st for x in r['reruns'] for st in x['steps']})
        assert all(st in names for st in done), done            # the heavy steps were not rerun; if one is, say so here first
        line += f"（{'、'.join(names[st] for st in done)}在全量之后重跑过，这里取最近一次的读数；其余步骤是全量那一次的）"
    if not r.get('all_passed'):
        failed = [n for n, ok in s.items() if not ok]
        line += f"。**未通过的步骤：{'、'.join(failed)}**"
    return line, r


def main():
    audit, build, sweep, ver, browser, ann, cmp_ = load('audit.json'), load('build-log.json'), load('sweep-review.json'), load('patch-verification.json'), load('browser.json'), load('annotation.json'), load('app-check-compare.json')
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E741')
    tool = [json.loads(x) for x in (EVID / 'patch-results.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()][-1]['result']
    dry = [json.loads(x) for x in (EVID / 'dry-run.jsonl').read_text(encoding='utf-8').splitlines() if x.strip()]
    before = audit['coverage_before']['guji-plane0.ttf']
    chk, c = ver['checks'], build['checks']
    cnt = sweep['conclusion']['counts']
    sq = cnt['when_the_query_must_also_match']
    o1, o2 = cmp_['occurrences']
    kin = audit['identity']['near_kin'][0]
    assert len(kin['index']) == 1 and kin['code'] == 'U+243EF'
    KIN = chr(int(kin['code'][2:], 16))
    assert ord(KIN) == 0x243EF
    reg_line, regress = regression_lines()
    assert ver['all_passed'] and browser['check']['passed'] == 1 and ann['verification']['all_passed'] and cmp_['all_passed'] and cmp_['expected_occurrences'] == 2
    stamp = entry['history'][-1]['cache_version']
    at = entry['history'][-1]['at']
    date_cell = at
    blob = subprocess.run(['git', 'ls-tree', 'HEAD', 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'], cwd=str(REPO), capture_output=True, text=True, check=True).stdout.split()[2]
    assert blob == subprocess.run(['git', 'hash-object', str(REPO / ver['backup'])], cwd=str(REPO), capture_output=True, text=True, check=True).stdout.strip(), 'HEAD\'s plane0 is not the pre-event file any more'
    left, right = build['components']
    left_src, right_src = left['source_char'], right['source_char']
    assert ord(left_src) == 0x3DA4 and ord(right_src) == 0x21F91
    swept_b = '／'.join(f"{Path(f).name[5:-4]} {n:,}" for f, n in sweep['checkpoints']['B']['fonts'].items())
    fire = load('unihan-screen/ranking.json')
    # the pages the add workflow has not committed that still hold a descriptive form: counted when the block is written (the workflow keeps adding pages)
    other_pages_now = sorted(Path(p).stem for p in subprocess.run(['git', 'ls-files', '--others', '--exclude-standard', 'datasets/kangxi-gold/annotations'], cwd=str(REPO), capture_output=True, text=True, check=True).stdout.splitlines()
                             if p.endswith('.gj') and not p.endswith('/3209.gj') and any(m in (REPO / p).read_text(encoding='utf-8') for m in ('〈', '〉')))
    changed = []

    def save(path, text, was):
        if text != was:
            path.write_text(text, encoding='utf-8')
            changed.append(path.relative_to(REPO).as_posix())

    # ------------------------------------------------------------------ Changelog
    was = text = CHANGELOG.read_text(encoding='utf-8')
    status_row = (f"| **PUA U+E741** | @{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}（本页两处）；本地 CHISE 无此 IDS（近亲 {KIN} U+243EF 是 {kin['index'][0]}，右半不同）；"
                  f"按规范 v2 做了两个检查点的同形字搜索并加扫到前 50 名（{cnt['rows']['total']} 行、{cnt['code_points']['all']} 个码位逐个复核），三份小字字体未发现同形字；**仅 guji-plane0**，登记 v{entry['version']}；字形＝{left['summary']}；{right['summary']}；"
                  f"**字位是助手在 E740 之后取的下一个空闲位，用户尚未审** | [补录报告]({REPORT_REL}) |\n")
    text, did = insert_after(text, '| 字位 | 来源及当前状态 | 详报 |\n| --- | --- | --- |\n', status_row)
    block = f"""### {at[:19].replace('T', ' ')} — 新增 U+E741〈⿰火{RIGHT}〉小字（@3209 草稿页描述式生僻字，D 类单字）

- 来源：@{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里的描述式 {T['token_one_line']}＝{T['ids']}，本页两处——用户 2026-12-08：「處理{T['page']}頁草稿生僻字{T['token_one_line']}」（附草稿文字与原刻截图）。不在 2026-12-05 批次（#49）的盘点之内（3209 是之后加页流程新加的页）。本地 CHISE 快照、IDS 索引与回退表里都没有 IDS 为 {T['ids']} 的编码字；含右部件 {RIGHT} U+{ord(RIGHT):X} 的 IDS 都配着别的左旁或包围部件（没有一个配火）；近亲 {KIN} U+{ord(KIN):X}（{kin['index'][0]}）是另一个字。火部 {k(fire['radical_characters'])} 字另按形状筛过（HanaMin 画、同一把尺，最近 {fire['top40'][0]['chamfer']}）。
- 身份：原刻两处同形——左 火，右 {TOP} U+{ord(TOP):X}（带钩的首笔、中竖、两侧各两点）下压 ⿸丆工，与 plane2、大字字体和 HanaMinB 的 {RIGHT} 逐部件对得上（`figures/ue741/identity-*.png`、`right-*-x10.png`）。字头 {HEAD} 刻在自右数第 2 带，本形在第 5 带的右小列（「正字通云同」之后）与左小列（「不作」之后）。
- 同形字搜索（规范 v2 §3.1，写入之前）：检查点 A（planef {k(list(sweep['checkpoints']['A']['fonts'].values())[0])} 码；用户截图、原刻两处裁片、部件 火、部件 {RIGHT}，各前 5，{cnt['rows']['A']} 行）、检查点 B（{swept_b} 码；作曲器第一版粗组合各前 20，{cnt['rows']['B']} 行）；复核后把 planef 与 plane2 加扫到前 50 名（{cnt['rows']['B50']} 行，其中 {cnt['rows_in_B50_not_listed_by_A_or_B']} 行的字形（字体与码位）是 A、B 没列过的，助手加的、不是规范的检查点）。按码位去重 {cnt['code_points']['all']} 个逐个记了读法，未发现同形字。最近的三个是 planef 的 {TOP} 字头下接 鬼（U+F1E30 1.38）、下接口形框（U+F632F 1.47）、下接一、丿和土（U+F6D1A 1.51）——底下都不是 ⿸丆工，也都没有火。码位搜索看不到的另查了：GSUB（plane0 与大字只有 `vert`，不触及部件与字头）、format-14 cmap（没有）、plane0 的 95 个无码字形（最近的四个是圆环一类的几何符号）。
- 字形：{left['how']}；{right['how']}。{c['contours']} 条轮廓、{c['points']} 个点，框 {c['box']}，hmtx {chk['metrics']['hmtx']}、vmtx {chk['metrics']['vmtx']}。取法与数与 U+E720–E740 同一套（助手定的）。**字位 U+E741 是助手在 E740 之后取的下一个空闲位，用户尚未审。**
- 仅 guji-plane0，不写大字、plane2、planef，系统字体不同步：`{tool['sha256_before'][:12]}…`→`{tool['sha256_after']}`，{k(tool['bytes_before'])}→{k(tool['bytes_after'])} B，cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}、glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}。按哈希备份 `{ver['backup']}`，机器流水已记。
- 干跑 {len(dry)} 次全过；正式写入 {at}（`guji_pua_patch.py --cp E741 --cache-version …-e741-1`：按哈希备份、`verify_addition`、原子替换、流水）。chamfer {tool['chamfer']}（闸＝作曲读数 {build['verification']['chamfer_to_print_gate']} 加 0.25 上取 0.5，只作回归绊线——字形以字体自己的部件形为准，不拟合木刻）。写入后独立检查（对按哈希命名的补前备份）：{k(chk['glyph_order_before'])} 个既有字形／度量逐字节相同，字节有变的表只有 {', '.join(chk['tables_whose_bytes_changed'])}；新字形与冻结轮廓逐点相同、重放相同；闸分重算仍是 {chk['gate']['chamfer_recomputed']}；全部通过。
- 应用渲染（无头 Chrome，对着应用自己的 `@font-face` 与新缓存戳）：1/1。缓存戳 plane0 `?v=…{stamp[-22:]}`。真实应用（用户的 dev server，只读）：@3209 的 U+E741 两处 2/2，与字体字形的归一化互相关 {o1['ncc_own']}、{o2['ncc_own']}（最近的别的字 {max(o1['best_other']['ncc'], o2['best_other']['ncc'])}），浏览器自报由 plane0 网络字体绘制。
- 正文替换：3209.gj 两处描述式换成 U+E741——第 {ann['replacements'][0]['line_1based']} 行「同」之后的一处；行末「〈」与下一行行首连起来的第二处换成换行加字位，**两行仍是两行**（草稿的换行不是原刻的换列处：原刻右小列到「㷢」止、左小列以「不作」起，替换只动两处描述式、不动行）；页仍是草稿，清单不动。先替换 `.gj`（sha256 `{ann['before_sha256'][:12]}…`→`{ann['after_sha256']}`），再往 edit-history 追加 1 条（`script.descriptive-chars`，两个 op），`edit_history.py --pages 3209` 重放通过。3209.gj 与其历史文件是加页流程未入库的新页，这次改动留在工作区。
- 工程回归：{reg_line}。
- 本轮抓到并更正的七处：向用户报过的「245 个候选」是算错的，按三份记录重算是 {cnt['rows']['total']} 行、{cnt['code_points']['all']} 个码位（更正记在 sweep-review.json 的 correction 字段）；把复核图上的红字标签抄进脚本时抄错了 9 处码位与 9 处 IDS 文字——8 处 planef 码位因此对不上任何候选、1 处落在了别的码位上，全由记录的断言抓出并改正，此后 IDS 一律由索引取、码位逐个在核对图上对过；带的编号起初写成第 3 带（实为自右数第 4 带，字头在第 1 带）；事件短名的格式写成了 e 加四位十六进制；报告模板里「新加的页里还有描述式的」原手写成 3 页，按当时的工作区算是 {len(other_pages_now)} 页（加页流程一直在加页），改成出报告时现算；回归脚本的码位审计里，拼路径时写成了绝对路径（`EVID / '/scripts/*.py'`），脚本目录一直没进过严查清单（另有逐份查字面值的 `script_literals` 兜着，结论不受影响），改正后严查 25→46 份；加扫「没列过」的口径起初把查询也算进比较里，记成 {sq['rows']} 行、{sq['code_points']} 个码位，按字体与码位计（不问查询）是 {cnt['rows_in_B50_not_listed_by_A_or_B']} 行、{cnt['code_points']['new_in_B50']} 个码位（提交前写提交信息时重算抓到，记录、报告、Changelog 与注册表条目都按后一口径重出）。
- {PENDING_PHRASE}
- **[完整报告]({REPORT_REL})** · [补前审计]({EV}/audit.json) · [同形字复核]({EV}/sweep-review.json) · [写入核验]({EV}/patch-verification.json) · [浏览器验收]({EV}/browser.json) · [正文替换]({EV}/annotation.json) · [真实应用核对]({EV}/app-check-compare.json) · [测试与构建]({EV}/regression.json)

"""
    heading, commit_i = block.split('\n', 1)[0] + '\n', [i for i, l in enumerate(block.split('\n')) if l.startswith('- 字体提交与文档回填提交：')]
    assert len(commit_i) == 1 and ('- ' + PENDING_PHRASE).startswith('- 字体提交与文档回填提交：') and block.split('\n')[commit_i[0]] == '- ' + PENDING_PHRASE
    landed = (ver.get('git_commits') or {}).get('font_and_evidence')
    if heading not in text:
        text, did2 = insert_after(text, '## 正式变更记录（由新到旧）\n\n', block)
    else:
        # the block was entered before; the records may have moved on since (steps rerun): it follows them, line by line —
        # only the regression line may change, and the commit line keeps what backfill.py entered
        assert text.count(heading) == 1
        s_ = text.index(heading)
        e_ = text.find('\n### ', s_ + len(heading))
        e_ = len(text) if e_ < 0 else e_
        old_raw, tail = text[s_:e_], ''
        tail, old_raw = old_raw[len(old_raw.rstrip('\n')):], old_raw.rstrip('\n')          # the template ends with two newlines, the stored block keeps one before the next heading
        old, new = old_raw.split('\n'), block.rstrip('\n').split('\n')
        assert len(old) == len(new) and old[0] == new[0], 'the stored block of this event does not line up with the template'
        for i, (a, b) in enumerate(zip(old, new)):
            if a == b:
                continue
            if i == commit_i[0]:
                assert landed and a == f'- 字体提交：`{landed}`；文档回填提交为回填提交自身（不自引）。', ('the stored commit line is neither the placeholder nor the entered commit', a[:40])
                new[i] = a
            else:
                assert b.startswith('- 工程回归：'), ('a line of the block differs from the template in a way this script does not write', i, a[:40], b[:40])
        did2 = '\n'.join(new) != old_raw
        text = text[:s_] + '\n'.join(new) + tail + text[e_:]
    assert text.count('| **PUA U+E741** |') == 1 and text.count(f'— 新增 U+E741〈⿰火{RIGHT}〉小字') == 1, 'the status row and the block heading must each be there once'
    save(CHANGELOG, text, was)

    # ------------------------------------------------------------------ register
    was = text = REGISTER.read_text(encoding='utf-8')
    numbers = [int(m) for m in re.findall(r'^\| (\d+) \| 20', text, re.M)]
    mine_rows = [l for l in text.split('\n') if l.startswith('| ') and '新增小字 PUA **U+E741 v1' in l]
    row_no = int(mine_rows[0].split('|')[1].strip()) if mine_rows else max(numbers) + 1        # a second run finds the row it entered
    assert len(mine_rows) <= 1 and row_no == 54 and 53 in numbers, ('the register\'s rows are not what this script expected (another session may have entered one)', sorted(numbers)[-3:])
    old_head = f"U+E740 v1〈⿰氏攵〉（@3010 草稿页描述式生僻字单字，2026-12-07）**，和标准码位小字"
    new_head = (f"U+E740 v1〈⿰氏攵〉（@3010 草稿页描述式生僻字单字，2026-12-07）、U+E741 v1〈⿰火{RIGHT}〉（@{T['page']} 草稿页描述式生僻字单字，2026-12-08）**，和标准码位小字")
    if new_head not in text:
        assert text.count(old_head) == 1
        text = text.replace(old_head, new_head)
        once(text, new_head)
    old_count, new_count = '当前正式补录共七十六项：', '当前正式补录共七十七项：'
    if new_count not in text:
        assert text.count(old_count) == 1, ('the header count is not what this script expected', [l[:40] for l in text.split('\n') if l.startswith('当前正式补录共')])
        text = text.replace(old_count, new_count)
    row = (f"| {row_no} | {date_cell} | 新增小字 PUA **U+E741 v1〈⿰火{RIGHT}〉**（@{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里的描述式，本页两处；草稿页描述式生僻字 D 类单字，不在 #49 的 26 字之内；"
           f"**字位是助手在 E740 之后取的下一个空闲位，用户尚未审**）；同形字搜索 A {cnt['rows']['A']}／B {cnt['rows']['B']} 行、加扫 {cnt['rows']['B50']} 行，{cnt['code_points']['all']} 个码位逐个复核；字形＝字体自己的部件形（左取 plane0 {left_src} U+{ord(left_src):X} 的火，沿 x 440→376；右取 plane2 {right_src} U+{ord(right_src):X} 的{RIGHT}，沿 x 685→572）；"
           f"同日把 3209.gj 里的两处描述式换成字位（edit-history 记 `script.descriptive-chars`，两行保留；该页与它的历史文件是加页流程尚未入库的新页）；缓存戳 plane0 `?v=…{stamp[-22:]}` "
           f"| guji-plane0.ttf；系统未同步；SHA `{tool['sha256_before']}`→`{tool['sha256_after']}`，{k(tool['bytes_before'])}→{k(tool['bytes_after'])} B "
           f"| chamfer {tool['chamfer']}（闸＝作曲读数 {build['verification']['chamfer_to_print_gate']}＋0.25 上取 0.5，回归绊线）；cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}、glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}；"
           f"既有字形／度量逐字节相同（对按哈希命名的补前备份）；新字形与冻结轮廓逐点相同、重放相同；干跑 {len(dry)}／{len(dry)}；无头 Chrome 1/1；真实应用 2/2；")
    cells = [PENDING_CELL, f'| `{landed}` | [补录报告]({REPORT_REL}) |'] if landed else [PENDING_CELL]
    row = f"{row}{reg_line}。 {cells[0]} |\n"
    prev_rows = [l for l in text.split('\n') if re.match(r'\| 53 \| 20', l)]
    assert len(prev_rows) == 1
    if not mine_rows:
        text, _ = insert_after(text, prev_rows[0] + '\n', row)
    else:
        # the row was entered before: only the regression line and the commit cell may differ from the template
        old = mine_rows[0]
        cut = old.index('；真实应用 2/2；') + len('；真实应用 2/2；')
        assert row.startswith(old[:cut]) and old.startswith(f"| {row_no} | {date_cell} | 新增小字 PUA **U+E741 v1")
        mid = [c for c in cells if old.endswith(f"。 {c} |")]
        assert len(mid) == 1, 'the stored row does not end with the placeholder or the entered commit'
        text = text.replace(old, old[:cut] + reg_line + f"。 {mid[0]} |", 1)
    old_base = f"- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（{k(before['bytes'])} B，#52 新增 U+E740 v1，#49 新增 U+E720–E739（26 个），保留下列全部；"
    new_base = f"- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（{k(tool['bytes_after'])} B，#{row_no} 新增 U+E741 v1，#52 新增 U+E740 v1，#49 新增 U+E720–E739（26 个），保留下列全部；"
    if new_base not in text:
        assert text.count(old_base) == 1
        text = text.replace(old_base, new_base)
    old_hash = f"\n  `{before['sha256']}`\n  （#52 前："
    new_hash = (f"\n  `{tool['sha256_after']}`\n  （#{row_no} 前：`{before['sha256']}`，{k(before['bytes'])} B；补前 blob `{blob}`；按哈希备份与完整证据见 #{row_no} 详报）\n  （#52 前：")
    if new_hash not in text:
        assert text.count(old_hash) == 1
        text = text.replace(old_hash, new_hash)
    save(REGISTER, text, was)

    # ------------------------------------------------------------------ documentation index
    was = text = DOCS_INDEX.read_text(encoding='utf-8')
    row = (f"| 查 @{T['page']} 草稿页描述式生僻字〈火{RIGHT}〉的处理（原刻 {T['ids']}、未编码 → 小字 PUA U+E741；两个检查点加扫到前 50 名，{cnt['code_points']['all']} 个码位无同形字；"
           f"**同页两处，第二处被草稿的换行切开，替换保留两行**；候选数算错与标签抄录出错的教训） | [U+E741 补录报告]({REPORT_REL}) |\n")
    anchor = f"[U+E740 补录报告](research/2026-12-07-U+E740氏攵补录报告.md) |\n"
    text, _ = insert_after(text, anchor, row)
    tree_old = "    ├── 2026-12-07-U+E740氏攵补录报告.md"
    tree_new = f"    ├── 2026-12-08-U+E741火{RIGHT}补录报告.md           @{T['page']} 草稿页描述式生僻字 ⿰火{RIGHT} 的小字补录（D 类单字；同页两处，第二处跨草稿两行）\n"
    text, _ = insert_before(text, tree_old, tree_new)
    save(DOCS_INDEX, text, was)

    # ------------------------------------------------------------------ evidence index
    was = text = EVID_INDEX.read_text(encoding='utf-8')
    para = (f"新增字体证据：**[U+E741 补录报告](../{REPORT_REL.replace('research/', '', 1)})**（@{T['page']} {HEAD} {T['headword_cp']} 条「{T['site_para']}」里站方写成描述式的 ⿰火{RIGHT}，小字 PUA，草稿页描述式生僻字 D 类单字，本页两处；"
            f"**第二处被草稿的换行切开，替换保留两行**；**候选数先报错、复核图上的标签抄录出错（9 处码位、9 处 IDS 文字），均由记录的断言抓出**；字位 E741 是助手取的、用户尚未审），"
            f"对应 [补前快照]({EVID.name}/audit.json)、[裁片]({EVID.name}/crops.json)、[同形字搜索 A]({EVID.name}/shape-sweep-A.json)／[B]({EVID.name}/shape-sweep-B.json)／[加扫]({EVID.name}/shape-sweep-B50.json) 与 [复核]({EVID.name}/sweep-review.json)、"
            f"[编码字形状筛查]({EVID.name}/unihan-screen/ranking.json)、[部件形]({EVID.name}/forms.json) 与 [构形]({EVID.name}/build-log.json)、[干跑]({EVID.name}/dry-run.jsonl)、[写入]({EVID.name}/patch-results.jsonl)、[写入核验]({EVID.name}/patch-verification.json)、"
            f"[浏览器验收]({EVID.name}/browser.json)、[正文替换]({EVID.name}/annotation.json)、[真实应用核对]({EVID.name}/app-check-compare.json)、[测试与构建]({EVID.name}/regression.json)，复核图与字格截图在 [figures/ue741](../figures/ue741/)。\n")
    anchor = "新增字体证据：**[U+E740 补录报告]"
    if '新增字体证据：**[U+E741 补录报告]' not in text:
        text, _ = insert_before(text, anchor, para)
    save(EVID_INDEX, text, was)

    # ------------------------------------------------------------------ the app's README
    was = text = APP_README.read_text(encoding='utf-8')
    old = "**U+E740 v1**〈⿰氏攵〉（@3010，2026-12-07） | 仅项目小字；五十项都须随本字体与 PUA 登记使用，不同步系统字体 |"
    new = f"**U+E740 v1**〈⿰氏攵〉（@3010，2026-12-07）、**U+E741 v1**〈⿰火{RIGHT}〉（@{T['page']}，2026-12-08） | 仅项目小字；五十一项都须随本字体与 PUA 登记使用，不同步系统字体 |"
    if new not in text:
        assert text.count(old) == 1
        text = text.replace(old, new)
    para = (f"U+E741 保存 @{T['page']}「{HEAD}」条「{T['site_para']}」里「同」与「不作」之后那个形的 `{T['ids']}`：火取 plane0 {left_src} U+{ord(left_src):X}（⿰火夕）的火部件形（原位原尺寸，沿 x 440→376），"
            f"{RIGHT}取 plane2 {right_src} U+{ord(right_src):X}（⿰山{RIGHT}）的右部件形（沿 x 685→572）。合体无标准码位（本地 CHISE 快照里没有 IDS 为 {T['ids']} 的编码字；近亲 {KIN} U+{ord(KIN):X} 是 {kin['index'][0]}，不能代替）；"
            f"两个检查点的同形字搜索加扫到前 50 名（{cnt['code_points']['all']} 个码位逐个复核）未发现同形字。**站方与草稿把它写成描述式〈火{RIGHT}〉**，不得以描述式代替，也不得用字头 {HEAD}、右部件单字 {RIGHT}、近亲 {KIN} 或「火{RIGHT}」两字连用代替。"
            f"字位 E741 是助手在 E740 之后取的下一个空闲位、用户尚未审；构形与取法同 U+E720–E740。**草稿 {T['page']} 页的两处描述式已换成字位**（第 {ann['replacements'][0]['line_1based']} 行「同」之后一处；行末与下一行行首的一处换成换行加字位，两行保留）。"
            f"见 [U+E741 补录报告](../../docs/{REPORT_REL})。\n\n")
    anchor = "U+E740 保存 @3010「"
    text, _ = insert_before(text, anchor, para)
    save(APP_README, text, was)
    print('changed:', changed or 'nothing (already entered)')
    print('placeholders:', CHANGELOG.read_text(encoding='utf-8').count(PENDING_PHRASE), REGISTER.read_text(encoding='utf-8').count(PENDING_CELL))


if __name__ == '__main__':
    main()
