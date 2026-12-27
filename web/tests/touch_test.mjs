// node web/tests/touch_test.mjs
import assert from "node:assert/strict";
import { TouchHold, viewportContent } from "../js/touch.js";

const DEVICE = "width=device-width, initial-scale=1";
assert.equal(viewportContent(1280, 800, 1280), DEVICE);
// Wide enough and high enough after the browser has reduced it.
for (const [w, h] of [[400, 860], [830, 740], [900, 380], [768, 1024]]) {
  const width = Number(viewportContent(w, h, w).match(/^width=(\d+)$/)[1]);
  assert.ok(width >= 1024 && (width * h) / w >= 640 - 1e-6, `${w}x${h}: ${width}`);
  // The answer stays when the page has that width.
  assert.ok(Math.abs(Number(viewportContent(width, (width * h) / w, w).slice(6)) - width) <= 1);
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const got = [];
const hold = new TouchHold((ev) => got.push(ev.type));
const at = (type, x = 0) => ({ type, x, y: 0 });

hold.down(at("down"));
assert.equal(hold.drop(), true);
await wait(150);
assert.deepEqual(got, [], "a second finger forgets the press");

hold.down(at("down"));
await wait(150);
assert.deepEqual(got.splice(0), ["down"], "a long press arrives while the finger is down");
assert.equal(hold.move(at("move")), false);

hold.down(at("down"));
assert.equal(hold.move(at("move", 3)), true);
assert.deepEqual(got, []);
assert.equal(hold.move(at("move", 30)), true);
assert.deepEqual(got.splice(0), ["down", "move"], "a drag starts at once, from where the finger landed");

hold.down(at("down"));
hold.flush();
assert.deepEqual(got, ["down"], "a tap keeps its press");
console.log("touch_test: ok");
