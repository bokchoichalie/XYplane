import asyncio
import json
import os
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from types import SimpleNamespace
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from PySide6.QtCore import QItemSelection, QItemSelectionModel, QSettings, Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton

from xyplane import assistant_provider as api, mcp_address, prefs as xyplane_prefs, xypfile
from xyplane.model import Book, Column, Graph, Project, Sheet
from xyplane.ui import analysis, assistant, board, graph, mainwindow, sheet
from xyplane.ui.assistant_mcp import MCPSettings
from xyplane.ui.mainwindow import MainWindow


class FakeCredentials:
    """In-memory stand-in for xyplane.credentials; the real Credential Manager is never touched."""

    def __init__(self):
        self.store = {}
        self.usable = True

    def available(self):
        return self.usable

    def save(self, provider, url, key):
        if self.usable:
            self.store[provider] = (url, key)
        return self.usable

    def load(self, provider, url):
        saved = self.store.get(provider)
        return saved[1] if self.usable and saved and saved[0] == url else ""

    def forget(self, provider):
        self.store.pop(provider, None)
        return self.usable


@pytest.fixture
def vault(monkeypatch):
    fake = FakeCredentials()
    for name in ("available", "save", "load", "forget"):
        monkeypatch.setattr(assistant.credentials, name, getattr(fake, name))
    return fake


@pytest.fixture
def chat(tmp_path, monkeypatch, vault):
    app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "assistant.ini"), QSettings.IniFormat)
    monkeypatch.setattr(assistant, "QSettings", lambda *_: prefs)
    # Keep the tests away from the real address file and the real autostart preference.
    monkeypatch.setattr(mcp_address, "address_path", lambda: tmp_path / "mcp.json")
    app_prefs = QSettings(str(tmp_path / "app.ini"), QSettings.IniFormat)
    monkeypatch.setattr(xyplane_prefs, "app_settings", lambda: app_prefs)
    window = MainWindow()
    sheet.install(window)
    graph.install(window)
    analysis.install(window)
    assistant.install(window)
    window.show()
    window._assistant.set_collapsed(False)
    yield window._assistant.content
    window.setWindowModified(False)
    window.close()
    app.processEvents()


def test_session_keys_are_masked_isolated_and_omitted_from_files(chat, tmp_path):
    chat.configure("OpenAI compatible", "model", "https://example.org/v1", "session-secret", True)
    chat.show_settings()
    dialog = chat.popover
    assert dialog.key.echoMode() == QLineEdit.Password and dialog.key.text() == "session-secret"
    dialog.provider.setCurrentIndex(dialog.provider.findData("Google"))
    assert not dialog.key.text()
    dialog.provider.setCurrentIndex(dialog.provider.findData("Local"))
    assert not dialog.key_row.isVisible() and not dialog.key.text()
    dialog.keyPressEvent(QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Escape, Qt.NoModifier))
    assert chat.popover is None and chat.provider == "OpenAI compatible"
    path = tmp_path / "project.xyp"
    assert chat.window.save_project(path)
    assert xypfile.load(path).root.name == "Project"
    with ZipFile(path) as archive:
        assert all(b"session-secret" not in archive.read(name) for name in archive.namelist())
    chat.prefs.sync()
    assert all("session-secret" not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())
    chat.shutdown()
    assert not chat.keys and not chat.send.isEnabled()


def test_reply_after_a_user_message_is_not_right_aligned(chat):
    chat.add_message("question", user=True)
    chat.add_message("answer")
    chat.add_message("second answer")
    QApplication.processEvents()
    assert [kind for kind, _widget, _label in chat.log.items] == ["user", "reply", "reply"]
    (_, bubble, _), (_, reply, _), (_, last, _) = chat.log.items
    margin = chat.log.widget().layout().contentsMargins().left()
    assert reply.geometry().left() == last.geometry().left() == margin
    assert bubble.geometry().left() > reply.geometry().left()
    assert bubble.geometry().right() > chat.log.widget().width() // 2


