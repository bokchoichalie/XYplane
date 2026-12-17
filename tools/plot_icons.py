import math
import sys
from pathlib import Path

C = {"frame": "#8A9BB2", "ink": "#0B2242", "data": "#0992AA", "accent": "#FF6D1A", "result": "#B42318"}
TICKS_X = "M16 40v-2M24 40v-2M32 40v-2M40 40v-2"
TICKS_Y = "M8 32h2M8 24h2M8 16h2"


def axes(x_ticks=True, y_ticks=True):
    ticks = (TICKS_X if x_ticks else "") + (TICKS_Y if y_ticks else "")
    return [("frame", "M8 6v34h34")] + ([("frame", ticks, 'stroke-width="1"')] if ticks else [])


# Bars and peaks stand on the X axis, so X ticks would sit inside them.
AXES = axes()
AXES_NX = axes(x_ticks=False)


def ell(cx, cy, rx, ry):
    return f"M{cx - rx} {cy}a{rx} {ry} 0 1 0 {2 * rx} 0a{rx} {ry} 0 1 0 {-2 * rx} 0"


def marks(role, pts, r=2.0, ring=False):
    extra = 'stroke="#FFFFFF" stroke-width="1"' if ring else 'stroke="none"'
    return [("dot", role, (x, y, r), extra) for x, y in pts]


def box(cx, role, top, q3, med, q1, bottom, w=5):
    x0 = cx - w / 2
    return [(role, f"M{x0} {q3}h{w}v{q1 - q3}h{-w}zM{x0} {med}h{w}"),
            (role, f"M{cx} {q3}V{top}M{cx} {q1}V{bottom}M{cx - 1.5} {top}h3M{cx - 1.5} {bottom}h3")]


def poly(pts, close=False):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts) + ("z" if close else "")


def iso(o=(10, 36), u=(18, 6), v=(14, -7), z=(0, -16)):
    return lambda a, b, c: (o[0] + a * u[0] + b * v[0] + c * z[0], o[1] + a * u[1] + b * v[1] + c * z[1])


def iso_axes(P):
    return ("frame", poly([P(1, 0, 0), P(0, 0, 0), P(0, 1, 0)]) + poly([P(0, 0, 0), P(0, 0, 1.6)]))


def arrow(x0, y0, x1, y1, head=2.2):
    dx, dy = x1 - x0, y1 - y0
    n = math.hypot(dx, dy) or 1
    ux, uy = dx / n, dy / n
    lx, ly = x1 - head * ux + head * 0.6 * uy, y1 - head * uy - head * 0.6 * ux
    rx, ry = x1 - head * ux - head * 0.6 * uy, y1 - head * uy + head * 0.6 * ux
    return f"M{x0:.1f} {y0:.1f}L{x1:.1f} {y1:.1f}M{lx:.1f} {ly:.1f}L{x1:.1f} {y1:.1f}L{rx:.1f} {ry:.1f}"


def surface():
    o, u, v, z = (10, 36), (18, 6), (14, -7), (0, -16)

    def p(a, b):
        h = 0.6 + 0.28 * math.sin(2 * math.pi * a) * math.cos(1.2 * math.pi * b - 0.3)
        return (o[0] + a * u[0] + b * v[0] + h * z[0], o[1] + a * u[1] + b * v[1] + h * z[1])

    def line(fixed, along_u):
        pts = [p(t / 12, fixed) if along_u else p(fixed, t / 12) for t in range(13)]
        return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)

    mesh = "".join(line(k / 4, True) for k in range(1, 5)) + "".join(line(k / 4, False) for k in range(5))
    floor = f"M{o[0]} {o[1]}l{u[0]} {u[1]}M{o[0]} {o[1]}l{v[0]} {v[1]}M{o[0]} {o[1]}V6"
    return [("frame", floor), ("data", mesh), ("ink", line(0, True))]


