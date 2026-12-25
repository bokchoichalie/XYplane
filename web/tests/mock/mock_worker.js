// A stand-in for js/worker.js, used by the page with ?mock=1. It speaks the worker side of PROTOCOL.md in plain
// JavaScript so every message type and event can be tried without Pyodide.
// The only paint format knowledge is in `rect` and `RECT_OP`: adapt it if js/paint.js names its ops differently.

const RECT_OP = (x, y, w, h, fill, stroke) => ({ o: "rect", x, y, w, h, fill, stroke });

let header;
let data;
let nextRid = 1;
let ev_count = 0;
const decoder = new TextDecoder();

const state = {
  vw: 800, vh: 600,
  pressed: false, hover: 0, clicks: 0,
  dialog: null, popup: false,
  lines: [],
  lastOpsOfButton: null,
};

let batch = null;
const beginBatch = () => (batch = { w: [], rm: [], paint: [], cmds: [] });
const flush = () => {
  const b = {};
  for (const k of ["w", "rm", "paint", "cmds"]) if (batch[k].length) b[k] = batch[k];
  batch = null;
  if (Object.keys(b).length) postMessage({ t: "ui", ...b });
};
const log = (text) => postMessage({ t: "log", level: "log", text: "[mock] " + text });

function rec(id, p, g, extra) {
  return { id, p, g, vis: true, kind: "box", ch: [], cur: "", ...extra };
}
function paintBox(id, w, h, ops) {
  batch.paint.push({ id, w, h, ops });
}

// Reading events: exactly the loop of PROTOCOL.md section 3.
let taken = 0;
let told = 0;
function waitEvent(timeoutMs) {
  const parts = [];
  for (;;) {
    while (Atomics.load(header, 0) !== 1) {
      if (!parts.length && told !== taken) {
        told = taken;
        postMessage({ t: "idle", n: taken });
      }
      if (Atomics.wait(header, 0, 0, timeoutMs < 0 ? Infinity : timeoutMs) === "timed-out") return null;
    }
    const n = header[1];
    const more = header[2];
    parts.push(data.slice(0, n));
    Atomics.store(header, 0, 0);
    postMessage({ t: "ack", n: taken });
    told = taken;
    if (!more) break;
  }
  taken++;
  const bytes = new Uint8Array(parts.reduce((a, p) => a + p.length, 0));
  let o = 0;
  for (const p of parts) {
    bytes.set(p, o);
    o += p.length;
  }
  return JSON.parse(decoder.decode(bytes));
}

// A request blocks like Python does; events that arrive meanwhile are handled in the nested wait.
function request(kind, args) {
  const rid = nextRid++;
  postMessage({ t: "req", rid, kind, ...args });
  for (;;) {
    const ev = waitEvent(-1);
    if (ev.e === "reply" && ev.rid === rid) return ev.result;
    handle(ev);
  }
}

function legend() {
  return (
    "<b>XYplane display demo</b><br>" +
    "Press the blue box. Click the green box for a dialog, the orange box for a popup.<br>" +
    "Keys (key sink focused): d download, o open file, s save file, f fonts, v clipboard, x download PNG, " +
    "y copy text, t title.<br>" +
    '<a href="https://example.invalid/docs">A link</a> <a href="javascript:alert(1)">unsafe</a>' +
    '<table border="1" cellspacing="0" cellpadding="3"><tr><th>col</th><th>value</th></tr>' +
    `<tr><td>clicks</td><td>${state.clicks}</td></tr><tr><td>events</td><td>${ev_count}</td></tr></table>` +
    '<script>document.title="pwned"<\/script><img src="x" onerror="document.title=\'pwned\'">' +
    "<hr><pre>" +
    state.lines.map((l) => l.replace(/[<&]/g, (c) => (c === "<" ? "&lt;" : "&amp;"))).join("\n") +
    "</pre>"
  );
}

function note(text) {
  state.lines.push(text);
  if (state.lines.length > 12) state.lines.shift();
  sendHtml();
}
function sendHtml() {
  if (!batch) beginBatch();
  batch.w.push(rec(5, 1, [280, 20, 300, 180], { kind: "html", html: legend(), font: "12px sans-serif", color: "#0B2242", pad: [6, 6, 6, 6], sel: true }));
}

