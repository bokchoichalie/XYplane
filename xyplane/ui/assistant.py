"""Session-scoped Assistant settings, project context and command approval."""

import json
import logging
import math
import sys
from collections import Counter
from concurrent.futures import Future, TimeoutError as FutureTimeout
from contextlib import nullcontext
from threading import Event
from uuid import uuid4

from PySide6.QtCore import QObject, QPoint, QRunnable, QSettings, QSize, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
    QScrollArea, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from xyplane import assistant_agent as agent
from xyplane import assistant_provider as api
from xyplane import credentials, prefs
from xyplane.assistant_intent import NAMED_COLUMNS, choice_index, proposals_match, route_request
from xyplane.model import Book, Graph
from xyplane.plot.scale import valid_range
from xyplane.ui import analysis, theme
from xyplane.ui.analysis_core import graph_source
from xyplane.ui.assistant_mcp import MCPServer, MCPSettings
from xyplane.ui.assistant_tools import ToolError, Tools
from xyplane.ui.background import keep_on_gui_thread
from xyplane.ui.commands import Command
from xyplane.ui.graph import _graph_editor
from xyplane.ui.mainwindow import iter_nodes
from xyplane.ui.sheet import SheetEditor


# Command id: (analysis op, menu text, whether it takes an X range).
MATERIAL_COMMANDS = {
    "analysis.elastic_modulus": ("materials.modulus", "Elastic modulus", True),
    "analysis.offset_yield": ("materials.yield", "Offset yield strength", True),
    "analysis.tensile_strength": ("materials.tensile", "Tensile strength", False),
    "analysis.toughness": ("materials.toughness", "Toughness", False),
}
EDITS = {"graph.set_range", "graph.rescale", "graph.rescale_x", "graph.rescale_y", "board.paste_format",
         "file.new_folder", "file.new_graph", "file.new_book", "file.new_board", "file.new_note",
         "plot.scatter", "analysis.apply_linear_fit", "plot.scatter_with_linear_fit", *MATERIAL_COMMANDS}
APPROVAL = {"tree.delete", "file.save", "file.save_as", "file.new", "file.open", "file.exit",
            "file.export_csv", "file.export_excel", "board.export_figure", "graph.export"}
PROVIDER_LABELS = {"Anthropic": "Anthropic (Claude)", "Google": "Google (Gemini)",
                   "OpenAI compatible": "OpenAI-compatible", "Local": "Local (Ollama / LM Studio)"}
BUBBLE = "#E8F8F4"
STORED_NOTE ="Stored in Windows Credential Manager"
SESSION_NOTE = "Key kept for this session only."
KEY_STORE = "Windows Credential Manager" if sys.platform == "win32" else "A system key store"
UNAVAILABLE_NOTE = ("Credential Manager unavailable. Key kept for this session only." if sys.platform == "win32"
                    else SESSION_NOTE)


def _selected_sheet_columns(editor):
    return editor.selected_columns(fallback=False)[2] if isinstance(editor, SheetEditor) else []


def _linear_fit_source(window):
    editor = window.current_editor()
    if isinstance(editor, SheetEditor):
        columns = _selected_sheet_columns(editor)
        ys = [c for c in columns if c.role == "Y" and c.is_numeric]
        if len(ys) == 1 and sum(c.role == "X" and c.is_numeric for c in columns) <= 1:
            source = analysis.sheet_source(editor.book, editor.sheet, columns)
            source.y = ys[0]
            return source
        return None
    editor = _graph_editor(window)
    if editor is None:
        return None
    series = [i for i, s in enumerate(editor.graph.settings.get("series", [])) if isinstance(s, dict)]
    target = editor.target
    if target and target[0] == "series" and target[1] in series:
        index = target[1]
    elif len(series) == 1:
        index = series[0]
    else:
        return None
    try:
        return graph_source(window.project, editor.graph, index)
    except analysis.AnalysisError:
        return None


def summary(window, values):
    books, graphs = [], []
    for node in iter_nodes(window.project.root):
        if isinstance(node, Graph):
            graphs.append(node.name)
        if isinstance(node, Book):
            sheets = []
            for sheet in node.sheets:
                columns = []
                for c in sheet.columns:
                    column = {"name": c.name, "role": c.role}
                    if values:
                        column["values"] = [None if isinstance(v, float) and not math.isfinite(v) else v
                                            for v in c.values.tolist()]
                    columns.append(column)
                sheets.append({"name": sheet.name, "columns": columns})
            books.append({"name": node.name, "sheets": sheets})
    editor = window.current_editor()
    target = _graph_editor(window)
    selected = [i.data(0, Qt.UserRole).name for i in window._tree.selectedItems() if i.data(0, Qt.UserRole)]
    return {"books": books, "graphs": graphs, "tree_selection": selected,
            "editor": getattr(editor, "editor_kind", None), "graph": target.graph.name if target else None,
            "sheet": editor.sheet.name if hasattr(editor, "sheet") else None,
            "active_book": editor.book.name if isinstance(editor, SheetEditor) else None,
            "selected_columns": [c.name for c in _selected_sheet_columns(editor)]}


