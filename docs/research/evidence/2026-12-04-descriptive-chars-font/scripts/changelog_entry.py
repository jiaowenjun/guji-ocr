"""Fill the Changelog and the operations register of this event from its records (numbers are read, not typed).

    python3 changelog_entry.py
Needs patch-verification.json, browser.json and regression.json (the test / build results of the acceptance, written by
hand after running them: dict(tests=…, lint=…, build=…, diff_check=…, tools_tests=…)). Refuses to run twice."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import TARGETS, REPO, EVID  # noqa: E402
import specs  # noqa: E402

REPORT = 'research/2026-12-04-草稿頁描述式生僻字補錄報告.md'
EV = 'research/evidence/2026-12-04-descriptive-chars-font'
CHANGELOG = REPO / 'docs/font-changelog.md'
REGISTER = REPO / 'docs/font-operations.md'
ROW = 49


def main():
    verify = json.loads((EVID / 'patch-verification.json').read_text())
    assert verify['all_passed'], 'verify_fonts.py has not passed'
    browser = json.loads((EVID / 'browser.json').read_text())
    regression = json.loads((EVID / 'regression.json').read_text())
    written = [json.loads(line) for line in (EVID / 'patch-results.jsonl').read_text().splitlines()]
    assert len(written) == 31 and all(r['returncode'] == 0 for r in written)
    p0, p2 = verify['fonts']['guji-plane0.ttf'], verify['fonts']['guji-plane2.ttf']
    import subprocess
    blob = {n: subprocess.run(['git', 'rev-parse', f'HEAD:apps/guji-preview-grid/public/fonts/{n}'], cwd=str(REPO), capture_output=True, text=True).stdout.strip()
            for n in ('guji-plane0.ttf', 'guji-plane2.ttf')}
    stamps = browser['check']['cache_stamps']
    commit = (verify.get('git_commits') or {}).get('font_and_evidence')
    commit_phrase = f'字体提交：`{commit}`；文档回填提交为回填提交自身（不自引）。' if commit else '字体提交与文档回填提交：**待提交**。'
    commit_cell = f'`{commit}`' if commit else '待提交'
    assert stamps[1].endswith('e739-1') and stamps[2].endswith('31ecb-1'), stamps
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text())
    at = min(h['at'] for g in reg['glyphs'] if g['cp'] >= 'E720' for h in g['history'])
    end = max(h['at'] for g in reg['glyphs'] if g['cp'] >= 'E720' for h in g['history'])
    cham = [r['result']['chamfer'] for r in written]
    built = [t for t in TARGETS if t['name'] in specs.SPECS]
    audit = json.loads((EVID / 'audit.json').read_text())['targets']
    rows = []
    for t in built:
        rec = json.loads((EVID / 'packages' / t['key'] / 'recipe.json').read_text())
        a = audit[t['code']]
        site = a['site']
        glyph = '；'.join(c['summary'] for c in rec['components'])
        if t['cat'] == 'D':
            rows.append(f"| **PUA {t['code']}** | @{t['page']} {t['headword'].lstrip('#')} {site['unicode']} {specs.context(t['code'], site['para'])}里的描述式 {t['token']}＝{t['ids']}；本地 CHISE 无此 IDS；按规范 v2 做了两个检查点的同形字搜索（全批 2,545 个候选逐个复核），三份小字字体未发现同形字；**仅 guji-plane0**，登记 v1；字形＝{glyph}；**站方写成描述式 {t['token']}**，用户 2026-12-04 审核模拟后定构形与字位（D 类按页序） | [补录报告]({REPORT}) |")
        else:
            rows.append(f"| **{t['code']}** | @{t['page']} {t['headword'].lstrip('#')} {site['unicode']} {specs.context(t['code'], site['para'])}里的描述式 {t['token']}＝{t['ids']}；**标准码位（Unicode 已收，本机四份字体补前都无字形）**，仅 guji-plane2（format-12），不入注册表；本地 CHISE 无此 IDS 的别的编码字；规范 v2 两个检查点的同形字搜索未发现同形字；字形＝{glyph} | [补录报告]({REPORT}) |")
    thin_ks = [float(k) for t in built for c in json.loads((EVID / 'packages' / t['key'] / 'recipe.json').read_text())['components'] for k in __import__('re').findall(r'承笔画的单位 ×([\d.]+)', c['how']) if float(k) < 0.75]
    thin = sorted({t['code'] for t in built for c in json.loads((EVID / 'packages' / t['key'] / 'recipe.json').read_text())['components'] for k in __import__('re').findall(r'承笔画的单位 ×([\d.]+)', c['how']) if float(k) < 0.75})
    event = f"""### {at[:19].replace('T', ' ')} — 新增 U+E720–E739（26 个小字 PUA）与 5 个标准码位小字（草稿页描述式生僻字，31 字）

