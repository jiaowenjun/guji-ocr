// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { leafNumber } from "../src/components/dataset/register-info";

describe("书脑页码的普通数字写法（与 register_info.py 的 cn 一致）", () => {
  it.each([
    [1, "一"], [8, "八"], [10, "十"], [11, "十一"], [19, "十九"], [20, "二十"], [21, "二十一"], [30, "三十"],
    [86, "八十六"], [99, "九十九"], [100, "一百"], [101, "一百零一"], [105, "一百零五"], [110, "一百一十"],
    [115, "一百一十五"], [200, "二百"], [205, "二百零五"], [210, "二百一十"], [321, "三百二十一"], [999, "九百九十九"],
    [1005, "一千零五"], [1010, "一千零十"], [1100, "一千一百"],
  ])("%i → %s", (n, text) => {
    expect(leafNumber(n)).toBe(text);
  });

  it("超出范围报错", () => {
    expect(() => leafNumber(0.5)).toThrow();
    expect(() => leafNumber(-1)).toThrow();
    expect(() => leafNumber(10000)).toThrow();
  });
});
