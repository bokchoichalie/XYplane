// Writes a display list (paint.js) as a one-page vector PDF.

import { BAYER, BLEND, DENSITY, cssColor, fontPx, interpret, penWidth, rectPath } from "./paint.js";
import { CanvasGlyphs, EM, outlineFont } from "./outline.js";

// Scripts whose characters change shape or place with their neighbours. Such a text becomes one glyph.
const JOINED = /[\u0590-\u08ff\u0900-\u0dff\u0e00-\u0eff\u0f00-\u109f\u1780-\u17ff\u200d\ufb1d-\ufdff\ufe70-\ufeff]/;

// A drawing this writer has no vector form for. The caller writes the page as an image instead.
export class NoVectorForm extends Error {}

function num(v) {
  const r = Math.round(v * 1000) / 1000;
  if (!Number.isFinite(r)) return "0";
  // A PDF number has no exponent.
  return Object.is(r, -0) ? "0" : Math.abs(r) < 1e15 ? String(r) : "0";
}

function fine(v) {
  return Number.isFinite(v) ? v.toFixed(9).replace(/\.?0+$/, "") : "0";
}

const matrix = (m) => m.map(fine).join(" ");

function mul(a, b) {
  return [
    a[0] * b[0] + a[2] * b[1], a[1] * b[0] + a[3] * b[1],
    a[0] * b[2] + a[2] * b[3], a[1] * b[2] + a[3] * b[3],
    a[0] * b[4] + a[2] * b[5] + a[4], a[1] * b[4] + a[3] * b[5] + a[5],
  ];
}

const hex4 = (v) => ("000" + v.toString(16)).slice(-4);

function utf16(text) {
  let s = "";
  for (let i = 0; i < text.length; i++) s += hex4(text.charCodeAt(i));
  return s;
}

function pathText(p) {
  const out = [];
  let i = 0;
  while (i < p.length) {
    const c = p[i++];
    if (c === 3) {
      out.push("h");
      continue;
    }
    const n = c === 2 ? 6 : 2;
    out.push(p.slice(i, i + n).map(num).join(" ") + (c === 0 ? " m" : c === 1 ? " l" : " c"));
    i += n;
  }
  return out.join("\n");
}

function color(css) {
  const [hex, alpha] = cssColor(css);
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!m) throw new NoVectorForm("colour " + css);
  return { rgb: m.slice(1).map((v) => num(parseInt(v, 16) / 255)).join(" "), alpha };
}

function graphemes(text) {
  if (JOINED.test(text)) return [text];
  if (typeof Intl !== "undefined" && Intl.Segmenter) return Array.from(new Intl.Segmenter().segment(text), (s) => s.segment);
  return Array.from(text);
}

class Font {
  constructor(css, name, source) {
    this.css = css;
    this.name = name;
    this.source = source;
    this.px = fontPx(css);
    this.ids = new Map();
    this.glyphs = [{ text: "", advance: 0, edges: [] }];
  }

  glyph(text) {
    let id = this.ids.get(text);
    if (id === undefined) {
      id = this.glyphs.length;
      const advance = Math.round((this.source.width(this.css, text) / this.px) * EM);
      this.glyphs.push({ text, advance, edges: this.source.trace(this.css, text) });
      this.ids.set(text, id);
    }
    return id;
  }
}

class PdfBackend {
  constructor(base, extent, source) {
    this.base = base;
    this.extent = extent;
    this.source = source;
    this.out = [];
    this.clips = null;
    this.fonts = new Map();
    this.states = new Map();
    this.patterns = new Map();
  }

  // Every drawing stands between q and Q under its own transform; the clip stays until it changes.
  draw(st, body) {
    if (this.clips !== st.clips) {
      if (this.clips) this.out.push("Q");
      this.out.push("q");
      for (const e of st.clips) this.out.push((e.path.length ? pathText(e.path) : "0 0 0 0 re") + (e.eo ? "\nW* n" : "\nW n"));
      this.clips = st.clips;
    }
    this.out.push("q", matrix(st.T) + " cm", ...body, "Q");
  }

