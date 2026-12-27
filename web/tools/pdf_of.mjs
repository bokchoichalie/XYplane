// One display list as a PDF, as the page makes it: reads {ops, w, h, pw, ph, title} as JSON on stdin.
// Node has no canvas to trace letters on, so every character is a plain box here.

import { EM } from "../js/outline.js";
import { NoVectorForm, toPDF } from "../js/pdf.js";

const boxes = {
  width: (font, text) => parseFloat(/([\d.]+)px/.exec(font)[1]) * 0.6 * Array.from(text).length,
  trace: (font, text) => (text.trim() ? [[0, 0, 0, EM / 2, EM / 2, EM / 2, EM / 2, 0]] : []),
};

let text = "";
process.stdin.setEncoding("utf8");
for await (const chunk of process.stdin) text += chunk;
const r = JSON.parse(text);
try {
  process.stdout.write(await toPDF(r.ops || [], r.w, r.h, r.pw, r.ph, r.title || "", boxes));
} catch (err) {
  if (!(err instanceof NoVectorForm)) throw err;
  process.exitCode = 3;
}
