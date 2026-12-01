import type { CSSProperties, ReactNode } from "react";
import type { LayoutDiagnostic } from "@/ir/layout-diagnostics";
import "./page-paper.css";

/** 书脑（鱼尾栏）：页面边缘到内容框之间的那一条，与内容框之间不留空、共用内容框的竖边线。
 *  上、下两条细横线把栏框出来，栏里靠上写书名、中部画鱼尾（上横线、黑鱼尾、斜线）、鱼尾以下是下半格
 *  （卷名、部首、余画、页码，原书只在偶数页印）。尺寸都是显示像素 */
export interface PageRegister {
  /** 栏宽（固定为一个小列列宽）。书脑那一侧的纸边比它窄时，伸出页面边缘的部分裁掉（原图的书脑也是被
   *  页面边缘切掉的），鱼尾仍按整个栏宽画 */
  width: number;
  /** 书名：竖排、每字一格，字心正对页面边缘，朝内容框的半边露出、另半边在页面之外被裁掉 */
  title: string;
  /** 鱼尾上横线在栏高的哪一处（0 是顶、1 是底） */
  at: number;
  /** 上横线到黑鱼尾顶边 */
  lead: number;
  /** 黑鱼尾贴细竖线一侧的高、贴页面边缘一侧的高（底边是斜的） */
  tall: number;
  short: number;
  /** 斜线在黑鱼尾斜底边下方多远（与斜底边平行） */
  tail: number;
  /** 下半格占栏高的多少（从鱼尾斜线之下到页码线）。原书页码线在细顶线到细底线之间 78.7% 处，鱼尾斜线
   *  底约在 25% 处，所以是 0.537 */
  lowerHeight: number;
  /** 下半格的文字；缺省只画页码线、格内留白（奇数页原书就不印文字） */
  lower?: PageRegisterLower;
}

/** 书脑下半格：鱼尾以下自上而下是卷名、部首、余画、页码，页码下面一条细横线。卷首总目页只有卷名和
 *  页码；只有部首自身的叶没有余画。文字竖排，每字一格 */
export interface PageRegisterLower {
  /** 卷名，如「子集中」 */
  juan: string;
  /** 部名，文本写法（如「𡯁部」）；总目页没有 */
  radical: string | null;
  /** 余画写法（如「十九畫至二十四畫」） */
  strokes: string | null;
  /** 余画靠的是页上待确定的圈注预览：画成待确定样式，确认后回到正常 */
  strokesPending?: boolean;
  /** 页码（卷内叶号）的普通数字写法，如「七十一」 */
  leaf: string | null;
}

/** 版框粗线：原图边栏的外框（四周双线里粗的那一道），三条边——上、下两条横线通到页面边缘，
 *  竖线在书脑对侧；书脑（鱼尾栏）那一侧就是页面边缘，不画粗线。尺寸都是显示像素 */
export interface PagePaperFrame {
  /** 线宽 */
  thickness: number;
  /** 粗线内侧到内容框的留白（原图里这一道是内细线） */
  gap: number;
  /** 竖线在哪一侧（书脑在另一侧） */
  side: "left" | "right";
  /** 书脑里的线框和鱼尾；缺省书脑只留白 */
  register?: PageRegister;
}

export interface PagePaperLayout {
  width: number;
  minHeight: number;
  padding: { top: number; left: number; right: number };
  background?: string;
  unit: number;
  unitV: number;
  /** 内容框外的版框粗线；缺省不画（没有原图可比对的场合） */
  frame?: PagePaperFrame;
}

