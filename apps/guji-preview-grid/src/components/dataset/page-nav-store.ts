// 校对页跨会话的位置：上次停在哪页、显式跳转离开过的页（最近位置）。存 localStorage，按数据集 id 分键。
// 只管读写与整理，不碰 React；读不出、写不进去都当没有，翻页照常。

/** 最近位置最多留几页 */
export const RECENT_MAX = 8;

const PREFIX = "guji-page-nav:";

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null; // 被禁用或无权访问
  }
}

/** 上次停的页码；没记过或记坏了返回 null */
export function readLastPage(scope: string): number | null {
  const raw = storage()?.getItem(`${PREFIX}last:${scope}`);
  const page = raw ? Number(raw) : NaN;
  return Number.isSafeInteger(page) && page > 0 ? page : null;
}

export function writeLastPage(scope: string, page: number): void {
  try {
    storage()?.setItem(`${PREFIX}last:${scope}`, String(page));
  } catch {
    /* 写不进去只是下次不记得 */
  }
}

/** 最近位置，最近的在前；没记过或记坏了当空 */
export function readRecent(scope: string): number[] {
  try {
    return parseRecent(JSON.parse(storage()?.getItem(`${PREFIX}recent:${scope}`) ?? "[]"));
  } catch {
    return [];
  }
}

export function writeRecent(scope: string, pages: readonly number[]): void {
  try {
    storage()?.setItem(`${PREFIX}recent:${scope}`, JSON.stringify(pages));
  } catch {
    /* 同上 */
  }
}

/** 存下来那份的核对：只留正整数，重复的留最靠前的，截到 RECENT_MAX */
export function parseRecent(value: unknown): number[] {
  if (!Array.isArray(value)) return [];
  const pages: number[] = [];
  for (const v of value) {
    if (typeof v !== "number" || !Number.isSafeInteger(v) || v <= 0 || pages.includes(v)) continue;
    pages.push(v);
    if (pages.length === RECENT_MAX) break;
  }
  return pages;
}

/** 离开一页时记下它：放到最前，以前记过的只留这一次 */
export function remember(pages: readonly number[], page: number): number[] {
  return [page, ...pages.filter((p) => p !== page)].slice(0, RECENT_MAX);
}