def test_settings_popover_applies_on_close_and_leaves_the_chat_alone_when_unchanged(chat, vault):
    chat.add_message("kept")
    chat.show_settings()
    popover = chat.popover
    assert popover.isVisible() and popover.isWindow() and popover.provider.count() == 4
    assert popover.provider.itemText(0) == "Anthropic (Claude)" and popover.provider.itemData(3) == "Local"
    assert popover.key_note.text() == assistant.STORED_NOTE
    chat.show_settings()  # the gear closes an open popover
    assert chat.popover is None and "kept" in chat.log.toPlainText()
    chat.show_settings()
    chat.popover.provider.setCurrentIndex(chat.popover.provider.findData("Google"))
    chat.popover.close()
    assert "Settings not saved" in chat.log.toPlainText() and chat.provider == "Anthropic"


def test_key_is_remembered_in_the_credential_manager_and_forgotten(chat, vault):
    url = chat.profile("Anthropic")[1]
    chat.show_settings()
    assert chat.popover.remember.isChecked()
    chat.popover.key.setText("session-secret")
    chat.popover.close()
    assert chat.popover is None and vault.store == {"Anthropic": (url, "session-secret")}
    assert chat.composer.isVisible() and "session-secret" not in chat.log.toPlainText()
    chat.prefs.sync()
    assert all("session-secret" not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())

    chat.keys.clear()
    chat.restore_key()
    assert chat.keys == {("Anthropic", url): "session-secret"}
    chat.show_settings()
    assert chat.popover.key.text() == "session-secret"
    chat.popover.forget_button.click()
    assert not vault.store and not chat.keys and not chat.composer.isVisible()
    assert chat.popover.key.text() == ""
    chat.popover.close()
    assert not vault.store and not chat.keys


def test_a_stored_key_is_not_used_for_another_base_url(chat, vault):
    chat.configure("OpenAI compatible", "model", "https://a.example/v1", "secret-a", False, True)
    assert chat.key_for("OpenAI compatible", "https://a.example/v1") == "secret-a"
    assert chat.key_for("OpenAI compatible", "https://b.example/v1") == ""
    chat.show_settings()
    chat.popover.provider.setCurrentIndex(chat.popover.provider.findData("OpenAI compatible"))
    chat.popover.url.setText("https://b.example/v1")
    chat.popover.url.textEdited.emit("https://b.example/v1")
    assert chat.popover.key.text() == ""
    chat.popover.close()
    assert chat.profile("OpenAI compatible")[1] == "https://a.example/v1"


def test_remember_off_removes_the_stored_key(chat, vault):
    chat.configure("Google", "model", "", "secret", False, True)
    assert vault.store
    chat.show_settings()
    chat.popover.provider.setCurrentIndex(chat.popover.provider.findData("Google"))
    assert chat.popover.key.text() == "secret"
    chat.popover.remember.setChecked(False)
    assert chat.popover.key_note.text() == assistant.SESSION_NOTE
    chat.popover.close()
    assert not vault.store and not chat.remember and chat.keys[("Google", "")] == "secret"


def test_without_a_credential_manager_the_key_stays_in_the_session(chat, vault):
    vault.usable = False
    chat.show_settings()
    assert chat.popover.key_note.text() == assistant.UNAVAILABLE_NOTE
    chat.popover.key.setText("session-secret")
    chat.popover.close()
    assert not vault.store and chat.keys[("Anthropic", "")] == "session-secret"
    assert chat.key_store_failed and chat.composer.isVisible()
    assert "could not be used" in chat.log.toPlainText() and "session-secret" not in chat.log.toPlainText()
    chat.prefs.sync()
    assert all("session-secret" not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())


def test_project_summary_requires_explicit_values(chat):
    book = chat.window.new_item("book")
    book.sheets[0].columns = [Column("Sample", ["private-cell"]), Column("Signal", [float("nan")])]
    assert "private-cell" not in json.dumps(assistant.summary(chat.window, False))
    full = assistant.summary(chat.window, True)
    assert "private-cell" in json.dumps(full, allow_nan=False)
    assert full["sheet"] == book.sheets[0].name


def items(window):
    # Items do not lie right under the project: the first item of an empty project makes Folder 1 for them.
    return window.project.root.children[0].children


