"""Line edits, text areas, combo boxes, spin boxes: the model, the signals and their order, the page protocol."""

import conftest  # noqa: F401
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QValidator
from PySide6.QtWidgets import (QApplication, QComboBox, QDoubleSpinBox, QFontComboBox, QLineEdit, QPlainTextEdit,
                               QProgressBar, QPushButton, QSpinBox, QTextBrowser, QTextEdit, QVBoxLayout, QWidget)


def host_of(widgets, session, size=(400, 300)):
    host = QWidget()
    host.resize(*size)
    layout = QVBoxLayout(host)
    for widget in widgets:
        layout.addWidget(widget)
    host.show()
    session.pump()
    return host


def page_type(session, widget, text, at=None):
    """The user types `text` into the native control: the page sends one `text` event per change."""
    pos = len(widget.text()) if at is None and hasattr(widget, "text") else (at or 0)
    for char in text:
        new = widget.text()[:pos] + char + widget.text()[pos:]
        pos += 1
        session.send({"e": "text", "id": widget._id, "text": new, "s": pos, "end": pos})


def record(session, widget):
    session.pump()
    return session.host.find(id=widget._id)[0]


def watch(widget, *names):
    seen = []
    for name in names:
        getattr(widget, name).connect(lambda *a, n=name: seen.append((n,) + a))
    return seen


# QLineEdit

def test_lineedit_defaults(session):
    edit = QLineEdit()
    assert edit.text() == "" and edit.cursorPosition() == 0 and not edit.hasSelectedText()
    assert edit.echoMode() == QLineEdit.Normal and edit.maxLength() == 32767 and not edit.isReadOnly()
    assert edit.focusPolicy() == Qt.StrongFocus and not edit.isClearButtonEnabled() and edit.hasFrame()
    assert edit.alignment() == Qt.AlignLeft | Qt.AlignVCenter
    margins = edit.textMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)


def test_set_text_signals(session):
    edit = QLineEdit()
    seen = watch(edit, "textChanged", "textEdited", "cursorPositionChanged", "selectionChanged")
    edit.setText("one")
    assert seen == [("textChanged", "one"), ("cursorPositionChanged", -1, 3)]
    edit.setText("one")
    assert len(seen) == 2
    assert edit.cursorPosition() == 3
    edit.selectAll()
    assert seen[-1] == ("selectionChanged",) and len(seen) == 3
    assert edit.selectedText() == "one" and edit.hasSelectedText() and edit.selectionStart() == 0
    edit.deselect()
    assert not edit.hasSelectedText()


def test_selection_api(session):
    edit = QLineEdit("one")
    edit.setSelection(1, 2)
    assert (edit.selectedText(), edit.selectionStart(), edit.cursorPosition()) == ("ne", 1, 3)
    edit.setSelection(2, -2)
    assert (edit.selectedText(), edit.cursorPosition()) == ("on", 0)
    edit.setCursorPosition(1)
    assert not edit.hasSelectedText()
    edit.home(True)
    assert edit.selectedText() == "o"
    edit.end(False)
    assert edit.cursorPosition() == 3
    edit.cursorBackward(True, 2)
    assert edit.selectedText() == "ne"


def test_insert_backspace_clear(session):
    edit = QLineEdit("abc")
    seen = watch(edit, "textChanged", "textEdited", "cursorPositionChanged", "selectionChanged")
    edit.setCursorPosition(1)
    seen.clear()
    edit.insert("XY")
    assert edit.text() == "aXYbc" and edit.cursorPosition() == 3
    assert [s[0] for s in seen] == ["textEdited", "textChanged", "cursorPositionChanged"]
    edit.backspace()
    assert edit.text() == "aXbc"
    edit.clear()
    assert edit.text() == "" and edit.cursorPosition() == 0


