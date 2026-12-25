"""Menus, the menu bar, embedded widgets and tool tips: geometry, signals and input."""

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import QLabel, QMenu, QMenuBar, QToolTip, QWidget, QWidgetAction

ALT = 4


def key_name(name):
    return {"Down": "ArrowDown", "Up": "ArrowUp", "Left": "ArrowLeft", "Right": "ArrowRight"}.get(name, name)


def press(session, name, **kw):
    session.key(key_name(name), text="", **kw)


def item_point(menu, action):
    rect = menu.actionGeometry(action)
    return menu.x() + rect.x() + rect.width() // 2, menu.y() + rect.y() + rect.height() // 2


def app_menu(log=None):
    """A menu filled like the application's: plain, checkable, with icon, shortcut, submenu and separator."""
    menu = QMenu()
    items = {}
    items["new"] = menu.addAction("New")
    items["open"] = menu.addAction("&Open")
    items["open"].setShortcut(QKeySequence("Ctrl+O"))
    menu.addSeparator()
    items["off"] = menu.addAction("Disabled")
    items["off"].setEnabled(False)
    items["check"] = menu.addAction("Check")
    items["check"].setCheckable(True)
    sub = menu.addMenu("More")
    items["more"] = sub.menuAction()
    items["deep"] = sub.addAction("Deep")
    items["sub"] = sub
    if log is not None:
        for name, action in items.items():
            if isinstance(action, QAction):
                action.triggered.connect(lambda checked=False, n=name: log.append(("action", n)))
        menu.triggered.connect(lambda a: log.append(("menu.triggered", a.text())))
        menu.hovered.connect(lambda a: log.append(("menu.hovered", a.text())))
        menu.aboutToShow.connect(lambda: log.append(("menu.aboutToShow",)))
        menu.aboutToHide.connect(lambda: log.append(("menu.aboutToHide",)))
        sub.triggered.connect(lambda a: log.append(("sub.triggered", a.text())))
        sub.hovered.connect(lambda a: log.append(("sub.hovered", a.text())))
        sub.aboutToShow.connect(lambda: log.append(("sub.aboutToShow",)))
        sub.aboutToHide.connect(lambda: log.append(("sub.aboutToHide",)))
    return menu, items


# ------------------------------------------------------------------------------------------------- geometry

def test_item_geometry_follows_the_style_sheet(themed):
    menu = QMenu()
    first = menu.addAction("Radio on")
    menu.addAction("Other")
    menu.addSeparator()
    last = menu.addAction("Last")
    hint = menu.sizeHint()
    assert menu.actionGeometry(first).getRect()[:2] == (1, 5)
    assert menu.actionGeometry(first).height() == 26
    assert menu.actionGeometry(last).y() == 5 + 26 + 26 + 9
    assert hint.height() == 5 + 26 + 26 + 9 + 26 + 5
    assert hint.width() == menu.actionGeometry(first).width() + 2


def test_icon_check_and_shortcut_columns(themed):
    plain = QMenu()
    a = plain.addAction("Text")
    width = plain.actionGeometry(a).width()
    checks = QMenu()
    c = checks.addAction("Text")
    c.setCheckable(True)
    assert checks.actionGeometry(c).width() == width + 18
    shortcuts = QMenu()
    s = shortcuts.addAction("Text")
    other = shortcuts.addAction("Other")
    s.setShortcut(QKeySequence("Ctrl+K"))
    tab = shortcuts.fontMetrics().horizontalAdvance("Ctrl+K")
    assert shortcuts.actionGeometry(other).width() == shortcuts.actionGeometry(s).width()
    assert shortcuts.actionGeometry(s).width() == width + tab + 12


def test_separators_collapse(themed):
    menu = QMenu()
    menu.addSeparator()
    menu.addAction("A")
    one = menu.addSeparator()
    two = menu.addSeparator()
    menu.addAction("B")
    menu.addSeparator()
    assert menu.actionGeometry(one).height() == 9
    assert menu.actionGeometry(two).isEmpty()
    assert menu.sizeHint().height() == 5 + 26 + 9 + 26 + 5
    menu.setSeparatorsCollapsible(False)
    assert menu.sizeHint().height() > 5 + 26 + 9 + 26 + 5


