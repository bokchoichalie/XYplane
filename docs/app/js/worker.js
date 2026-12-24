// The worker (a module worker): loads Pyodide and the application, then hands control to Python for good
// (PROTOCOL.md). Python never returns to this event loop; it blocks in wait_event between events.

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const HEADER_BYTES = 16;
const PACKAGES = ["numpy", "scipy"];
// Where the files the page kept wait for Python (xyweb.keep.STAGING).
const KEPT_DIR = "/kept";

let header = null;
// Events handed to Python, and the count of them the page knows Python has finished with.
let taken = 0;
let told = 0;
let data = null;
let measureCtx = null;
let measureFont = "";
const decoder = new TextDecoder();

function boot(text, pct) {
  postMessage({ t: "boot", text, pct });
}

function fromBase64(text) {
  const raw = atob(text);
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

const host = {
  post(json) {
    const msg = JSON.parse(json);
    const transfer = [];
    if (msg.cmds) {
      for (const cmd of msg.cmds) {
        if (typeof cmd.b64 === "string") {
          cmd.bytes = fromBase64(cmd.b64);
          delete cmd.b64;
          transfer.push(cmd.bytes.buffer);
        }
      }
    }
    postMessage(msg, transfer);
  },

  post_bytes(json, bytes) {
    const msg = JSON.parse(json);
    if (msg.t === "ui" && msg.cmds && msg.cmds.length) msg.cmds[msg.cmds.length - 1].bytes = bytes;
    else msg.bytes = bytes;
    postMessage(msg, [bytes.buffer]);
  },

  wait_event(timeoutMs) {
    let parts = null;
    let wait = timeoutMs;
    for (;;) {
      if (Atomics.load(header, 0) !== 1) {
        // Python asks for an event and none waits: it has finished with all it took.
        if (!parts && told !== taken) {
          told = taken;
          postMessage({ t: "idle", n: taken });
        }
        if (wait < 0) Atomics.wait(header, 0, 0);
        else Atomics.wait(header, 0, 0, wait);
        if (Atomics.load(header, 0) !== 1) {
          if (parts) continue;
          return "";
        }
      }
      // A view on shared memory cannot be decoded in every browser, so each chunk is copied out first.
      const chunk = data.slice(0, header[1]);
      const more = header[2];
      Atomics.store(header, 0, 0);
      postMessage({ t: "ack", n: taken });
      told = taken;
      if (!more) taken++;
      if (!more && !parts) return decoder.decode(chunk);
      (parts ||= []).push(chunk);
      if (!more) {
        const all = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
        let at = 0;
        for (const p of parts) {
          all.set(p, at);
          at += p.length;
        }
        return decoder.decode(all);
      }
      wait = -1;
    }
  },

  measure_text(font, text) {
    if (font !== measureFont) {
      measureCtx.font = font;
      measureFont = font;
    }
    const m = measureCtx.measureText(text);
    return [m.width, m.fontBoundingBoxAscent, m.fontBoundingBoxDescent, Math.max(0, m.actualBoundingBoxRight - m.width),
      Math.max(0, m.actualBoundingBoxAscent)];
  },

  read_url(url) {
    const xhr = new XMLHttpRequest();
    xhr.open("GET", url, false);
    xhr.responseType = "arraybuffer";
    xhr.send();
    if (xhr.status !== 200 && xhr.status !== 0) throw new Error(`could not read ${url}: ${xhr.status}`);
    return new Uint8Array(xhr.response);
  },

  now() {
    return performance.now();
  },
};

async function start(init) {
  header = new Int32Array(init.sab, 0, 4);
  data = new Uint8Array(init.sab, HEADER_BYTES);
  measureCtx = new OffscreenCanvas(8, 8).getContext("2d");

  boot("Loading Python", 5);
  // A module import is a CORS request, which a cross-origin isolated page may make to another site.
  // importScripts is not: some browsers refuse it there even with the resource-policy header.
  const { loadPyodide } = await import(PYODIDE_URL + "pyodide.mjs");
  const pyodide = await loadPyodide({ indexURL: PYODIDE_URL });

  boot("Loading numerical libraries", 25);
  let loaded = 0;
  await pyodide.loadPackage(PACKAGES, {
    messageCallback: (text) => {
      if (/^Loaded /.test(text)) boot("Loading numerical libraries", Math.min(60, 25 + 6 * ++loaded));
    },
    errorCallback: (text) => postMessage({ t: "log", level: "warn", text }),
  });

  boot("Loading XYplane", 65);
  const answer = await fetch(new URL("dist/app.zip", init.base), { cache: "no-store" });
  if (!answer.ok) throw new Error(`dist/app.zip is missing (${answer.status}). Run: python web/build.py`);
  pyodide.unpackArchive(await answer.arrayBuffer(), "zip", { extractDir: "/app" });

  boot("Starting", 80);
  pyodide.registerJsModule("xyweb_host", host);
  pyodide.globals.set("_xy_settings", JSON.stringify(init.settings || {}));
  pyodide.globals.set("_xy_view", pyodide.toPy([init.w, init.h, init.dpr]));
  const kept = [];
  pyodide.FS.mkdirTree(KEPT_DIR);
  for (const file of init.kept || []) {
    pyodide.FS.writeFile(`${KEPT_DIR}/${file.name}`, file.bytes);
    kept.push({ name: file.name, at: file.at });
  }
  pyodide.globals.set("_xy_kept", JSON.stringify(kept));
  // This call returns only when the application quits.
  pyodide.runPython(`
import sys
sys.path[:0] = ["/app/py", "/app/site", "/app"]
import xyweb.boot
xyweb.boot.main(_xy_settings, *_xy_view, _xy_kept)
`);
}

self.onmessage = ({ data: msg }) => {
  if (msg.t !== "init") return;
  start(msg).catch((err) => {
    postMessage({ t: "fatal", text: "XYplane could not start", details: String(err && err.stack ? err.stack : err) });
  });
};