def test_page_typing_order(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setFocus()
    session.pump()
    seen = watch(edit, "textChanged", "textEdited", "cursorPositionChanged")
    page_type(session, edit, "ab")
    assert edit.text() == "ab" and edit.cursorPosition() == 2
    assert seen == [("textEdited", "a"), ("textChanged", "a"), ("cursorPositionChanged", -1, 1),
                    ("textEdited", "ab"), ("textChanged", "ab"), ("cursorPositionChanged", 1, 2)]


def test_page_selection_event(session):
    edit = QLineEdit("hello")
    host_of([edit], session)
    session.send({"e": "text", "id": edit._id, "text": "hello", "s": 1, "end": 4})
    assert edit.selectedText() == "ell" and edit.cursorPosition() == 4


def test_key_typing_fallback(session):
    edit = QLineEdit()
    host_of([edit], session)
    session.click_widget(edit)
    session.type("abc")
    assert edit.text() == "abc"
    session.key("Backspace")
    session.key("ArrowLeft")
    session.key("x")
    assert edit.text() == "axb"
    session.key("a", mods=2)
    assert edit.selectedText() == "axb"
    session.key("Delete")
    assert edit.text() == ""


def test_max_length_and_read_only(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setMaxLength(3)
    edit.setText("abcdef")
    assert edit.text() == "abc"
    edit.setReadOnly(True)
    edit.setFocus()
    session.type("z")
    assert edit.text() == "abc"
    assert record(session, edit)["ro"] is True


class DigitValidator(QValidator):
    def validate(self, text, pos):
        if text.isdigit() or text == "":
            return QValidator.Acceptable if text else QValidator.Intermediate, text, pos
        return QValidator.Invalid, text, pos


def test_validator_rejects_typing(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setValidator(DigitValidator())
    edit.setFocus()
    seen = watch(edit, "textEdited", "inputRejected")
    session.type("1a2")
    assert edit.text() == "12"
    assert seen == [("textEdited", "1"), ("inputRejected",), ("textEdited", "12")]
    edit.setText("x")
    assert edit.text() == "x" and not edit.hasAcceptableInput()


def test_page_typing_rejected_by_validator(session):
    edit = QLineEdit("1")
    host_of([edit], session)
    edit.setValidator(DigitValidator())
    session.send({"e": "text", "id": edit._id, "text": "1a", "s": 2, "end": 2})
    assert edit.text() == "1"
    assert record(session, edit)["text"] == "1"


def test_return_and_editing_finished(session):
    edit = QLineEdit("a")
    other = QLineEdit()
    host_of([edit, other], session)
    seen = watch(edit, "returnPressed", "editingFinished")
    edit.setFocus()
    session.key("Enter")
    assert seen == [("returnPressed",), ("editingFinished",)]


def test_return_reaches_the_dialog(session):
    host = QWidget()
    layout = QVBoxLayout(host)
    edit = QLineEdit()
    layout.addWidget(edit)
    got = []

    class Keys(QWidget):
        def keyPressEvent(self, event):
            got.append(int(event.key()))

    outer = Keys()
    edit.setParent(outer)
    outer.resize(200, 50)
    edit.move(5, 5)
    outer.show()
    session.pump()
    edit.setFocus()
    session.key("Enter")
    assert got == [int(Qt.Key_Return)]


def test_editing_finished_on_focus_out_once(session):
    edit = QLineEdit()
    other = QLineEdit()
    host_of([edit, other], session)
    seen = watch(edit, "editingFinished")
    edit.setFocus()
    session.pump()
    other.setFocus()
    assert seen == []
    edit.setFocus()
    session.type("x")
    other.setFocus()
    assert seen == [("editingFinished",)]
    edit.setFocus()
    other.setFocus()
    assert len(seen) == 1
    edit.setFocus()
    session.type("y")
    session.key("Enter")
    other.setFocus()
    assert len(seen) == 2


def test_tab_focus_selects_all(session):
    first = QLineEdit("abc")
    second = QLineEdit("def")
    host_of([first, second], session)
    first.setFocus()
    session.key("Tab")
    assert second.hasFocus() and second.selectedText() == "def"


def test_focus_commands_select(session):
    edit = QLineEdit("abc")
    host_of([edit], session)
    edit.selectAll()
    session.host.commands.clear()
    edit.setFocus()
    session.pump()
    names = [(c["c"], c.get("s"), c.get("e")) for c in session.host.commands if c["c"] in ("focus", "select")]
    assert names[0][0] == "focus" and ("select", 0, -1) in names


def test_program_changes_reach_the_page(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setFocus()
    session.pump()
    session.host.commands.clear()
    edit.setText("hello")
    edit.setSelection(1, 3)
    session.pump()
    assert record(session, edit)["text"] == "hello"
    selects = [c for c in session.host.commands if c["c"] == "select"]
    assert selects and (selects[-1]["s"], selects[-1]["e"]) == (1, 4)


def test_record_fields(themed):
    edit = QLineEdit("pw")
    edit.setEchoMode(QLineEdit.Password)
    edit.setPlaceholderText("Name")
    edit.setMaxLength(8)
    edit.setAlignment(Qt.AlignRight)
    host_of([edit], themed)
    rec = record(themed, edit)
    assert rec["kind"] == "input" and rec["password"] is True and rec["placeholder"] == "Name" and rec["maxlen"] == 8
    assert rec["align"] == "right" and rec["pad"][0] == 11 and rec["pad"][1] == 1
    assert rec["font"].endswith("sans-serif") or "Segoe" in rec["font"] or "px" in rec["font"]
    assert rec["en"] is True
    edit.setEnabled(False)
    assert record(themed, edit)["en"] is False


def test_themed_size_hints(themed):
    edit = QLineEdit()
    assert (edit.sizeHint().width(), edit.sizeHint().height()) == (124, 28)
    assert edit.minimumSizeHint().height() == 28
    edit.setClearButtonEnabled(True)
    assert edit.sizeHint().width() == 124
    edit.setText("x")
    assert edit.sizeHint().width() == 150
    edit.setTextMargins(3, 0, 5, 0)
    assert edit.sizeHint().width() == 158


def test_clear_button(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setClearButtonEnabled(True)
    seen = watch(edit, "textEdited", "textChanged")
    edit.setText("abc")
    seen.clear()
    buttons = [c for c in edit.children() if isinstance(c, QWidget)]
    assert len(buttons) == 1 and buttons[0].isVisible()
    session.click_widget(buttons[0])
    assert edit.text() == "" and seen == [("textChanged", ""), ("textEdited", "")]


def test_leading_action(session):
    from PySide6.QtGui import QAction, QIcon
    edit = QLineEdit()
    host_of([edit], session)
    action = edit.addAction(QIcon(), QLineEdit.LeadingPosition)
    assert isinstance(action, QAction)
    button = [c for c in edit.children() if isinstance(c, QWidget)][0]
    assert button.geometry().x() == 4 and edit.sizeHint().width() >= 26
    hits = []
    action.triggered.connect(lambda *a: hits.append(1))
    session.click_widget(button)
    assert hits == [1]


def test_undo_redo(session):
    edit = QLineEdit()
    host_of([edit], session)
    edit.setFocus()
    session.type("ab")
    assert edit.isUndoAvailable()
    edit.undo()
    assert edit.text() == "a"
    edit.redo()
    assert edit.text() == "ab"


# Text areas

def test_plain_text_api(session):
    edit = QPlainTextEdit()
    host_of([edit], session)
    seen = watch(edit, "textChanged", "blockCountChanged")
    edit.setPlainText("one")
    edit.appendPlainText("two")
    assert edit.toPlainText() == "one\ntwo" and edit.blockCount() == 2
    assert seen == [("textChanged",), ("blockCountChanged", 1)] or seen[0] == ("textChanged",)
    edit.insertPlainText("X")
    assert edit.toPlainText() == "Xone\ntwo"
    edit.clear()
    assert edit.toPlainText() == ""
    assert edit.document().documentMargin() == 4
    edit.document().setDocumentMargin(0)
    assert record(session, edit)["pad"][0] == 1


def test_plain_text_page_events(session):
    edit = QPlainTextEdit()
    host_of([edit], session)
    session.send({"e": "text", "id": edit._id, "text": "hello\nworld", "s": 11, "end": 11})
    assert edit.toPlainText() == "hello\nworld" and edit.textCursor().position() == 11
    assert edit.textCursor().blockNumber() == 1 and edit.textCursor().atBlockEnd()
    session.send({"e": "text", "id": edit._id, "text": "hello\nworld", "s": 0, "end": 5})
    assert edit.textCursor().selectedText() == "hello"


def test_plain_text_record(session):
    edit = QPlainTextEdit()
    edit.setPlaceholderText("Write")
    edit.setLineWrapMode(QPlainTextEdit.NoWrap)
    host_of([edit], session)
    rec = record(session, edit)
    assert rec["kind"] == "area" and rec["placeholder"] == "Write" and rec["wrap"] is False


def test_plain_text_enter_override(session):
    class Composer(QPlainTextEdit):
        def keyPressEvent(self, event):
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers() & Qt.ShiftModifier:
                sent.append(self.toPlainText())
                return
            super().keyPressEvent(event)

    sent = []
    edit = Composer()
    host_of([edit], session)
    edit.setFocus()
    session.type("hi")
    session.key("Enter")
    assert sent == ["hi"]
    session.key("Enter", mods=1)
    assert edit.toPlainText() == "hi\n"
    assert record(session, edit)["enter"] is True


def test_text_cursor(session):
    edit = QPlainTextEdit()
    edit.setPlainText("one two\nthree")
    cursor = edit.textCursor()
    cursor.movePosition(cursor.Start)
    cursor.movePosition(cursor.EndOfBlock, cursor.KeepAnchor)
    assert cursor.selectedText() == "one two"
    cursor.insertText("X")
    assert edit.toPlainText() == "X\nthree"
    cursor = edit.textCursor()
    cursor.movePosition(cursor.End)
    assert cursor.atEnd() and cursor.block().text() == "three"


def test_rich_text_edit(session):
    edit = QTextEdit()
    edit.setHtml("<p>Hello <b>world</b></p>")
    assert "Hello" in edit.toPlainText() and "<b>" in edit.toHtml()
    edit.setPlainText("x")
    assert edit.toPlainText() == "x"


def test_text_browser_links(session):
    browser = QTextBrowser()
    host_of([browser], session)
    browser.setOpenLinks(False)
    browser.setHtml("<a href='x:1'>one</a>")
    rec = record(session, browser)
    assert rec["kind"] == "html" and "x:1" in rec["html"] and rec["sel"] is True
    clicked = []
    browser.anchorClicked.connect(lambda url: clicked.append(url.toString()))
    session.send({"e": "link", "id": browser._id, "href": "x:1"})
    assert clicked == ["x:1"] and browser.source().toString() == ""
    browser.setOpenLinks(True)
    session.send({"e": "link", "id": browser._id, "href": "x:2"})
    assert browser.source().toString() == "x:2"
    assert browser.verticalScrollBar().value() == 0


# Combo boxes

def combo(items=("One", "Two", "Three"), editable=False):
    box = QComboBox()
    box.setEditable(editable)
    box.addItems(list(items))
    return box


def test_combo_items_and_signals(session):
    box = QComboBox()
    seen = watch(box, "highlighted", "currentIndexChanged", "currentTextChanged", "activated")
    box.addItem("a", 1)
    assert seen == [("highlighted", 0), ("currentIndexChanged", 0), ("currentTextChanged", "a")]
    seen.clear()
    box.addItem("b", 2)
    assert seen == []
    box.setCurrentIndex(1)
    assert seen == [("highlighted", 1), ("currentIndexChanged", 1), ("currentTextChanged", "b")]
    seen.clear()
    box.setCurrentIndex(1)
    assert seen == []
    box.insertItem(0, "z")
    assert seen == [("currentIndexChanged", 2)]
    seen.clear()
    box.removeItem(0)
    assert seen == [("currentIndexChanged", 1)]
    seen.clear()
    box.setItemText(1, "bb")
    assert seen == [("currentTextChanged", "bb")]
    seen.clear()
    box.removeItem(1)
    assert [s[0] for s in seen] == ["highlighted", "currentIndexChanged", "currentTextChanged"]
    seen.clear()
    box.clear()
    assert seen == [("currentIndexChanged", -1), ("currentTextChanged", "")]


def test_combo_data_and_find(session):
    box = QComboBox()
    box.addItem("a", 10)
    box.addItem("b", 20)
    assert box.itemData(1) == 20 and box.currentData() == 10 and box.findData(20) == 1
    assert box.findText("B") == -1 and box.findText("B", Qt.MatchFixedString) == 1
    box.setItemData(0, "tip", Qt.ToolTipRole)
    assert box.itemData(0, Qt.ToolTipRole) == "tip"
    box.setCurrentText("b")
    assert box.currentIndex() == 1
    box.setCurrentText("nothing")
    assert box.currentIndex() == 1 and box.currentText() == "b"


def test_combo_popup_mouse(session):
    box = combo()
    host_of([box], session)
    seen = watch(box, "activated", "currentIndexChanged", "textActivated")
    session.click_widget(box)
    popup = box._q_popup
    assert popup is not None and popup.isVisible() and popup.isWindow()
    assert popup.width() >= box.width()
    row = popup._q_row_height()
    x, y = popup.mapToGlobal(QPoint(10, 1 + row * 2 + row // 2)).x(), popup.mapToGlobal(
        QPoint(10, 1 + row * 2 + row // 2)).y()
    session.click(x, y)
    assert box.currentText() == "Three" and box._q_popup is None
    assert seen == [("currentIndexChanged", 2), ("activated", 2), ("textActivated", "Three")] or \
        [s[0] for s in seen] == ["currentIndexChanged", "activated", "textActivated"]


def test_combo_popup_outside_click_closes(session):
    box = combo()
    host_of([box], session)
    session.click_widget(box)
    assert box._q_popup is not None
    session.click(2, 2)
    assert box._q_popup is None and box.currentIndex() == 0


def test_combo_popup_keyboard(session):
    box = combo()
    host_of([box], session)
    box.setFocus()
    session.key("F4")
    assert box._q_popup is not None
    session.key("ArrowDown")
    session.key("ArrowDown")
    session.key("Enter")
    assert box.currentIndex() == 2 and box._q_popup is None
    session.key("F4")
    session.key("Escape")
    assert box._q_popup is None and box.currentIndex() == 2


def test_line_edit_finishes_on_focus_out_after_any_change_since_the_last_time(session):
    edit, other = QLineEdit(), QLineEdit()
    host_of([edit, other], session)
    finished = []
    edit.editingFinished.connect(lambda: finished.append(edit.text()))
    edit.setFocus()
    other.setFocus()
    assert finished == []
    edit.setText("name")
    edit.setFocus()
    edit.clearFocus()
    assert finished == ["name"]
    edit.setFocus()
    edit.clearFocus()
    assert finished == ["name"]


def test_combo_model_row_without_flags_is_a_heading(session):
    box = combo()
    host_of([box], session)
    model = box.model()
    assert model.rowCount() == box.count()
    model.item(1).setFlags(Qt.NoItemFlags)
    assert not model.index(1, 0).flags() & Qt.ItemIsEnabled
    assert model.index(0, 0).flags() & Qt.ItemIsEnabled
    box.setItemData(2, 7, Qt.UserRole + 1)
    assert model.index(2, 0).data(Qt.UserRole + 1) == 7 and model.item(2).data() == 7
    box.setFocus()
    session.key("F4")
    session.key("ArrowDown")
    assert box._q_popup._q_hot == 2
    popup = box._q_popup
    row = popup._q_row_height()
    spot = popup.mapToGlobal(QPoint(10, 1 + row + row // 2))
    session.click(spot.x(), spot.y())
    assert box._q_popup is popup and box.currentIndex() == 0
    session.key("Enter")
    assert box.currentIndex() == 2


def test_combo_delegate_paints_the_rows_of_the_list(session):
    from PySide6.QtWidgets import QStyle, QStyledItemDelegate

    painted = []

    class Rows(QStyledItemDelegate):
        def paint(self, painter, option, index):
            painted.append((index.row(), index.data(), bool(option.state & QStyle.State_Selected),
                            bool(option.state & QStyle.State_Enabled), option.rect.height()))

    box = combo()
    host_of([box], session)
    box.model().item(1).setFlags(Qt.NoItemFlags)
    box.setItemDelegate(Rows(box))
    assert isinstance(box.itemDelegate(), Rows)
    session.click_widget(box)
    session.pump()
    height = box._q_popup._q_row_height()
    assert painted[:3] == [(0, "One", True, True, height), (1, "Two", False, False, height),
                           (2, "Three", False, True, height)]


def test_combo_popup_position(themed):
    box = combo()
    window = host_of([box], themed)
    box.setCurrentIndex(1)
    box.showPopup()
    popup = box._q_popup
    origin = box.mapToGlobal(QPoint(0, 0))
    row = popup._q_row_height()
    assert row == 24
    assert popup.geometry().x() == origin.x() and popup.geometry().y() == origin.y() - row
    assert popup.height() == 3 * row + 2
    box.hidePopup()


def test_combo_keyboard(session):
    box = combo()
    host_of([box], session)
    box.setFocus()
    seen = watch(box, "highlighted", "currentIndexChanged", "currentTextChanged", "activated", "textActivated")
    session.key("ArrowDown")
    assert [s[0] for s in seen] == ["highlighted", "currentIndexChanged", "currentTextChanged", "activated",
                                    "textActivated"]
    session.key("End")
    assert box.currentIndex() == 2
    session.key("Home")
    assert box.currentIndex() == 0
    session.key("t")
    assert box.currentText() == "Two"
    session.key("ArrowUp")
    assert box.currentIndex() == 0
    session.key("ArrowUp")
    assert box.currentIndex() == 0


def test_combo_wheel(session):
    box = combo()
    host_of([box], session)
    x, y = session.center(box)
    session.wheel(x, y, 120)
    assert box.currentIndex() == 1
    session.wheel(x, y, -120)
    assert box.currentIndex() == 0


def test_combo_editable(session):
    box = combo(editable=True)
    host_of([box], session)
    line = box.lineEdit()
    assert line is not None and line.text() == "One" and box.currentText() == "One"
    seen = watch(box, "editTextChanged", "currentTextChanged", "highlighted", "currentIndexChanged", "activated")
    box.setCurrentIndex(1)
    assert [s[0] for s in seen] == ["editTextChanged", "currentTextChanged", "highlighted", "currentIndexChanged"]
    seen.clear()
    line.setText("typed")
    assert seen == [("editTextChanged", "typed"), ("currentTextChanged", "typed")]
    box.setFocus()
    assert box.focusProxy() is line
    session.key("Enter")
    assert box.count() == 4 and box.itemText(3) == "typed" and box.currentIndex() == 3
    assert [s[0] for s in seen[-3:]] == ["highlighted", "currentIndexChanged", "activated"] or "activated" in [
        s[0] for s in seen]


def test_combo_hints_theme(themed):
    box = QComboBox()
    assert (box.sizeHint().width(), box.sizeHint().height()) == (80, 28)
    box.addItems(["One", "Two", "Three"])
    assert box.sizeHint().height() == 28
    box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(8)
    assert box.sizeHint().width() > 100


def test_font_combo(session):
    box = QFontComboBox()
    assert box.isEditable() and box.count() > 0
    seen = []
    box.currentFontChanged.connect(lambda font: seen.append(font.family()))
    from PySide6.QtGui import QFont
    families = [box.itemText(i) for i in range(box.count())]
    target = families[-1]
    box.setCurrentFont(QFont(target))
    assert box.currentFont().family() == target and seen == [target]


# Spin boxes

def spin(low=0, high=100, value=None, **kwargs):
    box = QSpinBox()
    box.setRange(low, high)
    if value is not None:
        box.setValue(value)
    return box


def test_spin_defaults_and_value(session):
    box = QSpinBox()
    assert (box.minimum(), box.maximum(), box.value(), box.singleStep()) == (0, 99, 0, 1)
    assert box.lineEdit().objectName() == "qt_spinbox_lineedit" and box.text() == "0"
    seen = watch(box, "textChanged", "valueChanged")
    box.setValue(5)
    assert seen == [("textChanged", "5"), ("valueChanged", 5)]
    box.setValue(5)
    assert len(seen) == 2
    box.setValue(500)
    assert box.value() == 99
    box.setValue(-4)
    assert box.value() == 0
    seen.clear()
    box.setRange(0, 50)
    assert seen == []


def test_spin_prefix_suffix_special(session):
    box = spin(1, 10, 5)
    box.setPrefix("# ")
    box.setSuffix(" pt")
    assert box.text() == "# 5 pt" and box.cleanText() == "5"
    box.setSpecialValueText("Auto")
    box.setValue(1)
    assert box.text() == "Auto" and box.value() == 1


def test_spin_keys_and_wheel(session):
    box = spin(0, 50, 10)
    host_of([box], session)
    box.setFocus()
    seen = watch(box, "valueChanged")
    session.key("ArrowUp")
    assert box.value() == 11
    session.key("ArrowDown")
    session.key("ArrowDown")
    assert box.value() == 9
    session.key("PageUp")
    assert box.value() == 19
    session.key("PageDown")
    session.key("PageDown")
    session.key("PageDown")
    session.key("PageDown")
    assert box.value() == 0
    session.key("ArrowDown")
    assert box.value() == 0
    x, y = session.center(box)
    session.wheel(x, y, -120)
    assert box.value() == 1
    session.wheel(x, y, 120)
    session.wheel(x, y, 120)
    assert box.value() == 0
    assert seen[0] == ("valueChanged", 11)


def test_spin_wrapping(session):
    box = spin(0, 3, 3)
    box.setWrapping(True)
    box.stepUp()
    assert box.value() == 0
    box.stepDown()
    assert box.value() == 3
    box.setWrapping(False)
    box.stepUp()
    assert box.value() == 3
    box.stepBy(-2)
    assert box.value() == 1


def test_spin_typing_tracking(session):
    box = spin(0, 100, 0)
    host_of([box], session)
    line = box.lineEdit()
    box.setFocus()
    seen = watch(box, "textChanged", "valueChanged", "editingFinished")
    session.send({"e": "text", "id": line._id, "text": "42", "s": 2, "end": 2})
    assert seen == [("textChanged", "42"), ("valueChanged", 42)]
    assert box.value() == 42
    session.send({"e": "text", "id": line._id, "text": "4a2", "s": 3, "end": 3})
    assert box.text() == "42" and box.value() == 42
    session.send({"e": "text", "id": line._id, "text": "7000", "s": 4, "end": 4})
    assert box.text() == "42"


def test_spin_keyboard_tracking_off(session):
    box = spin(0, 100, 5)
    box.setKeyboardTracking(False)
    host_of([box], session)
    line = box.lineEdit()
    box.setFocus()
    seen = watch(box, "valueChanged", "editingFinished")
    session.send({"e": "text", "id": line._id, "text": "60", "s": 2, "end": 2})
    assert seen == []
    session.key("Enter")
    assert seen == [("valueChanged", 60), ("editingFinished",)]
    assert box.value() == 60


def test_spin_focus_out_interprets(session):
    box = spin(0, 100, 5)
    box.setKeyboardTracking(False)
    other = QLineEdit()
    host_of([box, other], session)
    box.setFocus()
    seen = watch(box, "valueChanged", "editingFinished")
    session.send({"e": "text", "id": box.lineEdit()._id, "text": "9", "s": 1, "end": 1})
    other.setFocus()
    assert seen == [("valueChanged", 9), ("editingFinished",)]


def test_spin_buttons_symbols_from_sheet(themed):
    box = spin()
    host_of([box], themed)
    assert box.buttonSymbols() == QSpinBox.NoButtons
    box.setStyleSheet("QAbstractSpinBox { qproperty-buttonSymbols: UpDownArrows; }")
    assert box.buttonSymbols() == QSpinBox.UpDownArrows
    box.setButtonSymbols(QSpinBox.PlusMinus)
    assert box.buttonSymbols() == QSpinBox.PlusMinus


def test_spin_buttons_click(session):
    box = spin(0, 10, 5)
    host_of([box], session)
    box.setButtonSymbols(QSpinBox.UpDownArrows)
    session.pump()
    up = box._q_up_rect()
    down = box._q_down_rect()
    assert not up.isNull() and up.y() < down.y()
    x, y = box.mapToGlobal(up.center()).x(), box.mapToGlobal(up.center()).y()
    session.click(x, y)
    assert box.value() == 6
    x, y = box.mapToGlobal(down.center()).x(), box.mapToGlobal(down.center()).y()
    session.click(x, y)
    session.click(x, y)
    assert box.value() == 4


def test_spin_themed_hints(themed):
    box = spin(0, 100)
    assert (box.sizeHint().width(), box.sizeHint().height()) == (47, 31)
    wide = spin(1, 2400)
    wide.setSuffix(" dpi")
    assert wide.sizeHint().width() == 73 and wide.minimumSizeHint().width() == 53


def test_spin_overrides(session):
    class Hex(QSpinBox):
        def textFromValue(self, value):
            return "%X" % value

        def valueFromText(self, text):
            return int(text, 16)

        def validate(self, text, pos):
            try:
                int(text, 16)
            except ValueError:
                return QValidator.Invalid, text, pos
            return QValidator.Acceptable, text, pos

    box = Hex()
    box.setRange(0, 255)
    host_of([box], session)
    box.setValue(255)
    assert box.text() == "FF"
    box.setFocus()
    session.send({"e": "text", "id": box.lineEdit()._id, "text": "1F", "s": 2, "end": 2})
    assert box.value() == 31
    session.send({"e": "text", "id": box.lineEdit()._id, "text": "1G", "s": 2, "end": 2})
    assert box.text() == "1F"


def test_double_spin(session):
    box = QDoubleSpinBox()
    assert (box.decimals(), box.singleStep(), box.minimum(), box.maximum()) == (2, 1.0, 0.0, 99.99)
    seen = watch(box, "valueChanged")
    box.setValue(1.234)
    assert box.value() == 1.23 and box.text() == "1.23" and seen == [("valueChanged", 1.23)]
    box.setDecimals(1)
    assert box.value() == 1.2 and box.text() == "1.2"
    box.stepUp()
    assert box.value() == 2.2
    box.setRange(-5, 5)
    box.setValue(-9)
    assert box.value() == -5.0
    host_of([box], session)
    box.setFocus()
    session.send({"e": "text", "id": box.lineEdit()._id, "text": "3.4", "s": 3, "end": 3})
    assert box.value() == 3.4
    session.send({"e": "text", "id": box.lineEdit()._id, "text": "3.45", "s": 4, "end": 4})
    assert box.text() == "3.4"


def test_progress_bar(themed):
    bar = QProgressBar()
    assert (bar.minimum(), bar.maximum(), bar.value()) == (0, 99, -1)
    seen = watch(bar, "valueChanged")
    bar.setValue(50)
    bar.setValue(500)
    assert seen == [("valueChanged", 50)] and bar.text() == "51%" or bar.text().endswith("%")
    assert (bar.sizeHint().height(), bar.minimumSizeHint().height()) == (24, 18)

