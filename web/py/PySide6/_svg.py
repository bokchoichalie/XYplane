"""QtSvg: the SVG file as a paint device. The page writes the document from the display list (_export.py)."""

from ._base import QtBase
from ._geom import QRect, QRectF, QSize

__all__ = ["QSvgGenerator"]


class QSvgGenerator(QtBase):
    def __init__(self, *args):
        self._path = ""
        self._device = None
        self._ops = []
        self._size = QSize(0, 0)
        self._view = None
        self._dpi = 96
        self._title = ""
        self._description = ""

    def _paint_ops(self):
        return self._ops

    def fileName(self):
        return self._path

    def setFileName(self, path):
        self._path = str(path)

    def outputDevice(self):
        return self._device

    def setOutputDevice(self, device):
        self._device = device

    def size(self):
        return QSize(self._size)

    def setSize(self, size):
        self._size = QSize(size)

    def viewBox(self):
        return self.viewBoxF().toRect()

    def viewBoxF(self):
        if self._view is not None:
            return QRectF(self._view)
        return QRectF(0, 0, self._size.width(), self._size.height())

    def setViewBox(self, rect):
        self._view = QRectF(rect) if not isinstance(rect, QRect) else QRectF(rect.x(), rect.y(), rect.width(),
                                                                             rect.height())

    def resolution(self):
        return self._dpi

    def setResolution(self, dpi):
        self._dpi = int(dpi)

    def title(self):
        return self._title

    def setTitle(self, title):
        self._title = str(title)

    def description(self):
        return self._description

    def setDescription(self, text):
        self._description = str(text)

    def width(self):
        return self._size.width()

    def height(self):
        return self._size.height()

    def logicalDpiX(self):
        return self._dpi

    logicalDpiY = physicalDpiX = physicalDpiY = logicalDpiX

    def devicePixelRatio(self):
        return 1.0

    devicePixelRatioF = devicePixelRatio

    def _painter_ended(self):
        from . import _export
        view = self.viewBoxF()
        text = _export.svg_text(self._ops, view.width(), view.height(), self._title)
        if self._device is not None:
            self._device.write(text.encode("utf-8"))
            return
        with open(self._path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
