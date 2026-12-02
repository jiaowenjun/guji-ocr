// Read-only font verification against the real dev server through headless Chrome (CDP).
// Navigates to one proofreading page, probes single-font-family canvas ink, reads the in-app
// elements that render the target and takes screenshots. Never touches the editor buffer.
//   node cdp_font.mjs <debug-port> <app-url> <out-dir> <page> <target-cp> <mate-cp>…
// Characters are given as hexadecimal code points (2174F 21737 …) and decoded here: typed
// look-alikes proved unreliable for this page, and shells mangle escape sequences.
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const [portArg, appUrl, outDir, page, targetArg, ...mateArgs] = process.argv.slice(2);
const decode = (s) => String.fromCodePoint(parseInt(s, 16));
const target = decode(targetArg);
const mates = mateArgs.map(decode);
for (const [label, ch] of [["target", target], ...mates.map((m) => ["mate", m])])
  console.error(`${label} U+${[...ch].map((c) => c.codePointAt(0).toString(16).toUpperCase()).join(" ")}`);
const port = Number(portArg || 9341);
mkdirSync(outDir, { recursive: true });
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const profile = `/tmp/gpj-cdp-profile-font-${process.pid}`;
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--disable-gpu", "--hide-scrollbars", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`,
  "--window-size=3000,1500", "--no-first-run", "about:blank",
], { stdio: "ignore" });
let ws;
try {
  let targets = [];
  for (let i = 0; i < 40 && !targets.some((t) => t.type === "page"); i++) {
    await sleep(250);
    try { targets = await (await fetch(`http://localhost:${port}/json/list`)).json(); } catch { /* not up yet */ }
  }
  ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let next = 0;
  const pending = new Map(), errors = [];
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    if (msg.id && pending.has(msg.id)) { const { ok, no } = pending.get(msg.id); pending.delete(msg.id); msg.error ? no(new Error(msg.error.message)) : ok(msg.result); }
    else if (msg.method === "Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((ok, no) => {
    const timer = setTimeout(() => no(new Error("cdp timeout: " + method)), 60000);
    const id = ++next; pending.set(id, { ok: (v) => { clearTimeout(timer); ok(v); }, no: (e) => { clearTimeout(timer); no(e); } });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result?.value;
  };
  const until = async (body, label, timeout = 60000) => {
    const t0 = Date.now();
    for (;;) {
      const v = await ev(`!!(${body})`);
      if (v) return true;
      if (Date.now() - t0 > timeout) throw new Error("timeout: " + label);
      await sleep(300);
    }
  };
  const shot = async (name, clip, scale = 2) => {
    const { data } = await send("Page.captureScreenshot", { format: "png", clip: { ...clip, scale } });
    writeFileSync(join(outDir, name), Buffer.from(data, "base64"));
  };
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Page.navigate", { url: appUrl });
  await sleep(1500);
  // page jump through the dropdown: in-page dispatched events only (no mouse, no editor focus)
  await until(`[...document.querySelectorAll("button")].some((x) => /^@\\d+$/.test((x.textContent || "").trim()))`, "app mounted", 60000);
  await sleep(1500);
  const openPanel = `(() => {
    const fire = (el, type, ctor, init) => el.dispatchEvent(new ctor(type, { bubbles: true, cancelable: true, composed: true, ...init }));
    const button = [...document.querySelectorAll("button")].find((x) => /^@\\d+$/.test((x.textContent || "").trim()));
    if (!button) return false;
    fire(button, "pointerdown", PointerEvent, { pointerType: "mouse", button: 0, buttons: 1, pointerId: 1, isPrimary: true });
    fire(button, "mousedown", MouseEvent, { button: 0, buttons: 1 });
    fire(button, "pointerup", PointerEvent, { pointerType: "mouse", button: 0, buttons: 0, pointerId: 1, isPrimary: true });
    fire(button, "mouseup", MouseEvent, { button: 0, buttons: 0 });
    fire(button, "click", MouseEvent, { button: 0 });
    return true; })()`;
  // the panel holds an input: poll for it, set the value natively, press Enter
  let picked = false;
  for (let attempt = 0; attempt < 4 && !picked; attempt++) {
    await ev(openPanel);
    const shown = await until(`!!document.getElementById('page-jump-input')`, "page panel", 6000).then(() => true).catch(() => false);
    if (shown) {
      picked = await ev(`(() => {
        const input = document.getElementById('page-jump-input');
        if (!input) return false;
        input.focus();
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
        setter.call(input, "${page}");
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true }));
        return true; })()`);
    }
    if (!picked) await sleep(600);
  }
  if (!picked) throw new Error("could not pick page " + page);
  // the editor is rebuilt after the pick; wait for the header and then for a stable first line
  await until(`document.body.textContent.includes(".gj 编辑器 · @${page} ")`, "page " + page);
  await sleep(2500);
  await until(`document.querySelectorAll("[data-scan-band]").length === 8`, "scan bands").catch(() => errors.push("scan bands not 8"));
  await ev(`document.fonts.ready.then(() => true)`);
  const T = JSON.stringify(target);
  const result = await ev(`(() => {
    const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
    const probe = (family, ch, px) => {
      const c = document.createElement("canvas"); c.width = 200; c.height = 200;
      const ctx = c.getContext("2d");
      ctx.font = px + 'px "' + family + '"'; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(ch, 100, 100);
      const d = ctx.getImageData(0, 0, 200, 200).data;
      let x0 = 200, y0 = 200, x1 = -1, y1 = -1, ink = 0;
      for (let y = 0; y < 200; y++) for (let x = 0; x < 200; x++) if (d[(y * 200 + x) * 4 + 3] > 96) { ink++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      const out = { family, ch, ink_px: ink, bbox_wh: ink ? [x1 - x0 + 1, y1 - y0 + 1] : null, blocks: null };
      if (!ink) return out;
      const w = x1 - x0 + 1, h = y1 - y0 + 1, N = 64, rows = [];
      for (let by = 0; by < N; by++) { let s = ""; for (let bx = 0; bx < N; bx++) {
        const ax0 = x0 + Math.floor(bx * w / N), ax1 = Math.max(ax0 + 1, x0 + Math.ceil((bx + 1) * w / N));
        const ay0 = y0 + Math.floor(by * h / N), ay1 = Math.max(ay0 + 1, y0 + Math.ceil((by + 1) * h / N));
        let n = 0, a = 0;
        for (let y = ay0; y < ay1; y++) for (let x = ax0; x < ax1; x++) { a++; if (d[(y * 200 + x) * 4 + 3] > 96) n++; }
        s += n / a >= 0.4 ? "1" : "0"; } rows.push(s); }
      out.blocks = rows;
      return out;
    };
    const large = [...document.querySelectorAll(".m-large")].map((e) => ({ text: e.textContent, family: getComputedStyle(e).fontFamily, size: getComputedStyle(e).fontSize, box: box(e) }));
    const around = (list) => { const i = list.findIndex((e) => e.text === ${T}); return i < 0 ? null : { index: i, neighbours: list.slice(Math.max(0, i - 3), i + 4).map((e) => e.text) }; };
    const leaves = () => [...document.querySelectorAll(".cm-line span")].filter((s) => s.childElementCount === 0 && s.textContent === ${T});
    let editor = null;
    if (leaves().length) { const line = leaves()[0].closest(".cm-line"); editor = { line: line.textContent, count: leaves().length, family: getComputedStyle(leaves()[0]).fontFamily, size: getComputedStyle(leaves()[0]).fontSize, box: box(leaves()[0]), lineBox: box(line) }; }
    const stripText = [...document.querySelectorAll("header *, [class*='HeadwordStrip'] *, [class*='headword'] *")].filter((e) => e.childElementCount === 0 && e.textContent.includes(${T})).length;
    const reset = [...document.querySelectorAll("button")].find((b) => (b.textContent || "").trim() === "重置");
    return {
      header: [...document.querySelectorAll("div")].map((d) => d.textContent || "").find((t) => t.startsWith(".gj 编辑器 · @") && t.length < 60),
      faces: [...document.fonts].map((f) => [f.family, f.status]),
      check: { target_GujiLarge: document.fonts.check('20px "GujiLarge"', ${T}), control_GujiLarge: document.fonts.check('20px "GujiLarge"', "\\uE7FF") },
      probes: [probe("GujiLarge", ${T}, 96), probe("GujiPlane2", ${T}, 96), probe("GujiLarge", "\\uE7FF", 96), probe("GujiPlane0", "\\uE7FF", 96)],
      mates: ${JSON.stringify(mates)}.map((ch) => ({ ch, ink_px: probe("GujiLarge", ch, 96).ink_px })),
      large, targetLarge: around(large), editor, stripTextWithTarget: stripText,
      resetDisabled: reset ? reset.disabled : null,
    }; })()`);
  await sleep(600);
  const tl = result.targetLarge ? result.large[result.targetLarge.index] : null;
  if (tl) {
    const stack = tl.family;
    await ev(`(() => { const d = document.createElement("div"); d.id = "__probe_line"; d.style.cssText = "position:fixed;left:16px;top:60px;z-index:99999;background:#fff;color:#000;font-size:96px;line-height:1.3;padding:8px;white-space:nowrap;font-family:" + ${JSON.stringify(stack)};
      d.textContent = ${JSON.stringify([target, ...mates].join(""))}; document.body.appendChild(d); return true; })()`);
    const inj = await ev(`(() => { const r = document.getElementById("__probe_line").getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()`);
    await shot("A-injected.png", { x: inj[0], y: inj[1], width: inj[2], height: inj[3] }, 1);
    await ev(`document.getElementById("__probe_line").remove(); true`);
    // C: the real large cells around the target, as a column strip (the guwen forms read top-down)
    const lo = Math.max(0, result.targetLarge.index - 3), hi = Math.min(result.large.length - 1, result.targetLarge.index + 3);
    const boxes = result.large.slice(lo, hi + 1).map((e) => e.box);
    const x = Math.min(...boxes.map((b) => b[0])) - 8, y = Math.min(...boxes.map((b) => b[1])) - 8;
    await shot("C-matrix.png", { x, y, width: Math.max(...boxes.map((b) => b[0] + b[2])) - x + 8, height: Math.max(...boxes.map((b) => b[1] + b[3])) - y + 8 }, 3);
  }
  if (result.editor) {
    const b = await ev(`(() => { const leaf = [...document.querySelectorAll(".cm-line span")].filter((s) => s.childElementCount === 0 && s.textContent === ${T})[0]; leaf.scrollIntoView({ behavior: "instant", block: "center" }); const line = leaf.closest(".cm-line"); const r = line.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; })()`);
    await sleep(500);
    await shot("B-editor.png", { x: b[0] - 4, y: b[1] - 4, width: Math.min(b[2], 520) + 8, height: b[3] + 8 }, 3);
  }
  result.runtime_errors = errors.slice(0, 5);
  result.resetDisabledAfter = await ev(`(() => { const b = [...document.querySelectorAll("button")].find((x) => (x.textContent || "").trim() === "重置"); return b ? b.disabled : null; })()`);
  writeFileSync(join(outDir, "probe.json"), JSON.stringify(result));
  const hex = (s) => [...s].map((c) => c.codePointAt(0).toString(16)).join(" ");
  console.log(JSON.stringify({ header: result.header, faces: result.faces.filter((f) => f[0].startsWith("Guji")), check: result.check, probes: result.probes.map((p) => [p.family, hex(p.ch), p.ink_px, p.bbox_wh]), mates: result.mates.map((m) => [hex(m.ch), m.ink_px]), targetLarge: result.targetLarge ? { index: result.targetLarge.index, neighbours: result.targetLarge.neighbours.map(hex) } : null, targetLargeStyle: tl ? [tl.family, tl.size, tl.box] : null, editor: result.editor ? { line: hex(result.editor.line), count: result.editor.count, family: result.editor.family, size: result.editor.size } : null, stripTextWithTarget: result.stripTextWithTarget, resetDisabled: [result.resetDisabled, result.resetDisabledAfter], runtime_errors: result.runtime_errors }));
  ws.close();
} finally {
  ws?.close();
  chrome.kill("SIGTERM");
}
