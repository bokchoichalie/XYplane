// Replays a display list on a Canvas 2D context or writes it as SVG. The Python side (web/py/PySide6/_paint.py,
// QPainter) records the list; keep this table identical to the one at the top of that file.
//
//   Coordinates are logical units of the painter. Colors are CSS strings. Angles are in degrees.
//   A path is a flat number list read command by command: 0 x y (move), 1 x y (line), 2 x1 y1 x2 y2 x y (cubic),
//   3 (close the subpath). A paint is a CSS color string, a gradient or a hatch (see below).
//
//   State
//     ["s"]                                  save the state
//     ["r"]                                  restore the state saved last
//     ["T", a, b, c, d, e, f]                world transform, the canvas matrix order: x' = a x + c y + e
//     ["p", pen]                             pen; pen is 0 (no pen) or [paint, width, cap, join, miter, dash, offset, cosmetic]
//                                            cap 0 flat 1 square 2 round; join 0 miter 1 bevel 2 round; dash is 0 or a list
//                                            in units of the pen width; width 0 or cosmetic: 1 px wide whatever the scale
//     ["b", paint]                           brush; 0 is no brush
//     ["f", css, flags, spacing]             font; flags bit 0 underline, bit 1 strike-out, bit 2 overline; spacing in px
//     ["o", alpha]                           opacity 0..1
//     ["a", aa, smooth]                      render hints: antialiasing and smooth pixmap transform, 0 or 1
//     ["m", mode]                            composition mode, a canvas globalCompositeOperation name
//     ["bo", x, y]                           brush origin
//     ["c", op, evenodd, path]               clip to a path in base coordinates (T is ignored); op 0 replaces the clip, 1 intersects
//     ["cr", op, x, y, w, h]                 clip to a rectangle; op as above
//     ["cn"]                                 no clip
//     ["z"]                                  reset the whole state to the defaults of a new painter, and drop the saved states
//   Paint
//     "#rrggbb" or "rgba(r,g,b,a)"           a color
//     ["g", 0, x1, y1, x2, y2, spread, mode, stops]                   linear gradient
//     ["g", 1, cx, cy, r, fx, fy, fr, spread, mode, stops]            radial gradient
//     ["g", 2, cx, cy, angle, spread, mode, stops]                    conical gradient
//         spread 0 pad 1 reflect 2 repeat; mode 0 logical 1 device (treated as logical) 2 object bounding box;
//         stops is [pos, css, pos, css, ...]
//     ["h", style, fg, bg]                   hatch; style is the Qt.BrushStyle number 2..14 (dense, hor, ver, cross, bdiag,
//                                            fdiag, diagcross); bg is "" for a transparent ground
//   Drawing (the current pen strokes, the current brush fills)
//     ["L", x1, y1, x2, y2]                  line, pen only
//     ["LS", [x1, y1, x2, y2, ...]]          lines
//     ["R", x, y, w, h]                      rectangle
//     ["RR", x, y, w, h, rx, ry]             rounded rectangle, radii in logical units
//     ["E", cx, cy, rx, ry]                  ellipse
//     ["PG", [x, y, ...], evenodd]           closed polygon
//     ["PL", [x, y, ...]]                    polyline, pen only
//     ["PT", [x, y, ...]]                    points, pen only: a dot as wide as the pen
//     ["P", path, evenodd]                   path
//     ["PS", path]                           path, pen only
//     ["FR", x, y, w, h, paint]              rectangle filled with the paint; no pen
//     ["FP", path, evenodd, paint]           path filled with the paint; no pen
//     ["SP", path, pen]                      path stroked with the pen; no brush
//     ["t", x, y, text]                      text with its baseline at y, filled with the pen color
//     ["I", url, sx, sy, sw, sh, dx, dy, dw, dh]   an image by url; sw 0 is the whole image; dw 0 is its own size
//     ["N", ops, lw, lh, sx, sy, sw, sh, dx, dy, dw, dh, layer]   a display list (an image painted with a QPainter) drawn
//                                            into the target rectangle; the source rectangle is in the list's own units
//                                            and the list is clipped to it; layer 1 means it needs its own surface
//                                            "I" and "N" take one more value, "#rrggbb": the picture of a disabled
//                                            control, shown in the grays Qt makes from that background colour
//     ["fill", paint]                        first op of an image display list: the fill of the whole image

const KAPPA = 0.5522847498;
const DEFAULT_PEN = ["#000000", 1, 1, 1, 2, 0, 0, 0];
const DEFAULT_FONT = '12px "Segoe UI", sans-serif';
const CAPS = ["butt", "square", "round"];
const JOINS = ["miter", "bevel", "round"];
const PERIODS = 8;
export const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
export const DENSITY = [0.94, 0.88, 0.63, 0.5, 0.37, 0.12, 0.06];

function makeState() {
  return {
    T: [1, 0, 0, 1, 0, 0],
    pen: DEFAULT_PEN,
    brush: 0,
    font: DEFAULT_FONT,
    flags: 0,
    spacing: 0,
    opacity: 1,
    aa: 0,
    smooth: 0,
    comp: "source-over",
    bo: [0, 0],
    clips: [],
  };
}

// ------------------------------------------------------------------------------------------------- shapes

export function rectPath(x, y, w, h) {
  return [0, x, y, 1, x + w, y, 1, x + w, y + h, 1, x, y + h, 3];
}

