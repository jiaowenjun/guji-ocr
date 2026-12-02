// 只管测试；vite.config.ts 原样沿用（开发服务不受这个文件影响）。所有 spec 共用的环境准备见 test/setup.ts
import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config.ts";

export default mergeConfig(viteConfig, defineConfig({
  test: {
    setupFiles: ["./test/setup.ts"],
  },
}));