def _select_fit_columns(chat):
    book = Book("Measurements", [Sheet("Sheet1", [Column("Time", [1, 2, 3, 4], role="X"),
                                                   Column("Signal", [3, 5, 7, 9]), Column("Other", [8, 7, 6, 5])])])
    chat.window.push_add_nodes([book], "Add measurements")
    editor = chat.window.open_item(book)
    model = editor.view.model()
    selection = editor.view.selectionModel()
    selection.select(QItemSelection(model.index(4, 0), model.index(4, 1)), QItemSelectionModel.ClearAndSelect)
    return book, editor


def test_local_scatter_and_linear_fit_use_one_undo_and_persist(chat, monkeypatch, tmp_path):
    window = chat.window
    book, _ = _select_fit_columns(chat)
    chat.configure("Local", "model", "http://127.0.0.1/v1", "", False)

    def post(provider, url, headers, body):
        project = json.loads(body["messages"][-1]["content"])["project"]
        assert project["selected_columns"] == ["Time", "Signal"]
        assert all("values" not in c for b in project["books"] for s in b["sheets"] for c in s["columns"])
        names = {tool["function"]["name"] for tool in body["tools"]}
        assert names == {"create_scatter_with_linear_fit"}
        calls = [{"function": {"name": "create_scatter_with_linear_fit", "arguments": "{}"}}]
        return {"choices": [{"message": {"tool_calls": calls}}]}

    monkeypatch.setattr(api, "_post", post)
    before = window.undo_stack.index()
    chat.input.setPlainText("선택한 열로 산점도를 만들고 선형 피팅을 해줘.")
    chat.submit()
    for _ in range(100):
        QTest.qWait(10)
        if chat.job is None:
            break
    plotted, result = (n for n in items(window) if isinstance(n, Graph))
    (data,) = plotted.settings["series"]
    assert (data["kind"], data["x"], data["y"]) == ("scatter", "Time", "Signal")
    assert result.settings["series"][0] == data
    curve = result.settings["series"][1]
    assert curve["y"] == "Signal_Fit"
    parameters = {c.name: c.values.tolist() for c in book.sheets[-1].columns}
    assert parameters["Value"][parameters["Parameter"].index("Slope")] == pytest.approx(2)
    assert window.undo_stack.index() == before + 1
    assert window.current_editor().sheet is book.sheets[-1]
    result_sheet_id = book.sheets[-1].id
    window.undo_stack.undo()
    assert plotted not in items(window) and result not in items(window) and len(book.sheets) == 1
    window.undo_stack.redo()
    path = tmp_path / "scatter-fit.xyp"
    assert window.save_project(path) and window.open_project(path)
    saved_book, saved_graph, saved_result = items(window)
    assert saved_book.sheets[-1].id == result_sheet_id
    assert saved_result.settings["series"][1]["y_id"] == curve["y_id"]


@pytest.mark.parametrize("question,calls", [
    ("변형률 0.05~0.15에서 탄성계수를 구해줘",
     [{"command": "analysis.elastic_modulus", "minimum": 0.05, "maximum": 0.15}]),
    ("탄성계수 구해줘", [{"command": "analysis.elastic_modulus"}]),
    ("Find the 0.2% offset yield strength using 0.05 to 0.15",
     [{"command": "analysis.offset_yield", "minimum": 0.05, "maximum": 0.15}]),
    ("인장강도 알려줘", [{"command": "analysis.tensile_strength"}]),
    ("Compute the toughness", [{"command": "analysis.toughness"}]),
])
def test_materials_requests_route_to_their_commands(question, calls):
    project = {"books": [], "graphs": [], "graph": None}
    assert assistant.route_request(question, project) == (calls, "", [])


def _select_stress_strain(chat):
    book = Book("Tensile", [Sheet("Sheet1", [
        Column("Strain", [0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50], role="X", unit="%"),
        Column("Stress", [0.0, 100.0, 200.0, 300.0, 380.0, 420.0, 450.0], unit="MPa")])])
    chat.window.push_add_nodes([book], "Add test")
    editor = chat.window.open_item(book)
    model = editor.view.model()
    editor.view.selectionModel().select(QItemSelection(model.index(4, 0), model.index(4, 1)),
                                        QItemSelectionModel.ClearAndSelect)
    return book


def _result(book, name):
    sheet = book.sheets[-1]
    items = list(next(c for c in sheet.columns if c.name == "Item").values)
    return float(next(c for c in sheet.columns if c.name == "Value").values[items.index(name)])


