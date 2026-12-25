"""Geometry classes of the stand-in Qt: points, sizes, rectangles, lines, margins, polygons and transforms.

They follow the Qt 6 rules for rounding and for the corner conventions: QRect keeps inclusive corners
(`right() == x + width - 1`), QRectF keeps position and size, and QTransform uses row vectors.
"""

import math

from ._base import QtBase

__all__ = [
    "QPoint", "QPointF", "QSize", "QSizeF", "QRect", "QRectF", "QLine", "QLineF", "QMargins", "QMarginsF",
    "QTransform", "QPolygon", "QPolygonF",
]

_NAN = float("nan")


def _round(d):
    """qRound: halves go away from zero."""
    return int(d + 0.5) if d >= 0 else int(d - 0.5)


def _is_null(d):
    return d == 0.0


def _fuzzy_zero(d):
    return abs(d) <= 1e-12


def _fuzzy_eq(a, b):
    return abs(a - b) * 1000000000000.0 <= min(abs(a), abs(b))


def _trunc_div2(v):
    """C++ integer division by two, which truncates toward zero."""
    return int(v / 2)


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else float(v)


class _Value(QtBase):
    """Base of the value classes: repr and the Qt-style copy."""

    def _fields(self):
        raise NotImplementedError

    def __repr__(self):
        values = ", ".join(f"{v:f}" if isinstance(v, float) else str(v) for v in self._fields())
        return f"PySide6.QtCore.{type(self).__name__}({values})"

    def __copy__(self):
        return type(self)(self)

    def __deepcopy__(self, memo):
        return type(self)(self)

    def __reduce__(self):
        return type(self), tuple(self._fields())


# ---------------------------------------------------------------------------------------------- points

class QPoint(_Value):
    def __init__(self, x=0, y=0):
        if isinstance(x, (QPoint, QPointF)):
            x, y = x.x(), x.y()
        self.xp = int(x)
        self.yp = int(y)

    def _fields(self):
        return (self.xp, self.yp)

    def toTuple(self):
        return tuple(self._fields())

    def x(self):
        return self.xp

    def y(self):
        return self.yp

    def setX(self, x):
        self.xp = int(x)

    def setY(self, y):
        self.yp = int(y)

    def isNull(self):
        return self.xp == 0 and self.yp == 0

    def manhattanLength(self):
        return abs(self.xp) + abs(self.yp)

    def transposed(self):
        return QPoint(self.yp, self.xp)

    def toPointF(self):
        return QPointF(self)

    @staticmethod
    def dotProduct(p1, p2):
        return p1.xp * p2.xp + p1.yp * p2.yp

    def __add__(self, o):
        return QPoint(self.xp + o.xp, self.yp + o.yp)

    def __sub__(self, o):
        return QPoint(self.xp - o.xp, self.yp - o.yp)

    def __iadd__(self, o):
        self.xp += o.xp
        self.yp += o.yp
        return self

    def __isub__(self, o):
        self.xp -= o.xp
        self.yp -= o.yp
        return self

    def __neg__(self):
        return QPoint(-self.xp, -self.yp)

    def __pos__(self):
        return QPoint(self)

    def __mul__(self, c):
        if isinstance(c, QTransform):
            return c.map(self)
        if isinstance(c, int):
            return QPoint(self.xp * c, self.yp * c)
        return QPoint(_round(self.xp * c), _round(self.yp * c))

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QPoint(_round(self.xp / c), _round(self.yp / c))

    def __eq__(self, o):
        return isinstance(o, QPoint) and self.xp == o.xp and self.yp == o.yp

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self.xp, self.yp))


class QPointF(_Value):
    def __init__(self, x=0.0, y=0.0):
        if isinstance(x, (QPoint, QPointF)):
            x, y = x.x(), x.y()
        self.xp = float(x)
        self.yp = float(y)

    def _fields(self):
        return (self.xp, self.yp)

    def toTuple(self):
        return tuple(self._fields())

    def x(self):
        return self.xp

    def y(self):
        return self.yp

    def setX(self, x):
        self.xp = float(x)

    def setY(self, y):
        self.yp = float(y)

    def isNull(self):
        return self.xp == 0.0 and self.yp == 0.0

    def manhattanLength(self):
        return abs(self.xp) + abs(self.yp)

    def toPoint(self):
        return QPoint(_round(self.xp), _round(self.yp))

    def transposed(self):
        return QPointF(self.yp, self.xp)

    @staticmethod
    def dotProduct(p1, p2):
        return p1.xp * p2.xp + p1.yp * p2.yp

    def __add__(self, o):
        return QPointF(self.xp + o.x(), self.yp + o.y())

    def __sub__(self, o):
        return QPointF(self.xp - o.x(), self.yp - o.y())

    def __radd__(self, o):
        return QPointF(self.xp + o.x(), self.yp + o.y())

    def __iadd__(self, o):
        self.xp += o.x()
        self.yp += o.y()
        return self

    def __isub__(self, o):
        self.xp -= o.x()
        self.yp -= o.y()
        return self

    def __neg__(self):
        return QPointF(-self.xp, -self.yp)

    def __pos__(self):
        return QPointF(self)

    def __mul__(self, c):
        if isinstance(c, QTransform):
            return c.map(self)
        return QPointF(self.xp * c, self.yp * c)

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QPointF(self.xp / c, self.yp / c)

    def __imul__(self, c):
        self.xp *= c
        self.yp *= c
        return self

    def __itruediv__(self, c):
        self.xp /= c
        self.yp /= c
        return self

    def __eq__(self, o):
        return isinstance(o, QPointF) and _fuzzy_zero(self.xp - o.xp) and _fuzzy_zero(self.yp - o.yp)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self.xp, self.yp))


# ----------------------------------------------------------------------------------------------- sizes

class QSize(_Value):
    def __init__(self, w=-1, h=-1):
        if isinstance(w, (QSize, QSizeF)):
            w, h = w.width(), w.height()
        self.wd = int(w)
        self.ht = int(h)

    def _fields(self):
        return (self.wd, self.ht)

    def toTuple(self):
        return tuple(self._fields())

    def width(self):
        return self.wd

    def height(self):
        return self.ht

    def setWidth(self, w):
        self.wd = int(w)

    def setHeight(self, h):
        self.ht = int(h)

    def isNull(self):
        return self.wd == 0 and self.ht == 0

    def isEmpty(self):
        return self.wd < 1 or self.ht < 1

    def isValid(self):
        return self.wd >= 0 and self.ht >= 0

    def transpose(self):
        self.wd, self.ht = self.ht, self.wd

    def transposed(self):
        return QSize(self.ht, self.wd)

    def expandedTo(self, o):
        return QSize(max(self.wd, o.wd), max(self.ht, o.ht))

    def boundedTo(self, o):
        return QSize(min(self.wd, o.wd), min(self.ht, o.ht))

    def grownBy(self, m):
        return QSize(self.wd + m.left() + m.right(), self.ht + m.top() + m.bottom())

    def shrunkBy(self, m):
        return QSize(self.wd - m.left() - m.right(), self.ht - m.top() - m.bottom())

    def scale(self, *args):
        size, mode = _scale_args(self, args)
        r = _scaled(self.wd, self.ht, size[0], size[1], mode)
        self.wd, self.ht = int(r[0]), int(r[1])

    def scaled(self, *args):
        size, mode = _scale_args(self, args)
        r = _scaled(self.wd, self.ht, size[0], size[1], mode)
        return QSize(int(r[0]), int(r[1]))

    def toSizeF(self):
        return QSizeF(self)

    def __add__(self, o):
        return QSize(self.wd + o.wd, self.ht + o.ht)

    def __sub__(self, o):
        return QSize(self.wd - o.wd, self.ht - o.ht)

    def __iadd__(self, o):
        self.wd += o.wd
        self.ht += o.ht
        return self

    def __isub__(self, o):
        self.wd -= o.wd
        self.ht -= o.ht
        return self

    def __mul__(self, c):
        return QSize(_round(self.wd * c), _round(self.ht * c))

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QSize(_round(self.wd / c), _round(self.ht / c))

    def __eq__(self, o):
        return isinstance(o, QSize) and self.wd == o.wd and self.ht == o.ht

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self.wd, self.ht))