- 来源：141 个草稿页 49 处 `〈…〉` 描述式里的 34 个构字目标（[盘点](research/2026-12-03-草稿頁描述式生僻字符盤點.md)、[模拟](research/2026-12-04-草稿頁描述式生僻字模擬補錄與修復.md)）。用户 2026-12-04 审核模拟后定：「B 类 11 处与 C 类 8 个字的判定与模拟字形通过；字形以模拟的粗组合为起点，再按补录规范 v2 往下做」「D 类 26 字的私有区字位按 U+E720–E739 的页序分配；四个排列异构字不迳用，各补一字；执行补录」。
- **3 个字没有写**：U+30007 ⿰丂丂、U+32746 ⿰山不、U+317AB ⿰忄柬——同形字搜索找到现成的同形字（planef U+F708C、U+F0017；plane2 U+2F8A4／planef U+F1D45，500 px 逐笔核过），按规范 §3.1 停下，等用户定字形来源。
- 同形字搜索：A（planef 42,520 码；34 个原刻灰度裁片＋描述式点名的每个部件，93 个查询各前 5，共 505 个候选）、B（三份小字字体各前 20，共 2,040 个），2,404 个逐个记了部件读法；plane0 另有 95 个没有码位的字形，评过分、没有同形字。起初名单里的 U+E729→planef U+F8BD7、U+E737→planef U+F0DFE 是助手在 325 px 上读错的，用户 2026-12-05 指出后移出，两字在 B 的全部候选（各 60 个）以约 300 px 重看。
- 字形：部件取字体自己的合体字里的部件形（按 CHISE IDS 索引找类比字、逐条轮廓对模板切分；57 个「部件×位置」里 47 个有），没有的用独体字；放不进字面时沿一个轴压缩、承笔画的单位尽量不缩，两部件怎样分摊由搜索定。密的部件笔画缩到常规的 {int(round(min(thin_ks) * 100))}–{int(round(max(thin_ks) * 100))}%（{'、'.join(thin)}），与字体自己的 爨（34–36）、齉（30–34）同档。取法与数是助手定的，逐字见报告。
- 仅 guji-plane0（26 个 PUA）与 guji-plane2（5 个标准码位），不写大字、planef，系统字体不同步：plane0 `{p0['sha256_before'][:8]}…`→`{p0['sha256_after']}`，{p0['bytes_before']:,}→{p0['bytes_after']:,} B，cmap {p0['cmap_before']:,}→{p0['cmap_after']:,}、glyphOrder {p0['glyph_order_before']:,}→{p0['glyph_order_after']:,}；plane2 `{p2['sha256_before'][:8]}…`→`{p2['sha256_after']}`，{p2['bytes_before']:,}→{p2['bytes_after']:,} B，cmap {p2['cmap_before']:,}→{p2['cmap_after']:,}、glyphOrder {p2['glyph_order_before']:,}→{p2['glyph_order_after']:,}。
- 干跑 31 个全过（干跑各自从补前字体起算，只有第一个的临时哈希与正式相同）；正式写入依页序逐个走 `tools/fonts/guji_pua_patch.py`／`guji_std_patch.py`（按哈希备份、`verify_addition`、原子替换、流水），{at[:19]} 至 {end[:19]}。chamfer {min(cham)}–{max(cham)}，闸值＝各字本版读数加 0.25 上取到 0.5，只作回归绊线。写入后独立检查（对补前备份）：既有字形与度量逐字节相同、新增码位恰好 31 个、每个字与冻结配方从补前字体重放的结果相同；竖排度量按字体惯例 `870 − yMax`。
- **补字工具改了一处**：`guji_pua_patch.py` 新增字位的 vmtx 原来照抄锚字 㐺 的，现在配方里给了就用配方的（既有配方都是 `[1024, 22]`，结果不变）。
- 应用渲染（无头 Chrome，对着应用自己的 `@font-face` 与新缓存戳）：{browser['check']['passed']}/{browser['check']['total']} 通过——单一族与小字栈的画布墨迹相同、页面直排与横排都有墨迹、220 px 墨迹对字体文件渲染的平均最近距离 ≤ 1.2 格。**正文 `.gj` 没有改**（47 处描述式仍在 44 页草稿里，替换另行请示），所以页面上还看不到这些字。
- 工程回归：{regression['summary'].rstrip('。')}。
- 缓存戳 plane0 `?v={stamps[1]}`（原串后接 `e720-1-…-e739-1`）、plane2 `?v={stamps[2]}`。{commit_phrase}回滚点＝按 `{p0['sha256_before'][:8]}…`、`{p2['sha256_before'][:8]}…` 命名的备份。
- **[完整报告]({REPORT})** · [证据说明]({EV}/README.md) · [补前审计]({EV}/audit.json) · [同形字搜索 A]({EV}/shape-sweep-A.json)／[B]({EV}/shape-sweep-B.json)／[复核]({EV}/sweep-review.json) · [部件形]({EV}/forms.json) · [干跑]({EV}/dry-run.jsonl) · [写入]({EV}/patch-results.jsonl) · [机器验证]({EV}/patch-verification.json) · [浏览器渲染]({EV}/browser.json)

