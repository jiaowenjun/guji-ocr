#!/usr/bin/env python3
"""康熙字典爬取数据的 SQLite 存储层：原始数据入库、字段级去重、页→字头索引。

设计（依据 docs/research/2026-11-12-kangxizidian-网站结构调研.md）：
- 文本类原始数据与解析结果存库：阅读页 HTML（含字头索引来源）、详情页
  原始 HTML、结构化记录 JSON；整页 JPG 等大二进制留在文件系统，库内只存
  绝对路径 + sha256 + 尺寸（避免数 GB BLOB，全书约 4GB 图）；
- 去重：pages 以页码、entries 以 Unicode 码位为主键；page_missing() 支持
  「缺什么补什么」的字段级增量抓取（如已有图缺 HTML 只补 HTML），
  二次运行对已有数据零网络请求；
- 采纳（adopt）：磁盘上已有的旧缓存（NNNN.html / NNNN.jpg / {码位}.json）
  可直接登记入库，不重新联网；
- 定论（entry_gaps）：缩略图列有此字头、详情端点却答「查無資料」的码位。
  记下后 coded_chars_missing_entries 不再把它算作缺，二次运行同样零网络；
  --force 重查拿到卡即删行；
- WAL + 每操作短连接，可被演示服务器多线程共用；
- fetch_log 记录每次动作（fetch/adopt/skip-db/update/no-data），可审计重复抓取。

被 scripts/fetch_kangxi_page.py、fetch_kangxi_entry.py、kangxi_crawl_demo.py 共用。
仅依赖标准库。
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
import sys
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths  # noqa: E402

DEFAULT_DB = paths.CRAWL_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (
  page                INTEGER PRIMARY KEY,   -- 站点页码 1-7738
  reading_html        TEXT,                  -- 阅读页原始 HTML（BOM 已剥）
  reading_sha256      TEXT,
  reading_fetched_at  TEXT,
  scan_url            TEXT,                  -- 整页原图直链（解析自阅读页或模板）
  scan_file           TEXT,                  -- 原图绝对路径（二进制不入库）
  scan_sha256         TEXT,
  scan_bytes          INTEGER,
  scan_width          INTEGER,
  scan_height         INTEGER,
  scan_fetched_at     TEXT
);
CREATE TABLE IF NOT EXISTS entries (
  codepoint  INTEGER PRIMARY KEY,            -- Unicode 码位整数
  sword      TEXT NOT NULL,                  -- 字头字符
  raw_html   TEXT,                           -- 详情页原始 HTML（采纳旧 JSON 时可能为空）
  html_sha256 TEXT,
  record_json TEXT NOT NULL,                 -- parse_detail 产出的结构化记录
  fetched_at  TEXT,
  source_url  TEXT
);
CREATE TABLE IF NOT EXISTS page_chars (      -- 页→字头索引（缩略图列解析）
  page      INTEGER NOT NULL,
  ord       INTEGER NOT NULL,                -- 列内出现顺序（阅读页自上而下）
  page_seq  INTEGER,                         -- 文件名第 2 段；未编码字与编码字可重复
  entry_no  TEXT,                            -- 全典字头流水号（4 段名第 3 段）
  k_code    TEXT,                            -- 站内 K 编号（…-K####.svg 形态）
  codepoint INTEGER,                         -- 可空：真·未编码字（含 2 段名 …-NN.svg）
  char      TEXT,
  svg       TEXT NOT NULL,                   -- 缩略图文件名（页内唯一）
  PRIMARY KEY (page, svg)
);
CREATE INDEX IF NOT EXISTS idx_page_chars_codepoint ON page_chars(codepoint);
-- pages／entries 的行带着整页 HTML：没有小索引时 COUNT(*) 要读遍全表（entries 表 621MB，一次约 4 秒），
-- 扫描期间连接持读锁、在回滚日志模式下挡住一切写入。三个小索引让 stats() 的每条计数都不碰正文：
-- 两个表达式索引只有 0／1 两种值（「正文非空」须写成 ``(x IS NOT NULL) IS 1`` 才会走它们，见 stats()）。
CREATE INDEX IF NOT EXISTS idx_pages_scan_sha ON pages(scan_sha256);
CREATE INDEX IF NOT EXISTS idx_pages_has_reading ON pages(reading_html IS NOT NULL);
CREATE INDEX IF NOT EXISTS idx_entries_has_raw_html ON entries(raw_html IS NOT NULL);
CREATE TABLE IF NOT EXISTS entry_gaps (     -- 站点查無資料的码位：缩略图列有此字头，详情库没有它的卡
  codepoint   INTEGER PRIMARY KEY,          -- Unicode 码位整数
  sword       TEXT NOT NULL,
  checked_at  TEXT NOT NULL,                -- 最近一次得到「查無資料」应答的时间
  body_sha256 TEXT NOT NULL                 -- 该应答正文的指纹
);
CREATE TABLE IF NOT EXISTS fetch_log (
  id     INTEGER PRIMARY KEY AUTOINCREMENT,
  at     TEXT NOT NULL,
  kind   TEXT NOT NULL,                      -- page / entry
  key    TEXT NOT NULL,
  action TEXT NOT NULL                       -- fetch / adopt / skip-db / update / no-data
);
"""

