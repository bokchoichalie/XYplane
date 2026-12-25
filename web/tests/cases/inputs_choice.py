from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFontComboBox, QFormLayout, QSpinBox, QVBoxLayout,
                               QWidget)

SIZE = (420, 460)


def build():
    window = QWidget()
    window.setObjectName("top")
    outer = QVBoxLayout(window)
    form = QFormLayout()
    outer.addLayout(form)

    empty = QComboBox()
    empty.setObjectName("empty")
    form.addRow("Empty", empty)

    plain = QComboBox()
    plain.setObjectName("plain")
    plain.addItems(["One", "Two", "Three"])
    form.addRow("Items", plain)

    mixed = QComboBox()
    mixed.setObjectName("mixed")
    mixed.addItem("Sans-serif")
    mixed.addItem("Monospace", "mono")
    form.addRow("Mixed", mixed)

    fixed = QComboBox()
    fixed.setObjectName("fixed")
    fixed.addItems(["Linear", "Logarithmic"])
    fixed.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    fixed.setMinimumContentsLength(8)
    form.addRow("Contents", fixed)

    kit = QComboBox()
    kit.setObjectName("KitDropdown")
    kit.addItems(["Left", "Center", "Right"])
    kit.setFixedHeight(26)
    kit.setStyleSheet("""
QComboBox#KitDropdown { height: 26px; padding: 0 22px 0 8px; border: 1px solid #b6c4d8; border-radius: 4px;
    background: #ffffff; color: #12263f; }
QComboBox#KitDropdown::drop-down { border: 0; width: 18px; subcontrol-origin: padding; subcontrol-position: right; }
QComboBox#KitDropdown::down-arrow { image: none; width: 0; height: 0; }
""")
    form.addRow("Kit", kit)

    editable = QComboBox()
    editable.setObjectName("editable")
    editable.setEditable(True)
    editable.addItems(["Alpha", "Beta"])
    form.addRow("Editable", editable)

    spin = QSpinBox()
    spin.setObjectName("spin")
    spin.setRange(1, 2400)
    spin.setSuffix(" dpi")
    spin.setValue(300)
    form.addRow("Spin", spin)

    small = QSpinBox()
    small.setObjectName("small")
    small.setRange(9, 24)
    small.setSuffix(" pt")
    small.setValue(12)
    form.addRow("Points", small)

    wide = QSpinBox()
    wide.setObjectName("wide")
    wide.setRange(0, 10000)
    form.addRow("Wide", wide)

    real = QDoubleSpinBox()
    real.setObjectName("real")
    real.setValue(1.5)
    form.addRow("Double", real)

    arrows = QDoubleSpinBox()
    arrows.setObjectName("arrows")
    arrows.setStyleSheet("QAbstractSpinBox { qproperty-buttonSymbols: UpDownArrows; }")
    form.addRow("Arrows", arrows)

    fonts = QFontComboBox()
    fonts.setObjectName("fonts")
    form.addRow("Fonts", fonts)
    outer.addStretch()
    return window
