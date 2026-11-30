// 点「格式化」时先做的一步：把页上的预览逐个确认掉，再格式化——圈注各占一个大字格、* 各占一个小字格，折行分列都要算上
// 它们。先圈注、后缺的 *，与渲染图排假文本的层次相同（缺 * 的对齐本来就是在补了圈注的那层文本上做的）。
// 两类都与从上到下逐个左键的结果相同：每补一个，其余预览按补上之后的文本重算，再补下一个。
//  - 圈注：一叠圈里上面补的是空的 #()，下面按位次推定的标签就不再给，下面补的也是空的 #()。按最初那批预览一次拼出来
//    会差在这里。
//  - 缺的 *：落点拿不准的照左键补在候选区间的开头，补后要核对位置。
// 这一步的改动报给自动保存，单独写盘、逐处记入草稿变动历史（事件名 input.ring-confirm、input.star-confirm）。纯函数。
import type { DocChange } from "@/components/editor/edit-ops";
import type { RingHint } from "./circled-labels";
import { cellKey, type MissingStarHint } from "./missing-stars";
import { ringKey } from "./ring-previews";

/** 自动确认圈注预览、缺 * 预览在草稿变动历史里的事件名；逐个左键确认的仍是 input.hint */
export const RING_CONFIRM_EVENT = "input.ring-confirm";
export const STAR_CONFIRM_EVENT = "input.star-confirm";

/** 一次确认里的一处：把 text 插在 at，at 是前面几处补上之后的位置 */
export interface ConfirmInsert { at: number; text: string }

/** 一次「把未录的圈注预览都确认掉」 */
export interface RingAccept {
  /** 确认之后的文本 */
  text: string;
  inserts: readonly ConfirmInsert[];
  /** 补了几处 */
  count: number;
  /** 其中补的是空的 #() 的：标签等读者对照原图填写 */
  empty: number;
  /** 其中落点拿不准的：补在候选里最靠前的一处，补后要核对 */
  uncertain: number;
}

/** 一次「把缺 * 的预览都补上」 */
export interface StarAccept {
  /** 补上之后的文本 */
  text: string;
  inserts: readonly ConfirmInsert[];
  /** 补了几处（一处可以是不止一个 *） */
  count: number;
  /** 其中落点拿不准的：补在候选里最靠前的一处，补后要核对 */
  uncertain: number;
}

/** 点「格式化」时确认掉的两类预览；stars.text 是都补上之后的文本 */
export interface ConfirmedPreviews { rings: RingAccept; stars: StarAccept }

/** 一类预览怎么认、怎么补 */
interface Kind<H> {
  /** 提示的身份：重算之后靠它认出补过的那一个 */
  key: (hint: H) => string;
  /** 还没补、又可以补的 */
  pending: (hint: H) => boolean;
  /** 从上到下的次序 */
  order: (hint: H) => readonly number[];
  at: (hint: H) => number;
  insert: (hint: H) => string;
}

const earlier = <H>(kind: Kind<H>, a: H, b: H) => {
  const x = kind.order(a), y = kind.order(b);
  for (let k = 0; k < x.length; k++) if (x[k] !== y[k]) return x[k]! - y[k]!;
  return 0;
};

const RINGS: Kind<RingHint> = {
  key: (hint) => ringKey(hint.ring),
  // 已录的、已补了空 #() 的、找不到落点的没有
  pending: (hint) => !hint.done && !hint.open && hint.insertAt !== null,
  // 按插入位置排，同一处叠放的自上而下
  order: (hint) => [hint.insertAt ?? 0, hint.stack],
  at: (hint) => hint.insertAt ?? 0,
  insert: (hint) => hint.insert,
};

const STARS: Kind<MissingStarHint> = {
  key: (hint) => cellKey(hint.scan),
  pending: () => true,
  order: (hint) => [hint.insertAt, hint.scan.row],
  at: (hint) => hint.insertAt,
  insert: (hint) => "*".repeat(hint.count),
};

/** 把一类预览从上到下逐个确认。recompute 给出一份文本上的全部提示（右键删除过的预览不该在里面）。
 *  补过的不再补：重算后它若仍是待补（对齐没认出来），再补就是重复。提示的个数有限，总会停 */
function confirmEach<H>(text: string, hints: readonly H[], kind: Kind<H>, recompute: (text: string) => readonly H[]) {
  const done: Array<ConfirmInsert & { hint: H }> = [];
  const seen = new Set<string>();
  let source = text, current = hints;
  for (;;) {
    const next = current.filter(kind.pending).sort((a, b) => earlier(kind, a, b)).find((hint) => !seen.has(kind.key(hint)));
    if (!next) break;
    seen.add(kind.key(next));
    const at = kind.at(next), insert = kind.insert(next);
    done.push({ at, text: insert, hint: next });
    source = source.slice(0, at) + insert + source.slice(at);
    current = recompute(source);
  }
  return { text: source, done };
}

