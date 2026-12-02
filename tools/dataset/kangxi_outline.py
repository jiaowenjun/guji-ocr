#!/usr/bin/env python3
"""卷部大纲：每一页属于哪一卷、哪一部——按「卷·部」并成段，给校对页的跳页面板和缩略图做导航。

数据来自爬取库（只读、不联网）：page_chars（页→字头）关联 entries（字头词条记录里的卷名 juan、部首 radical）。
每一页看它自己带卷部信息的字头：出现次数最多的（卷, 部）算这一页的，并列时沿用上一段的——站点把个别字头的
卷部记在它另一处收录的位置上（@662 的首字头 𠞧 记成「亥集下·麻部」，前后都是「子集下·刀部」），
只看首字头会被带偏。没有自己字头的页（纯续文页）沿用前一段；夹在相同两段之间的单页段是上面那种毛刺，去掉。
全书算一次约 4 秒，结果缓存在 var/crawl/kangxi-outline.json，库文件的大小、修改时间或两张表的行数变了才重算。

命令行：python3 tools/dataset/kangxi_outline.py [--db 路径] [--refresh]    stdout 末行一行 JSON：
  {"ok": true, "cached": false, "segments": [{"page": 312, "juan": "子集上", "radical": "一"}, …]}
段按页升序；第 N 段从 segments[N].page 起到下一段的 page 之前（最后一段到书末）。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths  # noqa: E402

CACHE = paths.VAR_DIR / "crawl" / "kangxi-outline.json"
Key = tuple[str, str]


def clean_juan(value: object) -> str | None:
    """站点的写法「〈子集上〉」→「子集上」；空的返回 None"""
    if not value:
        return None
    text = str(value).strip()
    if text.startswith("〈") and text.endswith("〉"):
        text = text[1:-1].strip()
    return text or None


def page_key(keys: list[Key], previous: Key | None = None) -> Key | None:
    """一页的（卷, 部）：这一页字头里出现最多的；并列时沿用上一段的（上一段的部还占着这一页的大半，就是没换部）；
    都一样多就取先出现的。没有可用字头返回 None"""
    if not keys:
        return None
    counts = Counter(keys)
    best = max(counts.values())
    if previous is not None and counts.get(previous) == best:
        return previous
    return next(key for key in keys if counts[key] == best)


def segments_from_pages(pages: list[tuple[int, list[Key]]]) -> list[dict]:
    """[(页, 这一页字头的 (卷, 部) 按出现顺序)] → 并好的段 [{"page", "juan", "radical"}]"""
    found: list[tuple[int, Key]] = []
    for page, keys in pages:
        key = page_key(keys, found[-1][1] if found else None)
        if key is None or (found and found[-1][1] == key):
            continue
        found.append((page, key))
    segments: list[tuple[int, Key]] = []
    for n, (page, key) in enumerate(found):
        # 毛刺：只有这一页、前后两段相同——这一页的首字头在库里记在别处
        if 0 < n < len(found) - 1 and found[n - 1][1] == found[n + 1][1] and found[n + 1][0] - page <= 1:
            continue
        if segments and segments[-1][1] == key:  # 去掉毛刺后前后是同一段
            continue
        segments.append((page, key))
    return [{"page": page, "juan": juan, "radical": radical} for page, (juan, radical) in segments]


def fetch_pages(db: Path) -> list[tuple[int, list[Key]]]:
    """爬取库 → 每页自己带卷部信息的字头的 (卷, 部)，按页、页内顺序。卷部让 SQLite 取，不把整条记录读进来"""
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        rows = conn.execute(
            """SELECT pc.page, pc.ord,
                      json_extract(e.record_json, '$.juan'), json_extract(e.record_json, '$.radical')
               FROM page_chars pc JOIN entries e ON e.codepoint = pc.codepoint
               WHERE pc.char IS NOT NULL
               ORDER BY pc.page, pc.ord"""
        ).fetchall()
    finally:
        conn.close()
    pages: list[tuple[int, list[Key]]] = []
    for page, _ord, juan, radical in rows:
        juan, radical = clean_juan(juan), (str(radical).strip() if radical else "")
        if not juan or not radical:
            continue
        if not pages or pages[-1][0] != page:
            pages.append((page, []))
        pages[-1][1].append((juan, radical))
    return pages


def db_stamp(db: Path) -> dict:
    """库文件的大小、修改时间和两张表的行数——变了就重算"""
    stat = db.stat()
    conn = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        counts = [conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("entries", "page_chars")]
    finally:
        conn.close()
    return {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "entries": counts[0], "page_chars": counts[1]}


def valid_segments(value: object) -> bool:
    if not isinstance(value, list) or not value:
        return False
    last = 0
    for seg in value:
        if (not isinstance(seg, dict) or not isinstance(seg.get("page"), int) or seg["page"] <= last
                or not isinstance(seg.get("juan"), str) or not isinstance(seg.get("radical"), str)):
            return False
        last = seg["page"]
    return True


def load_cache(cache: Path, stamp: dict) -> list[dict] | None:
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("stamp") != stamp or not valid_segments(data.get("segments")):
        return None
    return data["segments"]


def save_cache(cache: Path, stamp: dict, segments: list[dict]) -> None:
    cache.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=cache.parent, prefix=cache.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"stamp": stamp, "segments": segments}, f, ensure_ascii=False)
        os.replace(tmp, cache)  # 两个请求同时算，后写的整份盖上
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def build(db: Path = paths.CRAWL_DB, cache: Path = CACHE, *, refresh: bool = False) -> tuple[list[dict], bool]:
    """（段, 是否来自缓存）"""
    stamp = db_stamp(db)
    if not refresh:
        cached = load_cache(cache, stamp)
        if cached is not None:
            return cached, True
    segments = segments_from_pages(fetch_pages(db))
    if not segments:
        raise RuntimeError(f"爬取库里没有带卷部的字头：{db}")
    try:
        save_cache(cache, stamp, segments)
    except OSError:
        pass  # 缓存写不进去不影响这次的结果
    return segments, False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=paths.CRAWL_DB, help="爬取库路径（默认 var/crawl/kangxi-crawl.sqlite3）")
    ap.add_argument("--cache", type=Path, default=CACHE, help="缓存文件（默认 var/crawl/kangxi-outline.json）")
    ap.add_argument("--refresh", action="store_true", help="不用缓存，重算")
    args = ap.parse_args()
    try:
        segments, cached = build(args.db, args.cache, refresh=args.refresh)
    except Exception as e:  # noqa: BLE001 —— 桥接给 HTTP 层
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1
    print(json.dumps({"ok": True, "cached": cached, "segments": segments}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
