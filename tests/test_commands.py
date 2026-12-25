import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from xyplane.ui import theme
from xyplane.ui.commands import TIP_DELAY_MS, Command, CommandButton, CommandPalette, CommandRegistry, shortcut_text


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def registry(qapp):
    return CommandRegistry()


def test_register_and_lookup(registry):
    cmd = registry.register(Command("a.one", "One", run=lambda: None))
    assert registry.get("a.one") is cmd
    assert "a.one" in registry
    assert len(registry) == 1
    assert list(registry) == [cmd]
    with pytest.raises(ValueError):
        registry.register(Command("a.one", "Again"))
    with pytest.raises(KeyError):
        registry.get("missing")


def test_action_is_shared_and_runs_command(registry):
    calls = []
    registry.register(Command("a.save", "Save", "Save", "Ctrl+S", run=lambda: calls.append(1)))
    action = registry.action("a.save")
    assert registry.action("a.save") is action
    assert action.text() == "Save"
    assert action.shortcut() == QKeySequence("Ctrl+S")
    assert not action.icon().isNull()
    action.trigger()
    assert calls == [1]


def test_enabled_follows_refresh(registry):
    state = {"on": False}
    registry.register(Command("a.go", "Go", run=lambda: state.update(ran=True), enabled=lambda: state["on"]))
    action = registry.action("a.go")
    assert not action.isEnabled()
    registry.run("a.go")
    assert "ran" not in state
    state["on"] = True
    registry.refresh()
    assert action.isEnabled()
    registry.run("a.go")
    assert state["ran"]


def test_command_without_run_is_disabled(registry):
    registry.register(Command("a.none", "None"))
    assert not registry.action("a.none").isEnabled()


def test_search_matches_every_word(registry):
    registry.register(Command("file.save", "Save", tip="Save the project", run=lambda: None))
    registry.register(Command("file.save_as", "Save As", tip="Save under a new name", run=lambda: None))
    registry.register(Command("file.open", "Open", run=lambda: None))
    assert [c.id for c in registry.search("save")] == ["file.save", "file.save_as"]
    assert [c.id for c in registry.search("save as")] == ["file.save_as"]
    assert len(registry.search("")) == 3
    assert registry.search("zzz") == []


def test_tip_lines():
    assert Command("a", "Save", shortcut="Ctrl+S", tip="Save the project").tip_lines() == (f"Save   {shortcut_text('Ctrl+S')}", "Save the project")
    assert Command("a", "Plain").tip_lines() == ("Plain", "")


def test_button_tip_shows_after_delay_with_colors(registry, qapp):
    registry.register(Command("a.save", "Save", "Save", "Ctrl+S", "Save the project", run=lambda: None))
    button = CommandButton(registry, "a.save")
    button.show()
    assert TIP_DELAY_MS == 400
    assert button.size().width() == 32 and button.size().height() == 32
    assert button.tip_text() == f"Save   {shortcut_text('Ctrl+S')}\nSave the project"
    button.begin_tip()
    assert button._tip_timer.isActive()
    assert button._tip_timer.interval() == 400
    button._tip_timer.stop()
    button._show_tip()
    from xyplane.ui import commands
    popup = commands._popup
    assert popup.isVisible()
    assert popup.text() == f"Save   {shortcut_text('Ctrl+S')}\nSave the project"
    style = popup.styleSheet().lower()
    assert theme.TIP_BG.lower() in style and theme.TIP_BORDER.lower() in style and theme.TIP_TEXT.lower() in style
    assert (theme.TIP_BG, theme.TIP_BORDER, theme.TIP_TEXT) == ("#E8F8F4", "#9ADCCF", "#0B2242")
    button.cancel_tip()
    assert not popup.isVisible()


def test_palette_filters_and_runs(registry, qapp):
    calls = []
    registry.register(Command("a.open", "Open", run=lambda: calls.append("open")))
    registry.register(Command("a.off", "Open Off", enabled=False, run=lambda: calls.append("off")))
    registry.register(Command("a.save", "Save", run=lambda: calls.append("save")))
    palette = CommandPalette(registry)
    palette.popup()
    assert palette.result_ids() == ["a.open", "a.off", "a.save"]
    palette.set_query("open")
    assert palette.result_ids() == ["a.open", "a.off"]
    palette.run_current()
    assert calls == ["open"]
    palette.popup()
    palette.set_query("sav")
    palette.run_current()
    assert calls == ["open", "save"]