class Settings(QFrame):
    """A popover under the gear button. It applies its fields when it closes; Escape discards them."""

    def __init__(self, chat):
        super().__init__(chat, Qt.Popup | Qt.FramelessWindowHint)
        self.chat = chat
        self.setObjectName("AssistantSettings")
        self.setAccessibleName("Assistant settings")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setAutoFillBackground(True)
        # Without this, the click on the gear that closes the popover would reopen it.
        self.setAttribute(Qt.WA_NoMouseReplay)
        self.setStyleSheet(
            f"#AssistantSettings {{background: {theme.WORK}; border: 1px solid {theme.LINE2}; border-radius: 6px;}}"
            f"#AssistantSettings QLabel#FieldLabel {{color: {theme.TEXT2}; font-size: 11px;}}"
            f"#AssistantSettings QLabel#FieldNote {{color: {theme.TEXT2}; font-size: 10px;}}"
            f"#AssistantSettings QComboBox {{border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 8px;"
            f"min-height: 24px; background: {theme.WORK};}}"
            f"#AssistantSettings QPushButton {{border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 10px;"
            f"background: {theme.WORK};}}"
            f"#AssistantSettings QPushButton:hover {{border-color: {theme.ACCENT};}}")
        self._discard = self._closed = self._mcp = False
        column = QVBoxLayout(self)
        column.setContentsMargins(10, 10, 10, 10)
        column.setSpacing(8)
        self.provider = QComboBox()
        self.provider.setAccessibleName("Provider")
        for name in api.PROVIDERS:
            self.provider.addItem(PROVIDER_LABELS.get(name, name), name)
        self.provider.setCurrentIndex(max(self.provider.findData(chat.provider), 0))
        self.model = QLineEdit()
        self.model.setAccessibleName("Model")
        self.url = QLineEdit()
        self.url.setAccessibleName("Base URL")
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setAccessibleName("API key")
        self.key_note = QLabel()
        self.key_note.setObjectName("FieldNote")
        self.key_note.setWordWrap(True)
        self.provider_row = self._field("Provider", self.provider)
        self.model_row = self._field("Model", self.model)
        self.url_row = self._field("Base URL", self.url)
        self.key_row = self._field("API key", self.key, self.key_note)
        for row in (self.provider_row, self.model_row, self.url_row, self.key_row):
            column.addWidget(row)

        self.remember = QCheckBox("Remember key")
        self.remember.setChecked(chat.remember)
        self.forget_button = QPushButton("Forget key")
        self.forget_button.setFixedHeight(22)
        self.forget_button.clicked.connect(self.forget)
        self.remember_row = QWidget()
        remember_layout = QHBoxLayout(self.remember_row)
        remember_layout.setContentsMargins(0, 0, 0, 0)
        remember_layout.addWidget(self.remember, 1)
        remember_layout.addWidget(self.forget_button)
        column.addWidget(self.remember_row)

        self.values = QCheckBox("Send data values")
        self.values.setChecked(chat.values)
        column.addWidget(self.values)
        mcp = QPushButton("External MCP…")
        mcp.setFixedHeight(24)
        mcp.clicked.connect(self.open_mcp)
        column.addWidget(mcp, 0, Qt.AlignLeft)

        self.provider.currentIndexChanged.connect(lambda _: self.load(self.provider_name()))
        self.url.textEdited.connect(lambda _: self.key.clear())
        self.remember.toggled.connect(self.update_note)
        self.load(self.provider_name())

    @staticmethod
    def _field(text, widget, note=None):
        row = QWidget()
        layout = QVBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        layout.addWidget(label)
        layout.addWidget(widget)
        if note is not None:
            layout.addWidget(note)
        return row

    def provider_name(self):
        return self.provider.currentData()

    def current_url(self):
        return self.url.text().strip().rstrip("/")

    def load(self, provider):
        model, url = self.chat.profile(provider)
        self.model.setText(model)
        self.url.setText(url)
        self.url_row.setVisible(provider in ("Local", "OpenAI compatible"))
        has_key = provider != "Local"
        self.key_row.setVisible(has_key)
        self.remember_row.setVisible(has_key)
        self.key.setText(self.chat.key_for(provider, url) if has_key else "")
        self.update_note()
        self.adjustSize()
        self.place()

    def update_note(self, *_):
        if not credentials.available() or self.chat.key_store_failed:
            self.key_note.setText(UNAVAILABLE_NOTE)
        elif not self.remember.isChecked():
            self.key_note.setText(SESSION_NOTE)
        else:
            self.key_note.setText(STORED_NOTE)

    def place(self):
        chat = self.chat
        self.setFixedWidth(max(chat.width() - 16, 200))
        self.adjustSize()
        bounds = chat.screen().availableGeometry()
        anchor = chat.mapToGlobal(QPoint(8, 26))
        x = min(anchor.x(), bounds.right() - self.width() + 1)
        y = min(anchor.y(), bounds.bottom() - self.height() + 1)
        self.move(max(x, bounds.left()), max(y, bounds.top()))

    def forget(self):
        self.chat.forget_key(self.provider_name())
        self.key.clear()
        self.update_note()

    def open_mcp(self):
        self._mcp = True
        self.close()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._discard = True
            self.close()
            event.accept()
        else:
            super().keyPressEvent(event)

    def commit(self):
        chat = self.chat
        provider = self.provider_name()
        model, url = self.model.text().strip(), self.current_url()
        key = self.key.text().strip()
        remember, values = self.remember.isChecked(), self.values.isChecked()
        saved_model, saved_url = chat.profile(provider)
        if (provider == chat.provider and model == saved_model and url == saved_url and values == chat.values
                and remember == chat.remember and (provider == "Local" or key == chat.key_for(provider, url))):
            return
        try:
            if self.url_row.isVisibleTo(self):
                api.check_url(provider, url)
            if not model or (not key and provider != "Local"):
                raise ValueError("Enter a model and the API key.")
        except ValueError as error:
            chat.add_message(f"Settings not saved. {error}", kind="note")
            return
        chat.configure(provider, model, url, key, values, remember)

    def hideEvent(self, event):
        super().hideEvent(event)
        if self._closed:
            return
        self._closed = True
        if not self._discard:
            self.commit()
        self.key.clear()
        self.chat.popover = None
        if self._mcp:
            QTimer.singleShot(0, self.chat.show_mcp)
        self.deleteLater()


