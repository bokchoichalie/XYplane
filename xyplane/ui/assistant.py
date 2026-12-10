"""Session-scoped Assistant settings, project context and command approval."""

import json
import math
from collections import Counter
from html import escape

from PySide6.QtCore import QObject, QPoint, QRunnable, QSettings, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QSizePolicy, QTextBrowser, QToolButton, QVBoxLayout, QWidget,
)

from xyplane import assistant_provider as api
from xyplane.model import Book, Graph
from xyplane.plot.scale import valid_range
from xyplane.ui import theme
from xyplane.ui.commands import Command
from xyplane.ui.graph import _graph_editor
from xyplane.ui.mainwindow import iter_nodes


EDITS = {"graph.set_range", "graph.rescale", "graph.rescale_x", "graph.rescale_y", "board.paste_format",
         "file.new_folder", "file.new_graph", "file.new_book", "file.new_board", "file.new_note"}
APPROVAL = {"tree.delete", "file.save", "file.save_as", "file.new", "file.open", "file.exit",
            "file.export_csv", "file.export_excel", "board.export_figure", "graph.export"}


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
            "sheet": editor.sheet.name if hasattr(editor, "sheet") else None}


class Settings(QDialog):
    def __init__(self, chat):
        super().__init__(chat.window)
        self.setWindowTitle("Assistant settings")
        self.chat = chat
        form = QFormLayout(self)
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.provider = QComboBox()
        self.provider.addItems(api.PROVIDERS)
        self.provider.setCurrentText(chat.provider)
        self.model = QLineEdit()
        self.url = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.Password)
        for text, widget in (("Provider", self.provider), ("Model", self.model), ("Base URL", self.url),
                             ("API key (this session only)", self.key)):
            form.addRow(text, widget)
        self.values = QCheckBox("Send data values")
        self.values.setChecked(chat.values)
        form.addRow(self.values)
        self.hint = QLabel("Choose a model that supports tool calling.")
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.provider.currentTextChanged.connect(self.load)
        self.url.textEdited.connect(lambda _: self.key.clear())
        self.load(self.provider.currentText())

    def load(self, provider):
        model, url = self.chat.profile(provider)
        self.model.setText(model)
        self.url.setText(url)
        self.url.setEnabled(provider in ("Local", "OpenAI compatible"))
        self.key.setEnabled(provider != "Local")
        self.layout().setRowVisible(self.url, self.url.isEnabled())
        self.layout().setRowVisible(self.key, self.key.isEnabled())
        self.key.setText(self.chat.keys.get((provider, url), ""))

    def accept(self):
        provider = self.provider.currentText()
        model, url = self.model.text().strip(), self.url.text().strip().rstrip("/")
        key = self.key.text().strip()
        try:
            if self.url.isEnabled():
                api.check_url(provider, url)
            if not model or (not key and provider != "Local"):
                raise ValueError("Enter a model and the required session key.")
        except ValueError as error:
            self.hint.setText(str(error))
            return
        self.chat.configure(provider, model, url, key, self.values.isChecked())
        super().accept()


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


