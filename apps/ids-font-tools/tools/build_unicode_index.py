#!/usr/bin/env python3
"""IDS → Unicode 收录反查索引。

数据层三件套（供前端合字判定链：IDS → Unicode 码位 → 字体收录 → 真字形/合成）：

  web/public/ids-unicode-index.json
    { "index": { "<ids 串>": [["<HEX>", fontFlag], ...] },   # 多对多，全候选
      "font": [["<HEX>", "<HEX>"], ...],                     # 三平面 cmap 并集的闭区间
      "unihan": { "version": "18.0.0", "ranges": [...] },    # Unihan 已分配汉字的闭区间
      "strokes": { "<HEX>": <笔画数>, ... },                  # 索引内码位的总笔画（kTotalStrokes）
      "note": "口径：CHISE-IDS + cjkvi-ids 反查；未命中≠Unicode 绝对未收录" }

  web/public/glyphs-frequent.txt    # 高频构件码位清单（扩字形提取用）

fontFlag = 1 表示该码位在 guji 小字字体三平面任一 cmap 中（"字体已收录"判定口径）。
高频清单 = 码位作为构件在全部描述中出现的频率前 N（与第 N 位同频者一并入选；
既是常用整字也是常用构件）。

index 的键全是长度 ≥ 2 的描述串（CHISE 的单字描述如「口 → 口」被丢弃），因此**单字输入
无法经 index 反查**——前端对单字走「单字直查」：候选即该字码位，Unicode 收录查 unihan
区间、字体收录查 font 区间，均不依赖该字有无 IDS 描述。strokes 只列索引中出现过的码位（按部件反查的排序键）；取 kTotalStrokes 首值（简体字形），
个别简繁笔画不同的字另有第二值，不取。私用区码位 Unihan 无记录，不在其中。
font 区间是 cmap 的完整导出
（134k 码位压成 ~900 段）：字体有字形但无任何描述的码位（私用区 4.2 万、无描述汉字等）
只能经它判定，不能从 fontFlag 反推。

源数据口径（两处曾整批丢数据，见 docs/acceptance.md 9.13）：
  码位前缀  CHISE 的扩展 B/C/D 与兼容补充区写作 U-000XXXXX（README 记作 U-hhhhhhhh），
            其余写作 U+XXXX；两种都收，只认 U+ 会丢掉 CHISE 这四个区段的全部描述。
  来源标签  cjkvi 在描述末尾附 [G]/[GT]/[UT] 等（该描述特指 UCS 码表某一列的字形），
            CHISE 偶有 [X]/[J]；只是来源注记，结构即去标签后的 IDS，构建时剥除——
            留着则前端解析不了，标签里的 [ ] G T… 还会被当成「部件」计入频表。

用法: python3 tools/build_unicode_index.py [N]     # N 默认 3000
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [
    ROOT / "references" / "chise-ids",
    ROOT / "references" / "cjkvi-ids",
]
# 列出全部已分配汉字（统一表意文字 + 兼容表意文字）的 Unihan 文件；版本号取自文件头
UNIHAN_IRG = ROOT / "references" / "unihan" / "Unihan_IRGSources.txt"
STROKES_FIELD = "kTotalStrokes"
# guji 小字字体三平面（apps/guji-preview-grid/public/fonts，中华书局宋体衍生副本）
FONTS = [
    ROOT.parent / "guji-preview-grid" / "public" / "fonts" / "guji-plane0.ttf",
    ROOT.parent / "guji-preview-grid" / "public" / "fonts" / "guji-plane2.ttf",
    ROOT.parent / "guji-preview-grid" / "public" / "fonts" / "guji-planef.ttf",
]
OUT_INDEX = ROOT / "web" / "public" / "ids-unicode-index.json"
OUT_FREQ = ROOT / "web" / "public" / "glyphs-frequent.txt"
TOP_N = int(sys.argv[1]) if len(sys.argv) > 1 else 3000

IDS_OPERATORS = set("⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽")
# 码位前缀：U+XXXX / U-000XXXXX（CHISE 扩展 B/C/D、兼容补充区）
CODEPOINT = re.compile(r"^[Uu][+-]([0-9A-Fa-f]+)$")
# 描述末尾的来源标签：[G] [GT] [UT] [GTK] …（字母大写或小写，仅末尾一枚）
SOURCE_TAG = re.compile(r"\[[A-Za-z]+\]$")


def clean_ids(s: str):
    """过滤无法渲染/非标准的描述（含私有实体、通配符），剥除来源标签；返回规范化串或 None"""
    if any(c in s for c in "&?*%"):
        return None
    s = SOURCE_TAG.sub("", s.strip()).strip()
    return s if len(s) >= 2 else None


def to_runs(cps: set) -> list:
    """码位集合 → 升序闭区间 [["<HEX lo>", "<HEX hi>"], ...]（相邻码位合并）"""
    runs, s, prev = [], None, None
    for c in sorted(cps):
        if prev is None or c != prev + 1:
            if s is not None:
                runs.append([s, prev])
            s = c
        prev = c
    if s is not None:
        runs.append([s, prev])
    return [[f"{a:X}", f"{b:X}"] for a, b in runs]


def unihan_cjk() -> tuple:
    """Unihan 已分配汉字码位全集 + 版本号 + 总笔画表；文件缺失返回 (None, 空集, 空表)，前端退化为码位认定"""
    if not UNIHAN_IRG.exists():
        return None, set(), {}
    version, cps, strokes = None, set(), {}
    with UNIHAN_IRG.open(encoding="utf-8") as f:
        for line in f:
            if version is None and line.startswith("# Unicode Version"):
                version = line.split("Version", 1)[1].strip()
            m = re.match(r"U\+([0-9A-Fa-f]+)\t(\S+)\t(.*)", line)
            if not m:
                continue
            cp = int(m.group(1), 16)
            cps.add(cp)
            # 简繁笔画不同时值以空格分列（简在前），只取首值
            if m.group(2) == STROKES_FIELD:
                strokes[cp] = int(m.group(3).split()[0])
    return version, cps, strokes


def main():
    # 字体覆盖全集
    font_cps: set[int] = set()
    for p in FONTS:
        f = TTFont(p, lazy=True)
        font_cps |= set((f.getBestCmap() or {}).keys())
        f.close()
    print(f"font coverage: {len(font_cps)} codepoints")

    version, unihan_cps, unihan_strokes = unihan_cjk()
    if version is None:
        print("WARNING: references/unihan/Unihan_IRGSources.txt 缺失——unihan 区间为空，"
              "前端单字直查的汉字收录判定退化为码位认定")
    else:
        print(f"unihan {version}: {len(unihan_cps):,} 已分配汉字")

    # 反索引 + 构件频率
    index: dict[str, list] = {}
    freq = Counter()
    files = []
    for src in SOURCES:
        if src.is_dir():
            files += sorted(p for p in src.glob("*.txt") if "IDS" in p.name or p.name == "ids.txt")

    n_lines = 0
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(";") or line.startswith("#"):
                continue
            parts = line.rstrip("\n").split("\t")
            m = CODEPOINT.match(parts[0]) if len(parts) >= 3 else None
            if not m:
                continue
            cp = int(m.group(1), 16)
            for raw in parts[2].split(";"):
                ids = clean_ids(raw)
                if not ids:
                    continue
                n_lines += 1
                entry = index.setdefault(ids, [])
                pair = [f"{cp:X}", 1 if cp in font_cps else 0]
                if pair not in entry:
                    entry.append(pair)
                for ch in ids:
                    if ch not in IDS_OPERATORS:
                        freq[ord(ch)] += 1  # 构件码位频率

    print(f"sources: {len(files)} files, usable descriptions: {n_lines}, unique ids keys: {len(index)}")

    # 索引内码位的总笔画（反查排序键）；Unihan 缺失/无记录的码位不列，前端排在末尾
    indexed_cps = {int(cp, 16) for cands in index.values() for cp, _ in cands}
    strokes = {f"{cp:X}": n for cp, n in unihan_strokes.items() if cp in indexed_cps}
    print(f"strokes: {len(strokes):,} / {len(indexed_cps):,} indexed codepoints")

    OUT_INDEX.parent.mkdir(parents=True, exist_ok=True)
    OUT_INDEX.write_text(
        json.dumps({
            "index": index,
            "font": to_runs(font_cps),
            "unihan": {"version": version, "ranges": to_runs(unihan_cps)},
            "strokes": strokes,
            "note": "Unicode 收录判定口径：CHISE-IDS + cjkvi-ids 反查（Unihan 无 IDS 字段）；"
                    "未命中不等于 Unicode 绝对未收录。fontFlag=1 表示码位在 guji 小字字体三平面 cmap 中。"
                    "font = 三平面 cmap 并集闭区间；unihan = Unihan 已分配汉字闭区间（单字直查用）；"
                    "strokes = 索引内码位的总笔画（kTotalStrokes 首值，按部件反查排序用）。",
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"wrote {OUT_INDEX} ({OUT_INDEX.stat().st_size // 1024} KB)")

    ranked = freq.most_common()
    # 前 N 位，与第 N 位同频者一并入选：尾部频数密集并列（第 3000 名附近每个频数
    # 都有一百多个部件），按名次硬切则并列者随数据微调随机进出，而字形库与
    # 兜底闭包都建立在本表之上，成员抖动会顺着传导
    if TOP_N <= 0 or not ranked:
        floor = float("inf")
    else:
        floor = ranked[min(TOP_N, len(ranked)) - 1][1]
    frequent = [f"{cp:X}" for cp, n in ranked if n >= floor]
    OUT_FREQ.write_text("\n".join(frequent), encoding="utf-8")
    print(f"wrote {OUT_FREQ} ({len(frequent)} component codepoints, count ≥ {floor:g})")

    for probe_ids, probe_cp in [("⿰日月", "660E"), ("⿱十早", "2099D"), ("⿰𠦝一", None)]:
        got = index.get(probe_ids)
        print(f"  probe {probe_ids!r}: {got if got else '(not in index)'}")
    # 数据口径回归：CHISE 扩展 B（U- 前缀）与 cjkvi 带标签描述都已入索引
    for probe_ids in ("⿱⿱⺊日夂", "⿳⺊日夊"):
        got = index.get(probe_ids)
        print(f"  probe {probe_ids!r}: {got if got else '(not in index)'}")
    tagged = sum(1 for k in index if k.endswith("]"))
    print(f"  keys still carrying a source tag: {tagged}")
    # 单字直查：码位本身在三平面 cmap / Unihan 的状态（与有无 IDS 描述无关）
    for ch in "袤口明":
        cp = ord(ch)
        print(f"  identity probe {ch} U+{cp:X}: font={cp in font_cps} unihan={cp in unihan_cps}")


if __name__ == "__main__":
    main()
