# -*- coding: utf-8 -*-
"""Fill the Changelog and the operations register for this event from its records (numbers are read, not typed).

    python3 changelog_entry.py                  the working tree
    python3 changelog_entry.py --head-blob DIR  the same insertions on HEAD's versions of the two files, written into DIR
                                                (for a commit that leaves out what another session has in flight in them)
Needs patch-verification.json, browser.json, regression.json, annotation.json, app-check-compare.json and
app-check-2200.json. Refuses to run twice. The event is #51 in the register: #50 is another session's U+23E27 of the
same day (its lines are not touched; they are not in HEAD yet, so the working tree and the HEAD blob differ only by them)."""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from copy_targets import COPIES, EVID, REPO  # noqa: E402

PREV = REPO / 'docs/research/evidence/2026-12-04-descriptive-chars-font'
sys.path.insert(0, str(PREV / 'scripts'))
import specs  # noqa: E402

REPORT = 'research/2026-12-07-草稿頁描述式生僻字同形字複製與正文替換報告.md'
EV = 'research/evidence/2026-12-07-descriptive-chars-copy'
CHANGELOG = 'docs/font-changelog.md'
REGISTER = 'docs/font-operations.md'
ROW = 51
MARK = '### 2026-12-05 15:37:32 — 新增 U+E720–E739（26 个小字 PUA）与 5 个标准码位小字（草稿页描述式生僻字，31 字）\n'
PLANE = {'guji-plane0.ttf': 'plane0', 'guji-plane2.ttf': 'plane2', 'guji-planef.ttf': 'planef'}
CN = {70: '七十', 71: '七十一', 72: '七十二', 73: '七十三', 74: '七十四'}      # the header counts code points


def load(rec):
    return json.loads((EVID / rec).read_text())


def regression_sentence(reg):
    """one sentence (Simplified) with what the regression actually did"""
    t, a, l, b, i, d, j, f = (reg[k] for k in ('tools_tests', 'app_tests', 'lint', 'build', 'ids_font_tools', 'dataset_verifier', 'json', 'diff_check'))
    parts = []
    parts.append(f"tools 测试（scan-grid venv，unittest）{t['ran']} 条 {'全过' if t['passed'] else t['result']}")
    if a['new_failures']:
        parts.append(f"应用 vitest 有 {len(a['new_failures'])} 条本事件新增的失败")
    elif a['failed']:
        pages = '／'.join(dict.fromkeys(p for x in a['known_failures'] for p in ('1111', '1604', '1740', '2862') if p in x['case']))
        parts.append(f"应用 vitest {a['tests'].split('|')[1].strip()} 条里 {len(a['failed'])} 条失败，都在 `test/comment-out.spec.ts` 的语料页抽样里（{pages}；1111／1604／1740 三页在 HEAD `f4987a9` 的导出上同样失败，是既有问题；2862 是工作区里别的会话未提交的新页），与本事件无关、没有修")
    else:
        parts.append(f"应用 vitest {a['tests']} 全过")
    m = re.search(r'Found (\d+) warnings? and (\d+) errors?', json.dumps(l))
    parts.append(f"oxlint {l.get('result') or 'exit ' + str(l['exit'])}")
    parts.append("`tsc -b && vite build` 通过" if b['passed'] else "`tsc -b && vite build` 未通过")
    parts.append(f"ids-font-tools 测试 {'通过' if i['tests']['exit'] == 0 else '未通过'}（`gujiRanges.ts` 重生成，plane2 的 unicode-range {i['plane2_runs']} 段）、构建 {'通过' if i['build']['exit'] == 0 else '未通过'}")
    parts.append(f"生产解析器对页面清单快照（{d['snapshot']['pages']} 页，含本事件改的 44 页）解析{'通过' if d['parser']['exit'] == 0 else '未通过'}，数据集自检 `verify_dataset.py` 在快照上除 {d['one_line_pages']} 个空白页的「派生为空」外全部通过"
                 if d['passed'] else f"数据集自检 `verify_dataset.py` 未通过：{d.get('other_failures')}")
    parts.append(f"JSON／JSONL {j['files']} 份（JSONL {j['jsonl_records']} 条记录）校验通过" if j['passed'] else 'JSON 校验未通过')
    parts.append("`git diff --check` 通过" if f['passed'] else "`git diff --check` 未通过")
    return '；'.join(parts) + '。'


