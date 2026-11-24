// Generic normalization; comments are preserved and headings need no special case.
// 站点转录把黑框标签写作 〔註〕〔疏〕〔徐曰〕（与 【】 同义，词法上一视同仁）；标准写法是 【註】。
export function formatBrackets(text: string): { text: string; count: number } {
  let open = 0, close = 0;
  const out = text
    .split("\n")
    .map((line) => {
      if (/^\s*\/\//.test(line)) return line; // 整行注释
      const ci = line.indexOf("//");
      const head = ci >= 0 ? line.slice(0, ci) : line;
      const tail = ci >= 0 ? line.slice(ci) : "";
      const next = head.replace(/[〔〕]/g, (m) => {
        if (m === "〔") open += 1;
        else close += 1;
        return m === "〔" ? "【" : "】";
      });
      return next + tail;
    })
    .join("\n");
  // 一对括号计一处；跨页续框的孤儿闭括号没有配对的开括号，各计一处
  return { text: out, count: Math.max(open, close) };
}
