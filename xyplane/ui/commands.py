import sys
from dataclasses import dataclass
from typing import Callable, Optional, Union

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QToolButton, QVBoxLayout
from shiboken6 import isValid

from xyplane.ui import theme

TIP_DELAY_MS = 400


def shortcut_text(keys):
    """`keys` as the user's system writes it: Ctrl+K, or ⌘K on macOS."""
    return QKeySequence(keys).toString(QKeySequence.NativeText)


def is_delete_key(event):
    """The key that deletes the selection. Mac keyboards send Backspace from the key named delete."""
    return event.key() == Qt.Key_Delete or (sys.platform == "darwin" and event.key() == Qt.Key_Backspace)


@dataclass
class Command:
    """One user action. Menus, toolbars and the command palette all show the same Command."""

    id: str
    text: str
    icon: str = ""
    shortcut: str = ""
    tip: str = ""
    run: Optional[Callable[[], None]] = None
    enabled: Union[bool, Callable[[], bool]] = True

    def is_enabled(self):
        if self.run is None:
            return False
        return bool(self.enabled() if callable(self.enabled) else self.enabled)

    def tip_lines(self):
        first = f"{self.text}   {shortcut_text(self.shortcut)}" if self.shortcut else self.text
        return first, self.tip


class CommandRegistry(QObject):
    registered = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._commands = {}
        self._actions = {}

    def register(self, command):
        if command.id in self._commands:
            raise ValueError(f"command already registered: {command.id!r}")
        self._commands[command.id] = command
        self.registered.emit(command)
        return command

    def get(self, command_id):
        try:
            return self._commands[command_id]
        except KeyError:
            raise KeyError(f"unknown command: {command_id!r}") from None

    def __contains__(self, command_id):
        return command_id in self._commands

    def __iter__(self):
        return iter(self._commands.values())

    def __len__(self):
        return len(self._commands)

    def action(self, command_id):
        """Return the one QAction of a command. Menu items and toolbar buttons share it."""
        action = self._actions.get(command_id)
        if action is None:
            command = self.get(command_id)
            action = QAction(command.text, self)
            action.setIcon(theme.icon(command.icon))
            if command.shortcut:
                action.setShortcut(QKeySequence(command.shortcut))
            action.setEnabled(command.is_enabled())
            action.triggered.connect(lambda checked=False, c=command: self._run(c))
            self._actions[command_id] = action
        return action

    def run(self, command_id):
        self._run(self.get(command_id))

    def _run(self, command):
        if command.is_enabled():
            command.run()

    def refresh(self):
        """Re-read every `enabled` state. Call it when the state a command depends on changes."""
        if not isValid(self):
            return
        for command_id, action in self._actions.items():
            if not isValid(action):
                continue
            action.setEnabled(self._commands[command_id].is_enabled())

    def search(self, query):
        words = query.lower().split()
        found = []
        for command in self._commands.values():
            haystack = f"{command.text} {command.id} {command.tip}".lower()
            if all(w in haystack for w in words):
                found.append(command)
        return found


