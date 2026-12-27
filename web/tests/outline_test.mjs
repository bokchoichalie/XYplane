// Tests of the glyph outlines. Run: node web/tests/outline_test.mjs
import assert from "node:assert/strict";
import { contours, outlineFont, simplify } from "../js/outline.js";

const area = (p) => {
  let s = 0;
  for (let i = 0; i < p.length; i += 2) {
    const j = (i + 2) % p.length;
    s += p[i] * p[j + 1] - p[j] * p[i + 1];
  }
  return s / 2;
};

function picture(w, h, inside) {
  const a = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) if (inside(x + 0.5, y + 0.5)) a[y * w + x] = 255;
  return a;
}

// A ring: the outer edge and the hole run in opposite directions and keep their areas.
{
  const r = (x, y) => Math.hypot(x - 50, y - 50);
  const edges = contours(picture(100, 100, (x, y) => r(x, y) < 40 && r(x, y) > 20), 100, 100).map((p) => simplify(p, 0.3));
  assert.equal(edges.length, 2);
  const areas = edges.map(area).sort((a, b) => Math.abs(b) - Math.abs(a));
  assert.ok(areas[0] * areas[1] < 0);
  assert.ok(Math.abs(Math.abs(areas[0]) - Math.PI * 1600) < 40, String(areas[0]));
  assert.ok(Math.abs(Math.abs(areas[1]) - Math.PI * 400) < 25, String(areas[1]));
}

// Two pixels that touch at a corner give closed edges, not a broken chain.
{
  const edges = contours(picture(6, 6, (x, y) => (x > 1 && x < 3 && y > 1 && y < 3) || (x > 3 && x < 5 && y > 3 && y < 5)), 6, 6);
  assert.ok(edges.length >= 1);
  const total = edges.reduce((s, p) => s + Math.abs(area(p)), 0);
  assert.ok(total > 6 && total < 9, String(total));
}

// A straight side keeps its two ends only.
assert.equal(simplify([0, 0, 1, 0, 2, 0, 3, 0, 3, 3, 0, 3], 0.1).length, 8);

// The font file: table offsets inside the file, and the checksum rule of the whole file.
{
  const { bytes, box } = outlineFont([{ advance: 0, edges: [] }, { advance: 2458, edges: [[0, 0, 0, 2048, 2048, 2048, 2048, 0]] }]);
  assert.deepEqual(box, [0, 0, 2048, 2048]);
  const v = new DataView(bytes.buffer);
  const names = [];
  for (let i = 0; i < v.getUint16(4); i++) {
    const at = 12 + 16 * i;
    names.push(String.fromCharCode(...bytes.slice(at, at + 4)));
    assert.ok(v.getUint32(at + 8) + v.getUint32(at + 12) <= bytes.length);
  }
  assert.deepEqual(names, ["glyf", "head", "hhea", "hmtx", "loca", "maxp"]);
  let sum = 0;
  for (let i = 0; i < bytes.length; i += 4) sum = (sum + v.getUint32(i)) >>> 0;
  assert.equal(sum, 0xb1b0afba);
}

console.log("outline tests passed");