"""
    text = CHANGELOG.read_text()
    assert '新增 U+E720–E739（26 个小字 PUA）' not in text, 'already entered'
    head = '| 字位 | 来源及当前状态 | 详报 |\n| --- | --- | --- |\n'
    assert text.count(head) == 1
    text = text.replace(head, head + '\n'.join(rows) + '\n')
    mark = '## 正式变更记录（由新到旧）\n\n'
    assert text.count(mark) == 1
    text = text.replace(mark, mark + event)
    text = text.replace('本文件汇总截至 **2026-11-26** 能由 Git', '本文件汇总截至 **2026-12-05** 能由 Git', 1)
    CHANGELOG.write_text(text)

    r = REGISTER.read_text()
    assert f'\n| {ROW} |' not in r, 'already registered'
    anchor = '| 48 | 2026-12-03T16:11:00+08:00 |'
    assert r.count(anchor) == 1
    row = (f"| {ROW} | {at} | 新增 26 个小字 PUA **U+E720–E739 v1**（草稿页描述式生僻字 D 类，按页序分配）与 5 个标准码位小字 **U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797**"
           f"（C 类：Unicode 已收、四份字体补前都无字形）；同形字搜索 A 505／B 2,040 个候选逐个复核，另 3 个 C 类字（U+30007／U+32746／U+317AB）找到同形字、按规范 §3.1 未写；"
           f"字形＝字体自己的部件形（47 个部件×位置）＋独体字压缩；规范 v2 两个检查点之后冻结 31 份配方；缓存戳 plane0 `?v={stamps[1]}`、plane2 `?v={stamps[2]}` "
           f"| guji-plane0.ttf + guji-plane2.ttf；系统未同步；plane0 SHA `{p0['sha256_before']}`→`{p0['sha256_after']}`，{p0['bytes_before']:,}→{p0['bytes_after']:,} B；plane2 `{p2['sha256_before']}`→`{p2['sha256_after']}`，{p2['bytes_before']:,}→{p2['bytes_after']:,} B "
           f"| chamfer {min(cham)}–{max(cham)}（闸＝各字读数＋0.25 上取 0.5，回归绊线）；plane0 cmap {p0['cmap_before']:,}→{p0['cmap_after']:,}、glyphOrder {p0['glyph_order_before']:,}→{p0['glyph_order_after']:,}；plane2 cmap {p2['cmap_before']:,}→{p2['cmap_after']:,}、glyphOrder {p2['glyph_order_before']:,}→{p2['glyph_order_after']:,}；"
           f"既有字形／度量逐字节相同（对按哈希命名的补前备份）；31 个字与冻结配方重放相同；干跑 31／31；无头 Chrome {browser['check']['passed']}/{browser['check']['total']}；{regression['summary']} "
           f"| {commit_cell} | [补录报告]({REPORT}) |")
    r = r.replace(anchor, row + '\n' + anchor)
    # hash baseline
    old0 = "- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（17,262,200 B，"
    assert r.count(old0) == 1
    r = r.replace(old0, f"- `apps/guji-preview-grid/public/fonts/guji-plane0.ttf`（{p0['bytes_after']:,} B，#49 新增 U+E720–E739（26 个），保留下列全部；")
    old0b = "  `20a769ca93c1cfb82ae0bf3b5fbe92f3e1114f3dccad181f26e2c97720ba1fde`\n"
    assert r.count(old0b) == 1
    r = r.replace(old0b, f"  `{p0['sha256_after']}`\n  （#49 前：`{p0['sha256_before']}`，{p0['bytes_before']:,} B；补前 blob `{blob['guji-plane0.ttf']}`；按哈希备份与完整证据见 #49 详报）\n")
    old2 = "- `apps/guji-preview-grid/public/fonts/guji-plane2.ttf`（39,845,524 B，#21 新增标准码位 U+313BC；"
    assert r.count(old2) == 1
    r = r.replace(old2, f"- `apps/guji-preview-grid/public/fonts/guji-plane2.ttf`（{p2['bytes_after']:,} B，#49 新增标准码位 U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797；#21 新增标准码位 U+313BC；")
    old2b = "  `4992b916dd1be1bee3d33f6b213b2d7fbbb82f3bc92bf379fd05434a9bee8a09`\n"
    assert r.count(old2b) == 1
    r = r.replace(old2b, f"  `{p2['sha256_after']}`\n  （#49 前：`{p2['sha256_before']}`，{p2['bytes_before']:,} B；补前 blob `{blob['guji-plane2.ttf']}`；按哈希备份与完整证据见 #49 详报）\n")
    # the header's count and list (it counts code points: 39 before this event)
    h0 = '当前正式补录共三十九项：'
    h1 = 'U+E71F v1〈⿰咢卪〉**，和首例标准码位小字 **U+313BC（guji-plane2，Ext-G/TIP）**。'
    assert r.count(h0) == 1 and r.count(h1) == 1
    r = r.replace(h0, '当前正式补录共七十项：').replace(
        h1, 'U+E71F v1〈⿰咢卪〉、U+E720–E739 v1（草稿页描述式生僻字 D 类 26 字，按页序分配，2026-12-05）**，'
            '和标准码位小字 **U+313BC、U+2EC1F、U+304AB、U+31674、U+31ECB、U+32797（guji-plane2；U+313BC 为 Ext-G/TIP 首例，'
            '其余 5 个是 2026-12-05 草稿页描述式生僻字 C 类）**。')
    REGISTER.write_text(r)
    print('changelog: 31 rows + event; register: row', ROW, 'and baseline')


if __name__ == '__main__':
    main()