class _Result(QObject):
    ready = Signal(object)


class _Request(QRunnable):
    def __init__(self, arguments):
        super().__init__()
        self.arguments = arguments
        self.result = _Result()

    def run(self):
        try:
            result = api.request(*self.arguments)
        except Exception as error:
            # SDK exceptions can contain request headers or project data.
            result = f"Request failed ({type(error).__name__}). Check the connection, model, key and tool support."
        finally:
            self.arguments = ()
        self.result.ready.emit(result)


READ_TOOLS = ("list_items", "describe_item", "list_commands", "list_analyses")


class _AgentBridge(QObject):
    step = Signal(str)
    call = Signal(object)
    done = Signal(object)


class _AgentJob(QRunnable):
    """One Anthropic request loop on a worker thread. Tool calls go to the UI thread and come back through a Future."""

    def __init__(self, key, model, prompt, history=()):
        super().__init__()
        self.arguments = (key, model, prompt)
        self.history = list(history)
        self.cancel = Event()
        self.bridge = _AgentBridge()

    def execute(self, name, arguments):
        future = Future()
        self.bridge.call.emit((name, arguments, future))
        while True:
            try:
                return future.result(timeout=0.1)
            except FutureTimeout:
                if self.cancel.is_set():
                    future.cancel()
                    raise agent.Cancelled from None

    def run(self):
        try:
            result = agent.run_agent(*self.arguments, self.execute, self.bridge.step.emit, self.cancel.is_set,
                                     self.history)
        except Exception as error:
            # SDK exceptions can contain request headers or project data.
            result = agent.AgentResult(error=f"Request failed ({type(error).__name__}).")
        finally:
            self.arguments = ()
            self.history = []
        self.bridge.done.emit(result)


