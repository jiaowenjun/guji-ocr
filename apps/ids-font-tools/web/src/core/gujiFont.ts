/**
 * guji 小字字体三平面 TTF 的 @font-face 惰性加载。
 *
 * 字形库 glyphs.json 只含高频 3000 字；收录但未提取的字形（如 U+27BAD 𧮭）
 * 由浏览器直接渲染原字体——unicode-range 命中才下载对应平面 TTF（本地
 * 16–37 MB，一次后由浏览器缓存），真字形、零提取。
 *
 * 三平面 cmap 在 BMP 有零星重叠（见 gujiRanges）：按 f → 2 → 0 顺序注册
 * （同族后注册者优先），使重叠区段由 plane0 胜出，与 tools/extract_glyphs.py
 * 的 0→2→f 提取路由一致。
 */
import { GUJI_PLANES } from './gujiRanges'

export const GUJI_FAMILY = 'Guji-Web'
/** 渲染 spans 的 font-family 栈：guji 小字三平面优先，系统字体兜底 */
export const GUJI_STACK =
  `'${GUJI_FAMILY}', 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', sans-serif`

let registered = false

/** 注册三平面 FontFace（幂等；不主动 load，靠 unicode-range 按需触发下载） */
export function registerGujiFonts(): void {
  if (registered || typeof document === 'undefined') return
  registered = true
  for (const p of [...GUJI_PLANES].reverse()) {
    document.fonts.add(
      new FontFace(GUJI_FAMILY, `url(${import.meta.env.BASE_URL}fonts/${p.file})`, {
        unicodeRange: p.ranges,
        display: 'swap',
      }),
    )
  }
}

/** 触发覆盖 ch 的平面加载（就绪后文本自动换用真字形；失败静默保持系统兜底） */
export function preloadGuji(ch: string): void {
  registerGujiFonts()
  document.fonts.load(`1em ${GUJI_FAMILY}`, ch).catch(() => undefined)
}

let rangeCache: [number, number][] | null = null

/** ch 是否落在三平面 Web 字体的 unicode-range 登记区段内（仅 CJK 区段；区外字符实际由系统字体渲染） */
export function webFontCovers(ch: string): boolean {
  if (!rangeCache) {
    const ranges: [number, number][] = []
    for (const p of GUJI_PLANES) {
      for (const tok of p.ranges.split(',')) {
        const m = tok.trim().match(/^U\+([0-9A-F]+)(?:-([0-9A-F]+))?$/)!
        ranges.push([parseInt(m[1], 16), parseInt(m[2] ?? m[1], 16)])
      }
    }
    rangeCache = ranges
  }
  const cp = ch.codePointAt(0)!
  return rangeCache.some(([lo, hi]) => cp >= lo && cp <= hi)
}
