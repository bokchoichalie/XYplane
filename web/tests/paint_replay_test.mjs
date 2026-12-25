// Replays the sample display list and a list that uses every opcode on a fake 2D context, and writes both as SVG.
// Run with: node web/tests/paint_replay_test.mjs

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

import { replay, toSVG } from "../js/paint.js";

const here = dirname(fileURLToPath(import.meta.url));

const STYLE = ["globalAlpha", "globalCompositeOperation", "lineWidth", "fillStyle", "strokeStyle", "lineCap", "lineJoin", "miterLimit", "font", "imageSmoothingEnabled"];

class FakeCanvas {
  constructor(w, h) {
    this.width = w;
    this.height = h;
    this.ctx = new FakeContext(this);
  }
  getContext() {
    return this.ctx;
  }
}

class FakeGradient {
  constructor(kind, args, log) {
    this.kind = kind;
    this.args = args;
    this.stops = [];
    log.check(args, kind);
  }
  addColorStop(pos, css) {
    assert.ok(pos >= 0 && pos <= 1, "stop offset " + pos);
    assert.equal(typeof css, "string");
    this.stops.push([pos, css]);
  }
}

// Every method checks its numbers and keeps the save depth, so the test can see leaks and bad values.
class FakeContext {
  constructor(canvas) {
    this.canvas = canvas;
    this.depth = 0;
    this.maxDepth = 0;
    this.calls = {};
    this.state = { globalAlpha: 1, globalCompositeOperation: "source-over", lineWidth: 1, fillStyle: "#000000", strokeStyle: "#000000" };
    this.globalAlpha = 1;
    this.globalCompositeOperation = "source-over";
    this.lineWidth = 1;
    this.fillStyle = "#000000";
    this.strokeStyle = "#000000";
    this.imageSmoothingEnabled = true;
    this.lineCap = "butt";
    this.lineJoin = "miter";
    this.miterLimit = 10;
    this.lineDashOffset = 0;
    this.font = "10px sans-serif";
    this.textBaseline = "alphabetic";
    this.textAlign = "start";
    this.letterSpacing = "0px";
    this.stack = [];
    this.clips = 0;
    this.stack_snapshots = [];
  }
  check(args, name) {
    for (const a of args) {
      if (typeof a === "number") assert.ok(Number.isFinite(a), name + " got " + a);
    }
  }
  count(name, args) {
    this.calls[name] = (this.calls[name] || 0) + 1;
    this.check(args, name);
  }
  save() {
    this.count("save", []);
    this.depth++;
    this.maxDepth = Math.max(this.maxDepth, this.depth);
    const snap = {};
    for (const k of STYLE) snap[k] = this[k];
    this.stack.push(snap);
  }
  restore() {
    this.count("restore", []);
    assert.ok(this.depth > 0, "restore without save");
    this.depth--;
    Object.assign(this, this.stack.pop());
  }
  createLinearGradient(...a) {
    this.count("createLinearGradient", a);
    return new FakeGradient("linear", a, this);
  }
  createRadialGradient(...a) {
    this.count("createRadialGradient", a);
    return new FakeGradient("radial", a, this);
  }
  createConicGradient(...a) {
    this.count("createConicGradient", a);
    return new FakeGradient("conic", a, this);
  }
  createPattern(canvas) {
    this.count("createPattern", []);
    return { canvas };
  }
  setLineDash(d) {
    this.count("setLineDash", d);
    this.dash = d.slice();
  }
  getImageData(x, y, w, h) {
    this.count("getImageData", [x, y, w, h]);
    const data = new Uint8ClampedArray(w * h * 4);
    for (let i = 0; i < data.length; i += 4) data.set(this.pixel || [0, 0, 0, 0], i);
    return { data, width: w, height: h };
  }
  putImageData(image) {
    this.count("putImageData", []);
    this.put = Array.from(image.data.slice(0, 4));
  }
  measureText(t) {
    return { width: t.length * 6 };
  }
  clip() {
    this.clips++;
    this.count("clip", []);
  }
}
for (const name of ["beginPath", "closePath", "fill", "stroke", "setTransform", "moveTo", "lineTo", "bezierCurveTo", "rect", "fillRect", "fillText", "drawImage", "clearRect"]) {
  FakeContext.prototype[name] = function (...a) {
    this.count(name, a);
  };
}

globalThis.OffscreenCanvas = FakeCanvas;

