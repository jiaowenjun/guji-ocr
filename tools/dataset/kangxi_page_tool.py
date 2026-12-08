#!/usr/bin/env python3
"""数据集对照页「添加新页」的桥接工具：补爬数据 → 生成 .gj 草稿 → 更新金标清单。

数据优先级（不重复爬虫）：kangxi-crawl.sqlite3 已有的页数据/字头详情直接用；
缺什么由 scripts/fetch_kangxi_page.py / fetch_kangxi_entry.py 增量补抓
（两者自身即「库里有则零网络请求」，页码页 2 个请求、字头详情每字 1 个请求）。

动作：
  add --page N          补数据 → 生成 datasets/kangxi-gold/annotations/NNNN.gj 草稿
                        （字头行 + 释义段落带；未编码字形按全库实测语义归并：
                        K 码＝前字头古文变体——guwen 数量精确匹配时并入字头行
                        「#头 / 古文 / #AB」，不匹配时 #□ 占位紧跟主字头；2 段名伴随
                        字形只留注释；OCR 标尺把溢出到下页的尾段裁掉，下页添加
                        时自动续入）→ 回补本页未编码字形 svg 缓存 →
                        manifest.json 追加该页（status=draft）
                        （本页数据齐了即起后台预取 N+1…N+3：独立进程 prefetch-run
                        --background，不阻塞 add；本页正被预取识别时等它的结果，不重算）
                        → 响应带回最新清单（index）
     [--set-status PAGE TO]
                        先改那一页的标签并落盘，成了再加页（校对页「格式化并初校」用）
  status --page N --to draft|first|final
                        改页标签（草稿/初校/精校），只写 manifest
  dataset-index         只读当前 manifest 和 dataset-config.json
  crawl-glyphs --codepoints N ...
                        按码位解析当前人工身份映射及本地 SVG
  crawl-heads --page N   只读查询本页爬取字头；heads=null 表示阅读页尚未采集
  crawl-entry --codepoint N
                        只读查询单个码位的词条详情；entry=null 表示未收录
  crawl-strokes --codepoints N ... [--page N]
                        只读批量查字头的康熙式笔画（余画=extra_strokes）；同一字头几处
                        收录时带页号按页位取；未收录为 null
  head-continuation --page N
  register-info --page N    本页书脑下半格（卷名、部首、余画、页码；stdin 可带本页文本）
                        本页页首续文检查（只读）：以前页 .gj 现状算出上一页末字头
                        的站点全文余段，对照本页开头——none／ok／partial／missing／
                        unknown，缺的给出补入原文和原图证据；stdin 有内容时作为
                        本页文本（编辑缓冲），否则读盘
  ocr-pages             各页 OCR/预取浅状态清单（预取调试视图数据源）：
                        数据集页 ∪ 已爬页 ∪ OCR 缓存页，每页含采集完整度、
                        OCR 缓存状态（valid/stale/invalid/none）与元数据
  prefetch-status --page N
                        单页预取四步深查（只读现状，不抓取）：爬取/字头详情/
                        OCR/svg 存在性
  prefetch-run --page N [--until M] [--background]
                        手动执行预取链路（同 add 后台预取，逐页同步等待）：只补缺的
                        那一步——页数据、字头详情在库里就不联网；整页 OCR 缓存有效
                        就不识别；最后预热该页的字格检测缓存——独立验证
                        prefetch_next_page 行为
  prefetch-log --tail 50
                        logs/prefetch.log 尾部行（时间线展示）
  add-timing [--last 50]
                        加页／预取各步耗时汇总：读 logs/add-timing.jsonl
                        （每次 add、prefetch-run 追加一行分步记录；开发服务器
                        另记 http／browser 两类），打印各步均值／p95／最大
  replay-pages          流程演示样例集：所有初校（first）页 + 金标带/行数
  pipeline-replay --page N
                        单页全管线只读重放（零写盘）：数据现状→前页续入→
                        草稿四态演化（完整续文组装/整页尾裁/折行/重组）→
                        金标对照（字符流/行界带界 F1/漏多折/首分歧）

按页码访问（供 import 的消费者 API，不走子命令）：
  page_image(page)       → PageImage(path, sha256) | None（扫描图，两级定位同 _scan_for）
  page_image_bytes(page) → bytes | None
  page_heads(page)       → list[dict]（char/codepoint/k_code/svg…，页面顺序，含未编码字形）
  entry_detail(head)     → dict | None（字头详情：pinyin/guwen/text_paragraphs…，收单字或码位）
  page_ocr(page, model)  → str | None（执行识别：优先缓存，未命中提交服务并写缓存）
  page_columns(page)     → dict（列分割坐标：majors[8]/minors[16] 像素范围；失败含 error 键）
用法：python3 kangxi_page_tool.py add --page 329
      sys.path.insert(0, "tools/dataset"); from kangxi_page_tool import page_image, page_heads
仅依赖标准库。
"""
from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import json
import os
import tempfile
import time
import uuid
import re
import sqlite3
import subprocess
import sys
from datetime import date
from importlib import metadata
from pathlib import Path
from typing import AbstractSet, NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crawl"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kangxi_store  # noqa: E402
import paths  # noqa: E402
from kangxi_entry_parser import entry_card, resolve_entry  # noqa: E402
from kangxi_semantics import (  # noqa: E402
    IGNORED, RULES, _line_tokens, find_host_marks, strip_guwen_prefix, section_heading,
)
import run_timing  # noqa: E402 —— 加页／预取分步耗时记录（tools/dataset/run_timing.py）
import glyph_notes  # noqa: E402 —— 站点字形按语起草时改成 //： 注释（tools/dataset/glyph_notes.py）

HERE = Path(__file__).resolve().parent          # tools/dataset
CRAWL = HERE.parent / "crawl"
EVAL = HERE.parent / "eval"
REPO = HERE.parents[1]
MANIFEST = paths.GOLD_DIR / "manifest.json"
ANNOTATIONS = paths.GOLD_DIR / "annotations"
PAGE_BOUNDARIES = paths.GOLD_DIR / "page-boundaries.json"

STATUS_LABELS = {"draft": "草稿", "first": "初校", "final": "精校"}

