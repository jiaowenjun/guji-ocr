export type Point = [number, number];
export type Quad = [Point, Point, Point, Point];
export interface Guide {
  id: string;
  a: Point;
  b: Point;
  axis: "horizontal" | "vertical";
  source: "pixels" | "fit";
  label: string;
}
export interface Candidate { id: string; point: Point; label: string; source: string }
export interface Aids { corner: number; center: Point; lines: Guide[]; points: Candidate[] }
export interface SnapOptions { enabled: boolean; points: boolean; intersections: boolean; lines: boolean; extensions: boolean }
export interface Snap { point: Point; kind: "candidate" | "intersection" | "line" | "fit" | "extension" | "free"; label: string }
export const distance = (a: Point, b: Point) => Math.hypot(a[0] - b[0], a[1] - b[1]);

export function project(p: Point, line: Guide) {
  const dx = line.b[0] - line.a[0], dy = line.b[1] - line.a[1];
  const length2 = dx * dx + dy * dy;
  if (length2 < 1e-8) return null;
  const t = ((p[0] - line.a[0]) * dx + (p[1] - line.a[1]) * dy) / length2;
  return { point: [line.a[0] + t * dx, line.a[1] + t * dy] as Point, extended: t < 0 || t > 1 };
}

export function intersection(a: Guide, b: Guide): Point | null {
  const u = [a.b[0] - a.a[0], a.b[1] - a.a[1]], v = [b.b[0] - b.a[0], b.b[1] - b.a[1]];
  const cross = u[0] * v[1] - u[1] * v[0];
  if (Math.abs(cross) / (Math.hypot(...u) * Math.hypot(...v) || 1) < .15) return null;
  const t = ((b.a[0] - a.a[0]) * v[1] - (b.a[1] - a.a[1]) * v[0]) / cross;
  return [a.a[0] + t * u[0], a.a[1] + t * u[1]];
}

export function intersections(aids: Aids, center: Point): Candidate[] {
  const points: Candidate[] = [];
  for (const a of aids.lines.filter(l => l.axis === "horizontal")) {
    for (const b of aids.lines.filter(l => l.axis === "vertical")) {
      const p = intersection(a, b);
      if (!p || distance(p, center) > 100 || points.some(x => distance(x.point, p) < .65)) continue;
      points.push({ id: `${a.id}:${b.id}`, point: p, label: `${a.label} × ${b.label}`, source: "intersection" });
    }
  }
  return points.sort((a, b) => distance(a.point, center) - distance(b.point, center)).slice(0, 36);
}

/** Radius is in image pixels, converted from screen pixels by the caller. */
export function snapPoint(p: Point, aids: Aids, options: SnapOptions, radius: number, center: Point = p): Snap {
  const free: Snap = { point: p, kind: "free", label: "自由定位" };
  if (!options.enabled) return free;
  const points: { candidate: Candidate; kind: Snap["kind"] }[] = [];
  if (options.points) points.push(...aids.points.map(candidate => ({ candidate, kind: "candidate" as const })));
  if (options.intersections) points.push(...intersections(aids, center).map(candidate => ({ candidate, kind: "intersection" as const })));
  const near = points.filter(x => distance(x.candidate.point, p) <= radius)
    .sort((a, b) => distance(a.candidate.point, p) - distance(b.candidate.point, p));
  if (near.length) return { point: near[0].candidate.point, kind: near[0].kind, label: near[0].candidate.label };
  const lines = aids.lines.map(line => ({ line, projection: project(p, line) }))
    .filter(x => x.projection && (x.projection.extended ? options.extensions : options.lines)
      && distance(x.projection.point, p) <= radius)
    .sort((a, b) => distance(a.projection!.point, p) - distance(b.projection!.point, p));
  if (!lines.length) return free;
  const best = lines[0];
  return { point: best.projection!.point, kind: best.projection!.extended ? "extension" : best.line.source === "fit" ? "fit" : "line", label: best.line.label };
}

export function quadError(q: Quad, width: number, height: number): string | null {
  if (q.some(p => !p.every(Number.isFinite) || p[0] < 0 || p[1] < 0 || p[0] >= width || p[1] >= height)) return "角点超出原图范围";
  for (let i = 0; i < 4; i++) {
    const a = q[i], b = q[(i + 1) % 4], c = q[(i + 2) % 4];
    if ((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]) <= 0) return "四角不能交叉或重合";
  }
  if (!(q[0][0] < q[1][0] && q[3][0] < q[2][0] && q[0][1] < q[3][1] && q[1][1] < q[2][1])) return "四角顺序不正确";
  return null;
}
