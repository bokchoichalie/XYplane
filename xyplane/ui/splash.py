import ctypes
import sys

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from xyplane import __version__
from xyplane.ui import theme

CARD_W, CARD_H = 600, 320
# The window is larger than the card so the two-layer shadow has room to fade out.
MARGIN_X, MARGIN_TOP, MARGIN_BOTTOM = 36, 20, 56
CARD_RADIUS = 10
TEXT_LEFT = 330
ART_SIZE = 380
ART_OFFSET = (-28, -25)

APPEAR_MS = 300
DRAW_DELAY_MS = 120
DRAW_MS = 900
PLANE_MS = 450
SHEEN_MS = 1600
BAR_MS = 250

# Curve from DESIGN.md, in the 1024 icon space: rises, peaks, dips, rises again.
CURVE_PATH = "M 238 784 C 262 624, 330 464, 380 464 C 425 464, 475 624, 520 624 C 575 624, 648 468, 676 415"
CURVE_SAMPLES = 240
PLANE_ORIGIN = QPointF(686, 396)
PLANE_ANGLE = -8.5

_PLANE_PARTS = (
    ([(834, 196), (606, 294), (676, 326)], ("grad", (610, 295, 835, 195), "#22E8D8", "#0AB8C4")),
    ([(834, 196), (676, 326), (686, 396), (714, 346)], ("grad", (675, 325, 835, 195), "#0B7891", "#0992AA")),
    ([(686, 396), (714, 346), (734, 358)], ("solid", "#C94B12")),
    ([(834, 196), (714, 346), (782, 386)], ("grad", (710, 360, 835, 195), "#FF6817", "#FF9E33")),
)


def animations_enabled():
    """False when the user turned off Windows client-area animations."""
    if sys.platform != "win32":
        return True
    SPI_GETCLIENTAREAANIMATION = 0x1042
    flag = ctypes.c_int(1)
    try:
        ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(flag), 0)
    except (AttributeError, OSError):
        return True
    return bool(flag.value) if ok else True


def _bezier(x1, y1, x2, y2):
    curve = QEasingCurve(QEasingCurve.BezierSpline)
    curve.addCubicBezierSegment(QPointF(x1, y1), QPointF(x2, y2), QPointF(1, 1))
    return curve


def _anim(parent, duration, easing, on_value):
    anim = QVariantAnimation(parent)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setDuration(duration)
    anim.setEasingCurve(easing)
    anim.valueChanged.connect(on_value)
    return anim


def _rgba(hex_color, alpha):
    color = QColor(hex_color)
    color.setAlphaF(alpha)
    return color


def _curve_points():
    path = QPainterPath()
    path.moveTo(238, 784)
    path.cubicTo(262, 624, 330, 464, 380, 464)
    path.cubicTo(425, 464, 475, 624, 520, 624)
    path.cubicTo(575, 624, 648, 468, 676, 415)
    return [path.pointAtPercent(i / CURVE_SAMPLES) for i in range(CURVE_SAMPLES + 1)]


