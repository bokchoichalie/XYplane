from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QRadioButton, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

SIZE = (720, 560)


def swatch(color, size=16):
    pm = QPixmap(size, size)
    pm.fill(QColor(color))
    return QIcon(pm)


def named(widget, name):
    widget.setObjectName(name)
    return widget


def row(*widgets):
    box = QHBoxLayout()
    for widget in widgets:
        box.addWidget(widget)
    box.addStretch(1)
    return box


def build():
    window = QWidget()
    window.setObjectName("top")
    root = QVBoxLayout(window)
    root.setSpacing(6)

    plain = QPushButton("Plain")
    flat = QPushButton("Flat")
    flat.setFlat(True)
    default = QPushButton("Default")
    default.setDefault(True)
    disabled = QPushButton("Disabled")
    disabled.setEnabled(False)
    checked = QPushButton("Checked")
    checked.setCheckable(True)
    checked.setChecked(True)
    with_icon = QPushButton("With icon")
    with_icon.setIcon(swatch("#0992AA"))
    icon_only = QPushButton()
    icon_only.setIcon(swatch("#FF6D1A"))
    root.addLayout(row(plain, flat, default, disabled, checked, with_icon, icon_only))

    styled = QPushButton("Styled")
    styled.setStyleSheet("QPushButton { border: 1px solid #CBD8E6; border-radius: 4px; padding: 6px 14px;"
                         " background: #FFFFFF; color: #0B2242; font-weight: 600; }")
    topic = QPushButton("Topic")
    topic.setCheckable(True)
    topic.setChecked(True)
    topic.setStyleSheet("QPushButton { border: 1px solid #CBD8E6; border-radius: 4px; padding: 6px 14px;"
                        " background: #FFFFFF; color: #0B2242; font-weight: 600; }"
                        "QPushButton:checked { background: #E3F4F6; border-color: #0992AA; color: #0B2242; }")
    step = QPushButton("Step left")
    step.setStyleSheet("QPushButton { border: 1px solid #CBD8E6; border-radius: 4px; padding: 6px 10px;"
                       " background: #F8FAFD; color: #3B5578; text-align: left; }")
    link = QPushButton("Link style")
    link.setStyleSheet("QPushButton { border: 0; padding: 0; text-align: left; color: #0992AA; background: transparent; }"
                       "QPushButton:hover { text-decoration: underline; }")
    search = named(QPushButton("Search"), "SearchButton")
    root.addLayout(row(styled, topic, step, link, search))

    tool_plain = QToolButton()
    tool_plain.setText("Tool")
    tool_icon = QToolButton()
    tool_icon.setIcon(swatch("#0992AA", 24))
    tool_icon.setIconSize(QSize(24, 24))
    labeled = QToolButton()
    labeled.setText("Plot")
    labeled.setIcon(swatch("#FF6D1A", 24))
    labeled.setIconSize(QSize(24, 24))
    labeled.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    labeled.setProperty("labeled", True)
    under = QToolButton()
    under.setText("Under")
    under.setIcon(swatch("#0992AA"))
    under.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
    tool_checked = QToolButton()
    tool_checked.setText("On")
    tool_checked.setCheckable(True)
    tool_checked.setChecked(True)
    tool_off = QToolButton()
    tool_off.setText("Off")
    tool_off.setEnabled(False)
    tile = QToolButton()
    tile.setText("Tile")
    tile.setStyleSheet("QToolButton { border: 1px solid #DDE6F0; border-radius: 6px; background: #FFFFFF; font-size: 11px; }")
    color_button = QToolButton()
    color_button.setText("#0992AA")
    color_button.setIcon(swatch("#0992AA", 14))
    color_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    color_button.setFixedHeight(26)
    color_button.setStyleSheet("QToolButton { border: 1px solid #CBD8E6; border-radius: 4px; padding: 0 8px;"
                               " text-align: left; background: #FFFFFF; }")
    root.addLayout(row(tool_plain, tool_icon, labeled, under, tool_checked, tool_off, tile, color_button))

    check = QCheckBox("Check box")
    check_on = QCheckBox("Checked")
    check_on.setChecked(True)
    check_off = QCheckBox("Disabled")
    check_off.setEnabled(False)
    check_off_on = QCheckBox("Disabled on")
    check_off_on.setChecked(True)
    check_off_on.setEnabled(False)
    check_empty = QCheckBox()
    tri = QCheckBox("Tri")
    tri.setTristate(True)
    tri.setCheckState(Qt.PartiallyChecked)
    radio = QRadioButton("Radio")
    radio_on = QRadioButton("Radio on")
    radio_on.setChecked(True)
    root.addLayout(row(check, check_on, check_off, check_off_on, check_empty, tri, radio, radio_on))

    plain_label = QLabel("Plain label")
    wrapped = QLabel("A label with word wrap that needs more than one line to show all of its text.")
    wrapped.setWordWrap(True)
    wrapped.setFixedWidth(180)
    chip = QLabel("Chip")
    chip.setStyleSheet("font-size: 11px; padding: 0 5px; border-radius: 3px; border: 1px solid #0992AA;"
                       " background: #E3F4F6; color: #0B2242;")
    bubble = QLabel("Bubble with words that wrap")
    bubble.setWordWrap(True)
    bubble.setStyleSheet("padding: 5px 9px; border-radius: 8px; background: #E8F8F4; color: #0B2242;")
    bubble.setFixedWidth(140)
    centered = QLabel("Centered")
    centered.setAlignment(Qt.AlignCenter)
    centered.setFrameShape(QFrame.Box)
    centered.setMinimumWidth(120)
    pic = QLabel()
    pm = QPixmap(30, 20)
    pm.fill(QColor("#0992AA"))
    pic.setPixmap(pm)
    margin = QLabel("Margin 6")
    margin.setMargin(6)
    margin.setFrameShape(QFrame.Panel)
    margin.setFrameShadow(QFrame.Sunken)
    root.addLayout(row(plain_label, wrapped, chip, bubble, centered, pic, margin))

    frames = []
    for shape, shadow in ((QFrame.Box, QFrame.Plain), (QFrame.Box, QFrame.Raised), (QFrame.Panel, QFrame.Sunken),
                          (QFrame.WinPanel, QFrame.Raised), (QFrame.StyledPanel, QFrame.Plain)):
        frame = QFrame()
        frame.setFrameShape(shape)
        frame.setFrameShadow(shadow)
        frame.setFixedSize(60, 40)
        frames.append(frame)
    styled_frame = named(QFrame(), "Card")
    styled_frame.setStyleSheet("QFrame#Card { background: #FFFFFF; border: 1px solid #CBD8E6; border-radius: 6px; }")
    styled_frame.setFixedSize(80, 40)
    inner = QHBoxLayout(styled_frame)
    inner.setContentsMargins(4, 4, 4, 4)
    inner.addWidget(QLabel("in"))
    frames.append(styled_frame)
    root.addLayout(row(*frames))

    line_box = QVBoxLayout()
    h_line = QFrame()
    h_line.setFrameShape(QFrame.HLine)
    h_line.setFrameShadow(QFrame.Sunken)
    line_box.addWidget(QLabel("Above the line"))
    line_box.addWidget(h_line)
    line_box.addWidget(QLabel("Below the line"))
    root.addLayout(line_box)
    root.addStretch(1)
    return window