def test_local_elastic_modulus_with_a_range_applies_in_one_undo(chat, monkeypatch):
    window = chat.window
    book = _select_stress_strain(chat)
    chat.configure("Local", "model", "http://127.0.0.1/v1", "", False)

    def post(provider, url, headers, body):
        names = {tool["function"]["name"] for tool in body["tools"]}
        assert names == {"elastic_modulus", "elastic_modulus_in_x_range"}
        calls = [{"function": {"name": "elastic_modulus_in_x_range",
                               "arguments": json.dumps({"minimum": 0.05, "maximum": 0.15})}}]
        return {"choices": [{"message": {"tool_calls": calls}}]}

    monkeypatch.setattr(api, "_post", post)
    before = window.undo_stack.index()
    chat.input.setPlainText("변형률 0.05~0.15에서 탄성계수를 구해줘")
    chat.submit()
    for _ in range(100):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert book.sheets[-1].name == "Modulus1" and _result(book, "Modulus (GPa)") == pytest.approx(200.0)
    assert window.undo_stack.index() == before + 1
    window.undo_stack.undo()
    assert len(book.sheets) == 1


def test_materials_without_a_range_open_the_form_and_whole_curve_results_apply(chat):
    window = chat.window
    book = _select_stress_strain(chat)
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.elastic_modulus"}])["status"] == "completed"
    assert len(book.sheets) == 1 and window.analysis_panel.record()["op"] == "materials.modulus"
    assert "drag across the graph" in chat.log.toPlainText()
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.offset_yield", "minimum": 0.15, "maximum": 0.05}])["status"] == \
        "invalid_commands"
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.offset_yield", "minimum": 0.4, "maximum": 0.5}])["status"] == "failed"
    assert "fewer than 2" in chat.log.toPlainText() and len(book.sheets) == 1
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.tensile_strength"}])["status"] == "completed"
    assert _result(book, "Tensile Strength (MPa)") == pytest.approx(450.0)


def test_sheet_fit_applies_and_changed_selection_invalidates_scatter(chat):
    window = chat.window
    book, editor = _select_fit_columns(chat)
    chat.origin = chat.context()
    selection = editor.view.selectionModel()
    selection.clearSelection()
    assert chat.propose([{"command": "plot.scatter"}])["status"] == "target_changed"
    chat.origin = chat.context()
    assert chat.propose([{"command": "plot.scatter"}])["status"] == "failed"
    selection.select(editor.view.model().index(4, 1), QItemSelectionModel.ClearAndSelect)
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.apply_linear_fit"}])["status"] == "completed"
    assert len(items(window)) == 1 and book.sheets[-1].name == "FitLin1"
    window.undo_stack.undo()
    assert len(book.sheets) == 1


@pytest.mark.parametrize("question,notice", [
    ("스무딩해줘", "Smoothing"), ("Apply smoothing to this curve", "Smoothing"),
    ("7점 이동평균으로 평활화해줘", "Smoothing"),
    ("이 곡선의 기울기만 알려줘", "Fit options"),
    ("인장강도를 0.1~0.3에서 구해줘", "Give one X range"),
    ("탄성계수와 인성을 구해줘", "separate requests"),
    ("압력을 0~100으로 바꿔줘", "Which axis"),
    ("센서 출력을 그래프로 만들어줘", "can’t execute"),
    ("선택한 그래프 삭제하지 말아줘", "can’t execute"),
    ("다른 시트의 습도 열로 산점도 그려줘", "Select the intended columns"),
])
def test_unsupported_requests_stop_before_requesting_a_tool(chat, monkeypatch, question, notice):
    window = chat.window
    window.new_item("graph")
    chat.configure("Local", "model", "http://127.0.0.1/v1", "", False)
    requests = []
    monkeypatch.setattr(api, "request", lambda *args: requests.append(args))
    before = window.undo_stack.index()
    chat.input.setPlainText(question)
    chat.submit()
    assert chat.job is None and not requests
    assert notice in chat.log.toPlainText()
    assert not chat.pending and window.undo_stack.index() == before