def peak(x, base, scale=1.0, width=22):
    xs = [x + width * t / 30 for t in range(31)]
    ys = [base - scale * (10 * math.exp(-((t / 30 - 0.35) / 0.07) ** 2) + 5 * math.exp(-((t / 30 - 0.7) / 0.08) ** 2)) for t in range(31)]
    return list(zip(xs, ys))


# White fills hide the curves behind each trace, so the stack reads front to back.
def waterfall2d():
    parts = list(AXES_NX)
    for k in reversed(range(4)):
        pts = peak(10 + 3 * k, 38 - 6 * k, 0.9)
        role = "accent" if k == 1 else "data"
        parts += [("solid:#FFFFFF", poly(pts) + f"V{38 - 6 * k}H{pts[0][0]:.1f}z"), (role, poly(pts))]
    return parts


def waterfall3d():
    P = iso()
    parts = [iso_axes(P)]
    for k in reversed(range(4)):
        b = 0.15 + 0.25 * k
        pts = [P(t / 30, b, 0.05 + 0.75 * math.exp(-((t / 30 - 0.4 - 0.05 * k) / 0.1) ** 2) + 0.25 * math.exp(-((t / 30 - 0.75) / 0.08) ** 2)) for t in range(31)]
        base = [P(1, b, 0), P(0, b, 0)]
        parts += [("solid:#FFFFFF", poly(pts + base, True)), ("accent" if k == 2 else "data", poly(pts))]
    return parts


def violin(cx, role):
    d = (f"M{cx} 8C{cx - 3} 12 {cx - 7} 16 {cx - 7} 22C{cx - 7} 28 {cx - 2} 31 {cx - 1} 35L{cx} 38L{cx + 1} 35"
         f"C{cx + 2} 31 {cx + 7} 28 {cx + 7} 22C{cx + 7} 16 {cx + 3} 12 {cx} 8z")
    return [(role, d), ("ink", f"M{cx} 14v18M{cx - 1.5} 19h3v7h-3z")]


def scatter_matrix():
    parts = []
    xs = [7, 19, 31]
    for i, x in enumerate(xs):
        for j, y in enumerate([6, 18, 30]):
            parts.append(("frame", f"M{x} {y}h10v10h-10z"))
            if i == j:
                parts.append(("accent", f"M{x + 2} {y + 10}v-4h2v4M{x + 4} {y + 10}v-7h2v7M{x + 6} {y + 10}v-3h2v3"))
            else:
                s = 1 if (i + j) % 2 else -1
                pts = [(x + 2.5, y + (7.5 if s > 0 else 2.5)), (x + 4.5, y + 5.5 + (s > 0)), (x + 6, y + (4 if s > 0 else 6)), (x + 8, y + (2.5 if s > 0 else 7.5))]
                parts += marks("data", pts, 1.1)
    return parts


def heatmap():
    ramp = ["#E3F4F6", "#9FD6DF", "#0992AA", "#F7A26B", "#FF6D1A"]
    parts = []
    for i in range(5):
        for j in range(5):
            v = math.exp(-(((i - 3) / 1.6) ** 2 + ((j - 1) / 1.8) ** 2))
            c = ramp[min(4, int(v * 5))]
            x, y = 8 + i * 6.8, 6 + j * 6.8
            parts.append((f"solid:{c}", f"M{x + 0.4:.1f} {y + 0.4:.1f}h6v6h-6z"))
    return parts


def polar_grid(cx=24, cy=23):
    circles = "".join(ell(cx, cy, r, r) for r in (6, 11.5, 17))
    spokes = "".join(f"M{cx + 17 * math.cos(a):.1f} {cy + 17 * math.sin(a):.1f}L{cx - 17 * math.cos(a):.1f} {cy - 17 * math.sin(a):.1f}"
                     for a in (0, math.pi / 4, math.pi / 2, 3 * math.pi / 4))
    return ("frame", circles + spokes, 'stroke-width="1"')


def polar_curve():
    pts = []
    for t in range(73):
        a = 2 * math.pi * t / 72
        r = 4 + 12 * abs(math.cos(a)) ** 1.5 * (1 if math.cos(a) > 0 else 0.55)
        pts.append((24 + r * math.cos(a - math.pi / 2), 23 + r * math.sin(a - math.pi / 2)))
    return poly(pts, True)