/** 纸张负责页码、背景、边距和缩放变量；内部矩阵只负责版框与字格。 */
export function PagePaper({ pageNo, diagnostics, layout, children }: {
  pageNo: number;
  diagnostics: LayoutDiagnostic[];
  layout?: PagePaperLayout;
  children: ReactNode;
}) {
  const warnings = diagnostics.filter((d) => d.severity !== "info");
  const frame = layout?.frame;
  const register = frame?.register;
  // 书脑那一侧的纸边：栏比它宽时，多出的部分在页面边缘之外
  const registerEdge = layout && frame ? (frame.side === "right" ? layout.padding.left : layout.padding.right) : 0;
  return (
    <div
      data-paper
      className="page-paper"
      style={layout ? {
        width: layout.width,
        minHeight: layout.minHeight,
        paddingTop: layout.padding.top,
        paddingLeft: layout.padding.left,
        paddingRight: layout.padding.right,
        background: layout.background,
        "--guji-unit": `${layout.unit}px`,
        "--guji-unit-v": `${layout.unitV}px`,
      } as CSSProperties : undefined}
    >
      <div className="page-title" title={warnings.map((d) => d.message).join("；") || undefined}>
        {pageNo}{warnings.length > 0 && <span className="m-layout-warning" aria-label="版式需核对"> ⚠</span>}
      </div>
      {/* 粗框按内容框的边缘定位，所以内容框外再套一层：纸张有最小高度、会被撑高，底边不能按纸张底边算 */}
      <div className="page-body">
        {children}
        {register && frame ? (
          <div
            className="page-register"
            data-register-side={frame.side === "right" ? "left" : "right"}
            aria-hidden="true"
            style={{
              "--guji-register-width": `${Math.min(register.width, registerEdge)}px`,
            } as CSSProperties}
          >
            {/* 鱼尾：坐标用显示像素当单位（元素与 viewBox 同大），锚在贴内容框的一侧、按整个栏宽画。
                黑鱼尾贴细竖线一侧高（tall）、贴页面边缘一侧矮（short），斜线与斜底边平行；
                画的是书脑在左的样子，书脑在右时整幅左右翻转（css） */}
            <svg
              className="page-fishtail"
              viewBox={`0 0 ${register.width} ${register.lead + register.tall + register.tail + 1}`}
              width={register.width}
              height={register.lead + register.tall + register.tail + 1}
              style={{ top: `${register.at * 100}%`, "--guji-register-width": `${register.width}px` } as CSSProperties}
              focusable="false"
            >
              <line x1={0} y1={0.5} x2={register.width} y2={0.5} />
              <polygon points={`0,${register.lead} ${register.width},${register.lead} ${register.width},${register.lead + register.tall} 0,${register.lead + register.short}`} />
              <line x1={0} y1={register.lead + register.short + register.tail + 0.5} x2={register.width} y2={register.lead + register.tall + register.tail + 0.5} />
            </svg>
            {/* 书名：每字一格、从细顶线下面排起。字格有整个列宽，一半在页面边缘之外，由栏裁掉 */}
            <div className="page-register-title" style={{ "--guji-register-width": `${register.width}px` } as CSSProperties}>
              {[...register.title].map((ch, i) => <span key={i}>{ch}</span>)}
            </div>
            {/* 页码线：下半格的底边，奇偶页都画——原书奇数页下半格没有文字，线还在 */}
            {register.lower ? null : (
              <div
                className="page-register-rule"
                style={{ top: `calc(${register.at * 100}% + ${register.lead + register.tall + register.tail + 1}px + ${register.lowerHeight * 100}%)` }}
              />
            )}
            {register.lower ? (
              <>
              <div
                className="page-register-lower"
                data-mulu={register.lower.radical === null ? "" : undefined}
                // 从鱼尾斜线之下起，高度固定为栏高的 53.7%（原书页码线的位置），四行 space-between 分布
                style={{ top: `calc(${register.at * 100}% + ${register.lead + register.tall + register.tail + 1}px)`, height: `${register.lowerHeight * 100}%` }}
              >
                <RegisterLine kind="juan" width={register.width} text={register.lower.juan} />
                {register.lower.radical !== null ? <RegisterLine kind="radical" width={register.width} text={register.lower.radical} /> : null}
                {register.lower.strokes !== null ? (
                  <RegisterLine kind="strokes" width={register.width} text={register.lower.strokes} pending={register.lower.strokesPending === true} />
                ) : null}
                {register.lower.leaf !== null ? <RegisterLine kind="leaf" width={register.width} text={register.lower.leaf} /> : null}
              </div>
              {register.lower.leaf !== null ? (
                <div
                  className="page-register-rule"
                  style={{ top: `calc(${register.at * 100}% + ${register.lead + register.tall + register.tail + 1}px + ${register.lowerHeight * 100}%)` }}
                />
              ) : null}
              </>
            ) : null}
          </div>
        ) : null}
        {frame && layout ? (
          <div
            className="page-frame"
            data-frame-side={frame.side}
            aria-hidden="true"
            style={{
              "--guji-frame-line": `${frame.thickness}px`,
              "--guji-frame-gap": `${frame.gap}px`,
              // 两条横线一直画到页面边缘：书脑那一侧的纸边有多宽就伸多宽
              "--guji-frame-edge": `${frame.side === "right" ? layout.padding.left : layout.padding.right}px`,
            } as CSSProperties}
          />
        ) : null}
      </div>
    </div>
  );
}

