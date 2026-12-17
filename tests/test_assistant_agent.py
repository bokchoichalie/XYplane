"""The Anthropic Assistant: tool loop, tools, approval, Undo and the model switch. The Anthropic client is a fake;
no network and no Credential Manager."""

import copy
import json
import os
import threading
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import anthropic
import httpx
import numpy as np
import pytest
from PySide6.QtTest import QTest

from test_assistant import chat, vault  # noqa: F401  (fixtures)
from xyplane import assistant_agent as agent
from xyplane import assistant_provider as api
from xyplane.model import Book, Column, Graph, Sheet
from xyplane.ui import assistant, properties
from xyplane.ui.assistant_tools import Tools
from xyplane.ui.mainwindow import iter_nodes

SECRET = "sk-test-secret"


class Fake:
    """Stands in for anthropic.Anthropic. `script` holds the replies, `calls` the arguments of each request."""

    script = []
    calls = []
    client_kwargs = {}
    gate = None

    def __init__(self, **kwargs):
        Fake.client_kwargs = kwargs
        self.beta = SimpleNamespace(messages=self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def create(self, **kwargs):
        Fake.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        if Fake.gate is not None:
            Fake.gate.wait(5)
        reply = Fake.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def use(name, call_id="t1", **arguments):
    return SimpleNamespace(type="tool_use", id=call_id, name=name, input=arguments)


def say(text):
    return SimpleNamespace(type="text", text=text)


def reply(content, stop="tool_use", details=None):
    return SimpleNamespace(content=content, stop_reason=stop, stop_details=details,
                           usage=SimpleNamespace(input_tokens=3, output_tokens=2))


@pytest.fixture
def fake(monkeypatch):
    Fake.script, Fake.calls, Fake.gate = [], [], None
    monkeypatch.setattr(anthropic, "Anthropic", Fake)
    return Fake


@pytest.fixture
def project(chat):
    window = chat.window
    chat.configure("Anthropic", "claude-opus-5-5", "", SECRET, False)
    book = Book("Data", [Sheet("Sheet1", [Column("X", np.arange(5.0), role="X"), Column("Y", np.arange(5.0) ** 2)])])
    graphs = [Graph(f"G{n}", {"series": [{"y": "Y", "kind": "line", "style": {}}],
                              "layers": [{"x_range": [0, 5], "y_range": [0, 50]}]}) for n in (1, 2, 3)]
    graphs[0].settings.update({"text": {"tick_pt": 13.0}, "series": [{"y": "Y", "kind": "line",
                                                                      "style": {"color": "#112233"}}]})
    window.push_add_nodes([book, *graphs], "Add test items")
    properties.clipboard.clear()
    return SimpleNamespace(chat=chat, window=window, book=book, graphs=graphs)


def ask(chat, text="do it", wait_for=None):
    chat.input.setPlainText(text)
    chat.submit()
    for _ in range(600):
        QTest.qWait(10)
        if (chat.job is None) if wait_for is None else wait_for():
            return
    raise AssertionError("The request did not finish.")


def results(call):
    """The tool_result blocks of the last user message of a request."""
    return call["messages"][-1]["content"]


def test_example_request_copies_pastes_and_rescales_in_one_undo(project, fake):
    chat, window = project.chat, project.window
    g1, g2, g3 = project.graphs
    fake.script = [
        reply([use("list_items")]),
        reply([use("copy_format", source_graph_id=g1.id, scope="style")]),
        reply([use("paste_format", target_graph_ids=[g2.id, g3.id])]),
        reply([use("rescale", graph_ids=[g1.id, g2.id, g3.id], axes="both")]),
        reply([say("Done.")], "end_turn"),
    ]
    count = window.undo_stack.count()
    ask(chat, "Copy this format to all graphs and rescale")
    assert len(fake.calls) == 5
    for graph in (g2, g3):
        assert graph.settings["text"]["tick_pt"] == 13.0
        assert graph.settings["series"][0]["style"] == {"color": "#112233"}
    for graph in project.graphs:
        assert "x_range" not in graph.settings["layers"][0] and "y_range" not in graph.settings["layers"][0]
    ids = {i["name"]: i["id"] for i in json.loads(results(fake.calls[1])[0]["content"])["items"]}
    assert ids["G1"] == g1.id
    assert "Done." in chat.log.toPlainText() and chat.job is None and chat.group is None
    assert window.undo_stack.count() == count + 1
    window.undo_stack.undo()
    for graph in (g2, g3):
        assert "text" not in graph.settings and graph.settings["layers"][0]["x_range"] == [0, 5]
    assert g1.settings["layers"][0]["x_range"] == [0, 5]


def test_request_arguments_follow_the_api_rules(project, fake):
    fake.script = [reply([say("Hi")], "end_turn")]
    ask(project.chat)
    call = fake.calls[0]
    assert fake.client_kwargs["api_key"] == SECRET and "thinking" not in call
    assert call["tool_choice"] == {"type": "auto"} and call["output_config"] == {"effort": "medium"}
    assert call["max_tokens"] == 16000 and call["model"] == "claude-opus-5-5"
    assert call["betas"] == ["server-side-fallback-2026-07-01"] and call["fallbacks"] == "default"
    for tool in call["tools"]:
        schema = tool["input_schema"]
        assert tool["strict"] is True and schema["additionalProperties"] is False
        assert schema["required"] == list(schema["properties"])
    assert SECRET not in project.chat.log.toPlainText()


def test_requests_ask_for_the_prompt_cache(project, fake):
    fake.script = [reply([use("list_items")]), reply([say("Done.")], "end_turn")]
    ask(project.chat)
    assert all(call["cache_control"] == {"type": "ephemeral"} for call in fake.calls)


def test_usage_line_splits_input_cache_and_output(project, fake):
    first = reply([use("list_items")])
    first.usage = SimpleNamespace(input_tokens=1500, cache_creation_input_tokens=600,
                                  cache_read_input_tokens=0, output_tokens=200)
    last = reply([say("Done.")], "end_turn")
    last.usage = SimpleNamespace(input_tokens=40, cache_creation_input_tokens=None,
                                 cache_read_input_tokens=2100, output_tokens=1000)
    fake.script = [first, last]
    ask(project.chat)
    assert project.chat.usage.text() == "2 requests · in 2,140 · cached 2,100 · out 1,200"
    assert project.chat.usage.isVisible()


def test_next_message_continues_the_conversation(project, fake):
    question = reply([say("Which graph?")], "end_turn")
    fake.script = [question, reply([say("Done.")], "end_turn")]
    ask(project.chat, "rescale it")
    ask(project.chat, "G2")
    second = fake.calls[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert "rescale it" in second[0]["content"] and "G2" in second[2]["content"]
    assert second[1]["content"] == question.content


def test_a_stopped_message_is_not_kept(project, fake):
    fake.script = [reply([say("Hi")], "end_turn"), reply([use("list_items")], "max_tokens"),
                   reply([say("Ok")], "end_turn")]
    ask(project.chat, "one")
    ask(project.chat, "two")
    assert "not kept" in project.chat.log.toPlainText()
    ask(project.chat, "three")
    roles = [m["role"] for m in fake.calls[2]["messages"]]
    assert roles == ["user", "assistant", "user"] and "three" in fake.calls[2]["messages"][2]["content"]


def test_new_chat_and_model_switch_start_a_new_conversation(project, fake):
    chat = project.chat
    fake.script = [reply([say("Hi")], "end_turn"), reply([say("Hi")], "end_turn"), reply([say("Hi")], "end_turn")]
    ask(chat, "one")
    chat.new_chat.click()
    assert chat.log.toPlainText() == ""
    ask(chat, "two")
    assert len(fake.calls[1]["messages"]) == 1
    chat.choose_model(chat.model_box.findData("claude-sonnet-5-5"))
    assert "New conversation with claude-sonnet-5-5." in chat.log.toPlainText()
    ask(chat, "three")
    assert len(fake.calls[2]["messages"]) == 1 and fake.calls[2]["model"] == "claude-sonnet-5-5"


def test_haiku_requests_carry_no_fallback(project, fake):
    project.chat.prefs.setValue("Anthropic/model", "claude-haiku-5-5")
    fake.script = [reply([say("Hi")], "end_turn")]
    ask(project.chat)
    assert "fallbacks" not in fake.calls[0] and "betas" not in fake.calls[0]
    assert fake.calls[0]["output_config"] == {"effort": "medium"}


def test_step_limit_stops_the_loop(project, fake):
    fake.script = [reply([use("list_items", call_id=f"t{n}")]) for n in range(20)]
    ask(project.chat)
    assert len(fake.calls) == agent.MAX_REQUESTS
    assert len(results(fake.calls[-1])) == 1
    assert f"Stopped after {agent.MAX_REQUESTS} steps" in project.chat.log.toPlainText()
    assert project.chat.group is None


def test_parallel_tool_calls_return_in_one_user_message(project, fake):
    sheet = project.book.sheets[0]
    fake.script = [reply([use("list_items", call_id="a"), use("describe_item", call_id="b", id=sheet.id),
                          use("list_commands", call_id="c")]),
                   reply([say("ok")], "end_turn")]
    ask(project.chat)
    second = fake.calls[1]["messages"]
    assert [m["role"] for m in second] == ["user", "assistant", "user"]
    assert [r["tool_use_id"] for r in second[-1]["content"]] == ["a", "b", "c"]
    assert second[1]["content"][0].id == "a"
    assert all("is_error" not in r for r in second[-1]["content"])


def test_tool_failures_come_back_as_errors(project, fake):
    fake.script = [reply([use("paste_format", call_id="a", target_graph_ids=["nope"]),
                          use("paste_format", call_id="b"),
                          use("no_such_tool", call_id="c"),
                          use("set_property", call_id="d", target_id=project.graphs[0].id, property="text_color",
                              series_index=-1, value="red")]),
                   reply([say("Could not.")], "end_turn")]
    ask(project.chat)
    out = results(fake.calls[1])
    assert [r.get("is_error") for r in out] == [True, True, True, True]
    assert "No such item" in out[0]["content"] and "required" in out[1]["content"]
    assert "Unknown tool" in out[2]["content"] and "#RRGGBB" in out[3]["content"]
    assert project.chat.group is None


def test_refusal_and_max_tokens_run_no_tools(project, fake):
    before = {n.id for n in iter_nodes(project.window.project.root)}
    for stop, details, words in (("refusal", SimpleNamespace(category="cyber"), "declined"),
                                 ("max_tokens", None, "length limit")):
        fake.script = [reply([say("x"), use("run_command", command_id="file.new_graph", target_id="")],
                             stop, details)]
        fake.calls.clear()
        ask(project.chat)
        assert len(fake.calls) == 1 and words in project.chat.log.toPlainText()
        assert {n.id for n in iter_nodes(project.window.project.root)} == before


def test_risky_command_waits_for_approval_and_a_refusal_runs_nothing(project, fake):
    chat, window = project.chat, project.window
    g1 = project.graphs[0]
    fake.script = [reply([use("run_command", command_id="tree.delete", target_id=g1.id)]),
                   reply([say("Not deleted.")], "end_turn")]
    ask(chat, wait_for=lambda: chat.gate is not None)
    assert chat.card.isVisible() and "Delete" in chat.approval_text.text() and g1 in iter_nodes(window.project.root)
    chat.decline()
    for _ in range(300):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert g1 in iter_nodes(window.project.root)
    answer = results(fake.calls[1])[0]
    assert answer["is_error"] is True and "declined" in answer["content"]


def test_approved_delete_runs_inside_the_one_undo_step(project, fake):
    chat, window = project.chat, project.window
    g1 = project.graphs[0]
    fake.script = [reply([use("run_command", command_id="tree.delete", target_id=g1.id)]),
                   reply([say("Deleted.")], "end_turn")]
    count = window.undo_stack.count()
    ask(chat, wait_for=lambda: chat.gate is not None)
    chat.approve()
    for _ in range(300):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert g1 not in iter_nodes(window.project.root)
    assert json.loads(results(fake.calls[1])[0]["content"])["removed"] == ["G1"]
    assert window.undo_stack.count() == count + 1
    window.undo_stack.undo()
    assert g1 in iter_nodes(window.project.root)


@pytest.mark.parametrize("command", ["file.save", "file.save_as", "file.new", "file.open", "file.exit",
                                     "file.export_csv", "graph.export", "data.delete_columns", "tree.delete"])
def test_dangerous_commands_need_approval(project, command):
    assert Tools.needs_approval(command)
    assert not Tools.needs_approval("file.new_graph")


def test_data_values_need_the_setting(project):
    sheet = project.book.sheets[0]
    off = Tools(project.window, lambda: False).tool_describe_item(sheet.id)
    on = Tools(project.window, lambda: True).tool_describe_item(sheet.id)
    assert all("values" not in c for c in off["columns"])
    assert on["columns"][1]["values"] == [0.0, 1.0, 4.0, 9.0, 16.0]
    assert off["columns"][0]["role"] == "X" and off["columns"][0]["rows"] == 5


def test_errors_show_only_the_kind_and_close_the_undo_step(project, fake):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages", headers={"x-api-key": SECRET})
    fake.script = [reply([use("rescale", graph_ids=[project.graphs[0].id], axes="x")]),
                   anthropic.APIConnectionError(request=request)]
    ask(project.chat)
    text = project.chat.log.toPlainText()
    assert "APIConnectionError" in text and SECRET not in text and "x-api-key" not in text
    assert project.chat.group is None and project.chat.job is None
    project.window.undo_stack.undo()
    assert project.graphs[0].settings["layers"][0]["x_range"] == [0, 5]


def test_stop_cancels_the_loop_before_tools_run(project, fake):
    chat = project.chat
    before = {n.id for n in iter_nodes(project.window.project.root)}
    fake.gate = threading.Event()
    fake.script = [reply([use("run_command", command_id="file.new_graph", target_id="")])]
    chat.input.setPlainText("go")
    chat.submit()
    QTest.qWait(100)
    assert chat.stop.isVisible() and not chat.send.isEnabled()
    chat.stop_agent()
    fake.gate.set()
    for _ in range(300):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert "Cancelled" in chat.log.toPlainText() and chat.group is None
    assert {n.id for n in iter_nodes(project.window.project.root)} == before


def test_other_providers_keep_the_single_reply_path(project, fake, monkeypatch):
    chat = project.chat
    chat.configure("Google", "gemini-x", "", "g-key", False)
    sent = []
    monkeypatch.setattr(api, "request", lambda *a: sent.append(a) or ("Nothing to do.", [], 4, None))
    ask(chat, "hello there")
    # The routing may answer before any request; either way the Anthropic loop never runs.
    assert not fake.calls and not isinstance(chat.job, assistant._AgentJob)


def test_run_analysis_and_set_property(project):
    window, book = project.window, project.book
    tools = Tools(window, lambda: False)
    sheet = book.sheets[0]
    y = sheet.columns[1]
    done = tools.run("run_analysis", {"op_id": "fit.linear", "target_id": sheet.id,
                                     "inputs": [{"key": "y", "column_ids": [y.id]}], "params": []})
    assert done["ok"] and done["sheet"]["name"]
    with pytest.raises(Exception):
        tools.run("run_analysis", {"op_id": "fit.linear", "target_id": sheet.id, "inputs": [],
                                  "params": [{"key": "nope", "value": "1"}]})
    g = project.graphs[1]
    tools.run("set_property", {"target_id": g.id, "property": "series_color", "series_index": 0, "value": "#abcdef"})
    tools.run("set_property", {"target_id": g.id, "property": "x_range", "series_index": -1, "value": "1,4"})
    assert g.settings["series"][0]["style"]["color"] == "#ABCDEF" and g.settings["layers"][0]["x_range"] == [1.0, 4.0]
    tools.run("set_property", {"target_id": y.id, "property": "column_unit", "series_index": -1, "value": "N"})
    assert y.unit == "N"
    info = tools.run("describe_item", {"id": g.id})
    assert info["axes"]["x"]["range"] == [1.0, 4.0] and info["series"][0]["color"] == "#ABCDEF"
    names = {a["id"] for a in tools.run("list_analyses", {"query": "linear"})["analyses"]}
    assert "fit.linear" in names
    ids = {c["id"] for c in tools.run("list_commands", {})["commands"]}
    assert "file.new_graph" in ids and "help.about" not in ids and "graph.set_range" not in ids


def test_echo_drops_blocks_of_the_model_that_declined():
    blocks = [SimpleNamespace(type="thinking"), use("x"), SimpleNamespace(type="fallback"),
              SimpleNamespace(type="thinking"), use("y"), say("t")]
    kept = agent.echo_content(blocks)
    assert [b.type for b in kept] == ["fallback", "thinking", "tool_use", "text"] and kept[2].name == "y"
    plain = [SimpleNamespace(type="thinking"), use("x")]
    assert agent.echo_content(plain) == plain


# The model switch

def test_model_box_lists_presets_and_saves_the_choice(project, fake):
    chat = project.chat
    box = chat.model_box
    assert [box.itemText(i) for i in range(box.count())] == [
        "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]
    assert box.currentText() == "claude-opus-5-5" and "Fast" in box.itemData(2, 3)
    assert "highest cost" in box.itemData(3, 3) and box.isEnabled()
    box.setCurrentIndex(3)
    chat.choose_model(3)
    assert chat.profile("Anthropic")[0] == "claude-fable-5-2" and chat.keys[("Anthropic", "")] == SECRET
    assert chat.model_label.toolTip() == "Anthropic · claude-fable-5-2"
    fake.script = [reply([say("Hi")], "end_turn")]
    ask(chat)
    assert fake.calls[0]["model"] == "claude-fable-5-2" and "fallbacks" in fake.calls[0]


def test_model_box_is_disabled_while_a_request_runs(project, fake):
    chat = project.chat
    fake.gate = threading.Event()
    fake.script = [reply([say("Hi")], "end_turn")]
    chat.input.setPlainText("go")
    chat.submit()
    QTest.qWait(50)
    assert not chat.model_box.isEnabled()
    chat.choose_model(2)
    assert chat.profile("Anthropic")[0] == "claude-opus-5-5"
    fake.gate.set()
    for _ in range(300):
        QTest.qWait(10)
        if chat.job is None:
            break
    assert chat.model_box.isEnabled()


def test_model_box_keeps_a_saved_custom_model_and_other_providers_list_only_theirs(project):
    chat = project.chat
    chat.configure("Anthropic", "claude-custom", "", SECRET, False)
    box = chat.model_box
    assert [box.itemText(i) for i in range(box.count())][-1] == "claude-custom" and box.count() == 5
    assert box.currentText() == "claude-custom"
    chat.configure("OpenAI compatible", "my-model", "https://example.org/v1", "k", False)
    assert [box.itemText(i) for i in range(box.count())] == ["my-model"]
    chat.configure("Local", "", "http://127.0.0.1:11434/v1", "", False)
    assert box.count() == 0