function run(ops, w, h, scale, images) {
  const canvas = new FakeCanvas(w * scale, h * scale);
  const ctx = canvas.getContext("2d");
  ctx.globalAlpha = 0.5;
  ctx.fillStyle = "#123456";
  replay(ctx, ops, { scale, images });
  assert.equal(ctx.depth, 0, "save and restore are balanced");
  assert.equal(ctx.globalAlpha, 0.5, "the context is left as it was");
  assert.equal(ctx.fillStyle, "#123456");
  return ctx;
}

function wellFormed(svg) {
  assert.ok(svg.startsWith("<?xml"), "xml header");
  assert.ok(/<svg [^>]*>/.test(svg) && svg.trimEnd().endsWith("</svg>"), "svg element");
  assert.ok(!/NaN|undefined|Infinity/.test(svg), "no bad numbers");
  // Tags must nest: a small stack check on the element names.
  const stack = [];
  for (const m of svg.matchAll(/<(\/?)([A-Za-z][\w:-]*)([^>]*?)(\/?)>/g)) {
    if (m[4] === "/") continue;
    if (m[1] === "/") assert.equal(stack.pop(), m[2], "closing " + m[2]);
    else stack.push(m[2]);
  }
  assert.equal(stack.length, 0, "unclosed " + stack.join(","));
}

// The sample from the Python smoke test.
{
  const sample = JSON.parse(readFileSync(join(here, "sample_ops.json"), "utf8"));
  for (const scale of [1, 2]) {
    const ctx = run(sample.ops, sample.w, sample.h, scale, null);
    assert.ok(ctx.calls.stroke > 0 && ctx.calls.fillText > 0, "the sample draws lines and text");
  }
  const svg = toSVG(sample.ops, sample.w, sample.h, "sample & <title>");
  wellFormed(svg);
  assert.ok(svg.includes("<text") && svg.includes("<path"), "text and path elements");
  assert.ok(svg.includes("sample &amp; &lt;title&gt;"), "the title is escaped");
}

// Every opcode once.
const stops = [0, "#ff0000", 0.5, "rgba(0,255,0,0.5)", 1, "#0000ff"];
const square = [0, 0, 0, 1, 10, 0, 1, 10, 10, 1, 0, 10, 3];
const all = [
  ["fill", "#ffffff"],
  ["a", 1, 1],
  ["s"],
  ["T", 1, 0, 0, 1, 5, 5],
  ["p", ["#112233", 2, 2, 2, 2, 0, 0, 0]],
  ["b", ["g", 0, 0, 0, 10, 0, 0, 0, stops]],
  ["R", 0, 0, 20, 10],
  ["b", ["g", 0, 0, 0, 10, 0, 1, 2, stops]],
  ["R", 0, 0, 20, 10],
  ["b", ["g", 0, 0, 0, 10, 0, 2, 0, stops]],
  ["RR", 0, 0, 30, 20, 4, 4],
  ["b", ["g", 1, 10, 10, 10, 10, 10, 0, 0, 0, stops]],
  ["E", 10, 10, 8, 5],
  ["b", ["g", 1, 10, 10, 10, 12, 12, 2, 1, 0, stops]],
  ["E", 10, 10, 8, 5],
  ["b", ["g", 2, 10, 10, 30, 0, 0, stops]],
  ["PG", [0, 0, 10, 0, 5, 8], 0],
  ["b", ["h", 5, "#000000", ""]],
  ["R", 0, 0, 5, 5],
  ["b", ["h", 11, "#000000", "#ffffff"]],
  ["R", 0, 0, 5, 5],
  ["b", ["h", 14, "#000000", "#ffffff"]],
  ["bo", 1, 1],
  ["R", 0, 0, 5, 5],
  ["b", 0],
  ["p", ["#ff0000", 0, 0, 0, 2, [3, 2], 1, 1]],
  ["L", 0, 0, 10, 10],
  ["LS", [0, 0, 5, 5, 5, 5, 9, 1]],
  ["PL", [0, 0, 5, 5, 9, 1]],
  ["PT", [1, 1, 3, 3]],
  ["p", ["#00ff00", 1, 1, 1, 2, 0, 0, 0]],
  ["P", [0, 0, 0, 2, 5, 0, 10, 5, 10, 10, 3], 1],
  ["PS", square],
  ["FR", 0, 0, 4, 4, "rgba(1,2,3,0.4)"],
  ["FP", square, 0, ["g", 0, 0, 0, 1, 1, 0, 2, stops]],
  ["SP", square, ["#0000ff", 1.5, 0, 1, 2, [1, 1], 0, 0]],
  ["SP", square, 0],
  ["o", 0.5],
  ["m", "multiply"],
  ["f", '12px "Segoe UI", sans-serif', 7, 0.5],
  ["t", 3, 12, "Hello <&> world"],
  ["m", "source-over"],
  ["cr", 0, 0, 0, 30, 30],
  ["c", 1, 0, square],
  ["R", 0, 0, 5, 5],
  ["cn"],
  ["I", "pic", 0, 0, 0, 0, 0, 0, 10, 10],
  ["I", "pic", 1, 1, 4, 4, 0, 0, 10, 10],
  ["N", [["fill", "#eeeeee"], ["p", ["#000000", 1, 0, 0, 2, 0, 0, 0]], ["L", 0, 0, 8, 8]], 8, 8, 0, 0, 8, 8, 0, 0, 16, 16, 0],
  ["N", [["fill", "#eeeeee"], ["L", 0, 0, 8, 8]], 8, 8, 0, 0, 8, 8, 0, 0, 16, 16, 1],
  ["s"],
  ["T", 2, 0, 0, 2, 0, 0],
  ["r"],
  ["r"],
  ["z"],
  ["L", 0, 0, 1, 1],
];
{
  const images = new Map([["pic", { width: 20, height: 20 }]]);
  for (const scale of [1, 2.5]) {
    const ctx = run(all, 100, 100, scale, images);
    assert.ok(ctx.maxDepth >= 2, "nested saves");
    for (const name of ["createLinearGradient", "createRadialGradient", "createConicGradient", "createPattern", "fillText", "drawImage", "clip"]) {
      assert.ok(ctx.calls[name] > 0, name + " was called");
    }
  }
  const svg = toSVG(all, 100, 100, "all");
  wellFormed(svg);
  for (const tag of ["<linearGradient", "<radialGradient", "<pattern", "<clipPath", "<image", "<text", "mix-blend-mode", "stroke-dasharray", "text-decoration"]) {
    assert.ok(svg.includes(tag), tag + " in the svg");
  }
  assert.ok(svg.includes("Hello &lt;&amp;&gt; world"), "text is escaped");
}

