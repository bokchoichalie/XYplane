// One display list as SVG text, as the page makes it: reads {ops, w, h, title} as JSON on stdin.
// The fake page of the Python tools calls this, so an exported SVG in a test is the one a browser writes.

import { toSVG } from "../js/paint.js";

let text = "";
process.stdin.setEncoding("utf8");
for await (const chunk of process.stdin) text += chunk;
const request = JSON.parse(text);
process.stdout.write(toSVG(request.ops || [], request.w, request.h, request.title || ""));