function ellipsePath(cx, cy, rx, ry) {
  const kx = rx * KAPPA;
  const ky = ry * KAPPA;
  return [
    0, cx + rx, cy,
    2, cx + rx, cy + ky, cx + kx, cy + ry, cx, cy + ry,
    2, cx - kx, cy + ry, cx - rx, cy + ky, cx - rx, cy,
    2, cx - rx, cy - ky, cx - kx, cy - ry, cx, cy - ry,
    2, cx + kx, cy - ry, cx + rx, cy - ky, cx + rx, cy,
    3,
  ];
}

function roundRectPath(x, y, w, h, rx, ry) {
  rx = Math.max(0, Math.min(rx, w / 2));
  ry = Math.max(0, Math.min(ry, h / 2));
  if (rx === 0 || ry === 0) return rectPath(x, y, w, h);
  const kx = rx * KAPPA;
  const ky = ry * KAPPA;
  const r = x + w;
  const b = y + h;
  return [
    0, x + rx, y,
    1, r - rx, y,
    2, r - rx + kx, y, r, y + ry - ky, r, y + ry,
    1, r, b - ry,
    2, r, b - ry + ky, r - rx + kx, b, r - rx, b,
    1, x + rx, b,
    2, x + rx - kx, b, x, b - ry + ky, x, b - ry,
    1, x, y + ry,
    2, x, y + ry - ky, x + rx - kx, y, x + rx, y,
    3,
  ];
}

function polyPath(pts, close) {
  const out = [];
  for (let i = 0; i + 1 < pts.length; i += 2) out.push(i === 0 ? 0 : 1, pts[i], pts[i + 1]);
  if (close && out.length) out.push(3);
  return out;
}

function linesPath(pts) {
  const out = [];
  for (let i = 0; i + 3 < pts.length; i += 4) out.push(0, pts[i], pts[i + 1], 1, pts[i + 2], pts[i + 3]);
  return out;
}

// The box around all points of a path, the control points included.
function pathBox(p) {
  let x0 = Infinity;
  let y0 = Infinity;
  let x1 = -Infinity;
  let y1 = -Infinity;
  let i = 0;
  while (i < p.length) {
    const c = p[i++];
    const n = c === 0 || c === 1 ? 2 : c === 2 ? 6 : 0;
    for (let k = 0; k < n; k += 2) {
      const x = p[i + k];
      const y = p[i + k + 1];
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (y < y0) y0 = y;
      if (y > y1) y1 = y;
    }
    i += n;
  }
  if (x0 === Infinity) return [0, 0, 0, 0];
  return [x0, y0, x1 - x0, y1 - y0];
}

function pointPath(x, y, pen) {
  const w = pen[1] > 0 ? pen[1] : 1;
  return pen[2] === 2 ? ellipsePath(x, y, w / 2, w / 2) : rectPath(x - w / 2, y - w / 2, w, w);
}

function det(T) {
  return Math.abs(T[0] * T[3] - T[1] * T[2]);
}

// True when a path has straight parts only and each of its points lies on a pixel corner under the matrix `m`.
function onPixelCorners(p, m) {
  let i = 0;
  while (i < p.length) {
    const c = p[i++];
    if (c === 2) return false;
    if (c !== 0 && c !== 1) continue;
    const x = m[0] * p[i] + m[4];
    const y = m[3] * p[i + 1] + m[5];
    if (Math.abs(x - Math.round(x)) > 1e-3 || Math.abs(y - Math.round(y)) > 1e-3) return false;
    i += 2;
  }
  return true;
}

export function penWidth(pen, T) {
  if (pen[7] || !(pen[1] > 0)) return 1 / Math.sqrt(det(T) || 1);
  return pen[1];
}

export function fontPx(font) {
  const m = /(\d+(?:\.\d+)?)px/.exec(font);
  return m ? parseFloat(m[1]) : 12;
}

// ------------------------------------------------------------------------------------------------- interpreter

