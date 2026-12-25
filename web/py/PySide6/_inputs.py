"""Text and value input widgets: line and text edits, combo boxes, spin boxes, progress bars.

The text controls are native elements of the page. Python keeps a model of the text and of the selection, tells
the page about changes made by the program, and learns about the user's typing from the `text` events."""

import math
import re
import weakref

from . import _qss
from ._base import Qt, QEnum, QtBase
from ._core import QAbstractListModel, QEvent, QModelIndex, QObject, QTimer, QUrl, Signal
from ._geom import QMargins, QPoint, QRect, QSize
from ._gui import QAction, QClipboard, QFontDatabase, QIcon, QKeyEvent, QPalette, QValidator, QFocusEvent  # noqa: F401
from ._paint import QBrush, QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from ._widget import GUI, QApplication, QSizePolicy, QWidget

from ._controls import QFrame

__all__ = ["QLineEdit", "QPlainTextEdit", "QTextEdit", "QTextBrowser", "QComboBox", "QFontComboBox",
           "QAbstractSpinBox", "QSpinBox", "QDoubleSpinBox", "QProgressBar",
           "QTextCursor", "QTextDocument", "QTextBlock", "QTextCharFormat", "QTextBlockFormat", "QTextFormat",
           "QSyntaxHighlighter"]

_CTRL = int(Qt.ControlModifier)
_SHIFT = int(Qt.ShiftModifier)
_ALT = int(Qt.AltModifier)
_META = int(Qt.MetaModifier)
_K = {name: int(getattr(Qt, "Key_" + name)) for name in (
    "Return", "Enter", "Escape", "Tab", "Backtab", "Backspace", "Delete", "Left", "Right", "Up", "Down", "Home",
    "End", "PageUp", "PageDown", "A", "C", "V", "X", "Y", "Z", "F4", "Space")}
_ALIGN_H = {int(Qt.AlignRight): "right", int(Qt.AlignHCenter): "center"}
_BOX_PREFIXES = ("border", "padding", "margin", "background")
_BOX_NAMES = ("width", "height", "min-width", "min-height", "max-width", "max-height")
_NO_STYLE = _qss.Style({})
_SIDE_WIDTH = 22
_SIDE_HEIGHT = 18
_SIDE_DELTA = 26
_FUSION_BUTTON = 14
_SPIN_FRAME = 3
_PENDING_SELECT = weakref.WeakKeyDictionary()


def _is_box(style):
    """Whether the style sheet gives the widget a box of its own (so its size follows the sheet)."""
    for name in style.names():
        if name.startswith(_BOX_PREFIXES) or name in _BOX_NAMES:
            return True
    return False


def _boxed(style, cw, ch):
    """The widget size for a content size: the sheet's width and height replace the content size, the minimum
    and maximum clamp it, and the box (margin, border, padding) comes around it."""
    if style.width is not None:
        cw = style.width
    if style.height is not None:
        ch = style.height
    if style.min_width is not None:
        cw = max(cw, style.min_width)
    if style.min_height is not None:
        ch = max(ch, style.min_height)
    if style.max_width is not None:
        cw = min(cw, style.max_width)
    if style.max_height is not None:
        ch = min(ch, style.max_height)
    w, h = _qss.outer_size(cw, ch, style)
    return int(round(w)), int(round(h))


def _state_of(result):
    return int(result[0]) if isinstance(result, tuple) else int(result)


def _flush_selects():
    pending = list(_PENDING_SELECT)
    _PENDING_SELECT.clear()
    for widget in pending:
        if widget.__dict__.get("_deleted") or GUI.focus_dom is not widget:
            continue
        GUI.cmds.append(widget._q_select_cmd())


def _queue_select(widget):
    if _flush_selects not in GUI.idle_hooks:
        GUI.idle_hooks.append(_flush_selects)
    _PENDING_SELECT[widget] = True


def _word_start(text, pos):
    while pos > 0 and not text[pos - 1].isalnum() and text[pos - 1] != "_":
        pos -= 1
    while pos > 0 and (text[pos - 1].isalnum() or text[pos - 1] == "_"):
        pos -= 1
    return pos


def _word_end(text, pos):
    n = len(text)
    while pos < n and (text[pos].isalnum() or text[pos] == "_"):
        pos += 1
    while pos < n and not text[pos].isalnum() and text[pos] != "_":
        pos += 1
    return pos


def _native_colors(widget, style):
    """Colors the page needs for a native text control."""
    palette = widget.palette()
    color = widget._text_color(style)
    placeholder = palette.color(QPalette.PlaceholderText)
    sel_bg = style.color("selection-background-color") or palette.color(QPalette.Highlight)
    sel_fg = style.color("selection-color") or palette.color(QPalette.HighlightedText)
    return {"color": color._css(), "phcolor": placeholder._css(), "selbg": sel_bg._css(), "selfg": sel_fg._css()}


