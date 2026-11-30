// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrameReview } from "../src/components/frame-review/FrameReview";

let root: Root, container: HTMLDivElement, savedReview: Record<string, unknown> | null;
const quad = [[10, 20], [90, 20], [90, 140], [10, 140]];
const index = { ok: true, pages: [
  { page: 483, tier: "pending", split: "val", status: "unreviewed", revision: 0, review_note: "uncertain" },
  { page: 484, tier: "core", split: "val", status: "unreviewed", revision: 0, review_note: "core" },
] };
const detail = { ok: true, row: { ...index.pages[0], width: 100, height: 160, image: "0483.jpg", image_sha256: "image", spine_side: "right", body_quad: null, original_reference_quad: quad },
  review: null, source_annotations_sha256: "source", initial_quad: quad,
  aids: quad.map((p, corner) => ({ corner, center: p, lines: [], points: [{ id: "old", label: "旧参考", source: "old", point: [p[0] + 1, p[1]] }] })),
};
const requests: Record<string, unknown>[] = [];
const button = (label: string) => [...container.querySelectorAll<HTMLButtonElement>("button")].find(b => b.textContent === label)!;
const cornerBadges = () => [...container.querySelectorAll<HTMLElement>(".fr-badge")];
const confirmedCount = () => cornerBadges().filter(b => b.classList.contains("is-confirmed")).length;
// Corner coordinates are read from the crosshair marker now that the X/Y inputs are gone.
const cornerX = (corner = 0) => container.querySelector<SVGCircleElement>(`[data-corner="${corner}"] .fr-current circle`)!.getAttribute("cx");

beforeEach(async () => {
  localStorage.clear(); requests.length = 0; savedReview = null;
  window.history.replaceState(null, "", "/frame-review");
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn(async (_url: string, options: RequestInit) => {
    const request = JSON.parse(String(options.body)); requests.push(request);
    if (request.action === "index") return { ok: true, json: async () => structuredClone(index) };
    if (request.action === "page") return { ok: true, json: async () => structuredClone({ ...detail, review: savedReview }) };
    savedReview = { revision: (savedReview?.revision as number ?? 0) + 1, status: request.status, body_quad: request.body_quad,
      corner_confirmed: request.corner_confirmed, reviewer: request.reviewer, note: request.note, spine_side: request.spine_side };
    return { ok: true, json: async () => structuredClone({ ok: true, review: savedReview }) };
  }));
  container = document.createElement("div"); document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(createElement(FrameReview)));
  await act(async () => {});
});

afterEach(async () => {
  await act(async () => root.unmount()); container.remove(); vi.unstubAllGlobals();
});

it("keeps the canvas clean: no guides, no visible candidates or intersections, quad edges always present", async () => {
  expect(container.querySelectorAll(".fr-crop")).toHaveLength(4);
  expect(container.querySelectorAll(".fr-candidate")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-intersection")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-guide")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-quad line")).toHaveLength(16);
  expect(container.querySelectorAll(".fr-coords,.fr-line-picker,.fr-hit,.fr-candidate-list")).toHaveLength(0);
});

it("completion confirms all corners, saves, and advances to the next page", async () => {
  expect(confirmedCount()).toBe(0);
  await act(async () => button("完成并下一页").click());
  await act(async () => {});
  expect(confirmedCount()).toBe(4);
  const saved = requests.find(r => r.action === "save")!;
  expect(saved.status).toBe("confirmed");
  expect(saved.corner_confirmed).toEqual([true, true, true, true]);
  expect(saved.reviewer).toBe("");
  expect(saved.note).toBe("");
  expect(saved.base_revision).toBe(0);
  expect(saved.source_annotations_sha256).toBe("source");
  expect(saved.image_sha256).toBe("image");
  const pageLoads = requests.filter(r => r.action === "page");
  expect(pageLoads).toHaveLength(2);
  expect(pageLoads[1].page).toBe(484);
});

it("completion without a spine side stays on the page and asks for it instead of being disabled", async () => {
  // simulate a page whose row has no spine side and no saved review (e.g. @857)
  const select = container.querySelector<HTMLSelectElement>(".fr-overview select")!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")!.set!.call(select, "");
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  expect(button("完成并下一页").disabled).toBe(false);
  expect(container.querySelector(".fr-status")!.textContent).toContain("待选择鱼尾栏侧");
  await act(async () => button("完成并下一页").click());
  await act(async () => {});
  expect(requests.some(r => r.action === "save")).toBe(false);
  expect(container.querySelector(".fr-overview select")).toBe(document.activeElement as HTMLSelectElement);
});

it("arrow keys nudge the active corner and revoke only its confirmation; undo restores", async () => {
  await act(async () => button("完成并下一页").click());
  await act(async () => {});
  expect(confirmedCount()).toBe(4);
  expect(cornerX()).toBe("10");
  await act(async () => { container.querySelector(".fr-corners")!
    .dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true, cancelable: true })); });
  expect(cornerX()).toBe("9");
  expect(confirmedCount()).toBe(3);
  await act(async () => button("撤销").click());
  expect(cornerX()).toBe("10");
  expect(confirmedCount()).toBe(4);
  // the floating nudge buttons around the crosshair move by 1 px in the labelled direction
  const nudge = (dir: string) => container.querySelector(`[data-corner="0"] [data-nudge="${dir}"]`)!;
  const tap = (el: Element) => el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, cancelable: true, button: 0 }));
  await act(async () => { tap(nudge("left")); });
  expect(cornerX()).toBe("9");
  expect(confirmedCount()).toBe(3);
  await act(async () => { tap(nudge("right")); });
  expect(cornerX()).toBe("10");
});

it("unsaved browser drafts retain the source revision and update no server labels", async () => {
  await act(async () => { container.querySelector(".fr-corners")!
    .dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })); });
  const draft = JSON.parse(localStorage.getItem("frame-review:source:483")!);
  expect(draft.revision).toBe(0);
  expect(draft.edit.quad[0]).toEqual([11, 20]);
  expect(requests.some(r => r.action === "save")).toBe(false);
});
