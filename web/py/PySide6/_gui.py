"""QtGui without Qt, apart from painting: input events, actions, icons, key sequences, the undo stack,
the clipboard and the application object of the GUI layer."""

import os
import time

from ._base import Qt, QEnum, QtBase
from ._core import (
    Null, QCoreApplication, QEvent, QMimeData, QObject, QTimer, Signal, is_valid, note_unimplemented,
)
from ._geom import QPoint, QPointF, QRect, QRectF, QSize, QSizeF
from ._paint import QColor, QFont, QPixmap

# Events


class QInputEvent(QEvent):
    def __init__(self, kind, modifiers=0):
        super().__init__(kind)
        self._modifiers = QEnum(int(modifiers), "", "KeyboardModifier")
        self._timestamp = int(time.monotonic() * 1000)

    def modifiers(self):
        return self._modifiers

    def timestamp(self):
        return self._timestamp

    def device(self):
        return Null

    pointingDevice = device


class QSinglePointEvent(QInputEvent):
    def __init__(self, kind, local, global_pos, button, buttons, modifiers):
        super().__init__(kind, modifiers)
        self._local = QPointF(local)
        self._global = QPointF(global_pos)
        self._button = QEnum(int(button), "", "MouseButton")
        self._buttons = QEnum(int(buttons), "", "MouseButton")

    def position(self):
        return QPointF(self._local)

    localPos = position
    scenePosition = position
    windowPos = position

    def pos(self):
        return self._local.toPoint()

    def x(self):
        return self.pos().x()

    def y(self):
        return self.pos().y()

    def globalPosition(self):
        return QPointF(self._global)

    screenPos = globalPosition

    def globalPos(self):
        return self._global.toPoint()

    def globalX(self):
        return self.globalPos().x()

    def globalY(self):
        return self.globalPos().y()

    def button(self):
        return self._button

    def buttons(self):
        return self._buttons


class QMouseEvent(QSinglePointEvent):
    def __init__(self, kind, local, *args):
        # (type, local, button, buttons, modifiers), (type, local, global, button, buttons, modifiers) and
        # (type, local, scene, global, button, buttons, modifiers) are the forms of Qt.
        points = [a for a in args if isinstance(a, (QPoint, QPointF))]
        rest = [a for a in args if not isinstance(a, (QPoint, QPointF))]
        global_pos = points[-1] if points else local
        button = rest[0] if len(rest) > 0 else Qt.NoButton
        buttons = rest[1] if len(rest) > 1 else Qt.NoButton
        modifiers = rest[2] if len(rest) > 2 else Qt.NoModifier
        super().__init__(kind, local, global_pos, button, buttons, modifiers)

    def source(self):
        return Qt.MouseEventNotSynthesized

    def flags(self):
        return 0


class QEnterEvent(QSinglePointEvent):
    def __init__(self, local, scene=None, global_pos=None):
        super().__init__(QEvent.Enter, local, global_pos if global_pos is not None else local,
                         Qt.NoButton, Qt.NoButton, Qt.NoModifier)


class QHoverEvent(QSinglePointEvent):
    def __init__(self, kind, pos, *args):
        super().__init__(kind, pos, pos, Qt.NoButton, Qt.NoButton, Qt.NoModifier)

    def oldPos(self):
        return self.pos()


class QWheelEvent(QSinglePointEvent):
    def __init__(self, pos, global_pos, pixel_delta, angle_delta, buttons=0, modifiers=0, phase=None,
                 inverted=False, *args):
        super().__init__(QEvent.Wheel, pos, global_pos, Qt.NoButton, buttons, modifiers)
        self._pixel = QPoint(pixel_delta)
        self._angle = QPoint(angle_delta)
        self._inverted = bool(inverted)

    def angleDelta(self):
        return QPoint(self._angle)

    def pixelDelta(self):
        return QPoint(self._pixel)

    def phase(self):
        return Qt.NoScrollPhase

    def inverted(self):
        return self._inverted

    def hasPixelDelta(self):
        return not self._pixel.isNull()


class QKeyCombination(QtBase):
    def __init__(self, modifiers=0, key=0):
        self._modifiers = QEnum(int(modifiers), "", "KeyboardModifier")
        self._key = QEnum(int(key), _KEY_NAMES.get(int(key), ""), "Key")

    def key(self):
        return self._key

    def keyboardModifiers(self):
        return self._modifiers

    def toCombined(self):
        return int(self._key) | int(self._modifiers)

    def __eq__(self, other):
        return isinstance(other, QKeyCombination) and other.toCombined() == self.toCombined()

    def __hash__(self):
        return hash(self.toCombined())


class QKeyEvent(QInputEvent):
    def __init__(self, kind, key, modifiers=0, text="", autorep=False, count=1, *args):
        super().__init__(kind, modifiers)
        self._key = int(key)
        self._text = str(text or "")
        self._autorep = bool(autorep)
        self._count = int(count)

    def key(self):
        return QEnum(self._key, _KEY_NAMES.get(self._key, ""), "Key")

    def text(self):
        return self._text

    def isAutoRepeat(self):
        return self._autorep

    def count(self):
        return self._count

    def keyCombination(self):
        return QKeyCombination(self._modifiers, self._key)

    def matches(self, standard):
        mods = int(self._modifiers) & ~int(Qt.KeypadModifier)
        return any(combo == (self._key | mods) for combo in _standard_combos(standard))

    def nativeScanCode(self):
        return 0

    nativeVirtualKey = nativeScanCode
    nativeModifiers = nativeScanCode


class QResizeEvent(QEvent):
    def __init__(self, size, old_size):
        super().__init__(QEvent.Resize)
        self._size = QSize(size)
        self._old = QSize(old_size)

    def size(self):
        return QSize(self._size)

    def oldSize(self):
        return QSize(self._old)


class QMoveEvent(QEvent):
    def __init__(self, pos, old_pos):
        super().__init__(QEvent.Move)
        self._pos = QPoint(pos)
        self._old = QPoint(old_pos)

    def pos(self):
        return QPoint(self._pos)

    def oldPos(self):
        return QPoint(self._old)


class QPaintEvent(QEvent):
    def __init__(self, rect=None):
        super().__init__(QEvent.Paint)
        self._rect = QRect(rect) if rect is not None else QRect()

    def rect(self):
        return QRect(self._rect)

    def region(self):
        from ._paint import QRegion
        return QRegion(self._rect)


class QCloseEvent(QEvent):
    def __init__(self):
        super().__init__(QEvent.Close)


class QShowEvent(QEvent):
    def __init__(self):
        super().__init__(QEvent.Show)


class QHideEvent(QEvent):
    def __init__(self):
        super().__init__(QEvent.Hide)


class QFocusEvent(QEvent):
    def __init__(self, kind, reason=None):
        super().__init__(kind)
        self._reason = reason if reason is not None else Qt.OtherFocusReason

    def reason(self):
        return self._reason

    def gotFocus(self):
        return self._type == QEvent.FocusIn

    def lostFocus(self):
        return self._type == QEvent.FocusOut


class QContextMenuEvent(QInputEvent):
    def __init__(self, reason, pos, global_pos=None, modifiers=0):
        super().__init__(QEvent.ContextMenu, modifiers)
        self._reason = reason
        self._pos = QPoint(pos)
        self._global = QPoint(global_pos) if global_pos is not None else QPoint(pos)

    def reason(self):
        return self._reason

    def pos(self):
        return QPoint(self._pos)

    def x(self):
        return self._pos.x()

    def y(self):
        return self._pos.y()

    def globalPos(self):
        return QPoint(self._global)

    def globalX(self):
        return self._global.x()

    def globalY(self):
        return self._global.y()


class QHelpEvent(QEvent):
    def __init__(self, kind, pos, global_pos):
        super().__init__(kind)
        self._pos = QPoint(pos)
        self._global = QPoint(global_pos)

    def pos(self):
        return QPoint(self._pos)

    def x(self):
        return self._pos.x()

    def y(self):
        return self._pos.y()

    def globalPos(self):
        return QPoint(self._global)

    def globalX(self):
        return self._global.x()

    def globalY(self):
        return self._global.y()


class QDropEvent(QEvent):
    def __init__(self, pos, actions, data, buttons=0, modifiers=0, kind=None):
        super().__init__(kind if kind is not None else QEvent.Drop)
        self._accepted = False
        self._pos = QPointF(pos)
        self._actions = actions
        self._data = data
        self._buttons = QEnum(int(buttons), "", "MouseButton")
        self._modifiers = QEnum(int(modifiers), "", "KeyboardModifier")
        self._action = Qt.MoveAction if int(actions) & int(Qt.MoveAction) else Qt.CopyAction
        self._proposed = self._action
        self._source = None

    def position(self):
        return QPointF(self._pos)

    posF = position

    def pos(self):
        return self._pos.toPoint()

    def mimeData(self):
        return self._data

    def possibleActions(self):
        return self._actions

    def proposedAction(self):
        return self._proposed

    def dropAction(self):
        return self._action

    def setDropAction(self, action):
        self._action = action

    def acceptProposedAction(self):
        self._action = self._proposed
        self.accept()

    def source(self):
        return self._source

    def buttons(self):
        return self._buttons

    mouseButtons = buttons

    def modifiers(self):
        return self._modifiers

    keyboardModifiers = modifiers