def _log_ts(marker: str) -> None:
    """里程碑打点（[timing] 前缀，stderr + prefetch.log 双写）：分步耗时另见 run_timing。"""
    msg = f"[timing] {marker}"
    print(f"{time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)
    run_timing.mark(marker)
    try:
        import logging

        logging.basicConfig(
            filename=paths.LOGS_DIR / "prefetch.log", filemode="a",
            level=logging.INFO, format="%(asctime)s %(message)s",
        )
        logging.info(msg)
    except Exception:  # noqa: BLE001 —— 日志失败不影响主流程
        pass


def _fetch_summary(last: str, label: str) -> str:
    """fetch 脚本末行输出 → 一句带 label 的人话摘要（纯函数）。

    末行是全库 stats JSON（两个 fetch 脚本打印同一份），原样入 summaries 会让
    前端状态栏出现两段重复长 JSON。"""
    try:
        stats = json.loads(last)
    except ValueError:
        stats = None
    if isinstance(stats, dict) and "pages_total" in stats:
        return f"{label}：联网补抓完成（库内 {stats['pages_total']} 页 / {stats['entries_total']} 条字头）"
    return f"{label}：{last[:80]}" if last else f"{label}：完成"


def run_fetch(script: str, page: int, label: str) -> str:
    """复用既有爬取 CLI 增量补数据（库里有则零网络）；摘要转换在 _fetch_summary。"""
    with run_timing.stage(f"subprocess.{script}", page=page) as step:
        r = subprocess.run(
            [sys.executable, str(CRAWL / script), "--pages", str(page)],
            capture_output=True, text=True, timeout=600,
        )
    if r.returncode != 0:
        if step is not None:
            step["rc"] = r.returncode
        raise RuntimeError(f"{script} 退出码 {r.returncode}\n{r.stdout}\n{r.stderr}")
    last = (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr) else ""
    return _fetch_summary(last, label)


# ─（U+2500）：站点把破折号写作「──」，不计入匹配口径（@803 音臺──台背）
# ,（U+002C）：站点个别处把句读写作半角逗号（@2014 芮,無；原刻该处无字），与 ， 同等待遇；
# 格式化时转写为 ，
PUNCT_STRIP = "。，,·\"：:、；《》【】〔〕*　 \t\n\r─"


def _norm(text: str) -> str:
    """清洗为匹配口径：去标点/空白/书名括号（与 .gj 词法的剔除集一致）。"""
    return "".join(ch for ch in text if ch not in PUNCT_STRIP)


_FANQIE_MARK = "\U00020024"  # 𠀤：反切上字（双行小字）。OCR 从不读对——已缓存各页 1129 处
# 全被读成 30 余种形近字（𡖉／林／夶／叢……）或漏掉，比较本页开头时按通配处理
_TAIL_PIN_MIN = 6   # 尾部末 6–16 字在词条内只出现一次，末界即由它钉住
_CHAIN_GAP = 6      # 否则末界从最长匹配块向右只接两侧都不超过 6 字的后续匹配块


def _consume_costs(want: str, opening_n: str) -> list[int]:
    """从 opening_n 开头依次消费 want 各前缀的最小代价（下标 j = 消费 want[:j]）：
    匹配 0、错字 1、OCR 多出的字 1。多出的字只在已消费至少一字后才容许——开头
    另有一串字的不是余文的开头（调用方保证首字对上）。消费完 want[:j] 之后的字
    不计：余文可能只排了 j 字，后面已是本页首字头的文字。"""
    big = 1 << 30
    live = [0] + [big] * len(want)   # 读到当前位置、已消费 want[:j] 的代价
    done = list(live)                # 消费完 want[:j] 即停的最小代价
    for ch in opening_n[: len(want) + 4]:
        nxt = [big] * (len(want) + 1)
        for j, cost in enumerate(live):
            if cost >= big:
                continue
            done[j] = min(done[j], cost)
            if j > 0:
                nxt[j] = min(nxt[j], cost + 1)                  # ch 是 OCR 多出的字
            if j < len(want):
                nxt[j + 1] = min(nxt[j + 1], cost + (want[j] != ch))
        live = nxt
    return [min(d, l) for d, l in zip(done, live)]


def _opening_starts_with(rest: str, opening_n: str, unreadable_first: bool = False) -> bool:
    """本页 OCR 开头是否就是余文的开头，供余文很短、或 OCR 一开头就误识
    生僻字时判定（那时「连续 8 字」永远凑不齐）。余文首字须正好在 OCR 开头；
    首字是 𠀤 或 unreadable_first（古文变体字形）时 OCR 读不出它：这个字被读成
    的那一个字不算、漏掉也行。取余文前 8 个可读字：至少消费 4 字，代价随长度
    放宽（≤3 字全对、≤6 字错 1 字、更长错 2 字）；OCR 开头自身不足 8 字不算证据。"""
    if unreadable_first and not rest.startswith(_FANQIE_MARK):
        rest = rest[1:]
    unreadable = unreadable_first or rest.startswith(_FANQIE_MARK)
    want = rest.replace(_FANQIE_MARK, "")[:8]
    need = min(4, len(want))
    if not want or len(opening_n) < 8:
        return False
    for offset in ((0, 1) if unreadable else (0,)):
        if opening_n[offset] == want[0]:
            break
    else:
        return False
    costs = _consume_costs(want, opening_n[offset:])
    return any(costs[n] <= (0 if n <= 3 else 1 if n <= 6 else 2) for n in range(len(want), need - 1, -1))


def _pinned_tail_end(entry_n: str, tail_n: str, anchor: int) -> int | None:
    """尾部末 6–16 字在词条内只出现一次（且在首锚之后）时，返回它之后的库文位置。"""
    for k in range(min(len(tail_n), 16), _TAIL_PIN_MIN - 1, -1):
        suffix = tail_n[-k:]
        pos = entry_n.find(suffix)
        if pos >= anchor and entry_n.find(suffix, pos + 1) < 0:
            return pos + k
    return None


def _chained_tail_end(blocks: list) -> int:
    """尾部在库文中的末界：最长匹配块的终点，向右只接两侧都贴近的后续块。

    不能取「最远的块尾」：前页尾部与库文在末尾差一两个字时，没对上的那个
    字会被匹配到后文同字，末界随之跳后几十字（@505「註」跳 32 字），下页
    草稿页首就缺掉这一段。"""
    main = max(blocks, key=lambda b: b.size)
    end, tail_end = main.a + main.size, main.b + main.size
    for b in blocks:
        if b.a + b.size <= end or b.b + b.size <= tail_end:
            continue
        if b.a - end <= _CHAIN_GAP and b.b - tail_end <= _CHAIN_GAP:
            end, tail_end = b.a + b.size, b.b + b.size
    return end


def locate_tail(entry_n: str, tail_n: str, *, opening_n: str | None = None,
                next_head_n: str | None = None, confirm: bool = True,
                lead_n: str = "", variant_lead: bool = False) -> tuple[int | None, str]:
    """续入锚定：尾部前缀锚定 + 容差对齐。返回 (库文坐标末界, "") 或
    (None, 原因)，原因为 anchor / coverage 覆盖/总长 / fully / short_*。
    前页可能有个别校订增删（如站点文本少一字），整串子串匹配会整体失败，
    故先按 24→8 字递减锚定再 SequenceMatcher 容差（覆盖率 ≥0.9）。尾部末
    6–16 字在词条内唯一出现时末界由它钉住（@479 版本异文 30/34 仍可续入，
    覆盖率门槛降到 0.8）；否则取最长匹配块向右的贴近链（见 _chained_tail_end）。
    不足 8 字（含仅排下字头）只接受词条的精确前缀，并要求本页 OCR 开头
    证实余文；不能在全文中搜索短串（@370「廣韻」在些条出现两次）。若余文
    已到词条末尾且仅 8–24 字，可在同位置至多 2 字误识时用紧接的本页首字头
    锚定终点（@425「㑁」）；不接受插删或缺少下一字头证据。余文本身不足
    8 字、或 OCR 一开头就误识生僻字时，改为「开头几字的位置匹配」；本页
    OCR 开头就是本页首字头的大字时，页首没有续文。
    短前缀拒绝原因以 short_ 开头，供调用方提示待核而非误报校订不匹配。
    confirm=False 跳过 OCR 确认（前页已校对、尾部可信时用）。lead_n 是余文
    之前还应排在本页页首的文字（前页只剩光杆字头时，字头的古文行也排到了
    下页页首），OCR 确认时一并比较；variant_lead＝lead_n 以古文变体字形起头
    （变体表跨页分开排，下一个变体排在下页页首，@651「剔」古文 𠜓、𠠡）。"""
    if len(tail_n) < 8:
        if not entry_n.startswith(tail_n):
            return None, "short_prefix"
        end = len(tail_n)
        if end >= len(entry_n):
            return None, "fully"
        if not confirm:
            return end, ""
        if not opening_n:
            return None, "short_ocr_missing"
        # 只比较紧接页界的前 24 字；页中命中不能证明页首存在续文。
        # 至少 8 字连续匹配、总覆盖率 90%，且匹配须从两串开头开始。
        prefix = entry_n[end:end + 24]
        expected = (lead_n + entry_n[end:])[:24]
        observed = opening_n[:len(expected)]
        blocks = [b for b in difflib.SequenceMatcher(None, prefix, observed, autojunk=False)
                  .get_matching_blocks() if b.size]
        ordinary = (blocks and blocks[0].a == 0 and blocks[0].b == 0
                    and max(b.size for b in blocks) >= 8
                    and sum(b.size for b in blocks) >= len(prefix) * 0.9)
        if ordinary:
            return end, ""
        terminal = end + len(prefix) == len(entry_n) and 8 <= len(prefix) <= 24
        positional_errors = sum(a != b for a, b in zip(prefix, observed))
        next_at = opening_n[len(prefix):]
        if (terminal and len(observed) == len(prefix) and positional_errors <= 2
                and next_head_n and next_at.startswith(next_head_n)):
            return end, ""
        if next_head_n and opening_n.startswith(next_head_n) and not expected.startswith(next_head_n):
            return None, "short_ocr_mismatch"
        if _opening_starts_with(lead_n + entry_n[end:], opening_n, variant_lead):
            return end, ""
        return None, "short_ocr_mismatch"

    anchor = -1
    for k in range(min(len(tail_n), 24), 7, -1):
        anchor = entry_n.find(tail_n[:k])
        if anchor >= 0:
            break
    if anchor < 0:
        return None, "anchor"
    sm = difflib.SequenceMatcher(None, entry_n, tail_n, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size > 0]
    covered = sum(b.size for b in blocks)
    pinned = _pinned_tail_end(entry_n, tail_n, anchor)
    if covered / len(tail_n) < (0.8 if pinned is not None else 0.9):
        return None, f"coverage {covered}/{len(tail_n)}"
    end = pinned if pinned is not None else _chained_tail_end(blocks)
    if end >= len(entry_n):
        return None, "fully"
    return end, ""


def _bare_headword(tail_before: str) -> bool:
    """宿主字头之后前页再无内容（只剩注释／页码行），也没有古文标签：
    字头的古文行和释义都排到了下一页页首。"""
    if re.match(r"^\s*古\s*文", tail_before):
        return False
    return not any(
        l.strip() and not l.strip().startswith("//") and not re.fullmatch(r"@\d+|=+", l.strip())
        for l in tail_before.splitlines()
    )


def _variants_after_label(tail_before: str) -> set[str]:
    """前页古文标签之后已排入的变体字形（只认独占的 # 行；标签与变体同行的
    「#X古文：#Y」认不出，返回空集，调用方据此不再补变体行）。"""
    if not re.match(r"^\s*古\s*文", tail_before):
        return set()
    found: set[str] = set()
    for line in tail_before.splitlines():
        if line.lstrip().startswith("#"):
            found.update(ch for ch, large, _end, circle, book in _line_tokens(line)
                         if large and not circle and not book and ch.strip())
        elif not re.fullmatch(r"\s*古?\s*文?[\s：:，,、]*", line):
            break
    return found


def continuation_from_prev(
    page: int, store: kangxi_store.KangxiStore, *, trust: bool = False
) -> tuple[list[str], dict]:
    """前页（page-1）未完字头续入：取「宿主字头之后已放置的全部文本」在库内
    该字头的全量释义（段落拼接）中定位，返回余下的段落列表（首段可为半段，
    保留原文标点与未闭合书名的闭合括号）。

    宿主定位两级回溯：前页有字头则在前页找最后一个有库内详情者（行内
    「古文」变体无详情，溢出的是宿主字头）；前页是纯延续页（无字头标记，
    如 @332 整页是 @331「中」的续文）则逐页向前找宿主页，尾部 = 宿主页
    该字头之后 + 其后相邻页到 page-1 的全文拼接（已放置文本跨页累计）。
    页末字头在站点查無資料之列的（entry_gaps）到此为止：它的正文只能对照
    原图补录，续文没有库文可续，宿主不往前找。

    跨页书名靠 per-page 语义边界自然衔接：前页未闭合书名渲染为下开口，
    本页行首的孤儿】延续渲染为上开口（无需跨文件机制）。
    前页末尾只有字头、且该字头有古文变体时，古文行（古文：／#变体）同释义
    一样排在本页页首，放在余段最前（@698「匊」）；古文标签和前几个变体已在
    前页、后面的变体排到本页页首时同样带上（@651「剔」）。
    trust=True：前页已校对、尾部可信，不足 8 字的尾部不再要求本页 OCR 确认。
    """
    info = {"prev_page": page - 1, "head": None, "paragraphs": 0, "skipped": None}
    raw_prev = page_gj(page - 1)
    if raw_prev is None:
        info["skipped"] = f"前页 {page - 1} 不在数据集"
        return [], info

    def host_in(raw_text: str, source_page: int):
        """在单页文本中找最后一个有库内详情的主字头；返回 (head, detail, tail_raw, no_data)。
        标记解析走 find_host_marks（纯），库内详情查询在此（I/O）。
        no_data：页末字头在站点查無資料之列——它没有库文，续文无从算起，宿主不能往前找。"""
        for cand, end in reversed(find_host_marks(raw_text)):
            e = entry_detail(ord(cand), store, page=source_page) if len(cand) == 1 else None
            if e is not None:
                return cand, e, raw_text[end:], None
            if len(cand) == 1 and store.get_entry_gap(ord(cand)):
                return None, None, "", cand
        return None, None, "", None

    def skip_no_data(at: int, head: str) -> tuple[list[str], dict]:
        info["skipped"] = f"第 {at} 页末字头「{head}」站点查無資料，续文没有库文可续，请对照原图补录"
        return [], info

    raw = raw_prev
    head, detail, tail_raw, no_data = host_in(raw, page - 1)
    info["host_page"] = page - 1
    if no_data:
        return skip_no_data(page - 1, no_data)
    if detail is None:
        # 前页是纯延续页：逐页向前找宿主页，边回溯边累计纯延续页全文（正序），
        # 尾部 = 宿主页字头后文本 + 其后各页（含前页）全文拼接——支持任意长延续链
        chained: list[str] = [raw]  # 回溯途经的纯延续页（倒序收集，最后正序拼接）
        back = page - 2
        while back >= 1:
            cand_gj = ANNOTATIONS / f"{back:04d}.gj"
            if not cand_gj.exists():
                break  # 数据集不连续，回溯终止
            cand_raw = cand_gj.read_text(encoding="utf-8")
            h, e, t, no_data = host_in(cand_raw, back)
            if no_data:
                return skip_no_data(back, no_data)
            if e is not None:
                head, detail = h, e
                tail_raw = t + "\n" + "\n".join(reversed(chained))
                info["host_page"] = back
                break
            chained.append(cand_raw)
            back -= 1
        if detail is None:
            info["skipped"] = "前页及回溯各页的字头在库中均无详情"
            return [], info
    if detail is None:
        info["skipped"] = "前页字头在库中均无详情"
        return [], info
    info["head"] = head
    if _guwen_list(detail):
        info["guwen"] = _guwen_list(detail)
    if detail.get("selection_note"):
        info["source_note"] = detail["selection_note"]
    tail_before = tail_raw  # 宿主字头之后、前页上的原文（未剥古文行与注释）
    bare_head = _bare_headword(tail_before)
    tail_raw = strip_guwen_prefix(tail_raw)
    # 剥离注释行与页码/分隔行（伴随字形/归并来源等工具注释、回溯拼接各页
    # 带来的 @页码 行不是页面文本，混进尾部会让锚点在库内段落中找不到起点
    # ——@340 读 @339 丹条尾巴实测踩坑；@329 空白页整页只剩 @页码 行，
    # 不剥离则 locate_tail 覆盖率被 4 个杂字拖垮，其后各页跨空白页续入即断）
    tail_raw = "\n".join(
        l for l in tail_raw.splitlines()
        if l.strip() and not l.strip().startswith("//")
        and not re.fullmatch(r"@\d+|=+", l.strip())
    )
    paragraphs = [p for p in (detail.get("text_paragraphs") or []) if p.strip()]
    if not paragraphs:
        info["skipped"] = f"字头「{head}」无释义段"
        return [], info

    tail_n = _norm(tail_raw)
    # 全量释义拼接（含归一化坐标 → (段序, 段内原文下标) 映射）
    norm_chars: list[str] = []
    idx_map: list[tuple[int, int]] = []
    for pi, para in enumerate(paragraphs):
        for ci, ch in enumerate(para):
            if ch not in PUNCT_STRIP:
                norm_chars.append(ch)
                idx_map.append((pi, ci))
    entry_n = "".join(norm_chars)

    # 定位：先锚定（尾部前缀在库文中找起点），再容差对齐到尾串末尾（locate_tail）
    opening_n = None
    next_head_n = None
    guwen: list[str] = []
    variants = _guwen_list(detail)
    if variants and bare_head:
        guwen = ["古文：\n#" + "".join(variants)]      # 一项＝一带：古文行与变体同列
    elif variants:
        placed = _variants_after_label(tail_before)
        left = [g for g in variants if g not in placed]
        if placed and left:
            guwen = ["#" + "".join(left)]
    if len(tail_n) < 8 and not trust:
        md = _ocr_cache_read(page, store)  # 只读有效缓存；查询/重放不提交识别任务
        if md:
            opening_n = _norm("".join(_ocr_groups(md)))
            next_head_n = next(
                (_norm(item["char"]) for item in page_heads(page, store) if item.get("char")),
                None,
            )
    end, why = locate_tail(
        entry_n, tail_n, opening_n=opening_n, next_head_n=next_head_n,
        confirm=not trust, lead_n="".join(ch for ch in _norm("".join(guwen)) if ch != "#"),
        variant_lead=bool(guwen) and not guwen[0].startswith("古文"),
    )
    if end is None:
        if why.startswith("short_"):
            reason = {
                "short_prefix": "与词条开头不一致",
                "short_ocr_missing": "本页无有效 OCR，无法确认续文起点",
                "short_ocr_mismatch": "本页 OCR 开头不足以确认紧接的续文",
            }[why]
            info["skipped"] = f"跨页续文待核：前页「{head}」正文仅 {len(tail_n)} 字，{reason}，未自动续入"
        elif why == "anchor":
            info["skipped"] = "前页尾部与库内段落不匹配（可能已大幅校订），未自动续入"
        elif why.startswith("coverage"):
            info["skipped"] = f"前页尾部与库内段落对齐覆盖率 {why.partition(' ')[2]} 过低，未自动续入"
        else:  # fully：前页已收全，余段为空
            info["skipped"] = (
                f"前页 {page - 1} 的 .gj 已完整收录字头「{head}」全部 {len(paragraphs)} 段"
                "，无剩余正文可续入；若本页原图仍有该条续文，请核对前页的物理页界"
            )
            info["fully_included"] = True
        return [], info
    pi0, ci0 = idx_map[end]
    if end == 0 or idx_map[end - 1][0] != pi0:
        ci0 = 0  # 余文从新段开始（含前页仅字头），保留开书名号等前导标点
        opens = tuple(_OPEN_BRACKETS)  # 〔 与 【 同为书名框（站点转录的另一种写法）
        if tail_raw.rstrip().endswith(opens) and paragraphs[pi0].startswith(opens):
            ci0 = 1  # 开框已排在前页，续页不能再补一次
    out: list[str] = []
    rest = paragraphs[pi0][ci0:].strip()
    if rest:
        out.append(rest)
    out.extend(paragraphs[pi0 + 1:])
    info["paragraphs"] = len(out)
    return guwen + out, info


_PAGE_STRUCT = re.compile(r"@\d+|=+")
_HEAD_MIN = 4           # 余文不足 4 字时对齐找不到可靠的块，只做前缀判定
_HEAD_GAP = 6           # 余文开头缺 ≤6 字、本页开头另有 ≤6 字对不上：版本异文，不算缺
_HEAD_FOLLOW = 30       # 余文从本页第几字起存在时，其后这许多字须真的接着余文


def _page_stream(raw: str) -> str:
    """本页正文流：去 @页码／注释／标题行与 # $ ¥ 标记，标点空白同 _norm 剔除。"""
    drop = PUNCT_STRIP + "#$¥"
    out: list[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("//") or _PAGE_STRUCT.fullmatch(s) or section_heading(line):
            continue
        out.extend(ch for ch in line if ch not in drop)
    return "".join(out)


def _own_head_first(raw: str, guwen: set[str]) -> bool:
    """本页第一行内容是不是本页自己的字头行（而非上一页字头的正文、古文行）。
    字头行里只有宿主的古文变体时不算：变体表跨页分开排，下一个变体排在下页页首
    （@651「剔」古文 𠜓、𠠡）。"""
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("//") or _PAGE_STRUCT.fullmatch(s) or section_heading(line):
            continue
        if not s.startswith("#"):
            return False
        glyphs = {ch for ch, large, _end, circle, book in _line_tokens(line)
                  if large and not circle and not book and ch.strip() and ch not in IGNORED}
        return not glyphs <= guwen
    return False


def _head_state(rem_n: str, page_n: str, own_head: bool = False) -> tuple[str, int, bool]:
    """本页开头与余文的关系：(none／ok／partial／missing, 余文缺了几字, 是否只缺开头)。
    own_head＝本页第一行是本页自己的字头，页首不可能有续文。partial＝本页开头
    接在余文中间，缺前面 offset 字；missing＝整段没排入，或本页开头另有 ≥7 字
    对不上（那时只缺开头的 offset 字，见第三个返回值）。"""
    if not rem_n:
        return "none", 0, False
    if not page_n or own_head:
        return "missing", len(rem_n), False
    if len(rem_n) < _HEAD_MIN:
        return ("ok", 0, False) if page_n.startswith(rem_n) else ("missing", len(rem_n), False)
    blocks = [b for b in difflib.SequenceMatcher(None, rem_n[:400], page_n[:400], autojunk=False)
              .get_matching_blocks() if b.size >= _HEAD_MIN]
    if not blocks:
        return "missing", len(rem_n), False
    a, b = blocks[0].a, blocks[0].b
    # 余文开头缺 ≤6 字、本页开头另有 ≤6 字对不上：多为站点文本与原书的版本异文
    # （@464 首字不同、@505 站点多「釋文」），不算缺
    if a <= _HEAD_GAP and b <= _HEAD_GAP:
        return "ok", 0, False
    if b == 0:
        return "partial", a, True
    # 本页开头另有 ≥7 字对不上：其后确实接着余文时只缺开头 a 字，否则整段都不是
    return "missing", a, _follows(rem_n, page_n, a, b)


def _follows(rem_n: str, page_n: str, a: int, b: int) -> bool:
    """本页第 b 字起是否确实接着余文第 a 字（比较其后至多 _HEAD_FOLLOW 字，
    余文剩余不足时只比余文剩余的——其后已是本页首字头的文字）。"""
    n = min(_HEAD_FOLLOW, len(rem_n) - a)
    return difflib.SequenceMatcher(
        None, rem_n[a:a + n], page_n[b:b + n], autojunk=False).ratio() >= 0.8


def _head_evidence(head_n: str, page_n: str, opening_n: str | None) -> str:
    """缺的这段字在原图上的证据：ocr＝本页 OCR 开头读到了它；against＝本页
    OCR 开头是本页现有的文字（它不在本页页首：站点多出的校记、或前页尾部
    还没录完）；none＝无 OCR 或读不出。"""
    if not opening_n:
        return "none"
    # 页框外的手写批注会排在 OCR 最前（@468），容许它占去开头几字
    for offset in range(0, 11):
        if _opening_starts_with(head_n, opening_n[offset:]):
            return "ocr"
    if len(head_n) >= 5 and page_n:
        ratio = difflib.SequenceMatcher(None, page_n[:24], opening_n[:24], autojunk=False).ratio()
        if ratio >= 0.8:
            return "against"
    return "none"


def _raw_head(lines: list[str], offset: int) -> tuple[list[str], str]:
    """余文前 offset 个正文字对应的原文：(排在本页首行之前的整行, 接在本页
    首行行首的半行)。半行带上紧跟的句读；开书名号属下一段，不带。"""
    whole: list[str] = []
    used = 0
    for line in lines:
        for ci, ch in enumerate(line):
            if ch in PUNCT_STRIP:
                continue
            used += 1
            if used == offset:
                j = ci + 1
                while j < len(line) and line[j] in PUNCT_STRIP and line[j] not in _OPEN_BRACKETS:
                    j += 1
                return whole, line[:j].strip()
        whole.append(line)
    return whole, ""


def page_head_continuation(
    page: int, text: str | None = None, store: kangxi_store.KangxiStore | None = None
) -> dict:
    """本页页首是否缺上一页末字头的续文（只读；校对页「页首续文」提示的数据源）。

    余段 = 以前页 .gj 现状为准的站点全文余段：前页已校对、尾部可信，不要求
    本页 OCR 确认（continuation_from_prev(trust=True)）。再对照本页文本开头
    （text 给编辑缓冲，缺省读盘上的 .gj）：
      none     前页末字头已收全，本页不该有续文
      ok       本页开头就是余文的开头
      partial  本页开头接在余文中间，缺前面 offset 字
      missing  本页开头不是余文，整段没排入
      unknown  前页不在数据集、还没有内容，或前页尾部与库文对不上，算不出余段
    partial/missing 给出补入用的原文：insert_before＝排在本页首行之前的整行
    （一段一行，同 add 草稿），prepend＝接在本页首行行首的半行；以及原图
    证据 evidence（见 _head_evidence）。against 的不提示：这段字不在本页页首。
    """
    store = store or kangxi_store.KangxiStore(readonly=True)
    out: dict = {"ok": True, "page": page, "state": "unknown", "reason": None}
    raw_prev = page_gj(page - 1)
    if raw_prev is None:
        out["reason"] = f"前页 {page - 1} 不在数据集"
        return out
    if not _page_stream(raw_prev):
        out["reason"] = f"前页 {page - 1} 还没有内容"
        return out
    cont, info = continuation_from_prev(page, store, trust=True)
    out.update(prev_page=page - 1, host=info.get("head"), host_page=info.get("host_page"))
    if not cont:
        if info.get("fully_included"):
            out["state"] = "none"
        else:
            out["reason"] = info.get("skipped")
        return out
    rem_n = _page_stream("\n".join(cont))
    raw = (text if text is not None else page_gj(page)) or ""
    page_n = _page_stream(raw)
    state, offset, head_only = _head_state(rem_n, page_n, _own_head_first(raw, set(info.get("guwen") or [])))
    out.update(state=state, rest_chars=len(rem_n))
    if state in ("ok", "none"):
        return out
    head_n = rem_n[:offset] if head_only else rem_n
    md = _ocr_cache_read(page, store)  # 只读有效缓存；不提交识别任务
    opening_n = _norm("".join(_ocr_groups(md))) if md else None
    whole, half = _raw_head(cont, offset) if head_only else (cont, "")
    out.update(
        evidence=_head_evidence(head_n, page_n, opening_n),
        offset=offset,
        missing=head_n[:40],
        insert_before=whole,
        prepend=half,
    )
    return out


def cmd_head_continuation(page: int) -> dict:
    """stdin 有内容时用它作本页文本（编辑缓冲），否则读盘上的 .gj。"""
    text = None if sys.stdin.isatty() else (sys.stdin.read() or None)
    return page_head_continuation(page, text)


def page_gj(page: int) -> str | None:
    """给定页码 → 该页 .gj 原文（金标标注，人工校订后的真值）；未入库返回 None。

    数据集页的语义真值以本文件为准（page_heads 是站点爬取的原始索引）。"""
    gj = ANNOTATIONS / f"{page:04d}.gj"
    return gj.read_text(encoding="utf-8") if gj.exists() else None


def cmd_register_info(page: int, text: str | None = None, store: kangxi_store.KangxiStore | None = None,
                      preview: str | None = None) -> dict:
    """本页书脑（鱼尾栏）下半格：卷名、部首、余画、页码（register_info.py 的口径；校对页渲染图的数据源，
    只读）。stdin 给了文本就用它作本页文本（编辑缓冲），否则读盘上的 .gj；前面各页都读盘上的——卷名、
    部首、余画组从前面的页延续。部首开头没有圈的那一组按字头余画定，查爬取库。
    preview 给了就是「把待确定的圈注预览都补上之后」的本页文本：余画按它算（待确定的圈注先用着），
    strokesPending 说明这样算出的余画与只按已确定的文本算的不一样——那些圈注确认后它自然变成 false。"""
    import register_info  # noqa: E402 —— 延迟导入：只有这个子命令用
    if text is None or not text.strip():      # stdin 给了空白（只有换行）也算没给
        text = page_gj(page)
        if text is None:
            raise ValueError(f"页码不在数据集内：{page}")
    pages = {int(f.stem): f.read_text(encoding="utf-8") for f in sorted(ANNOTATIONS.glob("*.gj"))}
    store = store or kangxi_store.KangxiStore(kangxi_store.DEFAULT_DB, readonly=True)
    cache: dict[tuple[str, int], int | None] = {}

    def strokes(char: str, page: int) -> int | None:
        if (char, page) not in cache:
            record = head_strokes(store, ord(char[0]), page=page)
            cache[char, page] = record["extra_strokes"] if record else None
        return cache[char, page]

    info = register_info.register_info({**pages, page: text}, strokes=strokes)[page]
    pending = False
    if preview is not None and preview.strip() and preview != text:
        shown = register_info.register_info({**pages, page: preview}, strokes=strokes)[page]
        pending = (shown["strokes"], shown["groups"]) != (info["strokes"], info["groups"])
        info = {**info, "strokes": shown["strokes"], "groups": shown["groups"], "lo": shown["lo"], "hi": shown["hi"]}
    return {"ok": True, "page": page, "strokesPending": pending,
            **{k: v for k, v in info.items() if k not in ("seq", "hosts")}}


def parse_gj_bands(raw: str) -> tuple[list[str], list[list[str]]]:
    """ .gj 原文 → (头部行（注释 + @页码 行）, 大列带列表)（纯函数）。

    空行分隔 = 大列带（regroup 后的语义）；带内连续非空行 = 折叠小行。
    cmd_ocr_fold 与基准/评估脚本共用的解析口径。"""
    lines = raw.splitlines()
    head: list[str] = []
    body_start = 0
    for i, l in enumerate(lines):
        head.append(l)
        if l.strip().startswith("@"):
            body_start = i + 1
            break
    bands: list[list[str]] = []
    cur: list[str] = []
    for l in lines[body_start:]:
        if l.strip():
            cur.append(l)
        elif cur:
            bands.append(cur)
            cur = []
    if cur:
        bands.append(cur)
    return head, bands


def page_prefetch_state(page: int, store: kangxi_store.KangxiStore | None = None, *, include_markdown: bool = False) -> dict:
    """给定页码 → 预取四步现状（只读，不抓取）：fetch/entries/ocr/svg。

    与 _prefetch_pipeline 四步一一对应，调试视图与 prefetch-status 子命令
    共用。svg 口径 = codepoint 为空的未编码字形（与回补 scope 同口径）。"""
    s = store or kangxi_store.KangxiStore(readonly=True)
    missing = s.page_missing(page, ("reading", "scan"))
    chars = page_heads(page, s)
    miss_entries = s.coded_chars_missing_entries(page)
    # 缺详情不含站点查無資料的（定论，见 kangxi_store.save_entry_gap）；它们在这里单列
    no_data = "".join(c["char"] for c in chars if c.get("codepoint") in _site_gaps(chars, s))
    snapshot = ocr_cache_snapshot(page)
    ocr = {k: v for k, v in snapshot.items() if k != "markdown"}
    wanted = [c["svg"] for c in chars if c["codepoint"] is None and c.get("svg")]
    have = sum(1 for rel in wanted if (paths.RAW_KANGXI_SVG / rel).is_file())
    ocr_detail = {
        "valid": f"缓存有效（{ocr['chars']} 字，{ocr['fetched_at']}）",
        "stale": f"缓存失效（图已变或无图可比对，{ocr['chars']} 字）",
        "failed": "版框／字格检测无结果（空页、封面），不再重试",
        "none": "无 OCR 缓存（需预取）",
        "invalid": ocr["reason"],
    }[ocr["state"]]
    return {
        "page": page,
        "steps": {
            "fetch": {"ok": not missing,
                      "detail": "阅读页+原图齐全" if not missing else f"缺 {sorted(missing)}"},
            "entries": {"ok": not miss_entries,
                        "detail": (f"字头 {len(chars)}，缺详情 {len(miss_entries)}"
                                   + (f"（{''.join(miss_entries[:8])}…）" if miss_entries else "")
                                   + (f"；站点查無資料 {len(no_data)}（{no_data}）" if no_data else ""))},
            "ocr": {"ok": ocr["state"] == "valid", "detail": ocr_detail},
            "svg": {"ok": have == len(wanted),
                    "detail": (f"未编码字形 svg {have}/{len(wanted)}" if wanted
                               else "本页无未编码字形")},
        },
        "ocr": ocr,
        **({"markdown": snapshot["markdown"], "hint": snapshot["reason"] + "；请执行预取"}
           if include_markdown else {}),
    }


_MIN_OCR_CHARS = 20  # 整页 OCR 归一化下限：低于此视为服务残缺结果，不落缓存


def _scan_for(page: int, store: kangxi_store.KangxiStore) -> tuple[Path | None, str]:
    """定位页扫描图：crawl store 的 scan_file 优先；未登记（直接下载入库的
    312–328 等页）回退 kangxi-gold manifest 的 images_dir + sha256。"""
    row = store.get_page(page) or {}
    if row.get("scan_file") and Path(row["scan_file"]).is_file():
        return Path(row["scan_file"]), row.get("scan_sha256") or ""
    m = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {"pages": []}
    for e in m.get("pages", []):
        if e["page"] == page:
            img = Path(m["images_dir"]) / e["image"]
            if img.is_file():
                return img, e.get("sha256") or ""
    return None, ""


def _site_page_sha(page: int, store: kangxi_store.KangxiStore) -> str:
    """当前图 sha 的两级登记值查找（store 优先，回退 manifest），不查文件存在。

    与 _scan_for 的分工：_scan_for 找「实际可用文件」（img 与 sha 同源返回，
    文件不在则跳过该级），本函数只取登记指纹——图文件被移动/未挂载时缓存
    校验（_ocr_cache_meta 判 stale）仍能拿到归属值。"""
    sha = (store.get_page(page) or {}).get("scan_sha256") or ""
    if sha:
        return sha
    for e in load_manifest().get("pages", []):
        if e["page"] == page:
            return e.get("sha256") or ""
    return ""


def _page_sha(page: int, store: kangxi_store.KangxiStore) -> str:
    found = page_image(page, store)
    return found.sha256 if found else ""


def _original_call(action: str, page: int, *, force=False, wait=True) -> dict:
    """Run numerical dependencies in the same environment as proofreading."""
    python = os.environ.get("GUJI_SCAN_PYTHON") or str(REPO / "var/venvs/scan-grid/bin/python")
    args = [python, str(HERE / "original_ocr.py"), action, "--page", str(page)]
    if force:
        args.append("--force")
    if not wait:
        args.append("--no-wait")
    try:
        completed = subprocess.run(args, capture_output=True, text=True, timeout=180)
        result = json.loads(completed.stdout)
        if not isinstance(result, dict):
            raise ValueError("结果必须为对象")
        return result
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        return {"ok": False, "error": f"原图识别不可用：{error}"}


# ---- 按页码只读查询 API（供消费者 import；定位/数据口径与 add/OCR 链路一致）----
# store 可选注入共享实例（add 链路逐函数传同一 store）；缺省现开——
# 缺省只读连接，不初始化数据库；循环调用可注入共享 store。


class PageImage(NamedTuple):
    path: Path
    sha256: str


def page_image(page: int, store: kangxi_store.KangxiStore | None = None, *, source="original") -> PageImage | None:
    """给定页码 → 该页扫描图 (path, sha256)；未收录（未爬且不在数据集清单）返回 None。

    定位两级回退同 _scan_for：crawl store 的 scan_file 优先，未登记页
    （如直接下载入库的 312–328）回退 manifest 的 images_dir；sha256 供缓存键。
    """
    if source == "original":
        from original_ocr import image_for, digest
        try:
            img, _ = image_for(page, MANIFEST)
            return PageImage(img, digest(img))
        except (OSError, ValueError):
            return None
    if source != "site":
        raise ValueError("扫描图来源无效")
    img, sha = _scan_for(page, store or kangxi_store.KangxiStore(readonly=True))
    return PageImage(img, sha) if img else None


def page_image_bytes(page: int, store: kangxi_store.KangxiStore | None = None) -> bytes | None:
    """给定页码 → 扫描图字节（直接送 OCR / 预览用）；未收录返回 None。"""
    found = page_image(page, store)
    return found.path.read_bytes() if found else None


def page_heads(page: int, store: kangxi_store.KangxiStore | None = None) -> list[dict]:
    """给定页码 → 该页字头记录（页面顺序；含未编码字形）。

    字段同 page_chars 表：char（未编码字形为 None）、codepoint、k_code、
    svg、page_seq…。快速展示：[c["char"] or "□" for c in page_heads(n)]。
    纯延续页（如 @332）站点不标字头，返回 []；金标页的人工校订以 .gj 为准。
    """
    return (store or kangxi_store.KangxiStore(readonly=True)).get_page_chars(page)


def entry_detail(head: str | int, store: kangxi_store.KangxiStore | None = None,
                 *, page: int | None = None, svg: str | None = None) -> dict | None:
    """字头＋可选来源页位／缩略图 → 卡片详情；未收录返回 None。

    旧缓存从保存的 HTML 按需重解析，查询零网络、零写盘。续文使用宿主页位，
    不使用当前续页。缺 HTML 或卡片归属不明时保留旧文，后者附 selection_note。

    head 收单字（'丹'）或十进制码位（ord，如 20025）；未编码字形无码位不可查。
    记录字段：sword/pinyin/zhuyin/radical/total_strokes/guwen（古文变体，
    「、」分隔）/text_paragraphs（释义段，有序）/juan/unihan/cangjie 等。
    raw_html 不含（体积），需要原始页走 KangxiStore.get_entry。
    """
    s = store or kangxi_store.KangxiStore(readonly=True)
    row = s.get_entry(head) if isinstance(head, int) else s.get_entry_by_char(head)
    if row is None:
        return None
    return resolve_entry(row, head=chr(head) if isinstance(head, int) else head, page=page, svg=svg)


def _page_entry_details(chars: list[dict], page: int, store) -> dict:
    """页内按缩略图取卡片；同码位重复出现时不覆盖不同来源。"""
    return {item.get("svg") or item["codepoint"]:
            entry_detail(item["codepoint"], store, page=page, svg=item.get("svg"))
            for item in chars if item["char"]}


def _site_gaps(chars: list[dict], store: kangxi_store.KangxiStore | None) -> dict[int, dict]:
    """本页字头里站点查無資料的（store.entry_gaps，{码位: 行}）；没有带码位的字头时不查库。
    这样的字头没有库文：草稿只有字头行，正文须对照原图补录。"""
    codes = [c.get("codepoint") for c in chars if c.get("codepoint") is not None]
    return store.entry_gaps(codes) if codes else {}


# 同一张图连续没得到可用结果后，重试间隔逐次拉长（秒），到头就一天一次。识别服务按图像内容去重，
# 连失败结果也存着：空页、封面、被上游拒掉的图，重试多少次都是同一个结果，只是白占服务。
OCR_RETRY_BACKOFF = (900, 1800, 3600, 7200, 14400, 28800, 57600, 86400)


def _attempt_file(page: int, kind: str) -> Path:
    # 放在 OCR 缓存目录下：换了缓存目录（测试、别的库）记账也跟着走
    return paths.OCR_CACHE_DIR / "original" / "attempts" / f"{kind}-{page:04d}.json"


def ocr_attempt_failed(page: int, sha: str, kind: str) -> int:
    """一次识别没得到可用结果：按图指纹记一笔，返回这张图累计几次。记不上不影响调用方。"""
    entry = _read_cache(_attempt_file(page, kind)) or {}
    fails = entry.get("fails", 0) + 1 if sha and entry.get("sha256") == sha else 1
    try:
        _atomic_json(_attempt_file(page, kind), {"page": page, "sha256": sha, "fails": fails, "last": time.time()})
    except (TypeError, ValueError, OSError):
        pass
    return fails


def ocr_attempt_succeeded(page: int, kind: str) -> None:
    try:
        _attempt_file(page, kind).unlink()
    except OSError:
        pass


def ocr_retry_delay(page: int, sha: str, kind: str, now: float | None = None) -> float:
    """这一页还要等多少秒才该再试；现在就该试、或没有失败记录（图换了也算）→ 0。"""
    entry = _read_cache(_attempt_file(page, kind))
    if not entry or not sha or entry.get("sha256") != sha or not entry.get("fails"):
        return 0.0
    try:
        fails, last = int(entry["fails"]), float(entry["last"])
    except (KeyError, TypeError, ValueError):
        return 0.0
    waited = (now if now is not None else time.time()) - last
    return max(0.0, OCR_RETRY_BACKOFF[min(fails, len(OCR_RETRY_BACKOFF)) - 1] - waited)


def ocr_backoff_wait(store: kangxi_store.KangxiStore, kind: str) -> float:
    """还有页在重试退避里时，最早到期的那一页还要等多少秒；没有 → 0。"""
    with store._conn() as c:
        rows = [(r[0], r[1]) for r in c.execute(
            "SELECT page, scan_sha256 FROM pages WHERE scan_sha256 IS NOT NULL")]
    return min((delay for page, _ in rows if (delay := ocr_retry_delay(page, _page_sha(page, store), kind)) > 0), default=0.0)


def page_ocr(page: int, model: str = "paddle",
             store: kangxi_store.KangxiStore | None = None, *, force: bool = False,
             wait: bool = True) -> str | None:
    """给定页码 → 该页扫描图的 OCR 文本（markdown）；不可得返回 None。

    model 参数保留旧接口，当前仅 "paddle"，实际识别用原始扫描图的本地 ONNX
    PP-OCRv6（original_ocr.py，经 var/venvs/scan-grid 环境调用），其他值
    抛 NotImplementedError。
    读取顺序与 add/折行链路一致（_ocr_markdown）：持久缓存
    （var/ocr-cache/original，prefetch_ocr.py 预填）→ 未命中则本地现算并
    回写缓存；无图 / 环境或模型不可用 / 超时 → None。
    持久缓存同时校验原图指纹、识别算法签名、来源和模型。
    """
    if model != "paddle":
        raise NotImplementedError(f"OCR 模型 {model} 暂不可用（当前仅 paddle）")
    return _ocr_markdown(page, store or kangxi_store.KangxiStore(readonly=True), force=force, wait=wait)


def _column_seg():
    """惰性导入列分割模块（EVAL 目录注入 sys.path，幂等）——page_columns
    与 ocr_regroup_bands 共用的唯一入口，避免两处各写一份路径注入。"""
    if str(EVAL) not in sys.path:
        sys.path.insert(0, str(EVAL))
    import kangxi_column_seg  # noqa: E402

    return kangxi_column_seg


def page_columns(page: int, store: kangxi_store.KangxiStore | None = None, *, source="original") -> dict:
    """给定页码 → 列分割坐标（像素绝对坐标，右→左阅读序）。

    直接透传 kangxi_column_seg.segment（单页默认参数，与该脚本 CLI 单页
    调用同口径；多页 pitch 池化是 CLI 批处理行为，不属单页语义）。差异仅
    一处：图定位走 page_image 两级回退（store scan_file → manifest
    images_dir）后显式传 img_path，而非 segment 内部硬拼 IMGDIR——爬取时
    用过别的 --out 的页也能定位；无图返回 {"page", "error"}（不抛
    FileNotFoundError）。返回结构：block [x0,y0,x1,y1] / pitch（列距）/
    majors[8]（大列，每项 kind=pair|wide、x1/x2、minors[2] 小列：
    x1/x2/cx + y1/y2 墨迹范围 + cap/chars_est + bound detected|grid）。
    分割失败时含 "error" 键——判断口径同 ocr_regroup_bands。numpy/Pillow
    惰性导入。结果存 var/ocr-cache/column-seg（加页的后台预取会给下一页先算好）：
    它只取决于图像字节、列分割源码和版面分析给的正文框，任一变了就重算。
    """
    if source == "original":
        from original_ocr import read_cached, read_failure
        cached = read_cached(page, MANIFEST)
        if cached:
            return cached["columns"]
        failed = read_failure(page, MANIFEST)
        if failed:  # 无版框的页（空页、封面）：检测的定论已记下，不必再起子进程重测一遍
            return {"page": page, "error": f"原图版框／字格检测无结果：{failed['error']}"}
        return _original_call("columns", page)
    if source != "site":
        raise ValueError("扫描图来源无效")
    img = page_image(page, store, source="site")
    if img is None:
        return {"page": page, "error": "扫描图不存在（store 与 manifest 均未定位到）"}
    seg = _column_seg()
    with run_timing.stage("columns.cache_read", page=page) as step:
        sha, vl = _file_sha256(img.path), seg.block_bbox_for(page)
        cached = _column_seg_cache_read(page, sha, vl)
        if step is not None:
            step["hit"] = cached is not None
    if cached is not None:
        return cached
    with run_timing.stage("columns.segment", page=page):
        result = seg.segment(page, img_path=str(img.path))
    _column_seg_cache_write(page, sha, vl, result)
    return result


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _column_seg_algorithm() -> str:
    """列分割结果除图像外还依赖什么：列分割源码与数值库的版本。"""
    digest = hashlib.sha256()
    src = EVAL / "kangxi_column_seg.py"
    digest.update(src.read_bytes() if src.is_file() else b"absent")
    for lib in ("numpy", "Pillow"):
        try:
            digest.update(f"{lib} {metadata.version(lib)}".encode())
        except metadata.PackageNotFoundError:
            pass
    return digest.hexdigest()


def _column_seg_cache_read(page: int, sha: str, vl: tuple | None) -> dict | None:
    """上次（多半是预取预热）留下的列分割结果；图、源码、版面分析的正文框任一变了就不认。"""
    entry = _read_cache(paths.COLUMN_SEG_CACHE_DIR / f"{page:04d}.json")
    wanted = list(vl) if vl is not None else None
    if (not entry or not sha or entry.get("sha256") != sha or entry.get("page") != page
            or entry.get("algorithm") != _column_seg_algorithm() or entry.get("vl") != wanted
            or not isinstance(entry.get("result"), dict) or "majors" not in entry["result"]):
        return None
    return entry["result"]


def _column_seg_cache_write(page: int, sha: str, vl: tuple | None, result: dict) -> None:
    """存给下一次用；存不上（结果转不成 JSON、磁盘问题）只是下次再算。"""
    try:
        _atomic_json(paths.COLUMN_SEG_CACHE_DIR / f"{page:04d}.json",
                     {"page": page, "sha256": sha, "algorithm": _column_seg_algorithm(),
                      "vl": list(vl) if vl is not None else None, "result": result})
    except (TypeError, ValueError, OSError):
        pass


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(json.dumps(value, ensure_ascii=False) + "\n")
            f.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def _read_cache(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def ocr_text_valid(markdown: str) -> bool:
    return len(_norm("".join(_ocr_groups(markdown)))) >= _MIN_OCR_CHARS


def ocr_cache_snapshot(page: int, cur_sha: str = "") -> dict:
    """所有读侧、状态页、预取共用的有效性判定；旧缓存缺 model 按 paddle 解释。

    cur_sha 不再使用（原图指纹由 read_cached 自己比对），留着兼容旧调用；
    调用方不必为它先摘要一遍原图（外置盘冷读约 0.1 秒）。"""
    from original_ocr import read_cached, read_failure, cache_path
    entry = read_cached(page, MANIFEST)
    failure = None if entry is not None else read_failure(page, MANIFEST)
    state = ("valid" if entry is not None else "failed" if failure is not None
             else "stale" if cache_path(page).exists() else "none")
    reason = {"valid": "原图 ONNX 缓存有效", "stale": "原图或识别代码已变化，需重新预取",
              "none": "尚无原图 ONNX 缓存",
              "failed": "原图版框／字格检测无结果（空页、封面）；图与识别代码不变不再重试"}[state]
    return {"state": state, "reason": reason,
            "fetched_at": (entry or failure or {}).get("fetched_at"),
            "chars": len(entry["markdown"]) if entry else 0,
            "markdown": entry["markdown"] if entry else None}


def _ocr_cache_meta(page: int, cur_sha: str) -> dict:
    return {k: v for k, v in ocr_cache_snapshot(page, cur_sha).items() if k != "markdown"}


def _ocr_cache_read(page: int, store: kangxi_store.KangxiStore) -> str | None:
    return ocr_cache_snapshot(page)["markdown"]


def ocr_cache_valid(page: int, store: kangxi_store.KangxiStore | None = None) -> bool:
    return ocr_cache_snapshot(page)["state"] == "valid"


def ocr_cache_write(page: int, store: kangxi_store.KangxiStore, markdown: str, *, sha: str | None = None) -> bool:
    # Legacy import helper. Site markdown cannot populate the original ONNX cache.
    sha = sha or _site_page_sha(page, store)
    if not sha or not ocr_text_valid(markdown):
        return False
    _atomic_json(paths.OCR_CACHE_DIR / f"{page:04d}.json",
                 {"page": page, "sha256": sha, "model": "paddle", "markdown": markdown,
                  "fetched_at": date.today().isoformat()})
    return True


def original_ocr_ready() -> bool:
    """Local runtime/model readiness; no HTTP request or model download."""
    from original_ocr import MODEL
    python = os.environ.get("GUJI_SCAN_PYTHON") or str(REPO / "var/venvs/scan-grid/bin/python")
    return Path(python).is_file() and MODEL.is_file()


def ocr_service_up() -> bool:
    """本地 paddleocr-baseline 服务是否在线。"""
    import urllib.request

    try:
        with urllib.request.urlopen("http://127.0.0.1:8010/health", timeout=3) as r:
            return json.loads(r.read()).get("service") == "ocr"
    except Exception:
        return False


def ocr_submit_markdown(payload: bytes, filename: str) -> str | None:
    """提交图片字节到本地 OCR 服务（job → 轮询 → 提取 markdown）。

    服务未运行 / 提交失败 / 轮询超时 → None；成功终态但无文本 → ""（空页、
    封面这类无字图——确定性结果，与失败区分，调用方按需回退）。
    """
    import urllib.request

    base = "http://127.0.0.1:8010"
    with run_timing.stage("ocr.health", file=filename):
        if not ocr_service_up():
            return None
    boundary = uuid.uuid4().hex
    file_field = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n"
    ).encode() + payload + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{base}/ocr/images",
        data=file_field,
        headers={"content-type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    view: dict = {}
    polls = 0
    try:
        with run_timing.stage("ocr.submit", file=filename):
            with urllib.request.urlopen(req, timeout=120) as r:
                submit = json.loads(r.read())
        image_id = submit.get("image_id")
        if not image_id:
            return None
        deadline = time.time() + 600
        with run_timing.stage("ocr.poll", file=filename) as poll_step:
            while time.time() < deadline:
                polls += 1
                if poll_step is not None:
                    poll_step["polls"] = polls
                with urllib.request.urlopen(f"{base}/ocr/images/{image_id}", timeout=30) as r:
                    view = json.loads(r.read())
                # weimo 视图：result 非 null 即终态成功；error 非 null 即失败
                if view.get("result") is not None:
                    break
                if view.get("error") is not None:
                    return None
                # 没好才等。先查后等：服务按图像内容去重，见过的图（连失败结果也算）当场就给已存的结果，
                # 先睡 3 秒会让每次重复尝试都白等这么久（2026-11-27 实测 3.1 秒 → 0.05 秒）
                time.sleep(3)
            else:
                return None
    except Exception:
        return None

    result_view = view.get("result") or {}
    md_text = result_view.get("markdown") or ""
    if not md_text:
        md_text = (
            ((result_view.get("json") or {}).get("result") or {}).get("layoutParsingResults")
            or [{}]
        )[0].get("markdown", {}).get("text", "")
    return md_text


class OcrBusy(RuntimeError):
    """后台预取不等：这一页正被别的进程（多半是加页本身）识别。"""


def _ocr_markdown(page: int, store: kangxi_store.KangxiStore, *, force: bool = False,
                  wait: bool = True) -> str | None:
    """执行路径：先读有效持久缓存，未命中才识别。失败不缓存，下次调用可重试。

    同一页同时只有一个进程在识别（original_ocr 的页锁）：wait=True 等正在算的那个算完、
    直接用它的结果；wait=False 时抛 OcrBusy。"""
    if not force:
        with run_timing.stage("ocr.cache_read", page=page) as step:
            cached = _ocr_cache_read(page, store)
            settled = cached is None and _ocr_settled_empty(page)
            if step is not None:
                step["hit"] = cached is not None
                step["no_result"] = settled
        if cached is not None:
            return cached
        if settled:
            # 版框／字格检测对这一页的定论已记下（空页、封面）：不再起子进程换回同一句拒绝
            ocr_attempt_failed(page, _page_sha(page, store), "page")
            return None
    started = time.monotonic()
    result = _ocr_recognize(page, force=force, wait=wait)
    _record_ocr_timing(page, result, time.monotonic() - started)
    if result.get("busy"):
        raise OcrBusy(f"@{page} 正被别的进程识别")
    if result.get("ok") is not True:
        ocr_attempt_failed(page, _page_sha(page, store), "page")
        return None
    ocr_attempt_succeeded(page, "page")
    return result["markdown"]


def _ocr_inprocess() -> bool:
    """这个进程要不要自己识别：后台预取进程起的时候带 GUJI_OCR_INPROCESS=1，且跑在 scan-grid 环境里
    （认得出 onnxruntime）。是的话模型只载入一次、常驻到进程退出——每页省下子进程启动与建模型会话
    （空载约 1.2 秒，机器忙时 2 秒）。加页进程是系统 python3、批量脚本，照旧走子进程。"""
    global _OCR_INPROCESS
    if _OCR_INPROCESS is None:
        from importlib.util import find_spec

        _OCR_INPROCESS = (os.environ.get("GUJI_OCR_INPROCESS") == "1"
                          and find_spec("onnxruntime") is not None)
    return _OCR_INPROCESS


def _ocr_recognize(page: int, *, force: bool, wait: bool) -> dict:
    """识别子进程的替身或本尊：能就地识别就在本进程调 recognize_page（同一把页锁、同一份缓存）。"""
    if _ocr_inprocess():
        from original_ocr import recognize_page

        try:
            return recognize_page(page, force=force, wait=wait, interactive=True)
        except Exception as e:  # noqa: BLE001 —— 与子进程出错同一口径：报回 ok=False，由调用方记一次失败
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return _original_call("ocr", page, force=force, wait=wait)


_OCR_INPROCESS = None


def _ocr_settled_empty(page: int) -> bool:
    """整页识别对这一页已记下「无结果」的定论（original_ocr.read_failure）。"""
    try:
        from original_ocr import read_failure

        return read_failure(page, MANIFEST) is not None
    except (ImportError, OSError, ValueError, TypeError):
        return False


def _record_ocr_timing(page: int, result: dict, wall: float) -> None:
    """识别子进程报回来的分段（等锁、版框字格、切片、建模型、推理…）记进本次耗时；
    子进程内总数之外的部分（解释器启动、导入、结果回传）记作 startup。"""
    timing = result.get("timing") if isinstance(result, dict) else None
    if not isinstance(timing, dict):
        return
    inner = timing.get("total")
    detail = {k: v for k, v in timing.items() if k != "total"}
    if isinstance(inner, (int, float)):
        detail["startup"] = round(max(0.0, wall - inner), 3)
    run_timing.add("ocr.detail", wall, page=page, **detail)


_SIDE_STRIP_RE = re.compile(r"康熙字典|[子丑寅卯辰巳午未申酉戌亥]集[上中下]?")


def _ocr_groups(md_text: str) -> list[str]:
    """OCR markdown 的行组列表，剥掉页缘邊題组。

    邊題（版框外侧的卷次/部首题签，如「子集上·丶部」）物理上是页面最左列，
    OCR 排在末组；其字符（子/集/上/畫…）与词条正文伪匹配会虚增对齐末界
    （@334 实测：末块 (cand 959, ocr 374)「二」来自邊題「四畫 十二」，
    页界被推迟 ~40 字致欠裁）。仅剔除末尾 ≤2 个短组且含题签特征的组，
    正文组不满足「短 + 含卷次标记」不会误伤。
    """
    groups = [g.replace("\n", "") for g in md_text.split("\n\n") if g.strip()]
    dropped = 0
    while groups and dropped < 2:
        tail_n = _norm(groups[-1])
        if len(tail_n) <= 16 and _SIDE_STRIP_RE.search(tail_n):
            groups.pop()
            dropped += 1
        else:
            break
    return groups


_TAIL_WINDOW = 30  # 末段判信窗口（归一化字数）


def _tail_stats(blocks: list, e: int, window: int = _TAIL_WINDOW) -> tuple[int, int, int]:
    """块尾 e 前一窗的 (匹配字数, 窗长, 末端连续匹配长度)。blocks 为归一化
    候选坐标上互不重叠的匹配块（difflib.get_matching_blocks 过滤 0 后天然如此）。"""
    lo = max(0, e - window)
    m = sum(min(b.a + b.size, e) - max(b.a, lo) for b in blocks if b.a < e and b.a + b.size > lo)
    run = 0
    i = e - 1
    while i >= lo and any(b.a <= i < b.a + b.size for b in blocks):
        run += 1
        i -= 1
    return m, e - lo, run


def _align_cut(cand_n: str, ocr_n: str, full_page: bool = False) -> tuple[int | None, str]:
    """归一化双串对齐求裁点（纯函数）：返回 (裁点, 回缩说明) 或 (None, 拒绝原因)。

    裁点是候选坐标里页面的最后一字位置。门槛按「裁点前区域」判信而非
    OCR 全长：页面含新字头时匹配数天然小于 OCR 全文（334：候选末段 375
    字，页面上只有前 ~79 字）。要求裁点区域至少 20 字且其中过半是真实
    匹配（连续性证据），否则放弃裁剪回退全量。
    full_page=True 用于整页草稿候选（含溢出到下页的全量词条）：此时候选天然
    大于页面，判信改按 OCR 侧——页面文本须过半被候选解释（@334 实测：候选
    961 字仅 ~270 字在页上，按候选侧判信会误拒正确裁点 924）。

    末段局部判信（2026-11-14 加）：全局 cover 门槛拦不住「末界后的伪匹配」
    ——库文尾段比书页长时（@331 个条库文多 84 字、@324 丕条多 6 字，站点
    版本差异），真匹配在物理页界处断流，其后是「切集韻韻會正韻」类韻書
    套话碎块（@331 实测 GT 后 13/52 字真匹配）或孤字（山/从不），把末界
    虚增。回缩规则：从最大块尾向左找首个「末窗密度 ≥0.5 且非孤字收尾
    （末端连续匹配 ≥2）」的块尾作裁点；全部不达标 → 不可信不裁。好页实测
    末窗密度 0.83–1.00 且以 ≥2 连续块收尾，不受影响。
    """
    sm = difflib.SequenceMatcher(None, cand_n, ocr_n, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size > 0]
    if not blocks:
        # 两串非空但零公共块（@358：坏 OCR 单字「寧」与续文无交集）→
        # 判不可信拒绝，而非 max() 空序列崩溃
        return None, "对齐不可信（零匹配块）"
    cover = sum(b.size for b in blocks)
    end0 = max(b.a + b.size for b in blocks)
    # 末段局部判信回缩（见 docstring）
    end, why_tail = end0, ""
    for e in sorted({b.a + b.size for b in blocks}, reverse=True):
        m, wlen, run = _tail_stats(blocks, e)
        if wlen >= 10 and m >= wlen * 0.5 and run >= 2:
            end = e
            break
    else:
        return None, "对齐不可信（末段匹配稀疏）"
    if end < end0:
        why_tail = f"，末段判信回缩 {end0 - end} 字"
    if end < 20:
        return None, f"对齐不可信（裁点 {end} 字过短）"
    span = len(ocr_n) if full_page else end
    if cover < span * 0.5:
        return None, f"对齐不可信（页面 {span} 字中匹配 {cover}）"
    return end, why_tail


_TAIL_REVIEW_MAX = 4
_TAIL_ANCHOR_MIN = 12
_TAIL_REVIEW_MARK = "页尾待核："
_NEXT_OPENING_LEN = 24


def _tail_context(cand_n: str, ocr_n: str, end: int) -> tuple[str, str]:
    """原裁点对应的连续匹配块、其后 OCR 余文；不把后续孤字伪匹配当锚点。"""
    blocks = difflib.SequenceMatcher(None, cand_n, ocr_n, autojunk=False).get_matching_blocks()
    block = next((b for b in blocks if b.size and b.a + b.size == end), None)
    if block is None:
        return "", ""
    return cand_n[block.a:end], ocr_n[block.b + block.size:]


def _prefix_edit_costs(source: str, observed: str) -> list[int]:
    """局部编辑距离：消费全部 observed 时，source 各前缀的代价（含零长度）。"""
    row = list(range(len(source) + 1))
    for i, ch in enumerate(observed, 1):
        nxt = [i]
        for j, src in enumerate(source, 1):
            nxt.append(min(row[j] + 1, nxt[j - 1] + 1, row[j - 1] + (src != ch)))
        row = nxt
    return row


def _review_tail_cut(cand_n: str, ocr_n: str, end: int) -> tuple[int, str]:
    """短尾局部复核（纯函数）：裁点不动，只说明 OCR 余文为什么不能自动延伸。

    有余文即待核。能判的原因逐条给出——余文超过 4 字、连续锚点不足 12 字、
    前文定位不唯一、库文已结束或下一字是新字头、局部差异超过 1 字、容错裁点
    不唯一、需要插入/删除字符、OCR 尾文还匹配到更后面的库文；都不成立时同样
    待核：只凭文本距离分不清「一字之差」与「OCR 多识」，没有独立旁证不延伸。
    """
    anchor, rest = _tail_context(cand_n, ocr_n, end)
    if not rest:
        return end, ""
    preview = rest[:_TAIL_REVIEW_MAX]

    def pending(reason: str) -> tuple[int, str]:
        nearby = cand_n[end:end + _TAIL_REVIEW_MAX] or "（无）"
        return end, (
            f"，{_TAIL_REVIEW_MARK}OCR 余文「{preview}」{len(rest)} 字，库文邻文「{nearby}」，"
            f"{reason}；请核对末列原图"
        )

    if len(rest) > _TAIL_REVIEW_MAX:
        return pending(f"超过 {_TAIL_REVIEW_MAX} 字局部复核范围")
    if len(anchor) < _TAIL_ANCHOR_MIN:
        return pending("连续匹配锚点不足")
    anchor = anchor[-_TAIL_WINDOW:]
    if cand_n.find(anchor) != cand_n.rfind(anchor) or ocr_n.find(anchor) != ocr_n.rfind(anchor):
        return pending("前文定位不唯一")
    # 多看一个源字以检查相邻裁点的插入/删除歧义，不允许越过新字头。
    source = cand_n[end:end + len(rest) + 1].split("#", 1)[0]
    if not source:
        return pending("库文已结束或下一字为新字头，不能推断缺字")
    costs = _prefix_edit_costs(source, rest)
    best = min(costs[1:])
    ends = [i for i in range(1, len(costs)) if costs[i] == best]
    if best > 1:
        return pending("局部差异超过 1 字")
    if len(ends) != 1:
        return pending("局部容错存在多个裁点")
    size = ends[0]
    addition = source[:size]
    if size != len(rest) or sum(a != b for a, b in zip(addition, rest)) != best:
        return pending("需要插入或删除字符，不能自动延伸")
    blocks = difflib.SequenceMatcher(None, cand_n, ocr_n, autojunk=False).get_matching_blocks()
    if any(b.size and b.a >= end + size for b in blocks):
        return pending("OCR 尾文还匹配到更后面的库文，位置存在歧义")
    return pending(f"局部只差 {best} 字但没有独立旁证，未自动延伸")


def _review_next_page_gap(cand_n: str, ocr_n: str, end: int,
                          next_n: str | None) -> tuple[int, str]:
    """用下一页开头反向检查本页 OCR 末界；只处理相邻的 1–4 字短缺口。

    下一页开头在候选中采用固定长度窗口，至多容许 1 字替换，且最优位置必须
    唯一。它只能证明两页 OCR 锚点之间有缺口，不能证明缺字属于哪一页——两页
    OCR 都没读出这段字，所以裁点不动，只标记待核。
    """
    if not next_n or len(next_n) < _TAIL_ANCHOR_MIN:
        return end, ""
    anchor, rest = _tail_context(cand_n, ocr_n, end)
    if rest or len(anchor) < _TAIL_ANCHOR_MIN:
        return end, ""
    anchor = anchor[-_TAIL_WINDOW:]
    if cand_n.find(anchor) != cand_n.rfind(anchor) or ocr_n.find(anchor) != ocr_n.rfind(anchor):
        return end, ""

    opening = next_n[:min(_NEXT_OPENING_LEN, len(next_n))]
    matches: list[tuple[int, int]] = []
    for pos in range(end, min(len(cand_n), end + _TAIL_REVIEW_MAX) + 1):
        source = cand_n[pos:pos + len(opening)]
        if len(source) != len(opening) or "#" in source:
            continue
        diff = sum(a != b for a, b in zip(source, opening))
        if diff <= 1:
            matches.append((diff, pos))
    if not matches:
        return end, ""
    best = min(diff for diff, _ in matches)
    positions = [pos for diff, pos in matches if diff == best]
    if len(positions) != 1:
        return end, ""
    next_pos = positions[0]
    gap = cand_n[end:next_pos]
    if not gap:
        return end, ""
    if len(gap) > _TAIL_REVIEW_MAX or "#" in gap:
        return end, ""

    def pending(reason: str) -> tuple[int, str]:
        return end, (
            f"，{_TAIL_REVIEW_MARK}本页尾锚与下页首锚之间有库文短缺口「{gap}」，"
            f"{reason}；不能仅按缺口字数补入，请核对本页末列原图"
        )

    return pending("两页 OCR 都没读出这段字，归页未确认")


def _page_boundary_reviews() -> dict:
    value = _read_cache(PAGE_BOUNDARIES)
    pages = value.get("pages") if value else None
    return pages if isinstance(pages, dict) else {}


def _verified_boundary_cut(cand_n: str, end: int, scan_sha: str,
                           review: dict | None) -> tuple[int, str]:
    """应用绑定扫描指纹和两侧文本锚的人审页界；失配时静默回退 OCR 裁点。"""
    if not isinstance(review, dict) or not scan_sha or review.get("scan_sha256") != scan_sha:
        return end, ""
    before = _norm(review.get("tail_before") or "")
    after = _norm(review.get("head_after") or "")
    if len(before) < _TAIL_ANCHOR_MIN or len(after) < _TAIL_ANCHOR_MIN:
        return end, ""
    pos = cand_n.find(before)
    if pos < 0 or pos != cand_n.rfind(before):
        return end, ""
    verified = pos + len(before)
    if cand_n[verified:verified + len(after)] != after:
        return end, ""
    limit = review.get("max_adjust", _TAIL_REVIEW_MAX)
    if not isinstance(limit, int) or not 0 <= limit <= _TAIL_REVIEW_MAX:
        return end, ""
    if abs(verified - end) > limit or "#" in cand_n[min(end, verified):max(end, verified)]:
        return end, ""
    return verified, f"，已核页界：扫描指纹及两侧库文锚一致，调整 {verified - end:+d} 字"


def ocr_page_cut(
    page: int, text: str, store: kangxi_store.KangxiStore, full_page: bool = False
) -> tuple[int | None, int, str]:
    """OCR 对齐求本页物理末界：返回 (裁点, 候选归一化长度, 说明)。

    裁点是候选文本归一化坐标里页面的最后一字位置；None = 不可信/不可用，
    调用方不应裁剪。文本始终以库内转写为准，OCR 只作范围标尺（全量测试：
    21 页 micro-CER 5.65%；干净链路 @332→333 裁剪与人工初校差 1 字）。
    判信规则见 _align_cut；整页模式还检查 OCR 未匹配尾文、相邻两页 OCR 锚点
    之间的短缺口，以及绑定扫描指纹和两侧文本锚的已核页界记录。
    说明含「页尾待核」时返回的只是暂定裁点，调用方必须保留待核提示，不能
    将裁后全部文字直接宣称为已确认的下页内容。
    """
    md_text = _ocr_cache_read(page, store)
    cand_n = _norm(text)
    if md_text is None:
        return None, len(cand_n), "OCR 不可用"
    ocr_n = _norm("".join(_ocr_groups(md_text)))
    if not ocr_n:
        return None, len(cand_n), "OCR 无文本输出"
    if not cand_n:
        return None, 0, "候选文本为空"
    end, why = _align_cut(cand_n, ocr_n, full_page)
    if end is None:
        return None, len(cand_n), why
    if full_page:
        scan_sha = _site_page_sha(page, store)
        end, verified = _verified_boundary_cut(
            cand_n, end, scan_sha, _page_boundary_reviews().get(str(page))
        )
        why += verified
        if not verified:
            # OCR 有短余文时复核局部差异；无余文时再用下页开头检查两端锚点之间
            # 的短缺口。两者都只给出待核的原因、不改裁点：不启动识别，也不按余文
            # 或缺口长度补字。已核页界优先，不再提示待核。
            _, rest = _tail_context(cand_n, ocr_n, end)
            if rest:
                _, review = _review_tail_cut(cand_n, ocr_n, end)
            else:
                next_md = _ocr_cache_read(page + 1, store)
                next_n = _norm("".join(_ocr_groups(next_md))) if next_md else None
                _, review = _review_next_page_gap(cand_n, ocr_n, end, next_n)
            why += review
    return end, len(cand_n), why


_OPEN_BRACKETS = "【〔《"


def _strip_dangling_open(seg: str) -> str:
    """页界括号贴字：孤悬页尾的开书名号属下页（同折行 ⑩ 规则「【 须与书名
    首字同行」的页界版）。归一化剥掉【《后页界裁点不可见，映射回原文时会把
    下页书名的开括号遗留为本页末字（@347 实测尾巴「…共三乏。【」）。闭括号
    相反——闭的是本页所开书名，留在页尾是正确语义（跨页书名渲染为下开口）。"""
    while seg and seg[-1] in _OPEN_BRACKETS:
        seg = seg[:-1].rstrip()
    return seg


def _flatten_parts(band: list[str]) -> list[tuple[str, int]]:
    """Keep boundaries on either side of a # scope; ordinary small text can be refolded."""
    parts: list[tuple[str, int]] = []
    pos = 0
    keep_all = any("//" in line for line in band)
    previous = ""
    for i, raw in enumerate(band):
        line = raw.strip(" \t")
        separator = i > 0 and (keep_all or "#" in previous or "#" in line)
        if separator: pos += 1
        parts.append((line, pos))
        pos += len(line)
        previous = line
    return parts


def _flatten_band(band: list[str]) -> str:
    parts = _flatten_parts(band)
    result = ""
    for line, offset in parts:
        result += "\n" * (offset - len(result)) + line
    return result


def _structural_spans(bands: list[list[str]]) -> list[tuple[int, int]]:
    """Protect large scopes and comments from OCR cuts, including a mid-line #."""
    spans: list[tuple[int, int]] = []
    base = 0
    for band in bands:
        for line, offset in _flatten_parts(band):
            starts = [i for i in (line.find("#"), line.find("//")) if i >= 0]
            if starts: spans.append((base + offset + min(starts), base + offset + len(line)))
        base += len(_flatten_band(band)) + 1
    return spans


def _map_group_offsets(blocks: list, ocr_off: list[int]) -> list[int]:
    """OCR 组界（归一化偏移）经匹配块反向映射到草稿归一化坐标（纯函数）。

    组界落在块间隙（无块覆盖）时该组界被丢弃。"""
    positions = []
    for o in ocr_off:
        for b in blocks:
            if b.b <= o <= b.b + b.size:
                positions.append(b.a + (o - b.b))
                break
    return positions


def _apply_folds(full: str, cut_norm: list[int], structural: list[tuple[int, int]]) -> list[str] | None:
    """折点游标切分拼接原文（纯函数）：返回 pieces；折点全未生效返回 None。

    规则（实测踩坑逐条入档）：
    - \\u0001 带界与 PUNCT_STRIP 字符不计归一化序号（对齐空间已剔除）
    - 结构行内部不折（整点丢弃——少折一处可见可补）；起点放行——把字头行
      与前行分开不破坏头本身，若连起点都挡，字头行与前行融合后不再以 #
      起始 → 下一击失去保护 → 周期 2 振荡（@313 实测 16→18→16 行）
    - 括号贴字：【】与《》均不计归一化序号；切点前的剥离带含【或《时，
      移到最左开书名号之前（随下文起行）；闭书名号随上文收尾；
      普通句读仍留行尾
    - 折点须先去重：OCR 组界经反向映射可坍缩到同一位点（@334 实测 24 个
      映射组界含 2 组重复），等值游标在重复位点后永不前进 → 其后折点全部
      静默丢失（整页只插 2 处、应插 20+）
    """
    def _structural_at(i: int) -> bool:
        return any(s < i < e for s, e in structural)

    norm_idx = 0
    pieces: list[str] = []
    last = 0
    cuts = sorted(set(cut_norm))
    ci = 0
    for i, ch in enumerate(full):
        if ch in PUNCT_STRIP or ch == "\u0001":
            continue
        if ci < len(cuts) and norm_idx == cuts[ci]:
            if not _structural_at(i):
                cut = i
                j = cut
                while j < len(full) and full[j] in PUNCT_STRIP and full[j] not in _OPEN_BRACKETS:
                    if full[j] in "】〕》":
                        cut = j + 1
                    j += 1
                j = cut
                while j > last and full[j - 1] in PUNCT_STRIP:
                    if full[j - 1] in _OPEN_BRACKETS:
                        cut = j - 1
                    j -= 1
                pieces.append(full[last:cut])
                last = cut
            ci += 1
        norm_idx += 1
    pieces.append(full[last:])
    if len(pieces) <= 1:
        return None
    return pieces


def _rebuild_bands(pieces: list[str]) -> list[list[str]]:
    """pieces 重组为 band 列表（纯函数）：\\u0001 分隔切带、空带丢弃、带首尾
    换行剥离——切点贴带界时 piece 尾/首携带裸 \\u0001，与 \\n 连接叠加成空行
    带或带内前导空行（@339 注释带后双空行实测）。"""
    flat = "\n".join(pieces)
    return [
        [line for line in b.strip("\n").split("\n") if line]
        for b in flat.split("\u0001")
        if b.strip("\n")
    ]


def ocr_fold_page_lines(page: int, bands: list[list[str]], store: kangxi_store.KangxiStore) -> tuple[list[list[str]], str]:
    """按 OCR 行组在草稿大行内插入折行（小行换行）——编排层。

    行组界即物理行界：25 页初校真值对照（2026-11-14）组界 91.5% 为真行界，
    短行组（书名堆叠「廣韻集/韻韻會」逐行、短行接书证）同样是真实断行，
    不做短片段合并（原 <8 合并规则误删 63% 真界——书名堆叠/短行接书证都
    是真实物理短行；过分裂折点保留在稿中可见即删，误折删除无风险，漏折
    补行才是隐性成本）。
    大字作用域两侧的换行必须保留，作用域内禁止 OCR 插入换行；
    仅在小字区域重折，避免把古文标签/释文并入大字。
    纯逻辑在 _flatten_band/_structural_spans/_map_group_offsets/_apply_folds/
    _rebuild_bands（可单测），本函数只做 OCR 读取、对齐判信与组装。
    """
    md_text = _ocr_cache_read(page, store)
    if md_text is None:
        return bands, "OCR 不可用，未折行"
    groups = _ocr_groups(md_text)
    if len(groups) < 2:
        return bands, "OCR 行组不足，未折行"
    ocr_n = _norm("".join(groups))
    if not ocr_n:
        return bands, "OCR 无文本，未折行"

    full = "\u0001".join(_flatten_band(b) for b in bands)
    structural = _structural_spans(bands)
    # 对齐空间剔除 \u0001 带界符：它永远匹配不上 OCR 文本，只会把匹配块
    # 打碎；且其数量随分带布局变化（regroup 后带界移动）→ 同一字符内容
    # 的折点映射随布局漂移 → 按钮不幂等（@313 实测周期 2 摆动 16→18→16）。
    full_n = "".join(ch for ch in full if ch not in PUNCT_STRIP and ch != "\u0001")
    sm = difflib.SequenceMatcher(None, full_n, ocr_n, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size > 0]
    cover = sum(b.size for b in blocks)
    # 判信两侧过半。重尾溢出页（全量词条未裁/裁剪回退）full_n 远大于页面，
    # 草稿侧按「页内可比长度」衡量（取两者较小者），页面侧仍须过半——
    # 否则 @334 类页面（候选 961 字仅 ~270 字在页）永远折不了行
    if cover < len(ocr_n) * 0.5 or cover < min(len(full_n), len(ocr_n)) * 0.5:
        return bands, f"OCR 与草稿对齐不可信（{cover} 字匹配），未折行"

    ocr_off, acc = [], 0
    for g in groups[:-1]:
        acc += len(_norm(g))
        ocr_off.append(acc)
    full_positions = _map_group_offsets(blocks, ocr_off)
    if not full_positions:
        return bands, "OCR 组界无法映射，未折行"

    pieces = _apply_folds(full, full_positions, structural)
    if pieces is None:
        return bands, "折点未落在草稿内，未折行"
    result = _rebuild_bands(pieces)
    inserted = len(pieces) - 1
    return result, f"OCR 折行：插入 {inserted} 处换行"


def _is_section_header(line: str) -> bool:
    return section_heading(line) is not None


def _regroup_body(body: list[str], line_major: dict[int, int]) -> list[list[str]]:
    """按行→大列归属重组带（纯函数）。body = 展平的非空行序列；
    line_major = 正文行序号 → 大列号（// 注释与部题行不在其中）。

    规则：// 注释行不参与分配但必须保留（附着到其前一个正文行所在的大列
    带）——早期版本直接丢弃会破坏字符流（草稿 #□ 占位常带 //未编码字
    说明）；部题行永远独立成带且不参与分配——它们不是列内容，并进大列
    带后会被下一击 flatten 融合（部题间无 OCR 折点支持，@312 实测
    「## 子集上### 一部」周期 2 振荡）。"""
    groups: list[list[str]] = []
    buf: list[str] = []
    buf_major = -1
    seen = 0
    for l in body:
        ls = l.strip()
        if _is_section_header(l):
            if buf:
                groups.append(buf)
                buf = []
            groups.append([l])
            continue
        if ls.startswith("//"):
            if buf or seen < len(line_major):
                buf.append(l)
            continue
        m = line_major[seen]
        seen += 1
        if buf and m != buf_major:
            groups.append(buf)
            buf = []
        buf_major = m
        buf.append(l)
    if buf:
        groups.append(buf)
    return groups


def ocr_regroup_bands(page: int, bands: list[list[str]]) -> tuple[list[list[str]], str]:
    """按大列重排已折行的带：.gj 空行 = 大列界（空行分隔的带 = 大列）。

    依据 evidence/2026-11-14-colseg-regroup-feasibility.json：初校带法是
    机械的大列物理分组（23 页带数=覆盖大列数、金标带界 ⊆ 大列界、
    141/142 带界无字头标记），oracle F1 0.913 / 端到端 0.797、11/23 页
    零修正。实现：折叠行按归一字数 DP 单调分配到 16 小列槽
    （kangxi_column_seg.assign_lines），槽 2k/2k+1 并为大列 k——
    只重新划分行→带归属，字符流逐字不变；分割失败/退化时原样返回。
    幂等性（2026-11-14 修复，全库 28 页实测）：fold∘regroup 二击内必达
    不动点（14 页严格幂等 + 14 页二击收敛），字符流恒不变。三处根因
    修复见 ocr_fold_page_lines 的结构保护注释与本文 // 附着/部题行独立
    成带逻辑（_regroup_body）；旧的「重折个别折点偏移」限制已随
    \u0001 对齐剔除消除。
    """
    kangxi_column_seg = _column_seg()

    body = [l for b in bands for l in b if l.strip()]
    lines = [l for l in body
             if not l.strip().startswith("//") and not _is_section_header(l)]
    if len(lines) < 2:
        return bands, "行数不足，未按大列重组"
    res = page_columns(page)  # 图定位/失败口径与查询 API 统一（error 键不抛异常）
    if "error" in res:
        return bands, f"大列分割不可用（{res['error']}），未重组"
    ests = [m["chars_est"] for maj in res["majors"] for m in maj["minors"]]
    lens = [len("".join(ch for ch in l if ch not in PUNCT_STRIP)) for l in lines]
    ranges = kangxi_column_seg.assign_lines(lens, ests)
    # 每个正文行（lines 序）→ 大列号
    line_major: dict[int, int] = {}
    for j in range(len(res["majors"])):
        for rng in (ranges[2 * j], ranges[2 * j + 1]):
            if rng and rng[1] > rng[0]:
                for k in range(rng[0], rng[1]):
                    line_major[k] = j
    if len(line_major) != len(lines):
        return bands, "大列分配退化，未重组"
    groups = _regroup_body(body, line_major)
    if len(groups) < 2:
        return bands, "大列分配退化，未重组"
    sizes = ",".join(str(len(g)) for g in groups)
    return groups, f"大列重组：{len(groups)} 带（各行数 {sizes}）"


def _guwen_list(detail: dict | None) -> list[str]:
    """词条的站点古文变体列表（guwen 字段按「、」分隔）；吃 entry_detail 的结构化记录。"""
    if not detail:
        return []
    return [g for g in (detail.get("guwen") or "").split("、") if g]


def _classify_unencoded(chars: list[dict]) -> tuple[dict[int, dict], list[dict]]:
    """把 page_chars 的未编码字形归属到主字头（ord 顺序单遍扫描）。

    全库实测语义（5,143 字形，2026-11-14）：2 段名 svg（k_code 空、无 char）
    7/7 与主字头同 page_seq = 字头旁的伴随字形；K 码字形 226/226 无词条号、
    128/136 簇与前主字头站点 guwen 数量精确一致 = 古文变体（人工先例
    @331/@334：K 码归并为「#头 / 古文 / #AB」字头行，伴随字形删除）。
    返回 (归属表 主字头ord→{companions,kcodes}, 无前邻主字头的孤儿列表)。
    """
    extra: dict[int, dict] = {}
    orphans: list[dict] = []
    last_main_ord = None
    for item in chars:
        if item["char"]:
            last_main_ord = item["ord"]
            continue
        if last_main_ord is None:
            orphans.append(item)  # 页首孤例（全库 3 例：@1002/@4043/@6179）
            continue
        bucket = extra.setdefault(last_main_ord, {"companions": [], "kcodes": []})
        (bucket["kcodes"] if item.get("k_code") else bucket["companions"]).append(item)
    return extra, orphans


def _locate_band_cut(bands: list[list[str]], end: int) -> tuple[int, int, int] | None:
    """归一化裁点 end → (band_idx, line_idx, char_idx)（纯函数）。

    注释行（//）不计归一化序号（svg 路径等非页面文本）；裁点落在注释行
    之间的缝隙时返回 None（调用方保守不裁）。"""
    kept = 0
    for bi, band in enumerate(bands):
        for li, line in enumerate(band):
            if line.strip().startswith("//"):
                continue
            for ci, ch in enumerate(line):
                if ch in PUNCT_STRIP:
                    continue
                if kept == end:
                    return bi, li, ci
                kept += 1
    return None


def _cut_bands_at(bands: list[list[str]], cut: tuple[int, int, int]) -> list[list[str]]:
    """按 (bi, li, ci) 裁剪 band 序列（纯函数）。

    裁点落在字头行上时整行保留、其后裁去——末界恰在新字头处的罕见情形，
    宁少裁不误删字头（错留的字头行校对中一眼可见，下页 page_chars 亦会
    收录）。裁点所在 band 的前行属本页（@338 实测踩坑：裁在大行第二行
    行首时，首行曾被误丢）；行首/行尾悬挂的开书名号随段剥除（下页续入
    时由库文补全）。"""
    bi, li, ci = cut
    if bands[bi][li].lstrip().startswith("#"):
        return [list(b) for b in bands[: bi + 1]]  # 字头行整行保留
    head_bands = [list(b) for b in bands[:bi]]
    band_cut = list(bands[bi][:li])
    line_cut = _strip_dangling_open(bands[bi][li][:ci].rstrip())
    if line_cut:
        band_cut.append(line_cut)
    if band_cut:
        band_cut[-1] = _strip_dangling_open(band_cut[-1])  # 裁点落行首时前行整行保留，同样剥
        if band_cut[-1]:
            head_bands.append(band_cut)
    return head_bands


def _trim_bands_to_page(
    page: int, bands: list[list[str]], store: kangxi_store.KangxiStore
) -> tuple[list[list[str]], str]:
    """把完整续文与新词条组装后的草稿裁剪到本页物理末界——编排层。

    注释行不参与对齐（svg 路径等非页面文本会污染归一化候选）。定位/裁剪
    规则在 _locate_band_cut / _cut_bands_at（可单测）。"""
    flat = "\n".join(
        line for band in bands for line in band if not line.strip().startswith("//")
    )
    end, total, why = ocr_page_cut(page, flat, store, full_page=True)
    if end is None:
        return bands, (
            f"OCR 尾裁未执行：{why}——本页草稿含全量词条，"
            "添加下页前请先手工裁剪到物理页界"
        )
    review = why.partition(_TAIL_REVIEW_MARK)[2]
    if end >= total:
        if review:
            return [*bands, [f"// {_TAIL_REVIEW_MARK}{review}"]], f"OCR 尾裁：保留全部 {total} 字{why}"
        return bands, f"OCR 尾裁：本页内容未溢出页界{why}"
    cut = _locate_band_cut(bands, end)
    if cut is None:  # 裁点在注释行之间的缝隙：保守不裁
        return bands, "OCR 尾裁：裁点未落定，保守保留全量"
    trimmed = _cut_bands_at(bands, cut)
    if review:
        trimmed.append([f"// {_TAIL_REVIEW_MARK}{review}"])
        return trimmed, (
            f"OCR 尾裁暂保留 {end}/{total} 字{why}；裁后 {total - end} 字的归页尚未确认"
        )
    return trimmed, (
        f"OCR 尾裁：保留 {end}/{total} 字（页面物理末界{why}），"
        f"溢出 {total - end} 字留给下页自动续入"
    )


def _draft_bands(
    chars: list[dict],
    details: dict[int | str, dict | None],
    continuation: list[str] | None = None,
    skip_head: str | None = None,
    scan_text: str | None = None,
    gaps: AbstractSet[int] = frozenset(),
) -> tuple[list[list[str]], dict]:
    """chars + 预取注入的字头详情 → band 序列（纯函数，可单测）。

    gaps 是站点查無資料的码位（_site_gaps）：这样的字头没有库文，字头行下加一行
    // 注释提示对照原图补录，counts["site_gaps"] 计数。

    scan_text 是本页原图 OCR（glyph_notes.scan_text 归一化过的全文）：给了才处理站点字形按语——
    词条最后一段段末的按语（原图 OCR 里读不到的）拆成同一大行里的 //： 注释行（glyph_notes.py），
    counts["glyph_notes"] 计数。续文的最后一段同样是那个词条的最后一段。没有原图 OCR 时不动。

    details 键为缩略图路径（兼容 codepoint；值 = entry_detail 结果）——数据
    获取由调用方完成，组装逻辑零 I/O。continuation 为前页未完字头的续文行
    （置于新字头之前，符合阅读顺序）；skip_head 防重复收录延续字头。
    未编码字形按 _classify_unencoded 的归属生成：K 码簇与前主字头 guwen
    数量精确一致时并入字头行（#头 / 古文 / #AB），否则 #□ 占位紧跟主字头行；
    2 段名伴随字形只留注释（人工先例是删除）。"""
    bands: list[list[str]] = []  # 每项 = 一个大行（未折行时单元素）
    counts = {"chars": 0, "unencoded": 0, "with_text": 0}

    def last_paragraph(lines: list[str]) -> list[str]:
        """词条最后一段的末行：段末的站点按语拆成 //： 注释行"""
        split = glyph_notes.note_lines(lines[-1], scan_text)
        if len(split) > 1 or split[0] != lines[-1]:
            counts["glyph_notes"] = counts.get("glyph_notes", 0) + 1
        return [*lines[:-1], *split]

    if continuation:
        for i, para in enumerate(continuation):
            # 余段最前的古文行（前页光杆字头的「古文：／#变体」）带内换行，同属一带
            lines = para.split("\n")
            bands.append(last_paragraph(lines) if i == len(continuation) - 1 else lines)
        counts["with_text"] += 1  # 续文计入有释文字头
    extra, orphans = _classify_unencoded(chars)
    for item in chars:
        if skip_head and item["char"] == skip_head:
            counts["skipped_dup"] = counts.get("skipped_dup", 0) + 1
            continue
        if not item["char"]:
            continue  # 未编码字形经 _classify_unencoded 归属，不独立生成
        head_band = [f"#{item['char']}"]
        bands.append(head_band)
        counts["chars"] += 1
        if item["codepoint"] in gaps:
            bands.append([f"// 站点查無資料：字头「{item['char']}」的正文须对照原图补录"])
            counts["site_gaps"] = counts.get("site_gaps", 0) + 1
        detail = details.get(item.get("svg")) or details.get(item["codepoint"])
        ex = extra.get(item["ord"]) or {}
        for c in ex.get("companions") or []:
            bands.append([f"// 站点伴随字形（{c['svg']}）：非词条，确认后删除本行"])
            counts["companions"] = counts.get("companions", 0) + 1
        kcodes = ex.get("kcodes") or []
        if kcodes:
            gw = _guwen_list(detail)
            if len(gw) == len(kcodes):
                # 数量精确匹配才归并（128/136 簇）；字头行同人工校对风格
                head_band.extend(["古文：", "#" + "".join(gw)])
                svgs = "、".join(k["svg"] for k in kcodes)
                bands.append([f"// 古文变体归并自站点 guwen 元数据（{svgs}），请对照原图核对"])
                counts["guwen_merged"] = counts.get("guwen_merged", 0) + 1
            else:
                for kcitem in kcodes:
                    bands.append(["#□"])
                    bands.append([
                        f"// 未编码字（{kcitem['k_code']}，{kcitem['svg']}）："
                        "疑似前字头变体（guwen 缺失/数量不符），请对照原图补录"
                    ])
                    counts["unencoded"] += 1
        if detail:
            paragraphs = [p for p in detail.get("text_paragraphs") or [] if p.strip()]
            if paragraphs:
                counts["with_text"] += 1
                bands.extend([p] for p in paragraphs[:-1])
                bands.append(last_paragraph([paragraphs[-1]]))
    for item in orphans:
        k = f"{item.get('k_code') or '？'}，{item['svg']}"
        bands.append(["#□"])
        bands.append([f"// 未编码字（{k}）：本页无前邻主字头，请对照原图补录"])
        counts["unencoded"] += 1
    return bands, counts


_HEAD_LINE = re.compile(r"^#([^*#(\s])$")
_STRAY_MAX = 6  # 部首页页首允许当作残字处理的续文字数（归一化）


def _radical_juan(radical: str, store: kangxi_store.KangxiStore) -> str | None:
    """部首字头所在的卷（「卯集上」）；站点 juan 字段缺失（玄部）时为 None"""
    detail = entry_detail(radical, store)
    juan = (detail or {}).get("juan") or ""
    return juan.strip("〈〉 ") or None


def _radical_of(head: str, store: kangxi_store.KangxiStore) -> str | None:
    """字头是某部的部首字头时返回那个部首（214 部首表里的写法），否则 None。
    部首表之外、余画为 0 的是本书部首的另一种字形（@1408 的「𡯁」，部首表作「尢」）"""
    radicals = RULES["radicals"]
    if head in radicals:
        return head
    detail = entry_detail(head, store) or {}
    radical = detail.get("radical")
    ok = isinstance(radical, str) and len(radical) == 1 and radical in radicals  # 部首表是一串字
    return radical if ok and str(detail.get("extra_strokes")) == "0" else None


def _open_radical_page(bands: list[list[str]], radical_of, juan_of) -> tuple[list[list[str]], list[str]]:
    """部的第一页：在页首字头前加标题带（纯函数；radical_of 字头→部首或 None，juan_of 部首→卷名或 None）。
    返回 (新的带序列, 加上的标题行)，不是部的第一页时原样返回、标题行为空。

    部题行 #**X部$ 与校对页工具栏「插入标题行」同一判定（insert-heading.ts），X 用页首字头本身的写法：
    初校 36/36 个页首是部首字头的页都手工插了它，一字不差。卷的第一个部（卷名与前一个部不同）再加
    书名、卷名两行 #康熙字典$、#*卯集上$（初校 6 例）；站点缺卷名的部（玄部）跳过不比。
    原书新部另起一页，部首字头前面若有几个字的续文（@1330「𤲶。」、@1636「𤳊。」，初校时都被删掉），
    它们不在本页：改成注释留底（应属上一页末，或是站点多出的字）。续文超过几个字的，本页就不是部的
    第一页，不加标题。"""
    def content(line: str) -> bool:
        return bool(line.strip()) and not line.strip().startswith("//")

    # 第一个字头行（残字可能与它同在一带：@1330 的「𤲶。⏎#宀」）
    at = next(((bi, li) for bi, band in enumerate(bands) for li, line in enumerate(band)
               if _HEAD_LINE.match(line.strip())), None)
    if at is None:
        return bands, []
    bi, li = at
    # 先看页首续文的长短：多数页首是上一页的长续文，不必再查字头
    before = [*(line for band in bands[:bi] for line in band), *bands[bi][:li]]
    lead = [line for line in before if content(line)]
    if len(_norm("".join(lead))) > _STRAY_MAX:
        return bands, []
    head = _HEAD_LINE.match(bands[bi][li].strip()).group(1)
    radical = radical_of(head)
    if not radical:
        return bands, []
    radicals = RULES["radicals"]
    titles: list[str] = []
    juan = juan_of(radical)
    if juan:
        prior = next((j for j in (juan_of(r) for r in reversed(radicals[:radicals.index(radical)])) if j), None)
        if prior != juan:
            titles += ["#康熙字典$", f"#*{juan}$"]
    titles.append(f"#**{head}部$")
    kept = [line for line in before if line.strip() and not content(line)]  # 原有的注释行照留
    if lead:
        kept.append(f"// 部首页页首的续文「{''.join(lead)}」：原书新部另起一页，它应属上一页末或是站点多出的字，请核对后删除本行")
    return [*([kept] if kept else []), *([t] for t in titles), bands[bi][li:], *bands[bi + 1:]], titles


def build_draft_gj(
    page: int,
    store: kangxi_store.KangxiStore,
    continuation: list[str] | None = None,
    skip_head: str | None = None,
    fold: bool = True,
) -> tuple[str, dict]:
    """由库内 page_chars + entries 生成 .gj 草稿与统计——编排层。

    continuation 必须是未裁剪的完整续文，与本页新字头一起交给 _draft_bands
    组装；只执行一次整页 OCR 尾裁（_trim_bands_to_page）。单独拿续文匹配
    整页 OCR 会把页中漏识误作页界（@406「辨」），并误中后续词条的同文。
    整页尾裁把溢出到下页的尾段裁掉——库内全量在，添加下页时自动续入；OCR 不可用
    时回退全量并在 notes 警告。fold=True 且 OCR 服务可用时，按 OCR 行组
    在大行内插入折行（只插入换行不改字符）并按大列重组带；不可用/不可信
    时草稿为未折行的平铺段——校对者回退到手工折行。
    空白页（无字头索引且无前页续文，@329/@337）：草稿仅保留 @页码 行、
    正文留空，尾裁/折行/重组跳过（零内容无作用对象，提示语反会误导）。
    """
    chars = page_heads(page, store)
    if not chars and not continuation:
        counts = {
            "blank": True, "chars": 0, "unencoded": 0, "with_text": 0,
            "ocr_notes": ["空白页：无字头索引且无前页续文，正文留空；"
                          "若原图实际有内容，请对照原图手工补录"],
        }
        return f"@{page}\n", counts

    with run_timing.stage("draft.details", page=page, heads=len(chars)):
        details = _page_entry_details(chars, page, store)
        gaps = _site_gaps(chars, store)
    md_text = _ocr_cache_read(page, store)
    scan_text = glyph_notes.scan_text("".join(_ocr_groups(md_text))) if md_text else None
    bands, counts = _draft_bands(chars, details, continuation, skip_head, scan_text, set(gaps))
    notes = [d["selection_note"] for d in details.values() if d and d.get("selection_note")]
    if counts.get("site_gaps"):
        no_data = "".join(c["char"] for c in chars if c.get("codepoint") in gaps)
        notes.append(f"站点查無資料 {counts['site_gaps']} 个（{no_data}）："
                     "草稿只有字头行，正文请对照原图补录")
    if counts.get("glyph_notes"):
        notes.append(f"站点字形按语：{counts['glyph_notes']} 处已拆成 //： 注释（原图 OCR 无此文）；"
                     "若渲染图在那里出现红格，说明是原文，删掉 //： 即可")

    with run_timing.stage("draft.trim", page=page):
        bands, note = _trim_bands_to_page(page, bands, store)
    notes.append(note)

    if fold:
        with run_timing.stage("draft.fold", page=page):
            bands, note = ocr_fold_page_lines(page, bands, store)
        notes.append(note)
        with run_timing.stage("draft.regroup", page=page):
            bands, note = ocr_regroup_bands(page, bands)
        notes.append(note)

    bands, titles = _open_radical_page(
        bands, lambda head: _radical_of(head, store), lambda radical: _radical_juan(radical, store))
    if titles:
        counts["titles"] = len(titles)
        notes.append("页首是部首：已加" + "、".join(titles))

    # 不写首行草稿注释：页状态以 manifest status 为准，且人工校对页同样
    # 直接以 @页码 开头（若日后加回头注，注释与 @页码 间必须空行，否则
    # 并入同一大行致页声明不解析）
    parts = [f"@{page}"]
    for band in bands:
        parts.append("")
        parts.extend(band)
    counts["ocr_notes"] = notes
    return "\n".join(parts) + "\n", counts


def cmd_ocr_fold(page: int, fold: bool = True) -> dict:
    """对已入库页的 .gj 执行 OCR 折行（CLI 兜底：添加时 OCR 服务不可用、
    草稿未折行，服务恢复后补折；前端工具栏按钮已删，添加流程在
    build_draft_gj 内自动折行）。

    读取该页 .gj 的现有大行结构，按 OCR 行组插入换行——只插入换行、不改字符；
    页面已有折行会被先去掉再按 OCR 重折（幂等）。只写回 .gj，按需派生。
    """
    gj_path = ANNOTATIONS / f"{page:04d}.gj"
    raw = page_gj(page)
    if raw is None:
        raise RuntimeError(f"页 {page} 不在数据集中")
    store = kangxi_store.KangxiStore()

    head, bands = parse_gj_bands(raw)  # 头部（注释 + @页码 行）与正文大列带

    page_ocr(page, store=store)
    folded, note = ocr_fold_page_lines(page, bands, store)
    if folded is not bands and fold:
        folded, rnote = ocr_regroup_bands(page, folded)
        note = f"{note}；{rnote}"
    if fold and folded is bands:
        return {"ok": True, "page": page, "note": note, "changed": False}

    # 过滤空 band / 空行成员，避免连续空行（空行是 .gj 的大行分隔，连续会成空大行）
    parts = list(head)
    for band in folded:
        lines = [l.rstrip() for l in band if l.strip()]
        if not lines:
            continue
        parts.append("")
        parts.extend(lines)
    gj_path.write_text("\n".join(parts).rstrip() + "\n", encoding="utf-8")

    return {"ok": True, "page": page, "note": note, "changed": True}


def cmd_ocr_view(page: int) -> dict:
    """只读 OCR 缓存。打开弹窗不提交识别任务。"""
    store = kangxi_store.KangxiStore(readonly=True)
    snapshot = ocr_cache_snapshot(page, _page_sha(page, store))
    hint = None
    if snapshot["state"] != "valid":
        hint = (f"{snapshot['reason']}；请在命令行执行预取："
                f"python3 tools/dataset/kangxi_page_tool.py prefetch-run --page {page}")
    return {"ok": True, "page": page, "markdown": snapshot["markdown"], "hint": hint}


def cmd_ocr_pages() -> dict:
    """各页 OCR/预取浅状态清单（预取调试视图数据源）。

    页集合 = 数据集页 ∪ 库内已爬页 ∪ OCR 缓存页。每页不含 markdown 本身
    （体积控制，详情走 ocr-view / prefetch-status）。当前图 sha 库内优先，
    未爬但有缓存的页回退 manifest（同 _scan_for 口径）。
    """
    store = kangxi_store.KangxiStore(readonly=True)
    rows = {r["page"]: r for r in store.page_rows()}
    manifest = load_manifest()
    ds_status = {p["page"]: p.get("status", "first") for p in manifest.get("pages", [])}
    ds_sha = {p["page"]: p.get("sha256") or "" for p in manifest.get("pages", [])}
    cached_pages: set[int] = set()
    if (paths.OCR_CACHE_DIR / "original").is_dir():
        for f in (paths.OCR_CACHE_DIR / "original").glob("*.json"):
            if f.stem.isdigit():
                cached_pages.add(int(f.stem))
    pages = []
    for page in sorted(set(rows) | set(ds_status) | cached_pages):
        r = rows.get(page) or {}
        cur_sha = r.get("scan_sha256") or ds_sha.get(page) or ""
        ocr = _ocr_cache_meta(page, cur_sha)
        pages.append({
            "page": page,
            "dataset_status": ds_status.get(page),
            "has_reading": bool(r.get("has_reading")),
            "has_scan": bool(r.get("scan_sha256") and r.get("scan_file")),
            "chars_n": r.get("chars_n", 0),
            "entries_missing_n": r.get("entries_missing_n", 0),
            "ocr_state": ocr["state"],
            "ocr_fetched_at": ocr["fetched_at"],
            "ocr_chars": ocr["chars"],
        })
    return {"ok": True, "pages": pages, "total": len(pages)}


def cmd_prefetch_status(page: int) -> dict:
    """单页预取四步深查（只读现状，不执行任何抓取）——薄壳，逻辑在 page_prefetch_state。"""
    return {"ok": True, **page_prefetch_state(page, include_markdown=True)}


def cmd_prefetch_run(page: int, until: int | None = None, *, background: bool = False,
                     record: bool = False) -> dict:
    """执行 page…until 各页的预取链路（同 add 后台预取，逐页同步完成）。

    手动调用（调试）：不依赖真实 add 即可验证预取行为。未爬页会联网爬取（fetch 自带限速）。
    手动调用不带 --background：按 page…until 顺序各做一遍（调试用）。

    background（加页起的后台预取）：先占一个名额（同一时刻最多 PREFETCH_WORKERS 个进程，占不到
    就退出，除非 --background 之外还带着等名额的意图），然后反复看 prefetch-target.json 里加页
    要的范围：已进清单、识别已有定论的页不做，剩下的从最近的做起；一页先认领再做，两个预取
    进程不会撞在同一页上。加页后来把范围往后延了就接着做。范围里没有要做的页时先不退出，
    再守 PREFETCH_LINGER 秒：识别代码一变（缓存签名变了），范围里的页自然又要重做一遍——
    签名变更后的重热不用等到下一次加页。同一套签名下做过（或没做成）的页不再重做。
    record：每页各记一行耗时（logs/add-timing.jsonl，kind=prefetch）。
    """
    until = page if until is None else until
    if not 1 <= page <= until <= 7738:
        raise RuntimeError(f"页码 {page}–{until} 超出站点范围 1-7738")
    if not background:
        return _prefetch_walk(page, until, record)
    if PREFETCH_NICE:
        try:
            os.nice(PREFETCH_NICE)
        except OSError:
            pass
    from original_ocr import exclusive, prefetch_claim_path, prefetch_slot_path, prefetch_target_path, signature

    queued_at = time.monotonic()
    slot, held = None, None
    deadline = queued_at + PREFETCH_SLOT_WAIT
    while slot is None:
        for index in range(PREFETCH_WORKERS):
            claim = exclusive(prefetch_slot_path(index), wait=False)
            if claim.__enter__():
                slot, held = index, claim
                break
            claim.__exit__(None, None, None)
        if slot is None:
            if time.monotonic() > deadline:
                return {"ok": True, "page": page, "until": until, "completed": True, "steps": [],
                        "pages": [], "skipped": "预取进程已满"}
            time.sleep(0.2)
    os.environ.setdefault("GUJI_OCR_THREADS", str(max(1, 4 // PREFETCH_WORKERS)))  # 名额多了各用一半推理线程
    try:
        return _prefetch_serve(page, until, record, slot, round(time.monotonic() - queued_at, 3))
    finally:
        held.__exit__(None, None, None)


def _prefetch_walk(page: int, until: int, record: bool) -> dict:
    """按 page…until 顺序各做一遍预取链路（手动调用）。"""
    pages = []
    for p in range(page, until + 1):
        if record:
            run_timing.start_run("prefetch", p)
            run_timing.note(range=[page, until], queued=0.0)
        try:
            steps = _prefetch_pipeline(p)
        except Exception as e:
            if record:
                run_timing.finish_run(ok=False, error=f"{type(e).__name__}: {e}")
            raise
        if record:
            run_timing.finish_run()
        pages.append({"page": p, "completed": all(s["ok"] for s in steps), "steps": steps})
    first = next((item for item in pages if "steps" in item), {"completed": True, "steps": []})
    return {"ok": True, "page": page, "until": until, "completed": first["completed"],
            "steps": first["steps"], "pages": pages}


def _prefetch_serve(page: int, until: int, record: bool, slot: int, queued: float) -> dict:
    """后台预取进程的主循环（已占名额 slot）。见 cmd_prefetch_run。"""
    from original_ocr import exclusive, prefetch_claim_path, prefetch_target_path, signature

    born = time.time()
    idle_since = None
    attempted: set[tuple[str, int]] = set()  # 这套签名下已经做过（或没做成）的页
    seen = None
    algorithm = None
    pages = []
    while True:
        # 只有签名、目标范围或清单变了才重新盘一遍要做的页；守着不动时几乎不花 CPU
        key = (signature(), _file_stamp(prefetch_target_path()), _file_stamp(MANIFEST))
        if key != seen:
            seen = key
            if key[0] != algorithm:
                algorithm, attempted = key[0], set()
            target = _prefetch_target()
            # 只接这个进程启动之后写下的、顺着往后的目标；更早留下的旧目标不带偏它自己的范围
            served = (target is not None and target["first"] >= page
                      and target["at"] >= born - PREFETCH_CLOCK_SLACK)
            first, last = (page, max(until, target["last"])) if served else (page, until)
        pending = [p for p in range(first, last + 1)
                   if (algorithm, p) not in attempted and not _in_manifest(p) and not _prefetch_ready(p)]
        if not pending:
            if idle_since is None:
                idle_since = time.monotonic()
            if time.monotonic() - idle_since >= PREFETCH_LINGER:
                break
            time.sleep(PREFETCH_POLL)
            continue
        claim, current = None, None
        for p in pending:
            hold = exclusive(prefetch_claim_path(p), wait=False)
            if hold.__enter__():
                claim, current = hold, p
                break
            hold.__exit__(None, None, None)
        if claim is None:  # 都被别的预取进程认领了：当作暂时无事可做
            if idle_since is None:
                idle_since = time.monotonic()
            if time.monotonic() - idle_since >= PREFETCH_LINGER:
                break
            time.sleep(PREFETCH_POLL)
            continue
        idle_since = None
        try:
            if record:
                run_timing.start_run("prefetch", current)
                run_timing.note(range=[first, last], queued=queued if not pages else 0.0, worker=slot)
            try:
                steps = _prefetch_pipeline(current)
            except Exception as e:
                if record:
                    run_timing.finish_run(ok=False, error=f"{type(e).__name__}: {e}")
                raise
            if record:
                run_timing.finish_run()
        finally:
            claim.__exit__(None, None, None)
        pages.append({"page": current, "completed": all(s["ok"] for s in steps), "steps": steps})
        # 不论成败都记下：成功的页自然就绪；失败或被加页进程接手的页，同一套签名下不再重做
        # （否则守着的那几分钟里会对它空转），签名一变上面清零、它会重做一遍
        attempted.add((algorithm, current))
    done = next((item for item in pages if "steps" in item), {"completed": True, "steps": []})
    return {"ok": True, "page": page, "until": last, "completed": done["completed"],
            "steps": done["steps"], "pages": pages, "worker": slot}


def _in_manifest(page: int) -> bool:
    """这一页已经加进数据集（加页赶在了预取前头）；清单正被改写读不出来时按没有算。"""
    try:
        return any(p.get("page") == page for p in load_manifest().get("pages", []))
    except (OSError, ValueError):
        return False


def _prefetch_target() -> dict | None:
    """加页最近一次请求预取的范围 {first, last, at}，at 是写下它的时刻（epoch 秒）。没有、读坏了 → None。"""
    try:
        from original_ocr import prefetch_target_path

        target = json.loads(prefetch_target_path().read_text(encoding="utf-8"))
        return {"first": int(target["first"]), "last": int(target["last"]), "at": float(target["at"])}
    except (ImportError, OSError, ValueError, TypeError, KeyError):
        return None


def _prefetch_workers_running() -> int:
    """此刻有几个后台预取进程占着名额（每个进程活着期间持一把名额锁）。"""
    from original_ocr import exclusive, prefetch_slot_path

    running = 0
    for index in range(PREFETCH_WORKERS):
        try:
            with exclusive(prefetch_slot_path(index), wait=False) as free:
                running += 0 if free else 1
        except OSError:
            pass
    return running


def _prefetch_ready(page: int) -> bool:
    """整页识别对这一页已有定论——有效正文，或记下的「无版框」——预取链路对它无事可做：
    列坐标在识别缓存里，字格检测是识别时顺手存下的；页数据、字头详情、svg 加页自己会补。"""
    try:
        from original_ocr import read_cached, read_failure

        return read_cached(page, MANIFEST) is not None or read_failure(page, MANIFEST) is not None
    except (ImportError, OSError, ValueError, TypeError):
        return False


def _file_stamp(path: Path) -> tuple:
    try:
        stat = path.stat()
    except OSError:
        return (0, 0)
    return (stat.st_mtime_ns, stat.st_size)


def _prefetch_python() -> str:
    """起后台预取进程用的解释器：scan-grid 环境（能在进程内识别、模型常驻）；没有就退回当前解释器。"""
    python = os.environ.get("GUJI_SCAN_PYTHON") or str(REPO / "var/venvs/scan-grid/bin/python")
    return python if Path(python).is_file() else sys.executable


def cmd_prefetch_log(tail_n: int = 50) -> dict:
    """prefetch.log 尾部行（时间线展示）。"""
    f = paths.LOGS_DIR / "prefetch.log"
    lines = f.read_text(encoding="utf-8", errors="replace").splitlines() if f.exists() else []
    return {"ok": True, "total": len(lines), "lines": lines[-tail_n:]}


def cmd_add_timing(last_n: int = 50) -> dict:
    """最近 last_n 条耗时记录（add／prefetch／http／browser）的逐步汇总；
    表格文本在 table（也直接打印），机器可读的分步统计在 summary。"""
    summary = run_timing.summarize(run_timing.read_records()[-last_n:])
    return {"ok": True, "file": str(run_timing.TIMING_FILE), "summary": summary,
            "table": run_timing.format_summary(summary)}


def cmd_replay_pages() -> dict:
    """流程演示样例集：manifest 中所有初校（first）页 + 金标带/行数。"""
    pages = []
    for p in load_manifest().get("pages", []):
        if p.get("status") != "first":
            continue
        raw = page_gj(p["page"])
        _, bands = parse_gj_bands(raw) if raw else ([], [])
        pages.append({
            "page": p["page"],
            "bands_n": len(bands),
            "lines_n": sum(len(b) for b in bands),
        })
    return {"ok": True, "pages": pages, "total": len(pages)}


def _compare_bands(auto: list[list[str]], gold: list[list[str]]) -> dict:
    """自动带 vs 金标带（找错核心）：字符流一致性 + 行界/带界 F1 + 差集 + 首分歧。

    指标口径复用 eval_pipeline_replay（norm_offsets/f1/stream），函数体内
    延迟 import 避免循环依赖（该模块 import 本模块）。差集为精确集合差
    （f1 的 ±tol 匹配只作分数），偏移均为归一化字符坐标。"""
    if str(EVAL) not in sys.path:
        sys.path.insert(0, str(EVAL))
    from eval_pipeline_replay import f1, norm_offsets, stream

    a_stream, g_stream = stream(auto), stream(gold)
    _, al, ab = norm_offsets(auto)
    _, gl, gb = norm_offsets(gold)
    # 首分歧（逐位比对，直观入口）
    first_diff = None
    for i, (x, y) in enumerate(zip(a_stream, g_stream)):
        if x != y:
            first_diff = {"offset": i,
                          "auto_ctx": a_stream[max(0, i - 20):i + 20],
                          "gold_ctx": g_stream[max(0, i - 20):i + 20]}
            break
    if first_diff is None and len(a_stream) != len(g_stream):
        i = min(len(a_stream), len(g_stream))
        first_diff = {"offset": i, "auto_ctx": a_stream[i:i + 20], "gold_ctx": g_stream[i:i + 20]}
    # 分歧块（SequenceMatcher 对齐后的非 equal 区间）：replace/delete/insert
    # 三型 + 两侧上下文——字符流有差时漏/多折清单的偏移空间会错位，块列表
    # 是更可靠的找错入口（金标含人工校订/标题/注释，与库内重建天然有差）
    sm = difflib.SequenceMatcher(None, a_stream, g_stream, autojunk=False)
    diff_blocks = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        diff_blocks.append({
            "tag": tag,
            "auto": a_stream[i1:i2][:60],
            "gold": g_stream[j1:j2][:60],
            "ctx": g_stream[max(0, j1 - 10):j1] + "▸" + g_stream[j1:j2][:30] + "◂" + g_stream[j2:j2 + 10],
        })
        if len(diff_blocks) >= 20:
            break
    return {
        "ok_stream": a_stream == g_stream,
        "lf1": round(f1(al, gl), 3),
        "bf1": round(f1(ab, gb), 3),
        "auto": {"bands": len(auto), "lines": sum(len(b) for b in auto),
                 "chars": len(a_stream)},
        "gold": {"bands": len(gold), "lines": sum(len(b) for b in gold),
                 "chars": len(g_stream)},
        # 漏/多以金标为基准命名：missing = 金标有自动无（欠折/欠带）
        "missing_line_breaks": sorted(gl - al),
        "extra_line_breaks": sorted(al - gl),
        "missing_band_breaks": sorted(gb - ab),
        "extra_band_breaks": sorted(ab - gb),
        "first_diff": first_diff,
        "diff_blocks": diff_blocks,
        "diff_blocks_total": len([1 for t, *_ in sm.get_opcodes() if t != "equal"]),
    }


def cmd_pipeline_replay(page: int) -> dict:
    """单页全管线只读重放（流程演示视图数据源）：逐步骤中间结果 + 金标对照。

    零写盘：不爬取、不落 .gj/manifest、不触发预取；数据补齐步只报现状。
    前页 .gj 用初校版（人工校订后的真值）——与当年 add 时的草稿前页不同，
    重放结果代表「管线对干净输入的行为」，供观察/调试/找错。"""
    store = kangxi_store.KangxiStore(readonly=True)

    # ① 数据现状（add 的补齐步只读版）
    chars = page_heads(page, store)
    data = {
        "heads": [c["char"] for c in chars if c["char"]],
        "unencoded_n": sum(1 for c in chars if not c["char"]),
        "missing_entries": store.coded_chars_missing_entries(page),
    }

    # ② 完整前页续入：与新词条一起组装后才裁页尾，不能独立裁续文。
    cont, info = continuation_from_prev(page, store)
    continuation = {"info": info, "rest_paragraphs": cont}

    # ③ 草稿构建四态演化（拆开 build_draft_gj 内部调用以保留中间产物；
    # 空白页同 build_draft_gj 跳过尾裁/折行/重组——零内容提示语反会误导）
    details = _page_entry_details(chars, page, store)
    bands0, counts = _draft_bands(
        chars, details, cont or None, info.get("head"), gaps=set(_site_gaps(chars, store)))
    if not chars and not cont:
        counts["blank"] = True
        note = "空白页：正文留空"
        bands1, cut_note = bands0, note
        bands2, fold_note = bands0, note
        bands3, regroup_note = bands0, note
    else:
        bands1, cut_note = _trim_bands_to_page(page, bands0, store)
        bands2, fold_note = ocr_fold_page_lines(page, bands1, store)
        bands3, regroup_note = ocr_regroup_bands(page, bands2)
    draft = {
        "counts": counts,
        "stages": [
            {"name": "raw", "label": "原始带", "bands": bands0,
             "note": f"_draft_bands：字头 {counts.get('chars', 0)}、含释义 {counts.get('with_text', 0)}"},
            {"name": "tail_cut", "label": "尾裁后", "bands": bands1, "note": cut_note},
            {"name": "fold", "label": "折行后", "bands": bands2, "note": fold_note},
            {"name": "regroup", "label": "重组后", "bands": bands3, "note": regroup_note},
        ],
    }

    # ④⑤ 金标对照 + 原文
    raw = page_gj(page)
    _, gold_bands = parse_gj_bands(raw) if raw else ([], [])
    return {
        "ok": True,
        "page": page,
        "data": data,
        "continuation": continuation,
        "draft": draft,
        "compare": _compare_bands(bands3, gold_bands),
        "gold": raw,
    }


def load_manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _index_from_manifest(manifest: dict) -> dict:
    """manifest → 前端页清单结构（纯函数）。"""
    return {
        "source": "kangxi-gold",
        "images_dir": manifest["images_dir"],
        "pages": [
            {
                "page": p["page"],
                "image": p["image"],
                "gj": p.get("annotations", {}).get("gj", f"{p['page']:04d}.gj"),
                "width": p.get("width"),
                "height": p.get("height"),
                "status": p.get("status", "first"),
            }
            for p in manifest.get("pages", [])
        ],
    }


def cmd_dataset_index() -> dict:
    """直接读取当前清单和配置；没有需要随写的前端快照。"""
    config = json.loads((MANIFEST.parent / "dataset-config.json").read_text(encoding="utf-8"))
    return {"ok": True, **_index_from_manifest(load_manifest()), "config": config}


def _prefetch_pipeline(nxt: int) -> list[dict]:
    """对单页只补缺的那一步：页数据 → 字头详情 → 整页 OCR → svg 回补 → 字格检测预热。

    add 后台预取（prefetch_next_page）与 prefetch-run 子命令共用本函数。
    全书 2026-11-27 已入库：页数据在库里的页不再起抓取脚本——那个脚本每次联网核查
    robots.txt、结尾还跑一遍全库统计，无事可做也要 12 秒，期间占着库锁，紧接着的加页
    会被它挡住（2026-11-27 实测：等 4 秒，或 database is locked）。每步结果
    {step, ok, detail}；日志行为不变：失败写 logs/prefetch.log，完成各写一行汇总。
    """
    import logging

    logging.basicConfig(
        filename=paths.LOGS_DIR / "prefetch.log", filemode="a",
        level=logging.INFO, format="%(asctime)s %(message)s",
    )
    steps: list[dict] = []
    step_marks = [time.monotonic()]

    def done(step: str, ok: bool, detail: str) -> None:
        now = time.monotonic()
        steps.append({"step": step, "ok": ok, "detail": detail,
                      "secs": round(now - step_marks[-1], 1)})
        run_timing.add(step, now - step_marks[-1], ok=ok, detail=detail)
        step_marks.append(now)
        # 成功也写一行带耗时（原版只写失败）——prefetch-log 时间线数据源
        if ok:
            logging.info(f"@{nxt} {step} 完成 ({now - step_marks[-2]:.1f}s): {detail}")
        else:
            logging.info(f"@{nxt} {step} 失败: {detail}")

    try:
        # 只读连接：这条链路不写库（抓取脚本各写各的），不和加页抢库的写锁
        try:
            store = kangxi_store.KangxiStore(readonly=True)
            missing_page = bool(store.page_missing(nxt, ("reading", "scan")))
        except sqlite3.OperationalError:  # 库还没建或是旧结构：交给抓取脚本
            store, missing_page = None, True
        if not missing_page:
            done("fetch", True, "库中已有，未起抓取脚本")
        else:
            # ① 爬取（脚本自带 robots/限速/重试）
            fetch = subprocess.run(
                [sys.executable, str(CRAWL / "fetch_kangxi_page.py"), "--pages", str(nxt)],
                capture_output=True, text=True, timeout=600,
            )
            if fetch.returncode != 0:
                done("fetch", False, f"退出码 {fetch.returncode}: {fetch.stderr[-200:]}")
                return steps
            store = kangxi_store.KangxiStore(readonly=True)
            done("fetch", True, "阅读页+原图已抓取入库")
        # ② 字头详情（增量；page_chars 为空时 skip）
        missing = store.coded_chars_missing_entries(nxt)
        if missing:
            e = subprocess.run(
                [sys.executable, str(CRAWL / "fetch_kangxi_entry.py"), "--pages", str(nxt)],
                capture_output=True, text=True, timeout=900,
            )
            if e.returncode != 0:
                done("entries", False, f"退出码 {e.returncode}: {e.stderr[-200:]}")
            else:
                rest = store.coded_chars_missing_entries(nxt)
                done("entries", not rest, f"补抓 {len(missing)} 个字头详情，余缺 {len(rest)}")
        else:
            done("entries", True, "字头详情齐全（或该页无字头）")
        # ③ 直接复用识别入口，不再启动批量 CLI 子进程。不等页锁：这一页正被加页识别时
        #    交给它，后面几步（svg、列分割、字格预热）加页和校对页自己会做，本页到此为止。
        try:
            markdown = page_ocr(nxt, store=store, wait=False)
            done("ocr", markdown is not None,
                 f"正文 {len(markdown)} 字符" if markdown is not None else "识别失败或正文残缺，可重试")
        except OcrBusy:
            done("ocr", True, "本页正被别的进程识别，交给它，跳过本页余下各步")
            return steps
        except Exception as e:
            done("ocr", False, f"异常 {type(e).__name__}: {e}")
        # ④ 字头 svg 回补（未编码字形图；缓存命中则零网络，失败仅记日志）
        try:
            import kangxi_svg_cache

            stat = kangxi_svg_cache.cache_page_svgs(
                store, nxt, kangxi_svg_cache.pick_svg_dir(None)
            )
            if any(stat.values()):
                logging.info(f"@{nxt} svg 缓存: {stat}")
            done("svg", stat["error"] == 0,
                 f"命中 {stat['hit']} 采纳 {stat['adopt']} 抓取 {stat['fetch']} 失败 {stat['error']}")
        except (Exception, SystemExit) as e:  # noqa: BLE001 —— SystemExit：外置盘未挂载
            logging.info(f"@{nxt} svg 缓存异常: {e}")
            done("svg", False, f"异常 {type(e).__name__}: {e}")
        # ⑤ 列分割预热：加页时「按大列重组」要用它（现算均值 0.37 秒），结果只取决于图、源码和版面框，先算好存下
        try:
            with run_timing.stage("columns.warm", page=nxt):
                res = page_columns(nxt, store)
            done("columns", "error" not in res, f"大列 {len(res.get('majors', []))}")
        except (Exception, SystemExit) as e:  # noqa: BLE001
            logging.info(f"@{nxt} 列分割预热异常: {e}")
            done("columns", False, f"异常 {type(e).__name__}: {e}")
        # ⑥ 字格检测预热：校对页一打开就要这份结果（现算均值近 3 秒、最长 6 秒），而下一页此刻
        #    正处在空闲期。与校对页的请求写同一份磁盘缓存（图像字节＋检测源码指纹），检测代码
        #    一变缓存自动作废、照常现算。下一页还没进清单，所以直接把库里的原图交给它。
        try:
            with run_timing.stage("scan-grid.warm", page=nxt):
                found = page_image(nxt, store)
                if found is None:
                    done("scan-grid", False, "原图不在，未预热")
                else:
                    grid = _original_call("grid", nxt)
                    done("scan-grid", grid.get("ok") is True,
                         f"大列 {len(grid.get('bands', []))}，圈注 {len(grid.get('rings', []))}，"
                         f"空白格 {len(grid.get('blank_cells', []))}")
        except (Exception, SystemExit) as e:  # noqa: BLE001
            logging.info(f"@{nxt} 字格检测预热异常: {e}")
            done("scan-grid", False, f"异常 {type(e).__name__}: {e}")
    except Exception as e:  # noqa: BLE001 —— 预取绝不影响 add
        logging.info(f"@{nxt} prefetch 异常: {e}")
        steps.append({"step": "pipeline", "ok": False, "detail": f"异常 {type(e).__name__}: {e}"})
    return steps


# 加页时往后预取几页。连加时两页间隔只有几秒，而一页识别要十来秒：只预取下一页、且等加完才开始，
# 一旦没命中就页页不命中（2026-12-01 实测连续 15 页）。提前开始、多备几页，停顿时能攒下余量。
# 深度 3 时一次停顿最多攒 3 页，连加照样追不上（2026-12-02 复盘：568 次加页七成时间在等预取）；
# 按真实加页时刻回放，深度 10 命中率 63% → 约 89%、均值 3.4 → 1.4 秒，再深没有增益。
PREFETCH_DEPTH = max(1, int(os.environ.get("GUJI_PREFETCH_DEPTH", "10")))
# 后台预取的 nice 值，0＝不降。原先固定 10：加页撞上预取时是空等页锁，机器一忙，被压低的
# 正是它等的那一个（2026-12-02 并行重活期间冷识别 8 秒 → 16–19 秒）。
PREFETCH_NICE = int(os.environ.get("GUJI_PREFETCH_NICE", "0"))
# 同时在跑的后台预取进程数。冷识别 8 秒对上连加节奏时单进程追不上；两个进程并行、各用一半的推理线程，
# 吞吐约翻倍（每个进程常驻一份模型，约 350MB）。
PREFETCH_WORKERS = min(4, max(1, int(os.environ.get("GUJI_PREFETCH_WORKERS", "2"))))
# 范围里没有要做的页时，预取进程再守这么久（秒）才退出：期间识别代码一变就自动重做范围里的页。
PREFETCH_LINGER = max(0.0, float(os.environ.get("GUJI_PREFETCH_LINGER", "300")))
PREFETCH_POLL = 1.0            # 守着时多久看一眼
PREFETCH_SLOT_WAIT = 600.0     # 名额满了（往回跳着加页时）最多等多久
PREFETCH_CLOCK_SLACK = 5.0     # 目标文件的写入时刻与进程启动时刻的容差


def _prefetch_hand_over(first: int, last: int) -> bool:
    """记下这次要预取的范围；已有后台预取在跑、且是顺着往后要的，就只续范围、返回 True：
    在跑的进程做完手里这一页读到新范围、接着往下做。往回跳着加页时在跑的接不上，返回 False。
    范围记不上、名额探不到，都按 False 算（宁可多起一个进程，也不漏预取）。"""
    try:
        from original_ocr import prefetch_target_path

        previous, running = _prefetch_target(), _prefetch_workers_running()
        _atomic_json(prefetch_target_path(), {"first": first, "last": last, "at": time.time()})
    except (ImportError, OSError, TypeError, ValueError):
        return False
    return running > 0 and previous is not None and first >= previous["first"]


def prefetch_next_page(page: int) -> None:
    """后台预取 page+1 … page+PREFETCH_DEPTH：以独立进程运行 prefetch-run --background
    （每页只补缺的：页数据→字头→OCR→svg→字格检测预热）。

    加页一开始就调用（不等本页做完），用户校对完第 n 页再添加 n+1 时 OCR 已就绪。
    独立进程（start_new_session 脱离进程组），add 退出不等它；预取链路自身失败只写
    prefetch.log，不影响 add 结果。同一时刻最多 PREFETCH_WORKERS 个预取进程在干活：名额已经
    占满时不再起进程排队，只把范围记进 prefetch-target.json 让它们接着做（2026-12-02 之前每次
    加页各起一个、彼此排队，队里每个轮到时先把已就绪的页复查一遍才轮到新页）。
    进程用 scan-grid 环境的解释器起，识别在进程内做、模型常驻。
    """
    first, last = page + 1, min(7738, page + PREFETCH_DEPTH)
    if not 1 <= first <= last:
        return
    if _prefetch_hand_over(first, last):
        _log_ts(f"预取 @{first}–{last}：已有预取在跑，范围已续给它")
        return
    running = _prefetch_workers_running()
    spawn = max(1, PREFETCH_WORKERS - running)
    for _ in range(spawn):
        subprocess.Popen(
            [_prefetch_python(), str(Path(__file__).resolve()), "prefetch-run", "--page", str(first),
             "--until", str(last), "--background"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True, cwd=str(REPO),
            env={**os.environ, "GUJI_OCR_INPROCESS": "1"},
        )
    _log_ts(f"预取 @{first}–{last} 已移交独立进程（prefetch-run，{spawn} 个，在跑 {running}）")


def _prefetch_inflight(page: int) -> bool:
    """此刻是否有别的进程（多半是后台预取）正在识别本页：加页会等它算完、直接用它的结果。
    耗时记录里带上这个标记，快慢才有解释。探不到按没有算。"""
    try:
        from original_ocr import page_busy

        return page_busy(page)
    except (ImportError, OSError):
        return False


def cmd_add(page: int, set_status: tuple[int, str] | None = None) -> dict:
    """加页。set_status=(页码, 标签)：先改那一页的标签并落盘，成了再加页——校对页的「格式化并初校」
    把这两步并进一次请求，先后与失败时的结果和分两次请求时相同（标签没改成不加页；加页没成，改好的标签留着）。"""
    _log_ts(f"add @{page} 开始")
    run_timing.note(prefetch_inflight=_prefetch_inflight(page))
    manifest = load_manifest()
    existing = {p["page"] for p in manifest.get("pages", [])}
    if page in existing:
        raise RuntimeError(f"页 {page} 已在数据集中")
    if not 1 <= page <= 7738:
        raise RuntimeError(f"页码 {page} 超出站点范围 1-7738")
    if set_status is not None:
        with run_timing.stage("add.set_status", page=set_status[0]):
            cmd_status(*set_status)  # 页不在数据集、标签不认识：这里抛，后面的事都不做
        manifest = load_manifest()

    # add 自己不写库（缺的数据由抓取子进程补，它们各写各的）：用只读连接，不去抢库的写锁。
    # 库是回滚日志模式，别处一条慢查询持有的读锁就足以让可写构造等上数秒（2026-11-27 @1053 实发）
    try:
        store = kangxi_store.KangxiStore(readonly=True)
        page_missing = bool(store.page_missing(page, ("reading", "scan")))
    except sqlite3.OperationalError:  # 库还没建或是旧结构：交给抓取脚本建库／迁移
        page_missing = True
    summaries = []
    # 库中已有的步骤照样计时（约 0 秒）：预取命中与否在汇总里分得出来
    with run_timing.stage("add.page_fetch", page=page, skipped=not page_missing):
        if page_missing:
            summaries.append(run_fetch("fetch_kangxi_page.py", page, "页数据"))
            store = kangxi_store.KangxiStore(readonly=True)
        else:
            summaries.append("页数据：库中已有，未联网")
    # 本页数据齐了就开始预取后面几页，不等本页识别完（页数据缺时先抓完再起，免得两个抓取同时写库）
    prefetch_next_page(page)
    with run_timing.stage("add.heads", page=page) as step:
        chars = page_heads(page, store)
        if step is not None:
            step["heads"] = len(chars)
    with run_timing.stage("add.entry_details", page=page) as step:
        # 站点查無資料的是查过的定论（entry_gaps）：没有库文，也不再为它起抓取脚本
        gaps = _site_gaps(chars, store)
        missing_entries = [
            c["char"] for c in chars
            if c["char"] and entry_detail(c["codepoint"], store) is None
            and c["codepoint"] not in gaps
        ]
        if step is not None:
            step["missing"] = len(missing_entries)
    if chars and missing_entries:
        summaries.append(run_fetch("fetch_kangxi_entry.py", page, "字头详情"))
    elif chars:
        # 站点查無資料的算在「未联网」里单列：它们不在库中，也不再抓
        no_data = sum(1 for c in chars if c["codepoint"] in gaps)
        have = len(chars) - len(missing_entries) - no_data
        summaries.append(f"字头详情：库中已有 {have}/{len(chars)}，未联网"
                         + (f"；站点查無資料 {no_data} 个" if no_data else ""))

    # 字头 svg 回补：未编码字形图随加随缓存（校对时可离线对照原图）；
    # 失败降级为一句话，绝不杀 add 流程（同 kangxi_crawl_next 的挂钩韧性）
    try:
        import kangxi_svg_cache

        with run_timing.stage("add.svg", page=page) as step:
            svg_stat = kangxi_svg_cache.cache_page_svgs(
                store, page, kangxi_svg_cache.pick_svg_dir(None)
            )
        if step is not None:
            step.update({k: v for k, v in svg_stat.items() if v})
        if any(svg_stat.values()):
            summaries.append(
                f"字头 svg：命中 {svg_stat['hit']} 采纳 {svg_stat['adopt']}"
                f" 抓取 {svg_stat['fetch']} 失败 {svg_stat['error']}"
            )
    except Exception as e:  # noqa: BLE001
        summaries.append(f"字头 svg 缓存异常已跳过（{type(e).__name__}）")
    _log_ts("页数据/字头详情/svg 补齐完成")

    row = store.get_page(page)
    if not row or not row.get("scan_sha256") or not row.get("scan_file"):
        raise RuntimeError(f"页 {page} 原图数据仍缺失")
    scan_file = Path(row["scan_file"])
    if not scan_file.is_file():
        # 库内路径失效（如外置盘目录重排后未迁移）——别让 read_bytes 抛裸 Errno
        raise RuntimeError(
            f"页 {page} 库内原图路径已失效：{scan_file}\n"
            f"图片实际位置若为 {paths.RAW_KANGXI_PAGES}，迁移 crawl 库："
            f"UPDATE pages SET scan_file = replace(scan_file, '<旧目录>/', "
            f"'{paths.RAW_KANGXI_PAGES}/') WHERE scan_file LIKE '%<旧目录>/%'"
        )
    images_dir = Path(manifest["images_dir"])
    if scan_file.parent != images_dir:
        # 爬取时用了别的 --out：把图复制到数据集图片目录
        images_dir.mkdir(parents=True, exist_ok=True)
        target = images_dir / f"{page:04d}.jpg"
        with run_timing.stage("add.scan_copy", page=page):
            target.write_bytes(scan_file.read_bytes())
        scan_file = target

    # 前页未完字头续入（只读前页 .gj，不回写；站点 page_chars 不标延续字头）
    with run_timing.stage("add.page_ocr", page=page):
        page_ocr(page, store=store)
    with run_timing.stage("add.continuation", page=page) as step:
        continuation, cont_info = continuation_from_prev(page, store)
    if step is not None:
        step.update(paragraphs=cont_info.get("paragraphs") or 0,
                    skipped=bool(cont_info.get("skipped")))
    if cont_info.get("source_note"):
        summaries.append(cont_info["source_note"])
    if cont_info.get("skipped"):
        summaries.append(f"前页续入跳过：{cont_info['skipped']}")
    else:
        summaries.append(
            f"前页续入：@{cont_info['prev_page']} 字头「{cont_info['head']}」余 {cont_info['paragraphs']} 段"
        )

    with run_timing.stage("add.draft", page=page):
        draft, counts = build_draft_gj(
            page, store, continuation=continuation or None, skip_head=cont_info.get("head")
        )
    summaries.extend(counts.pop("ocr_notes", []))
    run_timing.note(counts=counts)
    stem = f"{page:04d}"
    gj_path = ANNOTATIONS / f"{stem}.gj"
    with run_timing.stage("add.write_gj", page=page, chars=len(draft)):
        gj_path.write_text(draft, encoding="utf-8")

    manifest["pages"] = sorted(
        manifest["pages"]
        + [{
            "page": page,
            "image": f"{stem}.jpg",
            "url": row.get("scan_url") or f"https://p.kangxizidian.com/kangxi2/{stem}.jpg",
            "size_bytes": row["scan_bytes"],
            "sha256": row["scan_sha256"],
            "width": row["scan_width"],
            "height": row["scan_height"],
            "downloaded_at": str(date.today()),
            "status": "draft",
            "annotations": {"gj": f"{stem}.gj", "json": f"{stem}.json", "txt": f"{stem}.txt"},
            "origin": "kangxizidian.com 爬取草稿（kangxi_page_tool.py add）",
        }],
        key=lambda p: p["page"],
    )
    with run_timing.stage("add.write_manifest", page=page, pages=len(manifest["pages"])):
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _log_ts(f"草稿+manifest 写盘完成（{gj_path.name}）")

    # 最新的清单随响应回去：校对页不必再读一遍。读不到就不带（加页已经做完了，不能因此报失败），
    # 前端照旧重读清单
    try:
        index_payload = {"index": cmd_dataset_index()}
    except Exception:  # noqa: BLE001 —— 清单只是顺带，任何读不出来都不该让做完的加页报失败
        index_payload = {}

    return {
        "ok": True,
        "page": page,
        "summaries": summaries,
        "counts": counts,
        "gj": str(gj_path.relative_to(REPO)),
        "status": "draft",
        "label": STATUS_LABELS["draft"],
        **index_payload,
    }


def cmd_status(page: int, to: str) -> dict:
    if to not in STATUS_LABELS:
        raise RuntimeError(f"未知状态 {to}（可选：{', '.join(STATUS_LABELS)}）")
    manifest = load_manifest()
    for p in manifest.get("pages", []):
        if p["page"] == page:
            p["status"] = to
            break
    else:
        raise RuntimeError(f"页 {page} 不在数据集中")
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "page": page, "status": to, "label": STATUS_LABELS[to]}


def cmd_crawl_heads(page: int, *, db_path: Path | None = None) -> dict:
    """校对字头栏按页查库；不依赖 manifest，不触发抓取或数据库初始化。"""
    if not 1 <= page <= 7738:
        raise ValueError(f"页码 {page} 超出站点范围 1-7738")
    store = kangxi_store.KangxiStore(db_path or kangxi_store.DEFAULT_DB, readonly=True)
    # 缺阅读页不能解释为零字头；纯续文页已采集但 page_chars 为空，返回 []。
    row = store.get_page(page)
    heads = page_heads(page, store) if row and row.get("reading_html") else None
    return {"ok": True, "page": page, "heads": heads}


def cmd_crawl_entry(codepoint: int, *, db_path: Path | None = None) -> dict:
    """校对弹窗按码位查库；只返回解析后的词条，无 raw_html 或网络补抓。"""
    if not 1 <= codepoint <= 0x10FFFF or 0xD800 <= codepoint <= 0xDFFF:
        raise ValueError(f"无效 Unicode 码位：{codepoint}")
    store = kangxi_store.KangxiStore(db_path or kangxi_store.DEFAULT_DB, readonly=True)
    return {"ok": True, "codepoint": codepoint, "entry": entry_detail(codepoint, store)}


def cmd_crawl_glyphs(codepoints: list[int], *, db_path: Path | None = None) -> dict:
    if len(codepoints) > 64 or any(not 1 <= cp <= 0x10FFFF or 0xD800 <= cp <= 0xDFFF for cp in codepoints):
        raise ValueError("无效 SVG 查询码位（最多 64 字）")
    from crawl_glyphs import glyph_urls
    store = kangxi_store.KangxiStore(db_path or kangxi_store.DEFAULT_DB, readonly=True)
    return {"ok": True, "glyphs": glyph_urls(codepoints, store)}


STROKE_FIELDS = ("radical", "radical_strokes", "extra_strokes", "total_strokes")


def head_strokes(store: kangxi_store.KangxiStore, codepoint: int, *, page: int | None = None) -> dict | None:
    """字头的康熙式笔画四字段，按字头（＋页位）选过来源卡（kangxi_entry_parser.entry_card）；
    库里没有这个字返回 None。校对页的圈注提示与书脑余画共用。"""
    card = entry_card(store.get_entry(codepoint), codepoint, page=page)
    return {k: card.get(k) for k in STROKE_FIELDS} if card else None


def cmd_crawl_strokes(codepoints: list[int], *, db_path: Path | None = None, page: int | None = None) -> dict:
    """字头康熙式笔画批量查询；余画=extra_strokes（.gj #(数字) 徽标同口径，
    total_strokes=radical_strokes+extra_strokes）。未收录字头值为 None
    （如站方缺收的 𫵮 U+2BD6E / 𩙎 U+2964E / 𣲝 U+23C9D）。

    库里存的全是 v1 旧记录，顶层字段是搜索页上第一张卡的：搜索字与它的异体同页时取到的是异体的
    （强 取到 強 的「部外 8」，强自己是 9）。有存档 HTML 就按卡片的「统一碼」取搜索字自己那张；
    同一字头在书里几处收录（不同部首、備考）时余画随页而异，page 给了（数据集页号即武英殿本页号）
    按页位选，不给就只按字头选、选不出唯一的一张仍用记录顶层的。"""
    if len(codepoints) > 64 or any(not 1 <= cp <= 0x10FFFF or 0xD800 <= cp <= 0xDFFF for cp in codepoints):
        raise ValueError("无效笔画查询码位（最多 64 字）")
    if page is not None and not 1 <= page <= 7738:
        raise ValueError(f"页码 {page} 超出站点范围 1-7738")
    store = kangxi_store.KangxiStore(db_path or kangxi_store.DEFAULT_DB, readonly=True)
    return {"ok": True, "strokes": {chr(cp): head_strokes(store, cp, page=page) for cp in codepoints}}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("dataset-index")
    cg = sub.add_parser("crawl-glyphs")
    cg.add_argument("--codepoints", type=int, nargs="+", required=True)
    cs = sub.add_parser("crawl-strokes")
    cs.add_argument("--codepoints", type=int, nargs="+", required=True)
    cs.add_argument("--page", type=int, help="这些字头所在的页号（数据集页号即武英殿本页号）：同一字头几处收录时按它选卡")
    a = sub.add_parser("add")
    a.add_argument("--page", type=int, required=True)
    a.add_argument("--set-status", nargs=2, metavar=("PAGE", "TO"),
                   help="先改这一页的标签（draft/first/final）并落盘，成了再加页")
    s = sub.add_parser("status")
    s.add_argument("--page", type=int, required=True)
    s.add_argument("--to", required=True)
    ch = sub.add_parser("crawl-heads")
    ch.add_argument("--page", type=int, required=True)
    ce = sub.add_parser("crawl-entry")
    ce.add_argument("--codepoint", type=int, required=True)
    f = sub.add_parser("ocr-fold")
    f.add_argument("--page", type=int, required=True)
    v = sub.add_parser("ocr-view")
    v.add_argument("--page", type=int, required=True)
    hc = sub.add_parser("head-continuation")
    hc.add_argument("--page", type=int, required=True)
    ri = sub.add_parser("register-info", help="本页书脑下半格：卷名、部首、余画、页码（只读；stdin 可带本页文本）")
    ri.add_argument("--page", type=int, required=True)
    sub.add_parser("ocr-pages")
    ps = sub.add_parser("prefetch-status")
    ps.add_argument("--page", type=int, required=True)
    pr = sub.add_parser("prefetch-run")
    pr.add_argument("--page", type=int, required=True)
    pr.add_argument("--until", type=int, help="连同后面各页一并预取，直到此页（含）")
    pr.add_argument("--background", action="store_true",
                    help="加页起的后台预取：降优先级、排队、跳过已进清单的页")
    pl = sub.add_parser("prefetch-log")
    pl.add_argument("--tail", type=int, default=50)
    at = sub.add_parser("add-timing", help="加页／预取各步耗时汇总（读 logs/add-timing.jsonl）")
    at.add_argument("--last", type=int, default=50, help="统计最近多少条记录（默认 50）")
    sub.add_parser("replay-pages")
    rp = sub.add_parser("pipeline-replay")
    rp.add_argument("--page", type=int, required=True)
    args = ap.parse_args()

    try:
        if args.cmd == "dataset-index":
            result = cmd_dataset_index()
        elif args.cmd == "add":
            run_timing.start_run("add", args.page)
            try:
                result = (cmd_add(args.page, (int(args.set_status[0]), args.set_status[1])) if args.set_status
                          else cmd_add(args.page))
            except Exception as e:
                run_timing.finish_run(ok=False, error=f"{type(e).__name__}: {e}")
                raise
            run_timing.finish_run()
        elif args.cmd == "prefetch-run":  # 每页各记一行耗时，在 cmd_prefetch_run 里
            result = cmd_prefetch_run(args.page, args.until, background=args.background, record=True)
        elif args.cmd == "crawl-heads":
            result = cmd_crawl_heads(args.page)
        elif args.cmd == "crawl-entry":
            result = cmd_crawl_entry(args.codepoint)
        elif args.cmd == "crawl-glyphs":
            result = cmd_crawl_glyphs(args.codepoints)
        elif args.cmd == "crawl-strokes":
            result = cmd_crawl_strokes(args.codepoints, page=args.page)
        elif args.cmd == "ocr-fold":
            result = cmd_ocr_fold(args.page)
        elif args.cmd == "ocr-view":
            result = cmd_ocr_view(args.page)
        elif args.cmd == "head-continuation":
            result = cmd_head_continuation(args.page)
        elif args.cmd == "register-info":
            payload = None if sys.stdin.isatty() else (sys.stdin.read() or None)
            # stdin 可以是 JSON：{"text": 本页文本, "preview": 补上待确定圈注之后的文本}；否则就是本页文本
            if payload and payload.lstrip().startswith("{"):
                try:
                    data = json.loads(payload)
                    payload = (data["text"], data.get("preview"))
                except (ValueError, KeyError, TypeError):
                    payload = None
            if isinstance(payload, tuple):
                result = cmd_register_info(args.page, payload[0], preview=payload[1])
            else:
                result = cmd_register_info(args.page, payload)
        elif args.cmd == "ocr-pages":
            result = cmd_ocr_pages()
        elif args.cmd == "prefetch-status":
            result = cmd_prefetch_status(args.page)
        elif args.cmd == "prefetch-log":
            result = cmd_prefetch_log(args.tail)
        elif args.cmd == "add-timing":
            result = cmd_add_timing(args.last)
        elif args.cmd == "replay-pages":
            result = cmd_replay_pages()
        elif args.cmd == "pipeline-replay":
            result = cmd_pipeline_replay(args.page)
        else:
            result = cmd_status(args.page, args.to)
        if args.cmd == "add-timing":
            print(result["table"], end="", flush=True)  # 表给人看，不走 JSON 桥接
        else:
            print(json.dumps(result, ensure_ascii=False), flush=True)
        if args.cmd == "add":
            # 计时打点仅 add 链路输出，避免轮询类子命令（ocr-pages 等）刷日志
            _log_ts("结果 JSON 已 print——add 进程即将退出（预取已在独立进程）")
        return 0
    except Exception as e:  # noqa: BLE001 —— 桥接给 HTTP 层
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