/** 点「格式化」时先做的一步：未录的圈注预览与逐个左键同样地补上（读不出标签的补空的 #()）。
 *  右键删除过的预览不在 hints 里（recompute 也不该给） */
export function acceptRingPreviews(
  text: string, hints: readonly RingHint[], recompute: (text: string) => readonly RingHint[],
): RingAccept {
  const { text: accepted, done } = confirmEach(text, hints, RINGS, recompute);
  return {
    text: accepted,
    inserts: done.map(({ at, text: insert }) => ({ at, text: insert })),
    count: done.length,
    empty: done.filter(({ text: insert }) => insert.trim() === "#()").length,
    uncertain: done.filter(({ hint }) => !hint.certain).length,
  };
}

/** 点「格式化」时先做的一步：缺 * 的预览与逐个左键同样地补上。右键删除过的预览不在 hints 里（recompute 也不该给） */
export function acceptStarPreviews(
  text: string, hints: readonly MissingStarHint[], recompute: (text: string) => readonly MissingStarHint[],
): StarAccept {
  const { text: accepted, done } = confirmEach(text, hints, STARS, recompute);
  return {
    text: accepted,
    inserts: done.map(({ at, text: insert }) => ({ at, text: insert })),
    count: done.length,
    uncertain: done.filter(({ hint }) => !hint.certain).length,
  };
}

/** 点「格式化」时先做的一步：先圈注、后缺 *。缺 * 的提示从补了圈注的文本上现算——渲染图上那一层就是在这份文本上对的 */
export function acceptPreviews(
  text: string, rings: readonly RingHint[],
  recomputeRings: (text: string) => readonly RingHint[], recomputeStars: (text: string) => readonly MissingStarHint[],
): ConfirmedPreviews {
  const confirmedRings = acceptRingPreviews(text, rings, recomputeRings);
  return { rings: confirmedRings, stars: acceptStarPreviews(confirmedRings.text, recomputeStars(confirmedRings.text), recomputeStars) };
}

const changesOf = (event: string, inserts: readonly ConfirmInsert[], now: number): DocChange[] =>
  inserts.map(({ at, text }) => ({ ops: [{ from: at, to: at, insert: text }], event, t: now }));

/** 确认圈注预览这一步报给自动保存的逐处改动：每一处一条，事件名记 input.ring-confirm（与逐个左键的 input.hint 区分开） */
export const ringConfirmChanges = (accept: RingAccept, now = Date.now()): DocChange[] =>
  changesOf(RING_CONFIRM_EVENT, accept.inserts, now);

/** 补缺 * 预览这一步报给自动保存的逐处改动：每一处一条，事件名记 input.star-confirm */
export const starConfirmChanges = (accept: StarAccept, now = Date.now()): DocChange[] =>
  changesOf(STAR_CONFIRM_EVENT, accept.inserts, now);

/** 两类都确认掉之后报给自动保存的逐处改动：先圈注、后缺 * */
export const previewConfirmChanges = ({ rings, stars }: ConfirmedPreviews, now = Date.now()): DocChange[] =>
  [...ringConfirmChanges(rings, now), ...starConfirmChanges(stars, now)];

/** 操作通知里说明确认圈注这一步 */
export function ringAcceptNote(accept: RingAccept): string {
  const left = [
    accept.empty ? `${accept.empty} 处补的是空的 #()，标签待填` : "",
    accept.uncertain ? `${accept.uncertain} 处落点拿不准，请核对位置` : "",
  ].filter(Boolean);
  return `先确认 ${accept.count} 处圈注${left.length ? `（${left.join("；")}）` : ""}`;
}

/** 操作通知里说明补缺 * 这一步（前面不加「先」：两类都有时接在圈注那一条后面） */
export const starAcceptNote = (accept: StarAccept): string =>
  `补上 ${accept.count} 处缺的 *${accept.uncertain ? `（${accept.uncertain} 处落点拿不准，请核对位置）` : ""}`;

/** 操作通知里说明这一步：确认了几处圈注、补了几处缺的 *，哪些还要人来处理。没有补的那一类不提；
 *  「先」只在第一条的前面出现（只有缺 * 时补上） */
export const previewConfirmNotes = ({ rings, stars }: ConfirmedPreviews): string[] =>
  [rings.count ? ringAcceptNote(rings) : "", stars.count ? (rings.count ? starAcceptNote(stars) : `先${starAcceptNote(stars)}`) : ""].filter(Boolean);
