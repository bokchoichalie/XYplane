"""Dialogs: QDialog, QDialogButtonBox, QMessageBox, QInputDialog, QProgressDialog and the file dialog. The file
dialog asks the page for files through _filebridge."""

import re

from . import _filebridge
from ._base import QEnum, Qt
from ._controls import QLabel, QPushButton
from ._core import QElapsedTimer, QEventLoop, QTimer, Signal
from ._geom import QSize
from ._inputs import QComboBox, QDoubleSpinBox, QLineEdit, QPlainTextEdit, QProgressBar, QSpinBox, QTextEdit
from ._layout import QBoxLayout, QGridLayout, QHBoxLayout, QLayout, QSpacerItem, QVBoxLayout
from ._paint import QColor, QFontMetrics, QPainter, QPen, QPixmap
from ._widget import GUI, QApplication, QSizePolicy, QWidget

__all__ = ["QDialog", "QDialogButtonBox", "QMessageBox", "QInputDialog", "QProgressDialog", "QFileDialog"]

_TYPE_MASK = 0xFF
_HINTS = int(Qt.WindowTitleHint) | int(Qt.WindowSystemMenuHint) | int(Qt.WindowCloseButtonHint)
_FIXED_SIZE_HINT = 0x100


def _push_buttons(dialog):
    return [b for b in dialog.findChildren(QPushButton) if b._q_window() is dialog]


def _make_default(button):
    """QPushButton.setDefault(True): the button also becomes the main default of its dialog."""
    button.setDefault(True)
    dialog = button._q_window()
    if isinstance(dialog, QDialog):
        dialog._q_set_main_default(button)


class QDialog(QWidget):
    finished = Signal(int)
    accepted = Signal()
    rejected = Signal()

    def __init__(self, parent=None, flags=None):
        flags = int(flags) if flags is not None else 0
        if not flags & _TYPE_MASK:
            flags |= int(Qt.Dialog)
            if not flags & ~_TYPE_MASK:
                flags |= _HINTS
        super().__init__(parent, flags)
        self._q_result = 0
        self._q_loop = None
        self._q_main_default = None
        self._q_grip = False
        self._q_hooked = False

    # Result

    def result(self):
        return self._q_result

    def setResult(self, result):
        self._q_result = int(result)

    def accept(self):
        self.done(QDialog.Accepted)

    def reject(self):
        self.done(QDialog.Rejected)

    def done(self, result):
        self.hide()
        self.setResult(result)
        if int(result) == int(QDialog.Accepted):
            self.accepted.emit()
        elif int(result) == int(QDialog.Rejected):
            self.rejected.emit()
        self.finished.emit(int(result))

    # Running

    def exec(self):
        if self._q_loop is not None:
            return -1
        modality = self.windowModality()
        delete_on_close = self.testAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        self.setWindowModality(Qt.ApplicationModal)
        self.setResult(0)
        loop = QEventLoop()
        self._q_loop = loop
        try:
            self.show()
            if self.isVisible():
                loop.exec()
        finally:
            self._q_loop = None
        result = self._q_result
        self.setWindowModality(modality)
        if delete_on_close:
            self.setAttribute(Qt.WA_DeleteOnClose, True)
            self.deleteLater()
        return result

    exec_ = exec

    def open(self):
        self.setWindowModality(Qt.WindowModal)
        self.setResult(0)
        self.show()

    def setModal(self, modal):
        self.setWindowModality(Qt.ApplicationModal if modal else Qt.NonModal)

    def setSizeGripEnabled(self, enabled):
        self._q_grip = bool(enabled)

    def isSizeGripEnabled(self):
        return self._q_grip

    # Default button

    def _q_set_main_default(self, button):
        """A push button became the default one on its own."""
        self._q_main_default = None
        self._q_set_default(button)

    def _q_focus_changed(self, old, new):
        # A button that may be the default takes the role while it has the focus, and gives it back after.
        if self._deleted:
            return
        if isinstance(old, QPushButton) and old._q_window() is self and old.autoDefault() and old.isDefault():
            self._q_set_default(None)
        if isinstance(new, QPushButton) and new._q_window() is self and new.autoDefault() and not new.isDefault():
            new.setDefault(True)
            self._q_set_default(new)

    def _q_set_default(self, button):
        """`button` is the default for now, or None: the main default button is back."""
        has_main = False
        for other in _push_buttons(self):
            if other is self._q_main_default:
                has_main = True
            if other is not button:
                other.setDefault(False)
        if button is None and has_main:
            self._q_main_default.setDefault(True)
        if not has_main:
            self._q_main_default = button

    def setVisible(self, visible):
        app = QApplication.instance()
        if not visible:
            QWidget.setVisible(self, False)
            if self._q_hooked and app is not None:
                app.focusChanged.disconnect(self._q_focus_changed)
                self._q_hooked = False
            if self._q_loop is not None:
                self._q_loop.exit()
            return
        if self.isVisible():
            return
        QWidget.setVisible(self, True)
        if not self.isVisible():
            return
        if not self._q_hooked and app is not None:
            app.focusChanged.connect(self._q_focus_changed)
            self._q_hooked = True
        focus = self.focusWidget()
        probe = focus or self
        main = self._q_main_default
        chain = GUI.focus_chain(self)
        # A dialog with a default button gives it the focus when the first widget in the tab order is a button.
        if main is not None and int(probe.focusPolicy()) == int(Qt.NoFocus) and chain:
            if chain[0] is not main and isinstance(chain[0], QPushButton):
                main.setFocus()
        if main is None and self.isWindow():
            # Qt looks at every widget after the one that has the focus: a disabled or hidden button counts too.
            after = [w for w in self.findChildren(QWidget) if w._q_window() is self]
            if probe in after:
                at = after.index(probe) + 1
                after = after[at:] + after[:at]
            for seen in after:
                if (isinstance(seen, QPushButton) and seen.autoDefault()
                        and int(seen.focusPolicy()) != int(Qt.NoFocus)):
                    _make_default(seen)
                    break
        # Activating a window gives the first widget in its tab order the focus. A popup is not activated.
        if self.focusWidget() is None and chain and GUI._activatable(self):
            chain[0].setFocus(Qt.ActiveWindowFocusReason)

    # Events

    def keyPressEvent(self, event):
        mods = int(event.modifiers())
        key = int(event.key())
        if key == int(Qt.Key_Escape) and not mods:
            self.reject()
            return
        if key in (int(Qt.Key_Enter), int(Qt.Key_Return)) and (
                not mods or key == int(Qt.Key_Enter) and mods == int(Qt.KeypadModifier)):
            for button in _push_buttons(self):
                if button.isDefault() and button.isVisible():
                    if button.isEnabled():
                        button.click()
                    return
            return
        event.ignore()

    def closeEvent(self, event):
        if self.isVisible():
            self.reject()
            if self.isVisible():
                event.ignore()
                return
        event.accept()