class QDragMoveEvent(QDropEvent):
    def __init__(self, pos, actions, data, buttons=0, modifiers=0, kind=None):
        super().__init__(pos, actions, data, buttons, modifiers, kind if kind is not None else QEvent.DragMove)

    def answerRect(self):
        return QRect(self.pos(), QSize(1, 1))

    def accept(self, *rect):
        self._accepted = True

    def ignore(self, *rect):
        self._accepted = False


class QDragEnterEvent(QDragMoveEvent):
    def __init__(self, pos, actions, data, buttons=0, modifiers=0):
        super().__init__(pos, actions, data, buttons, modifiers, QEvent.DragEnter)


class QDragLeaveEvent(QEvent):
    def __init__(self):
        super().__init__(QEvent.DragLeave)


class QActionEvent(QEvent):
    def __init__(self, kind, action, before=None):
        super().__init__(kind)
        self._action = action
        self._before = before

    def action(self):
        return self._action

    def before(self):
        return self._before


class QTimerEvent(QEvent):
    def __init__(self, timer_id):
        super().__init__(QEvent.Timer)
        self._id = timer_id

    def timerId(self):
        return self._id


class QStatusTipEvent(QEvent):
    def __init__(self, tip):
        super().__init__(QEvent.StatusTip)
        self._tip = tip

    def tip(self):
        return self._tip


class QWindowStateChangeEvent(QEvent):
    def __init__(self, old_state):
        super().__init__(QEvent.WindowStateChange)
        self._old = old_state

    def oldState(self):
        return self._old


class QFileOpenEvent(QEvent):
    def __init__(self, path):
        super().__init__(QEvent.FileOpen)
        self._path = path

    def file(self):
        return self._path


# Keys

_KEY_NAMES = {}
_KEYS_BY_NAME = {}


def _load_keys():
    if _KEYS_BY_NAME:
        return
    from ._base import _data
    for name, value in _data().get("Qt", {}).get("Key", {}).items():
        _KEYS_BY_NAME[name] = value
        _KEY_NAMES.setdefault(value, name)


_load_keys()

_MOD_BITS = (("Ctrl", int(Qt.ControlModifier)), ("Alt", int(Qt.AltModifier)), ("Shift", int(Qt.ShiftModifier)),
             ("Meta", int(Qt.MetaModifier)))
_MOD_MASK = int(Qt.ControlModifier) | int(Qt.AltModifier) | int(Qt.ShiftModifier) | int(Qt.MetaModifier)
_MOD_WORDS = {"ctrl": int(Qt.ControlModifier), "control": int(Qt.ControlModifier), "alt": int(Qt.AltModifier),
              "shift": int(Qt.ShiftModifier), "meta": int(Qt.MetaModifier), "win": int(Qt.MetaModifier),
              "cmd": int(Qt.ControlModifier)}
# How Qt writes the keys that have no letter of their own.
_KEY_TEXT = {
    "Escape": "Esc", "Delete": "Del", "Insert": "Ins", "PageUp": "PgUp", "PageDown": "PgDown",
    "Return": "Return", "Enter": "Enter", "Backspace": "Backspace", "Space": "Space", "Tab": "Tab",
    "Backtab": "Backtab", "Home": "Home", "End": "End", "Left": "Left", "Right": "Right", "Up": "Up",
    "Down": "Down", "Plus": "+", "Minus": "-", "Equal": "=", "Comma": ",", "Period": ".", "Slash": "/",
    "Backslash": "\\", "Semicolon": ";", "Apostrophe": "'", "BracketLeft": "[", "BracketRight": "]",
    "QuoteLeft": "`", "Asterisk": "*", "Question": "?", "Less": "<", "Greater": ">", "Colon": ":",
    "Exclam": "!", "At": "@", "NumberSign": "#", "Dollar": "$", "Percent": "%", "AsciiCircum": "^",
    "Ampersand": "&", "ParenLeft": "(", "ParenRight": ")", "Underscore": "_", "BraceLeft": "{",
    "BraceRight": "}", "Bar": "|", "AsciiTilde": "~", "QuoteDbl": '"',
}
_TEXT_KEY = {text.lower(): name for name, text in _KEY_TEXT.items()}
_TEXT_KEY.update({"esc": "Escape", "del": "Delete", "ins": "Insert", "pgup": "PageUp", "pgdown": "PageDown",
                  "pgdn": "PageDown", "page up": "PageUp", "page down": "PageDown", "return": "Return"})


def _key_from_text(word):
    low = word.lower()
    if low in _TEXT_KEY:
        return _KEYS_BY_NAME["Key_" + _TEXT_KEY[low]]
    if len(word) == 1:
        return ord(word.upper())
    name = "Key_" + word[:1].upper() + word[1:]
    if name in _KEYS_BY_NAME:
        return _KEYS_BY_NAME[name]
    for known, value in _KEYS_BY_NAME.items():
        if known.lower() == "key_" + low:
            return value
    return 0


def _key_text(key):
    name = _KEY_NAMES.get(key, "")[4:]
    if name in _KEY_TEXT:
        return _KEY_TEXT[name]
    if 0x20 < key < 0x7F:
        return chr(key)
    return name


def _parse_combo(text):
    """One key combination such as "Ctrl+Shift+Z" or "Ctrl++" as key | modifiers."""
    text = text.strip()
    if not text:
        return 0
    mods = 0
    while True:
        cut = text.find("+", 1)
        if cut <= 0:
            break
        word = text[:cut].strip().lower()
        if word not in _MOD_WORDS:
            break
        mods |= _MOD_WORDS[word]
        text = text[cut + 1:]
    key = _key_from_text(text.strip() or "+")
    return (key | mods) if key else 0


_STANDARD = {
    "HelpContents": ["F1"], "WhatsThis": ["Shift+F1"], "Open": ["Ctrl+O"], "Close": ["Ctrl+F4", "Ctrl+W"],
    "Save": ["Ctrl+S"], "New": ["Ctrl+N"], "Delete": ["Del"], "Cut": ["Ctrl+X", "Shift+Del"],
    "Copy": ["Ctrl+C", "Ctrl+Ins"], "Paste": ["Ctrl+V", "Shift+Ins"], "Undo": ["Ctrl+Z", "Alt+Backspace"],
    "Redo": ["Ctrl+Y", "Ctrl+Shift+Z", "Alt+Shift+Backspace"], "Back": ["Alt+Left", "Backspace"],
    "Forward": ["Alt+Right", "Shift+Backspace"], "Refresh": ["F5"], "ZoomIn": ["Ctrl++"], "ZoomOut": ["Ctrl+-"],
    "Print": ["Ctrl+P"], "AddTab": ["Ctrl+T"], "NextChild": ["Ctrl+Tab"], "PreviousChild": ["Ctrl+Shift+Tab"],
    "Find": ["Ctrl+F"], "FindNext": ["F3", "Ctrl+G"], "FindPrevious": ["Shift+F3", "Ctrl+Shift+G"],
    "Replace": ["Ctrl+H"], "SelectAll": ["Ctrl+A"], "Bold": ["Ctrl+B"], "Italic": ["Ctrl+I"],
    "Underline": ["Ctrl+U"], "MoveToNextChar": ["Right"], "MoveToPreviousChar": ["Left"],
    "MoveToNextLine": ["Down"], "MoveToPreviousLine": ["Up"], "MoveToNextPage": ["PgDown"],
    "MoveToPreviousPage": ["PgUp"], "MoveToStartOfLine": ["Home"], "MoveToEndOfLine": ["End"],
    "MoveToStartOfDocument": ["Ctrl+Home"], "MoveToEndOfDocument": ["Ctrl+End"],
    "SelectNextChar": ["Shift+Right"], "SelectPreviousChar": ["Shift+Left"], "SelectNextLine": ["Shift+Down"],
    "SelectPreviousLine": ["Shift+Up"], "InsertParagraphSeparator": ["Return", "Enter"],
    "InsertLineSeparator": ["Shift+Return", "Shift+Enter"], "SaveAs": ["Ctrl+Shift+S"], "Preferences": [],
    "Quit": [], "FullScreen": ["F11", "Alt+Enter"], "Deselect": ["Ctrl+Shift+A"], "Cancel": ["Esc"],
    "DeleteStartOfWord": ["Ctrl+Backspace"], "DeleteEndOfWord": ["Ctrl+Del"], "Backspace": ["Backspace"],
}


