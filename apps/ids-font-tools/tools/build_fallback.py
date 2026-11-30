#!/usr/bin/env python3
"""从 CHISE / cjkvi-ids 的 IDS 数据库生成缺字兜底映射 chise-fallback.json。

用途：方案 A 渲染时若 glyphs.json 缺某构件（用户输入任意 IDS），
用该字的官方 IDS 描述递归拆解（如 𠦝 → ⿱十早、𡿸 → ⿳巛一囚）。

子集策略（v2 · 可解析闭包）：v1 只保留「高频构件自身」的映射，导致
罕见构件（如 U+21FF8 𡿸，字体有、字形库无）无兜底可查而显示缺字。
v2 口径：**全量**保留每码位一条可解析候选——候选的全部组件 ∈ 字形库 ∪
可解析映射（记忆化递归 + 环保护），任意命中必能拆解到底、无死胡同。
库内字也保留（不排除）：layoutTree 不会查询它们（库内字永不缺字），
但近似描述搜索（similarSearch）需要用它们做叶展开（如 𭗼 U+2D5FC
在库内，仍需展开为 ⿱巛山 才能与 ⿰亻𡿸 匹配到 㑎）。

用法: python3 tools/build_fallback.py
输出: web/public/chise-fallback.json  { "<HEX>": "⿱十早" }

「可解析」以 web/src/core/parse.ts 为准：运算符表只列前端支持的 12 个（⿼⿽ 等
新增 IDC 不算——含其描述不作候选，改取该码位的下一条描述）；源数据末尾的
来源标签（[G]/[UT]…，仅注记该描述特指 UCS 码表某列的字形）构建时剥除。
码位前缀 U+XXXX 与 U-000XXXXX（CHISE 扩展 B/C/D、兼容补充区）两种都收。
"""
import json
import re
import sys
from pathlib import Path

sys.setrecursionlimit(20000)

ROOT = Path(__file__).resolve().parent.parent
CHISE = ROOT / "references" / "chise-ids"
CJKVI = ROOT / "references" / "cjkvi-ids"
OUT = ROOT / "web" / "public" / "chise-fallback.json"
GLYPHS = ROOT / "web" / "public" / "glyphs.json"
# CHISE 中码位前缀写作 U-000XXXXX 的文件：扩展 B/C/D 与兼容补充区
CHISE_SUPPLEMENTARY = re.compile(r"IDS-UCS-(Ext-B-\d|Ext-C|Ext-D|Compat-Supplement)\.txt$")

IDS_OPERATORS = {"⿰": 2, "⿱": 2, "⿲": 3, "⿳": 3, "⿴": 2, "⿵": 2, "⿶": 2, "⿷": 2, "⿸": 2, "⿹": 2, "⿺": 2, "⿻": 2}
CODEPOINT = re.compile(r"^[Uu][+-]([0-9A-Fa-f]+)$")
SOURCE_TAG = re.compile(r"\[[A-Za-z]+\]$")


def parseable(ids: str) -> bool:
    """是否符合前端 parse.ts 的文法：运算符带定数参数、整串恰好耗尽。
    只做字符级检查会放进「一一」「頁⿰止巳夂」这类前端解析不了的串。
    前缀式计数：need = 尚缺的参数数，逐符减一、遇运算符再加其元数；
    中途归零 = 表达式已结束后还有多余字符。"""
    if len(ids) < 2:
        return False
    need = 1
    for i, ch in enumerate(ids):
        need += IDS_OPERATORS.get(ch, 0) - 1
        if need == 0:
            return i == len(ids) - 1
    return False


def parse_line(line: str):
    """TSV: U+XXXX\\t字\\tIDS[;IDS...] → (cp_hex, char, [ids...])"""
    parts = line.rstrip("\n").split("\t")
    m = CODEPOINT.match(parts[0]) if len(parts) >= 3 else None
    if not m:
        return None
    cp = f"{int(m.group(1), 16):X}"  # U-000XXXXX 与 U+XXXX 归一为无前导零的大写 hex
    char = parts[1]
    # 过滤含 CHISE 私有实体/通配符的描述（&GT-...; 等无法渲染），剥除来源标签
    ids_list = []
    for s in parts[2].split(";"):
        if not s or any(c in s for c in "&*?%"):
            continue
        s = SOURCE_TAG.sub("", s.strip()).strip()
        if s:
            ids_list.append(s)
    return (cp, char, ids_list) if ids_list else None


def source_files() -> list:
    """兜底拆解式的来源顺序即候选优先序（每码位取第一条可解析候选）。
    同一字两个来源的拆解式常不同（𠦝：cjkvi ⿱十早 / CHISE 现行 ⿴⿱十十日），
    谁在前决定合成侧用哪条。基本区～扩展 A、扩展 E 以来一直是 CHISE 在前；
    扩展 B/C/D 与兼容补充区一直由 cjkvi 供给，故 CHISE 这几个文件排在 cjkvi
    之后——维持既有拆解式，只补 cjkvi 没有的码位。"""
    chise = sorted(p for p in CHISE.glob("*.txt") if "IDS" in p.name) if CHISE.is_dir() else []
    cjkvi = sorted(p for p in CJKVI.glob("*.txt") if "IDS" in p.name or p.name == "ids.txt") if CJKVI.is_dir() else []
    late = [p for p in chise if CHISE_SUPPLEMENTARY.search(p.name)]
    return [p for p in chise if p not in late] + cjkvi + late


def collect() -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = {}
    src_files = source_files()
    for path in src_files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith((";", "#")):
                continue
            parsed = parse_line(line)
            if not parsed:
                continue
            cp, _char, ids_list = parsed
            for ids in ids_list:
                if len(ids) < 2:  # 单字符描述无拆解意义
                    continue
                mapping.setdefault(cp, [])
                if ids not in mapping[cp]:
                    mapping[cp].append(ids)
    print(f"sources: {len(src_files)} files, total mappings: {len(mapping):,} 码位")
    return mapping


def main():
    mapping = collect()
    avail = set(json.loads(GLYPHS.read_text(encoding="utf-8"))["glyphs"].keys())
    print(f"字形库可用锚点: {len(avail):,} 字形")

    memo: dict[str, bool] = {}

    def usable(cp: str, seen: tuple[str, ...]) -> bool:
        if cp in avail:
            return True
        if cp in memo:
            return memo[cp]
        if cp in seen:  # 环保护（如 A↔B 互相引用）
            return False
        ok = any(
            parseable(ids)
            and all(c in IDS_OPERATORS or usable(f"{ord(c):X}", seen + (cp,)) for c in ids)
            for ids in mapping.get(cp, [])
        )
        memo[cp] = ok
        return ok

    # 每码位保留第一条可解析候选（source_files 的顺序即优先序）；库内字一并保留
    subset: dict[str, str] = {}
    for cp in sorted(mapping):
        for ids in mapping[cp]:
            if parseable(ids) and all(
                c in IDS_OPERATORS or usable(f"{ord(c):X}", (cp,)) for c in ids
            ):
                subset[cp] = ids
                break

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(subset, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {OUT} ({len(subset):,} 码位, {OUT.stat().st_size // 1024} KB)")
    for probe in ["2099D", "21FF8", "313BC", "209EB"]:
        print(f"  probe U+{probe}: {subset.get(probe, '(不在闭包)')}")


if __name__ == "__main__":
    main()