# Dialog button box

_ACCEPT, _REJECT, _DESTRUCTIVE, _ACTION, _HELP, _YES, _NO, _RESET, _APPLY = range(9)

_STANDARD = (
    # mask, name, text, role
    (1024, "Ok", "OK", _ACCEPT), (2048, "Save", "Save", _ACCEPT), (4096, "SaveAll", "Save All", _ACCEPT),
    (8192, "Open", "Open", _ACCEPT), (16384, "Yes", "&Yes", _YES), (32768, "YesToAll", "Yes to &All", _YES),
    (65536, "No", "&No", _NO), (131072, "NoToAll", "N&o to All", _NO), (262144, "Abort", "Abort", _REJECT),
    (524288, "Retry", "Retry", _ACCEPT), (1048576, "Ignore", "Ignore", _ACCEPT), (2097152, "Close", "Close", _REJECT),
    (4194304, "Cancel", "Cancel", _REJECT), (8388608, "Discard", "Discard", _DESTRUCTIVE),
    (16777216, "Help", "Help", _HELP), (33554432, "Apply", "Apply", _APPLY), (67108864, "Reset", "Reset", _RESET),
    (134217728, "RestoreDefaults", "Restore Defaults", _RESET),
)
_STANDARD_BY_MASK = {mask: (text, role) for mask, _, text, role in _STANDARD}

# The Windows button order: the roles in the order they sit in the row; None is the stretch.
_WIN_ORDER = (_RESET, None, _YES, _ACCEPT, _DESTRUCTIVE, _NO, _ACTION, _REJECT, _APPLY, _HELP)


class QDialogButtonBox(QWidget):
    accepted = Signal()
    rejected = Signal()
    helpRequested = Signal()
    clicked = Signal(object)

    def __init__(self, *args):
        parent = None
        buttons = 0
        orientation = Qt.Horizontal
        for arg in args:
            if arg is None or isinstance(arg, QWidget):
                parent = arg
            elif isinstance(arg, QEnum) and arg.etype == "Orientation":
                orientation = arg
            else:
                buttons = int(arg)
        super().__init__(parent)
        self._q_orientation = orientation
        self._q_center = False
        self._q_lists = {role: [] for role in range(9)}
        self._q_standard = {}
        self._q_layout_box = None
        self._q_rebuild_pending = False
        self._q_make_layout()
        self.setStandardButtons(buttons)

    # Layout

    def _q_make_layout(self):
        vertical = int(self._q_orientation) == int(Qt.Vertical)
        box = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self._q_layout_box = box
        if vertical:
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        else:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._q_relayout()

    def _q_relayout(self):
        box = self._q_layout_box
        while box.count():
            box.takeAt(0)
        vertical = int(self._q_orientation) == int(Qt.Vertical)
        if self._q_center:
            box.addStretch()
        for role in _WIN_ORDER:
            if role is None:
                if not self._q_center and not vertical:
                    box.addStretch()
                continue
            for button in self._q_lists[role]:
                box.addWidget(button)
                button.show()
        if vertical and not self._q_center:
            box.addStretch()
        if self._q_center:
            box.addStretch()
        box.invalidate()

    def orientation(self):
        return self._q_orientation

    def setOrientation(self, orientation):
        if int(orientation) == int(self._q_orientation):
            return
        self._q_orientation = orientation
        vertical = int(orientation) == int(Qt.Vertical)
        self._q_layout_box.setDirection(QBoxLayout.TopToBottom if vertical else QBoxLayout.LeftToRight)
        if vertical:
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        else:
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._q_relayout()

    def setCenterButtons(self, center):
        if bool(center) != self._q_center:
            self._q_center = bool(center)
            self._q_relayout()

    def centerButtons(self):
        return self._q_center

    # Buttons

    def _q_add(self, button, role):
        role = int(role)
        if role < 0 or role >= 9:
            return
        for items in self._q_lists.values():
            if button in items:
                items.remove(button)
        self._q_lists[role].append(button)
        button.setParent(self)
        button.clicked.connect(lambda checked=False, b=button: self._q_handle_click(b))
        self._q_relayout()

    def _q_handle_click(self, button):
        role = self.buttonRole(button)
        if int(role) < 0:
            return
        self.clicked.emit(button)
        role = int(role)
        if role in (_ACCEPT, _YES):
            self.accepted.emit()
        elif role in (_REJECT, _NO):
            self.rejected.emit()
        elif role == _HELP:
            self.helpRequested.emit()

    def addButton(self, *args):
        first = args[0]
        if isinstance(first, str):
            button = QPushButton(first, self)
            self._q_add(button, args[1])
            return button
        if isinstance(first, QWidget):
            self._q_add(first, args[1])
            return first
        return self._q_create_standard(int(first))

    def _q_create_standard(self, mask):
        found = _STANDARD_BY_MASK.get(mask)
        if found is None:
            return None
        text, role = found
        button = QPushButton(text, self)
        self._q_standard[button] = mask
        self._q_add(button, role)
        return button

    def removeButton(self, button):
        for items in self._q_lists.values():
            if button in items:
                items.remove(button)
        self._q_standard.pop(button, None)
        button.setParent(None)
        self._q_relayout()

    def clear(self):
        for button in list(self.buttons()):
            self.removeButton(button)
            button.deleteLater()

    def buttons(self):
        found = []
        for role in range(9):
            found.extend(self._q_lists[role])
        return found

    def buttonRole(self, button):
        for role, items in self._q_lists.items():
            if button in items:
                return QDialogButtonBox.ButtonRole(role)
        return QDialogButtonBox.ButtonRole(-1)

    def setStandardButtons(self, buttons):
        buttons = int(buttons)
        for button in list(self._q_standard):
            self.removeButton(button)
            button.deleteLater()
        for mask, _, _, _ in _STANDARD:
            if buttons & mask:
                self._q_create_standard(mask)

    def standardButtons(self):
        mask = 0
        for value in self._q_standard.values():
            mask |= value
        return QDialogButtonBox.StandardButton(mask)

    def standardButton(self, button):
        return QDialogButtonBox.StandardButton(self._q_standard.get(button, 0))

    def button(self, which):
        which = int(which)
        for button, mask in self._q_standard.items():
            if mask == which:
                return button
        return None

    def showEvent(self, event):
        # With no other default button in the dialog, the first button with the accept role becomes it.
        accept = self._q_lists[_ACCEPT]
        first = accept[0] if accept and isinstance(accept[0], QPushButton) else None
        dialog = self._q_window() if isinstance(self._q_window(), QDialog) else self
        has_default = any(b.isDefault() and b is not first for b in dialog.findChildren(QPushButton))
        if not has_default and first is not None:
            _make_default(first)