def _standard_combos(standard):
    name = getattr(standard, "name", "")
    return [_parse_combo(text) for text in _STANDARD.get(name, [])]


class QKeySequence(QtBase):
    def __init__(self, *keys):
        self._combos = []
        for key in keys:
            if isinstance(key, QKeySequence):
                self._combos.extend(key._combos)
            elif isinstance(key, str):
                self._combos.extend(c for c in (_parse_combo(part) for part in key.split(", ")) if c)
            elif isinstance(key, QKeyCombination):
                self._combos.append(key.toCombined())
            elif getattr(key, "etype", "") == "StandardKey":
                self._combos.extend(_standard_combos(key)[:1])
            elif key:
                self._combos.append(int(key))

    @staticmethod
    def fromString(text, *fmt):
        return QKeySequence(text)

    @staticmethod
    def keyBindings(standard):
        return [QKeySequence(combo) for combo in _standard_combos(standard)]

    @staticmethod
    def mnemonic(text):
        return QKeySequence()

    def toString(self, *fmt):
        parts = []
        for combo in self._combos:
            words = [name for name, bit in _MOD_BITS if combo & bit]
            words.append(_key_text(combo & ~_MOD_MASK & ~int(Qt.KeypadModifier)))
            parts.append("+".join(words))
        return ", ".join(parts)

    def isEmpty(self):
        return not self._combos

    def count(self):
        return len(self._combos)

    def matches(self, other):
        return 2 if self == other else 0

    def __getitem__(self, index):
        combo = self._combos[index]
        return QKeyCombination(combo & (_MOD_MASK | int(Qt.KeypadModifier)), combo & ~_MOD_MASK & ~int(Qt.KeypadModifier))

    def __len__(self):
        return len(self._combos)

    def __eq__(self, other):
        if isinstance(other, str) or getattr(other, "etype", "") == "StandardKey":
            other = QKeySequence(other)
        return isinstance(other, QKeySequence) and other._combos == self._combos

    def __hash__(self):
        return hash(tuple(self._combos))

    def __bool__(self):
        return bool(self._combos)

    def __repr__(self):
        return f"QKeySequence({self.toString()!r})"


# How the page names keys (KeyboardEvent.key) that are not one character.
_DOM_KEYS = {
    "Escape": "Escape", "Tab": "Tab", "Backspace": "Backspace", "Enter": "Return", "Insert": "Insert",
    "Delete": "Delete", "Pause": "Pause", "PrintScreen": "Print", "Home": "Home", "End": "End",
    "ArrowLeft": "Left", "ArrowUp": "Up", "ArrowRight": "Right", "ArrowDown": "Down", "PageUp": "PageUp",
    "PageDown": "PageDown", "Shift": "Shift", "Control": "Control", "Meta": "Meta", "Alt": "Alt",
    "CapsLock": "CapsLock", "NumLock": "NumLock", "ScrollLock": "ScrollLock", "ContextMenu": "Menu", " ": "Space",
}


def key_from_dom(key, code=""):
    """(Qt key, text) of a KeyboardEvent."""
    if key in _DOM_KEYS:
        name = _DOM_KEYS[key]
        if name == "Return" and code == "NumpadEnter":
            name = "Enter"
        text = {"Return": "\r", "Enter": "\r", "Space": " ", "Tab": "\t"}.get(name, "")
        return _KEYS_BY_NAME["Key_" + name], text
    if len(key) > 1 and key[0] == "F" and key[1:].isdigit():
        return _KEYS_BY_NAME.get("Key_" + key, 0), ""
    if len(key) == 1:
        if key.isalpha() and key.upper() != key.lower() and len(key.upper()) == 1 and ord(key.upper()) < 0x250:
            return ord(key.upper()), key
        return (ord(key) if ord(key) < 0x10000 else 0), key
    return 0, ""


# Actions


class QAction(QObject):
    triggered = Signal(bool)
    toggled = Signal(bool)
    changed = Signal()
    hovered = Signal()
    enabledChanged = Signal(bool)
    checkableChanged = Signal(bool)
    visibleChanged = Signal()

    def __init__(self, *args):
        parent = None
        text = ""
        icon = None
        for arg in args:
            if isinstance(arg, QObject):
                parent = arg
            elif isinstance(arg, str):
                text = arg
            elif isinstance(arg, QIcon):
                icon = arg
        super().__init__(parent)
        self._text = text
        self._icon = icon if icon is not None else QIcon()
        self._shortcuts = []
        self._enabled = True
        self._visible = True
        self._checkable = False
        self._checked = False
        self._separator = False
        self._tooltip = ""
        self._status_tip = ""
        self._whats_this = ""
        self._data = None
        self._menu = None
        self._group = None
        self._font = None
        self._icon_text = ""
        self._context = Qt.WindowShortcut
        self._widgets = []
        self._auto_repeat = True

    def _changed(self):
        self.changed.emit()
        for widget in list(self._widgets):
            if is_valid(widget):
                widget._action_changed(self)

    def text(self):
        return self._text

    def setText(self, text):
        if text != self._text:
            self._text = text
            self._changed()

    def iconText(self):
        return self._icon_text or self._text.replace("&", "")

    def setIconText(self, text):
        self._icon_text = text
        self._changed()

    def icon(self):
        return self._icon

    def setIcon(self, icon):
        self._icon = icon if isinstance(icon, QIcon) else QIcon(icon)
        self._changed()

    def shortcut(self):
        return self._shortcuts[0] if self._shortcuts else QKeySequence()

    def shortcuts(self):
        return list(self._shortcuts)

    def setShortcut(self, shortcut):
        seq = QKeySequence(shortcut)
        self._shortcuts = [seq] if not seq.isEmpty() else []
        self._changed()

    def setShortcuts(self, shortcuts):
        if getattr(shortcuts, "etype", "") == "StandardKey":
            self._shortcuts = QKeySequence.keyBindings(shortcuts)
        else:
            self._shortcuts = [QKeySequence(s) for s in shortcuts]
        self._changed()

    def setShortcutContext(self, context):
        self._context = context

    def shortcutContext(self):
        return self._context

    def setAutoRepeat(self, on):
        self._auto_repeat = bool(on)

    def autoRepeat(self):
        return self._auto_repeat

    def isEnabled(self):
        # An action that is not visible is not enabled either.
        return self._enabled and self._visible and (self._group is None or self._group.isEnabled())

    def setEnabled(self, enabled):
        enabled = bool(enabled)
        if enabled != self._enabled:
            before = self.isEnabled()
            self._enabled = enabled
            if self.isEnabled() != before:
                self._changed()
                self.enabledChanged.emit(self.isEnabled())

    def setDisabled(self, disabled):
        self.setEnabled(not disabled)

    def isVisible(self):
        return self._visible

    def setVisible(self, visible):
        visible = bool(visible)
        if visible != self._visible:
            before = self.isEnabled()
            self._visible = visible
            self._changed()
            if self.isEnabled() != before:
                self.enabledChanged.emit(self.isEnabled())
            self.visibleChanged.emit()

    def isCheckable(self):
        return self._checkable

    def setCheckable(self, checkable):
        checkable = bool(checkable)
        if checkable != self._checkable:
            self._checkable = checkable
            if not checkable:
                self._checked = False
            self._changed()
            self.checkableChanged.emit(checkable)

    def isChecked(self):
        return self._checked

    def setChecked(self, checked):
        checked = bool(checked) and self._checkable
        if checked == self._checked:
            return
        if not checked and self._group is not None and self._group.isExclusive() \
                and self._group.checkedAction() is self and not self._group._unchecking:
            return
        self._checked = checked
        if checked and self._group is not None:
            self._group._checked(self)
        self._changed()
        self.toggled.emit(checked)

    def toggle(self):
        self.setChecked(not self._checked)

    def trigger(self):
        self.activate(QAction.Trigger)

    def activate(self, event=None):
        if event is not None and getattr(event, "name", "") == "Hover":
            self.hovered.emit()
            return
        if not self.isEnabled():
            return
        if self._checkable:
            exclusive = self._group is not None and self._group.isExclusive()
            if not (exclusive and self._checked):
                self.setChecked(not self._checked)
        self.triggered.emit(self._checked)
        if self._group is not None:
            self._group.triggered.emit(self)

    def hover(self):
        self.hovered.emit()

    def isSeparator(self):
        return self._separator

    def setSeparator(self, on):
        self._separator = bool(on)
        self._changed()

    def toolTip(self):
        return self._tooltip or self._text.replace("&", "")

    def setToolTip(self, tip):
        self._tooltip = tip
        self._changed()

    def statusTip(self):
        return self._status_tip

    def setStatusTip(self, tip):
        self._status_tip = tip

    def whatsThis(self):
        return self._whats_this

    def setWhatsThis(self, text):
        self._whats_this = text

    def data(self):
        return self._data

    def setData(self, data):
        self._data = data

    def menu(self):
        return self._menu

    def setMenu(self, menu):
        self._menu = menu
        self._changed()

    def actionGroup(self):
        return self._group

    def setActionGroup(self, group):
        if group is not None:
            group.addAction(self)
        elif self._group is not None:
            self._group.removeAction(self)

    def font(self):
        return self._font if self._font is not None else QGuiApplication.font()

    def setFont(self, font):
        self._font = QFont(font)
        self._changed()

    def setIconVisibleInMenu(self, on):
        pass

    def isIconVisibleInMenu(self):
        return True

    def setShortcutVisibleInContextMenu(self, on):
        pass

    def setMenuRole(self, role):
        pass

    def menuRole(self):
        return QAction.NoRole

    def setPriority(self, priority):
        pass

    def associatedObjects(self):
        return [w for w in self._widgets if is_valid(w)]

    associatedWidgets = associatedObjects

    def parentWidget(self):
        parent = self.parent()
        while parent is not None and not parent.isWidgetType():
            parent = parent.parent()
        return parent

    def showStatusText(self, *args):
        return False

    def _delete(self):
        for widget in list(self._widgets):
            if is_valid(widget):
                widget.removeAction(self)
        super()._delete()


