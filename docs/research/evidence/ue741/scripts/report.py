# -*- coding: utf-8 -*-
"""Write the report of this event from its records (繁體，證據與詳報的慣例): every number is read from the evidence files,
none is typed here. What was the assistant's to decide says so.

    python3 report.py        (after verify_font.py, browser_check.py, apply_text.py --verify, the app check, regression.py)"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import EVID, FIG, HEAD, REPO, RIGHT, T, ZHA  # noqa: E402

REPORT = REPO / ('docs/research/2026-12-08-U+E741火' + RIGHT + '补录报告.md')
TOP = '\U000200B9'
FONT = 'apps/guji-preview-grid/public/fonts/guji-plane0.ttf'
assert ord(HEAD) == 0x24229 and ord(RIGHT) == 0x22029 and ord(TOP) == 0x200B9 and ord(ZHA) == 0x3DE2


def load(name):
    return json.loads((EVID / name).read_text(encoding='utf-8'))


def recs(name):
    return [json.loads(l) for l in (EVID / name).read_text(encoding='utf-8').splitlines() if l.strip()]


def k(n):
    return f'{n:,}'


def main():
    audit, crop, sweep, build = load('audit.json'), load('crops.json'), load('sweep-review.json'), load('build-log.json')
    ver, browser, ann, cmp_ = load('patch-verification.json'), load('browser.json'), load('annotation.json'), load('app-check-compare.json')
    fire = load('unihan-screen/ranking.json')
    reg = json.loads((REPO / 'apps/guji-preview-grid/src/pua-registry.json').read_text(encoding='utf-8'))
    entry = next(g for g in reg['glyphs'] if g['cp'] == 'E741')
    tool = recs('patch-results.jsonl')[-1]['result']
    dry = recs('dry-run.jsonl')
    sw_a, sw_b, sw_x = load('shape-sweep-A.json'), load('shape-sweep-B.json'), load('shape-sweep-B50.json')
    before = audit['coverage_before']['guji-plane0.ttf']
    c, v, chk = build['checks'], build['verification'], ver['checks']
    ac, bc, xc = sweep['checkpoints']['A'], sweep['checkpoints']['B'], sweep['checkpoints']['B50']
    cnt = sweep['conclusion']['counts']
    sq, not_listed = cnt['when_the_query_must_also_match'], dict(rows=cnt['rows_in_B50_not_listed_by_A_or_B'], code_points=cnt['code_points']['new_in_B50'])
    assert sq['rows'] == 250 and sq['code_points'] == 229 and not_listed == dict(rows=240, code_points=221), (sq, not_listed)     # the reading corrected before the commit
    row = browser['rows'][0]
    o1, o2 = cmp_['occurrences']
    assert cnt['rows'] == dict(A=25, B=60, B50=300, total=385) and cnt['code_points']['all'] == 301, cnt
    left, right = build['components']
    hist = entry['history'][-1]
    ids = audit['identity']
    kin = ids['near_kin'][0]
    station = ids['station_record']
    rep1, rep2 = ann['replacements']
    assert ver['all_passed'] and browser['check']['passed'] == 1 and ann['verification']['all_passed'] and cmp_['all_passed'] and cmp_['expected_occurrences'] == 2
    assert len(kin['index']) == 1 and rep1['n'] == 1 and rep2['n'] == 2 and rep2['after'].startswith('⏎')
    KIN = chr(int(kin['code'][2:], 16))
    assert ord(KIN) == 0x243EF
    regress = load('regression.json') if (EVID / 'regression.json').exists() else {}
    has_reg = bool(regress) and regress.get('all_steps_ran')
    # two-stage commit: the first commit cannot know its own hash; scripts/backfill.py enters it into patch-verification.json afterwards
    landed = (ver.get('git_commits') or {}).get('font_and_evidence')
    assert landed is None or (isinstance(landed, str) and len(landed) == 40 and all(ch in '0123456789abcdef' for ch in landed)), landed
    commit = f'`{landed}`' if landed else '`待回填`'

    def git(*a):
        return subprocess.run(['git', *a], cwd=str(REPO), capture_output=True, check=True).stdout.decode().strip()
    # the last commit whose plane0 is the pre-event file (found by the blob, so that it holds before and after this event's own commit)
    pre_blob = git('hash-object', str(REPO / ver['backup']))
    pre_commit = next(cm for cm in git('rev-list', 'HEAD', '--', FONT).split() if git('rev-parse', f'{cm}:{FONT}') == pre_blob)
    assert pre_blob == git('ls-tree', 'HEAD', FONT).split()[2] or landed is not None, 'HEAD\'s plane0 is neither the pre-event file nor has this event been committed'
    # the register row of this event: the row of docs/font-operations.md that names the slot (docs_sync.py numbers it after the last row)
    rows = [int(m.group(1)) for l in (REPO / 'docs/font-operations.md').read_text(encoding='utf-8').splitlines()
            for m in [re.match(r'\| (\d+) \| ', l)] if m and '新增小字 PUA **U+E741 v1' in l]
    assert len(rows) == 1, rows
    row_no = rows[0]
    # the page's place in the two editions and the page image: from the records, not typed here
    wy, tw = station['wuying_edition'], station['tongwen_edition']
    page_rel = audit['position']['page_image'].split('/guji-ocr/', 1)[1]
    assert page_rel.startswith('raw/kangxizidian/pages_original/') and wy['page'] == T['page'] and ids['page_chars_of_page'][wy['nth_char'] - 1]['char'] == HEAD

    def reg_(key, name):
        return regress[key][name] if key in regress else '（未跑）'

    at_, vm, dv, jt, cp_ = (regress.get('app_tests') or {}), (regress.get('vitest_timeout_rerun') or {}), (regress.get('dataset_verifier') or {}), (regress.get('json') or {}), (regress.get('codepoints') or {})
    own_fail = at_.get('new_failures')
    app_line = '（未跑）'
    if at_:
        app_line = (f"{at_.get('tests')}；失敗 {len(at_.get('failed', []))} 條，其中基點既有（1111／1604／1740 三頁，`comment-out.spec.ts`）{len(at_.get('known_failures', []))} 條、"
                    f"點名其他頁（加頁流程未入庫的新頁）{len(at_.get('other_pages', []))} 條、本事件須負責的 {len(own_fail)} 條")
        if vm:
            app_line += f"；全語料那條單獨重跑{'通過' if vm.get('passed') else '未通過'}"
    dataset_line = '（未跑）' if not dv else (
        f"快照 {dv['snapshot']['pages']:,} 頁（清單裏有、檔案還沒落盤的 {len(dv['snapshot']['listed_without_file'])} 頁除外），解析器{'通過' if dv['parser']['exit'] == 0 else '未通過'}；"
        f"自檢除 {dv.get('one_line_pages')} 個一行頁（空白頁、封面）的「派生為空」外{'沒有其他失敗' if not dv.get('other_failures') else '還有：' + json.dumps(dv['other_failures'], ensure_ascii=False)[:300]}")
    tools = regress.get('tools_tests') or {}
    lint = regress.get('lint') or {}
    bld = regress.get('build') or {}
    idt = regress.get('ids_font_tools') or {}
    dfc = regress.get('diff_check') or {}
    unmapped = audit['hidden_forms']['guji-plane0.ttf']
    with_right = len(audit['encoding']['ids_containing_the_right_part']) + len(audit['encoding']['index_ids_containing_the_right_part'])
    occ1, occ2 = crop['occurrences']
    # what the report repeats in its own words must be in the records: the readings of the two minor columns, the encoding verdict, the page's audit
    col_right = '音各互見也分爲二字者非正字通云同'
    assert col_right + ' [the form] 俗省考說文古' + ZHA in occ1['position'] and '不作 [the form] 正字通亦非' in occ2['position']
    # the three nearest of checkpoint A and the nearest of checkpoint B that the checklist names
    assert all(p in sweep['conclusion']['A'] for p in ('U+F1E30（1.38', 'U+F632F（1.47', 'U+F6D1A（1.51')) and '（1.94，⿰夹羽）' in sweep['conclusion']['B']
    enc = audit['encoding']
    assert T['headword_ids'] is None and not ids['headword']['chise_ids'] and enc['ids_index']['hit'] is False
    assert not enc['raw_chise_equal_to_the_ids'] and not enc['raw_chise_containing_the_ids'] and enc['fallback_has_the_ids'] is False
    all_ids = [x['ids'] for x in enc['ids_containing_the_right_part']] + [x['ids'] for x in enc['index_ids_containing_the_right_part']]
    assert all_ids and all(RIGHT in s for s in all_ids) and '⿰火' + RIGHT not in all_ids and len(all_ids) == with_right
    page_pua = cp_.get('page') or {}
    assert page_pua['file'] == '3209.gj' and page_pua['pua_characters'] == ['U+E741'], page_pua
    # the two quoted lines with the slot written as its code; the glyph note line from the audit
    q1 = rep1['lines_after'][-1].replace(chr(T['cp']), T['code'])
    q2 = rep2['lines_after'][-1].replace(chr(T['cp']), T['code'])
    assert chr(T['cp']) in rep1['lines_after'][-1] and rep2['lines_after'][-1].startswith(chr(T['cp'])) and q2.startswith(T['code'])
    note = audit['draft']['glyph_note_lines'][0]
    assert note['text'].count(RIGHT) == 2 == audit['draft']['literal_right_part_outside_the_forms']
    # the large font the other session was writing at the time of the audit: what git says of it now
    LARGE = 'apps/guji-preview-grid/public/fonts/guji-large.ttf'
    large_subject = re.sub(r'[^\u0000-\uFFFF]+', lambda m: '〔' + ' '.join(f'U+{ord(c):X}' for c in m.group(0)) + '〕', git('log', '-1', '--format=%h %s', '--', LARGE))     # another event's subject: its characters are written as codes here
    large_now = '那個改動現已入庫，工作區的大字字體與 HEAD 相同' if not git('status', '--porcelain', '--', LARGE) else '那個改動現在仍未入庫'
    # the descriptive forms still in the pages the add workflow has not committed: counted here, at the time of writing (the workflow keeps adding pages)
    others = {}
    for p in sorted(git('ls-files', '--others', '--exclude-standard', 'datasets/kangxi-gold/annotations').splitlines()):
        if not p.endswith('.gj') or p == T['gj']:
            continue
        s_ = (REPO / p).read_text(encoding='utf-8')
        if '〈' in s_ or '〉' in s_:
            others[Path(p).stem] = [f'{i + 1}: {l.strip()}' for i, l in enumerate(s_.split('\n')) if '〈' in l or '〉' in l]
    other_pages = '、'.join('@' + x for x in others)
    # which steps were rerun after the full run (the lines below then show the latest reading of those steps)
    names = {'json': 'JSON 校驗', 'diff': '空白檢查', 'cp': '碼位審計'}
    done = sorted({st for x in (regress.get('reruns') or []) for st in x['steps']})
    assert all(st in names for st in done), done
    rerun_note = f"；{'、'.join(names[st] for st in done)}在全量之後重跑過，下面取最近一次的讀數" if done else ''
    tool_src = (REPO / 'tools/fonts/guji_pua_patch.py').read_text(encoding='utf-8')
    # the code-point audit's strict set after the glob fix of regression.py: the records, every script of the directory, the package's SVG
    n_scripts = len(list((EVID / 'scripts').glob('*.py')) + list((EVID / 'scripts').glob('*.mjs')))
    n_svg = len(list((EVID / 'package').glob('*.svg')))
    n_quote = len([f for f in cp_.get('quoting_files', []) if f.endswith('.py')])          # the scripts that only quote the sources' own bytes stay out of the strict set
    assert cp_.get('strict_files') == 25 + n_scripts - n_quote + n_svg and cp_.get('script_literals') == {}, (cp_.get('strict_files'), n_scripts, n_quote, n_svg)      # 25: the strict set before the fix (records, JSONL, recipe)
    assert "'--replace'" in tool_src and "'--expected-version'" in tool_src

    text = f"""# U+E741〈⿰火{RIGHT}〉小字補錄報告（@3209 草稿頁描述式生僻字，D 類單字）