def test_ambiguous_column_names_use_qualified_choices_and_scope(chat):
    window = chat.window
    book_a = Book("실험 A", [Sheet("측정", [Column("시간", [1, 2], role="X"), Column("온도", [12, 14])])])
    book_b = Book("실험 B", [Sheet("측정", [Column("시간", [1, 2], role="X"), Column("온도", [20, 21])])])
    window.push_add_nodes([book_a, book_b], "Add measurements")
    window.open_item(book_a)
    chat.configure("Local", "model", "http://127.0.0.1/v1", "", False)
    initial = window.undo_stack.index()
    chat.input.setPlainText("온도가 시간 따라 어떻게 달라지는지 산점도로 보여줘.")
    chat.submit()
    assert "Which column or worksheet did you mean?" in chat.log.toPlainText()
    assert "실험 A / 측정 (시간, 온도)" in chat.log.toPlainText()
    assert "실험 B / 측정 (시간, 온도)" in chat.log.toPlainText()
    chat.input.setPlainText("두 번째면 돼.")
    chat.submit()
    assert "You chose option 2: 실험 B" in chat.log.toPlainText()
    chat.input.setPlainText("현재 시트의 시간과 온도로 산점도를 그려줘.")
    chat.submit()
    assert chat.column_choices is None and window.undo_stack.index() == initial
    chat.input.setPlainText("온도가 시간 따라 어떻게 달라지는지 산점도로 보여줘.")
    chat.submit()
    window.open_item(book_b)
    chat.input.setPlainText("아까 그 두 번째 열로 해줘.")
    chat.submit()
    assert "The target changed" in chat.log.toPlainText()
    assert chat.column_choices is None and window.undo_stack.index() == initial


@pytest.mark.parametrize("calls", [
    [{"command": "graph.set_range", "axis": axis, "minimum": 1, "maximum": 9} for axis in ("x", "y")],
    [{"command": "graph.set_range", "axis": "x", "minimum": 1, "maximum": 10}],
    [{"command": "file.save"}],
])
def test_rejects_model_changes_to_unrequested_axes_or_values(chat, monkeypatch, calls):
    window = chat.window
    node = window.new_item("graph")
    chat.configure("Local", "model", "http://127.0.0.1/v1", "", False)

    def answer(_provider, _model, _url, _key, _prompt, commands):
        assert commands == ["graph.set_range"]
        return "Done", calls, 15, None

    monkeypatch.setattr(api, "request", answer)
    before = window.undo_stack.index()
    chat.input.setPlainText("X축을 1부터 9까지 맞춰줘.")
    chat.submit()
    for _ in range(100):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert "did not match" in chat.log.toPlainText() and "Done" not in chat.log.toPlainText()
    assert (node.settings.get("layers") or [{}])[0].get("x_range") is None
    assert not chat.pending and window.undo_stack.index() == before


@pytest.mark.parametrize("location", ["detached", "overview"])
def test_linear_fit_requires_a_series_on_multi_series_graph(chat, location):
    window = chat.window
    board.install(window)
    book, _ = _select_fit_columns(chat)
    plotted = graph.create_graph(window, book, book.sheets[0], book.sheets[0].columns, "scatter")
    if location == "detached":
        window.detach_tab(window.current_editor())
    else:
        window.set_overview(True)
        window.current_editor().select([plotted.id])
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.apply_linear_fit"}])["status"] == "failed"
    graph._graph_editor(window).select(("series", 1))
    chat.origin = chat.context()
    assert chat.propose([{"command": "analysis.apply_linear_fit"}])["status"] == "completed"
    result = analysis.result_graph(window.project, plotted.settings["analyses"][0])
    assert len(book.sheets) == 2 and result.settings["series"][-1]["y"] == "Other_Fit"
    assert len(plotted.settings["series"]) == 2
    window.commands.action("edit.undo").trigger()
    assert len(book.sheets) == 1 and result not in items(window)
    window.commands.action("edit.redo").trigger()
    assert len(book.sheets) == 2 and result.settings["series"][-1]["y"] == "Other_Fit"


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
    chat.input.setPlainText("Set both ranges from 0 to 8")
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