class _SideButton(QWidget):
    """The button of a line edit for an action at its side, and the clear button."""

    _class_names = ("QLineEditIconButton", "QToolButton", "QAbstractButton", "QWidget", "QObject")

    def __init__(self, edit, action, trailing, clear):
        super().__init__(edit)
        self._q_edit = edit
        self._q_action = action
        self._q_trailing = trailing
        self._q_clear = clear
        self._q_down = False
        self.setFixedSize(_SIDE_WIDTH, _SIDE_HEIGHT)
        self.setFocusPolicy(Qt.NoFocus)

    def sizeHint(self):
        return QSize(19, 19)

    minimumSizeHint = sizeHint

    def paintEvent(self, event):
        painter = QPainter(self)
        action = self._q_action
        if self._q_clear:
            if not self._q_edit._q_text:
                painter.end()
                return
            cx, cy = self.width() / 2, self.height() / 2
            painter.setPen(QPen(Qt.NoPen))
            painter.setBrush(QBrush(QColor(68, 68, 68)))
            painter.drawEllipse(cx - 7, cy - 7, 14, 14)
            pen = QPen(QColor(255, 255, 255))
            pen.setWidthF(1.6)
            painter.setPen(pen)
            painter.drawLine(cx - 2.8, cy - 2.8, cx + 2.8, cy + 2.8)
            painter.drawLine(cx - 2.8, cy + 2.8, cx + 2.8, cy - 2.8)
        else:
            icon = action.icon()
            if not icon.isNull():
                size = QSize(16, 16)
                rect = QRect((self.width() - 16) // 2, (self.height() - 16) // 2, 16, 16)
                icon.paint(painter, rect)
        painter.end()

    def mousePressEvent(self, event):
        self._q_down = True

    def mouseReleaseEvent(self, event):
        inside = self.rect().contains(event.position().toPoint())
        if self._q_down and inside and event.button() == Qt.LeftButton and not (
                self._q_clear and not self._q_edit._q_text):
            if self._q_clear:
                self._q_edit._q_clear_clicked()
            else:
                self._q_action.trigger()
        self._q_down = False


_SideButton.__name__ = "QToolButton"


class QLineEdit(QWidget):
    textChanged = Signal(str)
    textEdited = Signal(str)
    editingFinished = Signal()
    returnPressed = Signal()
    selectionChanged = Signal()
    cursorPositionChanged = Signal(int, int)
    inputRejected = Signal()

    _auto_styled = True
    _q_box_in_paint = True

    def __init__(self, *args):
        text = ""
        parent = None
        for arg in args:
            if isinstance(arg, str):
                text = arg
            elif isinstance(arg, QWidget):
                parent = arg
        super().__init__(parent)
        self._q_text = ""
        self._q_pos = 0
        self._q_anchor = 0
        self._q_last_pos = -1
        self._q_edited = False
        self._q_hold = ""
        self._q_ph = ""
        self._q_readonly = False
        self._q_echo = int(QLineEdit.Normal)
        self._q_maxlen = 32767
        self._q_align = int(Qt.AlignLeft | Qt.AlignVCenter)
        self._q_validator = None
        self._q_mask = ""
        self._q_frame = True
        self._q_tm = (0, 0, 0, 0)
        self._q_clear_on = False
        self._q_sides = []
        self._q_undo = []
        self._q_redo = []
        self._q_modified = False
        self._q_focus_reason = Qt.OtherFocusReason
        self._q_completer = None
        self._q_drag = True
        self._q_unstyled = isinstance(parent, (QAbstractSpinBox, QComboBox))
        self._q_extra_h = 4 if isinstance(parent, QComboBox) else None
        self._focus_policy = Qt.StrongFocus
        self._policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed, QSizePolicy.LineEdit)
        if text:
            self.setText(text)

    # Style

    def _style(self, sub="", extra=()):
        if self._q_unstyled:
            return _NO_STYLE
        return super()._style(sub, extra)

    def _base_style(self):
        if self._q_unstyled:
            return _NO_STYLE
        return super()._base_style()

    def _q_metrics(self):
        font = self.font()
        return QFontMetrics(font)

    # Text and selection model

    def _q_sel(self):
        a, b = self._q_anchor, self._q_pos
        return (min(a, b), max(a, b)) if a != b else (0, 0)

    def _q_set(self, text, pos, anchor, edited=False, push=True):
        """Set the whole state and emit the signals in the order of Qt."""
        old_text, old_sel = self._q_text, self._q_sel()
        pos = max(0, min(len(text), pos))
        anchor = max(0, min(len(text), anchor))
        self._q_text, self._q_pos, self._q_anchor = text, pos, anchor
        changed = text != old_text
        if changed:
            self._q_modified = True
            self._q_update_side()
            self._rec_dirty()
            self.updateGeometry()
            # Any change counts for editingFinished, one made by setText too.
            self._q_edited = True
            if edited:
                self.textEdited.emit(text)
            self.textChanged.emit(text)
        if self._q_sel() != old_sel:
            self.selectionChanged.emit()
        if self._q_pos != self._q_last_pos:
            old = self._q_last_pos
            self._q_last_pos = self._q_pos
            self.cursorPositionChanged.emit(old, self._q_pos)
        if push and (changed or old_sel != self._q_sel() or True):
            _queue_select(self)
        if changed:
            self.update()

    def _q_select_cmd(self):
        start, end = self._q_anchor, self._q_pos
        if start > end:
            start, end = end, start
        if start == 0 and end == len(self._q_text) and end:
            return {"c": "select", "id": self._id, "s": 0, "e": -1}
        return {"c": "select", "id": self._id, "s": start, "e": end}

    def _q_check(self, text, pos):
        """The text after the validator looked at it, or None when the validator rejects it."""
        validator = self._q_validator
        if validator is None:
            return text, pos
        result = validator.validate(text, pos)
        if _state_of(result) == int(QValidator.Invalid):
            return None
        if isinstance(result, tuple) and len(result) == 3:
            return result[1], result[2]
        return text, pos

    def _q_edit(self, text, pos, anchor=None):
        """A change the user makes: the validator and the length limit apply."""
        if self._q_readonly:
            return False
        if len(text) > self._q_maxlen:
            text = text[:self._q_maxlen]
            pos = min(pos, len(text))
        checked = self._q_check(text, pos)
        if checked is None:
            self.inputRejected.emit()
            return False
        text, pos = checked
        if text != self._q_text:
            self._q_undo.append((self._q_text, self._q_pos))
            del self._q_undo[:-100]
            self._q_redo.clear()
        self._q_set(text, pos, pos if anchor is None else anchor, edited=True)
        return True

    def text(self):
        return self._q_text

    def displayText(self):
        if self._q_echo == int(QLineEdit.Normal):
            return self._q_text
        if self._q_echo == int(QLineEdit.NoEcho):
            return ""
        return "\\u25cf" * len(self._q_text)

    def setText(self, text):
        text = str(text)[:self._q_maxlen]
        if text == self._q_text:
            return
        self._q_undo.clear()
        self._q_redo.clear()
        self._q_set(text, len(text), len(text))

    def clear(self):
        self._q_undo.append((self._q_text, self._q_pos))
        self._q_set("", 0, 0)

    def insert(self, text):
        start, end = self._q_sel()
        if start == end:
            start = end = self._q_pos
        new = self._q_text[:start] + text + self._q_text[end:]
        self._q_edit(new, start + len(text))

    def backspace(self):
        start, end = self._q_sel()
        if start != end:
            self._q_edit(self._q_text[:start] + self._q_text[end:], start)
        elif self._q_pos > 0:
            self._q_edit(self._q_text[:self._q_pos - 1] + self._q_text[self._q_pos:], self._q_pos - 1)

    def del_(self):
        start, end = self._q_sel()
        if start != end:
            self._q_edit(self._q_text[:start] + self._q_text[end:], start)
        elif self._q_pos < len(self._q_text):
            self._q_edit(self._q_text[:self._q_pos] + self._q_text[self._q_pos + 1:], self._q_pos)

    def placeholderText(self):
        return self._q_ph

    def setPlaceholderText(self, text):
        self._q_ph = str(text)
        self._rec_dirty()

    def maxLength(self):
        return self._q_maxlen

    def setMaxLength(self, length):
        self._q_maxlen = int(length)
        if len(self._q_text) > self._q_maxlen:
            self.setText(self._q_text[:self._q_maxlen])
        self._rec_dirty()

    def isReadOnly(self):
        return self._q_readonly

    def setReadOnly(self, on):
        self._q_readonly = bool(on)
        self._rec_dirty()

    def echoMode(self):
        return QEnum(self._q_echo, "", "EchoMode") if False else QLineEdit.EchoMode(self._q_echo)

    def setEchoMode(self, mode):
        self._q_echo = int(mode)
        self._rec_dirty()

    def alignment(self):
        return QEnum(self._q_align, "", "AlignmentFlag")

    def setAlignment(self, alignment):
        self._q_align = int(alignment)
        self._rec_dirty()
        self.update()

    def validator(self):
        return self._q_validator

    def setValidator(self, validator):
        self._q_validator = validator

    def hasAcceptableInput(self):
        validator = self._q_validator
        if validator is None:
            return True
        return _state_of(validator.validate(self._q_text, self._q_pos)) == int(QValidator.Acceptable)

    def _q_fixup(self):
        if self.hasAcceptableInput():
            return True
        validator = self._q_validator
        fixed = validator.fixup(self._q_text)
        if fixed is not None and fixed != self._q_text:
            self.setText(fixed)
        return self.hasAcceptableInput()

    def inputMask(self):
        return self._q_mask

    def setInputMask(self, mask):
        self._q_mask = str(mask)

    def isModified(self):
        return self._q_modified

    def setModified(self, on):
        self._q_modified = bool(on)

    def hasFrame(self):
        return self._q_frame

    def setFrame(self, on):
        self._q_frame = bool(on)
        self.update()
        self.updateGeometry()

    def dragEnabled(self):
        return self._q_drag

    def setDragEnabled(self, on):
        self._q_drag = bool(on)

    def completer(self):
        return self._q_completer

    def setCompleter(self, completer):
        self._q_completer = completer

    def setCursorMoveStyle(self, style):
        pass

    def textMargins(self):
        l, t, r, b = self._q_tm
        return QMargins(l, t, r, b)

    def setTextMargins(self, *args):
        if len(args) == 1:
            m = args[0]
            args = (m.left(), m.top(), m.right(), m.bottom())
        self._q_tm = tuple(int(a) for a in args)
        self._rec_dirty()
        self._q_layout_sides()
        self.updateGeometry()

    # Cursor and selection

    def cursorPosition(self):
        return self._q_pos

    def setCursorPosition(self, pos):
        pos = max(0, min(len(self._q_text), int(pos)))
        self._q_set(self._q_text, pos, pos)

    def cursorForward(self, mark, steps=1):
        self._q_move(self._q_pos + steps, mark)

    def cursorBackward(self, mark, steps=1):
        self._q_move(self._q_pos - steps, mark)

    def cursorWordForward(self, mark):
        self._q_move(_word_end(self._q_text, self._q_pos), mark)

    def cursorWordBackward(self, mark):
        self._q_move(_word_start(self._q_text, self._q_pos), mark)

    def home(self, mark):
        self._q_move(0, mark)

    def end(self, mark):
        self._q_move(len(self._q_text), mark)

    def _q_move(self, pos, mark, push=True):
        pos = max(0, min(len(self._q_text), pos))
        self._q_set(self._q_text, pos, self._q_anchor if mark else pos, push=push)

    def selectAll(self):
        self._q_set(self._q_text, len(self._q_text), 0)

    def deselect(self):
        self._q_set(self._q_text, self._q_pos, self._q_pos)

    def setSelection(self, start, length):
        n = len(self._q_text)
        if start < 0 or start > n:
            return
        end = max(0, min(n, start + length))
        if length < 0:
            self._q_set(self._q_text, max(0, start + length), start)
            self._q_set(self._q_text, max(0, start + length), start)
            return
        self._q_set(self._q_text, end, start)

    def hasSelectedText(self):
        return self._q_anchor != self._q_pos

    def selectedText(self):
        a, b = self._q_sel()
        return self._q_text[a:b]

    def selectionStart(self):
        return self._q_sel()[0] if self.hasSelectedText() else -1

    def selectionEnd(self):
        return self._q_sel()[1] if self.hasSelectedText() else -1

    def selectionLength(self):
        a, b = self._q_sel()
        return b - a

    def cursorPositionAt(self, pos):
        return self._q_index_at(pos.x())

    def cursorRect(self):
        x = self._q_text_origin() + self._q_metrics().horizontalAdvance(self.displayText()[:self._q_pos])
        return QRect(x, 6, 10, self._q_metrics().height() + 1)

    def _q_text_origin(self):
        l, t, r, b = self._q_pad()
        text_w = self._q_metrics().horizontalAdvance(self.displayText())
        avail = self.width() - l - r
        if self._q_align & int(Qt.AlignRight):
            return l + max(0, avail - text_w)
        if self._q_align & int(Qt.AlignHCenter):
            return l + max(0, (avail - text_w) // 2)
        return l

    def _q_index_at(self, x):
        shown = self.displayText()
        metrics = self._q_metrics()
        x -= self._q_text_origin()
        best, last = 0, 0
        for i in range(1, len(shown) + 1):
            w = metrics.horizontalAdvance(shown[:i])
            if x < (last + w) / 2:
                return i - 1
            last = w
        return len(shown)

    # Clipboard and undo

    def copy(self):
        if self.hasSelectedText() and self._q_echo == int(QLineEdit.Normal):
            QApplication.clipboard().setText(self.selectedText())

    def cut(self):
        if self.hasSelectedText() and not self._q_readonly:
            self.copy()
            self.backspace()

    def paste(self):
        text = QApplication.clipboard().text()
        if text and not self._q_readonly:
            self.insert(text.replace("\n", " "))

    def undo(self):
        if self._q_undo and not self._q_readonly:
            self._q_redo.append((self._q_text, self._q_pos))
            text, pos = self._q_undo.pop()
            self._q_set(text, pos, pos)

    def redo(self):
        if self._q_redo and not self._q_readonly:
            self._q_undo.append((self._q_text, self._q_pos))
            text, pos = self._q_redo.pop()
            self._q_set(text, pos, pos)

    def isUndoAvailable(self):
        return bool(self._q_undo)

    def isRedoAvailable(self):
        return bool(self._q_redo)

    # Side widgets

    def isClearButtonEnabled(self):
        return self._q_clear_on

    def setClearButtonEnabled(self, on):
        on = bool(on)
        if on == self._q_clear_on:
            return
        self._q_clear_on = on
        if on:
            action = QAction(self)
            action.setObjectName("_q_qlineeditclearaction")
            self._q_add_side(action, True, True)
        else:
            for entry in list(self._q_sides):
                if entry[2]:
                    self._q_drop_side(entry)
        self._q_update_side()

    def addAction(self, *args):
        position = args[-1] if len(args) > 1 and isinstance(args[-1], QEnum) and args[-1].etype == "ActionPosition" else None
        if position is None:
            return super().addAction(*args)
        first = args[0]
        action = first if isinstance(first, QAction) else QAction(first, "", self)
        super().addAction(action)
        self._q_add_side(action, int(position) == int(QLineEdit.TrailingPosition), False)
        return action

    def removeAction(self, action):
        for entry in list(self._q_sides):
            if entry[0] is action:
                self._q_drop_side(entry)
        super().removeAction(action)

    def _q_add_side(self, action, trailing, clear):
        button = _SideButton(self, action, trailing, clear)
        self._q_sides.append((action, trailing, clear, button))
        self._q_update_side()
        self.updateGeometry()

    def _q_drop_side(self, entry):
        self._q_sides.remove(entry)
        entry[3].setParent(None)
        entry[3].deleteLater()
        self._rec_dirty()
        self.updateGeometry()

    def _q_side_visible(self, entry):
        if entry[2]:
            return bool(self._q_text)
        return entry[0].isVisible()

    def _q_update_side(self):
        for entry in self._q_sides:
            entry[3].setVisible(True if entry[2] else entry[0].isVisible())
            entry[3].update()
        self._q_layout_sides()
        self._rec_dirty()
        self.updateGeometry()

    def _q_layout_sides(self):
        lead = trail = 0
        y = (self.height() - _SIDE_HEIGHT) // 2
        for entry in self._q_sides:
            button = entry[3]
            if not entry[2] and not entry[0].isVisible():
                continue
            if entry[1]:
                button.move(self.width() - 4 - _SIDE_WIDTH - _SIDE_DELTA * trail, y)
                trail += 1
            else:
                button.move(4 + _SIDE_DELTA * lead, y)
                lead += 1

    def _q_side_counts(self):
        lead = trail = 0
        for entry in self._q_sides:
            if self._q_side_visible(entry):
                if entry[1]:
                    trail += 1
                else:
                    lead += 1
        return lead, trail

    def _q_clear_clicked(self):
        if self._q_text:
            self.clear()
            self.textEdited.emit("")

    def resizeEvent(self, event):
        self._q_layout_sides()
        super().resizeEvent(event)

    # Geometry and the page

    def _q_pad(self):
        """Distance of the native element from the left, top, right and bottom edge."""
        style = self._base_style()
        lead, trail = self._q_side_counts()
        tl, tt, tr, tb = self._q_tm
        if _is_box(style):
            top, right, bottom, left = style.insets()
            return (int(left) + 2 + tl + _SIDE_DELTA * lead, int(top) + tt,
                    int(right) + 2 + tr + _SIDE_DELTA * trail, int(bottom) + tb)
        frame = 1 if self._q_frame else 0
        return (frame + 2 + tl + _SIDE_DELTA * lead, frame + 2 + tt, frame + 2 + tr + _SIDE_DELTA * trail,
                frame + 2 + tb)

    def _native(self):
        style = self._base_style()
        record = {"kind": "input", "text": self._q_text, "ph": self._q_ph, "ro": self._q_readonly,
                  "en": self.isEnabled(), "pw": self._q_echo != int(QLineEdit.Normal) and not (
                      self._q_echo == int(QLineEdit.PasswordEchoOnEdit) and GUI.focus is self),
                  "align": _ALIGN_H.get(self._q_align & 0xF & ~int(Qt.AlignLeft) & 0xFF, "left"),
                  "font": self.font()._css(), "pad": list(self._q_pad()),
                  "maxlen": self._q_maxlen if self._q_maxlen < 32767 else 0, "mode": ""}
        record.update(_native_colors(self, self._style()))
        if self._q_align & int(Qt.AlignRight):
            record["align"] = "right"
        elif self._q_align & int(Qt.AlignHCenter):
            record["align"] = "center"
        else:
            record["align"] = "left"
        return record

    def _native_focus(self):
        return True

    def _focus_cmd(self):
        if self._q_focus_reason == Qt.MouseFocusReason:
            return None
        return self._q_select_cmd()

    def focusInEvent(self, event):
        reason = event.reason()
        self._q_focus_reason = reason
        if reason in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason) and not self._q_readonly:
            self.selectAll()
        elif reason == Qt.TabFocusReason:
            self.selectAll()
        super().focusInEvent(event)

    def focusOutEvent(self, event):
        reason = event.reason()
        if reason not in (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason):
            self.deselect()
        if reason != Qt.PopupFocusReason and self._q_edited:
            self._q_edited = False
            if self.hasAcceptableInput() or self._q_fixup():
                self.editingFinished.emit()
        super().focusOutEvent(event)

    def _host_text(self, text, start, end):
        if text != self._q_text:
            if len(text) > self._q_maxlen:
                text = text[:self._q_maxlen]
            checked = self._q_check(text, end)
            if checked is None:
                self.inputRejected.emit()
                self._rec_dirty()
                _queue_select(self)
                return
            text, end = checked
            self._q_undo.append((self._q_text, self._q_pos))
            self._q_redo.clear()
            self._q_set(text, end, start, edited=True, push=checked[0] != text)
            self._q_edited = True
        else:
            self._q_set(text, end, start, push=False)

    def mousePressEvent(self, event):
        self._q_focus_reason = Qt.MouseFocusReason
        if event.button() == Qt.LeftButton:
            index = self._q_index_at(event.position().x())
            self._q_move(index, bool(int(event.modifiers()) & _SHIFT), push=False)

    def mouseMoveEvent(self, event):
        if int(event.buttons()) & int(Qt.LeftButton):
            self._q_move(self._q_index_at(event.position().x()), True, push=False)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            pos = self._q_index_at(event.position().x())
            text = self._q_text
            start = _word_start(text, pos) if pos > 0 and text[pos - 1:pos].isalnum() else pos
            end = pos
            while end < len(text) and (text[end].isalnum() or text[end] == "_"):
                end += 1
            self._q_set(text, end, start, push=False)

    def keyPressEvent(self, event):
        key = int(event.key())
        mods = int(event.modifiers())
        ctrl = bool(mods & _CTRL)
        shift = bool(mods & _SHIFT)
        text = self._q_text
        if key in (_K["Return"], _K["Enter"]):
            if self.hasAcceptableInput() or self._q_fixup():
                self.returnPressed.emit()
                self._q_edited = False
                self.editingFinished.emit()
            event.ignore()
            return
        if key == _K["A"] and ctrl:
            self.selectAll()
        elif key == _K["C"] and ctrl:
            self.copy()
        elif key == _K["X"] and ctrl:
            self.cut()
        elif key == _K["V"] and ctrl:
            self.paste()
        elif key == _K["Z"] and ctrl and not shift:
            self.undo()
        elif (key == _K["Y"] and ctrl) or (key == _K["Z"] and ctrl and shift):
            self.redo()
        elif key == _K["Backspace"]:
            if ctrl and not self.hasSelectedText():
                self._q_edit(text[:_word_start(text, self._q_pos)] + text[self._q_pos:], _word_start(text, self._q_pos))
            else:
                self.backspace()
        elif key == _K["Delete"]:
            if ctrl and not self.hasSelectedText():
                self._q_edit(text[:self._q_pos] + text[_word_end(text, self._q_pos):], self._q_pos)
            else:
                self.del_()
        elif key == _K["Left"]:
            start, end = self._q_sel()
            if self.hasSelectedText() and not shift:
                self._q_move(start, False)
            else:
                self._q_move(_word_start(text, self._q_pos) if ctrl else self._q_pos - 1, shift)
        elif key == _K["Right"]:
            start, end = self._q_sel()
            if self.hasSelectedText() and not shift:
                self._q_move(end, False)
            else:
                self._q_move(_word_end(text, self._q_pos) if ctrl else self._q_pos + 1, shift)
        elif key == _K["Home"]:
            self._q_move(0, shift)
        elif key == _K["End"]:
            self._q_move(len(text), shift)
        elif event.text() and not mods & (_CTRL | _ALT | _META) and event.text() >= " " and event.text() != "\x7f":
            self.insert(event.text())
        else:
            event.ignore()

    def contextMenuEvent(self, event):
        event.accept()

    def _q_sizes(self):
        style = self._base_style()
        metrics = self._q_metrics()
        tl, tt, tr, tb = self._q_tm
        lead, trail = self._q_side_counts()
        side = _SIDE_DELTA * (lead + trail)
        h = max(metrics.height(), 14) + 2 + tt + tb
        w = metrics.horizontalAdvance("x") * 17 + 4 + tl + tr + side
        min_w = metrics.maxWidth() + 4 + tl + tr + side
        min_h = metrics.height() + max(2, metrics.leading()) + tt + tb
        if _is_box(style):
            return _boxed(style, w, h), _boxed(style, min_w, min_h)
        frame = 2 if self._q_frame else 0
        extra = self._q_extra_h if self._q_extra_h is not None else (0 if GUI.app_sheet_text else 4)
        return (w + frame, h + extra + frame), (min_w + frame, min_h + extra + frame)

    def sizeHint(self):
        return QSize(*self._q_sizes()[0])

    def minimumSizeHint(self):
        return QSize(*self._q_sizes()[1])

    def paintEvent(self, event):
        style = self._style()
        if _is_box(style) or self._q_unstyled:
            return
        painter = QPainter(self)
        palette = self.palette()
        rect = QRect(0, 0, self.width(), self.height())
        if self._q_frame:
            focus = GUI.focus is self
            outline = palette.color(QPalette.Highlight) if focus else palette.color(QPalette.Window).darker(140)
            painter.setPen(QPen(outline))
            painter.setBrush(QBrush(palette.color(QPalette.Base)))
            painter.drawRoundedRect(0.5, 0.5, rect.width() - 1, rect.height() - 1, 2, 2)
        painter.end()


# Combo boxes

_ROLE_DISPLAY, _ROLE_DECORATION, _ROLE_EDIT, _ROLE_TOOLTIP, _ROLE_USER = 0, 1, 2, 3, int(Qt.UserRole)
_MATCH_EXACT, _MATCH_CONTAINS, _MATCH_STARTS, _MATCH_ENDS = 0, 1, 2, 3
_MATCH_CASE = int(Qt.MatchCaseSensitive)
_URL = re.compile(r"url\(\s*['\"]?([^'\")]*)['\"]?\s*\)")


_ITEM_ENABLED = int(Qt.ItemIsEnabled)
_ITEM_SELECTABLE = int(Qt.ItemIsSelectable)