class QSizeF(_Value):
    def __init__(self, w=-1.0, h=-1.0):
        if isinstance(w, (QSize, QSizeF)):
            w, h = w.width(), w.height()
        self.wd = float(w)
        self.ht = float(h)

    def _fields(self):
        return (self.wd, self.ht)

    def toTuple(self):
        return tuple(self._fields())

    def width(self):
        return self.wd

    def height(self):
        return self.ht

    def setWidth(self, w):
        self.wd = float(w)

    def setHeight(self, h):
        self.ht = float(h)

    def isNull(self):
        return self.wd == 0.0 and self.ht == 0.0

    def isEmpty(self):
        return self.wd <= 0.0 or self.ht <= 0.0

    def isValid(self):
        return self.wd >= 0.0 and self.ht >= 0.0

    def transpose(self):
        self.wd, self.ht = self.ht, self.wd

    def transposed(self):
        return QSizeF(self.ht, self.wd)

    def expandedTo(self, o):
        return QSizeF(max(self.wd, o.wd), max(self.ht, o.ht))

    def boundedTo(self, o):
        return QSizeF(min(self.wd, o.wd), min(self.ht, o.ht))

    def grownBy(self, m):
        return QSizeF(self.wd + m.left() + m.right(), self.ht + m.top() + m.bottom())

    def shrunkBy(self, m):
        return QSizeF(self.wd - m.left() - m.right(), self.ht - m.top() - m.bottom())

    def scale(self, *args):
        size, mode = _scale_args(self, args)
        r = _scaled(self.wd, self.ht, size[0], size[1], mode)
        self.wd, self.ht = float(r[0]), float(r[1])

    def scaled(self, *args):
        size, mode = _scale_args(self, args)
        r = _scaled(self.wd, self.ht, size[0], size[1], mode)
        return QSizeF(float(r[0]), float(r[1]))

    def toSize(self):
        return QSize(_round(self.wd), _round(self.ht))

    def __add__(self, o):
        return QSizeF(self.wd + o.width(), self.ht + o.height())

    def __sub__(self, o):
        return QSizeF(self.wd - o.width(), self.ht - o.height())

    def __iadd__(self, o):
        self.wd += o.width()
        self.ht += o.height()
        return self

    def __isub__(self, o):
        self.wd -= o.width()
        self.ht -= o.height()
        return self

    def __mul__(self, c):
        return QSizeF(self.wd * c, self.ht * c)

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QSizeF(self.wd / c, self.ht / c)

    def __eq__(self, o):
        return isinstance(o, QSizeF) and _fuzzy_zero(self.wd - o.wd) and _fuzzy_zero(self.ht - o.ht)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self.wd, self.ht))


def _scale_args(me, args):
    if len(args) >= 3:
        return (args[0], args[1]), args[2]
    if len(args) == 2:
        return (args[0].width(), args[0].height()), args[1]
    raise TypeError("scaled() needs a size and an aspect ratio mode")


def _scaled(w, h, tw, th, mode):
    """The size scaled to the target; `mode` is Qt.AspectRatioMode (0 ignore, 1 keep, 2 keep by expanding)."""
    mode = int(mode)
    if mode == 0 or w == 0 or h == 0:
        return tw, th
    if isinstance(w, int):
        rw = int(th * w / h)
        if (rw <= tw) if mode == 1 else (rw >= tw):
            return rw, th
        return tw, int(tw * h / w)
    rw = th * w / h
    if (rw <= tw) if mode == 1 else (rw >= tw):
        return rw, th
    return tw, tw * h / w


# ------------------------------------------------------------------------------------------- margins

class QMargins(_Value):
    def __init__(self, left=0, top=0, right=0, bottom=0):
        if isinstance(left, (QMargins, QMarginsF)):
            left, top, right, bottom = left.left(), left.top(), left.right(), left.bottom()
        self.l, self.t, self.r, self.b = int(left), int(top), int(right), int(bottom)

    def _fields(self):
        return (self.l, self.t, self.r, self.b)

    def left(self):
        return self.l

    def top(self):
        return self.t

    def right(self):
        return self.r

    def bottom(self):
        return self.b

    def setLeft(self, v):
        self.l = int(v)

    def setTop(self, v):
        self.t = int(v)

    def setRight(self, v):
        self.r = int(v)

    def setBottom(self, v):
        self.b = int(v)

    def isNull(self):
        return self.l == 0 and self.t == 0 and self.r == 0 and self.b == 0

    def toMarginsF(self):
        return QMarginsF(self)

    def __add__(self, o):
        if isinstance(o, (int, float)):
            return QMargins(self.l + o, self.t + o, self.r + o, self.b + o)
        return QMargins(self.l + o.left(), self.t + o.top(), self.r + o.right(), self.b + o.bottom())

    def __sub__(self, o):
        if isinstance(o, (int, float)):
            return QMargins(self.l - o, self.t - o, self.r - o, self.b - o)
        return QMargins(self.l - o.left(), self.t - o.top(), self.r - o.right(), self.b - o.bottom())

    def __neg__(self):
        return QMargins(-self.l, -self.t, -self.r, -self.b)

    def __mul__(self, c):
        return QMargins(_round(self.l * c), _round(self.t * c), _round(self.r * c), _round(self.b * c))

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QMargins(_round(self.l / c), _round(self.t / c), _round(self.r / c), _round(self.b / c))

    def __eq__(self, o):
        return isinstance(o, QMargins) and self._fields() == o._fields()

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._fields())


class QMarginsF(_Value):
    def __init__(self, left=0.0, top=0.0, right=0.0, bottom=0.0):
        if isinstance(left, (QMargins, QMarginsF)):
            left, top, right, bottom = left.left(), left.top(), left.right(), left.bottom()
        self.l, self.t, self.r, self.b = float(left), float(top), float(right), float(bottom)

    def _fields(self):
        return (self.l, self.t, self.r, self.b)

    def left(self):
        return self.l

    def top(self):
        return self.t

    def right(self):
        return self.r

    def bottom(self):
        return self.b

    def setLeft(self, v):
        self.l = float(v)

    def setTop(self, v):
        self.t = float(v)

    def setRight(self, v):
        self.r = float(v)

    def setBottom(self, v):
        self.b = float(v)

    def isNull(self):
        return self.l == 0.0 and self.t == 0.0 and self.r == 0.0 and self.b == 0.0

    def toMargins(self):
        return QMargins(int(self.l), int(self.t), int(self.r), int(self.b))

    def __add__(self, o):
        if isinstance(o, (int, float)):
            return QMarginsF(self.l + o, self.t + o, self.r + o, self.b + o)
        return QMarginsF(self.l + o.left(), self.t + o.top(), self.r + o.right(), self.b + o.bottom())

    def __sub__(self, o):
        if isinstance(o, (int, float)):
            return QMarginsF(self.l - o, self.t - o, self.r - o, self.b - o)
        return QMarginsF(self.l - o.left(), self.t - o.top(), self.r - o.right(), self.b - o.bottom())

    def __neg__(self):
        return QMarginsF(-self.l, -self.t, -self.r, -self.b)

    def __mul__(self, c):
        return QMarginsF(self.l * c, self.t * c, self.r * c, self.b * c)

    __rmul__ = __mul__

    def __truediv__(self, c):
        return QMarginsF(self.l / c, self.t / c, self.r / c, self.b / c)

    def __eq__(self, o):
        return isinstance(o, QMarginsF) and all(
            (a == b) or _fuzzy_eq(a, b) for a, b in zip(self._fields(), o._fields()))

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._fields())