class QActionGroup(QObject):
    triggered = Signal(object)
    hovered = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._actions = []
        self._exclusive = True
        self._enabled = True
        self._visible = True
        self._unchecking = False

    def addAction(self, action, *args):
        if isinstance(action, str):
            action = QAction(action, self)
        elif isinstance(action, QIcon):
            action = QAction(action, args[0] if args else "", self)
        if action not in self._actions:
            if action._group is not None:
                action._group.removeAction(action)
            self._actions.append(action)
            action._group = self
            if action.isChecked():
                self._checked(action)
        return action

    def removeAction(self, action):
        if action in self._actions:
            self._actions.remove(action)
            action._group = None

    def actions(self):
        return list(self._actions)

    def checkedAction(self):
        for action in self._actions:
            if action._checked:
                return action
        return None

    def _checked(self, action):
        if not self._exclusive:
            return
        self._unchecking = True
        try:
            for other in self._actions:
                if other is not action and other._checked:
                    other.setChecked(False)
        finally:
            self._unchecking = False

    def isExclusive(self):
        return self._exclusive

    def setExclusive(self, exclusive):
        self._exclusive = bool(exclusive)

    def setExclusionPolicy(self, policy):
        self._exclusive = getattr(policy, "name", "Exclusive") != "None_"

    def isEnabled(self):
        return self._enabled

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)
        for action in self._actions:
            action._changed()

    def setDisabled(self, disabled):
        self.setEnabled(not disabled)

    def isVisible(self):
        return self._visible

    def setVisible(self, visible):
        self._visible = bool(visible)
        for action in self._actions:
            action.setVisible(visible)


class QShortcut(QObject):
    activated = Signal()
    activatedAmbiguously = Signal()
    _all = []

    def __init__(self, *args, **kwargs):
        key = None
        parent = None
        slot = None
        for arg in args:
            if isinstance(arg, QObject):
                parent = arg
            elif isinstance(arg, (QKeySequence, str)) or getattr(arg, "etype", "") in ("StandardKey", "Key"):
                key = arg
            elif callable(arg) and slot is None:
                slot = arg
        super().__init__(parent)
        self._key = QKeySequence(key) if key is not None else QKeySequence()
        self._enabled = True
        self._context = kwargs.get("context", Qt.WindowShortcut)
        self._auto_repeat = True
        slot = kwargs.get("activated", slot)
        if slot is not None:
            self.activated.connect(slot)
        QShortcut._all.append(self)

    def key(self):
        return self._key

    def setKey(self, key):
        self._key = QKeySequence(key)

    def keys(self):
        return [self._key]

    def setKeys(self, keys):
        self._key = QKeySequence(keys[0]) if keys else QKeySequence()

    def isEnabled(self):
        return self._enabled

    def setEnabled(self, enabled):
        self._enabled = bool(enabled)

    def setContext(self, context):
        self._context = context

    def context(self):
        return self._context

    def setAutoRepeat(self, on):
        self._auto_repeat = bool(on)

    def autoRepeat(self):
        return self._auto_repeat

    def parentWidget(self):
        return self.parent()

    def _delete(self):
        if self in QShortcut._all:
            QShortcut._all.remove(self)
        super()._delete()


# Icons


