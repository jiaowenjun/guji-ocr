// 所有 spec 共用的环境准备（vitest.config.ts 的 setupFiles），在每条测试之前跑
import { beforeEach } from "vitest";

// 从干净的 localStorage 起：校对页把「上次停的页」记在里面，不清的话上一条停在哪页、下一条就从那页开始
beforeEach(() => {
  try {
    if (typeof localStorage !== "undefined") localStorage.clear();
  } catch {
    /* 没有可用的存储 */
  }
});

// jsdom 没有画布：页缩略图拿到 null 就不画，省得每次挂载报一条 Not implemented
if (typeof HTMLCanvasElement !== "undefined") {
  Object.defineProperty(HTMLCanvasElement.prototype, "getContext", { configurable: true, value: () => null });
}
