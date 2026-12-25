// Tests of the pure parts of the display server. Run: node web/tests/display_test.mjs
import assert from "node:assert/strict";
import { EventChannel } from "../js/channel.js";
import { buttonBit, isFunctionKey, keyPolicy, keyText, modifierBits, wheelPixels } from "../js/keys.js";
import { cleanStyle, isSafeUrl } from "../js/sanitize.js";
import { cleanExtensions, isCancel, isOpenableUrl } from "../js/services.js";

let failed = 0;
const tests = [];
const test = (name, fn) => tests.push([name, fn]);

// The worker side of section 3: take the chunk in the slot, free it, and ack.
function makeReader(channel, sab) {
  const h = new Int32Array(sab, 0, 4);
  const data = new Uint8Array(sab, 16);
  const events = [];
  let parts = [];
  const readSlot = () => {
    if (Atomics.load(h, 0) !== 1) return false;
    parts.push(data.slice(0, h[1]));
    const more = h[2];
    Atomics.store(h, 0, 0);
    if (!more) {
      const all = Buffer.concat(parts);
      parts = [];
      events.push(JSON.parse(all.toString("utf8")));
    }
    channel.ack();
    return true;
  };
  return {
    events,
    drain() {
      while (readSlot());
    },
    drain1: readSlot,
    h,
  };
}

const make = (payload = 64) => {
  const sab = new SharedArrayBuffer(16 + payload);
  const channel = new EventChannel(sab);
  return { sab, channel, ...makeReader(channel, sab) };
};

test("an event is written at once into an empty slot", () => {
  const t = make(1024);
  t.channel.push({ e: "blur" });
  assert.equal(t.h[0], 1);
  assert.equal(t.h[2], 0);
  t.drain();
  assert.deepEqual(t.events, [{ e: "blur" }]);
});

test("the slot is never written while it is full", () => {
  const t = make(1024);
  t.channel.push({ e: "key", n: 1 });
  const before = t.h[1];
  t.channel.push({ e: "key", n: 2 });
  t.channel.push({ e: "key", n: 3 });
  assert.equal(t.h[1], before);
  t.drain();
  assert.deepEqual(t.events.map((x) => x.n), [1, 2, 3]);
});

test("an event is done when the worker reports its number as finished", () => {
  const t = make(1024);
  const first = { e: "key", n: 1 };
  const second = { e: "key", n: 2 };
  t.channel.push(first);
  t.channel.push(second);
  assert.equal(t.channel.done(first), false);
  t.channel.settle(undefined);
  assert.equal(t.channel.done(first), false);
  t.channel.settle(1);
  assert.equal(t.channel.done(first), true);
  assert.equal(t.channel.done(second), false);
  t.drain();
  t.channel.settle(2);
  t.channel.settle(1);
  assert.equal(t.channel.done(second), true);
});

test("a replaced move does not shift the number of the events after it", () => {
  const t = make(1024);
  const key = { e: "key", n: 1 };
  t.channel.push({ e: "blur" });
  t.channel.push({ e: "mouse", type: "move", x: 1, y: 1 });
  t.channel.push({ e: "mouse", type: "move", x: 2, y: 2 });
  t.channel.push(key);
  t.drain();
  t.channel.settle(2);
  assert.equal(t.channel.done(key), false);
  t.channel.settle(3);
  assert.equal(t.channel.done(key), true);
});

test("an event larger than the payload goes out in chunks and arrives whole", () => {
  const t = make(40);
  const text = "abé中文😀".repeat(30);
  t.channel.push({ e: "paste", text });
  t.channel.push({ e: "blur" });
  const sizes = [];
  while (t.h[0] === 1) {
    sizes.push(t.h[1]);
    assert.ok(t.h[1] <= 40);
    t.drain1();
  }
  assert.ok(sizes.length > 3);
  assert.equal(t.events[0].text, text);
  assert.deepEqual(t.events[1], { e: "blur" });
});

test("more is 1 on every chunk but the last", () => {
  const t = make(16);
  t.channel.push({ e: "paste", text: "x".repeat(50) });
  const mores = [];
  while (t.h[0] === 1) {
    mores.push(t.h[2]);
    const len = t.h[1];
    Atomics.store(t.h, 0, 0);
    t.channel.ack();
    assert.ok(len > 0);
  }
  assert.ok(mores.length > 2);
  assert.deepEqual(mores.slice(0, -1).every((m) => m === 1), true);
  assert.equal(mores.at(-1), 0);
});

