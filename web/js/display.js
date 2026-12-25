// The widget boxes, canvases and native controls of the page (PROTOCOL.md section 2).

import { sanitizeToFragment } from "./sanitize.js";

export const TITLE_H = 32;
const KEEP_VISIBLE = 40;
const MAX_CANVAS = 16384;
const SENT_TEXTS = 16;

const CLOSE_ICON =
  '<svg viewBox="0 0 12 12" width="12" height="12" aria-hidden="true"><path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" fill="none"/></svg>';

// Records the keys that replay asked for and did not find, so the canvas can be drawn again when they arrive.
class ImageMap extends Map {
  misses = null;
  get(key) {
    const v = super.get(key);
    if (v === undefined && this.misses) this.misses.add(key);
    return v;
  }
  has(key) {
    const v = super.has(key);
    if (!v && this.misses) this.misses.add(key);
    return v;
  }
}

function place(el, x, y, w, h) {
  const s = el.style;
  s.left = x + "px";
  s.top = y + "px";
  s.width = w + "px";
  s.height = h + "px";
}

function sameRect(a, b) {
  return !!a && !!b && a[0] === b[0] && a[1] === b[1] && a[2] === b[2] && a[3] === b[3];
}

// Makes the children of `parent` exactly `want`, in order, touching only what differs.
export function reconcile(parent, want) {
  let cur = parent.firstChild;
  for (const n of want) {
    if (n === cur) cur = cur.nextSibling;
    else parent.insertBefore(n, cur);
  }
  while (cur) {
    const next = cur.nextSibling;
    parent.removeChild(cur);
    cur = next;
  }
}

export class Display {
  // `paint`: the module of paint.js. `send(event)`: queues an event for Python.
  constructor({ root, sink, paint, send, dpr, width, height, log }) {
    this.root = root;
    this.sink = sink;
    this.paint = paint;
    this.send = send;
    this.dpr = dpr;
    this.vw = width;
    this.vh = height;
    this.log = log || (() => {});
    this.widgets = new Map();
    this.images = new ImageMap();
    this.rootOrder = [];
    this.rootsDirty = false;
    this.quietFocus = false;
    this.worn = null;
    this.cursorOverride = "";
    this.busy = false;
    this.dirty = false;
    this.pointer = null;
    this.onDragWindow = null;
  }

  setViewport(w, h, dpr) {
    this.vw = w;
    this.vh = h;
    if (dpr !== this.dpr) {
      this.dpr = dpr;
      for (const W of this.widgets.values()) if (W.canvas) this.draw(W);
    }
  }

  // Applies one `ui` batch: rm, w, paint, cmds.
  apply(msg) {
    const focused = document.activeElement;
    if (msg.rm) for (const id of msg.rm) this.remove(id);
    if (msg.w) {
      for (const rec of msg.w) this.update(rec);
      for (const rec of msg.w) {
        const W = this.widgets.get(rec.id);
        if (W) this.syncChildren(W);
      }
    }
    if (msg.paint) for (const p of msg.paint) this.paintWidget(p);
    if (msg.cmds) for (const c of msg.cmds) this.command(c);
    this.flushRoots();
    // A removed control takes the focus with it; the key sink is where an input method can start again.
    if (focused && focused._wid !== undefined && !focused.isConnected && document.activeElement === document.body) this.focus(0);
    this.fitWorn();
    this.updateCursor();
  }

  outer(W) {
    return W.top ? W.top.wrapper : W.el;
  }

  remove(id) {
    const W = this.widgets.get(id);
    if (!W) return;
    this.widgets.delete(id);
    if (this.worn === W) this.unwear(true);
    if (W.top) this.dropTop(W, true);
    W.el.remove();
  }