class _Composer(QPlainTextEdit):
    submitted = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
            self.submitted.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class Assistant(QWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.prefs = QSettings("XYplane", "Assistant")
        self.provider = self.prefs.value("provider", "Anthropic")
        self.keys = {}
        self.values = False
        self.job = self.pending = None
        self.history = []
        self.project = window.project
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 8)
        layout.setSpacing(6)

        model_row = QHBoxLayout()
        model_row.setContentsMargins(4, 0, 0, 0)
        model_row.setSpacing(4)
        self.model_label = QLabel()
        self.model_label.setTextFormat(Qt.PlainText)
        self.model_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.model_label.setObjectName("EmptyHint")
        self.settings = QToolButton()
        self.settings.setObjectName("PanelButton")
        self.settings.setIcon(theme.icon("Settings"))
        self.settings.setIconSize(QSize(16, 16))
        self.settings.setFixedSize(22, 22)
        self.settings.setToolTip("Assistant settings")
        self.settings.setAccessibleName("Assistant settings")
        model_row.addWidget(self.model_label, 1)
        model_row.addWidget(self.settings)
        layout.addLayout(model_row)

        self.log = QTextBrowser()
        self.log.setAccessibleName("Conversation")
        self.log.setOpenLinks(False)
        self.log.setFrameShape(QTextBrowser.NoFrame)
        self.log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.log.setStyleSheet(f"background: {theme.PANEL};")
        layout.addWidget(self.log, 1)

        self.card = QWidget()
        self.card.setObjectName("AssistantApproval")
        self.card.setAccessibleName("Approval needed")
        self.card.setStyleSheet(f"#AssistantApproval {{background: {theme.WORK};"
                                f"border: 1px solid {theme.LINE2}; border-radius: 6px;}}")
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(8, 8, 8, 8)
        card_layout.setSpacing(6)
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
            if label == "Approve":
                button.setObjectName("AssistantPrimary")
            button.setFixedHeight(24)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        layout.addWidget(self.card)

        self.usage = QLabel()
        self.usage.setObjectName("EmptyHint")
        self.usage.setTextFormat(Qt.PlainText)
        self.usage.setWordWrap(True)
        layout.addWidget(self.usage)

        self.composer = QWidget()
        compose_row = QHBoxLayout(self.composer)
        compose_row.setContentsMargins(0, 0, 0, 0)
        compose_row.setSpacing(6)
        self.input = _Composer()
        self.input.setPlaceholderText("Ask the assistant")
        self.input.setAccessibleName("Message to assistant")
        self.input.setFixedHeight(44)
        self.input.setStyleSheet(f"background: {theme.WORK}; border: 1px solid {theme.LINE2}; border-radius: 4px;")
        self.send = QPushButton("Send")
        self.send.setObjectName("AssistantPrimary")
        self.send.setFixedHeight(26)
        compose_row.addWidget(self.input, 1)
        compose_row.addWidget(self.send, 0, Qt.AlignBottom)
        layout.addWidget(self.composer)
        self.setStyleSheet(f"QPushButton#AssistantPrimary:enabled {{background: {theme.ACCENT}; color: white;"
                           "border: none; border-radius: 4px; padding: 0 10px; font-weight: 600;}")

        self.setup = QWidget()
        setup_layout = QVBoxLayout(self.setup)
        setup_layout.setContentsMargins(4, 0, 4, 2)
        hint = QLabel("Configure a provider in Assistant settings to start.")
        hint.setWordWrap(True)
        setup_layout.addWidget(hint)
        configure = QPushButton("Assistant settings")
        configure.clicked.connect(self.show_settings)
        setup_layout.addWidget(configure, 0, Qt.AlignLeft)
        layout.addWidget(self.setup)

        self.settings.clicked.connect(self.show_settings)
        self.input.submitted.connect(self.submit)
        self.send.clicked.connect(self.submit)
        window.project_changed.connect(self.project_changed)
        window.closing.connect(self.shutdown)
        self.refresh()

    def profile(self, provider):
        default = "claude-opus-5-5" if provider == "Anthropic" else ""
        return (self.prefs.value(provider + "/model", default),
                self.prefs.value(provider + "/url", api.DEFAULT_URL.get(provider, "")))

    def configure(self, provider, model, url, key, values):
        old_url = self.profile(provider)[1]
        self.keys.pop((provider, old_url), None)
        if provider != "Local":
            self.keys[provider, url] = key
        self.provider, self.values = provider, values
        self.prefs.setValue("provider", provider)
        self.prefs.setValue(provider + "/model", model)
        self.prefs.setValue(provider + "/url", url)
        self.reset()

    def show_settings(self):
        dialog = Settings(self)
        self.window.show_project_panel()
        panel = self.window._assistant
        panel.set_collapsed(False)
        dialog.setWindowFlags(Qt.Popup)
        dialog.setMinimumWidth(max(self.width(), 185))

        def place():
            dialog.adjustSize()
            bounds = self.screen().availableGeometry()
            anchor = self.mapToGlobal(QPoint(0, 24))
            x = min(anchor.x(), bounds.right() - dialog.width() + 1)
            y = min(anchor.y(), bounds.bottom() - dialog.height() + 1)
            dialog.move(max(x, bounds.left()), max(y, bounds.top()))

        dialog.provider.currentTextChanged.connect(place)
        place()
        dialog.exec()
        dialog.key.clear()
        dialog.deleteLater()

    def reset(self):
        self.pending = self.job = None
        self.history.clear()
        self.log.clear()
        self.usage.clear()
        self.usage.hide()
        self.input.clear()
        self.refresh()

    def shutdown(self):
        self.keys.clear()
        self.reset()

    def project_changed(self, project):
        if self.project is not project:
            self.project = project
            self.reset()

    def refresh(self):
        model, url = self.profile(self.provider)
        configured = bool(model and (self.provider == "Local" or self.keys.get((self.provider, url))))
        title = f"{self.provider} · {model}" if model else self.provider
        self.model_label.setToolTip(title)
        self.resize_model_label()
        self.card.setVisible(self.pending is not None)
        self.composer.setVisible(configured)
        self.send.setVisible(configured)
        self.setup.setVisible(not configured)
        self.send.setEnabled(configured and self.job is None and self.pending is None)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resize_model_label()

    def resize_model_label(self):
        label = self.model_label
        label.setText(label.fontMetrics().elidedText(label.toolTip(), Qt.ElideRight, max(self.width() - 46, 0)))

    def add_message(self, text, user=False):
        text = escape(text).replace("\n", "<br>")
        if user:
            text = f'<p align="right"><span style="background-color: #E8F8F4">{text}</span></p>'
        else:
            text = f"<p>{text}</p>"
        self.log.append(text)
        self.log.moveCursor(QTextCursor.End)

    def context(self):
        window = self.window
        editor = window.current_editor()
        graph = _graph_editor(window)
        return (window.project.root.id, window.project_path, id(editor), graph.graph.id if graph else None,
                getattr(editor, "sheet_index", None), window.undo_stack.index(), window.active_undo_stack.index(),
                tuple(i.data(0, Qt.UserRole).id for i in window._tree.selectedItems() if i.data(0, Qt.UserRole)))

    def submit(self):
        question = self.input.toPlainText().strip()
        if not question or not self.send.isEnabled():
            return
        window = self.window
        self.origin = self.context()
        commands = [c.id for c in window.commands if c.id in EDITS | APPROVAL and c.is_enabled()]
        prompt = json.dumps({"project": summary(window, self.values), "conversation": self.history[-12:],
                             "question": question}, ensure_ascii=False, allow_nan=False)
        model, url = self.profile(self.provider)
        self.job = _Request((self.provider, model, url, self.keys.get((self.provider, url), ""), prompt, commands))
        self.job.result.ready.connect(self.receive, Qt.QueuedConnection)
        self.history.append({"user": question})
        self.add_message(question, user=True)
        self.input.clear()
        self.refresh()
        QThreadPool.globalInstance().start(self.job)

    def receive(self, result):
        if self.job is None or self.sender() is not self.job.result:
            return
        self.job = None
        self.refresh()
        if isinstance(result, str):
            self.add_message(result)
            return
        text, calls, tokens, cost = result
        self.history.append({"assistant": text})
        if text:
            self.add_message(text)
        if tokens is not None:
            usage = f"{tokens} tokens"
            if isinstance(cost, (int, float)):
                usage += f" · estimated USD {cost:.6f}"
            self.usage.setText(usage)
            self.usage.show()
        if calls:
            self.propose(calls)

    def propose(self, calls):
        if self.context() != self.origin:
            self.add_message("The target changed. Send the request again.")
            return
        try:
            ids = [c["command"] for c in calls]
            if any(cid not in EDITS | APPROVAL or cid not in self.window.commands for cid in ids):
                raise ValueError
            for cid, call in zip(ids, calls):
                if cid == "graph.set_range":
                    if set(call) != {"command", "axis", "minimum", "maximum"} or call["axis"] not in ("x", "y"):
                        raise ValueError
                elif set(call) != {"command"}:
                    raise ValueError
        except (KeyError, TypeError, ValueError):
            self.add_message("Invalid command request.")
            return
        if any(cid in APPROVAL for cid in ids):
            if len(ids) != 1:
                self.add_message("Request this action separately for approval.")
                return
            self.pending = calls
            command = self.window.commands.get(ids[0])
            detail = command.tip
            if command.id == "tree.delete":
                detail = "Delete " + ", ".join(summary(self.window, False)["tree_selection"])
            elif command.id == "file.save" and self.window.project_path:
                detail = "Save " + self.window.project_path.name
            self.approval_text.setText(detail or command.text)
            self.refresh()
        else:
            self.execute(calls)

    def approve(self):
        calls, self.pending = self.pending, None
        self.refresh()
        if calls and self.context() == self.origin:
            self.execute(calls)
        elif calls:
            self.add_message("The target changed. Send the request again.")

    def decline(self):
        self.pending = None
        self.add_message("Cancelled.")
        self.refresh()

    def execute(self, calls):
        failures = Counter()
        stack = self.window.undo_stack
        grouped = all(c["command"] in EDITS for c in calls)
        if grouped:
            stack.beginMacro("Assistant request")
        try:
            for call in calls:
                command = self.window.commands.get(call["command"])
                if failures[command.id] >= 3:
                    continue
                try:
                    if not command.is_enabled():
                        raise ValueError
                    kwargs = {k: v for k, v in call.items() if k != "command"}
                    ok = command.run(**kwargs) is not False
                except (TypeError, ValueError, RuntimeError, OverflowError):
                    ok = False
                if not ok:
                    failures[command.id] += 1
                self.add_message(command.text + (" ✓" if ok else " — failed or cancelled"))
        finally:
            if grouped:
                stack.endMacro()


def install(window):
    panel = window._assistant
    panel._hint.hide()
    chat = Assistant(window)
    panel.content = chat
    panel.body.addWidget(chat, 1)
    chat.setVisible(not panel.collapsed)
    settings = window.commands.get("file.settings")
    settings.run, settings.enabled = chat.show_settings, True

    def graph_range(axis=None, minimum=None, maximum=None):
        editor = _graph_editor(window)
        if axis is None:
            editor.select(("axis", "y"))
            return
        if not valid_range((minimum, maximum), editor.scene.axes[axis].scale):
            raise ValueError("Invalid axis range")
        editor.set_ranges({axis: (float(minimum), float(maximum))})

    window.commands.register(Command("graph.set_range", "Set axis range", run=graph_range,
                                     enabled=lambda: _graph_editor(window) is not None))
    window.commands.register(Command("graph.export", "Export graph", run=lambda: _graph_editor(window).export_dialog(),
                                     enabled=lambda: _graph_editor(window) is not None))
    window.commands.refresh()