日期：2026-12-08；執行時間：{sw_a['generated_at'][11:19]}（檢查點 A）至 {ann['verification']['at'][11:19]}（正文替換核對）；提交：{commit}（字體＋證據＋初版文檔）；文檔回填提交即本回填提交（按慣例不自引）。

## 結論

- **身份／Unicode／是否 PUA**：原刻是 **⿰火{RIGHT}**（左 火，右 {TOP} U+200B9 下壓 ⿸丆工；本頁兩處同形）。本地 CHISE 快照、IDS 索引與回退表裏都沒有 IDS 為 ⿰火{RIGHT} 的編碼字，含右部件 {RIGHT} 的 IDS 都配着別的部件；近親 {KIN} U+243EF 是 ⿰火⿱㢴土（右半不同）。按 E720–E740 的先例記作項目私有區字位 **U+E741 v1**。
- **為什麼需要補錄**：@3209 {HEAD} {T['headword_cp']} 條「{T['site_para']}」——原刻的兩個字格被站方寫成帶括號的描述式 {T['token_one_line']}，草稿 3209.gj 照錄；應用裏正文要顯示這個字，就得有字形。
- **寫入範圍**：僅 `guji-plane0.ttf`（小字）。不寫大字、plane2、planef，系統字體不同步。
- **用戶的話**：「處理3209頁草稿生僻字〈火{RIGHT}〉」（2026-12-08，附草稿文字與原刻截圖）。**字位、構形的取法與數、正文替換時保留兩行，都是助手定的，用戶尚未審**（見文末「助手定的、待用戶審的事」）。