  update(rec) {
    let W = this.widgets.get(rec.id);
    if (!W) {
      const el = document.createElement("div");
      el.className = "w";
      W = { id: rec.id, rec: null, el, canvas: null, ctx: null, ops: null, pw: 0, ph: 0, misses: null, ctrl: null, kind: "box", top: null, px: 0, py: 0, sent: [], htmlSrc: null };
      this.widgets.set(rec.id, W);
    }
    const old = W.rec;
    W.rec = rec;
    const g = rec.g || [0, 0, 0, 0];
    if (rec.p === 0) {
      this.updateTop(W, rec, g);
    } else {
      if (W.top) this.dropTop(W, false);
      if (!old || !sameRect(old.g, g) || old.p === 0) place(W.el, g[0], g[1], g[2], g[3]);
    }
    const vis = rec.vis !== false;
    const outer = this.outer(W);
    outer.style.display = vis ? "" : "none";
    if (W.top && W.top.dim) W.top.dim.style.display = vis ? "" : "none";
    outer.style.opacity = rec.op === undefined || rec.op === 1 ? "" : String(rec.op);
    this.updateKind(W, rec);
  }

  updateKind(W, rec) {
    const kind = rec.kind || "box";
    if (W.kind !== kind) {
      if (this.worn === W) this.unwear(true);
      if (W.ctrl) {
        W.ctrl.remove();
        W.ctrl = null;
      }
      W.kind = kind;
      W.htmlSrc = null;
      if (kind === "input" || kind === "area") W.ctrl = this.makeEditor(W, kind);
      else if (kind === "html") W.ctrl = this.makeHtml(W);
      if (W.ctrl) W.ctrl._wid = W.id;
    }
    if (!W.ctrl) return;
    if (kind === "html") this.applyHtml(W, rec);
    else this.applyEditor(W, rec);
  }

  makeEditor(W, kind) {
    const c = document.createElement(kind === "input" ? "input" : "textarea");
    c.className = "nc";
    c.spellcheck = false;
    c.setAttribute("autocomplete", "off");
    c.setAttribute("autocapitalize", "off");
    c.setAttribute("autocorrect", "off");
    c._composing = false;
    const report = () => {
      const text = c.value;
      W.sent.push(text);
      if (W.sent.length > SENT_TEXTS) W.sent.shift();
      this.send({ e: "text", id: W.id, text, s: c.selectionStart, end: c.selectionEnd });
    };
    c._report = report;
    c.addEventListener("compositionstart", () => {
      c._composing = true;
    });
    c.addEventListener("compositionend", () => {
      c._composing = false;
      report();
    });
    c.addEventListener("input", (ev) => {
      if (ev.isComposing || c._composing) return;
      report();
    });
    c.addEventListener("focus", () => {
      if (!this.quietFocus) this.send({ e: "focus", id: W.id, on: true });
    });
    c.addEventListener("blur", () => {
      if (!this.quietFocus) this.send({ e: "focus", id: W.id, on: false });
    });
    return c;
  }

  applyEditor(W, rec) {
    const c = W.ctrl;
    const g = rec.g || [0, 0, 0, 0];
    const pad = rec.pad || [0, 0, 0, 0];
    const s = c.style;
    place(c, pad[0], pad[1], Math.max(0, g[2] - pad[0] - pad[2]), Math.max(0, g[3] - pad[1] - pad[3]));
    if (rec.font) s.font = rec.font;
    s.color = rec.color || "";
    s.textAlign = rec.align || "left";
    s.setProperty("--ph", rec.phcolor || "");
    s.setProperty("--selbg", rec.selbg || "");
    s.setProperty("--selfg", rec.selfg || "");
    s.cursor = rec.cur || "";
    c.placeholder = rec.ph || "";
    c.readOnly = !!rec.ro;
    c.disabled = rec.en === false;
    if (W.kind === "input") {
      c.type = rec.pw ? "password" : "text";
      if (rec.mode) c.setAttribute("inputmode", rec.mode);
      else c.removeAttribute("inputmode");
    } else {
      c.wrap = rec.wrap ? "soft" : "off";
    }
    if (rec.maxlen > 0) c.maxLength = rec.maxlen;
    else c.removeAttribute("maxlength");
    if (typeof rec.text === "string") this.syncText(W, rec.text);
  }