function buildMain() {
  const ch = [2, 3, 4, 5, 6, 7];
  batch.w.push(rec(1, 0, [0, 0, state.vw, state.vh], { ch, win: { type: "main", title: "XYplane", modal: false, shadow: false } }));
  batch.w.push(rec(2, 1, [20, 20, 140, 32], { cur: "pointer" }));
  batch.w.push(rec(3, 1, [20, 70, 240, 28], { kind: "input", text: "hello", ph: "type here", ro: false, en: true, pw: false, align: "left", font: "13px sans-serif", color: "#0B2242", phcolor: "#8A9BB2", selbg: "#C8E8EE", selfg: "#0B2242", pad: [6, 2, 6, 2], maxlen: 0, mode: "" }));
  batch.w.push(rec(4, 1, [20, 110, 240, 90], { kind: "area", text: "multi\nline", ph: "", ro: false, en: true, font: "13px sans-serif", color: "#0B2242", phcolor: "#8A9BB2", selbg: "#C8E8EE", selfg: "#0B2242", pad: [6, 4, 6, 4], wrap: true, maxlen: 0 }));
  sendHtml();
  batch.w.push(rec(6, 1, [20, 220, 140, 32], { cur: "pointer" }));
  batch.w.push(rec(7, 1, [180, 220, 140, 32], { cur: "crosshair" }));
  paintBox(1, state.vw, state.vh, [RECT_OP(0, 0, state.vw, state.vh, "#FFFFFF")]);
  paintBox(2, 140, 32, buttonOps(state.pressed));
  paintBox(3, 240, 28, [RECT_OP(0.5, 0.5, 239, 27, "#FFFFFF", "#CBD8E6")]);
  paintBox(4, 240, 90, [RECT_OP(0.5, 0.5, 239, 89, "#FFFFFF", "#CBD8E6")]);
  paintBox(5, 300, 180, [RECT_OP(0.5, 0.5, 299, 179, "#F8FAFD", "#DDE6F0")]);
  paintBox(6, 140, 32, [RECT_OP(0, 0, 140, 32, "#2E9E6B")]);
  paintBox(7, 140, 32, [RECT_OP(0, 0, 140, 32, "#FF6D1A")]);
  batch.cmds.push({ c: "roots", ids: rootIds() });
}
const buttonOps = (pressed) => [RECT_OP(0, 0, 140, 32, pressed ? "#07667A" : "#0992AA")];
const rootIds = () => [1, ...(state.dialog ? [8] : []), ...(state.popup ? [10] : [])];

function dialogRecords() {
  const g = state.dialog;
  batch.w.push(rec(8, 0, g, { ch: [9], win: { type: "dialog", title: "Demo dialog", modal: true, shadow: true } }));
  batch.w.push(rec(9, 8, [110, 100, 100, 28], { cur: "pointer" }));
  paintBox(8, g[2], g[3], [RECT_OP(0, 0, g[2], g[3], "#F8FAFD")]);
  paintBox(9, 100, 28, [RECT_OP(0, 0, 100, 28, "#0992AA")]);
}
function openDialog() {
  state.dialog = [200, 150, 320, 160];
  dialogRecords();
  batch.cmds.push({ c: "roots", ids: rootIds() });
}
function closeDialog() {
  state.dialog = null;
  batch.rm.push(8, 9);
  batch.cmds.push({ c: "roots", ids: rootIds() }, { c: "focus", id: 0 });
}
function setPopup(on) {
  if (state.popup === on) return;
  state.popup = on;
  if (on) {
    batch.w.push(rec(10, 0, [180, 258, 140, 60], { win: { type: "popup", title: "", modal: false, shadow: true } }));
    paintBox(10, 140, 60, [RECT_OP(0, 0, 140, 60, "#FFFFFF", "#CBD8E6")]);
  } else {
    batch.rm.push(10);
  }
  batch.cmds.push({ c: "roots", ids: rootIds() });
}

const inside = (x, y, r) => x >= r[0] && y >= r[1] && x < r[0] + r[2] && y < r[1] + r[3];

function onMouse(ev) {
  const d = state.dialog;
  if (d) {
    // The dialog is modal: only its own button counts.
    if (ev.type === "down" && inside(ev.x, ev.y, [d[0] + 110, d[1] + 100, 100, 28])) closeDialog();
    return;
  }
  if (ev.type === "down") {
    if (inside(ev.x, ev.y, [20, 20, 140, 32])) {
      state.pressed = true;
      paintBox(2, 140, 32, buttonOps(true));
      batch.cmds.push({ c: "cursor", css: "grabbing" });
    } else if (inside(ev.x, ev.y, [20, 220, 140, 32])) openDialog();
    else if (inside(ev.x, ev.y, [180, 220, 140, 32])) setPopup(!state.popup);
    else if (state.popup) setPopup(false);
  } else if (ev.type === "up" && state.pressed) {
    state.pressed = false;
    paintBox(2, 140, 32, buttonOps(false));
    batch.cmds.push({ c: "cursor", css: "" });
    if (inside(ev.x, ev.y, [20, 20, 140, 32])) {
      state.clicks++;
      note("click " + state.clicks);
    }
  }
}

