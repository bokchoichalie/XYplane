// The display server: starts the worker, shows what Python paints and forwards raw input (PROTOCOL.md).

import { EventChannel } from "./channel.js";
import { Display } from "./display.js";
import { Services } from "./services.js";
import { Kept } from "./keep.js";
import { buttonBit, keyPolicy, keyText, modifierBits, wheelPixels } from "./keys.js";
import { TouchHold, fitPage } from "./touch.js";

const SAB_BYTES = 16 + 4 * 1024 * 1024;
const COI_GUARD = "xyplane.coi";

const $ = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);

function log(level, text) {
  const fn = console[level === "warn" || level === "error" || level === "debug" ? level : "log"];
  fn.call(console, text);
}

function showFatal(text, details) {
  $("fatal-text").textContent = text;
  $("fatal-details").textContent = details || "";
  $("fatal-details").hidden = !details;
  $("fatal").hidden = false;
  $("boot").hidden = true;
}

$("fatal-reload").addEventListener("click", () => location.reload());

// SharedArrayBuffer needs cross-origin isolation. A static host cannot send the headers, so a service
// worker adds them and the page reloads once to be served through it.
async function ensureIsolation() {
  if (self.crossOriginIsolated) {
    sessionStorage.removeItem(COI_GUARD);
    return true;
  }
  const why = !window.isSecureContext
    ? "The page is not served over HTTPS or from localhost."
    : !("serviceWorker" in navigator)
      ? "This browser has no service workers."
      : sessionStorage.getItem(COI_GUARD)
        ? "The service worker that adds the isolation headers did not take effect."
        : "";
  if (why) {
    sessionStorage.removeItem(COI_GUARD);
    showFatal("This page cannot run here", why + "\nXYplane needs a cross-origin isolated page (COOP same-origin, COEP require-corp).");
    return false;
  }
  sessionStorage.setItem(COI_GUARD, "1");
  setBoot("Preparing the page", 0);
  try {
    await navigator.serviceWorker.register(new URL("coi-sw.js", location.href).href);
    await navigator.serviceWorker.ready;
  } catch (err) {
    sessionStorage.removeItem(COI_GUARD);
    showFatal("The page could not be prepared", String(err && err.stack ? err.stack : err));
    return false;
  }
  location.reload();
  return false;
}

function setBoot(text, pct) {
  $("boot-text").textContent = text;
  if (typeof pct === "number") $("boot-bar").style.width = Math.max(0, Math.min(100, pct)) + "%";
}

function isLocal(node) {
  return node instanceof Element && node.closest("[data-local]") !== null;
}

async function main() {
  if (!(await ensureIsolation())) return;
  fitPage(document, window);
  const paint = await import("./paint.js");

  const mock = params.has("mock");
  const sink = $("sink");
  const channel = new EventChannel(new SharedArrayBuffer(SAB_BYTES));
  const sab = channel.header.buffer;
  const viewSize = () => ({ w: document.documentElement.clientWidth, h: document.documentElement.clientHeight, dpr: window.devicePixelRatio || 1 });
  const vp = viewSize();

  const display = new Display({ root: $("root"), sink, paint, send: (ev) => channel.push(ev), dpr: vp.dpr, width: vp.w, height: vp.h, log });
  const services = new Services({ paint, images: display.images, log });
  display.services = services;

  let ready = false;
  const send = (ev) => {
    if (ready) channel.push(ev);
    return ready;
  };
  const kept = new Kept(log);
  const keptFiles = mock ? [] : await kept.load();

  // The script interface for a tool that drives this tab (README, "Driving the page from a script").
  // Python answers each call with an `api` message.
  const calls = new Map();
  let lastCall = 0;
  let closed = "";
  const call = (name, args) =>
    new Promise((resolve) => {
      if (closed) return resolve({ error: closed });
      calls.set(++lastCall, resolve);
      channel.push({ e: "api", id: lastCall, name: String(name), args: args === undefined ? null : args });
    });
  window.xyplane = { call, help: () => call("help") };
  let keysSettled = () => {};

  const worker = mock
    ? new Worker(new URL("tests/mock/mock_worker.js", location.href))
    : new Worker(new URL("js/worker.js", location.href), { type: "module" });
  worker.onmessage = ({ data: msg }) => {
    switch (msg.t) {
      case "ack":
        channel.settle(msg.n);
        channel.ack();
        keysSettled();
        break;
      case "idle":
        channel.settle(msg.n);
        keysSettled();
        break;
      case "ui":
        try {
          display.apply(msg);
        } catch (err) {
          log("error", "ui batch failed: " + (err && err.stack ? err.stack : err));
        }
        break;
      case "req":
        services.request(msg).then((result) => channel.push({ e: "reply", rid: msg.rid, result }));
        break;
      case "boot":
        setBoot(msg.text, msg.pct);
        break;
      case "ready":
        ready = true;
        $("boot").hidden = true;
        sink.focus({ preventScroll: true });
        break;
      case "api": {
        const answer = calls.get(msg.id);
        calls.delete(msg.id);
        if (answer) answer(msg.result);
        break;
      }
      case "keep":
        kept.update(msg);
        break;
      case "fatal":
        showFatal(msg.text, msg.details);
        closed = msg.text;
        for (const answer of calls.values()) answer({ error: closed });
        calls.clear();
        break;
      case "log":
        log(msg.level, msg.text);
        break;
    }
  };
  worker.onerror = (ev) => showFatal("The worker failed", `${ev.message || "error"}\n${ev.filename || ""}:${ev.lineno || ""}`);

  worker.postMessage({ t: "init", sab, settings: services.loadSettings(), kept: keptFiles, w: vp.w, h: vp.h, dpr: vp.dpr, base: new URL("./", location.href).href });
  channel.push({ e: "viewport", w: vp.w, h: vp.h, dpr: vp.dpr });

  keysSettled = installInput({ display, send, sink, channel });
  installViewport({ display, channel });
  window.addEventListener("beforeunload", (ev) => {
    if (display.dirty) {
      ev.preventDefault();
      ev.returnValue = "";
    }
  });
}