  // A record carries the text Python knows. The echo of text the user typed must not overwrite newer typing.
  syncText(W, text) {
    const c = this.worn === W ? this.sink : W.ctrl;
    if (c._composing) return;
    const i = W.sent.indexOf(text);
    if (i >= 0) {
      W.sent.splice(0, i + 1);
      return;
    }
    if (c.value === text) return;
    W.sent.length = 0;
    const focused = document.activeElement === c;
    const s = focused ? c.selectionStart : 0;
    const e = focused ? c.selectionEnd : 0;
    c.value = text;
    if (focused) c.setSelectionRange(Math.min(s, text.length), Math.min(e, text.length));
  }

  makeHtml(W) {
    const c = document.createElement("div");
    c.className = "nc html";
    c.addEventListener("click", (ev) => {
      const a = ev.target instanceof Element ? ev.target.closest("a") : null;
      if (!a || !c.contains(a)) return;
      ev.preventDefault();
      const href = a.getAttribute("href");
      if (href !== null) this.send({ e: "link", id: W.id, href });
    });
    return c;
  }

  applyHtml(W, rec) {
    const c = W.ctrl;
    const s = c.style;
    const pad = rec.pad || [0, 0, 0, 0];
    s.left = "0";
    s.top = "0";
    s.width = "100%";
    s.height = "100%";
    s.padding = `${pad[1]}px ${pad[2]}px ${pad[3]}px ${pad[0]}px`;
    if (rec.font) s.font = rec.font;
    s.color = rec.color || "";
    s.cursor = rec.cur || "";
    c.classList.toggle("sel", !!rec.sel);
    const html = rec.html || "";
    if (html !== W.htmlSrc) {
      W.htmlSrc = html;
      c.replaceChildren(sanitizeToFragment(html));
    }
  }

  syncChildren(W) {
    const want = [];
    if (W.canvas) want.push(W.canvas);
    if (W.ctrl) want.push(W.ctrl);
    const ch = W.rec.ch;
    if (ch) {
      for (const id of ch) {
        const C = this.widgets.get(id);
        if (C) want.push(C.el);
      }
    }
    this.keepFocus(() => reconcile(W.el, want));
  }

  // Moving a DOM node that holds the focus drops the focus; put it back and keep Python out of it.
  keepFocus(fn) {
    const ae = document.activeElement;
    const ctrl = ae && ae._wid !== undefined ? ae : null;
    const sel = ctrl && ctrl.setSelectionRange ? [ctrl.selectionStart, ctrl.selectionEnd] : null;
    const was = this.quietFocus;
    this.quietFocus = true;
    try {
      fn();
      if (ae && ae !== document.activeElement && ae !== document.body && ae.isConnected) {
        ae.focus({ preventScroll: true });
        if (sel) ae.setSelectionRange(sel[0], sel[1]);
      }
    } finally {
      this.quietFocus = was;
    }
    if (ctrl && document.activeElement !== ctrl) this.send({ e: "focus", id: ctrl._wid, on: false });
  }

  // Top-level windows

  updateTop(W, rec, g) {
    const win = rec.win || { type: "popup" };
    const type = win.type || "popup";
    let T = W.top;
    if (T && T.type !== type) {
      this.dropTop(W, false);
      T = null;
    }
    if (!T) {
      T = W.top = { type, wrapper: document.createElement("div"), dim: null, title: null, titleText: null, modal: false, dragging: false };
      this.rootsDirty = true;
      if (type === "dialog") this.buildFrame(W, T);
    }
    // A record that arrives during a title bar drag must not pull the window back.
    if (!T.dragging) {
      W.px = g[0];
      W.py = g[1];
    }
    const w = T.wrapper;
    w.className = "top " + type + (win.shadow ? " shadow" : "");
    if (type === "dialog") {
      if (T.titleText.textContent !== (win.title || "")) T.titleText.textContent = win.title || "";
      if (!T.dragging) place(w, g[0], g[1] - TITLE_H, g[2], g[3] + TITLE_H);
      W.el.style.left = "0px";
      W.el.style.top = TITLE_H + "px";
      W.el.style.width = g[2] + "px";
      W.el.style.height = g[3] + "px";
      const modal = !!win.modal;
      if (modal !== T.modal || (modal && !T.dim)) {
        T.modal = modal;
        if (modal && !T.dim) {
          T.dim = document.createElement("div");
          T.dim.className = "dim";
        }
        if (!modal && T.dim) {
          T.dim.remove();
          T.dim = null;
        }
        this.rootsDirty = true;
      }
    } else {
      place(W.el, g[0], g[1], g[2], g[3]);
    }
    if (!W.el.parentNode && type !== "dialog") w.appendChild(W.el);
    if (!this.rootOrder.includes(W.id)) {
      this.rootOrder.push(W.id);
      this.rootsDirty = true;
    }
  }

