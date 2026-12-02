import type { BookLayout } from "../../ir/layout-config";
// Normalize spacing, misplace stars, circles, punctuation, <U+xxxx> notation and 〔〕 book brackets, then canonicalize without changing size boundaries.
import { formatSpaces } from "@/components/dataset/format-spaces";
import { formatStars } from "@/components/dataset/format-stars";
import { formatCircles } from "@/components/dataset/format-circles";
import { formatDots } from "@/components/dataset/format-dots";
import { formatBrackets } from "@/components/dataset/format-brackets";
import { formatCodepoints } from "@/components/dataset/format-codepoints";
import { formatGj } from "@/parser/split-line";

export function formatDocument(text: string, book?: BookLayout): {
  text: string;
  spaces: number;
  stars: number;
  circles: number;
  dots: number;
  brackets: number;
  codepoints: number;
} {
  // 转写先行：真实字符须在折行归一前进入字符流（如 0504 的 *本作<U+E708>。）。
  const codepoints = formatCodepoints(text);
  const spaces = formatSpaces(codepoints.text);
  // 行内归一在折行之前：折行按原写法逐格落笔，*。 不先换位就会原样折进行尾
  const stars = formatStars(spaces.text);
  const circles = formatCircles(stars.text);
  const dots = formatDots(circles.text);
  const brackets = formatBrackets(dots.text);
  return {
    text: formatGj(brackets.text, book),
    spaces: spaces.count,
    stars: stars.count,
    circles: circles.count,
    dots: dots.count,
    brackets: brackets.count,
    codepoints: codepoints.count,
  };
}