# File dialog

class QFileDialog(QDialog):
    """Only the static pickers exist; they hand the work to the page."""

    @staticmethod
    def getOpenFileName(parent=None, caption="", dir="", filter="", selectedFilter="", options=None):
        paths, chosen = _filebridge.open_files(caption, filter, selectedFilter, False)
        return (paths[0] if paths else ""), chosen

    @staticmethod
    def getOpenFileNames(parent=None, caption="", dir="", filter="", selectedFilter="", options=None):
        paths, chosen = _filebridge.open_files(caption, filter, selectedFilter, True)
        return paths, chosen

    @staticmethod
    def getSaveFileName(parent=None, caption="", dir="", filter="", selectedFilter="", options=None):
        return _filebridge.save_file(caption, str(dir or ""), filter, selectedFilter)

    @staticmethod
    def getExistingDirectory(parent=None, caption="", dir="", options=None):
        return ""


# Message box

_RICH_TAGS = frozenset("""a abbr b big blockquote body br center cite code dd dfn div dl dt em font h1 h2 h3 h4 h5 h6
head hr html i img kbd li meta ol p pre q s samp small span strong sub sup table tbody td th thead title tr tt u ul
var""".split())
_TAG = re.compile(r"\s*<\s*/?\s*([A-Za-z0-9]+)")

_ICON_COLORS = {1: "#0992AA", 2: "#FF6D1A", 3: "#B42318", 4: "#0992AA"}


def _might_be_rich(text):
    stripped = text.lstrip().lower()
    if stripped.startswith("<!doctype html"):
        return True
    match = _TAG.match(text)
    return match is not None and match.group(1).lower() in _RICH_TAGS


def _icon_pixmap(kind, size=48):
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    color = QColor(_ICON_COLORS[kind])
    white = QColor("#FFFFFF")
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    s = size / 48.0
    if kind == 2:
        painter.drawPolygon([_pt(24 * s, 4 * s), _pt(45 * s, 42 * s), _pt(3 * s, 42 * s)])
        painter.setBrush(white)
        painter.drawRoundedRect(_rect(22 * s, 16 * s, 4 * s, 15 * s), 2 * s, 2 * s)
        painter.drawEllipse(_rect(21.5 * s, 34 * s, 5 * s, 5 * s))
    else:
        painter.drawEllipse(_rect(3 * s, 3 * s, 42 * s, 42 * s))
        pen = QPen(white, 4 * s)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        if kind == 1:
            painter.drawLine(_pt(24 * s, 21 * s), _pt(24 * s, 34 * s))
            painter.setPen(Qt.NoPen)
            painter.setBrush(white)
            painter.drawEllipse(_rect(21.5 * s, 11 * s, 5 * s, 5 * s))
        elif kind == 3:
            painter.drawLine(_pt(16 * s, 16 * s), _pt(32 * s, 32 * s))
            painter.drawLine(_pt(32 * s, 16 * s), _pt(16 * s, 32 * s))
        else:
            painter.drawArc(_rect(17 * s, 12 * s, 14 * s, 14 * s), 150 * 16, -240 * 16)
            painter.drawLine(_pt(24 * s, 25 * s), _pt(24 * s, 29 * s))
            painter.setPen(Qt.NoPen)
            painter.setBrush(white)
            painter.drawEllipse(_rect(21.5 * s, 32 * s, 5 * s, 5 * s))
    painter.end()
    return pixmap


def _pt(x, y):
    from ._geom import QPointF
    return QPointF(x, y)


def _rect(x, y, w, h):
    from ._geom import QRectF
    return QRectF(x, y, w, h)