  buildFrame(W, T) {
    const title = document.createElement("div");
    title.className = "dlg-title";
    const text = document.createElement("span");
    text.className = "dlg-text";
    const close = document.createElement("button");
    close.className = "dlg-close";
    close.type = "button";
    close.tabIndex = -1;
    close.setAttribute("aria-label", "Close");
    close.innerHTML = CLOSE_ICON;
    close.addEventListener("click", (ev) => {
      ev.preventDefault();
      this.send({ e: "close", id: W.id });
    });
    title.append(text, close);
    T.title = title;
    T.titleText = text;
    T.wrapper.append(title, W.el);
    this.attachDrag(W, T);
  }

  attachDrag(W, T) {
    const title = T.title;
    let drag = null;
    title.addEventListener("pointerdown", (ev) => {
      if (ev.button !== 0 || (ev.target instanceof Element && ev.target.closest(".dlg-close"))) return;
      const wrap = T.wrapper;
      drag = { id: ev.pointerId, sx: ev.clientX, sy: ev.clientY, x0: wrap.offsetLeft, y0: wrap.offsetTop, moved: false };
      T.dragging = true;
      title.setPointerCapture(ev.pointerId);
      title.classList.add("dragging");
    });
    title.addEventListener("pointermove", (ev) => {
      if (!drag || ev.pointerId !== drag.id) return;
      const wrap = T.wrapper;
      const x = Math.min(this.vw - KEEP_VISIBLE, Math.max(KEEP_VISIBLE - wrap.offsetWidth, drag.x0 + ev.clientX - drag.sx));
      const y = Math.min(this.vh - TITLE_H, Math.max(0, drag.y0 + ev.clientY - drag.sy));
      wrap.style.left = x + "px";
      wrap.style.top = y + "px";
      drag.moved = true;
    });
    const end = (ev) => {
      if (!drag || ev.pointerId !== drag.id) return;
      const wrap = T.wrapper;
      const moved = drag.moved;
      drag = null;
      T.dragging = false;
      title.classList.remove("dragging");
      if (!moved) return;
      W.px = wrap.offsetLeft;
      W.py = wrap.offsetTop + TITLE_H;
      this.send({ e: "win-move", id: W.id, x: W.px, y: W.py });
    };
    title.addEventListener("pointerup", end);
    title.addEventListener("pointercancel", end);
  }

  dropTop(W, removing) {
    const T = W.top;
    W.top = null;
    if (T.dim) T.dim.remove();
    if (T.wrapper.contains(W.el) && !removing) T.wrapper.removeChild(W.el);
    T.wrapper.remove();
    this.rootOrder = this.rootOrder.filter((id) => id !== W.id);
    this.rootsDirty = true;
  }

  flushRoots() {
    if (!this.rootsDirty) return;
    this.rootsDirty = false;
    const want = [];
    for (const id of this.rootOrder) {
      const W = this.widgets.get(id);
      if (!W || !W.top) continue;
      if (W.top.dim) want.push(W.top.dim);
      want.push(W.top.wrapper);
    }
    this.keepFocus(() => reconcile(this.root, want));
  }

  // Painting

  paintWidget({ id, w, h, ops }) {
    const W = this.widgets.get(id);
    if (!W) return;
    if (ops === null || ops === undefined) {
      W.ops = null;
      W.misses = null;
      if (W.canvas) {
        W.canvas.remove();
        W.canvas = null;
        W.ctx = null;
      }
      return;
    }
    W.ops = ops;
    W.pw = w;
    W.ph = h;
    if (!W.canvas) {
      const c = document.createElement("canvas");
      c.className = "cv";
      W.canvas = c;
      W.ctx = c.getContext("2d");
      this.syncChildren(W);
    }
    this.draw(W);
  }