THUMB_PAIR_RE = re.compile(
    r"sword=&#x([0-9A-Fa-f]*)['\"][^>]*>\s*<img[^>]*?src=['\"]?([^'\"\s>]+\.svg)"
)


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _has_table(c: sqlite3.Connection, name: str) -> bool:
    """只读连接建不了表：加表之前建的旧库里没有它，读的一方按「还没有这类记录」处理。"""
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


# entry_gaps 还没建的旧库上，这条子句不能出现（见 _has_table）
_NOT_SITE_GAP = "AND NOT EXISTS (SELECT 1 FROM entry_gaps g WHERE g.codepoint = pc.codepoint)"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def parse_thumb_items(page_html: str) -> list[dict]:
    """解析阅读页缩略图列 → page_chars 行（字段与表一致，含未编码字）。

    依据调研第 3 节及实测补充：缩略图文件名有三种形态——
    4 段 {页}-{序}-{流水号}-{码位}.svg（主字头）、3 段 {页}-{序}-K####.svg、
    2 段 {页}-{序}.svg（后两类为未编码字，链接实体破损 &#x）；
    未编码字与编码字可能共用同一 page_seq，页内唯一键是 svg 文件名。
    缩略图目录按千位分桶（src 形如 ../kxzt/{N}000s/{文件名}.svg），
    svg 字段保留桶相对路径（如 1000s/1075-01-….svg）。
    """
    items = []
    for ord_, m in enumerate(THUMB_PAIR_RE.finditer(page_html)):
        hexcode = m.group(1)
        rel = re.sub(r"^(\.\./)+", "", m.group(2))  # ../kxzt/{桶}/{名}.svg
        if rel.startswith("kxzt/"):
            rel = rel[len("kxzt/"):]
        name = rel.split("/")[-1]
        stem = name[:-4].split("-") if name.endswith(".svg") else name.split("-")
        entry_no = stem[2] if len(stem) >= 3 else None
        k_code = entry_no if entry_no and entry_no.startswith("K") else None
        items.append({
            "page": int(stem[0]),
            "ord": ord_,
            "page_seq": int(stem[1]) if len(stem) >= 2 and stem[1].isdigit() else None,
            "entry_no": None if k_code else entry_no,
            "k_code": k_code,
            "codepoint": int(hexcode, 16) if hexcode else None,
            "char": chr(int(hexcode, 16)) if hexcode else None,
            "svg": rel,
        })
    return items


