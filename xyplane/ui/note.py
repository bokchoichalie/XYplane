"""Note tab editor and properties panel (`Note` nodes in the Project tree)."""

from datetime import datetime
import time
import weakref

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QUndoCommand
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from xyplane.ui import theme

_EDITORS_BY_NOTE_ID = {}

DEFAULT_FONT_SIZE = 13


def _text_stats(text):
    lines = text.count("\n") + 1 if text else 0
    words = len(text.split()) if text.strip() else 0
    chars = len(text)
    return lines, words, chars


class _NoteTextCommand(QUndoCommand):
    """Undoable text change on a `Note` model object with short-window typing merge."""

    MERGE_ID = 0x4E4F5445
    MERGE_WINDOW_S = 1.2

    def __init__(self, window, note, before, after, description="Edit note", merge_key="typing"):
        super().__init__(description)
        self.window = window
        self.note = note
        self.before = before
        self.after = after
        self.merge_key = merge_key
        self.stamp = time.monotonic()

    def id(self):
        return self.MERGE_ID

    def mergeWith(self, other):
        if not isinstance(other, _NoteTextCommand):
            return False
        if other.note is not self.note:
            return False
        if self.merge_key is None or other.merge_key != self.merge_key:
            return False
        if other.stamp - self.stamp > self.MERGE_WINDOW_S:
            return False
        self.after = other.after
        self.stamp = other.stamp
        return True

    def _apply(self, text):
        self.note.text = text
        editors = list(_EDITORS_BY_NOTE_ID.get(self.note.id, ()))
        for ed in editors:
            if isValid(ed):
                ed.sync_from_model()

    def undo(self):
        self._apply(self.before)

    def redo(self):
        self._apply(self.after)


class _NoteProperties(QWidget):
    """Right-hand Properties panel for `NoteEditor`."""

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        fmt_title = QLabel("FORMAT")
        fmt_title.setObjectName("PanelTitle")
        root.addWidget(fmt_title)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.font_combo = QComboBox()
        self.font_combo.addItem("Sans-serif", False)
        self.font_combo.addItem("Monospace", True)
        self.font_combo.currentIndexChanged.connect(
            lambda: self.editor.set_monospace(bool(self.font_combo.currentData()))
        )
        form.addRow("Font", self.font_combo)

        self.size_spin = QSpinBox()
        self.size_spin.setRange(9, 24)
        self.size_spin.setSuffix(" pt")
        self.size_spin.setValue(DEFAULT_FONT_SIZE)
        self.size_spin.valueChanged.connect(self.editor.set_font_size)
        form.addRow("Font size", self.size_spin)

        self.wrap_box = QCheckBox("Wrap long lines")
        self.wrap_box.setChecked(True)
        self.wrap_box.toggled.connect(self.editor.set_word_wrap)
        form.addRow("Word wrap", self.wrap_box)
        root.addLayout(form)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet(f"color: {theme.LINE};")
        root.addWidget(sep)

        stats_title = QLabel("STATISTICS")
        stats_title.setObjectName("PanelTitle")
        root.addWidget(stats_title)

        stats_form = QFormLayout()
        stats_form.setContentsMargins(0, 0, 0, 0)
        stats_form.setSpacing(6)
        self.lines_label = QLabel("0")
        self.words_label = QLabel("0")
        self.chars_label = QLabel("0")
        for lbl in (self.lines_label, self.words_label, self.chars_label):
            lbl.setStyleSheet(f"color: {theme.INK}; font-weight: 600;")
        stats_form.addRow("Lines", self.lines_label)
        stats_form.addRow("Words", self.words_label)
        stats_form.addRow("Characters", self.chars_label)
        root.addLayout(stats_form)

        root.addStretch(1)

    def update_stats(self, text):
        lines, words, chars = _text_stats(text)
        self.lines_label.setText(str(lines))
        self.words_label.setText(str(words))
        self.chars_label.setText(str(chars))

    def sync_controls(self, monospace, font_size, word_wrap):
        for w in (self.font_combo, self.size_spin, self.wrap_box):
            w.blockSignals(True)
        try:
            self.font_combo.setCurrentIndex(1 if monospace else 0)
            self.size_spin.setValue(font_size)
            self.wrap_box.setChecked(word_wrap)
        finally:
            for w in (self.font_combo, self.size_spin, self.wrap_box):
                w.blockSignals(False)