# ---------------------------------------------------------------------------------------- rectangles

def _span(a1, a2):
    """The inclusive extent of a QRect axis; a negative size is read as the rect on the other side."""
    if a2 < a1 - 1:
        return a2 + 1, a1 - 1
    return a1, a2


class QRect(_Value):
    def __init__(self, *args):
        n = len(args)
        if n == 0:
            self.x1, self.y1, self.x2, self.y2 = 0, 0, -1, -1
        elif n == 1:
            r = args[0]
            if isinstance(r, QRectF):
                r = r.toRect()
            self.x1, self.y1, self.x2, self.y2 = r.x1, r.y1, r.x2, r.y2
        elif n == 4:
            x, y, w, h = (int(a) for a in args)
            self.x1, self.y1, self.x2, self.y2 = x, y, x + w - 1, y + h - 1
        elif n == 2:
            a, b = args
            self.x1, self.y1 = a.x(), a.y()
            if isinstance(b, (QSize, QSizeF)):
                self.x2, self.y2 = self.x1 + b.width() - 1, self.y1 + b.height() - 1
            else:
                self.x2, self.y2 = b.x(), b.y()
        else:
            raise TypeError("QRect takes 0, 1, 2 or 4 arguments")

    def _fields(self):
        return (self.x1, self.y1, self.width(), self.height())

    def __iter__(self):
        return iter(self._fields())

    # --- access
    def left(self):
        return self.x1

    def top(self):
        return self.y1

    def right(self):
        return self.x2

    def bottom(self):
        return self.y2

    def x(self):
        return self.x1

    def y(self):
        return self.y1

    def width(self):
        return self.x2 - self.x1 + 1

    def height(self):
        return self.y2 - self.y1 + 1

    def size(self):
        return QSize(self.width(), self.height())

    def topLeft(self):
        return QPoint(self.x1, self.y1)

    def topRight(self):
        return QPoint(self.x2, self.y1)

    def bottomLeft(self):
        return QPoint(self.x1, self.y2)

    def bottomRight(self):
        return QPoint(self.x2, self.y2)

    def center(self):
        return QPoint(_trunc_div2(self.x1 + self.x2), _trunc_div2(self.y1 + self.y2))

    def getRect(self):
        return (self.x1, self.y1, self.width(), self.height())

    def getCoords(self):
        return (self.x1, self.y1, self.x2, self.y2)

    def isNull(self):
        return self.x2 == self.x1 - 1 and self.y2 == self.y1 - 1

    def isEmpty(self):
        return self.x1 > self.x2 or self.y1 > self.y2

    def isValid(self):
        return self.x1 <= self.x2 and self.y1 <= self.y2

    # --- setters
    def setLeft(self, v):
        self.x1 = int(v)

    def setTop(self, v):
        self.y1 = int(v)

    def setRight(self, v):
        self.x2 = int(v)

    def setBottom(self, v):
        self.y2 = int(v)

    def setX(self, v):
        self.x1 = int(v)

    def setY(self, v):
        self.y1 = int(v)

    def setTopLeft(self, p):
        self.x1, self.y1 = p.x(), p.y()

    def setBottomRight(self, p):
        self.x2, self.y2 = p.x(), p.y()

    def setTopRight(self, p):
        self.x2, self.y1 = p.x(), p.y()

    def setBottomLeft(self, p):
        self.x1, self.y2 = p.x(), p.y()

    def setWidth(self, w):
        self.x2 = self.x1 + int(w) - 1

    def setHeight(self, h):
        self.y2 = self.y1 + int(h) - 1

    def setSize(self, s):
        self.x2 = self.x1 + s.width() - 1
        self.y2 = self.y1 + s.height() - 1

    def setRect(self, x, y, w, h):
        self.x1, self.y1, self.x2, self.y2 = int(x), int(y), int(x) + int(w) - 1, int(y) + int(h) - 1

    def setCoords(self, x1, y1, x2, y2):
        self.x1, self.y1, self.x2, self.y2 = int(x1), int(y1), int(x2), int(y2)

    # --- moves
    def moveLeft(self, v):
        self.x2 += int(v) - self.x1
        self.x1 = int(v)

    def moveTop(self, v):
        self.y2 += int(v) - self.y1
        self.y1 = int(v)

    def moveRight(self, v):
        self.x1 += int(v) - self.x2
        self.x2 = int(v)

    def moveBottom(self, v):
        self.y1 += int(v) - self.y2
        self.y2 = int(v)

    def moveTopLeft(self, p):
        self.moveLeft(p.x())
        self.moveTop(p.y())

    def moveBottomRight(self, p):
        self.moveRight(p.x())
        self.moveBottom(p.y())

    def moveTopRight(self, p):
        self.moveRight(p.x())
        self.moveTop(p.y())

    def moveBottomLeft(self, p):
        self.moveLeft(p.x())
        self.moveBottom(p.y())

    def moveCenter(self, p):
        w, h = self.x2 - self.x1, self.y2 - self.y1
        self.x1 = p.x() - _trunc_div2(w)
        self.y1 = p.y() - _trunc_div2(h)
        self.x2 = self.x1 + w
        self.y2 = self.y1 + h

    def moveTo(self, *args):
        x, y = (args[0].x(), args[0].y()) if len(args) == 1 else args
        self.x2 += int(x) - self.x1
        self.y2 += int(y) - self.y1
        self.x1, self.y1 = int(x), int(y)

    def translate(self, *args):
        dx, dy = (args[0].x(), args[0].y()) if len(args) == 1 else args
        self.x1 += int(dx)
        self.x2 += int(dx)
        self.y1 += int(dy)
        self.y2 += int(dy)

    def translated(self, *args):
        r = QRect(self)
        r.translate(*args)
        return r

    def transposed(self):
        return QRect(self.topLeft(), QSize(self.height(), self.width()))

    def adjust(self, dx1, dy1, dx2, dy2):
        self.x1 += int(dx1)
        self.y1 += int(dy1)
        self.x2 += int(dx2)
        self.y2 += int(dy2)

    def adjusted(self, dx1, dy1, dx2, dy2):
        return QRect(QPoint(self.x1 + int(dx1), self.y1 + int(dy1)), QPoint(self.x2 + int(dx2), self.y2 + int(dy2)))

    def normalized(self):
        r = QRect()
        if self.x2 < self.x1 - 1:
            r.x1, r.x2 = self.x2 + 1, self.x1 - 1
        else:
            r.x1, r.x2 = self.x1, self.x2
        if self.y2 < self.y1 - 1:
            r.y1, r.y2 = self.y2 + 1, self.y1 - 1
        else:
            r.y1, r.y2 = self.y1, self.y2
        return r

    def marginsAdded(self, m):
        return QRect(QPoint(self.x1 - m.left(), self.y1 - m.top()), QPoint(self.x2 + m.right(), self.y2 + m.bottom()))

    def marginsRemoved(self, m):
        return QRect(QPoint(self.x1 + m.left(), self.y1 + m.top()), QPoint(self.x2 - m.right(), self.y2 - m.bottom()))

    def __add__(self, m):
        return self.marginsAdded(m)

    def __sub__(self, m):
        return self.marginsRemoved(m)

    def __iadd__(self, m):
        r = self.marginsAdded(m)
        self.x1, self.y1, self.x2, self.y2 = r.x1, r.y1, r.x2, r.y2
        return self

    def __isub__(self, m):
        r = self.marginsRemoved(m)
        self.x1, self.y1, self.x2, self.y2 = r.x1, r.y1, r.x2, r.y2
        return self

    def toRectF(self):
        return QRectF(self)

    # --- set operations
    def contains(self, *args):
        a = args[0]
        if isinstance(a, QRect):
            proper = bool(args[1]) if len(args) > 1 else False
            if self.isNull() or a.isNull():
                return False
            l1, r1 = _span(self.x1, self.x2)
            l2, r2 = _span(a.x1, a.x2)
            if proper:
                if l2 <= l1 or r2 >= r1:
                    return False
            elif l2 < l1 or r2 > r1:
                return False
            t1, b1 = _span(self.y1, self.y2)
            t2, b2 = _span(a.y1, a.y2)
            if proper:
                if t2 <= t1 or b2 >= b1:
                    return False
            elif t2 < t1 or b2 > b1:
                return False
            return True
        if isinstance(a, (QPoint, QPointF)):
            x, y = a.x(), a.y()
            proper = bool(args[1]) if len(args) > 1 else False
        else:
            x, y = a, args[1]
            proper = bool(args[2]) if len(args) > 2 else False
        l, r = _span(self.x1, self.x2)
        if proper:
            if x <= l or x >= r:
                return False
        elif x < l or x > r:
            return False
        t, b = _span(self.y1, self.y2)
        if proper:
            if y <= t or y >= b:
                return False
        elif y < t or y > b:
            return False
        return True

    def intersects(self, o):
        if self.isNull() or o.isNull():
            return False
        l1, r1 = _span(self.x1, self.x2)
        l2, r2 = _span(o.x1, o.x2)
        if l1 > r2 or l2 > r1:
            return False
        t1, b1 = _span(self.y1, self.y2)
        t2, b2 = _span(o.y1, o.y2)
        return not (t1 > b2 or t2 > b1)

    def intersected(self, o):
        if self.isNull() or o.isNull():
            return QRect()
        l1, r1 = _span(self.x1, self.x2)
        l2, r2 = _span(o.x1, o.x2)
        if l1 > r2 or l2 > r1:
            return QRect()
        t1, b1 = _span(self.y1, self.y2)
        t2, b2 = _span(o.y1, o.y2)
        if t1 > b2 or t2 > b1:
            return QRect()
        return QRect(QPoint(max(l1, l2), max(t1, t2)), QPoint(min(r1, r2), min(b1, b2)))

    def united(self, o):
        if self.isNull():
            return QRect(o)
        if o.isNull():
            return QRect(self)
        l1, r1 = _span(self.x1, self.x2)
        l2, r2 = _span(o.x1, o.x2)
        t1, b1 = _span(self.y1, self.y2)
        t2, b2 = _span(o.y1, o.y2)
        return QRect(QPoint(min(l1, l2), min(t1, t2)), QPoint(max(r1, r2), max(b1, b2)))

    def __and__(self, o):
        return self.intersected(o)

    def __or__(self, o):
        return self.united(o)

    def __iand__(self, o):
        r = self.intersected(o)
        self.x1, self.y1, self.x2, self.y2 = r.x1, r.y1, r.x2, r.y2
        return self

    def __ior__(self, o):
        r = self.united(o)
        self.x1, self.y1, self.x2, self.y2 = r.x1, r.y1, r.x2, r.y2
        return self

    def __eq__(self, o):
        return isinstance(o, QRect) and (self.x1, self.y1, self.x2, self.y2) == (o.x1, o.y1, o.x2, o.y2)

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash((self.x1, self.y1, self.x2, self.y2))

    def __reduce__(self):
        return QRect, (self.x1, self.y1, self.width(), self.height())