// Reads the state ops and hands every drawing op to the backend with the state it draws under.
export function interpret(ops, be) {
  let st = makeState();
  let stack = [];
  const clip = (op, entry) => {
    st.clips = op === 0 ? [entry] : st.clips.concat([entry]);
  };
  for (const o of ops) {
    switch (o[0]) {
      case "s":
        stack.push(Object.assign({}, st));
        break;
      case "r":
        if (stack.length) st = stack.pop();
        break;
      case "z":
        st = makeState();
        stack = [];
        break;
      case "T":
        st.T = [o[1], o[2], o[3], o[4], o[5], o[6]];
        break;
      case "p":
        st.pen = o[1];
        break;
      case "b":
        st.brush = o[1];
        break;
      case "f":
        st.font = o[1];
        st.flags = o[2];
        st.spacing = o[3];
        break;
      case "o":
        st.opacity = o[1];
        break;
      case "a":
        st.aa = o[1];
        st.smooth = o[2];
        break;
      case "m":
        st.comp = o[1];
        break;
      case "bo":
        st.bo = [o[1], o[2]];
        break;
      case "c":
        clip(o[1], { path: o[3], eo: !!o[2] });
        break;
      case "cr":
        clip(o[1], { path: rectPath(o[2], o[3], o[4], o[5]), eo: false });
        break;
      case "cn":
        st.clips = [];
        break;
      case "L":
        be.shape(st, linesPath([o[1], o[2], o[3], o[4]]), false, false, true);
        break;
      case "LS":
        be.shape(st, linesPath(o[1]), false, false, true);
        break;
      case "R":
        be.shape(st, rectPath(o[1], o[2], o[3], o[4]), false, true, true);
        break;
      case "RR":
        be.shape(st, roundRectPath(o[1], o[2], o[3], o[4], o[5], o[6]), false, true, true);
        break;
      case "E":
        be.shape(st, ellipsePath(o[1], o[2], o[3], o[4]), false, true, true);
        break;
      case "PG":
        be.shape(st, polyPath(o[1], true), !!o[2], true, true);
        break;
      case "PL":
        be.shape(st, polyPath(o[1], false), false, false, true);
        break;
      case "PT":
        if (st.pen) {
          for (let i = 0; i + 1 < o[1].length; i += 2) be.paintShape(st, pointPath(o[1][i], o[1][i + 1], st.pen), false, st.pen[0]);
        }
        break;
      case "P":
        be.shape(st, o[1], !!o[2], true, true);
        break;
      case "PS":
        be.shape(st, o[1], false, false, true);
        break;
      case "FR":
        be.paintShape(st, rectPath(o[1], o[2], o[3], o[4]), false, o[5]);
        break;
      case "FP":
        be.paintShape(st, o[1], !!o[2], o[3]);
        break;
      case "SP":
        be.strokeWith(st, o[1], o[2]);
        break;
      case "t":
        be.text(st, o[1], o[2], o[3]);
        break;
      case "I":
        be.image(st, o);
        break;
      case "N":
        be.nested(st, o);
        break;
      case "fill":
        be.fillAll(st, o[1]);
        break;
      default:
        break;
    }
  }
}

// ------------------------------------------------------------------------------------------------- disabled look

const grayTables = new Map();

// Qt shows the picture of a disabled control through a table of grays that runs from black over the background
// colour to white. A light background shifts the table to the dark side and a dark one to the light side.
function grayTable(css) {
  let t = grayTables.get(css);
  if (t) return t;
  const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(css);
  const bg = m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : [255, 255, 255];
  const rows = bg.map((v) => {
    const row = new Uint8Array(256);
    for (let i = 0; i < 128; i++) {
      row[i] = (v * (i << 1)) >> 8;
      row[i + 128] = Math.min(v + (i << 1), 255);
    }
    return row;
  });
  const [r, g, b] = bg;
  let intensity = Math.floor((77 * r + 150 * g + 28 * b) / 255);
  const far = 191;
  if ((r - far > g && r - far > b) || (g - far > r && g - far > b) || (b - far > r && b - far > g)) intensity = Math.min(255, intensity + 91);
  else if (intensity <= 128) intensity -= 51;
  t = { rows, offset: 130 - Math.trunc(intensity / 3) };
  grayTables.set(css, t);
  return t;
}

function grayPixels(ctx, w, h, css) {
  const { rows, offset } = grayTable(css);
  const data = ctx.getImageData(0, 0, w, h);
  const px = data.data;
  for (let i = 0; i < px.length; i += 4) {
    if (!px[i + 3]) continue;
    const at = Math.floor(((px[i] * 11 + px[i + 1] * 16 + px[i + 2] * 5) >> 5) / 3) + offset;
    px[i] = rows[0][at];
    px[i + 1] = rows[1][at];
    px[i + 2] = rows[2][at];
  }
  ctx.putImageData(data, 0, 0);
}

// ------------------------------------------------------------------------------------------------- canvas

function makeCanvas(w, h) {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  return c;
}

function trace(ctx, p) {
  let i = 0;
  while (i < p.length) {
    const c = p[i++];
    if (c === 0) {
      ctx.moveTo(p[i], p[i + 1]);
      i += 2;
    } else if (c === 1) {
      ctx.lineTo(p[i], p[i + 1]);
      i += 2;
    } else if (c === 2) {
      ctx.bezierCurveTo(p[i], p[i + 1], p[i + 2], p[i + 3], p[i + 4], p[i + 5]);
      i += 6;
    } else if (c === 3) {
      ctx.closePath();
    } else {
      break;
    }
  }
}

// Stops over the periods -K..K for the spread modes the canvas does not know. Returns [[pos, css], ...] in 0..1.
function periodStops(stops, spread, first, count) {
  const out = [];
  const n = stops.length / 2;
  for (let k = first; k < first + count; k++) {
    const flip = spread === 1 && ((k % 2) + 2) % 2 === 1;
    for (let j = 0; j < n; j++) {
      const idx = flip ? n - 1 - j : j;
      const pos = stops[idx * 2];
      out.push([(k - first + (flip ? 1 - pos : pos)) / count, stops[idx * 2 + 1]]);
    }
  }
  return out;
}

function addStops(g, list) {
  let last = 0;
  for (const [pos, css] of list) {
    last = Math.min(1, Math.max(last, pos));
    g.addColorStop(last, css);
  }
}

const patternCache = new Map();

