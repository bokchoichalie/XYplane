// Glyph outlines from the page's own text drawing. A browser does not give a page the font files, so each character
// is drawn large on a canvas and the edge of its pixels is followed. outlineFont packs the outlines as a TrueType
// font, which a PDF can embed: the text stays text, and any font the page can show works.

export const EM = 4096; // units of the made font
const TRACE_PX = 1024; // size a character is drawn at
const TOLERANCE = 0.3; // pixels of that drawing
const SIZE = /(\d+(?:\.\d+)?)px/;

// The closed edges of the area where `alpha` (one byte per pixel, a border of zeros around the shape) is above
// one half, as [x0, y0, x1, y1, ...] in pixels. The area is on the left of every edge, so holes run the other way.
export function contours(alpha, w, h) {
  const HALF = 127.5;
  const next = new Map();
  // Edge numbers: 2 i from pixel i to its right neighbour, 2 i + 1 from pixel i to the one below.
  const T = (i) => 2 * i;
  const R = (i) => 2 * (i + 1) + 1;
  const B = (i) => 2 * (i + w);
  const L = (i) => 2 * i + 1;
  const CASES = [
    [], [L, T], [T, R], [L, R], [R, B], [L, T, R, B], [T, B], [L, B],
    [B, L], [B, T], [T, R, B, L], [B, R], [R, L], [R, T], [T, L], [],
  ];
  for (let y = 0; y + 1 < h; y++) {
    for (let x = 0; x + 1 < w; x++) {
      const i = y * w + x;
      const kind = (alpha[i] > HALF ? 1 : 0) | (alpha[i + 1] > HALF ? 2 : 0) | (alpha[i + w + 1] > HALF ? 4 : 0) | (alpha[i + w] > HALF ? 8 : 0);
      if (kind === 0 || kind === 15) continue;
      const c = CASES[kind];
      for (let k = 0; k < c.length; k += 2) next.set(c[k](i), c[k + 1](i));
    }
  }
  const out = [];
  while (next.size) {
    const pts = [];
    let e = next.keys().next().value;
    while (next.has(e)) {
      const i = e >> 1;
      const down = e & 1;
      const a = alpha[i];
      const f = (HALF - a) / (alpha[i + (down ? w : 1)] - a);
      pts.push((i % w) + 0.5 + (down ? 0 : f), Math.floor(i / w) + 0.5 + (down ? f : 0));
      const to = next.get(e);
      next.delete(e);
      e = to;
    }
    out.push(pts);
  }
  return out;
}

// Drops the points of a closed edge that lie within `tolerance` of the line that is left.
export function simplify(pts, tolerance) {
  const n = pts.length / 2;
  if (n < 4) return pts;
  let far = 0;
  let best = -1;
  for (let i = 1; i < n; i++) {
    const d = Math.hypot(pts[2 * i] - pts[0], pts[2 * i + 1] - pts[1]);
    if (d > best) {
      best = d;
      far = i;
    }
  }
  const keep = new Uint8Array(n);
  keep[0] = keep[far] = 1;
  const work = [[0, far], [far, n]];
  while (work.length) {
    const [a, b] = work.pop();
    const ax = pts[2 * a];
    const ay = pts[2 * a + 1];
    const dx = pts[2 * (b % n)] - ax;
    const dy = pts[2 * (b % n) + 1] - ay;
    const len = Math.hypot(dx, dy) || 1;
    let at = -1;
    let most = tolerance;
    for (let i = a + 1; i < b; i++) {
      const d = Math.abs((pts[2 * i] - ax) * dy - (pts[2 * i + 1] - ay) * dx) / len;
      if (d > most) {
        most = d;
        at = i;
      }
    }
    if (at >= 0) {
      keep[at] = 1;
      work.push([a, at], [at, b]);
    }
  }
  const out = [];
  for (let i = 0; i < n; i++) if (keep[i]) out.push(pts[2 * i], pts[2 * i + 1]);
  return out;
}

// Measures and traces with a canvas. A test gives another object with the same two methods.
export class CanvasGlyphs {
  constructor() {
    this.canvas = typeof OffscreenCanvas !== "undefined" ? new OffscreenCanvas(8, 8) : document.createElement("canvas");
    this.ctx = this.canvas.getContext("2d", { willReadFrequently: true });
  }

  width(font, text) {
    this.ctx.font = font;
    return this.ctx.measureText(text).width;
  }

  // The closed edges of `text` in font units, y up, from the start of the base line.
  trace(font, text) {
    const big = font.replace(SIZE, TRACE_PX + "px");
    const { canvas, ctx } = this;
    ctx.font = big;
    const m = ctx.measureText(text);
    const left = Math.ceil(Math.max(0, m.actualBoundingBoxLeft)) + 3;
    const top = Math.ceil(Math.max(0, m.actualBoundingBoxAscent)) + 3;
    const w = left + Math.ceil(Math.max(0, m.actualBoundingBoxRight)) + 3;
    const h = top + Math.ceil(Math.max(0, m.actualBoundingBoxDescent)) + 3;
    canvas.width = w;
    canvas.height = h;
    ctx.font = big;
    ctx.textBaseline = "alphabetic";
    ctx.textAlign = "left";
    ctx.fillStyle = "#000000";
    ctx.fillText(text, left, top);
    const rgba = ctx.getImageData(0, 0, w, h).data;
    const alpha = new Uint8Array(w * h);
    for (let i = 0; i < alpha.length; i++) alpha[i] = rgba[4 * i + 3];
    const k = EM / TRACE_PX;
    const out = [];
    for (const edge of contours(alpha, w, h)) {
      const p = simplify(edge, TOLERANCE);
      if (p.length < 6) continue;
      for (let i = 0; i < p.length; i += 2) {
        p[i] = Math.round((p[i] - left) * k);
        p[i + 1] = Math.round((top - p[i + 1]) * k);
      }
      out.push(p);
    }
    return out;
  }
}

