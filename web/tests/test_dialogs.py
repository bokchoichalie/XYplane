"""QDialog, QDialogButtonBox, QMessageBox, QInputDialog and QProgressDialog."""

import pytest

from PySide6._widget import GUI
from PySide6.QtCore import QEventLoop, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QInputDialog, QLabel,
                               QLineEdit, QMessageBox, QProgressDialog, QPushButton, QVBoxLayout, QWidget)


def key_events(key, text=""):
    base = {"e": "key", "key": key, "code": "", "text": text, "m": 0, "rep": False, "id": 0}
    return [dict(base, type="down"), dict(base, type="up")]


def after(session, action):
    """Run `action` a moment after the loop starts, as the user would act."""
    QTimer.singleShot(1, action)


def press(session, key, text=""):
    def push():
        for event in key_events(key, text):
            session.host.push(event)
    after(session, push)


def boxes():
    return [w for w in GUI.windows if isinstance(w, QMessageBox)]


# QDialog

class Recorder(QDialog):
    def __init__(self, log, parent=None, flags=None):
        super().__init__(parent, flags)
        self.log = log
        self.finished.connect(lambda r: log.append(("finished", r)))
        self.accepted.connect(lambda: log.append("accepted"))
        self.rejected.connect(lambda: log.append("rejected"))

    def showEvent(self, event):
        self.log.append("show")

    def hideEvent(self, event):
        self.log.append("hide")

    def closeEvent(self, event):
        self.log.append("close")
        super().closeEvent(event)


def test_exec_accept_order(session):
    log = []
    dialog = Recorder(log)
    QTimer.singleShot(10, dialog.accept)
    assert dialog.exec() == QDialog.Accepted
    assert dialog.result() == 1 and not dialog.isVisible()
    assert log == ["show", "hide", "accepted", ("finished", 1)]


def test_exec_reject_and_done_code(session):
    log = []
    dialog = Recorder(log)
    QTimer.singleShot(10, dialog.reject)
    assert dialog.exec() == QDialog.Rejected
    assert log == ["show", "hide", "rejected", ("finished", 0)]
    log.clear()
    QTimer.singleShot(10, lambda: dialog.done(7))
    assert dialog.exec() == 7
    assert log == ["show", "hide", ("finished", 7)]


def test_exec_is_modal_while_it_runs(session):
    dialog = QDialog()
    seen = []
    QTimer.singleShot(5, lambda: (seen.append((dialog.isModal(), dialog.windowModality())), dialog.accept()))
    dialog.exec()
    assert seen == [(True, Qt.ApplicationModal)]
    assert not dialog.isModal()


def test_open_is_window_modal_and_show_is_not(session):
    dialog = QDialog()
    dialog.open()
    assert dialog.isVisible() and dialog.windowModality() == Qt.WindowModal
    dialog.hide()
    dialog2 = QDialog()
    dialog2.show()
    assert not dialog2.isModal()
    dialog2.hide()


def test_escape_rejects(session):
    log = []
    dialog = Recorder(log)
    QVBoxLayout(dialog).addWidget(QLineEdit())
    press(session, "Escape")
    assert dialog.exec() == QDialog.Rejected
    assert "rejected" in log


def test_enter_clicks_default_button(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLineEdit())
    ok = QPushButton("OK")
    ok.setDefault(True)
    ok.clicked.connect(dialog.accept)
    layout.addWidget(ok)
    other = QPushButton("Other")
    layout.addWidget(other)
    press(session, "Enter")
    assert dialog.exec() == QDialog.Accepted


def test_enter_without_default_does_nothing_and_close_rejects(session):
    log = []
    dialog = Recorder(log)
    QVBoxLayout(dialog).addWidget(QLineEdit())
    dialog.show()
    session.pump()
    session.key("Enter")
    assert dialog.isVisible()
    assert dialog.close() is True
    assert log == ["show", "close", "hide", "rejected", ("finished", 0)]