/** 页码几个字就压多扁：一个字不压，两个字略扁，三个字以上像带圈的合字那样压紧 */
function leafSquash(count: number): number {
  return count <= 1 ? 1 : count === 2 ? 0.8 : 0.6;
}

/** 余画超过这么多字（如「十六畫至二十一畫」）就排紧凑些 */
const COMPACT_STROKES_CHARS = 7;
/** 紧凑排时每字的格高：先只缩字距、不压扁字形，最小到 0.62 个列宽（字形本身约 0.63）；
 *  整行以 5.2 个列宽为目标，字数再多也不到这个数就压到最小格高 */
const COMPACT_PITCH_MIN = 0.62;
const COMPACT_LINE_TARGET = 5.2;

/** 一行里每个字的格高与压扁比（都以栏宽为单位）：普通行格高 0.8、不压；页码按字数压扁、格高跟着压；
 *  长余画先缩字距（0.8 → 不低于 0.62），字数多到最小格高还放不下整行目标时再略压 */
function lineMetrics(kind: string, count: number): { pitch: number; squash: number } {
  if (kind === "leaf") {
    const squash = leafSquash(count);
    return { pitch: 0.7 * squash, squash };
  }
  if (kind === "strokes" && count > COMPACT_STROKES_CHARS) {
    const squash = count * COMPACT_PITCH_MIN > 6.4 ? 0.8 : 1;
    return { pitch: Math.max(COMPACT_PITCH_MIN, Math.min(0.8, COMPACT_LINE_TARGET / count)) * squash, squash };
  }
  return { pitch: 0.8, squash: 1 };
}

/** 下半格的一行竖排文字，字号统一（略小于正文小字）。每字一格，格高与压扁比见 lineMetrics；写法里的空格
 *  （「一畫 二畫」）是两组之间的留白。整行在栏里水平居中、整个露出（不学书名切半）。
 *  格子是一个纵向的叠排：内层每字一行（行高 = 格高 ÷ 压扁比）、整体纵向压扁，外层高度按压缩后的算。 */
function RegisterLine({ kind, text, width, pending = false }: { kind: "juan" | "radical" | "strokes" | "leaf"; text: string; width: number; pending?: boolean }) {
  const chars = [...text];
  const { pitch, squash } = lineMetrics(kind, chars.length);
  // 像素值取到千分位：免得 0.65 × 36 这类乘法带着浮点末位进样式
  const px = (value: number) => `${Math.round(value * 1000) / 1000}px`;
  const segment = (part: string) => ({
    "--guji-pitch": px(pitch * width),
    "--guji-squash": squash,
    "--guji-line-height": px((pitch / squash) * width),
    "--guji-stack-n": [...part].length,
  } as CSSProperties);
  return (
    <div className="page-register-line" data-kind={kind} data-size={kind === "leaf" ? "number" : "text"} data-pending={pending ? "" : undefined}>
      {text.split(" ").map((part, i) => (
        <div key={i} className="page-register-segment" style={segment(part)}>
          <div className="page-register-segment-inner">
            {[...part].map((ch, j) => <span key={j}>{ch}</span>)}
          </div>
        </div>
      ))}
    </div>
  );
}