TRI = ((24, 6), (42, 38), (6, 38))


def tri_point(a, b, c):
    s = a + b + c
    return (sum(w * p[0] for w, p in zip((a, b, c), TRI)) / s, sum(w * p[1] for w, p in zip((a, b, c), TRI)) / s)


def tri_grid():
    d = ""
    for f in (1 / 3, 2 / 3):
        for i in range(3):
            j, k = (i + 1) % 3, (i + 2) % 3
            w1 = [0, 0, 0]; w1[i] = f; w1[j] = 1 - f
            w2 = [0, 0, 0]; w2[i] = f; w2[k] = 1 - f
            d += poly([tri_point(*w1), tri_point(*w2)])
    return ("frame", d, 'stroke-width="0.75"')


def bars3d():
    P = iso(o=(8, 34), u=(9, 4.5), v=(8, -4), z=(0, -1))
    parts = [("frame", poly([P(2.6, 0, 0), P(0, 0, 0), P(0, 2.6, 0)]) + poly([P(0, 0, 0), P(0, 0, 28)]))]
    bars = [(0.3, 1.5, 20, "data"), (1.5, 1.5, 12, "data"), (0.3, 0.3, 14, "accent"), (1.5, 0.3, 24, "data")]
    w = 0.8
    for a, b, h, role in sorted(bars, key=lambda t: (-t[1], t[0])):
        top = [P(a, b, h), P(a + w, b, h), P(a + w, b + w, h), P(a, b + w, h)]
        front = [P(a, b, 0), P(a + w, b, 0), P(a + w, b, h), P(a, b, h)]
        side = [P(a + w, b, 0), P(a + w, b + w, 0), P(a + w, b + w, h), P(a + w, b, h)]
        for face in (front, side, top):
            parts += [("solid:#FFFFFF", poly(face, True)), (role, poly(face, True))]
    return parts


def vectors3d():
    P = iso()
    parts = [iso_axes(P)]
    for a, b, c, role in ((0.2, 0.2, 0.2, "data"), (0.6, 0.2, 0.3, "data"), (0.2, 0.7, 0.4, "data"), (0.65, 0.65, 0.5, "accent")):
        x0, y0 = P(a, b, c)
        x1, y1 = P(a + 0.25, b + 0.1, c + 0.45)
        parts.append((role, arrow(x0, y0, x1, y1)))
    return parts


def trajectory3d():
    P = iso()
    pts = [P(0.5 + 0.38 * math.cos(t / 40 * 4 * math.pi), 0.5 + 0.38 * math.sin(t / 40 * 4 * math.pi), 0.1 + 1.2 * t / 40) for t in range(41)]
    return [iso_axes(P), ("data", poly(pts))] + marks("accent", [pts[0], pts[-1]], 1.8)


def scatter3d():
    P = iso()
    pts = [(0.2, 0.3, 0.6), (0.4, 0.7, 1.0), (0.6, 0.2, 0.4), (0.8, 0.6, 1.2), (0.3, 0.5, 1.1), (0.7, 0.8, 0.7), (0.5, 0.4, 0.8)]
    drops = "".join(poly([P(a, b, c), P(a, b, 0)]) for a, b, c in pts)
    return [iso_axes(P), ("frame", drops, 'stroke-dasharray="1.5 1.5" stroke-width="0.75"')] + marks("data", [P(*p) for p in pts[:-1]], 2) + marks("accent", [P(*pts[-1])], 2)


def vector2d():
    parts = list(AXES)
    for i, x in enumerate((14, 25, 36)):
        for j, y in enumerate((12, 23, 34)):
            a = math.atan2(y - 23, x - 25) + math.pi / 2
            L = 7 if (i, j) != (1, 1) else 4
            parts.append(("accent" if (i, j) == (2, 0) else "data", arrow(x - L / 2 * math.cos(a), y - L / 2 * math.sin(a), x + L / 2 * math.cos(a), y + L / 2 * math.sin(a), 2)))
    return parts