def test_disabled_default_button_swallows_enter(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    ok = QPushButton("OK")
    ok.setDefault(True)
    ok.setEnabled(False)
    clicks = []
    ok.clicked.connect(lambda: clicks.append(1))
    layout.addWidget(ok)
    layout.addWidget(QLineEdit())
    dialog.show()
    session.pump()
    session.key("Enter")
    assert clicks == [] and dialog.isVisible()
    dialog.hide()


def test_first_auto_default_button_becomes_default(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    first, second = QPushButton("One"), QPushButton("Two")
    layout.addWidget(first)
    layout.addWidget(second)
    dialog.show()
    session.pump()
    assert first.isDefault() and not second.isDefault()
    assert first.hasFocus()
    session.key("Tab")
    assert second.hasFocus() and second.isDefault() and not first.isDefault()
    dialog.hide()


def test_override_done_is_called(session):
    seen = []

    class D(QDialog):
        def done(self, result):
            seen.append(result)
            super().done(result)

    dialog = D()
    QTimer.singleShot(5, dialog.accept)
    dialog.exec()
    assert seen == [1]


def test_popup_dialog_flags(session):
    parent = QWidget()
    parent.show()
    dialog = QDialog(parent, Qt.Popup | Qt.FramelessWindowHint)
    assert dialog.isWindow() and dialog.windowType() == Qt.Popup
    dialog.resize(100, 50)
    dialog.show()
    session.pump()
    assert dialog.isVisible()
    session.key("Escape")
    assert not dialog.isVisible()


def test_dialog_window_type_and_centering(session):
    parent = QWidget()
    parent.resize(400, 300)
    parent.show()
    session.pump()
    dialog = QDialog(parent)
    QVBoxLayout(dialog).addWidget(QLabel("Hello"))
    dialog.show()
    session.pump()
    assert dialog.isWindow() and dialog.windowType() == Qt.Dialog
    assert abs((dialog.x() + dialog.width() / 2) - (parent.x() + parent.width() / 2)) <= 1
    dialog.hide()
    parent.hide()


def test_delete_on_close_after_exec(session):
    dialog = QDialog()
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    QTimer.singleShot(5, dialog.accept)
    dialog.exec()
    session.pump()
    assert dialog._deleted


def test_exec_twice_inside_returns_minus_one(session):
    dialog = QDialog()
    seen = []
    QTimer.singleShot(5, lambda: (seen.append(dialog.exec()), dialog.accept()))
    dialog.exec()
    assert seen == [-1]


# QDialogButtonBox

def test_standard_buttons_and_texts(session):
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    assert [b.text() for b in box.buttons()] == ["OK", "Cancel"]
    assert box.button(QDialogButtonBox.Ok) is box.buttons()[0]
    assert box.button(QDialogButtonBox.Save) is None
    assert box.standardButton(box.buttons()[1]) == QDialogButtonBox.Cancel
    assert int(box.standardButtons()) == int(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    assert box.buttonRole(box.buttons()[0]) == QDialogButtonBox.AcceptRole
    box.setStandardButtons(QDialogButtonBox.Yes | QDialogButtonBox.No | QDialogButtonBox.Help)
    assert sorted(b.text() for b in box.buttons()) == ["&No", "&Yes", "Help"]


def test_windows_button_order(session):
    box = QDialogButtonBox(QDialogButtonBox.Help | QDialogButtonBox.Save | QDialogButtonBox.Discard
                           | QDialogButtonBox.Cancel | QDialogButtonBox.Reset | QDialogButtonBox.Apply)
    custom = box.addButton("Extra", QDialogButtonBox.ActionRole)
    box.resize(600, 40)
    box.show()
    session.pump()
    ordered = sorted(box.buttons(), key=lambda b: b.x())
    assert [b.text() for b in ordered] == ["Reset", "Save", "Discard", "Extra", "Cancel", "Apply", "Help"]
    assert box.buttonRole(custom) == QDialogButtonBox.ActionRole
    # The row is pushed to the right by a stretch after the reset buttons.
    assert ordered[-1].x() + ordered[-1].width() == 600
    box.hide()


def test_button_box_signals(session):
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.Help)
    log = []
    box.accepted.connect(lambda: log.append("accepted"))
    box.rejected.connect(lambda: log.append("rejected"))
    box.helpRequested.connect(lambda: log.append("help"))
    box.clicked.connect(lambda b: log.append(("clicked", b.text())))
    for button in box.buttons():
        button.click()
    assert log == [("clicked", "OK"), "accepted", ("clicked", "Cancel"), "rejected", ("clicked", "Help"), "help"]


def test_button_box_add_remove_center(session):
    box = QDialogButtonBox()
    save = box.addButton(QDialogButtonBox.Save)
    close = QPushButton("Close now")
    box.addButton(close, QDialogButtonBox.RejectRole)
    assert box.buttons() == [save, close]
    box.removeButton(close)
    assert box.buttons() == [save]
    box.setCenterButtons(True)
    box.resize(300, 30)
    box.show()
    session.pump()
    assert box.centerButtons()
    assert abs(save.x() + save.width() / 2 - 150) <= 1
    box.hide()


def test_first_accept_button_is_default_unless_one_exists(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    box = QDialogButtonBox(QDialogButtonBox.Close | QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    layout.addWidget(box)
    dialog.show()
    session.pump()
    assert box.button(QDialogButtonBox.Ok).isDefault()
    assert not box.button(QDialogButtonBox.Close).isDefault()
    dialog.hide()


def test_enter_in_dialog_with_box_accepts(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLineEdit("x"))
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    layout.addWidget(box)
    press(session, "Enter")
    assert dialog.exec() == QDialog.Accepted


def test_disabled_ok_button_blocks_enter(session):
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLineEdit("x"))
    box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    box.button(QDialogButtonBox.Ok).setEnabled(False)
    box.accepted.connect(dialog.accept)
    layout.addWidget(box)
    dialog.show()
    session.pump()
    session.key("Enter")
    assert dialog.isVisible()
    dialog.hide()


# QMessageBox

def click_later(session, pick):
    def act():
        found = boxes()
        assert len(found) == 1
        pick(found[0]).click()
    after(session, act)


def test_standard_exec_results(session):
    box = QMessageBox(QMessageBox.Question, "T", "Save?", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
    click_later(session, lambda b: b.button(QMessageBox.Discard))
    assert box.exec() == QMessageBox.Discard
    assert box.clickedButton() is box.button(QMessageBox.Discard)
    assert box.result() == QMessageBox.Discard


def test_custom_exec_results_and_signals(session):
    box = QMessageBox(QMessageBox.Warning, "T", "Text", QMessageBox.NoButton)
    a = box.addButton("A", QMessageBox.AcceptRole)
    b = box.addButton("B", QMessageBox.RejectRole)
    c = box.addButton("C", QMessageBox.ActionRole)
    log = []
    box.buttonClicked.connect(lambda x: log.append(("clicked", x.text())))
    box.accepted.connect(lambda: log.append("accepted"))
    box.rejected.connect(lambda: log.append("rejected"))
    box.finished.connect(lambda r: log.append(("finished", r)))
    for button, code in ((a, 2), (b, 3), (c, 4)):
        log.clear()
        click_later(session, lambda box_, button=button: button)
        assert box.exec() == code
        assert box.clickedButton() is button
    assert log == [("clicked", "C"), ("finished", 4)]
    log.clear()
    click_later(session, lambda box_: a)
    box.exec()
    assert log == [("clicked", "A"), "accepted", ("finished", 2)]


def test_exec_without_click_returns_minus_one(session):
    box = QMessageBox(QMessageBox.Information, "T", "Text", QMessageBox.NoButton)
    box.addButton("A", QMessageBox.ActionRole)
    box.addButton("B", QMessageBox.ActionRole)
    QTimer.singleShot(10, box.hide)
    assert box.exec() == -1
    assert box.clickedButton() is None


def test_no_buttons_adds_ok(session):
    box = QMessageBox(QMessageBox.Information, "T", "Text")
    seen = []
    QTimer.singleShot(5, lambda: (seen.append([b.text() for b in box.buttons()]), box.close()))
    assert box.exec() == QMessageBox.Ok
    assert seen == [["OK"]]


@pytest.mark.parametrize("setup, expected", [
    (lambda b: b.setStandardButtons(QMessageBox.Ok), "OK"),
    (lambda b: b.setStandardButtons(QMessageBox.Yes | QMessageBox.No), "&No"),
    (lambda b: b.setStandardButtons(QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel), "Cancel"),
    (lambda b: b.setStandardButtons(QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel), "Cancel"),
    (lambda b: b.setStandardButtons(QMessageBox.Abort | QMessageBox.Retry | QMessageBox.Ignore), "Abort"),
    (lambda b: (b.addButton("A", QMessageBox.AcceptRole), b.addButton("B", QMessageBox.RejectRole)), "B"),
    (lambda b: (b.addButton("A", QMessageBox.AcceptRole), b.addButton("B", QMessageBox.NoRole)), "B"),
    (lambda b: (b.addButton("A", QMessageBox.AcceptRole), b.addButton(QMessageBox.Cancel)), "Cancel"),
    (lambda b: b.setStandardButtons(QMessageBox.Ok | QMessageBox.Help), None),
    (lambda b: (b.addButton("A", QMessageBox.AcceptRole), b.addButton("B", QMessageBox.ActionRole)), None),
    (lambda b: (b.addButton("A", QMessageBox.AcceptRole), b.addButton("B", QMessageBox.RejectRole),
                b.addButton("C", QMessageBox.RejectRole)), None),
])
def test_escape_button_rule(session, setup, expected):
    box = QMessageBox(QMessageBox.Warning, "T", "Text", QMessageBox.NoButton)
    setup(box)
    box.show()
    session.pump()
    session.key("Escape")
    if expected is None:
        assert box.isVisible() and box.clickedButton() is None
        assert box.close() is False
        box.hide()
    else:
        assert not box.isVisible()
        assert box.clickedButton().text() == expected


def test_explicit_escape_button(session):
    box = QMessageBox(QMessageBox.Warning, "T", "Text", QMessageBox.NoButton)
    box.addButton("A", QMessageBox.AcceptRole)
    other = box.addButton("B", QMessageBox.ActionRole)
    box.setEscapeButton(other)
    box.show()
    session.pump()
    assert box.escapeButton() is other
    session.key("Escape")
    assert box.clickedButton() is other


def test_close_uses_the_escape_button(session):
    box = QMessageBox(QMessageBox.Warning, "T", "Text", QMessageBox.Yes | QMessageBox.No)
    QTimer.singleShot(5, box.close)
    assert box.exec() == QMessageBox.No
    assert box.result() == QMessageBox.No


def test_default_button_has_focus_and_takes_enter(session):
    box = QMessageBox(QMessageBox.Warning, "T", "Delete?", QMessageBox.NoButton)
    box.addButton("Delete", QMessageBox.DestructiveRole)
    cancel = box.addButton(QMessageBox.Cancel)
    box.setDefaultButton(cancel)
    press(session, "Enter")
    assert box.exec() == QMessageBox.Cancel
    assert box.defaultButton() is cancel


def test_enter_takes_first_accept_button(session):
    box = QMessageBox(QMessageBox.Question, "T", "Save?", QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
    press(session, "Enter")
    assert box.exec() == QMessageBox.Save


def test_default_focus_goes_to_accept_button_not_first_in_tab_order(session):
    box = QMessageBox(QMessageBox.Information, "T", "Text", QMessageBox.NoButton)
    box.addButton("Close", QMessageBox.RejectRole)
    download = box.addButton("Download", QMessageBox.AcceptRole)
    box.show()
    session.pump()
    assert download.isDefault() and download.hasFocus()
    box.hide()


def test_size_and_layout(session):
    box = QMessageBox(QMessageBox.Warning, "XYplane", "Delete Book1?", QMessageBox.Ok)
    box.setInformativeText("These graphs read data from it.")
    box.show()
    session.pump()
    assert box.minimumSize() == box.maximumSize()
    label = box.findChild(QLabel, "qt_msgbox_label")
    info = box.findChild(QLabel, "qt_msgbox_informativelabel")
    icon = box.findChild(QLabel, "qt_msgboxex_icon_label")
    assert label.text() == "Delete Book1?" and info.text() == "These graphs read data from it."
    assert (icon.x(), icon.y(), icon.width(), icon.height()) == (11, 11, 48, 48)
    assert label.x() == 78 and info.x() == 78
    box.hide()


def test_wide_text_wraps_at_the_soft_limit(session):
    box = QMessageBox(QMessageBox.Information, "T", "word " * 120, QMessageBox.Ok)
    box.show()
    session.pump()
    assert box.width() <= session.host.width // 2 + 1
    assert box.findChild(QLabel, "qt_msgbox_label").wordWrap()
    box.hide()


def test_check_box_and_details(session):
    box = QMessageBox(QMessageBox.Information, "T", "Text", QMessageBox.Ok)
    check = QCheckBox("Do not ask again")
    box.setCheckBox(check)
    box.setDetailedText("line1\nline2")
    box.show()
    session.pump()
    assert box.checkBox() is check and check.isVisible()
    show = [b for b in box.buttons() if b.text() == "Show Details..."][0]
    before = box.height()
    show.click()
    session.pump()
    assert box.height() > before and show.text() == "Hide Details..."
    show.click()
    session.pump()
    assert box.height() == before
    box.hide()


def test_statics(session):
    def answer(pick):
        def act():
            found = boxes()
            assert len(found) == 1
            pick(found[0]).click()
        after(session, act)

    answer(lambda b: b.buttons()[0])
    assert QMessageBox.information(None, "T", "Text") == QMessageBox.Ok
    answer(lambda b: b.button(QMessageBox.No))
    assert QMessageBox.question(None, "T", "Q?") == QMessageBox.No
    seen = []

    def check(b):
        seen.append((b.windowTitle(), b.text(), b.defaultButton().text(), b.icon()))
        return b.button(QMessageBox.Yes)
    answer(check)
    assert QMessageBox.question(None, "T", "Q?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No) \
        == QMessageBox.Yes
    assert seen == [("T", "Q?", "&No", QMessageBox.Question)]
    answer(lambda b: b.buttons()[0])
    assert QMessageBox.warning(None, "T", "W") == QMessageBox.Ok
    answer(lambda b: b.buttons()[0])
    assert QMessageBox.critical(None, "T", "C") == QMessageBox.Ok
    answer(lambda b: b.buttons()[0])
    assert QMessageBox.about(None, "T", "A") is None


def test_static_returns_cancel_when_closed_without_a_button(session):
    def act():
        found = boxes()
        found[0].hide()
    after(session, act)
    assert QMessageBox.question(None, "T", "Q?", QMessageBox.Yes | QMessageBox.No) == QMessageBox.Cancel


def test_icons_are_drawn(session):
    for kind in (QMessageBox.Information, QMessageBox.Warning, QMessageBox.Critical, QMessageBox.Question):
        box = QMessageBox(kind, "T", "Text", QMessageBox.Ok)
        assert not box.iconPixmap().isNull()
        assert box.icon() == kind
        box.show()
        session.pump()
        icon = box.findChild(QLabel, "qt_msgboxex_icon_label")
        assert icon.isVisible() and icon.width() == 48
        box.hide()
    plain = QMessageBox(QMessageBox.NoIcon, "T", "Text", QMessageBox.Ok)
    plain.show()
    session.pump()
    assert not plain.findChild(QLabel, "qt_msgboxex_icon_label").isVisible()
    plain.hide()


def test_message_box_is_modal_and_flags(session):
    box = QMessageBox(QMessageBox.Information, "T", "Text", QMessageBox.Ok)
    assert box.isModal()
    assert box.windowType() == Qt.Dialog
    box2 = QMessageBox()
    assert box2.text() == "" and box2.isModal()


# QInputDialog

def dialogs():
    return [w for w in GUI.windows if isinstance(w, QInputDialog)]


def test_get_text(session):
    def act():
        d = dialogs()[0]
        edit = d.findChild(QLineEdit)
        assert edit.text() == "abc" and d.windowTitle() == "T" and d.labelText() == "Label"
        assert edit.hasFocus() and edit.selectedText() == "abc"
        edit.setText("new")
        d.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
    after(session, act)
    assert QInputDialog.getText(None, "T", "Label", text="abc") == ("new", True)


def test_get_text_cancel_and_enter(session):
    def act():
        dialogs()[0].reject()
    after(session, act)
    assert QInputDialog.getText(None, "T", "Label", text="abc") == ("", False)
    press(session, "Enter")
    assert QInputDialog.getText(None, "T", "Label", text="abc") == ("abc", True)


def test_get_int_and_double(session):
    def act():
        d = dialogs()[0]
        d.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok).click()
    after(session, act)
    assert QInputDialog.getInt(None, "T", "L", 5, 1, 100) == (5, True)
    after(session, lambda: dialogs()[0].reject())
    assert QInputDialog.getInt(None, "T", "L", 5, 1, 100) == (5, False)
    after(session, act)
    assert QInputDialog.getDouble(None, "T", "L", 2.5, 0, 10, 2) == (2.5, True)
    after(session, lambda: dialogs()[0].reject())
    assert QInputDialog.getDouble(None, "T", "L", 2.5, 0, 10, 2) == (2.5, False)


def test_get_int_value_edit(session):
    def act():
        d = dialogs()[0]
        d.setIntValue(42)
        d.accept()
    after(session, act)
    assert QInputDialog.getInt(None, "T", "L", 5, 1, 100) == (42, True)


def test_get_item(session):
    def act():
        d = dialogs()[0]
        assert d.inputMode() == QInputDialog.TextInput and d.comboBoxItems() == ["a", "b", "c"]
        d.setTextValue("c")
        d.accept()
    after(session, act)
    assert QInputDialog.getItem(None, "T", "L", ["a", "b", "c"], 1, False) == ("c", True)
    after(session, lambda: dialogs()[0].reject())
    assert QInputDialog.getItem(None, "T", "L", ["a", "b", "c"], 1, False) == ("b", False)


def test_get_multi_line_text(session):
    def act():
        d = dialogs()[0]
        assert d.textValue() == "x\ny"
        d.setTextValue("x\ny\nz")
        d.accept()
    after(session, act)
    assert QInputDialog.getMultiLineText(None, "Note", "Text", "x\ny") == ("x\ny\nz", True)
    after(session, lambda: dialogs()[0].reject())
    assert QInputDialog.getMultiLineText(None, "Note", "Text", "x\ny") == ("", False)


def test_value_signals(session):
    dialog = QInputDialog()
    log = []
    dialog.textValueSelected.connect(lambda t: log.append(("text", t)))
    dialog.textValueChanged.connect(lambda t: log.append(("changed", t)))
    dialog.setTextValue("q")
    dialog.show()
    session.pump()
    dialog.accept()
    assert log == [("changed", "q"), ("text", "q")]


# QProgressDialog

def test_progress_dialog_shows_after_the_delay(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 100)
    assert not dialog.isVisible() and dialog.minimumDuration() == 4000
    dialog.setValue(0)
    dialog.setValue(1)
    assert not dialog.isVisible()
    session.advance(3900)
    assert not dialog.isVisible()
    session.advance(200)
    assert dialog.isVisible()
    dialog.hide()


def test_progress_dialog_minimum_duration_zero(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 0)
    dialog.setMinimumDuration(0)
    dialog.setValue(0)
    dialog.setValue(1)
    assert dialog.isVisible()
    dialog.hide()


def test_progress_dialog_layout_follows_qt_rules(themed):
    session = themed
    dialog = QProgressDialog("Working...", "Cancel", 0, 100)
    dialog.setMinimumDuration(0)
    dialog.setValue(1)
    session.pump()
    label, bar, cancel = dialog._q_label, dialog._q_bar, dialog._q_cancel
    margin, spacing = 11, 6
    assert dialog.width() == max(200, label.sizeHint().width() + 2 * margin)
    assert dialog.height() == 2 * margin + bar.sizeHint().height() + label.sizeHint().height() + spacing \
        + cancel.sizeHint().height() + spacing
    assert (label.x(), label.y(), label.width()) == (margin, 0, dialog.width() - 2 * margin)
    assert bar.y() == label.y() + label.height() + spacing
    assert cancel.y() == bar.y() + bar.height() + spacing
    assert cancel.x() + cancel.width() == dialog.width() - margin
    assert cancel.y() + cancel.height() == dialog.height() - margin
    assert cancel.isDefault() and cancel.hasFocus()
    dialog.hide()

def test_progress_dialog_cancel(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 100)
    log = []
    dialog.canceled.connect(lambda: log.append("canceled"))
    dialog.setMinimumDuration(0)
    dialog.setValue(1)
    session.pump()
    session.click_widget(dialog.findChild(QPushButton))
    assert log == ["canceled"]
    assert not dialog.isVisible()
    dialog.reset()
    assert not dialog.wasCanceled()


def test_progress_dialog_cancel_method(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 10)
    dialog.setValue(3)
    dialog.cancel()
    assert dialog.wasCanceled() and dialog.value() == -1
    dialog.reset()
    assert not dialog.wasCanceled()


def test_progress_dialog_auto_close_and_reset(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 4)
    dialog.setMinimumDuration(0)
    dialog.setValue(1)
    assert dialog.isVisible()
    dialog.setValue(4)
    assert not dialog.isVisible() and dialog.value() == -1
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setValue(1)
    dialog.show()
    dialog.setValue(4)
    assert dialog.isVisible() and dialog.value() == 4
    dialog.hide()


def test_progress_dialog_no_cancel_button_and_text(session):
    dialog = QProgressDialog("Working...", None, 0, 10)
    assert dialog.findChild(QPushButton) is None
    dialog.setCancelButtonText("Stop")
    assert dialog.findChild(QPushButton).text() == "Stop"
    dialog.setLabelText("Other")
    assert dialog.labelText() == "Other"
    dialog.close()


def test_progress_dialog_close_emits_canceled(session):
    dialog = QProgressDialog("Working...", "Cancel", 0, 0)
    log = []
    dialog.canceled.connect(lambda: log.append(1))
    dialog.show()
    dialog.close()
    assert log == [1]


def test_wait_pattern_with_work_done_before_the_loop(session):
    """The shape of ui/background.run_with_progress when the job already ended."""
    state = {"done": True}
    first = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(first.quit)
    timer.start(500)
    if not state["done"]:
        first.exec()
    timer.stop()
    dialog = QProgressDialog("Working...", "Cancel", 0, 0)
    dialog.setMinimumDuration(0)
    second = QEventLoop()
    dialog.canceled.connect(second.quit)
    dialog.show()
    try:
        if not state["done"]:
            second.exec()
    finally:
        dialog.canceled.disconnect(second.quit)
        dialog.close()
        dialog.deleteLater()
    assert not dialog.isVisible()


def test_wait_pattern_with_a_timer_ending_the_loop(session):
    class Job(QObject):
        done = Signal()

    job = Job()
    dialog = QProgressDialog("Working...", "Cancel", 0, 0)
    dialog.setMinimumDuration(0)
    dialog.setWindowModality(Qt.ApplicationModal)
    loop = QEventLoop()
    job.done.connect(loop.quit)
    dialog.show()
    QTimer.singleShot(300, job.done.emit)
    loop.exec()
    assert dialog.isVisible()
    dialog.close()


# File dialog through the page

def test_file_dialog_statics(session):
    host = session.host
    host.reply_for["open-file"] = [host.register_file("a.csv", b"x,y\n")]
    path, chosen = QFileDialog.getOpenFileName(None, "Import", "", "Text data (*.csv *.txt);;All files (*)")
    assert open(path, "rb").read() == b"x,y\n" and chosen == "Text data (*.csv *.txt)"
    host.reply_for["open-file"] = []
    assert QFileDialog.getOpenFileName(None, "Import", "", "") == ("", "")
    assert QFileDialog.getExistingDirectory(None, "Pick") == ""
    host.reply_for["open-file"] = [host.register_file("a.csv", b"1"), host.register_file("b.csv", b"2")]
    paths, _ = QFileDialog.getOpenFileNames(None, "Import", "", "CSV (*.csv)")
    assert len(paths) == 2
    host.reply_for["save-file"] = None
    assert QFileDialog.getSaveFileName(None, "Save", "C:/x/Untitled.xyp", "XYplane project (*.xyp)") == ("", "")


def test_a_disabled_button_can_be_the_default_of_a_dialog(session):
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QDialog, QLineEdit, QPushButton, QVBoxLayout
    dialog = QDialog()
    layout = QVBoxLayout(dialog)
    field, first, second = QLineEdit(), QPushButton("Copy"), QPushButton("Start")
    first.setEnabled(False)
    for widget in (field, first, second):
        layout.addWidget(widget)
    dialog.show()
    session.pump()
    assert first.isDefault() and not second.isDefault()
    # The look of a default button is for one the user can press.
    highlight = dialog.palette().color(QPalette.Highlight).name()
    assert not any(op[0] == "p" and op[1][0] == highlight for op in first._render())
    dialog.close()


def test_a_popup_dialog_gives_no_widget_the_focus_by_itself(session):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QLineEdit, QVBoxLayout
    dialog = QDialog(None, Qt.Popup | Qt.FramelessWindowHint)
    field = QLineEdit()
    QVBoxLayout(dialog).addWidget(field)
    dialog.show()
    session.pump()
    assert not field.hasFocus()
    field.setFocus()
    session.pump()
    assert field.hasFocus()
    dialog.close()