class KangxiStore:
    def __init__(self, db_path: Path | str = DEFAULT_DB, *, readonly: bool = False):
        self.db_path = Path(db_path)
        self.readonly = readonly
        # 查询接口不建库、不迁移；库缺失时由 mode=ro 明确报错。
        if readonly:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)
            c.execute("PRAGMA user_version = 2")

    @contextmanager
    def _conn(self):
        conn = (sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True)
                if self.readonly else sqlite3.connect(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- 审计 ----

    def log(self, kind: str, key, action: str) -> None:
        with self._conn() as c:
            c.execute(
                "INSERT INTO fetch_log (at, kind, key, action) VALUES (?,?,?,?)",
                (_now(), kind, str(key), action),
            )

    def stats(self) -> dict:
        """全库计数（抓取脚本每跑一次都会打印）。

        每条都走 SCHEMA 里的小索引，合计毫秒级。「正文非空」写成 ``(x IS NOT NULL) IS 1``：
        SQLite 把裸的 ``x IS NOT NULL`` 改写成列约束、不去匹配表达式索引，仍然回表读整张表
        （实测一次 stats() 10.5 秒，其间持读锁，校对页的加页抢不到写锁）。
        """
        with self._conn() as c:
            one = lambda sql: c.execute(sql).fetchone()[0]  # noqa: E731
            return {
                "pages_total": one("SELECT COUNT(*) FROM pages"),
                "pages_with_scan": one("SELECT COUNT(*) FROM pages WHERE scan_sha256 IS NOT NULL"),
                "pages_with_reading": one("SELECT COUNT(*) FROM pages WHERE (reading_html IS NOT NULL) IS 1"),
                "entries_total": one("SELECT COUNT(*) FROM entries"),
                "entries_with_raw_html": one("SELECT COUNT(*) FROM entries WHERE (raw_html IS NOT NULL) IS 1"),
                "page_chars_total": one("SELECT COUNT(*) FROM page_chars"),
                "page_chars_unencoded": one("SELECT COUNT(*) FROM page_chars WHERE codepoint IS NULL"),
            }

    # ---- pages ----

    def get_page(self, page: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM pages WHERE page=?", (page,)).fetchone()
            return dict(row) if row else None

    def page_rows(self) -> list[dict]:
        """全部页的采集/预取状态汇总（单连接批量，供预取调试视图一次拉取）。

        每行：page / has_reading / scan_sha256 / scan_file / chars_n / entries_missing_n。
        entries_missing_n 只计有码位而无详情者（与 coded_chars_missing_entries 同口径）；
        站点查無資料的（entry_gaps）是定论，不计。
        """
        with self._conn() as c:
            not_gap = _NOT_SITE_GAP if _has_table(c, "entry_gaps") else ""
            rows = c.execute(
                f"""SELECT p.page,
                          p.reading_html IS NOT NULL AS has_reading,
                          p.scan_sha256, p.scan_file,
                          (SELECT COUNT(*) FROM page_chars pc WHERE pc.page = p.page) AS chars_n,
                          (SELECT COUNT(*) FROM page_chars pc WHERE pc.page = p.page
                             AND pc.codepoint IS NOT NULL
                             AND NOT EXISTS (SELECT 1 FROM entries e
                                             WHERE e.codepoint = pc.codepoint)
                             {not_gap}) AS entries_missing_n
                   FROM pages p ORDER BY p.page"""
            ).fetchall()
        return [dict(r) for r in rows]

    def next_missing_page(self, start: int = 1, total: int = 7738) -> int | None:
        """最小的未完成页（缺阅读页 HTML 或原图）；全部完成返回 None。"""
        with self._conn() as c:
            row = c.execute(
                """WITH RECURSIVE seq(x) AS (SELECT ? UNION ALL SELECT x+1 FROM seq WHERE x < ?)
                   SELECT MIN(x) FROM seq WHERE NOT EXISTS (
                     SELECT 1 FROM pages
                     WHERE page=x AND reading_html IS NOT NULL AND scan_sha256 IS NOT NULL)""",
                (start, total),
            ).fetchone()
        return row[0] if row else None

    def random_missing_page(self, start: int = 1, total: int = 7738,
                            rng: random.Random | None = None) -> int | None:
        """均匀随机返回一个未完成页；全部完成返回 None。

        与 next_missing_page 同一完成判据（缺阅读页或原图即未完成）；
        随机化只为分散抓取顺序，断点续抓语义不变（重启后从不完整集合重抽）。
        """
        with self._conn() as c:
            rows = c.execute(
                """WITH RECURSIVE seq(x) AS (SELECT ? UNION ALL SELECT x+1 FROM seq WHERE x < ?)
                   SELECT x FROM seq WHERE NOT EXISTS (
                     SELECT 1 FROM pages
                     WHERE page=x AND reading_html IS NOT NULL AND scan_sha256 IS NOT NULL)""",
                (start, total),
            ).fetchall()
        if not rows:
            return None
        return (rng or random).choice([r[0] for r in rows])

    def coded_chars_missing_entries(self, page: int) -> list[str]:
        """该页有码位、但 entries 表尚无详情的字头（增量抓详情用）。

        站点已答「查無資料」的（entry_gaps）不算缺：那是查过的定论，再问也不会有卡。"""
        with self._conn() as c:
            not_gap = _NOT_SITE_GAP if _has_table(c, "entry_gaps") else ""
            rows = c.execute(
                f"""SELECT pc.char FROM page_chars pc
                   WHERE pc.page=? AND pc.codepoint IS NOT NULL
                     AND NOT EXISTS (SELECT 1 FROM entries e WHERE e.codepoint=pc.codepoint)
                     {not_gap}
                   ORDER BY pc.ord""",
                (page,),
            ).fetchall()
        return [r[0] for r in rows]

    def page_missing(self, page: int, parts=("scan",)) -> set[str]:
        """返回 page 行缺失的部分 ⊆ {'scan', 'reading'}；行不存在则返回 parts 全集。"""
        row = self.get_page(page)
        if row is None:
            return set(parts)
        missing = set()
        if "scan" in parts and not (row.get("scan_sha256") and row.get("scan_file")):
            missing.add("scan")
        if "reading" in parts and not row.get("reading_html"):
            missing.add("reading")
        return missing

    def save_reading(self, page: int, html_bytes: bytes) -> None:
        with self._conn() as c:
            c.execute(
                """INSERT INTO pages (page, reading_html, reading_sha256, reading_fetched_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(page) DO UPDATE SET
                     reading_html=excluded.reading_html,
                     reading_sha256=excluded.reading_sha256,
                     reading_fetched_at=excluded.reading_fetched_at""",
                (page, html_bytes.decode("utf-8-sig", "replace"), sha256_of(html_bytes), _now()),
            )

    def save_scan(self, page: int, jpg_bytes: bytes, file: Path, url: str | None = None,
                  dims: tuple[int, int] | None = None, action: str = "fetch") -> None:
        with self._conn() as c:
            c.execute(
                """INSERT INTO pages (page, scan_url, scan_file, scan_sha256,
                                      scan_bytes, scan_width, scan_height, scan_fetched_at)
                   VALUES (?,?,?,?,?,?,?,?)
                   ON CONFLICT(page) DO UPDATE SET
                     scan_url=COALESCE(excluded.scan_url, scan_url),
                     scan_file=excluded.scan_file,
                     scan_sha256=excluded.scan_sha256,
                     scan_bytes=excluded.scan_bytes,
                     scan_width=excluded.scan_width,
                     scan_height=excluded.scan_height,
                     scan_fetched_at=excluded.scan_fetched_at""",
                (page, url, str(file), sha256_of(jpg_bytes), len(jpg_bytes),
                 dims[0] if dims else None, dims[1] if dims else None, _now()),
            )
        self.log("page", page, action)

    def adopt_scan(self, page: int, file: Path, url: str | None = None,
                   dims: tuple[int, int] | None = None) -> bool:
        """把磁盘上已有的有效原图登记入库（不联网）。"""
        data = file.read_bytes()
        self.save_scan(page, data, file, url, dims, action="adopt")
        return True

    # ---- page_chars ----

    def save_page_chars(self, page: int, items: list[dict]) -> int:
        with self._conn() as c:
            c.execute("DELETE FROM page_chars WHERE page=?", (page,))
            c.executemany(
                """INSERT INTO page_chars
                   (page, ord, page_seq, entry_no, k_code, codepoint, char, svg)
                   VALUES (:page,:ord,:page_seq,:entry_no,:k_code,:codepoint,:char,:svg)""",
                items,
            )
        return len(items)

    def glyph_paths(self, codepoints: list[int]) -> list[dict]:
        """按码位取本地缩略图候选，优先全典首见位置。"""
        if not codepoints:
            return []
        with self._conn() as c:
            return [dict(row) for row in c.execute(
                f"SELECT codepoint, svg FROM page_chars WHERE codepoint IN ({','.join('?' for _ in codepoints)}) ORDER BY page, ord",
                codepoints,
            )]

    def get_page_chars(self, page: int) -> list[dict]:
        with self._conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM page_chars WHERE page=? ORDER BY ord", (page,))]

    def list_pages(self, limit: int = 60, offset: int = 0) -> tuple[int, list[dict]]:
        """已完成页（阅读页+原图齐备）分页列表，按页码排序；返回 (总数, 行)。"""
        with self._conn() as c:
            total = c.execute(
                "SELECT COUNT(*) FROM pages WHERE reading_html IS NOT NULL AND scan_sha256 IS NOT NULL"
            ).fetchone()[0]
            rows = c.execute(
                """SELECT p.page, p.scan_bytes, p.scan_width, p.scan_height,
                          p.scan_fetched_at,
                          (SELECT COUNT(*) FROM page_chars pc WHERE pc.page = p.page) AS chars,
                          (SELECT COUNT(*) FROM page_chars pc
                            WHERE pc.page = p.page AND pc.codepoint IS NOT NULL) AS coded
                   FROM pages p
                   WHERE p.reading_html IS NOT NULL AND p.scan_sha256 IS NOT NULL
                   ORDER BY p.page LIMIT ? OFFSET ?""",
                (limit, offset),
            ).fetchall()
        return total, [dict(r) for r in rows]

    # ---- entries ----

    def get_entry(self, codepoint: int) -> dict | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM entries WHERE codepoint=?", (codepoint,)).fetchone()
            return dict(row) if row else None

    def get_entry_by_char(self, char: str) -> dict | None:
        return self.get_entry(ord(char)) if len(char) == 1 else None

    def save_entry(self, sword: str, record: dict, raw_html: str | None = None,
                   source_url: str | None = None, action: str = "fetch") -> None:
        codepoint = ord(sword)
        record = dict(record)
        record.pop("trace", None)  # 演示轨迹不入库
        with self._conn() as c:
            c.execute(
                """INSERT INTO entries (codepoint, sword, raw_html, html_sha256,
                                        record_json, fetched_at, source_url)
                   VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(codepoint) DO UPDATE SET
                     sword=excluded.sword,
                     raw_html=COALESCE(excluded.raw_html, raw_html),
                     html_sha256=COALESCE(excluded.html_sha256, html_sha256),
                     record_json=excluded.record_json,
                     fetched_at=excluded.fetched_at,
                     source_url=COALESCE(excluded.source_url, source_url)""",
                (codepoint, sword, raw_html,
                 sha256_of(raw_html.encode("utf-8")) if raw_html else None,
                 json.dumps(record, ensure_ascii=False), _now(), source_url),
            )
        self.log("entry", f"U+{codepoint:04X}", action)

    def adopt_entry_json(self, path: Path) -> str | None:
        """把磁盘上旧爬取器产出的 {码位}.json 登记入库（不联网）。

        返回采纳的字头；无 record/text 的损坏文件返回 None。
        """
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            sword = record.get("sword")
            if not sword or not record.get("text_paragraphs"):
                return None
            self.save_entry(sword, record, action="adopt")
            return sword
        except (OSError, json.JSONDecodeError, KeyError, TypeError):
            return None

    # ---- entry_gaps：站点查無資料的定论 ----
    # 「缺」与「定论」互为补集：查到卡的码位（entries 里有行）不再算定论，哪怕旧行还没清

    def get_entry_gap(self, codepoint: int) -> dict | None:
        """该码位是否已查明「站点查無資料」；是则返回行（sword／checked_at／body_sha256）。"""
        with self._conn() as c:
            if not _has_table(c, "entry_gaps"):
                return None
            row = c.execute(
                """SELECT g.* FROM entry_gaps g
                   WHERE g.codepoint=? AND NOT EXISTS (SELECT 1 FROM entries e WHERE e.codepoint=g.codepoint)""",
                (codepoint,),
            ).fetchone()
            return dict(row) if row else None

    def entry_gaps(self, codepoints: list[int]) -> dict[int, dict]:
        """给定码位里已查明「站点查無資料」的那些：{码位: 行}。"""
        codepoints = [cp for cp in codepoints if cp is not None]
        if not codepoints:
            return {}
        with self._conn() as c:
            if not _has_table(c, "entry_gaps"):
                return {}
            rows = c.execute(
                f"""SELECT g.* FROM entry_gaps g
                   WHERE g.codepoint IN ({','.join('?' * len(codepoints))})
                     AND NOT EXISTS (SELECT 1 FROM entries e WHERE e.codepoint=g.codepoint)""",
                codepoints,
            ).fetchall()
        return {row["codepoint"]: dict(row) for row in rows}

    def save_entry_gap(self, sword: str, body: bytes) -> None:
        """记下定论：详情端点对 sword 答的是「查無資料」（body＝那条应答的正文）。"""
        codepoint = ord(sword)
        with self._conn() as c:
            c.execute(
                """INSERT INTO entry_gaps (codepoint, sword, checked_at, body_sha256) VALUES (?,?,?,?)
                   ON CONFLICT(codepoint) DO UPDATE SET
                     sword=excluded.sword,
                     checked_at=excluded.checked_at,
                     body_sha256=excluded.body_sha256""",
                (codepoint, sword, _now(), sha256_of(body)),
            )
        self.log("entry", f"U+{codepoint:04X}", "no-data")

    def clear_entry_gap(self, codepoint: int) -> None:
        """--force 重查拿到了卡：定论作废。"""
        with self._conn() as c:
            c.execute("DELETE FROM entry_gaps WHERE codepoint=?", (codepoint,))


if __name__ == "__main__":  # 简易检查：python3 kangxi_store.py [db]
    import sys

    store = KangxiStore(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_DB)
    print(json.dumps(store.stats(), ensure_ascii=False, indent=2))