def test_approval_rechecks_context_and_disappears_on_another_project(chat):
    window = chat.window
    first = window.new_item("book")
    chat.origin = chat.context()
    chat.propose([{"command": "tree.delete"}])
    assert chat.pending and first in items(window)
    window.new_item("graph")
    chat.approve()
    assert len(items(window)) == 2
    chat.origin = chat.context()
    chat.propose([{"command": "tree.delete"}])
    chat.approve()
    assert items(window) == [first]
    chat.origin = chat.context()
    chat.propose([{"command": "file.save"}])
    window.setWindowModified(False)
    window._set_project(Project(), None)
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
    assert not chat.card.isVisible() and node in items(window)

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


@pytest.fixture
def mcp(chat):
    settings = MCPSettings(chat)
    assert not chat.mcp and not settings.share_values.isChecked()
    settings.toggle.click()
    server = chat.mcp
    assert server.url.startswith("http://127.0.0.1:") and settings.url.text() == server.url
    assert settings.token.echoMode() == QLineEdit.Password
    headers = {"Authorization": f"Bearer {server.token}"}

    async def call(name, arguments):
        async with httpx.AsyncClient(headers=headers, trust_env=False, verify=False) as http:
            async with streamable_http_client(server.url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    if name is None:
                        return {tool.name for tool in (await session.list_tools()).tools}
                    response = await session.call_tool(name, arguments)
                    assert not response.isError, response.content
                    return response.structuredContent

    with ThreadPoolExecutor(max_workers=1) as worker:
        def request(name, **arguments):
            result = worker.submit(asyncio.run, call(name, arguments))
            deadline = monotonic() + 5
            while not result.done() and monotonic() < deadline:
                QApplication.processEvents()
                sleep(0.005)
            return result.result(timeout=1)

        yield server, settings, request
    chat.stop_mcp()
    server.worker.join(timeout=3)
    assert not server.worker.is_alive()


def test_mcp_address_file_follows_the_server(chat, mcp):
    server, settings, _ = mcp
    assert mcp_address.read_address() == {"url": server.url, "token": server.token, "pid": os.getpid()}
    chat.stop_mcp()
    assert mcp_address.read_address() is None
    assert not mcp_address.address_path().exists()


def test_mcp_server_leaves_the_address_of_another_live_window(chat, monkeypatch):
    path = mcp_address.address_path()
    other = {"url": "http://127.0.0.1:1/mcp", "token": "theirs", "pid": os.getpid() + 1}
    path.write_text(json.dumps(other), encoding="utf-8")
    monkeypatch.setattr(mcp_address, "_pid_alive", lambda pid: True)
    settings = MCPSettings(chat)
    settings.toggle.click()
    try:
        assert chat.mcp is not None
        assert json.loads(path.read_text(encoding="utf-8")) == other
        assert settings.status.text() == "Another XYplane window is serving MCP clients."
    finally:
        chat.stop_mcp()
    assert json.loads(path.read_text(encoding="utf-8")) == other
    # Once that window has ended, the next server publishes its own address.
    monkeypatch.setattr(mcp_address, "_pid_alive", lambda pid: pid == os.getpid())
    settings.toggle.click()
    try:
        assert mcp_address.read_address()["url"] == chat.mcp.url
        assert settings.status.text() == "Listening on this computer."
    finally:
        chat.stop_mcp()


def test_mcp_autostart_starts_the_server_once_enabled(chat):
    chat.autostart_mcp()
    assert chat.mcp is None
    xyplane_prefs.set_mcp_autostart(True)
    chat.autostart_mcp()
    try:
        assert chat.mcp is not None
        assert mcp_address.read_address()["url"] == chat.mcp.url
        server = chat.mcp
        chat.autostart_mcp()
        assert chat.mcp is server
    finally:
        chat.stop_mcp()


def test_mcp_authentication_and_data_opt_in(chat, mcp, tmp_path):
    server, settings, request = mcp
    with httpx.Client(trust_env=False) as http:
        auth = {"Authorization": f"Bearer {server.token}"}
        assert http.get(server.url).status_code == 401
        assert http.get(server.url, headers={**auth, "Host": "untrusted.example"}).status_code == 403
        assert http.get(server.url, headers={**auth, "Origin": "https://untrusted.example"}).status_code == 403
    assert request(None) == {"list_commands", "project_summary", "run_commands", "approval_status"}
    commands = {c["command"]: c for c in request("list_commands")["commands"]}
    assert commands["file.save"]["requires_approval"]
    assert not commands["graph.set_range"]["enabled"]
    assert request("run_commands", commands=[{"command": "file.save", "path": "unexpected.xyp"}]) == {
        "status": "invalid_commands"}
    book = chat.window.new_item("book")
    book.sheets[0].columns = [Column("Sample", ["private-cell"])]
    assert "private-cell" not in json.dumps(request("project_summary"))
    settings.share_values.click()
    assert "private-cell" in json.dumps(request("project_summary"))
    path = tmp_path / "project.xyp"
    assert chat.window.save_project(path)
    with ZipFile(path) as archive:
        assert all(server.token.encode() not in archive.read(name) for name in archive.namelist())
    assert all(server.token not in str(chat.prefs.value(k)) for k in chat.prefs.allKeys())


def test_mcp_approval_uses_one_card_and_rechecks_target(chat, mcp, monkeypatch):
    server, settings, request = mcp
    window = chat.window
    node = window.new_item("book")
    commands = [{"command": "tree.delete"}]
    window._assistant.set_collapsed(True)
    pending = request("run_commands", commands=commands)
    assert pending["status"] == "approval_required" and chat.card.isVisible()
    assert request("approval_status", ticket=pending["ticket"]) == pending
    assert request("run_commands", commands=commands) == {"status": "busy"}
    chat.decline()
    assert request("approval_status", ticket=pending["ticket"]) == {"status": "cancelled"}
    assert node in items(window)

    pending = request("run_commands", commands=commands)
    other = window.new_item("graph")
    chat.approve()
    assert request("approval_status", ticket=pending["ticket"]) == {"status": "target_changed"}
    assert items(window) == [node, other]

    window._tree.clearSelection()
    window._tree_items[other.id].setSelected(True)
    pending = request("run_commands", commands=commands)
    chat.approve()
    assert request("approval_status", ticket=pending["ticket"])["status"] == "completed"
    assert items(window) == [node]
    window.undo_stack.undo()
    assert items(window) == [node, other]

    pending = request("run_commands", commands=[{"command": "file.new"}])
    with monkeypatch.context() as patch:
        patch.setattr(mainwindow.QProcess, "startDetached", lambda *a: (False, 0))
        patch.setattr(window, "show_error", lambda *a: None)
        chat.approve()
    assert request("approval_status", ticket=pending["ticket"])["status"] == "failed"
    assert items(window) == [node, other]

    pending = request("run_commands", commands=[{"command": "file.save"}])
    window.setWindowModified(False)
    window._set_project(Project(), None)
    assert request("approval_status", ticket=pending["ticket"]) == {"status": "cancelled"}
    pending = request("run_commands", commands=[{"command": "file.save"}])
    settings.toggle.click()
    assert not chat.mcp and not chat.pending
    assert server.approvals[pending["ticket"]] == {"status": "cancelled"}
    settings.toggle.click()
    assert chat.mcp.token != server.token
    chat.shutdown()


@pytest.mark.parametrize("location", ["detached", "overview"])
def test_mcp_graph_batch_round_trips_with_one_undo(chat, mcp, location, tmp_path):
    _, _, request = mcp
    window = chat.window
    board.install(window)
    node = window.new_item("graph")
    if location == "detached":
        window.detach_tab(window.current_editor())
    else:
        window.set_overview(True)
        window.current_editor().select([node.id])
    assert request("project_summary")["graph"] == node.name
    before = window.undo_stack.index()
    commands = [{"command": "graph.set_range", "axis": axis, "minimum": 0, "maximum": 8}
                for axis in ("x", "y")]
    assert request("run_commands", commands=commands)["status"] == "completed"
    assert window.undo_stack.index() == before + 1
    assert node.settings["layers"][0]["y_range"] == [0, 8]
    window.commands.action("edit.undo").trigger()
    assert "y_range" not in (node.settings.get("layers") or [{}])[0]
    bad = {**commands[0], "maximum": -1}
    result = request("run_commands", commands=[bad] * 4)
    assert [step["status"] for step in result["results"]] == ["failed", "failed", "failed", "skipped"]
    assert window.undo_stack.index() == before and window.undo_stack.canRedo()
    window.commands.action("edit.redo").trigger()
    assert node.settings["layers"][0]["x_range"] == [0, 8]

    path = tmp_path / "project.xyp"
    assert window.save_project(path)
    assert window.open_project(path)
    saved = items(window)[0]
    assert saved.settings["layers"][0]["y_range"] == [0, 8]
    assert request("project_summary")["graphs"] == [saved.name]


@pytest.mark.parametrize("provider", ["Anthropic", "Google", "OpenAI compatible"])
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
            assert headers["Authorization"] == "Bearer secret"
            return {"choices": [{"message": {"tool_calls": [{"function": {"name": "run_command",
                                                                          "arguments": json.dumps(args)}}]}}],
                    "usage": {"total_tokens": 5}}
        monkeypatch.setattr(api, "_post", post)
    assert api.request(provider, "model", "https://example.org", "secret", "message", ["file.new_book"])[1:3] == ([args], 5)


@pytest.mark.parametrize("location", ["detached", "overview"])
def test_local_tools_use_registry_and_group_axis_edits(chat, monkeypatch, location, tmp_path):
    window = chat.window
    board.install(window)
    node = window.new_item("graph")
    if location == "detached":
        window.detach_tab(window.current_editor())
    else:
        window.set_overview(True)
        window.current_editor().select([node.id])
    chat.configure("Local", "model", "http://127.0.0.1:18081/v1", "", False)

    def post(provider, url, headers, body):
        assert provider == "Local" and url.endswith("/v1/chat/completions") and not headers
        tools = {tool["function"]["name"]: tool["function"] for tool in body["tools"]}
        assert set(api.LOCAL_TOOLS) == assistant.EDITS | assistant.APPROVAL
        assert tools["set_axis_range"]["parameters"]["required"] == ["axis", "minimum", "maximum"]
        assert set(tools) == {"set_axis_range", "set_both_axis_ranges"}
        assert tools["set_both_axis_ranges"]["parameters"]["required"] == [
            "x_minimum", "x_maximum", "y_minimum", "y_maximum"]
        calls = [{"function": {"name": "set_both_axis_ranges", "arguments": json.dumps({
            "x_minimum": 0, "x_maximum": 8, "y_minimum": 1, "y_maximum": 9})}}]
        return {"choices": [{"message": {"tool_calls": calls}}], "usage": {"total_tokens": 23}}

    monkeypatch.setattr(api, "_post", post)
    before = window.undo_stack.index()
    chat.input.setPlainText("가로는 0부터 8, 세로는 1부터 9까지 맞춰줘.")
    chat.submit()
    for _ in range(100):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert chat.usage.text() == "23 tokens"
    assert window.undo_stack.index() == before + 1
    assert node.settings["layers"][0]["y_range"] == [1, 9]
    window.commands.action("edit.undo").trigger()
    assert "y_range" not in (node.settings.get("layers") or [{}])[0]
    window.commands.action("edit.redo").trigger()
    assert node.settings["layers"][0]["x_range"] == [0, 8]
    path = tmp_path / "local.xyp"
    assert window.save_project(path) and window.open_project(path)
    assert items(window)[0].settings["layers"][0]["y_range"] == [1, 9]


@pytest.mark.parametrize("name,args,commands", [
    ("set_axis_range", {"axis": "x", "minimum": 0}, ["graph.set_range"]),
    ("set_both_axis_ranges", {"x_minimum": 0, "x_maximum": 8, "y_minimum": 1}, ["graph.set_range"]),
    ("create_workbook", {"command": "tree.delete"}, ["file.new_book"]),
    ("delete_selected_items", {}, ["file.new_book"]),
])
def test_local_rejects_invalid_or_unavailable_tool_calls(monkeypatch, name, args, commands):
    calls = [{"function": {"name": name, "arguments": json.dumps(args)}}]
    monkeypatch.setattr(api, "_post", lambda *args: {"choices": [{"message": {"tool_calls": calls}}]})
    with pytest.raises(ValueError, match="Invalid command request"):
        api.request("Local", "model", "http://127.0.0.1/v1", "", "message", commands)


@pytest.mark.parametrize("url", ["https://example.org", "http://user@127.0.0.1", "file:///tmp/server"])
def test_local_rejects_nonlocal_or_credential_bearing_endpoints(url):
    with pytest.raises(ValueError):
        api.check_url("Local", url)