## 來源與核驗

- **頁碼、字頭、原文**：康熙字典 @{T['page']}（{station['juan'].strip('〈〉')}，武英殿版第 {wy['page']} 頁第 {wy['nth_char']} 字，同文版第 {tw['page']} 頁第 {tw['nth_char']} 字），字頭 {HEAD} {T['headword_cp']}（站方記{station['radical']}部 {station['total_strokes']} 畫；本地 CHISE 快照沒有它的 IDS）。站方詞條 `pua_other={station['pua_other']}`，段落原文「{T['site_para']}」。該頁站方登記的字頭：{'、'.join(x['char'] for x in ids['page_chars_of_page'])}。右部件自己也是站方的一個條目（{RIGHT} U+22029，「{ids['right_part']['station_entry']['text_paragraphs'][0]}」）。
- **原圖**：`{page_rel}`（{audit['position']['page_image_bytes']:,} B，sha256 `{crop['page_image_sha256']}`）；站點圖 `pages/3209.jpg` 是擠壓過的衍生副本，定位字格用的是原始圖（按條目的文字在第 5 帶的兩個小列裏找到，沒有做圖像對位）。
- **位置（兩處）**：自右數第 5 帶（帶自右從 0 起編號是第 4 帶）——右小列自上而下第 {audit['position']['occurrences'][0]['row_0_based'] + 1} 格（「正字通云同」之後；字格框 {occ1['cell_box']}，保留墨跡 {occ1['ink_crop']}、{occ1['crop_size']}、{occ1['kept_px']:,} 像素）與左小列自上而下第 {audit['position']['occurrences'][1]['row_0_based'] + 1} 格（「不作」之後；字格框 {occ2['cell_box']}，{occ2['kept_px']:,} 像素）；字頭刻在自右數第 2 帶。右小列讀「{col_right}〔本形〕俗省考說文古{ZHA}」、左小列以「不作〔本形〕正字通亦非」起——**草稿的換行落在第二處描述式中間，不是原刻的換列處**（原刻右小列到「{ZHA}」止、左小列以「不作」起）。圖：`figures/ue741/entry-context.jpg`（字頭到第二處，兩個字格畫紅框、字頭畫藍框）、`zone-occ1.png`、`zone-occ2.png`（字格與鄰字）、`cell-print-x8.png`（原刻墨跡 ×8 與提取出的灰度裁片）、`identity-sheet.png`、`identity-zoom-1.png`、`identity-zoom-2.png`、`right-*-x10.png`（兩處的右半 ×10）。
- **字體覆蓋與補前基線**：四份字體補前都沒有 U+E741。plane0 `{before['sha256'][:12]}…`、{before['bytes']:,} B、cmap {k(before['cmap'])}、glyphOrder {k(before['glyph_order'])}。審計時 plane2、planef 與 HEAD 相同；大字字體 `guji-large.ttf` 當時已被另一個會話改寫、尚未提交（不在本事件範圍內，`audit.json` 的 `files_changed_by_another_session`）；{large_now}（最近一次動它的提交：{large_subject}）。
- **同形字搜索（規範 v2 §3.1，寫入之前）**：兩個檢查點加上助手的加掃，**按碼位去重 {cnt['code_points']['all']} 個候選逐個記了讀法，未發現同形字**（下面三條的結論是記錄裏的原文，簡體）。
  - 檢查點 A（planef {k(ac['fonts']['guji-planef.ttf'])} 個碼位；查詢＝用戶截圖、原刻兩處裁片、部件 火、部件 {RIGHT}，各前 5 名，{cnt['rows']['A']} 行；{sw_a['seconds']} 秒）：{sweep['conclusion']['A']}
  - 檢查點 B（plane0 {k(bc['fonts']['guji-plane0.ttf'])}、plane2 {k(bc['fonts']['guji-plane2.ttf'])}、planef {k(bc['fonts']['guji-planef.ttf'])} 個碼位；查詢＝作曲器 `ids_font_compose` 的第一版粗組合，各前 20 名，{cnt['rows']['B']} 行；{sw_b['seconds']} 秒；粗組合與這個檢查點之間沒有打磨）：{sweep['conclusion']['B']}
  - 加掃（助手加的，不是規範的檢查點；planef {k(xc['fonts']['guji-planef.ttf'])}、plane2 {k(xc['fonts']['guji-plane2.ttf'])} 個碼位；粗組合與兩處裁片各前 50 名，{cnt['rows']['B50']} 行，其中 {cnt['rows_in_B50_not_listed_by_A_or_B']} 行的字形（字體與碼位）是 A、B 沒列過的；{sw_x['seconds']} 秒）：{sweep['conclusion']['B50']}
  - 排名不是窮盡證明。碼位搜索看不到的地方另查了（`audit.json` 的 `hidden_forms`）：plane0 與大字字體只有 `vert` 一張 GSUB 表（{unmapped['gsub']['substitutions']}／{audit['hidden_forms']['guji-large.ttf']['gsub']['substitutions']} 條替換，都不觸及部件與字頭），plane2 與 planef 沒有 GSUB；四份字體都沒有 format-14 cmap；plane0 有 {unmapped['unmapped']} 個沒有碼位的字形，最近的 {unmapped['unmapped_nearest_to_the_print'][0]['score']} 是圓環一類的幾何符號（`figures/ue741/unmapped-nearest-plane0.png`）。
  - 編碼字另按形狀篩過（`unihan-screen/`）：Unihan 歸在火部的 {fire['radical_characters']:,} 個字，HanaMin 畫、同一把尺，最近 {fire['top40'][0]['code']} {fire['top40'][0]['chamfer']}；餘畫 {load('unihan-screen/residual.json')['range'][0]}–{load('unihan-screen/residual.json')['range'][1]} 的 {load('unihan-screen/residual.json')['drawn']} 個單列一張。三張表（`screen-*.png`）都看過，沒有同形的。
