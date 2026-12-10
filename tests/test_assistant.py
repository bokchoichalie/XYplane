import json
import os
from types import SimpleNamespace
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from xyplane import assistant_provider as api, xypfile
from xyplane.model import Column
from xyplane.ui import assistant, graph, sheet
from xyplane.ui.mainwindow import MainWindow


@pytest.fixture
def chat(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "assistant.ini"), QSettings.IniFormat)
    monkeypatch.setattr(assistant, "QSettings", lambda *_: prefs)
    window = MainWindow()
    sheet.install(window)
    graph.install(window)
    assistant.install(window)
    window.show()
    window._assistant.set_collapsed(False)
    yield window._assistant.content
    window.setWindowModified(False)
    window.close()
    app.processEvents()


def test_session_keys_are_masked_isolated_and_omitted_from_files(chat, tmp_path):
    chat.configure("OpenAI compatible", "model", "https://example.org/v1", "session-secret", True)
    dialog = assistant.Settings(chat)
    assert dialog.key.echoMode() == QLineEdit.Password and dialog.key.text() == "session-secret"
    dialog.provider.setCurrentText("Google")
    assert not dialog.key.text()
    dialog.provider.setCurrentText("Local")
    assert not dialog.key.isEnabled() and not dialog.key.text()
    dialog.reject()
    path = tmp_path / "project.xyp"
    assert chat.window.save_project(path)
    assert xypfile.load(path).root.name == "Project"
    with ZipFile(path) as archive:
        assert all(b"session-secret" not in archive.read(name) for name in archive.namelist())
    chat.prefs.sync()
    assert all("session-secret" not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())
    chat.shutdown()
    assert not chat.keys and not chat.send.isEnabled()


def test_project_summary_requires_explicit_values(chat):
    book = chat.window.new_item("book")
    book.sheets[0].columns = [Column("Sample", ["private-cell"]), Column("Signal", [float("nan")])]
    assert "private-cell" not in json.dumps(assistant.summary(chat.window, False))
    full = assistant.summary(chat.window, True)
    assert "private-cell" in json.dumps(full, allow_nan=False)
    assert full["sheet"] == book.sheets[0].name


def test_async_request_runs_detached_graph_edits_in_one_undo(chat, monkeypatch):
    window = chat.window
    node = window.new_item("graph")
    window.detach_tab(window.current_editor())
    chat.configure("Local", "local-model", "http://127.0.0.1/v1", "", False)
    def answer(provider, model, url, key, prompt, commands):
        assert json.loads(prompt)["project"]["graph"] == node.name and not key
        assert "graph.set_range" in commands
        return "Set ranges.", [{"command": "graph.set_range", "axis": axis, "minimum": 0, "maximum": 8}
                               for axis in ("x", "y")], 23, None
    monkeypatch.setattr(api, "request", answer)
    count = window.undo_stack.count()
    chat.input.setPlainText("Set both ranges")
    chat.submit()
    for _ in range(100):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert chat.usage.text() == "23 tokens" and chat.usage.isVisible()
    assert window.undo_stack.count() == count + 1
    assert node.settings["layers"][0]["y_range"] == [0, 8]
    window.undo_stack.undo()
    assert "y_range" not in (node.settings.get("layers") or [{}])[0]
    window.undo_stack.redo()
    assert node.settings["layers"][0]["x_range"] == [0, 8]


def test_approval_rechecks_context_and_disappears_on_new_project(chat):
    window = chat.window
    first = window.new_item("book")
    chat.origin = chat.context()
    chat.propose([{"command": "tree.delete"}])
    assert chat.pending and first in window.project.root.children
    window.new_item("graph")
    chat.approve()
    assert len(window.project.root.children) == 2
    chat.origin = chat.context()
    chat.propose([{"command": "tree.delete"}])
    chat.approve()
    assert window.project.root.children == [first]
    chat.origin = chat.context()
    chat.propose([{"command": "file.save"}])
    window.setWindowModified(False)
    window.new_project()
    assert chat.pending is None and not chat.history


def test_assistant_content_matches_panel_layout(chat):
    assert chat.setup.isVisible() and not chat.composer.isVisible()
    chat.configure("Local", "test-model", "http://127.0.0.1/v1", "", False)
    QApplication.processEvents()
    assert not chat.setup.isVisible() and chat.composer.isVisible()
    assert chat.model_label.toolTip() == "Local · test-model"
    assert chat.input.geometry().right() < chat.send.geometry().left()
    assert chat.input.geometry().bottom() == chat.send.geometry().bottom()
    seen = []
    chat.input.submitted.connect(lambda: seen.append(chat.input.toPlainText()))
    chat.input.setPlainText("first line")
    chat.input.moveCursor(QTextCursor.End)
    QTest.keyClick(chat.input, Qt.Key_Return, Qt.ShiftModifier)
    assert not seen and chat.input.toPlainText() == "first line\n"

    window = chat.window
    node = window.new_item("book")
    chat.origin = chat.context()
    chat.propose([{"command": "tree.delete"}])
    assert chat.card.isVisible() and chat.approval_text.text() == f"Delete {node.name}"
    cancel = next(button for button in chat.card.findChildren(QPushButton) if button.text() == "Cancel")
    cancel.click()
    assert not chat.card.isVisible() and node in window.project.root.children

    chat.add_message("<b>literal</b>", user=True)
    assert "<b>literal</b>" in chat.log.toPlainText()


def test_unknown_tools_and_repeated_failures(chat, monkeypatch):
    chat.origin = chat.context()
    chat.propose([{"command": "unknown"}])
    assert "Invalid command" in chat.log.toPlainText()
    seen = []
    monkeypatch.setattr(chat.window.commands.get("file.new_book"), "run", lambda: seen.append(1) is not None)
    chat.propose([{"command": "file.new_book"}] * 5)
    assert len(seen) == 3


@pytest.mark.parametrize("provider", api.PROVIDERS)
def test_provider_tools_and_usage(monkeypatch, provider):
    args = {"command": "file.new_book"}
    if provider == "Anthropic":
        import anthropic
        class Client:
            def __init__(self, **kwargs):
                assert kwargs["api_key"] == "secret"
                self.messages = self

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

            def create(self, **kwargs):
                assert kwargs["tools"][0]["input_schema"]["required"] == ["command"]
                return SimpleNamespace(content=[SimpleNamespace(type="tool_use", name="run_command", input=args)],
                                       usage=SimpleNamespace(input_tokens=2, output_tokens=3))
        monkeypatch.setattr(anthropic, "Anthropic", Client)
    else:
        def post(name, url, headers, body):
            if provider == "Google":
                assert headers["x-goog-api-key"] == "secret" and body["tools"][0]["functionDeclarations"]
                return {"candidates": [{"content": {"parts": [{"functionCall": {"name": "run_command", "args": args}}]}}],
                        "usageMetadata": {"totalTokenCount": 5}}
            assert ("Authorization" in headers) == (provider != "Local")
            return {"choices": [{"message": {"tool_calls": [{"function": {"name": "run_command",
                                                                          "arguments": json.dumps(args)}}]}}],
                    "usage": {"total_tokens": 5}}
        monkeypatch.setattr(api, "_post", post)
    assert api.request(provider, "model", "https://example.org", "secret", "message", ["file.new_book"])[1:3] == ([args], 5)


@pytest.mark.parametrize("url", ["https://example.org", "http://user@127.0.0.1", "file:///tmp/server"])
def test_local_rejects_nonlocal_or_credential_bearing_endpoints(url):
    with pytest.raises(ValueError):
        api.check_url("Local", url)
