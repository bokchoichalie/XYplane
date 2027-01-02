"""The eyedropper: a click anywhere on the screen, also in other programs, picks the color there.

`start(slot)` takes a picture of every screen and covers the screen with it, so the click reaches no other program.
A magnifier follows the pointer. A click calls `slot` with '#RRGGBB'; Esc or a right click picks nothing."""

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QApplication, QToolTip, QWidget

from xyplane.ui import theme

CELLS = 11
CELL = 11
LABEL = 24
POINTER_GAP = 18
# A menu that closes fades out first. It must not be in the picture.
SETTLE_MS = 60
POPUP_SETTLE_MS = 300

_running = None


def available():
    return True


def start(slot):
    global _running
    if _running is not None:
        return
    _running = _Eyedropper()
    _running.picked.connect(slot)
    QToolTip.hideText()
    popup = QApplication.activePopupWidget()
    if popup is not None:
        popup.close()
    QTimer.singleShot(SETTLE_MS if popup is None else POPUP_SETTLE_MS, _running.show)


class _Eyedropper(QObject):
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.covers = []

    def show(self):
        # Every picture is taken before the first cover appears.
        shots = [(screen, screen.grabWindow(0)) for screen in QGuiApplication.screens()]
        self.covers = [ScreenCover(shot.toImage(), screen.geometry()) for screen, shot in shots if not shot.isNull()]
        if not self.covers:
            self.finish("")
            return
        pointer = QCursor.pos()
        for cover in self.covers:
            cover.done.connect(self.finish)
            cover.show()
            if cover.geometry().contains(pointer):
                cover.point_at(QPointF(cover.mapFromGlobal(pointer)))
        # The cover with the keyboard gets Esc.
        active = next((c for c in self.covers if c.geometry().contains(pointer)), self.covers[0])
        active.raise_()
        active.activateWindow()
        active.setFocus()

    def finish(self, color):
        global _running
        for cover in self.covers:
            cover.close()
            cover.deleteLater()
        self.covers = []
        _running = None
        if color:
            self.picked.emit(color)
        self.deleteLater()


class ScreenCover(QWidget):
    """The picture of one screen in its place, with the magnifier. `done` sends the color, or "" for none."""

    done = Signal(str)

    def __init__(self, image, geometry):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self._image = image
        self._at = None
        self.setGeometry(geometry)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setAccessibleName("Pick a color from the screen")

    def _pixel(self, pos):
        # The picture has more pixels than the widget on a scaled display.
        return (int(pos.x() * self._image.width() / max(self.width(), 1)),
                int(pos.y() * self._image.height() / max(self.height(), 1)))

    def _color(self, x, y):
        return self._image.pixelColor(x, y) if self._image.valid(x, y) else None

    def color_at(self, pos):
        color = self._color(*self._pixel(pos))
        return color.name().upper() if color is not None else ""

    def point_at(self, pos):
        self._at = QPointF(pos)
        self.update()

    def lens_rect(self):
        """The magnifier beside the pointer, on the side that has room."""
        size = CELLS * CELL
        x, y = self._at.x() + POINTER_GAP, self._at.y() + POINTER_GAP
        if x + size > self.width():
            x = self._at.x() - POINTER_GAP - size
        if y + size + LABEL > self.height():
            y = self._at.y() - POINTER_GAP - size - LABEL
        return QRectF(round(x), round(y), size, size)

    def mouseMoveEvent(self, event):
        self.point_at(event.position())

    def leaveEvent(self, event):
        self._at = None
        self.update()

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        # On the release, so that no other program gets it after the cover is gone.
        if event.button() == Qt.LeftButton:
            self.done.emit(self.color_at(event.position()))
        elif event.button() == Qt.RightButton:
            self.done.emit("")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.done.emit("")

    def paintEvent(self, event):
        p = QPainter(self)
        p.drawImage(QRectF(self.rect()), self._image)
        if self._at is None:
            return
        lens = self.lens_rect()
        px, py = self._pixel(self._at)
        half = CELLS // 2
        for row in range(CELLS):
            for col in range(CELLS):
                color = self._color(px + col - half, py + row - half) or QColor(theme.INK)
                p.fillRect(QRectF(lens.x() + col * CELL, lens.y() + row * CELL, CELL, CELL), color)
        label = QRectF(lens.x(), lens.bottom(), lens.width(), LABEL)
        p.fillRect(label, QColor(theme.WORK))
        p.setPen(QColor(theme.INK))
        p.setFont(self.font())
        p.drawText(label, Qt.AlignCenter, self.color_at(self._at))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.INK), 1))
        p.drawRect(lens.united(label).adjusted(-0.5, -0.5, 0.5, 0.5))
        middle = QRectF(lens.x() + half * CELL, lens.y() + half * CELL, CELL, CELL)
        p.setPen(QPen(QColor("#FFFFFF"), 1))
        p.drawRect(middle.adjusted(-1.5, -1.5, 1.5, 1.5))
        p.setPen(QPen(QColor(theme.INK), 1))
        p.drawRect(middle.adjusted(-0.5, -0.5, 0.5, 0.5))