class _Item:
    __slots__ = ("text", "icon", "data", "separator", "flags")

    def __init__(self, text="", icon=None, data=None, separator=False):
        self.text = text
        self.icon = icon
        self.data = {} if data is None else {_ROLE_USER: data}
        self.separator = separator
        self.flags = 0 if separator else _ITEM_ENABLED | _ITEM_SELECTABLE

    def pickable(self):
        return self.flags & _ITEM_ENABLED and self.flags & _ITEM_SELECTABLE


class _ComboRow(QtBase):
    """One row as the model of a combo box hands it out: what QStandardItem is in Qt."""

    def __init__(self, combo, item):
        self._q_combo = combo
        self._q_item = item

    def row(self):
        for row, item in enumerate(self._q_combo._q_items):
            if item is self._q_item:
                return row
        return -1

    def text(self):
        return self._q_item.text

    def setText(self, text):
        self._q_combo.setItemText(self.row(), text)

    def icon(self):
        return self._q_item.icon if self._q_item.icon is not None else QIcon()

    def setIcon(self, icon):
        self._q_combo.setItemIcon(self.row(), icon)

    def data(self, role=_ROLE_USER + 1):
        return self._q_combo.itemData(self.row(), role)

    def setData(self, value, role=_ROLE_USER + 1):
        self._q_combo.setItemData(self.row(), value, role)

    def flags(self):
        return Qt.ItemFlag(self._q_item.flags)

    def setFlags(self, flags):
        self._q_item.flags = int(flags)
        self._q_combo.update()

    def isEnabled(self):
        return bool(self._q_item.flags & _ITEM_ENABLED)

    def setEnabled(self, on):
        self.setFlags(self._q_item.flags | _ITEM_ENABLED if on else self._q_item.flags & ~_ITEM_ENABLED)

    def isSelectable(self):
        return bool(self._q_item.flags & _ITEM_SELECTABLE)

    def setSelectable(self, on):
        self.setFlags(self._q_item.flags | _ITEM_SELECTABLE if on else self._q_item.flags & ~_ITEM_SELECTABLE)


class _ComboModel(QAbstractListModel):
    """The rows of a combo box as a model, for delegates and for code that reaches a row through `item()`."""

    def __init__(self, combo):
        super().__init__(combo)
        self._q_combo = combo

    def rowCount(self, parent=None):
        return 0 if isinstance(parent, QModelIndex) and parent.isValid() else len(self._q_combo._q_items)

    def data(self, index, role=_ROLE_DISPLAY):
        return self._q_combo.itemData(index.row(), role) if index.isValid() else None

    def setData(self, index, value, role=_ROLE_EDIT):
        if not index.isValid():
            return False
        self._q_combo.setItemData(index.row(), value, role)
        return True

    def flags(self, index):
        items = self._q_combo._q_items
        return Qt.ItemFlag(items[index.row()].flags if index.isValid() and index.row() < len(items) else 0)

    def item(self, row, column=0):
        items = self._q_combo._q_items
        return _ComboRow(self._q_combo, items[row]) if 0 <= row < len(items) and column == 0 else None


