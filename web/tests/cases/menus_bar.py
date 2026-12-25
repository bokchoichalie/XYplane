from PySide6.QtWidgets import QHBoxLayout, QMenuBar, QWidget

SIZE = (900, 30)
NAMES = ("File", "Data", "Plot", "Analyze", "Statistics", "DOE", "Reliability", "Help")


def build():
    row = QWidget()
    row.setObjectName("MenuRow")
    row.setFixedHeight(30)
    layout = QHBoxLayout(row)
    layout.setContentsMargins(8, 0, 8, 0)
    layout.setSpacing(0)
    bar = QMenuBar()
    bar.setNativeMenuBar(False)
    for name in NAMES:
        bar.addMenu(name)
    layout.addWidget(bar)
    layout.addStretch(1)
    return row
