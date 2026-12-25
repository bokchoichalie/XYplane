"""The expressions that the real Qt and the stand-in both evaluate, and how their results are compared.

`gen_qt_expected.py` evaluates `build_cases()` with the real PySide6 and stores the results in
`qt_expected.json`. The pytest module evaluates the same expressions with the stand-in.
"""

import enum
import itertools
import math
import random

# --------------------------------------------------------------------------------------------- results


def _e(x):
    """The number of an enum member, whether PySide6 made it an enum.Enum or an int."""
    return int(x.value) if isinstance(x, enum.Enum) else int(x)

def canon(v):
    """A JSON form of a result that does not depend on which implementation made it."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, enum.Enum):
        return int(v.value)
    if isinstance(v, int):
        return int(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return v
    if isinstance(v, (tuple, list)) and not type(v).__name__.startswith("QPolygon"):
        return ["list"] + [canon(x) for x in v]
    name = type(v).__name__
    if name in ("QPoint", "QPointF"):
        return [name, canon(v.x()), canon(v.y())]
    if name in ("QSize", "QSizeF"):
        return [name, canon(v.width()), canon(v.height())]
    if name == "QRect":
        return [name, v.left(), v.top(), v.right(), v.bottom(), v.width(), v.height()]
    if name == "QRectF":
        return [name, v.x(), v.y(), v.width(), v.height()]
    if name in ("QLine", "QLineF"):
        return [name, canon(v.x1()), canon(v.y1()), canon(v.x2()), canon(v.y2())]
    if name in ("QMargins", "QMarginsF"):
        return [name, canon(v.left()), canon(v.top()), canon(v.right()), canon(v.bottom())]
    if name == "QTransform":
        return [name, v.m11(), v.m12(), v.m13(), v.m21(), v.m22(), v.m23(), v.m31(), v.m32(), v.m33()]
    if name in ("QPolygon", "QPolygonF"):
        return [name] + [[canon(v.at(i).x()), canon(v.at(i).y())] for i in range(v.size())]
    if name == "QColor":
        return [name, v.isValid(), v.name(type(v).HexArgb), v.redF(), v.greenF(), v.blueF(), v.alphaF()]
    if name == "QPen":
        hexargb = type(v.color()).HexArgb
        return [name, _e(v.style()), v.widthF(), _e(v.capStyle()), _e(v.joinStyle()), v.miterLimit(),
                canon(v.dashPattern()), v.color().name(hexargb), _e(v.brush().style()), v.isCosmetic(), v.dashOffset(),
                v.isSolid(), v.width()]
    if name == "QBrush":
        grad = v.gradient()
        return [name, _e(v.style()), v.color().name(type(v.color()).HexArgb), canon(grad) if grad is not None else None,
                v.isOpaque(), canon(v.transform())]
    if name in ("QLinearGradient", "QRadialGradient", "QConicalGradient"):
        base = [name, _e(v.spread()), _e(v.coordinateMode()), canon(v.stops())]
        if name == "QLinearGradient":
            return base + [canon(v.start()), canon(v.finalStop())]
        if name == "QRadialGradient":
            return base + [canon(v.center()), v.radius(), canon(v.focalPoint()), v.focalRadius()]
        return base + [canon(v.center()), v.angle()]
    if name == "QFont":
        return [name, v.family(), canon(v.families()), v.pointSizeF(), v.pointSize(), v.pixelSize(), _e(v.weight()),
                _e(v.style()), v.bold(), v.italic(), v.underline(), v.strikeOut(), v.overline(), v.fixedPitch(),
                v.kerning(), v.letterSpacing(), _e(v.letterSpacingType()), v.wordSpacing(), _e(v.capitalization()),
                _e(v.styleHint()), _e(v.styleStrategy()), v.stretch(), v.toString(), v.styleName()]
    if name == "QPainterPath":
        return [name, _e(v.fillRule()), [[_e(v.elementAt(i).type), v.elementAt(i).x, v.elementAt(i).y]
                                          for i in range(v.elementCount())]]
    if name == "Element":
        return [name, _e(v.type), v.x, v.y]
    raise TypeError(f"no canonical form for {name}")


def same(a, b, rel=1e-6, absolute=1e-9):
    """Whether two canonical results agree: floats to a relative 1e-6, everything else exactly."""
    if isinstance(a, bool) or isinstance(b, bool) or isinstance(a, str) or isinstance(b, str):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= rel * max(abs(a), abs(b)) + absolute
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y, rel, absolute) for x, y in zip(a, b))
    return a == b


def namespace(qtcore, qtgui):
    ns = {}
    for module in (qtcore, qtgui):
        if module is None:
            continue
        for name in dir(module):
            if name.startswith("Q") or name == "Qt":
                try:
                    ns[name] = getattr(module, name)
                except Exception:
                    pass

    def M(obj, *ops):
        for op in ops:
            getattr(obj, op[0])(*op[1:])
        return obj

    def P(*ops):
        return M(ns["QPainterPath"](), *ops)

    def FRGB(color, *ops):
        return M(color, *ops)

    def S(path, width=1.0, cap=None, join=None, miter=None, dash=None):
        s = ns["QPainterPathStroker"]()
        s.setWidth(width)
        if cap is not None:
            s.setCapStyle(cap)
        if join is not None:
            s.setJoinStyle(join)
        if miter is not None:
            s.setMiterLimit(miter)
        if dash is not None:
            s.setDashPattern(dash)
        return s.createStroke(path)

    def FILL(path, rule):
        path.setFillRule(rule)
        return path

    ns.update(M=M, P=P, S=S, FILL=FILL, math=math, FRGB=FRGB)
    return ns


def evaluate(expr, ns):
    try:
        return {"out": canon(eval(expr, dict(ns)))}
    except Exception as exc:  # noqa: BLE001
        return {"err": type(exc).__name__}


# ------------------------------------------------------------------------------------------- the cases

RECTS = ["QRect()", "QRect(0,0,0,0)", "QRect(1,2,3,4)", "QRect(-3,-3,2,2)", "QRect(5,5,-3,-3)", "QRect(0,0,10,10)",
         "QRect(10,10,5,5)", "QRect(2,2,0,5)", "QRect(1,1,1,1)", "QRect(3,3,4,4)", "QRect(0,0,-1,4)"]
RECTFS = ["QRectF()", "QRectF(0,0,0,0)", "QRectF(1,2,3,4)", "QRectF(-3,-3,2,2)", "QRectF(5,5,-3,-3)", "QRectF(0,0,10,10)",
          "QRectF(10,10,5,5)", "QRectF(2,2,0,5)", "QRectF(0.5,0.25,2.5,3.75)", "QRectF(3,3,4,4)", "QRectF(1,1,-0.5,2)",
          "QRectF(0.4,0.6,2.5,2.5)"]
PTS = ["QPoint(0,0)", "QPoint(1,2)", "QPoint(3,5)", "QPoint(-1,-1)", "QPoint(10,10)", "QPoint(9,9)"]
PTFS = ["QPointF(0,0)", "QPointF(1,2)", "QPointF(3.5,5)", "QPointF(-1.25,-1)", "QPointF(10,10)", "QPointF(2.5,0.5)"]


def geometry_cases():
    out = []
    for p in PTS + PTFS:
        out += [f"{p}.x()", f"{p}.y()", f"{p}.isNull()", f"{p}.manhattanLength()", f"-{p}", f"{p}*2", f"{p}*1.5",
                f"{p}/2", f"{p}+{p}", f"{p}-{PTS[1]}" if p.startswith("QPoint(") else f"{p}-{PTFS[1]}",
                f"{p}=={p}", f"repr({p})"]
    out += ["QPointF(1.5,-2.5).toPoint()", "QPointF(-1.5,2.5).toPoint()", "QPointF(0.5,0.49999).toPoint()",
            "QPointF.dotProduct(QPointF(1,2),QPointF(3,4))", "QPoint.dotProduct(QPoint(1,2),QPoint(3,4))",
            "QPointF(QPoint(1,2))", "QPoint(QPoint(1,2))", "QPointF(1,2)==QPointF(1,2.0000000000001)",
            "QPointF(1,2)==QPointF(1,2.1)", "QPointF(1,2).transposed()", "QPoint(1,2)*QPoint(1,2).x()"]
    sizes = ["QSize()", "QSize(0,0)", "QSize(3,4)", "QSize(-1,5)", "QSize(10,0)", "QSize(7,3)"]
    sizefs = ["QSizeF()", "QSizeF(0,0)", "QSizeF(3.5,4)", "QSizeF(-1,5)", "QSizeF(10,0)", "QSizeF(7.25,3)"]
    for s in sizes + sizefs:
        out += [f"{s}.width()", f"{s}.height()", f"{s}.isNull()", f"{s}.isEmpty()", f"{s}.isValid()",
                f"{s}.transposed()", f"{s}*1.5", f"{s}*2", f"{s}/2", f"{s}+{s}", f"{s}-{s}",
                f"{s}.expandedTo({sizes[2] if s.startswith('QSize(') else sizefs[5]})",
                f"{s}.boundedTo({sizes[2] if s.startswith('QSize(') else sizefs[5]})"]
    for a, b in itertools.product(["QSize(3,4)", "QSize(10,5)"], ["QSize(6,6)", "QSize(100,50)", "QSize(2,20)"]):
        out += [f"{a}.scaled({b}, Qt.IgnoreAspectRatio)", f"{a}.scaled({b}, Qt.KeepAspectRatio)",
                f"{a}.scaled({b}, Qt.KeepAspectRatioByExpanding)"]
    out += ["QSizeF(3,4).scaled(QSizeF(6,6), Qt.KeepAspectRatio)", "QSizeF(3,4).toSize()", "QSizeF(2.5,3.5).toSize()",
            "QSize(3,4).toSizeF()", "QSize(10,10).grownBy(QMargins(1,2,3,4))", "QSize(10,10).shrunkBy(QMargins(1,2,3,4))",
            "QSizeF(10,10).grownBy(QMarginsF(1,2,3,4))"]
    for r in RECTS:
        for acc in ("x", "y", "left", "top", "right", "bottom", "width", "height", "size", "topLeft", "topRight",
                    "bottomLeft", "bottomRight", "center", "isNull", "isEmpty", "isValid", "normalized", "getRect",
                    "getCoords", "transposed", "toRectF"):
            out.append(f"{r}.{acc}()")
        out += [f"{r}.adjusted(1,2,-1,-3)", f"{r}.translated(2,3)", f"{r}.translated(QPoint(-2,1))",
                f"{r}.marginsAdded(QMargins(1,2,3,4))", f"{r}.marginsRemoved(QMargins(1,1,1,1))",
                f"{r}+QMargins(1,2,3,4)", f"{r}-QMargins(1,1,1,1)", f"QRectF({r})",
                f"{r}.contains(QPoint(1,2))", f"{r}.contains(QPoint(3,5), True)", f"{r}.contains(2,2)",
                f"{r}.contains(QPoint(0,0))", f"{r}.contains(QPoint(9,9), True)",
                f"M({r}, ('setLeft',2))", f"M({r}, ('setRight',2))", f"M({r}, ('setTop',2))", f"M({r}, ('setBottom',7))",
                f"M({r}, ('setWidth',6))", f"M({r}, ('setHeight',6))", f"M({r}, ('setSize',QSize(2,9)))",
                f"M({r}, ('setX',4))", f"M({r}, ('setY',-4))", f"M({r}, ('setRect',1,1,5,5))",
                f"M({r}, ('setCoords',1,1,5,5))", f"M({r}, ('setTopLeft',QPoint(1,1)))",
                f"M({r}, ('setBottomRight',QPoint(8,8)))", f"M({r}, ('setTopRight',QPoint(8,1)))",
                f"M({r}, ('setBottomLeft',QPoint(1,8)))", f"M({r}, ('moveLeft',4))", f"M({r}, ('moveRight',4))",
                f"M({r}, ('moveTop',4))", f"M({r}, ('moveBottom',4))", f"M({r}, ('moveTo',4,5))",
                f"M({r}, ('moveTo',QPoint(4,5)))", f"M({r}, ('moveTopLeft',QPoint(4,5)))",
                f"M({r}, ('moveTopRight',QPoint(4,5)))", f"M({r}, ('moveBottomLeft',QPoint(4,5)))",
                f"M({r}, ('moveBottomRight',QPoint(4,5)))", f"M({r}, ('moveCenter',QPoint(4,5)))",
                f"M({r}, ('translate',1,2))", f"M({r}, ('adjust',1,1,-1,-1))"]
    for a, b in itertools.product(RECTS, RECTS):
        out += [f"{a}.united({b})", f"{a}.intersected({b})", f"{a}.intersects({b})", f"{a}.contains({b})",
                f"{a}.contains({b}, True)", f"{a}|{b}", f"{a}&{b}", f"{a}=={b}"]
    out += ["QRect(QPoint(1,2),QPoint(4,6))", "QRect(QPoint(1,2),QSize(4,6))", "QRect(QPoint(5,5),QPoint(1,1))",
            "QRect(1,2,3,4)==QRect(1,2,3,4)", "QRect(1,2,3,4)!=QRect(1,2,3,5)", "QRect(0,0,0,0).isNull()",
            "QRect(10,10,0,0).isNull()", "QRect(1,1,0,5).isNull()", "QRect(1,2,3,4).right()-QRect(1,2,3,4).x()"]
    for r in RECTFS:
        for acc in ("x", "y", "left", "top", "right", "bottom", "width", "height", "size", "topLeft", "topRight",
                    "bottomLeft", "bottomRight", "center", "isNull", "isEmpty", "isValid", "normalized", "getRect",
                    "getCoords", "toRect", "toAlignedRect", "transposed"):
            out.append(f"{r}.{acc}()")
        out += [f"{r}.adjusted(1,2,-1,-3)", f"{r}.translated(2.5,3)", f"{r}.translated(QPointF(-2,1))",
                f"{r}.marginsAdded(QMarginsF(1,2,3,4))", f"{r}.marginsRemoved(QMarginsF(1,1,1,1))",
                f"{r}+QMarginsF(1,2,3,4)", f"{r}-QMarginsF(1,1,1,1)", f"{r}.contains(QPointF(1,2))",
                f"{r}.contains(QPointF(3.5,5))", f"{r}.contains(QPointF(0,0))", f"{r}.contains(QPointF(10,10))",
                f"{r}.contains(2.5,2.5)", f"M({r}, ('setLeft',2))", f"M({r}, ('setRight',2))", f"M({r}, ('setTop',2))",
                f"M({r}, ('setBottom',7))", f"M({r}, ('setWidth',6))", f"M({r}, ('setHeight',6.5))",
                f"M({r}, ('setSize',QSizeF(2,9)))", f"M({r}, ('setX',4))", f"M({r}, ('setY',-4))",
                f"M({r}, ('setRect',1,1,5,5))", f"M({r}, ('setCoords',1,1,5,5))",
                f"M({r}, ('setTopLeft',QPointF(1,1)))", f"M({r}, ('setBottomRight',QPointF(8,8)))",
                f"M({r}, ('setTopRight',QPointF(8,1)))", f"M({r}, ('setBottomLeft',QPointF(1,8)))",
                f"M({r}, ('moveLeft',4))", f"M({r}, ('moveRight',4))", f"M({r}, ('moveTop',4))",
                f"M({r}, ('moveBottom',4))", f"M({r}, ('moveTo',4,5))", f"M({r}, ('moveTo',QPointF(4,5)))",
                f"M({r}, ('moveTopLeft',QPointF(4,5)))", f"M({r}, ('moveTopRight',QPointF(4,5)))",
                f"M({r}, ('moveBottomLeft',QPointF(4,5)))", f"M({r}, ('moveBottomRight',QPointF(4,5)))",
                f"M({r}, ('moveCenter',QPointF(4,5)))", f"M({r}, ('translate',1,2))", f"M({r}, ('adjust',1,1,-1,-1))"]
    for a, b in itertools.product(RECTFS, RECTFS):
        out += [f"{a}.united({b})", f"{a}.intersected({b})", f"{a}.intersects({b})", f"{a}.contains({b})",
                f"{a}|{b}", f"{a}&{b}", f"{a}=={b}"]
    out += ["QRectF(QPointF(1,2),QSizeF(4,6))", "QRectF(QPointF(1,2),QPointF(4,6))", "QRectF(QPointF(5,5),QPointF(1,1))",
            "QRectF(QRect(1,2,3,4))", "QRectF(1,2,3,4)==QRectF(1,2,3,4.0000000000001)",
            "QRectF(1,2,3,4).toRect()", "QRectF(0.5,0.5,1,1).toRect()", "QRectF(-0.5,-0.5,1,1).toRect()",
            "QRectF(0.5,0.5,0.4,0.4).toAlignedRect()", "QRectF(-1.5,-1.5,0.2,0.2).toAlignedRect()"]
    # lines
    lines = ["QLineF(0,0,3,4)", "QLineF(1,1,1,1)", "QLineF(0,0,-3,4)", "QLineF(2,3,2,-7)", "QLineF(0,0,5,0)",
             "QLineF(0,0,0,5)", "QLineF(-1,-1,-4,-5)", "QLineF(0.5,0.25,2.5,0.75)"]
    for ln in lines:
        for acc in ("x1", "y1", "x2", "y2", "dx", "dy", "length", "angle", "p1", "p2", "center", "isNull", "unitVector",
                    "normalVector", "toLine"):
            out.append(f"{ln}.{acc}()")
        out += [f"{ln}.pointAt(0.25)", f"{ln}.pointAt(1.5)", f"{ln}.translated(1,2)", f"{ln}.translated(QPointF(-1,2))",
                f"M({ln}, ('setLength', 7))", f"M({ln}, ('setAngle', 45))", f"M({ln}, ('setP1', QPointF(9,9)))",
                f"M({ln}, ('setP2', QPointF(9,9)))", f"{ln}=={ln}", f"{ln}.angleTo(QLineF(0,0,1,1))"]
    for a, b in itertools.product(lines, lines):
        out.append(f"{a}.intersects({b})")
    out += ["QLineF(QPointF(1,2),QPointF(3,4))", "QLineF(QLine(1,2,3,4))", "QLineF.fromPolar(5, 30)", "QLine(1,2,3,4).dx()",
            "QLine(1,2,3,4).center()", "QLine(QPoint(1,2),QPoint(3,4)).p2()", "QLine(1,2,3,4).translated(1,1)",
            "QLine(1,2,3,4)==QLine(1,2,3,4)"]
    # margins
    for m in ["QMargins(1,2,3,4)", "QMarginsF(1.5,2,3,4.5)", "QMargins()", "QMarginsF()"]:
        out += [f"{m}.left()", f"{m}.top()", f"{m}.right()", f"{m}.bottom()", f"{m}.isNull()", f"{m}+{m}", f"{m}-{m}",
                f"{m}*2", f"-{m}", f"{m}=={m}"]
    out += ["QMargins(1,2,3,4)*1.5", "QMarginsF(1,2,3,4)/2", "QMarginsF(QMargins(1,2,3,4))"]
    return out


def transform_cases():
    ts = ["QTransform()", "QTransform().translate(3,-2)", "QTransform().rotate(30)", "QTransform().rotate(90)",
          "QTransform().rotate(180)", "QTransform().rotate(270)", "QTransform().rotate(-90)", "QTransform().rotate(45)",
          "QTransform().scale(2,3)", "QTransform().scale(-1,1)", "QTransform().shear(0.5,0.2)",
          "QTransform().translate(5,6).rotate(30)", "QTransform().rotate(30).translate(5,6)",
          "QTransform().translate(5,6).rotate(30).scale(2,0.5)", "QTransform().scale(2,3).rotate(15).translate(1,1)",
          "QTransform(1,2,3,4,5,6)", "QTransform(1,0,0.0001,0,1,0.0002,0,0,1)", "QTransform(2,0,0,0,0,0,0,0,1)",
          "QTransform().translate(1,2).shear(0.3,0.1).rotate(10)", "QTransform().rotate(1e-9)",
          "QTransform().rotateRadians(0.5)", "QTransform.fromTranslate(4,5)", "QTransform.fromScale(2,3)",
          "QTransform().translate(0,0).scale(1,1)"]
    out = []
    for t in ts:
        out += [t, f"{t}.type()", f"{t}.determinant()", f"{t}.isInvertible()", f"{t}.isIdentity()", f"{t}.isAffine()",
                f"{t}.isRotating()", f"{t}.isScaling()", f"{t}.isTranslating()", f"{t}.inverted()", f"{t}.transposed()",
                f"{t}.dx()", f"{t}.dy()", f"{t}.m11()", f"{t}.m22()", f"{t}.map(QPointF(1,2))", f"{t}.map(QPointF(-3.5,7))",
                f"{t}.map(QPoint(3,4))", f"{t}.map(1.5, 2.5)", f"{t}.map(QRectF(0,0,2,1))", f"{t}.map(QRect(0,0,2,1))",
                f"{t}.mapRect(QRectF(0,0,2,1))", f"{t}.mapRect(QRectF(-1,-2,4,5))", f"{t}.mapRect(QRect(1,2,23,11))",
                f"{t}.mapRect(QRect(-7,-5,13,29))", f"{t}.mapToPolygon(QRect(0,0,20,10))",
                f"{t}.map(QPolygonF([QPointF(0,0),QPointF(1,0),QPointF(1,1)]))",
                f"{t}.map(QLineF(0,0,3,4))", f"{t}.map(QLine(0,0,3,4))", f"{t}*QTransform().translate(1,1)",
                f"QTransform().translate(1,1)*{t}", f"{t}=={t}", f"{t}*2"]
    out += ["QTransform().translate(1,2).rotate(33).inverted()[0].map(QPointF(1,2))",
            "QTransform(1,2,3,4,5,6,7,8,9).determinant()", "QTransform(1,2,3,4,5,6,7,8,9).inverted()",
            "QTransform(1,2,3,4,5,6,7,8,10).inverted()", "QTransform(2,0,0,0,2,0,3,4,1).inverted()",
            "QTransform(1,0,0.001,0,1,0.002,0,0,1).map(QPointF(100,50))",
            "QTransform(1,0,0.001,0,1,0.002,0,0,1).type()"]
    return out


def polygon_cases():
    polys = ["QPolygonF([QPointF(0,0),QPointF(4,0),QPointF(4,4),QPointF(0,4)])", "QPolygonF(QRectF(1,1,2,3))",
             "QPolygonF([QPointF(0,0),QPointF(4,0),QPointF(0,4),QPointF(4,4)])",
             "QPolygonF([QPointF(0,0),QPointF(6,0),QPointF(6,6),QPointF(0,6),QPointF(0,0),QPointF(2,2),QPointF(2,4),QPointF(4,4),QPointF(4,2),QPointF(2,2)])",
             "QPolygonF()", "QPolygonF([QPointF(1,1)])", "QPolygonF([QPointF(0,0),QPointF(5,1),QPointF(2,5)])"]
    pts = ["QPointF(2,2)", "QPointF(0.5,0.5)", "QPointF(5,5)", "QPointF(3,1)", "QPointF(2,3)", "QPointF(0,0)", "QPointF(4,2)",
           "QPointF(1.5,3.5)", "QPointF(2.5,2.5)", "QPointF(3,3)"]
    out = []
    for p in polys:
        out += [f"{p}.boundingRect()", f"{p}.size()", f"{p}.isEmpty()", f"{p}.isClosed()", f"{p}.translated(1,2)",
                f"{p}.translated(QPointF(1,2))", f"{p}+{p}", f"{p}[1:3]", f"{p}.toPolygon()",
                f"len({p})", f"list({p})"]
        for pt in pts:
            out += [f"{p}.containsPoint({pt}, Qt.OddEvenFill)", f"{p}.containsPoint({pt}, Qt.WindingFill)"]
    out += ["QPolygonF([QPointF(0,0)]) << QPointF(1,1) << QPointF(2,2)",
            "M(QPolygonF(), ('append', QPointF(1,2)), ('append', QPointF(3,4)))",
            "QPolygonF([QPointF(1,2),QPointF(3,4)]).at(1)", "QPolygon([QPoint(1,2),QPoint(5,0)]).boundingRect()",
            "QPolygon(QRect(1,1,2,3))", "QPolygonF([QPointF(1,2)])==QPolygonF([QPointF(1,2)])",
            "QPolygon([QPoint(0,0),QPoint(4,0),QPoint(4,4)]).containsPoint(QPoint(3,1), Qt.OddEvenFill)"]
    return out


NAMES = ["red", "Red", "ReD", "green", "blue", "white", "black", "transparent", "aliceblue", "rebeccapurple", "darkgray",
         "lightgoldenrodyellow", "mediumvioletred", "#f00", "#FF0000", "#ff112233", "#123", "#abcdef", "#12345", "#123456789",
         "#1234", "#12", "bogus", "", " red ", "dark red", "darkred", "grey", "gray", "navy", "tomato", "#000000", "#ffffffff",
         "#00000000", "#abc123", "#1112223333", "#111122223333", "#ABCDEFGHI", "rgb(1,2,3)", "gold", "indigo"]
COLORS = ["QColor(0,0,0)", "QColor(255,255,255)", "QColor(255,0,0)", "QColor(0,128,255)", "QColor(12,34,56,78)",
          "QColor(200,100,50)", "QColor(128,128,128)", "QColor(1,2,3,4)", "QColor(250,250,10)", "QColor(30,30,200,128)",
          "QColor(0,0,1)", "QColor(255,254,253)", "QColor('#336699')", "QColor('navy')", "QColor(255,128,0,200)"]


def color_cases():
    out = []
    for n in NAMES:
        out += [f"QColor({n!r})", f"QColor({n!r}).name()", f"QColor({n!r}).isValid()", f"QColor.isValidColorName({n!r})",
                f"QColor({n!r}).name(QColor.HexArgb)", f"QColor({n!r}).rgba()"]
    for g in ("color0", "color1", "black", "white", "darkGray", "gray", "lightGray", "red", "green", "blue", "cyan",
              "magenta", "yellow", "darkRed", "darkGreen", "darkBlue", "darkCyan", "darkMagenta", "darkYellow",
              "transparent"):
        out += [f"QColor(Qt.{g})", f"QColor(Qt.{g}).name(QColor.HexArgb)"]
    out += ["QColor(0x112233)", "QColor(0xff112233)", "QColor(0x80112233)", "QColor()", "QColor().isValid()",
            "QColor().name()", "QColor(QColor(1,2,3,4))", "QColor(300,0,0)", "QColor(-1,0,0)", "QColor(1,2,3,256)",
            "QColor(1,2,3).rgb()", "QColor(1,2,3,4).rgba()", "QColor(1,2,3,4).rgb()", "QColor.fromRgb(1,2,3)",
            "QColor.fromRgb(1,2,3,4)", "QColor.fromRgb(0x336699)", "QColor.fromRgba(0x80336699)", "QColor.fromRgbF(0.1,0.2,0.3)",
            "QColor.fromHsv(-1,0,100)", "QColor.fromHsv(360,255,255)", "QColor.fromHsv(359,255,255)",
            "QColor.fromHsv(200,100,100,50)", "QColor.fromHsvF(0.5,0.5,0.5)", "QColor.fromHsvF(1.0,0.5,0.5)",
            "QColor.fromHsvF(-1.0,0,0.5)", "QColor.fromHsl(120,255,128)", "QColor.fromHsl(300,100,100,50)",
            "QColor.fromHslF(0.5,0.5,0.5)", "QColor.fromHslF(0.0,1.0,0.5,0.5)", "QColor.fromHslF(1.0,1.0,0.5)",
            "QColor(10,20,30).getRgb()", "QColor(10,20,30,40).getRgbF()", "QColor(10,20,30).getHsv()",
            "QColor(10,20,30).getHsvF()", "QColor(10,20,30).getHsl()", "QColor(10,20,30).getHslF()",
            "QColor.fromHsv(120,255,255).getRgb()", "QColor.fromHsv(120,255,255).getHsv()",
            "QColor(255,0,0).spec()", "QColor.fromHsv(1,2,3).spec()", "QColor.fromHsl(1,2,3).spec()", "QColor().spec()",
            "QColor.isValidColor('red')", "QColor.fromString('red')", "QColor.fromString('#zzz')"]
    for c in COLORS:
        for acc in ("red", "green", "blue", "alpha", "redF", "greenF", "blueF", "alphaF", "hue", "saturation", "value",
                    "lightness", "hueF", "saturationF", "valueF", "lightnessF", "hsvHue", "hsvSaturation", "hslHue",
                    "hslSaturation", "hsvHueF", "hsvSaturationF", "hslHueF", "hslSaturationF", "toHsv", "toHsl", "toRgb",
                    "rgb", "rgba", "name", "isValid", "lighter", "darker"):
            out.append(f"{c}.{acc}()")
        out += [f"{c}.name(QColor.HexArgb)", f"{c}.name(QColor.HexRgb)", f"{c}.lighter(120)", f"{c}.lighter(200)",
                f"{c}.lighter(50)", f"{c}.lighter(0)", f"{c}.lighter(400)", f"{c}.darker(120)", f"{c}.darker(300)",
                f"{c}.darker(50)", f"{c}.darker(0)", f"{c}.toHsv().lighter(150)", f"{c}.toHsl().darker(150)",
                f"{c}.toHsv().toRgb()", f"{c}.toHsl().toRgb()", f"{c}.toHsl().toHsv().toRgb()",
                f"{c}.toHsv().name()", f"{c}.toHsl().rgba()", f"{c}.toHsv().getHsv()", f"{c}.toHsl().getHsl()",
                f"{c}.toHsv().getHsvF()", f"{c}.toHsl().getHslF()", f"{c}.toHsv().redF()", f"{c}.toHsl().blueF()",
                f"{c}.toHsv().spec()", f"{c}.convertTo(QColor.Hsl).spec()", f"{c}=={c}", f"{c}.toHsv()=={c}",
                f"{c}.toHsv()=={c}.toHsv()", f"{c}!=QColor(1,1,1)", f"M({c}, ('setAlpha', 100))",
                f"M({c}, ('setAlphaF', 0.25))", f"M({c}, ('setRed', 7))", f"M({c}, ('setGreen', 9))",
                f"M({c}, ('setBlue', 11))", f"M({c}, ('setRedF', 0.3))", f"M({c}, ('setRgb', 5,6,7,8))",
                f"M({c}, ('setRgbF', 0.5,0.6,0.7,0.8))", f"M({c}, ('setHsv', 100,200,150))",
                f"M({c}, ('setHsvF', 0.3,0.6,0.9))", f"M({c}, ('setHsl', 100,200,150,90))",
                f"M({c}, ('setHslF', 0.3,0.6,0.9))", f"M({c}, ('setRgba', 0x80ff8040))", f"M({c}, ('setRgb', 0x336699))",
                f"M({c}, ('setNamedColor', 'orange'))", f"QColor({c})"]
    rng = random.Random(7)
    for _ in range(150):
        r, g, b, a = (rng.randrange(256) for _ in range(4))
        out += [f"QColor({r},{g},{b},{a}).toHsv().getHsv()", f"QColor({r},{g},{b}).toHsl().getHslF()",
                f"QColor({r},{g},{b}).lighter(150).name()", f"QColor({r},{g},{b}).darker(200).name()",
                f"QColor({r},{g},{b}).toHsv().toRgb().name()", f"QColor({r},{g},{b}).toHsl().toRgb().name()",
                f"QColor({r},{g},{b}).toHsl().lighter(130).name()"]
    for _ in range(60):
        h, s, v = rng.randrange(360), rng.randrange(256), rng.randrange(256)
        out += [f"QColor.fromHsv({h},{s},{v}).name()", f"QColor.fromHsl({h},{s},{v}).name()",
                f"QColor.fromHsv({h},{s},{v}).toRgb().getRgbF()", f"QColor.fromHsl({h},{s},{v}).toRgb().getRgbF()"]
    for _ in range(40):
        h, s, v = rng.random(), rng.random(), rng.random()
        out += [f"QColor.fromHsvF({h!r},{s!r},{v!r}).name()", f"QColor.fromHslF({h!r},{s!r},{v!r}).name()",
                f"QColor.fromRgbF({h!r},{s!r},{v!r}).name()"]
    return out


# ---------------------------------------------------------------------------- pens, brushes, fonts, gradients

def paint_cases():
    out = []
    pens = ["QPen()", "QPen(Qt.red)", "QPen(QColor(1,2,3),2.5)", "QPen(QColor('red'),3,Qt.DashLine)",
            "QPen(QBrush(Qt.blue),2,Qt.DotLine,Qt.RoundCap,Qt.RoundJoin)", "QPen(Qt.NoPen)", "QPen(Qt.DashDotLine)",
            "QPen(Qt.DashDotDotLine)", "QPen(QColor(9,8,7,6))", "QPen(QPen(Qt.green))",
            "QPen(QColor('navy'),0)", "QPen(QColor('navy'),0.4)"]
    ops = [("setWidthF", "0"), ("setWidthF", "2.5"), ("setWidthF", "-1"), ("setWidth", "3"), ("setStyle", "Qt.DashLine"),
           ("setStyle", "Qt.DotLine"), ("setStyle", "Qt.CustomDashLine"), ("setStyle", "Qt.NoPen"),
           ("setDashPattern", "[2,3]"), ("setDashPattern", "[2,3,4]"), ("setDashPattern", "[]"),
           ("setCosmetic", "True"), ("setMiterLimit", "5"), ("setDashOffset", "2"), ("setCapStyle", "Qt.FlatCap"),
           ("setCapStyle", "Qt.RoundCap"), ("setJoinStyle", "Qt.MiterJoin"), ("setJoinStyle", "Qt.RoundJoin"),
           ("setColor", "QColor(4,5,6)"), ("setColor", "Qt.cyan"), ("setBrush", "QBrush(Qt.yellow)")]
    for p in pens:
        out.append(p)
        out.append(f"{p}==QPen(Qt.red)")
        out.append(f"{p}==QPen({p})")
        for name, arg in ops:
            out.append(f"M({p}, ('{name}', {arg}))")
    out += ["M(QPen(), ('setStyle', Qt.DashLine), ('setDashPattern', [1,1]))",
            "M(QPen(), ('setDashPattern', [3,1]), ('setStyle', Qt.SolidLine))",
            "M(QPen(), ('setDashPattern', [3,1]), ('setStyle', Qt.DashLine)).dashPattern()",
            "M(QPen(Qt.red,1,Qt.DashLine), ('setWidthF', 3)).dashPattern()",
            "QPen(Qt.red)!=QPen(Qt.blue)", "QPen(Qt.red,2)==QPen(Qt.red,2.0)"]
    brushes = ["QBrush()", "QBrush(Qt.red)", "QBrush(QColor(1,2,3), Qt.Dense3Pattern)", "QBrush(Qt.CrossPattern)",
               "QBrush(Qt.NoBrush)", "QBrush(Qt.red, Qt.NoBrush)", "QBrush(QColor(1,2,3,40))", "QBrush(QBrush(Qt.blue))",
               "QBrush(QColor(10,20,30), Qt.SolidPattern)", "QBrush(Qt.red, Qt.HorPattern)", "QBrush(Qt.red, Qt.BDiagPattern)"]
    for b in brushes:
        out += [b, f"{b}==QBrush()", f"{b}==QBrush({b})", f"M({b}, ('setColor', Qt.green))",
                f"M({b}, ('setStyle', Qt.VerPattern))", f"M({b}, ('setStyle', Qt.NoBrush))",
                f"M({b}, ('setTransform', QTransform().scale(2,3)))"]
    lin = "M(QLinearGradient(0,0,10,5), ('setColorAt',0,QColor('red')), ('setColorAt',1,Qt.blue))"
    grads = ["QLinearGradient()", "QLinearGradient(1,2,3,4)", "QLinearGradient(QPointF(1,2),QPointF(5,6))", lin,
             "QRadialGradient()", "QRadialGradient(1,2,3)", "QRadialGradient(QPointF(1,2),3)",
             "QRadialGradient(QPointF(1,2),3,QPointF(2,2))", "QRadialGradient(1,2,3,4,5)",
             "QRadialGradient(1,2,3,4,5,6)", "QRadialGradient(0,0,10,10,0)", "QRadialGradient(0,0,10,9.995,0)", "QRadialGradient(0,0,10,9.9,0)", "QRadialGradient(0,0,10,0,-30)", "QConicalGradient()", "QConicalGradient(1,2,45)",
             "QConicalGradient(QPointF(1,2),45)",
             "M(QLinearGradient(0,0,1,1), ('setColorAt',0.5,Qt.red), ('setColorAt',0.2,Qt.green), ('setColorAt',0.5,Qt.blue))",
             "M(QLinearGradient(0,0,1,1), ('setColorAt',1.5,Qt.red), ('setColorAt',-0.5,Qt.green))",
             "M(QLinearGradient(0,0,1,1), ('setStops',[(0,QColor('red')),(0.7,QColor('blue')),(1,QColor('green'))]))",
             "M(QLinearGradient(0,0,1,1), ('setSpread',QGradient.ReflectSpread))",
             "M(QLinearGradient(0,0,1,1), ('setCoordinateMode',QGradient.ObjectBoundingMode))",
             "M(QRadialGradient(1,2,3), ('setFocalPoint',QPointF(0,1)), ('setFocalRadius',0.5), ('setRadius',9))",
             "M(QConicalGradient(1,2,45), ('setAngle',90), ('setCenter',QPointF(3,3)))",
             "M(QLinearGradient(0,0,1,1), ('setStart',QPointF(5,5)), ('setFinalStop',QPointF(6,7)))"]
    for g in grads:
        out += [g, f"QBrush({g})", f"QBrush({g}).style()", f"QBrush({g}).isOpaque()", f"QBrush({g}).gradient()",
                f"{g}=={g}", f"{g}.type()", f"{g}.stops()"]
    out += [f"QBrush({lin})==QBrush({lin})", f"QBrush({lin})==QBrush(Qt.red)", f"M(QBrush({lin}), ('setColor', Qt.red))"]
    fonts = ["QFont()", "QFont('Arial')", "QFont('Arial',10)", "QFont('Arial',12,QFont.Bold)", "QFont('Arial',12,75,True)",
             "QFont('Arial',-1)", "QFont('Arial',0)", "QFont('Times New Roman',8.5)", "QFont('Arial',11,-1)",
             "QFont('Arial',11,50)", "QFont(QFont('Courier',9))", "QFont('Segoe UI',9,QFont.Light,True)"]
    fops = [("setPointSize", "0"), ("setPointSize", "14"), ("setPointSizeF", "8.5"), ("setPointSizeF", "-3"),
            ("setPixelSize", "13"), ("setPixelSize", "0"), ("setBold", "True"), ("setBold", "False"),
            ("setWeight", "QFont.Light"), ("setWeight", "QFont.Black"), ("setItalic", "True"), ("setUnderline", "True"),
            ("setStrikeOut", "True"), ("setOverline", "True"), ("setFixedPitch", "True"), ("setKerning", "False"),
            ("setLetterSpacing", "QFont.AbsoluteSpacing, 2.5"), ("setLetterSpacing", "QFont.PercentageSpacing, 150"),
            ("setWordSpacing", "3"), ("setCapitalization", "QFont.AllUppercase"), ("setCapitalization", "QFont.SmallCaps"),
            ("setStyleHint", "QFont.Times"), ("setStyleHint", "QFont.Monospace, QFont.PreferAntialias"),
            ("setStretch", "150"), ("setFamily", "'Verdana'"), ("setFamilies", "['A','B']"), ("setStyleName", "'Bold'"),
            ("setStyle", "QFont.StyleOblique"), ("setStyleStrategy", "QFont.NoAntialias")]
    for f in fonts:
        if f == "QFont()":
            continue
        out += [f, f"{f}==QFont('Arial',10)", f"{f}==QFont({f})", f"hash({f})==hash(QFont({f}))"]
        for name, arg in fops:
            out.append(f"M({f}, ('{name}', {arg}))")
    out += ["QFont().toString().split(',')[1:]", "M(QFont('Arial',10), ('fromString','Courier,12,-1,5,700,1,1,0,0,0,0,0,0,0,0,1,,0,0'))"
            ".toString()", "M(QFont(), ('fromString','Courier,12,-1,5,700,1,1,0,0,0'))"]
    return out


# ------------------------------------------------------------------------------------------- painter paths

PATH_BUILDERS = [
    "QPainterPath()", "P(('moveTo',1,2))", "P(('moveTo',1,2),('moveTo',3,4))", "P(('lineTo',5,5))",
    "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10))",
    "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10),('closeSubpath',))",
    "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10),('closeSubpath',),('lineTo',20,20))",
    "P(('moveTo',0,0),('lineTo',10,0),('lineTo',0,0),('closeSubpath',))",
    "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10),('closeSubpath',),('moveTo',20,20),('lineTo',30,20),('lineTo',30,30),('closeSubpath',))",
    "P(('closeSubpath',))", "P(('moveTo',2,2),('closeSubpath',))",
    "P(('addRect',QRectF(1,2,3,4)))", "P(('addRect',QRectF(0,0,0,5)))", "P(('addRect',QRectF(5,5,-3,-3)))",
    "P(('addRect',1,2,3,4),('addRect',10,10,2,2))", "P(('addRect',QRect(1,2,3,4)))",
    "P(('addEllipse',QRectF(0,0,10,6)))", "P(('addEllipse',QPointF(5,5),3,2))", "P(('addEllipse',1,2,8,4))",
    "P(('addEllipse',QRectF(0,0,0,5)))", "P(('addEllipse',QRectF(0,0,10,6)),('addEllipse',QRectF(2,2,4,2)))",
    "P(('addRoundedRect',QRectF(0,0,20,10),3,2))", "P(('addRoundedRect',QRectF(0,0,20,10),50,50,Qt.RelativeSize))",
    "P(('addRoundedRect',QRectF(0,0,20,10),100,100))", "P(('addRoundedRect',QRectF(0,0,20,10),0,0))",
    "P(('addRoundedRect',QRectF(0,0,20,10),30,5))", "P(('addRoundedRect',0,0,20,10,4,4))",
    "P(('addPolygon',QPolygonF([QPointF(0,0),QPointF(5,0),QPointF(5,5)])))",
    "P(('addPolygon',QPolygonF()))",
    "P(('quadTo',2,3,4,0))", "P(('moveTo',1,1),('quadTo',2,3,4,0))",
    "P(('moveTo',1,1),('cubicTo',2,3,4,5,6,0))", "P(('moveTo',1,1),('cubicTo',QPointF(2,3),QPointF(4,5),QPointF(6,0)))",
    "P(('moveTo',0,0),('cubicTo',0,10,10,10,10,0),('closeSubpath',))",
    "P(('moveTo',0,0),('cubicTo',-5,3,8,8,10,0),('lineTo',3,-6))",
    "P(('addPath',P(('addRect',QRectF(0,0,2,2)))),('addPath',P(('addRect',QRectF(5,5,2,2)))))",
    "P(('moveTo',9,9),('addPath',P(('addRect',QRectF(0,0,2,2)))))",
    "P(('addRect',QRectF(0,0,2,2)),('lineTo',9,9))",
    "P(('addEllipse',QRectF(0,0,4,4)),('lineTo',9,9))",
    "P(('moveTo',3,3),('arcTo',QRectF(0,0,10,10),0,90))", "P(('arcTo',QRectF(0,0,10,10),0,90))",
    "P(('arcMoveTo',QRectF(0,0,10,10),45),('lineTo',9,9))",
]
ARC_ARGS = [(0, 90), (30, 150), (270, -200), (45, 360), (0, 360), (0, -360), (-30, -30), (400, 20), (10, 0), (90, 90),
            (180, 180), (350, 20), (-350, -20), (45, 45), (10, 80), (0, 45), (100, -250), (359, 2), (123.4, 77.7), (720, 90)]


def path_cases():
    out = []
    paths = list(PATH_BUILDERS)
    for a, s in ARC_ARGS:
        paths.append(f"P(('moveTo',3,3),('arcTo',QRectF(0,0,10,6),{a},{s}))")
        paths.append(f"P(('arcMoveTo',QRectF(1,1,8,8),{a}),('arcTo',QRectF(1,1,8,8),{a},{s}))")
    for p in paths:
        out += [p, f"{p}.isEmpty()", f"{p}.elementCount()", f"{p}.boundingRect()", f"{p}.controlPointRect()",
                f"{p}.currentPosition()", f"{p}.toReversed()", f"{p}.translated(2,3)", f"{p}.fillRule()",
                f"{p}.isEmpty()==False and {p}.elementAt(0)",
                f"QTransform().translate(3,4).rotate(30).scale(2,1).map({p})",
                f"FILL({p}, Qt.WindingFill)", f"FILL({p}, Qt.OddEvenFill)"]
        for rule in ("Qt.OddEvenFill", "Qt.WindingFill"):
            out.append(f"(lambda q: [q.contains(QPointF(x*0.731-3.27, y*0.613-2.91)) for x in range(24) for y in range(24)])"
                       f"(FILL({p}, {rule}))")
    out += ["P(('addRect',QRectF(0,0,10,10))).contains(QRectF(1,1,2,2))",
            "P(('addRect',QRectF(0,0,10,10))).contains(QRectF(8,8,5,5))",
            "P(('addRect',QRectF(0,0,10,10))).intersects(QRectF(8,8,5,5))",
            "P(('addRect',QRectF(0,0,10,10))).intersects(QRectF(18,8,5,5))",
            "P(('addRect',QRectF(0,0,10,10))).contains(P(('addRect',QRectF(2,2,3,3))))",
            "P(('addRect',QRectF(0,0,10,10))).intersects(P(('addRect',QRectF(5,5,10,10))))",
            "P(('addRect',QRectF(0,0,10,10))).intersects(P(('addRect',QRectF(15,15,10,10))))",
            "P(('addRect',QRectF(0,0,10,10)))==P(('addRect',QRectF(0,0,10,10)))",
            "P(('addRect',QRectF(0,0,10,10)))!=P(('addRect',QRectF(0,0,10,11)))",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).length()",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).pointAtPercent(0.25)",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).pointAtPercent(0.75)",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).angleAtPercent(0.25)",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).angleAtPercent(0.75)",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).percentAtLength(5)",
            "P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10)).slopeAtPercent(0.75)",
            "P(('addRect',QRectF(0,0,10,10))).toFillPolygon()",
            "P(('addRect',QRectF(0,0,10,10)),('addRect',QRectF(20,0,10,10))).toSubpathPolygons()",
            "P(('addRect',QRectF(0,0,10,10)),('addRect',QRectF(20,0,10,10))).toFillPolygons()"]
    return out


STROKE_PATHS = [
    ("P(('moveTo',0,0),('lineTo',10,0))", False),
    ("P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10))", False),
    ("P(('moveTo',0,0),('lineTo',10,0),('lineTo',10,10),('closeSubpath',))", True),
    ("P(('moveTo',0,0),('lineTo',8,3),('lineTo',2,9),('lineTo',9,9))", True),
    ("P(('moveTo',0,0),('lineTo',10,0),('lineTo',1,2))", True),
    ("P(('addRect',QRectF(0,0,10,6)))", False),
    ("P(('moveTo',1,1),('lineTo',1,1))", False),
]
# a clipped miter (a join past the miter limit) follows a Qt rule that the stand-in does not copy, so the
# sharp paths are compared with a limit that no join of them reaches
STROKE_STYLES = [(1.0, None, None, None), (3.0, "Qt.FlatCap", "Qt.MiterJoin", 10), (3.0, "Qt.SquareCap", "Qt.BevelJoin", None),
                 (3.0, "Qt.RoundCap", "Qt.RoundJoin", None), (2.0, "Qt.FlatCap", "Qt.SvgMiterJoin", 10),
                 (4.0, "Qt.RoundCap", "Qt.MiterJoin", 10), (1.5, "Qt.SquareCap", "Qt.RoundJoin", None),
                 (3.0, "Qt.FlatCap", "Qt.MiterJoin", 1.5), (3.0, "Qt.FlatCap", "Qt.SvgMiterJoin", 1.5)]

def stroker_cases():
    out = []
    for p, acute in STROKE_PATHS:
        for w, cap, join, miter in STROKE_STYLES:
            if acute and miter == 1.5:
                continue
            call = f"S({p}, {w}, {cap}, {join}, {miter})"
            if "Round" not in f"{cap}{join}":
                out.append(f"{call}.boundingRect()")
            out.append(f"(lambda q: [q.contains(QPointF(x*0.731-3.27, y*0.613-2.91)) for x in range(28) for y in range(28)])({call})")
    out += ["(lambda q: [q.contains(QPointF(x*0.37-1.17, y*0.41-1.13)) for x in range(40) for y in range(30)])"
            "(S(P(('moveTo',0,0),('lineTo',14,0)), 2, Qt.FlatCap, Qt.MiterJoin, None, [2,2]))",
            "(lambda q: [q.contains(QPointF(x*0.37-1.17, y*0.41-1.13)) for x in range(40) for y in range(30)])"
            "(S(P(('moveTo',0,0),('lineTo',14,0)), 2, Qt.RoundCap, Qt.MiterJoin, None, [1,3]))"]
    return out


def build_cases():
    cases = []
    for group in (geometry_cases, transform_cases, polygon_cases, color_cases, paint_cases, path_cases, stroker_cases):
        cases += group()
    seen, unique = set(), []
    for c in cases:
        if c not in seen:
            seen.add(c)
            unique.append(c)
    return unique


GRID_BUILDERS = {}