def _image_size(path):
    """The natural size of an image file, from its header."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return 0, 0
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
    if b"<svg" in head:
        import re
        text = head.decode("utf-8", "replace")
        tag = text[text.find("<svg"):]
        tag = tag[:tag.find(">") + 1] if ">" in tag else tag
        box = re.search(r'viewBox\s*=\s*["\']\s*([-\d.eE]+)[\s,]+([-\d.eE]+)[\s,]+([-\d.eE]+)[\s,]+([-\d.eE]+)', tag)
        width = re.search(r'\swidth\s*=\s*["\']([\d.]+)(px)?["\']', tag)
        height = re.search(r'\sheight\s*=\s*["\']([\d.]+)(px)?["\']', tag)
        if width and height:
            return round(float(width.group(1))), round(float(height.group(1)))
        if box:
            return round(float(box.group(3))), round(float(box.group(4)))
        return 24, 24
    if head[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(head):
            if head[i] != 0xFF:
                break
            marker, size = head[i + 1], int.from_bytes(head[i + 2:i + 4], "big")
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(head[i + 7:i + 9], "big"), int.from_bytes(head[i + 5:i + 7], "big")
            i += 2 + size
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:10], "little")
    if head[:2] == b"BM":
        return int.from_bytes(head[18:22], "little"), abs(int.from_bytes(head[22:26], "little", signed=True))
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return _tiff_size(path, "little" if head[:2] == b"II" else "big")
    return 0, 0


def _tiff_size(path, order):
    """Width and height from the first directory of a TIFF file."""
    try:
        with open(path, "rb") as f:
            f.seek(4)
            f.seek(int.from_bytes(f.read(4), order))
            entries = f.read(2 + 12 * int.from_bytes(f.read(2), order))
    except OSError:
        return 0, 0
    found = {}
    for at in range(0, len(entries) - 11, 12):
        tag, kind = int.from_bytes(entries[at:at + 2], order), int.from_bytes(entries[at + 2:at + 4], order)
        if tag in (256, 257):
            found[tag] = int.from_bytes(entries[at + 8:at + (10 if kind == 3 else 12)], order)
    return found.get(256, 0), found.get(257, 0)


def _image_dots_per_meter(path):
    """The resolution a PNG file states, or 0."""
    try:
        with open(path, "rb") as f:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                return 0
            while True:
                head = f.read(8)
                if len(head) < 8 or head[4:] == b"IDAT":
                    return 0
                size = int.from_bytes(head[:4], "big")
                if head[4:] == b"pHYs":
                    body = f.read(size)
                    return int.from_bytes(body[:4], "big") if len(body) >= 9 and body[8] == 1 else 0
                f.seek(size + 4, 1)
    except OSError:
        return 0


class QIcon(QtBase):
    def __init__(self, source=None):
        self._path = ""
        self._pixmap = None
        self._size = (0, 0)
        if isinstance(source, QIcon):
            self._path, self._pixmap, self._size = source._path, source._pixmap, source._size
        elif isinstance(source, QPixmap):
            if not source.isNull():
                self._pixmap = source
                self._size = (source.width(), source.height())
        elif isinstance(source, (str, os.PathLike)) and str(source):
            self.addFile(str(source))

    @staticmethod
    def fromTheme(*args):
        return QIcon()

    @staticmethod
    def hasThemeIcon(name):
        return False

    def addFile(self, path, *args):
        path = str(path)
        if os.path.isfile(path):
            self._path = path
            self._size = _image_size(path)

    def addPixmap(self, pixmap, *args):
        if not pixmap.isNull() and self.isNull():
            self._pixmap = pixmap
            self._size = (pixmap.width(), pixmap.height())

    def isNull(self):
        return not self._path and self._pixmap is None

    def name(self):
        return ""

    def cacheKey(self):
        return hash((self._path, id(self._pixmap)))

    def availableSizes(self, *args):
        return [] if self.isNull() else [QSize(*self._size)]

    def actualSize(self, size, *args):
        if self.isNull():
            return QSize()
        size = QSize(size) if not isinstance(size, QSize) else size
        w, h = self._size
        if w <= 0 or h <= 0:
            return QSize(size)
        # A vector icon fills the size asked for; a bitmap is never drawn larger than it is.
        scale = min(size.width() / w, size.height() / h)
        if self._path.lower().endswith(".svg") or scale < 1:
            return QSize(round(w * scale), round(h * scale))
        return QSize(w, h)

    def _source(self):
        if self._pixmap is not None:
            return self._pixmap
        return QPixmap(self._path)

    def pixmap(self, *args):
        """pixmap(size), pixmap(w, h), pixmap(extent), each with an optional mode and state."""
        numbers = [a for a in args if isinstance(a, (int, float)) and not getattr(a, "etype", "")]
        sizes = [a for a in args if isinstance(a, QSize)]
        mode = next((a for a in args if getattr(a, "etype", "") == "Mode"), None)
        if sizes:
            size = sizes[0]
        elif len(numbers) >= 2:
            size = QSize(int(numbers[0]), int(numbers[1]))
        elif numbers:
            size = QSize(int(numbers[0]), int(numbers[0]))
        else:
            size = QSize(*self._size)
        if self.isNull():
            return QPixmap()
        actual = self.actualSize(size)
        pm = QPixmap(actual.width(), actual.height())
        pm.fill(Qt.transparent)
        from ._paint import QPainter
        p = QPainter(pm)
        if mode is not None and getattr(mode, "name", "") == "Disabled":
            p._q_gray = self._q_gray_ground()
        p.drawPixmap(QRect(0, 0, actual.width(), actual.height()), self._source())
        p.end()
        return pm

    @staticmethod
    def _q_gray_ground(palette=None):
        """The colour the grays of a disabled picture are made from: the window colour of a disabled widget."""
        palette = QGuiApplication.palette() if palette is None else palette
        return palette.color(QPalette.Disabled, QPalette.Window).name()

    def paint(self, painter, *args):
        """paint(painter, rect, alignment, mode, state) and paint(painter, x, y, w, h, ...)."""
        if isinstance(args[0], (QRect, QRectF)):
            rect, rest = QRect(args[0]) if isinstance(args[0], QRect) else args[0].toRect(), args[1:]
        else:
            rect, rest = QRect(int(args[0]), int(args[1]), int(args[2]), int(args[3])), args[4:]
        if self.isNull() or rect.width() <= 0 or rect.height() <= 0:
            return
        alignment = int(rest[0]) if rest else int(Qt.AlignCenter)
        mode = next((a for a in rest[1:] if getattr(a, "etype", "") == "Mode"), None)
        size = self.actualSize(rect.size())
        x = rect.x()
        y = rect.y()
        # Half a pixel goes where the halves of the two sizes put it, as in Qt.
        if alignment & int(Qt.AlignRight):
            x += rect.width() - size.width()
        elif alignment & int(Qt.AlignHCenter):
            x += rect.width() // 2 - size.width() // 2
        if alignment & int(Qt.AlignVCenter):
            y += rect.height() // 2 - size.height() // 2
        elif alignment & int(Qt.AlignBottom):
            y += rect.height() - size.height()
        before = painter._q_gray
        if mode is not None and getattr(mode, "name", "") == "Disabled":
            painter._q_gray = self._q_gray_ground()
        painter.drawPixmap(QRect(x, y, size.width(), size.height()), self._source())
        painter._q_gray = before

    def __eq__(self, other):
        return isinstance(other, QIcon) and (self._path, self._pixmap) == (other._path, other._pixmap)

    def __hash__(self):
        return self.cacheKey()

    def __bool__(self):
        return True


# Cursors, palette, fonts


_CURSOR_CSS = {
    "ArrowCursor": "default", "UpArrowCursor": "n-resize", "CrossCursor": "crosshair", "WaitCursor": "wait",
    "IBeamCursor": "text", "SizeVerCursor": "ns-resize", "SizeHorCursor": "ew-resize",
    "SizeBDiagCursor": "nesw-resize", "SizeFDiagCursor": "nwse-resize", "SizeAllCursor": "move",
    "BlankCursor": "none", "SplitVCursor": "row-resize", "SplitHCursor": "col-resize",
    "PointingHandCursor": "pointer", "ForbiddenCursor": "not-allowed", "WhatsThisCursor": "help",
    "BusyCursor": "progress", "OpenHandCursor": "grab", "ClosedHandCursor": "grabbing",
    "DragCopyCursor": "copy", "DragMoveCursor": "move", "DragLinkCursor": "alias",
}


class QCursor(QtBase):
    def __init__(self, shape=None, *args):
        if isinstance(shape, QCursor):
            self._shape = shape._shape
        elif getattr(shape, "etype", "") == "CursorShape":
            self._shape = shape
        else:
            self._shape = Qt.ArrowCursor
        self._custom = isinstance(shape, QPixmap)

    def shape(self):
        return self._shape

    def setShape(self, shape):
        self._shape = shape

    def _css(self):
        return _CURSOR_CSS.get(getattr(self._shape, "name", ""), "default")

    @staticmethod
    def pos(*args):
        app = QGuiApplication.instance()
        return QPoint(getattr(app, "_mouse_pos", QPoint(0, 0))) if app is not None else QPoint(0, 0)

    @staticmethod
    def setPos(*args):
        pass

    def __eq__(self, other):
        return isinstance(other, QCursor) and int(other._shape) == int(self._shape)

    def __hash__(self):
        return int(self._shape)


def cursor_css(cursor):
    if cursor is None:
        return ""
    if isinstance(cursor, QCursor):
        return cursor._css()
    return _CURSOR_CSS.get(getattr(cursor, "name", ""), "default")


class QPalette(QtBase):
    _DEFAULTS = {
        "Window": "#F0F0F0", "WindowText": "#000000", "Base": "#FFFFFF", "AlternateBase": "#F5F5F5",
        "Text": "#000000", "Button": "#F0F0F0", "ButtonText": "#000000", "Highlight": "#308CC6",
        "HighlightedText": "#FFFFFF", "ToolTipBase": "#FFFFDC", "ToolTipText": "#000000",
        "PlaceholderText": "#808080", "BrightText": "#FFFFFF", "Light": "#FFFFFF", "Midlight": "#E3E3E3",
        "Dark": "#A0A0A0", "Mid": "#A0A0A0", "Shadow": "#696969", "Link": "#0000FF", "LinkVisited": "#FF00FF",
        "Accent": "#308CC6",
    }

    def __init__(self, other=None):
        self._colors = dict(other._colors) if isinstance(other, QPalette) else {}

    @staticmethod
    def _names(args):
        group = "Active"
        role = None
        for arg in args:
            etype = getattr(arg, "etype", "")
            if etype == "ColorGroup":
                group = arg.name
            elif etype == "ColorRole":
                role = arg.name
        return ("Active" if group in ("Normal", "All", "Inactive") else group), role

    def setColor(self, *args):
        group, role = self._names(args[:-1])
        self._colors[(group, role)] = QColor(args[-1])

    def setBrush(self, *args):
        group, role = self._names(args[:-1])
        brush = args[-1]
        self._colors[(group, role)] = QColor(brush.color() if hasattr(brush, "color") else brush)

    def color(self, *args):
        group, role = self._names(args)
        found = self._colors.get((group, role)) or self._colors.get(("Active", role))
        return QColor(found) if found is not None else QColor(self._DEFAULTS.get(role, "#000000"))

    def brush(self, *args):
        from ._paint import QBrush
        return QBrush(self.color(*args))

    def _role(name):
        def get(self):
            return self.brush(getattr(QPalette, name))
        return get

    window = _role("Window")
    windowText = _role("WindowText")
    base = _role("Base")
    alternateBase = _role("AlternateBase")
    text = _role("Text")
    button = _role("Button")
    buttonText = _role("ButtonText")
    highlight = _role("Highlight")
    highlightedText = _role("HighlightedText")
    toolTipBase = _role("ToolTipBase")
    toolTipText = _role("ToolTipText")
    placeholderText = _role("PlaceholderText")
    light = _role("Light")
    midlight = _role("Midlight")
    dark = _role("Dark")
    mid = _role("Mid")
    shadow = _role("Shadow")
    link = _role("Link")
    del _role

    def isBrushSet(self, *args):
        return self._names(args) in self._colors

    def __eq__(self, other):
        return isinstance(other, QPalette) and other._colors == self._colors

    def __hash__(self):
        return id(self)


class QFontDatabase(QtBase):
    FAMILIES = ["Segoe UI", "Arial", "Helvetica", "Times New Roman", "Georgia", "Courier New", "Consolas",
                "Verdana", "Tahoma", "Calibri", "Cambria", "Malgun Gothic", "Noto Sans", "Roboto"]
    _known = None

    @staticmethod
    def systemFont(kind):
        if getattr(kind, "name", "") == "FixedFont":
            font = QFont("Courier New", 9)
            font.setFamilies(["Courier New", "monospace"])
            return font
        font = QFont("Segoe UI", 9)
        font.setFamilies(["Segoe UI Variable Text", "Segoe UI", "system-ui"])
        return font

    @staticmethod
    def families(*args):
        if QFontDatabase._known is None:
            app = QGuiApplication.instance()
            found = app._host_fonts(QFontDatabase.FAMILIES) if app is not None and hasattr(app, "_host_fonts") else None
            QFontDatabase._known = list(found) if found else list(QFontDatabase.FAMILIES)
        return list(QFontDatabase._known)

    @staticmethod
    def addApplicationFont(path):
        return -1

    @staticmethod
    def applicationFontFamilies(font_id):
        return []

    @staticmethod
    def hasFamily(name):
        return name in QFontDatabase.families()

    @staticmethod
    def isFixedPitch(family, *args):
        return family in ("Consolas", "Courier New", "Cascadia Mono")

    @staticmethod
    def styles(family):
        return ["Regular", "Bold", "Italic", "Bold Italic"]

    @staticmethod
    def pointSizes(*args):
        return [6, 7, 8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72]

    smoothSizes = pointSizes
    standardSizes = pointSizes


# Clipboard, drag, screen


class QClipboard(QObject):
    dataChanged = Signal()
    changed = Signal(object)

    def __init__(self, app):
        super().__init__(app)
        self._text = ""
        self._mime = None
        self._image = None
        self._app = app

    def text(self, *args):
        fresh = self._app._host_clipboard_text() if hasattr(self._app, "_host_clipboard_text") else None
        if fresh is not None:
            self._text = fresh
        return self._text

    def setText(self, text, *args):
        self._text = str(text)
        self._mime = None
        if hasattr(self._app, "_host_copy_text"):
            self._app._host_copy_text(self._text)
        self.dataChanged.emit()

    def mimeData(self, *args):
        if self._mime is not None:
            return self._mime
        data = QMimeData()
        text = self.text()
        if text:
            data.setText(text)
        return data

    def setMimeData(self, data, *args):
        self._mime = data
        if data is not None and data.hasText():
            self._text = data.text()
            if hasattr(self._app, "_host_copy_text"):
                self._app._host_copy_text(self._text)
        self.dataChanged.emit()

    def setImage(self, image, *args):
        self._image = image
        if hasattr(self._app, "_host_copy_image"):
            self._app._host_copy_image(image)
        self.dataChanged.emit()

    def setPixmap(self, pixmap, *args):
        self.setImage(pixmap)

    def image(self, *args):
        from ._paint import QImage
        return self._image if self._image is not None else QImage()

    def pixmap(self, *args):
        return self._image if isinstance(self._image, QPixmap) else QPixmap()

    def clear(self, *args):
        self._text = ""
        self._mime = None
        self._image = None

    def _set_from_host(self, text):
        self._text = text
        self._mime = None


class QScreen(QObject):
    geometryChanged = Signal(object)
    availableGeometryChanged = Signal(object)
    logicalDotsPerInchChanged = Signal(float)

    def __init__(self, app):
        super().__init__(app)
        self._size = QSize(1280, 800)
        self._dpr = 1.0

    def geometry(self):
        return QRect(0, 0, self._size.width(), self._size.height())

    availableGeometry = geometry
    virtualGeometry = geometry
    availableVirtualGeometry = geometry

    def size(self):
        return QSize(self._size)

    availableSize = size

    def devicePixelRatio(self):
        return self._dpr

    def logicalDotsPerInch(self):
        return 96.0

    logicalDotsPerInchX = logicalDotsPerInch
    logicalDotsPerInchY = logicalDotsPerInch
    physicalDotsPerInch = logicalDotsPerInch

    def name(self):
        return "browser"

    def refreshRate(self):
        return 60.0

    def grabWindow(self, *args):
        return QPixmap()


class QDrag(QObject):
    actionChanged = Signal(object)
    targetChanged = Signal(object)

    def __init__(self, source=None):
        super().__init__(source)
        self._source = source
        self._mime = None
        self._pixmap = QPixmap()
        self._hot_spot = QPoint(0, 0)
        self._target = None

    def setMimeData(self, data):
        self._mime = data

    def mimeData(self):
        return self._mime

    def setPixmap(self, pixmap):
        self._pixmap = pixmap

    def pixmap(self):
        return self._pixmap

    def setHotSpot(self, point):
        self._hot_spot = QPoint(point)

    def hotSpot(self):
        return QPoint(self._hot_spot)

    def source(self):
        return self._source

    def target(self):
        return self._target

    def setDragCursor(self, *args):
        pass

    def exec(self, supported=None, default=None):
        app = QGuiApplication.instance()
        if app is None or not hasattr(app, "_run_drag"):
            return Qt.IgnoreAction
        supported = supported if supported is not None else Qt.MoveAction
        return app._run_drag(self, supported, default)

    exec_ = exec

    @staticmethod
    def cancel():
        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "_cancel_drag"):
            app._cancel_drag()


class QDesktopServices(QtBase):
    @staticmethod
    def openUrl(url):
        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "_host_open_url"):
            return bool(app._host_open_url(url.toString() if hasattr(url, "toString") else str(url)))
        return False


class QStyleHints(QObject):
    colorSchemeChanged = Signal(object)

    def colorScheme(self):
        return Qt.ColorScheme.Light

    def setColorScheme(self, scheme):
        pass

    def mouseDoubleClickInterval(self):
        return 400

    def startDragDistance(self):
        return 10

    def cursorFlashTime(self):
        return 1000

    def wheelScrollLines(self):
        return 3

    def showShortcutsInContextMenus(self):
        return True

    def keyboardInputInterval(self):
        return 400


class QGuiApplication(QCoreApplication):
    focusObjectChanged = Signal(object)
    applicationStateChanged = Signal(object)
    lastWindowClosed = Signal()
    screenAdded = Signal(object)
    paletteChanged = Signal(object)
    fontChanged = Signal(object)

    _font = None
    _palette = None
    _override_cursors = []

    def __init__(self, argv=None):
        super().__init__(argv)
        self._clipboard = QClipboard(self)
        self._screen = QScreen(self)
        self._style_hints = QStyleHints(self)
        self._mouse_pos = QPoint(0, 0)
        self._mouse_buttons = 0
        self._modifiers = 0
        self._window_icon = QIcon()
        QGuiApplication._font = QGuiApplication._font or _default_font()
        QFont._q_app = QGuiApplication._font
        QGuiApplication._palette = QGuiApplication._palette or QPalette()
        QGuiApplication._override_cursors = []

    @staticmethod
    def clipboard():
        app = QCoreApplication.instance()
        return app._clipboard if app is not None else Null

    @staticmethod
    def primaryScreen():
        app = QCoreApplication.instance()
        return app._screen if app is not None else Null

    @staticmethod
    def screens():
        app = QCoreApplication.instance()
        return [app._screen] if app is not None else []

    @staticmethod
    def screenAt(point):
        return QGuiApplication.primaryScreen()

    @staticmethod
    def styleHints():
        app = QCoreApplication.instance()
        return app._style_hints if app is not None else Null

    @staticmethod
    def platformName():
        return "browser"

    @staticmethod
    def font(*args):
        if QGuiApplication._font is None:
            QGuiApplication._font = _default_font()
            QFont._q_app = QGuiApplication._font
        return QFont(QGuiApplication._font)

    @staticmethod
    def setFont(font, *args):
        QGuiApplication._font = QFont(font)
        QFont._q_app = QGuiApplication._font
        app = QCoreApplication.instance()
        if app is not None and hasattr(app, "_font_changed"):
            app._font_changed()

    @staticmethod
    def palette(*args):
        if QGuiApplication._palette is None:
            QGuiApplication._palette = QPalette()
        return QPalette(QGuiApplication._palette)

    @staticmethod
    def setPalette(palette, *args):
        QGuiApplication._palette = QPalette(palette)
        app = QCoreApplication.instance()
        if app is not None and hasattr(app, "_palette_changed"):
            app._palette_changed()

    @staticmethod
    def mouseButtons():
        app = QCoreApplication.instance()
        return QEnum(getattr(app, "_mouse_buttons", 0), "", "MouseButton")

    @staticmethod
    def keyboardModifiers():
        app = QCoreApplication.instance()
        return QEnum(getattr(app, "_modifiers", 0), "", "KeyboardModifier")

    queryKeyboardModifiers = keyboardModifiers

    @staticmethod
    def setOverrideCursor(cursor):
        QGuiApplication._override_cursors.append(cursor)
        app = QCoreApplication.instance()
        if app is not None and hasattr(app, "_cursor_changed"):
            app._cursor_changed()

    @staticmethod
    def restoreOverrideCursor():
        if QGuiApplication._override_cursors:
            QGuiApplication._override_cursors.pop()
        app = QCoreApplication.instance()
        if app is not None and hasattr(app, "_cursor_changed"):
            app._cursor_changed()

    @staticmethod
    def overrideCursor():
        return QGuiApplication._override_cursors[-1] if QGuiApplication._override_cursors else None

    @staticmethod
    def changeOverrideCursor(cursor):
        if QGuiApplication._override_cursors:
            QGuiApplication._override_cursors[-1] = cursor

    @staticmethod
    def setWindowIcon(icon):
        app = QCoreApplication.instance()
        if app is not None:
            app._window_icon = icon

    @staticmethod
    def windowIcon():
        app = QCoreApplication.instance()
        return app._window_icon if app is not None else QIcon()

    @staticmethod
    def setApplicationDisplayName(name):
        pass

    @staticmethod
    def applicationDisplayName():
        return QCoreApplication.applicationName()

    @staticmethod
    def setDesktopFileName(name):
        pass

    @staticmethod
    def setQuitOnLastWindowClosed(on):
        pass

    @staticmethod
    def setHighDpiScaleFactorRoundingPolicy(policy):
        pass

    @staticmethod
    def setLayoutDirection(direction):
        pass

    @staticmethod
    def layoutDirection():
        return Qt.LeftToRight

    @staticmethod
    def isRightToLeft():
        return False

    @staticmethod
    def applicationState():
        return Qt.ApplicationActive

    @staticmethod
    def devicePixelRatio():
        app = QCoreApplication.instance()
        return app._screen._dpr if app is not None else 1.0

    @staticmethod
    def focusWindow():
        return None

    @staticmethod
    def allWindows():
        return []

    topLevelWindows = allWindows


def _default_font():
    font = QFont("Segoe UI")
    font.setPointSizeF(9)
    return font


# Validators


class QValidator(QObject):
    changed = Signal()

    def validate(self, text, pos):
        return QValidator.Acceptable, text, pos

    def fixup(self, text):
        return text

    def locale(self):
        from ._core import QLocale
        return QLocale()

    def setLocale(self, locale):
        pass


class QIntValidator(QValidator):
    def __init__(self, *args):
        numbers = [a for a in args if isinstance(a, int) and not isinstance(a, bool)]
        parents = [a for a in args if isinstance(a, QObject)]
        super().__init__(parents[0] if parents else None)
        self._bottom = numbers[0] if len(numbers) > 1 else -2147483648
        self._top = numbers[1] if len(numbers) > 1 else 2147483647

    def setRange(self, bottom, top):
        self._bottom, self._top = int(bottom), int(top)

    def setBottom(self, bottom):
        self._bottom = int(bottom)

    def setTop(self, top):
        self._top = int(top)

    def bottom(self):
        return self._bottom

    def top(self):
        return self._top

    def validate(self, text, pos):
        stripped = text.strip()
        if stripped in ("", "-", "+"):
            return QValidator.Intermediate, text, pos
        try:
            value = int(stripped)
        except ValueError:
            return QValidator.Invalid, text, pos
        if self._bottom <= value <= self._top:
            return QValidator.Acceptable, text, pos
        return QValidator.Intermediate, text, pos


class QDoubleValidator(QValidator):
    def __init__(self, *args):
        numbers = [a for a in args if isinstance(a, (int, float)) and not isinstance(a, bool)]
        parents = [a for a in args if isinstance(a, QObject)]
        super().__init__(parents[0] if parents else None)
        self._bottom = float(numbers[0]) if len(numbers) > 1 else float("-inf")
        self._top = float(numbers[1]) if len(numbers) > 1 else float("inf")
        self._decimals = int(numbers[2]) if len(numbers) > 2 else 1000

    def setRange(self, bottom, top, decimals=None):
        self._bottom, self._top = float(bottom), float(top)
        if decimals is not None:
            self._decimals = int(decimals)

    def setBottom(self, bottom):
        self._bottom = float(bottom)

    def setTop(self, top):
        self._top = float(top)

    def setDecimals(self, decimals):
        self._decimals = int(decimals)

    def setNotation(self, notation):
        pass

    def bottom(self):
        return self._bottom

    def top(self):
        return self._top

    def decimals(self):
        return self._decimals

    def validate(self, text, pos):
        stripped = text.strip()
        if stripped in ("", "-", "+", ".", "-.", "+."):
            return QValidator.Intermediate, text, pos
        try:
            value = float(stripped)
        except ValueError:
            if stripped[-1:] in "eE+-" and stripped[:-1]:
                return QValidator.Intermediate, text, pos
            return QValidator.Invalid, text, pos
        if self._bottom <= value <= self._top:
            return QValidator.Acceptable, text, pos
        return QValidator.Intermediate, text, pos


class QRegularExpressionValidator(QValidator):
    def __init__(self, *args):
        parents = [a for a in args if isinstance(a, QObject)]
        super().__init__(parents[0] if parents else None)


# The undo stack


class QUndoCommand(QtBase):
    def __init__(self, *args):
        text = ""
        parent = None
        for arg in args:
            if isinstance(arg, str):
                text = arg
            elif isinstance(arg, QUndoCommand):
                parent = arg
        self._text = text
        self._children = []
        self._obsolete = False
        if parent is not None:
            parent._children.append(self)

    def text(self):
        return self._text

    def actionText(self):
        return self._text.split("\n")[-1] if "\n" in self._text else self._text

    def setText(self, text):
        self._text = text

    def id(self):
        return -1

    def mergeWith(self, other):
        return False

    def isObsolete(self):
        return self._obsolete

    def setObsolete(self, obsolete):
        self._obsolete = bool(obsolete)

    def childCount(self):
        return len(self._children)

    def child(self, index):
        return self._children[index] if 0 <= index < len(self._children) else None

    def redo(self):
        for child in self._children:
            child.redo()

    def undo(self):
        for child in reversed(self._children):
            child.undo()


class QUndoStack(QObject):
    indexChanged = Signal(int)
    cleanChanged = Signal(bool)
    canUndoChanged = Signal(bool)
    canRedoChanged = Signal(bool)
    undoTextChanged = Signal(str)
    redoTextChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._commands = []
        self._macros = []
        self._index = 0
        self._clean = 0
        self._limit = 0
        self._active = True

    def _set_index(self, index, clean_was):
        was = self._index
        self._index = index
        if index != was:
            self.indexChanged.emit(index)
            self.canUndoChanged.emit(self.canUndo())
            self.undoTextChanged.emit(self.undoText())
            self.canRedoChanged.emit(self.canRedo())
            self.redoTextChanged.emit(self.redoText())
        if clean_was != self.isClean():
            self.cleanChanged.emit(self.isClean())

    def _check_limit(self):
        if self._limit <= 0 or self._macros or self._limit >= len(self._commands):
            return False
        cut = len(self._commands) - self._limit
        del self._commands[:cut]
        self._index -= cut
        if self._clean != -1:
            self._clean = -1 if self._clean < cut else self._clean - cut
        return True

    def push(self, command):
        command.redo()
        macro = bool(self._macros)
        clean_was = self.isClean()
        if macro:
            siblings = self._macros[-1]._children
            current = siblings[-1] if siblings else None
        else:
            current = self._commands[self._index - 1] if self._index > 0 else None
            del self._commands[self._index:]
            if self._clean > self._index:
                self._clean = -1
        merge = (current is not None and current.id() != -1 and current.id() == command.id()
                 and (macro or self._index != self._clean))
        if merge and current.mergeWith(command):
            if macro:
                if current.isObsolete():
                    self._macros[-1]._children.pop()
            elif current.isObsolete():
                self._commands.pop()
                self._set_index(self._index - 1, clean_was)
            else:
                self.indexChanged.emit(self._index)
                self.canUndoChanged.emit(self.canUndo())
                self.undoTextChanged.emit(self.undoText())
                self.canRedoChanged.emit(self.canRedo())
                self.redoTextChanged.emit(self.redoText())
        elif command.isObsolete():
            pass
        elif macro:
            self._macros[-1]._children.append(command)
        else:
            self._commands.append(command)
            self._check_limit()
            self._set_index(self._index + 1, clean_was)

    def undo(self):
        if self._index == 0 or self._macros:
            return
        clean_was = self.isClean()
        index = self._index - 1
        command = self._commands[index]
        command.undo()
        if command.isObsolete():
            del self._commands[index]
            if self._clean > index:
                self._clean = -1
        self._set_index(index, clean_was)

    def redo(self):
        if self._index == len(self._commands) or self._macros:
            return
        clean_was = self.isClean()
        index = self._index
        command = self._commands[index]
        command.redo()
        if command.isObsolete():
            del self._commands[index]
            if self._clean > index:
                self._clean = -1
            self._set_index(index, clean_was)
            self.canRedoChanged.emit(self.canRedo())
        else:
            self._set_index(index + 1, clean_was)

    def beginMacro(self, text):
        command = QUndoCommand(text)
        if not self._macros:
            del self._commands[self._index:]
            if self._clean > self._index:
                self._clean = -1
            self._commands.append(command)
        else:
            self._macros[-1]._children.append(command)
        self._macros.append(command)
        if len(self._macros) == 1:
            self.canUndoChanged.emit(False)
            self.undoTextChanged.emit("")
            self.canRedoChanged.emit(False)
            self.redoTextChanged.emit("")

    def endMacro(self):
        if not self._macros:
            return
        self._macros.pop()
        if not self._macros:
            clean_was = self.isClean()
            self._check_limit()
            self._set_index(self._index + 1, clean_was)

    def canUndo(self):
        return not self._macros and self._index > 0

    def canRedo(self):
        return not self._macros and self._index < len(self._commands)

    def undoText(self):
        return self._commands[self._index - 1].actionText() if self.canUndo() else ""

    def redoText(self):
        return self._commands[self._index].actionText() if self.canRedo() else ""

    def count(self):
        return len(self._commands)

    def index(self):
        return self._index

    def setIndex(self, index):
        if self._macros:
            return
        index = max(0, min(index, len(self._commands)))
        clean_was = self.isClean()
        i = self._index
        while i < index:
            self._commands[i].redo()
            i += 1
        while i > index:
            i -= 1
            self._commands[i].undo()
        self._set_index(index, clean_was)

    def command(self, index):
        return self._commands[index] if 0 <= index < len(self._commands) else None

    def text(self, index):
        command = self.command(index)
        return command.text() if command is not None else ""

    def clear(self):
        if not self._commands:
            return
        clean_was = self.isClean()
        self._macros = []
        self._commands = []
        self._index = 0
        self._clean = 0
        self.indexChanged.emit(0)
        self.canUndoChanged.emit(False)
        self.undoTextChanged.emit("")
        self.canRedoChanged.emit(False)
        self.redoTextChanged.emit("")
        if not clean_was:
            self.cleanChanged.emit(True)

    def isClean(self):
        return not self._macros and self._clean == self._index

    def cleanIndex(self):
        return self._clean

    def setClean(self):
        if self._macros:
            return
        clean_was = self.isClean()
        self._clean = self._index
        if not clean_was:
            self.cleanChanged.emit(True)

    def resetClean(self):
        clean_was = self.isClean()
        self._clean = -1
        if clean_was:
            self.cleanChanged.emit(False)

    def setUndoLimit(self, limit):
        self._limit = int(limit)

    def undoLimit(self):
        return self._limit

    def isActive(self):
        return self._active

    def setActive(self, active=True):
        self._active = bool(active)

    def _history_action(self, parent, prefix, can, changed, text_changed, run):
        action = QAction(parent)
        action.setEnabled(can())

        def retitle(text):
            action.setText(f"{prefix} {text}".strip() if prefix else text)
        retitle("")
        changed.connect(action.setEnabled)
        text_changed.connect(retitle)
        action.triggered.connect(lambda *_: run())
        return action

    def createUndoAction(self, parent, prefix="Undo"):
        return self._history_action(parent, prefix, self.canUndo, self.canUndoChanged, self.undoTextChanged,
                                    self.undo)

    def createRedoAction(self, parent, prefix="Redo"):
        return self._history_action(parent, prefix, self.canRedo, self.canRedoChanged, self.redoTextChanged,
                                    self.redo)


class QUndoGroup(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._stacks = []
        self._active = None

    def addStack(self, stack):
        self._stacks.append(stack)

    def removeStack(self, stack):
        if stack in self._stacks:
            self._stacks.remove(stack)

    def setActiveStack(self, stack):
        self._active = stack

    def activeStack(self):
        return self._active


# Writers the page stands in for. The application layer of the browser build exports through the page instead.


class QPageSize(QtBase):
    def __init__(self, *args):
        self._size = next((a for a in args if isinstance(a, (QSizeF, QSize))), QSizeF(210, 297))

    def size(self, *args):
        return QSizeF(self._size)

    def sizePoints(self):
        return QSize(round(self._size.width() * 72 / 25.4), round(self._size.height() * 72 / 25.4))


class QPageLayout(QtBase):
    def __init__(self, *args):
        self._page = next((a for a in args if isinstance(a, QPageSize)), QPageSize())

    def pageSize(self):
        return self._page


class _Writer(QtBase):
    """An image, PDF or SVG writer has no back end in the browser. A paint device that records is enough for
    code that only measures; saving raises."""

    def __init__(self, *args, **kwargs):
        self._ops = []
        self._args = args

    def _paint_ops(self):
        return self._ops

    def width(self):
        return 0

    def height(self):
        return 0

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return QtBase.__getattr__(self, name)
        except AttributeError:
            note_unimplemented(type(self).__name__, name)
            return Null


class QImageWriter(QtBase):
    """Writes an image file. The page encodes the pixels (see _export.py)."""

    def __init__(self, path="", fmt=b""):
        self._path = str(path)
        self._fmt = bytes(fmt).decode("ascii", "replace") if isinstance(fmt, (bytes, bytearray)) else str(fmt or "")
        self._quality = -1
        self._compression = -1
        self._error = ""

    @staticmethod
    def supportedImageFormats():
        return [b"jpeg", b"jpg", b"png", b"tif", b"tiff"]

    def fileName(self):
        return self._path

    def setFileName(self, path):
        self._path = str(path)

    def format(self):
        return self._fmt.encode("ascii")

    def setFormat(self, fmt):
        self._fmt = bytes(fmt).decode("ascii", "replace") if isinstance(fmt, (bytes, bytearray)) else str(fmt)

    def quality(self):
        return self._quality

    def setQuality(self, quality):
        self._quality = int(quality)

    def compression(self):
        return self._compression

    def setCompression(self, compression):
        self._compression = int(compression)

    def canWrite(self):
        return bool(self._path)

    def write(self, image):
        from . import _export
        fmt = self._fmt or os.path.splitext(self._path)[1].lstrip(".")
        try:
            data = _export.image_bytes(image, fmt, self._quality / 100 if self._quality >= 0 else 0.92)
            with open(self._path, "wb") as f:
                f.write(data)
        except OSError as error:
            self._error = str(error)
            return False
        self._error = ""
        return True

    def errorString(self):
        return self._error or "Unknown error"


class QImageReader(_Writer):
    @staticmethod
    def supportedImageFormats():
        return [b"png", b"jpg", b"jpeg", b"gif", b"bmp", b"svg", b"tif", b"tiff"]

    def size(self):
        path = next((str(a) for a in self._args if isinstance(a, (str, os.PathLike))), "")
        return QSize(*_image_size(path))

    def canRead(self):
        return self.size().isValid() and not self.size().isEmpty()


class QPdfWriter(QtBase):
    """A paint device of one page. When the painter ends, the page is written as a PDF (see _export.py)."""

    def __init__(self, path=""):
        self._path = str(path)
        self._ops = []
        self._dpi = 1200
        self._page = QPageSize(QSizeF(210, 297))
        self._title = ""

    def _paint_ops(self):
        return self._ops

    def setResolution(self, dpi):
        self._dpi = int(dpi)

    def resolution(self):
        return self._dpi

    def setPageSize(self, size):
        self._page = size if isinstance(size, QPageSize) else QPageSize(size)
        return True

    def pageLayout(self):
        return QPageLayout(self._page)

    def setPageMargins(self, *args):
        return True

    def setPageLayout(self, layout):
        self._page = layout.pageSize()
        return True

    def setTitle(self, title):
        self._title = str(title)

    def setCreator(self, creator):
        pass

    def setPdfVersion(self, version):
        pass

    def newPage(self):
        return False

    def width(self):
        return round(self._page.sizePoints().width() / 72 * self._dpi)

    def height(self):
        return round(self._page.sizePoints().height() / 72 * self._dpi)

    def logicalDpiX(self):
        return self._dpi

    logicalDpiY = physicalDpiX = physicalDpiY = logicalDpiX

    def devicePixelRatio(self):
        return 1.0

    devicePixelRatioF = devicePixelRatio

    def _painter_ended(self):
        from . import _export
        size = self._page._size
        points = (size.width() * 72 / 25.4, size.height() * 72 / 25.4)
        data = _export.pdf_bytes(self._ops, self.width(), self.height(), points[0], points[1], self._title)
        with open(self._path, "wb") as f:
            f.write(data)


class QMovie(QObject):
    frameChanged = Signal(int)
    finished = Signal()

    def __init__(self, *args):
        super().__init__(None)

    def start(self):
        pass

    def stop(self):
        pass

    def isValid(self):
        return False

    def currentPixmap(self):
        return QPixmap()

    def setScaledSize(self, size):
        pass


class QWindow(QObject):
    """Widgets of the browser build have no native window."""

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        try:
            return QtBase.__getattr__(self, name)
        except AttributeError:
            note_unimplemented("QWindow", name)
            return Null


__all__ = [name for name in dir() if name.startswith("Q") and name not in (
    "QColor", "QFont", "QPixmap", "QPoint", "QPointF", "QRect", "QRectF", "QSize", "QSizeF", "QEnum", "QtBase",
    "QCoreApplication", "QEvent", "QMimeData", "QObject", "QTimer", "Qt")] + ["key_from_dom", "cursor_css"]
