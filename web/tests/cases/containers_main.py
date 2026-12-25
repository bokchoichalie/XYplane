from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QMainWindow, QSizePolicy, QStatusBar, QToolBar, QWidget

SIZE = (640, 420)


class Box(QWidget):
    def __init__(self, name, hint=(80, 30), least=None, policy=None):
        super().__init__()
        self.setObjectName(name)
        self._hint, self._least = hint, least
        if policy is not None:
            self.setSizePolicy(*policy)

    def sizeHint(self):
        return QSize(*self._hint)

    def minimumSizeHint(self):
        return QSize(*self._least) if self._least else super().minimumSizeHint()


def build():
    window = QMainWindow()
    window.setObjectName("main")
    window.setMenuWidget(Box("menurow", (200, 36), (100, 36), (QSizePolicy.Expanding, QSizePolicy.Fixed)))
    tools = QToolBar("Tools")
    tools.setObjectName("Tools")
    tools.setMovable(False)
    tools.setFloatable(False)
    tools.setIconSize(QSize(24, 24))
    tools.setFixedHeight(44)
    tools.setContentsMargins(8, 0, 8, 1)
    window.addToolBar(Qt.TopToolBarArea, tools)
    tools.addWidget(Box("t1", (60, 28)))
    tools.addWidget(Box("t2", (40, 28)))
    tools.addSeparator()
    tools.addWidget(Box("t3", (90, 28)))
    window.setCentralWidget(Box("center", (300, 200), (50, 50)))
    bar = QStatusBar()
    bar.setSizeGripEnabled(False)
    bar.setFixedHeight(26)
    window.setStatusBar(bar)
    bar.addWidget(Box("s1", (70, 18)))
    bar.addWidget(Box("s2", (50, 18)), 1)
    bar.addPermanentWidget(Box("p1", (60, 18)))
    return window