- **字形源與構形**（兩條取法引自 `build-log.json`，簡體原文；取法與數是助手定的、與 E720–E740 同一套；用戶 2026-12-04 審核模擬後定的是「字形以模擬的粗組合為起點，再按補錄規範 v2 往下做」）：
  - {left['how']}
  - {right['how']}
  - 成圖 {c['contours']} 條輪廓、{c['points']} 個點（兩部件輪廓數之和），框 {c['box']}，部件間距 {c['part_distances'][0]}，與兩部件並集的交併比 {c['union_iou']}。字形以小字字體自己的部件形為準，不擬合木刻；220／72／40／24 px 的審閱圖見 `figures/ue741/review.png`，部件形的來源見 `forms-sheet-0.png`。

## 操作與驗證

- **命令**：`var/venvs/scan-grid/bin/python tools/fonts/guji_pua_patch.py --cp E741 --dry-run`（干跑 {len(dry)} 次都通過，每次 {dry[0]['result']['chamfer']}／閘 {dry[0]['result']['chamfer_gate']}）→ `… --cp E741 --cache-version <舊戳>-e741-1`，寫入時間 {hist['at']}。配方先凍結（`tools/fonts/sources/e741-songti-v1.json`，與審閱過的配方包逐字節相同）、註冊表先登記（version 0），再干跑、再寫入。凍結後、寫入前做了碼位審計（配方與註冊表條目裏的增補平面字只有右部件、字頭、右部件形的來源字與近親）。
- **前後**：plane0 `{tool['sha256_before'][:12]}…`→`{tool['sha256_after']}`，{tool['bytes_before']:,}→{tool['bytes_after']:,} B；cmap {k(tool['cmap_before'])}→{k(tool['cmap_after'])}，glyphOrder {k(chk['glyph_order_before'])}→{k(chk['glyph_order_after'])}。
- **目標字形**：{c['contours']} 條輪廓、{c['points']} 個點、框 {c['box']}，hmtx {chk['metrics']['hmtx']}、vmtx {chk['metrics']['vmtx']}；對原刻裁片的 chamfer **{tool['chamfer']}**（閘 {tool['chamfer_gate']}；作曲時按同一算法量得 {v['chamfer_to_print_gate']}，閘值＝它加 0.25 後上取到 0.5）。閘只作迴歸絆線，不是字形身份的證明。
- **獨立驗收（`patch-verification.json`，全部通過）**：
  - 結構：對按補前哈希命名的備份，原有 {k(chk['glyph_order_before'])} 個字形逐字節相同、度量相同、cmap 項全留；新增的碼位只有 U+E741；字節有變的表只有 {', '.join(chk['tables_whose_bytes_changed'])}（`head` 只動了 checkSumAdjustment）；表集合不變，cmap 子表種類不變、沒有 format 14。
  - 字形：字體裏的字形與凍結輪廓逐點相同（坐標、在線標誌、輪廓終點、指令），編譯字節帶凍結哈希 `{chk['compiled_sha256'][:16]}…`；從備份與凍結配方經補字工具重放，字節相同；凍結配方＝審閱過的配方包；兩個來源字（plane0 {left['source_char']} U+{ord(left['source_char']):X}、plane2 {right['source_char']} U+{ord(right['source_char']):X}）仍是配方記下哈希的字形；干跑與寫入做出同一份字節；閘分由驗收腳本從寫成的字體重算，仍是 {chk['gate']['chamfer_recomputed']}。
  - 渲染：從寫成的字體按 220 px 渲染，對配方包的 220 px 圖（字形還沒進任何字體時從輪廓畫的），直接切齊交併比 {chk['raster_220']['iou_as_cut']}、允許 ±3 px 平移後最好 {chk['raster_220']['best_iou']}（平移 {chk['raster_220']['best_shift']}）——兩張圖出自不同的字體程序（配方包的臨時字體沒有 fpgm／prep／cvt），差一個像素，屬預期。
  - 記錄：註冊表條目 version {chk['registry']['version']}、一條 insert 歷史；共用這份字體的 {chk['entries_sharing_the_font']} 個條目的 plane0 基線都指向新文件（補字工具的既定行為）；`index.css` 的緩存戳與歷史裏記的一致。
