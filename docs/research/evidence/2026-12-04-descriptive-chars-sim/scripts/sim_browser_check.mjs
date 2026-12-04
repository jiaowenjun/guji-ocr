// Simulated replenishment, browser check (read-only): load the DISPOSABLE font copies in headless Chrome with the same
// stack order the preview app declares for small text (GujiPlane0, GujiPlane2, GujiPlaneF) and
//   (1) prove every target glyph is rendered from the copy: the stack rendering must equal the copy's own rendering,
//       and must differ from what the production font gives for the same codepoint (still .notdef there);
//   (2) render every patched line with the stack (28 px small-text size and the editor's 15 px) for a screenshot.
// Drives Chrome over CDP like tools/fonts/cdp_font_verify.mjs. Serves a temp dir of symlinks on a local port of its own;
// the dev server and the production fonts are untouched.
//   node sim_browser_check.mjs <run-dir> <sim-dir> <out-dir>
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, readFileSync, rmSync, symlinkSync, existsSync } from "node:fs";
import { join, resolve } from "node:path";
import http from "node:http";

const [runDir, simDir, outDir, portArg] = process.argv.slice(2).map((a, i) => (i < 3 ? resolve(a) : a));   // symlinks need absolute targets
const REPO = "/Users/jwj/workspace/guji-ocr", PROD = join(REPO, "apps/guji-preview-grid/public/fonts");
const targets = JSON.parse(readFileSync(join(runDir, "compose.json"), "utf8")).filter((t) => !t.error);
const rep = JSON.parse(readFileSync(join(simDir, "patch-index.json"), "utf8")).replacements;
const PORT = Number(portArg || 8791), DBG = PORT + 2100, WIDTH = 760, PER_IMAGE = 15;
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const site = "/tmp/sim/browser-check-site";
rmSync(site, { recursive: true, force: true });
mkdirSync(join(site, "f"), { recursive: true }); mkdirSync(join(site, "p"));
for (const n of ["guji-plane0.ttf", "guji-plane2.ttf"]) { symlinkSync(join(simDir, "fonts", n), join(site, "f", n)); symlinkSync(join(PROD, n), join(site, "p", n)); }
symlinkSync(join(PROD, "guji-planef.ttf"), join(site, "f", "guji-planef.ttf"));
const rows = [];
for (const t of [...targets].sort((a, b) => (a.cat === b.cat ? parseInt(a.code.slice(2), 16) - parseInt(b.code.slice(2), 16) : a.cat === "D" ? -1 : 1))) {
  const e = rep.find((x) => x.codepoint === t.code);
  const line = readFileSync(join(simDir, "annotations", `${String(e.page).padStart(4, "0")}.gj`), "utf8").split("\n")[e.line - 1].replace(/\/\/.*$/, "").replace(/\*/g, "\u3000");
  const a = e.column - 1, s = Math.max(0, a - 10);
  rows.push({ ch: String.fromCodePoint(parseInt(t.code.slice(2), 16)), cp: t.code, ids: t.ids, cat: t.cat, page: e.page, line: e.line, font: t.cat === "D" ? "P0" : "P2", pre: line.slice(s, a), post: line.slice(a + e.after.length, a + e.after.length + 10) });
}
const cell = (r, cls) => `<td><div class="${cls}">${esc(r.pre)}<span class="target">${esc(r.ch)}</span>${esc(r.post)}</div></td>`;
const doc = `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><title>模擬補錄：瀏覽器字體核對</title>
<style>
@font-face{font-family:SimP0;src:url("f/guji-plane0.ttf")} @font-face{font-family:SimP2;src:url("f/guji-plane2.ttf")}
@font-face{font-family:SimF;src:url("f/guji-planef.ttf")} @font-face{font-family:ProdP0;src:url("p/guji-plane0.ttf")} @font-face{font-family:ProdP2;src:url("p/guji-plane2.ttf")}
body{font-family:-apple-system,"PingFang SC","Hiragino Sans GB",sans-serif;margin:12px;background:#fff;color:#222}
table{border-collapse:collapse} td{border:1px solid #ddd;padding:4px 10px;vertical-align:middle;font-size:14px}
.g{font-size:120px;line-height:1.15;width:150px;text-align:center} .sim{font-family:SimP0,SimP2} .prod{font-family:ProdP0,ProdP2}
.v{writing-mode:vertical-rl;text-orientation:upright;font-family:SimP0,SimP2,SimF;font-size:28px;height:300px;line-height:1.25}
.e{writing-mode:vertical-rl;text-orientation:upright;font-family:SimP0,SimP2,SimF;font-size:15px;height:300px;line-height:1.5}
.target{background:#fdd} h1{font-size:18px}
</style></head><body><h1>模擬補錄：瀏覽器（Chrome）載入字體副本核對——每行：字位與 IDS｜副本字形｜正式字體同一字位（應為空框）｜修復後該行以小字字體棧渲染（28 px，紅底為目標字）｜編輯器字號（15 px）</h1>
<table>${rows.map((r) => `<tr><td>${esc(r.cp)}<br>${esc(r.ids)}<br>@${r.page} L${r.line}<br>${r.font === "P0" ? "plane0 副本" : "plane2 副本"}</td><td class="g sim">${esc(r.ch)}</td><td class="g prod">${esc(r.ch)}</td>${cell(r, "v")}${cell(r, "e")}</tr>`).join("")}</table>
</body></html>`;
writeFileSync(join(site, "check.html"), doc);
const types = { ".html": "text/html; charset=utf-8", ".ttf": "font/ttf" }, served = [];
const server = http.createServer((req, res) => {
  const mark = (status) => served.push([req.url, status]);
  const p = join(site, decodeURIComponent(new URL(req.url, "http://x").pathname));
  if (!p.startsWith(site)) { res.writeHead(403); mark(403); return res.end(); }
  try {
    const data = readFileSync(p); mark(`${200} ${data.length}`);
    res.writeHead(200, { "content-type": types[p.slice(p.lastIndexOf("."))] ?? "application/octet-stream", "cache-control": "no-store" }); res.end(data);
  } catch (e) { res.writeHead(404); mark(`404 ${e.code}`); res.end("not found"); }
});
await new Promise((ok, no) => { server.once("error", no); server.listen(PORT, "127.0.0.1", ok); });
const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
const profile = `/tmp/sim/chrome-profile-${process.pid}`;
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--disable-gpu", "--hide-scrollbars", `--remote-debugging-port=${DBG}`, `--user-data-dir=${profile}`, `--window-size=${WIDTH},1000`, "--no-first-run", "about:blank",
], { stdio: "ignore" });
let result = null, version = "";
try {
  let list = [];
  for (let i = 0; i < 80 && !list.some((t) => t.type === "page"); i++) {
    await sleep(250);
    try { list = await (await fetch(`http://127.0.0.1:${DBG}/json/list`)).json(); } catch { /* not up yet */ }
    try { if (!version) version = (await (await fetch(`http://127.0.0.1:${DBG}/json/version`)).json())["Browser"]; } catch { /* not up yet */ }
  }
  const page = list.find((t) => t.type === "page");
  if (!page) throw new Error("chrome did not expose a page");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let next = 0; const pending = new Map(); const errors = [];
  ws.onmessage = ({ data }) => {
    const msg = JSON.parse(data);
    if (msg.id && pending.has(msg.id)) { const { ok, no } = pending.get(msg.id); pending.delete(msg.id); msg.error ? no(new Error(msg.error.message)) : ok(msg.result); }
    else if (msg.method === "Runtime.exceptionThrown") errors.push(msg.params.exceptionDetails.exception?.description ?? msg.params.exceptionDetails.text);
    else if (msg.method === "Log.entryAdded" && ["error", "warning"].includes(msg.params.entry.level)) errors.push(`[${msg.params.entry.source}] ${msg.params.entry.text}`);
  };
  const send = (method, params = {}, ms = 180000) => new Promise((ok, no) => {
    const timer = setTimeout(() => no(new Error("cdp timeout: " + method)), ms);
    const id = ++next; pending.set(id, { ok: (v) => { clearTimeout(timer); ok(v); }, no: (e) => { clearTimeout(timer); no(e); } });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) { console.error("served:", JSON.stringify(served), "\nlog:", JSON.stringify(errors.slice(0, 8), null, 1)); throw new Error(r.exceptionDetails.exception?.description ?? r.exceptionDetails.text); }
    return r.result?.value;
  };
  await send("Page.enable"); await send("Runtime.enable"); await send("Log.enable");
  await send("Page.navigate", { url: `http://127.0.0.1:${PORT}/check.html` });
  await sleep(500);
  const url = `http://127.0.0.1:${PORT}/check.html`;
  result = await ev(`(async () => {
    if (location.href !== ${JSON.stringify(url)}) throw new Error('page not loaded: ' + location.href);
    const T = ${JSON.stringify(rows.map((r) => ({ ch: r.ch, cp: r.cp, font: r.font })))};
    function sig(ch, fam, size) {
      const c = document.createElement("canvas"); c.width = c.height = size * 2 + 20; const x = c.getContext("2d");
      x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.font = size + "px " + fam; x.fillStyle = "#000"; x.textBaseline = "middle"; x.textAlign = "center";
      x.fillText(ch, c.width / 2, size + 10); const d = x.getImageData(0, 0, c.width, c.height).data; let ink = 0, h = 0;
      for (let i = 0; i < d.length; i += 4) if (d[i] < 250) { ink++; h = (h * 31 + (255 - d[i])) >>> 0; }
      return [ink, h];
    }
    const fams = ["SimP0", "SimP2", "SimF", "ProdP0", "ProdP2"];
    await Promise.all(fams.map((f) => document.fonts.load("120px " + f, "字\\uE000")));
    await document.fonts.ready;
    const out = { url: location.href, fonts: Object.fromEntries(fams.map((f) => [f, [...document.fonts].filter((x) => x.family === f).map((x) => x.status)])), rows: [] };
    for (const t of T) {
      const sim = "Sim" + t.font, prod = "Prod" + t.font, stack = "SimP0, SimP2, SimF";
      const a = sig(t.ch, sim, 120), b = sig(t.ch, prod, 120), c = sig(t.ch, stack, 120);
      out.rows.push({ cp: t.cp, sim_ink: a[0], prod_ink: b[0], stack_equals_copy: c[0] === a[0] && c[1] === a[1], prod_differs: b[0] !== a[0] || b[1] !== a[1],
        small: [64, 40, 28, 15].map((s) => [sig(t.ch, stack, s)[0], sig(t.ch, sim, s)[0]]) });
    }
    return out;
  })()`);
  result.runtime_errors = errors.slice(0, 12); result.served = served;
  await sleep(600);
  // two images of about PER_IMAGE rows each, clipped on real row positions
  const cuts = await ev(`(() => { const bs = [...document.querySelectorAll("tr")].map((tr) => Math.round(tr.getBoundingClientRect().bottom) + 8); const half = bs[${PER_IMAGE} - 1];
    return [[0, half], [half - 40, bs[bs.length - 1]]]; })()`);
  mkdirSync(outDir, { recursive: true });
  for (const [i, [y, y1]] of cuts.entries()) {
    const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y, width: WIDTH, height: y1 - y, scale: 1 }, captureBeyondViewport: true });
    writeFileSync(join(outDir, `browser-check-${i + 1}.png`), Buffer.from(shot.data, "base64"));
  }
  result.images = cuts.map(([y, y1], i) => ({ file: `browser-check-${i + 1}.png`, y_from: y, height: y1 - y }));
  ws.close();
  if (!result.rows) { console.log(JSON.stringify({ version, errors: result.runtime_errors, served }, null, 1)); throw new Error("page probe failed"); }
  const failed = result.rows.filter((r) => !(r.sim_ink > 0 && r.stack_equals_copy && r.prod_differs)).map((r) => r.cp);
  Object.assign(result, { operation: "simulation-only", browser: version, fonts_dir: join(simDir, "fonts"),
    stack: "SimP0（plane0 副本）→ SimP2（plane2 副本）→ SimF（planef 正式）",
    criterion: "副本字形有墨跡；字棧渲染與副本逐像素一致；正式字體同字位的渲染與副本不同（正式字體還沒有這個字形：PUA 畫成空白、C 類是空框或系統字體回退）", failed });
  writeFileSync(join(outDir, "browser-check.json"), JSON.stringify(result, null, 1));
} finally {
  const exited = new Promise((ok) => chrome.once("exit", ok));
  chrome.kill("SIGTERM");
  await Promise.race([exited, sleep(5000)]);      // Chrome keeps writing its profile for a moment after SIGTERM
  server.close();
  try { rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* profile left in /tmp */ }
}
if (!result) throw new Error("no result from the page");
console.log(JSON.stringify({ browser: version, fonts: result.fonts, failed: result.failed }, null, 1), " | images", result.images.map((i) => `${i.file} ${WIDTH}x${i.height}`).join(", "));
for (const r of result.rows) console.log(r.cp, "ink", r.sim_ink, "prod", r.prod_ink, "stack=copy", r.stack_equals_copy, "prod differs", r.prod_differs, "small", r.small.map((s) => s[0]).join("/"));
