// Read-only render check in the real proofreading app, served by the running dev server (http://[::1]:5173, the working
// tree): for each page given on the command line, jump to it through the app's own jump panel (Ctrl+G, the page number,
// Enter), wait until the rendered matrix shows the replacement character, locate every occurrence of it in the rendered
// runs and take an enlarged screenshot of each. The editor is never typed into: nothing is saved.
//   node app_check.mjs <out.json> <out-prefix> <page>:<hex cp>[,<hex cp>…] …
// Environment: APP_CHECK_WIDTH  window width in CSS px (default 3200: with the default pane widths of the app, 28.5 % of
//                                it is 912 px, enough for the widest of the 44 pages; at 2200 the matrix pane is 626 px
//                                and pages of ten bands are cut off at the right, see the 2200 run in app-check-2200.json)
//              APP_CHECK_VIEWS  comma-separated pages that also get a whole-view screenshot (half size)
//              APP_CHECK_SCROLL 0: do not scroll, only report what is on screen as the page loads
//              APP_CHECK_SHOTS  0: no screenshots (the visibility report only)
// The headless Chrome has a profile of its own, so "last page" and drafts of the user's browser are not touched.
// A matrix page can be wider than its pane and taller than the window. A character is therefore measured against every
// ancestor that clips it; when it is cut off and scrolling is allowed, the scrollable ancestors are scrolled (in this
// headless browser only) and it is measured again. `visible` says whether it is on screen in the end;
// app_check_compare.py tells the glyph in each screenshot apart from the other new glyphs.
import { spawn } from "node:child_process";
import { writeFileSync, mkdirSync } from "node:fs";