function hatchCanvas(style, fg, bg) {
  const key = style + "|" + fg + "|" + bg;
  let c = patternCache.get(key);
  if (c) return c;
  if (style <= 8) {
    c = makeCanvas(4, 4);
    const g = c.getContext("2d");
    if (bg) {
      g.fillStyle = bg;
      g.fillRect(0, 0, 4, 4);
    }
    g.fillStyle = fg;
    const level = DENSITY[style - 2] * 16;
    for (let i = 0; i < 16; i++) if (BAYER[i] < level) g.fillRect(i % 4, Math.floor(i / 4), 1, 1);
  } else {
    c = makeCanvas(8, 8);
    const g = c.getContext("2d");
    if (bg) {
      g.fillStyle = bg;
      g.fillRect(0, 0, 8, 8);
    }
    g.strokeStyle = fg;
    g.lineWidth = 1;
    g.beginPath();
    if (style === 9 || style === 11) {
      g.moveTo(0, 4.5);
      g.lineTo(8, 4.5);
    }
    if (style === 10 || style === 11) {
      g.moveTo(4.5, 0);
      g.lineTo(4.5, 8);
    }
    if (style === 12 || style === 14) {
      g.moveTo(0, 8);
      g.lineTo(8, 0);
      g.moveTo(-1, 1);
      g.lineTo(1, -1);
      g.moveTo(7, 9);
      g.lineTo(9, 7);
    }
    if (style === 13 || style === 14) {
      g.moveTo(0, 0);
      g.lineTo(8, 8);
      g.moveTo(-1, 7);
      g.lineTo(1, 9);
      g.moveTo(7, -1);
      g.lineTo(9, 1);
    }
    g.stroke();
  }
  patternCache.set(key, c);
  return c;
}

class CanvasBackend {
  constructor(ctx, base, images, extent) {
    this.ctx = ctx;
    this.base = base;
    this.images = images;
    this.extent = extent;
    this.clips = null;
  }

  // Rebuilds the clip from the pristine state when it changed; everything else is set again for every drawing op.
  sync(st) {
    const ctx = this.ctx;
    const b = this.base;
    if (this.clips !== st.clips) {
      ctx.restore();
      ctx.save();
      ctx.setTransform(b[0], b[1], b[2], b[3], b[4], b[5]);
      for (const e of st.clips) {
        ctx.beginPath();
        trace(ctx, e.path);
        ctx.clip(e.eo ? "evenodd" : "nonzero");
      }
      this.clips = st.clips;
    }
    ctx.setTransform(...this.matrix(st));
    ctx.globalAlpha = st.opacity;
    ctx.globalCompositeOperation = st.comp;
    ctx.imageSmoothingEnabled = !!st.smooth;
    // A picture made much smaller keeps its thin lines only with the better filter.
    if (st.smooth) ctx.imageSmoothingQuality = "high";
  }

  matrix(st) {
    const b = this.base;
    const T = st.T;
    return [
      b[0] * T[0] + b[2] * T[1], b[1] * T[0] + b[3] * T[1],
      b[0] * T[2] + b[2] * T[3], b[1] * T[2] + b[3] * T[3],
      b[0] * T[4] + b[2] * T[5] + b[4], b[1] * T[4] + b[3] * T[5] + b[5],
    ];
  }

  // Qt draws without antialiasing unless the painter asks for it, and a canvas always smooths. A straight stroke
  // on pixel corners that is an odd number of device pixels wide therefore moves half a pixel, to cover whole
  // pixels as Qt's does. Returns true when the path must be traced again.
  crisp(st, path) {
    if (st.aa) return false;
    const m = this.matrix(st);
    if (m[1] || m[2]) return false;
    const device = Math.max(1, Math.round(this.ctx.lineWidth * Math.abs(m[0])));
    if (device % 2 === 0 || !onPixelCorners(path, m)) return false;
    this.ctx.setTransform(m[0], 0, 0, m[3], m[4] + 0.5, m[5] + 0.5);
    return true;
  }

  style(st, paint, box) {
    const ctx = this.ctx;
    if (typeof paint === "string") return paint;
    if (paint[0] === "h") {
      const pat = ctx.createPattern(hatchCanvas(paint[1], paint[2], paint[3]), "repeat");
      if (pat && pat.setTransform && typeof DOMMatrix !== "undefined") pat.setTransform(new DOMMatrix().translate(st.bo[0], st.bo[1]));
      return pat || paint[2];
    }
    const map = (mode, x, y) => (mode === 2 ? [box[0] + x * box[2], box[1] + y * box[3]] : [x, y]);
    if (paint[1] === 0) {
      const [, , x1, y1, x2, y2, spread, mode, stops] = paint;
      const a = map(mode, x1, y1);
      const b = map(mode, x2, y2);
      if (spread === 0) {
        const g = ctx.createLinearGradient(a[0], a[1], b[0], b[1]);
        addStops(g, periodStops(stops, 0, 0, 1));
        return g;
      }
      const dx = b[0] - a[0];
      const dy = b[1] - a[1];
      const g = ctx.createLinearGradient(a[0] - PERIODS * dx, a[1] - PERIODS * dy, b[0] + PERIODS * dx, b[1] + PERIODS * dy);
      addStops(g, periodStops(stops, spread, -PERIODS, 2 * PERIODS + 1));
      return g;
    }
    if (paint[1] === 1) {
      const [, , cx, cy, r, fx, fy, fr, spread, mode, stops] = paint;
      const c = map(mode, cx, cy);
      const f = map(mode, fx, fy);
      const scale = mode === 2 ? Math.max(box[2], box[3]) : 1;
      const rr = r * scale;
      const fo = fr * scale;
      if (spread === 0) {
        const g = ctx.createRadialGradient(f[0], f[1], fo, c[0], c[1], rr);
        addStops(g, periodStops(stops, 0, 0, 1));
        return g;
      }
      const g = ctx.createRadialGradient(f[0], f[1], fo, c[0], c[1], rr * PERIODS);
      addStops(g, periodStops(stops, spread, 0, PERIODS));
      return g;
    }
    const [, , cx, cy, angle, , mode, stops] = paint;
    const c = map(mode, cx, cy);
    const list = periodStops(stops, 0, 0, 1)
      .map(([p, css]) => [1 - p, css])
      .reverse();
    if (!ctx.createConicGradient) return list.length ? list[0][1] : "#000000";
    const g = ctx.createConicGradient((-angle * Math.PI) / 180, c[0], c[1]);
    addStops(g, list);
    return g;
  }