const PNG_OPS = [RECT_OP(0, 0, 64, 32, "#0992AA"), RECT_OP(8, 8, 16, 16, "#FF6D1A")];

function onKey(ev) {
  if (ev.type !== "down") return;
  note(`key ${ev.key} code=${ev.code} text=${JSON.stringify(ev.text)} m=${ev.m} id=${ev.id}${ev.rep ? " rep" : ""}`);
  if (ev.id !== 0) return;
  const k = ev.key;
  if (k === "d") batch.cmds.push({ c: "download", name: "demo.txt", mime: "text/plain", bytes: new TextEncoder().encode("XYplane demo\n") });
  else if (k === "x") batch.cmds.push({ c: "download-ops", name: "demo.png", fmt: "png", w: 64, h: 32, scale: 2, ops: PNG_OPS, bg: "#FFFFFF", quality: 0.9 });
  else if (k === "y") batch.cmds.push({ c: "copy-text", text: "copied from the demo" });
  else if (k === "t") batch.cmds.push({ c: "title", text: "XYplane demo " + ev_count });
  else if (k === "o") {
    flush();
    beginBatch();
    const r = request("open-file", { title: "Open", accept: [".csv", ".txt"], multiple: true });
    note("open-file " + JSON.stringify(r));
  } else if (k === "s") {
    flush();
    beginBatch();
    note("save-file " + JSON.stringify(request("save-file", { title: "Save", name: "demo.xyp", accept: [".xyp"], mime: "application/octet-stream" })));
  } else if (k === "f") {
    flush();
    beginBatch();
    note("fonts " + JSON.stringify(request("fonts", { candidates: ["Segoe UI", "Segoe UI Variable Text", "Arial", "No Such Font 9"] })));
  } else if (k === "v") {
    flush();
    beginBatch();
    note("clipboard " + JSON.stringify(request("clipboard-text", {})));
  }
}

function handle(ev) {
  ev_count++;
  if (!batch) beginBatch();
  switch (ev.e) {
    case "viewport":
      state.vw = ev.w;
      state.vh = ev.h;
      buildMain();
      break;
    case "mouse":
      onMouse(ev);
      break;
    case "key":
      onKey(ev);
      break;
    case "text":
      note(`text id=${ev.id} ${JSON.stringify(ev.text)} sel=${ev.s}-${ev.end}`);
      break;
    case "focus":
      note(`focus id=${ev.id} on=${ev.on}`);
      break;
    case "link":
      note("link " + ev.href);
      break;
    case "close":
      if (ev.id === 8) closeDialog();
      break;
    case "win-move":
      if (state.dialog) {
        state.dialog = [ev.x, ev.y, state.dialog[2], state.dialog[3]];
        dialogRecords();
      }
      note(`win-move ${ev.x},${ev.y}`);
      break;
    case "blur":
      setPopup(false);
      break;
    case "wheel":
      note(`wheel ${ev.dx.toFixed(1)},${ev.dy.toFixed(1)} m=${ev.m}`);
      break;
    case "context":
      note(`context ${ev.x},${ev.y}`);
      break;
    case "paste":
      note("paste " + JSON.stringify(ev.text));
      break;
    case "drop-files":
      note("drop " + ev.files.map((f) => f.name).join(","));
      break;
    case "visible":
      note("visible " + ev.on);
      break;
    case "leave":
      break;
  }
  if (batch && ev.e !== "mouse" && ev.e !== "leave") sendHtmlOnce();
  if (batch) flush();
}
function sendHtmlOnce() {
  if (!batch.w.some((r) => r.id === 5)) sendHtml();
}

onmessage = ({ data: m }) => {
  if (m.t !== "init") return;
  header = new Int32Array(m.sab, 0, 4);
  data = new Uint8Array(m.sab, 16);
  state.vw = m.w;
  state.vh = m.h;
  postMessage({ t: "boot", text: "Starting the mock worker", pct: 50 });
  beginBatch();
  buildMain();
  flush();
  postMessage({ t: "boot", text: "Ready", pct: 100 });
  postMessage({ t: "ready" });
  for (;;) handle(waitEvent(-1));
};