- **應用自己的 @font-face（無頭 Chrome，`browser.json`，通過）**：GujiPlane0 單族畫布墨跡 220／72／40／24 px＝{'／'.join(str(row['single'][p]['ink_px']) for p in ('220', '72', '40', '24'))} 像素；小字棧 40 px 與單族相同（{row['stacked']['ink_px']}）；頁面直排與橫排都有墨跡（{row['page_ink']['vertical_40']}／{row['page_ink']['horizontal_40']}，220 px 橫排 {row['page_ink']['horizontal_220']}）；220 px 墨跡對字體文件渲染的平均最近距離 {row['expected_chamfer_220']} 格（≤1.2），交併比 {row['expected_iou_220']}；運行時錯誤 0。緩存戳 plane0 `?v=…{hist['cache_version'][-22:]}`。
- **真實應用（用戶的 dev server `[::1]:5173`，只讀，`app-check.json`、`app-check-compare.json`，通過）**：跳到 @3209，U+E741 在渲染矩陣裏出現 2 處（{o1['w']}×{o1['h']} px，字號 {o1['font_size_css_px']}，載入即可見、不用滾動）；兩個字格窗口內的墨跡與生產字體渲染的 U+E741 歸一化互相關 **{o1['ncc_own']}、{o2['ncc_own']}**，最近的別的字是 {o2['best_other']['codepoint']}（{o2['best_other']['ncc']}），兩處都排第一；瀏覽器自報畫這兩個字格的字體是 `{o1['font_expected']}`（應用的網絡字體）。字格截圖 `figures/ue741/app-check-3209-U+E741-1.png`、`-2.png`。編輯器沒有被鍵入，沒有保存。
- **工程回歸（`regression.json`；全量在 {regress['ran_at'][:16].replace('T', ' ')} 跑，當時工作區裏還有別的會話對大字字體的未提交寫入（其後已入庫）與加頁流程的新頁{rerun_note}）**：tools 測試（scan-grid venv，unittest）{k(tools['ran']) if tools.get('ran') else '（未跑）'} 條{'全過' if tools.get('passed') else tools.get('result')}；應用 vitest {app_line}；oxlint {lint.get('result', '（未跑）')}；`tsc -b && vite build` {'通過，dist 的 CSS 裏有新緩存戳' if bld.get('passed') else '（未跑）' if not bld else '未通過'}；ids-font-tools 測試{'與構建通過（它的 plane0 範圍 U+E701-E864 本就覆蓋 E741，`gujiRanges.ts` 不用重生成）' if idt.get('passed') else '（未跑）' if not idt else '未通過'}；生產解析器與數據集自檢：{dataset_line}；JSON／JSONL {jt.get('files', '（未跑）')} 份{'校驗通過' if jt.get('passed') else ''}；`git diff --check` {'通過' if dfc.get('passed') else '（未跑）' if not dfc else '未通過'}；碼位審計{'通過' if cp_.get('passed') else '（未跑）' if not cp_ else '未通過'}（腳本目錄裏沒有增補平面的字面值，`script_literals` 為空；嚴查的 {cp_.get('strict_files', '（未跑）')} 份記錄、配方與腳本裏，增補平面的字只有 {'、'.join(f"{c}（{v['count']} 處）" for c, v in sorted(cp_.get('non_bmp', {}).items()))}，都在「本字的相關字與該頁其他字頭」之內；另有 {len(cp_.get('quoting_files', [])) - n_quote} 份只引用來源字節的記錄（{'、'.join(f'`{f}`' for f in cp_.get('quoting_files', []) if not f.endswith('.py'))}）不計入嚴查，{n_quote} 份同類腳本（{'、'.join(f'`{f}`' for f in cp_.get('quoting_files', []) if f.endswith('.py'))}）與其餘腳本一樣受字面值檢查；3209.gj 裏私有區字只有 {'、'.join(page_pua.get('pua_characters', []))}、共 {page_pua.get('count')} 個，描述式括號 {page_pua.get('descriptive_marks_left')} 個）。