  applyPen(st, pen) {
    const ctx = this.ctx;
    const w = penWidth(pen, st.T);
    ctx.lineWidth = w;
    ctx.lineCap = CAPS[pen[2]] || "butt";
    ctx.lineJoin = JOINS[pen[3]] || "miter";
    ctx.miterLimit = pen[4] > 0 ? pen[4] : 2;
    if (pen[5] && pen[5].length) {
      let d = pen[5].map((v) => v * w);
      if (d.length % 2) d = d.concat(d);
      ctx.setLineDash(d);
      ctx.lineDashOffset = (pen[6] || 0) * w;
    } else {
      ctx.setLineDash([]);
      ctx.lineDashOffset = 0;
    }
  }

  shape(st, path, eo, doFill, doStroke) {
    this.sync(st);
    const ctx = this.ctx;
    const box = pathBox(path);
    ctx.beginPath();
    trace(ctx, path);
    if (doFill && st.brush) {
      ctx.fillStyle = this.style(st, st.brush, box);
      ctx.fill(eo ? "evenodd" : "nonzero");
    }
    if (doStroke && st.pen) {
      this.applyPen(st, st.pen);
      if (this.crisp(st, path)) {
        ctx.beginPath();
        trace(ctx, path);
      }
      ctx.strokeStyle = this.style(st, st.pen[0], box);
      ctx.stroke();
    }
  }

  paintShape(st, path, eo, paint) {
    this.sync(st);
    const ctx = this.ctx;
    ctx.beginPath();
    trace(ctx, path);
    ctx.fillStyle = this.style(st, paint, pathBox(path));
    ctx.fill(eo ? "evenodd" : "nonzero");
  }

  strokeWith(st, path, pen) {
    if (!pen) return;
    this.sync(st);
    const ctx = this.ctx;
    this.applyPen(st, pen);
    this.crisp(st, path);
    ctx.beginPath();
    trace(ctx, path);
    ctx.strokeStyle = this.style(st, pen[0], pathBox(path));
    ctx.stroke();
  }

  text(st, x, y, text) {
    if (!st.pen || !text) return;
    this.sync(st);
    const ctx = this.ctx;
    const pen = st.pen;
    ctx.font = st.font;
    ctx.textBaseline = "alphabetic";
    ctx.textAlign = "left";
    if ("letterSpacing" in ctx) ctx.letterSpacing = st.spacing ? st.spacing + "px" : "0px";
    ctx.fillStyle = this.style(st, pen[0], [x, y - fontPx(st.font), 1, fontPx(st.font)]);
    ctx.fillText(text, x, y);
    if (st.flags) {
      const size = fontPx(st.font);
      const width = ctx.measureText(text).width + (st.spacing && !("letterSpacing" in ctx) ? st.spacing * text.length : 0);
      const th = Math.max(1, size / 14);
      ctx.save();
      const rect = (dy) => ctx.fillRect(x, y + dy - th / 2, width, th);
      if (st.flags & 1) rect(size * 0.12);
      if (st.flags & 2) rect(-size * 0.3);
      if (st.flags & 4) rect(-size * 0.85);
      ctx.restore();
    }
  }

  image(st, o) {
    const img = this.images && this.images.get(o[1]);
    if (!img) return;
    this.sync(st);
    const [, , sx, sy, sw, sh, dx, dy, dw, dh] = o;
    const iw = img.naturalWidth || img.width || 0;
    const ih = img.naturalHeight || img.height || 0;
    const w = dw || (sw ? sw : iw);
    const h = dh || (sh ? sh : ih);
    if (o[10] && w > 0 && h > 0) {
      // The grays are made from the pixels the picture has on the screen.
      const [pw, ph] = this.pixelSize(st, w, h);
      const surface = makeCanvas(pw, ph);
      const sctx = surface.getContext("2d");
      if (sw) sctx.drawImage(img, sx, sy, sw, sh, 0, 0, pw, ph);
      else sctx.drawImage(img, 0, 0, pw, ph);
      grayPixels(sctx, pw, ph, o[10]);
      this.ctx.drawImage(surface, dx, dy, w, h);
      return;
    }
    if (sw) this.ctx.drawImage(img, sx, sy, sw, sh, dx, dy, w, h);
    else this.ctx.drawImage(img, dx, dy, w, h);
  }

  pixelSize(st, w, h) {
    const b = this.base;
    const dev = Math.sqrt(Math.abs(b[0] * b[3] - b[1] * b[2])) * Math.sqrt(det(st.T) || 1);
    return [Math.max(1, Math.min(8192, Math.ceil(w * dev))), Math.max(1, Math.min(8192, Math.ceil(h * dev)))];
  }