  draw(W) {
    const c = W.canvas;
    const ctx = W.ctx;
    const dpr = this.dpr;
    const bw = Math.min(MAX_CANVAS, Math.max(1, Math.round(W.pw * dpr)));
    const bh = Math.min(MAX_CANVAS, Math.max(1, Math.round(W.ph * dpr)));
    c.style.width = W.pw + "px";
    c.style.height = W.ph + "px";
    if (c.width !== bw || c.height !== bh) {
      c.width = bw;
      c.height = bh;
    } else {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, bw, bh);
    }
    const images = this.images;
    W.misses = images.misses = new Set();
    try {
      this.paint.replay(ctx, W.ops, { scale: dpr, images });
    } catch (err) {
      this.log("error", "paint of widget " + W.id + " failed: " + (err && err.stack ? err.stack : err));
    }
    images.misses = null;
    if (W.misses.size === 0) W.misses = null;
  }

  addImage(key, mime, payload) {
    const blob = new Blob([payload], { type: mime });
    const url = URL.createObjectURL(blob);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      this.images.set(key, img);
      for (const W of this.widgets.values()) if (W.canvas && W.misses && W.misses.has(key)) this.draw(W);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      this.log("error", "image " + key + " could not be decoded");
    };
    img.src = url;
  }

  // Commands that touch only the page; the others go to `services`.
  command(c) {
    switch (c.c) {
      case "roots":
        this.rootOrder = c.ids.slice();
        this.rootsDirty = true;
        break;
      case "focus":
        // A control of a window that came in this batch is not in the document before its window is.
        this.flushRoots();
        this.focus(c.id);
        break;
      case "select": {
        const W = this.widgets.get(c.id);
        // The sink that acts for an editor holds what the user is composing; its selection stays as it is.
        const ctrl = W && W !== this.worn && W.ctrl;
        if (ctrl && ctrl.setSelectionRange) ctrl.setSelectionRange(c.s, c.e < 0 ? ctrl.value.length : c.e);
        break;
      }
      case "cursor":
        this.cursorOverride = c.css || "";
        break;
      case "busy":
        this.busy = !!c.on;
        break;
      case "title":
        document.title = c.text;
        break;
      case "image":
        this.addImage(c.key, c.mime, c.text !== undefined ? c.text : c.bytes);
        break;
      case "dirty":
        this.dirty = !!c.on;
        break;
      default:
        if (this.services) this.services.command(c);
        else this.log("warn", "unknown command " + c.c);
    }
  }

  focus(id) {
    const W = id === 0 ? null : this.widgets.get(id);
    if (this.worn && this.worn === W) return;
    this.unwear();
    this.quietFocus = true;
    try {
      if (id === 0) this.sink.focus({ preventScroll: true });
      else if (W && W.ctrl) {
        const editor = (W.kind === "input" || W.kind === "area") && !W.ctrl.readOnly && !W.ctrl.disabled;
        if (editor && this.sink._ime && document.activeElement === this.sink) this.wear(W);
        else W.ctrl.focus({ preventScroll: true });
      }
    } finally {
      this.quietFocus = false;
    }
  }

  // An editor that an input method started.
  //
  // Typing Korean, Japanese or Chinese on a cell starts a composition in the key sink, and Python then opens the
  // editor of the cell. Moving the focus to that editor would end the composition and lose what was typed. So
  // the sink lies over the editor, with its place and look, and acts for it until the editor goes away or the
  // focus goes elsewhere.

  wear(W) {
    const sink = this.sink;
    this.worn = W;
    sink._wid = W.id;
    sink._as = W.kind;
    sink.classList.add("nc", "worn");
    sink.wrap = W.kind === "input" || W.ctrl.wrap === "off" ? "off" : "soft";
    W.ctrl.classList.add("lent");
    W.sent.length = 0;
    this.fitWorn();
    if (!sink._composing) this.reportWorn();
  }

  fitWorn() {
    const W = this.worn;
    if (!W) return;
    const s = this.sink.style;
    const r = W.ctrl.getBoundingClientRect();
    s.cssText = W.ctrl.style.cssText;
    place(this.sink, r.left, r.top, r.width, r.height);
    // One line stands in the middle of an input; a text area starts at its top.
    s.lineHeight = W.kind === "input" ? r.height + "px" : "";
    s.overflow = W.kind === "input" ? "hidden" : "auto";
  }

  reportWorn() {
    const W = this.worn;
    if (!W) return;
    const text = this.sink.value;
    W.sent.push(text);
    if (W.sent.length > SENT_TEXTS) W.sent.shift();
    this.send({ e: "text", id: W.id, text, s: this.sink.selectionStart, end: this.sink.selectionEnd });
  }

  // An input method keeps the last syllable open until the next key. A press elsewhere can make Python close the
  // control before the browser ends that composition, so Python gets the text as it stands first.
  reportComposing(target) {
    const ae = document.activeElement;
    if (!ae || !ae._composing || ae._wid === undefined || ae === target) return;
    if (ae === this.sink) this.reportWorn();
    else ae._report();
  }

  // `gone`: the editor itself goes away, so its text has no reader.
  unwear(gone) {
    const W = this.worn;
    if (!W) return;
    const sink = this.sink;
    if (!gone) {
      if (sink._composing) this.reportWorn();
      W.ctrl.value = sink.value;
      W.ctrl.classList.remove("lent");
    }
    this.worn = null;
    if (sink._composing && document.activeElement === sink) {
      // The browser closes an open composition when its element loses the focus.
      const quiet = this.quietFocus;
      this.quietFocus = true;
      sink.blur();
      sink.focus({ preventScroll: true });
      this.quietFocus = quiet;
    }
    sink.value = "";
    delete sink._wid;
    delete sink._as;
    sink._ime = false;
    sink.classList.remove("nc", "worn");
    sink.removeAttribute("style");
    sink.wrap = "soft";
  }

  // Cursor. Boxes do not take pointer events, so the page finds the widget under the pointer itself.

  setPointer(x, y) {
    this.pointer = x === null ? null : { x, y };
    this.updateCursor();
  }

  cursorAt(x, y) {
    for (let i = this.rootOrder.length - 1; i >= 0; i--) {
      const W = this.widgets.get(this.rootOrder[i]);
      if (!W || !W.top || W.rec.vis === false) continue;
      const type = W.top.type;
      if (type === "tip") continue;
      const g = W.rec.g;
      const lx = x - W.px;
      const ly = y - W.py;
      if (lx >= 0 && ly >= 0 && lx < g[2] && ly < g[3]) return this.deepCursor(W, lx, ly);
      if (type === "dialog") {
        if (lx >= 0 && lx < g[2] && ly >= -TITLE_H && ly < 0) return "";
        if (W.top.modal) return "";
      }
    }
    return "";
  }

  deepCursor(W, lx, ly) {
    const ch = W.rec.ch;
    if (ch) {
      for (let i = ch.length - 1; i >= 0; i--) {
        const C = this.widgets.get(ch[i]);
        if (!C || C.rec.vis === false) continue;
        const g = C.rec.g;
        const x = lx - g[0];
        const y = ly - g[1];
        if (x >= 0 && y >= 0 && x < g[2] && y < g[3]) return this.deepCursor(C, x, y) || W.rec.cur || "";
      }
    }
    return W.rec.cur || "";
  }

  updateCursor() {
    const fixed = this.cursorOverride || (this.busy ? "wait" : "");
    const html = document.documentElement;
    if (fixed) {
      html.style.setProperty("--fixed-cursor", fixed);
      html.classList.add("fixed-cursor");
      return;
    }
    html.classList.remove("fixed-cursor");
    const p = this.pointer;
    const css = p ? this.cursorAt(p.x, p.y) : "";
    if (css !== this.lastCss) {
      this.lastCss = css;
      html.style.cursor = css;
    }
  }

  // Page-space helpers for the input code.

  controlOf(node) {
    const el = node instanceof Element ? node.closest(".nc") : null;
    return el && el._wid !== undefined ? el : null;
  }
}