## 文檔與使用處

- Changelog（狀態表一行＋變更記錄一段）、登記簿 #{row_no}（plane0 哈希基線更新）、註冊表 `pua-registry.json`（E741，version {entry['version']}）、`index.css` 緩存戳與註釋、`docs/README.md` 與證據索引、應用 README（字體表一行＋一段說明）。
- **正文**：`datasets/kangxi-gold/annotations/3209.gj` 的兩處描述式換成 U+E741——第 {rep1['line_1based']} 行「同」之後的一處；行末「〈」與第 {rep2['line_1based'] + 1} 行行首連起來的第二處，**換成換行加字位、兩行仍是兩行**（「{q1}」／「{q2}」；U+E741 在這裏寫成碼位）。頁仍是草稿，清單不動。替換前後 sha256 `{ann['before_sha256'][:16]}…`→`{ann['after_sha256']}`，{ann['bytes_before']}→{ann['bytes_after']} B。edit-history 追加一條 `script.descriptive-chars`（兩個 op，UTF-16 偏移 {json.dumps([o['from'] for o in ann['ops']])}），`edit_history.py --pages 3209` 重放核對通過。3209.gj 與它的歷史文件是加頁流程還沒入庫的新頁，這次替換留在工作區。第 {note['line_1based']} 行字型注「{note['text']}」裏的兩個 {RIGHT} 是字本身、不是描述式，沒有動。

## 限制與回滾

- **已知限制**：
  - 字位 U+E741、字形的取法與數、保留兩行，都是助手定的，用戶尚未審（見下節）。審後要改字形，用補字工具的替換口 `--replace --expected-version 1` 重寫，並按規範 v2（它適用於既有碼位的字形修訂）重新留痕。
  - 同形字搜索是排名加逐個複核，不是窮盡證明；兩個檢查點都做了，另加掃到前 50 名。
  - chamfer 閘只作迴歸絆線，不能識別錯字。
  - 3209 頁與歷史文件尚未入 git；**開着 3209 頁的編輯器標籤頁要重新載入**，否則下一次改動會把編輯器裏的舊全文寫回磁盤（歷史裏是一條 `unverified` 的 `text`，這次替換要從歷史裏找回；見 edit-history 的 README「脚本改动」第 5 條）。
  - 加頁流程新加的頁裏還有別的描述式（生成本報告時點算尚未入庫的頁：{other_pages}，共 {len(others)} 頁），不在本次之內、沒有處理。
- **回滾**：字體——按補前哈希命名的備份 `{ver['backup']}`（{before['bytes']:,} B）或提交 `{pre_commit[:10]}` 裏的 blob `{pre_blob}`；連帶還原 `index.css` 的緩存戳與註釋、註冊表（{chk['entries_sharing_the_font'] - 1} 個舊條目的基線也會跟着回去）。正文——從 `edit-history/3209.jsonl` 最後一條之前的狀態找回，或把第 {rep1['line_1based']} 行的 U+E741 換回「〈火{RIGHT}〉」、第 {rep1['line_1based']} 行行末補回「〈」並把第 {rep2['line_1based'] + 1} 行行首的 U+E741 換回「火{RIGHT}〉」，再記一條歷史。機器流水 `var/unencoded/kangxi-unencoded/font-patches.jsonl` 只追加、不改。

## 機器證據