  fillAll(st, paint) {
    this.sync(st);
    const [w, h] = this.extent;
    this.ctx.fillStyle = this.style(st, paint, [0, 0, w, h]);
    this.ctx.fillRect(0, 0, w, h);
  }

  nested(st, o) {
    const [, ops, lw, lh, sx, sy, sw, sh, dx, dy, dw, dh, layer] = o;
    const w = sw || lw;
    const h = sh || lh;
    const tw = dw || w;
    const th = dh || h;
    if (!w || !h || !ops.length) return;
    this.sync(st);
    const ctx = this.ctx;
    const kx = tw / w;
    const ky = th / h;
    const T = st.T;
    const b = this.base;
    if (layer || o[13]) {
      const [pw, ph] = this.pixelSize(st, tw, th);
      const surface = makeCanvas(pw, ph);
      const sctx = surface.getContext("2d");
      const m = [pw / w, 0, 0, ph / h, -sx * (pw / w), -sy * (ph / h)];
      runOps(sctx, ops, m, this.images, [lw || w, lh || h]);
      if (o[13]) grayPixels(sctx, pw, ph, o[13]);
      ctx.drawImage(surface, dx, dy, tw, th);
      return;
    }
    const m = [
      b[0] * T[0] + b[2] * T[1], b[1] * T[0] + b[3] * T[1],
      b[0] * T[2] + b[2] * T[3], b[1] * T[2] + b[3] * T[3],
      b[0] * T[4] + b[2] * T[5] + b[4], b[1] * T[4] + b[3] * T[5] + b[5],
    ];
    const n = [
      m[0] * kx, m[1] * kx, m[2] * ky, m[3] * ky,
      m[0] * (dx - sx * kx) + m[2] * (dy - sy * ky) + m[4],
      m[1] * (dx - sx * kx) + m[3] * (dy - sy * ky) + m[5],
    ];
    ctx.save();
    ctx.setTransform(m[0], m[1], m[2], m[3], m[4], m[5]);
    ctx.beginPath();
    ctx.rect(dx, dy, tw, th);
    ctx.clip();
    runOps(ctx, ops, n, this.images, [lw || w, lh || h]);
    ctx.restore();
    this.clips = null;
  }
}

function runOps(ctx, ops, base, images, extent) {
  ctx.save();
  const be = new CanvasBackend(ctx, base, images, extent);
  try {
    interpret(ops, be);
  } finally {
    ctx.restore();
  }
}

// Draws `ops` on `ctx`. options.scale multiplies every coordinate (the device pixel ratio); options.images is a
// Map-like of url to a drawable image. The context state is the same after the call as before it.
export function replay(ctx, ops, options) {
  const o = options || {};
  const s = o.scale || 1;
  const canvas = ctx.canvas;
  const extent = canvas && canvas.width ? [canvas.width / s, canvas.height / s] : [0, 0];
  ctx.save();
  try {
    runOps(ctx, ops, [s, 0, 0, s, 0, 0], o.images || null, extent);
  } finally {
    ctx.restore();
  }
}

// ------------------------------------------------------------------------------------------------- svg

function n4(v) {
  const r = Math.round(v * 10000) / 10000;
  return Object.is(r, -0) ? "0" : String(r);
}

function esc(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function svgPath(p) {
  const out = [];
  let i = 0;
  while (i < p.length) {
    const c = p[i++];
    if (c === 0) {
      out.push("M" + n4(p[i]) + " " + n4(p[i + 1]));
      i += 2;
    } else if (c === 1) {
      out.push("L" + n4(p[i]) + " " + n4(p[i + 1]));
      i += 2;
    } else if (c === 2) {
      out.push("C" + [0, 1, 2, 3, 4, 5].map((k) => n4(p[i + k])).join(" "));
      i += 6;
    } else if (c === 3) {
      out.push("Z");
    } else {
      break;
    }
  }
  return out.join("");
}

export function cssColor(css) {
  // SVG 1.1 readers do not know rgba(); split it into color and opacity.
  const m = /^rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\d.]+)\s*\)$/.exec(css);
  if (!m) return [css, 1];
  const hex = (v) => ("0" + Number(v).toString(16)).slice(-2);
  return ["#" + hex(m[1]) + hex(m[2]) + hex(m[3]), parseFloat(m[4])];
}

export const BLEND = { multiply: "multiply", screen: "screen", overlay: "overlay", darken: "darken", lighten: "lighten", difference: "difference", exclusion: "exclusion" };

class SvgBackend {
  constructor(shared, prefix) {
    this.shared = shared; // { defs: [], id: 0 }
    this.out = [];
    this.prefix = prefix;
    this.clipIds = new Map();
  }

  newId(kind) {
    return this.prefix + kind + ++this.shared.id;
  }

  clipId(entry) {
    let id = this.clipIds.get(entry);
    if (!id) {
      id = this.newId("c");
      const rule = entry.eo ? ' clip-rule="evenodd"' : "";
      this.shared.defs.push('<clipPath id="' + id + '"><path d="' + svgPath(entry.path) + '"' + rule + "/></clipPath>");
      this.clipIds.set(entry, id);
    }
    return id;
  }

  wrap(st, el) {
    let s = el;
    for (let i = st.clips.length - 1; i >= 0; i--) s = '<g clip-path="url(#' + this.clipId(st.clips[i]) + ')">' + s + "</g>";
    this.out.push(s);
  }