def smith():
    return [("frame", ell(24, 23, 17, 17) + "M7 23h34"),
            ("data", ell(32.5, 23, 8.5, 8.5) + ell(36.75, 23, 4.25, 4.25)),
            ("data", "M24 6A17 17 0 0 0 41 23M24 40A17 17 0 0 1 41 23"),
            ("accent", "M14 27C16 34 26 35 30 28S30 14 22 15")]


PTS6 = [(12, 34), (17, 26), (22, 28), (27, 19), (32, 21), (38, 12)]
ICONS = {
    "Line": AXES + [("data", "M10 37C24 37 26 9 40 9")],
    "Scatter": AXES + marks("data", [(13, 33), (18, 27), (22, 29), (27, 20), (32, 18), (37, 11)], 2.2),
    "Line + Symbol": AXES + [("data", "M" + "L".join(f"{x} {y}" for x, y in PTS6))] + marks("accent", PTS6, 2.4, True),
    "Line Series": AXES + [("ink", "M10 38C18 35 28 30 40 27"), ("data", "M10 36C18 31 26 23 40 19"),
                           ("accent", "M10 33C17 25 25 16 40 11")],
    "Drop Lines": AXES_NX + [("frame", "M14 24V40M20 16V40M26 28V40M32 12V40M38 20V40", 'stroke-dasharray="2 2"')]
    + marks("data", [(14, 24), (20, 16), (26, 28), (32, 12), (38, 20)]),
    "Area": AXES + [("fill:data", "M10 34C16 28 20 18 26 20s10 6 14-4V40H10z"),
                    ("data", "M10 34C16 28 20 18 26 20s10 6 14-4")],
    "Fill Between": AXES + [("fill:data", "M10 26C18 14 28 12 40 14V24C28 24 18 30 10 36z"),
                            ("data", "M10 26C18 14 28 12 40 14"), ("accent", "M10 36C18 30 28 24 40 24")],
    "Column": AXES_NX + [("data", "M12 40V26h5v14M19 40V14h5v26M26 40V20h5v20M33 40V10h5v30")],
    # Bars stand on the Y axis, so Y ticks would sit inside them.
    "Bar": axes(y_ticks=False) + [("data", "M8 9h30v5H8M8 16h20v5H8M8 23h26v5H8M8 30h14v5H8")],
    "Grouped Columns": AXES_NX + [("data", "M13 40V18h5v22M28 40V12h5v28"), ("accent", "M18 40V26h5v14M33 40V22h5v18")],
    "Floating Column": AXES + [("data", "M12 30V20h5v10zM19 24V12h5v12zM26 34V22h5v12zM33 26V10h5v16z")],
    "Double Y": [("frame", "M8 40h34"), ("data", "M8 6v34M8 18h2M8 26h2"), ("accent", "M42 6v34M42 18h-2M42 26h-2"),
                 ("data", "M10 36C18 28 24 18 40 14"), ("accent", "M10 12C18 20 26 30 40 34")],
    "Multiple Y Axes": [("frame", "M8 40h34"), ("data", "M8 6v34M8 18h2M8 26h2"),
                        ("accent", "M36 6v34M36 18h-2M36 26h-2"), ("ink", "M42 6v34M42 18h-2M42 26h-2"),
                        ("data", "M11 34C16 26 20 22 24 24s6 -8 9-12"), ("accent", "M11 14C16 22 22 28 26 26s5 4 7 8")],
    "Panels": [("frame", "M6 6h17v15H6zM25 6h17v15H25zM6 25h17v15H6zM25 25h17v15H25z"),
               ("data", "M9 18l4-5 4 2 4-6"), ("data", "M28 18c3-8 8-8 11 0"),
               ("accent", "M9 37l4-3 4-6 4 2"), ("data", "M29 40v-5h3v5M34 40v-9h3v9")],
    "Stacked Panels": [("frame", "M8 4v36h34M8 16h34M8 28h34"), ("data", "M10 13c4-6 8-6 12-2s8 4 18-4"),
                       ("accent", "M10 25l6-4 6 3 6-5 6 3 6-2"), ("ink", "M10 38c6-2 10-6 16-6s10 2 16-4")],
    "Offset Lines": AXES_NX + [("accent" if k == 3 else "data", poly(peak(10, 38 - 7 * k, 0.6, 30))) for k in range(4)],
    "Waterfall": waterfall2d(),
    "3D Waterfall": waterfall3d(),
    "Histogram": AXES_NX + [("data", "M10 40V34h4v6M14 40V28h4v12M18 40V20h4v20M22 40V14h4v26M26 40V22h4v18M30 40V30h4v10M34 40V36h4v4"),
                            ("accent", "M10 37C16 33 19 13 24 13S32 33 38 37")],
    "Box": AXES + box(24, "data", 15, 20, 25, 30, 35, 12) + [("accent", ell(24, 9, 2.2, 2.2))],
    "Violin": AXES_NX + violin(17, "data") + violin(32, "accent"),
    "Grouped Box": AXES + box(13, "data", 12, 20, 24, 28, 34) + box(20, "accent", 8, 16, 19, 24, 30)
    + box(30, "data", 14, 22, 26, 29, 36) + box(37, "accent", 10, 18, 22, 26, 32),
    "Strip": AXES + marks("data", [(13, 30), (15, 27), (14, 33), (12, 25), (16, 29), (14, 22)], 1.6)
    + marks("accent", [(23, 18), (25, 14), (24, 21), (22, 16), (26, 19), (24, 11)], 1.6)
    + marks("data", [(33, 26), (35, 23), (34, 30), (32, 21), (36, 27), (34, 19)], 1.6)
    + [("ink", "M10 28h8M20 17h8M30 24h8")],
    "Interval Plot": AXES + [("data", "M14 20v12M12 20h4M12 32h4M24 10v12M22 10h4M22 22h4M34 16v12M32 16h4M32 28h4"),
                             ("frame", "M14 26L24 16L34 22", 'stroke-dasharray="2 2"')]
    + marks("accent", [(14, 26), (24, 16), (34, 22)], 2.2),
    "Q-Q Plot": AXES + [("accent", "M10 38L40 8")]
    + marks("data", [(13, 32), (19, 28), (25, 23), (31, 16), (37, 8)], 2),
    "Probability Plot": AXES + [("frame", "M8 9h34M8 14h34M8 23h34M8 32h34M8 37h34", 'stroke-width="0.75" stroke-dasharray="1.5 1.5"'),
                                ("accent", "M10 38L40 8")]
    + marks("data", [(13, 34), (19, 27), (25, 23), (31, 16), (37, 12)], 2),
    "Scatter Matrix": scatter_matrix(),
    "Marginal Plot": [("frame", "M8 16v24h24")]
    + marks("data", [(12, 35), (16, 29), (21, 31), (25, 24), (29, 20)], 2)
    + [("accent", "M10 14v-3h3v3M13 14V7h3v7M16 14V5h3v9M19 14V8h3v6M22 14v-2h3v2M26 14v-1h3v1"),
       ("accent", "M34 38h4v-3h-4M34 35h7v-3h-7M34 32h6v-3h-6M34 29h8v-3h-8M34 26h5v-3h-5M34 23h3v-3h-3")],
    "2D Kernel Density": AXES + [("data", ell(18, 29, 8, 5.5) + ell(32, 15, 7, 5)), ("accent", ell(18.5, 29, 4.5, 3) + ell(32.5, 15, 3.5, 2.5)),
                                 ("accent", ell(19, 29, 1.5, 1) + ell(33, 15, 1.2, 0.8))]
    + marks("ink", [(12, 33), (25, 32), (27, 20), (38, 11), (14, 25), (36, 19)], 0.9),
    "Parallel Plot": [("frame", "M10 8v32M20 8v32M30 8v32M40 8v32"),
                      ("data", "M10 12L20 30L30 18L40 26M10 20L20 24L30 14L40 34M10 34L20 14L30 30L40 12"),
                      ("accent", "M10 26L20 36L30 24L40 18")],
    "Control Chart": AXES + [("ink", "M8 23h34"), ("accent", "M8 12h34M8 34h34", 'stroke-dasharray="3 2"'),
                             ("data", "M11 24L15 20L19 27L23 22L27 18L31 26L35 21L39 9")]
    + marks("data", [(11, 24), (15, 20), (19, 27), (23, 22), (27, 18), (31, 26), (35, 21)], 2.2) + marks("accent", [(39, 9)], 2.8),
    "Pareto": AXES_NX + [("frame", "M42 6v34"), ("data", "M10 40V10h5v30M16 40V20h5v20M22 40V27h5v13M28 40V32h5v8M34 40V35h5v5"),
                         ("accent", "M12.5 22L18.5 14L24.5 10L30.5 8L36.5 7")]
    + marks("accent", [(12.5, 22), (18.5, 14), (24.5, 10), (30.5, 8), (36.5, 7)], 2.4, True),
    "Contour": [("frame", "M8 6h34v34H8z")]
    + [(r, ell(cx, cy, rx, ry), 'transform="rotate(-20 24 23)"') for r, cx, cy, rx, ry in
       (("data", 24, 23, 14, 10), ("data", 25.5, 23.5, 10.5, 7.5), ("accent", 27, 24, 7, 5), ("accent", 28, 24.5, 3.5, 2.5))]
    + [("data", ell(15, 34, 3, 2))],
    "Heatmap": heatmap(),
    "Polar Contour": [polar_grid(), ("data", ell(26, 21, 11, 7)), ("accent", ell(27, 20, 6, 3.5) + ell(27.5, 19.5, 2, 1.2))],
    "Ternary Contour": [("frame", poly(TRI, True)), tri_grid(),
                        ("data", ell(24, 29, 10, 5.5)), ("accent", ell(24.5, 29, 5.5, 3) + ell(25, 29, 2, 1))],
    "3D Scatter": scatter3d(),
    "3D Trajectory": trajectory3d(),
    "3D Surface": surface(),
    "3D Bars": bars3d(),
    "3D Vector": vectors3d(),
    "Polar": [polar_grid(), ("data", polar_curve())],
    "Ternary": [("frame", poly(TRI, True)), tri_grid()]
    + marks("data", [tri_point(*w) for w in ((5, 3, 2), (3, 4, 3), (2, 3, 5), (4, 2, 4), (3, 3, 4))], 1.8)
    + marks("accent", [tri_point(2, 6, 2)], 1.8),
    "Smith Chart": smith(),
    "Vector": vector2d(),
}


def svg_body(parts):
    body = []
    for part in parts:
        if part[0] == "dot":
            _, role, (x, y, r), extra = part
            body.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{C[role]}" {extra}/>')
            continue
        role, d = part[0], part[1]
        extra = part[2] if len(part) > 2 else ""
        if role.startswith("fill:"):
            body.append(f'<path d="{d}" fill="{C[role[5:]]}" fill-opacity="0.14" stroke="none"/>')
        elif role.startswith("solid:"):
            body.append(f'<path d="{d}" fill="{role[6:]}" stroke="none"/>')
        else:
            body.append(f'<path d="{d}" stroke="{C[role]}" {extra}/>')
    return "".join(body)


def file_name(name):
    return name.replace(" ", "_").replace("+", "and") + ".svg"


def main():
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "icons" / "plot48"
    out.mkdir(parents=True, exist_ok=True)
    for name, parts in ICONS.items():
        (out / file_name(name)).write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" fill="none" stroke-width="1.25" '
            f'stroke-linecap="round" stroke-linejoin="round">{svg_body(parts)}</svg>', encoding="utf-8")
    print(len(ICONS), "icons ->", out)


if __name__ == "__main__":
    main()