class QRectF(_Value):
    def __init__(self, *args):
        n = len(args)
        if n == 0:
            self.xp = self.yp = self.w = self.h = 0.0
        elif n == 1:
            r = args[0]
            if isinstance(r, QRect):
                self.xp, self.yp, self.w, self.h = float(r.x1), float(r.y1), float(r.width()), float(r.height())
            else:
                self.xp, self.yp, self.w, self.h = r.xp, r.yp, r.w, r.h
        elif n == 4:
            self.xp, self.yp, self.w, self.h = (float(a) for a in args)
        elif n == 2:
            a, b = args
            self.xp, self.yp = float(a.x()), float(a.y())
            if isinstance(b, (QSize, QSizeF)):
                self.w, self.h = float(b.width()), float(b.height())
            else:
                self.w, self.h = float(b.x()) - self.xp, float(b.y()) - self.yp
        else:
            raise TypeError("QRectF takes 0, 1, 2 or 4 arguments")

    def _fields(self):
        return (self.xp, self.yp, self.w, self.h)

    def __iter__(self):
        return iter(self._fields())

    def left(self):
        return self.xp

    def top(self):
        return self.yp

    def right(self):
        return self.xp + self.w

    def bottom(self):
        return self.yp + self.h

    def x(self):
        return self.xp

    def y(self):
        return self.yp

    def width(self):
        return self.w

    def height(self):
        return self.h

    def size(self):
        return QSizeF(self.w, self.h)

    def topLeft(self):
        return QPointF(self.xp, self.yp)

    def topRight(self):
        return QPointF(self.xp + self.w, self.yp)

    def bottomLeft(self):
        return QPointF(self.xp, self.yp + self.h)

    def bottomRight(self):
        return QPointF(self.xp + self.w, self.yp + self.h)

    def center(self):
        return QPointF(self.xp + self.w / 2, self.yp + self.h / 2)

    def getRect(self):
        return (self.xp, self.yp, self.w, self.h)

    def getCoords(self):
        return (self.xp, self.yp, self.xp + self.w, self.yp + self.h)

    def isNull(self):
        return self.w == 0.0 and self.h == 0.0

    def isEmpty(self):
        return self.w <= 0.0 or self.h <= 0.0

    def isValid(self):
        return self.w > 0.0 and self.h > 0.0

    def setLeft(self, v):
        d = float(v) - self.xp
        self.xp += d
        self.w -= d

    def setTop(self, v):
        d = float(v) - self.yp
        self.yp += d
        self.h -= d

    def setRight(self, v):
        self.w = float(v) - self.xp

    def setBottom(self, v):
        self.h = float(v) - self.yp

    def setX(self, v):
        self.setLeft(v)

    def setY(self, v):
        self.setTop(v)

    def setTopLeft(self, p):
        self.setLeft(p.x())
        self.setTop(p.y())

    def setBottomRight(self, p):
        self.setRight(p.x())
        self.setBottom(p.y())

    def setTopRight(self, p):
        self.setRight(p.x())
        self.setTop(p.y())

    def setBottomLeft(self, p):
        self.setLeft(p.x())
        self.setBottom(p.y())

    def setWidth(self, w):
        self.w = float(w)

    def setHeight(self, h):
        self.h = float(h)

    def setSize(self, s):
        self.w, self.h = float(s.width()), float(s.height())

    def setRect(self, x, y, w, h):
        self.xp, self.yp, self.w, self.h = float(x), float(y), float(w), float(h)

    def setCoords(self, x1, y1, x2, y2):
        self.xp, self.yp, self.w, self.h = float(x1), float(y1), float(x2) - float(x1), float(y2) - float(y1)

    def moveLeft(self, v):
        self.xp = float(v)

    def moveTop(self, v):
        self.yp = float(v)

    def moveRight(self, v):
        self.xp = float(v) - self.w

    def moveBottom(self, v):
        self.yp = float(v) - self.h

    def moveTopLeft(self, p):
        self.xp, self.yp = float(p.x()), float(p.y())

    def moveTopRight(self, p):
        self.xp, self.yp = float(p.x()) - self.w, float(p.y())

    def moveBottomLeft(self, p):
        self.xp, self.yp = float(p.x()), float(p.y()) - self.h

    def moveBottomRight(self, p):
        self.xp, self.yp = float(p.x()) - self.w, float(p.y()) - self.h

    def moveCenter(self, p):
        self.xp = float(p.x()) - self.w / 2
        self.yp = float(p.y()) - self.h / 2

    def moveTo(self, *args):
        x, y = (args[0].x(), args[0].y()) if len(args) == 1 else args
        self.xp, self.yp = float(x), float(y)

    def translate(self, *args):
        dx, dy = (args[0].x(), args[0].y()) if len(args) == 1 else args
        self.xp += dx
        self.yp += dy

    def translated(self, *args):
        r = QRectF(self)
        r.translate(*args)
        return r

    def transposed(self):
        return QRectF(self.topLeft(), self.size().transposed())

    def adjust(self, dx1, dy1, dx2, dy2):
        self.xp += dx1
        self.yp += dy1
        self.w += dx2 - dx1
        self.h += dy2 - dy1

    def adjusted(self, dx1, dy1, dx2, dy2):
        return QRectF(self.xp + dx1, self.yp + dy1, self.w + dx2 - dx1, self.h + dy2 - dy1)

    def normalized(self):
        r = QRectF(self)
        if self.w < 0:
            r.xp += self.w
            r.w = -self.w
        if self.h < 0:
            r.yp += self.h
            r.h = -self.h
        return r

    def marginsAdded(self, m):
        return QRectF(QPointF(self.xp - m.left(), self.yp - m.top()),
                      QPointF(self.xp + self.w + m.right(), self.yp + self.h + m.bottom()))

    def marginsRemoved(self, m):
        return QRectF(QPointF(self.xp + m.left(), self.yp + m.top()),
                      QPointF(self.xp + self.w - m.right(), self.yp + self.h - m.bottom()))

    def __add__(self, m):
        return self.marginsAdded(m)

    def __sub__(self, m):
        return self.marginsRemoved(m)

    def __iadd__(self, m):
        r = self.marginsAdded(m)
        self.xp, self.yp, self.w, self.h = r.xp, r.yp, r.w, r.h
        return self

    def __isub__(self, m):
        r = self.marginsRemoved(m)
        self.xp, self.yp, self.w, self.h = r.xp, r.yp, r.w, r.h
        return self

    def toRect(self):
        x1, y1 = _round(self.xp), _round(self.yp)
        return QRect(x1, y1, _round(self.w + (self.xp - x1) / 2), _round(self.h + (self.yp - y1) / 2))

    def toAlignedRect(self):
        xmin = int(math.floor(self.xp))
        xmax = int(math.ceil(self.xp + self.w))
        ymin = int(math.floor(self.yp))
        ymax = int(math.ceil(self.yp + self.h))
        return QRect(xmin, ymin, xmax - xmin, ymax - ymin)

    def _extent(self):
        l = r = self.xp
        if self.w < 0:
            l += self.w
        else:
            r += self.w
        t = b = self.yp
        if self.h < 0:
            t += self.h
        else:
            b += self.h
        return l, r, t, b

    def contains(self, *args):
        a = args[0]
        l, r, t, b = self._extent()
        if isinstance(a, (QRectF, QRect)):
            a = QRectF(a)
            if l == r or t == b:
                return False
            l2, r2, t2, b2 = a._extent()
            if l2 == r2 or t2 == b2:
                return False
            return not (l2 < l or r2 > r or t2 < t or b2 > b)
        if isinstance(a, (QPointF, QPoint)):
            x, y = a.x(), a.y()
        else:
            x, y = a, args[1]
        if l == r or t == b:
            return False
        return not (x < l or x > r or y < t or y > b)

    def intersects(self, o):
        o = QRectF(o)
        l1, r1, t1, b1 = self._extent()
        l2, r2, t2, b2 = o._extent()
        if l1 == r1 or t1 == b1 or l2 == r2 or t2 == b2:
            return False
        if l1 >= r2 or l2 >= r1:
            return False
        return not (t1 >= b2 or t2 >= b1)

    def intersected(self, o):
        o = QRectF(o)
        l1, r1, t1, b1 = self._extent()
        l2, r2, t2, b2 = o._extent()
        if l1 == r1 or t1 == b1 or l2 == r2 or t2 == b2:
            return QRectF()
        if l1 >= r2 or l2 >= r1 or t1 >= b2 or t2 >= b1:
            return QRectF()
        x, y = max(l1, l2), max(t1, t2)
        return QRectF(x, y, min(r1, r2) - x, min(b1, b2) - y)

    def united(self, o):
        o = QRectF(o)
        if self.isNull():
            return o
        if o.isNull():
            return QRectF(self)
        l1, r1, t1, b1 = self._extent()
        l2, r2, t2, b2 = o._extent()
        left, right, top, bottom = min(l1, l2), max(r1, r2), min(t1, t2), max(b1, b2)
        return QRectF(left, top, right - left, bottom - top)

    def __and__(self, o):
        return self.intersected(o)

    def __or__(self, o):
        return self.united(o)

    def __iand__(self, o):
        r = self.intersected(o)
        self.xp, self.yp, self.w, self.h = r.xp, r.yp, r.w, r.h
        return self

    def __ior__(self, o):
        r = self.united(o)
        self.xp, self.yp, self.w, self.h = r.xp, r.yp, r.w, r.h
        return self

    def __eq__(self, o):
        if not isinstance(o, QRectF):
            return False
        return all(a == b or _fuzzy_eq(a, b) for a, b in zip(self._fields(), o._fields()))

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._fields())


