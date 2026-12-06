// Read-only rendering check of the newly written glyphs in headless Chrome, against the app's own @font-face rules.
// A static server of this script serves apps/guji-preview-grid/public (the font files as the app ships them) and one
// check page whose <style> holds the @font-face blocks copied verbatim from apps/guji-preview-grid/src/index.css
// (so the URLs and the cache stamps are the app's). No dev server, no editor, no dataset is touched.
//   node browser_check.mjs <expected-ink.json> <out.json> <out-prefix> <hex cp>…
// For every code point: the single family's canvas ink at 220 / 72 / 40 / 24 px; the app's small-text stack at 40 px
// (must give the same ink as the single family); the page's own vertical upright cell and horizontal run at 40 px and
// the 220 px run (dark pixels of a screenshot); and the 220 px canvas ink as a 128 × 128 bitmap compared with
// expected-ink.json (rendered from the font file by Pillow: browser_expected.py): mean nearest distance ≤ 1.2 cells
// (the two rasterisers spread anti-aliasing differently, so overlap alone is not a fair measure; IoU is recorded too).
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { extname, join } from "node:path";

const REPO = "/Users/jwj/workspace/guji-ocr";
const [expectedPath, outPath, outPrefix, ...cpArgs] = process.argv.slice(2);
const PUBLIC = join(REPO, "apps/guji-preview-grid/public");
const CSS = readFileSync(join(REPO, "apps/guji-preview-grid/src/index.css"), "utf8");
const faces = [];
for (const m of CSS.matchAll(/@font-face \{[\s\S]*?\n\}/g)) faces.push(m[0]);
if (faces.length !== 4) throw new Error("expected the four @font-face blocks of index.css, got " + faces.length);
const stack = '"GujiPlane0", "GujiPlane2", "GujiPlaneF", "中华书局宋体00平面", "中华书局宋体02平面", "中华书局宋体15平面", "HanaMinA", serif';
const cps = cpArgs.map((h) => parseInt(h, 16));
const expected = JSON.parse(readFileSync(expectedPath, "utf8"));
const HTTP = 9382, CDP = 9381;
const types = { ".ttf": "font/ttf", ".html": "text/html; charset=utf-8" };
const html = `<!doctype html><meta charset="utf-8"><title>font check</title><style>${faces.join("\n")}
html,body{margin:0;width:3000px;height:1300px;background:#fff;color:#000}
#v{position:absolute;left:0;top:0;writing-mode:vertical-rl;text-orientation:upright;font-family:${stack};font-size:40px;line-height:1}
#h{position:absolute;left:400px;top:0;font-family:${stack};font-size:40px;line-height:1;white-space:nowrap}
#b{position:absolute;left:100px;top:100px;width:2900px;font-family:${stack};font-size:220px;line-height:1}
span{display:inline-block}</style>
<div id="v">${cps.map((c) => `<span>${String.fromCodePoint(c)}</span>`).join("")}</div>
<div id="h">${cps.map((c) => `<span>${String.fromCodePoint(c)}</span>`).join("")}</div>
<div id="b">${cps.map((c) => `<span>${String.fromCodePoint(c)}</span>`).join("")}</div>`;
const server = createServer((req, res) => {
  if (req.url.startsWith("/__fontcheck.html")) { res.writeHead(200, { "content-type": types[".html"] }); res.end(html); return; }
  const file = join(PUBLIC, decodeURIComponent(req.url.split("?")[0]));
  if (!file.startsWith(PUBLIC) || !existsSync(file)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { "content-type": types[extname(file)] || "application/octet-stream", "access-control-allow-origin": "*" });
  res.end(readFileSync(file));
});
await new Promise((ok) => server.listen(HTTP, "127.0.0.1", ok));
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const profile = `/tmp/gpj-cdp-profile-dcfont-${process.pid}`;
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--disable-gpu", "--hide-scrollbars", `--remote-debugging-port=${CDP}`, `--user-data-dir=${profile}`,
  "--window-size=3000,1500", "--no-first-run", "about:blank",
], { stdio: "ignore" });
let ws;
try {
  let targets = [];
  for (let i = 0; i < 40 && !targets.some((t) => t.type === "page"); i++) {
    await sleep(250);
    try { targets = await (await fetch(`http://localhost:${CDP}/json/list`)).json(); } catch { /* not up yet */ }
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
    const timer = setTimeout(() => no(new Error("cdp timeout: " + method)), 120000);
    const id = ++next; pending.set(id, { ok: (v) => { clearTimeout(timer); ok(v); }, no: (e) => { clearTimeout(timer); no(e); } });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text);
    return r.result?.value;
  };
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${HTTP}/__fontcheck.html` });
  await sleep(1500);
  const result = await ev(`(async () => {
    const cps = ${JSON.stringify(cps)};
    const stack = ${JSON.stringify(stack)};
    const familyOf = (cp) => cp > 0xFFFF ? "GujiPlane2" : "GujiPlane0";      // plane2 carries the supplementary planes
    for (const f of ["GujiPlane0", "GujiPlane2"]) await document.fonts.load('40px "' + f + '"', String.fromCodePoint(0x4E00));
    const probe = (font, ch, px) => {
      const c = document.createElement("canvas"); c.width = 480; c.height = 480;
      const ctx = c.getContext("2d", { willReadFrequently: true });
      ctx.font = font.replace(/\\d+px/, px + "px"); ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.fillText(ch, 240, 240);
      const d = ctx.getImageData(0, 0, 480, 480).data;
      let x0 = 480, y0 = 480, x1 = -1, y1 = -1, ink = 0;
      for (let y = 0; y < 480; y++) for (let x = 0; x < 480; x++) if (d[(y * 480 + x) * 4 + 3] > 96) { ink++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; }
      const out = { ink_px: ink, bbox_wh: ink ? [x1 - x0 + 1, y1 - y0 + 1] : null, bits: null };
      if (ink && px === 220) {           // the ink box as a 128 × 128 bitmap, long side 120, centred (the gate's norm_ink)
        const w = x1 - x0 + 1, h = y1 - y0 + 1, sc = Math.min(120 / h, 120 / w), N = 128;
        const c2 = document.createElement("canvas"); c2.width = 480; c2.height = 480;
        const x2 = c2.getContext("2d"); x2.imageSmoothingEnabled = true;
        x2.drawImage(c, x0, y0, w, h, Math.round((N - w * sc) / 2), Math.round((N - h * sc) / 2), Math.max(1, Math.round(w * sc)), Math.max(1, Math.round(h * sc)));
        const e = x2.getImageData(0, 0, N, N).data; let s = "";
        for (let i = 0; i < N * N; i++) s += e[i * 4 + 3] > 96 ? "1" : "0";
        out.bits = s;
      }
      return out;
    };
    const rows = [];
    for (const cp of cps) {
      const ch = String.fromCodePoint(cp), fam = familyOf(cp);
      await document.fonts.load('220px "' + fam + '"', ch);
      const single = { 220: probe('220px "' + fam + '"', ch, 220), 72: probe('72px "' + fam + '"', ch, 72), 40: probe('40px "' + fam + '"', ch, 40), 24: probe('24px "' + fam + '"', ch, 24) };
      const stacked = probe('40px ' + stack, ch, 40);
      rows.push({ cp, family: fam, single, stacked, loaded: [...document.fonts].filter((f) => f.family.replace(/"/g, "") === fam).map((f) => f.status) });
    }
    return { rows, faces: [...document.fonts].map((f) => [f.family, f.status]), ua: navigator.userAgent, platform: navigator.platform };
  })()`);
  // the page itself, laid out by Chrome: the same characters upright in a vertical column (writing-mode: vertical-rl)
  // and in a horizontal line at 40 px, and at 220 px; one screenshot, read back in the page, dark pixels per span
  mkdirSync(outPrefix.slice(0, outPrefix.lastIndexOf("/")), { recursive: true });
  await ev("document.fonts.ready.then(() => true)");
  const size = await ev("(() => { const r = document.documentElement.getBoundingClientRect(); return [Math.ceil(r.width), Math.ceil(r.height)]; })()");
  const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width: Math.min(3000, size[0]), height: Math.min(1400, size[1]), scale: 1 } });
  const png = Buffer.from(shot.data, "base64");
  writeFileSync(outPrefix + "-page.png", png);
  const dark = await ev(`(async () => {
    const img = new Image(); img.src = "data:image/png;base64,${shot.data}"; await img.decode();
    const c = document.createElement("canvas"); c.width = img.width; c.height = img.height;
    const x = c.getContext("2d", { willReadFrequently: true }); x.drawImage(img, 0, 0);
    const d = x.getImageData(0, 0, c.width, c.height).data;
    const count = (sel) => [...document.querySelectorAll(sel)].map((s) => { const r = s.getBoundingClientRect(); let n = 0;
      for (let y = Math.max(0, Math.floor(r.y)); y < Math.min(c.height, Math.ceil(r.y + r.height)); y++)
        for (let px = Math.max(0, Math.floor(r.x)); px < Math.min(c.width, Math.ceil(r.x + r.width)); px++) {
          const i = (y * c.width + px) * 4; if (d[i] + d[i + 1] + d[i + 2] < 3 * 160) n++; }
      return n; });
    return { v: count("#v span"), h: count("#h span"), b: count("#b span"), size: [c.width, c.height], devicePixelRatio };
  })()`);
  const iou = (a, b) => { let both = 0, either = 0; for (let i = 0; i < a.length; i++) { if (a[i] === "1" && b[i] === "1") both++; if (a[i] === "1" || b[i] === "1") either++; } return either ? both / either : 1; };
  // symmetric mean nearest distance between two 128 × 128 bitmaps (the gate's chamfer on this grid; 1 = one cell)
  const N = 128;
  const toInk = (to) => { const d = new Float32Array(N * N).fill(1e9), q = [];
    for (let i = 0; i < N * N; i++) if (to[i] === "1") { d[i] = 0; q.push(i); }
    for (let h = 0; h < q.length; h++) { const i = q[h], x = i % N, y = (i / N) | 0;
      for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) { const nx = x + dx, ny = y + dy; if (nx < 0 || ny < 0 || nx >= N || ny >= N) continue;
        const j = ny * N + nx; if (d[j] > d[i] + 1) { d[j] = d[i] + 1; q.push(j); } } }
    return d; };
  const meanTo = (from, d) => { let s = 0, n = 0; for (let i = 0; i < N * N; i++) if (from[i] === "1") { s += d[i]; n++; } return n ? s / n : 0; };
  const chamfer = (a, b) => 0.5 * (meanTo(a, toInk(b)) + meanTo(b, toInk(a)));
  result.page = dark;
  result.rows.forEach((r, i) => {
    const key = "U+" + r.cp.toString(16).toUpperCase();
    r.expected_iou_220 = expected[key] ? +iou(r.single[220].bits || "", expected[key]).toFixed(4) : null;
    r.expected_chamfer_220 = expected[key] ? +chamfer(r.single[220].bits || "", expected[key]).toFixed(3) : null;
    r.stack_equals_single_40 = r.stacked.ink_px === r.single[40].ink_px;
    r.page_ink = { vertical_40: dark.v[i], horizontal_40: dark.h[i], horizontal_220: dark.b[i] };
    r.pass = r.single[220].ink_px > 0 && r.single[24].ink_px > 0 && r.stack_equals_single_40 && r.expected_chamfer_220 !== null && r.expected_chamfer_220 <= 1.2
      && dark.v[i] > 0 && Math.abs(dark.v[i] - dark.h[i]) <= 0.15 * Math.max(dark.v[i], dark.h[i]);
  });
  result.rows.forEach((r) => { delete r.single[220].bits; });          // the bitmaps are recomputed on every run; the numbers stay
  result.check = { stack, cache_stamps: faces.map((f) => (f.match(/\?v=([^"]+)"/) || [null, null])[1]), passed: result.rows.filter((r) => r.pass).length, total: result.rows.length, errors };
  writeFileSync(outPath, JSON.stringify(result, null, 1) + "\n");
  console.log(JSON.stringify(result.check));
  for (const r of result.rows) console.log("U+" + r.cp.toString(16).toUpperCase(), r.family, [220, 72, 40, 24].map((p) => r.single[p].ink_px).join("/"), "page v/h/220", r.page_ink.vertical_40, r.page_ink.horizontal_40, r.page_ink.horizontal_220, "iou", r.expected_iou_220, r.pass ? "ok" : "FAIL");
} finally {
  try { ws?.close(); } catch { /* none */ }
  chrome.kill("SIGTERM");
  server.close();
}