class QMessageBox(QDialog):
    buttonClicked = Signal(object)

    def __init__(self, *args):
        icon = None
        title = text = ""
        buttons = 0
        parent = None
        flags = int(Qt.Dialog) | _FIXED_SIZE_HINT | _HINTS
        if args and isinstance(args[0], QEnum) and args[0].etype == "Icon":
            icon = int(args[0])
            title = str(args[1]) if len(args) > 1 else ""
            text = str(args[2]) if len(args) > 2 else ""
            buttons = int(args[3]) if len(args) > 3 else 0
            parent = args[4] if len(args) > 4 else None
            if len(args) > 5:
                flags = int(args[5])
        elif args:
            parent = args[0]
        super().__init__(parent, flags)
        self._q_icon = 0
        self._q_icon_pixmap = None
        self._q_clicked = None
        self._q_default = None
        self._q_escape = None
        self._q_custom = []
        self._q_auto_ok = True
        self._q_check = None
        self._q_details = None
        self._q_details_button = None
        self._q_details_text = ""
        self._q_text = ""
        self._q_format = int(Qt.AutoText)

        self._q_label = QLabel(self)
        self._q_label.setObjectName("qt_msgbox_label")
        self._q_label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
        self._q_label.setOpenExternalLinks(True)
        self._q_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self._q_info = None
        self._q_icon_label = QLabel(self)
        self._q_icon_label.setObjectName("qt_msgboxex_icon_label")
        self._q_icon_label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._q_box = QDialogButtonBox(Qt.Horizontal, self)
        self._q_box.setObjectName("qt_msgbox_buttonbox")
        self._q_box.clicked.connect(self._q_button_clicked)
        self._q_grid = QGridLayout(self)
        self._q_grid.setSizeConstraint(QLayout.SetNoConstraint)
        self.setModal(True)

        if title:
            self.setWindowTitle(title)
        if text:
            self.setText(text)
        if icon:
            self.setIcon(icon)
        if buttons:
            self.setStandardButtons(buttons)
        self._q_setup_layout()

    # Text and icon

    def text(self):
        return self._q_text

    def setText(self, text):
        self._q_text = str(text)
        self._q_label.setText(self._q_text)
        self._q_label.setWordWrap(self._q_format == int(Qt.RichText) or (
            self._q_format == int(Qt.AutoText) and _might_be_rich(self._q_text)))
        self._q_changed()

    def textFormat(self):
        return Qt.TextFormat(self._q_format)

    def setTextFormat(self, fmt):
        self._q_format = int(fmt)
        self._q_label.setTextFormat(fmt)
        self.setText(self._q_text)

    def informativeText(self):
        return self._q_info.text() if self._q_info is not None else ""

    def setInformativeText(self, text):
        text = str(text)
        if not text:
            if self._q_info is not None:
                self._q_info.hide()
                self._q_info.setParent(None)
                self._q_info.deleteLater()
                self._q_info = None
        else:
            if self._q_info is None:
                label = QLabel(self)
                label.setObjectName("qt_msgbox_informativelabel")
                label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.LinksAccessibleByMouse)
                label.setAlignment(Qt.AlignTop | Qt.AlignLeft)
                label.setOpenExternalLinks(True)
                label.setWordWrap(True)
                label.setContentsMargins(0, 7, 0, 7)
                self._q_info = label
            self._q_info.setText(text)
        self._q_setup_layout()

    def icon(self):
        return QMessageBox.Icon(self._q_icon)

    def setIcon(self, icon):
        self._q_icon = int(icon)
        self._q_icon_pixmap = _icon_pixmap(self._q_icon) if self._q_icon in _ICON_COLORS else None
        self._q_icon_label.setPixmap(self._q_icon_pixmap if self._q_icon_pixmap is not None else QPixmap())
        self._q_setup_layout()

    def iconPixmap(self):
        return self._q_icon_pixmap if self._q_icon_pixmap is not None else QPixmap()

    def setIconPixmap(self, pixmap):
        self._q_icon = 0
        self._q_icon_pixmap = pixmap if pixmap is not None and not pixmap.isNull() else None
        self._q_icon_label.setPixmap(pixmap if self._q_icon_pixmap is not None else QPixmap())
        self._q_setup_layout()

    def checkBox(self):
        return self._q_check

    def setCheckBox(self, box):
        if box is self._q_check:
            return
        if self._q_check is not None:
            self._q_check.hide()
            self._q_check.setParent(None)
        self._q_check = box
        if box is not None:
            box.setParent(self)
        self._q_setup_layout()

    def detailedText(self):
        return self._q_details_text

    def setDetailedText(self, text):
        self._q_details_text = str(text)
        if not self._q_details_text:
            if self._q_details is not None:
                self._q_details.hide()
                self._q_details.setParent(None)
                self._q_details.deleteLater()
                self._q_details = None
            if self._q_details_button is not None:
                self.removeButton(self._q_details_button)
                self._q_details_button.deleteLater()
                self._q_details_button = None
        else:
            if self._q_details is None:
                edit = QTextEdit(self)
                edit.setReadOnly(True)
                edit.hide()
                self._q_details = edit
                button = QPushButton("Show Details...", self)
                self._q_box.addButton(button, QDialogButtonBox.ActionRole)
                button.clicked.connect(self._q_toggle_details)
                self._q_details_button = button
            self._q_details.setPlainText(self._q_details_text)
        self._q_setup_layout()

    def _q_toggle_details(self):
        shown = not self._q_details.isVisible()
        self._q_details.setVisible(shown)
        self._q_details_button.setText("Hide Details..." if shown else "Show Details...")
        self._q_update_size()

    # Buttons

    def _q_changed(self):
        if self.isVisible():
            self._q_update_size()

    def addButton(self, *args):
        first = args[0]
        self._q_auto_ok = False
        if isinstance(first, str):
            button = QPushButton(first, self)
            self._q_box.addButton(button, args[1])
            self._q_custom.append(button)
        elif isinstance(first, QWidget):
            self._q_box.addButton(first, args[1])
            self._q_custom.append(first)
            button = first
        else:
            button = self._q_box.addButton(first)
        self._q_changed()
        return button

    def removeButton(self, button):
        self._q_box.removeButton(button)
        if button in self._q_custom:
            self._q_custom.remove(button)
        if button is self._q_default:
            self._q_default = None
        if button is self._q_escape:
            self._q_escape = None
        if button is self._q_clicked:
            self._q_clicked = None
        self._q_changed()

    def buttons(self):
        return self._q_box.buttons()

    def button(self, which):
        return self._q_box.button(which)

    def buttonRole(self, button):
        return self._q_box.buttonRole(button)

    def standardButtons(self):
        return self._q_box.standardButtons()

    def standardButton(self, button):
        return self._q_box.standardButton(button)

    def setStandardButtons(self, buttons):
        self._q_auto_ok = not int(buttons)
        self._q_box.setStandardButtons(buttons)
        if self._q_default is not None and self._q_default not in self.buttons():
            self._q_default = None
        if self._q_escape is not None and self._q_escape not in self.buttons():
            self._q_escape = None
        self._q_changed()

    def _q_pick(self, which):
        if isinstance(which, QWidget):
            return which if which in self.buttons() else None
        return self._q_box.button(which)

    def defaultButton(self):
        return self._q_default

    def setDefaultButton(self, which):
        button = self._q_pick(which)
        if button is None or not isinstance(button, QPushButton):
            return
        self._q_default = button
        _make_default(button)
        button.setFocus()

    def escapeButton(self):
        return self._q_escape

    def setEscapeButton(self, which):
        self._q_escape = self._q_pick(which)

    def clickedButton(self):
        return self._q_clicked

    def _q_detect_escape(self):
        if self._q_escape is not None:
            return self._q_escape
        buttons = self.buttons()
        if len(buttons) == 1:
            return buttons[0]
        for button in buttons:
            if int(self._q_box.standardButton(button)) == int(QMessageBox.Cancel):
                return button
        found = [b for b in buttons if int(self.buttonRole(b)) in (_REJECT, _NO)]
        return found[0] if len(found) == 1 else None

    def _q_code(self, button):
        if button is None:
            return -1
        standard = int(self._q_box.standardButton(button))
        if standard:
            return standard
        # Custom buttons count from 2 so they do not clash with Rejected and Accepted.
        return self._q_custom.index(button) + 2 if button in self._q_custom else -1

    def _q_button_clicked(self, button):
        if button is self._q_details_button:
            return
        self._q_clicked = button
        self.buttonClicked.emit(button)
        role = int(self.buttonRole(button))
        if role in (_ACCEPT, _YES):
            self.accepted.emit()
        elif role in (_REJECT, _NO):
            self.rejected.emit()
        self.done(self._q_code(button))

    # Layout and size

    def _q_setup_layout(self):
        grid = self._q_grid
        while grid.count():
            grid.takeAt(0)
        has_icon = self._q_icon_pixmap is not None
        icon_col = 0
        if has_icon:
            grid.addWidget(self._q_icon_label, 0, 0, 2, 1, alignment=Qt.AlignTop)
            self._q_icon_label.show()
        else:
            self._q_icon_label.hide()
        grid.addItem(QSpacerItem(7 if has_icon else 15, 1, QSizePolicy.Fixed, QSizePolicy.Fixed),
                     0, 1 if has_icon else 0, 2, 1)
        col = 2 if has_icon else 1
        grid.addWidget(self._q_label, 0, col, 1, 1)
        if self._q_info is not None:
            grid.addWidget(self._q_info, 1, col, 1, 1)
            self._q_info.show()
        row = 2
        if self._q_check is not None:
            check_row = 2 if self._q_info is not None else 1
            grid.addWidget(self._q_check, check_row, col, 1, 1, alignment=Qt.AlignLeft)
            self._q_check.show()
            grid.addItem(QSpacerItem(1, 7, QSizePolicy.Fixed, QSizePolicy.Fixed), check_row + 1, 0, 1, 1)
            row = check_row + 2
        span = col + 1
        grid.addWidget(self._q_box, row, icon_col, 1, span)
        if self._q_details is not None:
            grid.addWidget(self._q_details, row + 1, 0, 1, span)
        grid.invalidate()
        self._q_changed()

    def _q_min_width(self):
        grid = self._q_grid
        grid.activate()
        return grid.totalMinimumSize().width()

    def _q_update_size(self):
        screen = GUI.screen_size().width()
        hard = screen if screen <= 1024 else min(screen - 480, 1000)
        soft = min(screen // 2, 500)
        grid = self._q_grid
        label, info = self._q_label, self._q_info
        if info is not None:
            info.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))
        label.setWordWrap(False)
        width = self._q_min_width()
        if width > soft:
            label.setWordWrap(True)
            width = max(soft, self._q_min_width())
            if width > hard:
                width = hard
        if info is not None:
            label.setSizePolicy(QSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored))
            policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Preferred)
            policy.setHeightForWidth(True)
            info.setSizePolicy(policy)
            width = max(width, self._q_min_width())
            if width > hard:
                width = hard
            policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            policy.setHeightForWidth(label.wordWrap())
            label.setSizePolicy(policy)
        title = QFontMetrics(QApplication.font()).horizontalAdvance(self.windowTitle()) + 50
        width = max(width, min(title, hard))
        grid.activate()
        height = grid.totalHeightForWidth(width) if grid.hasHeightForWidth() else grid.totalMinimumSize().height()
        self.setFixedSize(width, height)

    def sizeHint(self):
        return self._q_grid.totalSizeHint()

    # Events

    def setVisible(self, visible):
        if visible and not self.isVisible():
            if self._q_auto_ok:
                self._q_auto_ok = False
                self._q_box.addButton(QMessageBox.Ok)
            self._q_update_size()
        QDialog.setVisible(self, visible)

    def keyPressEvent(self, event):
        if int(event.key()) == int(Qt.Key_Escape) and not int(event.modifiers()):
            button = self._q_detect_escape()
            if button is not None:
                button.click()
            return
        QDialog.keyPressEvent(self, event)

    def closeEvent(self, event):
        button = self._q_detect_escape()
        if button is None:
            event.ignore()
            return
        QDialog.closeEvent(self, event)
        self._q_clicked = button
        self.setResult(self._q_code(button))

    def exec(self):
        QDialog.exec(self)
        return self._q_code(self._q_clicked) if self._q_clicked is not None else -1

    exec_ = exec

    # Statics

    @staticmethod
    def _q_show(icon, parent, title, text, buttons, default):
        box = QMessageBox(icon, title, text, QMessageBox.NoButton, parent)
        default = int(default)
        mask = 1024
        while mask <= 134217728:
            bit = int(buttons) & mask
            mask <<= 1
            if not bit:
                continue
            button = box.addButton(QMessageBox.StandardButton(bit))
            if box.defaultButton() is not None:
                continue
            accept = int(box.buttonRole(button)) == _ACCEPT
            if (default == 0 and accept) or (default != 0 and bit == default):
                box.setDefaultButton(button)
        if box.exec() == -1:
            return QMessageBox.Cancel
        return box.standardButton(box.clickedButton())

    @staticmethod
    def information(parent, title, text, buttons=1024, defaultButton=0):
        return QMessageBox._q_show(QMessageBox.Information, parent, title, text, buttons, defaultButton)

    @staticmethod
    def question(parent, title, text, buttons=16384 | 65536, defaultButton=0):
        return QMessageBox._q_show(QMessageBox.Question, parent, title, text, buttons, defaultButton)

    @staticmethod
    def warning(parent, title, text, buttons=1024, defaultButton=0):
        return QMessageBox._q_show(QMessageBox.Warning, parent, title, text, buttons, defaultButton)

    @staticmethod
    def critical(parent, title, text, buttons=1024, defaultButton=0):
        return QMessageBox._q_show(QMessageBox.Critical, parent, title, text, buttons, defaultButton)

    @staticmethod
    def about(parent, title, text):
        box = QMessageBox(parent)
        box.setWindowTitle(title)
        box.setText(text)
        box.exec()

    @staticmethod
    def aboutQt(parent, title=""):
        box = QMessageBox(parent)
        box.setWindowTitle(title or "About Qt")
        box.setText("This program uses Qt.")
        box.exec()