const APP = "http://[::1]:5173/";
const CDP = 9381;
const WIDTH = Number(process.env.APP_CHECK_WIDTH ?? 3200), HEIGHT = 1400;
const VIEWS = new Set((process.env.APP_CHECK_VIEWS ?? "").split(",").filter(Boolean).map(Number));
const SCROLL = process.env.APP_CHECK_SCROLL !== "0";
const SHOTS = process.env.APP_CHECK_SHOTS !== "0";
const PAD = 22;                       // CSS px of neighbourhood around the character's cell in the enlarged screenshot
const CELL_SHOT_SCALE = 8;
const VIEW_SCALE = 0.4;
const [outPath, outPrefix, ...specs] = process.argv.slice(2);
const targets = specs.map((s) => { const [page, cps] = s.split(":"); return { page: Number(page), cps: [...new Set(cps.split(",").map((h) => parseInt(h, 16).toString(16)))].map((h) => parseInt(h, 16)) }; });
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const profile = `/tmp/gpj-cdp-profile-appcheck-${process.pid}`;
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--disable-gpu", "--hide-scrollbars", `--remote-debugging-port=${CDP}`, `--user-data-dir=${profile}`,
  `--window-size=${WIDTH},${HEIGHT}`, "--no-first-run", "about:blank",
], { stdio: "ignore" });
let ws;
const out = { app: APP, window: { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1 }, scroll: SCROLL, shots: SHOTS, pages: [], errors: [] };
try {
  let list = [];
  for (let i = 0; i < 40 && !list.some((t) => t.type === "page"); i++) {
    await sleep(250);
    try { list = await (await fetch(`http://localhost:${CDP}/json/list`)).json(); } catch { /* not up yet */ }
  }
  ws = new WebSocket(list.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let next = 0;
  const pending = new Map();
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    if (msg.id && pending.has(msg.id)) { const { ok, no } = pending.get(msg.id); pending.delete(msg.id); msg.error ? no(new Error(msg.error.message)) : ok(msg.result); }
    else if (msg.method === "Runtime.exceptionThrown") out.errors.push(msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((ok, no) => {
    const timer = setTimeout(() => no(new Error("cdp timeout: " + method)), 120000);
    const id = ++next; pending.set(id, { ok: (v) => { clearTimeout(timer); ok(v); }, no: (e) => { clearTimeout(timer); no(e); } });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result?.value;
  };
  const key = async (k) => {
    await send("Input.dispatchKeyEvent", { type: "keyDown", ...k });
    await send("Input.dispatchKeyEvent", { type: "keyUp", ...k });
  };
  // every occurrence of the character in a rendered run (never in the editor): its cell from a Range over the text node,
  // and the part of the window on screen around it — every ancestor with overflow other than visible narrows that part
  const locateAll = (ch) => `(() => { const ch = ${JSON.stringify(ch)}; const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const found = []; let node;
    while ((node = walker.nextNode())) { if (!node.data.includes(ch)) continue;
      const el = node.parentElement; if (!el || el.closest('.cm-editor') || !el.closest('.m-run')) continue;
      const cs = getComputedStyle(el); const clip = { left: 0, top: 0, right: innerWidth, bottom: innerHeight }; const ancestors = [];
      for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
        const s = getComputedStyle(a), ar = a.getBoundingClientRect();
        if (s.overflowX !== 'visible' || s.overflowY !== 'visible') { clip.left = Math.max(clip.left, ar.left); clip.top = Math.max(clip.top, ar.top); clip.right = Math.min(clip.right, ar.right); clip.bottom = Math.min(clip.bottom, ar.bottom); }
        if (a.scrollWidth > a.clientWidth + 1 || a.scrollHeight > a.clientHeight + 1) ancestors.push({ cls: String(a.className).slice(0, 60), overflow: s.overflowX + ' ' + s.overflowY, scrollWidth: a.scrollWidth, clientWidth: a.clientWidth, scrollHeight: a.scrollHeight, clientHeight: a.clientHeight, scrollLeft: a.scrollLeft, scrollTop: a.scrollTop, rect: [ar.left, ar.top, ar.right, ar.bottom].map((v) => Math.round(v)) });
      }
      for (let i = node.data.indexOf(ch); i >= 0; i = node.data.indexOf(ch, i + 1)) {
        const range = document.createRange(); range.setStart(node, i); range.setEnd(node, i + 1); const r = range.getBoundingClientRect(); if (!r.width) continue;
        found.push({ x: r.x, y: r.y, w: r.width, h: r.height, fontFamily: cs.fontFamily, fontSize: cs.fontSize, writingMode: cs.writingMode, run: el.textContent,
                     clip: [clip.left, clip.top, clip.right, clip.bottom].map((v) => Math.round(v)), ancestors }); } }
    return found; })()`;
  // scroll every scrollable ancestor that cuts the character's run (the matrix page may be wider than its pane or taller than the window)
  const scrollIntoView = (ch, occurrence) => `(() => { const ch = ${JSON.stringify(ch)}, k = ${occurrence}; const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node, el = null, n = 0; while ((node = walker.nextNode())) { if (!node.data.includes(ch)) continue; const p = node.parentElement;
      if (p && !p.closest('.cm-editor') && p.closest('.m-run')) { for (let i = node.data.indexOf(ch); i >= 0; i = node.data.indexOf(ch, i + 1)) { if (n++ === k) { el = p; break; } } } if (el) break; }
    if (!el) return null; const done = [];
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      const r = el.getBoundingClientRect(), ar = a.getBoundingClientRect(), m = 24; let dx = 0, dy = 0;
      if (a.scrollWidth > a.clientWidth + 1) { if (r.right > ar.right - m) dx = r.right - (ar.right - m); else if (r.left < ar.left + m) dx = r.left - (ar.left + m); }
      if (a.scrollHeight > a.clientHeight + 1) { if (r.bottom > ar.bottom - m) dy = r.bottom - (ar.bottom - m); else if (r.top < ar.top + m) dy = r.top - (ar.top + m); }
      if (dx || dy) { const before = [a.scrollLeft, a.scrollTop]; a.scrollLeft += dx; a.scrollTop += dy; done.push({ cls: String(a.className).slice(0, 60), by: [Math.round(a.scrollLeft - before[0]), Math.round(a.scrollTop - before[1])] }); }
    } return done; })()`;
  // the rendered run with occurrence k of the character, as an object the debugger can query (which font drew its glyphs)
  const runElement = (ch, occurrence) => `(() => { const ch = ${JSON.stringify(ch)}, k = ${occurrence}; const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let node, el = null, n = 0; while ((node = walker.nextNode())) { if (!node.data.includes(ch)) continue; const p = node.parentElement;
      if (p && !p.closest('.cm-editor') && p.closest('.m-run')) { for (let i = node.data.indexOf(ch); i >= 0; i = node.data.indexOf(ch, i + 1)) { if (n++ === k) { el = p; break; } } } if (el) break; }
    return el || null; })()`;
  const visible = (b) => b.clip[0] <= b.x && b.clip[1] <= b.y && b.clip[2] >= b.x + b.w && b.clip[3] >= b.y + b.h;
  await send("Page.enable");
  await send("Runtime.enable");
  await send("DOM.enable");
  await send("CSS.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1, mobile: false });
  await send("Page.navigate", { url: APP });
  // the proofreading view: an editor and the jump trigger whose title names the current page
  let title = null;
  for (let i = 0; i < 240; i++) {
    await sleep(500);
    title = await ev(`(() => { const b = document.querySelector('button[title*="跳页"]'); return b ? b.title : (document.body.innerText || "").slice(0, 200); })()`);
    if (title && title.startsWith("跳页")) break;
  }
  out.startTitle = title;
  await send("DOM.getDocument", { depth: 0 });           // after navigation: the style domain only knows nodes of the document the debugger has taken
  if (SHOTS) mkdirSync(outPrefix.slice(0, outPrefix.lastIndexOf("/")), { recursive: true });
  for (const t of targets) {
    const started = Date.now();
    await key({ key: "g", code: "KeyG", modifiers: 2, windowsVirtualKeyCode: 71 });
    await sleep(300);
    if (!(await ev(`!!document.querySelector('#page-jump-input')`))) throw new Error("the jump panel did not open");
    await ev(`document.querySelector('#page-jump-input').focus()`);
    await send("Input.insertText", { text: String(t.page) });
    await sleep(200);
    await key({ key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" });
    // wait until every replacement character of this page is in a rendered run (not the editor), then let fonts and overlays settle
    const chars = t.cps.map((c) => String.fromCodePoint(c));
    let found = null;
    for (let i = 0; i < 240 && !found; i++) {
      await sleep(500);
      found = await ev(`(() => { const chars = ${JSON.stringify(chars)}; const runs = [...document.querySelectorAll('.m-run')];
        return runs.length && chars.every((ch) => runs.some((r) => r.textContent.includes(ch))) ? runs.length : null; })()`);
    }
    if (!found) { out.pages.push({ page: t.page, cps: t.cps, found: false }); console.log("@" + t.page, "NOT FOUND in rendered runs"); continue; }
    await sleep(1500);
    await ev(`document.fonts.ready.then(() => true)`);
    await sleep(500);
    // which page the app is on: the first line of the editor and the head of the title bar must name it
    const where = await ev(`({ editorHead: (document.querySelector('.cm-content')?.innerText ?? '').slice(0, 12), titleHead: (document.body.innerText || '').slice(0, 24), jump: document.querySelector('button[title*="跳页"]')?.title ?? null })`);
    const rec = { page: t.page, cps: t.cps, found: true, renderedRuns: found, ...where, onThisPage: where.editorHead.startsWith("@" + t.page) && where.titleHead.includes("@" + t.page), chars: [] };
    if (SHOTS && VIEWS.has(t.page)) {
      const view = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width: WIDTH, height: HEIGHT, scale: VIEW_SCALE } });
      writeFileSync(`${outPrefix}-${t.page}-view.png`, Buffer.from(view.data, "base64"));
      rec.view = `${outPrefix}-${t.page}-view.png`.split("/").slice(-1)[0];
    }
    for (const ch of chars) {
      const entry = { ch, codepoint: "U+" + ch.codePointAt(0).toString(16).toUpperCase(), occurrences: [] };
      const foundBoxes = (await ev(locateAll(ch))) ?? [];
      for (const [k, box0] of foundBoxes.entries()) {
        let box = box0, scrolled = [];
        const visibleAsLoaded = visible(box);
        if (!visibleAsLoaded && SCROLL) {
          scrolled = (await ev(scrollIntoView(ch, k))) ?? [];
          if (scrolled.length) { await sleep(600); box = (await ev(locateAll(ch)))[k]; }
        }
        const occ = { k, visibleAsLoaded, visible: visible(box), x: box.x, y: box.y, w: box.w, h: box.h, fontSize: box.fontSize, fontFamily: box.fontFamily, clip: box.clip, ancestors: box.ancestors, scrolled, run: box.run };
        // the fonts the browser says it drew this run with (a web font of the app is isCustomFont; glyphCount per font)
        const obj = await send("Runtime.evaluate", { expression: runElement(ch, k), returnByValue: false });
        if (obj.result?.objectId) {
          const { nodeId } = await send("DOM.requestNode", { objectId: obj.result.objectId });
          occ.platformFonts = (await send("CSS.getPlatformFontsForNode", { nodeId })).fonts;
        }
        if (SHOTS && occ.visible) {
          const name = `${outPrefix}-${t.page}-${entry.codepoint}-${k + 1}.png`;
          const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: box.x - PAD + (await ev("scrollX")), y: box.y - PAD + (await ev("scrollY")), width: box.w + 2 * PAD, height: box.h + 2 * PAD, scale: CELL_SHOT_SCALE } });
          writeFileSync(name, Buffer.from(shot.data, "base64"));
          occ.screenshot = name.split("/").slice(-1)[0];
          occ.pad = PAD;
        }
        entry.occurrences.push(occ);
      }
      rec.chars.push(entry);
    }
    out.pages.push(rec);
    console.log("@" + t.page, rec.onThisPage ? "" : "NOT ON THIS PAGE", rec.chars.map((c) => `${c.codepoint} ${c.occurrences.map((o) => o.visible ? `${o.w.toFixed(1)}×${o.h.toFixed(1)}px ${o.fontSize}${o.scrolled.length ? " (scrolled)" : ""}` : `NOT VISIBLE (clip ${JSON.stringify(o.clip)})`).join(", ") || "not located"}`).join(" | "), (rec.ms = Date.now() - started, (rec.ms / 1000).toFixed(1) + "s"));
  }
} finally {
  out.viewedPages = out.pages.map((p) => p.page);
  writeFileSync(outPath, JSON.stringify(out, null, 1) + "\n");
  try { ws?.close(); } catch { /* none */ }
  chrome.kill("SIGTERM");
}