# ------------------------------------------------------------------------------------------------ lines

class QLine(_Value):
    def __init__(self, *args):
        if len(args) == 0:
            self.pt1, self.pt2 = QPoint(), QPoint()
        elif len(args) == 1:
            self.pt1, self.pt2 = QPoint(args[0].pt1), QPoint(args[0].pt2)
        elif len(args) == 2:
            self.pt1, self.pt2 = QPoint(args[0]), QPoint(args[1])
        else:
            self.pt1, self.pt2 = QPoint(args[0], args[1]), QPoint(args[2], args[3])

    def _fields(self):
        return (self.pt1.x(), self.pt1.y(), self.pt2.x(), self.pt2.y())

    def p1(self):
        return QPoint(self.pt1)

    def p2(self):
        return QPoint(self.pt2)

    def x1(self):
        return self.pt1.x()

    def y1(self):
        return self.pt1.y()

    def x2(self):
        return self.pt2.x()

    def y2(self):
        return self.pt2.y()

    def dx(self):
        return self.pt2.x() - self.pt1.x()

    def dy(self):
        return self.pt2.y() - self.pt1.y()

    def isNull(self):
        return self.pt1 == self.pt2

    def setP1(self, p):
        self.pt1 = QPoint(p)

    def setP2(self, p):
        self.pt2 = QPoint(p)

    def setPoints(self, p1, p2):
        self.pt1, self.pt2 = QPoint(p1), QPoint(p2)

    def setLine(self, x1, y1, x2, y2):
        self.pt1, self.pt2 = QPoint(x1, y1), QPoint(x2, y2)

    def center(self):
        return QPoint(int((self.pt1.x() + self.pt2.x()) / 2), int((self.pt1.y() + self.pt2.y()) / 2))

    def translate(self, *args):
        d = args[0] if len(args) == 1 else QPoint(*args)
        self.pt1 = self.pt1 + d
        self.pt2 = self.pt2 + d

    def translated(self, *args):
        line = QLine(self)
        line.translate(*args)
        return line

    def toLineF(self):
        return QLineF(self)

    def __eq__(self, o):
        return isinstance(o, QLine) and self.pt1 == o.pt1 and self.pt2 == o.pt2

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._fields())


