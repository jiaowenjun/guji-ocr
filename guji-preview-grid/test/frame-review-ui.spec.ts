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
const cornerChecks = () => [...container.querySelectorAll<HTMLInputElement>(".fr-check input")];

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

it("candidate selection revokes only its corner confirmation, and undo restores it", async () => {
  expect(container.querySelectorAll(".fr-crop")).toHaveLength(4);
  await act(async () => cornerChecks()[0].click());
  expect(cornerChecks()[0].checked).toBe(true);
  await act(async () => button("旧参考").click());
  expect(cornerChecks()[0].checked).toBe(false);
  expect(container.querySelector<HTMLInputElement>('[aria-label="左上X"]')!.value).toBe("11");
  await act(async () => button("撤销").click());
  expect(cornerChecks()[0].checked).toBe(true);
  expect(container.querySelector<HTMLInputElement>('[aria-label="左上X"]')!.value).toBe("10");
});

it("draft save never confirms a page, and completion requires all four checks and a reviewer", async () => {
  expect(button("完成本页复核").disabled).toBe(true);
  await act(async () => button("保存草稿").click());
  const saved = requests.find(r => r.action === "save")!;
  expect(saved.status).toBe("draft");
  expect(saved.base_revision).toBe(0);
  expect(saved.source_annotations_sha256).toBe("source");
  expect(saved.image_sha256).toBe("image");
  expect(saved.corner_confirmed).toEqual([false, false, false, false]);
  await act(async () => { for (const input of cornerChecks()) input.click(); });
  expect(button("完成本页复核").disabled).toBe(true);
  const reviewer = container.querySelector<HTMLInputElement>('[placeholder="姓名或代号"]')!;
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(reviewer, "Test reviewer");
    reviewer.dispatchEvent(new Event("input", { bubbles: true }));
  });
  expect(button("完成本页复核").disabled).toBe(false);
});

it("unsaved browser drafts retain the source revision and update no server labels", async () => {
  await act(async () => button("旧参考").click());
  const draft = JSON.parse(localStorage.getItem("frame-review:source:483")!);
  expect(draft.revision).toBe(0);
  expect(draft.edit.quad[0]).toEqual([11, 20]);
  expect(requests.some(r => r.action === "save")).toBe(false);
});