  common(st) {
    const T = st.T;
    let a = "";
    if (!(T[0] === 1 && T[1] === 0 && T[2] === 0 && T[3] === 1 && T[4] === 0 && T[5] === 0)) {
      a += ' transform="matrix(' + T.map(n4).join(" ") + ')"';
    }
    if (st.opacity !== 1) a += ' opacity="' + n4(st.opacity) + '"';
    if (BLEND[st.comp]) a += ' style="mix-blend-mode:' + BLEND[st.comp] + '"';
    return a;
  }

  // The fill or stroke attribute value of a paint; gradients and hatches are put in <defs>.
  paintRef(st, paint, box) {
    if (typeof paint === "string") {
      const [c, a] = cssColor(paint);
      return [c, a];
    }
    const id = this.newId(paint[0] === "h" ? "h" : "g");
    if (paint[0] === "h") {
      const [, style, fg, bg] = paint;
      const [fc, fa] = cssColor(fg);
      let body = "";
      let size = 8;
      if (bg) {
        const [bc, ba] = cssColor(bg);
        body += '<rect width="8" height="8" fill="' + bc + '"' + (ba < 1 ? ' fill-opacity="' + n4(ba) + '"' : "") + "/>";
      }
      if (style <= 8) {
        size = 4;
        const level = DENSITY[style - 2] * 16;
        body = body.replace(/width="8" height="8"/, 'width="4" height="4"');
        for (let i = 0; i < 16; i++) {
          if (BAYER[i] < level) body += '<rect x="' + (i % 4) + '" y="' + Math.floor(i / 4) + '" width="1" height="1" fill="' + fc + '"/>';
        }
      } else {
        let d = "";
        if (style === 9 || style === 11) d += "M0 4.5H8";
        if (style === 10 || style === 11) d += "M4.5 0V8";
        if (style === 12 || style === 14) d += "M0 8L8 0M-1 1L1 -1M7 9L9 7";
        if (style === 13 || style === 14) d += "M0 0L8 8M-1 7L1 9M7 -1L9 1";
        body += '<path d="' + d + '" stroke="' + fc + '" stroke-width="1" fill="none"/>';
      }
      this.shared.defs.push(
        '<pattern id="' + id + '" patternUnits="userSpaceOnUse" x="' + n4(st.bo[0]) + '" y="' + n4(st.bo[1]) + '" width="' + size + '" height="' + size + '">' + body + "</pattern>",
      );
      return ["url(#" + id + ")", 1];
    }
    const kind = paint[1];
    const stops = paint[kind === 0 ? 8 : kind === 1 ? 10 : 7];
    const mode = paint[kind === 0 ? 7 : kind === 1 ? 9 : 6];
    const spread = kind === 2 ? 0 : paint[kind === 0 ? 6 : 8];
    const units = mode === 2 ? "objectBoundingBox" : "userSpaceOnUse";
    const stopXml = () => {
      let s = "";
      for (let i = 0; i + 1 < stops.length; i += 2) {
        const [c, a] = cssColor(stops[i + 1]);
        s += '<stop offset="' + n4(Math.min(1, Math.max(0, stops[i]))) + '" stop-color="' + c + '"' + (a < 1 ? ' stop-opacity="' + n4(a) + '"' : "") + "/>";
      }
      return s;
    };
    const sm = ' spreadMethod="' + ["pad", "reflect", "repeat"][spread] + '"';
    if (kind === 0) {
      this.shared.defs.push(
        '<linearGradient id="' + id + '" gradientUnits="' + units + '" x1="' + n4(paint[2]) + '" y1="' + n4(paint[3]) + '" x2="' + n4(paint[4]) + '" y2="' + n4(paint[5]) + '"' + sm + ">" + stopXml() + "</linearGradient>",
      );
    } else if (kind === 1) {
      this.shared.defs.push(
        '<radialGradient id="' + id + '" gradientUnits="' + units + '" cx="' + n4(paint[2]) + '" cy="' + n4(paint[3]) + '" r="' + n4(paint[4]) + '" fx="' + n4(paint[5]) + '" fy="' + n4(paint[6]) + '"' + (paint[7] ? ' fr="' + n4(paint[7]) + '"' : "") + sm + ">" + stopXml() + "</radialGradient>",
      );
    } else {
      // SVG has no conical gradient; the first stop color stands in for it.
      const [c, a] = cssColor(stops.length > 1 ? stops[1] : "#000000");
      return [c, a];
    }
    return ["url(#" + id + ")", 1];
  }

  penAttrs(st, pen, box) {
    const [ref, alpha] = this.paintRef(st, pen[0], box);
    let a = ' stroke="' + ref + '"';
    if (alpha < 1) a += ' stroke-opacity="' + n4(alpha) + '"';
    const w = penWidth(pen, st.T);
    a += ' stroke-width="' + n4(w) + '"';
    if (pen[2] !== 0) a += ' stroke-linecap="' + (pen[2] === 1 ? "square" : "round") + '"';
    if (pen[3] !== 0) a += ' stroke-linejoin="' + (pen[3] === 1 ? "bevel" : "round") + '"';
    else a += ' stroke-miterlimit="' + n4(pen[4] > 0 ? pen[4] : 2) + '"';
    if (pen[5] && pen[5].length) {
      let d = pen[5].map((v) => v * w);
      if (d.length % 2) d = d.concat(d);
      a += ' stroke-dasharray="' + d.map(n4).join(" ") + '"';
      if (pen[6]) a += ' stroke-dashoffset="' + n4(pen[6] * w) + '"';
    }
    return a;
  }