class _ComboPopup(QWidget):
    """The list a combo box opens: a window of its own that paints the rows."""

    _class_names = ("QListView", "QAbstractItemView", "QAbstractScrollArea", "QFrame", "QWidget", "QObject")

    def __init__(self, combo):
        super().__init__(combo, Qt.Popup)
        self._q_combo = combo
        self._q_hot = combo._q_current
        self._q_top = 0
        self._q_visible_rows = 0
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._auto_styled = True

    def _q_row_height(self):
        item = self._base_style_of("item")
        metrics = QFontMetrics(self.font())
        if item.is_empty():
            return metrics.height() + 8
        return _boxed(item, 0, metrics.height())[1]

    def _base_style_of(self, sub):
        return self._style(sub)

    def _q_frame(self):
        top, right, bottom, left = self._base_style().insets()
        return int(top)

    def _q_place(self):
        combo = self._q_combo
        rows = len(combo._q_items)
        row_h = self._q_row_height()
        frame = self._q_frame()
        metrics = QFontMetrics(self.font())
        widest = max([metrics.horizontalAdvance(i.text) for i in combo._q_items] or [0])
        pad = self._style("item").padding()
        width = max(combo.width(), widest + int(pad[1] + pad[3]) + 2 * frame + 18)
        screen = GUI.screen_size()
        full = rows * row_h + 2 * frame
        screen_h = screen.height()
        height = min(full, screen_h)
        origin = combo.mapToGlobal(QPoint(0, 0))
        y = origin.y() - max(0, combo._q_current) * row_h
        if y + height > screen_h:
            y = screen_h - height
        if y < 0:
            y = 2
        self._q_top = 0
        self._q_visible_rows = (height - 2 * frame) // row_h
        if combo._q_current >= self._q_visible_rows:
            self._q_top = min(combo._q_current - self._q_visible_rows + 1, rows - self._q_visible_rows)
        self.setGeometry(origin.x(), y, width, height)

    def _q_row_at(self, y):
        frame = self._q_frame()
        y = int(y)
        row = (y - frame) // self._q_row_height() + self._q_top
        count = len(self._q_combo._q_items)
        return row if 0 <= row < count and y >= frame else -1

    def _q_set_hot(self, row):
        if row == self._q_hot or row < 0 or not self._q_combo._q_items[row].pickable():
            return
        self._q_hot = row
        if row < self._q_top:
            self._q_top = row
        elif row >= self._q_top + self._q_visible_rows:
            self._q_top = row - self._q_visible_rows + 1
        self.update()
        self._q_combo._q_emit_highlighted(row)

    def paintEvent(self, event):
        combo = self._q_combo
        painter = QPainter(self)
        frame = self._q_frame()
        row_h = self._q_row_height()
        view = self._style()
        item_style = self._style("item")
        painter.setFont(self.font())
        text_color = view.color("color") or self.palette().color(QPalette.Text)
        sel_bg = view.color("selection-background-color") or self.palette().color(QPalette.Highlight)
        sel_fg = view.color("selection-color") or self.palette().color(QPalette.HighlightedText)
        pad = item_style.padding()
        metrics = QFontMetrics(self.font())
        delegate = combo._q_item_delegate
        y = frame
        for row in range(self._q_top, len(combo._q_items)):
            if y + row_h > self.height() - frame + 1:
                break
            item = combo._q_items[row]
            rect = QRect(frame, y, self.width() - 2 * frame, row_h)
            if item.separator:
                painter.setPen(QPen(self.palette().color(QPalette.Mid)))
                painter.drawLine(rect.left() + 4, rect.center().y(), rect.right() - 4, rect.center().y())
            elif delegate is not None:
                painter.save()
                delegate.paint(painter, self._q_row_option(row, rect), combo.model().index(row, 0))
                painter.restore()
                painter.setFont(self.font())
            else:
                if row == self._q_hot:
                    painter.fillRect(rect, sel_bg)
                painter.setPen(QPen(sel_fg if row == self._q_hot else text_color))
                left = rect.left() + int(pad[3])
                if item.icon is not None and not item.icon.isNull():
                    item.icon.paint(painter, QRect(left, rect.top() + (row_h - 16) // 2, 16, 16))
                    left += 20
                text = metrics.elidedText(item.text, Qt.ElideRight, rect.right() - int(pad[1]) - left + 1)
                painter.drawText(QRect(left, rect.top(), rect.right() - left, row_h), int(Qt.AlignLeft | Qt.AlignVCenter), text)
            y += row_h
        painter.end()

    def _q_row_option(self, row, rect):
        from ._style import QStyle, QStyleOptionViewItem
        item = self._q_combo._q_items[row]
        option = QStyleOptionViewItem()
        option.initFrom(self)
        option.rect = rect
        option.font = self.font()
        option.fontMetrics = QFontMetrics(option.font)
        option.widget = self
        option.showDecorationSelected = True
        option.displayAlignment = Qt.AlignLeft | Qt.AlignVCenter
        option.textElideMode = Qt.ElideRight
        state = int(option.state) & ~int(QStyle.State_Enabled | QStyle.State_Selected | QStyle.State_MouseOver
                                         | QStyle.State_HasFocus)
        if item.flags & _ITEM_ENABLED:
            state |= int(QStyle.State_Enabled)
        if row == self._q_hot:
            state |= int(QStyle.State_Selected)
        option.state = QStyle.StateFlag(state)
        return option

    def _q_step_hot(self, start, step):
        """The row to go to from `start` in direction `step`: the nearest one that can be picked."""
        items = self._q_combo._q_items
        row = max(0, min(len(items) - 1, start))
        while 0 <= row < len(items) and not items[row].pickable():
            row += step
        if 0 <= row < len(items):
            self._q_set_hot(row)

    def mouseMoveEvent(self, event):
        self._q_set_hot(self._q_row_at(event.position().y()))

    def mousePressEvent(self, event):
        self._q_set_hot(self._q_row_at(event.position().y()))

    def mouseReleaseEvent(self, event):
        row = self._q_row_at(event.position().y())
        if row >= 0 and self._q_combo._q_items[row].pickable():
            self._q_combo._q_pick(row)

    def wheelEvent(self, event):
        step = -1 if event.angleDelta().y() > 0 else 1
        limit = max(0, len(self._q_combo._q_items) - self._q_visible_rows)
        self._q_top = max(0, min(limit, self._q_top + step))
        self.update()
        event.accept()

    def keyPressEvent(self, event):
        key = int(event.key())
        count = len(self._q_combo._q_items)
        hot = self._q_hot
        if key in (_K["Return"], _K["Enter"], _K["Space"]):
            if hot >= 0:
                self._q_combo._q_pick(hot)
        elif key == _K["Escape"]:
            self._q_combo.hidePopup()
        elif key == _K["Up"]:
            self._q_step_hot(hot - 1, -1)
        elif key == _K["Down"]:
            self._q_step_hot(hot + 1, 1)
        elif key == _K["PageUp"]:
            self._q_step_hot(hot - max(1, self._q_visible_rows - 1), -1)
        elif key == _K["PageDown"]:
            self._q_step_hot(hot + max(1, self._q_visible_rows - 1), 1)
        elif key == _K["Home"]:
            self._q_step_hot(0, 1)
        elif key == _K["End"]:
            self._q_step_hot(count - 1, -1)
        elif key == _K["F4"] or (key == _K["Up"] and int(event.modifiers()) & _ALT):
            self._q_combo.hidePopup()
        event.accept()

    def hideEvent(self, event):
        if self._q_combo._q_popup is self:
            self._q_combo._q_popup = None
        super().hideEvent(event)


class QComboBox(QWidget):
    activated = Signal(int)
    textActivated = Signal(str)
    highlighted = Signal(int)
    textHighlighted = Signal(str)
    currentIndexChanged = Signal(int)
    currentTextChanged = Signal(str)
    editTextChanged = Signal(str)

    _auto_styled = True
    _q_box_in_paint = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_items = []
        self._q_current = -1
        self._q_editable = False
        self._q_line = None
        self._q_max_visible = 10
        self._q_max_count = 2147483647
        self._q_insert = int(QComboBox.InsertAtBottom)
        self._q_adjust = int(QComboBox.AdjustToContentsOnFirstShow)
        self._q_min_chars = 0
        self._q_icon_size = QSize(16, 16)
        self._q_duplicates = False
        self._q_frame = True
        self._q_ph = ""
        self._q_popup = None
        self._q_search = ""
        self._q_search_at = 0
        self._q_column = 0
        self._q_completer = None
        self._q_text_now = ""
        self._focus_policy = Qt.WheelFocus
        self._policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed, QSizePolicy.ComboBox)

    # Items

    def count(self):
        return len(self._q_items)

    def _q_text_at(self, index):
        return self._q_items[index].text if 0 <= index < len(self._q_items) else ""

    def _q_commit(self, prev_item, prev_index, prev_text):
        """Emit what a change of the items or of the current item calls for."""
        item = self._q_items[self._q_current] if 0 <= self._q_current < len(self._q_items) else None
        text = item.text if item is not None else ""
        if self._q_editable:
            if self._q_line is not None and (item is not None or self._q_current < 0) and \
                    (item is not prev_item or text != prev_text):
                self._q_line.setText(text) if self._q_line.text() != text else None
            elif item is not prev_item and self._q_line is not None:
                self._q_line.setText(text)
            if self._q_current != prev_index or item is not prev_item:
                if item is not prev_item and item is not None:
                    self._q_emit_highlighted(self._q_current)
                self.currentIndexChanged.emit(self._q_current)
            return
        if item is not prev_item and item is not None:
            self._q_emit_highlighted(self._q_current)
        if self._q_current != prev_index or item is not prev_item:
            self.currentIndexChanged.emit(self._q_current)
        if text != prev_text:
            self.currentTextChanged.emit(text)
        self.update()

    def _q_state(self):
        item = self._q_items[self._q_current] if 0 <= self._q_current < len(self._q_items) else None
        return item, self._q_current, item.text if item is not None else ""

    def _q_emit_highlighted(self, row):
        self.highlighted.emit(row)
        self.textHighlighted.emit(self._q_text_at(row))

    def insertItem(self, index, *args):
        icon = None
        if len(args) >= 2 and isinstance(args[0], QIcon):
            icon, text = args[0], args[1]
            data = args[2] if len(args) > 2 else None
        else:
            text = args[0]
            data = args[1] if len(args) > 1 else None
        if len(self._q_items) >= self._q_max_count:
            return
        state = self._q_state()
        index = len(self._q_items) if index < 0 or index > len(self._q_items) else index
        self._q_items.insert(index, _Item(str(text), icon, data))
        if self._q_current >= index and self._q_current >= 0:
            self._q_current += 1
        elif self._q_current < 0:
            self._q_current = 0
        self._q_changed()
        self._q_commit(*state)

    def addItem(self, *args):
        self.insertItem(len(self._q_items), *args)

    def addItems(self, texts):
        for text in texts:
            self.addItem(text)

    def insertItems(self, index, texts):
        for offset, text in enumerate(texts):
            self.insertItem(index + offset, text)

    def insertSeparator(self, index):
        state = self._q_state()
        index = len(self._q_items) if index < 0 or index > len(self._q_items) else index
        self._q_items.insert(index, _Item("", None, None, True))
        if self._q_current >= index and self._q_current >= 0:
            self._q_current += 1
        self._q_changed()
        self._q_commit(*state)

    def removeItem(self, index):
        if not 0 <= index < len(self._q_items):
            return
        state = self._q_state()
        del self._q_items[index]
        if index < self._q_current:
            self._q_current -= 1
        elif index == self._q_current:
            self._q_current = min(index, len(self._q_items) - 1)
        self._q_changed()
        self._q_commit(*state)

    def clear(self):
        state = self._q_state()
        self._q_items = []
        self._q_current = -1
        self._q_changed()
        self._q_commit(*state)

    def _q_changed(self):
        self._q_hint = None
        self.updateGeometry()
        self.update()

    def itemText(self, index):
        return self._q_text_at(index)

    def setItemText(self, index, text):
        if 0 <= index < len(self._q_items):
            state = self._q_state()
            self._q_items[index].text = str(text)
            self._q_changed()
            if index == self._q_current:
                self._q_commit(*state)

    def itemIcon(self, index):
        icon = self._q_items[index].icon if 0 <= index < len(self._q_items) else None
        return icon if icon is not None else QIcon()

    def setItemIcon(self, index, icon):
        if 0 <= index < len(self._q_items):
            self._q_items[index].icon = icon
            self._q_changed()

    def itemData(self, index, role=_ROLE_USER):
        if not 0 <= index < len(self._q_items):
            return None
        role = int(role)
        item = self._q_items[index]
        if role in (_ROLE_DISPLAY, _ROLE_EDIT):
            return item.text
        if role == _ROLE_DECORATION:
            return item.icon
        return item.data.get(role)

    def setItemData(self, index, value, role=_ROLE_USER):
        if not 0 <= index < len(self._q_items):
            return
        role = int(role)
        item = self._q_items[index]
        if role in (_ROLE_DISPLAY, _ROLE_EDIT):
            self.setItemText(index, value)
        elif role == _ROLE_DECORATION:
            item.icon = value
            self._q_changed()
        else:
            item.data[role] = value

    def findText(self, text, flags=None):
        flags = int(Qt.MatchExactly | Qt.MatchCaseSensitive) if flags is None else int(flags)
        mode = flags & 0xF
        if mode == 8:
            mode = _MATCH_EXACT
        needle = text if flags & _MATCH_CASE else text.lower()
        for i, item in enumerate(self._q_items):
            hay = item.text if flags & _MATCH_CASE else item.text.lower()
            if (mode == _MATCH_EXACT and hay == needle) or (mode == _MATCH_CONTAINS and needle in hay) or \
                    (mode == _MATCH_STARTS and hay.startswith(needle)) or (mode == _MATCH_ENDS and hay.endswith(needle)):
                return i
        return -1

    def findData(self, data, role=_ROLE_USER, flags=None):
        for i in range(len(self._q_items)):
            if self.itemData(i, role) == data:
                return i
        return -1

    def currentIndex(self):
        return self._q_current

    def currentText(self):
        if self._q_editable and self._q_line is not None:
            return self._q_line.text()
        return self._q_text_at(self._q_current)

    def currentData(self, role=_ROLE_USER):
        return self.itemData(self._q_current, role)

    def setCurrentIndex(self, index):
        index = int(index)
        if not -1 <= index < len(self._q_items) or index == self._q_current:
            return
        state = self._q_state()
        self._q_current = index
        self._q_commit(*state)

    def setCurrentText(self, text):
        if self._q_editable:
            self.setEditText(text)
        else:
            index = self.findText(text)
            if index >= 0:
                self.setCurrentIndex(index)

    def _q_pick(self, index):
        self.hidePopup()
        self._q_activate(index)

    def _q_activate(self, index):
        if index != self._q_current:
            self.setCurrentIndex(index)
        elif self._q_line is not None:
            self._q_line.selectAll()
            self._q_line.setText(self._q_text_at(index))
        self.activated.emit(index)
        self.textActivated.emit(self._q_text_at(index))

    # Settings

    def maxVisibleItems(self):
        return self._q_max_visible

    def setMaxVisibleItems(self, count):
        self._q_max_visible = int(count)

    def maxCount(self):
        return self._q_max_count

    def setMaxCount(self, count):
        self._q_max_count = int(count)
        if len(self._q_items) > count:
            while len(self._q_items) > count:
                self.removeItem(len(self._q_items) - 1)

    def insertPolicy(self):
        return QComboBox.InsertPolicy(self._q_insert)

    def setInsertPolicy(self, policy):
        self._q_insert = int(policy)

    def sizeAdjustPolicy(self):
        return QComboBox.SizeAdjustPolicy(self._q_adjust)

    def setSizeAdjustPolicy(self, policy):
        self._q_adjust = int(policy)
        self._q_changed()

    def minimumContentsLength(self):
        return self._q_min_chars

    def setMinimumContentsLength(self, length):
        self._q_min_chars = int(length)
        self._q_changed()

    def iconSize(self):
        return QSize(self._q_icon_size)

    def setIconSize(self, size):
        self._q_icon_size = QSize(size)
        self._q_changed()

    def duplicatesEnabled(self):
        return self._q_duplicates

    def setDuplicatesEnabled(self, on):
        self._q_duplicates = bool(on)

    def hasFrame(self):
        return self._q_frame

    def setFrame(self, on):
        self._q_frame = bool(on)
        self.update()

    def placeholderText(self):
        return self._q_ph

    def setPlaceholderText(self, text):
        self._q_ph = str(text)
        self._q_changed()

    def modelColumn(self):
        return self._q_column

    def setModelColumn(self, column):
        self._q_column = int(column)

    def completer(self):
        return self._q_completer

    def setCompleter(self, completer):
        self._q_completer = completer

    def validator(self):
        return self._q_line.validator() if self._q_line is not None else None

    def setValidator(self, validator):
        if self._q_line is not None:
            self._q_line.setValidator(validator)

    # Editing

    def isEditable(self):
        return self._q_editable

    def setEditable(self, on):
        on = bool(on)
        if on == self._q_editable:
            return
        self._q_editable = on
        if on:
            self._q_line = QLineEdit(self)
            self._q_line.setFrame(False)
            self._q_wire_line()
        else:
            line, self._q_line = self._q_line, None
            if line is not None:
                line.setParent(None)
                line.deleteLater()
        self._q_layout_line()
        self._q_changed()

    def _q_wire_line(self):
        line = self._q_line
        line._q_unstyled = True
        self.setFocusProxy(line)
        line.setText(self._q_text_at(self._q_current))
        line.textChanged.connect(self._q_line_changed)
        line.returnPressed.connect(self._q_line_return)

    def lineEdit(self):
        return self._q_line

    def setLineEdit(self, edit):
        if not self._q_editable:
            return
        old = self._q_line
        self._q_line = edit
        edit.setParent(self)
        self._q_wire_line()
        if old is not None:
            old.setParent(None)
            old.deleteLater()
        self._q_layout_line()

    def setEditText(self, text):
        if self._q_line is not None:
            self._q_line.setText(text)

    def clearEditText(self):
        if self._q_line is not None:
            self._q_line.clear()

    def _q_line_changed(self, text):
        self.editTextChanged.emit(text)
        self.currentTextChanged.emit(text)

    def _q_line_return(self):
        text = self._q_line.text()
        if self._q_insert != int(QComboBox.NoInsert) and text and \
                (self._q_duplicates or self.findText(text) < 0) and self._q_max_count > len(self._q_items):
            policy = self._q_insert
            index = len(self._q_items)
            if policy == int(QComboBox.InsertAtTop):
                index = 0
            elif policy == int(QComboBox.InsertAtCurrent):
                index = max(0, self._q_current)
            elif policy == int(QComboBox.InsertAfterCurrent):
                index = self._q_current + 1
            elif policy == int(QComboBox.InsertBeforeCurrent):
                index = max(0, self._q_current)
            elif policy == int(QComboBox.InsertAlphabetically):
                index = next((i for i, it in enumerate(self._q_items) if it.text.lower() > text.lower()), index)
            if policy == int(QComboBox.InsertAtCurrent) and 0 <= self._q_current < len(self._q_items):
                self.setItemText(self._q_current, text)
                self._q_emit_activated(self._q_current)
                return
            state = self._q_state()
            self._q_items.insert(index, _Item(text))
            self._q_current = index
            self._q_changed()
            self._q_emit_highlighted(index)
            self.currentIndexChanged.emit(index)
            self._q_emit_activated(index)
            return
        index = self.findText(text)
        if index >= 0 and index != self._q_current:
            self.setCurrentIndex(index)
            self._q_emit_activated(index)
        elif index >= 0:
            self._q_emit_activated(index)

    def _q_emit_activated(self, index):
        self.activated.emit(index)
        self.textActivated.emit(self._q_text_at(index))

    # Popup

    def showPopup(self):
        if self._q_popup is not None or not self._q_items or not self.isVisible():
            return
        popup = _ComboPopup(self)
        self._q_popup = popup
        popup._q_place()
        popup.show()

    def hidePopup(self):
        popup = self._q_popup
        if popup is not None:
            self._q_popup = None
            popup.close()
            popup.deleteLater()

    def view(self):
        return self._q_popup

    _q_item_delegate = None
    _q_model = None

    def setItemDelegate(self, delegate):
        self._q_item_delegate = delegate

    def itemDelegate(self):
        return self._q_item_delegate

    def model(self):
        if self._q_model is None:
            self._q_model = _ComboModel(self)
        return self._q_model

    # Geometry and painting

    def _q_dropdown_width(self):
        sub = self._style("drop-down")
        width = sub.width
        if width is not None:
            return int(width)
        return 0 if _is_box(self._base_style()) and sub.is_empty() and False else (20 if sub.is_empty() else 18)

    def _q_field_rect(self):
        style = self._base_style()
        dd = self._q_dropdown_width()
        if _is_box(style):
            top, right, bottom, left = style.insets()
            return QRect(int(left), int(top), max(0, self.width() - int(left) - int(right) - dd),
                         max(0, self.height() - int(top) - int(bottom)))
        return QRect(2, 2, max(0, self.width() - 4 - dd), max(0, self.height() - 4))

    def _q_arrow_rect(self):
        style = self._base_style()
        dd = self._q_dropdown_width()
        if _is_box(style):
            top, right, bottom, left = style.border_widths()
            return QRect(self.width() - int(right) - dd, int(top), dd,
                         max(0, self.height() - int(top) - int(bottom)))
        return QRect(self.width() - 2 - dd, 2, dd, max(0, self.height() - 4))

    def _q_layout_line(self):
        if self._q_line is not None:
            self._q_line.setGeometry(self._q_field_rect())

    def resizeEvent(self, event):
        self._q_layout_line()
        super().resizeEvent(event)

    def event(self, event):
        if event.type() == QEvent.StyleChange:
            self._q_layout_line()
        return super().event(event)

    def _q_content_width(self):
        metrics = QFontMetrics(self.font())
        policy = self._q_adjust
        width = 0
        has_icon = policy == int(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        if policy != int(QComboBox.AdjustToMinimumContentsLengthWithIcon):
            if not self._q_items:
                width = 7 * metrics.horizontalAdvance("x")
            for item in self._q_items:
                w = metrics.boundingRect(item.text).width()
                if item.icon is not None and not item.icon.isNull():
                    w += self._q_icon_size.width() + 4
                    has_icon = True
                width = max(width, w)
        icon_w = self._q_icon_size.width() + 4 if has_icon else 0
        if self._q_min_chars > 0:
            width = max(width, self._q_min_chars * metrics.horizontalAdvance("X") + icon_w)
        if self._q_ph:
            width = max(width, metrics.horizontalAdvance(self._q_ph))
        return width, max(metrics.height(), 14) + 2

    def _q_sizes(self):
        width, height = self._q_content_width()
        style = self._base_style()
        if _is_box(style):
            dd = self._q_dropdown_width()
            w, h = _boxed(style, width, height)
            return w + dd + 2, h
        return width + 32, height + 6

    def sizeHint(self):
        return QSize(*self._q_sizes())

    def minimumSizeHint(self):
        return QSize(*self._q_sizes())

    def paintEvent(self, event):
        style = self._style()
        painter = QPainter(self)
        palette = self.palette()
        if not _is_box(style):
            rect = QRect(0, 0, self.width(), self.height())
            painter.setPen(QPen(palette.color(QPalette.Window).darker(140)))
            painter.setBrush(QBrush(palette.color(QPalette.Button)))
            painter.drawRoundedRect(0.5, 0.5, rect.width() - 1, rect.height() - 1, 2, 2)
        field = self._q_field_rect()
        if not self._q_editable:
            painter.setFont(self.font())
            metrics = QFontMetrics(self.font())
            text = self._q_text_at(self._q_current)
            color = self._text_color(style)
            if not text and self._q_ph:
                text, color = self._q_ph, palette.color(QPalette.PlaceholderText)
            painter.setPen(QPen(color))
            left = field.left()
            item = self._q_items[self._q_current] if 0 <= self._q_current < len(self._q_items) else None
            if item is not None and item.icon is not None and not item.icon.isNull():
                item.icon.paint(painter, QRect(left, field.top() + (field.height() - 16) // 2, 16, 16))
                left += 20
            text = metrics.elidedText(text, Qt.ElideRight, field.right() - left + 1)
            painter.drawText(QRect(left, field.top(), field.right() - left + 1, field.height()),
                             int(Qt.AlignLeft | Qt.AlignVCenter), text)
        self._q_paint_arrow(painter, style)
        painter.end()

    def _q_paint_arrow(self, painter, style):
        arrow = self._q_arrow_rect()
        sub = self._style("drop-down")
        if not sub.is_empty():
            _qss.draw_box(painter, arrow, sub)
        glyph = self._style("down-arrow")
        image = glyph.raw("image", "")
        match = _URL.search(image)
        width = int(glyph.width or 0)
        height = int(glyph.height or 0)
        if match:
            size = max(width, height, 8)
            target = QRect(arrow.x() + (arrow.width() - size) // 2, arrow.y() + (arrow.height() - size) // 2, size, size)
            pixmap = QPixmap(match.group(1))
            if not pixmap.isNull():
                painter.drawPixmap(target, pixmap)
        elif glyph.is_empty() or image.strip() != "none":
            cx, cy = arrow.center().x() + 0.5, arrow.center().y() + 0.5
            pen = QPen(self._text_color(style))
            pen.setWidthF(1.3)
            painter.setPen(pen)
            painter.drawLine(cx - 3.5, cy - 1.5, cx, cy + 2)
            painter.drawLine(cx, cy + 2, cx + 3.5, cy - 1.5)

    # Input

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self._q_popup is not None:
            self.hidePopup()
        elif not self._q_editable or self._q_arrow_rect().contains(event.position().toPoint()):
            self.setFocus(Qt.MouseFocusReason)
            self.showPopup()

    def _q_step(self, new):
        new = max(0, min(len(self._q_items) - 1, new))
        while 0 <= new < len(self._q_items) and self._q_items[new].separator:
            new += 1 if new >= self._q_current else -1
        if 0 <= new < len(self._q_items) and new != self._q_current:
            self.setCurrentIndex(new)
            self._q_emit_activated(new)

    def keyPressEvent(self, event):
        key = int(event.key())
        mods = int(event.modifiers())
        if key == _K["F4"] or (key == _K["Down"] and mods & _ALT) or (key == _K["Space"] and not self._q_editable
                                                                      and not self._q_search):
            self.showPopup()
        elif key == _K["Up"]:
            self._q_step(self._q_current - 1)
        elif key == _K["Down"]:
            self._q_step(self._q_current + 1)
        elif key == _K["PageUp"]:
            self._q_step(self._q_current - 10)
        elif key == _K["PageDown"]:
            self._q_step(self._q_current + 10)
        elif key == _K["Home"] and not self._q_editable:
            self._q_step(0)
        elif key == _K["End"] and not self._q_editable:
            self._q_step(len(self._q_items) - 1)
        elif not self._q_editable and event.text() and event.text() >= " " and not mods & (_CTRL | _ALT | _META):
            now = GUI.now()
            if now - self._q_search_at > 1000:
                self._q_search = ""
            self._q_search_at = now
            self._q_search += event.text().lower()
            start = self._q_current + 1 if len(self._q_search) == 1 else max(0, self._q_current)
            count = len(self._q_items)
            for offset in range(count):
                row = (start + offset) % count
                if self._q_items[row].text.lower().startswith(self._q_search):
                    self._q_step(row)
                    break
        else:
            event.ignore()

    def wheelEvent(self, event):
        if self._q_popup is not None or not self._q_items:
            return
        delta = event.angleDelta().y()
        if delta:
            self._q_step(self._q_current + (-1 if delta > 0 else 1))
        event.accept()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)


class QFontComboBox(QComboBox):
    currentFontChanged = Signal(QFont)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_filters = int(QFontComboBox.AllFonts)
        self._q_system = int(QFontDatabase.Any)
        self._q_min_width = None
        self.setEditable(True)
        self._q_fill()
        self.currentIndexChanged.connect(lambda index: self.currentFontChanged.emit(self.currentFont()))

    def _q_fill(self):
        families = list(QFontDatabase.families())
        if self._q_filters == int(QFontComboBox.MonospacedFonts):
            families = [f for f in families if QFontDatabase.isFixedPitch(f)]
        self._q_items = [_Item(name) for name in families]
        self._q_current = 0 if self._q_items else -1
        if self._q_line is not None:
            self._q_line.setText(self._q_text_at(self._q_current))
        self._q_min_width = None
        self.updateGeometry()

    def currentFont(self):
        return QFont(self.currentText())

    def setCurrentFont(self, font):
        index = self.findText(font.family(), Qt.MatchFixedString)
        if index < 0:
            index = self.findText(font.family(), Qt.MatchContains)
        if index >= 0:
            self.setCurrentIndex(index)

    def fontFilters(self):
        return QFontComboBox.FontFilter(self._q_filters)

    def setFontFilters(self, filters):
        self._q_filters = int(filters)
        self._q_fill()

    def writingSystem(self):
        return QFontDatabase.WritingSystem(self._q_system)

    def setWritingSystem(self, system):
        self._q_system = int(system)
        self._q_fill()

    def sizeHint(self):
        base = super().sizeHint()
        return QSize(QFontMetrics(self.font()).horizontalAdvance("m") * 14, base.height())

    def minimumSizeHint(self):
        base = super().minimumSizeHint()
        if self._q_min_width is None:
            metrics = QFontMetrics(self.font())
            self._q_min_width = max([metrics.horizontalAdvance(i.text) for i in self._q_items] or [0])
        return QSize(self._q_min_width + base.width() - self._q_content_width()[0], base.height())


# Spin boxes

_SYMBOLS = {"updownarrows": 0, "plusminus": 1, "nobuttons": 2}
_STEP_UP, _STEP_DOWN = 1, 2


class _SpinValidator(QValidator):
    def __init__(self, spin):
        super().__init__(spin)
        self._q_spin = spin

    def validate(self, text, pos):
        return self._q_spin.validate(text, pos)

    def fixup(self, text):
        return self._q_spin.fixup(text)


class QAbstractSpinBox(QWidget):
    editingFinished = Signal()

    _auto_styled = True
    _q_box_in_paint = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_wrap = False
        self._q_tracking = True
        self._q_special = ""
        self._q_prefix = ""
        self._q_suffix = ""
        self._q_symbols = None
        self._q_readonly = False
        self._q_accel = False
        self._q_correction = int(QAbstractSpinBox.CorrectToPreviousValue)
        self._q_frame = True
        self._q_internal = False
        self._q_changed_text = False
        self._q_edited = False
        self._q_down = 0
        self._q_line = QLineEdit(self)
        self._q_line.setObjectName("qt_spinbox_lineedit")
        self._q_line._q_unstyled = True
        self._q_line.setFrame(False)
        self._q_line.setValidator(_SpinValidator(self))
        self._q_line.textChanged.connect(self._q_line_changed)
        self._q_line.textEdited.connect(self._q_line_edited)
        self.setFocusProxy(self._q_line)
        self._focus_policy = Qt.WheelFocus
        self._policy = QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed, QSizePolicy.SpinBox) if hasattr(
            QSizePolicy, "SpinBox") else QSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)

    # Hooks of the value types

    def _q_text_of(self, value):
        return self.textFromValue(value)

    def textFromValue(self, value):
        return str(value)

    def valueFromText(self, text):
        return 0

    def validate(self, text, pos):
        return QValidator.Acceptable, text, pos

    def fixup(self, text):
        return text

    def _q_bounds(self):
        return self._q_min, self._q_max

    # Text

    def _q_full_text(self):
        if self._q_special and self._q_value == self._q_min:
            return self._q_special
        return self._q_prefix + self._q_text_of(self._q_value) + self._q_suffix

    def _q_sync_text(self):
        text = self._q_full_text()
        if self._q_line.text() != text:
            self._q_internal = True
            try:
                self._q_line.setText(text)
            finally:
                self._q_internal = False
        self.updateGeometry()

    def _q_clean(self, text):
        if text == self._q_special and self._q_special:
            return ""
        if self._q_prefix and text.startswith(self._q_prefix):
            text = text[len(self._q_prefix):]
        if self._q_suffix and text.endswith(self._q_suffix):
            text = text[:len(text) - len(self._q_suffix)]
        return text.strip()

    def text(self):
        return self._q_line.text()

    def cleanText(self):
        return self._q_clean(self._q_line.text())

    def prefix(self):
        return self._q_prefix

    def setPrefix(self, prefix):
        self._q_prefix = str(prefix)
        self._q_sync_text()

    def suffix(self):
        return self._q_suffix

    def setSuffix(self, suffix):
        self._q_suffix = str(suffix)
        self._q_sync_text()

    def specialValueText(self):
        return self._q_special

    def setSpecialValueText(self, text):
        self._q_special = str(text)
        self._q_sync_text()

    def _q_line_changed(self, text):
        self.textChanged.emit(text)
        if not self._q_internal:
            self._q_changed_text = True
            if self._q_tracking:
                self._q_interpret(False)

    def _q_line_edited(self, text):
        self._q_edited = True

    def _q_parse(self, text):
        """The value the text stands for, or None."""
        if self._q_special and text == self._q_special:
            return self._q_min
        state = self.validate(text, len(text))
        if _state_of(state) != int(QValidator.Acceptable):
            fixed = self.fixup(text)
            if fixed is not None and fixed != text:
                text = fixed
                state = self.validate(text, len(text))
            if _state_of(state) != int(QValidator.Acceptable):
                return None
        return self.valueFromText(text)

    def _q_interpret(self, rewrite):
        """Take the value of the text. `rewrite` also puts the canonical text back."""
        value = self._q_parse(self._q_line.text())
        if value is not None:
            self._q_assign(value, rewrite)
        elif rewrite:
            self._q_sync_text()
        if rewrite:
            self._q_changed_text = False

    def interpretText(self):
        self._q_interpret(True)

    # Value

    def _q_assign(self, value, rewrite=True):
        value = self._q_clamp(value)
        old = self._q_value
        self._q_value = value
        if rewrite:
            self._q_sync_text()
        if value != old:
            self.valueChanged.emit(value)
            self.update()

    def stepBy(self, steps):
        if self._q_changed_text:
            self._q_interpret(False)
        old = self._q_value
        new = old + self._q_step * steps
        lo, hi = self._q_min, self._q_max
        if self._q_wrap:
            if new > hi:
                new = lo if old == hi else hi
            elif new < lo:
                new = hi if old == lo else lo
        self._q_assign(new, True)
        self._q_line.selectAll()

    def stepUp(self):
        self.stepBy(1)

    def stepDown(self):
        self.stepBy(-1)

    def stepEnabled(self):
        flags = 0
        if self._q_readonly:
            return QAbstractSpinBox.StepEnabledFlag(0)
        if self._q_wrap or self._q_value < self._q_max:
            flags |= _STEP_UP
        if self._q_wrap or self._q_value > self._q_min:
            flags |= _STEP_DOWN
        return QAbstractSpinBox.StepEnabledFlag(flags)

    def selectAll(self):
        self._q_line.selectAll()

    def clear(self):
        self._q_line.clear()

    def lineEdit(self):
        return self._q_line

    def wrapping(self):
        return self._q_wrap

    def setWrapping(self, on):
        self._q_wrap = bool(on)

    def keyboardTracking(self):
        return self._q_tracking

    def setKeyboardTracking(self, on):
        self._q_tracking = bool(on)

    def isReadOnly(self):
        return self._q_readonly

    def setReadOnly(self, on):
        self._q_readonly = bool(on)
        self._q_line.setReadOnly(on)

    def isAccelerated(self):
        return self._q_accel

    def setAccelerated(self, on):
        self._q_accel = bool(on)

    def correctionMode(self):
        return QAbstractSpinBox.CorrectionMode(self._q_correction)

    def setCorrectionMode(self, mode):
        self._q_correction = int(mode)

    def hasFrame(self):
        return self._q_frame

    def setFrame(self, on):
        self._q_frame = bool(on)
        self.update()

    def alignment(self):
        return self._q_line.alignment()

    def setAlignment(self, alignment):
        self._q_line.setAlignment(alignment)

    def hasAcceptableInput(self):
        return _state_of(self.validate(self._q_line.text(), 0)) == int(QValidator.Acceptable)

    def setGroupSeparatorShown(self, on):
        pass

    def buttonSymbols(self):
        if self._q_symbols is not None:
            return QAbstractSpinBox.ButtonSymbols(self._q_symbols)
        raw = self._base_style().raw("qproperty-buttonSymbols")
        return QAbstractSpinBox.ButtonSymbols(_SYMBOLS.get(str(raw).strip().lower(), 0) if raw else 0)

    def setButtonSymbols(self, symbols):
        self._q_symbols = int(symbols)
        self._q_place_line()
        self.updateGeometry()
        self.update()

    # Geometry

    def _q_button_width(self):
        if int(self.buttonSymbols()) == _SYMBOLS["nobuttons"]:
            return 0
        sub = self._style("up-button")
        width = sub.width
        return int(width) if width is not None else _FUSION_BUTTON

    def _q_place_line(self):
        style = self._base_style()
        btn = self._q_button_width()
        if _is_box(style):
            top, right, bottom, left = style.insets()
        else:
            top = right = bottom = left = _SPIN_FRAME if self._q_frame else 0
        if btn or int(self.buttonSymbols()) != _SYMBOLS["nobuttons"]:
            right = 0 if _is_box(style) else right
        self._q_line.setGeometry(int(left), int(top), max(0, self.width() - int(left) - int(right) - btn),
                                 max(0, self.height() - int(top) - int(bottom)))

    def resizeEvent(self, event):
        self._q_place_line()
        super().resizeEvent(event)

    def event(self, event):
        if event.type() == QEvent.StyleChange:
            self._q_place_line()
        return super().event(event)

    def _q_text_width(self, fixed):
        metrics = QFontMetrics(self.font())
        texts = [self._q_text_of(self._q_min), self._q_text_of(self._q_max)]
        width = max(metrics.horizontalAdvance(t[:18] + fixed + " ") for t in texts)
        if fixed and self._q_special:
            width = max(width, metrics.horizontalAdvance(self._q_special + " "))
        return width

    def _q_button_hint(self):
        if int(self.buttonSymbols()) == _SYMBOLS["nobuttons"]:
            return 0
        return _FUSION_BUTTON + (2 if _is_box(self._base_style()) else 0)

    def _q_sizes(self):
        edit = self._q_line._q_sizes()
        edit_h, edit_min_h = edit[0][1], edit[1][1]
        style = self._base_style()
        extra_w = self._q_button_hint() + 2 * (_SPIN_FRAME if self._q_frame else 0)
        extra_h = 3 if self._q_frame else 0
        out = []
        for width, height in ((self._q_text_width(self._q_prefix + self._q_suffix) + 2, edit_h),
                              (self._q_text_width("") + 2, edit_min_h)):
            if _is_box(style):
                w, h = _boxed(style, width, height)
            else:
                w, h = width, height
            out.append((w + extra_w, h + extra_h))
        return out[0], out[1]

    def sizeHint(self):
        return QSize(*self._q_sizes()[0])

    def minimumSizeHint(self):
        return QSize(*self._q_sizes()[1])

    def _q_up_rect(self):
        btn = self._q_button_width()
        if not btn:
            return QRect()
        style = self._base_style()
        if _is_box(style):
            top, right, bottom, left = style.border_widths()
        else:
            top = right = bottom = 1 if self._q_frame else 0
        half = (self.height() - int(top) - int(bottom)) // 2
        return QRect(self.width() - int(right) - btn, int(top), btn, half)

    def _q_down_rect(self):
        up = self._q_up_rect()
        if up.isNull():
            return up
        style = self._base_style()
        bottom = style.border_widths()[2] if _is_box(style) else (1 if self._q_frame else 0)
        return QRect(up.x(), up.bottom() + 1, up.width(), self.height() - int(bottom) - up.bottom() - 1)

    def paintEvent(self, event):
        style = self._style()
        painter = QPainter(self)
        palette = self.palette()
        if not _is_box(style):
            painter.setPen(QPen(palette.color(QPalette.Window).darker(140)))
            painter.setBrush(QBrush(palette.color(QPalette.Base)))
            painter.drawRoundedRect(0.5, 0.5, self.width() - 1, self.height() - 1, 2, 2)
        enabled = int(self.stepEnabled())
        for rect, flag, up in ((self._q_up_rect(), _STEP_UP, True), (self._q_down_rect(), _STEP_DOWN, False)):
            if rect.isNull():
                continue
            sub = self._style("up-button" if up else "down-button")
            if not sub.is_empty():
                _qss.draw_box(painter, rect, sub)
            color = palette.color(QPalette.Text)
            if not enabled & flag:
                color = palette.color(QPalette.Mid)
            painter.setPen(QPen(color))
            cx, cy = rect.center().x() + 0.5, rect.center().y() + 0.5
            if int(self.buttonSymbols()) == _SYMBOLS["plusminus"]:
                painter.drawLine(cx - 3, cy, cx + 3, cy)
                if up:
                    painter.drawLine(cx, cy - 3, cx, cy + 3)
            else:
                d = -1 if up else 1
                painter.drawLine(cx - 3, cy - d * 1.5, cx, cy + d * 1.5)
                painter.drawLine(cx, cy + d * 1.5, cx + 3, cy - d * 1.5)
        painter.end()

    # Input

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or self._q_readonly:
            return
        point = event.position().toPoint()
        if self._q_up_rect().contains(point):
            self.setFocus(Qt.MouseFocusReason)
            if int(self.stepEnabled()) & _STEP_UP:
                self.stepBy(1)
        elif self._q_down_rect().contains(point):
            self.setFocus(Qt.MouseFocusReason)
            if int(self.stepEnabled()) & _STEP_DOWN:
                self.stepBy(-1)
        else:
            self.setFocus(Qt.MouseFocusReason)

    def keyPressEvent(self, event):
        key = int(event.key())
        mods = int(event.modifiers())
        if key in (_K["Return"], _K["Enter"]):
            self._q_interpret(True)
            self._q_line.selectAll()
            self._q_edited = False
            event.ignore()
            self.editingFinished.emit()
            return
        if self._q_readonly:
            event.ignore()
            return
        steps = 0
        if key == _K["Up"]:
            steps = 1
        elif key == _K["Down"]:
            steps = -1
        elif key == _K["PageUp"]:
            steps = 10
        elif key == _K["PageDown"]:
            steps = -10
        if steps:
            enabled = int(self.stepEnabled())
            if (steps > 0 and enabled & _STEP_UP) or (steps < 0 and enabled & _STEP_DOWN):
                self.stepBy(steps)
            event.accept()
        else:
            event.ignore()

    def wheelEvent(self, event):
        if self._q_readonly:
            return
        delta = event.angleDelta().y()
        if not delta:
            return
        steps = 1 if delta > 0 else -1
        if int(event.modifiers()) & _CTRL:
            steps *= 10
        enabled = int(self.stepEnabled())
        if (steps > 0 and enabled & _STEP_UP) or (steps < 0 and enabled & _STEP_DOWN):
            self.stepBy(steps)
        event.accept()

    def focusInEvent(self, event):
        self._q_edited = False
        super().focusInEvent(event)

    def _q_focus_left(self):
        if self._q_changed_text:
            self._q_interpret(True)
        if self._q_edited:
            self._q_edited = False
            self.editingFinished.emit()


class QSpinBox(QAbstractSpinBox):
    valueChanged = Signal(int)
    textChanged = Signal(str)

    def __init__(self, parent=None):
        self._q_min, self._q_max, self._q_value, self._q_step = 0, 99, 0, 1
        self._q_base = 10
        super().__init__(parent)
        self._q_sync_text()
        self._q_line.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self._q_line and event.type() == QEvent.FocusOut:
            self._q_focus_left()
        return False

    def _q_clamp(self, value):
        return max(self._q_min, min(self._q_max, int(value)))

    def value(self):
        return self._q_value

    def setValue(self, value):
        value = self._q_clamp(value)
        old = self._q_value
        self._q_value = value
        self._q_changed_text = False
        self._q_sync_text()
        if value != old:
            self.valueChanged.emit(value)
            self.update()

    def minimum(self):
        return self._q_min

    def maximum(self):
        return self._q_max

    def setMinimum(self, value):
        self.setRange(value, max(self._q_max, int(value)))

    def setMaximum(self, value):
        self.setRange(min(self._q_min, int(value)), value)

    def setRange(self, minimum, maximum):
        minimum, maximum = int(minimum), int(maximum)
        self._q_min, self._q_max = minimum, max(minimum, maximum)
        self.setValue(self._q_value)
        self._q_sync_text()

    def singleStep(self):
        return self._q_step

    def setSingleStep(self, step):
        self._q_step = int(step)

    def stepType(self):
        return QAbstractSpinBox.StepType.DefaultStepType

    def setStepType(self, kind):
        pass

    def displayIntegerBase(self):
        return self._q_base

    def setDisplayIntegerBase(self, base):
        self._q_base = int(base)
        self._q_sync_text()

    def textFromValue(self, value):
        if self._q_base == 10:
            return str(int(value))
        digits = "0123456789abcdefghijklmnopqrstuvwxyz"
        n, out = abs(int(value)), ""
        while True:
            out = digits[n % self._q_base] + out
            n //= self._q_base
            if not n:
                break
        return ("-" if value < 0 else "") + out

    def valueFromText(self, text):
        try:
            return int(self._q_clean(text) if (self._q_prefix or self._q_suffix) else text.strip(), self._q_base)
        except ValueError:
            return self._q_value

    def validate(self, text, pos):
        raw = text
        if self._q_special and raw == self._q_special:
            return QValidator.Acceptable, text, pos
        if self._q_prefix and not raw.startswith(self._q_prefix[:len(raw)]):
            return QValidator.Invalid, text, pos
        body = self._q_clean(raw)
        if body in ("", "-", "+"):
            if body == "-" and self._q_min >= 0:
                return QValidator.Invalid, text, pos
            return QValidator.Intermediate, text, pos
        if body.startswith("-") and self._q_min >= 0:
            return QValidator.Invalid, text, pos
        try:
            number = int(body, self._q_base)
        except ValueError:
            return QValidator.Invalid, text, pos
        if self._q_min <= number <= self._q_max:
            return QValidator.Acceptable, text, pos
        bound = self._q_max if number >= 0 else self._q_min
        if len(body.lstrip("+-")) >= len(str(abs(bound))) and (number > 0) == (bound > 0) and number != 0:
            return QValidator.Invalid, text, pos
        return QValidator.Intermediate, text, pos

    def fixup(self, text):
        return text


class QDoubleSpinBox(QAbstractSpinBox):
    valueChanged = Signal(float)
    textChanged = Signal(str)

    def __init__(self, parent=None):
        self._q_min, self._q_max, self._q_value, self._q_step = 0.0, 99.99, 0.0, 1.0
        self._q_decimals = 2
        super().__init__(parent)
        self._q_sync_text()
        self._q_line.installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self._q_line and event.type() == QEvent.FocusOut:
            self._q_focus_left()
        return False

    def _q_round(self, value):
        return round(float(value), self._q_decimals)

    def _q_clamp(self, value):
        return max(self._q_min, min(self._q_max, self._q_round(value)))

    def value(self):
        return self._q_value

    def setValue(self, value):
        value = self._q_clamp(value)
        old = self._q_value
        self._q_value = value
        self._q_changed_text = False
        self._q_sync_text()
        if value != old:
            self.valueChanged.emit(value)
            self.update()

    def minimum(self):
        return self._q_min

    def maximum(self):
        return self._q_max

    def setMinimum(self, value):
        self.setRange(value, max(self._q_max, float(value)))

    def setMaximum(self, value):
        self.setRange(min(self._q_min, float(value)), value)

    def setRange(self, minimum, maximum):
        minimum, maximum = self._q_round(minimum), self._q_round(maximum)
        self._q_min, self._q_max = minimum, max(minimum, maximum)
        self.setValue(self._q_value)
        self._q_sync_text()

    def singleStep(self):
        return self._q_step

    def setSingleStep(self, step):
        self._q_step = float(step)

    def decimals(self):
        return self._q_decimals

    def setDecimals(self, decimals):
        self._q_decimals = max(0, min(323, int(decimals)))
        self._q_min = self._q_round(self._q_min)
        self._q_max = self._q_round(self._q_max)
        self.setValue(self._q_value)
        self._q_sync_text()

    def textFromValue(self, value):
        return f"{value:.{self._q_decimals}f}"

    def valueFromText(self, text):
        body = self._q_clean(text) if (self._q_prefix or self._q_suffix) else text.strip()
        try:
            return float(body)
        except ValueError:
            return self._q_value

    def validate(self, text, pos):
        if self._q_special and text == self._q_special:
            return QValidator.Acceptable, text, pos
        if self._q_prefix and not text.startswith(self._q_prefix[:len(text)]):
            return QValidator.Invalid, text, pos
        body = self._q_clean(text)
        if body in ("", "-", "+", ".", "-.", "+."):
            return (QValidator.Invalid if body.startswith("-") and self._q_min >= 0 else QValidator.Intermediate), text, pos
        if not re.fullmatch(r"[+-]?\d*\.?\d*", body):
            return QValidator.Invalid, text, pos
        if body.startswith("-") and self._q_min >= 0:
            return QValidator.Invalid, text, pos
        if "." in body and len(body.split(".")[1]) > self._q_decimals:
            return QValidator.Invalid, text, pos
        number = float(body)
        if self._q_min <= number <= self._q_max:
            return QValidator.Acceptable, text, pos
        return QValidator.Intermediate, text, pos


# Progress bar


class QProgressBar(QWidget):
    valueChanged = Signal(int)

    _auto_styled = True
    _q_box_in_paint = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_min, self._q_max, self._q_value = 0, 99, -1
        self._q_text_visible = True
        self._q_format = "%p%"
        self._q_align = int(Qt.AlignCenter)
        self._q_inverted = False
        self._q_orientation = int(Qt.Horizontal)
        self._policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed, QSizePolicy.Frame)

    def minimum(self):
        return self._q_min

    def maximum(self):
        return self._q_max

    def setMinimum(self, value):
        self.setRange(value, max(self._q_max, int(value)))

    def setMaximum(self, value):
        self.setRange(min(self._q_min, int(value)), value)

    def setRange(self, minimum, maximum):
        self._q_min, self._q_max = int(minimum), max(int(minimum), int(maximum))
        if self._q_value != -1 and not self._q_min <= self._q_value <= self._q_max:
            self.reset()
        self.update()

    def value(self):
        return self._q_value

    def setValue(self, value):
        value = int(value)
        if self._q_value == value or (self._q_value != -1 and not self._q_min <= value <= self._q_max) or (
                value != -1 and not self._q_min <= value <= self._q_max):
            return
        self._q_value = value
        self.valueChanged.emit(value)
        self.update()

    def reset(self):
        self._q_value = -1
        self.update()

    def isTextVisible(self):
        return self._q_text_visible

    def setTextVisible(self, on):
        self._q_text_visible = bool(on)
        self.update()
        self.updateGeometry()

    def format(self):
        return self._q_format

    def setFormat(self, text):
        self._q_format = str(text)
        self.update()

    def resetFormat(self):
        self.setFormat("%p%")

    def alignment(self):
        return QEnum(self._q_align, "", "AlignmentFlag")

    def setAlignment(self, alignment):
        self._q_align = int(alignment)
        self.update()

    def invertedAppearance(self):
        return self._q_inverted

    def setInvertedAppearance(self, on):
        self._q_inverted = bool(on)
        self.update()

    def orientation(self):
        return QEnum(self._q_orientation, "", "Orientation")

    def setOrientation(self, orientation):
        self._q_orientation = int(orientation)
        self.update()
        self.updateGeometry()

    def text(self):
        if self._q_value == -1 or self._q_max == self._q_min and self._q_max != 0:
            return ""
        span = self._q_max - self._q_min
        percent = 100 if span == 0 else int(round((self._q_value - self._q_min) * 100 / span))
        return (self._q_format.replace("%p", str(percent)).replace("%v", str(self._q_value))
                .replace("%m", str(span + 1 if False else self._q_max - self._q_min)))

    def _q_sizes(self):
        metrics = QFontMetrics(self.font())
        base = 9 * 7 + metrics.horizontalAdvance("100%") if self._q_text_visible else 63
        hint = QSize(base, metrics.height() + 8)
        low = QSize(base, metrics.height() + 2 if self._q_text_visible else 8)
        if self._q_orientation == int(Qt.Vertical):
            hint, low = QSize(hint.height(), hint.width()), QSize(low.height(), low.width())
        return hint, low

    def sizeHint(self):
        return self._q_sizes()[0]

    def minimumSizeHint(self):
        return self._q_sizes()[1]

    def paintEvent(self, event):
        painter = QPainter(self)
        palette = self.palette()
        style = self._style()
        rect = QRect(0, 0, self.width(), self.height())
        if not _is_box(style):
            painter.setPen(QPen(palette.color(QPalette.Window).darker(140)))
            painter.setBrush(QBrush(palette.color(QPalette.Base)))
            painter.drawRoundedRect(0.5, 0.5, rect.width() - 1, rect.height() - 1, 2, 2)
        span = self._q_max - self._q_min
        if self._q_value >= self._q_min and span > 0:
            fraction = (self._q_value - self._q_min) / span
            chunk = _qss.content_rect(rect, style) if _is_box(style) else rect.adjusted(1, 1, -1, -1)
            vertical = self._q_orientation == int(Qt.Vertical)
            length = (chunk.height() if vertical else chunk.width()) * fraction
            fill = QRect(int(chunk.x()), int(chunk.y()), int(chunk.width()), int(chunk.height()))
            if vertical:
                fill.setTop(int(fill.bottom() - length))
            elif self._q_inverted:
                fill.setLeft(int(fill.right() - length))
            else:
                fill.setWidth(int(length))
            painter.fillRect(fill, palette.color(QPalette.Highlight))
        if self._q_text_visible and self._q_value >= self._q_min:
            painter.setFont(self.font())
            painter.setPen(QPen(self._text_color(style)))
            painter.drawText(rect, self._q_align, self.text())
        painter.end()


# Rich text helpers


class QTextFormat(QObject):
    """A bag of properties. The page draws the text of a control itself, so a format is only stored."""

    def __init__(self, *args):
        super().__init__(None)
        self._q_bag = {}

    def _q_get(self, name, default=None):
        return self._q_bag.get(name, default)

    def _q_put(self, name, value):
        self._q_bag[name] = value

    def setProperty(self, prop, value):
        self._q_bag[prop] = value

    def property(self, prop):
        return self._q_bag.get(prop)

    def isValid(self):
        return True

    def setForeground(self, brush):
        self._q_put("fg", brush)

    def foreground(self):
        return self._q_get("fg", QBrush())

    def setBackground(self, brush):
        self._q_put("bg", brush)

    def background(self):
        return self._q_get("bg", QBrush())


class QTextCharFormat(QTextFormat):
    def setFontWeight(self, weight):
        self._q_put("weight", weight)

    def fontWeight(self):
        return self._q_get("weight", 400)

    def setFontItalic(self, on):
        self._q_put("italic", bool(on))

    def fontItalic(self):
        return self._q_get("italic", False)

    def setFontUnderline(self, on):
        self._q_put("underline", bool(on))

    def fontUnderline(self):
        return self._q_get("underline", False)

    def setFont(self, font, *args):
        self._q_put("font", QFont(font))

    def font(self):
        return self._q_get("font", QFont())

    def setFontFamily(self, family):
        self._q_put("family", family)

    def fontFamily(self):
        return self._q_get("family", "")

    def setFontPointSize(self, size):
        self._q_put("size", size)

    def fontPointSize(self):
        return self._q_get("size", 0.0)

    def setAnchor(self, on):
        self._q_put("anchor", bool(on))

    def setAnchorHref(self, href):
        self._q_put("href", href)

    def anchorHref(self):
        return self._q_get("href", "")


class QTextBlockFormat(QTextFormat):
    def setAlignment(self, alignment):
        self._q_put("align", alignment)

    def alignment(self):
        return self._q_get("align", Qt.AlignLeft)

    def setIndent(self, indent):
        self._q_put("indent", int(indent))

    def indent(self):
        return self._q_get("indent", 0)

    def setTopMargin(self, margin):
        self._q_put("top", margin)

    def topMargin(self):
        return self._q_get("top", 0.0)

    def setBottomMargin(self, margin):
        self._q_put("bottom", margin)

    def bottomMargin(self):
        return self._q_get("bottom", 0.0)


class QTextBlock:
    """One line of the text."""

    def __init__(self, document, number):
        self._q_doc = document
        self._q_number = number

    def _q_lines(self):
        return self._q_doc.toPlainText().split("\n")

    def isValid(self):
        return 0 <= self._q_number < len(self._q_lines())

    def text(self):
        lines = self._q_lines()
        return lines[self._q_number] if self.isValid() else ""

    def position(self):
        lines = self._q_lines()
        return sum(len(line) + 1 for line in lines[:self._q_number])

    def length(self):
        return len(self.text()) + 1

    def blockNumber(self):
        return self._q_number

    def next(self):
        return QTextBlock(self._q_doc, self._q_number + 1)

    def previous(self):
        return QTextBlock(self._q_doc, self._q_number - 1)

    def __eq__(self, other):
        return isinstance(other, QTextBlock) and other._q_doc is self._q_doc and other._q_number == self._q_number

    def __hash__(self):
        return hash((id(self._q_doc), self._q_number))


class QTextDocument(QObject):
    contentsChanged = Signal()
    blockCountChanged = Signal(int)
    modificationChanged = Signal(bool)

    def __init__(self, *args):
        parent = next((a for a in args if isinstance(a, QObject)), None)
        super().__init__(parent)
        self._q_edit = None
        self._q_plain = args[0] if args and isinstance(args[0], str) else ""
        self._q_margin = 4.0
        self._q_deffont = None
        self._q_modified = False
        self._q_undo_on = True

    def _q_bind(self, edit):
        self._q_edit = edit

    def toPlainText(self):
        return self._q_edit._q_text if self._q_edit is not None else self._q_plain

    def setPlainText(self, text):
        if self._q_edit is not None:
            self._q_edit.setPlainText(text)
        else:
            self._q_plain = str(text)
            self.contentsChanged.emit()

    def setHtml(self, html):
        if self._q_edit is not None:
            self._q_edit.setHtml(html)
        else:
            self._q_plain = _strip_tags(html)

    def toHtml(self):
        text = self.toPlainText()
        return "<p>" + _escape(text).replace("\n", "<br>") + "</p>"

    def clear(self):
        self.setPlainText("")

    def isEmpty(self):
        return not self.toPlainText()

    def characterCount(self):
        return len(self.toPlainText()) + 1

    def blockCount(self):
        return self.toPlainText().count("\n") + 1

    lineCount = blockCount

    def firstBlock(self):
        return QTextBlock(self, 0)

    def lastBlock(self):
        return QTextBlock(self, self.blockCount() - 1)

    def findBlockByNumber(self, number):
        return QTextBlock(self, number)

    def findBlock(self, position):
        count = 0
        for number, line in enumerate(self.toPlainText().split("\n")):
            count += len(line) + 1
            if position < count:
                return QTextBlock(self, number)
        return QTextBlock(self, self.blockCount() - 1)

    def documentMargin(self):
        return self._q_margin

    def setDocumentMargin(self, margin):
        self._q_margin = float(margin)
        if self._q_edit is not None:
            self._q_edit._rec_dirty()
            self._q_edit.update()

    def defaultFont(self):
        return QFont(self._q_deffont) if self._q_deffont is not None else (
            self._q_edit.font() if self._q_edit is not None else QFont())

    def setDefaultFont(self, font):
        self._q_deffont = QFont(font)
        if self._q_edit is not None:
            self._q_edit.setFont(font)

    def isModified(self):
        return self._q_modified

    def setModified(self, on=True):
        on = bool(on)
        if on != self._q_modified:
            self._q_modified = on
            self.modificationChanged.emit(on)

    def isUndoRedoEnabled(self):
        return self._q_undo_on

    def setUndoRedoEnabled(self, on):
        self._q_undo_on = bool(on)

    def isUndoAvailable(self):
        return bool(self._q_edit is not None and self._q_edit._q_undo)

    def isRedoAvailable(self):
        return bool(self._q_edit is not None and self._q_edit._q_redo)

    def undo(self):
        if self._q_edit is not None:
            self._q_edit.undo()

    def redo(self):
        if self._q_edit is not None:
            self._q_edit.redo()

    def setMaximumBlockCount(self, count):
        if self._q_edit is not None:
            self._q_edit.setMaximumBlockCount(count)

    def maximumBlockCount(self):
        return self._q_edit.maximumBlockCount() if self._q_edit is not None else 0

    def setDefaultStyleSheet(self, sheet):
        self._q_sheet = sheet

    def setBaseUrl(self, url):
        pass


def _escape(text):
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _strip_tags(html):
    html = re.sub(r"<(br|/p|/div|/h[1-6]|/li|/tr)\s*/?>", "\n", html, flags=re.I)
    text = re.sub(r"<[^>]*>", "", html)
    return (text.replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ").replace("&quot;", '"')
            .replace("&amp;", "&")).strip("\n")


class QTextCursor(QtBase):
    """A position and a selection in the text of a document."""

    def __init__(self, source=None):
        if isinstance(source, QTextCursor):
            self._q_doc, self._q_pos, self._q_anchor = source._q_doc, source._q_pos, source._q_anchor
        elif isinstance(source, QTextBlock):
            self._q_doc = source._q_doc
            self._q_pos = self._q_anchor = source.position()
        else:
            self._q_doc = source
            self._q_pos = self._q_anchor = 0

    def _q_text(self):
        return self._q_doc.toPlainText() if self._q_doc is not None else ""

    def _q_replace(self, start, end, text, pos):
        old = self._q_text()
        new = old[:start] + text + old[end:]
        doc = self._q_doc
        if doc._q_edit is not None:
            doc._q_edit._q_replace_text(new, pos)
        else:
            doc._q_plain = new
            doc.contentsChanged.emit()
        self._q_pos = self._q_anchor = pos

    def isNull(self):
        return self._q_doc is None

    def position(self):
        return self._q_pos

    def anchor(self):
        return self._q_anchor

    def positionInBlock(self):
        return self._q_pos - self.block().position()

    columnNumber = positionInBlock

    def blockNumber(self):
        return self._q_text()[:self._q_pos].count("\n")

    def block(self):
        return QTextBlock(self._q_doc, self.blockNumber())

    def document(self):
        return self._q_doc

    def setPosition(self, pos, mode=None):
        pos = max(0, min(len(self._q_text()), int(pos)))
        self._q_pos = pos
        if mode is None or int(mode) == int(QTextCursor.MoveAnchor):
            self._q_anchor = pos

    def movePosition(self, op, mode=None, n=1):
        text = self._q_text()
        keep = mode is not None and int(mode) == int(QTextCursor.KeepAnchor)
        op = int(op)
        names = {int(getattr(QTextCursor, k)): k for k in (
            "Start", "End", "StartOfBlock", "EndOfBlock", "StartOfLine", "EndOfLine", "Left", "Right", "PreviousCharacter",
            "NextCharacter", "WordLeft", "WordRight", "PreviousWord", "NextWord", "Up", "Down", "PreviousBlock",
            "NextBlock", "StartOfWord", "EndOfWord")}
        name = names.get(op)
        pos = self._q_pos
        for _ in range(n):
            line_start = text.rfind("\n", 0, pos) + 1
            line_end = text.find("\n", pos)
            line_end = len(text) if line_end < 0 else line_end
            if name == "Start":
                pos = 0
            elif name == "End":
                pos = len(text)
            elif name in ("StartOfBlock", "StartOfLine"):
                pos = line_start
            elif name in ("EndOfBlock", "EndOfLine"):
                pos = line_end
            elif name in ("Left", "PreviousCharacter"):
                pos = max(0, pos - 1)
            elif name in ("Right", "NextCharacter"):
                pos = min(len(text), pos + 1)
            elif name in ("WordLeft", "PreviousWord", "StartOfWord"):
                pos = _word_start(text, pos)
            elif name in ("WordRight", "NextWord", "EndOfWord"):
                pos = _word_end(text, pos)
            elif name in ("Up", "PreviousBlock"):
                if line_start == 0:
                    pos = 0
                else:
                    prev_start = text.rfind("\n", 0, line_start - 1) + 1
                    pos = prev_start + (min(pos - line_start, line_start - 1 - prev_start) if name == "Up" else 0)
            elif name in ("Down", "NextBlock"):
                if line_end >= len(text):
                    pos = len(text)
                else:
                    next_end = text.find("\n", line_end + 1)
                    next_end = len(text) if next_end < 0 else next_end
                    pos = line_end + 1 + (min(pos - line_start, next_end - line_end - 1) if name == "Down" else 0)
        self._q_pos = pos
        if not keep:
            self._q_anchor = pos
        return True

    def atStart(self):
        return self._q_pos == 0

    def atEnd(self):
        return self._q_pos == len(self._q_text())

    def atBlockStart(self):
        return self._q_pos == 0 or self._q_text()[self._q_pos - 1] == "\n"

    def atBlockEnd(self):
        text = self._q_text()
        return self._q_pos == len(text) or text[self._q_pos] == "\n"

    def hasSelection(self):
        return self._q_pos != self._q_anchor

    def selectionStart(self):
        return min(self._q_pos, self._q_anchor)

    def selectionEnd(self):
        return max(self._q_pos, self._q_anchor)

    def selectedText(self):
        return self._q_text()[self.selectionStart():self.selectionEnd()].replace("\n", " ")

    def clearSelection(self):
        self._q_anchor = self._q_pos

    def removeSelectedText(self):
        if self.hasSelection():
            self._q_replace(self.selectionStart(), self.selectionEnd(), "", self.selectionStart())

    def select(self, kind):
        text = self._q_text()
        kind = int(kind)
        if kind == int(QTextCursor.Document):
            self._q_anchor, self._q_pos = 0, len(text)
        elif kind in (int(QTextCursor.LineUnderCursor), int(QTextCursor.BlockUnderCursor)):
            self._q_anchor = text.rfind("\n", 0, self._q_pos) + 1
            end = text.find("\n", self._q_pos)
            self._q_pos = len(text) if end < 0 else end
        else:
            self._q_anchor = _word_start(text, self._q_pos)
            end = self._q_pos
            while end < len(text) and (text[end].isalnum() or text[end] == "_"):
                end += 1
            self._q_pos = end

    def insertText(self, text, *args):
        start, end = (self.selectionStart(), self.selectionEnd()) if self.hasSelection() else (self._q_pos,) * 2
        self._q_replace(start, end, str(text), start + len(text))

    def insertBlock(self, *args):
        self.insertText("\n")

    def deleteChar(self):
        if self.hasSelection():
            self.removeSelectedText()
        elif self._q_pos < len(self._q_text()):
            self._q_replace(self._q_pos, self._q_pos + 1, "", self._q_pos)

    def deletePreviousChar(self):
        if self.hasSelection():
            self.removeSelectedText()
        elif self._q_pos > 0:
            self._q_replace(self._q_pos - 1, self._q_pos, "", self._q_pos - 1)

    def beginEditBlock(self):
        pass

    endEditBlock = joinPreviousEditBlock = beginEditBlock

    def charFormat(self):
        return QTextCharFormat()

    def setCharFormat(self, fmt):
        pass

    mergeCharFormat = setCharFormat

    def blockFormat(self):
        return QTextBlockFormat()

    def setBlockFormat(self, fmt):
        pass

    def __eq__(self, other):
        return isinstance(other, QTextCursor) and (other._q_doc, other._q_pos, other._q_anchor) == (
            self._q_doc, self._q_pos, self._q_anchor)

    def __hash__(self):
        return hash((id(self._q_doc), self._q_pos, self._q_anchor))


class QSyntaxHighlighter(QObject):
    def __init__(self, parent=None):
        super().__init__(parent if isinstance(parent, QObject) else None)
        self._q_document = None
        self._q_state = -1
        self._q_prev = -1
        if isinstance(parent, QTextDocument):
            self._q_document = parent
        elif hasattr(parent, "document"):
            self._q_document = parent.document()

    def document(self):
        return self._q_document

    def setDocument(self, document):
        self._q_document = document

    def highlightBlock(self, text):
        pass

    def setFormat(self, start, count, fmt, *args):
        pass

    def format(self, position):
        return QTextCharFormat()

    def rehighlight(self):
        document = self._q_document
        if document is None:
            return
        self._q_state = -1
        for line in document.toPlainText().split("\n"):
            self._q_prev = self._q_state
            self.highlightBlock(line)

    rehighlightBlock = rehighlight

    def currentBlockState(self):
        return self._q_state

    def setCurrentBlockState(self, state):
        self._q_state = int(state)

    def previousBlockState(self):
        return self._q_prev

    def currentBlock(self):
        return QTextBlock(self._q_document, 0)


# Text areas


class _ScrollBar(QObject):
    """The position of a scroll bar of a text area. The page scrolls natively, so only the program sees it."""

    valueChanged = Signal(int)
    rangeChanged = Signal(int, int)
    sliderMoved = Signal(int)

    def __init__(self):
        super().__init__(None)
        self._q_value = 0
        self._q_max = 0
        self._q_sheet = ""
        self._q_visible = True

    def value(self):
        return self._q_value

    def setValue(self, value):
        value = max(0, min(self._q_max, int(value))) if self._q_max else int(value)
        if value != self._q_value:
            self._q_value = value
            self.valueChanged.emit(value)

    def minimum(self):
        return 0

    def maximum(self):
        return self._q_max

    def setMaximum(self, value):
        self.setRange(0, value)

    def setRange(self, low, high):
        if int(high) != self._q_max:
            self._q_max = int(high)
            self.rangeChanged.emit(0, self._q_max)

    def pageStep(self):
        return 0

    def singleStep(self):
        return 20

    def isVisible(self):
        return self._q_visible

    def setVisible(self, on):
        self._q_visible = bool(on)

    def styleSheet(self):
        return self._q_sheet

    def setStyleSheet(self, text):
        self._q_sheet = text


class _TextBase(QFrame):
    """What the plain text edit, the rich text edit and the text browser share: the model of the text and of the
    selection, and the geometry of a scroll area."""

    textChanged = Signal()
    cursorPositionChanged = Signal()
    selectionChanged = Signal()
    undoAvailable = Signal(bool)
    redoAvailable = Signal(bool)
    copyAvailable = Signal(bool)
    modificationChanged = Signal(bool)
    blockCountChanged = Signal(int)

    _auto_styled = True
    _q_kind = "area"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        self._q_text = ""
        self._q_pos = 0
        self._q_anchor = 0
        self._q_ph = ""
        self._q_readonly = False
        self._q_wrap = True
        self._q_undo_on = True
        self._q_undo = []
        self._q_redo = []
        self._q_doc = QTextDocument(self)
        self._q_doc._q_bind(self)
        self._q_bars = {int(Qt.Vertical): _ScrollBar(), int(Qt.Horizontal): _ScrollBar()}
        self._q_policy_v = int(Qt.ScrollBarAsNeeded)
        self._q_policy_h = int(Qt.ScrollBarAsNeeded)
        self._q_max_blocks = 0
        self._q_blocks = 1
        self._q_modified = False
        self._q_tab_focus = False
        self._q_tab_stop = 80.0
        self._q_accept_rich = True
        self._q_focus_reason = Qt.OtherFocusReason
        self._focus_policy = Qt.StrongFocus
        self._policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    # Model

    def _q_sel(self):
        return min(self._q_pos, self._q_anchor), max(self._q_pos, self._q_anchor)

    def _q_apply(self, text, pos, anchor, push=True, edited=False):
        old_text, old_pos, old_sel = self._q_text, self._q_pos, self._q_sel()
        had_undo, had_redo = bool(self._q_undo), bool(self._q_redo)
        pos = max(0, min(len(text), pos))
        anchor = max(0, min(len(text), anchor))
        self._q_text, self._q_pos, self._q_anchor = text, pos, anchor
        if text != old_text:
            if edited and self._q_undo_on:
                self._q_undo.append((old_text, old_pos))
                del self._q_undo[:-200]
                self._q_redo.clear()
            self._rec_dirty()
            self.update()
            if not self._q_modified:
                self._q_modified = True
                self.modificationChanged.emit(True)
            self.textChanged.emit()
            self._q_doc.contentsChanged.emit()
            blocks = text.count("\n") + 1
            if blocks != self._q_blocks:
                self._q_blocks = blocks
                self.blockCountChanged.emit(blocks)
                self._q_doc.blockCountChanged.emit(blocks)
            if bool(self._q_undo) != had_undo:
                self.undoAvailable.emit(bool(self._q_undo))
            if bool(self._q_redo) != had_redo:
                self.redoAvailable.emit(bool(self._q_redo))
        if self._q_sel() != old_sel:
            self.selectionChanged.emit()
            if (old_sel[0] != old_sel[1]) != (self._q_anchor != self._q_pos):
                self.copyAvailable.emit(self._q_anchor != self._q_pos)
        if self._q_pos != old_pos:
            self.cursorPositionChanged.emit()
        if push:
            _queue_select(self)

    def _q_select_cmd(self):
        start, end = self._q_sel()
        return {"c": "select", "id": self._id, "s": start, "e": end}

    def _q_replace_text(self, text, pos):
        self._q_apply(text, pos, pos, edited=True)

    def _host_text(self, text, start, end):
        if text != self._q_text:
            self._q_apply(text, end, start, push=False, edited=True)
        else:
            self._q_apply(text, end, start, push=False)

    def toPlainText(self):
        return self._q_text

    def setPlainText(self, text):
        text = str(text)
        self._q_undo.clear()
        self._q_redo.clear()
        if text != self._q_text:
            self._q_apply(text, 0, 0)
            if self._q_modified:
                self._q_modified = False
                self.modificationChanged.emit(False)

    def clear(self):
        self.setPlainText("")

    def insertPlainText(self, text):
        start, end = self._q_sel()
        new = self._q_text[:start] + text + self._q_text[end:]
        self._q_apply(new, start + len(text), start + len(text), edited=True)

    def appendPlainText(self, text):
        base = self._q_text
        new = base + ("\n" if base else "") + text if base or text else base
        keep = self._q_pos
        self._q_apply(new, keep, self._q_anchor, edited=True)

    def document(self):
        return self._q_doc

    def setDocument(self, document):
        self._q_doc = document
        document._q_bind(self)

    def textCursor(self):
        cursor = QTextCursor(self._q_doc)
        cursor._q_pos, cursor._q_anchor = self._q_pos, self._q_anchor
        return cursor

    def setTextCursor(self, cursor):
        self._q_apply(self._q_text, cursor._q_pos, cursor._q_anchor)

    def moveCursor(self, op, mode=None):
        cursor = self.textCursor()
        cursor.movePosition(op, mode)
        self.setTextCursor(cursor)

    def ensureCursorVisible(self):
        pass

    def centerCursor(self):
        pass

    def cursorRect(self, cursor=None):
        return QRect(0, 0, 1, QFontMetrics(self.font()).height())

    def selectAll(self):
        self._q_apply(self._q_text, len(self._q_text), 0)

    def copy(self):
        start, end = self._q_sel()
        if start != end:
            QApplication.clipboard().setText(self._q_text[start:end])

    def cut(self):
        if not self._q_readonly and self._q_anchor != self._q_pos:
            self.copy()
            self.insertPlainText("")

    def paste(self):
        text = QApplication.clipboard().text()
        if text and not self._q_readonly:
            self.insertPlainText(text)

    def canPaste(self):
        return not self._q_readonly

    def undo(self):
        if self._q_undo and not self._q_readonly:
            self._q_redo.append((self._q_text, self._q_pos))
            text, pos = self._q_undo.pop()
            self._q_apply(text, pos, pos)
            self.undoAvailable.emit(bool(self._q_undo))
            self.redoAvailable.emit(True)

    def redo(self):
        if self._q_redo and not self._q_readonly:
            self._q_undo.append((self._q_text, self._q_pos))
            text, pos = self._q_redo.pop()
            self._q_apply(text, pos, pos)
            self.redoAvailable.emit(bool(self._q_redo))

    def isUndoRedoEnabled(self):
        return self._q_undo_on

    def setUndoRedoEnabled(self, on):
        self._q_undo_on = bool(on)
        if not on:
            self._q_undo.clear()
            self._q_redo.clear()

    def find(self, text, flags=None):
        start = self._q_sel()[1]
        hay = self._q_text
        index = hay.find(text, start)
        if index < 0 and start:
            index = hay.find(text)
        if index < 0:
            return False
        self._q_apply(hay, index + len(text), index)
        return True

    def isReadOnly(self):
        return self._q_readonly

    def setReadOnly(self, on):
        self._q_readonly = bool(on)
        self._rec_dirty()

    def placeholderText(self):
        return self._q_ph

    def setPlaceholderText(self, text):
        self._q_ph = str(text)
        self._rec_dirty()

    def lineWrapMode(self):
        return type(self).LineWrapMode(1 if self._q_wrap else 0)

    def setLineWrapMode(self, mode):
        self._q_wrap = int(mode) != 0
        self._rec_dirty()

    def wordWrapMode(self):
        return QEnum(1, "WordWrap", "WrapMode")

    def setWordWrapMode(self, mode):
        pass

    def tabChangesFocus(self):
        return self._q_tab_focus

    def setTabChangesFocus(self, on):
        self._q_tab_focus = bool(on)

    def tabStopDistance(self):
        return self._q_tab_stop

    def setTabStopDistance(self, distance):
        self._q_tab_stop = float(distance)

    def cursorWidth(self):
        return 1

    def setCursorWidth(self, width):
        pass

    def setMaximumBlockCount(self, count):
        self._q_max_blocks = int(count)

    def maximumBlockCount(self):
        return self._q_max_blocks

    def blockCount(self):
        return self._q_blocks

    def isModified(self):
        return self._q_modified

    def setModified(self, on):
        self._q_modified = bool(on)

    def viewport(self):
        return self

    def verticalScrollBar(self):
        return self._q_bars[int(Qt.Vertical)]

    def horizontalScrollBar(self):
        return self._q_bars[int(Qt.Horizontal)]

    def verticalScrollBarPolicy(self):
        return QEnum(self._q_policy_v, "", "ScrollBarPolicy")

    def setVerticalScrollBarPolicy(self, policy):
        self._q_policy_v = int(policy)

    def horizontalScrollBarPolicy(self):
        return QEnum(self._q_policy_h, "", "ScrollBarPolicy")

    def setHorizontalScrollBarPolicy(self, policy):
        self._q_policy_h = int(policy)

    def setAcceptRichText(self, on):
        self._q_accept_rich = bool(on)

    def acceptRichText(self):
        return self._q_accept_rich

    def setDocumentTitle(self, title):
        pass

    # Page

    def _q_pad(self):
        style = self._base_style()
        margin = int(round(self._q_doc.documentMargin()))
        if _is_box(style):
            top, right, bottom, left = style.insets()
            return [int(left) + margin, int(top) + margin, int(right) + margin, int(bottom) + margin]
        frame = 1 if int(self.frameShape()) != 0 else 0
        return [frame + margin] * 4

    def _native(self):
        style = self._style()
        record = {"kind": self._q_kind, "font": self.font()._css(), "pad": self._q_pad()}
        record.update(_native_colors(self, style))
        if self._q_kind == "area":
            record.update({"text": self._q_text, "ph": self._q_ph, "ro": self._q_readonly, "en": self.isEnabled(),
                           "pw": False, "align": "left", "maxlen": 0, "mode": "", "wrap": self._q_wrap})
            if type(self).keyPressEvent is not _TextBase.keyPressEvent and \
                    type(self).keyPressEvent is not QPlainTextEdit.keyPressEvent:
                record["enter"] = True
        return record

    def _native_focus(self):
        return self._q_kind == "area"

    def _focus_cmd(self):
        if self._q_focus_reason == Qt.MouseFocusReason:
            return None
        return self._q_select_cmd()

    def focusInEvent(self, event):
        self._q_focus_reason = event.reason()
        super().focusInEvent(event)

    def mousePressEvent(self, event):
        self._q_focus_reason = Qt.MouseFocusReason
        event.ignore()

    def _q_sizes(self):
        style = self._base_style()
        if _is_box(style):
            top, right, bottom, left = style.insets()
        else:
            top = right = bottom = left = 1 if int(self.frameShape()) != 0 else 0
        return (256, 192), (68 + 2 * int(left), 68 + 2 * int(top))

    def sizeHint(self):
        return QSize(*self._q_sizes()[0])

    def minimumSizeHint(self):
        return QSize(*self._q_sizes()[1])

    def paintEvent(self, event):
        style = self._style()
        if _is_box(style):
            return
        painter = QPainter(self)
        palette = self.palette()
        painter.setPen(QPen(palette.color(QPalette.Window).darker(140)))
        painter.setBrush(QBrush(palette.color(QPalette.Base)))
        painter.drawRect(0, 0, self.width() - 1, self.height() - 1)
        painter.end()

    # Keys (the page types natively; this is the program-side editing the tests and other callers use)

    def keyPressEvent(self, event):
        key = int(event.key())
        mods = int(event.modifiers())
        ctrl = bool(mods & _CTRL)
        shift = bool(mods & _SHIFT)
        text = self._q_text
        if self._q_kind != "area":
            event.ignore()
            return
        if key == _K["A"] and ctrl:
            self.selectAll()
        elif key == _K["C"] and ctrl:
            self.copy()
        elif key == _K["X"] and ctrl:
            self.cut()
        elif key == _K["V"] and ctrl:
            self.paste()
        elif key == _K["Z"] and ctrl and not shift:
            self.undo()
        elif (key == _K["Y"] and ctrl) or (key == _K["Z"] and ctrl and shift):
            self.redo()
        elif self._q_readonly:
            event.ignore()
        elif key in (_K["Return"], _K["Enter"]):
            self.insertPlainText("\n")
        elif key == _K["Backspace"]:
            start, end = self._q_sel()
            if start == end and start > 0:
                self._q_apply(text[:start - 1] + text[end:], start - 1, start - 1, edited=True)
            elif start != end:
                self.insertPlainText("")
        elif key == _K["Delete"]:
            start, end = self._q_sel()
            if start == end and end < len(text):
                self._q_apply(text[:start] + text[end + 1:], start, start, edited=True)
            elif start != end:
                self.insertPlainText("")
        elif key in (_K["Left"], _K["Right"], _K["Home"], _K["End"], _K["Up"], _K["Down"]):
            cursor = self.textCursor()
            op = {_K["Left"]: "Left", _K["Right"]: "Right", _K["Home"]: "StartOfBlock", _K["End"]: "EndOfBlock",
                  _K["Up"]: "Up", _K["Down"]: "Down"}[key]
            cursor.movePosition(getattr(QTextCursor, op), QTextCursor.KeepAnchor if shift else QTextCursor.MoveAnchor)
            self._q_apply(text, cursor._q_pos, cursor._q_anchor)
        elif key == _K["Tab"] and not self._q_tab_focus:
            self.insertPlainText("\t")
        elif event.text() and not mods & (_CTRL | _ALT | _META) and event.text() >= " " and event.text() != "\x7f":
            self.insertPlainText(event.text())
        else:
            event.ignore()

    def wheelEvent(self, event):
        event.accept()

    def contextMenuEvent(self, event):
        event.accept()


_TextBase.__name__ = "QAbstractScrollArea"


class QPlainTextEdit(_TextBase):
    pass


class QTextEdit(_TextBase):
    currentCharFormatChanged = Signal(object)

    def __init__(self, *args):
        text = next((a for a in args if isinstance(a, str)), "")
        super().__init__(next((a for a in args if isinstance(a, QWidget)), None))
        self._q_html = None
        self._q_rich = False
        if text:
            self.setHtml(text)

    def setPlainText(self, text):
        self._q_html = None
        super().setPlainText(text)

    def setHtml(self, html):
        self._q_html = str(html)
        super().setPlainText(_strip_tags(self._q_html))

    def setText(self, text):
        if re.search(r"<[a-zA-Z/][^>]*>", text):
            self.setHtml(text)
        else:
            self.setPlainText(text)

    def toHtml(self):
        return self._q_html if self._q_html is not None else self._q_doc.toHtml()

    def append(self, text):
        self.appendPlainText(_strip_tags(text) if re.search(r"<[a-zA-Z/][^>]*>", text) else text)

    def insertHtml(self, html):
        self.insertPlainText(_strip_tags(html))

    def autoFormatting(self):
        return QTextEdit.AutoFormattingFlag(0)

    def setAutoFormatting(self, flags):
        pass

    def currentCharFormat(self):
        return QTextCharFormat()

    def setCurrentCharFormat(self, fmt):
        pass

    def mergeCurrentCharFormat(self, fmt):
        pass

    def setCurrentFont(self, font):
        self.setFont(font)

    def setFontWeight(self, weight):
        pass

    def setFontItalic(self, on):
        pass

    def setFontUnderline(self, on):
        pass

    def setTextColor(self, color):
        pass

    def setAlignment(self, alignment):
        pass

    def lineWrapColumnOrWidth(self):
        return 0

    def setLineWrapColumnOrWidth(self, width):
        pass


class QTextBrowser(QTextEdit):
    anchorClicked = Signal(QUrl)
    highlighted = Signal(QUrl)
    sourceChanged = Signal(QUrl)
    backwardAvailable = Signal(bool)
    forwardAvailable = Signal(bool)
    historyChanged = Signal()

    _q_kind = "html"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q_readonly = True
        self._q_open_links = True
        self._q_open_external = False
        self._q_source = QUrl()
        self._q_search_paths = []

    def _native(self):
        record = super()._native()
        record["html"] = self._q_html if self._q_html is not None else "<pre>" + _escape(self._q_text) + "</pre>"
        record["sel"] = True
        return record

    def setHtml(self, html):
        super().setHtml(html)
        self._rec_dirty()

    def setPlainText(self, text):
        super().setPlainText(text)
        self._rec_dirty()

    def setReadOnly(self, on):
        pass

    def openLinks(self):
        return self._q_open_links

    def setOpenLinks(self, on):
        self._q_open_links = bool(on)

    def openExternalLinks(self):
        return self._q_open_external

    def setOpenExternalLinks(self, on):
        self._q_open_external = bool(on)

    def source(self):
        return QUrl(self._q_source)

    def setSource(self, url, *args):
        self._q_source = QUrl(url)
        self.sourceChanged.emit(QUrl(url))

    def searchPaths(self):
        return list(self._q_search_paths)

    def setSearchPaths(self, paths):
        self._q_search_paths = list(paths)

    def reload(self):
        pass

    def home(self):
        pass

    def backward(self):
        pass

    def forward(self):
        pass

    def isBackwardAvailable(self):
        return False

    def isForwardAvailable(self):
        return False

    def clearHistory(self):
        pass

    def _host_link(self, href):
        url = QUrl(href)
        self.anchorClicked.emit(url)
        if self._q_open_external and url.scheme() in ("http", "https", "mailto"):
            GUI.cmds.append({"c": "open-url", "url": href})
        elif self._q_open_links:
            self.setSource(url)

    def _host_text(self, text, start, end):
        pass