class Bytes {
  constructor() {
    this.b = [];
  }
  u8(v) {
    this.b.push(v & 255);
  }
  u16(...vs) {
    for (const v of vs) this.b.push((v >> 8) & 255, v & 255);
  }
  u32(v) {
    this.b.push((v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255);
  }
  pad() {
    while (this.b.length % 4) this.b.push(0);
  }
}

function glyphBox(edges) {
  let [x0, y0, x1, y1] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const p of edges) {
    for (let i = 0; i < p.length; i += 2) {
      x0 = Math.min(x0, p[i]);
      x1 = Math.max(x1, p[i]);
      y0 = Math.min(y0, p[i + 1]);
      y1 = Math.max(y1, p[i + 1]);
    }
  }
  return edges.length ? [x0, y0, x1, y1] : [0, 0, 0, 0];
}

// `glyphs`: [{advance, edges}] in font units; the first is the glyph for a missing character.
// Returns {bytes, box}: a TrueType file with the tables a PDF needs, and the box around all glyphs.
export function outlineFont(glyphs) {
  const glyf = new Bytes();
  const loca = new Bytes();
  const hmtx = new Bytes();
  const all = [0, 0, 0, 0];
  let maxPoints = 0;
  let maxContours = 0;
  let maxAdvance = 0;
  for (const g of glyphs) {
    loca.u32(glyf.b.length);
    const box = glyphBox(g.edges);
    if (Math.min(...box) < -32000 || Math.max(...box) > 32000 || g.advance > 65000) throw new Error("the text is too long for one glyph");
    hmtx.u16(g.advance, box[0]);
    maxAdvance = Math.max(maxAdvance, g.advance);
    if (!g.edges.length) continue;
    all[0] = Math.min(all[0], box[0]);
    all[1] = Math.min(all[1], box[1]);
    all[2] = Math.max(all[2], box[2]);
    all[3] = Math.max(all[3], box[3]);
    glyf.u16(g.edges.length, ...box);
    let count = 0;
    for (const p of g.edges) {
      count += p.length / 2;
      glyf.u16(count - 1);
    }
    glyf.u16(0);
    for (let i = 0; i < count; i++) glyf.u8(1);
    for (const axis of [0, 1]) {
      let last = 0;
      for (const p of g.edges) {
        for (let i = axis; i < p.length; i += 2) {
          glyf.u16(p[i] - last);
          last = p[i];
        }
      }
    }
    glyf.pad();
    maxPoints = Math.max(maxPoints, count);
    maxContours = Math.max(maxContours, g.edges.length);
  }
  loca.u32(glyf.b.length);

  const head = new Bytes();
  head.u32(0x00010000);
  head.u32(0x00010000);
  head.u32(0);
  head.u32(0x5f0f3cf5);
  head.u16(3, EM);
  for (let i = 0; i < 4; i++) head.u32(0);
  head.u16(...all, 0, 8, 2, 1, 0);
  const hhea = new Bytes();
  hhea.u32(0x00010000);
  hhea.u16(all[3], all[1], 0, maxAdvance, all[0], 0, all[2], 1, 0, 0, 0, 0, 0, 0, 0, glyphs.length);
  const maxp = new Bytes();
  maxp.u32(0x00010000);
  maxp.u16(glyphs.length, maxPoints, maxContours, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0);

  const tables = [["glyf", glyf], ["head", head], ["hhea", hhea], ["hmtx", hmtx], ["loca", loca], ["maxp", maxp]];
  const file = new Bytes();
  file.u32(0x00010000);
  file.u16(tables.length, 64, 2, tables.length * 16 - 64);
  const sum = (b) => {
    let s = 0;
    for (let i = 0; i < b.length; i += 4) s = (s + ((b[i] << 24) | (b[i + 1] << 16) | (b[i + 2] << 8) | b[i + 3])) >>> 0;
    return s;
  };
  let at = 12 + 16 * tables.length;
  let headAt = 0;
  for (const [name, t] of tables) {
    const length = t.b.length;
    t.pad();
    for (const ch of name) file.u8(ch.charCodeAt(0));
    file.u32(sum(t.b));
    file.u32(at);
    file.u32(length);
    if (name === "head") headAt = at;
    at += t.b.length;
  }
  const bytes = new Uint8Array(at);
  bytes.set(file.b);
  at = file.b.length;
  for (const [, t] of tables) {
    bytes.set(t.b, at);
    at += t.b.length;
  }
  new DataView(bytes.buffer).setUint32(headAt + 8, (0xb1b0afba - sum(bytes)) >>> 0);
  return { bytes, box: all };
}
