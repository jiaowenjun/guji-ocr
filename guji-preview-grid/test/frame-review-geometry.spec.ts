import { describe, expect, it } from "vitest";
import { intersection, project, quadError, snapPoint, type Aids, type Guide, type SnapOptions } from "../src/components/frame-review/geometry";

const horizontal: Guide = { id: "h", axis: "horizontal", a: [20, 30], b: [80, 30], source: "pixels", label: "horizontal" };
const vertical: Guide = { id: "v", axis: "vertical", a: [10, 40], b: [10, 100], source: "fit", label: "vertical" };
const aids: Aids = { corner: 0, center: [10, 30], lines: [horizontal, vertical], points: [{ id: "p", point: [12, 32], label: "reference", source: "silver" }] };
const options: SnapOptions = { enabled: true, points: true, intersections: true, lines: true, extensions: true };

describe("frame review snapping", () => {
  it("distinguishes observed segments and extended lines", () => {
    expect(project([40, 32], horizontal)).toEqual({ point: [40, 30], extended: false });
    expect(project([10, 32], horizontal)).toEqual({ point: [10, 30], extended: true });
    expect(snapPoint([40, 32], aids, options, 3).kind).toBe("line");
    expect(snapPoint([5, 31], aids, { ...options, points: false, intersections: false }, 2).kind).toBe("extension");
    expect(snapPoint([5, 31], aids, { ...options, points: false, intersections: false, extensions: false }, 2).kind).toBe("free");
  });
  it("intersects extensions, refuses parallel lines and snaps within the radius only", () => {
    expect(intersection(horizontal, vertical)).toEqual([10, 30]);
    expect(intersection(horizontal, { ...horizontal, a: [20, 40], b: [80, 40] })).toBeNull();
    expect(snapPoint([10, 30.5], aids, options, 2).kind).toBe("intersection");
    expect(snapPoint([12.1, 32], aids, options, 2).kind).toBe("candidate");
    expect(snapPoint([50, 60], aids, options, 3).kind).toBe("free");
    expect(snapPoint([10, 30], aids, { ...options, enabled: false }, 10).kind).toBe("free");
  });
  it("does not permit a crossed, out-of-image, or misordered quad", () => {
    expect(quadError([[10,20],[90,20],[90,140],[10,140]], 100, 160)).toBeNull();
    expect(quadError([[10,20],[90,140],[90,20],[10,140]], 100, 160)).toBeTruthy();
    expect(quadError([[-1,20],[90,20],[90,140],[10,140]], 100, 160)).toBeTruthy();
  });
});