test("queued mouse moves collapse into the last one", () => {
  const t = make(1024);
  t.channel.push({ e: "key", n: 0 });
  for (let i = 1; i <= 5; i++) t.channel.push({ e: "mouse", type: "move", x: i, y: i });
  t.drain();
  assert.deepEqual(t.events.map((x) => x.e + (x.x ?? "")), ["key", "mouse5"]);
});

test("a move does not replace a press, and a press is never dropped", () => {
  const t = make(1024);
  t.channel.push({ e: "key", n: 0 });
  t.channel.push({ e: "mouse", type: "move", x: 1, y: 1 });
  t.channel.push({ e: "mouse", type: "down", x: 1, y: 1 });
  t.channel.push({ e: "mouse", type: "move", x: 2, y: 2 });
  t.channel.push({ e: "mouse", type: "move", x: 3, y: 3 });
  t.drain();
  assert.deepEqual(t.events.map((x) => x.type ?? x.e), ["key", "move", "down", "move"]);
  assert.equal(t.events[3].x, 3);
});

test("queued wheel events add their deltas", () => {
  const t = make(1024);
  t.channel.push({ e: "key", n: 0 });
  t.channel.push({ e: "wheel", x: 1, y: 1, dx: 1, dy: 10, m: 0 });
  t.channel.push({ e: "wheel", x: 2, y: 2, dx: 2, dy: 20, m: 0 });
  t.channel.push({ e: "wheel", x: 3, y: 3, dx: 0, dy: 5, m: 2 });
  t.drain();
  const wheels = t.events.filter((x) => x.e === "wheel");
  assert.equal(wheels.length, 2);
  assert.deepEqual([wheels[0].dx, wheels[0].dy, wheels[0].x], [3, 30, 2]);
  assert.equal(wheels[1].m, 2);
});

test("a new viewport replaces a queued one", () => {
  const t = make(1024);
  t.channel.push({ e: "key", n: 0 });
  t.channel.push({ e: "viewport", w: 1, h: 1, dpr: 1 });
  t.channel.push({ e: "key", n: 1 });
  t.channel.push({ e: "viewport", w: 2, h: 2, dpr: 1 });
  t.drain();
  const views = t.events.filter((x) => x.e === "viewport");
  assert.equal(views.length, 1);
  assert.equal(views[0].w, 2);
});

test("an event that is being sent in chunks is not coalesced", () => {
  const t = make(16);
  t.channel.push({ e: "mouse", type: "move", x: 1, y: 1, pad: "x".repeat(40) });
  t.channel.push({ e: "mouse", type: "move", x: 2, y: 2 });
  t.drain();
  assert.deepEqual(t.events.map((x) => x.x), [1, 2]);
});

test("key policy in the key sink", () => {
  const k = (key, o = {}) => keyPolicy({ key, ctrl: false, shift: false, alt: false, meta: false, ...o }, "sink");
  assert.deepEqual(k("a"), { send: true, prevent: true });
  assert.deepEqual(k("Tab"), { send: true, prevent: true });
  assert.deepEqual(k("F5"), { send: true, prevent: false });
  assert.deepEqual(k("F12"), { send: true, prevent: false });
  assert.deepEqual(k("F2"), { send: true, prevent: true });
  assert.deepEqual(k("r", { ctrl: true }), { send: true, prevent: false });
  assert.deepEqual(k("v", { ctrl: true }), { send: true, prevent: false });
  assert.deepEqual(k("I", { ctrl: true, shift: true }), { send: true, prevent: false });
  assert.deepEqual(k("c", { ctrl: true }), { send: true, prevent: true });
  assert.deepEqual(k("x", { ctrl: true }), { send: true, prevent: true });
  assert.deepEqual(k("Control", { ctrl: true }), { send: true, prevent: true });
});

test("key policy in an input", () => {
  const k = (key, o = {}) => keyPolicy({ key, ctrl: false, shift: false, alt: false, meta: false, ...o }, "input");
  const yes = { send: true, prevent: true };
  const no = { send: false, prevent: false };
  assert.deepEqual(k("a"), no);
  assert.deepEqual(k(" "), no);
  assert.deepEqual(k("Backspace"), no);
  assert.deepEqual(k("ArrowLeft"), no);
  assert.deepEqual(k("Enter"), yes);
  assert.deepEqual(k("Escape"), yes);
  assert.deepEqual(k("Tab"), yes);
  assert.deepEqual(k("ArrowUp"), yes);
  assert.deepEqual(k("PageDown"), yes);
  assert.deepEqual(k("F2"), yes);
  assert.deepEqual(k("F5"), no);
  assert.deepEqual(k("F11"), no);
  assert.deepEqual(k("a", { ctrl: true }), no);
  assert.deepEqual(k("z", { ctrl: true }), no);
  assert.deepEqual(k("Home", { ctrl: true }), no);
  assert.deepEqual(k("s", { ctrl: true }), yes);
  assert.deepEqual(k("s", { meta: true }), yes);
  assert.deepEqual(k("Enter", { ctrl: true }), yes);
  assert.deepEqual(k("Shift", { shift: true }), no);
  assert.deepEqual(k("Control", { ctrl: true }), no);
  assert.deepEqual(k("a", { composing: true }), no);
  assert.deepEqual(k("Process"), no);
});