都在 `docs/research/evidence/ue741/`（複核圖在 `docs/research/figures/ue741/`）：

- [補前審計 audit.json](evidence/ue741/audit.json)：目標、身份（站方詞條、右部件條目與 page_chars）、兩處的位置、草稿事實、編碼查詢、四份字體補前覆蓋、GSUB／無碼字形核查、寫入範圍。
- [裁片 crops.json](evidence/ue741/crops.json)：兩個字格框、提取規則的逐項讀數；頁面網格 [grid-3209.json](evidence/ue741/grid-3209.json)。
- [同形字搜索 A](evidence/ue741/shape-sweep-A.json)、[B](evidence/ue741/shape-sweep-B.json)、[加掃](evidence/ue741/shape-sweep-B50.json)、[複核 sweep-review.json](evidence/ue741/sweep-review.json)（{cnt['code_points']['all']} 個碼位逐個的讀法）與 [計劃 sweep-plan.json](evidence/ue741/sweep-plan.json)；複核圖 `figures/ue741/review-*.png`、`kin-*.png`、讀法核對圖 `check-*.png`，工具的接觸表 `sweep-A-*.png`、`sweep-B-*.png`。
- [編碼字形狀篩選](evidence/ue741/unihan-screen/ranking.json)（`residual.json`、`fire.json`），表 `screen-*.png`。
- [部件形 forms.json](evidence/ue741/forms.json) 與 `figures/ue741/forms-sheet-0.png`；[構形記錄 build-log.json](evidence/ue741/build-log.json)；配方包 `package/`（recipe.json、glyph.svg、四個字號的圖）；作曲器的第一版粗組合 `rough-first/`。
- [干跑 dry-run.jsonl](evidence/ue741/dry-run.jsonl)、[寫入 patch-results.jsonl](evidence/ue741/patch-results.jsonl)、[獨立驗收 patch-verification.json](evidence/ue741/patch-verification.json)。
- [瀏覽器渲染 browser.json](evidence/ue741/browser.json)；[正文替換 annotation.json](evidence/ue741/annotation.json) 與 [diff](evidence/ue741/3209.diff)；真實應用 [app-check.json](evidence/ue741/app-check.json)、[app-check-compare.json](evidence/ue741/app-check-compare.json)。
- [工程回歸 regression.json](evidence/ue741/regression.json)（原始輸出在項目根 `logs/ue741/`，不入庫）。
- 腳本 `scripts/`：`identity.py`、`prep_crop.py`、`review_sheet.py`、`sweep_review.py`、`unihan_screen.py`、`audit_pre.py`、`forms_pairs.py`、`build_glyph.py`、`freeze.py`、`patch_one.py`、`verify_font.py`、`cache_stamp.py`、`browser_check.py`、`apply_text.py`、`app_check_compare.py`、`print_views.py`、`regression.py`、`docs_sync.py`、`links_check.py`、`report.py`、`backfill.py`（提交後回填哈希）。

## 檢查點清單（規範 v2）

- [x] 身份核驗（原刻放大 ×6–×10：右半是 {TOP} 下壓 ⿸丆工；站方詞條、page_chars、草稿一致；字頭 {HEAD} {T['headword_cp']}；近親 U+243EF 的右半是 㢴下土）
- [x] 編碼查詢（IDS 索引、CHISE 原始文件與回退表：無 ⿰火{RIGHT}；火部 {fire['radical_characters']:,} 字按形狀篩過）
- [x] 檢查點 A（planef 前 5；最近的三個是 {TOP} 字頭下接鬼、口形框、土）
- [x] 檢查點 B（三份小字字體各前 20；頭名 1.94 是 ⿰夾羽）→ 加掃到前 50 名
- [x] 碼位搜索看不到的：GSUB、format-14、無碼字形
- [x] 字形（部件取字體自己的同形部件形；220／72／40／24 px 審閱）、凍結配方、註冊表 version 0
- [x] 干跑 → 寫入（chamfer {tool['chamfer']}／閘 {tool['chamfer_gate']}）→ 獨立驗收全部通過
- [x] 緩存戳、應用 @font-face 渲染、真實應用只讀核對（兩處）
- [x] 正文替換與 edit-history、重放核對
- [x] 工程回歸{'（全部步驟都跑了）' if has_reg else '（見上节；有的步骤未跑）'}
- [{'x' if landed else ' '}] 兩段式提交與登記簿回填——{'字體提交 ' + commit if landed else commit}

## 助手定的、待用戶審的事

1. **字位**：U+E741 是 E740 之後的下一個空閒位（@3065 採用了廠商現成碼位 U+F7D39，沒有開字位）。用戶 2026-12-04 定的是「D 類 26 字的私有區字位按 U+E720–E739 的頁序分配」；這個字不在那 26 字裏，E740 是 2026-12-07 的延伸決定，E741 是它的延續，都是助手定的。
2. **構形**：兩個部件形各取同形類比字裏最大的那一組的第一個（火取 {left['source_char']} U+{ord(left['source_char']):X}、{RIGHT}取 {right['source_char']} U+{ord(right['source_char']):X}），放不進字面時沿 x 壓縮（440→376、685→572），分攤由搜索定——與 E720–E740 同一套數，不是為這個字另定的。
3. **正文保留兩行**：第二處描述式被草稿的換行切成「行末〈／行首火{RIGHT}〉」。替換成「換行＋字位」而不併成一行，是因為本事件只換描述式、不重排版面；這裏的換行不是原刻的換列處（原刻在「{ZHA}」之後換列），將來排版重排時兩行會由排版引擎重新決定。
4. **加掃到前 50 名**：規範只要求兩個檢查點（前 5、前 20）；B 的頭名都在 1.94 以外，助手多掃了 planef 與 plane2 的前 50 名（三個查詢），是加強、不是規範的步驟。