  shape(st, path, eo, doFill, doStroke) {
    const box = pathBox(path);
    let a = ' d="' + svgPath(path) + '"';
    if (doFill && st.brush) {
      const [ref, alpha] = this.paintRef(st, st.brush, box);
      a += ' fill="' + ref + '"' + (alpha < 1 ? ' fill-opacity="' + n4(alpha) + '"' : "") + (eo ? ' fill-rule="evenodd"' : "");
    } else {
      a += ' fill="none"';
    }
    if (doStroke && st.pen) a += this.penAttrs(st, st.pen, box);
    this.wrap(st, "<path" + a + this.common(st) + "/>");
  }

  paintShape(st, path, eo, paint) {
    const [ref, alpha] = this.paintRef(st, paint, pathBox(path));
    const a = ' d="' + svgPath(path) + '" fill="' + ref + '"' + (alpha < 1 ? ' fill-opacity="' + n4(alpha) + '"' : "") + (eo ? ' fill-rule="evenodd"' : "");
    this.wrap(st, "<path" + a + this.common(st) + "/>");
  }

  strokeWith(st, path, pen) {
    if (!pen) return;
    this.wrap(st, '<path d="' + svgPath(path) + '" fill="none"' + this.penAttrs(st, pen, pathBox(path)) + this.common(st) + "/>");
  }

  text(st, x, y, text) {
    if (!st.pen || !text) return;
    const [ref, alpha] = this.paintRef(st, st.pen[0], [x, y, 1, 1]);
    const deco = [];
    if (st.flags & 1) deco.push("underline");
    if (st.flags & 2) deco.push("line-through");
    if (st.flags & 4) deco.push("overline");
    let style = "font:" + esc(st.font).replace(/&quot;/g, "'");
    if (st.spacing) style += ";letter-spacing:" + n4(st.spacing) + "px";
    if (deco.length) style += ";text-decoration:" + deco.join(" ");
    if (BLEND[st.comp]) style += ";mix-blend-mode:" + BLEND[st.comp];
    let a = ' x="' + n4(x) + '" y="' + n4(y) + '" fill="' + ref + '"' + (alpha < 1 ? ' fill-opacity="' + n4(alpha) + '"' : "");
    const T = st.T;
    if (!(T[0] === 1 && T[1] === 0 && T[2] === 0 && T[3] === 1 && T[4] === 0 && T[5] === 0)) a += ' transform="matrix(' + T.map(n4).join(" ") + ')"';
    if (st.opacity !== 1) a += ' opacity="' + n4(st.opacity) + '"';
    this.wrap(st, "<text" + a + ' xml:space="preserve" style="' + style + '">' + esc(text) + "</text>");
  }

  image(st, o) {
    const [, url, , , , , dx, dy, dw, dh] = o;
    let a = ' href="' + esc(url) + '" x="' + n4(dx) + '" y="' + n4(dy) + '" preserveAspectRatio="none"';
    if (dw) a += ' width="' + n4(dw) + '"';
    if (dh) a += ' height="' + n4(dh) + '"';
    this.wrap(st, "<image" + a + this.common(st) + "/>");
  }

  fillAll(st, paint) {
    const [w, h] = this.shared.extent;
    this.paintShape(st, rectPath(0, 0, w, h), false, paint);
  }

  nested(st, o) {
    const [, ops, lw, lh, sx, sy, sw, sh, dx, dy, dw, dh] = o;
    const w = sw || lw;
    const h = sh || lh;
    const tw = dw || w;
    const th = dh || h;
    if (!w || !h || !ops.length) return;
    const kx = tw / w;
    const ky = th / h;
    const inner = new SvgBackend(this.shared, this.prefix);
    const saved = this.shared.extent;
    this.shared.extent = [lw || w, lh || h];
    interpret(ops, inner);
    this.shared.extent = saved;
    const id = this.newId("c");
    this.shared.defs.push('<clipPath id="' + id + '"><rect x="' + n4(sx) + '" y="' + n4(sy) + '" width="' + n4(w) + '" height="' + n4(h) + '"/></clipPath>');
    const m = [kx, 0, 0, ky, dx - sx * kx, dy - sy * ky];
    const body = '<g transform="matrix(' + m.map(n4).join(" ") + ')"><g clip-path="url(#' + id + ')">' + inner.out.join("") + "</g></g>";
    this.wrap(st, "<g" + this.common(st) + ">" + body + "</g>");
  }
}

// The display list as a standalone SVG document of width by height units. `title` is put in <title>.
export function toSVG(ops, width, height, title) {
  const shared = { defs: [], id: 0, extent: [width, height] };
  const be = new SvgBackend(shared, "");
  interpret(ops, be);
  const w = n4(width);
  const h = n4(height);
  return (
    '<?xml version="1.0" encoding="UTF-8"?>\n' +
    '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + " " + h + '">' +
    (title ? "<title>" + esc(title) + "</title>" : "") +
    (shared.defs.length ? "<defs>" + shared.defs.join("") + "</defs>" : "") +
    be.out.join("") +
    "</svg>\n"
  );
}
