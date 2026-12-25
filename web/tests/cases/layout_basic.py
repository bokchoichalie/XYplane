from PySide6.QtCore import QSize
from PySide6.QtWidgets import QFormLayout, QGridLayout, QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

SIZE = (560, 420)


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
    window = QWidget()
    window.setObjectName("top")
    outer = QVBoxLayout(window)

    row = QHBoxLayout()
    row.addWidget(Box("a"))
    row.addWidget(Box("b", (120, 24), (40, 10)), 1)
    row.addStretch()
    row.addWidget(Box("c", (60, 40), policy=(QSizePolicy.Fixed, QSizePolicy.Fixed)))
    outer.addLayout(row)

    grid = QGridLayout()
    grid.addWidget(Box("g00"), 0, 0)
    grid.addWidget(Box("g01", (50, 20), policy=(QSizePolicy.Expanding, QSizePolicy.Preferred)), 0, 1)
    grid.addWidget(Box("g02"), 0, 2)
    grid.addWidget(Box("span", (200, 26)), 1, 0, 1, 3)
    grid.addWidget(Box("g20", (40, 60), policy=(QSizePolicy.Minimum, QSizePolicy.Expanding)), 2, 0)
    grid.addWidget(Box("g21"), 2, 1, 1, 2)
    grid.setColumnStretch(1, 2)
    grid.setColumnStretch(2, 1)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(4)
    outer.addLayout(grid, 1)

    panel = QWidget()
    panel.setObjectName("panel")
    form = QFormLayout(panel)
    form.addRow(Box("label1", (70, 20)), Box("field1", (140, 24)))
    form.addRow(Box("label2", (40, 20)), Box("field2", (90, 24), policy=(QSizePolicy.Fixed, QSizePolicy.Fixed)))
    form.addRow(Box("wide", (220, 22)))
    outer.addWidget(panel)
    return window