def test_hidden_action_has_no_rectangle(themed):
    menu = QMenu()
    action = menu.addAction("A")
    menu.addAction("B")
    action.setVisible(False)
    assert menu.actionGeometry(action).isEmpty()
    assert menu.actionGeometry(menu.actions()[1]).y() == 5


def test_tall_menu_wraps_into_columns(themed):
    menu = QMenu()
    for i in range(60):
        menu.addAction(f"Item {i}")
    assert menu.columnCount() == 2
    assert menu.sizeHint().height() <= 800


def test_popup_is_kept_on_screen(themed):
    menu = QMenu()
    menu.addAction("Item")
    size = menu.sizeHint()
    menu.popup(QPoint(1275, 795))
    themed.pump()
    assert (menu.x(), menu.y()) == (1280 - size.width(), 800 - size.height())
    menu.hide()


def test_popup_at_action_lines_it_up(themed):
    menu = QMenu()
    menu.addAction("A")
    b = menu.addAction("B")
    menu.popup(QPoint(100, 200), b)
    themed.pump()
    assert menu.y() + menu.actionGeometry(b).y() == 200
    menu.hide()


def test_action_at_and_empty(themed):
    menu = QMenu()
    assert menu.isEmpty()
    a = menu.addAction("A")
    assert not menu.isEmpty()
    assert menu.actionAt(QPoint(10, 10)) is a
    assert menu.actionAt(QPoint(10, 2)) is None


def test_title_and_menu_action():
    menu = QMenu("File")
    assert menu.title() == "File"
    assert menu.menuAction().menu() is menu
    menu.setTitle("Edit")
    assert menu.menuAction().text() == "Edit"
    parent = QMenu()
    sub = parent.addMenu("Sub")
    assert sub.title() == "Sub" and sub.menuAction() in parent.actions()
    assert parent.addMenu(sub) is sub.menuAction()


def test_clear_removes_owned_actions():
    menu = QMenu()
    menu.addAction("A")
    menu.addSeparator()
    menu.clear()
    assert menu.actions() == []


# ----------------------------------------------------------------------------------------------- the mouse

