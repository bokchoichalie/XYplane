// Page services: downloads, clipboard, file pickers and fonts (PROTOCOL.md section 2, `req` and download commands).

const SETTINGS_KEY = "xyplane.settings";
const GENERIC_FONTS = new Set(["serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-sans-serif", "ui-serif", "ui-monospace"]);

export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.hidden = true;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

// A bare extension list as the file pickers want it; entries a picker would reject are dropped.
export function cleanExtensions(accept) {
  return (accept || []).filter((x) => /^\.[A-Za-z0-9]{1,15}$/.test(x));
}

export function isOpenableUrl(url) {
  return /^(https?:|mailto:)/i.test(String(url).trim());
}

export function isCancel(err) {
  return !!err && err.name === "AbortError";
}

function makeCanvas(w, h) {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

function canvasBlob(canvas, mime, quality) {
  if (canvas.convertToBlob) return canvas.convertToBlob({ type: mime, quality });
  return new Promise((resolve, reject) => canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("encoding failed"))), mime, quality));
}

function toBase64(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

export class Services {
  constructor({ paint, images, log }) {
    this.paint = paint;
    this.images = images;
    this.log = log;
    this.handles = new Map();
    this.nextHandle = 1;
    this.fontCache = new Map();
  }

  keep(handle) {
    const id = this.nextHandle++;
    this.handles.set(id, handle);
    return id;
  }

  // Page-only commands. Failures are logged: Python does not wait for these.
  command(c) {
    try {
      switch (c.c) {
        case "download":
          saveBlob(new Blob([c.bytes], { type: c.mime || "application/octet-stream" }), c.name);
          break;
        case "download-ops":
          this.downloadOps(c).catch((err) => this.log("error", "download-ops failed: " + err));
          break;
        case "copy-text":
          this.copyText(c.text).catch((err) => this.log("error", "copy-text failed: " + err));
          break;
        case "copy-ops":
          this.copyOps(c).catch((err) => this.log("error", "copy-ops failed: " + err));
          break;
        case "open-url":
          if (isOpenableUrl(c.url)) window.open(c.url, "_blank", "noopener,noreferrer");
          else this.log("warn", "open-url refused: " + c.url);
          break;
        case "new-window":
          window.open(location.href.split("#")[0], "_blank", "noopener");
          break;
        case "settings":
          localStorage.setItem(SETTINGS_KEY, JSON.stringify(c.values));
          break;
        default:
          this.log("warn", "unknown command " + c.c);
      }
    } catch (err) {
      this.log("error", "command " + c.c + " failed: " + err);
    }
  }

  async rasterize(c, fill) {
    const scale = c.scale || 1;
    const canvas = makeCanvas(Math.max(1, Math.round(c.w * scale)), Math.max(1, Math.round(c.h * scale)));
    const ctx = canvas.getContext("2d");
    if (fill) {
      ctx.fillStyle = fill;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
    }
    this.paint.replay(ctx, c.ops, { scale, images: this.images });
    return canvas;
  }

  async downloadOps(c) {
    if (c.fmt === "svg") {
      const svg = this.paint.toSVG(c.ops, c.w, c.h, c.name);
      saveBlob(new Blob([svg], { type: "image/svg+xml" }), c.name);
      return;
    }
    const jpg = c.fmt === "jpg" || c.fmt === "jpeg";
    const canvas = await this.rasterize(c, jpg ? c.bg || "#ffffff" : null);
    const blob = await canvasBlob(canvas, jpg ? "image/jpeg" : "image/png", jpg ? c.quality : undefined);
    saveBlob(blob, c.name);
  }

  // A display list as a file Python can write itself: `png` and `jpg` give the encoded image, `raw` the RGBA
  // bytes (both as base64), `svg` the document text, `pdf` a vector PDF as base64.
  async encodeOps(req) {
    if (req.fmt === "pdf") {
      const { NoVectorForm, toPDF } = await import("./pdf.js");
      try {
        return { b64: toBase64(await toPDF(req.ops, req.w, req.h, req.pw, req.ph, req.title || "")) };
      } catch (err) {
        if (!(err instanceof NoVectorForm)) throw err;
        this.log("warn", "the PDF is written as an image: " + err.message);
        return null;
      }
    }
    if (req.fmt === "svg") return { text: this.paint.toSVG(req.ops, req.w, req.h, req.title || "") };
    const jpg = req.fmt === "jpg";
    const canvas = await this.rasterize(req, req.bg || (jpg ? "#ffffff" : null));
    let bytes;
    if (req.fmt === "raw") {
      bytes = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
    } else {
      const blob = await canvasBlob(canvas, jpg ? "image/jpeg" : "image/png", jpg ? req.quality : undefined);
      bytes = new Uint8Array(await blob.arrayBuffer());
    }
    return { w: canvas.width, h: canvas.height, b64: toBase64(bytes) };
  }

  async copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return;
    } catch (err) {
      this.log("warn", "clipboard.writeText failed, using the copy command: " + err);
    }
    const t = document.createElement("textarea");
    t.value = text;
    t.setAttribute("data-local", "");
    t.style.cssText = "position:fixed;left:-1000px;top:0;opacity:0";
    document.body.appendChild(t);
    const keep = document.activeElement;
    t.select();
    try {
      document.execCommand("copy");
    } finally {
      t.remove();
      if (keep && keep.focus) keep.focus({ preventScroll: true });
    }
  }

  async copyOps(c) {
    const canvas = await this.rasterize(c, c.bg || null);
    const blob = await canvasBlob(canvas, "image/png");
    await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
  }

  // Requests: the result goes back to Python as the `reply` event, also when the work fails.

  async request(req) {
    try {
      switch (req.kind) {
        case "open-file":
          return await this.openFile(req);
        case "save-file":
          return await this.saveFile(req);
        case "write-handle":
          return await this.writeHandle(req);
        case "clipboard-text":
          return await this.clipboardText();
        case "pick-color":
          return await this.pickColor(req);
        case "fonts":
          return this.fonts(req.candidates || []);
        case "encode-ops":
          return await this.encodeOps(req);
        default:
          this.log("warn", "unknown request " + req.kind);
          return null;
      }
    } catch (err) {
      this.log("error", "request " + req.kind + " failed: " + err);
      return req.kind === "open-file" ? [] : req.kind === "write-handle" ? String(err) : req.kind === "clipboard-text" ? "" : req.kind === "fonts" ? [] : null;
    }
  }

  async openFile(req) {
    const ext = cleanExtensions(req.accept);
    if (window.showOpenFilePicker) {
      try {
        const opts = { multiple: !!req.multiple };
        if (ext.length) opts.types = [{ description: req.title || "Files", accept: { "application/octet-stream": ext } }];
        const handles = await window.showOpenFilePicker(opts);
        const out = [];
        for (const h of handles) {
          const f = await h.getFile();
          out.push({ name: f.name, size: f.size, url: URL.createObjectURL(f), handle: this.keep(h) });
        }
        return out;
      } catch (err) {
        if (isCancel(err)) return [];
        this.log("warn", "showOpenFilePicker failed, using the file input: " + err);
      }
    }
    return this.openWithInput(req);
  }

  openWithInput(req) {
    return new Promise((resolve) => {
      const input = document.createElement("input");
      input.type = "file";
      input.hidden = true;
      input.setAttribute("data-local", "");
      input.multiple = !!req.multiple;
      if (req.accept && req.accept.length) input.accept = req.accept.join(",");
      let done = false;
      const finish = (files) => {
        if (done) return;
        done = true;
        window.removeEventListener("focus", onFocus);
        input.remove();
        resolve(files.map((f) => ({ name: f.name, size: f.size, url: URL.createObjectURL(f), handle: 0 })));
      };
      // Browsers without the `cancel` event give no sign of a dismissed picker; the window gets its focus back.
      const onFocus = () => setTimeout(() => finish([]), 1000);
      input.addEventListener("change", () => finish(Array.from(input.files || [])));
      input.addEventListener("cancel", () => finish([]));
      document.body.appendChild(input);
      window.addEventListener("focus", onFocus, { once: true });
      input.click();
    });
  }

  async saveFile(req) {
    const ext = cleanExtensions(req.accept);
    if (window.showSaveFilePicker) {
      try {
        const opts = { suggestedName: req.name || "" };
        if (ext.length) opts.types = [{ description: req.title || "File", accept: { [req.mime || "application/octet-stream"]: ext } }];
        const h = await window.showSaveFilePicker(opts);
        return { name: h.name, handle: this.keep(h) };
      } catch (err) {
        if (isCancel(err)) return null;
        this.log("warn", "showSaveFilePicker failed, asking for a file name: " + err);
      }
    }
    const name = await this.askFileName(req.title || "Save file", req.name || "");
    return name === null ? null : { name, handle: 0 };
  }

  askFileName(title, initial) {
    return new Promise((resolve) => {
      const keep = document.activeElement;
      const dim = document.createElement("div");
      dim.className = "prompt-dim";
      dim.setAttribute("data-local", "");
      const box = document.createElement("div");
      box.className = "prompt dlg-look";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      const bar = document.createElement("div");
      bar.className = "dlg-title";
      const t = document.createElement("span");
      t.className = "dlg-text";
      t.textContent = title;
      bar.appendChild(t);
      const body = document.createElement("div");
      body.className = "prompt-body";
      const label = document.createElement("label");
      label.textContent = "File name";
      const field = document.createElement("input");
      field.type = "text";
      field.value = initial;
      field.spellcheck = false;
      label.appendChild(field);
      const row = document.createElement("div");
      row.className = "prompt-row";
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.textContent = "Cancel";
      const ok = document.createElement("button");
      ok.type = "button";
      ok.className = "primary";
      ok.textContent = "Save";
      row.append(cancel, ok);
      body.append(label, row);
      box.append(bar, body);
      dim.appendChild(box);
      const finish = (value) => {
        dim.remove();
        if (keep && keep.focus) keep.focus({ preventScroll: true });
        resolve(value);
      };
      const accept = () => {
        const v = field.value.trim();
        if (v) finish(v);
        else field.focus();
      };
      ok.addEventListener("click", accept);
      cancel.addEventListener("click", () => finish(null));
      dim.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          accept();
        } else if (ev.key === "Escape") {
          ev.preventDefault();
          finish(null);
        }
      });
      document.body.appendChild(dim);
      field.focus();
      const dot = initial.lastIndexOf(".");
      field.setSelectionRange(0, dot > 0 ? dot : initial.length);
    });
  }

  async writeHandle(req) {
    const h = this.handles.get(req.handle);
    if (!h) return "unknown file handle " + req.handle;
    try {
      const w = await h.createWritable();
      await w.write(req.bytes);
      await w.close();
      return true;
    } catch (err) {
      return String(err && err.message ? err.message : err);
    }
  }

  async pickColor(req) {
    if (req.probe) return "EyeDropper" in window;
    try {
      const hex = (await new EyeDropper().open()).sRGBHex;
      return /^#[0-9a-f]{6}$/i.test(hex) ? hex.toUpperCase() : "";
    } catch (err) {
      if (!err || err.name !== "AbortError") this.log("warn", "the eyedropper failed: " + err);
      return "";
    }
  }

  async clipboardText() {
    try {
      return await navigator.clipboard.readText();
    } catch (err) {
      this.log("warn", "clipboard.readText failed: " + err);
      return "";
    }
  }

  // `document.fonts.check` answers true for any family that no @font-face rule names, so installed fonts
  // are found by width: a family that is missing falls back to the generic one and measures the same.
  fonts(candidates) {
    const out = [];
    for (const name of candidates) {
      let ok = this.fontCache.get(name);
      if (ok === undefined) {
        ok = GENERIC_FONTS.has(name.toLowerCase()) || this.fontInstalled(name);
        this.fontCache.set(name, ok);
      }
      if (ok) out.push(name);
    }
    return out;
  }

  fontInstalled(name) {
    if (!this.measureCtx) this.measureCtx = makeCanvas(10, 10).getContext("2d");
    const ctx = this.measureCtx;
    const sample = "mmmmmmmmmmlliWWQ0123@#";
    const quoted = '"' + name.replace(/["\\]/g, "") + '"';
    for (const base of ["monospace", "serif", "sans-serif"]) {
      ctx.font = `72px ${base}`;
      const w0 = ctx.measureText(sample).width;
      ctx.font = `72px ${quoted}, ${base}`;
      if (ctx.measureText(sample).width !== w0) return true;
    }
    return false;
  }

  loadSettings() {
    try {
      return JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}") || {};
    } catch {
      return {};
    }
  }
}
