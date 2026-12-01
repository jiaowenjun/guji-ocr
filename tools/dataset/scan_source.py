"""Resolve proofreading images without changing historical site-pixel datasets.

Shared by the image HTTP endpoint and scan_grid. A plain spread keeps the site image
only for the face its one original file does not hold (kangxi_page_map.PLAIN_HALF);
that file is never served in place of the other face.
"""

from functools import lru_cache
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import paths
from crawl.kangxi_page_map import build_spreads, ORIGINAL_DIR, SITE_TOTAL, plain_half

MANIFEST = paths.GOLD_DIR / "manifest.json"


@lru_cache(maxsize=1)
def original_spreads():
    try:
        spreads = build_spreads()
    except (OSError, SystemExit) as error:
        raise ValueError(f"无法读取原始扫描图目录：{ORIGINAL_DIR}") from error
    if len(spreads) * 2 != SITE_TOTAL:
        raise ValueError("原始扫描图开数不完整，不能安全映射页号")
    return spreads


def resolve_source(page, manifest_path=MANIFEST, source="original", *, allow_unlisted=False):
    if type(page) is not int or not 1 <= page <= SITE_TOTAL:
        raise ValueError("扫描图页码无效")
    if source not in ("site", "original"):
        raise ValueError("扫描图来源无效")
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = next((e for e in manifest["pages"] if e["page"] == page), None)
    if entry is None and not allow_unlisted:
        raise ValueError(f"页码不在数据集内：{page}")
    directory = (manifest_path.parent / manifest["images_dir"]).resolve()
    image = (directory / (entry["image"] if entry else f"{page:04d}.jpg")).resolve()
    if not image.is_relative_to(directory):
        raise ValueError("扫描图路径不在数据集内")
    actual, reason = source, None
    if source == "original":
        spread = original_spreads()[(page - 1) // 2]
        half = "R" if page % 2 else "L"
        if spread["kind"] == "plain":
            if plain_half(spread["vol"], spread["page"]) == half:
                image = spread["plain"]
            else:  # 本地单图不是这一面（或哪一面没核过）：保留站点图，不拿对面顶替
                actual, reason = "site", "plain-spread"
        else:
            image = spread[half]
            if image is None:
                raise ValueError(f"原始扫描图缺少第 {page} 页对应的半页")
    if not image.is_file():
        raise ValueError(f"扫描图不存在：第 {page} 页")
    return image, {"requested": source, "kind": actual, "fallback_reason": reason}


if __name__ == "__main__":
    try:
        image, source = resolve_source(int(sys.argv[1]))
        print(json.dumps({"ok": True, "path": str(image), "source": source}))
    except (ValueError, OSError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