function installViewport({ display, channel }) {
  let last = "";
  const update = () => {
    const v = { w: document.documentElement.clientWidth, h: document.documentElement.clientHeight, dpr: window.devicePixelRatio || 1 };
    const key = `${v.w}x${v.h}@${v.dpr}`;
    if (key === last) return;
    last = key;
    display.setViewport(v.w, v.h, v.dpr);
    channel.push({ e: "viewport", ...v });
    watchDpr();
  };
  let mq = null;
  const watchDpr = () => {
    if (mq) mq.removeEventListener("change", update);
    mq = window.matchMedia(`(resolution: ${window.devicePixelRatio || 1}dppx)`);
    mq.addEventListener("change", update, { once: true });
  };
  last = `${document.documentElement.clientWidth}x${document.documentElement.clientHeight}@${window.devicePixelRatio || 1}`;
  watchDpr();
  window.addEventListener("resize", update);
}

// Returns the function to call when Python has finished with more events.
function installInput({ display, send: sendNow, sink, channel }) {
  const doc = document;
  let downButton = 1;

  // A key that Python gets may move the focus, for example Enter in a cell editor. The keys typed while Python
  // still works on it wait in `held`, so that each goes to the control that has the focus after it. The other
  // events of that time wait behind them (`raw`), to keep the order of what the user did.
  const pending = [];
  const held = [];
  let imeAsked = null;
  const heldCodes = new Set();
  const send = (ev) => {
    if (!held.length) return sendNow(ev);
    const last = held[held.length - 1];
    if (ev.e === "mouse" && ev.type === "move" && last.raw && last.raw.e === "mouse" && last.raw.type === "move") last.raw = ev;
    else held.push({ raw: ev });
    return false;
  };

  const mouseEvent = (type, ev, b) => ({ e: "mouse", type, x: ev.clientX, y: ev.clientY, b, bs: ev.buttons, m: modifierBits(ev) });
  const mouse = (type, ev, b) => send(mouseEvent(type, ev, b));
  const hold = new TouchHold(send);

  doc.addEventListener(
    "pointerdown",
    (ev) => {
      if (!ev.isPrimary) hold.drop();
      if (!ev.isPrimary || isLocal(ev.target)) return;
      downButton = buttonBit(ev.button);
      const inControl = display.controlOf(ev.target) !== null;
      display.setPointer(ev.clientX, ev.clientY);
      display.reportComposing(ev.target);
      if (ev.pointerType === "touch" && !inControl) hold.down(mouseEvent("down", ev, downButton));
      else mouse("down", ev, downButton);
      if (inControl) return;
      ev.preventDefault();
      if (!(ev.target instanceof Element && ev.target.closest(".dlg-close"))) {
        try {
          doc.documentElement.setPointerCapture(ev.pointerId);
        } catch {
          // The pointer is already gone.
        }
      }
      sink.focus({ preventScroll: true });
    },
    true,
  );
  // Without this the browser still selects text and moves the focus on the compatibility mouse events.
  doc.addEventListener(
    "mousedown",
    (ev) => {
      if (isLocal(ev.target) || display.controlOf(ev.target)) return;
      ev.preventDefault();
    },
    true,
  );
  doc.addEventListener(
    "pointermove",
    (ev) => {
      if (!ev.isPrimary || isLocal(ev.target)) return;
      display.setPointer(ev.clientX, ev.clientY);
      const move = mouseEvent("move", ev, 0);
      if (!hold.move(move)) send(move);
    },
    true,
  );
  const up = (ev) => {
    if (!ev.isPrimary || isLocal(ev.target)) return;
    if (ev.type === "pointercancel" && hold.drop()) return;
    hold.flush();
    mouse("up", ev, ev.type === "pointercancel" ? downButton : buttonBit(ev.button));
  };
  doc.addEventListener("pointerup", up, true);
  doc.addEventListener("pointercancel", up, true);
  doc.documentElement.addEventListener("pointerleave", (ev) => {
    if (!ev.isPrimary) return;
    display.setPointer(null);
    send({ e: "leave" });
  });

  doc.addEventListener(
    "wheel",
    (ev) => {
      if (isLocal(ev.target)) return;
      const { dx, dy } = wheelPixels(ev, doc.documentElement.clientWidth, doc.documentElement.clientHeight);
      const ctrl = display.controlOf(ev.target);
      if (ctrl && !ev.ctrlKey && (ctrl.tagName === "TEXTAREA" || ctrl.classList.contains("html"))) {
        const canY = dy !== 0 && ctrl.scrollHeight > ctrl.clientHeight;
        const canX = dx !== 0 && ctrl.scrollWidth > ctrl.clientWidth;
        if (canY || canX) return;
      }
      ev.preventDefault();
      send({ e: "wheel", x: ev.clientX, y: ev.clientY, dx, dy, m: modifierBits(ev) });
    },
    { capture: true, passive: false },
  );

  doc.addEventListener(
    "contextmenu",
    (ev) => {
      if (isLocal(ev.target)) return;
      const ctrl = display.controlOf(ev.target);
      if (ctrl) {
        const hasSelection = ctrl.classList.contains("html") ? String(window.getSelection()).length > 0 : ctrl.selectionStart !== ctrl.selectionEnd;
        if (hasSelection) return;
      }
      ev.preventDefault();
      send({ e: "context", x: ev.clientX, y: ev.clientY, m: modifierBits(ev) });
    },
    true,
  );

  const busy = () => {
    while (pending.length && channel.done(pending[0])) pending.shift();
    return pending.length > 0;
  };
  const sendKey = (type, k, ctrl) => {
    const msg = { e: "key", type, key: k.key, code: k.code, text: type === "down" ? keyText(k) : "", m: k.m, rep: k.rep, id: ctrl ? ctrl._wid : 0 };
    if (sendNow(msg)) pending.push(msg);
  };
  // What the control itself does with a key that waited.
  const typeInto = (ctrl, k) => {
    if (ctrl.readOnly || ctrl.disabled) return;
    const text = k.key === "Enter" ? "\n" : keyText(k);
    if (text) doc.execCommand("insertText", false, text);
    else if (k.key === "Backspace") doc.execCommand("delete");
    else if (k.key === "Delete") doc.execCommand("forwardDelete");
  };
  // `ev` is the DOM event, or null for a key that waited.
  const deliver = (type, k, ev) => {
    const ae = doc.activeElement;
    const ctrl = ae && ae._wid !== undefined ? ae : null;
    const focus = !ctrl ? "sink" : ctrl._as || (ctrl.tagName === "TEXTAREA" ? "area" : "input");
    const policy = keyPolicy(k, focus);
    if (policy.send) sendKey(type, k, ctrl);
    if (ev) {
      if (policy.prevent) ev.preventDefault();
    } else if (policy.send) {
      sendKey("up", k, ctrl);
    } else if (ctrl) {
      typeInto(ctrl, k);
    }
  };
  const onKey = (type, ev) => {
    if (isLocal(doc.activeElement)) return;
    const k = { key: ev.key, code: ev.code, ctrl: ev.ctrlKey, shift: ev.shiftKey, alt: ev.altKey, meta: ev.metaKey, composing: ev.isComposing, m: modifierBits(ev), rep: ev.repeat };
    if (type === "up" && heldCodes.delete(ev.code)) {
      ev.preventDefault();
      return;
    }
    const composing = ev.isComposing || ev.key === "Process" || ev.key === "Dead";
    if (type === "down" && !composing && (held.length || busy()) && keyPolicy(k, "sink").prevent) {
      held.push({ k });
      heldCodes.add(ev.code);
      ev.preventDefault();
      return;
    }
    deliver(type, k, ev);
  };
  const keysSettled = () => {
    if (imeAsked && channel.done(imeAsked)) {
      // Python opened no editor for the composition: the sink is a plain key sink again.
      imeAsked = null;
      if (!display.worn) {
        sink._ime = false;
        if (!sink._composing) sink.value = "";
      }
    }
    while (held.length && (held[0].raw || !busy())) {
      const next = held.shift();
      if (next.raw) sendNow(next.raw);
      else deliver("down", next.k, null);
    }
  };
  doc.addEventListener("keydown", (ev) => onKey("down", ev), true);
  doc.addEventListener("keyup", (ev) => onKey("up", ev), true);

  // The sink must not collect text: keys are prevented. A composition of an input method is the exception. It
  // asks Python for an editor, and the sink then acts for that editor (display.js, wear).
  const askEditor = () => {
    if (display.worn || sink._ime) return true;
    const msg = { e: "ime" };
    if (!sendNow(msg)) return false;
    sink._ime = true;
    imeAsked = msg;
    pending.push(msg);
    return true;
  };
  sink.addEventListener("compositionstart", () => {
    sink._composing = true;
    askEditor();
  });
  sink.addEventListener("compositionend", () => {
    sink._composing = false;
    if (display.worn) display.reportWorn();
    else if (!sink._ime) sink.value = "";
  });
  sink.addEventListener("beforeinput", (ev) => {
    if (display.worn || sink._ime) return;
    // Text without a key press (an emoji panel, dictation) starts an editor as a composition does.
    if (ev.inputType === "insertText" && ev.data && askEditor()) return;
    ev.preventDefault();
  });
  sink.addEventListener("input", (ev) => {
    if (display.worn) {
      if (!ev.isComposing && !sink._composing) display.reportWorn();
    } else if (!sink._ime) {
      sink.value = "";
    }
  });
  sink.addEventListener("blur", () => {
    const W = display.worn;
    if (!W || display.quietFocus) return;
    display.unwear();
    send({ e: "focus", id: W.id, on: false });
  });
  // The Enter that ends a composition can come without a keydown of its own: the input method reports that
  // keydown as "Process", and the browser still acts on the Enter. Its keypress stands for the keydown then.
  // No keypress follows a keydown that Python got, because that keydown is prevented.
  doc.addEventListener(
    "keypress",
    (ev) => {
      if (ev.key !== "Enter" || isLocal(doc.activeElement)) return;
      const k = { key: "Enter", code: ev.code || "Enter", ctrl: ev.ctrlKey, shift: ev.shiftKey, alt: ev.altKey, meta: ev.metaKey, composing: false, m: modifierBits(ev), rep: false };
      const ae = doc.activeElement;
      const focus = !ae || ae._wid === undefined ? "sink" : ae._as || (ae.tagName === "TEXTAREA" ? "area" : "input");
      if (!keyPolicy(k, focus).send) return;
      ev.preventDefault();
      heldCodes.add(k.code);
      if (held.length || busy()) held.push({ k });
      else deliver("down", k, null);
    },
    true,
  );
  doc.addEventListener(
    "paste",
    (ev) => {
      if (isLocal(ev.target) || display.controlOf(ev.target)) return;
      ev.preventDefault();
      send({ e: "paste", text: ev.clipboardData ? ev.clipboardData.getData("text/plain") : "" });
    },
    true,
  );

  doc.addEventListener("dragover", (ev) => {
    if (isLocal(ev.target)) return;
    ev.preventDefault();
    if (ev.dataTransfer) ev.dataTransfer.dropEffect = "copy";
  });
  doc.addEventListener("drop", (ev) => {
    if (isLocal(ev.target)) return;
    ev.preventDefault();
    const dt = ev.dataTransfer;
    if (!dt) return;
    // The transfer is only readable during the event, so everything is read before the first await.
    const files = Array.from(dt.files);
    const handles = Array.from(dt.items || []).filter((i) => i.kind === "file").map((i) => (i.getAsFileSystemHandle ? i.getAsFileSystemHandle().catch(() => null) : Promise.resolve(null)));
    const { clientX: x, clientY: y } = ev;
    Promise.all(handles).then((hs) => {
      const out = files.map((f, i) => ({
        name: f.name,
        size: f.size,
        url: URL.createObjectURL(f),
        handle: hs[i] && hs[i].kind === "file" ? display.services.keep(hs[i]) : 0,
      }));
      if (out.length) send({ e: "drop-files", x, y, files: out });
    });
  });

  window.addEventListener("blur", () => send({ e: "blur" }));
  window.addEventListener("focus", () => {
    if (!isLocal(doc.activeElement) && (doc.activeElement === doc.body || !doc.activeElement)) sink.focus({ preventScroll: true });
  });
  doc.addEventListener("visibilitychange", () => send({ e: "visible", on: doc.visibilityState === "visible" }));
  return keysSettled;
}

main().catch((err) => showFatal("The page failed to start", String(err && err.stack ? err.stack : err)));