class QLineF(_Value):
    def __init__(self, *args):
        if len(args) == 0:
            self.pt1, self.pt2 = QPointF(), QPointF()
        elif len(args) == 1:
            self.pt1, self.pt2 = QPointF(args[0].p1()), QPointF(args[0].p2())
        elif len(args) == 2:
            self.pt1, self.pt2 = QPointF(args[0]), QPointF(args[1])
        else:
            self.pt1, self.pt2 = QPointF(args[0], args[1]), QPointF(args[2], args[3])

    def _fields(self):
        return (self.pt1.x(), self.pt1.y(), self.pt2.x(), self.pt2.y())

    @staticmethod
    def fromPolar(length, angle):
        a = math.radians(angle)
        return QLineF(0.0, 0.0, math.cos(a) * length, -math.sin(a) * length)

    def p1(self):
        return QPointF(self.pt1)

    def p2(self):
        return QPointF(self.pt2)

    def x1(self):
        return self.pt1.xp

    def y1(self):
        return self.pt1.yp

    def x2(self):
        return self.pt2.xp

    def y2(self):
        return self.pt2.yp

    def dx(self):
        return self.pt2.xp - self.pt1.xp

    def dy(self):
        return self.pt2.yp - self.pt1.yp

    def isNull(self):
        return self.pt1 == self.pt2

    def setP1(self, p):
        self.pt1 = QPointF(p)

    def setP2(self, p):
        self.pt2 = QPointF(p)

    def setPoints(self, p1, p2):
        self.pt1, self.pt2 = QPointF(p1), QPointF(p2)

    def setLine(self, x1, y1, x2, y2):
        self.pt1, self.pt2 = QPointF(x1, y1), QPointF(x2, y2)

    def length(self):
        return math.hypot(self.dx(), self.dy())

    def setLength(self, length):
        if self.isNull():
            return
        v = self.unitVector()
        self.pt2 = QPointF(self.pt1.xp + v.dx() * length, self.pt1.yp + v.dy() * length)

    def angle(self):
        theta = math.degrees(math.atan2(-self.dy(), self.dx()))
        if theta < 0:
            theta += 360
        if _fuzzy_eq(theta, 360.0):
            return 0.0
        return theta

    def setAngle(self, angle):
        a = math.radians(angle)
        length = self.length()
        self.pt2 = QPointF(self.pt1.xp + math.cos(a) * length, self.pt1.yp - math.sin(a) * length)

    def angleTo(self, other):
        if self.isNull() or other.isNull():
            return 0.0
        a = other.angle() - self.angle()
        if a < 0:
            a += 360.0
        if _fuzzy_eq(a, 360.0):
            return 0.0
        return a

    def center(self):
        return QPointF((self.pt1.xp + self.pt2.xp) / 2, (self.pt1.yp + self.pt2.yp) / 2)

    def pointAt(self, t):
        return QPointF(self.pt1.xp + (self.pt2.xp - self.pt1.xp) * t, self.pt1.yp + (self.pt2.yp - self.pt1.yp) * t)

    def unitVector(self):
        length = self.length()
        if _fuzzy_eq(length, 1.0):
            return QLineF(self)
        if length == 0.0:
            return QLineF(self.pt1, QPointF(_NAN, _NAN))
        return QLineF(self.pt1, QPointF(self.pt1.xp + self.dx() / length, self.pt1.yp + self.dy() / length))

    def normalVector(self):
        return QLineF(self.pt1, QPointF(self.pt1.xp + self.dy(), self.pt1.yp - self.dx()))

    def translate(self, *args):
        d = args[0] if len(args) == 1 else QPointF(*args)
        self.pt1 = self.pt1 + d
        self.pt2 = self.pt2 + d

    def translated(self, *args):
        line = QLineF(self)
        line.translate(*args)
        return line

    def toLine(self):
        return QLine(self.pt1.toPoint(), self.pt2.toPoint())

    def intersects(self, other):
        """(IntersectionType, point), the same pair PySide returns."""
        a = QPointF(self.pt2.xp - self.pt1.xp, self.pt2.yp - self.pt1.yp)
        b = QPointF(other.pt1.xp - other.pt2.xp, other.pt1.yp - other.pt2.yp)
        c = QPointF(self.pt1.xp - other.pt1.xp, self.pt1.yp - other.pt1.yp)
        denominator = a.yp * b.xp - a.xp * b.yp
        none, bounded, unbounded = QLineF.NoIntersection, QLineF.BoundedIntersection, QLineF.UnboundedIntersection
        if denominator == 0 or not math.isfinite(denominator):
            return none, QPointF()
        reciprocal = 1 / denominator
        na = (b.yp * c.xp - b.xp * c.yp) * reciprocal
        point = QPointF(self.pt1.xp + a.xp * na, self.pt1.yp + a.yp * na)
        if na < 0 or na > 1:
            return unbounded, point
        nb = (a.xp * c.yp - a.yp * c.xp) * reciprocal
        if nb < 0 or nb > 1:
            return unbounded, point
        return bounded, point

    def __eq__(self, o):
        return isinstance(o, QLineF) and self.pt1 == o.pt1 and self.pt2 == o.pt2

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(self._fields())


# --------------------------------------------------------------------------------------------- transform

def _mat_mul(a, b):
    return [
        a[0] * b[0] + a[1] * b[3] + a[2] * b[6], a[0] * b[1] + a[1] * b[4] + a[2] * b[7], a[0] * b[2] + a[1] * b[5] + a[2] * b[8],
        a[3] * b[0] + a[4] * b[3] + a[5] * b[6], a[3] * b[1] + a[4] * b[4] + a[5] * b[7], a[3] * b[2] + a[4] * b[5] + a[5] * b[8],
        a[6] * b[0] + a[7] * b[3] + a[8] * b[6], a[6] * b[1] + a[7] * b[4] + a[8] * b[7], a[6] * b[2] + a[7] * b[5] + a[8] * b[8],
    ]