def test_hover_selects_and_emits_hovered(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    log.clear()
    themed.move(*item_point(menu, items["open"]))
    assert menu.activeAction() is items["open"]
    assert log == [("menu.hovered", "&Open")]
    themed.move(*item_point(menu, items["off"]))
    assert menu.activeAction() is None
    themed.move(500, 500)
    assert menu.activeAction() is None
    menu.hide()


def test_click_triggers_and_closes_in_order(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    log.clear()
    themed.click(*item_point(menu, items["new"]))
    assert log == [("menu.hovered", "New"), ("menu.aboutToHide",), ("menu.triggered", "New"), ("action", "new")]
    assert not menu.isVisible()


def test_click_on_disabled_or_separator_keeps_the_menu(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    log.clear()
    themed.click(*item_point(menu, items["off"]))
    sep = [a for a in menu.actions() if a.isSeparator()][0]
    themed.click(*item_point(menu, sep))
    assert menu.isVisible()
    assert not any(entry[0] in ("action", "menu.triggered") for entry in log)
    menu.hide()


def test_press_outside_closes_without_triggering(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    log.clear()
    themed.click(600, 600)
    assert not menu.isVisible()
    assert log == [("menu.aboutToHide",)]


def test_checkable_item_toggles_and_group_is_exclusive(themed):
    menu = QMenu()
    group = QActionGroup(menu)
    a = menu.addAction("A")
    b = menu.addAction("B")
    for action in (a, b):
        action.setCheckable(True)
        group.addAction(action)
    a.setChecked(True)
    check = menu.addAction("C")
    check.setCheckable(True)
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.click(*item_point(menu, b))
    assert b.isChecked() and not a.isChecked()
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.click(*item_point(menu, check))
    assert check.isChecked()
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.click(*item_point(menu, check))
    assert not check.isChecked()


def test_submenu_opens_after_the_delay_and_is_placed(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    log.clear()
    themed.move(*item_point(menu, items["more"]))
    themed.advance(200)
    assert not items["sub"].isVisible()
    themed.advance(30)
    sub = items["sub"]
    assert sub.isVisible()
    rect = menu.actionGeometry(items["more"])
    assert sub.x() == menu.x() + rect.x() + rect.width() - 2
    assert sub.y() == menu.y() + rect.y() - 5
    assert log == [("menu.hovered", "More"), ("sub.aboutToShow",)]
    log.clear()
    themed.move(*item_point(menu, items["new"]))
    assert not sub.isVisible()
    assert log == [("sub.aboutToHide",), ("menu.hovered", "New")]
    menu.hide()


def test_submenu_flips_left_at_the_screen_edge(themed):
    menu, items = app_menu()
    menu.popup(QPoint(1280, 100))
    themed.pump()
    assert menu.x() + menu.width() == 1280
    themed.move(*item_point(menu, items["more"]))
    themed.advance(250)
    sub = items["sub"]
    assert sub.isVisible()
    assert sub.x() + sub.width() <= menu.x() + menu.actionGeometry(items["more"]).x()
    menu.hide()


def test_triggering_in_a_submenu_runs_the_chain(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.move(*item_point(menu, items["more"]))
    themed.advance(250)
    log.clear()
    themed.move(*item_point(items["sub"], items["deep"]))
    themed.click(*item_point(items["sub"], items["deep"]))
    assert log == [("sub.hovered", "Deep"), ("menu.hovered", "Deep"), ("sub.aboutToHide",), ("menu.aboutToHide",),
                   ("sub.triggered", "Deep"), ("action", "deep"), ("menu.triggered", "Deep")]
    assert not menu.isVisible() and not items["sub"].isVisible()


def test_exec_returns_the_triggered_action(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    x, y = item_point(menu, items["new"])
    menu.hide()
    themed.host.push({"e": "mouse", "type": "move", "x": 0, "y": 0, "b": 0, "bs": 0, "m": 0})
    for kind, buttons in (("move", 0), ("down", 1), ("up", 0)):
        themed.host.push({"e": "mouse", "type": kind, "x": x, "y": y, "b": 1 if kind != "move" else 0, "bs": buttons,
                          "m": 0})
    assert menu.exec(QPoint(100, 100)) is items["new"]


def test_exec_returns_none_when_dismissed(themed):
    menu, _ = app_menu()
    themed.host.push({"e": "key", "type": "down", "key": "Escape", "code": "Escape", "text": "", "m": 0, "rep": False})
    assert menu.exec(QPoint(100, 100)) is None


def test_static_exec_with_actions(themed):
    first, second = QAction("First"), QAction("Second")
    seen = []
    second.triggered.connect(lambda: seen.append(1))
    parent = QWidget()
    themed.host.push({"e": "key", "type": "down", "key": "ArrowDown", "code": "ArrowDown", "text": "", "m": 0,
                      "rep": False})
    themed.host.push({"e": "key", "type": "down", "key": "ArrowDown", "code": "ArrowDown", "text": "", "m": 0,
                      "rep": False})
    themed.host.push({"e": "key", "type": "down", "key": "Enter", "code": "Enter", "text": "\r", "m": 0, "rep": False})
    assert QMenu.exec([first, second], QPoint(50, 50), None, parent) is second
    assert seen == [1]


# -------------------------------------------------------------------------------------------- the keyboard

def test_down_up_skip_separators_and_disabled_and_wrap(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    order = []
    for _ in range(5):
        press(themed, "Down")
        order.append(menu.activeAction().text())
    assert order == ["New", "&Open", "Check", "More", "New"]
    press(themed, "Up")
    assert menu.activeAction() is items["more"]
    menu.hide()


def test_up_from_nothing_selects_the_last(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Up")
    assert menu.activeAction() is items["more"]
    menu.hide()


def test_return_triggers_and_escape_closes(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Down")
    themed.key("Enter", text="\r", code="Enter")
    assert ("action", "new") in log and not menu.isVisible()
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Escape")
    assert not menu.isVisible()


def test_home_and_space_do_nothing(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Down")
    press(themed, "Home")
    themed.key(" ", text=" ", code="Space")
    assert menu.isVisible() and menu.activeAction() is items["new"]
    menu.hide()


def test_mnemonic_triggers_directly(themed):
    log = []
    menu, items = app_menu(log)
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.key("o", text="o", code="KeyO")
    assert ("action", "open") in log and not menu.isVisible()


def test_right_opens_the_submenu_and_left_closes_it(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Up")
    press(themed, "Right")
    sub = items["sub"]
    assert sub.isVisible() and sub.activeAction() is items["deep"]
    press(themed, "Left")
    assert not sub.isVisible() and menu.isVisible() and menu.activeAction() is items["more"]
    press(themed, "Escape")
    assert not menu.isVisible()


def test_escape_closes_one_level(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    press(themed, "Up")
    press(themed, "Right")
    press(themed, "Escape")
    assert menu.isVisible() and not items["sub"].isVisible()
    press(themed, "Escape")
    assert not menu.isVisible()


def test_set_active_action_opens_the_submenu_later(themed):
    menu, items = app_menu()
    menu.popup(QPoint(100, 100))
    themed.pump()
    menu.setActiveAction(items["more"])
    themed.pump()
    assert items["sub"].isVisible()
    menu.hide()


# ------------------------------------------------------------------------------------------------ widgets

def test_widget_action_fills_its_rectangle(themed):
    menu = QMenu()
    menu.addAction("Short")
    panel = QWidget(menu)
    panel.setFixedSize(180, 60)
    wa = QWidgetAction(menu)
    wa.setDefaultWidget(panel)
    menu.addAction(wa)
    assert wa.defaultWidget() is panel
    rect = menu.actionGeometry(wa)
    assert rect.height() == 60 and rect.width() >= 180
    menu.popup(QPoint(50, 50))
    themed.pump()
    assert panel.geometry() == rect
    assert panel.isVisible()
    assert menu.sizeHint().width() == rect.width() + 2
    menu.hide()


def test_widget_action_with_created_widgets(themed):
    class Action(QWidgetAction):
        def createWidget(self, parent):
            label = QLabel("made", parent)
            return label

    menu = QMenu()
    action = Action(menu)
    menu.addAction(action)
    assert len(action._created) == 1
    menu.removeAction(action)
    assert action._created == []


def test_actions_context_menu(themed):
    widget = QWidget()
    widget.resize(200, 100)
    widget.setContextMenuPolicy(Qt.ActionsContextMenu)
    seen = []
    action = QAction("Do it", widget)
    action.triggered.connect(lambda: seen.append(1))
    widget.addAction(action)
    widget.show()
    themed.pump()
    x, y = themed.center(widget)
    themed.host.push({"e": "mouse", "type": "move", "x": x + 30, "y": y + 40, "b": 0, "bs": 0, "m": 0})
    themed.pump()
    themed.host.push({"e": "key", "type": "down", "key": "ArrowDown", "code": "ArrowDown", "text": "", "m": 0,
                      "rep": False})
    themed.host.push({"e": "key", "type": "down", "key": "Enter", "code": "Enter", "text": "\r", "m": 0, "rep": False})
    themed.gui.context(x, y, 0)
    assert seen == [1]


# -------------------------------------------------------------------------------------------------- the bar

def make_bar(session, parent=None):
    window = QWidget()
    window.resize(600, 200)
    bar = QMenuBar(window)
    bar.setNativeMenuBar(False)
    bar.setGeometry(0, 0, 600, 30)
    file_menu = bar.addMenu("&File")
    file_menu.addAction("New")
    file_menu.addAction("Save")
    data_menu = bar.addMenu("&Data")
    data_menu.addAction("Sort")
    plain = bar.addAction("Run")
    window.show()
    session.pump()
    return window, bar, file_menu, data_menu, plain


def title_point(bar, action):
    rect = bar.actionGeometry(action)
    point = bar.mapToGlobal(rect.center())
    return point.x(), point.y()


def test_menu_bar_hints_and_rectangles(themed):
    bar = QMenuBar()
    bar.setNativeMenuBar(False)
    bar.addMenu("File")
    bar.addMenu("Data")
    file_action, data_action = bar.actions()
    assert bar.actionGeometry(file_action).getRect() == (2, 0, 38, 24)
    assert bar.actionGeometry(data_action).getRect() == (42, 0, 44, 24)
    assert (bar.sizeHint().width(), bar.sizeHint().height()) == (86, 24)
    assert bar.actionAt(QPoint(5, 5)) is file_action


def test_menu_bar_hover_press_and_switch(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    log = []
    bar.hovered.connect(lambda a: log.append(("bar.hovered", a.text())))
    file_menu.aboutToShow.connect(lambda: log.append(("file.aboutToShow",)))
    file_menu.aboutToHide.connect(lambda: log.append(("file.aboutToHide",)))
    data_menu.aboutToShow.connect(lambda: log.append(("data.aboutToShow",)))
    file_action, data_action = file_menu.menuAction(), data_menu.menuAction()
    themed.move(*title_point(bar, file_action))
    assert bar.activeAction() is file_action and not file_menu.isVisible()
    assert log == [("bar.hovered", "&File")]
    log.clear()
    themed.mouse("down", *title_point(bar, file_action))
    assert file_menu.isVisible()
    assert log == [("file.aboutToShow",)]
    themed.mouse("up", *title_point(bar, file_action))
    assert file_menu.isVisible()
    log.clear()
    themed.move(*title_point(bar, data_action))
    assert data_menu.isVisible() and not file_menu.isVisible()
    assert log == [("file.aboutToHide",), ("bar.hovered", "&Data"), ("data.aboutToShow",)]
    data_menu.hide()
    assert bar.activeAction() is None
    window.close()


def test_menu_bar_click_again_closes(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    point = title_point(bar, file_menu.menuAction())
    themed.click(*point)
    assert file_menu.isVisible()
    themed.click(*point)
    assert not file_menu.isVisible()
    window.close()


def test_menu_bar_menu_position(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    themed.click(*title_point(bar, file_menu.menuAction()))
    rect = bar.actionGeometry(file_menu.menuAction())
    origin = bar.mapToGlobal(QPoint(rect.x(), rect.y() + rect.height()))
    assert (file_menu.x(), file_menu.y()) == (origin.x(), origin.y())
    file_menu.hide()
    window.close()


def test_menu_bar_trigger_chain(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    log = []
    bar.triggered.connect(lambda a: log.append(("bar.triggered", a.text())))
    file_menu.triggered.connect(lambda a: log.append(("file.triggered", a.text())))
    new = file_menu.actions()[0]
    new.triggered.connect(lambda: log.append(("new",)))
    themed.click(*title_point(bar, file_menu.menuAction()))
    themed.click(*item_point(file_menu, new))
    assert log == [("file.triggered", "New"), ("new",), ("bar.triggered", "New")]
    assert not file_menu.isVisible() and bar.activeAction() is None
    window.close()


def test_menu_bar_plain_action_triggers_on_release(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    log = []
    bar.triggered.connect(lambda a: log.append(("bar", a.text())))
    plain.triggered.connect(lambda: log.append(("plain",)))
    point = title_point(bar, plain)
    themed.move(*point)
    themed.mouse("down", *point)
    assert log == []
    themed.mouse("up", *point)
    assert log == [("bar", "Run"), ("plain",)]
    window.close()


def test_menu_bar_left_right_and_escape(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    themed.click(*title_point(bar, file_menu.menuAction()))
    press(themed, "Right")
    assert data_menu.isVisible() and not file_menu.isVisible()
    assert data_menu.activeAction() is data_menu.actions()[0]
    press(themed, "Right")
    assert not data_menu.isVisible() and bar.activeAction() is plain
    press(themed, "Left")
    assert bar.activeAction() is data_menu.menuAction() and not data_menu.isVisible()
    press(themed, "Down")
    assert data_menu.isVisible()
    press(themed, "Escape")
    assert not data_menu.isVisible() and bar.activeAction() is data_menu.menuAction()
    press(themed, "Escape")
    assert bar.activeAction() is None
    window.close()


def test_menu_bar_gives_the_keys_back_at_a_press_elsewhere(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    themed.click(*title_point(bar, file_menu.menuAction()))
    press(themed, "Escape")
    assert bar.activeAction() is file_menu.menuAction() and QWidget.keyboardGrabber() is bar
    point = window.mapToGlobal(QPoint(300, 120))
    themed.click(point.x(), point.y())
    assert bar.activeAction() is None and QWidget.keyboardGrabber() is None
    window.close()


def test_menu_bar_alt_letter_and_alt_alone(themed):
    window, bar, file_menu, data_menu, plain = make_bar(themed)
    themed.key("d", text="", mods=ALT, code="KeyD")
    assert data_menu.isVisible()
    assert data_menu.activeAction() is data_menu.actions()[0]
    press(themed, "Escape")
    press(themed, "Escape")
    assert bar.activeAction() is None
    themed.key("Alt", text="", mods=ALT, code="AltLeft")
    assert bar.activeAction() is file_menu.menuAction()
    press(themed, "Right")
    assert bar.activeAction() is data_menu.menuAction()
    press(themed, "Down")
    assert data_menu.isVisible()
    press(themed, "Escape")
    press(themed, "Escape")
    themed.key("Alt", text="", mods=ALT, code="AltLeft")
    themed.key("Alt", text="", mods=ALT, code="AltLeft")
    assert bar.activeAction() is None
    window.close()


# ------------------------------------------------------------------------------------------------- tool tips

def test_tool_tip_shows_after_the_delay_and_hides(themed):
    window = QWidget()
    window.resize(300, 200)
    button = QLabel("Hover me", window)
    button.setGeometry(20, 20, 100, 30)
    button.setToolTip("Hello\nworld")
    window.show()
    themed.pump()
    x, y = themed.center(button)
    themed.move(x, y)
    themed.advance(500)
    assert not QToolTip.isVisible()
    themed.advance(150)
    assert QToolTip.isVisible() and QToolTip.text() == "Hello\nworld"
    tip = QToolTip._label
    assert tip.windowFlags() & Qt.ToolTip == Qt.ToolTip
    assert (tip.x(), tip.y()) == (x + 4, y + 18)
    themed.key("a", text="a", code="KeyA")
    assert not QToolTip.isVisible()
    window.close()


def test_tool_tip_hides_on_press_leave_and_timeout(themed):
    window = QWidget()
    window.resize(300, 200)
    label = QLabel("x", window)
    label.setGeometry(20, 20, 100, 30)
    label.setToolTip("Tip")
    window.show()
    themed.pump()
    x, y = themed.center(label)
    themed.move(x, y)
    themed.advance(700)
    assert QToolTip.isVisible()
    themed.mouse("down", x, y)
    assert not QToolTip.isVisible()
    themed.mouse("up", x, y)
    QToolTip.showText(QPoint(10, 10), "Direct", label)
    assert QToolTip.isVisible()
    themed.advance(10100)
    assert not QToolTip.isVisible()
    window.close()


def test_tool_tip_size_and_placement(themed):
    QToolTip.showText(QPoint(100, 100), "Hello")
    tip = QToolTip._label
    fm = tip.fontMetrics()
    assert tip.width() == fm.horizontalAdvance("Hello") + 2 * 10 + 18 + 2
    assert tip.height() == fm.height() + 2 * 10 + 12
    QToolTip.showText(QPoint(1275, 795), "Hello")
    assert tip.x() + tip.width() <= 1280 and tip.y() + tip.height() <= 800
    QToolTip.showText(QPoint(100, 100), "")
    assert not QToolTip.isVisible()


def test_menu_tool_tips_follow_the_flag(themed):
    menu, items = app_menu()
    items["new"].setToolTip("Make a new one")
    menu.popup(QPoint(100, 100))
    themed.pump()
    themed.move(*item_point(menu, items["new"]))
    themed.advance(700)
    assert not QToolTip.isVisible()
    menu.setToolTipsVisible(True)
    themed.move(*item_point(menu, items["new"]))
    themed.move(*item_point(menu, items["new"]))
    themed.advance(700)
    assert QToolTip.text() == "Make a new one"
    menu.hide()


def test_an_action_that_is_not_visible_is_not_enabled():
    action = QAction("Run")
    seen = []
    action.enabledChanged.connect(seen.append)
    action.setVisible(False)
    assert not action.isEnabled() and seen == [False]
    action.setEnabled(True)
    assert not action.isEnabled() and seen == [False]
    action.setVisible(True)
    assert action.isEnabled() and seen == [False, True]
    action.setEnabled(False)
    action.setVisible(False)
    action.setVisible(True)
    assert not action.isEnabled() and seen == [False, True, False]


def test_the_widget_of_a_widget_action_follows_its_enabled_state_at_every_change():
    menu = QMenu()
    action = QWidgetAction(menu)
    label = QLabel("x")
    action.setDefaultWidget(label)
    menu.addAction(action)
    label.setEnabled(False)
    action.setText("t")
    assert label.isEnabled()
    action.setVisible(False)
    assert not label.isEnabled()