# Input dialog

class QInputDialog(QDialog):
    textValueChanged = Signal(str)
    textValueSelected = Signal(str)
    intValueChanged = Signal(int)
    intValueSelected = Signal(int)
    doubleValueChanged = Signal(float)
    doubleValueSelected = Signal(float)

    def __init__(self, parent=None, flags=None):
        super().__init__(parent, flags)
        self._q_mode = int(QInputDialog.TextInput)
        self._q_options = 0
        self._q_input = None
        self._q_widgets = {}
        self._q_label = QLabel("Enter a value:", self)
        self._q_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal, self)
        self._q_box.accepted.connect(self.accept)
        self._q_box.rejected.connect(self.reject)
        self._q_main = QVBoxLayout(self)
        self._q_main.setSizeConstraint(QLayout.SetMinAndMaxSize)
        self._q_main.addWidget(self._q_label)
        self._q_main.addWidget(self._q_box)
        self._q_text = ""
        self._q_items = []
        self._q_editable = False
        self._q_echo = int(QLineEdit.Normal)
        self._q_int = (0, -2147483647, 2147483647, 1)
        self._q_double = (0.0, -2147483647.0, 2147483647.0, 1, 1.0)
        self._q_show_input(self._q_make("line"))

    # The input widget

    def _q_make(self, kind):
        widget = self._q_widgets.get(kind)
        if widget is not None:
            return widget
        # The editors the dialog does not show are kept without a parent, so the dialog holds one editor only.
        if kind == "line":
            widget = QLineEdit()
            widget.textChanged.connect(self.textValueChanged)
        elif kind == "plain":
            widget = QPlainTextEdit()
            widget.textChanged.connect(lambda: self.textValueChanged.emit(widget.toPlainText()))
        elif kind == "int":
            widget = QSpinBox()
            widget.valueChanged.connect(self.intValueChanged)
        elif kind == "double":
            widget = QDoubleSpinBox()
            widget.valueChanged.connect(self.doubleValueChanged)
        else:
            widget = QComboBox()
            widget.currentTextChanged.connect(self.textValueChanged)
        self._q_widgets[kind] = widget
        return widget

    def _q_show_input(self, widget):
        if widget is self._q_input:
            return
        if self._q_input is not None:
            self._q_main.removeWidget(self._q_input)
            self._q_input.hide()
            self._q_input.setParent(None)
        self._q_input = widget
        self._q_main.insertWidget(1, widget)
        widget.show()
        self._q_label.setBuddy(widget)

    def _q_pick_widget(self):
        mode = self._q_mode
        if mode == int(QInputDialog.IntInput):
            return self._q_make("int")
        if mode == int(QInputDialog.DoubleInput):
            return self._q_make("double")
        if self._q_items:
            return self._q_make("combo")
        if self._q_options & int(QInputDialog.UsePlainTextEditForTextInput):
            return self._q_make("plain")
        return self._q_make("line")

    def _q_refresh(self):
        self._q_show_input(self._q_pick_widget())

    def labelText(self):
        return self._q_label.text()

    def setLabelText(self, text):
        self._q_label.setText(text)

    def inputMode(self):
        return QInputDialog.InputMode(self._q_mode)

    def setInputMode(self, mode):
        self._q_mode = int(mode)
        self._q_refresh()

    def setOption(self, option, on=True):
        if on:
            self._q_options |= int(option)
        else:
            self._q_options &= ~int(option)
        self._q_refresh()

    def testOption(self, option):
        return bool(self._q_options & int(option))

    def options(self):
        return QInputDialog.InputDialogOption(self._q_options)

    def setOptions(self, options):
        self._q_options = int(options)
        self._q_refresh()

    def okButtonText(self):
        return self._q_box.button(QDialogButtonBox.Ok).text()

    def setOkButtonText(self, text):
        self._q_box.button(QDialogButtonBox.Ok).setText(text)

    def cancelButtonText(self):
        return self._q_box.button(QDialogButtonBox.Cancel).text()

    def setCancelButtonText(self, text):
        self._q_box.button(QDialogButtonBox.Cancel).setText(text)

    # Text

    def textValue(self):
        widget = self._q_input
        if isinstance(widget, QLineEdit):
            return widget.text()
        if isinstance(widget, QPlainTextEdit):
            return widget.toPlainText()
        if isinstance(widget, QComboBox):
            return widget.currentText()
        return self._q_text

    def setTextValue(self, text):
        self._q_text = str(text)
        for kind in ("line", "plain"):
            widget = self._q_widgets.get(kind)
            if widget is not None:
                widget.setPlainText(self._q_text) if kind == "plain" else widget.setText(self._q_text)
        combo = self._q_widgets.get("combo")
        if combo is not None:
            index = combo.findText(self._q_text)
            if index >= 0:
                combo.setCurrentIndex(index)
            elif combo.isEditable():
                combo.setEditText(self._q_text)

    def textEchoMode(self):
        return QLineEdit.EchoMode(self._q_echo)

    def setTextEchoMode(self, mode):
        self._q_echo = int(mode)
        self._q_make("line").setEchoMode(mode)

    def setComboBoxItems(self, items):
        self._q_items = [str(i) for i in items]
        combo = self._q_make("combo")
        combo.clear()
        combo.addItems(self._q_items)
        self._q_refresh()

    def comboBoxItems(self):
        return list(self._q_items)

    def setComboBoxEditable(self, editable):
        self._q_editable = bool(editable)
        self._q_make("combo").setEditable(self._q_editable)

    def isComboBoxEditable(self):
        return self._q_editable

    # Numbers

    def _q_spin(self):
        return self._q_make("int")

    def intValue(self):
        return self._q_spin().value()

    def setIntValue(self, value):
        self._q_spin().setValue(int(value))

    def intMinimum(self):
        return self._q_spin().minimum()

    def setIntMinimum(self, value):
        self._q_spin().setMinimum(int(value))

    def intMaximum(self):
        return self._q_spin().maximum()

    def setIntMaximum(self, value):
        self._q_spin().setMaximum(int(value))

    def setIntRange(self, minimum, maximum):
        self._q_spin().setRange(int(minimum), int(maximum))

    def intStep(self):
        return self._q_spin().singleStep()

    def setIntStep(self, step):
        self._q_spin().setSingleStep(int(step))

    def _q_dspin(self):
        return self._q_make("double")

    def doubleValue(self):
        return self._q_dspin().value()

    def setDoubleValue(self, value):
        self._q_dspin().setValue(float(value))

    def doubleMinimum(self):
        return self._q_dspin().minimum()

    def setDoubleMinimum(self, value):
        self._q_dspin().setMinimum(float(value))

    def doubleMaximum(self):
        return self._q_dspin().maximum()

    def setDoubleMaximum(self, value):
        self._q_dspin().setMaximum(float(value))

    def setDoubleRange(self, minimum, maximum):
        self._q_dspin().setRange(float(minimum), float(maximum))

    def doubleDecimals(self):
        return self._q_dspin().decimals()

    def setDoubleDecimals(self, decimals):
        self._q_dspin().setDecimals(int(decimals))

    def doubleStep(self):
        return self._q_dspin().singleStep()

    def setDoubleStep(self, step):
        self._q_dspin().setSingleStep(float(step))

    # Running

    def setVisible(self, visible):
        QDialog.setVisible(self, visible)
        if visible and self.isVisible():
            widget = self._q_input
            widget.setFocus()
            if isinstance(widget, QLineEdit):
                widget.selectAll()
            elif isinstance(widget, (QSpinBox, QDoubleSpinBox)):
                widget.selectAll()

    def done(self, result):
        QDialog.done(self, result)
        if int(result) == int(QDialog.Accepted):
            if self._q_mode == int(QInputDialog.IntInput):
                self.intValueSelected.emit(self.intValue())
            elif self._q_mode == int(QInputDialog.DoubleInput):
                self.doubleValueSelected.emit(self.doubleValue())
            else:
                self.textValueSelected.emit(self.textValue())

    @staticmethod
    def getText(parent, title, label, echo=None, text="", flags=None, inputMethodHints=None):
        dialog = QInputDialog(parent, flags)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextValue(text)
        if echo is not None:
            dialog.setTextEchoMode(echo)
        ok = bool(dialog.exec())
        value = dialog.textValue() if ok else ""
        dialog.deleteLater()
        return value, ok

    @staticmethod
    def getMultiLineText(parent, title, label, text="", flags=None, inputMethodHints=None):
        dialog = QInputDialog(parent, flags)
        dialog.setOption(QInputDialog.UsePlainTextEditForTextInput)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setTextValue(text)
        ok = bool(dialog.exec())
        value = dialog.textValue() if ok else ""
        dialog.deleteLater()
        return value, ok

    @staticmethod
    def getInt(parent, title, label, value=0, minValue=-2147483647, maxValue=2147483647, step=1, flags=None):
        dialog = QInputDialog(parent, flags)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setInputMode(QInputDialog.IntInput)
        dialog.setIntRange(minValue, maxValue)
        dialog.setIntValue(value)
        dialog.setIntStep(step)
        ok = bool(dialog.exec())
        result = dialog.intValue() if ok else value
        dialog.deleteLater()
        return result, ok

    @staticmethod
    def getDouble(parent, title, label, value=0.0, minValue=-2147483647.0, maxValue=2147483647.0, decimals=1,
                  flags=None, step=1.0):
        dialog = QInputDialog(parent, flags)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setInputMode(QInputDialog.DoubleInput)
        dialog.setDoubleDecimals(decimals)
        dialog.setDoubleRange(minValue, maxValue)
        dialog.setDoubleValue(value)
        dialog.setDoubleStep(step)
        ok = bool(dialog.exec())
        result = dialog.doubleValue() if ok else value
        dialog.deleteLater()
        return result, ok

    @staticmethod
    def getItem(parent, title, label, items, current=0, editable=True, flags=None, inputMethodHints=None):
        items = [str(i) for i in items]
        dialog = QInputDialog(parent, flags)
        dialog.setWindowTitle(title)
        dialog.setLabelText(label)
        dialog.setComboBoxItems(items)
        dialog.setComboBoxEditable(editable)
        if 0 <= current < len(items):
            dialog.setTextValue(items[current])
        ok = bool(dialog.exec())
        result = dialog.textValue()
        dialog.deleteLater()
        return result, ok