class NoteEditor(QWidget):
    """Plain-text experiment note editor bound to a `Note` model object."""

    editor_kind = "note"

    def __init__(self, note, window):
        super().__init__()
        self.note = note
        self.main_window = window
        self._syncing = False
        self._monospace = False
        self._font_size = DEFAULT_FONT_SIZE
        self._word_wrap = True
        self._pending_cmd = None

        _EDITORS_BY_NOTE_ID.setdefault(note.id, weakref.WeakSet()).add(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QWidget()
        header.setStyleSheet(
            f"background: {theme.PANEL}; border-bottom: 1px solid {theme.LINE};"
        )
        hb = QHBoxLayout(header)
        hb.setContentsMargins(14, 7, 14, 7)
        hb.setSpacing(8)

        self.title_label = QLabel(note.name)
        self.title_label.setStyleSheet(f"font-weight: 600; color: {theme.INK}; border: 0;")
        hb.addWidget(self.title_label)
        hb.addSpacing(8)

        btn_style = (
            f"QPushButton {{ border: 1px solid {theme.LINE2}; border-radius: 4px;"
            f" padding: 3px 10px; background: {theme.WORK}; color: {theme.INK}; font-size: 12px; }}"
            f"QPushButton:hover {{ border-color: {theme.ACCENT}; }}"
            f"QPushButton:checked {{ background: {theme.ACCENT_BG}; border-color: {theme.ACCENT}; font-weight: 600; }}"
        )

        self.timestamp_btn = QPushButton("Insert Timestamp")
        self.timestamp_btn.setStyleSheet(btn_style)
        self.timestamp_btn.clicked.connect(self.insert_timestamp)
        hb.addWidget(self.timestamp_btn)

        self.mono_btn = QPushButton("Monospace")
        self.mono_btn.setCheckable(True)
        self.mono_btn.setStyleSheet(btn_style)
        self.mono_btn.toggled.connect(self.set_monospace)
        hb.addWidget(self.mono_btn)

        self.wrap_btn = QPushButton("Word Wrap")
        self.wrap_btn.setCheckable(True)
        self.wrap_btn.setChecked(True)
        self.wrap_btn.setStyleSheet(btn_style)
        self.wrap_btn.toggled.connect(self.set_word_wrap)
        hb.addWidget(self.wrap_btn)

        self.copy_btn = QPushButton("Copy All")
        self.copy_btn.setStyleSheet(btn_style)
        self.copy_btn.clicked.connect(self.copy_all)
        hb.addWidget(self.copy_btn)

        hb.addStretch(1)

        self.counter_label = QLabel()
        self.counter_label.setStyleSheet(f"color: {theme.TEXT3}; font-size: 12px; border: 0;")
        hb.addWidget(self.counter_label)
        root.addWidget(header)

        self.edit = QPlainTextEdit()
        self.edit.setUndoRedoEnabled(False)
        self.edit.setPlaceholderText("Write experiment notes, observations, or analysis summaries…")
        self.edit.setStyleSheet(
            f"QPlainTextEdit {{ background: {theme.WORK}; color: {theme.INK}; border: 0; padding: 16px 20px; }}"
        )
        self.edit.textChanged.connect(self._on_text_changed)
        root.addWidget(self.edit, 1)

        self.properties = _NoteProperties(self)
        # The PROPERTIES panel takes the widget as its child, so it does not die with the editor by itself.
        self.destroyed.connect(self.properties.deleteLater)
        self._apply_editor_font()
        self._apply_word_wrap()
        self.sync_from_model()

    def properties_widget(self):
        return self.properties

    def _apply_editor_font(self):
        if self._monospace:
            font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        else:
            font = QFont(self.font())
        font.setPointSize(self._font_size)
        self.edit.setFont(font)

    def _apply_word_wrap(self):
        self.edit.setLineWrapMode(QPlainTextEdit.WidgetWidth if self._word_wrap else QPlainTextEdit.NoWrap)

    def _refresh_stats(self):
        text = self.note.text or ""
        lines, words, chars = _text_stats(text)
        self.counter_label.setText(f"Lines: {lines}  ·  Words: {words}  ·  Chars: {chars}")
        self.properties.update_stats(text)

    def _sync_header_and_props(self):
        self.mono_btn.blockSignals(True)
        self.wrap_btn.blockSignals(True)
        try:
            self.mono_btn.setChecked(self._monospace)
            self.wrap_btn.setChecked(self._word_wrap)
        finally:
            self.mono_btn.blockSignals(False)
            self.wrap_btn.blockSignals(False)
        self.properties.sync_controls(self._monospace, self._font_size, self._word_wrap)

    def set_monospace(self, enabled):
        self._monospace = bool(enabled)
        self._apply_editor_font()
        self._sync_header_and_props()

    def set_font_size(self, pt):
        self._font_size = max(9, min(int(pt), 24))
        self._apply_editor_font()
        self._sync_header_and_props()

    def set_word_wrap(self, enabled):
        self._word_wrap = bool(enabled)
        self._apply_word_wrap()
        self._sync_header_and_props()

    def insert_timestamp(self):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
        prefix = "\n" if self.edit.toPlainText() and not self.edit.textCursor().atBlockStart() else ""
        self._pending_cmd = ("Insert timestamp", None)
        try:
            self.edit.insertPlainText(f"{prefix}{stamp} ")
        finally:
            self._pending_cmd = None
        self.edit.setFocus()

    def copy_all(self):
        QApplication.clipboard().setText(self.edit.toPlainText())
        self.main_window.status_message("Copied note text to clipboard")

    def sync_from_model(self):
        self.title_label.setText(self.note.name)
        target = self.note.text or ""
        if self.edit.toPlainText() != target:
            self._syncing = True
            try:
                self.edit.setPlainText(target)
            finally:
                self._syncing = False
        self._refresh_stats()

    def _on_text_changed(self):
        if self._syncing:
            return
        after = self.edit.toPlainText()
        before = self.note.text or ""
        if after == before:
            self._refresh_stats()
            return
        desc, merge_key = self._pending_cmd or ("Edit note", "typing")
        self.main_window.undo_stack.push(
            _NoteTextCommand(self.main_window, self.note, before, after, desc, merge_key)
        )
        self._refresh_stats()


def install(window):
    """Register the Note editor factory on `window`."""
    window.register_editor("note", lambda item, win: NoteEditor(item, win))
