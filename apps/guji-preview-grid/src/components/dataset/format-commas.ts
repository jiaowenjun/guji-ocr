// Generic normalization; comments are preserved and headings need no special case.
// 站点个别处把句读写作半角逗号（@2014 芮,無；原刻该处无字）；标准写法是全角 ，。
export function formatCommas(text: string): { text: string; count: number } {
  let count = 0;
  const out = text
    .split("\n")
    .map((line) => {
      if (/^\s*\/\//.test(line)) return line; // 整行注释
      const ci = line.indexOf("//");
      const head = ci >= 0 ? line.slice(0, ci) : line;
      const tail = ci >= 0 ? line.slice(ci) : "";
      const next = head.replace(/,/g, () => {
        count += 1;
        return "，";
      });
      return next + tail;
    })
    .join("\n");
  return { text: out, count };
}