def main():
    blob_dir = Path(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[1] == '--head-blob' else None
    assert len(sys.argv) == 1 or blob_dir, __doc__
    verify = load('patch-verification.json')
    assert verify['all_passed'], 'verify_fonts.py has not passed'
    browser, regression, annotation = load('browser.json'), load('regression.json'), load('annotation.json')
    compare, narrow = load('app-check-compare.json'), load('app-check-2200.json')
    assert compare['all_passed'] and annotation['verification']['all_passed']
    written = [json.loads(line) for line in (EVID / 'patch-results.jsonl').read_text().splitlines()]
    assert len(written) == 3 and all(r['returncode'] == 0 for r in written)
    audit = load('audit.json')
    log = REPO / 'var/unencoded/kangxi-unencoded/font-patches.jsonl'
    formal = {r['result']['sha256_after'] for r in written}
    times = [r['at'] for r in (json.loads(line) for line in log.read_text().splitlines() if line.strip())
             if r.get('tool') == 'guji_std_patch' and r.get('cp') in [t['code'] for t in COPIES] and r.get('sha256_after') in formal]
    assert len(times) == 3, times
    at, end = min(times), max(times)
    today = at[:10]
    p2 = verify
    commit = (p2.get('git_commits') or {}).get('font_and_evidence')
    commit_phrase = f'字体提交：`{commit}`；文档回填提交为回填提交自身（不自引）。' if commit else '字体提交与文档回填提交：**待提交**。'
    commit_cell = f'`{commit}`' if commit else '待提交'
    stamps = browser['check']['cache_stamps']
    stamp = stamps[2]                                   # large, plane0, plane2
    assert stamp.endswith('-u32746-1-u317ab-1-u30007-1'), stamps
    assert (REPO / 'apps/guji-preview-grid/src/index.css').read_text().count(f'guji-plane2.ttf?v={stamp}') == 1
    blob = subprocess.run(['git', 'rev-parse', 'HEAD:apps/guji-preview-grid/public/fonts/guji-plane2.ttf'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
    glyphs = p2['new_glyphs']
    cham = [g['chamfer'] for g in glyphs.values()]
    pages, reps = annotation['pages'], sum(len(p['replacements']) for p in annotation['pages'])
    new_hist = sum(1 for p in pages if p['applied']['records_appended'][0] == 'baseline')
    cats = {}
    for p in pages:
        for r in p['replacements']:
            cats[r['category']] = cats.get(r['category'], 0) + 1
    multi = '、'.join(f"@{p['page']} {len(p['replacements'])} 处" for p in pages if len(p['replacements']) > 1)
    s = compare['summary']
    hidden = [f"@{p['page']}" for p in narrow['pages'] for c in p['chars'] for o in c['occurrences'] if not o['visible']]
    assert s['occurrences_passed'] == reps and len(hidden) == 4
    reg = regression_sentence(regression)
    before8 = p2['sha256_before'][:8]

    rows = []
    for t in COPIES:
        g, a = glyphs[t['code']], audit['targets'][t['code']]
        rows.append(f"| **{t['code']}** | @{t['page']} {t['headword'].lstrip('#')} {specs.context(t['code'], a['site']['para'])}里的描述式 {t['token']}＝{t['ids']}；"
                    f"**标准码位（Unicode 已收，本机四份字体补前都无字形）**，仅 guji-plane2（format-12），不入注册表；2026-12-04 的同形字搜索找到现成的同形字（{g['donor'].replace('.ttf', '')}，写入前重跑结果相同），"
                    f"按规范 §3.1 停下后用户 2026-12-07 定「按建議把現成字形複製到標準碼位」；字形＝整字复制自 {g['donor'].replace('guji-', '').replace('.ttf', '')}（{g['contours']} 条轮廓、{g['points']} 个点、{g['instruction_bytes']} 字节 TrueType 指令，与供体字形逐字节相同；不平移、不缩放）"
                    f"{'；**供体是助手在两个同形字里选的**（另一个是 planef U+F1D45）' if t['code'] == 'U+317AB' else ''} | [补录报告]({REPORT}) |")

    event = f"""### {at[:19].replace('T', ' ')} — 同形字复制到 3 个标准码位（U+32746、U+317AB、U+30007），44 页正文的 47 处描述式换成字位

- 来源：#49 停下的 3 个 C 类字（@1473 ⿰山不、@1945 ⿰忄柬、@2766 ⿰丂丂）——2026-12-04 的同形字搜索找到现成的同形字：planef U+F0017（检查点 A 第 1 名，1.50）、plane2 U+2F8A4（检查点 B 第 1 名，1.15；planef U+F1D45 1.25 也是同形）、planef U+F708C（检查点 B 第 1 名，0.72），500 px 逐笔核过。用户 2026-12-07 定：「1. 按建議把現成字形複製到標準碼位。2. 正文更換字位，頁面上显示新字」。
- 写入前重跑同形字搜索（每个字的原图裁片与粗组合，共 6 个查询 × 3 份小字字体各前 10，[shape-sweep-recheck.json]({EV}/shape-sweep-recheck.json)）：名次与 2026-12-04 相同，没有新的同形字；planef 与 plane2 的 `fpgm`／`prep`／`cvt ` 表逐字节相同（[audit.json]({EV}/audit.json)），供体的 TrueType 指令在目标字体里含义不变。
- 字形：整字复制，不平移、不缩放，连指令一起——写成单部件的 compose 配方（`construction: copy-glyph-v1`，`approved_glyph` 就是供体字形的轮廓数据），走 `guji_std_patch.py` 的标准流程；`build_compose` 重建后的编译字节与供体字形相同，从目标字体临时副本按 220／72／40／24 px 渲染与供体字体逐像素相同。**U+317AB 的供体是助手在两个同形字里选的**（plane2 U+2F8A4：已在目标字体里、离原刻也近；用户只定了「复制现成字形」）。
- 仅 guji-plane2（format-12），不入注册表；不写大字、plane0、planef，系统字体不同步：`{before8}…`→`{p2['sha256_after']}`，{p2['bytes_before']:,}→{p2['bytes_after']:,} B，cmap {p2['cmap_before']:,}→{p2['cmap_after']:,}、glyphOrder {p2['glyph_order_before']:,}→{p2['glyph_order_after']:,}。
- 干跑 3 个全过；正式写入依页序 {at[:19].replace('T', ' ')} 至 {end[:19].replace('T', ' ')}，每个字备份、`verify_addition`、原子替换、流水。chamfer {min(cham)}–{max(cham)}（闸值＝读数加 0.25 上取 0.5），只作回归绊线——字形是字体自己的同形字，不拟合木刻。写入后独立检查（对按哈希命名的补前备份）：既有字形、度量、cmap 项逐字节相同，新增码位恰好 3 个，每个新字形与供体字形逐字节相同。
- 应用渲染（无头 Chrome，对着应用自己的 `@font-face` 与新缓存戳）：{browser['check']['passed']}/{browser['check']['total']}。缓存戳 plane2 `?v={stamp}`。
- 正文替换：{len(pages)} 页 {reps} 处 `〈…〉` 换成字位（B {cats.get('B', 0)}、C {cats.get('C', 0)}、D {cats.get('D', 0)}；{multi}），替换表是用户 2026-12-04 审过的模拟；页仍是草稿，状态、清单不动。逐页先替换 `.gj`、再往 edit-history 追加记录（`script.descriptive-chars`，一页一条、逐处 `ops`；{new_hist} 页新建历史文件、{len(pages) - new_hist} 页追加），全库历史重放无误。**在真实校对应用里核对**（dev server、无头 Chrome、3200 px 宽窗口）：{s['occurrences_passed']}/{s['occurrences']} 处都在渲染区定位到、页首页号对得上；截图片段的字形与生产字体的渲染比对（墨迹模糊后缩到 96×96、±2 格内取归一化互相关）最低 {s['ncc_own']['min']}，与其余新字最高 {s['best_other_max']}；浏览器自报 {s['font_checks']} 个字格都由应用自带的网络字体画出。窗口 2200 px 宽时矩阵栏（627 px）放不下四页的新字（{'、'.join(hidden)}，其中 @945、@1369 只裁掉右缘 1–2 px），2400 px 起可见——与替换无关，是栏宽。
- 工程回归：{reg}
- 规范 §3.1 补了「复制现成字形到目标码位」这条处置与先例；edit-history 的 README 补了「脚本改动」一节。
- {commit_phrase}回滚点＝按 `{before8}…` 命名的备份（字体）与每页 edit-history 里的脚本记录（正文）。
- **[完整报告]({REPORT})** · [证据说明]({EV}/README.md) · [补前审计]({EV}/audit.json) · [同形字复核]({EV}/shape-sweep-recheck.json) · [干跑]({EV}/dry-run.jsonl) · [写入]({EV}/patch-results.jsonl) · [机器验证]({EV}/patch-verification.json) · [浏览器渲染]({EV}/browser.json) · [正文替换]({EV}/annotation.json) · [真实应用核对]({EV}/app-check.json)／[字形比对]({EV}/app-check-compare.json)／[2200 px]({EV}/app-check-2200.json)

"""

    def changelog(text):
        assert REPORT not in text, 'already entered'
        head_row = '| **PUA U+E720** |'
        assert text.count(head_row) == 1 and text.count(MARK) == 1
        text = text.replace(head_row, '\n'.join(rows) + '\n' + head_row)
        text = text.replace(MARK, event + MARK)
        return re.sub(r'本文件汇总截至 \*\*[\d-]+\*\*', f'本文件汇总截至 **{today}**', text, count=1)

    row = (f"| {ROW} | {at} | 同形字复制到 3 个标准码位小字 **U+32746 ⿰山不、U+317AB ⿰忄柬、U+30007 ⿰丂丂**（#49 因找到同形字停下的 C 类字；用户 2026-12-07 定「按建議把現成字形複製到標準碼位」；"
           f"供体 planef U+F0017／plane2 U+2F8A4（两个同形字里助手选的）／planef U+F708C，整字含 TrueType 指令逐字节相同）；同日把 {len(pages)} 页草稿正文里的 {reps} 处描述式换成字位"
           f"（edit-history 逐页记 `script.descriptive-chars`；不涉及字体）。编号在 #50 之后，写入时间在它之前 "
           f"| guji-plane2.ttf；系统未同步；SHA `{p2['sha256_before']}`→`{p2['sha256_after']}`，{p2['bytes_before']:,}→{p2['bytes_after']:,} B "
           f"| 写入前重跑同形字搜索名次不变；chamfer {min(cham)}–{max(cham)}（闸＝读数＋0.25 上取 0.5，回归绊线）；plane2 cmap {p2['cmap_before']:,}→{p2['cmap_after']:,}、glyphOrder {p2['glyph_order_before']:,}→{p2['glyph_order_after']:,}；"
           f"既有字形／度量逐字节相同（对按哈希命名的补前备份）；3 个新字形与供体逐字节相同；干跑 3／3；无头 Chrome {browser['check']['passed']}/{browser['check']['total']}；真实应用 {s['occurrences_passed']}/{s['occurrences']}；{reg} "
           f"| {commit_cell} | [补录报告]({REPORT}) |")

    def register(text):
        assert f'\n| {ROW} |' not in text and REPORT not in text, 'already registered'
        anchor49 = '| 49 | 2026-12-05T15:37:32+08:00 |'
        assert text.count(anchor49) == 1
        text = text.replace(anchor49, row + '\n' + anchor49)
        old = f"- `apps/guji-preview-grid/public/fonts/guji-plane2.ttf`（{p2['bytes_before']:,} B，#49 新增标准码位 U+2EC1F、"
        assert text.count(old) == 1
        text = text.replace(old, f"- `apps/guji-preview-grid/public/fonts/guji-plane2.ttf`（{p2['bytes_after']:,} B，#{ROW} 新增标准码位 U+32746、U+317AB、U+30007（整字复制自同形字）；#49 新增标准码位 U+2EC1F、")
        old_hash = f"  `{p2['sha256_before']}`\n"
        assert text.count(old_hash) == 1
        text = text.replace(old_hash, f"  `{p2['sha256_after']}`\n  （#{ROW} 前：`{p2['sha256_before']}`，{p2['bytes_before']:,} B；补前 blob `{blob}`；按哈希备份与完整证据见 #{ROW} 详报）\n")
        # the header counts code points: three more, and their names in the list of standard small-font code points
        m = re.search(r'当前正式补录共([一二三四五六七八九十]+)项：', text)
        count = next(k for k, v in CN.items() if v == m.group(1))
        text = text.replace(m.group(0), f'当前正式补录共{CN[count + 3]}项：', 1)
        names = 'U+313BC、U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797（guji-plane2；'
        tail = '其余 5 个是 2026-12-05 草稿页描述式生僻字 C 类）**。'
        assert text.count(names) == 1 and text.count(tail) == 1
        text = text.replace(names, 'U+313BC、U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797、U+32746、U+317AB、U+30007（guji-plane2；', 1)
        text = text.replace(tail, '其余 8 个是 2026-12-05／07 草稿页描述式生僻字 C 类，其中后 3 个是 2026-12-07 按用户决定整字复制自现成的同形字）**。', 1)
        return text

    for path, fn in ((CHANGELOG, changelog), (REGISTER, register)):
        if blob_dir is None:
            current = (REPO / path).read_text()
            if REPORT in current:                         # a file already filled (the other one may have failed after it)
                print('already entered, left as it is:', path)
                continue
            (REPO / path).write_text(fn(current), encoding='utf-8')
            print('written', path)
        else:
            base = subprocess.run(['git', 'show', f'HEAD:{path}'], cwd=str(REPO), capture_output=True, text=True, check=True).stdout
            blob_dir.mkdir(parents=True, exist_ok=True)
            (blob_dir / Path(path).name).write_text(fn(base))
            print('blob', blob_dir / Path(path).name)
    print('changelog: 3 rows + event; register: row', ROW, ', baseline and header')


if __name__ == '__main__':
    main()