// A pen that keeps its width at every scale keeps its dashes too: 4 and 2 pixels on the screen.
{
  const dashed = [["T", 4, 0, 0, 4, 0, 0], ["p", ["#000000", 1, 0, 0, 2, [4, 2], 0, 1]], ["L", 0, 0, 10, 0]];
  const ctx = run(dashed, 50, 10, 1, null);
  assert.deepEqual(ctx.dash, [1, 0.5]);
  assert.ok(toSVG(dashed, 50, 10, "").includes('stroke-dasharray="1 0.5"'), "dashes of a pen of fixed width in the svg");
}

// The picture of a disabled control goes through the grays of its background, on a surface as large as the
// picture is on the screen.
{
  const images = new Map([["pic", { width: 24, height: 24 }]]);
  const surfaces = [];
  const real = FakeCanvas.prototype.getContext;
  FakeCanvas.prototype.getContext = function (...a) {
    const ctx = real.apply(this, a);
    ctx.pixel = [11, 34, 66, 255];
    surfaces.push([this, ctx]);
    return ctx;
  };
  try {
    const ctx = run([["I", "pic", 0, 0, 0, 0, 2, 3, 16, 16, "#f8fafd"]], 40, 40, 2, images);
    const [canvas, sctx] = surfaces[surfaces.length - 1];
    assert.equal(canvas.width, 32);
    assert.deepEqual(sctx.put, [110, 111, 112, 255]);
    assert.equal(ctx.calls.drawImage, 1);
    const before = surfaces.length;
    run([["N", [["fill", "#ffffff"], ["L", 0, 0, 8, 8]], 8, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, "#f8fafd"]], 40, 40, 1, images);
    assert.ok(surfaces.length > before + 1, "a list of a disabled picture gets its own surface");
    assert.equal(surfaces[surfaces.length - 1][1].calls.putImageData, 1);
  } finally {
    FakeCanvas.prototype.getContext = real;
  }
}

// A smooth picture asks for the better filter of the browser; a plain picture asks for none.
{
  const images = new Map([["pic", { width: 24, height: 24 }]]);
  const plain = run([["I", "pic", 0, 0, 0, 0, 0, 0, 12, 12]], 40, 40, 1, images);
  assert.equal(plain.imageSmoothingQuality, undefined);
  const smooth = run([["a", 0, 1], ["I", "pic", 0, 0, 0, 0, 0, 0, 12, 12]], 40, 40, 1, images);
  assert.equal(smooth.imageSmoothingQuality, "high");
  assert.equal(smooth.calls.drawImage, 1);
}

// Restores that outnumber the saves, and an empty list, are harmless.
run([["r"], ["r"]], 10, 10, 1, null);
run([], 10, 10, 1, null);
wellFormed(toSVG([], 10, 10, ""));

console.log("paint_replay_test: ok");