class _TipPopup(QLabel):
    def __init__(self):
        super().__init__(None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setStyleSheet(
            f"QLabel {{ background: {theme.TIP_BG}; color: {theme.TIP_TEXT};"
            f" border: 1px solid {theme.TIP_BORDER}; border-radius: 4px;"
            f" padding: 5px 8px; font-size: 11px; }}"
        )

    def show_below(self, widget, text, above=False):
        self.setText(text)
        self.adjustSize()
        y = -self.height() - 6 if above else widget.height() + 6
        self.move(widget.mapToGlobal(QPoint(0, y)))
        self.show()


_popup = None


def _tip_popup():
    global _popup
    # The popup dies with the QApplication, so a later QApplication needs a new one.
    if _popup is None or not isValid(_popup):
        _popup = _TipPopup()
    return _popup


class TipButton(QToolButton):
    """An icon button with the XYplane hover tip: first line name and shortcut, second line the action."""

    def __init__(self, size=32, icon_size=24, parent=None):
        super().__init__(parent)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setFixedSize(size, size)
        self.setIconSize(QSize(icon_size, icon_size))
        self.setFocusPolicy(Qt.TabFocus)
        self._tip = ""
        self.tip_above = False
        self._tip_timer = QTimer(self)
        self._tip_timer.setSingleShot(True)
        self._tip_timer.setInterval(TIP_DELAY_MS)
        self._tip_timer.timeout.connect(self._show_tip)

    def setToolButtonStyle(self, style):
        super().setToolButtonStyle(style)
        # A button with text beside its icon is a boxed button in the theme; an icon button has no box.
        self.setProperty("labeled", style == Qt.ToolButtonTextBesideIcon)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_tip(self, text):
        self._tip = text

    def tip_text(self):
        return self._tip

    def begin_tip(self):
        self._tip_timer.start()

    def cancel_tip(self):
        self._tip_timer.stop()
        if _popup is not None and isValid(_popup):
            _popup.hide()

    def _show_tip(self):
        text = self.tip_text()
        if text and self.isVisible():
            _tip_popup().show_below(self, text, self.tip_above)

    def enterEvent(self, event):
        self.begin_tip()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.cancel_tip()
        super().leaveEvent(event)

    def event(self, event):
        # The button shows its own tip balloon. Qt would also show the tooltip of its action (or setToolTip),
        # which puts a second tip on the screen.
        if event.type() == QEvent.ToolTip:
            event.ignore()
            return True
        return super().event(event)

    def mousePressEvent(self, event):
        self.cancel_tip()
        super().mousePressEvent(event)

    def hideEvent(self, event):
        self.cancel_tip()
        super().hideEvent(event)


class CommandButton(TipButton):
    def __init__(self, registry, command_id, size=32, icon_size=24, parent=None):
        super().__init__(size, icon_size, parent)
        self.command = registry.get(command_id)
        self.setDefaultAction(registry.action(command_id))
        self.setAccessibleName(self.command.text)

    def tip_text(self):
        first, second = self.command.tip_lines()
        return f"{first}\n{second}" if second else first


class CommandPalette(QDialog):
    """Ctrl+K search over every registered command."""

    def __init__(self, registry, parent=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint)
        self._registry = registry
        self.setFixedWidth(460)
        self.setStyleSheet(
            f"CommandPalette {{ background: {theme.WORK}; border: 1px solid {theme.LINE2}; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        self._edit = QLineEdit()
        self._edit.setPlaceholderText("Search commands")
        self._list = QListWidget()
        self._list.setFixedHeight(280)
        layout.addWidget(self._edit)
        layout.addWidget(self._list)
        self._edit.textChanged.connect(self._fill)
        self._edit.installEventFilter(self)
        self._list.itemActivated.connect(lambda _: self.run_current())
        self._list.itemClicked.connect(lambda _: self.run_current())

    def popup(self):
        self._registry.refresh()
        self._edit.clear()
        self._fill("")
        host = self.parentWidget()
        if host is not None:
            top = host.mapToGlobal(QPoint((host.width() - self.width()) // 2, 48))
            self.move(top)
        self.show()
        self._edit.setFocus()

    def _fill(self, query):
        self._list.clear()
        for command in self._registry.search(query):
            label = f"{command.text}    {shortcut_text(command.shortcut)}" if command.shortcut else command.text
            item = QListWidgetItem(theme.icon(command.icon), label)
            item.setData(Qt.UserRole, command.id)
            if not command.is_enabled():
                item.setFlags(item.flags() & ~(Qt.ItemIsEnabled | Qt.ItemIsSelectable))
            self._list.addItem(item)
        for row in range(self._list.count()):
            if self._list.item(row).flags() & Qt.ItemIsEnabled:
                self._list.setCurrentRow(row)
                break

    def result_ids(self):
        return [self._list.item(r).data(Qt.UserRole) for r in range(self._list.count())]

    def set_query(self, text):
        self._edit.setText(text)

    def run_current(self):
        item = self._list.currentItem()
        if item is None:
            return
        command_id = item.data(Qt.UserRole)
        self.close()
        self._registry.run(command_id)

    def eventFilter(self, obj, event):
        if obj is self._edit and event.type() == event.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key_Down, Qt.Key_Up):
                step = 1 if key == Qt.Key_Down else -1
                row = self._list.currentRow()
                while True:
                    row += step
                    if not 0 <= row < self._list.count():
                        break
                    if self._list.item(row).flags() & Qt.ItemIsEnabled:
                        self._list.setCurrentRow(row)
                        break
                return True
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self.run_current()
                return True
        return super().eventFilter(obj, event)
