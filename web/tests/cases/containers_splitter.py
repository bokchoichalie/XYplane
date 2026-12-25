from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QSplitter, QWidget

SIZE = (640, 520)


class Box(QWidget):
    def __init__(self, name, hint, least=None):
        super().__init__()
        self.setObjectName(name)
        self._hint = hint
        self._least = least

    def sizeHint(self):
        return QSize(*self._hint)

    def minimumSizeHint(self):
        return QSize(*self._least) if self._least else QSize(-1, -1)


def split(name, orient, hints, parent, geom, stretch=None, sizes=None, hw=None):
    sp = QSplitter(orient, parent)
    sp.setObjectName(name)
    if hw is not None:
        sp.setHandleWidth(hw)
    for i, hint in enumerate(hints):
        sp.addWidget(Box("%s%d" % (name, i), hint[0], hint[1] if len(hint) > 1 else None))
    for i, s in enumerate(stretch or ()):
        sp.setStretchFactor(i, s)
    if sizes:
        sp.setSizes(sizes)
    sp.setGeometry(*geom)
    return sp


def build():
    host = QWidget()
    host.setObjectName("top")
    three = [((100, 50),), ((200, 50),), ((100, 50),)]
    split("MainSplit", Qt.Horizontal, three, host, (10, 10, 600, 100))
    split("plain", Qt.Horizontal, three, host, (10, 120, 600, 100), stretch=(0, 1, 0))
    split("sized", Qt.Horizontal, three, host, (10, 230, 300, 100), stretch=(0, 1, 0), sizes=[232, 100, 280])
    split("RightSplit", Qt.Vertical, [((100, 50), (10, 20)), ((100, 80), (10, 30))], host, (320, 230, 120, 200),
          stretch=(0, 1), hw=1)
    split("thick", Qt.Vertical, [((100, 50),), ((100, 80),), ((100, 80),)], host, (450, 230, 120, 280), hw=9)
    return host