  finish() {
    if (this.clips) this.out.push("Q");
    this.clips = null;
    return this.out.join("\n");
  }

  state(st, alpha) {
    let mode = "Normal";
    if (st.comp !== "source-over") {
      if (!BLEND[st.comp]) throw new NoVectorForm("composition " + st.comp);
      mode = st.comp[0].toUpperCase() + st.comp.slice(1);
    }
    const a = num(alpha * st.opacity);
    const key = `<< /CA ${a} /ca ${a} /BM /${mode} >>`;
    if (!this.states.has(key)) this.states.set(key, "G" + this.states.size);
    return `/${this.states.get(key)} gs`;
  }

  // The operators that set a paint for filling, or for stroking.
  paint(st, paint, stroke) {
    if (typeof paint === "string") {
      const c = color(paint);
      return [this.state(st, c.alpha), c.rgb + (stroke ? " RG" : " rg")];
    }
    if (paint[0] !== "h") throw new NoVectorForm("gradient");
    const [, style, fg, bg] = paint;
    const f = color(fg);
    const b = bg ? color(bg) : null;
    if (b && b.alpha !== f.alpha) throw new NoVectorForm("hatch on a ground of another opacity");
    const size = style <= 8 ? 4 : 8;
    const body = [];
    if (b) body.push(b.rgb + " rg", `0 0 ${size} ${size} re f`);
    if (style <= 8) {
      body.push(f.rgb + " rg");
      const level = DENSITY[style - 2] * 16;
      for (let i = 0; i < 16; i++) if (BAYER[i] < level) body.push(`${i % 4} ${Math.floor(i / 4)} 1 1 re`);
      body.push("f");
    } else {
      body.push(f.rgb + " RG 1 w");
      if (style === 9 || style === 11) body.push("0 4.5 m 8 4.5 l");
      if (style === 10 || style === 11) body.push("4.5 0 m 4.5 8 l");
      if (style === 12 || style === 14) body.push("0 8 m 8 0 l -1 1 m 1 -1 l 7 9 m 9 7 l");
      if (style === 13 || style === 14) body.push("0 0 m 8 8 l -1 7 m 1 9 l 7 -1 m 9 1 l");
      body.push("S");
    }
    // A pattern starts from the page, not from the transform in force.
    const m = mul(mul(this.base, st.T), [1, 0, 0, 1, st.bo[0], st.bo[1]]);
    const dict = `/Type /Pattern /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 ${size} ${size}] /XStep ${size} /YStep ${size} /Resources << >> /Matrix [${matrix(m)}]`;
    const key = dict + body.join("\n");
    if (!this.patterns.has(key)) this.patterns.set(key, { name: "P" + this.patterns.size, dict, body: body.join("\n") });
    const name = this.patterns.get(key).name;
    return [this.state(st, f.alpha), stroke ? `/Pattern CS /${name} SCN` : `/Pattern cs /${name} scn`];
  }

  pen(st, pen) {
    const w = penWidth(pen, st.T);
    const out = this.paint(st, pen[0], true);
    out.push(`${fine(w)} w ${[0, 2, 1][pen[2]] || 0} J ${[0, 2, 1][pen[3]] || 0} j ${num(Math.max(1, pen[4] > 0 ? pen[4] : 2))} M`);
    const dash = pen[5] && pen[5].some((v) => v > 0) ? pen[5].map((v) => num(v * w)).join(" ") : "";
    out.push(`[${dash}] ${dash ? num((pen[6] || 0) * w) : 0} d`);
    return out;
  }

  shape(st, path, eo, doFill, doStroke) {
    if (!path.length) return;
    const text = pathText(path);
    if (doFill && st.brush) this.draw(st, [...this.paint(st, st.brush, false), text, eo ? "f*" : "f"]);
    if (doStroke && st.pen) this.draw(st, [...this.pen(st, st.pen), text, "S"]);
  }

  paintShape(st, path, eo, paint) {
    if (path.length) this.draw(st, [...this.paint(st, paint, false), pathText(path), eo ? "f*" : "f"]);
  }

