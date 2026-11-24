#!/usr/bin/env python3
"""某页已缓存的两路 OCR 归一化文本（只读）。stdin: {"page": N}、{"pages": [..]} 或 {"all": true}；stdout: JSON 数组。

guji-preview-grid 渲染图的「可疑额外内容」提示平时由前端直接读同一批缓存文件
（public/dataset/ocr-cache，归一口径在 src/components/dataset/ocr-support.ts）；
这里是校准与复核用的命令行入口，两侧规则须保持一致。只读缓存：不联网、不提交
识别、不写盘。缺缓存的页 whole 为 null；分列缓存不完整（不足 8 列或有列无结果）
的页 columns 为 null。
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kangxi_page_tool as k  # noqa: E402


def _han(ch: str) -> bool:
    cp = ord(ch)
    return (0x3400 <= cp <= 0x9FFF or 0xF900 <= cp <= 0xFAFF
            or 0x20000 <= cp <= 0x323AF or 0xE000 <= cp <= 0xF8FF)


def whole_text(entry) -> str | None:
    """整页缓存 → 去邊題后的归一化文本；格式不对、模型不是 paddle 或正文不足 20 字 → None。"""
    if not isinstance(entry, dict) or not isinstance(entry.get("markdown"), str):
        return None
    if entry.get("model", "paddle") != "paddle":
        return None
    text = k._norm("".join(k._ocr_groups(entry["markdown"])))
    return text if len(text) >= k._MIN_OCR_CHARS else None


def columns_text(entry) -> str | None:
    """分列缓存 → 8 大列文本拼接，只留汉字与私用区字（裁剪图识别会夹带 markdown 表格与拉丁注音）。

    须 8 列齐全且每列都有结果；否则整份不用（缺列时的「没有」不说明什么）。
    """
    cols = entry.get("columns") if isinstance(entry, dict) else None
    if not isinstance(cols, list) or len(cols) != 8 or entry.get("model") != "paddle":
        return None
    if not all(isinstance(c, dict) and c.get("index") == i + 1
               and isinstance(c.get("x1"), (int, float)) and isinstance(c.get("x2"), (int, float))
               and isinstance(c.get("markdown"), str) for i, c in enumerate(cols)):
        return None
    return "".join(ch for c in cols for ch in k._norm("".join(k._ocr_groups(c["markdown"]))) if _han(ch))


def page_ocr_text(page: int) -> dict:
    """直接读缓存文件（与前端取静态文件同一份内容，不校验图片指纹）。"""
    whole = k._read_cache(k.paths.OCR_CACHE_DIR / f"{page:04d}.json")
    columns = k._read_cache(k.paths.OCR_CACHE_DIR / "columns" / f"{page:04d}.json")
    return {"page": page, "whole": whole_text(whole), "columns": columns_text(columns)}


def main() -> int:
    request = json.load(sys.stdin)
    if request.get("all"):
        rows = [dict(page=p["page"], status=p.get("status", "first")) for p in k.load_manifest()["pages"]]
    else:
        pages = request.get("pages") or [request["page"]]
        status = {p["page"]: p.get("status", "first") for p in k.load_manifest()["pages"]}
        rows = [{"page": p, "status": status.get(p)} for p in pages]
    if len(rows) == 1 and not request.get("all") and "pages" not in request:
        print(json.dumps({**rows[0], **page_ocr_text(rows[0]["page"])}, ensure_ascii=False))
        return 0
    print(json.dumps([{**row, **page_ocr_text(row["page"])} for row in rows], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
