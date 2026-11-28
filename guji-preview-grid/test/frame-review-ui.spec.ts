// @vitest-environment jsdom
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FrameReview } from "../src/components/frame-review/FrameReview";

let root: Root, container: HTMLDivElement;
const quad = [[10, 20], [90, 20], [90, 140], [10, 140]];
const index = { ok: true, pages: [{ page: 483, tier: "pending", split: "val", status: "unreviewed", revision: 0, review_note: "uncertain" }] };
const detail = { ok: true, row: { ...index.pages[0], width: 100, height: 160, image: "0483.jpg", image_sha256: "image", spine_side: "right", body_quad: null, original_reference_quad: quad },
  review: null, source_annotations_sha256: "source", initial_quad: quad,
  aids: quad.map((p, corner) => ({ corner, center: p, lines: [], points: [{ id: "old", label: "旧参考", source: "old", point: [p[0] + 1, p[1]] }] })),
};
const requests: Record<string, unknown>[] = [];
const button = (label: string) => [...container.querySelectorAll<HTMLButtonElement>("button")].find(b => b.textContent === label)!;
const cornerBadges = () => [...container.querySelectorAll<HTMLElement>(".fr-badge")];
const confirmedCount = () => cornerBadges().filter(b => b.classList.contains("is-confirmed")).length;

beforeEach(async () => {
  localStorage.clear(); requests.length = 0;
  window.history.replaceState(null, "", "/frame-review");
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.stubGlobal("fetch", vi.fn(async (_url: string, options: RequestInit) => {
    const request = JSON.parse(String(options.body)); requests.push(request);
    const data = request.action === "index" ? index : request.action === "page" ? detail : {
      ok: true, review: { revision: 1, status: request.status, body_quad: request.body_quad,
        corner_confirmed: request.corner_confirmed, reviewer: request.reviewer, note: request.note, spine_side: request.spine_side },
    };
    return { ok: true, json: async () => structuredClone(data) };
  }));
  container = document.createElement("div"); document.body.append(container);
  root = createRoot(container);
  await act(async () => root.render(createElement(FrameReview)));
});

afterEach(async () => {
  await act(async () => root.unmount()); container.remove(); vi.unstubAllGlobals();
});

it("one click confirms all corners; moving one corner revokes only it, and undo restores it", async () => {
  expect(container.querySelectorAll(".fr-crop")).toHaveLength(4);
  // Candidates/intersections stay hidden by default (revealed on cursor proximity in real browsers);
  // detected guide lines are never drawn, while the quad edges are always present.
  expect(container.querySelectorAll(".fr-candidate")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-intersection")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-guide")).toHaveLength(0);
  expect(container.querySelectorAll(".fr-quad line")).toHaveLength(16);
  expect(container.querySelectorAll(".fr-candidate-list button")).toHaveLength(4);
  expect(confirmedCount()).toBe(0);
  expect(button("一键确认四角").disabled).toBe(false);
  await act(async () => button("一键确认四角").click());
  expect(confirmedCount()).toBe(4);
  expect(button("一键确认四角").disabled).toBe(true);
  await act(async () => button("旧参考").click());
  expect(cornerBadges()[0].classList.contains("is-confirmed")).toBe(false);
  expect(confirmedCount()).toBe(3);
  expect(container.querySelector<HTMLInputElement>('[aria-label="左上X"]')!.value).toBe("11");
  expect(button("一键确认四角").disabled).toBe(false);
  await act(async () => button("撤销").click());
  expect(confirmedCount()).toBe(4);
  expect(container.querySelector<HTMLInputElement>('[aria-label="左上X"]')!.value).toBe("10");
});

it("completion saves a confirmed revision once every corner is confirmed", async () => {
  expect(button("完成本页复核").disabled).toBe(true);
  await act(async () => button("一键确认四角").click());
  expect(confirmedCount()).toBe(4);
  expect(button("完成本页复核").disabled).toBe(false);
  await act(async () => button("完成本页复核").click());
  const saved = requests.find(r => r.action === "save")!;
  expect(saved.status).toBe("confirmed");
  expect(saved.corner_confirmed).toEqual([true, true, true, true]);
  expect(saved.reviewer).toBe("");
  expect(saved.note).toBe("");
  expect(saved.base_revision).toBe(0);
  expect(saved.source_annotations_sha256).toBe("source");
  expect(saved.image_sha256).toBe("image");
});

it("arrow keys nudge the active corner from anywhere, Shift for 0.1 px, form fields exempt", async () => {
  const value = (label: string) => container.querySelector<HTMLInputElement>(`[aria-label="${label}"]`)!.value;
  const press = (key: string, init: KeyboardEventInit = {}) => container.querySelector(".fr-corners")!
    .dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init }));
  expect(value("左上X")).toBe("10");
  await act(async () => { press("ArrowRight"); });
  expect(value("左上X")).toBe("11");
  await act(async () => { press("ArrowUp"); });
  expect(value("左上Y")).toBe("19");
  await act(async () => { press("ArrowRight", { shiftKey: true }); });
  expect(value("左上X")).toBe("11.1");
  // number inputs keep their native arrow-key behavior
  await act(async () => { container.querySelector<HTMLInputElement>('[aria-label="左上X"]')!
    .dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })); });
  expect(value("左上X")).toBe("11.1");
  // nudging revokes the corner's confirmation; undo restores the whole nudge
  await act(async () => button("一键确认四角").click());
  expect(confirmedCount()).toBe(4);
  await act(async () => { press("ArrowDown"); });
  expect(confirmedCount()).toBe(3);
  await act(async () => button("撤销").click());
  expect(value("左上Y")).toBe("19");
  expect(confirmedCount()).toBe(4);
});

it("unsaved browser drafts retain the source revision and update no server labels", async () => {
  await act(async () => button("旧参考").click());
  const draft = JSON.parse(localStorage.getItem("frame-review:source:483")!);
  expect(draft.revision).toBe(0);
  expect(draft.edit.quad[0]).toEqual([11, 20]);
  expect(requests.some(r => r.action === "save")).toBe(false);
});