  strokeWith(st, path, pen) {
    if (pen && path.length) this.draw(st, [...this.pen(st, pen), pathText(path), "S"]);
  }

  text(st, x, y, text) {
    if (!st.pen || !text) return;
    const css = st.font;
    if (!this.fonts.has(css)) this.fonts.set(css, new Font(css, "F" + this.fonts.size, this.source));
    const font = this.fonts.get(css);
    const parts = graphemes(text);
    // Each character stands where the page puts it: the width of the text before it, kerning included.
    const show = [];
    let before = "";
    let pen = 0;
    parts.forEach((part, i) => {
      const id = font.glyph(part);
      const at = this.source.width(css, before) + i * st.spacing;
      const shift = ((pen - at) / font.px) * 1000;
      if (Math.abs(shift) > 0.05) {
        show.push(num(shift));
        pen = at;
      }
      show.push(`<${hex4(id)}>`);
      pen += (font.glyphs[id].advance / EM) * font.px;
      before += part;
    });
    const body = this.paint(st, st.pen[0], false);
    body.push("BT", `/${font.name} ${num(font.px)} Tf`, `1 0 0 -1 ${num(x)} ${num(y)} Tm`, `[${show.join(" ")}] TJ`, "ET");
    if (st.flags) {
      const width = this.source.width(css, text) + parts.length * st.spacing;
      const th = Math.max(1, font.px / 14);
      const line = (dy) => body.push(`${num(x)} ${num(y + dy - th / 2)} ${num(width)} ${num(th)} re f`);
      if (st.flags & 1) line(font.px * 0.12);
      if (st.flags & 2) line(-font.px * 0.3);
      if (st.flags & 4) line(-font.px * 0.85);
    }
    this.draw(st, body);
  }

  image() {
    throw new NoVectorForm("image");
  }

  nested() {
    throw new NoVectorForm("image");
  }

  fillAll(st, paint) {
    this.paintShape(st, rectPath(0, 0, this.extent[0], this.extent[1]), false, paint);
  }
}

async function deflate(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

class File {
  constructor() {
    this.parts = [];
    this.size = 0;
    this.offsets = [];
    this.encoder = new TextEncoder();
  }
  raw(data) {
    const bytes = typeof data === "string" ? this.encoder.encode(data) : data;
    this.parts.push(bytes);
    this.size += bytes.length;
  }
  // Takes the number of an object that is written later.
  reserve() {
    this.offsets.push(0);
    return this.offsets.length;
  }
  object(body, id = this.reserve()) {
    this.offsets[id - 1] = this.size;
    this.raw(`${id} 0 obj\n${body}\nendobj\n`);
    return id;
  }
  async stream(dict, data) {
    const packed = await deflate(typeof data === "string" ? this.encoder.encode(data) : data);
    const id = this.reserve();
    this.offsets[id - 1] = this.size;
    this.raw(`${id} 0 obj\n<< ${dict} /Filter /FlateDecode /Length ${packed.length} >>\nstream\n`);
    this.raw(packed);
    this.raw("\nendstream\nendobj\n");
    return id;
  }
  bytes() {
    const out = new Uint8Array(this.size);
    let at = 0;
    for (const p of this.parts) {
      out.set(p, at);
      at += p.length;
    }
    return out;
  }
}

function toUnicode(glyphs) {
  const lines = [];
  glyphs.forEach((g, id) => {
    if (id) lines.push(`<${hex4(id)}> <${utf16(g.text)}>`);
  });
  const blocks = [];
  for (let i = 0; i < lines.length; i += 100) {
    const part = lines.slice(i, i + 100);
    blocks.push(`${part.length} beginbfchar\n${part.join("\n")}\nendbfchar`);
  }
  return `/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<0000> <ffff>
endcodespacerange
${blocks.join("\n")}
endcmap
CMapName currentdict /CMap defineresource pop
end
end`;
}

async function writeFont(file, font, index) {
  const { bytes, box } = outlineFont(font.glyphs);
  const k = (v) => Math.round((v / EM) * 1000);
  const family = (/px\s*"?([^",]+)/.exec(font.css) || [])[1] || "Text";
  const bold = /\b(bold|[6-9]00)\b/.test(font.css);
  const italic = /\b(italic|oblique)\b/.test(font.css);
  const tag = String.fromCharCode(65 + (index % 26), 65 + (Math.floor(index / 26) % 26));
  const style = (bold ? "Bold" : "") + (italic ? "Italic" : "");
  const name = `XYPL${tag}+${family.replace(/[^A-Za-z0-9]/g, "") || "Text"}${style ? "-" + style : ""}`;
  const data = await file.stream(`/Length1 ${bytes.length}`, bytes);
  const map = await file.stream("", toUnicode(font.glyphs));
  const descriptor = file.object(
    `<< /Type /FontDescriptor /FontName /${name} /Flags ${4 | (italic ? 64 : 0)} /FontBBox [${box.map(k).join(" ")}] ` +
      `/ItalicAngle ${italic ? -12 : 0} /Ascent ${k(box[3])} /Descent ${k(box[1])} /CapHeight ${k(box[3])} /StemV ${bold ? 140 : 80} /FontFile2 ${data} 0 R >>`,
  );
  const widths = font.glyphs.map((g) => num((g.advance / EM) * 1000)).join(" ");
  const cid = file.object(
    `<< /Type /Font /Subtype /CIDFontType2 /BaseFont /${name} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> ` +
      `/FontDescriptor ${descriptor} 0 R /DW 1000 /W [0 [${widths}]] /CIDToGIDMap /Identity >>`,
  );
  return file.object(`<< /Type /Font /Subtype /Type0 /BaseFont /${name} /Encoding /Identity-H /DescendantFonts [${cid} 0 R] /ToUnicode ${map} 0 R >>`);
}