class QTransform(_Value):
    """A 3x3 matrix applied to row vectors: x' = m11 x + m21 y + dx, y' = m12 x + m22 y + dy."""

    # Qt keeps the type of the matrix as it was after the last classification and only raises a "dirty" level
    # when a later call changes it, so the classification can lag behind the numbers the same way here.
    def __init__(self, *args):
        n = len(args)
        self._ty = 0
        self._dirty = 0
        if n == 0:
            self.m = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        elif n == 1:
            self.m = list(args[0].m)
            self._ty, self._dirty = args[0]._ty, args[0]._dirty
        elif n == 6:
            m11, m12, m21, m22, dx, dy = (float(a) for a in args)
            self.m = [m11, m12, 0.0, m21, m22, 0.0, dx, dy, 1.0]
            self._dirty = 16
        elif n == 9:
            self.m = [float(a) for a in args]
            self._dirty = 16
        else:
            raise TypeError("QTransform takes 0, 1, 6 or 9 arguments")

    def _fields(self):
        return tuple(self.m)

    # --- elements
    def m11(self):
        return self.m[0]

    def m12(self):
        return self.m[1]

    def m13(self):
        return self.m[2]

    def m21(self):
        return self.m[3]

    def m22(self):
        return self.m[4]

    def m23(self):
        return self.m[5]

    def m31(self):
        return self.m[6]

    def m32(self):
        return self.m[7]

    def m33(self):
        return self.m[8]

    def dx(self):
        return self.m[6]

    def dy(self):
        return self.m[7]

    def setMatrix(self, m11, m12, m13, m21, m22, m23, m31, m32, m33):
        self.m = [float(v) for v in (m11, m12, m13, m21, m22, m23, m31, m32, m33)]
        self._dirty = 16

    def reset(self):
        self.m = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        self._ty = self._dirty = 0

    # --- classification
    def _type(self):
        d = self._dirty
        if d == 0 or d < self._ty:
            return self._ty
        m = self.m
        if d >= 16 and (not _fuzzy_zero(m[2]) or not _fuzzy_zero(m[5]) or not _fuzzy_zero(m[8] - 1)):
            ty = 16
        elif d >= 4 and (not _fuzzy_zero(m[1]) or not _fuzzy_zero(m[3])):
            ty = 4 if _fuzzy_zero(m[0] * m[3] + m[1] * m[4]) else 8
        elif d >= 2 and (not _fuzzy_zero(m[0] - 1) or not _fuzzy_zero(m[4] - 1)):
            ty = 2
        elif d >= 1 and (not _fuzzy_zero(m[6]) or not _fuzzy_zero(m[7])):
            ty = 1
        else:
            ty = 0
        self._ty = ty
        self._dirty = 0
        return ty

    def type(self):
        return QTransform.TransformationType(self._type())

    def isIdentity(self):
        return self._type() == 0

    def isAffine(self):
        return self._type() < 16

    def isScaling(self):
        return self._type() >= 2

    def isRotating(self):
        return self._type() >= 4

    def isTranslating(self):
        return self._type() >= 1

    def determinant(self):
        m = self.m
        return m[0] * (m[8] * m[4] - m[7] * m[5]) - m[1] * (m[8] * m[3] - m[6] * m[5]) + m[2] * (m[7] * m[3] - m[6] * m[4])

    def isInvertible(self):
        return not _fuzzy_zero(self.determinant())

    def inverted(self):
        ty = self._type()
        m = self.m
        inv = QTransform()
        if ty == 0:
            pass
        elif ty == 1:
            inv.m[6], inv.m[7] = -m[6], -m[7]
        elif ty == 2:
            if _fuzzy_zero(m[0]) or _fuzzy_zero(m[4]):
                return QTransform(), False
            inv.m[0], inv.m[4] = 1.0 / m[0], 1.0 / m[4]
            inv.m[6], inv.m[7] = -m[6] * inv.m[0], -m[7] * inv.m[4]
        elif ty < 16:
            det = m[0] * m[4] - m[1] * m[3]
            if _fuzzy_zero(det):
                return QTransform(), False
            d = 1.0 / det
            inv.m = [m[4] * d, -m[1] * d, 0.0, -m[3] * d, m[0] * d, 0.0,
                     (m[3] * m[7] - m[4] * m[6]) * d, (m[1] * m[6] - m[0] * m[7]) * d, 1.0]
        else:
            det = self.determinant()
            if _fuzzy_zero(det):
                return QTransform(), False
            inv.m = [v / det for v in self.adjoint().m]
        inv._ty, inv._dirty = self._ty, self._dirty
        return inv, True

    def transposed(self):
        m = self.m
        return QTransform(m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8])

    def adjoint(self):
        m = self.m
        return QTransform(
            m[4] * m[8] - m[5] * m[7], m[2] * m[7] - m[1] * m[8], m[1] * m[5] - m[2] * m[4],
            m[5] * m[6] - m[3] * m[8], m[0] * m[8] - m[2] * m[6], m[2] * m[3] - m[0] * m[5],
            m[3] * m[7] - m[4] * m[6], m[1] * m[6] - m[0] * m[7], m[0] * m[4] - m[1] * m[3])

    # --- building
    def _pre(self, t, level):
        self._type()
        self.m = _mat_mul(t, self.m)
        if self._dirty < level:
            self._dirty = level
        return self

    def translate(self, dx, dy):
        if dx == 0 and dy == 0:
            return self
        return self._pre([1.0, 0.0, 0.0, 0.0, 1.0, 0.0, float(dx), float(dy), 1.0], 1)

    def scale(self, sx, sy):
        if sx == 1 and sy == 1:
            return self
        return self._pre([float(sx), 0.0, 0.0, 0.0, float(sy), 0.0, 0.0, 0.0, 1.0], 2)

    def shear(self, sh, sv):
        if sh == 0 and sv == 0:
            return self
        return self._pre([1.0, float(sv), 0.0, float(sh), 1.0, 0.0, 0.0, 0.0, 1.0], 8)

    def rotate(self, a, axis=None):
        if a == 0:
            return self
        if axis is not None and int(axis) != 2:
            return self._rotate3(a, int(axis))
        sina = cosa = 0.0
        if a == 90.0 or a == -270.0:
            sina = 1.0
        elif a == 270.0 or a == -90.0:
            sina = -1.0
        elif a == 180.0:
            cosa = -1.0
        else:
            b = math.radians(a)
            sina, cosa = math.sin(b), math.cos(b)
        return self._pre([cosa, sina, 0.0, -sina, cosa, 0.0, 0.0, 0.0, 1.0], 4)

    def _rotate3(self, a, axis):
        # A rotation about the x or y axis is a projection of the plane (QTransform keeps m13 / m23).
        b = math.radians(a)
        s, c = math.sin(b), math.cos(b)
        if axis == 0:
            t = [1.0, 0.0, 0.0, 0.0, c, -s * 0.0, 0.0, 0.0, 1.0]
            t[4] = c
            t[5] = -s / 1024.0
            return self._pre(t, 16)
        t = [c, 0.0, -s / 1024.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
        return self._pre(t, 16)

    def rotateRadians(self, a, axis=None):
        return self.rotate(math.degrees(a), axis)

    @staticmethod
    def fromTranslate(dx, dy):
        return QTransform().translate(dx, dy)

    @staticmethod
    def fromScale(sx, sy):
        return QTransform().scale(sx, sy)

    # --- products
    def __mul__(self, o):
        if isinstance(o, QTransform):
            other_type = o._type()
            if other_type == 0:
                return QTransform(self)
            this_type = self._type()
            if this_type == 0:
                return QTransform(o)
            t = QTransform()
            t.m = _mat_mul(self.m, o.m)
            t._ty = t._dirty = max(this_type, other_type)
            return t
        t = QTransform(self)
        t.m = [v * o for v in t.m]
        t._dirty = 16
        return t

    def __imul__(self, o):
        r = self * o
        self.m, self._ty, self._dirty = r.m, r._ty, r._dirty
        return self

    def __truediv__(self, c):
        t = QTransform(self)
        t.m = [v / c for v in t.m]
        return t

    def __add__(self, c):
        t = QTransform(self)
        t.m = [v + c for v in t.m]
        return t

    def __sub__(self, c):
        t = QTransform(self)
        t.m = [v - c for v in t.m]
        return t

    def __eq__(self, o):
        if not isinstance(o, QTransform):
            return False
        return all(_fuzzy_zero(a - b) for a, b in zip(self.m, o.m))

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(tuple(self.m))

    # --- mapping
    def _pt(self, x, y):
        m = self.m
        nx = m[0] * x + m[3] * y + m[6]
        ny = m[1] * x + m[4] * y + m[7]
        if m[2] != 0.0 or m[5] != 0.0 or m[8] != 1.0:
            w = m[2] * x + m[5] * y + m[8]
            if w < 1e-5:
                return 0.0, 0.0
            nx /= w
            ny /= w
        return nx, ny

    def map(self, *args):
        a = args[0]
        if len(args) == 2:
            return self._pt(float(args[0]), float(args[1]))
        if isinstance(a, QPointF):
            return QPointF(*self._pt(a.xp, a.yp))
        if isinstance(a, QPoint):
            x, y = self._pt(float(a.xp), float(a.yp))
            return QPoint(_round(x), _round(y))
        if isinstance(a, QLineF):
            return QLineF(QPointF(*self._pt(a.pt1.xp, a.pt1.yp)), QPointF(*self._pt(a.pt2.xp, a.pt2.yp)))
        if isinstance(a, QLine):
            return QLine(self.map(a.pt1), self.map(a.pt2))
        if isinstance(a, QRectF):
            return self.map(QPolygonF(a))
        if isinstance(a, QRect):
            return self.map(QPolygon(a))
        if isinstance(a, QPolygonF):
            return QPolygonF([QPointF(*self._pt(p.xp, p.yp)) for p in a])
        if isinstance(a, QPolygon):
            return QPolygon([self.map(p) for p in a])
        mapped = getattr(a, "_transformed", None)
        if mapped is not None:
            return mapped(self)
        raise TypeError(f"QTransform.map does not take {type(a).__name__}")

    def mapRect(self, r):
        if isinstance(r, QRect):
            if self._type() < 4:
                m = self.m
                x = m[0] * r.x1 + m[6]
                y = m[4] * r.y1 + m[7]
                w = m[0] * r.width()
                h = m[4] * r.height()
                if w < 0:
                    w = -w
                    x -= w
                if h < 0:
                    h = -h
                    y -= h
                return QRect(_round(x), _round(y), _round(w), _round(h))
            return self.mapRect(QRectF(r)).toRect()
        if self._type() < 4:
            m = self.m
            x = m[0] * r.xp + m[6]
            y = m[4] * r.yp + m[7]
            w = m[0] * r.w
            h = m[4] * r.h
            if w < 0:
                w = -w
                x -= w
            if h < 0:
                h = -h
                y -= h
            return QRectF(x, y, w, h)
        pts = [self._pt(x, y) for x, y in ((r.xp, r.yp), (r.xp + r.w, r.yp), (r.xp + r.w, r.yp + r.h), (r.xp, r.yp + r.h))]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def mapToPolygon(self, r):
        if self._type() < 4:
            m = self.m
            x0 = m[0] * r.x1 + m[6]
            y0 = m[4] * r.y1 + m[7]
            w = m[0] * r.width()
            h = m[4] * r.height()
            if w < 0:
                w = -w
                x0 -= w
            if h < 0:
                h = -h
                y0 -= h
            pts = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]
        else:
            right, bottom = r.x1 + r.width(), r.y1 + r.height()
            pts = [self._pt(float(x), float(y)) for x, y in ((r.x1, r.y1), (right, r.y1), (right, bottom), (r.x1, bottom))]
        return QPolygon([QPoint(_round(x), _round(y)) for x, y in pts])

    def toAffine(self):
        return self

    def __reduce__(self):
        return QTransform, tuple(self.m)