class _Log(QScrollArea):
    """The conversation: one widget per message, anchored to the bottom."""

    def __init__(self):
        super().__init__()
        self.setObjectName("AssistantLog")
        self.setAccessibleName("Conversation")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("AssistantLogBody")
        self._rows = QVBoxLayout(body)
        self._rows.setContentsMargins(12, 6, 12, 6)
        self._rows.setSpacing(8)
        self._rows.addStretch(1)
        self.setWidget(body)
        self.items = []
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high))

    def add(self, text, kind="reply"):
        label = QLabel(text if kind != "done" else "✓ " + text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if kind == "user":
            widget = QFrame()
            widget.setObjectName("UserBubble")
            inner = QVBoxLayout(widget)
            inner.setContentsMargins(9, 5, 9, 5)
            inner.addWidget(label)
            self._rows.addWidget(widget, 0, Qt.AlignRight)
        else:
            widget = label
            if kind in ("done", "note", "cancelled"):
                label.setObjectName("LogTool" if kind == "done" else "LogNote")
            self._rows.addWidget(widget)
        self.items.append((kind, widget, label))
        self._fit()

    def _fit(self):
        # A layout asks a right-aligned widget for its height at the full row width, so the bubble would stay one
        # line tall. Size it from its own text instead, capped at 88% of the column.
        cap = int((self.viewport().width() - 24) * 0.88)
        for kind, widget, label in self.items:
            if kind == "user" and cap > 18:
                inner = cap - 18
                metrics = label.fontMetrics()
                needed = metrics.boundingRect(0, 0, inner, 100000, Qt.TextWordWrap, label.text()).width()
                text_width = min(needed + 3, inner)
                height = metrics.boundingRect(0, 0, text_width, 100000, Qt.TextWordWrap, label.text()).height()
                widget.setFixedSize(text_width + 18, height + 10)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()

    def clear(self):
        for _kind, widget, _label in self.items:
            self._rows.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self.items.clear()

    def toPlainText(self):
        return "\n".join(label.text() for _kind, _widget, label in self.items)


class _Composer(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.submitted.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class Assistant(QWidget):
    mcp_request = Signal(object)

    def __init__(self, window):
        super().__init__()
        self.window = window
        self.prefs = QSettings("XYplane", "Assistant")
        self.provider = self.prefs.value("provider", "Anthropic")
        self.keys = {}
        self.values = False
        self.remember = self.prefs.value("remember_key", True, type=bool)
        self.key_store_failed = False
        self.popover = None
        self.job = self.pending = None
        self.gate = self.group = self.tools = None
        self.group_start = 0
        self._models_shown = None
        self.column_choices = None
        self.expected_calls = []
        self.mcp = self.mcp_ticket = None
        self.mcp_values = False
        self.executing = False
        self.mcp_request.connect(self.handle_mcp, Qt.QueuedConnection)
        self.history = []
        # The Anthropic conversation and the model that wrote it; another model starts a new conversation.
        self.agent_messages = []
        self.agent_model = None
        self.project = window.project
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        model_row = QHBoxLayout()
        model_row.setContentsMargins(12, 0, 6, 0)
        model_row.setSpacing(4)
        self.model_box = self.model_label = QComboBox()
        self.model_box.setObjectName("ModelSwitch")
        self.model_box.setAccessibleName("Model")
        self.model_box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.model_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.model_box.setMinimumContentsLength(8)
        self.model_box.setFixedHeight(24)
        self.model_box.activated.connect(self.choose_model)
        self.new_chat = QPushButton("New chat")
        self.new_chat.setObjectName("AssistantSecondary")
        self.new_chat.setFixedHeight(22)
        self.new_chat.setToolTip("Start a new conversation")
        self.new_chat.clicked.connect(self.reset)
        self.settings = QToolButton()
        self.settings.setObjectName("PanelButton")
        self.settings.setIcon(theme.icon("Settings"))
        self.settings.setIconSize(QSize(16, 16))
        self.settings.setFixedSize(22, 22)
        self.settings.setToolTip("Assistant settings")
        self.settings.setAccessibleName("Assistant settings")
        model_row.addWidget(self.model_box, 1)
        model_row.addWidget(self.new_chat)
        model_row.addWidget(self.settings)
        layout.addLayout(model_row)

        self.log = _Log()
        self.log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        layout.addWidget(self.log, 1)

        self.card = QFrame()
        self.card.setObjectName("AssistantApproval")
        self.card.setAccessibleName("Approval needed")
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.setSpacing(8)
        self.approval_text = QLabel()
        self.approval_text.setWordWrap(True)
        self.approval_text.setTextFormat(Qt.PlainText)
        self.approval_text.setStyleSheet("font-weight: 600;")
        card_layout.addWidget(self.approval_text)
        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        card_layout.addLayout(buttons)
        for label, callback in (("Approve", self.approve), ("Cancel", self.decline)):
            button = QPushButton(label)
            button.setObjectName("AssistantPrimary" if label == "Approve" else "AssistantSecondary")
            button.setFixedHeight(24)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        buttons.addStretch(1)
        card_row = QHBoxLayout()
        card_row.setContentsMargins(12, 0, 12, 0)
        card_row.addWidget(self.card)
        layout.addLayout(card_row)

        self.usage = QLabel()
        self.usage.setObjectName("UsageLine")
        self.usage.setTextFormat(Qt.PlainText)
        self.usage.setWordWrap(True)
        layout.addWidget(self.usage)

        self.composer = QWidget()
        compose_row = QHBoxLayout(self.composer)
        compose_row.setContentsMargins(12, 6, 8, 8)
        compose_row.setSpacing(6)
        self.input = _Composer()
        self.input.setPlaceholderText("Ask the assistant")
        self.input.setAccessibleName("Message to assistant")
        self.input.setFixedHeight(44)
        self.send = QPushButton("Send")
        self.send.setObjectName("AssistantPrimary")
        self.send.setFixedHeight(26)
        self.stop = QPushButton("Stop")
        self.stop.setObjectName("AssistantSecondary")
        self.stop.setFixedHeight(26)
        self.stop.clicked.connect(self.stop_agent)
        compose_row.addWidget(self.input, 1)
        compose_row.addWidget(self.stop, 0, Qt.AlignBottom)
        compose_row.addWidget(self.send, 0, Qt.AlignBottom)
        layout.addWidget(self.composer)
        self.setStyleSheet(
            f"QLabel#UsageLine {{color: {theme.TEXT2}; font-size: 11px;}}"
            f"QComboBox#ModelSwitch {{border: 1px solid {theme.LINE2}; border-radius: 4px; padding: 0 6px;"
            f"background: {theme.WORK}; color: {theme.TEXT2}; font-size: 11px;}}"
            f"QLabel#UsageLine {{padding: 2px 12px;}}"
            f"QLabel#LogTool {{color: {theme.TEXT2}; font-size: 11px;}}"
            f"QLabel#LogNote {{color: {theme.TEXT3}; font-size: 11px;}}"
            f"#AssistantLog, #AssistantLogBody {{background: {theme.PANEL};}}"
            f"QFrame#UserBubble {{background: {BUBBLE}; border-radius: 8px;}}"
            f"QFrame#AssistantApproval {{background: {theme.WORK}; border: 1px solid {theme.LINE2};"
            "border-radius: 6px;}"
            f"QPlainTextEdit {{background: {theme.WORK}; border: 1px solid {theme.LINE2}; border-radius: 4px;"
            f"padding: 4px 6px; color: {theme.INK};}}"
            f"QPushButton#AssistantPrimary {{background: {theme.ACCENT}; color: #FFFFFF; border: none;"
            "border-radius: 4px; padding: 0 12px; font-weight: 600;}"
            f"QPushButton#AssistantPrimary:disabled {{background: {theme.DISABLED};}}"
            f"QPushButton#AssistantSecondary {{background: {theme.WORK}; border: 1px solid {theme.LINE2};"
            "border-radius: 4px; padding: 0 12px;}"
            f"QPushButton#AssistantSetup {{background: {theme.WORK}; border: 1px solid {theme.ACCENT};"
            "border-radius: 4px; padding: 0 10px;}")

        self.setup = QWidget()
        setup_layout = QVBoxLayout(self.setup)
        setup_layout.setContentsMargins(12, 6, 12, 10)
        setup_layout.setSpacing(6)
        self.setup_hint = QLabel()
        self.setup_hint.setWordWrap(True)
        setup_layout.addWidget(self.setup_hint)
        configure = QPushButton("Assistant settings")
        configure.setObjectName("AssistantSetup")
        configure.setFixedHeight(24)
        configure.clicked.connect(self.show_settings)
        setup_layout.addWidget(configure, 0, Qt.AlignLeft)
        layout.addWidget(self.setup)

        self.settings.clicked.connect(self.show_settings)
        self.input.submitted.connect(self.submit)
        self.send.clicked.connect(self.submit)
        window.project_changed.connect(self.project_changed)
        window.closing.connect(self.shutdown)
        self.restore_key()
        self.refresh()

    def profile(self, provider):
        default = "claude-opus-5-5" if provider == "Anthropic" else ""
        return (self.prefs.value(provider + "/model", default),
                self.prefs.value(provider + "/url", api.DEFAULT_URL.get(provider, "")))

    def key_for(self, provider, url):
        """The session key, else the key stored for this URL in the Credential Manager."""
        key = self.keys.get((provider, url))
        if key is None and provider != "Local":
            key = credentials.load(provider, url)
        return key or ""

    def restore_key(self):
        provider = self.provider
        url = self.profile(provider)[1]
        if provider != "Local" and (provider, url) not in self.keys:
            stored = credentials.load(provider, url)
            if stored:
                self.keys[provider, url] = stored

    def configure(self, provider, model, url, key, values, remember=None):
        """`remember` True stores the key in the Credential Manager, False removes it, None leaves it alone."""
        old_url = self.profile(provider)[1]
        self.keys.pop((provider, old_url), None)
        stored = True
        if provider != "Local":
            self.keys[provider, url] = key
            if remember and key:
                stored = credentials.save(provider, url, key)
            elif remember is False:
                stored = credentials.forget(provider) or not credentials.available()
        self.provider, self.values = provider, values
        self.prefs.setValue("provider", provider)
        self.prefs.setValue(provider + "/model", model)
        self.prefs.setValue(provider + "/url", url)
        if remember is not None:
            self.remember = remember
            self.prefs.setValue("remember_key", remember)
        self.key_store_failed = not stored
        self.reset()
        if not stored:
            self.add_message(f"{KEY_STORE} could not be used. The key stays in memory for this session.",
                             kind="note")

    def forget_key(self, provider):
        for stored in [k for k in self.keys if k[0] == provider]:
            del self.keys[stored]
        self.key_store_failed = not (credentials.forget(provider) or not credentials.available())
        self.reset()
        if self.key_store_failed:
            self.add_message("The stored key could not be removed from Windows Credential Manager.", kind="note")

    def show_settings(self):
        if self.popover is not None:
            self.popover.close()
            return
        self.window.show_project_panel()
        self.window._assistant.set_collapsed(False)
        self.popover = Settings(self)
        self.popover.show()

    def show_mcp(self):
        settings = MCPSettings(self)
        settings.exec()
        settings.token.clear()
        settings.deleteLater()

    def reset(self):
        self.finish_mcp_approval({"status": "cancelled"})
        self.cancel_agent()
        self.pending = self.job = None
        self.column_choices = None
        self.expected_calls = []
        self.history.clear()
        self.agent_messages = []
        self.agent_model = None
        self.log.clear()
        self.usage.clear()
        self.usage.hide()
        self.input.clear()
        self.refresh()

    def shutdown(self):
        if self.popover is not None:
            self.popover._discard = True
            self.popover.close()
        self.stop_mcp()
        self.keys.clear()
        self.reset()

    @Slot()
    def autostart_mcp(self):
        if self.mcp is None and prefs.mcp_autostart():
            try:
                self.mcp = MCPServer(self)
            except Exception:
                logging.exception("Could not start the MCP server")

    def stop_mcp(self):
        if self.mcp is not None:
            server, self.mcp = self.mcp, None
            if self.mcp_ticket is not None:
                self.decline()
            server.stop()

    @Slot(object)
    def handle_mcp(self, request):
        server, action, argument, future = request
        if not future.set_running_or_notify_cancel():
            return
        try:
            if server is not self.mcp:
                result = {"status": "stopped"}
            elif action == "list_commands":
                result = {"commands": [
                    {"command": c.id, "label": c.text, "description": c.tip, "enabled": self.command_enabled(c),
                     "requires_approval": c.id in APPROVAL}
                    for c in self.window.commands if c.id in EDITS | APPROVAL
                ]}
            elif action == "project_summary":
                result = summary(self.window, self.mcp_values)
            elif action == "approval_status":
                result = server.approvals.get(argument, {"status": "unknown_ticket"})
            elif (self.job is not None or self.pending is not None or self.executing
                  or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None):
                result = {"status": "busy"}
            elif not 1 <= len(argument) <= 50:
                result = {"status": "invalid_commands"}
            else:
                self.origin = self.context()
                result = self.propose(argument)
                if result["status"] == "approval_required":
                    self.mcp_ticket = server, uuid4().hex
                    result["ticket"] = self.mcp_ticket[1]
                    server.record(self.mcp_ticket[1], result)
                    self.approval_text.setText("External MCP\n" + self.approval_text.text())
                    self.window.show_project_panel()
                    self.window._assistant.set_collapsed(False)
        except Exception:
            logging.exception("Could not handle an MCP request")
            result = {"status": "failed"}
        future.set_result(result)

    def finish_mcp_approval(self, result):
        if self.mcp_ticket is not None:
            server, ticket = self.mcp_ticket
            self.mcp_ticket = None
            server.record(ticket, result)

    def project_changed(self, project):
        if self.project is not project:
            self.project = project
            self.reset()

    def refresh(self):
        model, url = self.profile(self.provider)
        configured = bool(model and (self.provider == "Local" or self.keys.get((self.provider, url))))
        title = f"{self.provider} · {model}" if model else self.provider
        self.model_box.setToolTip(title)
        self.fill_models(model)
        self.model_box.setEnabled(self.job is None)
        self.new_chat.setEnabled(self.job is None)
        self.stop.setVisible(isinstance(self.job, _AgentJob))
        self.card.setVisible(self.pending is not None)
        self.composer.setVisible(configured)
        self.send.setVisible(configured)
        self.setup.setVisible(not configured)
        self.setup_hint.setText("Add an API key in Assistant settings to start." if model
                                else "Choose a model in Assistant settings to start.")
        self.send.setEnabled(configured and self.job is None and self.pending is None and not self.executing)

    def fill_models(self, model):
        """List the models of the provider: the Anthropic presets plus the saved model, else only the saved model."""
        shown = (self.provider, model)
        if shown == self._models_shown:
            return
        self._models_shown = shown
        entries = list(agent.MODELS) if self.provider == "Anthropic" else []
        if model and model not in [m for m, _ in entries]:
            entries.append((model, "Model from Assistant settings"))
        self.model_box.clear()
        for number, (name, tip) in enumerate(entries):
            self.model_box.addItem(name, name)
            self.model_box.setItemData(number, tip, Qt.ToolTipRole)
        self.model_box.setCurrentIndex(self.model_box.findData(model))

    def choose_model(self, index):
        """Save the chosen model as the model of the provider. The key stays; the next message starts a new
        conversation, because a model cannot read the thinking another model left in it."""
        model = self.model_box.itemData(index)
        if self.job is None and model and model != self.profile(self.provider)[0]:
            self.prefs.setValue(self.provider + "/model", model)
            if self.agent_messages:
                self.agent_messages = []
                self.agent_model = None
                self.add_message(f"New conversation with {model}.", kind="note")
        self.refresh()

    def add_message(self, text, user=False, kind="reply"):
        self.log.add(text, "user" if user else kind)

    def context(self):
        window = self.window
        editor = window.current_editor()
        graph = _graph_editor(window)
        return (window.project.root.id, window.project_path, id(editor), graph.graph.id if graph else None,
                getattr(editor, "sheet_index", None), window.undo_stack.index(), window.active_undo_stack.index(),
                tuple(c.id for c in _selected_sheet_columns(editor)), graph.target if graph else None,
                tuple(i.data(0, Qt.UserRole).id for i in window._tree.selectedItems() if i.data(0, Qt.UserRole)))

    def command_enabled(self, command):
        if command.id == "plot.scatter":
            columns = _selected_sheet_columns(self.window.current_editor())
            return command.is_enabled() and any(c.role == "Y" and c.is_numeric for c in columns)
        return command.is_enabled()

    def submit(self):
        question = self.input.toPlainText().strip()
        if not question or not self.send.isEnabled():
            return
        window = self.window
        self.origin = self.context()
        self.add_message(question, user=True)
        self.input.clear()
        self.usage.hide()
        if self.provider == "Anthropic":
            self.start_agent(question)
            return
        pick = choice_index(question)
        if pick is not None and self.column_choices is not None:
            origin, choices = self.column_choices
            if self.origin != origin:
                self.column_choices = None
                self.add_message("The target changed. Ask about the columns again.")
            elif 0 <= pick < len(choices):
                self.column_choices = None
                self.add_message(f"You chose option {pick + 1}: {choices[pick]}. {NAMED_COLUMNS}")
            else:
                self.add_message(f"Choose an option from 1 to {len(choices)}.")
            return
        self.column_choices = None
        project = summary(window, False)
        expected, message, choices = route_request(question, project)
        if choices:
            self.column_choices = self.origin, choices
        if not expected:
            self.add_message(message)
            return
        commands = list(dict.fromkeys(call["command"] for call in expected))
        if any(cid not in window.commands or not self.command_enabled(window.commands.get(cid)) for cid in commands):
            self.add_message("This action is unavailable for the current selection. Check the active tab or select its input.")
            return
        prompt = json.dumps({"project": summary(window, True) if self.values else project,
                             "conversation": self.history[-12:], "question": question},
                            ensure_ascii=False, allow_nan=False)
        model, url = self.profile(self.provider)
        self.expected_calls = expected
        self.job = _Request((self.provider, model, url, self.keys.get((self.provider, url), ""), prompt, commands))
        self.job.result.ready.connect(self.receive, Qt.QueuedConnection)
        keep_on_gui_thread(self.job.result, self.job.result.ready)
        self.history.append({"user": question})
        self.refresh()
        QThreadPool.globalInstance().start(self.job)

    def receive(self, result):
        if self.job is None or self.sender() is not self.job.result:
            return
        self.job = None
        expected, self.expected_calls = self.expected_calls, []
        self.refresh()
        if isinstance(result, str):
            self.add_message(result)
            return
        _, calls, tokens, cost = result
        if tokens is not None:
            usage = f"{tokens} tokens"
            if isinstance(cost, (int, float)):
                usage += f" · estimated USD {cost:.6f}"
            self.usage.setText(usage)
            self.usage.show()
        if not proposals_match(expected, calls):
            self.add_message("The proposed action did not match the request. No changes were applied.")
            return
        outcome = self.propose(calls)
        if outcome["status"] == "completed":
            self.history.append({"assistant": "Completed: " + ", ".join(c["command"] for c in calls)})

    def propose(self, calls):
        if self.context() != self.origin:
            self.add_message("The target changed. Send the request again.")
            return {"status": "target_changed"}
        try:
            ids = [c["command"] for c in calls]
            if any(cid not in EDITS | APPROVAL or cid not in self.window.commands for cid in ids):
                raise ValueError
            for cid, call in zip(ids, calls):
                if cid == "graph.set_range":
                    if set(call) != {"command", "axis", "minimum", "maximum"} or call["axis"] not in ("x", "y"):
                        raise ValueError
                    if any(type(call[key]) not in (int, float) for key in ("minimum", "maximum")):
                        raise ValueError
                elif cid in MATERIAL_COMMANDS and MATERIAL_COMMANDS[cid][2] and set(call) != {"command"}:
                    if set(call) != {"command", "minimum", "maximum"}:
                        raise ValueError
                    if any(type(call[key]) not in (int, float) for key in ("minimum", "maximum")):
                        raise ValueError
                    if not call["minimum"] < call["maximum"]:
                        raise ValueError
                elif set(call) != {"command"}:
                    raise ValueError
        except (KeyError, TypeError, ValueError):
            self.add_message("Invalid command request.")
            return {"status": "invalid_commands"}
        if any(cid in APPROVAL for cid in ids):
            if len(ids) != 1:
                self.add_message("Request this action separately for approval.")
                return {"status": "request_approval_separately"}
            self.pending = calls
            command = self.window.commands.get(ids[0])
            detail = command.tip
            if command.id == "tree.delete":
                detail = "Delete " + ", ".join(summary(self.window, False)["tree_selection"])
            elif command.id == "file.save" and self.window.project_path:
                detail = "Save " + self.window.project_path.name
            self.approval_text.setText(detail or command.text)
            self.refresh()
            return {"status": "approval_required"}
        return self.execute(calls)

    def start_agent(self, question):
        model, url = self.profile(self.provider)
        prompt = json.dumps({"question": question, "data_values_may_be_read": self.values}, ensure_ascii=False)
        if model != self.agent_model:
            self.agent_messages = []
            self.agent_model = model
        job = _AgentJob(self.keys.get((self.provider, url), ""), model, prompt, self.agent_messages)
        for signal, slot in ((job.bridge.step, self.show_step), (job.bridge.call, self.agent_call),
                             (job.bridge.done, self.agent_done)):
            signal.connect(slot, Qt.QueuedConnection)
        keep_on_gui_thread(job.bridge, job.bridge.done)
        stack = self.window.undo_stack
        self.tools = Tools(self.window, lambda: self.values)
        self.group_start = stack.index()
        self.group = stack.group_changes("Assistant request")
        self.group.__enter__()
        self.job = job
        self.show_step("Thinking")
        self.refresh()
        QThreadPool.globalInstance().start(job)

    @Slot(str)
    def show_step(self, text):
        if self.job is not None and self.sender() in (None, self.job.bridge):
            self.usage.setText(text)
            self.usage.show()

    def close_group(self):
        """End the request's undo macro. It is closed whether the request ended, failed or was cancelled."""
        group, self.group = self.group, None
        if group is None:
            return
        try:
            group.__exit__(None, None, None)
        except Exception:
            logging.exception("Could not close the Assistant undo step")
        use_project_undo = getattr(self.window.current_editor(), "use_project_undo", None)
        if self.window.undo_stack.index() > self.group_start and callable(use_project_undo):
            use_project_undo()

    def cancel_agent(self):
        job = self.job
        if isinstance(job, _AgentJob):
            job.cancel.set()
        if self.gate is not None:
            self.answer_gate(False, quiet=True)
        self.close_group()

    def stop_agent(self):
        if isinstance(self.job, _AgentJob):
            self.job.cancel.set()
            if self.gate is not None:
                self.answer_gate(False)

    @Slot(object)
    def agent_call(self, request):
        name, arguments, future = request
        if not future.set_running_or_notify_cancel():
            return
        job = self.job
        if not isinstance(job, _AgentJob) or self.sender() is not job.bridge or job.cancel.is_set():
            future.set_result(("Stopped.", True))
            return
        try:
            question = self.tools.approval(name, arguments)
        except ToolError as error:
            future.set_result((str(error), True))
            return
        if question is None:
            self.run_tool(future, name, arguments)
            return
        self.gate = (future, name, arguments)
        self.pending = [{"command": "assistant"}]
        self.approval_text.setText(question)
        self.window.show_project_panel()
        self.window._assistant.set_collapsed(False)
        self.refresh()

    def answer_gate(self, approved, quiet=False):
        future, name, arguments = self.gate
        self.gate = self.pending = None
        self.refresh()
        if approved:
            self.run_tool(future, name, arguments)
            return
        if not quiet:
            self.add_message("Cancelled", kind="cancelled")
        future.set_result(("The user declined this action. Nothing was changed. Do not retry it.", True))

    def run_tool(self, future, name, arguments):
        self.executing = True
        self.refresh()
        try:
            result = self.tools.run(name, arguments)
            text, failed = json.dumps(result, ensure_ascii=False, default=str), False
            if name not in READ_TOOLS:
                label = self.window.commands.get(arguments["command_id"]).text if name == "run_command" else name
                self.add_message(label, kind="done")
        except ToolError as error:
            text, failed = str(error), True
        except Exception as error:
            logging.exception("Assistant tool failed")
            text, failed = f"{name} failed ({type(error).__name__}): {str(error)[:200]}", True
        finally:
            self.executing = False
        if failed:
            self.add_message(f"{name} — failed", kind="note")
        if not future.cancelled():
            future.set_result((text, failed))
        self.refresh()

    @Slot(object)
    def agent_done(self, result):
        job = self.job
        if not isinstance(job, _AgentJob) or self.sender() is not job.bridge:
            return
        self.job = None
        self.close_group()
        self.usage.hide()
        if result.messages is not None:
            self.agent_messages = result.messages
        if result.text.strip():
            self.add_message(result.text.strip())
        for note in (result.stopped, result.error):
            if note:
                self.add_message(note, kind="note" if result.stopped else "reply")
        if result.steps:
            failed = sum(not s["ok"] for s in result.steps)
            summary = f"{len(result.steps)} tool call{'s' if len(result.steps) != 1 else ''}"
            self.add_message(summary + (f", {failed} failed." if failed else "."), kind="note")
        elif not (result.text.strip() or result.stopped or result.error):
            self.add_message("No answer.", kind="note")
        if result.messages is None and (result.stopped or result.error):
            self.add_message("This message was not kept in the conversation.", kind="note")
        if result.requests:
            self.usage.setText(result.usage_line())
            self.usage.show()
        self.refresh()

    def approve(self):
        if self.gate is not None:
            self.answer_gate(True)
            return
        calls, self.pending = self.pending, None
        ticket, self.mcp_ticket = self.mcp_ticket, None
        self.refresh()
        if not calls:
            return
        if self.context() == self.origin:
            result = self.execute(calls)
        else:
            self.add_message("The target changed. Send the request again.")
            result = {"status": "target_changed"}
        if ticket is not None:
            server, key = ticket
            server.record(key, result)

    def decline(self):
        if self.gate is not None:
            self.answer_gate(False)
            return
        self.pending = None
        self.finish_mcp_approval({"status": "cancelled"})
        self.add_message("Cancelled", kind="cancelled")
        self.refresh()

    def execute(self, calls):
        failures = Counter()
        results = []
        stack = self.window.undo_stack
        previous_index = stack.index()
        grouped = all(c["command"] in EDITS for c in calls)
        changes = stack.group_changes("Assistant request") if grouped else nullcontext()
        self.executing = True
        self.refresh()
        try:
            with changes:
                for call in calls:
                    command = self.window.commands.get(call["command"])
                    if failures[command.id] >= 3:
                        results.append({"command": command.id, "status": "skipped"})
                        continue
                    try:
                        if not self.command_enabled(command):
                            raise ValueError
                        kwargs = {k: v for k, v in call.items() if k != "command"}
                        result = command.run(**kwargs)
                        ok = result is not False and (command.id != "plot.scatter" or result is not None)
                    except (TypeError, ValueError, RuntimeError, OverflowError):
                        ok = False
                    if not ok:
                        failures[command.id] += 1
                    results.append({"command": command.id, "status": "completed" if ok else "failed"})
                    if ok:
                        self.add_message(command.text, kind="done")
                    else:
                        self.add_message(command.text + " — failed or cancelled", kind="note")
        finally:
            use_project_undo = getattr(self.window.current_editor(), "use_project_undo", None)
            if stack.index() > previous_index and callable(use_project_undo):
                use_project_undo()
            self.executing = False
            self.refresh()
        return {"status": "failed" if failures else "completed", "results": results}


def install(window, autostart_mcp=True):
    panel = window._assistant
    panel._hint.hide()
    chat = Assistant(window)
    panel.content = chat
    panel.body.addWidget(chat, 1)
    chat.setVisible(not panel.collapsed)

    def graph_range(axis=None, minimum=None, maximum=None):
        editor = _graph_editor(window)
        if axis is None:
            editor.select(("axis", "y"))
            return
        if not valid_range((minimum, maximum), editor.scene.axes[axis].scale):
            raise ValueError("Invalid axis range")
        editor.set_ranges({axis: (float(minimum), float(maximum))})

    def apply_linear_fit():
        source = _linear_fit_source(window)
        if source is None:
            return False
        analysis.execute(window, "fit.linear", source, inputs={"y": source.y})

    def scatter_with_linear_fit():
        with window.undo_stack.group_changes("Scatter with linear fit"):
            plotted = window.commands.get("plot.scatter").run()
            if plotted is None:
                return False
            analysis.execute(window, "fit.linear", graph_source(window.project, plotted))

    def material(command_id):
        op_id, text, ranged = MATERIAL_COMMANDS[command_id]

        def run(minimum=None, maximum=None):
            source = _linear_fit_source(window)
            if source is None:
                return False
            if ranged and minimum is None:
                # The range belongs to the user: the form opens and waits for it, as the menu item does.
                if analysis.run_command(window, analysis.OPS[op_id]) is None:
                    return False
                chat.add_message("Set From X and To X in the Analysis panel, or drag across the graph.", kind="note")
                return True
            params = {"x1": float(minimum), "x2": float(maximum)} if ranged else None
            try:
                analysis.execute(window, op_id, source, inputs={"y": source.y}, params=params)
            except ValueError as e:
                # The reason (a missing unit, a range without points) tells the user what to fix.
                chat.add_message(str(e), kind="note")
                return False
            return True

        return Command(command_id, text, tip=analysis.OPS[op_id].tip, run=run,
                       enabled=lambda: _linear_fit_source(window) is not None)

    for command_id in MATERIAL_COMMANDS:
        window.commands.register(material(command_id))
    window.commands.register(Command("graph.set_range", "Set axis range", run=graph_range,
                                     enabled=lambda: _graph_editor(window) is not None))
    window.commands.register(Command("graph.export", "Export graph", run=lambda: _graph_editor(window).export_dialog(),
                                     enabled=lambda: _graph_editor(window) is not None))
    window.commands.register(Command("analysis.apply_linear_fit", "Apply linear fit",
                                     tip="Fit a straight line to one selected Y column or graph series",
                                     run=apply_linear_fit, enabled=lambda: _linear_fit_source(window) is not None))
    window.commands.register(Command("plot.scatter_with_linear_fit", "Scatter with linear fit",
                                     tip="Create a scatter graph and fit a straight line to its selected data",
                                     run=scatter_with_linear_fit, enabled=lambda: (
                                         isinstance(window.current_editor(), SheetEditor)
                                         and _linear_fit_source(window) is not None)))
    window.commands.refresh()
    # A hidden background window must not take over the address file of the window the user sees.
    if autostart_mcp:
        # Deferred so the window is shown before the server starts.
        QTimer.singleShot(0, chat, chat.autostart_mcp)