# Progress dialog

class QProgressDialog(QDialog):
    canceled = Signal()

    _MARGIN = 11
    _SPACING = 6

    def __init__(self, *args):
        label = ""
        cancel_text = "Cancel"
        minimum, maximum = 0, 100
        parent = None
        flags = None
        rest = list(args)
        if rest and isinstance(rest[0], str):
            label = rest.pop(0)
            cancel_text = rest.pop(0) if rest else "Cancel"
            minimum = int(rest.pop(0)) if rest else 0
            maximum = int(rest.pop(0)) if rest else 100
        if rest:
            parent = rest.pop(0)
        if rest:
            flags = rest.pop(0)
        super().__init__(parent, flags)
        self._q_label = QLabel(label, self)
        self._q_label.setAlignment(Qt.AlignCenter)
        self._q_bar = QProgressBar(self)
        self._q_bar.setRange(minimum, maximum)
        self._q_cancel = None
        self._q_cancel_text = cancel_text
        self._q_show_time = 4000
        self._q_shown_once = False
        self._q_cancelled = False
        self._q_auto_close = True
        self._q_auto_reset = True
        self._q_force_hide = False
        self._q_started = QElapsedTimer()
        self._q_started.start()
        self._q_force = QTimer(self)
        self._q_force.setSingleShot(True)
        self._q_force.timeout.connect(self.forceShow)
        if cancel_text is not None:
            self.setCancelButton(QPushButton(cancel_text, self))
        self._q_adjust()
        self._q_force.start(self._q_show_time)

    # Widgets

    def setLabel(self, label):
        old = self._q_label
        self._q_label = label
        label.setParent(self)
        if old is not label:
            old.hide()
            old.deleteLater()
        self._q_arrange()

    def setBar(self, bar):
        old = self._q_bar
        self._q_bar = bar
        bar.setParent(self)
        if old is not bar:
            old.hide()
            old.deleteLater()
        self._q_arrange()

    def setCancelButton(self, button):
        old = self._q_cancel
        if old is not None:
            old.hide()
            old.deleteLater()
        self._q_cancel = button
        if button is not None:
            button.setParent(self)
            button.clicked.connect(self.canceled)
            button.clicked.connect(self.cancel)
            button.show()
        self._q_adjust()

    def setCancelButtonText(self, text):
        self._q_cancel_text = text
        if text is not None:
            if self._q_cancel is not None:
                self._q_cancel.setText(text)
            else:
                self.setCancelButton(QPushButton(text, self))
        else:
            self.setCancelButton(None)
        self._q_adjust()

    def labelText(self):
        return self._q_label.text()

    def setLabelText(self, text):
        self._q_label.setText(text)
        self._q_adjust()

    # Value

    def value(self):
        return self._q_bar.value()

    def minimum(self):
        return self._q_bar.minimum()

    def maximum(self):
        return self._q_bar.maximum()

    def setMinimum(self, minimum):
        self._q_bar.setMinimum(int(minimum))

    def setMaximum(self, maximum):
        self._q_bar.setMaximum(int(maximum))

    def setRange(self, minimum, maximum):
        self._q_bar.setRange(int(minimum), int(maximum))

    def setValue(self, progress):
        bar = self._q_bar
        progress = int(progress)
        if bar.value() == progress or (bar.value() == -1 and progress == bar.maximum()):
            return
        bar.setValue(progress)
        if self._q_shown_once:
            if self.isModal():
                QApplication.processEvents()
        elif progress == 0:
            self._q_started.start()
            self._q_force.start(self._q_show_time)
            return
        else:
            elapsed = self._q_started.elapsed()
            if elapsed >= self._q_show_time:
                need = True
            elif elapsed > 50:
                total = bar.maximum() - bar.minimum()
                done = progress - bar.minimum() or 1
                need = elapsed * (total - done) / done >= self._q_show_time
            else:
                need = False
            if need:
                self.show()
                self._q_shown_once = True
        if progress == bar.maximum() and self._q_auto_reset:
            self.reset()

    def wasCanceled(self):
        return self._q_cancelled

    def minimumDuration(self):
        return self._q_show_time

    def setMinimumDuration(self, ms):
        self._q_show_time = int(ms)
        if self._q_bar.value() == self._q_bar.minimum() or self._q_bar.value() == -1:
            self._q_force.stop()
            self._q_force.start(self._q_show_time)

    def autoClose(self):
        return self._q_auto_close

    def setAutoClose(self, on):
        self._q_auto_close = bool(on)

    def autoReset(self):
        return self._q_auto_reset

    def setAutoReset(self, on):
        self._q_auto_reset = bool(on)

    def cancel(self):
        self._q_force_hide = True
        self.reset()
        self._q_force_hide = False
        self._q_cancelled = True

    def reset(self):
        if self._q_auto_close or self._q_force_hide:
            self.hide()
        self._q_bar.reset()
        self._q_cancelled = False
        self._q_shown_once = False
        self._q_force.stop()

    def forceShow(self):
        self._q_force.stop()
        if self._q_shown_once or self._q_cancelled:
            return
        self.show()
        self._q_shown_once = True

    # Layout

    def sizeHint(self):
        label = self._q_label.sizeHint()
        bar = self._q_bar.sizeHint()
        margin, spacing = self._MARGIN, self._SPACING
        height = margin * 2 + bar.height() + label.height() + spacing
        if self._q_cancel is not None:
            height += self._q_cancel.sizeHint().height() + spacing
        return QSize(max(200, label.width() + 2 * margin), height)

    def _q_adjust(self):
        hint = self.sizeHint()
        self.resize(max(hint.width(), self.width() if self.isVisible() else 0),
                    max(hint.height(), self.height() if self.isVisible() else 0))
        self._q_arrange()

    def _q_arrange(self):
        width, height = self.width(), self.height()
        spacing = self._SPACING
        side = min(width // 10, self._MARGIN)
        bottom = self._MARGIN
        bar_h = self._q_bar.sizeHint().height()
        cancel = self._q_cancel
        if cancel is not None:
            size = cancel.sizeHint()
            cancel.setGeometry(width - side - size.width(), height - bottom - size.height(), size.width(),
                               size.height())
            bar_y = height - bottom - size.height() - spacing - bar_h
        else:
            bar_y = height - bottom - bar_h
        self._q_bar.setGeometry(side, bar_y, width - 2 * side, bar_h)
        self._q_label.setGeometry(side, 0, width - 2 * side, max(0, bar_y - spacing))

    def resizeEvent(self, event):
        self._q_arrange()

    def setVisible(self, visible):
        if visible and not self.isVisible():
            hint = self.sizeHint()
            self.resize(max(self.width(), hint.width()), max(self.height(), hint.height()))
            self._q_arrange()
        QDialog.setVisible(self, visible)

    def closeEvent(self, event):
        self.canceled.emit()
        QDialog.closeEvent(self, event)