## 本輪抓到並更正的（如實入檔）

1. **候選數報錯**：助手先向用戶報過「245 個候選」；按三份搜索記錄用腳本重算是 {cnt['rows']['total']} 行、{cnt['code_points']['all']} 個碼位（`sweep-review.json` 的 `correction` 字段）。結論不變，數以記錄為準。
2. **把標籤抄進腳本時抄錯**：複核圖上的紅字標籤很小，讀法表（`sweep_review.py` 的 `READ`）裏有 9 處碼位、9 處 IDS 文字抄錯——8 處 planef 碼位因此對不上任何候選（`verdict()` 報「既無 IDS 又無讀法」）、1 處落在別的碼位上（斷言「每個讀法的碼位必須是候選」抓到）。改正之後 IDS 一律由索引取、不再手抄，另加了一組讀法核對圖（`check-*.png`）把碼位只差一個字符的候選逐個對過。
3. **帶的編號**：`common.py` 起初把兩處所在的帶記成第 3 帶，實為自右數 0 起的第 4 帶（網格記錄 `grid-3209.json` 核對後更正；字頭在第 1 帶）。
4. **事件短名的格式**：`e` 後誤用四位十六進制（得到 `ee741`），碼位斷言抓到，改成低三位。
5. **報告模板裏手寫的事實**：第一版模板把頁在兩版裏的位置、原圖路徑、「記錄裏有五個相關字」和「其餘有描述式的頁」寫成了手敲的字。出報告前逐項對過：位置與路徑改成從記錄讀出並加斷言；「記錄裏只有五個相關字」是手寫的概括——碼位審計嚴查的記錄裏實際出現的是 {len(cp_.get('non_bmp', {}))} 個（右部件、字頭、右部件形的來源字、近親），上部部件 {TOP} 只出現在引用來源字節的 `audit.json` 裏，報告改成照記錄列出；「其餘的頁」原寫 3 頁，按生成本報告時的工作區算是 {len(others)} 頁（加頁流程一直在加頁，這個數每次生成報告時現算）。
6. **回歸腳本的嚴查清單漏了腳本目錄**：`regression.py` 拼路徑時寫成 `EVID / '/scripts/*.py'`，pathlib 遇到絕對路徑會丟掉左邊，結果到根目錄下去找、一份都匹配不到——腳本從來沒進過嚴查清單（配方包的 SVG 也一樣），改正前 `strict_files` 是 25 份、改正後 {cp_.get('strict_files')} 份（多出的正是腳本目錄裏不屬於引用類的 {n_scripts - n_quote} 份與配方包的 {n_svg} 份 SVG）。保證不受影響：另一項 `script_literals` 對腳本目錄逐份查「有沒有增補平面的字面值」，比嚴查更嚴，一直是通的；嚴查結果裏增補平面的字的計數改正前後相同。出報告前對「嚴查了幾份」這句話時發現並改正。
7. **加掃「沒列過」的口徑**：`sweep_review.py` 起初按「同一字體、同一查詢、同一碼位」判一個候選 A、B 列過沒有，記成 {sq['rows']} 行、{sq['code_points']} 個碼位；提交前寫提交信息時對着候選清單重算，按字體與碼位計（不問查詢）是 {not_listed['rows']} 行、{not_listed['code_points']} 個碼位——另 {sq['rows'] - not_listed['rows']} 行、{sq['code_points'] - not_listed['code_points']} 個碼位 A 或 B 在別的查詢下列過。記錄、本報告、Changelog 與註冊表條目都按後一口徑重出（`sweep-review.json` 的 `definition` 與 `when_the_query_must_also_match` 記着兩種讀法）；{cnt['rows']['total']} 行、{cnt['code_points']['all']} 個碼位的總數與結論不變。
"""
    # the template's last line carries the indentation of its closing quotes: not written (git diff --check would stop on it)
    REPORT.write_text(text.rstrip() + '\n', encoding='utf-8')
    print('written', REPORT.relative_to(REPO), len(text.splitlines()), 'lines')
    outside = sorted({f'U+{ord(ch):05X}' for ch in text if ord(ch) > 0xFFFF})
    # the expected list from the variables and the records, not typed: the headword, the right part, the top component, the two source characters, the near kin, the page's headwords
    expected = {HEAD, RIGHT, TOP, left['source_char'], right['source_char'], KIN, *(x['char'] for x in ids['page_chars_of_page'])}
    assert outside == sorted({f'U+{ord(ch):05X}' for ch in expected if ord(ch) > 0xFFFF}), outside
    assert '\\U000' not in text and '\ufffd' not in text


if __name__ == '__main__':
    main()