class SplashScreen(QWidget):
    """Frameless start window painted with QPainter. The caller reports progress with set_step()."""

    closed = Signal()

    def __init__(self, animate=None):
        super().__init__(None, Qt.SplashScreen | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(CARD_W + 2 * MARGIN_X, CARD_H + MARGIN_TOP + MARGIN_BOTTOM)
        self.setWindowTitle(theme.APP_NAME)

        self._animate = animations_enabled() if animate is None else animate
        self._step = ""
        self._percent = 0
        self._shown_percent = 0.0
        self._error = None
        self._details = ""
        self._copied = False
        self._appear = 1.0
        self._draw = 1.0
        self._plane = 1.0
        self._sheen = 0.0
        self._started = False
        self._curve = _curve_points()
        self._shadow = None

        self._appear_anim = _anim(self, APPEAR_MS, _bezier(0.2, 0.8, 0.2, 1.0), self._set_appear)
        self._draw_anim = _anim(self, DRAW_MS, _bezier(0.4, 0.0, 0.2, 1.0), self._set_draw)
        self._plane_anim = _anim(self, PLANE_MS, _bezier(0.2, 0.8, 0.2, 1.0), self._set_plane)
        self._sheen_anim = _anim(self, SHEEN_MS, QEasingCurve(QEasingCurve.InOutQuad), self._set_sheen)
        self._sheen_anim.setLoopCount(-1)
        self._bar_anim = QVariantAnimation(self)
        self._bar_anim.setDuration(BAR_MS)
        self._bar_anim.valueChanged.connect(self._set_bar)
        self._draw_anim.finished.connect(self._plane_anim.start)

        if self._animate:
            self._appear = self._draw = self._plane = 0.0

        self._copy_button = self._make_button("Copy details", self.copy_details)
        self._close_button = self._make_button("Close", self.close)
        self._layout_error_buttons()
        self._copy_button.hide()
        self._close_button.hide()

    @property
    def step_text(self):
        return self._step

    @property
    def percent(self):
        return self._percent

    @property
    def error_message(self):
        return self._error

    @property
    def animating(self):
        return self._animate

    def set_step(self, text, pct):
        self._step = text
        pct = max(0, min(100, int(round(pct))))
        self._percent = pct
        if self._error is not None:
            self._error = None
            self._copy_button.hide()
            self._close_button.hide()
        if self._animate and self.isVisible():
            self._bar_anim.stop()
            self._bar_anim.setStartValue(self._shown_percent)
            self._bar_anim.setEndValue(float(pct))
            self._bar_anim.start()
        else:
            self._shown_percent = float(pct)
        self.update()
        if self.isVisible():
            self.repaint()

    def show_error(self, message, details=""):
        self._error = message
        self._details = details
        self._copied = False
        self._copy_button.setText("Copy details")
        self._copy_button.show()
        self._close_button.show()
        self._bar_anim.stop()
        if not self.isVisible():
            self.show()
        self.update()

    def copy_details(self):
        QApplication.clipboard().setText(self._details or self._error or "")
        self._copied = True
        self._copy_button.setText("Copied")

    def finish(self, window=None):
        self.close()
        if window is not None:
            window.raise_()
            window.activateWindow()

    def _make_button(self, text, slot):
        button = QPushButton(text, self)
        button.setCursor(Qt.ArrowCursor)
        button.setFocusPolicy(Qt.NoFocus)
        button.setFixedHeight(26)
        button.setStyleSheet(
            f"QPushButton {{ padding: 0 10px; border: 1px solid {theme.LINE2}; border-radius: 4px;"
            f" background: #FFFFFF; color: {theme.INK}; }}"
            f"QPushButton:hover {{ background: {theme.PANEL}; border-color: {theme.ACCENT}; }}"
        )
        button.clicked.connect(slot)
        return button

    def _card(self):
        return QRectF(MARGIN_X, MARGIN_TOP, CARD_W, CARD_H)

    def _layout_error_buttons(self):
        card = self._card()
        self._copy_button.adjustSize()
        self._close_button.adjustSize()
        x = card.x() + TEXT_LEFT
        y = card.y() + 243
        self._copy_button.move(int(x), int(y))
        self._close_button.move(int(x + self._copy_button.width() + 6), int(y))

    def _set_appear(self, v):
        self._appear = v
        self.update()

    def _set_draw(self, v):
        self._draw = v
        self.update()

    def _set_plane(self, v):
        self._plane = v
        self.update()

    def _set_sheen(self, v):
        self._sheen = v
        self.update()

    def _set_bar(self, v):
        self._shown_percent = float(v)
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        if self._started:
            return
        self._started = True
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            card_center = self._card().center()
            center = screen.availableGeometry().center()
            self.move(int(center.x() - card_center.x()), int(center.y() - card_center.y()))
        if self._animate:
            self._appear_anim.start()
            QTimer.singleShot(DRAW_DELAY_MS, self._draw_anim.start)
            self._sheen_anim.start()

    def closeEvent(self, event):
        for anim in (self._appear_anim, self._draw_anim, self._plane_anim, self._sheen_anim, self._bar_anim):
            anim.stop()
        super().closeEvent(event)
        self.closed.emit()

    def mousePressEvent(self, event):
        # Loading goes on; only the window goes away. An error stays until the user closes it.
        if self._error is None:
            self.hide()

    def _shadow_pixmap(self):
        ratio = self.devicePixelRatioF()
        if self._shadow is not None and self._shadow.devicePixelRatio() == ratio:
            return self._shadow
        image = QImage(int(self.width() * ratio), int(self.height() * ratio), QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(ratio)
        image.fill(Qt.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        card = self._card()
        # Stacked translucent rounded rectangles stand in for a Gaussian blur.
        for dy, spread, layers, total in ((18, 24, 24, 0.30), (1, 1, 2, 0.10)):
            alpha = 1 - (1 - total) ** (1 / layers)
            for i in range(layers):
                grow = -spread + 2 * spread * i / max(layers - 1, 1)
                p.setBrush(_rgba("#0B2242", alpha))
                rect = card.translated(0, dy).adjusted(-grow, -grow, grow, grow)
                p.drawRoundedRect(rect, CARD_RADIUS + max(grow, 0), CARD_RADIUS + max(grow, 0))
        p.end()
        self._shadow = QPixmap.fromImage(image)
        return self._shadow

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        card = self._card()

        p.setOpacity(self._appear)
        p.translate(0, (1 - self._appear) * 6)
        scale = 0.985 + 0.015 * self._appear
        c = card.center()
        p.translate(c)
        p.scale(scale, scale)
        p.translate(-c)

        p.drawPixmap(0, 0, self._shadow_pixmap())

        clip = QPainterPath()
        clip.addRoundedRect(card, CARD_RADIUS, CARD_RADIUS)
        p.save()
        p.setClipPath(clip)
        self._paint_background(p, card)
        self._paint_art(p, card)
        self._paint_divider(p, card)
        self._paint_text(p, card)
        p.restore()

        p.setPen(QPen(QColor(theme.LINE2), 1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), CARD_RADIUS, CARD_RADIUS)

    def _paint_background(self, p, card):
        p.fillRect(card, QColor("#FFFFFF"))
        for center, radius, color in (
            (card.bottomLeft(), 340, "#0AB8C4"),
            (card.topLeft(), 272, "#22E8D8"),
        ):
            alpha = 0.22 if color == "#0AB8C4" else 0.14
            grad = QRadialGradient(center, radius)
            grad.setColorAt(0, _rgba(color, alpha))
            grad.setColorAt(1, _rgba(color, 0))
            p.fillRect(card, QBrush(grad))
        p.setPen(QPen(_rgba("#FFFFFF", 0.9), 1))
        p.drawLine(QPointF(card.left() + CARD_RADIUS, card.top() + 0.5), QPointF(card.right() - CARD_RADIUS, card.top() + 0.5))

    def _paint_art(self, p, card):
        p.save()
        p.translate(card.x() + ART_OFFSET[0], card.y() + ART_OFFSET[1])
        s = ART_SIZE / 1024
        p.scale(s, s)

        p.setPen(QPen(_rgba("#94A8BE", 0.28), 3))
        for x in range(296, 729, 72):
            p.drawLine(x, 260, x, 796)
        for y in range(292, 725, 72):
            p.drawLine(224, y, 770, y)

        ink = QColor(theme.INK)
        p.setPen(QPen(ink, 14, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(224, 218), QPointF(224, 796), QPointF(802, 796)]))
        p.setPen(QPen(ink, 8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        for y in range(292, 725, 72):
            p.drawLine(224, y, 246, y)
        for x in range(296, 729, 72):
            p.drawLine(x, 796, x, 774)
        p.setPen(Qt.NoPen)
        p.setBrush(ink)
        p.drawPolygon(QPolygonF([QPointF(224, 172), QPointF(198, 224), QPointF(250, 224)]))
        p.drawPolygon(QPolygonF([QPointF(848, 796), QPointF(796, 770), QPointF(796, 822)]))

        self._paint_curve(p)
        self._paint_plane(p)
        p.restore()

    def _paint_curve(self, p):
        if self._draw <= 0:
            return
        pos = self._draw * CURVE_SAMPLES
        whole = int(pos)
        points = self._curve[: whole + 1]
        if whole < CURVE_SAMPLES:
            a, b = self._curve[whole], self._curve[whole + 1]
            f = pos - whole
            points = points + [QPointF(a.x() + (b.x() - a.x()) * f, a.y() + (b.y() - a.y()) * f)]
        if len(points) < 2:
            return
        grad = QLinearGradient(230, 785, 675, 365)
        for at, color in ((0, "#14D4C8"), (0.38, "#22D1B8"), (0.68, "#F0922B"), (1, "#FF6D1A")):
            grad.setColorAt(at, QColor(color))
        p.setPen(QPen(QBrush(grad), 22, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF(points))

    def _paint_plane(self, p):
        if self._plane <= 0:
            return
        p.save()
        p.setOpacity(p.opacity() * self._plane)
        p.translate(-8 * (1 - self._plane), 8 * (1 - self._plane))
        p.translate(PLANE_ORIGIN)
        p.rotate(PLANE_ANGLE)
        p.translate(-PLANE_ORIGIN)
        polys = [QPolygonF([QPointF(x, y) for x, y in pts]) for pts, _ in _PLANE_PARTS]

        # Soft drop shadow: a few offset, widening, faint copies.
        p.setBrush(Qt.NoBrush)
        for width in (24, 16, 8):
            p.setPen(QPen(_rgba("#0B2242", 0.035), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            for poly in polys:
                p.drawPolygon(poly.translated(0, 8))

        p.setPen(Qt.NoPen)
        for poly, (_, paint) in zip(polys, _PLANE_PARTS):
            if paint[0] == "solid":
                p.setBrush(QColor(paint[1]))
            else:
                x1, y1, x2, y2 = paint[1]
                grad = QLinearGradient(x1, y1, x2, y2)
                grad.setColorAt(0, QColor(paint[2]))
                grad.setColorAt(1, QColor(paint[3]))
                p.setBrush(QBrush(grad))
            p.drawPolygon(poly)
        p.restore()

    def _paint_divider(self, p, card):
        grad = QLinearGradient(0, card.top() + 32, 0, card.bottom() - 32)
        line = QColor(theme.LINE)
        clear = _rgba(theme.LINE, 0)
        grad.setColorAt(0, clear)
        grad.setColorAt(0.22, line)
        grad.setColorAt(0.78, line)
        grad.setColorAt(1, clear)
        p.fillRect(QRectF(card.left() + 306, card.top() + 32, 1, card.height() - 64), QBrush(grad))

    def _font(self, px, weight=QFont.Normal, spacing=0.0):
        font = QFont()
        font.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Arial"])
        font.setPixelSize(max(1, round(px)))
        font.setWeight(weight)
        if spacing:
            font.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return font

    def _paint_text(self, p, card):
        left = card.left() + TEXT_LEFT
        width = CARD_W - TEXT_LEFT - 32

        self._paint_logo(p, card.left() + TEXT_LEFT - 4, card.top() + 34)

        p.setFont(self._font(12))
        p.setPen(QColor(theme.TEXT2))
        p.drawText(QRectF(left, card.top() + 34 + 69 + 4, width, 16), Qt.AlignLeft | Qt.AlignVCenter, f"Version {__version__}")

        p.setFont(self._font(11))
        p.setPen(QColor(theme.TEXT3))
        p.drawText(QRectF(left, card.top() + 283, width, 15), Qt.AlignLeft | Qt.AlignVCenter, "© 2026 XYplane")

        if self._error is not None:
            p.setFont(self._font(12))
            p.setPen(QColor(theme.ERROR))
            p.drawText(QRectF(left, card.top() + 243 - 8 - 54, width, 54),
                       Qt.AlignLeft | Qt.AlignBottom | Qt.TextWordWrap, self._error)
            return

        row = QRectF(left, card.top() + 241, width, 16)
        p.setFont(self._font(11))
        pct_text = f"{self._percent}%"
        pct_width = QFontMetricsF(p.font()).horizontalAdvance("100%")
        p.setPen(QColor(theme.TEXT3))
        p.drawText(QRectF(row.right() - pct_width, row.top(), pct_width, row.height()), Qt.AlignRight | Qt.AlignVCenter, pct_text)
        p.setFont(self._font(12))
        p.setPen(QColor(theme.TEXT2))
        metrics = QFontMetricsF(p.font())
        label = metrics.elidedText(self._step, Qt.ElideRight, width - pct_width - 8)
        p.drawText(QRectF(row.left(), row.top(), width - pct_width - 8, row.height()), Qt.AlignLeft | Qt.AlignVCenter, label)

        self._paint_bar(p, QRectF(left, card.top() + 265, width, 4))

    def _paint_bar(self, p, bar):
        path = QPainterPath()
        path.addRoundedRect(bar, 2, 2)
        p.save()
        p.setClipPath(path)
        p.fillRect(bar, QColor("#E6EDF4"))
        fill = QRectF(bar.left(), bar.top(), bar.width() * self._shown_percent / 100, bar.height())
        if fill.width() > 0:
            grad = QLinearGradient(fill.left(), 0, fill.right(), 0)
            grad.setColorAt(0, QColor("#14D4C8"))
            grad.setColorAt(1, QColor("#0992AA"))
            p.fillRect(fill, QBrush(grad))
            if self._animate:
                band = fill.width() * 0.4
                x = fill.left() + (-0.4 + 1.4 * self._sheen) * fill.width()
                sheen = QLinearGradient(x, 0, x + band, 0)
                sheen.setColorAt(0, _rgba("#FFFFFF", 0))
                sheen.setColorAt(0.5, _rgba("#FFFFFF", 0.6))
                sheen.setColorAt(1, _rgba("#FFFFFF", 0))
                p.setClipRect(fill, Qt.IntersectClip)
                p.fillRect(QRectF(x, fill.top(), band, fill.height()), QBrush(sheen))
        p.restore()

    def _paint_logo(self, p, x0, y0):
        # Wordmark of branding/svg/xyplane-logo-light.svg: viewBox 330 40 870 240 drawn at 250 px wide.
        s = 250 / 870
        size = 136 * s
        spacing = -2 * s
        x = x0 + (348 - 330) * s
        baseline = y0 + (176 - 40) * s
        xy_font = self._font(size, QFont.ExtraBold, spacing)
        plane_font = self._font(size, QFont.Light, spacing)
        p.setFont(xy_font)
        p.setPen(QColor(theme.INK))
        p.drawText(QPointF(x, baseline), "XY")
        x += QFontMetricsF(xy_font).horizontalAdvance("XY")
        p.setFont(plane_font)
        p.setPen(QColor(theme.TEXT2))
        p.drawText(QPointF(x, baseline), "plane")

        bar = QRectF(x0 + (352 - 330) * s, y0 + (236 - 40) * s, 140 * s, 5 * s)
        grad = QLinearGradient(bar.left(), 0, bar.right(), 0)
        grad.setColorAt(0, QColor("#14D4C8"))
        grad.setColorAt(1, QColor(theme.ORANGE))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(bar, bar.height() / 2, bar.height() / 2)

        p.setFont(self._font(24 * s, QFont.Medium, 2.2 * s))
        p.setPen(QColor(theme.TEXT3))
        p.drawText(QPointF(x0 + (512 - 330) * s, y0 + (247 - 40) * s), "SCIENTIFIC GRAPHING & ANALYSIS")