// `ops` is drawn on `width` by `height` units, which fill the page of `pageW` by `pageH` points. Throws NoVectorForm
// when a drawing has no vector form here.
export async function toPDF(ops, width, height, pageW, pageH, title, source) {
  const base = [pageW / width, 0, 0, -pageH / height, 0, pageH];
  const be = new PdfBackend(base, [width, height], source || new CanvasGlyphs());
  interpret(ops, be);
  const content = matrix(base) + " cm\n" + be.finish();

  const file = new File();
  file.raw("%PDF-1.4\n");
  file.raw(new Uint8Array([0x25, 0xe2, 0xe3, 0xcf, 0xd3, 0x0a]));
  const catalog = file.reserve();
  const pages = file.reserve();
  const fonts = [];
  for (const font of be.fonts.values()) fonts.push(`/${font.name} ${await writeFont(file, font, fonts.length)} 0 R`);
  const patterns = [];
  for (const p of be.patterns.values()) patterns.push(`/${p.name} ${await file.stream(p.dict, p.body)} 0 R`);
  const states = Array.from(be.states, ([dict, name]) => `/${name} ${dict}`);
  const body = await file.stream("", content);
  const page = file.object(
    `<< /Type /Page /Parent ${pages} 0 R /MediaBox [0 0 ${pageW.toFixed(3)} ${pageH.toFixed(3)}] /Resources << ` +
      `/Font << ${fonts.join(" ")} >> /Pattern << ${patterns.join(" ")} >> /ExtGState << ${states.join(" ")} >> >> /Contents ${body} 0 R >>`,
  );
  file.object(`<< /Type /Pages /Kids [${page} 0 R] /Count 1 >>`, pages);
  file.object(`<< /Type /Catalog /Pages ${pages} 0 R >>`, catalog);
  const info = file.object(`<< /Title <feff${utf16(title || "")}> /Producer (XYplane) >>`);
  const start = file.size;
  file.raw(
    `xref\n0 ${file.offsets.length + 1}\n0000000000 65535 f \n` +
      file.offsets.map((o) => String(o).padStart(10, "0") + " 00000 n \n").join("") +
      `trailer\n<< /Size ${file.offsets.length + 1} /Root ${catalog} 0 R /Info ${info} 0 R >>\nstartxref\n${start}\n%%EOF\n`,
  );
  return file.bytes();
}