# ------------------------------------------------------------------------------------------------ polygons

def _crossing(p1x, p1y, p2x, p2y, px, py, winding):
    """The scanline rule Qt uses to count the winding number of a point against one edge."""
    if abs(p1y - p2y) * 1000000000000.0 <= min(abs(p1y), abs(p2y)):
        return winding
    d = 1
    if p2y < p1y:
        p1x, p2x, p1y, p2y = p2x, p1x, p2y, p1y
        d = -1
    if p1y <= py < p2y:
        x = p1x + ((p2x - p1x) / (p2y - p1y)) * (py - p1y)
        if x <= px:
            winding += d
    return winding


class _PolygonBase(list):
    """A polygon is a list of points with the Qt names on top."""

    _point = None

    def __init__(self, points=None):
        super().__init__()
        if points is None:
            return
        if isinstance(points, (QRect, QRectF)):
            cls = self._point
            r = points
            if cls is QPointF:
                r = QRectF(r)
                self.extend([r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft(), r.topLeft()])
            else:
                r = QRect(r)
                x, y, w, h = r.x(), r.y(), r.width(), r.height()
                self.extend([QPoint(x, y), QPoint(x + w, y), QPoint(x + w, y + h), QPoint(x, y + h)])
            return
        self.extend(self._point(p) for p in points)

    def __repr__(self):
        inner = ", ".join(f"{type(p).__name__}({p.x():g},{p.y():g})" for p in self)
        return f"PySide6.QtGui.{type(self).__name__}({inner})"

    def __copy__(self):
        return type(self)(self)

    def __getitem__(self, i):
        v = super().__getitem__(i)
        if isinstance(i, slice):
            return type(self)(v)
        return v

    def __add__(self, other):
        # PySide gives a plain list for this sum.
        r = list(self)
        if isinstance(other, (QPoint, QPointF)):
            r.append(self._point(other))
        else:
            r.extend(self._point(p) for p in other)
        return r

    def __iadd__(self, other):
        if isinstance(other, (QPoint, QPointF)):
            self.append(other)
        else:
            self.extend(other)
        return self

    def __lshift__(self, p):
        if isinstance(p, (QPoint, QPointF)):
            self.append(p)
        else:
            self.extend(p)
        return self

    def append(self, p):
        if isinstance(p, (QPoint, QPointF)):
            super().append(self._point(p))
        else:
            super().extend(self._point(q) for q in p)

    def extend(self, ps):
        for p in ps:
            super().append(self._point(p))

    def prepend(self, p):
        super().insert(0, self._point(p))

    def insert(self, i, p):
        super().insert(i, self._point(p))

    def replace(self, i, p):
        super().__setitem__(i, self._point(p))

    def remove(self, i, count=1):
        del self[i:i + count]

    def at(self, i):
        return super().__getitem__(i)

    def value(self, i, default=None):
        if 0 <= i < len(self):
            return super().__getitem__(i)
        return default if default is not None else self._point()

    def size(self):
        return len(self)

    def count(self, *args):
        return len(self) if not args else super().count(args[0])

    def isEmpty(self):
        return len(self) == 0

    def clear(self):
        del self[:]

    def resize(self, n):
        if n < len(self):
            del self[n:]
        else:
            super().extend(self._point() for _ in range(n - len(self)))

    def reserve(self, n):
        pass

    def fill(self, p, size=-1):
        n = len(self) if size < 0 else size
        del self[:]
        super().extend(self._point(p) for _ in range(n))

    def first(self):
        return super().__getitem__(0)

    def last(self):
        return super().__getitem__(-1)

    def isClosed(self):
        return len(self) > 0 and super().__getitem__(0) == super().__getitem__(len(self) - 1)

    def contains(self, p):
        return p in self

    def __eq__(self, o):
        return isinstance(o, list) and len(self) == len(o) and all(a == b for a, b in zip(self, o))

    def __ne__(self, o):
        return not self.__eq__(o)

    __hash__ = None

    def __reduce__(self):
        return type(self), (list(self),)


class QPolygonF(_PolygonBase):
    _point = QPointF

    def boundingRect(self):
        if not self:
            return QRectF()
        xs = [p.xp for p in self]
        ys = [p.yp for p in self]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def translate(self, *args):
        d = args[0] if len(args) == 1 else QPointF(*args)
        for i, p in enumerate(self):
            list.__setitem__(self, i, p + d)

    def translated(self, *args):
        r = QPolygonF(self)
        r.translate(*args)
        return r

    def containsPoint(self, pt, fill_rule):
        if not self:
            return False
        winding = 0
        first = list.__getitem__(self, 0)
        last = first
        for p in list.__getitem__(self, slice(1, None)):
            winding = _crossing(last.xp, last.yp, p.xp, p.yp, pt.x(), pt.y(), winding)
            last = p
        if last != first:
            winding = _crossing(last.xp, last.yp, first.xp, first.yp, pt.x(), pt.y(), winding)
        return winding != 0 if int(fill_rule) == 1 else winding % 2 != 0

    def toPolygon(self):
        return QPolygon([p.toPoint() for p in self])

    def toList(self):
        return list(self)


class QPolygon(_PolygonBase):
    _point = QPoint

    def boundingRect(self):
        if not self:
            return QRect()
        xs = [p.xp for p in self]
        ys = [p.yp for p in self]
        return QRect(QPoint(min(xs), min(ys)), QPoint(max(xs), max(ys)))

    def translate(self, *args):
        d = args[0] if len(args) == 1 else QPoint(*args)
        for i, p in enumerate(self):
            list.__setitem__(self, i, p + d)

    def translated(self, *args):
        r = QPolygon(self)
        r.translate(*args)
        return r

    def containsPoint(self, pt, fill_rule):
        return QPolygonF([QPointF(p) for p in self]).containsPoint(QPointF(pt), fill_rule)

    def toPolygonF(self):
        return QPolygonF([QPointF(p) for p in self])
