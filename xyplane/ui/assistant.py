"""Session-scoped Assistant settings, project context and command approval."""

import json
import math
from collections import Counter

from PySide6.QtCore import QObject, QRunnable, QSettings, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from xyplane import assistant_provider as api
from xyplane.model import Book, Graph
from xyplane.plot.scale import valid_range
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
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask about this project")
        self.send = QPushButton("Send")
        self.settings = QPushButton("Settings")
        self.card = QWidget()
        buttons = QHBoxLayout(self.card)
        buttons.setContentsMargins(0, 0, 0, 0)
        for label, callback in (("Approve", self.approve), ("Decline", self.decline)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        layout.addWidget(self.log)
        layout.addWidget(self.card)
        layout.addWidget(self.input)
        layout.addWidget(self.send)
        layout.addWidget(self.settings)
        self.card.hide()
        self.settings.clicked.connect(self.show_settings)
        self.input.returnPressed.connect(self.submit)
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
        dialog.exec()
        dialog.key.clear()
        dialog.deleteLater()

    def reset(self):
        self.pending = self.job = None
        self.history.clear()
        self.log.clear()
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
        self.log.setPlaceholderText("Ask about your project." if configured else "Configure a provider in Settings.")
        self.card.setVisible(self.pending is not None)
        self.input.setVisible(configured)
        self.send.setVisible(configured)
        self.send.setEnabled(configured and self.job is None and self.pending is None)

    def context(self):
        window = self.window
        editor = window.current_editor()
        graph = _graph_editor(window)
        return (window.project.root.id, window.project_path, id(editor), graph.graph.id if graph else None,
                getattr(editor, "sheet_index", None), window.undo_stack.index(), window.active_undo_stack.index(),
                tuple(i.data(0, Qt.UserRole).id for i in window._tree.selectedItems() if i.data(0, Qt.UserRole)))

    def submit(self):
        question = self.input.text().strip()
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
        self.log.appendPlainText("You: " + question)
        self.input.clear()
        self.refresh()
        QThreadPool.globalInstance().start(self.job)

    def receive(self, result):
        if self.job is None or self.sender() is not self.job.result:
            return
        self.job = None
        self.refresh()
        if isinstance(result, str):
            self.log.appendPlainText(result)
            return
        text, calls, tokens, cost = result
        self.history.append({"assistant": text})
        self.log.appendPlainText(text)
        if tokens is not None:
            usage = f"{tokens} tokens"
            if isinstance(cost, (int, float)):
                usage += f" · estimated USD {cost:.6f}"
            self.log.appendPlainText(usage)
        if calls:
            self.propose(calls)

    def propose(self, calls):
        if self.context() != self.origin:
            self.log.appendPlainText("The target changed. Send the request again.")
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
            self.log.appendPlainText("Invalid command request.")
            return
        if any(cid in APPROVAL for cid in ids):
            if len(ids) != 1:
                self.log.appendPlainText("Request this action separately for approval.")
                return
            self.pending = calls
            target = ", ".join(summary(self.window, False)["tree_selection"])
            self.log.appendPlainText(f"Approval required: {self.window.commands.get(ids[0]).text} ({target})")
            self.refresh()
        else:
            self.execute(calls)

    def approve(self):
        calls, self.pending = self.pending, None
        self.refresh()
        if calls and self.context() == self.origin:
            self.execute(calls)
        elif calls:
            self.log.appendPlainText("The target changed. Send the request again.")

    def decline(self):
        self.pending = None
        self.log.appendPlainText("Declined.")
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
                self.log.appendPlainText(command.text + (" ✓" if ok else " — failed or cancelled"))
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
