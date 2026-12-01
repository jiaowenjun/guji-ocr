// 数据集清单里的一页：条目字段、页标签、文件名与页码范围。校对页各处共用，纯数据。

/** 页标签：草稿 / 初校 / 精校（存于 manifest.json） */
export type PageStatus = "draft" | "first" | "final";

export interface PageEntry {
  page: number;
  image: string;
  gj: string;
  width: number;
  height: number;
  status?: PageStatus;
}

/** 清单接口（dataset-index）的返回；加页的响应里也捎带一份 */
export interface DatasetIndexData {
  source?: string;
  config?: unknown;
  pages: PageEntry[];
}

/** 页标签的展示次序 */
export const PAGE_STATUSES: readonly PageStatus[] = ["draft", "first", "final"];

/** 页标签：内部值 ↔ 中文名与圆点色 */
export const STATUS_META: Record<PageStatus, { label: string; dot: string }> = {
  draft: { label: "草稿", dot: "bg-muted-foreground" },
  first: { label: "初校", dot: "bg-amber-500" },
  final: { label: "精校", dot: "bg-emerald-500" },
};

/** 清单里没写标签的页按初校算 */
export const statusOf = (entry: Pick<PageEntry, "status"> | undefined): PageStatus => entry?.status ?? "first";

/** 页码 → 文件名主干（0001） */
export const stem = (page: number) => String(page).padStart(4, "0");

/** 康熙字典的最后一页：加页封顶 */
export const LAST_PAGE = 7738;

export const isValidPage = (n: number) => Number.isInteger(n) && n >= 1 && n <= LAST_PAGE;

/** 直接添加的下一页：清单最大页 +1，封顶 LAST_PAGE；空清单从 @313 起 */
export const nextPageOf = (index: readonly PageEntry[] | null) =>
  Math.min(LAST_PAGE, (index?.[index.length - 1]?.page ?? 312) + 1);