test("key policy in a text area", () => {
  const k = (key, o = {}) => keyPolicy({ key, ctrl: false, shift: false, alt: false, meta: false, ...o }, "area");
  assert.deepEqual(k("Enter"), { send: false, prevent: false });
  assert.deepEqual(k("Enter", { ctrl: true }), { send: true, prevent: true });
  assert.deepEqual(k("ArrowUp"), { send: false, prevent: false });
  assert.deepEqual(k("PageDown"), { send: false, prevent: false });
  assert.deepEqual(k("Escape"), { send: true, prevent: true });
});

test("key text is the typed character", () => {
  assert.equal(keyText({ key: "a" }), "a");
  assert.equal(keyText({ key: " " }), " ");
  assert.equal(keyText({ key: "é" }), "é");
  assert.equal(keyText({ key: "😀" }), "😀");
  assert.equal(keyText({ key: "Enter" }), "");
  assert.equal(keyText({ key: "a", ctrl: true }), "");
  assert.equal(keyText({ key: "F2" }), "");
  assert.ok(isFunctionKey("F12") && !isFunctionKey("F13") && !isFunctionKey("Fn"));
});

test("modifiers, buttons and wheel units", () => {
  assert.equal(modifierBits({ shiftKey: true, ctrlKey: false, altKey: true, metaKey: true }), 1 | 4 | 8);
  assert.deepEqual([0, 1, 2, 3].map(buttonBit), [1, 4, 2, 0]);
  assert.deepEqual(wheelPixels({ deltaMode: 0, deltaX: 3, deltaY: 4 }, 100, 200), { dx: 3, dy: 4 });
  const lines = wheelPixels({ deltaMode: 1, deltaX: 0, deltaY: 3 }, 100, 200);
  assert.ok(Math.abs(lines.dy - 100) < 1e-9);
  assert.deepEqual(wheelPixels({ deltaMode: 2, deltaX: 0, deltaY: 1 }, 100, 200), { dx: 0, dy: 200 });
});

test("link addresses", () => {
  assert.ok(isSafeUrl("https://example.org/a?b=1"));
  assert.ok(isSafeUrl("mailto:a@b.c"));
  assert.ok(isSafeUrl("#top"));
  assert.ok(isSafeUrl("docs/page.html"));
  assert.ok(!isSafeUrl("javascript:alert(1)"));
  assert.ok(!isSafeUrl("  JaVa\tScRiPt:alert(1)"));
  assert.ok(!isSafeUrl("java\nscript:alert(1)"));
  assert.ok(!isSafeUrl("data:text/html,<b>x</b>"));
  assert.ok(!isSafeUrl("vbscript:x"));
});

test("style attributes", () => {
  assert.equal(cleanStyle("color: red; font-weight: bold"), "color: red; font-weight: bold");
  assert.equal(cleanStyle("color: red; background: url(http://x/y.png)"), "color: red");
  assert.equal(cleanStyle("position: fixed; top: 0; width: expression(alert(1))"), "");
  assert.equal(cleanStyle("color: re\\64"), "");
  assert.equal(cleanStyle("garbage"), "");
});

test("page services helpers", () => {
  assert.deepEqual(cleanExtensions([".csv", "csv", ".tar.gz", ".opju", ".", ".averyveryverylongext"]), [".csv", ".opju"]);
  assert.ok(isOpenableUrl("https://a.b") && isOpenableUrl("mailto:x@y.z"));
  assert.ok(!isOpenableUrl("javascript:alert(1)") && !isOpenableUrl("data:text/html,x"));
  assert.ok(isCancel({ name: "AbortError" }) && !isCancel({ name: "SecurityError" }) && !isCancel(null));
});

for (const [name, fn] of tests) {
  try {
    fn();
    console.log("ok   " + name);
  } catch (err) {
    failed++;
    console.log("FAIL " + name + "\n" + (err && err.stack ? err.stack : err));
  }
}
console.log(`${tests.length - failed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
